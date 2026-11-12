"""
Live-camera robustness: frame reader only hands out NEW frames, exposes
stall timing, MediaPipe worker runs off the camera loop and self-heals,
"signal lost" clears stale detections, macOS index follows the device name.
"""
import threading
import time

import numpy as np

from backend.services import camera_service as cs


class _FakeCap:
    """cv2.VideoCapture stand-in: delivers frames until stalled."""

    def __init__(self, fps=50):
        self.stalled = False
        self.n = 0
        self.dt = 1.0 / fps
        self.released = False

    def read(self):
        time.sleep(self.dt)
        if self.stalled:
            return False, None
        self.n += 1
        return True, np.full((4, 4, 3), self.n % 255, np.uint8)

    def release(self):
        self.released = True


def test_reader_never_returns_the_same_frame_twice():
    cap = _FakeCap(fps=20)
    r = cs._FrameReader(cap, camera_id=99)
    try:
        ok1, f1 = r.read(timeout=1.0)
        ok2, f2 = r.read(timeout=1.0)
        assert ok1 and ok2
        assert int(f2[0, 0, 0]) != int(f1[0, 0, 0])
        # Reading faster than the camera produces must wait, not repeat.
        t0 = time.time()
        r.read(timeout=1.0)
        assert time.time() - t0 >= 0.02
    finally:
        r.stop()
    assert cap.released


def test_reader_reports_stall_instead_of_stale_frame():
    cap = _FakeCap(fps=50)
    r = cs._FrameReader(cap, camera_id=99)
    try:
        assert r.read(timeout=1.0)[0]
        cap.stalled = True
        time.sleep(0.1)
        r.read(timeout=0.05)            # drain any frame that raced the stall
        ok, frame = r.read(timeout=0.3)
        assert ok is False and frame is None
        assert time.time() - r.last_frame_ts >= 0.3
        cap.stalled = False
        assert r.read(timeout=1.0)[0]   # recovers on the same reader
    finally:
        r.stop()


def test_reader_stop_unblocks_waiting_read():
    cap = _FakeCap(fps=50)
    cap.stalled = True
    r = cs._FrameReader(cap, camera_id=99)
    out = {}
    t = threading.Thread(target=lambda: out.setdefault('r', r.read(timeout=5.0)))
    t.start()
    time.sleep(0.05)
    r.stop()
    t.join(1.0)
    assert not t.is_alive() and out['r'] == (False, None)


class _FlakyAdapter:
    calls = 0
    resets = 0
    fail = True

    @classmethod
    def get(cls):
        return cls

    @classmethod
    def detect(cls, frame):
        cls.calls += 1
        if cls.fail:
            raise ValueError('Graph has errors')
        return [{'handedness': 'Left', 'score': 0.9, 'landmarks': [], 'bbox': None}]

    @classmethod
    def reset(cls):
        cls.resets += 1
        cls.fail = False   # a rebuilt graph works again


def test_mp_worker_resets_broken_landmarker_and_recovers(monkeypatch):
    monkeypatch.setattr(cs.mp_landmarks, 'HandLandmarkerAdapter', _FlakyAdapter)
    monkeypatch.setattr(cs, 'MP_MAX_CONSECUTIVE_ERRORS', 3)
    w = cs._MPLandmarkWorker(camera_id=99)
    try:
        frame = np.zeros((4, 4, 3), np.uint8)
        for i in range(5):
            w.submit(frame, 100.0 + i, True, False)
            time.sleep(0.05)
        hands, ts, _, _ = w.results()
        assert _FlakyAdapter.resets == 1
        assert hands and hands[0]['handedness'] == 'Left' and ts >= 103.0
    finally:
        w.stop()


def _bare_source():
    src = cs.CameraSource.__new__(cs.CameraSource)
    src.source_id = 99
    src.label = 'MacBook Pro Camera'
    src.url = 0
    src._lock = threading.Lock()
    src._annotated = cs.deque(maxlen=2)
    src._raw_frame = np.zeros((360, 640, 3), np.uint8)
    src.fps = 30.0
    src.faces_detected = 1
    src.live_faces = [{'name': 'x'}]
    src.live_activity = [{'name': 'x'}]
    src._mp_hands, src.live_hands = [{'h': 1}], [{'h': 1}]
    src._mp_holistic, src.live_holistic = {'present': True}, {'present': True}
    return src


def test_signal_lost_clears_stale_detections_and_shows_placeholder():
    src = _bare_source()
    src._on_signal_lost()
    assert src.fps == 0 and src.faces_detected == 0
    assert src.live_faces == [] and src.live_hands == [] and src.live_holistic == {}
    assert src._raw_frame is None
    assert src._annotated and src._annotated[-1][:2] == b'\xff\xd8'   # a JPEG


def test_macos_index_follows_device_name(monkeypatch):
    monkeypatch.setattr(cs.sys, 'platform', 'darwin')
    monkeypatch.setattr(cs, '_macos_camera_names', lambda: ['iPhone Camera', 'MacBook Pro Camera'])
    src = _bare_source()
    src._resolve_usb_index()
    assert src.url == 1
    # Ambiguous or unknown name → leave the index alone.
    monkeypatch.setattr(cs, '_macos_camera_names', lambda: ['Other'])
    src.url = 0
    src._resolve_usb_index()
    assert src.url == 0
