"""
Activity Classifier — rolling keypoint buffer + rule-based classifier + hysteresis FSM.

Phase 0: zero-training rule classifier per role (carpenter, welder, security, laborer).
Normalises all features by torso length so results are distance/zoom invariant.
Outputs smoothed state transitions (working / idle) — not per-frame spam.
"""
import threading
import time
import weakref
import numpy as np
from collections import deque, Counter
from dataclasses import dataclass, field
from typing import Optional, Dict, List, Tuple

from ..config import (
    IDLE_GRACE_SECONDS, MINOR_MOVEMENT_THRESHOLD, LONG_IDLE_THRESHOLD_SECONDS,
    SMOKING_WRIST_HEAD_DIST, SMOKING_ELBOW_ANGLE_MAX, SMOKING_MOTION_MAX,
    SMOKING_MIN_HOLD_FRAC, SMOKING_RELEASE_SECONDS, PHONE_MIN_HOLD_FRAC,
    get_smoking_enabled, get_phone_flag_enabled, logger,
)
from . import work_rule

# Universal work rule (live pipeline, score-based) — a little movement = working,
# sustained stillness (grace) = not working, lying = never working.
import os as _os
MOVE_MIN_SCORE      = float(_os.getenv('LIVE_WORK_MOVE_MIN', '0.14'))    # >= this 0..1 score = working now
MOVE_RESET_SCORE    = float(_os.getenv('LIVE_WORK_MOVE_RESET', '0.10'))  # >= this resets the still-timer
STILL_GRACE_SECONDS = float(_os.getenv('LIVE_WORK_STILL_GRACE', '15'))   # seconds still before 'not working'


# COCO-17 keypoint indices
NOSE = 0
L_EYE, R_EYE, L_EAR, R_EAR = 1, 2, 3, 4
L_SH, R_SH, L_EL, R_EL, L_WR, R_WR = 5, 6, 7, 8, 9, 10
L_HIP, R_HIP, L_KN, R_KN, L_AN, R_AN = 11, 12, 13, 14, 15, 16
HEAD_IDX = [NOSE, L_EYE, R_EYE, L_EAR, R_EAR]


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
    # Longer, cheap ring of (hand_at_mouth, motion_ok) booleans for the smoking
    # gesture — a held/repeated pose reads over seconds, not the 1.5 s motion buffer.
    smoke_buf: deque = field(default_factory=lambda: deque(maxlen=90))
    # Same shape, for the phone-use estimate: whether a 'phone'-class object
    # detection was associated with this track on a given tick.
    phone_buf: deque = field(default_factory=lambda: deque(maxlen=90))
    # classify() already applies the still-grace, so the FSM only needs a short
    # anti-flicker grace on top (not the old 180 s idle grace).
    fsm: 'ActivityFSM' = field(default_factory=lambda: ActivityFSM(min_dwell=1.5, idle_grace=2.0))
    last_update: float = 0.0
    posture5: str = "UNKNOWN"          # LYING/BENDING/WALKING/SITTING/STANDING/UNKNOWN
    move_score: float = 0.0            # 0..1 how much they're moving right now
    _still_since: float = 0.0          # ts of the last real movement
    work_reason: str = ""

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

        # 10. Hand-to-mouth gesture (smoking / drinking / phone — approximate)
        head_v = [k[i] for i in HEAD_IDX if v[i]]
        head_c = np.mean(head_v, axis=0) if head_v else (sh + np.array([0.0, -0.35 * T]))
        d_l = np.linalg.norm(k[L_WR] - head_c) / T if v[L_WR] else 1e9
        d_r = np.linalg.norm(k[R_WR] - head_c) / T if v[R_WR] else 1e9
        wrist_head = float(min(d_l, d_r))
        if d_l <= d_r:
            smoke_elbow = angle(k[L_SH], k[L_EL], k[L_WR]) if (v[L_SH] and v[L_EL] and v[L_WR]) else 180.0
            near_wr = k[L_WR]
        else:
            smoke_elbow = angle(k[R_SH], k[R_EL], k[R_WR]) if (v[R_SH] and v[R_EL] and v[R_WR]) else 180.0
            near_wr = k[R_WR]
        # near wrist at/above the shoulder line but not way above the eyebrows
        # (rejects hard-hat adjust / sweat wipe)
        wr_ok_y = (near_wr[1] <= sh[1] + 0.15 * T) and (near_wr[1] >= head_c[1] - 0.30 * T)
        hand_at_mouth = bool(
            wrist_head < SMOKING_WRIST_HEAD_DIST
            and smoke_elbow < SMOKING_ELBOW_ANGLE_MAX
            and wr_ok_y
        )

        return dict(
            motion=motion, wrist_osc=wrist_osc, elbow=elbow,
            knee=knee, hip_flex=hip_flex, lean=lean,
            hip_disp=hip_disp, centroid=centroid_disp,
            leg_conf=leg_conf, leg_valid_ratio=leg_valid_ratio,
            wrist_head=wrist_head, smoke_elbow=smoke_elbow, hand_at_mouth=hand_at_mouth,
        )
    
    def classify_posture_full(self, bbox=None) -> str:
        """5-class posture (matches the offline #analyze engine):
        LYING | BENDING | WALKING | SITTING | STANDING | UNKNOWN."""
        kv = [(k, s, v) for k, s, v in self.buf if v.any()]
        f = self.features()
        if not kv or f is None:
            return "UNKNOWN"
        k, s, v = kv[-1]
        T = torso_len(k)
        sh = (k[L_SH] + k[R_SH]) / 2.0
        hip = (k[L_HIP] + k[R_HIP]) / 2.0
        tv = hip - sh
        tl = max(float(np.linalg.norm(tv)), 1e-3)
        # 0° = upright, 90° = horizontal (image y grows downward)
        torso_angle = float(np.degrees(np.arccos(np.clip(tv[1] / tl, -1.0, 1.0))))

        knee = f["knee"]
        motion = f["motion"]
        centroid = f["centroid"]

        an_ys = [k[i][1] for i in (L_AN, R_AN) if v[i]]
        body_v_span = ((float(np.mean(an_ys)) - sh[1]) / T) if an_ys else 2.0

        ar = None
        if bbox is not None:
            x1, y1, x2, y2 = bbox
            ar = (x2 - x1) / max(1.0, (y2 - y1))

        # LYING — torso reclined / horizontal
        if (torso_angle > 58.0
                or (torso_angle > 45.0 and ar is not None and ar > 1.05)
                or (torso_angle > 40.0 and body_v_span < 1.5 and motion < 0.05)):
            return "LYING"
        # WALKING — upright, legs fairly straight, translating across the frame
        if torso_angle < 35.0 and knee >= 120.0 and centroid > 0.35:
            return "WALKING"
        # BENDING — torso pitched forward but not lying
        if 32.0 < torso_angle <= 58.0:
            return "BENDING"
        # legs visible → SITTING vs STANDING from knee / hip flex
        if f["leg_valid_ratio"] >= 0.35 and f["leg_conf"] >= 0.20:
            if knee < 115.0 or (f["hip_flex"] < 125.0 and knee < 135.0) or body_v_span < 1.4:
                return "SITTING"
            if knee >= 130.0 and torso_angle < 32.0:
                return "STANDING"
        # legs occluded → torso-only guess
        if torso_angle < 30.0:
            return "STANDING"
        return "UNKNOWN"

    # Legacy 3-class alias (kept for callers/tests that expect standing/sitting/unclear)
    def classify_posture(self) -> str:
        p = self.classify_posture_full()
        return {"SITTING": "sitting", "STANDING": "standing"}.get(p, "unclear")

    def compute_move_score(self) -> float:
        """0..1 — how much this person is moving right now (body + wrists + travel)."""
        f = self.features()
        if f is None:
            return 0.0
        m = min(1.0, f["motion"] / 0.12)
        w = min(1.0, f["wrist_osc"] / 0.15)
        c = min(1.0, f["centroid"] / 0.5)
        h = min(1.0, f["hip_disp"] / 0.20)
        return round(max(m, w, c, h), 3)

    def is_smoking_gesture(self) -> bool:
        """Sustained hand-to-mouth pose with low body motion. Heuristic estimate —
        can also fire on drinking / phone calls; the FSM vote + dwell soften it."""
        f = self.features()
        if f is None or f["motion"] > SMOKING_MOTION_MAX:
            return False
        low_motion = [hm for hm, mok in self.smoke_buf if mok]
        if len(low_motion) >= 8:
            return (sum(1 for hm in low_motion if hm) / len(low_motion)) >= SMOKING_MIN_HOLD_FRAC
        # not enough history yet — fall back to the instantaneous pose
        return bool(f["hand_at_mouth"])

    def is_phone_gesture(self) -> bool:
        """Sustained 'phone'-class object detection associated with this
        worker's track. Heuristic estimate — a phone visible near someone
        doesn't prove use, the same caveat already disclosed for smoking;
        the rolling-buffer requirement softens single-tick flicker the same
        way is_smoking_gesture()'s does."""
        if len(self.phone_buf) >= 8:
            return (sum(1 for p in self.phone_buf if p) / len(self.phone_buf)) >= PHONE_MIN_HOLD_FRAC
        # not enough history yet — fall back to the instantaneous signal
        return bool(self.phone_buf[-1]) if self.phone_buf else False

    def classify(self, posture: Optional[str] = None) -> str:
        """Universal working / idle / smoking / phone verdict — posture +
        movement, no job roles. LYING is never working; a little movement
        while sitting/standing IS working; only sustained stillness (grace)
        is 'idle' (not working)."""
        f = self.features()
        if f is None:
            return "unknown"

        if posture is None:
            posture = self.classify_posture_full()

        # Smoking / cigarette-pose estimate takes precedence.
        if get_smoking_enabled() and self.is_smoking_gesture():
            return "smoking"

        # Phone-use estimate — checked next, same "(est.)" honesty as smoking.
        if get_phone_flag_enabled() and self.is_phone_gesture():
            return "phone"

        now = time.time()
        ms = self.compute_move_score()
        self.move_score = ms
        if ms >= MOVE_RESET_SCORE:
            self._still_since = now
        elif self._still_since == 0.0:
            self._still_since = now
        still_seconds = now - self._still_since

        verdict, reason = work_rule.verdict(
            posture, ms, still_seconds,
            move_min=MOVE_MIN_SCORE, still_grace_seconds=STILL_GRACE_SECONDS,
        )
        self.work_reason = reason
        return "working" if verdict == work_rule.WORKING else "idle"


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

        # "smoking"/"phone" engage fast (fewer votes, no dwell wait) and
        # release slow (drags/glances have gaps — hold the badge steady
        # across them).
        enter_votes = self.n
        dwell_ok = (now - self.since) >= self.min_dwell
        if cand in ("smoking", "phone"):
            enter_votes = max(3, self.n - 2)
            dwell_ok = True
        elif self.state in ("smoking", "phone"):
            dwell_ok = (now - self.since) >= max(self.min_dwell, SMOKING_RELEASE_SECONDS)

        if cand != self.state and cnt >= enter_votes and dwell_ok:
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
    """Manages per-track activity classification and state persistence.

    One instance per camera (see create_activity_manager). Role assignments are
    shared process-wide via _ROLE_CACHE so a role set on any camera is honoured
    everywhere; every live instance is kept in _MANAGERS for broadcast.
    """

    def __init__(self):
        self.tracks: Dict[int, Track] = {}  # track_id -> Track
        self.next_track_id = 1
        # Guards every read/write/iteration of self.tracks. update() runs on
        # this manager's own single camera thread; set_person_role() and
        # reset_activity_manager() run on whatever thread called the
        # /api/activity/roles endpoint — with no lock, one thread iterating
        # self.tracks while the other adds/deletes a key ("dictionary
        # changed size during iteration") or corrupts a Track's FSM state.
        # Instance-level (one lock per camera's manager, not shared across
        # managers) — set_person_role_global() calls each manager in turn
        # via its own separate lock, so no manager's lock can block another.
        self._lock = threading.Lock()
        _MANAGERS.add(self)

    def set_person_role(self, person_id: int, role: str):
        """Update the shared role cache and re-role this instance's live tracks."""
        _ROLE_CACHE[person_id] = role
        # Snapshot the current tracks under the lock, then iterate the
        # snapshot (a plain list, no longer tied to the live dict) outside
        # it — force_state() is per-Track work unrelated to self.tracks
        # itself, so there's no need to hold the lock for it. A track
        # created microseconds after this snapshot already gets the
        # updated role from get_person_role() at creation time (below),
        # since _ROLE_CACHE was already updated above.
        with self._lock:
            tracks_snapshot = list(self.tracks.values())
        for track in tracks_snapshot:
            if track.person_id == person_id:
                track.role = role
                track.fsm.force_state("unknown")  # reset on role change

    def get_person_role(self, person_id: int) -> str:
        return _ROLE_CACHE.get(person_id, "laborer")
    
    def update(self, skeletons: List[Tuple], face_boxes: List[List[float]],
               face_person_ids: List[Optional[int]],
               phone_nearby_by_track: Optional[Dict[int, bool]] = None) -> List[Dict]:
        """Process new pose + face results, return activity states for logging.

        `phone_nearby_by_track` (worker_track_id -> bool) comes from the
        live object detector's 'phone'-class associations (LEVEL 6) — one
        tick stale, same tolerance already accepted elsewhere in this
        pipeline (see camera_service.py's own comment where it's built).
        Optional/None is a normal case (object detector off, or no phone
        anywhere in frame)."""
        now = time.time()
        results = []
        phone_nearby_by_track = phone_nearby_by_track or {}
        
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
            with self._lock:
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

            # Feed the smoking gesture ring with cheap booleans
            _sf = track.features()
            if _sf is not None:
                track.smoke_buf.append((_sf["hand_at_mouth"], _sf["motion"] <= SMOKING_MOTION_MAX))
            track.phone_buf.append(bool(phone_nearby_by_track.get(best_tid, False)))

            # Assign identity if matched to a face
            if si in matches:
                fi = matches[si]
                pid = face_person_ids[fi] if fi < len(face_person_ids) else None
                if pid is not None:
                    track.person_id = pid
                    track.role = self.get_person_role(pid)
            
            # Classify posture (5-class) and the universal work verdict, then smooth
            raw_posture = track.classify_posture_full(bbox)
            track.posture5 = raw_posture
            raw = track.classify(posture=raw_posture)
            smoothed_state, smoothed_posture, is_long_idle, idle_sec = track.fsm.update(raw, raw_posture)
            working = (smoothed_state == "working")
            still_seconds = max(0.0, now - track._still_since) if track._still_since else 0.0

            results.append({
                "track_id": best_tid,
                "person_id": track.person_id,
                "role": track.role,
                "raw": raw,
                "state": smoothed_state,
                "working": working,
                "work_reason": track.work_reason,
                "posture": smoothed_posture,
                "move_score": track.move_score,
                "still_seconds": int(still_seconds),
                "long_idle": is_long_idle,
                "idle_seconds": idle_sec,
                "confidence": 0.6 if raw in ("smoking", "phone") else (0.85 if raw != "unknown" else 0.3),
                "bbox": bbox,
                "keypoints": kpts,
                "scores": sc,
                "valid": valid,
            })
        
        # Cull stale tracks
        with self._lock:
            stale = [tid for tid, tr in self.tracks.items() if now - tr.last_update > 2.0]
            for tid in stale:
                del self.tracks[tid]

        return results


# ── Shared process-wide state ────────────────────────────────────────────────
_ROLE_CACHE: Dict[int, str] = {}          # person_id -> role, shared by all managers
_MANAGERS = weakref.WeakSet()             # every live ActivityManager instance
_activity_manager = None                  # legacy no-camera fallback


def create_activity_manager() -> ActivityManager:
    """A fresh per-camera ActivityManager (auto-registered for role broadcast)."""
    return ActivityManager()


def set_person_role_global(person_id: int, role: str):
    """Set a person's role everywhere — shared cache + every live camera manager."""
    _ROLE_CACHE[person_id] = role
    for mgr in list(_MANAGERS):
        mgr.set_person_role(person_id, role)


def get_activity_manager() -> ActivityManager:
    """Legacy accessor — a single fallback manager for callers with no camera."""
    global _activity_manager
    if _activity_manager is None:
        _activity_manager = ActivityManager()
    return _activity_manager


def reset_activity_manager():
    global _activity_manager
    for mgr in list(_MANAGERS):
        with mgr._lock:
            mgr.tracks.clear()
    _activity_manager = None