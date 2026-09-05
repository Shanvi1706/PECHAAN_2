import datetime
import json
import os
import shutil
from pathlib import Path
from typing import Dict, List, Optional, Any

from .config import VideoAnalysisConfig


class JobStore:
    """
    Filesystem-backed registry for video analysis jobs.
    Manages storage/analyses/<analysis_id>/ and meta.json.
    """

    def __init__(self, config: VideoAnalysisConfig):
        self.config = config
        self.storage_root = Path(config.output.root)
        self.storage_root.mkdir(parents=True, exist_ok=True)

    def get_analysis_dir(self, analysis_id: str) -> Path:
        return self.storage_root / analysis_id

    def create_job(
        self,
        analysis_id: str,
        source_filename: str,
    ) -> Path:
        analysis_dir = self.get_analysis_dir(analysis_id)
        input_dir = analysis_dir / "input"
        output_dir = analysis_dir / "output"
        data_dir = analysis_dir / "data"
        snapshots_dir = analysis_dir / "snapshots"
        report_dir = analysis_dir / "report"

        for d in (input_dir, output_dir, data_dir, snapshots_dir, report_dir):
            d.mkdir(parents=True, exist_ok=True)

        meta = {
            "analysis_id": analysis_id,
            "source_filename": source_filename,
            "status": "QUEUED",
            "stage": "Job queued",
            "progress": 0.0,
            "frames_done": 0,
            "frames_total": 0,
            "eta_seconds": None,
            "started_at": datetime.datetime.now().isoformat(),
            "finished_at": None,
            "error": None,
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
            if folder.is_dir():
                meta = self.get_meta(folder.name)
                if meta:
                    # Also try to attach headline numbers from summary.json if completed
                    summary_path = folder / "data" / "summary.json"
                    if summary_path.is_file():
                        try:
                            with open(summary_path, "r", encoding="utf-8") as f:
                                summary = json.load(f)
                                meta["summary"] = {
                                    "duration_seconds": summary.get("duration_seconds"),
                                    "unique_persons": summary.get("unique_persons"),
                                    "activity_rate": summary.get("aggregate", {}).get("activity_rate"),
                                }
                        except Exception:
                            pass
                    jobs.append(meta)

        # Sort newest first (by started_at)
        jobs.sort(key=lambda j: j.get("started_at", ""), reverse=True)
        return jobs

    def delete_job(self, analysis_id: str) -> bool:
        analysis_dir = self.get_analysis_dir(analysis_id)
        if analysis_dir.is_dir():
            shutil.rmtree(analysis_dir, ignore_errors=True)
            return True
        return False
