"""2.5.82: fixes from the pre-publication review, the parts that need no Blender."""
import importlib
import json
import os
import sys
import tempfile
import types
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if "sf_review_pkg" not in sys.modules:
    pkg = types.ModuleType("sf_review_pkg")
    pkg.__path__ = [REPO]
    sys.modules["sf_review_pkg"] = pkg
packbrowse = importlib.import_module("sf_review_pkg.packbrowse")
poselib = importlib.import_module("sf_review_pkg.poselib")
starter = importlib.import_module("sf_review_pkg.starter")


class ReviewFixes(unittest.TestCase):
    def test_plain_names_keep_their_file_names(self):
        self.assertEqual(poselib.slug("Kiss 1"), "kiss_1")
        self.assertEqual(poselib.slug(""), "pose")

    def test_names_outside_a_to_z_get_their_own_file(self):
        a, b = poselib.slug("キス"), poselib.slug("抱く")
        self.assertNotEqual(a, b)
        self.assertTrue(a.startswith("pose_") and b.startswith("pose_"))
        self.assertEqual(a, poselib.slug("キス"))
        self.assertNotEqual(poselib.slug("café 1"), poselib.slug("cafe 1"))

    def test_zip_pack_leaves_the_authors_notes_out(self):
        self.assertTrue(starter.leave_out("mypack.sceneforge.json"))
        self.assertTrue(starter.leave_out("a_1_loop_f.gltf.ssf_prev"))
        self.assertFalse(starter.leave_out("mypack.osf.json"))
        self.assertFalse(starter.leave_out("mypack.morphfollow.json"))
        self.assertFalse(starter.leave_out("a_1_loop_f.gltf"))

    def test_one_odd_scene_does_not_stop_the_pack(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "odd.osf.json")
            good = {"id": "p.good", "roles": [{"name": "a"}], "stages": [{"clips": ["x.glb"]}]}
            odd = {"id": "p.odd", "roles": 7, "stages": "no", "parts": 3}
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({"schema": 1, "pack": "p", "scenes": [odd, good]}, fh)
            pack = packbrowse.PackFile(path, tmp)
            self.assertEqual(pack.problem, "")
            self.assertIn("p.good", [s.id for s in pack.scenes])
            self.assertEqual(len(pack.scenes) + len(pack.odd), 2)


if __name__ == "__main__":
    unittest.main()
