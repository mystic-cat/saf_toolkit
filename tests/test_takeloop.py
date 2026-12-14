"""Tests for takeloop.py (Trim to one loop). Pure Python, no Blender.

No real recorded take exists yet; the takes here are synthetic, built by
tools/make_loop_take.py from the real standing capture (a sway of known period with noise and
jittered times, and a drift with no cycle in it).

  python -m unittest tests.test_takeloop        (from the repo folder)
"""
import os
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "tools"))
import gamepose  # noqa: E402
import make_loop_take  # noqa: E402
import takeloop  # noqa: E402

BASE = gamepose.load_capture(make_loop_take.REAL)


def take(**kw):
    return gamepose.load_capture(make_loop_take.loop_take(base=BASE, **kw))


class FindLoopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # 1.9 s sway, 2.3 cycles at 15 fps (28.5 frames a cycle: not a whole number), noise, jitter
        cls.cap = take(period_s=1.9, cycles=2.3, fps=15.0)
        cls.res = takeloop.find_loop(cls.cap)

    def test_period_found(self):
        self.assertTrue(self.res.found, self.res.reason)
        self.assertAlmostEqual(self.res.seconds, 1.9, delta=1.0 / 15.0)

    def test_one_cycle_not_two(self):
        # 57 frames is two cycles almost exactly and dips deeper than 28 or 29; one cycle wins.
        self.assertIn(self.res.end - self.res.start, (28, 29))

    def test_join_error_small(self):
        self.assertLess(self.res.join_deg, 2.0)
        self.assertIn("worst bone at the join", self.res.text())

    def test_join_matches_motion_direction(self):
        # Half a cycle on, many poses are close but moving the other way; the join is not there.
        D, _W = takeloop.distances(takeloop.frame_features(self.cap))
        s, e = self.res.start, self.res.end
        self.assertLess(takeloop._join_cost(D, s, e), takeloop._join_cost(D, s, s + 14))

    def test_other_timings(self):
        for kw, period in ((dict(period_s=1.3, cycles=3.1, fps=24.0), 1.3),
                           (dict(period_s=2.7, cycles=2.3, fps=10.0), 2.7),
                           (dict(period_s=1.0, cycles=1.4, fps=30.0), 1.0),   # just over one cycle
                           (dict(period_s=1.9, cycles=2.3, fps=15.0, noise_deg=0.5), 1.9)):
            res = takeloop.find_loop(take(**kw))
            self.assertTrue(res.found, (kw, res.reason))
            self.assertAlmostEqual(res.seconds, period, delta=1.0 / kw["fps"], msg=kw)
            self.assertLess(res.join_deg, 3.0, kw)

    def test_travel_does_not_change_the_loop(self):
        walked = take(period_s=1.9, cycles=2.3, fps=15.0, travel=0.8)
        res = takeloop.find_loop(walked)
        self.assertEqual((res.start, res.end), (self.res.start, self.res.end))
        dist, yaw = takeloop.travel_per_cycle(walked, res.start, res.end)
        self.assertAlmostEqual(dist, 0.8 * (res.end - res.start) / 15.0, delta=0.01)
        self.assertAlmostEqual(yaw, 0.0, places=3)

    def test_trim_plan_repeats_the_first_pose(self):
        plan = takeloop.trim_plan(self.cap, 3, 8)
        self.assertEqual(plan, [(3, 3), (4, 4), (5, 5), (6, 6), (7, 7), (3, 8)])


class NoLoopTests(unittest.TestCase):
    def test_drift_has_no_loop(self):
        res = takeloop.find_loop(gamepose.load_capture(make_loop_take.drift_take(base=BASE)))
        self.assertFalse(res.found)
        self.assertIn("never comes back round", res.reason)
        self.assertTrue(res.text().startswith("no loop"))

    def test_still_take_has_no_loop(self):
        res = takeloop.find_loop(take(period_s=1.9, cycles=2.3, fps=15.0, noise_deg=0.0, still=True))
        self.assertFalse(res.found)
        self.assertIn("barely moves", res.reason)

    def test_join_limit_refuses(self):
        res = takeloop.find_loop(take(period_s=1.9, cycles=2.3, fps=15.0, noise_deg=0.5), join_limit=0.2)
        self.assertFalse(res.found)
        self.assertIn("limit 0.2", res.reason)

    def test_too_short(self):
        res = takeloop.find_loop(take(period_s=1.9, cycles=0.1, fps=15.0))
        self.assertFalse(res.found)


class OverrideTests(unittest.TestCase):
    def test_his_start_and_end_measured(self):
        cap = take(period_s=1.9, cycles=2.3, fps=15.0)
        good = takeloop.check_loop(cap, 2, 30)
        bad = takeloop.check_loop(cap, 2, 16)        # half a cycle: a visible jump
        self.assertTrue(good.found and bad.found)
        self.assertLess(good.join_deg, 2.5)
        self.assertGreater(bad.join_deg, 5.0)
        self.assertAlmostEqual(good.seconds, gamepose.frame_times(cap)[30] - gamepose.frame_times(cap)[2])

    def test_bad_range_refused(self):
        cap = take(period_s=1.9, cycles=2.3, fps=15.0)
        n = gamepose.frame_count(cap)
        for s, e in ((5, 5), (6, 2), (0, n)):
            self.assertFalse(takeloop.check_loop(cap, s, e).found)

    def test_cloth_and_face_left_out(self):
        names = [BASE["bones"][i]["name"] for i, _p in takeloop.main_bone_indices(BASE)]
        self.assertGreaterEqual(len(names), 20)
        self.assertFalse([n for n in names if n.startswith(("Cloth", "faceBone", "TF_"))])


class RealTakeTests(unittest.TestCase):
    """A trimmed copy of the first real take (PoseCapture 0.2.1, idle_loop_f, 12-14): every 6th of
    180 frames (3.0 s), the main body bones and their ancestors. A 3 s standing idle: the body
    moves (head about 13 mm) but the pose never comes back round inside the take."""

    @classmethod
    def setUpClass(cls):
        cls.cap = gamepose.load_capture(os.path.join(REPO, "tests", "data", "real_idle_take_f.json"))

    def test_reads_as_a_take(self):
        self.assertEqual(gamepose.frame_count(self.cap), 30)
        self.assertTrue(gamepose.layout_of(self.cap))
        self.assertIn("26 of 26", gamepose.layout_note(self.cap))
        self.assertEqual(gamepose.frame_rate(self.cap), 10)

    def test_frames_agree_with_the_bones_block(self):
        tp = gamepose.layout_of(self.cap)
        root = gamepose.xf_matrix(self.cap["frames"][0]["root"], tp)
        w = [gamepose.mul(root, m) for m in gamepose.worlds(self.cap, 0)]
        for i, b in enumerate(self.cap["bones"]):
            self.assertLess(gamepose.max_error(w[i], gamepose.xf_matrix(b["world"], tp)), 1e-3, b["name"])

    def test_body_moves(self):
        first = gamepose.anchor(gamepose.capture_targets(self.cap, 0), "Root", gamepose.identity())
        last = gamepose.anchor(gamepose.capture_targets(self.cap, 29), "Root", gamepose.identity())
        head = sum((first["C_Head"][i][3] - last["C_Head"][i][3]) ** 2 for i in range(3)) ** 0.5
        self.assertGreater(head, 0.005)
        self.assertLess(head, 0.05)

    def test_largest_move_is_about_a_centimetre(self):
        moved, bone = takeloop.largest_move(self.cap)
        self.assertTrue(0.008 < moved < 0.03, (moved, bone))
        self.assertIn(bone, [n for n in takeloop.MAIN_BONES])

    def test_no_loop_inside_three_seconds(self):
        res = takeloop.find_loop(self.cap)
        self.assertFalse(res.found)
        self.assertIn("never comes back round", res.reason)
        self.assertLess(res.motion_deg, 1.0)

    def test_frame_rate_of_synthetic(self):
        self.assertEqual(gamepose.frame_rate(take(period_s=1.9, cycles=2.3, fps=15.0)), 15)


if __name__ == "__main__":
    unittest.main()
