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
import cv2
import numpy as np
import onnxruntime as ort

from ..config import (
    POSE_ENABLED, POSE_DET_MODEL, POSE_MODEL, POSE_INTERVAL,
    POSE_INPUT_SIZE, POSE_SIMCC_RATIO, POSE_KPT_THRESH,
    logger
)
from .runtime_service import get_runtime_manager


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


class PoseEstimator(threading.Thread):
    """Background thread for person detection + pose estimation.
    
    Usage:
        pe = PoseEstimator(det_path, pose_path, providers)
        pe.submit(frame)  # non-blocking
        result = pe.get()  # latest results: list of (bbox, keypoints, scores)
    
    Note: YOLOX detector forced to CPUExecutionProvider due to CoreML
    incompatibility with dynamic output shapes. RTMPose uses best available provider.
    """
    
    def __init__(self, det_path=None, pose_path=None, providers=None, num_threads=None, interval=None):
        super().__init__(daemon=True)
        self._enabled = POSE_ENABLED
        if not self._enabled:
            self._running = False
            return
        
        n = num_threads or int(os.getenv("OMP_NUM_THREADS", os.cpu_count() or 2))
        runtime_providers = providers or get_runtime_manager().get_providers()
        self._det_path = det_path or POSE_DET_MODEL
        self._pose_path = pose_path or POSE_MODEL
        self._interval = interval or POSE_INTERVAL
        
        # YOLOX detector MUST use CPUExecutionProvider — CoreML fails with dynamic output shapes
        self._det_providers = ['CPUExecutionProvider']
        # RTMPose can use best available provider (CoreML on Apple Silicon, CPU otherwise)
        self._pose_providers = runtime_providers
        
        # Load sessions
        try:
            self._det = make_session(self._det_path, n, self._det_providers)
            self._pose = make_session(self._pose_path, n, self._pose_providers)
            logger.info(f'PoseEstimator: loaded detector={self._det_path} (CPU), pose={self._pose_path} ({self._pose_providers})')
        except Exception as e:
            logger.error(f'PoseEstimator: failed to load models: {e}')
            self._enabled = False
            self._running = False
            return
        
        self._latest = None
        self._lock = threading.Lock()
        self._result = []  # list of (bbox, keypoints, scores)
        self._running = True
    
    def submit(self, frame):
        """Submit a frame for processing (newest-frame-wins, non-blocking)."""
        if not self._enabled:
            return
        with self._lock:
            self._latest = frame
    
    def get(self):
        """Get latest pose results. Returns list of (bbox, keypoints, scores)."""
        with self._lock:
            return list(self._result)
    
    def stop(self):
        self._running = False
    
    def run(self):
        if not self._enabled:
            return
        
        det_input_name = self._det.get_inputs()[0].name
        pose_input_name = self._pose.get_inputs()[0].name
        
        while self._running:
            with self._lock:
                frame = None if self._latest is None else self._latest.copy()
            if frame is None:
                time.sleep(0.005)
                continue
            
            t0 = time.time()
            
            # Person detection with correct preprocessing (per pipeline.json)
            try:
                h, w = frame.shape[:2]
                # Resize keeping aspect ratio
                scale = min(416 / h, 416 / w)
                new_h, new_w = int(h * scale), int(w * scale)
                resized = cv2.resize(frame, (new_w, new_h))
                # Pad to square with 114.0
                det_input = np.full((416, 416, 3), 114.0, dtype=np.float32)
                pad_h, pad_w = (416 - new_h) // 2, (416 - new_w) // 2
                det_input[pad_h:pad_h+new_h, pad_w:pad_w+new_w] = resized
                # NCHW, no normalization (mean=0, std=1)
                det_input = det_input.transpose(2, 0, 1)[None]
                
                det_output = self._det.run(None, {det_input_name: det_input})
                boxes = decode_yolox(det_output[0], det_output[1], (h, w), input_shape=(416, 416))
            except Exception as e:
                logger.debug(f'PoseEstimator detection error: {e}')
                boxes = np.empty((0, 4), dtype=np.float32)
            
            # Pose estimation for each person
            out = []
            for box in boxes:
                x1, y1, x2, y2 = map(int, box)
                # Clamp to image bounds
                x1, y1 = max(0, x1), max(0, y1)
                x2, y2 = min(w, x2), min(h, y2)
                if x2 <= x1 or y2 <= y1:
                    continue
                
                bbox = [float(x1), float(y1), float(x2), float(y2)]
                try:
                    x, center, scale = preprocess(frame, bbox)
                    sx, sy = self._pose.run(None, {pose_input_name: x})
                    kpts, sc = postprocess((sx, sy), POSE_INPUT_SIZE, center, scale)
                    # Filter low-confidence keypoints
                    valid = sc > POSE_KPT_THRESH
                    out.append((bbox, kpts, sc, valid))
                except Exception as e:
                    logger.debug(f'PoseEstimator pose error: {e}')
                    continue
            
            with self._lock:
                self._result = out
            
            dt = time.time() - t0
            time.sleep(max(0.0, self._interval - dt))


def get_pose_estimator():
    """Get or create the singleton PoseEstimator."""
    global _pose_estimator
    if _pose_estimator is None:
        _pose_estimator = PoseEstimator()
        _pose_estimator.start()
    return _pose_estimator


def reset_pose_estimator():
    """Reset the pose estimator (e.g., when runtime providers change)."""
    global _pose_estimator
    if _pose_estimator is not None:
        _pose_estimator.stop()
        _pose_estimator.join(timeout=2.0)
        _pose_estimator = None


_pose_estimator = None