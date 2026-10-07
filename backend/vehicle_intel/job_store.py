import datetime
import json
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional

from .config import VehicleAnalysisConfig


class JobStore:
    """
    Filesystem-backed registry for vehicle-analysis jobs — same shape as
    video_analysis/job_store.py's JobStore (storage/<root>/<analysis_id>/
    + meta.json), deliberately duplicated rather than shared: this
    codebase's own precedent (image_analysis_store.py mirrors job_store.py
    the same way, for the same reason) is that each self-contained
    analysis module keeps its own small copy rather than coupling two
    otherwise-independent features through a shared class.
    """

    def __init__(self, config: VehicleAnalysisConfig):
        self.config = config
        self.storage_root = Path(config.storage_root)
        self.storage_root.mkdir(parents=True, exist_ok=True)

    def get_analysis_dir(self, analysis_id: str) -> Path:
        return self.storage_root / analysis_id

    def create_job(self, analysis_id: str, source_filename: str) -> Path:
        analysis_dir = self.get_analysis_dir(analysis_id)
        input_dir = analysis_dir / "input"
        output_dir = analysis_dir / "output"
        data_dir = analysis_dir / "data"
        for d in (input_dir, output_dir, data_dir):
            d.mkdir(parents=True, exist_ok=True)

        meta = {
            "analysis_id": analysis_id,
            "source_filename": source_filename,
            "status": "QUEUED",
            "stage": "Job queued",
            "progress": 0.0,
            "frames_done": 0,
            "frames_total": 0,
            "started_at": datetime.datetime.now().isoformat(),
            "finished_at": None,
            "error": None,
            "vehicle_count": None,
        }
        self.write_meta(analysis_id, meta)
        return analysis_dir

    def get_meta(self, analysis_id: str) -> Optional[Dict[str, Any]]:
        meta_path = self.get_analysis_dir(analysis_id) / "meta.json"
        if not meta_path.is_file():
            return None
        try:
            with open(meta_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return None

    def write_meta(self, analysis_id: str, meta: Dict[str, Any]):
        meta_path = self.get_analysis_dir(analysis_id) / "meta.json"
        try:
            with open(meta_path, "w", encoding="utf-8") as f:
                json.dump(meta, f, indent=2)
        except Exception:
            pass

    def update_meta(self, analysis_id: str, **kwargs):
        meta = self.get_meta(analysis_id) or {}
        meta.update(kwargs)
        self.write_meta(analysis_id, meta)

    def list_jobs(self) -> List[Dict[str, Any]]:
        jobs = []
        if not self.storage_root.is_dir():
            return jobs
        for folder in self.storage_root.iterdir():
            if not folder.is_dir():
                continue
            meta = self.get_meta(folder.name) or {}
            meta["analysis_id"] = meta.get("analysis_id") or folder.name
            if not meta.get("source_filename"):
                meta["source_filename"] = f"(unnamed · {folder.name})"
            meta.setdefault("status", "UNKNOWN")
            if not meta.get("started_at"):
                try:
                    meta["started_at"] = datetime.datetime.fromtimestamp(
                        folder.stat().st_mtime).isoformat()
                except Exception:
                    meta["started_at"] = ""
            jobs.append(meta)
        jobs.sort(key=lambda j: j.get("started_at", ""), reverse=True)
        return jobs

    def rename_job(self, analysis_id: str, display_name: str) -> bool:
        if not self.get_analysis_dir(analysis_id).is_dir():
            return False
        self.update_meta(analysis_id, display_name=(display_name or "").strip()[:200])
        return True

    def delete_job(self, analysis_id: str) -> bool:
        analysis_id = (analysis_id or "").strip().strip("/").split("/")[-1]
        if not analysis_id or analysis_id in (".", ".."):
            return False
        analysis_dir = self.get_analysis_dir(analysis_id)
        if analysis_dir.is_dir():
            shutil.rmtree(analysis_dir, ignore_errors=True)
            return True
        return False
