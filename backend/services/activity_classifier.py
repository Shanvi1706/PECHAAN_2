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

from ..config import IDLE_GRACE_SECONDS, MINOR_MOVEMENT_THRESHOLD, LONG_IDLE_THRESHOLD_SECONDS, logger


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
    norm_ba = np.linalg.norm(ba)
    norm_bc = np.linalg.norm(bc)
    if norm_ba < 1e-5 or norm_bc < 1e-5:
        return 180.0
    cos = np.dot(ba, bc) / (norm_ba * norm_bc + 1e-6)
    return float(np.degrees(np.arccos(np.clip(cos, -1.0, 1.0))))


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
        scs = [s for _, s, _ in kps_valid]
        vals = [v for _, _, v in kps_valid]
        T = torso_len(kps[-1])
        
        # 1. Motion energy: mean per-joint velocity normalised by torso
        vel = [np.linalg.norm(kps[i] - kps[i-1], axis=1) for i in range(1, len(kps))]
        motion = float(np.mean(vel)) / T
        
        # 2. Wrist oscillation (hammering, sawing)
        wr_y = np.array([(k[L_WR][1] + k[R_WR][1]) / 2 for k in kps])
        wrist_osc = float(np.std(wr_y)) / T
        
        # 3. Elbow angle (last frame) - min of both arms
        k = kps[-1]
        s = scs[-1]
        v = vals[-1]
        elbow = min(angle(k[L_SH], k[L_EL], k[L_WR]), angle(k[R_SH], k[R_EL], k[R_WR]))
        
        # 4. Knee angles (last frame)
        knee_l = angle(k[L_HIP], k[L_KN], k[L_AN]) if (v[L_HIP] and v[L_KN] and v[L_AN]) else None
        knee_r = angle(k[R_HIP], k[R_KN], k[R_AN]) if (v[R_HIP] and v[R_KN] and v[R_AN]) else None
        if knee_l is not None and knee_r is not None:
            knee = min(knee_l, knee_r)
        elif knee_l is not None:
            knee = knee_l
        elif knee_r is not None:
            knee = knee_r
        else:
            knee = 180.0
            
        # 5. Hip angles (torso to thigh flexion)
        hip_l = angle(k[L_SH], k[L_HIP], k[L_KN]) if (v[L_SH] and v[L_HIP] and v[L_KN]) else None
        hip_r = angle(k[R_SH], k[R_HIP], k[R_KN]) if (v[R_SH] and v[R_HIP] and v[R_KN]) else None
        if hip_l is not None and hip_r is not None:
            hip_flex = min(hip_l, hip_r)
        elif hip_l is not None:
            hip_flex = hip_l
        elif hip_r is not None:
            hip_flex = hip_r
        else:
            hip_flex = 180.0
        
        # 6. Torso lean from vertical
        sh = (k[L_SH] + k[R_SH]) / 2
        hip = (k[L_HIP] + k[R_HIP]) / 2
        lean = angle(sh + np.array([0, -1.0]), hip, sh)
        
        # 7. Vertical hip displacement (lifting, bending)
        hip_y = np.array([(k2[L_HIP][1] + k2[R_HIP][1]) / 2 for k2 in kps])
        hip_disp = float(hip_y.max() - hip_y.min()) / T
        
        # 8. Centroid displacement (walking, patrolling)
        cen = np.array([k2[[L_HIP, R_HIP, L_SH, R_SH]].mean(0) for k2 in kps])
        centroid_disp = float(np.linalg.norm(cen[-1] - cen[0])) / T
        
        # 9. Lower body keypoint visibility & confidence check
        leg_pts = [L_HIP, R_HIP, L_KN, R_KN, L_AN, R_AN]
        leg_conf = float(np.mean([np.mean(s_i[leg_pts]) for s_i in scs]))
        leg_valid_ratio = float(np.mean([np.mean(v_i[leg_pts]) for v_i in vals]))
        
        return dict(
            motion=motion, wrist_osc=wrist_osc, elbow=elbow,
            knee=knee, hip_flex=hip_flex, lean=lean,
            hip_disp=hip_disp, centroid=centroid_disp,
            leg_conf=leg_conf, leg_valid_ratio=leg_valid_ratio
        )
    
    def classify_posture(self) -> str:
        """Classify posture: standing | sitting | unclear."""
        f = self.features()
        if f is None:
            return "unclear"
        
        # If lower body keypoints are largely occluded or low confidence, return unclear
        if f["leg_valid_ratio"] < 0.40 or f["leg_conf"] < 0.25:
            return "unclear"
        
        knee = f["knee"]
        hip_flex = f["hip_flex"]
        lean = f["lean"]
        
        # Sitting: knee bent (~<110-115°) and hip flexed
        if knee < 115.0 or (hip_flex < 125.0 and knee < 130.0):
            return "sitting"
        
        # Standing: straight knee (>=135°), upright torso (lean < 35°), open hip
        if knee >= 135.0 and lean < 35.0 and hip_flex >= 130.0:
            return "standing"
        
        # Intermediate / edge cases
        if knee >= 128.0 and lean < 30.0:
            return "standing"
        elif knee < 120.0:
            return "sitting"
            
        return "unclear"
    
    def classify(self, posture: Optional[str] = None) -> str:
        """Rule-based activity classification per role with minor-movement filtering."""
        f = self.features()
        if f is None:
            return "unknown"
        
        if posture is None:
            posture = self.classify_posture()
            
        role = self.role
        motion = f["motion"]
        thresh = MINOR_MOVEMENT_THRESHOLD  # default 0.035
        
        # ── Role-specific activity rules ──────────────────────────────────────
        if role == "carpenter":
            # Hammering / sawing produces distinct wrist oscillation and motion
            if f["wrist_osc"] > 0.08 and motion > 0.04:
                return "working"
            # Planing / fitting involves torso lean with sustained motion
            if f["lean"] > 25 and motion > 0.035:
                return "working"
            # Minor fidgeting / standing/sitting idle
            if motion < thresh:
                return "idle"
            return "working" if motion > 0.055 else "idle"
        
        if role == "welder":
            # Steady welding crouch: bent knee or lean with subtle torch movement
            if (f["knee"] < 140 or f["lean"] > 15) and 0.015 <= motion <= 0.065:
                return "working"
            # Minor fidgeting / not in welding pose
            if motion < thresh:
                return "idle"
            return "idle"
        
        if role == "security":
            # Active patrolling / walking across frame
            if f["centroid"] > 0.45:
                return "working"
            # Alert standing guard (upright, standing posture, very low motion)
            if posture == "standing" and f["lean"] < 15 and motion < 0.025:
                return "working"
            # Sitting, slouched, or looking at phone while stationary = idle
            if posture == "sitting" or f["lean"] >= 20 or motion < thresh:
                return "idle"
            return "idle"
        
        if role == "laborer":
            # Lifting / bending (hip vertical displacement)
            if f["hip_disp"] > 0.15:
                return "working"
            # Carrying / moving
            if f["centroid"] > 0.40:
                return "working"
            # Sustained active work (e.g. sweeping, shoveling)
            if f["lean"] > 30 and motion > 0.035:
                return "working"
            # Minor fidgeting / standing/sitting around
            if motion < thresh:
                return "idle"
            return "working" if motion > 0.055 else "idle"
        
        # Generic role fallback: requires sustained motion or centroid shift
        if f["centroid"] > 0.45 or f["hip_disp"] > 0.15 or motion > 0.055:
            return "working"
        return "idle"


class ActivityFSM:
    """State machine with N-of-M voting, minimum dwell, idle grace period, posture tracking, and long-idle derivation."""
    
    def __init__(self, n: int = 6, m: int = 10, min_dwell: float = 3.0,
                 idle_grace: float = IDLE_GRACE_SECONDS,
                 long_idle_thresh: float = LONG_IDLE_THRESHOLD_SECONDS):
        self.window = deque(maxlen=m)
        self.posture_window = deque(maxlen=m)
        self.n = n
        self.m = m
        self.min_dwell = min_dwell
        self.idle_grace = idle_grace
        self.long_idle_thresh = long_idle_thresh
        self.state = "unknown"
        self.posture = "unclear"
        self.since = time.time()
        self.idle_start: Optional[float] = None
        self.long_idle: bool = False
    
    def update(self, raw_activity: str, raw_posture: str = "unclear") -> Tuple[str, str, bool, int]:
        """Feed raw classification & posture, return (smoothed_state, posture, is_long_idle, idle_seconds)."""
        self.window.append(raw_activity)
        self.posture_window.append(raw_posture)
        
        cand, cnt = Counter(self.window).most_common(1)[0]
        # Smooth posture over window (most frequent valid posture)
        posture_counts = Counter(self.posture_window)
        # Prefer specific posture over unclear if count >= 3
        if posture_counts.get("sitting", 0) >= 3 and posture_counts.get("sitting", 0) >= posture_counts.get("standing", 0):
            self.posture = "sitting"
        elif posture_counts.get("standing", 0) >= 3:
            self.posture = "standing"
        else:
            self.posture = posture_counts.most_common(1)[0][0]
            
        now = time.time()
        
        if cand != self.state and cnt >= self.n and (now - self.since) >= self.min_dwell:
            if cand == "idle":
                self.idle_start = self.idle_start or now
                if now - self.idle_start < self.idle_grace:
                    # Within grace — keep prior state
                    pass
                else:
                    self.state, self.since = cand, now
            else:
                self.idle_start = None
                self.long_idle = False
                self.state, self.since = cand, now
        
        if cand != "idle":
            self.idle_start = None
            self.long_idle = False
            
        # Compute idle duration and long_idle flag
        idle_seconds = 0
        if self.state == "idle":
            effective_start = self.idle_start or self.since
            duration = max(0.0, now - effective_start)
            idle_seconds = int(duration)
            if duration >= self.long_idle_thresh:
                self.long_idle = True
        else:
            self.long_idle = False
            
        return self.state, self.posture, self.long_idle, idle_seconds
    
    def force_state(self, state: str):
        """Force state (e.g., on role change)."""
        self.state = state
        self.posture = "unclear"
        self.since = time.time()
        self.idle_start = None
        self.long_idle = False
        self.window.clear()
        self.posture_window.clear()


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
            
            # Classify posture and activity, then smooth via FSM
            raw_posture = track.classify_posture()
            raw = track.classify(posture=raw_posture)
            smoothed_state, smoothed_posture, is_long_idle, idle_sec = track.fsm.update(raw, raw_posture)
            
            results.append({
                "track_id": best_tid,
                "person_id": track.person_id,
                "role": track.role,
                "raw": raw,
                "state": smoothed_state,
                "posture": smoothed_posture,
                "long_idle": is_long_idle,
                "idle_seconds": idle_sec,
                "confidence": 0.85 if raw != "unknown" else 0.3,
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