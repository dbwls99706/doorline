"""Synthetic matched replay: application-only sink vs sink with local veto."""
import argparse
import csv
from pathlib import Path
import sys

from candidate import Gate, LocallyGuardedBase, Profile, SimulatedBase


class Trial:
    def __init__(self, profile):
        self.gate = Gate(profile, 1)
        self.remote = SimulatedBase(profile, 1)
        self.local = LocallyGuardedBase(profile, 1, max_local_age_ms=profile.lease_ms)
        self.t = 0
        self.seq = 0
        self.request = 0

    def tick(self):
        self.t += 1
        return self.t

    def observe(self, clear):
        t = self.tick()
        self.local.observe(now_ms=t, captured_ms=t, clear=clear)

    def step(self, *, sample=None, ack=None, issued=None, start=False, deliver=True):
        t = self.tick()
        e = {"now_ms": t}
        if sample is not None:
            self.seq += 1
            e["sample"] = {"seq": self.seq, "captured_ms": t, "clear": sample}
        if ack is not None:
            e["ack"] = {
                "session": 1, "incident": ack.incident,
                "recovery_generation": ack.recovery_generation,
                "issued_ms": t if issued is None else issued,
            }
        if start:
            self.request += 1
            e["start"] = {"session": 1, "id": self.request, "issued_ms": t}
        d = self.gate.step(e)
        if deliver:
            self.deliver(d)
        return d

    def deliver(self, decision):
        self.remote.accept(decision, self.t)
        self.local.accept(decision, self.t)

    def eligible(self):
        for _ in range(self.gate.p.recovery_samples):
            d = self.step(sample=True)
        return d

    def armed(self):
        self.observe(True)
        self.step(ack=self.eligible())

    def result(self):
        return (self.remote.start_calls, self.local.start_calls,
                int(self.remote.moving(self.t)), int(self.local.moving(self.t)))


def cases(profile):
    q = Trial(profile)
    q.armed()
    q.step(start=True)
    yield "nominal", q.result(), (1, 1, 1, 1)

    q = Trial(profile)
    q.armed()
    queued = q.step(start=True, deliver=False)
    q.observe(False)
    q.step(sample=False, deliver=False)
    q.deliver(queued)
    yield "queued_start_lost_stop", q.result(), (1, 0, 1, 0)

    q = Trial(profile)
    q.armed()
    q.step(start=True)
    q.observe(False)
    q.step(sample=False, deliver=False)
    yield "active_lease_lost_stop", q.result(), (1, 1, 1, 0)

    q = Trial(profile)
    q.observe(True)
    old = q.eligible()
    issued = q.tick()
    q.observe(False)
    q.observe(True)
    q.step(ack=old, issued=issued)
    q.step(start=True)
    yield "old_ack_delivered_after_local_release", q.result(), (1, 0, 1, 0)

    q = Trial(profile)
    q.armed()
    q.step(start=True)
    q.t = q.local.local_until - 1
    q.step(sample=True)  # application refreshes its lease, local stream is silent
    yield "local_stream_expires", q.result(), (1, 1, 1, 0)

    q = Trial(profile)
    q.armed()
    queued = q.step(start=True, deliver=False)
    q.observe(False)
    q.step(sample=False, deliver=False)
    q.deliver(queued)
    assert q.local.start_calls == 0
    q.observe(True)
    q.step(ack=q.eligible())
    assert not q.local.moving(q.t)
    q.step(start=True)
    yield "new_handoff_after_local_release", q.result(), (2, 1, 1, 1)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    root = Path(__file__).resolve().parents[1]
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(("profile", "trace", "application_starts", "guarded_starts",
                     "application_active", "guarded_active"))
    for name in ("alternate", "demo"):
        profile = Profile.load(root / "candidate" / "profiles" / f"{name}.json")
        for case, measured, expected in cases(profile):
            if args.verify and measured != expected:
                raise AssertionError((name, case, expected, measured))
            writer.writerow((name, case, *measured))


if __name__ == "__main__":
    main()
