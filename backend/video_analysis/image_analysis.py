"""
Synchronous single-image analysis (ad-hoc, post-LEVEL 16) — "test a single
image" on the Video Analysis page. Deliberately separate from
VideoAnalysisPipeline/VideoAnalysisService's job queue: a single image has
none of that pipeline's genuinely video-specific concerns (frame-rate
timelines, annotated-MP4 output, background job lifecycle), so this module
runs the same underlying adapters/normalizers once, synchronously, and
returns a result immediately — no job queue, no polling.

Reuses, never reimplements: MultiPersonPoseDetector (pose), 100DOH's
HandObjectDetectorAdapter + hand_object_normalizer (hand/object contact),
ObjectDetectorAdapter + object_detection_normalizer (industrial objects),
named_object_registry (naming). No new model code.

A single-frame call has no ByteTrack continuity to offer, so pose here is
honestly just "person bounding boxes + keypoints for this frame" — not the
full posture/state-machine classification the video pipeline computes over
time (that needs TrackManager's dt-based history, which a single frame
cannot provide).
"""
import base64
import logging
import threading
from typing import Any, Dict, List, Optional

import cv2
import numpy as np

from .config import load_config, VideoAnalysisConfig
from .detector import MultiPersonPoseDetector
from .box_draw import BOX_COLORS, draw_box
from ..services.adapters.hand_object_detector import HandObjectDetectorAdapter, is_available as hand_object_available
from ..services.hand_object_normalizer import normalize as normalize_hand_object
from ..services.adapters.open_vocab_detector import (
    get_active_detectors_with_keys, get_detectors_with_keys, DETECTOR_BACKEND_INFO,
)
from ..services.object_detection_normalizer import normalize as normalize_objects
from ..services import named_object_registry
from ..config import get_object_naming_enabled, get_object_detector_confidence, get_effective_detection_prompts

logger = logging.getLogger("pechaan.video_analysis.image_analysis")

_detector_lock = threading.Lock()
_pose_detector: Optional[MultiPersonPoseDetector] = None
_pose_detector_config: Optional[VideoAnalysisConfig] = None


def _get_pose_detector(config: VideoAnalysisConfig) -> MultiPersonPoseDetector:
    """Lazy, process-wide singleton — reused across analyze_image() calls
    so repeated "quick single-frame model testing" doesn't reload the YOLO
    pose model every request. Mirrors every other adapter's .get() shape,
    just module-level here since MultiPersonPoseDetector isn't already a
    singleton class."""
    global _pose_detector, _pose_detector_config
    with _detector_lock:
        if _pose_detector is None or _pose_detector_config is not config:
            _pose_detector = MultiPersonPoseDetector(config)
            _pose_detector_config = config
        return _pose_detector


def analyze_image(
    frame_bgr: np.ndarray, enabled_stages: Dict[str, bool],
    detector_backends: Optional[List[str]] = None,
    detector_confidence: Optional[float] = None,
) -> Dict[str, Any]:
    """Runs the selected stages once on one image. `enabled_stages` keys:
    "pose", "hand_object", "object_detector" — missing keys default False
    (explicit opt-in, unlike the video job path's config-driven default,
    since there's no existing config default for "should a one-off image
    test run this stage").

    Phase H: the object-detector stage now runs the SAME multi-backend
    open-vocabulary system the offline video pipeline uses (previously a
    separate, older single fixed-model adapter that knew nothing about
    Settings' Detection Models toggles). `detector_backends`, when given,
    overrides which backend(s) run for this call only — same per-job
    override the video pipeline supports; None inherits whatever's active
    in Settings. Since a still image is one frame, every backend's
    detections land in the SAME annotated image/JSON (each one tagged with
    `detected_by`, and its box label naming which model found it) rather
    than separate per-backend outputs.

    Phase J: `detector_confidence`, when given, overrides the confidence
    threshold for this call only (None inherits the global Settings
    value) — real footage often needs a much lower threshold than the
    default to find anything with these zero-shot backends."""
    config = load_config()
    annotated = frame_bgr.copy()

    pose_detections: List[Dict[str, Any]] = []
    hand_object_detections: List[Dict[str, Any]] = []
    object_detections: List[Dict[str, Any]] = []

    run_pose = bool(enabled_stages.get("pose"))
    run_hand_object = bool(enabled_stages.get("hand_object"))
    run_object_detector = bool(enabled_stages.get("object_detector"))

    if run_pose:
        try:
            detector = _get_pose_detector(config)
            raw_people = detector.track(frame_bgr, persist=False)
            for p in raw_people:
                pose_detections.append({
                    "track_id": p["track_id"],
                    "bbox": [round(float(c), 2) for c in p["bbox"]],
                    "confidence": round(float(p["conf"]), 3),
                })
                draw_box(annotated, p["bbox"], BOX_COLORS["pose"], f"person {p['conf']:.2f}")
        except Exception as e:
            logger.warning("analyze_image pose stage error: %s", e)

    if run_hand_object:
        try:
            if hand_object_available():
                hd = HandObjectDetectorAdapter.get().detect(frame_bgr)
                records = normalize_hand_object(
                    hd, worker_track_id=None, crop_origin=(0, 0), camera_id=None, timestamp=0.0,
                )
                for rec in records:
                    hand_object_detections.append(rec.to_dict())
                    label = f"{rec.side} hand · {rec.contact_state}"
                    draw_box(annotated, rec.bbox, BOX_COLORS["hand"], label)
                    if rec.object_bbox:
                        draw_box(annotated, rec.object_bbox, BOX_COLORS["hand"], "held object")
        except Exception as e:
            logger.warning("analyze_image hand_object stage error: %s", e)

    if run_object_detector:
        try:
            active_pairs = (
                get_detectors_with_keys(detector_backends) if detector_backends is not None
                else get_active_detectors_with_keys()
            )
            if active_pairs:
                prompts = get_effective_detection_prompts()
                confidence = (detector_confidence if detector_confidence is not None
                             else get_object_detector_confidence())
                all_records = []
                for backend_key, detector in active_pairs:
                    try:
                        raw = detector.detect(frame_bgr, prompts=prompts, confidence=confidence)
                    except Exception as model_exc:
                        logger.warning("analyze_image object_detector stage: %s failed: %s", backend_key, model_exc)
                        continue
                    backend_records = normalize_objects(raw, camera_id=None, timestamp=0.0, exclude_classes={'person'})
                    for r in backend_records:
                        r.detected_by = [backend_key]
                    all_records.extend(backend_records)

                if get_object_naming_enabled():
                    named_object_registry.annotate_objects(all_records, frame_bgr)

                for rec in all_records:
                    object_detections.append(rec.to_dict())
                    backend_key = (rec.detected_by or [None])[0]
                    backend_name = DETECTOR_BACKEND_INFO.get(backend_key, {}).get('name', backend_key or '?')
                    label = rec.matched_name or rec.class_label
                    color = BOX_COLORS["named"] if rec.matched_name else BOX_COLORS["object"]
                    draw_box(annotated, rec.bbox, color, f"{label} {rec.confidence:.2f} ({backend_name})")
        except Exception as e:
            logger.warning("analyze_image object_detector stage error: %s", e)

    # MediaPipe Hand / Holistic Landmarker. A missing key follows the global
    # Settings → Pipeline toggle, so the Settings switch governs images too.
    from ..services.adapters import mediapipe_landmarkers as mp_landmarks
    from ..config import get_mp_hand_enabled, get_mp_holistic_enabled
    mp_hands: List[Dict[str, Any]] = []
    mp_holistic: Dict[str, Any] = {}
    run_mp_hand = bool(enabled_stages.get("mp_hand", get_mp_hand_enabled()))
    run_mp_holistic = bool(enabled_stages.get("mp_holistic", get_mp_holistic_enabled()))
    if run_mp_holistic and mp_landmarks.holistic_available():
        try:
            mp_holistic = mp_landmarks.HolisticLandmarkerAdapter.get().detect(frame_bgr)
            mp_landmarks.draw_holistic(annotated, mp_holistic)
        except Exception as e:
            logger.warning("analyze_image mp_holistic stage error: %s", e)
    if run_mp_hand and mp_landmarks.hand_available():
        try:
            mp_hands = mp_landmarks.HandLandmarkerAdapter.get().detect(frame_bgr)
            mp_landmarks.draw_hands(annotated, mp_hands)
        except Exception as e:
            logger.warning("analyze_image mp_hand stage error: %s", e)

    ok, buf = cv2.imencode(".png", annotated)
    annotated_b64 = base64.b64encode(buf.tobytes()).decode("ascii") if ok else None

    return {
        "annotated_image_b64": annotated_b64,
        "pose_detections": pose_detections,
        "hand_object_detections": hand_object_detections,
        "object_detections": object_detections,
        "mp_hands": mp_hands,
        "mp_holistic": mp_landmarks.summarize_holistic(mp_holistic) if mp_holistic else None,
    }
