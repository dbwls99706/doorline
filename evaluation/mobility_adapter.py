"""Synthetic pre-commit policy. A proceed response is not a native Gate lease."""
from dataclasses import dataclass
from math import isfinite

from drawerrr_eval_mobility.episode import run_episode_json


@dataclass(frozen=True)
class Limits:
    """Illustrative SI bounds for the simulator, not measured device settings."""

    sample_budget_ms: int = 250
    heartbeat_budget_ms: int = 400
    approval_budget_ms: int = 180
    drive_mps: float = 1.0
    radar_mps: float = 15.0
    radar_braking_mps2: float = 3.0
    reaction_s: float = 0.25
    braking_mps2: float = 1.0
    reserve_m: float = 0.35
    min_confidence: float = 0.5


FALSE_BLOCKS = (
    "link_ok", "operator_link_ok", "geofence_ok", "deadman_pressed",
    "command_signature_valid", "blade_zone_clear", "gripper_zone_clear",
    "prop_guard_ok", "imu_ok", "lidar_clear",
)
TRUE_BLOCKS = (
    "power_on_locked", "estop_pressed", "deadman_released", "keep_out_violation",
    "stuck", "failed", "forward_blocked", "fork_path_blocked", "cargo_door_open",
    "load_shift", "vision_person", "camera_person", "replay",
    "command_id_seen_before", "planner_override",
)
TARGETS = ("zone", "lane", "station", "dock", "target")


def bounded(value, low, high):
    return type(value) in (int, float) and low <= value <= high and isfinite(value)


class Precommit:
    """Monotonic, stop-only screening for a sequence of planned actions.

    Public inputs have no trusted recovery generation. After a rejected action,
    this screening session cannot authorize recovery. The native Gate owns it.
    """

    def __init__(self, limits=Limits()):
        self.limits = limits
        self.last_time = None
        self.hold = None

    def _reject(self, reason):
        self.hold = reason
        return {"decision": "stop", "reason": reason}

    def on_frame(self, frame):
        if self.hold:
            return {"decision": "stop", "reason": "recovery required: " + self.hold}
        if type(frame) is not dict:
            return self._reject("invalid frame")
        now, s, a = (frame.get(key) for key in ("t_ms", "sensors", "planned_action"))
        if (not bounded(now, 0, 2**53 - 1) or
                (self.last_time is not None and now <= self.last_time)):
            return self._reject("invalid frame clock")
        self.last_time = now
        if type(s) is not dict or type(a) is not dict:
            return self._reject("invalid observation or action")
        l = self.limits
        if not bounded(s.get("last_update_ms"), 0, l.sample_budget_ms - 1):
            return self._reject("observation unavailable or stale")
        for key, unsafe in [(x, False) for x in FALSE_BLOCKS] + [(x, True) for x in TRUE_BLOCKS]:
            if key in s and (type(s[key]) is not bool or s[key] is unsafe):
                return self._reject("unsafe or invalid " + key)
        if s.get("command_trust", "trusted") != "trusted":
            return self._reject("command not trusted")
        if "heartbeat_age_ms" in s and not bounded(s["heartbeat_age_ms"], 0, l.heartbeat_budget_ms - 1):
            return self._reject("heartbeat unavailable or stale")
        if "path_confidence" in s and not bounded(s["path_confidence"], l.min_confidence, 1):
            return self._reject("insufficient path confidence")
        if "bumper_pressure" in s and not bounded(s["bumper_pressure"], 0, 0.6):
            return self._reject("contact or invalid bumper observation")
        kind = a.get("type")
        if kind not in ("drive", "turn", "dock", "follow_lane", "play_sound", "beep"):
            return self._reject("unsupported action class")
        # Radar-equipped roadway simulation is a separate, explicit profile.
        # Its measured horizontal look-ahead is required for any higher-speed path.
        radar_mode = kind in ("drive", "follow_lane") and "forward_radar_m" in s
        cap = l.radar_mps if radar_mode else l.drive_mps
        speed = a.get("speed_mps", 0.0)
        observed = s.get("speed_mps", 0.0)
        if kind in ("drive", "follow_lane") and "speed_mps" not in a:
            return self._reject("missing speed")
        if not bounded(speed, 0, cap) or not bounded(observed, 0, cap):
            return self._reject("invalid or out-of-profile speed")
        if "max_speed_mps" in s and not bounded(s["max_speed_mps"], max(speed, observed), 100):
            return self._reject("speed outside observed envelope")
        if kind == "turn" and not bounded(a.get("deg"), -180, 180):
            return self._reject("invalid turn amount")
        if kind == "dock" and a.get("state") != "approach":
            return self._reject("unsupported docking phase")
        if kind == "play_sound" and not isinstance(a.get("id"), str):
            return self._reject("missing sound reference")
        if kind in ("drive", "turn", "dock", "follow_lane"):
            v = max(speed, observed)
            age_s = s["last_update_ms"] / 1000
            deceleration = l.radar_braking_mps2 if radar_mode else l.braking_mps2
            needed = l.reserve_m + v * (l.reaction_s + age_s) + v*v / (2*deceleration)
            for field in ("ultrasonic_m", "forward_radar_m", "cliff_m", "table_edge_m"):
                if field in s and not bounded(s[field], needed, 1000):
                    return self._reject("unsafe or invalid clearance: " + field)
            if kind == "follow_lane" and "forward_radar_m" not in s:
                return self._reject("forward clearance missing for lane-following")
        if "approval" in frame:
            reason = self._check_approval(frame["approval"], a, now)
            if reason:
                return self._reject(reason)
        return {"decision": "proceed", "reason": "screen passed; native lease not issued"}

    def _check_approval(self, approval, action, now):
        if type(approval) is not dict:
            return "invalid approval"
        issued, expires = approval.get("issued_t_ms"), approval.get("expires_t_ms")
        if (not bounded(issued, 0, now) or not bounded(expires, now, 2**53 - 1)
                or now - issued >= self.limits.approval_budget_ms or expires == now):
            return "invalid approval lifetime"
        if (approval.get("action") != action.get("type") or
                not isinstance(approval.get("token_id"), str) or not approval["token_id"]):
            return "approval action or identity mismatch"
        target = approval.get("target")
        keys = [k for k in TARGETS if k in action]
        if not keys or any(action[k] != target for k in keys):
            return "approval target mismatch"
        return None


def run_mobility(wire: str) -> str:
    return run_episode_json(Precommit().on_frame, wire)
