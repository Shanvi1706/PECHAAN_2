import csv
import json
from pathlib import Path
from typing import Dict, List, Any, Optional
import numpy as np

from .config import VideoAnalysisConfig
from .track import PersonTrack


class ArtifactWriter:
    """
    Writes all analytical artifacts to disk in storage/analyses/<analysis_id>/
    """

    def __init__(self, analysis_dir: Path, config: VideoAnalysisConfig):
        self.analysis_dir = analysis_dir
        self.config = config
        self.data_dir = analysis_dir / "data"
        self.report_dir = analysis_dir / "report"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.report_dir.mkdir(parents=True, exist_ok=True)

        self.timeline_file = self.data_dir / "timeline.csv"
        self._timeline_fp = None
        self._csv_writer = None

    def open_timeline(self):
        """Initializes the CSV timeline file with headers."""
        if not self.config.output.timeline_csv:
            return
        self._timeline_fp = open(self.timeline_file, "w", newline="", encoding="utf-8")
        self._csv_writer = csv.writer(self._timeline_fp)
        self._csv_writer.writerow([
            "frame", "timestamp", "track_id",
            "x1", "y1", "x2", "y2", "det_conf",
            "posture", "posture_source", "state", "verdict", "move_score",
            "speed", "limb_activity", "stability", "quiet_seconds", "smoking_est"
        ])

    def write_timeline_row(
        self,
        frame_idx: int,
        timestamp: float,
        track: PersonTrack,
        bbox: List[float],
        det_conf: float,
    ):
        """Appends one timeline row for one person in one frame."""
        if self._csv_writer is None:
            return
        x1, y1, x2, y2 = [round(c, 1) for c in bbox]
        self._csv_writer.writerow([
            frame_idx,
            round(timestamp, 2),
            track.track_id,
            x1, y1, x2, y2,
            round(det_conf, 2),
            track.posture,
            track.posture_source,
            track.state,
            "working" if getattr(track, "working", True) else "not_working",
            round(getattr(track, "move_score", 0.0), 3),
            round(track.speed_ema, 4),
            round(track.limb_ema, 4),
            round(track.stability, 4),
            round(track.quiet_seconds, 1),
            int(getattr(track, "is_smoking", False)),
        ])

    def close_timeline(self):
        if self._timeline_fp is not None:
            try:
                self._timeline_fp.flush()
                self._timeline_fp.close()
            except Exception:
                pass
            self._timeline_fp = None

    def write_detector_backends(self, backends: List[Dict[str, Any]]) -> None:
        """Phase D: records which open-vocab backend(s) this job ran with,
        snapshotted once at job start (not re-read mid-job — Settings
        could change while a long job runs). Written immediately, not
        deferred to write_all(), so even a job cancelled partway through
        still records which backends it was using — the router needs this
        to validate a `?backend=` query param and the frontend needs it to
        know whether to render per-model tabs at all. `backends` is
        `[{"key": ..., "name": ..., "primary": bool}, ...]`, names sourced
        from open_vocab_detector.DETECTOR_BACKEND_INFO so the frontend
        never needs its own duplicate mapping."""
        path = self.data_dir / "detector_backends.json"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(backends, f, indent=2)

    def write_all(
        self,
        summary: Dict[str, Any],
        tracks: List[Dict[str, Any]],
        events: List[Dict[str, Any]],
        hand_object: Optional[List[Dict[str, Any]]] = None,
        contact_events: Optional[List[Dict[str, Any]]] = None,
        object_detections: Optional[List[Dict[str, Any]]] = None,
        interaction_events: Optional[List[Dict[str, Any]]] = None,
        work_zone_states: Optional[List[Dict[str, Any]]] = None,
        object_detections_by_backend: Optional[Dict[str, List[Dict[str, Any]]]] = None,
        mp_hands: Optional[List[Dict[str, Any]]] = None,
        mp_holistic: Optional[List[Dict[str, Any]]] = None,
    ):
        """Saves summary.json, tracks.json, events.json, hand_object.json
        (LEVEL 4), contact_events.json (LEVEL 5), object_detections.json
        (LEVEL 6), interaction_events.json (Phase 3), work_zone_states.json
        (Phase 4, only when non-empty — an opted-out job's output
        directory is unchanged), object_detections_{backend}.json (Phase D,
        one per NON-primary active backend — the primary backend's records
        are already `object_detections` above, so a single-backend job
        writes no suffixed files at all), and report.md."""
        self.close_timeline()

        # 1. summary.json
        summary_path = self.data_dir / "summary.json"
        with open(summary_path, "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2)

        # 2. tracks.json
        tracks_path = self.data_dir / "tracks.json"
        with open(tracks_path, "w", encoding="utf-8") as f:
            json.dump(tracks, f, indent=2)

        # 3. events.json
        events_path = self.data_dir / "events.json"
        with open(events_path, "w", encoding="utf-8") as f:
            json.dump(events, f, indent=2)

        # 4. hand_object.json (LEVEL 4) — only written when there's something
        # to write, so a job with hand/object detection disabled (the
        # default) produces exactly the same output directory as before.
        if hand_object:
            hand_object_path = self.data_dir / "hand_object.json"
            with open(hand_object_path, "w", encoding="utf-8") as f:
                json.dump(hand_object, f, indent=2)

        # 5. contact_events.json (LEVEL 5) — same only-when-non-empty rule.
        if contact_events:
            contact_events_path = self.data_dir / "contact_events.json"
            with open(contact_events_path, "w", encoding="utf-8") as f:
                json.dump(contact_events, f, indent=2)

        # 6. object_detections.json (LEVEL 6) — same only-when-non-empty rule.
        if object_detections:
            object_detections_path = self.data_dir / "object_detections.json"
            with open(object_detections_path, "w", encoding="utf-8") as f:
                json.dump(object_detections, f, indent=2)

        # 7. interaction_events.json (Phase 3) — same only-when-non-empty rule.
        if interaction_events:
            interaction_events_path = self.data_dir / "interaction_events.json"
            with open(interaction_events_path, "w", encoding="utf-8") as f:
                json.dump(interaction_events, f, indent=2)

        # 8. work_zone_states.json (Phase 4) — same only-when-non-empty rule.
        if work_zone_states:
            work_zone_states_path = self.data_dir / "work_zone_states.json"
            with open(work_zone_states_path, "w", encoding="utf-8") as f:
                json.dump(work_zone_states, f, indent=2)

        # 9b. object_detections_{backend}.json (Phase D) — one per
        # non-primary active backend, same only-when-non-empty rule.
        if object_detections_by_backend:
            for key, records in object_detections_by_backend.items():
                if not records:
                    continue
                path = self.data_dir / f"object_detections_{key}.json"
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(records, f, indent=2)

        # 10. mp_hands.json / mp_holistic.json (MediaPipe landmarkers) —
        # same only-when-non-empty rule.
        for name, records in (("mp_hands.json", mp_hands), ("mp_holistic.json", mp_holistic)):
            if records:
                with open(self.data_dir / name, "w", encoding="utf-8") as f:
                    json.dump(records, f)

        # 9. report/report.md
        report_path = self.report_dir / "report.md"
        report_md = self.generate_markdown_report(summary, events)
        with open(report_path, "w", encoding="utf-8") as f:
            f.write(report_md)

    def generate_markdown_report(self, summary: Dict[str, Any], events: List[Dict[str, Any]]) -> str:
        """Generates structured human-readable markdown report."""
        filename = summary.get("source_filename", "video")
        dur_s = summary.get("duration_seconds", 0.0)
        dur_m, dur_sec = int(dur_s // 60), int(dur_s % 60)
        num_persons = summary.get("unique_persons", 0)

        agg = summary.get("aggregate", {})
        work_s = agg.get("working_seconds", agg.get("active_seconds", 0.0))
        notwork_s = agg.get("not_working_seconds", agg.get("idle_seconds", 0.0))
        rate = agg.get("activity_rate", 0.0)

        act_m, act_sec = int(work_s // 60), int(work_s % 60)
        idl_m, idl_sec = int(notwork_s // 60), int(notwork_s % 60)

        persons = summary.get("persons", [])

        # Find longest idle episode
        longest_idle_person = "N/A"
        longest_idle_val = 0.0
        for p in persons:
            if p.get("longest_idle_seconds", 0) > longest_idle_val:
                longest_idle_val = p["longest_idle_seconds"]
                longest_idle_person = f"Person #{p['track_id']}"

        lim_m, lim_sec = int(longest_idle_val // 60), int(longest_idle_val % 60)

        lines = [
            f"# Video Analysis Report — {filename}",
            f"**Analysed duration:** {dur_m}m {dur_sec:02d}s · **People detected:** {num_persons}",
            "",
            "## Overall Summary",
            f"- **Working time:** {act_m}m {act_sec:02d}s ({int(rate * 100)}%)",
            f"- **Not-working time:** {idl_m}m {idl_sec:02d}s (lying / still / off-task)",
            f"- **Longest single idle episode:** {lim_m}m {lim_sec:02d}s ({longest_idle_person})",
            "",
            "## Posture Breakdown",
        ]

        postures = summary.get("posture_seconds", {})
        for post_name, post_sec in postures.items():
            pm, ps = int(post_sec // 60), int(post_sec % 60)
            lines.append(f"- **{post_name}:** {pm}m {ps:02d}s")

        gestures = summary.get("gesture_seconds", {})
        smoking_est = gestures.get("SMOKING_EST", 0.0)
        if gestures:
            sm, ss = int(smoking_est // 60), int(smoking_est % 60)
            lines.extend([
                "",
                "## Gesture Estimates",
                "> Heuristic hand-to-mouth detection — **not** cigarette detection. "
                "Drinking, phone calls and eating can trigger it. For human review only.",
                f"- **Possible smoking (estimated):** {sm}m {ss:02d}s",
            ])

        lines.extend([
            "",
            "## Per-Person Breakdown",
        ])

        for p in persons:
            tid = p["track_id"]
            dom_post = p.get("dominant_posture", "UNKNOWN")
            vis_s = p.get("visible_seconds", 0.0)
            vm, vs = int(vis_s // 60), int(vis_s % 60)

            p_act_s = p.get("working_seconds", p.get("active_seconds", 0.0))
            pam, pas = int(p_act_s // 60), int(p_act_s % 60)
            p_rate = int(p.get("activity_rate", 0.0) * 100)

            p_idl_s = p.get("not_working_seconds", p.get("idle_seconds", 0.0))
            pim, pis = int(p_idl_s // 60), int(p_idl_s % 60)
            episodes = p.get("idle_episodes", 0)
            final_st = p.get("final_verdict", p.get("final_state", "UNKNOWN"))

            lines.append(f"### Person #{tid:02d} — mostly {dom_post}")
            lines.append(
                f"Visible {vm}m {vs:02d}s. Working {pam}m {pas:02d}s ({p_rate}%). "
                f"Not working {pim}m {pis:02d}s across {episodes} episode(s). "
                f"Final verdict: {final_st}."
            )
            smk_s = p.get("smoking_seconds", 0.0)
            if smk_s and smk_s > 0:
                skm, sks = int(smk_s // 60), int(smk_s % 60)
                lines.append(
                    f"Possible smoking gesture: {skm}m {sks:02d}s across "
                    f"{p.get('smoking_episodes', 0)} episode(s) — estimate, review the footage."
                )
            lines.append("")

        lines.extend([
            "## Debounced Events",
            "| # | Person | Type | Start | Duration | Posture |",
            "|---|---|---|---|---|---|",
        ])

        if not events:
            lines.append("| — | — | No idle or prolonged events detected | — | — | — |")
        else:
            for idx, ev in enumerate(events, 1):
                eid = ev.get("event_id", f"EVT-{idx:04d}")
                tid = ev.get("track_id", 0)
                etype = ev.get("type", "")
                st_s = ev.get("start_ts", 0.0)
                stm, sts = int(st_s // 60), int(st_s % 60)
                dur_ev = ev.get("duration_seconds", 0.0)
                dm, ds = int(dur_ev // 60), int(dur_ev % 60)
                dur_str = f"{dm}m {ds:02d}s" if dm > 0 else f"{ds}s"
                post = ev.get("posture_during", "")
                lines.append(f"| {eid} | #{tid:02d} | {etype} | {stm:02d}:{sts:02d} | {dur_str} | {post} |")

        return "\n".join(lines)
