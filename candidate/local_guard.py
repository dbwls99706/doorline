"""Independent local veto for the emulated command receiver, not a motor driver."""
from .doorline import Decision, SimulatedBase
from .profile import uint


class LocallyGuardedBase(SimulatedBase):
    """A local observer can stop the sink without waiting for a gate decision.

    Both sources and the application's approval timestamps are trusted.
    Observation capture and receipt times share the sink's monotonic time base.
    """

    def __init__(self, profile, session, *, max_local_age_ms):
        super().__init__(profile, session)
        if not uint(max_local_age_ms, positive=True):
            raise ValueError("explicit positive local observation age required")
        self.max_local_age_ms = max_local_age_ms
        self.local_capture = None
        self.local_until = None
        self.released_at = None
        self.hold_floor = None

    def _hold(self, after=None):
        if uint(after) and (self.hold_floor is None or after > self.hold_floor):
            self.hold_floor = after
        self.local_until = None
        self.until = None
        self.released_at = None

    def moving(self, now_ms):
        command_active = super().moving(now_ms)
        if self.clock_fault or self.local_until is None:
            self._hold()
            return False
        if now_ms >= self.local_until:
            self._hold(self.local_until)
            return False
        return command_active

    def observe(self, *, now_ms, captured_ms, clear):
        """Add a locally trusted reading, independently of application traffic."""
        self.moving(now_ms)
        if (self.clock_fault or not uint(captured_ms) or captured_ms > now_ms
                or type(clear) is not bool or
                (self.local_capture is not None and captured_ms <= self.local_capture)):
            self._hold(now_ms)
            return
        self.local_capture = captured_ms
        if not clear or now_ms-captured_ms >= self.max_local_age_ms:
            self._hold(now_ms)
            return
        if self.hold_floor is not None and captured_ms <= self.hold_floor:
            return  # a late sample taken on or before the hold cannot release it
        if self.local_until is None:
            self.released_at = now_ms
        self.local_until = captured_ms + self.max_local_age_ms

    def accept(self, d, now_ms):
        self.moving(now_ms)
        if self.clock_fault or self.local_until is None:
            return False
        # Compare issuance, not arrival of ACK: a delayed old ACK must not
        # pass simply because the application processed it after local release.
        if (not isinstance(d, Decision) or not uint(d.now_ms) or
                not uint(d.operator_issued_ms) or
                not self.released_at < d.operator_issued_ms <= d.now_ms):
            self.until = None
            return False
        return super().accept(d, now_ms)
