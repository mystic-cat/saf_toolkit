"""Tests for folders.py (remembered folders). Pure Python, no Blender.

  python -m unittest tests.test_folders        (from the repo folder)
"""
import importlib
import json
import os
import shutil
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import folders  # noqa: E402


class FolderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ssf_folders_")
        self.store = os.path.join(self.tmp, "cfg", "folders.json")
        self.old_env = os.environ.get("SSF_FOLDERS_FILE")
        os.environ["SSF_FOLDERS_FILE"] = self.store
        self.old_ffa = folders.FFA
        # a stand-in for this machine's FFA pack folder and PoseCapture folder
        folders.FFA = os.path.join(self.tmp, "FFA")
        os.makedirs(os.path.join(folders.FFA, "clips"))
        self.home = os.path.join(self.tmp, "home")
        os.makedirs(os.path.join(self.home, "Documents", "My Games", "Starfield", "PoseCapture"))
        self.old_home = os.environ.get("USERPROFILE")
        os.environ["USERPROFILE"] = self.home

    def tearDown(self):
        folders.FFA = self.old_ffa
        for key, old in (("SSF_FOLDERS_FILE", self.old_env), ("USERPROFILE", self.old_home)):
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_first_run_folders_when_they_exist(self):
        got = folders.first_run()
        self.assertEqual(got["pack"], folders.FFA)
        self.assertEqual(got["clips"], os.path.join(folders.FFA, "clips"))
        self.assertTrue(got["poses"].endswith(os.path.join("My Games", "Starfield", "PoseCapture")))
        self.assertNotIn("blend", got)
        self.assertEqual(folders.folder_for("poses"), os.path.normpath(got["poses"]))

    def test_first_run_skips_missing_folders(self):
        shutil.rmtree(os.path.join(folders.FFA, "clips"))
        os.environ["USERPROFILE"] = os.path.join(self.tmp, "nobody")
        got = folders.first_run()
        self.assertEqual(set(got), {"pack"})
        self.assertEqual(folders.folder_for("clips"), "")
        self.assertEqual(folders.start_path("clips"), "")

    def test_remember_a_file_keeps_its_folder(self):
        elsewhere = os.path.join(self.tmp, "takes")
        os.makedirs(elsewhere)
        take = os.path.join(elsewhere, "idle.json")
        open(take, "w").close()
        self.assertEqual(folders.remember("poses", take), os.path.normpath(elsewhere))
        self.assertEqual(folders.folder_for("poses"), os.path.normpath(elsewhere))
        self.assertEqual(folders.start_path("poses"), os.path.normpath(elsewhere) + os.sep)
        self.assertEqual(folders.start_path("poses", "x.json"), os.path.join(os.path.normpath(elsewhere), "x.json"))

    def test_survives_a_restart(self):
        elsewhere = os.path.join(self.tmp, "packs")
        os.makedirs(elsewhere)
        folders.remember("pack", elsewhere)
        with open(self.store, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["pack"], os.path.normpath(elsewhere))
        ffa = folders.FFA
        importlib.reload(folders)          # a new Blender session reads the file again
        folders.FFA = ffa
        self.assertEqual(folders.folder_for("pack"), os.path.normpath(elsewhere))

    def test_remembered_folder_gone_falls_back(self):
        gone = os.path.join(self.tmp, "gone")
        os.makedirs(gone)
        folders.remember("clips", gone)
        os.rmdir(gone)
        self.assertEqual(folders.folder_for("clips"), os.path.normpath(os.path.join(folders.FFA, "clips")))

    def test_nonexistent_path_not_remembered(self):
        self.assertEqual(folders.remember("poses", os.path.join(self.tmp, "no", "such.json")), "")
        self.assertEqual(folders.remember("poses", ""), "")
        self.assertFalse(os.path.exists(self.store))

    def test_kinds_kept_apart(self):
        a, b = os.path.join(self.tmp, "a"), os.path.join(self.tmp, "b")
        os.makedirs(a)
        os.makedirs(b)
        folders.remember("pack", a)
        folders.remember("blend", b)
        self.assertEqual(folders.folder_for("pack"), os.path.normpath(a))
        self.assertEqual(folders.folder_for("blend"), os.path.normpath(b))

    def test_edited_in_prefs_mirrors_and_blank_forgets(self):
        a = os.path.join(self.tmp, "a")
        os.makedirs(a)
        folders.edited_in_prefs("poses", a)
        self.assertEqual(folders.load_saved()["poses"], os.path.normpath(a))
        folders.edited_in_prefs("poses", "")
        self.assertNotIn("poses", folders.load_saved())

    def test_fill_prefs_fills_only_blanks(self):
        class Prefs:
            pack_folder = "kept"
            clips_folder = ""
            poses_folder = ""
            blend_folder = ""
        p = Prefs()
        folders.fill_prefs(p)
        self.assertEqual(p.pack_folder, "kept")
        self.assertEqual(p.clips_folder, os.path.join(folders.FFA, "clips"))
        self.assertTrue(p.poses_folder.endswith("PoseCapture"))
        self.assertEqual(p.blend_folder, "")

    def test_broken_store_file_ignored(self):
        os.makedirs(os.path.dirname(self.store))
        with open(self.store, "w") as f:
            f.write("{not json")
        self.assertEqual(folders.load_saved(), {})
        self.assertEqual(folders.folder_for("pack"), os.path.normpath(folders.FFA))


if __name__ == "__main__":
    unittest.main()
