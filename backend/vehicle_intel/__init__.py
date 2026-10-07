"""
PECHAAN 2.0 — Vehicle Intelligence (MVP): upload a video, detect vehicles
(standard pretrained YOLO11, COCO vehicle classes), track them across
frames with Ultralytics' built-in ByteTrack, and draw a stable per-vehicle
box color + a cosmetic dummy plate label for the whole clip. Real plate
detection/OCR, a second tracker, and target-vehicle follow are explicitly
not built yet — this is the first, minimal slice only.
"""
from .config import VehicleAnalysisConfig, load_config
from .service import VehicleAnalysisService, get_vehicle_analysis_service

__all__ = [
    "VehicleAnalysisConfig",
    "load_config",
    "VehicleAnalysisService",
    "get_vehicle_analysis_service",
]
