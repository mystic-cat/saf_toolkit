"""Tests for starter.py (New Pack, Zip Pack, the game checks) and the role sex in scenepack.py."""
import importlib
import json
import os
import sys
import tempfile
import types
import unittest
import zipfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if "sf_browse_pkg" not in sys.modules:
    pkg = types.ModuleType("sf_browse_pkg")
    pkg.__path__ = [REPO]
    sys.modules["sf_browse_pkg"] = pkg
st = importlib.import_module("sf_browse_pkg.starter")
sp = importlib.import_module("sf_browse_pkg.scenepack")
clipfix = importlib.import_module("sf_browse_pkg.clipfix")


def read(path):
    with open(path, "rb") as fh:
        return fh.read()


def scene(clips, sid="hugpack.hug"):
    return sp.build_scene(None, sid, "Hug", ["sif.word.hug"],
                          [sp.build_role(None, "her", "Starfield.esm|0x0000347D", None, "FEMALE"),
                           sp.build_role(None, "him", "Starfield.esm|0x0000347D", None, "MALE")],
                          [{"clips": clips, "loops": 4}])


class NewPack(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = self.tmp.name
        self.addCleanup(self.tmp.cleanup)

    def test_makes_folders_and_a_file_that_reads(self):
        path, clips = st.new_pack(self.home, "  Hug  Pack ")
        self.assertEqual(os.path.relpath(path, self.home).replace("\\", "/"), "HugPack/OSF/HugPack/hugpack.osf.json")
        self.assertTrue(os.path.isdir(clips))
        self.assertEqual(sp.load_pack(path)[1],
                         {"schema": 1, "name": "Hug Pack", "pack": "HugPack", "stripActors": False, "scenes": []})
        self.assertEqual(sp.clip_ref(path, os.path.join(clips, "a.gltf")), "OSF/HugPack/clips/a.gltf")

    def test_never_over_another_pack(self):
        path, _ = st.new_pack(self.home, "Hug Pack", True)
        before = read(path)
        with self.assertRaises(st.StartError):
            st.new_pack(self.home, "hug pack")
        self.assertEqual(read(path), before)

    def test_refuses(self):
        game = os.path.join(self.home, "Data")
        os.makedirs(game)
        for parent, name in ((self.home, " ?! "), (os.path.join(self.home, "nope"), "A"), ("", "A")):
            with self.assertRaises(st.StartError):
                st.new_pack(parent, name)
        with self.assertRaises(st.StartError):
            st.new_pack(game, "A", game_data=game)
        self.assertEqual(os.listdir(game), [])


class ZipPack(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path, self.clips = st.new_pack(self.tmp.name, "Hug Pack")
        self.root = sp.data_root(self.path)
        self.check, st.clipfix.check_file = st.clipfix.check_file, lambda p: (self.bad.get(os.path.basename(p), []), [])
        self.addCleanup(setattr, st.clipfix, "check_file", self.check)
        self.bad = {}

    def clip(self, name):
        with open(os.path.join(self.clips, name), "w", encoding="utf-8") as fh:
            fh.write("{}")
        return "OSF/HugPack/clips/" + name

    def refused(self, text):
        with self.assertRaises(st.StartError) as cm:
            st.zip_pack(self.path)
        self.assertIn(text, str(cm.exception))
        self.assertFalse([n for n in os.listdir(self.root) if ".zip" in n])

    def test_zip_holds_what_the_game_needs_only(self):
        sp.write_scene(self.path, scene([self.clip("a_f.gltf"), self.clip("a_m.gltf")]))
        sp.write_scene(self.path, scene([self.clip("a_f.gltf"), self.clip("a_m.gltf")], "hugpack.two"))
        self.clip("old.gltf")
        for name in ("work.blend", "work.blend1"):
            open(os.path.join(self.clips, name), "w").close()
        self.assertTrue([n for n in os.listdir(os.path.dirname(self.path)) if ".bak-" in n])
        r = st.zip_pack(self.path)
        with zipfile.ZipFile(r["zip"]) as zf:
            self.assertEqual(sorted(zf.namelist()), ["OSF/HugPack/clips/a_f.gltf", "OSF/HugPack/clips/a_m.gltf",
                                                     "OSF/HugPack/clips/old.gltf", "OSF/HugPack/hugpack.osf.json",
                                                     "SFSE/Hug Pack.txt"])
            self.assertEqual(zf.read("OSF/HugPack/hugpack.osf.json"), read(self.path))
        self.assertEqual((r["scenes"], r["clips"], r["unused"], r["beside"]), (2, 2, ["old.gltf"], []))
        os.makedirs(os.path.join(self.root, "Scripts"))
        self.assertEqual(st.zip_pack(self.path)["beside"], ["Scripts"])    # again, over its own zip

    def test_refuses_and_writes_nothing(self):
        self.refused("no scenes yet")
        sp.write_scene(self.path, scene([self.clip("a_f.gltf"), "OSF/HugPack/clips/gone.gltf"]))
        self.refused("gone.gltf")
        self.clip("gone.gltf")
        self.bad = {"gone.gltf": ["rotation on the root"]}
        self.refused("rotation on the root")
        with open(os.path.join(os.path.dirname(self.path), "other.osf.json"), "w") as fh:
            fh.write("{,")
        self.refused("other.osf.json")

    def test_not_the_installed_pack(self):
        with self.assertRaises(st.StartError):
            st.zip_pack(self.path, game_data=self.root)
        with self.assertRaises(st.StartError):
            st.zip_pack("")


class GameChecks(unittest.TestCase):
    def test_found_and_not(self):
        with tempfile.TemporaryDirectory() as game:
            data = os.path.join(game, "Data")
            os.makedirs(os.path.join(data, "SFSE", "Plugins"))
            self.assertEqual([r[0] for r in st.game_checks(data)], [False] * 3)
            for p in (os.path.join(game, "sfse_loader.exe"), os.path.join(data, "SFSE", "Plugins", "OSF Animation.dll")):
                open(p, "w").close()
            self.assertEqual([r[0] for r in st.game_checks(data)], [True, True, False])


class RoleSex(unittest.TestCase):
    def test_reads_every_form(self):
        for role, want in (({}, "ANY"), ({"gender": "f"}, "FEMALE"), ({"gender": "Male"}, "MALE"),
                           ({"filters": {"gender": "female"}}, "FEMALE"), ({"gender": "any"}, "ANY")):
            self.assertEqual(sp.role_sex(role), want)

    def test_writes_only_a_change(self):
        for raw in ({"name": "a", "gender": "f"}, {"name": "a", "filters": {"gender": "m", "keyword": "K|0x1"}},
                    {"name": "a", "gender": "any"}):
            self.assertEqual(sp.build_role(raw, "a", "", None, sp.role_sex(raw)), raw)
            self.assertEqual(sp.build_role(raw, "a", "", None), raw)
        raw = {"name": "a", "filters": {"gender": "m", "keyword": "K|0x1"}}
        self.assertEqual(sp.build_role(raw, "a", "", None, "FEMALE"),
                         {"name": "a", "filters": {"keyword": "K|0x1"}, "gender": "female"})
        self.assertEqual(sp.build_role(raw, "a", "", None, "ANY"), {"name": "a", "filters": {"keyword": "K|0x1"}})
        self.assertEqual(raw["filters"]["gender"], "m")
        self.assertEqual(list(sp.build_role(None, "a", "A.esm|0x1", None, "MALE")), ["name", "gender", "filters"])

    def test_every_race_is_a_model_folder(self):
        names = [n for n, _ in sp.KNOWN_RACES]
        self.assertEqual(names[:3], ["Human", "Xenogrub", "Heatleech"])      # .blend files keep the place
        folders = {d for d in os.listdir(os.path.join(REPO, "templates")) if os.path.isdir(os.path.join(REPO, "templates", d))}
        self.assertLessEqual(set(names[3:]), folders)
        self.assertFalse([r for _, r in sp.KNOWN_RACES if sp.check_race_ref(r)])
        self.assertEqual(len({r for _, r in sp.KNOWN_RACES}), len(names))


if __name__ == "__main__":
    unittest.main()
