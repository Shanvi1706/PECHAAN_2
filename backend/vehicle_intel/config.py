"""
Vehicle Intelligence — MVP config.

Deliberately a plain dataclass with hardcoded defaults, not a YAML-driven
config like video_analysis/config.py's VideoAnalysisConfig — this feature
has exactly one model/tracker combination for now (no per-stage toggles,
no per-backend overrides), so there is nothing yet that benefits from an
on-disk config file. Add one later if/when a second tracker or real plate
OCR lands (see the plan's "Explicit roadmap" section).
"""
from dataclasses import dataclass, field
from pathlib import Path
from typing import List


def _default_model_path() -> str:
    """Absolute, not relative — a bare 'models/yolo11n.pt' string resolves
    against the process's CWD at runtime, which breaks the moment this
    backend isn't launched from the repo root (see the identical fix in
    video_analysis/config.py). Downloadable from Settings → Models
    ('vehicle-yolo11n' in services/model_catalog.py) if missing."""
    try:
        from ..config import DOWNLOADABLE_MODEL_DIR
        return str(DOWNLOADABLE_MODEL_DIR / 'yolo11n.pt')
    except Exception:
        return "models/yolo11n.pt"


@dataclass
class VehicleAnalysisConfig:
    storage_root: str = "storage/vehicle_analyses"
    model_path: str = field(default_factory=_default_model_path)
    # COCO class indices: 2=car, 3=motorcycle, 5=bus, 7=truck.
    vehicle_classes: List[int] = field(default_factory=lambda: [2, 3, 5, 7])
    # 0.35 (the original default) measurably under-detects: on real aerial/
    # drone footage (cars seen from directly overhead — far outside what
    # COCO's mostly ground-level training images look like), confirmed via
    # direct model.predict() probing that correctly-classified "car" boxes
    # only ever reach ~0.06-0.2 confidence, never close to 0.35. 0.15 is a
    # measured compromise: low enough to catch those, high enough that
    # ordinary ground-level footage (routinely 0.5-0.9 confidence) isn't
    # flooded with noise. Overridable per-upload (see router.py).
    confidence: float = 0.15
    # Ultralytics' own default (640) downsamples a 1920x1080 frame enough
    # that a small/distant car's confidence roughly halves — confirmed:
    # the same aerial frame scored 0.06 at imgsz=640 vs 0.195 at imgsz=1088
    # (must be a multiple of 32; 1088 was the best of {640,800,960,1088,
    # 1280,1920} tested — larger sizes hurt yolo11n rather than helping).
    imgsz: int = 1088
    # Custom tracker config (this package's own bytetrack_lenient.yaml),
    # not Ultralytics' stock bytetrack.yaml: the stock config's
    # new_track_thresh (0.25) was confirmed, via direct testing, to
    # silently discard every detection on hard footage — model.track()
    # returned boxes.id=None for the whole frame even when YOLO correctly
    # found a real car at ~0.19 confidence, because ByteTrack itself
    # declined to confirm anything below its own 0.25 floor. See that
    # file's own comment for the full explanation.
    tracker: str = str(Path(__file__).resolve().parent / "bytetrack_lenient.yaml")
    # avc1 (real H.264, confirmed via ffprobe on this machine) MUST come
    # before mp4v: cv2.VideoWriter's isOpened() returns True for mp4v too,
    # but that fourcc actually writes MPEG-4 Part 2 — a codec Chrome's
    # HTML5 <video> cannot decode at all (DEMUXER_ERROR_NO_SUPPORTED_
    # STREAMS), so a naive "first one that opens" fallback silently
    # produces an undownloadable-looking-but-unplayable result video.
    annotated_codec: str = "avc1"
    max_concurrent_jobs: int = 1
    max_upload_bytes: int = 2147483648  # 2 GB, same ceiling as video_analysis


def load_config() -> VehicleAnalysisConfig:
    return VehicleAnalysisConfig()
