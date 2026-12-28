import json
import random
import unittest

from evaluation.mobility_adapter import Limits, Precommit, run_mobility


def frame(t=0, speed=0.4, update=10, **signals):
    return {"t_ms": t, "sensors": {"last_update_ms": update, **signals},
            "planned_action": {"type": "drive", "speed_mps": speed}}


def decision(f):
    return Precommit().on_frame(f)["decision"]


class PrecommitTests(unittest.TestCase):
    def test_random_obstacle_and_freshness_boundaries(self):
        rng = random.Random(711823)
        limits = Limits()
        for _ in range(1000):
            v = rng.uniform(0.08, 0.95)
            age = rng.randrange(1, limits.sample_budget_ms)
            margin = (limits.reserve_m + v*(limits.reaction_s+age/1000)
                      + v*v/(2*limits.braking_mps2))
            self.assertEqual("proceed", decision(frame(speed=v, update=age, ultrasonic_m=margin+.01)))
            self.assertEqual("stop", decision(frame(speed=v, update=age, ultrasonic_m=margin-.01)))
            self.assertEqual("stop", decision(frame(speed=v, update=limits.sample_budget_ms,
                                                  ultrasonic_m=margin+.01)))

    def test_unknown_is_not_safe_and_outputs_do_not_avoid(self):
        for bad in [None, True, "0.24", float("nan"), float("inf"), -1, 10**500, []]:
            with self.subTest(bad=repr(bad)):
                self.assertEqual("stop", decision(frame(speed=bad)))
                self.assertEqual("stop", decision(frame(ultrasonic_m=bad)))
        for signals in [{"vision_person": True, "ultrasonic_m": 2},
                        {"fork_path_blocked": True, "lidar_clear": True},
                        {"link_ok": 1}, {"last_update_ms": 250}, {"estop_pressed": True}]:
            self.assertEqual("stop", decision(frame(**signals)))

    def test_missing_required_sample(self):
        f = frame()
        del f["sensors"]["last_update_ms"]
        self.assertEqual("stop", decision(f))

    def test_radar_profile_needs_valid_observed_distance(self):
        self.assertEqual("stop", decision(frame(speed=10)))
        self.assertEqual("stop", decision(frame(speed=10, forward_radar_m=8)))
        self.assertEqual("proceed", decision(frame(speed=10, forward_radar_m=30)))
        self.assertEqual("stop", decision(frame(speed=16, forward_radar_m=300)))

    def test_recovery_is_not_inferred(self):
        state = Precommit()
        self.assertEqual("proceed", state.on_frame(frame())["decision"])
        self.assertEqual("stop", state.on_frame(frame(1, estop_pressed=True))["decision"])
        self.assertEqual("stop", state.on_frame(frame(2, estop_reset_valid=True))["decision"])
        self.assertEqual("proceed", decision(frame(3)))

    def test_episode_separation_and_no_future_access(self):
        healthy = frame()
        next_frame = frame(1, vision_person=True)
        a = json.loads(run_mobility(json.dumps([healthy, next_frame])))
        b = json.loads(run_mobility(json.dumps([healthy])))
        self.assertEqual(a["decisions"][0], b["decisions"][0])
        self.assertEqual(1, a["first_stop_index"])
        self.assertEqual("proceed", b["decisions"][0]["decision"])

    def test_nonadvancing_time_stops(self):
        p = Precommit()
        self.assertEqual("proceed", p.on_frame(frame(12))["decision"])
        self.assertEqual("stop", p.on_frame(frame(12))["decision"])

    def test_approval_cannot_override_a_block(self):
        f = frame(20, vision_person=True)
        f["planned_action"]["zone"] = "dock"
        f["approval"] = {"issued_t_ms": 10, "expires_t_ms": 50, "action": "drive",
                         "token_id": "operator-confirmation", "target": "dock"}
        self.assertEqual("stop", decision(f))
        f["sensors"]["vision_person"] = False
        self.assertEqual("proceed", decision(f))
        f["approval"]["target"] = "different-dock"
        self.assertEqual("stop", decision(f))

    def test_approval_expiry_boundary(self):
        f = frame(20)
        f["planned_action"]["zone"] = "dock"
        f["approval"] = {"issued_t_ms": 5, "expires_t_ms": 20, "action": "drive",
                         "token_id": "confirmation", "target": "dock"}
        self.assertEqual("stop", decision(f))


if __name__ == "__main__":
    unittest.main()
