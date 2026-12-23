"""Tests for packclip.py: reading a pack's clip in the forms packs hold them (2.5.80)."""
import importlib
import json
import math
import os
import sys
import tempfile
import types
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tests"))
if "sf_clip_pkg" not in sys.modules:
    pkg = types.ModuleType("sf_clip_pkg")
    pkg.__path__ = [REPO]
    sys.modules["sf_clip_pkg"] = pkg
pc = importlib.import_module("sf_clip_pkg.packclip")
import clip_maker  # noqa: E402

TURN = clip_maker.quat((0, 0, 1), math.pi / 2)
TRACKS = {
    "COM": {"translation": ((0.0, 1.0), ((0.0, 0.0, 1.0), (0.0, 0.0, 1.0))),
            "rotation": ((0.0, 0.5, 1.0), ((0.0, 0.0, 0.0, 1.0), TURN, (0.0, 0.0, 0.0, 1.0)))},
    "L_Thigh": {"translation": ((0.0, 1.0), ((0.1, 0.0, 0.1), (0.3, 0.0, 0.1))),
                "rotation": ((0.0, 1.0), ((0.0, 0.0, 0.0, 1.0), (0.0, 0.0, 0.0, 1.0)))},
}


class Reading(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="ssf_clip_")

    def write(self, name, data):
        path = os.path.join(self.dir, name)
        with open(path, "wb") as fh:
            fh.write(data)
        return path

    def test_gzipped_glb_without_a_node_tree(self):
        clip = pc.read(self.write("a.glb", clip_maker.flat_glb(TRACKS)))
        self.assertEqual(sorted(clip.bones()), ["COM", "L_Thigh"])
        self.assertAlmostEqual(clip.seconds, 1.0)
        self.assertEqual(clip.generator, "fastgltf")
        self.assertEqual(clip.root_note(), "")
        self.assertTrue(clip.tracks["COM"].moves())

    def test_plain_glb_reads_the_same(self):
        a = pc.read(self.write("a.glb", clip_maker.flat_glb(TRACKS)))
        b = pc.read(self.write("b.glb", clip_maker.flat_glb(TRACKS, zipped=False)))
        self.assertEqual(a.tracks["COM"].keys, b.tracks["COM"].keys)

    def test_embedded_gltf(self):
        skeleton = {"asset": {"version": "2.0"}, "nodes": [{"name": "Root", "children": [1]}, {"name": "COM", "children": [2]},
                                                           {"name": "L_Thigh"}]}
        text = json.dumps(clip_maker.on_skeleton(skeleton, TRACKS)).encode("utf-8")
        clip = pc.read(self.write("c.gltf", text))
        self.assertEqual(sorted(clip.bones()), ["COM", "L_Thigh"])
        self.assertEqual(clip.name, "oracle")

    def test_values_between_keys(self):
        clip = pc.read(self.write("a.glb", clip_maker.flat_glb(TRACKS)))
        rows = pc.samples(clip.tracks["COM"])
        self.assertEqual([r[0] for r in rows], [0.0, 0.5, 1.0])
        # the translation has two keys; at the rotation's middle key it is read off its line
        self.assertAlmostEqual(rows[1][1][2], 1.0)
        half = pc.value_at(*clip.tracks["COM"].keys["rotation"], 0.25, turn=True)
        want = clip_maker.quat((0, 0, 1), math.pi / 4)
        for a, b in zip(half, want):
            self.assertAlmostEqual(a, b, places=5)
        slid = pc.value_at(*clip.tracks["L_Thigh"].keys["translation"], 0.5)
        self.assertAlmostEqual(slid[0], 0.2, places=5)

    def test_short_way_round(self):
        a, b = clip_maker.quat((0, 0, 1), 0.2), tuple(-x for x in clip_maker.quat((0, 0, 1), 0.4))
        mid = pc.value_at([0.0, 1.0], [a, b], 0.5, turn=True)
        want = clip_maker.quat((0, 0, 1), 0.3)
        self.assertAlmostEqual(abs(sum(x * y for x, y in zip(mid, want))), 1.0, places=5)

    def test_fit(self):
        clip = pc.read(self.write("a.glb", clip_maker.flat_glb(TRACKS)))
        have, lack = pc.fit(clip, {"com", "Other"})
        self.assertEqual((have, lack), ({"COM": "com"}, ["L_Thigh"]))
        self.assertAlmostEqual(pc.fit_share(clip, {"COM", "L_Thigh", "X"}), 1.0)
        self.assertAlmostEqual(pc.fit_share(clip, {"COM"}), 0.5)

    def test_moving_root_is_said(self):
        tracks = dict(TRACKS)
        tracks["Root"] = {"translation": ((0.0, 1.0), ((0.0, 0.0, 0.0), (1.0, 0.0, 0.0)))}
        clip = pc.read(self.write("r.glb", clip_maker.flat_glb(tracks)))
        self.assertIn("Root moves", clip.root_note())

    def test_bad_files_say_why(self):
        with self.assertRaises(pc.ClipReadError):
            pc.read(self.write("x.glb", b"not a clip"))
        with self.assertRaises(pc.ClipReadError):
            pc.read(self.write("y.gltf", json.dumps({"nodes": [{"name": "a"}]}).encode()))
        with self.assertRaises(pc.ClipReadError):
            pc.read(os.path.join(self.dir, "missing.glb"))


if __name__ == "__main__":
    unittest.main()
