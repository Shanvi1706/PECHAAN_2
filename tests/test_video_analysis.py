import inspect
import json
import math
import os
import shutil
import tempfile
from typing import Tuple, List
from collections import deque
from pathlib import Path
import numpy as np
import pytest

from backend.video_analysis.config import (
    load_config, VideoAnalysisConfig, PostureConfig, MovementConfig,
    StateMachineConfig, EventsConfig
)
from backend.video_analysis.features import (
    compute_scales, compute_body_speed, compute_limb_activity,
    compute_stability_radius, L_SH, R_SH, L_HIP, R_HIP, L_KN, R_KN,
    L_AN, R_AN, L_EL, R_EL, L_WR, R_WR, NOSE
)
from backend.video_analysis.posture import (
    classify_frame_posture, PostureSmoother, angle_2d, angle_from_vertical
)
from backend.video_analysis.state_machine import ActivityStateMachine
from backend.video_analysis.events import EventManager
from backend.video_analysis.track import PersonTrack, TrackManager
from backend.video_analysis.writer import ArtifactWriter
from backend.video_analysis.detector import MultiPersonPoseDetector


def _generate_synthetic_keypoints(posture_type: str) -> Tuple[List[float], np.ndarray]:
    """
    Generates synthetic COCO-17 keypoints (17, 3) and bbox [x1, y1, x2, y2]
    representing realistic standing, sitting, bending, and lying geometry.
    """
    kpts = np.zeros((17, 3), dtype=np.float32)
    kpts[:, 2] = 0.95  # High confidence

    if posture_type == "STANDING":
        bbox = [100.0, 100.0, 200.0, 400.0]  # W=100, H=300
        # Torso upright
        kpts[NOSE] = [150.0, 120.0, 0.95]
        kpts[L_SH] = [135.0, 160.0, 0.95]
        kpts[R_SH] = [165.0, 160.0, 0.95]
        kpts[L_EL] = [130.0, 210.0, 0.95]
        kpts[R_EL] = [170.0, 210.0, 0.95]
        kpts[L_WR] = [130.0, 250.0, 0.95]
        kpts[R_WR] = [170.0, 250.0, 0.95]
        kpts[L_HIP] = [140.0, 250.0, 0.95]
        kpts[R_HIP] = [160.0, 250.0, 0.95]
        # Straight legs (knees ~180°)
        kpts[L_KN] = [140.0, 320.0, 0.95]
        kpts[R_KN] = [160.0, 320.0, 0.95]
        kpts[L_AN] = [140.0, 390.0, 0.95]
        kpts[R_AN] = [160.0, 390.0, 0.95]

    elif posture_type == "SITTING":
        bbox = [100.0, 150.0, 240.0, 350.0]  # W=140, H=200
        # Upright torso, bent knees (knees ~90°)
        kpts[NOSE] = [150.0, 160.0, 0.95]
        kpts[L_SH] = [135.0, 190.0, 0.95]
        kpts[R_SH] = [165.0, 190.0, 0.95]
        kpts[L_EL] = [130.0, 230.0, 0.95]
        kpts[R_EL] = [170.0, 230.0, 0.95]
        kpts[L_WR] = [140.0, 270.0, 0.95]
        kpts[R_WR] = [160.0, 270.0, 0.95]
        kpts[L_HIP] = [140.0, 270.0, 0.95]
        kpts[R_HIP] = [160.0, 270.0, 0.95]
        # Thighs forward, knees bent
        kpts[L_KN] = [190.0, 275.0, 0.95]
        kpts[R_KN] = [210.0, 275.0, 0.95]
        kpts[L_AN] = [190.0, 345.0, 0.95]
        kpts[R_AN] = [210.0, 345.0, 0.95]

    elif posture_type == "BENDING":
        bbox = [100.0, 150.0, 250.0, 380.0]
        # Torso tilted forward (~45°)
        kpts[NOSE] = [210.0, 220.0, 0.95]
        kpts[L_SH] = [190.0, 220.0, 0.95]
        kpts[R_SH] = [200.0, 220.0, 0.95]
        kpts[L_EL] = [195.0, 270.0, 0.95]
        kpts[R_EL] = [205.0, 270.0, 0.95]
        kpts[L_WR] = [195.0, 310.0, 0.95]
        kpts[R_WR] = [205.0, 310.0, 0.95]
        kpts[L_HIP] = [140.0, 260.0, 0.95]
        kpts[R_HIP] = [155.0, 260.0, 0.95]
        # Knees below hips
        kpts[L_KN] = [140.0, 320.0, 0.95]
        kpts[R_KN] = [155.0, 320.0, 0.95]
        kpts[L_AN] = [140.0, 375.0, 0.95]
        kpts[R_AN] = [155.0, 375.0, 0.95]

    elif posture_type == "LYING":
        bbox = [50.0, 200.0, 350.0, 280.0]  # W=300, H=80 -> aspect_ratio = 3.75
        # Horizontal torso
        kpts[NOSE] = [70.0, 230.0, 0.95]
        kpts[L_SH] = [110.0, 235.0, 0.95]
        kpts[R_SH] = [110.0, 245.0, 0.95]
        kpts[L_EL] = [140.0, 240.0, 0.95]
        kpts[R_EL] = [140.0, 250.0, 0.95]
        kpts[L_WR] = [170.0, 240.0, 0.95]
        kpts[R_WR] = [170.0, 250.0, 0.95]
        kpts[L_HIP] = [200.0, 235.0, 0.95]
        kpts[R_HIP] = [200.0, 245.0, 0.95]
        kpts[L_KN] = [260.0, 235.0, 0.95]
        kpts[R_KN] = [260.0, 245.0, 0.95]
        kpts[L_AN] = [320.0, 235.0, 0.95]
        kpts[R_AN] = [320.0, 245.0, 0.95]
    else:
        bbox = [100.0, 100.0, 200.0, 400.0]

    return bbox, kpts


# ── TEST 0: PersonTrack lifecycle (LEVEL 3) ────────────────────────────────────
def test_persontrack_lifecycle_transitions():
    """LEVEL 3: PersonTrack.lifecycle uses the shared TrackLifecycle vocabulary
    — NEW on creation, ACTIVE while matched, OCCLUDED while missing-but-not-
    yet-expired, CLOSED once track_timeout_seconds is exceeded."""
    from backend.services.track_lifecycle import TrackLifecycle

    cfg = load_config()
    manager = TrackManager(cfg)
    bbox, kpts = _generate_synthetic_keypoints("STANDING")
    det = [{"track_id": 1, "bbox": bbox, "conf": 0.9, "keypoints": kpts}]

    tracks = manager.update(frame_idx=0, timestamp=0.0, detections=det, dt=0.1)
    assert tracks[0].lifecycle == TrackLifecycle.NEW

    tracks = manager.update(frame_idx=1, timestamp=0.1, detections=det, dt=0.1)
    assert tracks[0].lifecycle == TrackLifecycle.ACTIVE

    # Missing but within track_timeout_seconds (2.0s default) -> OCCLUDED.
    manager.update(frame_idx=2, timestamp=0.5, detections=[], dt=0.1)
    assert manager.all_tracks[1].lifecycle == TrackLifecycle.OCCLUDED
    assert 1 in manager.active_tracks

    # Past track_timeout_seconds -> CLOSED, and dropped from active_tracks
    # (but kept in all_tracks for the final report).
    manager.update(frame_idx=3, timestamp=3.0, detections=[], dt=0.1)
    assert manager.all_tracks[1].lifecycle == TrackLifecycle.CLOSED
    assert 1 not in manager.active_tracks


# ── TEST 1: Multi-Person Detection & Tracking Loop ─────────────────────────────
def test_multi_person_detection():
    """Verify detector handles >= 3 persons simultaneously."""
    cfg = load_config()
    manager = TrackManager(cfg)

    # Create 3 synthetic persons in frame 0
    bbox1, kpts1 = _generate_synthetic_keypoints("STANDING")
    bbox2, kpts2 = _generate_synthetic_keypoints("SITTING")
    bbox3, kpts3 = _generate_synthetic_keypoints("WALKING")

    dets = [
        {"track_id": 1, "bbox": bbox1, "conf": 0.91, "keypoints": kpts1},
        {"track_id": 2, "bbox": [b + 150 for b in bbox2], "conf": 0.88, "keypoints": kpts2},
        {"track_id": 3, "bbox": [b + 300 for b in bbox3], "conf": 0.85, "keypoints": kpts3},
    ]

    tracks = manager.update(frame_idx=0, timestamp=0.0, detections=dets, dt=0.1)
    assert len(tracks) >= 3, f"Expected at least 3 tracks, got {len(tracks)}"
    track_ids = {t.track_id for t in tracks}
    assert track_ids == {1, 2, 3}


# ── TEST 2: No Single Person Shortcut ─────────────────────────────────────────
def test_no_single_person_shortcut():
    """Static and behavioral check that detection loop iterates ALL boxes."""
    # Check MultiPersonPoseDetector.track source code
    src = inspect.getsource(MultiPersonPoseDetector.track)
    assert "for i in range(len(xyxy)):" in src or "for i in range(" in src, "Detector must iterate all detections"
    assert "boxes[0]" not in src, "Must not index first box only"
    assert "break" not in src, "Loop must not prematurely break"


# ── TEST 3: Track Persistence ─────────────────────────────────────────────────
def test_track_persistence():
    """Verify track ID stability across consecutive frames."""
    cfg = load_config()
    manager = TrackManager(cfg)
    bbox, kpts = _generate_synthetic_keypoints("STANDING")

    for f in range(30):
        t = f * 0.1
        dets = [{"track_id": 7, "bbox": bbox, "conf": 0.92, "keypoints": kpts}]
        tracks = manager.update(frame_idx=f, timestamp=t, detections=dets, dt=0.1)
        assert len(tracks) == 1
        assert tracks[0].track_id == 7
        assert tracks[0].missing_frames == 0

    assert 7 in manager.all_tracks
    assert manager.all_tracks[7].last_frame == 29


# ── TEST 4: Posture Rules ─────────────────────────────────────────────────────
def test_posture_rules():
    """Synthetic keypoint sets for STANDING, SITTING, BENDING, LYING return expected labels."""
    cfg = load_config()
    postures = ["STANDING", "SITTING", "BENDING", "LYING"]

    for expected_posture in postures:
        bbox, kpts = _generate_synthetic_keypoints(expected_posture)
        raw_posture, source = classify_frame_posture(
            bbox=bbox,
            kpts=kpts,
            speed_ema=0.01,
            stationary_duration=4.0 if expected_posture == "LYING" else 0.0,
            walk_speed_duration=0.0,
            cfg_posture=cfg.posture,
            cfg_movement=cfg.movement,
        )
        assert raw_posture == expected_posture, f"Expected {expected_posture}, got {raw_posture} (source: {source})"


# ── TEST 5: Small movement counts as WORKING; only true stillness is NOT WORKING ──
def test_small_movement_counts_as_working():
    """Per the universal work rule: a sitter who keeps moving a little is WORKING,
    even though the timeline state chip may still read IDLE."""
    cfg = load_config()
    fsm = ActivityStateMachine(cfg_state=cfg.state_machine, cfg_movement=cfg.movement,
                               cfg_work=cfg.work)
    fps = 10
    for step in range(int(40.0 * fps)):
        t = step / float(fps)
        fsm.update(timestamp=t, speed_ema=0.05, limb_ema=0.08, posture="SITTING")
    assert fsm.working is True                       # 0.05 > work_body_speed_min (0.04)
    assert "WORKING" in fsm.format_combined_label("SITTING", fsm.current_state,
                                                  fsm.cumulative_quiet_seconds, fsm.working)


def test_true_stillness_is_not_working_after_grace():
    cfg = load_config()
    fsm = ActivityStateMachine(cfg_state=cfg.state_machine, cfg_movement=cfg.movement,
                               cfg_work=cfg.work)
    fps = 10
    for step in range(int(40.0 * fps)):
        t = step / float(fps)
        fsm.update(timestamp=t, speed_ema=0.0, limb_ema=0.0, posture="STANDING")
    assert fsm.working is False
    assert fsm.cumulative_quiet_seconds >= cfg.work.still_grace_seconds


def test_lying_is_never_working():
    cfg = load_config()
    fsm = ActivityStateMachine(cfg_state=cfg.state_machine, cfg_movement=cfg.movement,
                               cfg_work=cfg.work)
    # even with clear limb movement, lying down is not working
    for step in range(20):
        fsm.update(timestamp=step / 10.0, speed_ema=0.3, limb_ema=0.4, posture="LYING")
    assert fsm.working is False
    assert "NOT WORKING" in fsm.format_combined_label("LYING", fsm.current_state, 0.0, fsm.working)


# ── TEST 6: Active Resets Idle ────────────────────────────────────────────────
def test_active_resets_idle():
    """A 2s burst of movement inside a long quiet stretch returns state to ACTIVE."""
    cfg = load_config()
    fsm = ActivityStateMachine(cfg_state=cfg.state_machine, cfg_movement=cfg.movement)

    fps = 10
    # 1. 35s quiet -> reach IDLE
    for step in range(35 * fps):
        t = step / float(fps)
        state, quiet_sec, _ = fsm.update(t, speed_ema=0.02, limb_ema=0.03, posture="STANDING")
    assert state == "IDLE"

    # 2. 2s active movement (speed 0.35 > walk_speed 0.25)
    for step in range(2 * fps):
        t = 35.0 + (step / float(fps))
        state, quiet_sec, _ = fsm.update(t, speed_ema=0.35, limb_ema=0.30, posture="WALKING")

    assert state == "ACTIVE", f"Expected ACTIVE after 2s movement burst, got {state}"
    assert quiet_sec == 0.0


# ── TEST 7: Temporal Smoothing & No Flicker ───────────────────────────────────
def test_no_flicker():
    """Over a noisy sequence, state changes fewer than 5 times in 60s."""
    cfg = load_config()
    fsm = ActivityStateMachine(cfg_state=cfg.state_machine, cfg_movement=cfg.movement)

    fps = 10
    transitions = 0
    prev_state = None

    # 60 seconds of slight noise around threshold
    for step in range(60 * fps):
        t = step / float(fps)
        # Periodic tiny flutter
        noise_speed = 0.05 + 0.04 * math.sin(step)
        state, _, _ = fsm.update(t, speed_ema=noise_speed, limb_ema=0.05, posture="STANDING")
        if state != prev_state and prev_state is not None:
            transitions += 1
        prev_state = state

    assert transitions < 5, f"State flickered {transitions} times (expected < 5)"


# ── TEST 8: Debounced Event Builder ───────────────────────────────────────────
def test_event_debounce():
    """A 60s idle stretch produces exactly one debounced event, not hundreds."""
    cfg = load_config()
    tmp_dir = Path(tempfile.mkdtemp())
    try:
        event_mgr = EventManager(cfg, snapshot_dir=tmp_dir / "snapshots")

        fps = 10
        # 60s continuous idle
        for step in range(60 * fps):
            t = step / float(fps)
            st = "IDLE" if t >= 10.0 else "ACTIVE"
            event_mgr.update_track(
                track_id=1,
                state=st,
                posture="SITTING",
                timestamp=t,
                speed=0.02,
                limb=0.04,
            )

        events = event_mgr.finalize(final_timestamp=60.0)
        assert len(events) == 1, f"Expected 1 debounced event, got {len(events)}"
        assert events[0]["track_id"] == 1
        assert events[0]["type"] == "IDLE"
        assert events[0]["duration_seconds"] >= 45.0
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


# ── TEST 9: Scale Invariance ──────────────────────────────────────────────────
def test_scale_invariance():
    """The same pixel motion at two bounding box scales produces speeds proportional to scale within 15%."""
    # Near person (H=600px), moves 60px in 1s -> speed = (60 / 1) / 600 = 0.10 body-heights/s
    _, speed1 = compute_body_speed(
        center_now=(150.0, 360.0),
        center_prev=(150.0, 300.0),
        dt=1.0,
        body_scale=600.0,
        current_ema=0.0,
        alpha=1.0,
    )

    # Far person (H=200px), moves 20px in 1s -> speed = (20 / 1) / 200 = 0.10 body-heights/s
    _, speed2 = compute_body_speed(
        center_now=(150.0, 120.0),
        center_prev=(150.0, 100.0),
        dt=1.0,
        body_scale=200.0,
        current_ema=0.0,
        alpha=1.0,
    )

    ratio = abs(speed1 - speed2) / max(speed1, 1e-4)
    assert ratio <= 0.15, f"Expected speeds within 15% across scales, got {speed1} vs {speed2}"


# ── TEST 10: Outputs Written & Schema Valid ────────────────────────────────────
def test_outputs_written():
    """Verify all artifacts in Section 11 are generated and summary.json parses correctly."""
    cfg = load_config()
    tmp_analysis_dir = Path(tempfile.mkdtemp())
    try:
        writer = ArtifactWriter(tmp_analysis_dir, cfg)
        writer.open_timeline()

        dummy_track = PersonTrack(
            track_id=1,
            first_frame=0,
            last_frame=10,
            first_ts=0.0,
            last_ts=1.0,
            speed_ema=0.04,
            limb_ema=0.06,
            posture="SITTING",
            state="IDLE",
        )
        writer.write_timeline_row(0, 0.0, dummy_track, [10, 10, 50, 100], 0.9)

        summary_data = {
            "analysis_id": "test-analysis-001",
            "source_filename": "test.mp4",
            "duration_seconds": 10.0,
            "source_fps": 25.0,
            "analysis_fps": 10,
            "resolution": [1920, 1080],
            "frames_total": 250,
            "frames_analysed": 100,
            "processing_seconds": 2.5,
            "unique_persons": 1,
            "max_simultaneous_persons": 1,
            "avg_simultaneous_persons": 1.0,
            "aggregate": {
                "active_seconds": 4.0,
                "low_movement_seconds": 2.0,
                "idle_seconds": 4.0,
                "prolonged_idle_seconds": 0.0,
                "activity_rate": 0.40,
            },
            "posture_seconds": {
                "STANDING": 0.0,
                "SITTING": 10.0,
                "WALKING": 0.0,
                "BENDING": 0.0,
                "LYING": 0.0,
                "UNKNOWN": 0.0,
            },
            "persons": [
                {
                    "track_id": 1,
                    "first_seen": 0.0,
                    "last_seen": 10.0,
                    "visible_seconds": 10.0,
                    "dominant_posture": "SITTING",
                    "final_state": "IDLE",
                    "active_seconds": 4.0,
                    "idle_seconds": 4.0,
                    "activity_rate": 0.40,
                    "longest_idle_seconds": 4.0,
                    "idle_episodes": 1,
                    "avg_speed": 0.04,
                    "avg_limb_activity": 0.06,
                }
            ],
            "model_versions": {
                "pose": "yolov8m-pose",
                "tracker": "bytetrack",
                "activity_engine": "v1",
                "config": "video_analysis.yaml@test",
            },
        }

        events_data = [{
            "event_id": "EVT-0001",
            "track_id": 1,
            "type": "IDLE",
            "start_ts": 6.0,
            "end_ts": 10.0,
            "duration_seconds": 4.0,
            "posture_during": "SITTING",
            "avg_speed": 0.02,
            "avg_limb_activity": 0.03,
            "confidence": 0.90,
            "snapshot": None,
        }]

        writer.write_all(summary_data, summary_data["persons"], events_data)

        assert (tmp_analysis_dir / "data" / "summary.json").is_file()
        assert (tmp_analysis_dir / "data" / "tracks.json").is_file()
        assert (tmp_analysis_dir / "data" / "events.json").is_file()
        assert (tmp_analysis_dir / "data" / "timeline.csv").is_file()
        assert (tmp_analysis_dir / "report" / "report.md").is_file()

        with open(tmp_analysis_dir / "data" / "summary.json", "r") as f:
            parsed = json.load(f)
            assert parsed["analysis_id"] == "test-analysis-001"
            assert parsed["unique_persons"] == 1
    finally:
        shutil.rmtree(tmp_analysis_dir, ignore_errors=True)


# ── TEST 11: End-to-End Pipeline Execution ─────────────────────────────────────
def test_pipeline_e2e():
    """Generates a synthetic multi-person video clip and executes the complete pipeline."""
    import cv2
    from backend.video_analysis.pipeline import VideoAnalysisPipeline

    cfg = load_config()
    # Use lightweight config for fast test
    cfg.sampling.analysis_fps = 5.0
    cfg.model.pose_weights = "models/yolov8n-pose.pt"

    tmp_dir = Path(tempfile.mkdtemp())
    try:
        # Create a 2-second 10fps test video
        video_path = tmp_dir / "test_clip.mp4"
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        vw = cv2.VideoWriter(str(video_path), fourcc, 10.0, (640, 480))

        for f in range(20):
            frame = np.zeros((480, 640, 3), dtype=np.uint8) + 40
            # Draw 2 person shapes
            cv2.circle(frame, (160, 100), 20, (200, 200, 200), -1)
            cv2.rectangle(frame, (140, 120), (180, 260), (200, 200, 200), -1)
            cv2.rectangle(frame, (140, 260), (155, 400), (200, 200, 200), -1)
            cv2.rectangle(frame, (165, 260), (180, 400), (200, 200, 200), -1)

            cv2.circle(frame, (400, 150), 20, (200, 200, 200), -1)
            cv2.rectangle(frame, (380, 170), (420, 300), (200, 200, 200), -1)
            cv2.rectangle(frame, (380, 300), (420, 350), (200, 200, 200), -1)
            vw.write(frame)
        vw.release()

        analysis_dir = tmp_dir / "analysis_run"
        analysis_dir.mkdir()

        pipeline = VideoAnalysisPipeline(
            config=cfg,
            analysis_id="test-e2e-run",
            video_input_path=video_path,
            analysis_dir=analysis_dir,
        )

        progress_records = []
        def on_prog(p, stage, done, total, eta):
            progress_records.append((p, stage))

        summary = pipeline.run(progress_callback=on_prog)

        assert (analysis_dir / "data" / "summary.json").is_file()
        assert (analysis_dir / "data" / "tracks.json").is_file()
        assert (analysis_dir / "data" / "events.json").is_file()
        assert (analysis_dir / "data" / "timeline.csv").is_file()
        assert (analysis_dir / "report" / "report.md").is_file()
        assert (analysis_dir / "output" / "annotated.mp4").is_file()
        # Second, object-detection-only output video — produced alongside
        # the pose video from the very same run, not a separate job.
        assert (analysis_dir / "output" / "objects.mp4").is_file()
        assert summary["frames_total"] == 20
        assert len(progress_records) > 0
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def test_render_object_frame_draws_only_object_boxes_no_skeleton():
    """The object-detection video must show just boxes+names for detected
    objects — no pose/skeleton overlay — so it cleanly complements the
    existing body/pose video instead of duplicating it. Confirms the frame
    actually changes (something was drawn) and the input frame is never
    mutated in place (render_frame's own contract, mirrored here)."""
    import numpy as np
    from backend.video_analysis.renderer import VideoOverlayRenderer

    renderer = VideoOverlayRenderer()
    frame = np.zeros((200, 200, 3), dtype=np.uint8)
    original = frame.copy()

    records = [{"bbox": [20, 20, 80, 80], "class_label": "bottle", "confidence": 0.87, "matched_name": None}]
    out = renderer.render_object_frame(frame, records)

    assert np.array_equal(frame, original)  # input untouched
    assert not np.array_equal(out, frame)   # something was actually drawn
    assert out.shape == frame.shape


def test_render_object_frame_handles_empty_and_malformed_records():
    """No detections, or a record missing an expected key, must never raise
    — an object-detection cycle failure or a quiet frame is a normal,
    honest result, not an error that should abort the video job."""
    import numpy as np
    from backend.video_analysis.renderer import VideoOverlayRenderer

    renderer = VideoOverlayRenderer()
    frame = np.zeros((100, 100, 3), dtype=np.uint8)

    out_empty = renderer.render_object_frame(frame, [])
    assert np.array_equal(out_empty, frame)

    out_bad = renderer.render_object_frame(frame, [{"class_label": "bottle"}])  # no bbox
    assert out_bad.shape == frame.shape  # swallowed, not raised


def test_video_endpoint_serves_objects_kind_and_rejects_invalid_kind():
    """`GET /{analysis_id}/video` must accept `?kind=objects` to serve the
    second video, and reject an unrecognized kind rather than silently
    falling back to the pose video."""
    from fastapi.testclient import TestClient
    from backend.main import app

    client = TestClient(app)
    r = client.get('/api/video-analysis/does-not-exist/video?kind=objects')
    assert r.status_code == 404  # no such analysis, but the kind param itself is accepted

    r_bad = client.get('/api/video-analysis/does-not-exist/video?kind=bogus')
    assert r_bad.status_code == 422  # invalid kind rejected before any file lookup


# ── TEST 12: API Endpoints (Upload, Status, Stream, Download, Delete) ───────────
def test_api_endpoints():
    """Verify all FastAPI REST endpoints for Video Analysis."""
    import cv2
    from fastapi.testclient import TestClient
    from backend.main import app

    client = TestClient(app)

    # 1. Create a dummy test video bytes
    tmp_dir = Path(tempfile.mkdtemp())
    try:
        vid_file = tmp_dir / "api_test.mp4"
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        vw = cv2.VideoWriter(str(vid_file), fourcc, 10.0, (320, 240))
        for _ in range(10):
            vw.write(np.zeros((240, 320, 3), dtype=np.uint8))
        vw.release()

        with open(vid_file, "rb") as f:
            vid_bytes = f.read()

        # 2. Upload video
        upload_resp = client.post(
            "/api/video-analysis/upload",
            files={"file": ("api_test.mp4", vid_bytes, "video/mp4")},
        )
        assert upload_resp.status_code == 201, f"Upload failed: {upload_resp.text}"
        data = upload_resp.json()
        analysis_id = data["analysis_id"]
        assert "analysis_id" in data
        assert data["status"] in ("QUEUED", "PROCESSING")

        # 3. Get status
        status_resp = client.get(f"/api/video-analysis/{analysis_id}/status")
        assert status_resp.status_code == 200
        status_data = status_resp.json()
        assert status_data["analysis_id"] == analysis_id

        # 4. List analyses
        list_resp = client.get("/api/video-analysis")
        assert list_resp.status_code == 200
        items = list_resp.json()
        assert any(item["analysis_id"] == analysis_id for item in items)

        # 5. Cancel analysis
        cancel_resp = client.post(f"/api/video-analysis/{analysis_id}/cancel")
        assert cancel_resp.status_code == 200
        assert cancel_resp.json()["status"] == "CANCELLED"

        # 6. Stream video route with range support
        stream_resp = client.get(
            f"/api/video-analysis/{analysis_id}/video",
            headers={"Range": "bytes=0-100"},
        )
        assert stream_resp.status_code in (200, 206)

        # 7. Delete analysis
        del_resp = client.delete(f"/api/video-analysis/{analysis_id}")
        assert del_resp.status_code == 200
        assert del_resp.json()["status"] == "DELETED"

        # Verify 404 after deletion
        get_deleted = client.get(f"/api/video-analysis/{analysis_id}/status")
        assert get_deleted.status_code == 404
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


