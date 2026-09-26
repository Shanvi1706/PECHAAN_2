import datetime
import logging
import shutil
import threading
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Dict, List, Optional, Any, Set

from .config import VideoAnalysisConfig, load_config
from .job_store import JobStore
from .pipeline import VideoAnalysisPipeline

logger = logging.getLogger("pechaan.video_analysis.service")


class VideoAnalysisService:
    """
    Orchestration service for background video analysis tasks.
    Manages job queueing, execution lifecycle, cancellation, and progress updates.
    """

    def __init__(self, config: Optional[VideoAnalysisConfig] = None):
        self.config = config or load_config()
        self.job_store = JobStore(self.config)
        self.executor = ThreadPoolExecutor(
            max_workers=self.config.output.max_concurrent_jobs,
            thread_name_prefix="VideoAnalysisWorker",
        )
        self.cancelled_jobs: Set[str] = set()
        self.running_jobs: Set[str] = set()
        self._lock = threading.Lock()

    def generate_analysis_id(self) -> str:
        now = datetime.datetime.now()
        short_id = uuid.uuid4().hex[:6]
        return f"{now.strftime('%Y%m%d-%H%M%S')}-{short_id}"

    def submit_job(
        self, source_filename: str, file_bytes: bytes, enabled_stages: Optional[Dict[str, bool]] = None,
        detector_backends: Optional[List[str]] = None, detector_confidence: Optional[float] = None,
    ) -> str:
        """
        Creates job directory, saves original file, and submits analysis to background worker.

        enabled_stages (ad-hoc, post-LEVEL 16): optional per-job override of
        which pipeline stages run (e.g. {"hand_object": true,
        "object_detector": false}), from the Video Analysis upload page's
        stage checkboxes. None (every caller before this) reproduces
        exactly today's behavior — each stage's own config.*.enabled decides.
        Stored in meta.json purely for visibility (job_store.update_meta
        already merges arbitrary keys); the pipeline itself receives it
        directly, not by re-reading meta.json.

        detector_backends (Phase H): optional per-job override of which
        open-vocab backend(s) run object detection for THIS job, e.g.
        ["yolo_world"] to test a single model — instead of always
        inheriting whatever's toggled active in Settings. None (every
        caller before this) reproduces exactly today's behavior.

        detector_confidence (Phase J): optional per-job override of the
        object-detector confidence threshold for THIS job — real footage
        often needs a much lower value than the global default to find
        anything with these zero-shot backends. None inherits Settings.
        """
        analysis_id = self.generate_analysis_id()
        analysis_dir = self.job_store.create_job(analysis_id, source_filename)
        if enabled_stages:
            self.job_store.update_meta(analysis_id, enabled_stages=enabled_stages)
        if detector_backends is not None:
            self.job_store.update_meta(analysis_id, detector_backends=detector_backends)
        if detector_confidence is not None:
            self.job_store.update_meta(analysis_id, detector_confidence=detector_confidence)

        suffix = Path(source_filename).suffix or ".mp4"
        input_file = analysis_dir / "input" / f"original{suffix}"
        with open(input_file, "wb") as f:
            f.write(file_bytes)

        # Enqueue background execution
        self.executor.submit(
            self._run_job_worker, analysis_id, input_file, analysis_dir, enabled_stages, detector_backends,
            detector_confidence,
        )
        return analysis_id

    def resubmit_job(
        self, source_analysis_id: str, backend_keys: Optional[List[str]] = None,
        enabled_stages: Optional[Dict[str, bool]] = None, detector_confidence: Optional[float] = None,
    ) -> str:
        """Re-runs an already-uploaded video against its retained
        input/original.<ext> file — e.g. to try a different backend
        selection — without needing a fresh upload. Creates a brand-new
        analysis_id/directory (the source job's own results/history are
        never touched or overwritten) and records provenance via
        `source_analysis_id` in the new job's meta.json (update_meta's
        arbitrary-key merge, no schema change needed). Raises
        FileNotFoundError if the source job's original file is gone
        (e.g. the source job itself was deleted)."""
        source_dir = self.job_store.get_analysis_dir(source_analysis_id)
        input_candidates = sorted((source_dir / "input").glob("original.*"))
        if not input_candidates:
            raise FileNotFoundError(f"No original input file found for analysis {source_analysis_id}")
        source_input = input_candidates[0]
        source_meta = self.job_store.get_meta(source_analysis_id) or {}

        analysis_id = self.generate_analysis_id()
        source_filename = source_meta.get("source_filename") or source_input.name
        analysis_dir = self.job_store.create_job(analysis_id, source_filename)
        self.job_store.update_meta(analysis_id, source_analysis_id=source_analysis_id)
        if enabled_stages:
            self.job_store.update_meta(analysis_id, enabled_stages=enabled_stages)
        if backend_keys is not None:
            self.job_store.update_meta(analysis_id, detector_backends=backend_keys)
        if detector_confidence is not None:
            self.job_store.update_meta(analysis_id, detector_confidence=detector_confidence)

        input_file = analysis_dir / "input" / f"original{source_input.suffix}"
        shutil.copyfile(source_input, input_file)

        self.executor.submit(
            self._run_job_worker, analysis_id, input_file, analysis_dir, enabled_stages, backend_keys,
            detector_confidence,
        )
        return analysis_id

    def cancel_job(self, analysis_id: str) -> bool:
        with self._lock:
            self.cancelled_jobs.add(analysis_id)
        self.job_store.update_meta(analysis_id, status="CANCELLED", stage="Cancelled by user")
        return True

    def delete_job(self, analysis_id: str) -> bool:
        with self._lock:
            self.cancelled_jobs.add(analysis_id)
        return self.job_store.delete_job(analysis_id)

    def rename_job(self, analysis_id: str, display_name: str) -> bool:
        return self.job_store.rename_job(analysis_id, display_name)

    def purge_jobs(self, statuses) -> int:
        """Delete every job whose status is in `statuses` (e.g. CANCELLED/FAILED)."""
        wanted = {s.strip().upper() for s in statuses if s.strip()}
        n = 0
        for job in self.job_store.list_jobs():
            if str(job.get("status", "")).upper() in wanted:
                if self.job_store.delete_job(job.get("analysis_id")):
                    n += 1
        return n

    def _run_job_worker(
        self, analysis_id: str, input_path: Path, analysis_dir: Path,
        enabled_stages: Optional[Dict[str, bool]] = None,
        detector_backends: Optional[List[str]] = None,
        detector_confidence: Optional[float] = None,
    ):
        with self._lock:
            if analysis_id in self.cancelled_jobs:
                return
            self.running_jobs.add(analysis_id)

        def is_cancelled() -> bool:
            with self._lock:
                return analysis_id in self.cancelled_jobs

        if is_cancelled() or not analysis_dir.is_dir() or not input_path.is_file():
            with self._lock:
                self.running_jobs.discard(analysis_id)
            return

        self.job_store.update_meta(
            analysis_id,
            status="PROCESSING",
            stage="Initializing video analysis",
            progress=0.01,
            started_at=datetime.datetime.now().isoformat(),
        )

        def progress_cb(progress: float, stage: str, frames_done: int, frames_total: int, eta: Optional[float]):
            self.job_store.update_meta(
                analysis_id,
                status="PROCESSING",
                stage=stage,
                progress=round(progress, 3),
                frames_done=frames_done,
                frames_total=frames_total,
                eta_seconds=round(eta, 1) if eta is not None else None,
            )

        try:
            if is_cancelled() or not analysis_dir.is_dir() or not input_path.is_file():
                return

            pipeline = VideoAnalysisPipeline(
                config=self.config,
                analysis_id=analysis_id,
                video_input_path=input_path,
                analysis_dir=analysis_dir,
                enabled_stages=enabled_stages,
                detector_backends=detector_backends,
                detector_confidence=detector_confidence,
            )
            pipeline.run(
                progress_callback=progress_cb,
                is_cancelled=is_cancelled,
            )
            self.job_store.update_meta(
                analysis_id,
                status="COMPLETED",
                stage="Completed",
                progress=1.0,
                finished_at=datetime.datetime.now().isoformat(),
                error=None,
            )
        except (InterruptedError, FileNotFoundError):
            logger.info("Job %s cancelled or deleted", analysis_id)
            if analysis_dir.is_dir():
                self.job_store.update_meta(
                    analysis_id,
                    status="CANCELLED",
                    stage="Cancelled",
                    finished_at=datetime.datetime.now().isoformat(),
                )
        except Exception as e:
            logger.error("Job %s failed: %s\n%s", analysis_id, e, traceback.format_exc())
            self.job_store.update_meta(
                analysis_id,
                status="FAILED",
                stage="Failed",
                error=str(e),
                finished_at=datetime.datetime.now().isoformat(),
            )
        finally:
            with self._lock:
                self.running_jobs.discard(analysis_id)
                self.cancelled_jobs.discard(analysis_id)


_service_instance: Optional[VideoAnalysisService] = None
_service_lock = threading.Lock()


def get_analysis_service() -> VideoAnalysisService:
    global _service_instance
    with _service_lock:
        if _service_instance is None:
            _service_instance = VideoAnalysisService()
        return _service_instance
