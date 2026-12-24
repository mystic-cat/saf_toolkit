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


class Places(unittest.TestCase):
    places = importlib.import_module("sf_review_pkg.places")

    def test_steam_library_file_is_read(self):
        text = '"libraryfolders"\n{\n\t"0"\n\t{\n\t\t"path"\t\t"C:\\\\Program Files (x86)\\\\Steam"\n\t}\n\t"1"\n\t{\n\t\t"path"\t\t"E:\\\\Games\\\\SteamLibrary"\n\t}\n}\n'
        self.assertEqual(self.places.library_paths(text), ["C:\\Program Files (x86)\\Steam", "E:\\Games\\SteamLibrary"])

    def test_a_library_on_another_drive_is_found(self):
        with tempfile.TemporaryDirectory() as tmp:
            steam, lib = os.path.join(tmp, "Steam"), os.path.join(tmp, "Other Drive", "SteamLibrary")
            os.makedirs(os.path.join(steam, "steamapps"))
            os.makedirs(os.path.join(lib, "steamapps", "common", "Starfield", "Data"))
            with open(os.path.join(steam, "steamapps", "libraryfolders.vdf"), "w", encoding="utf-8") as fh:
                fh.write('"libraryfolders"\n{\n\t"1"\n\t{\n\t\t"path"\t\t"%s"\n\t}\n}\n' % lib.replace("\\", "\\\\"))
            libs = self.places.steam_libraries([steam])
            self.assertIn(os.path.normpath(lib), libs)

    def test_the_old_fixed_places_stay_first(self):
        got = self.places.game_data_folders(("X:\\first", "Y:\\second"))
        self.assertEqual(got[:2], ["X:\\first", "Y:\\second"])

    def test_documents_follows_a_faked_home(self):
        old = os.environ.get("USERPROFILE")
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["USERPROFILE"] = tmp
            try:
                self.assertEqual(self.places.documents(), os.path.join(tmp, "Documents"))
            finally:
                os.environ["USERPROFILE"] = old

    def test_a_pack_is_not_written_into_a_mod_manager_folder(self):
        sp = importlib.import_module("sf_review_pkg.scenepack")
        self.assertTrue(sp.is_manager_folder(r"C:\Users\x\AppData\Roaming\Vortex\starfield\mods\Mine\OSF\mine.osf.json"))
        self.assertFalse(sp.is_manager_folder(r"D:\work\Mine\OSF\mine.osf.json"))

    def test_a_set_name_holding_a_rule_word_is_refused(self):
        cs = importlib.import_module("sf_review_pkg.clipsets")
        self.assertEqual(cs.rule_words("week_end"), [("end", "a part")])
        self.assertEqual(cs.rule_words("x_ray"), [("x", "an actor")])
        self.assertEqual(cs.rule_words("hug 2"), [("2", "the set's number")])
        self.assertEqual(cs.rule_words("seed_drain"), [])
        self.assertEqual(cs.rule_words("heatleech_carry_newborn"), [])      # a size set's stage word is fine
        self.assertIn("'end' as a part", cs.name_problem("week_end"))
        self.assertEqual(cs.name_problem("weekend"), "")
        # what went wrong before: the name read back as another set
        self.assertNotEqual(cs.parse(cs.compose("week_end", 1, "loop", "f")).set, "week_end")

    def test_an_unreadable_notes_file_is_kept_as_bad(self):
        cs = importlib.import_module("sf_review_pkg.clipsets")
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "mine.sceneforge.json")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write('{"sources": {"a.gltf": "C:/work/a.blend"')      # cut short
            self.assertTrue(cs.unreadable(path))
            cs.save_json(path, {"sources": {}})
            self.assertTrue(os.path.isfile(path + ".bad"))
            self.assertIn("C:/work/a.blend", open(path + ".bad", encoding="utf-8").read())
            self.assertEqual(cs.load_json(path), {"sources": {}})
            cs.save_json(path, {"sources": {"b": "c"}})                    # a good file is just replaced
            self.assertFalse(cs.unreadable(path))
            self.assertIn("C:/work/a.blend", open(path + ".bad", encoding="utf-8").read())

    def test_a_cache_file_is_written_whole(self):
        ba2 = importlib.import_module("sf_review_pkg.ba2")
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "x.nif")
            ba2.write_whole(path, b"abc")
            self.assertEqual(open(path, "rb").read(), b"abc")
            self.assertEqual(os.listdir(tmp), ["x.nif"])

    def test_a_clip_object_is_read_by_file_or_path(self):
        sp = importlib.import_module("sf_review_pkg.scenepack")
        self.assertEqual(sp.clip_path({"file": "a.glb", "offset": {"y": 1}}), "a.glb")
        self.assertEqual(sp.clip_path({"path": "b.glb"}), "b.glb")
        self.assertEqual(sp.clip_path("c.glb"), "c.glb")
