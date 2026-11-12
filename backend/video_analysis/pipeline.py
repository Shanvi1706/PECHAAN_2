import logging
import os
import time
from collections import deque
from pathlib import Path
from typing import Callable, Optional, Dict, Any, List, Tuple
import cv2
import numpy as np

from .config import VideoAnalysisConfig
from .detector import MultiPersonPoseDetector
from .events import EventManager
from .renderer import VideoOverlayRenderer
from .track import TrackManager, PersonTrack
from .writer import ArtifactWriter
from ..services.adapters.hand_object_detector import HandObjectDetectorAdapter, is_available as hand_object_available
from ..services.hand_object_normalizer import normalize as normalize_hand_object
from ..services.contact_event_tracker import ContactEventTracker
from ..services.adapters.open_vocab_detector import (
    get_active_detectors_with_keys, get_detectors_with_keys, DETECTOR_BACKEND_INFO,
)
from ..services.object_detection_normalizer import normalize as normalize_objects, associate as associate_objects
from ..services.station_geometry import bbox_bottom_center
from ..services.station_registry import get_stations as get_cached_stations
from ..services.station_context import StationDwellTracker, compute_worker_station_context
from ..services.interaction_tracker import InteractionTracker, classify_work_zone_state
from ..services.feature_fusion import HandMotionTracker, compute_feature_vector
from ..services import feature_cache
from ..services.factory_state_engine import classify as classify_factory_state, FactoryStateTracker
from ..services.factory_state_smoother import FactoryStateSmoother
from ..services.factory_analytics import compute_analytics_snapshot
from ..services import named_object_registry
from ..services.adapters import mediapipe_landmarkers as mp_landmarks
from ..config import (
    get_object_naming_enabled, get_object_naming_interval, get_object_detector_confidence,
    get_effective_detection_prompts,
)

logger = logging.getLogger("pechaan.video_analysis.pipeline")


class VideoAnalysisPipeline:
    """
    Complete video analysis pipeline orchestrator.
    Handles video decoding, stride sampling, multi-person pose tracking,
    feature extraction, posture classification, state machine updating,
    OpenCV video rendering, snapshot capture, and artifact generation.
    """

    def __init__(
        self,
        config: VideoAnalysisConfig,
        analysis_id: str,
        video_input_path: Path,
        analysis_dir: Path,
        enabled_stages: Optional[Dict[str, bool]] = None,
        detector_backends: Optional[List[str]] = None,
        detector_confidence: Optional[float] = None,
    ):
        self.config = config
        self.analysis_id = analysis_id
        self.video_input_path = video_input_path
        self.analysis_dir = analysis_dir
        # Ad-hoc, post-LEVEL 16: per-job stage selection from the Video
        # Analysis upload page. None (the default — every existing caller)
        # reproduces exactly today's behavior: each stage's own
        # config.hand_object.enabled/config.object_detector.enabled decides.
        # When present, a key's value overrides that stage's enabled-ness
        # for this job only. See _stage_enabled().
        self.enabled_stages = enabled_stages or {}
        # Phase H: per-job detector-backend override — lets a specific
        # upload/re-run pick e.g. just YOLO-World, instead of always
        # inheriting whatever's active in Settings. None (the default —
        # every existing caller) reproduces exactly today's behavior: the
        # global active_detector_backends snapshot, taken in run() below.
        self.detector_backends = detector_backends
        # Phase J: per-job confidence override — real footage often needs a
        # confidence well below the global default to find anything with
        # these zero-shot backends (confirmed empirically: Grounding DINO
        # found real objects at 0.33-0.4, YOLO-World needed ~0.05 on the
        # same image). None (the default) reproduces today's behavior:
        # config.get_object_detector_confidence()'s global value.
        self.detector_confidence = detector_confidence
        # Ad-hoc, post-LEVEL 16: named-object re-identification — same
        # interval-gating convention as every other optional stage.
        self._object_naming_last_run = 0.0

        self.output_dir = analysis_dir / "output"
        self.snapshots_dir = analysis_dir / "snapshots"
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.snapshots_dir.mkdir(parents=True, exist_ok=True)

        self.annotated_video_path = self.output_dir / "annotated.mp4"
        # Second output video — object detections only (boxes + names), no
        # pose/skeleton overlay, so it cleanly complements the body/pose
        # video above instead of duplicating it.
        self.object_video_path = self.output_dir / "objects.mp4"

        self.detector = MultiPersonPoseDetector(config)
        self.track_manager = TrackManager(config)
        self.event_manager = EventManager(config, self.snapshots_dir)
        self.renderer = VideoOverlayRenderer(keypoint_conf=config.pose.keypoint_confidence)
        self.writer = ArtifactWriter(analysis_dir, config)

        # LEVEL 4: normalized 100DOH records, accumulated across the whole
        # run and written once via write_all() (same pattern as tracks/events
        # — see _run_hand_object_cycle).
        self._hand_object_records: List[Dict[str, Any]] = []
        self._hand_object_last_run = 0.0
        self._hand_object_worker_cursor = 0
        # LEVEL 5: hot/cold scheduling + temporal contact-event tracker,
        # finalized once at the end of run() (see finalize()'s call site).
        self._hand_object_hot_cursor = 0
        self._hand_object_tick_parity = 0
        self._contact_tracker = ContactEventTracker(
            source='offline',
            min_event_seconds=config.hand_object.contact_min_event_seconds,
            merge_gap_seconds=config.hand_object.contact_merge_gap_seconds,
        )
        # LEVEL 6: full-frame object detector — independent gating/interval
        # from the hand/object cycle above; no per-worker crop or round-robin.
        self._object_detection_records: List[Dict[str, Any]] = []
        self._object_detector_last_run = 0.0
        # Most recent hand/object cycle's records only (not the full
        # accumulated history in self._hand_object_records) — used for
        # object-to-hand association; may be a tick or two stale, same
        # approximation CameraSource makes live.
        self._latest_hand_object_records: List[Dict[str, Any]] = []
        self._latest_object_detection_records: List[Dict[str, Any]] = []
        # Phase D: per-backend breakdown, kept SEPARATE (unlike the live
        # cycle's Phase C, which merges) since the point here is comparing
        # what each active model caught — own JSON, own annotated video,
        # own tab per backend. self._object_detection_records above stays
        # the PRIMARY (first active) backend's records only, for exact
        # byte-identical output on today's common single-backend job.
        self._object_detection_records_by_backend: Dict[str, List[Dict[str, Any]]] = {}
        self._latest_object_detection_records_by_backend: Dict[str, List[Dict[str, Any]]] = {}
        self._active_detector_pairs: list = []  # [(key, instance), ...], snapshotted once in run()
        self._objects_writers: Dict[str, Any] = {}  # backend_key -> cv2.VideoWriter
        self._objects_video_paths: Dict[str, Path] = {}  # backend_key -> Path
        # LEVEL 7: station/zone/machine context — cheap, no interval gating,
        # computed every analysed frame. Empty station list (the default,
        # no config/stations.yaml) makes this a correct, cheap no-op.
        self._station_dwell_tracker = StationDwellTracker()
        self.latest_station_context: List[Dict[str, Any]] = []
        # Phase 3: machine-zone tool interaction flagging — mirrors
        # CameraSource._interaction_tracker's construction exactly.
        self._interaction_tracker = InteractionTracker(source='offline')
        # Phase 4: simple WORKING/IDLE/WAITING taxonomy — mirrors
        # CameraSource's separate smoother instance/history exactly.
        self._work_zone_state_smoother = FactoryStateSmoother()
        self.latest_work_zone_state: List[Dict[str, Any]] = []
        self._work_zone_state_interval_history: deque = deque(maxlen=500)
        # LEVEL 8: feature fusion — same shape as CameraSource's, keyed in
        # the global feature_cache by this job's own analysis_id rather
        # than None, so two concurrent offline jobs' same-numbered worker
        # tracks never collide in that shared, cross-instance cache.
        self._hand_motion_tracker = HandMotionTracker()
        self.latest_feature_vectors: List[Dict[str, Any]] = []
        self._latest_feature_vector_objs: list = []
        # LEVEL 9: factory activity state — same shape as CameraSource's,
        # additive alongside the existing work_rule working/idle verdict
        # (state_machine.py), not a replacement.
        self._factory_state_tracker = FactoryStateTracker()
        self.latest_factory_state: List[Dict[str, Any]] = []
        # LEVEL 10: temporal smoothing over the raw signal above — a
        # second, additive output. latest_factory_state stays exactly as
        # Level 9 left it.
        self._factory_state_smoother = FactoryStateSmoother()
        self.latest_factory_state_smoothed: List[Dict[str, Any]] = []
        # LEVEL 11: analytics — bounded histories of closed intervals,
        # mirrors CameraSource's. Bounded per the project's "every queue
        # must be bounded" rule; real persistence is Level 14's job.
        self._factory_state_interval_history: deque = deque(maxlen=500)
        self._station_visit_history: deque = deque(maxlen=500)
        self.latest_analytics: Dict[str, Any] = {}
        # MediaPipe Hand / Holistic Landmarker — per-sample records written
        # to mp_hands.json / mp_holistic.json; latest kept for overlay.
        self._mp_hand_records: List[Dict[str, Any]] = []
        self._mp_holistic_records: List[Dict[str, Any]] = []
        self._mp_hand_last_run = -1e9
        self._mp_holistic_last_run = -1e9
        self._latest_mp_hands: List[Dict[str, Any]] = []
        self._latest_mp_holistic: Dict[str, Any] = {}

    def run(
        self,
        progress_callback: Optional[Callable[[float, str, int, int, Optional[float]], None]] = None,
        is_cancelled: Optional[Callable[[], bool]] = None,
    ) -> Dict[str, Any]:
        """
        Executes the full pipeline on the input video.
        """
        start_time = time.time()
        logger.info("Starting video analysis pipeline for %s (ID: %s)", self.video_input_path.name, self.analysis_id)

        if not self.video_input_path.is_file():
            raise FileNotFoundError(f"Input video not found: {self.video_input_path}")

        cap = cv2.VideoCapture(str(self.video_input_path))
        if not cap.isOpened():
            raise ValueError(f"Could not open video file: {self.video_input_path}")

        # Phase D: snapshot which open-vocab backends are active ONCE, at
        # job start — not re-read mid-job, since Settings could change
        # while a long job runs (unlike the live cycle, which intentionally
        # re-reads every tick). Unlike the live cycle (Phase C,
        # get_active_live_detectors — fast models only), this is the
        # UNFILTERED set: Grounding DINO is included here since offline
        # speed doesn't matter. Empty when this job's object-detector stage
        # is disabled (per-job override or config default) — no point
        # snapshotting/writing a backend list for a stage that won't run.
        # Written immediately so even a job cancelled partway through still
        # records which backends it ran.
        if self._stage_enabled("object_detector", self.config.object_detector.enabled):
            self._active_detector_pairs = (
                get_detectors_with_keys(self.detector_backends) if self.detector_backends is not None
                else get_active_detectors_with_keys()
            )
        primary_key = self._active_detector_pairs[0][0] if self._active_detector_pairs else None
        if self._active_detector_pairs:
            self.writer.write_detector_backends([
                {
                    "key": key,
                    "name": DETECTOR_BACKEND_INFO.get(key, {}).get("name", key),
                    "primary": key == primary_key,
                }
                for key, _ in self._active_detector_pairs
            ])

        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        source_fps = float(cap.get(cv2.CAP_PROP_FPS) or 25.0)
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if total_frames <= 0:
            total_frames = 1
        duration_s = total_frames / source_fps if source_fps > 0 else 0.0

        analysis_fps = float(self.config.sampling.analysis_fps)
        stride = max(1, int(round(source_fps / analysis_fps)))

        # Initialize Video Writer for annotated video
        writer_obj = None
        if self.config.output.write_annotated_video:
            fourcc_codes = [self.config.output.annotated_codec, "avc1", "mp4v", "XVID"]
            for code in fourcc_codes:
                try:
                    fourcc = cv2.VideoWriter_fourcc(*code)
                    writer_obj = cv2.VideoWriter(
                        str(self.annotated_video_path),
                        fourcc,
                        source_fps,
                        (width, height),
                    )
                    if writer_obj.isOpened():
                        logger.info("VideoWriter opened with codec: %s", code)
                        break
                except Exception:
                    writer_obj = None

            # Second writer(s), same codec search, for the object-detection-
            # only video. Independent of whether object detection ends up
            # finding anything for this job — an empty/no-detections video
            # is still a valid, honest result, not an error (this predates
            # Phase D and must keep holding even with 0 active backends —
            # e.g. object detection disabled entirely for this job — so the
            # fallback below always opens at least the legacy path, blank
            # content and all, exactly like every job before this phase).
            # Phase D: one writer per active backend beyond that, proven
            # safe by this exact pattern already running two simultaneous
            # writers (pose + objects) against the same input decode — the
            # primary (first active) backend writes to the unchanged legacy
            # self.object_video_path (objects.mp4), every additional
            # backend gets its own objects_{key}.mp4, so a single-backend
            # (or zero-backend) job's output is byte-identical to before
            # this phase.
            writer_targets = (
                [(key, self.object_video_path if key == primary_key else self.output_dir / f"objects_{key}.mp4")
                 for key, _ in self._active_detector_pairs]
                or [(None, self.object_video_path)]
            )
            for key, video_path in writer_targets:
                self._objects_video_paths[key] = video_path
                for code in fourcc_codes:
                    try:
                        fourcc = cv2.VideoWriter_fourcc(*code)
                        candidate = cv2.VideoWriter(str(video_path), fourcc, source_fps, (width, height))
                        if candidate.isOpened():
                            self._objects_writers[key] = candidate
                            break
                    except Exception:
                        pass

        self.writer.open_timeline()

        frame_idx = 0
        analysed_frames_count = 0
        simultaneous_person_counts: List[int] = []
        current_active_tracks: List[PersonTrack] = []
        last_analysis_ts = 0.0

        if progress_callback:
            progress_callback(0.02, "Reading video & initializing", 0, total_frames, None)

        try:
            while True:
                if is_cancelled and is_cancelled():
                    logger.info("Video analysis cancelled for %s", self.analysis_id)
                    raise InterruptedError("Analysis cancelled by user")

                ret, frame = cap.read()
                if not ret:
                    break

                current_time_s = frame_idx / source_fps
                should_analyse = (frame_idx % stride == 0)

                if should_analyse:
                    dt = max(1e-4, current_time_s - last_analysis_ts) if last_analysis_ts > 0 else (1.0 / analysis_fps)
                    last_analysis_ts = current_time_s

                    # Run YOLO Multi-Person Pose & ByteTrack
                    detections = self.detector.track(frame, persist=True)

                    # Update Tracks
                    current_active_tracks = self.track_manager.update(
                        frame_idx=frame_idx,
                        timestamp=current_time_s,
                        detections=detections,
                        dt=dt,
                    )
                    analysed_frames_count += 1
                    simultaneous_person_counts.append(len(current_active_tracks))

                    # Update Events & Timeline
                    det_map = {d["track_id"]: d for d in detections}
                    for track in current_active_tracks:
                        d_info = det_map.get(track.track_id)
                        bbox = d_info["bbox"] if d_info else (track.bbox_history[-1][1] if track.bbox_history else [0,0,0,0])
                        det_conf = d_info["conf"] if d_info else 0.8

                        # Timeline row
                        self.writer.write_timeline_row(
                            frame_idx=frame_idx,
                            timestamp=current_time_s,
                            track=track,
                            bbox=bbox,
                            det_conf=det_conf,
                        )

                        # Event Manager update
                        self.event_manager.update_track(
                            track_id=track.track_id,
                            state=track.state,
                            posture=track.posture,
                            timestamp=current_time_s,
                            speed=track.speed_ema,
                            limb=track.limb_ema,
                            frame=frame,
                            bbox=bbox,
                            is_smoking=track.is_smoking,
                        )

                    self._run_hand_object_cycle(frame, detections, current_time_s)
                    self._run_mp_landmark_cycle(frame, frame_idx, current_time_s)
                    self._run_object_detector_cycle(frame, detections, current_time_s)
                    self._run_station_context_cycle(detections, current_time_s)
                    self._run_interaction_cycle(current_time_s)
                    self._run_work_zone_state_cycle(current_time_s)
                    self._run_feature_fusion_cycle(detections, current_active_tracks, current_time_s)
                    self._run_factory_state_cycle(current_time_s)
                    self._run_factory_state_smoothing_cycle(current_time_s)
                    self._run_analytics_cycle(current_time_s)

                # Render Annotations onto frame
                if writer_obj is not None:
                    total_unique = len(self.track_manager.all_tracks)
                    annotated_frame = self.renderer.render_frame(
                        frame=frame,
                        tracks=current_active_tracks,
                        frame_idx=frame_idx,
                        total_frames=total_frames,
                        current_time_s=current_time_s,
                        duration_s=duration_s,
                        source_filename=self.video_input_path.name,
                        total_unique_persons=total_unique,
                    )
                    if self._latest_mp_holistic:
                        mp_landmarks.draw_holistic(annotated_frame, self._latest_mp_holistic)
                    if self._latest_mp_hands:
                        mp_landmarks.draw_hands(annotated_frame, self._latest_mp_hands)
                    writer_obj.write(annotated_frame)

                for key, writer in self._objects_writers.items():
                    objects_frame = self.renderer.render_object_frame(
                        frame=frame,
                        object_records=self._latest_object_detection_records_by_backend.get(key, []),
                    )
                    writer.write(objects_frame)

                frame_idx += 1

                # Update progress periodically
                if progress_callback and (frame_idx % 15 == 0 or frame_idx == total_frames):
                    progress = min(0.95, 0.05 + 0.90 * (frame_idx / total_frames))
                    elapsed = time.time() - start_time
                    fps_proc = frame_idx / elapsed if elapsed > 0 else 1.0
                    eta_seconds = (total_frames - frame_idx) / fps_proc if fps_proc > 0 else 0.0
                    progress_callback(
                        progress,
                        f"Analysing frame {frame_idx}/{total_frames}",
                        frame_idx,
                        total_frames,
                        eta_seconds,
                    )

        finally:
            cap.release()
            if writer_obj is not None:
                writer_obj.release()
                self._optimize_video_for_web(self.annotated_video_path)
            for key, writer in self._objects_writers.items():
                writer.release()
                self._optimize_video_for_web(self._objects_video_paths[key])

        # Finalize Events & Metrics
        final_ts = frame_idx / source_fps if source_fps > 0 else duration_s
        events_list = self.event_manager.finalize(final_ts)
        contact_events_list = self._contact_tracker.finalize(final_ts)
        interaction_events_list = self._interaction_tracker.finalize(final_ts)
        # Phase 4: no separate finalize() on the smoother itself — mirrors
        # the existing 6-state system's own accepted limitation (the very
        # last still-open interval, from the final frame to end-of-video,
        # is never force-closed here either; not a new gap this phase
        # introduces).
        work_zone_states_list = list(self._work_zone_state_interval_history)

        summary, tracks_list = self._compile_results(
            total_frames=total_frames,
            analysed_frames=analysed_frames_count,
            source_fps=source_fps,
            analysis_fps=analysis_fps,
            resolution=[width, height],
            duration_seconds=duration_s,
            processing_seconds=time.time() - start_time,
            simultaneous_counts=simultaneous_person_counts,
            events_list=events_list,
        )

        # Only when a MediaPipe stage ran — a job with both off keeps exactly
        # the same summary.json shape as before (regression baseline).
        mp_summary = self._mp_landmark_summary()
        if mp_summary["hand_enabled"] or mp_summary["holistic_enabled"]:
            summary["mp_landmarks"] = mp_summary

        # Write all artifacts to disk
        primary_key = self._active_detector_pairs[0][0] if self._active_detector_pairs else None
        self.writer.write_all(
            summary=summary,
            tracks=tracks_list,
            events=events_list,
            hand_object=self._hand_object_records,
            contact_events=contact_events_list,
            object_detections=self._object_detection_records,
            interaction_events=interaction_events_list,
            work_zone_states=work_zone_states_list,
            object_detections_by_backend={
                k: v for k, v in self._object_detection_records_by_backend.items() if k != primary_key
            },
            mp_hands=self._mp_hand_records,
            mp_holistic=self._mp_holistic_records,
        )

        if progress_callback:
            progress_callback(1.0, "Analysis complete", total_frames, total_frames, 0.0)

        logger.info("Pipeline completed successfully for %s in %.2fs", self.analysis_id, time.time() - start_time)
        return summary

    def _stage_enabled(self, name: str, default: bool) -> bool:
        """Ad-hoc, post-LEVEL 16: per-job override for whether a pipeline
        stage runs, from the Video Analysis upload page's stage checkboxes.
        `default` is that stage's own config-driven enabled-ness
        (config.hand_object.enabled / config.object_detector.enabled) —
        the fallback whenever this job didn't specify an override, so
        enabled_stages=None (every existing caller) reproduces exactly
        today's behavior."""
        if name in self.enabled_stages:
            return bool(self.enabled_stages[name])
        return default

    def _mp_stage_on(self, name: str, cfg_enabled: Optional[bool]) -> bool:
        if cfg_enabled is None:
            from ..config import get_mp_hand_enabled, get_mp_holistic_enabled
            cfg_enabled = get_mp_hand_enabled() if name == "mp_hand" else get_mp_holistic_enabled()
        return self._stage_enabled(name, cfg_enabled)

    def _run_mp_landmark_cycle(self, frame: np.ndarray, frame_idx: int, timestamp: float) -> None:
        """MediaPipe Hand / Holistic Landmarker on the full frame, each at
        most once per its interval_seconds. Never aborts the job on failure."""
        if self._mp_stage_on("mp_hand", self.config.mp_hand.enabled) and mp_landmarks.hand_available():
            if timestamp - self._mp_hand_last_run >= self.config.mp_hand.interval_seconds:
                self._mp_hand_last_run = timestamp
                try:
                    hands = mp_landmarks.HandLandmarkerAdapter.get().detect(frame)
                    self._latest_mp_hands = hands
                    self._mp_hand_records.append({
                        "frame_idx": frame_idx,
                        "timestamp": round(timestamp, 3),
                        "hands": hands,
                    })
                except Exception as e:
                    logger.warning("Hand landmark cycle failed at %.2fs: %r", timestamp, e)
        if self._mp_stage_on("mp_holistic", self.config.mp_holistic.enabled) and mp_landmarks.holistic_available():
            if timestamp - self._mp_holistic_last_run >= self.config.mp_holistic.interval_seconds:
                self._mp_holistic_last_run = timestamp
                try:
                    res = mp_landmarks.HolisticLandmarkerAdapter.get().detect(frame)
                    self._latest_mp_holistic = res
                    if res.get("present"):
                        # Face mesh (478 pts) omitted from the JSON to keep it small;
                        # it is still drawn on the annotated video.
                        self._mp_holistic_records.append({
                            "frame_idx": frame_idx,
                            "timestamp": round(timestamp, 3),
                            "pose": res["pose"],
                            "left_hand": res["left_hand"],
                            "right_hand": res["right_hand"],
                            "face_detected": bool(res["face"]),
                            "bbox": res["bbox"],
                        })
                except Exception as e:
                    logger.warning("Holistic landmark cycle failed at %.2fs: %r", timestamp, e)

    def _mp_landmark_summary(self) -> Dict[str, Any]:
        hand_on = self._mp_stage_on("mp_hand", self.config.mp_hand.enabled)
        holo_on = self._mp_stage_on("mp_holistic", self.config.mp_holistic.enabled)
        left = right = 0
        max_hands = 0
        frames_with_hands = 0
        for r in self._mp_hand_records:
            n = len(r["hands"])
            max_hands = max(max_hands, n)
            frames_with_hands += 1 if n else 0
            for h in r["hands"]:
                if h["handedness"] == "Left":
                    left += 1
                elif h["handedness"] == "Right":
                    right += 1
        return {
            "hand_enabled": hand_on,
            "hand_available": mp_landmarks.hand_available(),
            "hand_samples": len(self._mp_hand_records),
            "frames_with_hands": frames_with_hands,
            "max_simultaneous_hands": max_hands,
            "left_hand_detections": left,
            "right_hand_detections": right,
            "holistic_enabled": holo_on,
            "holistic_available": mp_landmarks.holistic_available(),
            "holistic_frames_with_person": len(self._mp_holistic_records),
        }

    def _pick_hand_object_worker(self, detections: List[Dict[str, Any]]) -> Dict[str, Any]:
        """LEVEL 5: alternate hot/cold rather than plain round-robin — see
        CameraSource._pick_hand_object_worker in camera_service.py for the
        full rationale (identical logic, kept in sync deliberately)."""
        hot = [d for d in detections if self._contact_tracker.has_open_interval_for_worker(d.get("track_id"))]
        self._hand_object_tick_parity += 1
        if hot and self._hand_object_tick_parity % 2 == 0:
            det = hot[self._hand_object_hot_cursor % len(hot)]
            self._hand_object_hot_cursor += 1
            return det
        det = detections[self._hand_object_worker_cursor % len(detections)]
        self._hand_object_worker_cursor += 1
        return det

    def _run_hand_object_cycle(self, frame: np.ndarray, detections: List[Dict[str, Any]], timestamp: float) -> None:
        """LEVEL 4/5: at most one 100DOH call per hand_object.interval_seconds,
        on one worker's body crop — not one call per worker per tick, so cost
        stays bounded regardless of how many workers are visible. Mirrors
        CameraSource._run_hand_object_cycle in camera_service.py. Off unless
        config.hand_object.enabled, and requires the vendored 100DOH checkout
        present. Never lets a 100DOH failure abort the analysis job."""
        cfg = self.config.hand_object
        if not self._stage_enabled("hand_object", cfg.enabled) or not detections:
            return
        if timestamp - self._hand_object_last_run < cfg.interval_seconds:
            return
        if not hand_object_available():
            return
        try:
            self._hand_object_last_run = timestamp
            det = self._pick_hand_object_worker(detections)

            x1, y1, x2, y2 = [int(c) for c in det["bbox"]]
            h, w = frame.shape[:2]
            margin = 20
            cx1, cy1 = max(0, x1 - margin), max(0, y1 - margin)
            cx2, cy2 = min(w, x2 + margin), min(h, y2 + margin)
            if cx2 - cx1 < 16 or cy2 - cy1 < 16:
                return
            crop = frame[cy1:cy2, cx1:cx2]

            hd = HandObjectDetectorAdapter.get().detect(crop)
            records = normalize_hand_object(
                hd,
                worker_track_id=det["track_id"],
                crop_origin=(cx1, cy1),
                camera_id=None,
                timestamp=timestamp,
            )
            self._latest_hand_object_records = [r.to_dict() for r in records]
            self._hand_object_records.extend(self._latest_hand_object_records)
            for rec in records:
                self._contact_tracker.record(rec)
        except Exception as e:
            logger.warning("hand/object cycle error: %s", e)

    def _run_object_detector_cycle(
        self, frame: np.ndarray, detections: List[Dict[str, Any]], timestamp: float
    ) -> None:
        """LEVEL 6 / Phase D: at most one object-detector PASS per
        object_detector.interval_seconds, on the FULL frame — not a worker
        crop, and no round-robin, since an industrial object isn't
        necessarily near any worker. A "pass" now means every backend in
        self._active_detector_pairs (snapshotted once at job start —
        UNFILTERED, unlike the live cycle's fast-models-only set, since
        offline speed doesn't matter). Each backend is called
        independently (one's failure doesn't drop the others) and its
        results are kept in their OWN bucket — Phase D deliberately does
        NOT merge across models like Phase C's live cycle does, since the
        point here is comparing what each model caught, not a combined
        view. Association is geometric and doesn't care which model(s)
        produced a box, so it still runs once on the flat union of every
        backend's records; self._latest_object_detection_records (the flat
        union) is what existing downstream consumers (station context,
        interaction tracking) keep reading unchanged. Off unless
        config.object_detector.enabled. Never lets a failure abort the
        analysis job."""
        cfg = self.config.object_detector
        if not self._stage_enabled("object_detector", cfg.enabled):
            return
        if timestamp - self._object_detector_last_run < cfg.interval_seconds:
            return
        if not self._active_detector_pairs:
            return
        try:
            self._object_detector_last_run = timestamp
            prompts = get_effective_detection_prompts()
            confidence = (self.detector_confidence if self.detector_confidence is not None
                         else get_object_detector_confidence())
            all_records = []
            for backend_key, detector in self._active_detector_pairs:
                try:
                    raw = detector.detect(frame, prompts=prompts, confidence=confidence)
                except Exception as model_exc:
                    logger.debug("object detector cycle: %s failed: %s", backend_key, model_exc)
                    continue
                backend_records = normalize_objects(raw, camera_id=None, timestamp=timestamp, exclude_classes={'person'})
                for r in backend_records:
                    r.detected_by = [backend_key]
                all_records.extend(backend_records)

            worker_bboxes = {d["track_id"]: tuple(d["bbox"]) for d in detections}
            hand_bboxes = {
                f"{h.get('camera_id')}:{h.get('worker_track_id')}:{h.get('side')}": tuple(h["bbox"])
                for h in self._latest_hand_object_records
            }
            associate_objects(all_records, worker_bboxes, hand_bboxes, cfg.association_max_distance)

            if get_object_naming_enabled() and timestamp - self._object_naming_last_run >= get_object_naming_interval():
                self._object_naming_last_run = timestamp
                named_object_registry.annotate_objects(all_records, frame)

            self._latest_object_detection_records = [r.to_dict() for r in all_records]

            by_backend: Dict[str, List[Dict[str, Any]]] = {}
            for r in self._latest_object_detection_records:
                key = (r.get("detected_by") or [None])[0]
                by_backend.setdefault(key, []).append(r)
            self._latest_object_detection_records_by_backend = by_backend
            for key, recs in by_backend.items():
                self._object_detection_records_by_backend.setdefault(key, []).extend(recs)

            # Legacy accumulator: PRIMARY (first active) backend's records
            # only, so a single-backend job's object_detections.json is
            # byte-identical to before this phase.
            primary_key = self._active_detector_pairs[0][0]
            self._object_detection_records.extend(by_backend.get(primary_key, []))
        except Exception as e:
            logger.warning("object detector cycle error: %s", e)

    def _run_station_context_cycle(self, detections: List[Dict[str, Any]], timestamp: float) -> None:
        """LEVEL 7: composes station/zone/machine data with this frame's
        hand/object and object-detector results into one context dict per
        worker. Mirrors CameraSource._run_station_context_cycle. Cheap, no
        interval gating. Empty station list (the default) is a correct,
        cheap no-op. Never lets a failure abort the analysis job."""
        try:
            stations = get_cached_stations()
            if not stations or not detections:
                self.latest_station_context = []
                return
            contexts = []
            for det in detections:
                track_id = det.get("track_id")
                if track_id is None:
                    continue
                point = bbox_bottom_center(det["bbox"])
                contexts.append(
                    compute_worker_station_context(
                        worker_track_id=track_id,
                        worker_point=point,
                        stations=stations,
                        dwell_tracker=self._station_dwell_tracker,
                        hand_object_records=self._latest_hand_object_records,
                        object_detection_records=self._latest_object_detection_records,
                        now=timestamp,
                        camera_id=None,
                    )
                )
            self.latest_station_context = contexts
        except Exception as e:
            logger.warning("station context cycle error: %s", e)

    def _run_interaction_cycle(self, timestamp: float) -> None:
        """Phase 3: machine-zone tool interaction flagging. Mirrors
        CameraSource._run_interaction_cycle. Unlike the live path, this
        pipeline runs object detection BEFORE station context each frame
        (see the call order above), so self._latest_object_detection_records
        is already fresh by the time this runs — no cross-cycle staleness
        here, an incidental improvement over the live path's own accepted
        one-tick gap, not something to rely on. Never lets a failure abort
        the analysis job."""
        try:
            station_by_worker = {c["worker_track_id"]: c for c in self.latest_station_context}
            labels_by_worker: Dict[Any, set] = {}
            for rec in self._latest_object_detection_records:
                tid = rec.get("worker_track_id")
                if tid is None:
                    continue
                labels_by_worker.setdefault(tid, set()).add(rec.get("class_label"))

            worker_ids = set(station_by_worker.keys()) | set(labels_by_worker.keys())
            for tid in worker_ids:
                ctx = station_by_worker.get(tid)
                station = None
                relevant: set = set()
                if ctx and ctx.get("station_id") is not None:
                    station = {"id": ctx["station_id"], "name": ctx.get("station")}
                    relevant = set(ctx.get("relevant_prompts") or [])
                detected = labels_by_worker.get(tid, set())
                matched = detected & relevant
                self._interaction_tracker.update(tid, station, matched, timestamp, camera_id=None)
        except Exception as e:
            logger.warning("interaction cycle error: %s", e)

    def _run_work_zone_state_cycle(self, timestamp: float) -> None:
        """Phase 4: simple WORKING/IDLE/WAITING taxonomy. Mirrors
        CameraSource._run_work_zone_state_cycle — see that method's
        docstring for the full state definition. Runs after
        _run_interaction_cycle so it sees this tick's freshest
        InteractionTracker state. Never lets a failure abort the
        analysis job."""
        try:
            station_by_worker = {c["worker_track_id"]: c for c in self.latest_station_context}
            results = []
            for tid, ctx in station_by_worker.items():
                station_id = ctx.get("station_id")
                raw_state = classify_work_zone_state(
                    in_station=station_id is not None,
                    is_interacting=self._interaction_tracker.is_interacting(tid),
                    last_active_ts=self._interaction_tracker.last_active_ts(tid),
                    now=timestamp,
                )
                smoothed = self._work_zone_state_smoother.update(tid, raw_state, 1.0, timestamp)
                results.append({
                    "worker_track_id": tid,
                    "camera_id": None,
                    "station_id": station_id,
                    **smoothed,
                })
            self.latest_work_zone_state = results
        except Exception as e:
            logger.warning("work zone state cycle error: %s", e)

    def _run_feature_fusion_cycle(
        self, detections: List[Dict[str, Any]], active_tracks: List[PersonTrack], timestamp: float
    ) -> None:
        """LEVEL 8: consolidates every Level 3-7 output above into one
        stable FeatureVector per worker and caches it (feature_cache),
        keyed by this job's analysis_id (not None) so concurrent jobs
        never collide in that shared cache. Mirrors
        CameraSource._run_feature_fusion_cycle. No face recognition exists
        in this pipeline (confirmed since Level 3) — identity_confidence
        is honestly always None here, not faked. Cheap, no interval
        gating. Never lets a failure abort the analysis job."""
        try:
            if not detections:
                self.latest_feature_vectors = []
                return
            station_by_worker = {c["worker_track_id"]: c for c in self.latest_station_context}
            track_by_id = {t.track_id: t for t in active_tracks}
            vectors = []
            for det in detections:
                track_id = det.get("track_id")
                if track_id is None:
                    continue
                track = track_by_id.get(track_id)
                act = {
                    "track_id": track_id,
                    "person_id": None,
                    "posture": getattr(track, "posture", None),
                    "state": getattr(track, "state", None),
                    "move_score": getattr(track, "move_score", None),
                }
                fv = compute_feature_vector(
                    worker_track_id=track_id,
                    camera_id=self.analysis_id,
                    act=act,
                    identity_sim_by_pid={},
                    hand_object_records=self._latest_hand_object_records,
                    object_detection_records=self._latest_object_detection_records,
                    station_context=station_by_worker.get(track_id),
                    all_station_contexts=self.latest_station_context,
                    hand_motion_tracker=self._hand_motion_tracker,
                    now=timestamp,
                    # A real YOLO detection confidence, unlike the live
                    # path's placeholder — see design decision 3 in
                    # LEVEL8_STATUS.md.
                    worker_confidence=float(det.get("conf", 0.0)),
                    worker_confidence_source="yolo_detection",
                )
                vectors.append(fv)
                feature_cache.put(fv)
            self._latest_feature_vector_objs = vectors
            self.latest_feature_vectors = [fv.to_dict() for fv in vectors]
        except Exception as e:
            logger.warning("feature fusion cycle error: %s", e)

    def _run_factory_state_cycle(self, timestamp: float) -> None:
        """LEVEL 9: classifies each worker's just-computed FeatureVector
        (above) into the richer VALUE_ADDED/NECESSARY_NVA/WAITING/IDLE/
        ABSENT/UNKNOWN taxonomy. Mirrors CameraSource._run_factory_state_cycle.
        Purely additive — no change to the existing work_rule-driven
        state-machine path. Never lets a failure abort the analysis job."""
        try:
            results = []
            for fv in self._latest_feature_vector_objs:
                verdict = classify_factory_state(fv)
                interval = self._factory_state_tracker.update(fv.worker_track_id, verdict["state"], timestamp)
                results.append({
                    "worker_track_id": fv.worker_track_id,
                    "state": verdict["state"],
                    "confidence": verdict["confidence"],
                    "evidence": verdict["evidence"],
                    "start_ts": interval["start_ts"],
                    "duration_so_far": interval["duration_so_far"],
                    "is_new_interval": interval["is_new_interval"],
                })
            self.latest_factory_state = results
        except Exception as e:
            logger.warning("factory state cycle error: %s", e)

    def _run_factory_state_smoothing_cycle(self, timestamp: float) -> None:
        """LEVEL 10: stabilizes the raw per-tick factory_state signal
        above into meaningful continuous intervals. Mirrors
        CameraSource._run_factory_state_smoothing_cycle. Purely additive
        — latest_factory_state is untouched. Never lets a failure abort
        the analysis job."""
        try:
            results = []
            for entry in self.latest_factory_state:
                smoothed = self._factory_state_smoother.update(
                    entry["worker_track_id"], entry["state"], entry["confidence"], timestamp,
                )
                results.append({"worker_track_id": entry["worker_track_id"], **smoothed})
            self.latest_factory_state_smoothed = results
        except Exception as e:
            logger.warning("factory state smoothing cycle error: %s", e)

    def _run_analytics_cycle(self, timestamp: float) -> None:
        """LEVEL 11: turns closed intervals/events from Levels 5-10 into
        operational metrics. Mirrors CameraSource._run_analytics_cycle.
        No DB write, no REST API — Level 14/15's job. Never lets a
        failure abort the analysis job."""
        try:
            station_by_worker = {c["worker_track_id"]: c for c in self.latest_station_context}
            for entry in self.latest_factory_state_smoothed:
                closed = entry.get("closed_interval")
                if closed is None:
                    continue
                station = station_by_worker.get(entry["worker_track_id"])
                closed = {**closed, "station_id": station.get("station_id") if station else None}
                self._factory_state_interval_history.append(closed)

            # Phase 4: same closed-interval capture, for the separate
            # WORKING/IDLE/WAITING taxonomy — latest_work_zone_state
            # entries already carry station_id from _run_work_zone_state_cycle.
            for entry in self.latest_work_zone_state:
                closed = entry.get("closed_interval")
                if closed is None:
                    continue
                closed = {**closed, "station_id": entry.get("station_id")}
                self._work_zone_state_interval_history.append(closed)

            for visit in self._station_dwell_tracker.pop_closed_visits():
                self._station_visit_history.append(visit)

            self.latest_analytics = compute_analytics_snapshot(
                list(self._factory_state_interval_history),
                list(self._station_visit_history),
                self._contact_tracker.live_events(timestamp),
                timestamp,
            )
        except Exception as e:
            logger.warning("analytics cycle error: %s", e)

    def _compile_results(
        self,
        total_frames: int,
        analysed_frames: int,
        source_fps: float,
        analysis_fps: float,
        resolution: List[int],
        duration_seconds: float,
        processing_seconds: float,
        simultaneous_counts: List[int],
        events_list: List[Dict[str, Any]],
    ) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
        all_tracks = self.track_manager.all_tracks.values()
        unique_persons = len(all_tracks)

        max_simultaneous = max(simultaneous_counts) if simultaneous_counts else 0
        avg_simultaneous = float(np.mean(simultaneous_counts)) if simultaneous_counts else 0.0

        # Aggregate totals
        agg_active = sum(t.total_active_s for t in all_tracks)
        agg_low = sum(t.total_low_movement_s for t in all_tracks)
        agg_idle = sum(t.total_idle_s for t in all_tracks)
        agg_prolonged = sum(t.total_prolonged_idle_s for t in all_tracks)

        # The verdict that matters: working vs not working (posture + movement).
        agg_working = sum(getattr(t, "total_working_s", 0.0) for t in all_tracks)
        agg_not_working = sum(getattr(t, "total_not_working_s", 0.0) for t in all_tracks)
        total_person_time = agg_working + agg_not_working

        activity_rate = (agg_working / total_person_time) if total_person_time > 0 else 0.0

        # Posture totals
        posture_seconds = {
            "STANDING": round(sum(t.total_standing_s for t in all_tracks), 1),
            "SITTING": round(sum(t.total_sitting_s for t in all_tracks), 1),
            "WALKING": round(sum(t.total_walking_s for t in all_tracks), 1),
            "BENDING": round(sum(t.total_bending_s for t in all_tracks), 1),
            "LYING": round(sum(t.total_lying_s for t in all_tracks), 1),
            "UNKNOWN": round(sum(t.total_unknown_s for t in all_tracks), 1),
        }

        # Gesture ESTIMATES (overlap postures — not part of the productivity math)
        gesture_seconds = {
            "SMOKING_EST": round(sum(getattr(t, "total_smoking_s", 0.0) for t in all_tracks), 1),
        }

        # Per-person summary
        persons_summary = []
        tracks_detail = []

        for t in all_tracks:
            visible_s = max(0.1, t.last_ts - t.first_ts)
            dom_posture = t.posture_counts.most_common(1)[0][0] if t.posture_counts else "UNKNOWN"
            p_work = getattr(t, "total_working_s", 0.0)
            p_notwork = getattr(t, "total_not_working_s", 0.0)
            p_total = p_work + p_notwork
            p_rate = (p_work / p_total) if p_total > 0 else 0.0

            # Count idle episodes for this track
            t_events = [e for e in events_list if e.get("track_id") == t.track_id and e.get("type") in ("IDLE", "PROLONGED_IDLE")]
            t_longest_idle = max([e.get("duration_seconds", 0) for e in t_events], default=0.0)

            avg_spd = float(np.mean(t.all_speeds)) if t.all_speeds else 0.0
            avg_lmb = float(np.mean(t.all_limbs)) if t.all_limbs else 0.0

            p_entry = {
                "track_id": t.track_id,
                "first_seen": round(t.first_ts, 2),
                "last_seen": round(t.last_ts, 2),
                "visible_seconds": round(visible_s, 2),
                "dominant_posture": dom_posture,
                "final_state": t.state,
                "final_verdict": "working" if getattr(t, "working", True) else "not_working",
                "working_seconds": round(p_work, 2),
                "not_working_seconds": round(p_notwork, 2),
                "active_seconds": round(t.total_active_s, 2),
                "idle_seconds": round(t.total_idle_s + t.total_prolonged_idle_s, 2),
                "activity_rate": round(p_rate, 2),
                "longest_idle_seconds": round(t_longest_idle, 2),
                "idle_episodes": len(t_events),
                "smoking_seconds": round(getattr(t, "total_smoking_s", 0.0), 2),
                "smoking_episodes": getattr(t, "smoking_episodes_count", 0),
                "avg_speed": round(avg_spd, 4),
                "avg_limb_activity": round(avg_lmb, 4),
                "avg_move_score": round(getattr(t, "move_score", 0.0), 3),
            }
            persons_summary.append(p_entry)

            tracks_detail.append({
                **p_entry,
                "posture_counts": dict(t.posture_counts),
                "state_counts": dict(t.state_counts),
                "total_walking_s": round(t.total_walking_s, 2),
                "total_sitting_s": round(t.total_sitting_s, 2),
                "total_standing_s": round(t.total_standing_s, 2),
                "total_bending_s": round(t.total_bending_s, 2),
                "total_lying_s": round(t.total_lying_s, 2),
                "total_smoking_s": round(getattr(t, "total_smoking_s", 0.0), 2),
            })

        summary = {
            "analysis_id": self.analysis_id,
            "source_filename": self.video_input_path.name,
            "duration_seconds": round(duration_seconds, 2),
            "source_fps": round(source_fps, 2),
            "analysis_fps": int(round(analysis_fps)),
            "resolution": resolution,
            "frames_total": total_frames,
            "frames_analysed": analysed_frames,
            "processing_seconds": round(processing_seconds, 2),
            "unique_persons": unique_persons,
            "max_simultaneous_persons": max_simultaneous,
            "avg_simultaneous_persons": round(avg_simultaneous, 2),
            "aggregate": {
                "working_seconds": round(agg_working, 1),
                "not_working_seconds": round(agg_not_working, 1),
                "active_seconds": round(agg_active, 1),
                "low_movement_seconds": round(agg_low, 1),
                "idle_seconds": round(agg_idle, 1),
                "prolonged_idle_seconds": round(agg_prolonged, 1),
                "activity_rate": round(activity_rate, 2),
                "smoking_est_seconds": gesture_seconds["SMOKING_EST"],
            },
            "posture_seconds": posture_seconds,
            "gesture_seconds": gesture_seconds,
            "persons": persons_summary,
            "model_versions": {
                "pose": "yolov8m-pose",
                "tracker": "bytetrack",
                "activity_engine": "v2-smoking-est",
                "config": f"video_analysis.yaml@{self.config.config_sha1}",
            },
        }

        return summary, tracks_detail

    def _optimize_video_for_web(self, video_path: Path):
        """
        Transcodes the video to web-compatible H.264 (yuv420p, faststart)
        so HTML5 <video> elements in Chrome/Safari/Firefox/Edge play smoothly.
        """
        if not video_path.is_file() or video_path.stat().st_size == 0:
            return

        try:
            import subprocess
            import imageio_ffmpeg
            ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
            temp_out = video_path.parent / f"web_{video_path.name}"

            cmd = [
                ffmpeg_exe, "-y",
                "-i", str(video_path),
                "-c:v", "libx264",
                "-preset", "veryfast",
                "-crf", "23",
                "-pix_fmt", "yuv420p",
                "-movflags", "+faststart",
                "-an",
                str(temp_out)
            ]
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
            if res.returncode == 0 and temp_out.is_file() and temp_out.stat().st_size > 0:
                os.replace(temp_out, video_path)
                logger.info("Video %s successfully web-optimized (H.264 +faststart)", video_path.name)
            else:
                if temp_out.is_file():
                    try:
                        os.remove(temp_out)
                    except Exception:
                        pass
        except Exception as e:
            logger.warning("Web video optimization error: %s", e)

