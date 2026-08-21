"""
Activity Classifier — rolling keypoint buffer + rule-based classifier + hysteresis FSM.

Phase 0: zero-training rule classifier per role (carpenter, welder, security, laborer).
Normalises all features by torso length so results are distance/zoom invariant.
Outputs smoothed state transitions (working / idle) — not per-frame spam.
"""
import time
import numpy as np
from collections import deque, Counter
from dataclasses import dataclass, field
from typing import Optional, Dict, List, Tuple

from ..config import IDLE_GRACE_SECONDS, logger


# COCO-17 keypoint indices
NOSE = 0
L_SH, R_SH, L_EL, R_EL, L_WR, R_WR = 5, 6, 7, 8, 9, 10
L_HIP, R_HIP, L_KN, R_KN, L_AN, R_AN = 11, 12, 13, 14, 15, 16


# Skeleton connections for drawing (COCO-17)
SKELETON_EDGES = [
    (NOSE, L_SH), (NOSE, R_SH),
    (L_SH, R_SH), (L_SH, L_HIP), (R_SH, R_HIP),
    (L_HIP, R_HIP),
    (L_SH, L_EL), (L_EL, L_WR),
    (R_SH, R_EL), (R_EL, R_WR),
    (L_HIP, L_KN), (L_KN, L_AN),
    (R_HIP, R_KN), (R_KN, R_AN),
]


def torso_len(kp: np.ndarray) -> float:
    """Torso length = distance between shoulder midpoint and hip midpoint."""
    sh = (kp[L_SH] + kp[R_SH]) / 2
    hip = (kp[L_HIP] + kp[R_HIP]) / 2
    return max(np.linalg.norm(sh - hip), 1e-3)


def angle(a: np.ndarray, b: np.ndarray, c: np.ndarray) -> float:
    """Angle at point b (in degrees). a-b-c are 2D points."""
    ba, bc = a - b, c - b
    cos = np.dot(ba, bc) / (np.linalg.norm(ba) * np.linalg.norm(bc) + 1e-6)
    return np.degrees(np.arccos(np.clip(cos, -1, 1)))


@dataclass
class Track:
    """Per-person keypoint rolling buffer and feature extractor."""
    track_id: int
    person_id: Optional[int] = None
    role: str = "laborer"  # carpenter | welder | security | laborer
    buf: deque = field(default_factory=lambda: deque(maxlen=30))  # ~1.5s at 20 Hz
    fsm: 'ActivityFSM' = field(default_factory=lambda: ActivityFSM())
    last_update: float = 0.0
    
    def add(self, kp: np.ndarray, sc: np.ndarray, valid: np.ndarray):
        """Add frame keypoints to buffer."""
        self.buf.append((kp.copy(), sc.copy(), valid.copy()))
        self.last_update = time.time()
    
    def features(self) -> Optional[Dict[str, float]]:
        """Extract normalised features from rolling buffer."""
        kps_valid = [(k, s, v) for k, s, v in self.buf if v.any()]
        if len(kps_valid) < 5:
            return None
        
        kps = [k for k, _, _ in kps_valid]
        T = torso_len(kps[-1])
        
        # 1. Motion energy: mean per-joint velocity normalised by torso
        vel = [np.linalg.norm(kps[i] - kps[i-1], axis=1) for i in range(1, len(kps))]
        motion = float(np.mean(vel)) / T
        
        # 2. Wrist oscillation (hammering, sawing)
        wr_y = np.array([(k[L_WR][1] + k[R_WR][1]) / 2 for k in kps])
        wrist_osc = float(np.std(wr_y)) / T
        
        # 3. Elbow angle (last frame) - min of both arms
        k = kps[-1]
        elbow = min(angle(k[L_SH], k[L_EL], k[L_WR]), angle(k[R_SH], k[R_EL], k[R_WR]))
        
        # 4. Knee angle (last frame) - min of both legs
        knee = min(angle(k[L_HIP], k[L_KN], k[L_AN]), angle(k[R_HIP], k[R_KN], k[R_AN]))
        
        # 5. Torso lean from vertical
        sh = (k[L_SH] + k[R_SH]) / 2
        hip = (k[L_HIP] + k[R_HIP]) / 2
        lean = angle(sh + np.array([0, -1.0]), hip, sh)
        
        # 6. Vertical hip displacement (lifting, bending)
        hip_y = np.array([(k2[L_HIP][1] + k2[R_HIP][1]) / 2 for k2 in kps])
        hip_disp = float(hip_y.max() - hip_y.min()) / T
        
        # 7. Centroid displacement (walking, patrolling)
        cen = np.array([k2[[L_HIP, R_HIP, L_SH, R_SH]].mean(0) for k2 in kps])
        centroid_disp = float(np.linalg.norm(cen[-1] - cen[0])) / T
        
        return dict(
            motion=motion, wrist_osc=wrist_osc, elbow=elbow,
            knee=knee, lean=lean, hip_disp=hip_disp, centroid=centroid_disp
        )
    
    def classify(self) -> str:
        """Rule-based activity classification per role."""
        f = self.features()
        if f is None:
            return "unknown"
        
        role = self.role
        
        if role == "carpenter":
            if f["wrist_osc"] > 0.08 and f["motion"] > 0.05:
                return "working"   # hammer / saw
            if f["lean"] > 25 and f["motion"] > 0.03:
                return "working"   # measuring / fitting
            if f["motion"] < 0.015:
                return "idle"
            return "working"
        
        if role == "welder":
            if f["knee"] < 140 and f["motion"] < 0.03 and f["lean"] > 15:
                return "working"   # steady crouch, torch
            if f["motion"] < 0.012:
                return "idle"
            return "working"
        
        if role == "security":
            if f["centroid"] > 0.6:
                return "working"   # patrolling
            if f["lean"] < 15 and f["motion"] < 0.02:
                return "working"   # standing watch (alert)
            if f["motion"] < 0.01:
                return "idle"      # slouched / phone
            return "idle"
        
        if role == "laborer":
            if f["hip_disp"] > 0.15 or f["lean"] > 30:
                return "working"   # lifting / bending
            if f["centroid"] > 0.5:
                return "working"   # carrying
            if f["motion"] < 0.015:
                return "idle"
            return "working"
        
        return "unknown"


class ActivityFSM:
    """State machine with N-of-M voting, minimum dwell, and idle grace period."""
    
    def __init__(self, n: int = 6, m: int = 10, min_dwell: float = 3.0, idle_grace: float = IDLE_GRACE_SECONDS):
        self.window = deque(maxlen=m)
        self.n = n
        self.m = m
        self.min_dwell = min_dwell
        self.idle_grace = idle_grace
        self.state = "unknown"
        self.since = time.time()
        self.idle_start = None
    
    def update(self, raw: str) -> str:
        """Feed raw classification, return smoothed state."""
        self.window.append(raw)
        cand, cnt = Counter(self.window).most_common(1)[0]
        now = time.time()
        
        if cand != self.state and cnt >= self.n and (now - self.since) >= self.min_dwell:
            if cand == "idle":
                self.idle_start = self.idle_start or now
                if now - self.idle_start < self.idle_grace:
                    return self.state  # within grace — keep prior state
            else:
                self.idle_start = None
            self.state, self.since = cand, now
        
        if cand != "idle":
            self.idle_start = None
        return self.state
    
    def force_state(self, state: str):
        """Force state (e.g., on role change)."""
        self.state = state
        self.since = time.time()
        self.idle_start = None
        self.window.clear()


def match_face_to_skeleton(face_boxes: List[List[float]], skeletons: List[Tuple]) -> Dict[int, int]:
    """Match each face box (carrying identity) to a skeleton using head keypoints.
    
    Args:
        face_boxes: List of [x1, y1, x2, y2] for each detected face
        skeletons: List of (bbox, keypoints, scores, valid) from PoseEstimator
    
    Returns:
        Dict mapping skeleton_index -> face_index
    """
    pairs = {}
    for si, (_, kpts, sc, valid) in enumerate(skeletons):
        head_idx = [NOSE, 1, 2, 3, 4]  # nose, eyes, ears
        head = kpts[head_idx][valid[head_idx]]
        if len(head) == 0:
            continue
        hc = head.mean(0)  # head centroid
        
        best, bestd = None, 1e9
        for fi, fb in enumerate(face_boxes):
            fc = np.array([(fb[0] + fb[2]) / 2, (fb[1] + fb[3]) / 2])  # face center
            d = np.linalg.norm(fc - hc)
            if d < bestd:
                bestd, best = d, fi
        
        if best is not None and bestd < 120:  # px threshold; could scale by torso
            pairs[si] = best
    return pairs


class ActivityManager:
    """Manages per-track activity classification and state persistence."""
    
    def __init__(self):
        self.tracks: Dict[int, Track] = {}  # track_id -> Track
        self.next_track_id = 1
        self._person_role_cache: Dict[int, str] = {}  # person_id -> role
    
    def set_person_role(self, person_id: int, role: str):
        """Update role cache for a person."""
        self._person_role_cache[person_id] = role
        # Update existing tracks
        for track in self.tracks.values():
            if track.person_id == person_id:
                track.role = role
                track.fsm.force_state("unknown")  # reset on role change
    
    def get_person_role(self, person_id: int) -> str:
        return self._person_role_cache.get(person_id, "laborer")
    
    def update(self, skeletons: List[Tuple], face_boxes: List[List[float]], 
               face_person_ids: List[Optional[int]]) -> List[Dict]:
        """Process new pose + face results, return activity states for logging."""
        now = time.time()
        results = []
        
        # Match skeletons to faces
        matches = match_face_to_skeleton(face_boxes, skeletons)
        
        # Associate skeletons with tracks (greedy nearest-neighbour on centroid)
        used_tracks = set()
        for si, (bbox, kpts, sc, valid) in enumerate(skeletons):
            if not valid.any():
                continue
            
            # Compute skeleton centroid
            centroid = kpts[[L_HIP, R_HIP, L_SH, R_SH]].mean(0)
            
            best_tid, best_dist = None, 1e9
            for tid, track in self.tracks.items():
                if tid in used_tracks:
                    continue
                if track.buf:
                    last_kp = track.buf[-1][0]
                    last_centroid = last_kp[[L_HIP, R_HIP, L_SH, R_SH]].mean(0)
                    d = np.linalg.norm(centroid - last_centroid)
                    if d < best_dist and d < 200:  # motion gate
                        best_dist, best_tid = d, tid
            
            if best_tid is None:
                # New track
                best_tid = self.next_track_id
                self.next_track_id += 1
                self.tracks[best_tid] = Track(best_tid)
            
            used_tracks.add(best_tid)
            track = self.tracks[best_tid]
            
            # Update track with new keypoints
            track.add(kpts, sc, valid)
            
            # Assign identity if matched to a face
            if si in matches:
                fi = matches[si]
                pid = face_person_ids[fi] if fi < len(face_person_ids) else None
                if pid is not None:
                    track.person_id = pid
                    track.role = self.get_person_role(pid)
            
            # Classify and smooth
            raw = track.classify()
            smoothed = track.fsm.update(raw)
            
            results.append({
                "track_id": best_tid,
                "person_id": track.person_id,
                "role": track.role,
                "raw": raw,
                "state": smoothed,
                "confidence": 0.8 if raw != "unknown" else 0.3,  # placeholder
                "bbox": bbox,
                "keypoints": kpts,
                "scores": sc,
                "valid": valid,
            })
        
        # Cull stale tracks
        stale = [tid for tid, tr in self.tracks.items() if now - tr.last_update > 2.0]
        for tid in stale:
            del self.tracks[tid]
        
        return results


# Global singleton
_activity_manager = None

def get_activity_manager() -> ActivityManager:
    global _activity_manager
    if _activity_manager is None:
        _activity_manager = ActivityManager()
    return _activity_manager

def reset_activity_manager():
    global _activity_manager
    _activity_manager = None