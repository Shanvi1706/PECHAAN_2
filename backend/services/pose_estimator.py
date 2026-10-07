"""
Pose Estimator — RTMPose (SimCC) + YOLOX/RTMDet person detector via ONNX Runtime.

Mirrors the AsyncDetector pattern: one decoupled worker thread, newest-frame-wins,
non-blocking get(), runs at configurable interval. Uses SimCC decoding (not heatmaps)
for keypoint localization. Pre/post-processing math adapted from rtmlib (Apache-2.0).

Note: YOLOX detector uses CPUExecutionProvider due to CoreML incompatibility
with dynamic output shapes. RTMPose uses best available provider.
"""
import threading
import time
import os
from pathlib import Path
import cv2
import numpy as np
import onnxruntime as ort

from ..config import (
    POSE_ENABLED, POSE_DET_MODEL, POSE_MODEL, POSE_INTERVAL,
    POSE_INPUT_SIZE, POSE_SIMCC_RATIO, POSE_KPT_THRESH,
    POSE_MAX_PERSONS, POSE_DOWNSCALE_LONGSIDE, POSE_GLOBAL_MAX_INFLIGHT,
    logger
)
from .runtime_service import get_runtime_manager
from . import telemetry

# Caps concurrent heavy det+pose inference across ALL per-camera workers so N
# cameras time-slice the CPU/GPU instead of stampeding it.
_INFLIGHT = threading.Semaphore(max(1, POSE_GLOBAL_MAX_INFLIGHT))


# COCO-17 keypoint indices
L_SH, R_SH, L_EL, R_EL, L_WR, R_WR = 5, 6, 7, 8, 9, 10
L_HIP, R_HIP, L_KN, R_KN, L_AN, R_AN = 11, 12, 13, 14, 15, 16
NOSE = 0


def make_session(model_path, num_threads, providers):
    """Create ONNX Runtime session with optimal settings."""
    so = ort.SessionOptions()
    so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    so.intra_op_num_threads = num_threads
    so.inter_op_num_threads = 1
    so.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    return ort.InferenceSession(model_path, sess_options=so, providers=providers)


# Preprocessing constants (ImageNet mean/std)
MEAN = np.array([123.675, 116.28, 103.53], dtype=np.float32)
STD = np.array([58.395, 57.12, 57.375], dtype=np.float32)


def bbox_xyxy2cs(bbox, padding=1.25):
    """Convert [x1, y1, x2, y2] bbox to center + scale for top-down affine."""
    x1, y1, x2, y2 = bbox
    center = np.array([(x1 + x2) / 2, (y1 + y2) / 2], dtype=np.float32)
    scale = np.array([x2 - x1, y2 - y1], dtype=np.float32) * padding
    return center, scale


def top_down_affine(input_size, center, scale, img):
    """Compute affine transform for top-down pose estimation crop."""
    w, h = input_size
    aspect = w / h
    bw, bh = scale
    if bw > aspect * bh:
        bh = bw / aspect
    else:
        bw = bh * aspect
    scale = np.array([bw, bh], dtype=np.float32)
    warp_size = (int(w), int(h))
    src = np.zeros((3, 2), np.float32)
    dst = np.zeros((3, 2), np.float32)
    src[0] = center
    src[1] = center + np.array([0, -scale[1] * 0.5], np.float32)
    src[2] = center + np.array([-scale[0] * 0.5, 0], np.float32)
    dst[0] = [w * 0.5, h * 0.5]
    dst[1] = [w * 0.5, 0]
    dst[2] = [0, h * 0.5]
    M = cv2.getAffineTransform(src, dst)
    out = cv2.warpAffine(img, M, warp_size, flags=cv2.INTER_LINEAR)
    return out, scale


def preprocess(img, bbox, input_size=POSE_INPUT_SIZE):
    """Preprocess person crop for RTMPose: affine warp -> normalize -> NCHW."""
    center, scale = bbox_xyxy2cs(bbox)
    resized, scale = top_down_affine(input_size, center, scale, img)
    x = (resized.astype(np.float32) - MEAN) / STD
    x = x.transpose(2, 0, 1)[None]  # NCHW
    return x, center, scale


def get_simcc_maximum(simcc_x, simcc_y):
    """Decode SimCC outputs: argmax over X and Y logits, divide by split_ratio."""
    x_locs = np.argmax(simcc_x, axis=1).astype(np.float32)
    y_locs = np.argmax(simcc_y, axis=1).astype(np.float32)
    locs = np.stack([x_locs, y_locs], axis=-1)  # (K, 2)
    max_x = np.amax(simcc_x, axis=1)
    max_y = np.amax(simcc_y, axis=1)
    scores = 0.5 * (max_x + max_y)
    locs[scores <= 0.] = -1
    return locs, scores


def postprocess(outputs, model_input_size, center, scale, simcc_split_ratio=POSE_SIMCC_RATIO):
    """Map SimCC argmax locations back to original image coordinates."""
    simcc_x, simcc_y = outputs  # each (1, K, W)
    locs, scores = get_simcc_maximum(simcc_x[0], simcc_y[0])
    keypoints = locs / simcc_split_ratio
    w, h = model_input_size
    keypoints = keypoints / [w, h] * scale
    keypoints = keypoints + center - scale / 2
    return keypoints, scores  # (K,2) image coords, (K,) confidences


def decode_yolox(dets, labels, orig_shape, input_shape=(416, 416), conf_thresh=0.05, nms_thresh=0.45):
    """Decode YOLOX-nano end2end output to person boxes in original image coords.
    
    End2end output format:
      dets:  [1, N, 5] -> [x1, y1, x2, y2, score] in padded model input coords
      labels: [1, N] -> class ids
    
    Maps boxes from padded/resized coords back to original image.
    """
    if dets.ndim == 3:
        dets = dets[0]
    if labels.ndim == 2:
        labels = labels[0]
    
    oh, ow = orig_shape
    ih, iw = input_shape
    scale = min(iw / ow, ih / oh)
    new_w, new_h = int(ow * scale), int(oh * scale)
    pad_w, pad_h = (iw - new_w) // 2, (ih - new_h) // 2
    
    boxes = []
    scores = []
    for det, lbl in zip(dets, labels):
        if lbl != 0:  # COCO class 0 = person
            continue
        score = det[4]
        if score < conf_thresh:
            continue
        x1, y1, x2, y2 = det[:4]
        # Map from padded coords to original
        x1 = (x1 - pad_w) / scale
        y1 = (y1 - pad_h) / scale
        x2 = (x2 - pad_w) / scale
        y2 = (y2 - pad_h) / scale
        # Clamp
        x1, y1 = max(0, x1), max(0, y1)
        x2, y2 = min(ow, x2), min(oh, y2)
        if x2 <= x1 or y2 <= y1:
            continue
        boxes.append([x1, y1, x2, y2])
        scores.append(score)
    
    if not boxes:
        return np.empty((0, 4), dtype=np.float32)
    
    boxes = np.array(boxes, dtype=np.float32)
    scores = np.array(scores, dtype=np.float32)
    
    # NMS
    indices = cv2.dnn.NMSBoxes(boxes.tolist(), scores.tolist(), conf_thresh, nms_thresh)
    if len(indices) == 0:
        return np.empty((0, 4), dtype=np.float32)
    indices = indices.flatten() if isinstance(indices, np.ndarray) else [indices]
    return boxes[indices]


class PoseModelBundle:
    """Process-wide holder for the two heavy ONNX Runtime sessions.

    RTMPose-m (~54 MB) + YOLOX-nano (~3.7 MB) are loaded once and shared by every
    per-camera PoseEstimator worker. ORT InferenceSession.run() is safe to call
    concurrently from multiple threads, so N camera workers share one weight copy
    instead of loading N sessions.
    """

    def __init__(self, det_path=None, pose_path=None, providers=None, num_threads=None):
        n = num_threads or int(os.getenv("OMP_NUM_THREADS", os.cpu_count() or 2))
        self.det_path = det_path or POSE_DET_MODEL
        self.pose_path = pose_path or POSE_MODEL
        # YOLOX detector MUST use CPUExecutionProvider — CoreML fails with dynamic shapes
        self.det_providers = ['CPUExecutionProvider']
        self.pose_providers = providers or get_runtime_manager().get_providers()
        self.det = make_session(self.det_path, n, self.det_providers)
        self.pose = make_session(self.pose_path, n, self.pose_providers)
        self.det_input_name = self.det.get_inputs()[0].name
        self.pose_input_name = self.pose.get_inputs()[0].name
        logger.info(
            f'PoseModelBundle: loaded detector={self.det_path} (CPU), '
            f'pose={self.pose_path} ({self.pose_providers})'
        )


_model_bundle = None
_bundle_lock = threading.Lock()


def get_pose_model_bundle():
    """Get (or build once) the shared pose model bundle. Returns None if models
    are missing / fail to load — callers then leave pose off for that camera."""
    global _model_bundle
    with _bundle_lock:
        if _model_bundle is None:
            try:
                _model_bundle = PoseModelBundle()
            except Exception as e:
                logger.error(f'PoseModelBundle: failed to load models: {e}')
                _model_bundle = None
        return _model_bundle


def reset_pose_models():
    """Drop the shared models so they rebuild (e.g. on runtime provider change)."""
    global _model_bundle
    with _bundle_lock:
        _model_bundle = None
    _reset_yolo_models()


class _SkipCycle(Exception):
    """Internal: drop this inference cycle without touching the result slot."""


def _clean_skeleton(bbox, kpts, sc):
    """Reject garbage skeletons and clamp keypoints into the person box.

    Fixes 'lines drawn on random objects': a skeleton is kept only if it has
    enough confident joints, its box is a plausible person shape, and its
    keypoints actually sit inside/near that box.
    """
    x1, y1, x2, y2 = bbox
    bw, bh = max(1.0, x2 - x1), max(1.0, y2 - y1)
    # a person box is taller-ish and not a sliver
    if bw < 12 or bh < 24 or (bw / bh) > 2.6:
        return None
    valid = sc > POSE_KPT_THRESH
    if int(valid.sum()) < 6:
        return None
    # torso keypoints (shoulders + hips) must be present — no torso, no skeleton
    torso_idx = [5, 6, 11, 12]
    if sum(1 for i in torso_idx if valid[i]) < 3:
        return None
    # fraction of confident joints that fall inside the (padded) person box
    px1, py1 = x1 - 0.15 * bw, y1 - 0.15 * bh
    px2, py2 = x2 + 0.15 * bw, y2 + 0.15 * bh
    inside = 0
    for i in range(len(kpts)):
        if not valid[i]:
            continue
        kx, ky = kpts[i]
        if px1 <= kx <= px2 and py1 <= ky <= py2:
            inside += 1
    if inside < max(5, int(0.6 * valid.sum())):
        return None
    return valid


class PoseEstimator(threading.Thread):
    """Per-camera background worker: person detection + pose estimation.

    Engine-agnostic: `infer(frame) -> list[(bbox, kpts(17,2), sc(17,), valid(17,))]`
    is supplied at construction (RTMPose+ONNX or YOLOv8-pose). One decoupled
    thread, newest-frame-wins, non-blocking get(), runs at a configurable interval.
    """

    def __init__(self, infer, camera_id=None, interval=None, engine='rtmpose'):
        super().__init__(daemon=True, name=f'pose-{camera_id}')
        self._infer = infer
        self._camera_id = camera_id
        self._interval = interval or POSE_INTERVAL
        self.engine = engine
        self._enabled = infer is not None
        self._latest = None
        self._lock = threading.Lock()
        self._result = []
        self._running = self._enabled

    def submit(self, frame):
        if not self._enabled:
            return
        with self._lock:
            self._latest = frame

    def get(self):
        with self._lock:
            return list(self._result)

    def stop(self):
        self._running = False

    def run(self):
        if not self._enabled:
            return
        while self._running:
            with self._lock:
                frame = None if self._latest is None else self._latest.copy()
            if frame is None:
                time.sleep(0.005)
                continue
            t0 = time.time()
            out = []
            acquired = _INFLIGHT.acquire(timeout=self._interval * 2 + 0.5)
            try:
                if not acquired:
                    raise _SkipCycle()
                raw = self._infer(frame) or []
                # sanity-gate every skeleton before it can be drawn
                for bbox, kpts, sc, _valid in raw:
                    v = _clean_skeleton(bbox, kpts, sc)
                    if v is not None:
                        out.append((bbox, kpts, sc, v))
            except _SkipCycle:
                out = None
            except Exception as e:
                logger.warning(f'[pose-{self._camera_id}/{self.engine}] infer error: {e!r}')
                out = []
                telemetry.record_error('pose', str(e))
            finally:
                if acquired:
                    _INFLIGHT.release()
            if out is not None:
                with self._lock:
                    self._result = out
                telemetry.record_latency('pose', time.time() - t0)
            dt = time.time() - t0
            time.sleep(max(0.0, self._interval - dt))


# ── RTMPose (ONNX) inference path ───────────────────────────────────────────────
def _make_rtmpose_infer(bundle: 'PoseModelBundle', camera_id=None):
    det = bundle.det
    pose = bundle.pose
    det_input_name = bundle.det_input_name
    pose_input_name = bundle.pose_input_name

    def infer(frame):
        oh, ow = frame.shape[:2]
        ds = 1.0
        if POSE_DOWNSCALE_LONGSIDE and max(oh, ow) > POSE_DOWNSCALE_LONGSIDE:
            ds = POSE_DOWNSCALE_LONGSIDE / float(max(oh, ow))
            frame = cv2.resize(frame, (int(ow * ds), int(oh * ds)))
        h, w = frame.shape[:2]
        try:
            scale = min(416 / h, 416 / w)
            new_h, new_w = int(h * scale), int(w * scale)
            resized = cv2.resize(frame, (new_w, new_h))
            det_input = np.full((416, 416, 3), 114.0, dtype=np.float32)
            pad_h, pad_w = (416 - new_h) // 2, (416 - new_w) // 2
            det_input[pad_h:pad_h+new_h, pad_w:pad_w+new_w] = resized
            det_input = det_input.transpose(2, 0, 1)[None]
            det_output = det.run(None, {det_input_name: det_input})
            boxes = decode_yolox(det_output[0], det_output[1], (h, w), input_shape=(416, 416))
        except Exception as e:
            logger.debug(f'[pose-{camera_id}] detection error: {e}')
            boxes = np.empty((0, 4), dtype=np.float32)
        if len(boxes) > POSE_MAX_PERSONS > 0:
            areas = (boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1])
            boxes = boxes[np.argsort(areas)[::-1][:POSE_MAX_PERSONS]]
        out = []
        for box in boxes:
            x1, y1, x2, y2 = map(int, box)
            x1, y1 = max(0, x1), max(0, y1)
            x2, y2 = min(w, x2), min(h, y2)
            if x2 <= x1 or y2 <= y1:
                continue
            bbox = [float(x1), float(y1), float(x2), float(y2)]
            try:
                x, center, scale = preprocess(frame, bbox)
                sx, sy = pose.run(None, {pose_input_name: x})
                kpts, sc = postprocess((sx, sy), POSE_INPUT_SIZE, center, scale)
                if ds != 1.0:
                    kpts = kpts / ds
                    bbox = [c / ds for c in bbox]
                out.append((bbox, kpts, sc, sc > POSE_KPT_THRESH))
            except Exception as e:
                logger.debug(f'[pose-{camera_id}] pose error: {e}')
                continue
        return out

    return infer


# ── YOLOv8-pose (ultralytics) inference path ───────────────────────────────────
_yolo_models: dict = {}
_yolo_lock = threading.Lock()


def _get_yolo_pose(engine: str):
    """Load + cache a YOLOv8-pose model per weight file (shared across cameras)."""
    from ..config import POSE_ENGINES
    # POSE_ENGINES[...]['file'] is already an absolute path for yolov8n/yolov8m
    # (built from DOWNLOADABLE_MODEL_DIR in config.py) — joining it against
    # BASE_DIR here used to silently break the moment this backend wasn't
    # launched from the repo root (a packaged/frozen build, for instance).
    path = Path(POSE_ENGINES.get(engine, POSE_ENGINES['yolov8n'])['file'])
    with _yolo_lock:
        if engine in _yolo_models:
            return _yolo_models[engine]
        try:
            from ultralytics import YOLO
            if not path.is_file():
                logger.error(f'YOLO pose weights not found: {path}')
                _yolo_models[engine] = None
                return None
            dev = get_runtime_manager().get_torch_device()
            model = YOLO(str(path))
            _yolo_models[engine] = (model, dev)
            logger.info(f'YOLOv8 pose loaded: {path.name} on {dev}')
            return _yolo_models[engine]
        except Exception as e:
            logger.error(f'YOLOv8 pose load failed ({engine}): {e}')
            _yolo_models[engine] = None
            return None


def _make_yolo_infer(bundle, camera_id=None):
    model, dev = bundle
    imgsz = 640

    def infer(frame):
        res = model.predict(source=frame, classes=[0], conf=0.30, iou=0.5,
                            imgsz=imgsz, max_det=POSE_MAX_PERSONS, device=dev, verbose=False)
        if not res:
            return []
        r = res[0]
        if r.boxes is None or len(r.boxes) == 0:
            return []
        xyxy = r.boxes.xyxy.cpu().numpy()
        if r.keypoints is not None and r.keypoints.data is not None:
            kdata = r.keypoints.data.cpu().numpy()  # (N,17,3)
        else:
            kdata = np.zeros((len(xyxy), 17, 3), dtype=np.float32)
        out = []
        for i in range(len(xyxy)):
            kp = kdata[i]
            sc = kp[:, 2] if kp.shape[1] >= 3 else np.ones(17, dtype=np.float32)
            out.append(([float(c) for c in xyxy[i]], kp[:, :2].astype(np.float32),
                        sc.astype(np.float32), sc > POSE_KPT_THRESH))
        return out

    return infer


def _reset_yolo_models():
    with _yolo_lock:
        _yolo_models.clear()


def create_pose_estimator(camera_id=None, interval=None, engine=None):
    """Build + start a per-camera PoseEstimator for the requested engine.
    Returns None if that engine's model is unavailable."""
    from ..config import get_pose_engine
    engine = (engine or get_pose_engine()).lower()
    if engine == 'rtmpose':
        bundle = get_pose_model_bundle()
        if bundle is None:
            return None
        infer = _make_rtmpose_infer(bundle, camera_id)
    else:
        yb = _get_yolo_pose(engine)
        if yb is None:
            logger.warning(f'engine {engine} unavailable — falling back to rtmpose')
            bundle = get_pose_model_bundle()
            if bundle is None:
                return None
            infer, engine = _make_rtmpose_infer(bundle, camera_id), 'rtmpose'
        else:
            infer = _make_yolo_infer(yb, camera_id)
    pe = PoseEstimator(infer, camera_id=camera_id, interval=interval, engine=engine)
    pe.start()
    return pe


# ── Legacy single-instance shim (kept for callers that predate per-camera pose) ─
_pose_estimator = None


def get_pose_estimator():
    global _pose_estimator
    if _pose_estimator is None or not _pose_estimator.is_alive():
        _pose_estimator = create_pose_estimator(camera_id='legacy')
    return _pose_estimator


def reset_pose_estimator():
    global _pose_estimator
    if _pose_estimator is not None:
        try:
            _pose_estimator.stop()
            _pose_estimator.join(timeout=2.0)
        except Exception:
            pass
        _pose_estimator = None
    reset_pose_models()