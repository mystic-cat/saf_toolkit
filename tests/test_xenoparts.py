"""Tests for xenoparts.py (the xeno parts library list and saved placements). Pure Python, no Blender.

  python -m unittest tests.test_xenoparts        (from the repo folder)
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import xenoparts as xp  # noqa: E402

ONE = xp.IDENTITY


class XenoPartsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ssf_xeno_")
        self.path = os.path.join(self.tmp, "cfg", "xeno_placements.json")
        self.none = os.path.join(self.tmp, "no_shipped.json")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def rec(self, species, cover, part, x=0.0):
        pair = list(ONE)
        pair[3] = x
        return xp.record(species, cover, part, "C_hips", pair, ONE, ONE)

    def test_library_in_the_addon(self):
        lib = xp.load_library()
        self.assertEqual([p["key"] for p in xp.pieces(lib, "cover")], ["B1", "B1p", "B2", "B4", "B5"])
        self.assertEqual([p["key"] for p in xp.pieces(lib, "part")], ["P1", "P2a", "P2b", "P3", "P4", "P5"])
        self.assertEqual(list(lib["tints"]), ["default", "rose", "blue", "green", "orange", "light_brown"])
        for p in lib["pieces"]:
            self.assertTrue(os.path.isfile(xp.piece_file(p)), p["file"])
            self.assertTrue(p["source"].startswith("library/"))
        self.assertTrue(all(p["rim_points"] > 0 for p in xp.pieces(lib, "cover")))

    def test_no_library_is_an_empty_list(self):
        lib = xp.load_library(self.tmp)
        self.assertEqual(lib["pieces"], [])

    def test_tint_values(self):
        lib = xp.load_library()
        self.assertEqual(xp.tint_values(lib, "default"), (0.5, 1.0, 1.0))
        hue, sat, val = xp.tint_values(lib, "blue")
        self.assertAlmostEqual(hue, (0.5 + (257 - 19) / 360.0) % 1.0)
        self.assertEqual((sat, val), (1.0, 1.0))
        self.assertEqual(xp.tint_values(lib, "nothing"), (0.5, 1.0, 1.0))

    def test_save_keeps_the_others_and_reads_back(self):
        xp.save_placement(self.rec("Sirens", "B1", "P1", 0.1), self.path)
        xp.save_placement(self.rec("Exorunner", "B2", "P3", 0.2), self.path)
        xp.save_placement(self.rec("Sirens", "B1", "P1", 0.3), self.path)
        got = xp.load_placements(self.path, self.none)
        self.assertEqual(sorted(got), ["Exorunner|B2|P3", "Sirens|B1|P1"])
        self.assertEqual(got["Sirens|B1|P1"]["pair"][3], 0.3)
        self.assertFalse(os.path.exists(self.path + ".tmp"))

    def test_find_keeps_sheaths_and_mounds_apart(self):
        lib = xp.load_library()
        self.assertEqual([xp.family_of(lib, k) for k in ("B1", "B1p", "B2", "B4", "B5", xp.NONE)],
                         ["sheath", "sheath", "mound", "mound", "mound", ""])
        got = {}
        start = self.rec("Sirens", xp.NONE, xp.NONE, 0.9)
        start["proposed"] = True
        for r in (self.rec("Sirens", "B1", "P1", 0.1), self.rec("Exorunner", "B2", "P4", 0.3), start):
            got[xp.key_of(r["species"], r["cover"], r["part"])] = r
        self.assertEqual(xp.find(got, "Sirens", "B1", "P1", lib)[1], "exact")
        r, how = xp.find(got, "Sirens", "B1", "P3", lib)
        self.assertEqual((how, r["pair"][3]), ("cover", 0.1))
        r, how = xp.find(got, "Sirens", "B1p", "P3", lib)          # the other sheath: the sheath's place
        self.assertEqual((how, r["pair"][3]), ("kind", 0.1))
        r, how = xp.find(got, "Sirens", "B5", "P1", lib)           # a mound never takes the sheath's place
        self.assertEqual((how, r["pair"][3]), ("species", 0.9))
        got["Sirens|B4|P2a"] = self.rec("Sirens", "B4", "P2a", 0.2)
        r, how = xp.find(got, "Sirens", "B5", "P1", lib)           # once a mound is saved, mounds share it
        self.assertEqual((how, r["pair"][3]), ("kind", 0.2))
        r, how = xp.find(got, "Sirens", "B1p", "P1", lib)
        self.assertEqual((how, r["pair"][3]), ("kind", 0.1))
        del got["Sirens|NONE|NONE"], got["Sirens|B4|P2a"]
        r, how = xp.find(got, "Sirens", "B5", "P1", lib)           # nothing better: a start only, and said so
        self.assertEqual((how, r["pair"][3]), ("other", 0.1))
        self.assertEqual(xp.find(got, "Horned Lizard", "B2", "P4", lib), (None, ""))

    def test_his_own_placement_beats_the_starting_set(self):
        shipped = os.path.join(self.tmp, "shipped.json")
        with open(shipped, "w", encoding="utf-8") as fh:
            json.dump({"schema": 1, "placements": {"Sirens|B1|P1": self.rec("Sirens", "B1", "P1", 0.5),
                                                   "Sirens|NONE|NONE": self.rec("Sirens", xp.NONE, xp.NONE, 0.6)}}, fh)
        self.assertEqual(xp.load_placements(self.path, shipped)["Sirens|B1|P1"]["pair"][3], 0.5)
        xp.save_placement(self.rec("Sirens", "B1", "P1", 0.9), self.path)
        got = xp.load_placements(self.path, shipped)
        self.assertEqual(got["Sirens|B1|P1"]["pair"][3], 0.9)
        self.assertIn("Sirens|NONE|NONE", got)

    def test_a_broken_file_is_named_and_not_overwritten(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "w", encoding="utf-8") as fh:
            fh.write("{ not json")
        with self.assertRaises(xp.XenoError):
            xp.load_placements(self.path, self.none)
        with self.assertRaises(xp.XenoError):
            xp.save_placement(self.rec("Sirens", "B1", "P1"), self.path)
        self.assertEqual(open(self.path, encoding="utf-8").read(), "{ not json")

    def test_record_wants_sixteen_numbers(self):
        with self.assertRaises(xp.XenoError):
            xp.record("Sirens", "B1", "P1", "C_hips", [1.0] * 12, ONE, ONE)

    def test_the_addon_starting_set_has_the_siren(self):
        got = xp.load_placements(self.path)
        self.assertIn("Sirens|NONE|NONE", got)
        self.assertEqual(got["Sirens|NONE|NONE"]["bone"], "C_hips")

    def test_fit_file_is_beside_the_placements(self):
        out = xp.save_fit("Horned Lizard", "B1", {"XP1_Cover": [[0.0, 0.0, 0.0]]}, self.path)
        self.assertEqual(os.path.basename(out), "Horned_Lizard__B1.json")
        self.assertEqual(os.path.dirname(os.path.dirname(out)), os.path.dirname(self.path))


if __name__ == "__main__":
    unittest.main()
