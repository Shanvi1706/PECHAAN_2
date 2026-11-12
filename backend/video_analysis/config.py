import os
import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional
import yaml


def _default_pose_weights() -> str:
    """Absolute, not relative — see _default_object_detector_model_path()'s
    docstring below for why a bare 'models/...' string is wrong here."""
    try:
        from ..config import POSE_ENGINES
        return POSE_ENGINES['yolov8m']['file']
    except Exception:
        return "models/yolov8m-pose.pt"


def _default_pose_weights_fallback() -> str:
    try:
        from ..config import POSE_ENGINES
        return POSE_ENGINES['yolov8n']['file']
    except Exception:
        return "models/yolov8n-pose.pt"


@dataclass
class ModelConfig:
    pose_weights: str = field(default_factory=_default_pose_weights)
    pose_weights_fallback: str = field(default_factory=_default_pose_weights_fallback)
    device: str = "auto"
    imgsz: int = 960
    imgsz_cpu: int = 640
    conf: float = 0.30
    iou: float = 0.50
    max_det: int = 50
    tracker: str = "bytetrack.yaml"


@dataclass
class PoseConfig:
    keypoint_confidence: float = 0.35
    min_valid_keypoints: int = 4


@dataclass
class SamplingConfig:
    analysis_fps: float = 10.0
    window_seconds: float = 3.0
    ema_alpha: float = 0.30


@dataclass
class MovementConfig:
    stationary_speed: float = 0.08    # body-heights / second
    walk_speed: float = 0.25          # body-heights / second
    low_activity_limb: float = 0.12   # torso-lengths / second


@dataclass
class PostureConfig:
    torso_upright_max_deg: float = 30.0
    torso_bending_max_deg: float = 65.0
    lying_aspect_ratio: float = 1.20
    sitting_knee_angle_max_deg: float = 120.0
    standing_knee_angle_min_deg: float = 150.0
    vote_window: int = 7
    min_dwell_seconds: float = 0.8


@dataclass
class GestureConfig:
    """Smoking / cigarette-pose ESTIMATE — a sustained hand-to-mouth gesture, not
    cigarette object detection. Approximate; for human review only."""
    smoking_enabled: bool = True
    wrist_head_dist_torsos: float = 0.55   # wrist→mouth distance / torso length
    elbow_angle_max_deg: float = 75.0      # elbow must be at least this bent
    body_speed_max: float = 0.12           # body-heights / second ceiling
    limb_speed_max: float = 0.30           # torso-lengths / second ceiling
    min_hold_fraction: float = 0.45        # frac of the vote window hand-at-mouth
    vote_window: int = 15
    min_dwell_seconds: float = 2.5
    min_event_seconds: float = 5.0
    merge_gap_seconds: float = 12.0


@dataclass
class WorkRuleConfig:
    """Universal working / not-working verdict (posture + movement, no job roles)."""
    work_body_speed_min: float = 0.04   # body-heights/s — "a little movement" = working
    work_limb_min: float = 0.06         # torso-lengths/s
    still_grace_seconds: float = 15.0   # a still sitter/stander stays 'working' this long


@dataclass
class StateMachineConfig:
    active_min_seconds: float = 0.7
    low_movement_seconds: float = 4.0
    idle_seconds: float = 12.0
    prolonged_idle_seconds: float = 40.0
    track_timeout_seconds: float = 2.0


@dataclass
class EventsConfig:
    min_event_seconds: float = 5.0
    merge_gap_seconds: float = 3.0
    snapshot_on: List[str] = field(default_factory=lambda: ["IDLE", "PROLONGED_IDLE", "LYING", "SMOKING"])


@dataclass
class HandObjectConfig:
    """LEVEL 4: 100DOH hand/object detection, off by default — mirrors
    HAND_OBJECT_ENABLED/HAND_OBJECT_INTERVAL in backend/config.py (this file
    is otherwise self-contained/YAML-driven, so the default is duplicated
    here rather than imported, matching every other section's convention).

    LEVEL 5: contact_min_event_seconds/contact_merge_gap_seconds mirror
    CONTACT_MIN_EVENT_SECONDS/CONTACT_MERGE_GAP_SECONDS — the debounce
    tuning for ContactEventTracker."""
    enabled: bool = False
    interval_seconds: float = 1.0
    contact_min_event_seconds: float = 1.0
    contact_merge_gap_seconds: float = 2.0


def _default_object_detector_model_path() -> str:
    """Absolute, not relative — a relative "models/..." string resolves
    against the process's CWD at runtime, which silently breaks object
    detection (is_available() returns False, the cycle no-ops with no
    error logged) whenever this backend is started from anywhere other
    than the repo root. backend/config.py's own OBJECT_DETECTOR_MODEL_PATH
    already gets this right (derived from DOWNLOADABLE_MODEL_DIR); mirrored
    here rather than duplicated as a second literal that can drift out of
    sync."""
    try:
        from ..config import OBJECT_DETECTOR_MODEL_PATH
        return OBJECT_DETECTOR_MODEL_PATH
    except Exception:
        return "models/object_detector/yolov8n.pt"


@dataclass
class ObjectDetectorConfig:
    """LEVEL 6: pluggable YOLO-family object detector, off by default —
    mirrors OBJECT_DETECTOR_ENABLED/INTERVAL/MODEL_PATH/CONFIDENCE/
    ASSOCIATION_MAX_DISTANCE in backend/config.py (same literal-default
    convention as HandObjectConfig above). Runs on the full frame, not a
    worker crop — see object_detection_normalizer.py."""
    enabled: bool = False
    model_path: str = field(default_factory=_default_object_detector_model_path)
    interval_seconds: float = 1.0
    confidence: float = 0.4
    association_max_distance: float = 150.0


@dataclass
class MediaPipeLandmarkConfig:
    """MediaPipe Hand / Holistic Landmarker for uploaded videos.
    enabled=None (default) means "follow the global Settings → Pipeline
    toggle" (get_mp_hand_enabled / get_mp_holistic_enabled); a per-job
    enabled_stages['mp_hand'/'mp_holistic'] override still wins over both.
    Model paths come from backend/config.py (DOWNLOADABLE_MODEL_DIR)."""
    enabled: Optional[bool] = None
    interval_seconds: float = 0.2


@dataclass
class OutputConfig:
    root: str = "storage/analyses"
    write_annotated_video: bool = True
    annotated_codec: str = "mp4v"
    save_snapshots: bool = True
    timeline_csv: bool = True
    max_concurrent_jobs: int = 1
    max_upload_bytes: int = 2147483648  # 2 GB


@dataclass
class VideoAnalysisConfig:
    model: ModelConfig = field(default_factory=ModelConfig)
    pose: PoseConfig = field(default_factory=PoseConfig)
    sampling: SamplingConfig = field(default_factory=SamplingConfig)
    movement: MovementConfig = field(default_factory=MovementConfig)
    posture: PostureConfig = field(default_factory=PostureConfig)
    gesture: GestureConfig = field(default_factory=GestureConfig)
    work: WorkRuleConfig = field(default_factory=WorkRuleConfig)
    state_machine: StateMachineConfig = field(default_factory=StateMachineConfig)
    events: EventsConfig = field(default_factory=EventsConfig)
    output: OutputConfig = field(default_factory=OutputConfig)
    hand_object: HandObjectConfig = field(default_factory=HandObjectConfig)
    object_detector: ObjectDetectorConfig = field(default_factory=ObjectDetectorConfig)
    mp_hand: MediaPipeLandmarkConfig = field(default_factory=MediaPipeLandmarkConfig)
    mp_holistic: MediaPipeLandmarkConfig = field(default_factory=MediaPipeLandmarkConfig)
    config_sha1: str = ""
    config_path: str = ""


def _find_config_file(explicit_path: Optional[str] = None) -> Path:
    if explicit_path and Path(explicit_path).is_file():
        return Path(explicit_path)

    # Search standard locations
    candidates = [
        Path("config/video_analysis.yaml"),
        Path(__file__).resolve().parent.parent.parent / "config" / "video_analysis.yaml",
        Path(__file__).resolve().parent.parent / "config" / "video_analysis.yaml",
    ]
    for c in candidates:
        if c.is_file():
            return c
    return Path("config/video_analysis.yaml")


def load_config(config_path: Optional[str] = None) -> VideoAnalysisConfig:
    target = _find_config_file(config_path)
    raw = {}
    config_sha1 = "default"
    if target.is_file():
        try:
            with open(target, "r", encoding="utf-8") as f:
                content = f.read()
                raw = yaml.safe_load(content) or {}
                config_sha1 = hashlib.sha1(content.encode("utf-8")).hexdigest()[:8]
        except Exception as e:
            raw = {}

    model_dict = raw.get("model", {})
    pose_dict = raw.get("pose", {})
    sampling_dict = raw.get("sampling", {})
    movement_dict = raw.get("movement", {})
    posture_dict = raw.get("posture", {})
    gesture_dict = raw.get("gesture", {})
    work_dict = raw.get("work", {})
    state_dict = raw.get("state_machine", {})
    events_dict = raw.get("events", {})
    output_dict = raw.get("output", {})
    hand_object_dict = raw.get("hand_object", {})
    object_detector_dict = raw.get("object_detector", {})
    mp_hand_dict = raw.get("mp_hand", {}) or {}
    mp_holistic_dict = raw.get("mp_holistic", {}) or {}

    return VideoAnalysisConfig(
        model=ModelConfig(**{k: v for k, v in model_dict.items() if hasattr(ModelConfig, k)}),
        pose=PoseConfig(**{k: v for k, v in pose_dict.items() if hasattr(PoseConfig, k)}),
        sampling=SamplingConfig(**{k: v for k, v in sampling_dict.items() if hasattr(SamplingConfig, k)}),
        movement=MovementConfig(**{k: v for k, v in movement_dict.items() if hasattr(MovementConfig, k)}),
        posture=PostureConfig(**{k: v for k, v in posture_dict.items() if hasattr(PostureConfig, k)}),
        gesture=GestureConfig(**{k: v for k, v in gesture_dict.items() if hasattr(GestureConfig, k)}),
        work=WorkRuleConfig(**{k: v for k, v in work_dict.items() if hasattr(WorkRuleConfig, k)}),
        state_machine=StateMachineConfig(**{k: v for k, v in state_dict.items() if hasattr(StateMachineConfig, k)}),
        events=EventsConfig(**{k: v for k, v in events_dict.items() if hasattr(EventsConfig, k)}),
        output=OutputConfig(**{k: v for k, v in output_dict.items() if hasattr(OutputConfig, k)}),
        hand_object=HandObjectConfig(**{k: v for k, v in hand_object_dict.items() if hasattr(HandObjectConfig, k)}),
        object_detector=ObjectDetectorConfig(**{k: v for k, v in object_detector_dict.items() if k in ObjectDetectorConfig.__dataclass_fields__}),
        mp_hand=MediaPipeLandmarkConfig(**{k: v for k, v in mp_hand_dict.items() if k in MediaPipeLandmarkConfig.__dataclass_fields__}),
        mp_holistic=MediaPipeLandmarkConfig(**{k: v for k, v in mp_holistic_dict.items() if k in MediaPipeLandmarkConfig.__dataclass_fields__}),
        config_sha1=config_sha1,
        config_path=str(target),
    )
