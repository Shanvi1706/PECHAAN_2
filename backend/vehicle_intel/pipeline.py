"""
VehicleAnalysisPipeline — MVP: standard pretrained YOLO11 (COCO vehicle
classes) + Ultralytics' own built-in ByteTrack, via model.track(), which
returns a persistent track id per box directly — no manual BYTETracker
wiring needed (unlike backend/services/byte_face_tracker.py, which only
hand-wires BYTETracker because faces aren't YOLO detections in the first
place). Each detected vehicle gets a stable color + a cosmetic "dummy"
plate label for the whole video (TrackStyleRegistry, color_registry.py) —
real plate detection/OCR is explicitly out of scope for this round (see
the Vehicle Intelligence plan's roadmap section).
"""
import logging
from pathlib import Path
from typing import Callable, Optional

import cv2

from .color_registry import TrackStyleRegistry
from .config import VehicleAnalysisConfig

logger = logging.getLogger("pechaan.vehicle_intel.pipeline")

# COCO class id -> short label, for the on-box caption. Matches
# VehicleAnalysisConfig.vehicle_classes' own [2, 3, 5, 7] default.
_CLASS_LABELS = {2: "Car", 3: "Motorcycle", 5: "Bus", 7: "Truck"}

ProgressCallback = Callable[[float, str, int, int], None]


def _resolve_device() -> str:
    """Mirrors video_analysis/detector.py's MultiPersonPoseDetector —
    same RuntimeManager-driven device pick (mps on this machine), not a
    second, independently-drifting copy of that logic."""
    try:
        from ..services.runtime_service import get_runtime_manager
        return get_runtime_manager().get_torch_device()
    except Exception:
        return "cpu"


class VehicleAnalysisPipeline:
    def __init__(self, config: VehicleAnalysisConfig, analysis_id: str,
                 video_input_path: Path, analysis_dir: Path,
                 confidence: Optional[float] = None):
        self.config = config
        self.analysis_id = analysis_id
        self.video_input_path = Path(video_input_path)
        self.analysis_dir = Path(analysis_dir)
        self.output_dir = self.analysis_dir / "output"
        self.annotated_video_path = self.output_dir / "annotated.mp4"
        # Per-job override of config.confidence — None inherits the
        # config default. Hard-to-detect footage (e.g. nadir drone/aerial
        # shots, confirmed via direct testing to score real cars as low as
        # 0.06-0.2 confidence) often needs pushing this well below the
        # default to see any boxes at all.
        self.confidence = confidence if confidence is not None else config.confidence

    def _load_model(self):
        """A fresh YOLO instance per job (not a process-wide singleton):
        Ultralytics' track(persist=True) keeps tracker state ON the model
        object across calls, which is exactly what's wanted WITHIN one
        job's frames — but a shared singleton reused across DIFFERENT
        jobs would leak one video's track ids/state into the next one's
        first frames. A fresh instance per job sidesteps that entirely;
        yolo11n is small enough (~5MB) that reloading it once per job is
        not a meaningful cost. Auto-downloads to self.config.model_path
        on first use if not already present, same as any standard
        ultralytics checkpoint name/path."""
        from ultralytics import YOLO

        model = YOLO(self.config.model_path)
        device = _resolve_device()
        try:
            if device != "cpu":
                model.to(device)
        except Exception as e:
            logger.warning("Could not move vehicle model to %s: %s", device, e)
        return model

    def run(self, progress_callback: Optional[ProgressCallback] = None,
            is_cancelled: Optional[Callable[[], bool]] = None) -> dict:
        model = self._load_model()
        registry = TrackStyleRegistry()

        cap = cv2.VideoCapture(str(self.video_input_path))
        if not cap.isOpened():
            raise RuntimeError(f"Could not open video: {self.video_input_path}")

        writer = None
        try:
            width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            source_fps = float(cap.get(cv2.CAP_PROP_FPS) or 25.0)
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 1

            fourcc_codes = [self.config.annotated_codec, "avc1", "mp4v", "XVID"]
            for code in fourcc_codes:
                try:
                    fourcc = cv2.VideoWriter_fourcc(*code)
                    candidate = cv2.VideoWriter(str(self.annotated_video_path), fourcc, source_fps, (width, height))
                    if candidate.isOpened():
                        writer = candidate
                        logger.info("Vehicle analysis %s: VideoWriter opened with codec %s", self.analysis_id, code)
                        break
                except Exception:
                    writer = None
            if writer is None:
                raise RuntimeError("Could not open an output VideoWriter with any known codec")

            frames_done = 0
            while True:
                if is_cancelled is not None and is_cancelled():
                    raise InterruptedError("cancelled")
                ok, frame = cap.read()
                if not ok:
                    break

                results = model.track(
                    frame, persist=True, tracker=self.config.tracker,
                    classes=self.config.vehicle_classes, conf=self.confidence,
                    imgsz=self.config.imgsz, verbose=False,
                )
                self._annotate_frame(frame, results, registry)
                writer.write(frame)

                frames_done += 1
                if progress_callback is not None and (frames_done % 5 == 0 or frames_done == total_frames):
                    progress_callback(min(0.99, frames_done / total_frames), "Processing video", frames_done, total_frames)

            if progress_callback is not None:
                progress_callback(1.0, "Finalizing", frames_done, total_frames)

            return {"vehicle_count": len(registry.seen_track_ids())}
        finally:
            cap.release()
            if writer is not None:
                writer.release()

    def _annotate_frame(self, frame, results, registry: TrackStyleRegistry) -> None:
        if not results:
            return
        boxes = results[0].boxes
        if boxes is None or boxes.id is None:
            return  # no track ids assigned yet (e.g. very first frame(s))

        xyxy = boxes.xyxy.cpu().numpy()
        track_ids = boxes.id.int().cpu().tolist()
        classes = boxes.cls.int().cpu().tolist()

        for (x1, y1, x2, y2), track_id, cls in zip(xyxy, track_ids, classes):
            x1, y1, x2, y2 = int(x1), int(y1), int(x2), int(y2)
            color, plate_text = registry.get(track_id)
            label = f"{_CLASS_LABELS.get(cls, 'Vehicle')} #{track_id}"

            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)

            (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 2)
            cv2.rectangle(frame, (x1, max(0, y1 - th - 10)), (x1 + tw + 10, y1), color, -1)
            cv2.putText(frame, label, (x1 + 5, y1 - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2, cv2.LINE_AA)

            # Small dummy plate strip near the bottom of the box — cosmetic
            # placeholder only, see this module's docstring.
            (pw, ph), _ = cv2.getTextSize(plate_text, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
            plate_y2 = min(frame.shape[0], y2)
            plate_y1 = max(0, plate_y2 - ph - 10)
            cv2.rectangle(frame, (x1, plate_y1), (min(frame.shape[1], x1 + pw + 10), plate_y2), (255, 255, 255), -1)
            cv2.putText(frame, plate_text, (x1 + 5, plate_y2 - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (20, 20, 20), 1, cv2.LINE_AA)
