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

    def test_groups(self):
        lib = xp.load_library()
        self.assertEqual([xp.group_of(lib, k) for k in ("B1", "B1p", "B2", "B4", "B5", xp.NONE)],
                         ["housing", "housing", "housing", "housing", "opening", "housing"])
        self.assertEqual([bool(xp.piece(lib, k).get("part_stowed")) for k in ("B1", "B1p", "B2", "B4", "B5")], [False, True, False, False, False])
        self.assertEqual([bool(xp.piece(lib, k).get("part_out")) for k in ("B1", "B1p", "B2", "B4", "B5")],
                         [False, False, True, True, False])

    def test_a_species_keeps_two_placements(self):
        lib = xp.load_library()
        xp.save_placement(self.rec("Sirens", "B1", "P1", 0.1), self.path)
        xp.save_placement(self.rec("Exorunner", "B2", "P3", 0.2), self.path)
        y = self.rec("Sirens", "B5", xp.NONE, 0.5)
        y["group"] = "opening"
        xp.save_placement(y, self.path)
        xp.save_placement(self.rec("Sirens", "B4", "P2a", 0.3), self.path)      # a new choice replaces the species' cover and part
        got = xp.load_placements(self.path, self.none, lib)
        self.assertEqual(sorted(got), ["Exorunner|housing", "Sirens|housing", "Sirens|opening"])
        r, how = xp.find(got, "Sirens", "housing")
        self.assertEqual((how, r["cover"], r["part"], r["pair"][3]), ("saved", "B4", "P2a", 0.3))
        r, how = xp.find(got, "Sirens", "opening")
        self.assertEqual((how, r["cover"], r["pair"][3]), ("saved", "B5", 0.5))
        self.assertEqual(xp.find(got, "Exorunner", "opening"), (None, ""))
        self.assertFalse(os.path.exists(self.path + ".tmp"))

    def test_an_older_file_is_read_into_the_two_groups(self):
        old = {"Sirens|B1|P1": self.rec("Sirens", "B1", "P1", 0.1), "Sirens|B5|P2a": self.rec("Sirens", "B5", "P2a", 0.2),
               "Sirens|B2|P3": self.rec("Sirens", "B2", "P3", 0.3)}
        for r in old.values():
            del r["group"]
        old["Sirens|B1|P1"]["saved"] = "2026-12-28 10:00:00"
        old["Sirens|B2|P3"]["saved"] = "2026-12-28 09:00:00"
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "w", encoding="utf-8") as fh:
            json.dump({"schema": 1, "placements": old}, fh)
        got = xp.load_placements(self.path, self.none)
        self.assertEqual(sorted(got), ["Sirens|housing", "Sirens|opening"])
        self.assertEqual((got["Sirens|housing"]["cover"], got["Sirens|opening"]["cover"]), ("B1", "B5"))     # his newest housing save wins

    def test_his_own_placement_beats_the_starting_set(self):
        shipped = os.path.join(self.tmp, "shipped.json")
        start = self.rec("Sirens", xp.NONE, xp.NONE, 0.6)
        start["proposed"] = True
        with open(shipped, "w", encoding="utf-8") as fh:
            json.dump({"schema": 2, "placements": {"Sirens|housing": start}}, fh)
        got = xp.load_placements(self.path, shipped)
        self.assertEqual(xp.find(got, "Sirens", "housing")[1], "proposed")
        xp.save_placement(self.rec("Sirens", "B1", "P1", 0.9), self.path)
        r, how = xp.find(xp.load_placements(self.path, shipped), "Sirens", "housing")
        self.assertEqual((how, r["pair"][3]), ("saved", 0.9))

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

    def test_the_addon_starting_set_has_two_for_every_species(self):
        got = xp.load_placements(self.path)
        self.assertEqual(got["Sirens|housing"]["bone"], "C_hips")
        self.assertFalse(got["Sirens|housing"].get("proposed"))
        species = {r["species"] for r in got.values()}
        self.assertGreater(len(species), 180)
        self.assertTrue(all(s_ + "|housing" in got and s_ + "|opening" in got for s_ in species))
        self.assertTrue(all(r["cover"] == "B5" and r.get("proposed") for k, r in got.items() if k.endswith("|opening")))

    def test_fit_file_is_beside_the_placements(self):
        out = xp.save_fit("Horned Lizard", "B1", {"XP1_Cover": [[0.0, 0.0, 0.0]]}, self.path)
        self.assertEqual(os.path.basename(out), "Horned_Lizard__B1.json")
        self.assertEqual(os.path.dirname(os.path.dirname(out)), os.path.dirname(self.path))


class SkinTests(unittest.TestCase):
    def test_skin_picture_is_found_by_the_name_blender_gives_the_material(self):
        folder = tempfile.mkdtemp(prefix="ssf_skins_")
        try:
            long = "Materials/Actors/Octopedea/Octopedea_Octohorse/Octopedea_Octohorse"
            with open(os.path.join(folder, "skins.json"), "w", encoding="utf-8") as fh:
                json.dump({"schema": 1, "skins": {long: "octo.png", "Materials/Actors/Bipeda/Bipeda_Dodo/Bipeda_Dodo_01": "dodo.png"}}, fh)
            table = xp.skin_table(folder)
            self.assertTrue(xp.skin_for(long[:63], table).endswith("octo.png"))          # Blender cuts names at 63 letters
            self.assertTrue(xp.skin_for("Materials/Actors/Bipeda/Bipeda_Dodo/Bipeda_Dodo_01.001", table).endswith("dodo.png"))
            self.assertEqual(xp.skin_for("Materials/Actors/Bipeda/Bipeda_Dodo/Bipeda_Dodo", table), "")   # a shorter name is another material
            self.assertEqual(xp.skin_for("Default", table), "")
            self.assertEqual(xp.skin_table(os.path.join(folder, "none")), {})           # no folder: nothing to show, no error
        finally:
            shutil.rmtree(folder, ignore_errors=True)


class CutNameTests(unittest.TestCase):
    def test_a_model_file_gives_each_mesh_its_materials_full_names(self):
        folder = tempfile.mkdtemp(prefix="ssf_gltf_")
        try:
            path = os.path.join(folder, "m.gltf")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({"materials": [{"name": "Default"}, {"name": "A/Long_01"}, {"name": "A/Long_02"}],
                           "meshes": [{"name": "Body:0", "primitives": [{"material": 1}]},
                                      {"name": "Body:1", "primitives": [{"material": 2}, {"material": 2}, {"material": 1}]},
                                      {"name": "Bare", "primitives": [{}]}]}, fh)
            got = xp.gltf_mesh_materials(path)
            self.assertEqual(got, {"Body:0": ["A/Long_01"], "Body:1": ["A/Long_02", "A/Long_01"], "Bare": [""]})
            self.assertEqual(xp.gltf_mesh_materials(os.path.join(folder, "none.gltf")), {})
        finally:
            shutil.rmtree(folder, ignore_errors=True)


class CoverMapTests(unittest.TestCase):
    def test_a_skin_shine_picture_sits_beside_its_colour_picture(self):
        folder = tempfile.mkdtemp(prefix="ssf_shine_")
        try:
            colour = os.path.join(folder, "octo_color.png")
            open(colour, "wb").close()
            self.assertEqual(xp.skin_rough(colour), "")
            open(os.path.join(folder, "octo_rough.png"), "wb").close()
            self.assertEqual(xp.skin_rough(colour), os.path.join(folder, "octo_rough.png"))
            self.assertEqual(xp.skin_rough(os.path.join(folder, "other.png")), "")
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def test_a_species_cover_maps_are_found_by_species_and_cover(self):
        folder = tempfile.mkdtemp(prefix="ssf_covers_")
        try:
            where = os.path.join(folder, "Glider_(HexapodA)", "B5")
            os.makedirs(where)
            for name in ("bake_color.png", "bake_rough.png"):
                open(os.path.join(where, name), "wb").close()
            maps = xp.cover_maps("Glider (HexapodA)", "B5", folder)
            self.assertEqual(sorted(maps), ["colour", "rough"])          # no relief map there: the library's own stays
            self.assertEqual(xp.cover_maps("Glider (HexapodA)", "B4", folder), {})
            self.assertEqual(xp.cover_maps("Dodo", "B5", folder), {})
        finally:
            shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
