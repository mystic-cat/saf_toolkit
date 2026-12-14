"""Tests for gamepose.py (PoseCapture files onto the rig). Pure Python, no Blender.

  python -m unittest tests.test_gamepose        (from the repo folder)
"""
import copy
import json
import math
import os
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "tools"))
import gamepose  # noqa: E402
import make_sample_capture  # noqa: E402

DATA = os.path.join(REPO, "tests", "data")


def rest_rig():
    """The template's rest skeleton as a rig would hold it: {name: matrix_local}, parents, order."""
    tree = make_sample_capture.rest_tree()
    names = [n for n, _, _ in tree]
    worlds, rest, parent_of = [], {}, {}
    for name, p, local in tree:
        worlds.append(local if p < 0 else gamepose.mul(worlds[p], local))
        rest[name] = worlds[-1]
        parent_of[name] = names[p] if p >= 0 else None
    return rest, parent_of, names


def armature_matrices(basis, rest, parent_of, order):
    """What Blender computes: posed = parent_posed * (parent_rest^-1 * rest) * basis."""
    posed = {}
    for b in order:
        p = parent_of[b]
        rel = gamepose.mul(gamepose.inverse(rest[p]), rest[b]) if p else rest[b]
        base = posed[p] if p else gamepose.identity()
        posed[b] = gamepose.mul(gamepose.mul(base, rel), basis[b])
    return posed


class LoadTests(unittest.TestCase):
    def test_samples_load(self):
        pose = gamepose.load_capture(os.path.join(DATA, "sample_pose.json"))
        take = gamepose.load_capture(os.path.join(DATA, "sample_take.json"))
        self.assertEqual(pose["kind"], "pose")
        self.assertEqual(gamepose.frame_count(pose), 0)
        self.assertEqual(gamepose.frame_count(take), 6)
        self.assertEqual(len(take["frames"][0]["world"]), len(take["bones"]))

    def test_refuses_other_files(self):
        with self.assertRaises(gamepose.CaptureError):
            gamepose.load_capture({"format": "Something"})
        with self.assertRaises(gamepose.CaptureError):
            gamepose.load_capture({"format": "PoseCapture", "formatVersion": 99, "bones": [{}]})

    def test_refuses_bad_parent_and_short_frames(self):
        cap = gamepose.load_capture(os.path.join(DATA, "sample_take.json"))
        bad = copy.deepcopy(cap)
        bad["bones"][3]["parent"] = 7
        with self.assertRaises(gamepose.CaptureError):
            gamepose.load_capture(bad)
        short = copy.deepcopy(cap)
        short["frames"][2]["world"].pop()
        with self.assertRaises(gamepose.CaptureError):
            gamepose.load_capture(short)

    def test_null_number_refused(self):
        cap = gamepose.load_capture(os.path.join(DATA, "sample_pose.json"))
        cap = copy.deepcopy(cap)
        cap["bones"][5]["world"]["t"][1] = None
        with self.assertRaises(gamepose.CaptureError):
            gamepose.worlds(cap)


class MathTests(unittest.TestCase):
    def test_inverse_with_scale(self):
        m = gamepose.xf_matrix({"r": [0, -1, 0, 1, 0, 0, 0, 0, 1], "t": [3, 4, 5], "s": 2.0})
        self.assertLess(gamepose.max_error(gamepose.mul(m, gamepose.inverse(m)), gamepose.identity()), 1e-9)

    def test_flat_and_object_forms_agree(self):
        obj = {"r": [1, 0, 0, 0, 0, -1, 0, 1, 0], "t": [1, 2, 3], "s": 1.5}
        flat = obj["r"] + obj["t"] + [obj["s"]]
        self.assertEqual(gamepose.xf_matrix(obj), gamepose.xf_matrix(flat))

    def test_decompose(self):
        a = math.radians(40)
        m = [[math.cos(a), -math.sin(a), 0, 1], [math.sin(a), math.cos(a), 0, 2], [0, 0, 1, 3], [0, 0, 0, 1]]
        loc, q, s = gamepose.decompose(m)
        self.assertEqual(loc, [1, 2, 3])
        self.assertAlmostEqual(q[0], math.cos(a / 2), places=9)
        self.assertAlmostEqual(q[3], math.sin(a / 2), places=9)
        self.assertAlmostEqual(s[0], 1.0, places=9)

    def test_conversion_is_identity_at_unit_scale(self):
        m = gamepose.xf_matrix({"r": [0, -1, 0, 1, 0, 0, 0, 0, 1], "t": [3, 4, 5], "s": 1.0})
        self.assertEqual(gamepose.game_to_blender(m), m)
        scaled = gamepose.game_to_blender(m, 0.5)
        self.assertEqual(gamepose.translation(scaled), [1.5, 2.0, 2.5])


class PoseTests(unittest.TestCase):
    def setUp(self):
        self.rest, self.parent_of, self.order = rest_rig()
        self.cap = gamepose.load_capture(os.path.join(DATA, "sample_pose.json"))

    def test_rest_targets_give_identity_basis(self):
        basis = gamepose.pose_basis(dict(self.rest), self.rest, self.parent_of, self.order)
        worst = max(gamepose.max_error(b, gamepose.identity()) for b in basis.values())
        self.assertLess(worst, 1e-6)

    def test_capture_lands_on_rig(self):
        targets = gamepose.capture_targets(self.cap)
        # The rig's Root sits at the origin with no turn (the scene's Root object, unmoved).
        targets = gamepose.anchor(targets, "Root", gamepose.identity())
        wanted = {b: targets[b] for b in self.order if b in targets}
        self.assertEqual(len(wanted), len(self.order))
        basis = gamepose.pose_basis(wanted, self.rest, self.parent_of, self.order)
        posed = armature_matrices(basis, self.rest, self.parent_of, self.order)
        worst = max(gamepose.max_error(posed[b], wanted[b]) for b in self.order)
        self.assertLess(worst, 1e-5)
        # The made-up crouch: hips 0.18 lower than rest; the actor's world spot and yaw dropped out.
        drop = self.rest["C_Hips"][2][3] - posed["C_Hips"][2][3]
        self.assertAlmostEqual(drop, make_sample_capture.HIPS_DROP, places=5)
        # A bent bone really moved; an untouched one is at identity basis.
        self.assertGreater(gamepose.max_error(basis["L_Thigh"], gamepose.identity()), 0.1)
        self.assertLess(gamepose.max_error(basis["R_Foot"], gamepose.identity()), 1e-5)

    def test_anchor_follows_moved_actor(self):
        moved = [[0, -1, 0, 2.0], [1, 0, 0, -1.0], [0, 0, 1, 0.5], [0, 0, 0, 1]]
        targets = gamepose.anchor(gamepose.capture_targets(self.cap), "Root", moved)
        self.assertLess(gamepose.max_error(targets["Root"], moved), 1e-9)
        here = gamepose.anchor(gamepose.capture_targets(self.cap), "Root", gamepose.identity())
        expect = gamepose.mul(moved, here["C_Head"])
        self.assertLess(gamepose.max_error(targets["C_Head"], expect), 1e-9)

    def test_missing_bones_keep_rest_relative_to_parent(self):
        targets = gamepose.anchor(gamepose.capture_targets(self.cap), "Root", gamepose.identity())
        partial = {b: targets[b] for b in ("C_Hips", "L_Thigh")}
        basis = gamepose.pose_basis(partial, self.rest, self.parent_of, self.order)
        self.assertLess(gamepose.max_error(basis["L_Calf"], gamepose.identity()), 1e-12)
        posed = armature_matrices(basis, self.rest, self.parent_of, self.order)
        self.assertLess(gamepose.max_error(posed["L_Thigh"], targets["L_Thigh"]), 1e-6)

    def test_unit_scale_detected(self):
        game_units = make_sample_capture.capture("pose", "big", unit=70.0)
        game_units = gamepose.load_capture(json.loads(json.dumps(game_units)))
        rel = gamepose.relative_to_top(gamepose.worlds(game_units))
        names = [b["name"] for b in game_units["bones"]]
        heads = {b: gamepose.translation(m) for b, m in self.rest.items()}
        scale, pairs = gamepose.detect_unit_scale(rel, names, heads, self.parent_of)
        self.assertGreater(pairs, 50)
        self.assertAlmostEqual(scale, 1 / 70.0, places=6)

    def test_take_frames_differ(self):
        take = gamepose.load_capture(os.path.join(DATA, "sample_take.json"))
        a = gamepose.capture_targets(take, frame=0)["L_Calf"]
        b = gamepose.capture_targets(take, frame=1)["L_Calf"]
        self.assertGreater(gamepose.max_error(a, b), 0.01)
        self.assertEqual(len(gamepose.frame_times(take)), 6)

    def test_take_in_place_and_with_travel(self):
        take = gamepose.load_capture(os.path.join(DATA, "sample_take.json"))
        here = gamepose.identity()
        last = gamepose.frame_count(take) - 1
        still0 = gamepose.take_frame_targets(take, 0, 1.0, False, "Root", here)
        still5 = gamepose.take_frame_targets(take, last, 1.0, False, "Root", here)
        self.assertLess(gamepose.max_error(still0["Root"], still5["Root"]), 1e-9)
        walk0 = gamepose.take_frame_targets(take, 0, 1.0, True, "Root", here)
        walk5 = gamepose.take_frame_targets(take, last, 1.0, True, "Root", here)
        self.assertLess(gamepose.max_error(walk0["Root"], still0["Root"]), 1e-9)
        moved = [walk5["Root"][i][3] - walk0["Root"][i][3] for i in range(3)]
        # The made-up actor walked along its own +Y; the rig's Root frame is the actor's frame.
        self.assertAlmostEqual(moved[1], last * make_sample_capture.WALK_STEP, places=6)
        self.assertAlmostEqual(moved[0], 0.0, places=6)
        # The pose itself is the same either way: only the whole body moved.
        rel_still = gamepose.mul(gamepose.inverse(still5["Root"]), still5["L_Calf"])
        rel_walk = gamepose.mul(gamepose.inverse(walk5["Root"]), walk5["L_Calf"])
        self.assertLess(gamepose.max_error(rel_still, rel_walk), 1e-9)

    def test_version_1_take_still_reads(self):
        take = gamepose.load_capture(os.path.join(DATA, "sample_take.json"))
        tp = gamepose.layout_of(take)   # the made-up sample is written as stated
        self.assertFalse(tp)
        old = copy.deepcopy(take)
        old["formatVersion"] = 1
        for fr in old["frames"]:
            root = gamepose.xf_matrix(fr.pop("root"), tp)
            fr["world"] = [self._flat(gamepose.mul(root, gamepose.xf_matrix(x, tp))) for x in fr["world"]]
        old = gamepose.load_capture(old)
        for k in (0, 3):
            a = gamepose.take_frame_targets(take, k, 1.0, True, "Root", gamepose.identity())
            b = gamepose.take_frame_targets(old, k, 1.0, True, "Root", gamepose.identity())
            self.assertLess(gamepose.max_error(a["C_Head"], b["C_Head"]), 1e-6)

    def test_version_2_frame_needs_root(self):
        take = copy.deepcopy(gamepose.load_capture(os.path.join(DATA, "sample_take.json")))
        del take["frames"][1]["root"]
        with self.assertRaises(gamepose.CaptureError):
            gamepose.load_capture(take)

    @staticmethod
    def _flat(m):
        return [m[i][j] for i in range(3) for j in range(3)] + [m[0][3], m[1][3], m[2][3], 1.0]

    def test_name_matching(self):
        got = gamepose.match_names(["C_Hips", "l_thigh", "Extra"], ["C_Hips", "L_Thigh", "R_Thigh"])
        self.assertEqual(got, {"C_Hips": "C_Hips", "L_Thigh": "l_thigh"})


class RealCaptureTests(unittest.TestCase):
    """A real PoseCapture 0.2.0 file (standing idle, VCO female, 12-14). Its rotations are the
    transpose of what its "convention" text says; read as stated, Load Game Pose twisted the
    body into spirals. The layout must be found from the file itself."""

    def setUp(self):
        self.cap = gamepose.load_capture(os.path.join(DATA, "real_standing_idle_f.json"))

    def test_layout_found_transposed(self):
        tp, counts = gamepose.rotation_layout(self.cap)
        self.assertTrue(tp)
        self.assertEqual(counts["of"], 391)
        self.assertEqual(counts["transposed"], 391)
        self.assertLess(counts["as_stated"], 50)
        self.assertIn("transposed: 391 of 391", gamepose.layout_note(self.cap))

    def test_layout_wins_over_the_default(self):
        old = gamepose.ROTATION_TRANSPOSED
        try:
            gamepose.ROTATION_TRANSPOSED = False
            self.assertTrue(gamepose.rotation_layout(self.cap)[0])
            gamepose.ROTATION_TRANSPOSED = True
            sample = gamepose.load_capture(os.path.join(DATA, "sample_pose.json"))
            self.assertFalse(gamepose.rotation_layout(sample)[0])
        finally:
            gamepose.ROTATION_TRANSPOSED = old

    def test_every_node_agrees_with_its_parent(self):
        tp = gamepose.layout_of(self.cap)
        bones = self.cap["bones"]
        w = gamepose.worlds(self.cap)
        for i, b in enumerate(bones):
            if b.get("parent", -1) >= 0:
                got = gamepose.mul(w[b["parent"]], gamepose.xf_matrix(b["local"], tp))
                self.assertLess(gamepose.max_error(got, w[i]), 1e-3, b.get("name"))

    def test_rotations_are_proper(self):
        for b in self.cap["bones"]:
            m = gamepose.xf_matrix(dict(b["world"], s=1.0), gamepose.layout_of(self.cap))
            r = [row[:3] for row in m[:3]]
            det = (r[0][0] * (r[1][1] * r[2][2] - r[1][2] * r[2][1])
                   - r[0][1] * (r[1][0] * r[2][2] - r[1][2] * r[2][0])
                   + r[0][2] * (r[1][0] * r[2][1] - r[1][1] * r[2][0]))
            self.assertGreater(det, 0.5, b["name"])   # never a mirror
            if not b["name"].startswith("faceBone_"):  # face bones carry face-morph squash
                self.assertAlmostEqual(det, 1.0, places=2, msg=b["name"])

    def test_standing_heights_in_metres(self):
        targets = gamepose.anchor(gamepose.capture_targets(self.cap), "Root", gamepose.identity())
        z = {n: targets[n][2][3] for n in ("C_Head", "C_hips", "L_Foot", "R_Foot")}
        self.assertTrue(1.5 < z["C_Head"] < 1.75, z)
        self.assertTrue(z["C_Head"] > z["C_hips"] > max(z["L_Foot"], z["R_Foot"]), z)
        self.assertLess(max(z["L_Foot"], z["R_Foot"]), 0.2, z)


if __name__ == "__main__":
    unittest.main()
