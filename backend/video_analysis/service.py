import datetime
import logging
import threading
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Dict, Optional, Any, Set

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
        """
        analysis_id = self.generate_analysis_id()
        analysis_dir = self.job_store.create_job(analysis_id, source_filename)
        if enabled_stages:
            self.job_store.update_meta(analysis_id, enabled_stages=enabled_stages)

        suffix = Path(source_filename).suffix or ".mp4"
        input_file = analysis_dir / "input" / f"original{suffix}"
        with open(input_file, "wb") as f:
            f.write(file_bytes)

        # Enqueue background execution
        self.executor.submit(self._run_job_worker, analysis_id, input_file, analysis_dir, enabled_stages)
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
