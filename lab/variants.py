"""Seeded, synthetic protocol tests. No drives, devices, or network are used."""
import argparse
from collections import Counter
from dataclasses import asdict, replace
import json
import random

from candidate import Gate, Profile, SimulatedBase

CASES = (
    "old_generation", "approval_from_previous_session", "approval_before_eligibility",
    "renewed_obstruction", "expired_sensor", "out_of_order_sample",
    "bundled_start", "expired_start", "reordered_permit", "dropped_stop", "false_clear", "duplicate_delivery", "nominal",
)

class Trace:
    def __init__(self, p, seed):
        self.rng = random.Random(seed)
        self.session = self.rng.randint(1, 1_000_000)
        self.t = self.rng.randint(100, 10_000)
        self.p = p
        self.gate = Gate(p, self.session)
        self.sink = SimulatedBase(p, self.session)
        self.seq = 0
        self.rows = []
        self.start_id = 0

    def send(self, label, *, clear=None, age=0, swap_seq=False, ack=None,
             start=False, start_age=0, dt=None, deliver=True):
        self.t += self.rng.randint(2, 8) if dt is None else dt
        event = {"now_ms": self.t}
        if clear is not None:
            self.seq += 1
            event["sample"] = dict(seq=self.seq if not swap_seq else self.seq-1,
                                   captured_ms=self.t-age, clear=clear)
        if ack is not None:
            event["ack"] = ack
        if start:
            self.start_id += 1
            event["start"] = dict(session=self.session,id=self.start_id,
                                  issued_ms=self.t-start_age)
        d = self.gate.step(event)
        if deliver:
            self.sink.accept(d,self.t)
        self.rows.append(dict(label=label,event=event,decision=asdict(d),
                              delivered=deliver,motor_active=self.sink.moving(self.t),
                              start_calls=self.sink.start_calls))
        return d

    def clearance(self):
        for _ in range(self.p.recovery_samples):
            d = self.send("clear sample", clear=True, age=self.rng.randrange(2))
        # Bind the operator's intent to what was actually shown to the operator.
        if d.recovery_generation is None:
            raise AssertionError("setup did not reach recovery eligibility")
        return dict(session=self.session,incident=d.incident,
                    recovery_generation=d.recovery_generation,issued_ms=self.t+1)

    def expect(self, condition, explanation):
        if not condition:
            raise AssertionError(f"{explanation}: {json.dumps(self.rows)}")

def trial(case, p, seed):
    tr=Trace(p,seed)
    tr.send("occupied",clear=False)
    ack=tr.clearance()
    if case == "old_generation":
        tr.send("occupied again",clear=False)
        tr.clearance()
        tr.send("old acknowledgement",ack=ack)
        d=tr.send("request Start",start=True)
        tr.expect(not d.start_pulse and tr.sink.start_calls==0,"old approval started")
    elif case in ("approval_from_previous_session","approval_before_eligibility"):
        if case=="approval_from_previous_session":
            ack["session"] += 1
        else:
            ack["issued_ms"] = tr.t
        tr.send("ineligible approval",ack=ack)
        d=tr.send("request Start",start=True)
        tr.expect(not d.start_pulse and tr.sink.start_calls==0,"ineligible approval started")
    else:
        d=tr.send("acknowledge",ack=ack,start=case=="bundled_start")
        tr.expect(d.state=="ready" and tr.sink.start_calls==0,"acknowledgement did not exclusively arm")
        if case=="bundled_start":
            tr.expect(not d.start_pulse,"combined approval and Start pulsed")
            d=tr.send("separate fresh Start",start=True)
            tr.expect(d.start_pulse and tr.sink.start_calls==1,"separate Start lost")
        elif case=="renewed_obstruction":
            d=tr.send("occupied and new Start",clear=False,start=True)
            tr.expect(not d.start_pulse and tr.sink.start_calls==0,"started despite observed obstruction")
        elif case=="expired_sensor":
            # The exact sensor-age boundary, rather than a one-step-late sample.
            end=tr.gate.sensor_time+p.max_sensor_age_ms
            d=tr.send("Start at sensor expiry",dt=end-tr.t,start=True)
            tr.expect(d.reason=="sensor_expired" and tr.sink.start_calls==0,"expired sensor authorized")
        elif case=="out_of_order_sample":
            d=tr.send("duplicate sensor sequence and Start",clear=True,swap_seq=True,start=True)
            tr.expect(d.reason=="nonadvancing_sample" and tr.sink.start_calls==0,"duplicate sample authorized")
        elif case=="expired_start":
            tr.t+=p.max_start_age_ms
            d=tr.send("stale Start with fresh sensor",clear=True,start=True,start_age=p.max_start_age_ms)
            tr.expect(d.reason=="stale_start_time" and tr.sink.start_calls==0,"old Start authorized")
        elif case=="reordered_permit":
            d=tr.send("held permit",start=True,deliver=False)
            tr.expect(d.start_pulse and tr.sink.start_calls==0,"setup failed")
            tr.send("newer obstruction delivers stop",clear=False,dt=1)
            tr.expect(not tr.sink.accept(d,tr.t) and tr.sink.start_calls==0,"stale permit overrode delivered stop")
        else:
            d=tr.send("separate fresh Start",start=True)
            tr.expect(d.start_pulse and tr.sink.start_calls==1 and d.lease_until_ms is not None,"nominal Start lost")
            deadline=d.lease_until_ms
            if case=="duplicate_delivery":
                duplicate=replace(d)
                tr.expect(not tr.sink.accept(duplicate,tr.t+1),"duplicate counted as a new action")
                tr.expect(tr.sink.moving(tr.t+1) and tr.sink.until==deadline and tr.sink.start_calls==1,
                          "duplicate stopped, reissued, or extended the existing permit")
            if case=="false_clear":
                # Independent world truth is occupied, while the sensor stayed clear.
                # The emulator has no truth input; the Start is an expected unsafe outcome.
                tr.rows[-1]["world_truth"] = "occupied, but reported clear"
                tr.expect(tr.sink.start_calls==1,"false-clear negative control did not expose the sensing assumption")
            if case=="dropped_stop":
                tr.send("observed obstruction but stop not delivered",clear=False,dt=1,deliver=False)
                # This is an explicit negative control: the sink cannot observe a dropped stop.
                tr.expect(tr.sink.moving(tr.t),"negative control did not expose continued virtual activity")
            tr.expect(tr.sink.moving(deadline-1) and not tr.sink.moving(deadline),"lease boundary violated")
    return tr

def profile_for(seed):
    rng=random.Random(seed)
    age=rng.randint(80,1200)
    return Profile(max_sensor_age_ms=age,lease_ms=rng.randint(16,age),
                   recovery_samples=rng.randint(1,8),max_start_age_ms=rng.randint(10,200))

def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument("--seed", type=int, default=20261219)
    a.add_argument("--profiles", type=int, default=128)
    args=a.parse_args()
    if not 1<=args.profiles<=10000:
        a.error("profiles must be between 1 and 10000")
    passed=Counter()
    for i in range(args.profiles):
        p=profile_for(args.seed+i)
        for case in CASES:
            trial(case,p,args.seed+i)
            passed[case]+=1
    print(json.dumps(dict(seed=args.seed,profiles=args.profiles,variant_trials=sum(passed.values()),
         outcomes=dict(passed),notes={"dropped_stop":"negative control: still active before expiry, inactive at expiry",
         "false_clear":"negative control: a fresh but false clear can let a Start through",
         "scope":"synthetic trials; counts are not probabilities or physical results"}),indent=2))
if __name__=="__main__":
    main()
