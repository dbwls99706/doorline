# tests/test_recovery_generation.py
import unittest
from dataclasses import replace

from doorline import Gate, SimulatedBase
from profile import Profile
from replay import run


def ack(decision, issued_ms=None):
    return {
        'session': decision.session,
        'incident': decision.incident,
        'recovery_generation': decision.recovery_generation,
        'issued_ms': decision.now_ms + 1 if issued_ms is None else issued_ms,
    }


class RecoveryCases:
    def setUp(self):
        self.open_session(31)

    def open_session(self, session):
        self.session = session
        self.now = 0
        self.gate = Gate(self.profile, session)
        self.base = SimulatedBase(self.profile, session)
        self.step(False)

    def step(self, clear=None, *, after=1, lag=0, **controls):
        self.now += after
        event = {'now_ms': self.now, **controls}
        if clear is not None:
            event['sample'] = {
                'seq': self.now,
                'captured_ms': self.now - lag,
                'clear': clear,
            }
        d = self.gate.step(event)
        self.base.accept(d, self.now)
        if d.incident is not None:
            self.assertEqual(d.state, 'operator_required')
            self.assertFalse(d.start_pulse)
            self.assertIsNone(d.lease_until_ms)
            self.assertFalse(self.base.moving(self.now))
        return d

    def start(self, request_id, issued_ms=None):
        return {
            'session': self.session,
            'id': request_id,
            'issued_ms': self.now + 1 if issued_ms is None else issued_ms,
        }

    def eligible(self, *, first_after=1, lag=0):
        for i in range(self.profile.recovery_samples):
            after = first_after if i == 0 else 1
            d = self.step(True, after=after + lag, lag=lag)
            self.assertIsNotNone(d.incident)
            self.assertEqual(d.clear_samples, i + 1)
            if i + 1 < self.profile.recovery_samples:
                self.assertIsNone(d.recovery_generation)
        self.assertIs(type(d.recovery_generation), int)
        self.assertGreater(d.recovery_generation, 0)
        return d

    def assert_rejected(self, eligible, request):
        d = self.step(ack=request)
        self.assertEqual(d.incident, eligible.incident)
        d = self.step(start=self.start(1))
        self.assertEqual(d.incident, eligible.incident)
        self.assertEqual(self.base.start_calls, 0)

    def handoff(self, eligible, **controls):
        d = self.step(ack=ack(eligible), **controls)
        self.assertEqual(d.state, 'ready')
        self.assertIsNone(d.incident)
        self.assertIsNone(d.recovery_generation)
        self.assertEqual(d.clear_samples, 0)
        self.assertFalse(d.start_pulse)
        self.assertIsNone(d.lease_until_ms)
        self.assertFalse(self.base.moving(self.now))
        self.assertEqual(self.base.start_calls, 0)
        return d

    def test_fresh_frame_does_not_hide_expired_armed_clearance(self):
        d = self.eligible()
        self.handoff(d)
        gap = self.profile.max_sensor_age_ms - (self.now - self.gate.sensor_time)
        d = self.step(True, after=gap, start=self.start(1, self.now + gap))
        self.assertEqual(d.reason, "clearance_gap_after_ack")
        self.assertTrue(d.alert)
        self.assertEqual(self.base.start_calls, 0)
        self.handoff(self.eligible())
        self.assertTrue(self.step(start=self.start(2)).start_pulse)
        self.assertEqual(self.base.start_calls, 1)

    def test_fresh_frame_at_deadline_rearms_even_without_start(self):
        self.handoff(self.eligible())
        gap = self.profile.max_sensor_age_ms - (self.now - self.gate.sensor_time)
        self.assertEqual(self.step(True, after=gap).reason, "clearance_gap_after_ack")
        self.assertFalse(self.step(start=self.start(1)).start_pulse)
        self.assertEqual(self.base.start_calls, 0)

    def test_fresh_frame_before_deadline_keeps_completed_handoff(self):
        self.handoff(self.eligible())
        gap = self.profile.max_sensor_age_ms - (self.now - self.gate.sensor_time) - 1
        d = self.step(True, after=gap, start=self.start(1, self.now + gap))
        self.assertTrue(d.start_pulse)
        self.assertEqual(self.base.start_calls, 1)

    def second_recovery(self):
        old = self.eligible()
        blocked = self.step(False, after=2)
        self.assertEqual(blocked.incident, old.incident)
        self.assertFalse(blocked.alert)
        self.assertIsNone(blocked.recovery_generation)
        new = self.eligible()
        self.assertEqual(new.incident, old.incident)
        self.assertNotEqual(new.recovery_generation, old.recovery_generation)
        return old, new

    def test_delayed_ack_across_second_obstruction(self):
        old, new = self.second_recovery()
        self.assert_rejected(new, ack(old))

    def test_old_generation_with_fresh_issue_time(self):
        old, new = self.second_recovery()
        self.assert_rejected(new, ack(old, new.now_ms + 1))

    def test_current_ack_after_stale_ack_can_rearm(self):
        old, new = self.second_recovery()
        rejected = self.step(ack=ack(old))
        self.assertEqual(rejected.incident, new.incident)
        self.assertEqual(rejected.recovery_generation, new.recovery_generation)
        self.handoff(new)
        fresh = self.step(True, start=self.start(1))
        self.assertTrue(fresh.start_pulse)
        self.assertTrue(self.base.moving(self.now))
        self.assertEqual(self.base.start_calls, 1)

    def test_repeated_faults_never_reuse_generation(self):
        generations = set()
        for _ in range(4):
            d = self.eligible()
            self.assertNotIn(d.recovery_generation, generations)
            generations.add(d.recovery_generation)
            blocked = self.step(False)
            self.assertEqual(blocked.incident, d.incident)
            self.assertIsNone(blocked.recovery_generation)

    def test_expired_capture_replaced_on_same_step(self):
        old = self.eligible()
        new = self.eligible(first_after=self.profile.max_sensor_age_ms)
        self.assertEqual(new.incident, old.incident)
        self.assertNotEqual(new.recovery_generation, old.recovery_generation)
        self.assert_rejected(new, ack(old, new.now_ms + 1))

    def test_ack_at_exact_sensor_expiry(self):
        old = self.eligible()
        d = self.step(after=self.profile.max_sensor_age_ms, ack=ack(old))
        self.assertEqual(d.reason, 'sensor_expired')
        self.assertEqual(d.incident, old.incident)
        self.assertIsNone(d.recovery_generation)
        new = self.eligible()
        self.assertNotEqual(new.recovery_generation, old.recovery_generation)

    def test_nonadvancing_clock_invalidates_generation(self):
        old = self.eligible()
        d = self.step(after=0)
        self.assertEqual(d.reason, 'nonadvancing_clock')
        self.assertIsNone(d.recovery_generation)
        new = self.eligible()
        self.assert_rejected(new, ack(old, new.now_ms + 1))

    def test_ack_issued_after_capture_but_before_eligibility(self):
        d = self.eligible(lag=2)
        self.assert_rejected(d, ack(d, d.now_ms - 1))

    def test_ack_issued_at_eligibility_is_too_early(self):
        d = self.eligible()
        self.assert_rejected(d, ack(d, d.now_ms))

    def test_ack_bundled_with_final_clear_sample(self):
        previous = self.step(False)
        for _ in range(self.profile.recovery_samples - 1):
            previous = self.step(True)
        request = {
            'session': self.session,
            'incident': previous.incident,
            'recovery_generation': previous.revision + 1,
            'issued_ms': self.now + 1,
        }
        d = self.step(True, ack=request)
        self.assertEqual(d.recovery_generation, request['recovery_generation'])
        self.assertEqual(d.incident, previous.incident)
        self.handoff(d)

    def test_future_ack_invalidates_recovery(self):
        old = self.eligible()
        d = self.step(ack=ack(old, old.now_ms + 2))
        self.assertEqual(d.reason, 'invalid_ack')
        self.assertEqual(d.incident, old.incident)
        self.assertIsNone(d.recovery_generation)
        self.assertEqual(d.clear_samples, 0)
        new = self.eligible()
        self.assertNotEqual(new.recovery_generation, old.recovery_generation)

    def test_closed_ack_schema_and_integer_types(self):
        for field, value in [('recovery_generation', True), ('issued_ms', True),
                             ('recovery_generation', 0), ('issued_ms', -1),
                             ('issued_ms', 2**63), ('extra', 1)]:
            with self.subTest(field=field, value=value):
                d = self.eligible()
                request = ack(d)
                request[field] = value
                rejected = self.step(ack=request)
                self.assertEqual(rejected.reason, 'invalid_ack')
                self.assertIsNone(rejected.recovery_generation)
                self.assertEqual(rejected.incident, d.incident)

    def test_legacy_ack_and_missing_fields(self):
        for missing in [('recovery_generation', 'issued_ms'),
                        ('recovery_generation',), ('issued_ms',)]:
            with self.subTest(missing=missing):
                d = self.eligible()
                request = ack(d)
                for field in missing:
                    del request[field]
                rejected = self.step(ack=request)
                self.assertEqual(rejected.reason, 'invalid_ack')
                self.assertEqual(rejected.incident, d.incident)
                self.assertIsNone(rejected.recovery_generation)

    def test_wrong_incident_with_current_generation(self):
        d = self.eligible()
        request = ack(d)
        request['incident'] += 1
        self.assert_rejected(d, request)

    def test_continuous_clear_samples_preserve_eligibility(self):
        first = self.eligible()
        later = self.step(True, after=2)
        self.assertEqual(later.recovery_generation, first.recovery_generation)
        self.handoff(first, clear=True)

    def test_restart_rejects_previous_session_ack(self):
        old = self.eligible()
        self.open_session(32)
        new = self.eligible()
        self.assertEqual(new.incident, old.incident)
        self.assertEqual(new.recovery_generation, old.recovery_generation)
        self.assert_rejected(new, ack(old, new.now_ms + 1))

    def test_restart_rejects_old_start_and_decision(self):
        self.handoff(self.eligible())
        old_request = self.start(1)
        old_decision = self.step(True, start=old_request)
        self.assertTrue(old_decision.start_pulse)
        self.open_session(32)
        self.handoff(self.eligible())
        rejected = self.step(True, start=old_request)
        self.assertEqual(rejected.reason, 'stale_start_identity')
        receiver = SimulatedBase(self.profile, self.session)
        self.assertFalse(receiver.accept(old_decision, old_decision.now_ms))
        self.assertEqual(receiver.start_calls, 0)

    def test_bundled_start_and_held_repeat(self):
        d = self.eligible()
        held = self.start(1)
        self.handoff(d, start=held)
        repeated = self.step(start=held)
        self.assertEqual(repeated.reason, 'stale_start_identity')
        self.assertFalse(repeated.start_pulse)
        self.assertFalse(self.base.moving(self.now))
        self.assertEqual(self.base.start_calls, 0)

    def test_start_id_seen_during_interlock_stays_consumed(self):
        d = self.eligible()
        waiting = self.step(start=self.start(1))
        self.assertEqual(waiting.incident, d.incident)
        self.handoff(d)
        repeated = self.step(start=self.start(1))
        self.assertEqual(repeated.reason, 'stale_start_identity')
        self.assertFalse(repeated.start_pulse)
        self.assertEqual(self.base.start_calls, 0)

    def test_new_id_issued_at_handoff_cannot_start(self):
        handoff = self.handoff(self.eligible())
        d = self.step(start=self.start(1, handoff.now_ms))
        self.assertEqual(d.reason, 'start_predates_handoff')
        self.assertFalse(d.start_pulse)
        self.assertFalse(self.base.moving(self.now))
        self.assertEqual(self.base.start_calls, 0)

    def test_delayed_start_and_renewal_after_newer_stop(self):
        self.handoff(self.eligible())
        start = self.step(True, start=self.start(1))
        self.assertTrue(start.start_pulse)
        self.assertTrue(self.base.moving(self.now))
        self.assertEqual(self.base.start_calls, 1)
        renewal = self.step(True)
        self.assertFalse(renewal.start_pulse)
        stop = self.step(False)
        self.assertIsNotNone(stop.incident)
        self.assertLess(self.now, start.lease_until_ms)
        self.assertLess(self.now, renewal.lease_until_ms)
        receiver = SimulatedBase(self.profile, self.session)
        self.assertFalse(receiver.accept(stop, self.now))
        self.assertFalse(receiver.accept(start, self.now))
        self.assertFalse(receiver.accept(renewal, self.now))
        self.assertFalse(receiver.moving(self.now))
        self.assertEqual(receiver.start_calls, 0)

    def test_duplicate_permit_is_idempotent_and_cannot_extend_or_restart(self):
        self.handoff(self.eligible())
        d = self.step(True, start=self.start(1))
        self.assertTrue(self.base.moving(self.now))
        duplicate = replace(d)
        self.assertFalse(self.base.accept(duplicate, self.now + 1))
        self.assertTrue(self.base.moving(self.now + 1))
        self.assertEqual(self.base.until, d.lease_until_ms)
        self.assertEqual(self.base.start_calls, 1)
        self.assertFalse(self.base.accept(duplicate, d.lease_until_ms))
        self.assertFalse(self.base.moving(d.lease_until_ms))
        self.assertEqual(self.base.start_calls, 1)

    def test_conflicting_same_revision_remains_fail_closed(self):
        self.handoff(self.eligible())
        d = self.step(True, start=self.start(1))
        conflicting = replace(d, reason="conflicting decision")
        self.assertFalse(self.base.accept(conflicting, self.now + 1))
        self.assertFalse(self.base.moving(self.now + 1))
        self.assertFalse(self.base.accept(d, self.now + 2))
        self.assertFalse(self.base.moving(self.now + 2))
        self.assertEqual(self.base.start_calls, 1)

    def test_expired_start_decision_cannot_start_idle_receiver(self):
        self.handoff(self.eligible())
        start = self.step(True, start=self.start(1))
        receiver = SimulatedBase(self.profile, self.session)
        self.assertFalse(receiver.accept(start, start.lease_until_ms))
        self.assertEqual(receiver.start_calls, 0)

    def test_generation_exhaustion_fails_closed(self):
        # Seed the protocol boundary without iterating through every revision.
        self.gate.revision = 2**63 - 1
        for _ in range(self.profile.recovery_samples):
            d = self.step(True)
        self.assertEqual(d.reason, 'recovery_generation_exhausted')
        self.assertIsNotNone(d.incident)
        self.assertIsNone(d.recovery_generation)
        self.assertEqual(d.clear_samples, 0)

    def test_replay_exports_generation(self):
        events = [
            {'now_ms': t, 'sample': {'seq': t, 'captured_ms': t, 'clear': True}}
            for t in range(1, self.profile.recovery_samples + 1)
        ]
        rows = list(run(events, self.profile, self.session))
        for row in rows[:-1]:
            self.assertIsNone(row['decision']['recovery_generation'])
        final = rows[-1]['decision']
        self.assertGreater(final['recovery_generation'], 0)
        self.assertFalse(rows[-1]['motor_active'])


class TestSingleSample(RecoveryCases, unittest.TestCase):
    profile = Profile(12, 4, 1, 4)


class TestThreeSamples(RecoveryCases, unittest.TestCase):
    profile = Profile(35, 9, 3, 7)


if __name__ == '__main__':
    unittest.main()
