import datetime
import logging
import threading
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Optional, Set

from .config import VehicleAnalysisConfig, load_config
from .job_store import JobStore
from .pipeline import VehicleAnalysisPipeline

logger = logging.getLogger("pechaan.vehicle_intel.service")


class VehicleAnalysisService:
    """
    Orchestration service for background vehicle-analysis jobs — same
    ThreadPoolExecutor + filesystem-meta.json shape as
    video_analysis/service.py's VideoAnalysisService (no Celery/Redis; see
    the Vehicle Intelligence plan's Context section for why that's the
    right call here, not a gap).
    """

    def __init__(self, config: Optional[VehicleAnalysisConfig] = None):
        self.config = config or load_config()
        self.job_store = JobStore(self.config)
        self.executor = ThreadPoolExecutor(
            max_workers=self.config.max_concurrent_jobs,
            thread_name_prefix="VehicleAnalysisWorker",
        )
        self.cancelled_jobs: Set[str] = set()
        self.running_jobs: Set[str] = set()
        self._lock = threading.Lock()

    def generate_analysis_id(self) -> str:
        now = datetime.datetime.now()
        short_id = uuid.uuid4().hex[:6]
        return f"{now.strftime('%Y%m%d-%H%M%S')}-{short_id}"

    def submit_job(self, source_filename: str, file_bytes: bytes, confidence: Optional[float] = None) -> str:
        analysis_id = self.generate_analysis_id()
        analysis_dir = self.job_store.create_job(analysis_id, source_filename)
        if confidence is not None:
            self.job_store.update_meta(analysis_id, confidence=confidence)

        suffix = Path(source_filename).suffix or ".mp4"
        input_file = analysis_dir / "input" / f"original{suffix}"
        with open(input_file, "wb") as f:
            f.write(file_bytes)

        self.executor.submit(self._run_job_worker, analysis_id, input_file, analysis_dir, confidence)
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

    def _run_job_worker(self, analysis_id: str, input_path: Path, analysis_dir: Path,
                         confidence: Optional[float] = None):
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
            analysis_id, status="PROCESSING", stage="Initializing vehicle detection",
            progress=0.01, started_at=datetime.datetime.now().isoformat(),
        )

        def progress_cb(progress: float, stage: str, frames_done: int, frames_total: int):
            self.job_store.update_meta(
                analysis_id, status="PROCESSING", stage=stage, progress=round(progress, 3),
                frames_done=frames_done, frames_total=frames_total,
            )

        try:
            if is_cancelled() or not analysis_dir.is_dir() or not input_path.is_file():
                return

            pipeline = VehicleAnalysisPipeline(
                config=self.config, analysis_id=analysis_id,
                video_input_path=input_path, analysis_dir=analysis_dir,
                confidence=confidence,
            )
            result = pipeline.run(progress_callback=progress_cb, is_cancelled=is_cancelled)
            self.job_store.update_meta(
                analysis_id, status="COMPLETED", stage="Completed", progress=1.0,
                finished_at=datetime.datetime.now().isoformat(), error=None,
                vehicle_count=result.get("vehicle_count"),
            )
        except InterruptedError:
            logger.info("Vehicle analysis job %s cancelled", analysis_id)
            if analysis_dir.is_dir():
                self.job_store.update_meta(
                    analysis_id, status="CANCELLED", stage="Cancelled",
                    finished_at=datetime.datetime.now().isoformat(),
                )
        except Exception as e:
            logger.error("Vehicle analysis job %s failed: %s\n%s", analysis_id, e, traceback.format_exc())
            self.job_store.update_meta(
                analysis_id, status="FAILED", stage="Failed", error=str(e),
                finished_at=datetime.datetime.now().isoformat(),
            )
        finally:
            with self._lock:
                self.running_jobs.discard(analysis_id)
                self.cancelled_jobs.discard(analysis_id)


_service_instance: Optional[VehicleAnalysisService] = None
_service_lock = threading.Lock()


def get_vehicle_analysis_service() -> VehicleAnalysisService:
    global _service_instance
    with _service_lock:
        if _service_instance is None:
            _service_instance = VehicleAnalysisService()
        return _service_instance
