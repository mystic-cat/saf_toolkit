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

    def test_last_used_is_never_the_first_run_folder(self):
        # 2.5.57: a blank Export Path takes only a folder he used, not this machine's FFA default
        self.assertEqual(folders.last_used("clips"), "")
        clips = os.path.join(folders.FFA, "clips")
        folders.remember("clips", clips)
        self.assertEqual(folders.last_used("clips"), os.path.normpath(clips))

    def test_last_pack_is_the_most_recent(self):
        self.assertEqual(folders.last_pack(), "")
        a, b = os.path.join(self.tmp, "a.osf.json"), os.path.join(self.tmp, "b.osf.json")
        for p in (a, b):
            open(p, "w").close()
        folders.add_recent_pack(a)
        folders.add_recent_pack(b)
        self.assertEqual(os.path.normcase(folders.last_pack()), os.path.normcase(b))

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
        self.addCleanup(setattr, folders, "GAME_OSF", folders.GAME_OSF)
        folders.GAME_OSF = os.path.join(self.tmp, "no game")
        self.addCleanup(setattr, folders, "game_osf", folders.game_osf)
        folders.game_osf = lambda: ""
        self.addCleanup(setattr, folders, "SOURCES", folders.SOURCES)
        folders.SOURCES = os.path.join(self.tmp, "no sources")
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

    def make_pack(self, name):
        path = os.path.join(self.tmp, "packs", name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write("{}")
        return path

    def test_recent_packs_most_recent_first(self):
        a, b = self.make_pack("a.osf.json"), self.make_pack("b.osf.json")
        folders.add_recent_pack(a)
        folders.add_recent_pack(b)
        folders.add_recent_pack(a)
        self.assertEqual(folders.recent_packs(), [os.path.normpath(a), os.path.normpath(b)])
        os.remove(b)
        self.assertEqual(folders.recent_packs(extra=[a]), [os.path.normpath(a)])
        self.assertFalse(folders.add_recent_pack(os.path.join(self.tmp, "missing.osf.json")))

    def test_recent_packs_kept_with_remembered_folders(self):
        a = self.make_pack("a.osf.json")
        folders.add_recent_pack(a)
        folders.remember("clips", os.path.join(folders.FFA, "clips"))
        folders.edited_in_prefs("pack", "")
        self.assertEqual(folders.recent_packs(), [os.path.normpath(a)])
        for n in range(12):
            folders.add_recent_pack(self.make_pack(f"p{n}.osf.json"))
        self.assertEqual(len(folders.recent_packs()), folders.RECENT_MAX)

    def test_captures_newest_first_takes_and_poses_told_apart(self):
        folder = os.path.join(self.home, "Documents", "My Games", "Starfield", "PoseCapture")
        heads = {"old_pose.json": '{"format":"PoseCapture","formatVersion":2,"name":"old_pose","kind":"pose"}',
                 "new_take.json": '{"format":"PoseCapture","formatVersion":2,"name":"new_take","kind":"take","frames":[]}',
                 "v1.json": '{"format":"PoseCapture","formatVersion":1,"name":"v1"}'}
        for n, (fn, text) in enumerate(heads.items()):
            path = os.path.join(folder, fn)
            with open(path, "w") as f:
                f.write(text)
            os.utime(path, (1000 + n, 1000 + n))
        with open(os.path.join(folder, "notes.txt"), "w") as f:
            f.write("x")
        got = [(os.path.basename(p), k) for p, k, _m in folders.list_captures(folder)]
        self.assertEqual(got, [("v1.json", ""), ("new_take.json", "take"), ("old_pose.json", "pose")])
        self.assertEqual(folders.list_captures(os.path.join(self.tmp, "nowhere")), [])


if __name__ == "__main__":
    unittest.main()
