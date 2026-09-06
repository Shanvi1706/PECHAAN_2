"""
Gesture estimators for the offline video-analysis pipeline.

SmokingDetector — a temporal smoother over a per-frame "hand held to mouth with
low body/limb motion" boolean. It is an APPROXIMATE, AI-assisted estimate for
human review: no cigarette object is detected, and drinking / phone calls / eating
can trigger it. Mirrors PostureSmoother (majority vote + minimum dwell).
"""
from collections import deque, Counter
from typing import Optional

from .config import GestureConfig


class SmokingDetector:
    def __init__(self, cfg: GestureConfig):
        self.cfg = cfg
        self.votes: deque = deque(maxlen=max(3, cfg.vote_window))
        self.is_smoking: bool = False
        self._candidate: Optional[bool] = None
        self._candidate_since_ts: float = 0.0

    def update(self, hand_at_mouth: bool, body_speed: float, limb_speed: float, timestamp: float) -> bool:
        if not self.cfg.smoking_enabled:
            return False

        quiet = body_speed <= self.cfg.body_speed_max and limb_speed <= self.cfg.limb_speed_max
        self.votes.append(bool(hand_at_mouth and quiet))

        held = sum(1 for v in self.votes if v)
        frac = held / len(self.votes) if self.votes else 0.0
        target = frac >= self.cfg.min_hold_fraction

        if target == self.is_smoking:
            self._candidate = None
            return self.is_smoking

        if self._candidate != target:
            self._candidate = target
            self._candidate_since_ts = timestamp
        elif (timestamp - self._candidate_since_ts) >= self.cfg.min_dwell_seconds:
            self.is_smoking = target
            self._candidate = None

        return self.is_smoking
