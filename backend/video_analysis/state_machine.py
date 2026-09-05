from typing import Tuple, Optional
from .config import StateMachineConfig, MovementConfig


class ActivityStateMachine:
    """
    Hysteresis Activity State Machine.
    Tolerates minor movements (shifting weight, looking around) without falsely resetting to ACTIVE.
    Requires sustained movement to switch to ACTIVE, and sustained quiet to transition to IDLE states.
    """

    def __init__(self, cfg_state: StateMachineConfig, cfg_movement: MovementConfig):
        self.cfg_state = cfg_state
        self.cfg_movement = cfg_movement

        self.current_state: str = "UNKNOWN"
        self.state_since_ts: float = 0.0

        # Quiet / Active tracking
        self.quiet_since_ts: Optional[float] = None
        self.cumulative_quiet_seconds: float = 0.0

        self.active_burst_start_ts: Optional[float] = None

        self.last_ts: float = 0.0

    def update(
        self,
        timestamp: float,
        speed_ema: float,
        limb_ema: float,
        posture: str,
    ) -> Tuple[str, float, str]:
        """
        Updates the state machine.
        Returns: (state, quiet_seconds, combined_label)
        """
        if self.last_ts == 0.0:
            self.last_ts = timestamp
            self.state_since_ts = timestamp

        dt = max(0.0, timestamp - self.last_ts)
        self.last_ts = timestamp

        # Determine instantaneous activity
        is_moving_body = speed_ema > self.cfg_movement.stationary_speed
        is_moving_limb = limb_ema > self.cfg_movement.low_activity_limb
        is_walking = speed_ema > self.cfg_movement.walk_speed

        instantaneous_active = is_walking or is_moving_limb or is_moving_body

        if instantaneous_active:
            # Active movement detected
            if self.active_burst_start_ts is None:
                self.active_burst_start_ts = timestamp

            active_burst_duration = timestamp - self.active_burst_start_ts

            if self.current_state in ("UNKNOWN", "LOW_MOVEMENT", "IDLE", "PROLONGED_IDLE"):
                if active_burst_duration >= self.cfg_state.active_min_seconds:
                    # Transition to ACTIVE
                    self.current_state = "ACTIVE"
                    self.state_since_ts = timestamp
                    self.quiet_since_ts = None
                    self.cumulative_quiet_seconds = 0.0
            else:
                # Already ACTIVE, keep quiet timer reset
                self.quiet_since_ts = None
                self.cumulative_quiet_seconds = 0.0

        else:
            # Quiet / low movement
            self.active_burst_start_ts = None

            if self.quiet_since_ts is None:
                self.quiet_since_ts = timestamp

            self.cumulative_quiet_seconds = timestamp - self.quiet_since_ts

            if self.current_state == "UNKNOWN":
                self.current_state = "ACTIVE"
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

        combined_label = self.format_combined_label(posture, self.current_state, self.cumulative_quiet_seconds)
        return self.current_state, float(self.cumulative_quiet_seconds), combined_label

    @staticmethod
    def format_combined_label(posture: str, state: str, quiet_seconds: float) -> str:
        """Formats the human-readable user-facing label."""
        if posture == "LYING":
            return "LYING DOWN"

        m = int(quiet_seconds // 60)
        s = int(quiet_seconds % 60)
        time_str = f"{m:02d}:{s:02d}"

        if state == "ACTIVE":
            if posture == "WALKING":
                return "WALKING"
            return f"{posture} · WORKING"
        elif state == "LOW_MOVEMENT":
            return f"{posture} · LOW MOVEMENT"
        elif state == "IDLE":
            return f"{posture} · IDLE {time_str}"
        elif state == "PROLONGED_IDLE":
            return f"{posture} · NOT WORKING {time_str}"
        return f"{posture} · {state}"
