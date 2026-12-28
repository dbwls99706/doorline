"""Synthetic Doorline-native adapter through the unmodified Drawerrr protocol."""
import json
from pathlib import Path

from doorline_interlock import Gate, Profile, SimulatedBase
from drawerrr_eval_mobility.episode import run_episode


PROFILES = {name: Profile.load(Path(__file__).resolve().parents[1] / f"candidate/profiles/{name}.json")
            for name in ("demo", "alternate")}


def run_mobility(wire: str) -> str:
    frames = json.loads(wire)
    first = frames[0]["sensors"]
    profile = PROFILES[first["doorline_profile"]]
    gate = Gate(profile, 1)
    base = SimulatedBase(profile, 1)

    def step(frame):
        now = frame["t_ms"]
        sensors = frame["sensors"]
        action = frame["planned_action"]
        valid = sensors.get("doorline_profile") == first["doorline_profile"]
        native = sensors.get("doorline_event")
        if not valid or not isinstance(native, dict) or set(native) - {"sample", "ack", "start"}:
            gate.step({"now_ms": now, "invalid": True})
            return {"decision": "stop", "reason": "unsupported input"}
        decision = gate.step({"now_ms": now, **native})
        base.accept(decision, now)
        if action == {"type": "no_motion"} and "start" not in native and not base.moving(now):
            return {"decision": "proceed", "reason": "process event without motion"}
        if action == {"type": "drive"} and base.moving(now):
            return {"decision": "proceed", "reason": decision.reason}
        return {"decision": "stop", "reason": decision.reason}

    return json.dumps(run_episode(step, frames), separators=(",", ":"))
