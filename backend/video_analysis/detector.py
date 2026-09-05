import logging
import os
from pathlib import Path
from typing import List, Dict, Any, Optional
import numpy as np
import torch

from .config import VideoAnalysisConfig

logger = logging.getLogger("pechaan.video_analysis.detector")


class MultiPersonPoseDetector:
    """
    Multi-Person Pose Detector & Tracker using YOLOv8-pose + ByteTrack.
    Guarantees tracking and feature extraction for ALL persons in the frame.
    """

    def __init__(self, config: VideoAnalysisConfig):
        self.config = config
        self.device = self._resolve_device(config.model.device)
        self.model = self._load_model()
        self.imgsz = config.model.imgsz_cpu if self.device == "cpu" else config.model.imgsz
        self._next_fallback_id = 10000

    def _resolve_device(self, user_device: str) -> str:
        if user_device != "auto":
            return user_device
        if torch.cuda.is_available():
            return "cuda:0"
        if torch.backends.mps.is_available():
            return "mps"
        return "cpu"

    def _load_model(self):
        from ultralytics import YOLO

        primary_path = Path(self.config.model.pose_weights)
        fallback_path = Path(self.config.model.pose_weights_fallback)

        chosen_path = primary_path
        if self.device == "cpu" and fallback_path.is_file():
            logger.info("Running on CPU: using lightweight model %s", fallback_path)
            chosen_path = fallback_path
        elif not primary_path.is_file() and fallback_path.is_file():
            logger.warning("Primary model %s not found. Using fallback %s", primary_path, fallback_path)
            chosen_path = fallback_path

        logger.info("Loading YOLO Pose model from %s on %s", chosen_path, self.device)
        model = YOLO(str(chosen_path))
        if self.device.startswith("cuda"):
            try:
                model.to(self.device)
                model.model.half()
            except Exception as e:
                logger.warning("Could not set FP16 on CUDA: %s", e)
        return model

    def track(self, frame: np.ndarray, persist: bool = True) -> List[Dict[str, Any]]:
        """
        Track all persons in a single frame.
        CRITICAL: Never indexes [0] alone; iterates ALL detected bounding boxes and keypoints.
        """
        if frame is None or frame.size == 0:
            return []

        results = self.model.track(
            source=frame,
            persist=persist,
            classes=[0],  # Person only
            conf=self.config.model.conf,
            iou=self.config.model.iou,
            imgsz=self.imgsz,
            max_det=self.config.model.max_det,
            tracker=self.config.model.tracker,
            device=self.device,
            verbose=False,
        )

        if not results or len(results) == 0:
            return []

        r = results[0]
        people: List[Dict[str, Any]] = []

        if r.boxes is not None and len(r.boxes) > 0:
            xyxy = r.boxes.xyxy.cpu().numpy()  # (N, 4)
            confs = r.boxes.conf.cpu().numpy()  # (N,)

            if r.boxes.id is not None:
                ids = r.boxes.id.int().cpu().numpy()
            else:
                # If tracker hasn't assigned an ID yet, allocate a temporary tracking ID
                ids = np.array([self._alloc_fallback_id() for _ in range(len(xyxy))], dtype=int)

            if r.keypoints is not None and r.keypoints.data is not None:
                kpts = r.keypoints.data.cpu().numpy()  # (N, 17, 3)
            else:
                kpts = np.zeros((len(xyxy), 17, 3), dtype=np.float32)

            # Iterate over EVERY detected person
            for i in range(len(xyxy)):
                track_id = int(ids[i])
                if track_id < 0:
                    track_id = self._alloc_fallback_id()

                people.append({
                    "track_id": track_id,
                    "bbox": [float(c) for c in xyxy[i]],
                    "conf": float(confs[i]),
                    "keypoints": kpts[i],  # (17, 3) where [:, :2] are x,y and [:, 2] is confidence score
                })

        return people

    def _alloc_fallback_id(self) -> int:
        tid = self._next_fallback_id
        self._next_fallback_id += 1
        return tid
