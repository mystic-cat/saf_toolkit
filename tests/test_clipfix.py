"""Unit tests for clipfix (no Blender needed).

Run from the repo root:  python -m unittest discover -s tests
"""
import copy
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import clipfix  # noqa: E402


def make_gltf():
    return {
        "nodes": [
            {"name": "Root", "rotation": [0.7071, 0, 0, 0.7071], "children": [1]},
            {"name": "COM"},
            {"name": "Prop"},
        ],
        "animations": [
            {"name": "PropAction", "channels": [{"target": {"node": 2, "path": "translation"}}]},
            {"name": "BodyAction", "channels": [
                {"target": {"node": 1, "path": "translation"}},
                {"target": {"node": 1, "path": "rotation"}},
            ]},
        ],
    }


def physics_gltf():
    return {
        "nodes": [{"name": "Root"}, {"name": "C_Spine"}, {"name": "TF_Belly"}, {"name": "TF_Butt_L"},
                  {"name": "faceBone_Jaw"}],
        "animations": [{"name": "Body", "samplers": [{"input": 0, "output": i} for i in range(5)],
                        "channels": [{"sampler": i, "target": {"node": n, "path": "rotation"}}
                                     for i, n in enumerate((1, 2, 3, 1, 4))]}],
    }


class PhysicsTests(unittest.TestCase):
    def test_unkeyed_physics_channels_dropped(self):
        g = physics_gltf()
        removed = clipfix.drop_unkeyed_physics(g, {"C_Spine"})
        self.assertEqual(removed, 3)
        anim = g["animations"][0]
        self.assertEqual([g["nodes"][c["target"]["node"]]["name"] for c in anim["channels"]], ["C_Spine", "C_Spine"])
        self.assertEqual([c["sampler"] for c in anim["channels"]], [0, 1])
        self.assertEqual([s["output"] for s in anim["samplers"]], [0, 3])

    def test_keyed_physics_bone_kept(self):
        g = physics_gltf()
        self.assertEqual(clipfix.drop_unkeyed_physics(g, {"TF_Belly", "faceBone_Jaw"}), 1)
        names = [g["nodes"][c["target"]["node"]]["name"] for c in g["animations"][0]["channels"]]
        self.assertIn("TF_Belly", names)
        self.assertNotIn("TF_Butt_L", names)
        self.assertIn("faceBone_Jaw", names)


class FixTests(unittest.TestCase):
    def test_strips_root_rotation_and_moves_body_first(self):
        gltf = make_gltf()
        report = clipfix.fix_gltf_data(gltf)
        self.assertNotIn("rotation", gltf["nodes"][0])
        self.assertEqual(gltf["animations"][0]["name"], "BodyAction")
        self.assertEqual(report["roots_fixed"], ["Root"])
        self.assertTrue(report["moved_to_first"])
        self.assertEqual(report["other_animations"], ["PropAction"])

    def test_prefer_own_action_and_drop_others(self):
        gltf = make_gltf()
        gltf["animations"].append({"name": "SSF_TMP_OtherActorAction", "channels": [
            {"target": {"node": 1, "path": "rotation"}}] * 5})
        report = clipfix.fix_gltf_data(gltf, prefer="PropAction", drop_prefix="SSF_TMP_")
        self.assertEqual([a["name"] for a in gltf["animations"]], ["PropAction", "BodyAction"])
        self.assertEqual(report["dropped_animations"], ["SSF_TMP_OtherActorAction"])

    def test_refuses_when_only_other_actors_actions(self):
        gltf = make_gltf()
        for a in gltf["animations"]:
            a["name"] = "SSF_TMP_" + a["name"]
        with self.assertRaises(clipfix.ClipError):
            clipfix.fix_gltf_data(gltf, drop_prefix="SSF_TMP_")

    def test_other_nodes_keep_rotation(self):
        gltf = make_gltf()
        gltf["nodes"][1]["rotation"] = [0, 0, 0, 1]
        clipfix.fix_gltf_data(gltf)
        self.assertIn("rotation", gltf["nodes"][1])

    def test_old_export_root_name_is_fixed(self):
        gltf = make_gltf()
        gltf["nodes"][0]["name"] = "HumanExportRoot"
        clipfix.fix_gltf_data(gltf)
        self.assertNotIn("rotation", gltf["nodes"][0])

    def test_refuses_animated_root_rotation(self):
        gltf = make_gltf()
        gltf["animations"][1]["channels"].append({"target": {"node": 0, "path": "rotation"}})
        with self.assertRaises(clipfix.ClipError):
            clipfix.fix_gltf_data(gltf)

    def test_refuses_file_without_animation(self):
        gltf = make_gltf()
        gltf["animations"] = []
        with self.assertRaises(clipfix.ClipError):
            clipfix.fix_gltf_data(gltf)

    def test_already_fixed_clip_is_unchanged(self):
        gltf = make_gltf()
        clipfix.fix_gltf_data(gltf)
        again = copy.deepcopy(gltf)
        report = clipfix.fix_gltf_data(again)
        self.assertEqual(again, gltf)
        self.assertFalse(report["moved_to_first"])
        self.assertEqual(report["roots_fixed"], [])

    def test_file_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "clip.gltf")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(make_gltf(), fh)
            clipfix.fix_gltf_file(path)
            with open(path, encoding="utf-8") as fh:
                saved = json.load(fh)
            self.assertEqual(saved["animations"][0]["name"], "BodyAction")

    def test_refuses_glb(self):
        with self.assertRaises(clipfix.ClipError):
            clipfix.fix_gltf_file("clip.glb")


if __name__ == "__main__":
    unittest.main()
