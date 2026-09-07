from typing import Tuple, Optional
from .config import StateMachineConfig, MovementConfig, WorkRuleConfig
from ..services import work_rule


class ActivityStateMachine:
    """
    Hysteresis Activity State Machine.

    The 5 states (ACTIVE / LOW_MOVEMENT / IDLE / PROLONGED_IDLE / +LYING) drive the
    coloured timeline. The plain-English "working vs not working" verdict comes from
    work_rule.work_verdict (posture + movement), NOT from the state.
    """

    def __init__(self, cfg_state: StateMachineConfig, cfg_movement: MovementConfig,
                 cfg_work: Optional[WorkRuleConfig] = None):
        self.cfg_state = cfg_state
        self.cfg_movement = cfg_movement
        self.cfg_work = cfg_work or WorkRuleConfig()

        self.current_state: str = "UNKNOWN"
        self.state_since_ts: float = 0.0

        self.quiet_since_ts: Optional[float] = None
        self.cumulative_quiet_seconds: float = 0.0
        self.active_burst_start_ts: Optional[float] = None
        self.last_ts: float = 0.0

        self.working: bool = True
        self.work_reason: str = ""
        self.move_score: float = 0.0

    def update(
        self,
        timestamp: float,
        speed_ema: float,
        limb_ema: float,
        posture: str,
    ) -> Tuple[str, float, str]:
        """Returns: (state, quiet_seconds, combined_label). Also sets .working / .move_score."""
        if self.last_ts == 0.0:
            self.last_ts = timestamp
            self.state_since_ts = timestamp

        dt = max(0.0, timestamp - self.last_ts)
        self.last_ts = timestamp

        is_moving_body = speed_ema > self.cfg_movement.stationary_speed
        is_moving_limb = limb_ema > self.cfg_movement.low_activity_limb
        is_walking = speed_ema > self.cfg_movement.walk_speed
        instantaneous_active = is_walking or is_moving_limb or is_moving_body

        if instantaneous_active:
            if self.active_burst_start_ts is None:
                self.active_burst_start_ts = timestamp
            active_burst_duration = timestamp - self.active_burst_start_ts

            if self.current_state in ("UNKNOWN", "LOW_MOVEMENT", "IDLE", "PROLONGED_IDLE"):
                if active_burst_duration >= self.cfg_state.active_min_seconds:
                    self.current_state = "ACTIVE"
                    self.state_since_ts = timestamp
                    self.quiet_since_ts = None
                    self.cumulative_quiet_seconds = 0.0
            else:
                self.quiet_since_ts = None
                self.cumulative_quiet_seconds = 0.0
        else:
            self.active_burst_start_ts = None
            if self.quiet_since_ts is None:
                self.quiet_since_ts = timestamp
            self.cumulative_quiet_seconds = timestamp - self.quiet_since_ts

            # A person who starts the clip already still is NOT assumed to be working.
            if self.current_state == "UNKNOWN":
                self.current_state = "LOW_MOVEMENT"
                self.state_since_ts = timestamp
            elif self.current_state == "ACTIVE":
                if self.cumulative_quiet_seconds >= self.cfg_state.low_movement_seconds:
                    self.current_state = "LOW_MOVEMENT"
                    self.state_since_ts = timestamp
            elif self.current_state == "LOW_MOVEMENT":
                if self.cumulative_quiet_seconds >= self.cfg_state.idle_seconds:
                    self.current_state = "IDLE"
                    self.state_since_ts = timestamp
            elif self.current_state == "IDLE":
                if self.cumulative_quiet_seconds >= self.cfg_state.prolonged_idle_seconds:
                    self.current_state = "PROLONGED_IDLE"
                    self.state_since_ts = timestamp

        # ── Universal working / not-working verdict ──────────────────────────
        self.move_score = work_rule.movement_score(speed_ema, limb_ema)
        verdict, reason = work_rule.work_verdict(
            posture, speed_ema, limb_ema, self.cumulative_quiet_seconds,
            body_speed_min=self.cfg_work.work_body_speed_min,
            limb_min=self.cfg_work.work_limb_min,
            still_grace_seconds=self.cfg_work.still_grace_seconds,
        )
        self.working = (verdict == work_rule.WORKING)
        self.work_reason = reason

        label = self.format_combined_label(posture, self.current_state,
                                           self.cumulative_quiet_seconds, self.working)
        return self.current_state, float(self.cumulative_quiet_seconds), label

    @staticmethod
    def format_combined_label(posture: str, state: str, quiet_seconds: float,
                              working: bool = True) -> str:
        p = (posture or "UNKNOWN")
        if p == "LYING":
            return "LYING · NOT WORKING"
        m = int(quiet_seconds // 60)
        s = int(quiet_seconds % 60)
        time_str = f"{m:02d}:{s:02d}"
        if working:
            return "WALKING" if p == "WALKING" else f"{p} · WORKING"
        if state in ("IDLE", "PROLONGED_IDLE"):
            return f"{p} · NOT WORKING {time_str}"
        return f"{p} · NOT WORKING"
