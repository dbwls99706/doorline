"""Replay a masked sensor deadline against the gate at an explicit checkout."""
import argparse
import csv
import itertools
from pathlib import Path
import sys


PROFILES = ("alternate", "demo")
CASES = {
    "one_before": (-1, True, False),
    "at_deadline": (0, True, False),
    "one_after": (1, True, False),
    "frame_then_start": (0, False, False),
    "new_handoff": (0, True, True),
}


def replay(gate, sink, profile, offset, bundled, recover):
    clock, sequence, request = itertools.count(1), itertools.count(1), itertools.count(1)
    # Sequence numbers and event times are independently assigned; the gap
    # is a function of the configured freshness deadline, not a demo duration.
    def step(t, *, clear=None, approve=None, start=False):
        e = {"now_ms": t}
        if clear is not None:
            e["sample"] = {"seq": next(sequence), "captured_ms": t, "clear": clear}
        if approve is not None:
            e["ack"] = {
                "session": gate.session, "incident": approve.incident,
                "recovery_generation": approve.recovery_generation, "issued_ms": t,
            }
        if start:
            e["start"] = {"session": gate.session, "id": next(request), "issued_ms": t}
        d = gate.step(e)
        sink.accept(d, t)
        return d

    step(next(clock), clear=False)
    for _ in range(profile.recovery_samples):
        eligible = step(next(clock), clear=True)
    step(next(clock), approve=eligible)
    t = eligible.now_ms + profile.max_sensor_age_ms + offset
    before_gap = sink.start_calls
    assert before_gap == 0
    boundary = step(t, clear=True, start=bundled)
    if not bundled:
        t += 1
        step(t, start=True)
    premature = sink.start_calls - before_gap
    if recover and boundary.incident is not None:
        for _ in range(profile.recovery_samples):
            t += 1
            second = step(t, clear=True)
        t += 1
        step(t, approve=second)
        assert sink.start_calls == premature
        t += 1
        step(t, start=True)
    return premature, sink.start_calls, boundary.alert


def main():
    here = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine-root", type=Path, default=here)
    parser.add_argument("--verify", action="store_true", help="assert the corrected behavior")
    args = parser.parse_args()
    sys.path.insert(0, str(args.engine_root.resolve()))
    from candidate.doorline import Gate, SimulatedBase
    from candidate.profile import Profile

    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(("profile", "case", "early_starts", "total_starts", "new_alert_at_boundary"))
    for name in PROFILES:
        profile = Profile.load(here / "candidate" / "profiles" / f"{name}.json")
        for case, settings in CASES.items():
            result = replay(Gate(profile, 1), SimulatedBase(profile, 1), profile, *settings)
            if args.verify:
                expected = {
                    "one_before": (1, 1, False), "new_handoff": (0, 1, True)
                }.get(case, (0, 0, True))
                if result != expected:
                    raise AssertionError((name, case, expected, result))
            out.writerow((name, case, *result))


if __name__ == "__main__":
    main()
