"""
LEVEL 18 — the roadmap's own literal exit criterion: "a known reference
video produces stable regression metrics after code changes."

Generates the SAME deterministic synthetic video every run (identical
frame content — no randomness) and runs it through the real
VideoAnalysisPipeline, then compares the deterministic, model-independent
metrics (frame counts, fps, resolution, duration, and summary.json's own
top-level schema) against a committed baseline
(tests/fixtures/level18_reference_baseline.json). A change that alters
sampling/stride math, video decoding, or the summary schema shows up
here immediately, as a genuine regression signal — independent of
whatever the pose model itself detects in this abstract (non-human)
footage, which is not asserted on since two different model versions
could legitimately disagree on it without either being "wrong."

The video-generation code mirrors test_video_analysis.py's own
test_pipeline_e2e() drawing exactly, so both tests exercise the same
reference clip.
"""
import json
import shutil
import tempfile
from pathlib import Path

import cv2
import numpy as np
import pytest

from backend.video_analysis.config import load_config
from backend.video_analysis.pipeline import VideoAnalysisPipeline

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "level18_reference_baseline.json"

REPO_ROOT = Path(__file__).resolve().parent.parent
POSE_MODEL_PATH = REPO_ROOT / "models" / "yolov8n-pose.pt"

requires_pose_model = pytest.mark.skipif(
    not POSE_MODEL_PATH.is_file(),
    reason="models/yolov8n-pose.pt not present on this machine (gitignored, downloaded once)",
)


def _make_reference_video(video_path: Path) -> None:
    """Deterministic 20-frame, 10fps, 640x480 clip — identical bytes
    every call. Mirrors test_pipeline_e2e()'s own synthetic clip exactly."""
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    vw = cv2.VideoWriter(str(video_path), fourcc, 10.0, (640, 480))
    for _ in range(20):
        frame = np.zeros((480, 640, 3), dtype=np.uint8) + 40
        cv2.circle(frame, (160, 100), 20, (200, 200, 200), -1)
        cv2.rectangle(frame, (140, 120), (180, 260), (200, 200, 200), -1)
        cv2.rectangle(frame, (140, 260), (155, 400), (200, 200, 200), -1)
        cv2.rectangle(frame, (165, 260), (180, 400), (200, 200, 200), -1)
        cv2.circle(frame, (400, 150), 20, (200, 200, 200), -1)
        cv2.rectangle(frame, (380, 170), (420, 300), (200, 200, 200), -1)
        cv2.rectangle(frame, (380, 300), (420, 350), (200, 200, 200), -1)
        vw.write(frame)
    vw.release()


@requires_pose_model
def test_reference_video_produces_stable_regression_metrics():
    baseline = json.loads(FIXTURE_PATH.read_text())

    cfg = load_config()
    cfg.sampling.analysis_fps = 5.0
    cfg.model.pose_weights = "models/yolov8n-pose.pt"
    cfg.output.write_annotated_video = False
    cfg.output.save_snapshots = False

    tmp_dir = Path(tempfile.mkdtemp())
    try:
        video_path = tmp_dir / "reference.mp4"
        _make_reference_video(video_path)
        analysis_dir = tmp_dir / "run"
        analysis_dir.mkdir()

        pipeline = VideoAnalysisPipeline(
            config=cfg, analysis_id="level18-reference-test",
            video_input_path=video_path, analysis_dir=analysis_dir,
        )
        summary = pipeline.run()

        assert summary["frames_total"] == baseline["frames_total"]
        assert summary["frames_analysed"] == baseline["frames_analysed"]
        assert summary["source_fps"] == pytest.approx(baseline["source_fps"])
        assert summary["analysis_fps"] == baseline["analysis_fps"]
        assert summary["resolution"] == baseline["resolution"]
        assert summary["duration_seconds"] == pytest.approx(baseline["duration_seconds"])
        assert sorted(summary.keys()) == baseline["summary_keys"]
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


@requires_pose_model
def test_reference_video_is_deterministic_across_two_runs():
    """The other half of 'stable': not just matching a frozen baseline,
    but two runs of the SAME code on the SAME video agreeing with each
    other — the property an actual regression comparison depends on."""
    cfg = load_config()
    cfg.sampling.analysis_fps = 5.0
    cfg.model.pose_weights = "models/yolov8n-pose.pt"
    cfg.output.write_annotated_video = False
    cfg.output.save_snapshots = False

    tmp_dir = Path(tempfile.mkdtemp())
    try:
        video_path = tmp_dir / "reference.mp4"
        _make_reference_video(video_path)

        summaries = []
        for i in range(2):
            analysis_dir = tmp_dir / f"run_{i}"
            analysis_dir.mkdir()
            pipeline = VideoAnalysisPipeline(
                config=cfg, analysis_id=f"level18-determinism-{i}",
                video_input_path=video_path, analysis_dir=analysis_dir,
            )
            summaries.append(pipeline.run())

        for key in ("frames_total", "frames_analysed", "source_fps", "analysis_fps", "resolution", "unique_persons"):
            assert summaries[0][key] == summaries[1][key], f"non-deterministic field: {key}"
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
