import math
from typing import List, Tuple, Dict, Any, Optional
import cv2
import numpy as np

from .box_draw import BOX_COLORS, draw_box
from .features import (
    NOSE, L_EYE, R_EYE, L_EAR, R_EAR,
    L_SH, R_SH, L_EL, R_EL, L_WR, R_WR,
    L_HIP, R_HIP, L_KN, R_KN, L_AN, R_AN
)
from .track import PersonTrack


# BGR Color definitions
STATE_COLORS_BGR = {
    "ACTIVE": (94, 197, 34),          # #22C55E (Green)
    "LOW_MOVEMENT": (11, 158, 245),    # #F59E0B (Amber)
    "IDLE": (22, 115, 249),           # #F97316 (Orange-Red)
    "PROLONGED_IDLE": (68, 68, 239),   # #EF4444 (Red)
    "LYING": (239, 70, 217),          # #D946EF (Magenta)
    "UNKNOWN": (184, 163, 148),       # #94A3B8 (Grey)
}

SMOKING_COLOR_BGR = (0, 200, 255)     # amber — estimate only

# Skeleton Connections (COCO-17 pairs)
SKELETON_CONNECTIONS = [
    (NOSE, L_EYE), (NOSE, R_EYE), (L_EYE, L_EAR), (R_EYE, R_EAR),
    (L_SH, R_SH), (L_SH, L_HIP), (R_SH, R_HIP), (L_HIP, R_HIP),
    (L_SH, L_EL), (L_EL, L_WR),
    (R_SH, R_EL), (R_EL, R_WR),
    (L_HIP, L_KN), (L_KN, L_AN),
    (R_HIP, R_KN), (R_KN, R_AN),
]


class VideoOverlayRenderer:
    """
    OpenCV-based video frame annotator.
    Renders boxes, skeletons, multi-line labels, activity bars, HUD and side panel.
    """

    def __init__(self, keypoint_conf: float = 0.35):
        self.keypoint_conf = keypoint_conf

    def render_object_frame(self, frame: np.ndarray, object_records: List[Dict[str, Any]]) -> np.ndarray:
        """The second, object-detection-only output video — draws just
        bounding boxes + names for detected objects (phone, bottle, laptop,
        a named/re-identified object, etc.), no pose/skeleton overlay, so it
        cleanly complements the existing body/pose video instead of
        duplicating it. Same box style `analyze_image()`'s single-image
        tester already uses (box_draw.py), applied per-frame here instead
        of once. Never raises — a drawing failure must not abort the job."""
        annotated = frame.copy()
        try:
            for rec in object_records:
                label = rec.get('matched_name') or rec.get('class_label', 'object')
                color = BOX_COLORS['named'] if rec.get('matched_name') else BOX_COLORS['object']
                conf = rec.get('confidence')
                text = f"{label} {conf:.2f}" if isinstance(conf, (int, float)) else label
                draw_box(annotated, rec['bbox'], color, text)
        except Exception:
            pass
        return annotated

    def render_frame(
        self,
        frame: np.ndarray,
        tracks: List[PersonTrack],
        frame_idx: int,
        total_frames: int,
        current_time_s: float,
        duration_s: float,
        source_filename: str,
        total_unique_persons: int,
    ) -> np.ndarray:
        """
        Draws all overlays on a copy of the input frame.
        """
        out = frame.copy()
        h, w = out.shape[:2]
        font_scale = max(0.42, h / 1400.0)
        thickness = max(1, int(round(font_scale * 1.6)))

        # 1. Draw Skeleton and Person Bounding Boxes
        for track in tracks:
            working = getattr(track, "working", True)
            if getattr(track, "is_smoking", False):
                color = SMOKING_COLOR_BGR
            elif track.posture == "LYING":
                color = STATE_COLORS_BGR["LYING"]
            elif not working:
                color = STATE_COLORS_BGR["PROLONGED_IDLE"]   # red — not working
            else:
                color = STATE_COLORS_BGR["ACTIVE"]           # green — working

            if not track.bbox_history:
                continue

            _, bbox = track.bbox_history[-1]
            x1, y1, x2, y2 = [int(round(v)) for v in bbox]
            x1, y1 = max(0, x1), max(0, y1)
            x2, y2 = min(w - 1, x2), min(h - 1, y2)

            # Draw 2px Bounding Box
            cv2.rectangle(out, (x1, y1), (x2, y2), color, 2, cv2.LINE_AA)

            # Draw Skeleton
            if track.keypoint_history:
                _, kpts = track.keypoint_history[-1]
                self._draw_skeleton(out, kpts, color)

            # Draw Person Label Block & Limb Activity Gauge
            self._draw_person_badge(
                img=out,
                x1=x1, y1=y1, x2=x2, y2=y2,
                track=track,
                color=color,
                font_scale=font_scale,
                thickness=thickness,
                img_h=h, img_w=w,
            )

        # 2. Draw Bottom-Left Frame HUD
        self._draw_hud(
            img=out,
            filename=source_filename,
            frame_idx=frame_idx,
            total_frames=total_frames,
            current_time_s=current_time_s,
            duration_s=duration_s,
            active_tracks=tracks,
            total_unique=total_unique_persons,
            font_scale=font_scale,
            img_h=h, img_w=w,
        )

        # 3. Draw Right-Edge Side Panel
        if w >= 640:
            self._draw_side_panel(
                img=out,
                tracks=tracks,
                font_scale=font_scale,
                img_h=h, img_w=w,
            )

        return out

    def _draw_skeleton(self, img: np.ndarray, kpts: np.ndarray, color: Tuple[int, int, int]):
        """Draws keypoints and connecting bones for confidence >= threshold."""
        scores = kpts[:, 2] if kpts.shape[1] >= 3 else np.ones(17)

        # Draw bones
        for p1, p2 in SKELETON_CONNECTIONS:
            if scores[p1] >= self.keypoint_conf and scores[p2] >= self.keypoint_conf:
                pt1 = (int(round(kpts[p1, 0])), int(round(kpts[p1, 1])))
                pt2 = (int(round(kpts[p2, 0])), int(round(kpts[p2, 1])))
                cv2.line(img, pt1, pt2, color, 2, cv2.LINE_AA)

        # Draw joints
        for i in range(len(kpts)):
            if scores[i] >= self.keypoint_conf:
                pt = (int(round(kpts[i, 0])), int(round(kpts[i, 1])))
                cv2.circle(img, pt, 3, (255, 255, 255), -1, cv2.LINE_AA)
                cv2.circle(img, pt, 2, color, -1, cv2.LINE_AA)

    def _draw_person_badge(
        self,
        img: np.ndarray,
        x1: int, y1: int, x2: int, y2: int,
        track: PersonTrack,
        color: Tuple[int, int, int],
        font_scale: float,
        thickness: int,
        img_h: int, img_w: int,
    ):
        """Draws multi-line text badge and activity progress bar."""
        font = cv2.FONT_HERSHEY_SIMPLEX
        badge_scale = font_scale * 0.9

        # Format lines
        line1 = f"#{track.track_id:02d}  {track.posture}"

        m = int(track.quiet_seconds // 60)
        s = int(track.quiet_seconds % 60)
        time_str = f"{m:02d}:{s:02d}"

        working = getattr(track, "working", True)
        if getattr(track, "is_smoking", False):
            line2 = "SMOKING? (est.)"
        elif track.posture == "LYING":
            line2 = "LYING · NOT WORKING"
        elif working:
            line2 = "WALKING" if track.posture == "WALKING" else "WORKING"
        elif track.state in ("IDLE", "PROLONGED_IDLE"):
            line2 = f"NOT WORKING {time_str}"
        else:
            line2 = "NOT WORKING"

        line3 = f"move {int(getattr(track, 'move_score', 0.0) * 100):02d}%  spd {track.speed_ema:.2f} hand {track.limb_ema:.2f}"

        lines = [line1, line2, line3]
        line_height = int(18 * (badge_scale / 0.5))
        padding = 5
        badge_h = len(lines) * line_height + padding * 2 + 6  # +6 for activity bar
        badge_w = int(max(130, (x2 - x1) * 0.95))

        # Position above box, or inside if too close to top
        if y1 - badge_h > 5:
            bx1 = x1
            by1 = y1 - badge_h
        else:
            bx1 = x1
            by1 = y1 + 5

        bx2 = min(img_w - 5, bx1 + badge_w)
        by2 = by1 + badge_h

        # Semi-transparent dark background for badge
        overlay = img.copy()
        cv2.rectangle(overlay, (bx1, by1), (bx2, by2), (20, 24, 30), -1)
        cv2.rectangle(overlay, (bx1, by1), (bx2, by2), color, 1)
        cv2.addWeighted(overlay, 0.85, img, 0.15, 0, img)

        # Draw lines
        text_y = by1 + padding + int(12 * (badge_scale / 0.5))
        for i, line in enumerate(lines):
            text_color = color if i == 0 else (240, 240, 245)
            cv2.putText(
                img, line, (bx1 + padding, text_y),
                font, badge_scale, text_color, thickness, cv2.LINE_AA
            )
            text_y += line_height

        # Draw Activity Gauge Bar (scaled 0-1 by limb_ema)
        bar_x1 = bx1 + padding
        bar_x2 = bx2 - padding
        bar_y = by2 - 5
        bar_width = max(1, bar_x2 - bar_x1)
        activity_fill = int(min(1.0, max(0.0, track.limb_ema / 0.5)) * bar_width)

        cv2.rectangle(img, (bar_x1, bar_y - 2), (bar_x2, bar_y + 1), (60, 65, 75), -1)
        if activity_fill > 0:
            cv2.rectangle(img, (bar_x1, bar_y - 2), (bar_x1 + activity_fill, bar_y + 1), color, -1)

    def _draw_hud(
        self,
        img: np.ndarray,
        filename: str,
        frame_idx: int,
        total_frames: int,
        current_time_s: float,
        duration_s: float,
        active_tracks: List[PersonTrack],
        total_unique: int,
        font_scale: float,
        img_h: int, img_w: int,
    ):
        """Draws the semi-transparent bottom-left information HUD."""
        font = cv2.FONT_HERSHEY_SIMPLEX
        hud_scale = max(0.38, font_scale * 0.82)
        thickness = 1

        working_cnt = sum(1 for t in active_tracks if getattr(t, "working", True))
        notworking_cnt = len(active_tracks) - working_cnt
        lying_cnt = sum(1 for t in active_tracks if t.posture == "LYING")
        smoking_cnt = sum(1 for t in active_tracks if getattr(t, "is_smoking", False))

        cur_m, cur_s = int(current_time_s // 60), int(current_time_s % 60)
        tot_m, tot_s = int(duration_s // 60), int(duration_s % 60)
        time_str = f"{cur_m:02d}:{cur_s:02d} / {tot_m:02d}:{tot_s:02d}"

        lines = [
            "PECHAAN 2.0 -- VIDEO ANALYSIS",
            f"file    : {filename[:28]}",
            f"time    : {time_str}   frame {frame_idx}/{total_frames}",
            f"persons : {len(active_tracks)} in frame  ({total_unique} total)",
            f"working {working_cnt} | not working {notworking_cnt} | lying {lying_cnt} | smoking(est) {smoking_cnt}",
        ]

        line_h = int(18 * (hud_scale / 0.45))
        hud_w = int(max(320, img_w * 0.36))
        hud_h = len(lines) * line_h + 16

        hx1 = 15
        hy2 = img_h - 15
        hy1 = max(0, hy2 - hud_h)
        hx2 = min(img_w - 15, hx1 + hud_w)

        # Translucent background
        overlay = img.copy()
        cv2.rectangle(overlay, (hx1, hy1), (hx2, hy2), (15, 18, 24), -1)
        cv2.rectangle(overlay, (hx1, hy1), (hx2, hy2), (60, 70, 90), 1)
        cv2.addWeighted(overlay, 0.82, img, 0.18, 0, img)

        text_y = hy1 + 16
        for i, line in enumerate(lines):
            c = (0, 220, 255) if i == 0 else (230, 235, 245)
            cv2.putText(
                img, line, (hx1 + 10, text_y),
                font, hud_scale, c, thickness, cv2.LINE_AA
            )
            text_y += line_h

    def _draw_side_panel(
        self,
        img: np.ndarray,
        tracks: List[PersonTrack],
        font_scale: float,
        img_h: int, img_w: int,
    ):
        """Draws the right-edge compact track status list."""
        if not tracks:
            return

        font = cv2.FONT_HERSHEY_SIMPLEX
        panel_scale = max(0.35, font_scale * 0.75)
        thickness = 1
        line_h = int(18 * (panel_scale / 0.45))

        display_tracks = tracks[:8]
        more_count = len(tracks) - len(display_tracks)

        panel_w = int(max(200, img_w * 0.22))
        panel_h = (len(display_tracks) + (1 if more_count > 0 else 0)) * line_h + 16

        px1 = img_w - panel_w - 15
        py1 = 15
        px2 = img_w - 15
        py2 = py1 + panel_h

        overlay = img.copy()
        cv2.rectangle(overlay, (px1, py1), (px2, py2), (15, 18, 24), -1)
        cv2.rectangle(overlay, (px1, py1), (px2, py2), (60, 70, 90), 1)
        cv2.addWeighted(overlay, 0.78, img, 0.22, 0, img)

        text_y = py1 + 15
        for t in display_tracks:
            st_color = STATE_COLORS_BGR.get(t.state, (200, 200, 200))
            label = f"#{t.track_id:02d} {t.posture[:4]} . {t.state}"
            cv2.putText(img, label, (px1 + 8, text_y), font, panel_scale, st_color, thickness, cv2.LINE_AA)
            text_y += line_h

        if more_count > 0:
            cv2.putText(img, f"+{more_count} more", (px1 + 8, text_y), font, panel_scale, (160, 160, 160), thickness, cv2.LINE_AA)
