from dataclasses import replace
from pathlib import Path
import unittest

from candidate import LocallyGuardedBase, Profile
from lab.local_veto import Trial, cases

ROOT = Path(__file__).resolve().parents[1]


class LocalVetoTests(unittest.TestCase):
    def setUp(self):
        self.profile = Profile.load(ROOT / "candidate" / "profiles" / "alternate.json")

    def test_matched_cases(self):
        for name in ("alternate", "demo"):
            profile = Profile.load(ROOT / "candidate" / "profiles" / f"{name}.json")
            for label, result, expected in cases(profile):
                with self.subTest(profile=name, case=label):
                    self.assertEqual(result, expected)

    def test_never_observed_local_zone(self):
        q = Trial(self.profile)
        q.step(ack=q.eligible())
        q.step(start=True)
        self.assertEqual(q.result(), (1, 0, 1, 0))

    def test_unordered_or_invalid_local_reading_latches_hold(self):
        for capture_offset, reading in ((-1, True), (1, True), (0, 1)):
            with self.subTest(offset=capture_offset, reading=reading):
                q = Trial(self.profile)
                q.armed()
                q.observe(True)
                q.step(start=True)
                self.assertTrue(q.local.moving(q.t))
                t = q.tick()
                capture = q.local.local_capture if capture_offset == -1 else t+capture_offset
                q.local.observe(now_ms=t, captured_ms=capture, clear=reading)
                self.assertFalse(q.local.moving(q.t))
                q.observe(True)
                self.assertFalse(q.local.moving(q.t))

    def test_local_timeout_cannot_be_hidden_by_new_reading(self):
        q = Trial(self.profile)
        q.armed()
        q.step(start=True)
        q.t = q.local.local_until - 1
        q.observe(True)
        q.step(sample=True)
        self.assertEqual(q.result(), (1, 1, 1, 0))

    def test_late_capture_from_before_block_cannot_release_hold(self):
        q = Trial(self.profile)
        q.observe(True)
        q.t += 3
        t = q.tick()
        q.local.observe(now_ms=t, captured_ms=t-2, clear=False)
        q.local.observe(now_ms=q.tick(), captured_ms=t-1, clear=True)
        self.assertIsNone(q.local.released_at)
        q.observe(True)
        self.assertEqual(q.local.released_at, q.t)

    def test_unknown_or_same_tick_handoff_does_not_authorize(self):
        for key in (None, "same"):
            with self.subTest(stamp=key):
                q = Trial(self.profile)
                q.armed()
                d = q.step(start=True, deliver=False)
                bad = replace(d, operator_issued_ms=q.local.released_at if key else None)
                q.deliver(bad)
                self.assertEqual(q.local.start_calls, 0)

    def test_local_false_clear_is_not_detected(self):
        q = Trial(self.profile)
        q.armed()
        q.step(start=True)
        # Neither source emits the physical event. There is no claim of protection.
        self.assertTrue(q.local.moving(q.t))

    def test_bad_local_age_is_not_silently_defaulted(self):
        for value in (True, 0, -1):
            with self.assertRaises(ValueError):
                LocallyGuardedBase(self.profile, 1, max_local_age_ms=value)


if __name__ == "__main__":
    unittest.main()
