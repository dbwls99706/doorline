"""A clocked safety-interlock model with an independent downstream lease consumer."""
from dataclasses import dataclass, fields
if __package__:
    from .profile import Profile, uint
else:
    from profile import Profile, uint

@dataclass(frozen=True)
class Decision:
    session: int
    revision: int
    now_ms: int
    state: str
    reason: str
    incident: int | None
    alert: bool
    clear_samples: int
    start_pulse: bool
    lease_until_ms: int | None
    recovery_generation: int | None = None
    operator_issued_ms: int | None = None

def schema(obj, keys):
    return type(obj) is dict and obj.keys() == keys

class Gate:
    def __init__(self, profile, session):
        if not isinstance(profile, Profile) or not uint(session, positive=True):
            raise ValueError("validated Profile and positive trusted boot epoch required")
        self.p = profile
        self.session = session
        self.now = None
        self.revision = 0
        self.incident = 1   # every boot begins interlocked
        self.serial = 1
        self._reset_recovery()
        self.fault_time = None
        self.sensor_seq = None
        self.sensor_time = None
        self.sample_ok = False
        self.request_hi = 0
        self.acked_at = None
        self.operator_issued_ms = None
        self.lease_until = None
        self._alert_pending = True

    def _result(self, reason, pulse=False):
        state = ("operator_required" if self.incident is not None else
                 "moving" if self.lease_until is not None else "ready")
        note = Decision(self.session,self.revision,self.now if self.now is not None else 0,
                        state,reason,self.incident,self._alert_pending,self.clear_count,
                        pulse,self.lease_until,self.recovery_generation,self.operator_issued_ms)
        self._alert_pending = False
        return note

    def _reset_recovery(self):
        self.clear_count = 0
        self.recovery_generation = None
        self.eligible_at_ms = None

    def _block(self, reason):
        self.lease_until = None
        self.operator_issued_ms = None
        self._reset_recovery()
        self.fault_time = self.now
        self.sample_ok = False
        if self.incident is None:
            self.serial += 1
            self.incident = self.serial
            self._alert_pending = True
        return self._result(reason)

    def step(self, event):
        self.revision += 1
        if type(event) is not dict or not uint(event.get("now_ms")):
            return self._block("invalid_clock_or_event")
        now = event["now_ms"]
        if self.now is not None and now <= self.now:
            return self._block("nonadvancing_clock")
        initial = self.now is None
        self.now = now
        if initial: self.fault_time = now
        if event.keys() - {"now_ms","sample","ack","start"}:
            return self._block("unknown_event_field")

        old_capture = self.sensor_time
        if "sample" in event:
            s = event["sample"]
            if not (schema(s,{"seq","captured_ms","clear"}) and uint(s["seq"]) and
                    uint(s["captured_ms"]) and s["captured_ms"] <= now and type(s["clear"]) is bool):
                return self._block("invalid_sample")
            if self.sensor_seq is not None and (s["seq"] <= self.sensor_seq or s["captured_ms"] <= old_capture):
                return self._block("nonadvancing_sample")
            self.sensor_seq, self.sensor_time, self.sample_ok = s["seq"], s["captured_ms"], s["clear"]

        start = event.get("start")
        if "start" in event:
            if not (schema(start,{"session","id","issued_ms"}) and uint(start["session"],positive=True)
                    and uint(start["id"],positive=True) and uint(start["issued_ms"])):
                return self._block("invalid_start")
            if start["session"] != self.session or start["id"] <= self.request_hi:
                return self._block("stale_start_identity")
            self.request_hi = start["id"]   # a rejected request cannot become fresh by retransmission
            if not 0 <= now-start["issued_ms"] < self.p.max_start_age_ms:
                return self._block("stale_start_time")
        ack = event.get("ack")
        if "ack" in event and not (
                schema(ack,{"session","incident","recovery_generation","issued_ms"}) and
                uint(ack["session"],positive=True) and uint(ack["incident"],positive=True) and
                uint(ack["recovery_generation"],positive=True) and
                uint(ack["issued_ms"]) and ack["issued_ms"] <= now):
            return self._block("invalid_ack")

        if self.sensor_time is None or not self.sample_ok:
            return self._block("absent_invalid_or_occupied")
        if now-self.sensor_time >= self.p.max_sensor_age_ms:
            return self._block("sensor_expired")
        if self.lease_until is not None and now >= self.lease_until:
            return self._block("command_lease_expired")
        if (self.incident is None and old_capture is not None
                and now-old_capture >= self.p.max_sensor_age_ms):
            # A newly delivered clear sample must not conceal a gap in coverage
            # after the operator gave approval, even if it arrives with Start.
            return self._block("clearance_gap_after_ack")
        if self.incident is not None:
            if "sample" in event:
                if old_capture is None or now-old_capture >= self.p.max_sensor_age_ms:
                    self._reset_recovery()
                if self.sensor_time >= self.fault_time:
                    self.clear_count = min(self.p.recovery_samples,self.clear_count+1)
                    if self.clear_count == self.p.recovery_samples and self.recovery_generation is None:
                        # Latch the first sufficient decision until recovery is invalidated.
                        if not uint(self.revision,positive=True):
                            return self._block("recovery_generation_exhausted")
                        self.recovery_generation = self.revision
                        self.eligible_at_ms = now
            if (ack is not None and ack["session"] == self.session and ack["incident"] == self.incident
                    and self.eligible_at_ms is not None
                    and ack["recovery_generation"] == self.recovery_generation
                    and ack["issued_ms"] > self.eligible_at_ms):
                self.incident,self.acked_at = None,now
                self.operator_issued_ms = ack["issued_ms"]
                self._reset_recovery()
                return self._result("acknowledged_new_start_required")
            return self._result("operator_required")
        if ack is not None:
            return self._block("unexpected_ack")
        if start is not None and start["issued_ms"] <= self.acked_at:
            return self._block("start_predates_handoff")
        active = self.lease_until is not None
        if start is not None or active:
            self.lease_until=min(now+self.p.lease_ms,self.sensor_time+self.p.max_sensor_age_ms,2**63-1)
            return self._result("lease_renewed" if active else "start_permitted", pulse=not active)
        return self._result("waiting_for_start")

class SimulatedBase:
    """Separate in-memory sink. A renewal never starts an idle consumer."""
    def __init__(self, profile, session):
        if not isinstance(profile,Profile) or not uint(session,positive=True):
            raise ValueError("validated profile and trusted boot epoch required")
        self.p, self.session = profile,session
        self.now, self.hi, self.until = None,0,None
        self.clock_fault = False
        self.start_calls = 0
        self.last_accepted = None

    def moving(self, now_ms):
        if not uint(now_ms) or (self.now is not None and now_ms < self.now):
            self.clock_fault,self.until = True,None
            return False
        self.now = now_ms
        if self.clock_fault or self.until is None or now_ms >= self.until:
            self.until = None
            return False
        return True

    def accept(self, d, now_ms):
        active = self.moving(now_ms)
        if self.clock_fault or not isinstance(d,Decision) or d.session != self.session:
            self.until = None
            return False
        if (self.last_accepted is not None and
                d.revision == self.hi == self.last_accepted.revision and
                d == self.last_accepted and
                all(type(getattr(d, f.name)) is type(getattr(self.last_accepted, f.name))
                    for f in fields(Decision))):
            # Receipt is a no-op: never renew the deadline or revive an expired lease.
            return False
        if not uint(d.revision,positive=True) or d.revision <= self.hi:
            self.until = None
            return False
        self.hi = d.revision
        expiry = d.lease_until_ms
        previous_delivery = self.now
        if (not uint(d.now_ms) or d.now_ms > previous_delivery or not uint(expiry)
                or not previous_delivery < expiry <= d.now_ms+self.p.lease_ms
                or d.state != "moving" or d.incident is not None or type(d.start_pulse) is not bool
                or (not active and not d.start_pulse)):
            self.until = None
            return False
        if not active:
            self.start_calls += 1
        self.until = expiry
        self.last_accepted = d
        return True
