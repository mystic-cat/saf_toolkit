import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import poselib  # noqa: E402

EYE = [[1.0, 0, 0, 0], [0, 1.0, 0, 0], [0, 0, 1.0, 0], [0, 0, 0, 1.0]]


class LabelTest(unittest.TestCase):
    def test_vco_version_dropped(self):
        self.assertEqual(poselib.rig_label("HumanRace", "VCO Female 1.3.2"), "VCO Female")
        self.assertEqual(poselib.rig_label("HumanRace", "VCO Male (erect) v2"), "VCO Male (erect)")

    def test_race(self):
        self.assertEqual(poselib.rig_label("LarvaARace", ""), "LarvaA")
        self.assertEqual(poselib.rig_label("", ""), "Rig")

    def test_signature_order_free(self):
        self.assertEqual(poselib.signature(["a", "b"]), poselib.signature(["b", "a"]))
        self.assertNotEqual(poselib.signature(["a", "b"]), poselib.signature(["a", "c"]))

    def test_kind_and_file(self):
        k = poselib.kind_id("VCO Female", "abcd1234")
        self.assertEqual(k, "vco_female-abcd1234")
        self.assertEqual(poselib.file_name(k, "Deep squat!"), "vco_female-abcd1234__deep_squat.sfpose.json")


class SaveListTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def test_round_trip_and_kind_filter(self):
        p = poselib.save(self.dir, "vco_female-1", "VCO Female", "Squat", {"COM": EYE})
        poselib.save(self.dir, "larvaa-2", "LarvaA", "Curl", {"Root": EYE})
        self.assertEqual(poselib.load(p)["bones"]["COM"], EYE)
        mine = poselib.list_poses(self.dir, "vco_female-1")
        self.assertEqual([h["name"] for _p, h in mine], ["Squat"])
        self.assertEqual(len(poselib.list_poses(self.dir)), 2)
        self.assertEqual(poselib.kinds_in(self.dir)["larvaa-2"], ("LarvaA", 1))

    def test_no_overwrite_unless_asked(self):
        poselib.save(self.dir, "k", "K", "A", {"b": EYE})
        with self.assertRaises(poselib.PoseError):
            poselib.save(self.dir, "k", "K", "a", {"b": EYE})
        poselib.save(self.dir, "k", "K", "a", {"b": EYE}, overwrite=True)

    def test_refuses_blank_and_bad(self):
        with self.assertRaises(poselib.PoseError):
            poselib.save(self.dir, "k", "K", "  ", {"b": EYE})
        bad = os.path.join(self.dir, "x" + poselib.SUFFIX)
        with open(bad, "w") as fh:
            fh.write("{}")
        with self.assertRaises(poselib.PoseError):
            poselib.load(bad)
        self.assertEqual(poselib.list_poses(self.dir), [])


if __name__ == "__main__":
    unittest.main()
