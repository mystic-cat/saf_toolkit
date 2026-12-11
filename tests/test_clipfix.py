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


class FixTests(unittest.TestCase):
    def test_strips_root_rotation_and_moves_body_first(self):
        gltf = make_gltf()
        report = clipfix.fix_gltf_data(gltf)
        self.assertNotIn("rotation", gltf["nodes"][0])
        self.assertEqual(gltf["animations"][0]["name"], "BodyAction")
        self.assertEqual(report["roots_fixed"], ["Root"])
        self.assertTrue(report["moved_to_first"])
        self.assertEqual(report["other_animations"], ["PropAction"])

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
