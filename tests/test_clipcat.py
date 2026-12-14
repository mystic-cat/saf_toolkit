"""Tests for clipcat.py (the Scene panel's clip pickers) and the new known tags. Pure Python.

  python -m unittest tests.test_clipcat        (from the repo folder)
"""
import base64
import json
import os
import shutil
import struct
import sys
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import clipcat  # noqa: E402
import scenepack  # noqa: E402

TEMPLATES = os.path.join(REPO, "templates")
FFA_PACK = r"D:\Dev\Starfield\mods\fertility-framework-animations\OSF\FFA\ffa.osf.json"


def template_nodes(*parts):
    with open(os.path.join(TEMPLATES, *parts), encoding="utf-8") as f:
        return [n["name"] for n in json.load(f)["nodes"] if n.get("name")]


def write_clip(path, node_names, seconds):
    """A minimal glTF clip: the nodes, and one animation whose last key is at `seconds`."""
    times = struct.pack("<2f", 0.0, seconds)
    values = struct.pack("<6f", 0, 0, 0, 0, 0, 1)
    buf = times + values
    gltf = {
        "asset": {"version": "2.0"},
        "nodes": [{"name": n} for n in node_names],
        "buffers": [{"byteLength": len(buf),
                     "uri": "data:application/octet-stream;base64," + base64.b64encode(buf).decode()}],
        "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 8},
                        {"buffer": 0, "byteOffset": 8, "byteLength": 24}],
        "accessors": [{"bufferView": 0, "componentType": 5126, "count": 2, "type": "SCALAR"},
                      {"bufferView": 1, "componentType": 5126, "count": 2, "type": "VEC3"}],
        "animations": [{"samplers": [{"input": 0, "output": 1}],
                        "channels": [{"sampler": 0, "target": {"node": 0, "path": "translation"}}]}],
    }
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(gltf, f)


class ClipCatalogTests(unittest.TestCase):
    def setUp(self):
        clipcat._cache.clear()
        self.tmp = tempfile.mkdtemp(prefix="ssf_clipcat_")
        self.pack = os.path.join(self.tmp, "mod", "OSF", "TST", "tst.osf.json")
        self.clips = os.path.join(self.tmp, "mod", "OSF", "TST", "clips")
        self.human = template_nodes("Human", "Female", "SFF Body.gltf")
        self.grub = template_nodes("LarvaA", "Grub.gltf")
        # named so the file name alone says nothing about the race
        write_clip(os.path.join(self.clips, "drain_a.gltf"), self.human, 12.5)
        write_clip(os.path.join(self.clips, "drain_b.gltf"), self.grub, 12.5)
        # named, but its data matches no template
        write_clip(os.path.join(self.clips, "xenogrub_pump_x_1.gltf"), ["Foo", "Bar"], 4.0)
        # a clip an existing scene lists from another folder
        write_clip(os.path.join(self.tmp, "mod", "OSF", "Shared", "anims", "pump_f.gltf"), self.human, 3.0)
        self.data = {"scenes": [{"id": "tst.one", "stages": [{"clips": ["OSF/Shared/anims/pump_f.gltf"]}]}]}
        with open(self.pack, "w", encoding="utf-8") as f:
            json.dump(self.data, f)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def listed(self):
        return {c.ref: c for c in clipcat.list_clips(self.pack, self.data, TEMPLATES)}

    def test_race_from_clip_data(self):
        got = self.listed()
        self.assertEqual(got["OSF/TST/clips/drain_a.gltf"].race, "Human")
        self.assertEqual(got["OSF/TST/clips/drain_b.gltf"].race, "Xenogrub")
        self.assertEqual(got["OSF/TST/clips/drain_b.gltf"].how, "data")

    def test_race_from_file_name_when_data_does_not_tell(self):
        c = self.listed()["OSF/TST/clips/xenogrub_pump_x_1.gltf"]
        self.assertEqual((c.race, c.how), ("Xenogrub", "name"))
        self.assertEqual(clipcat.race_from_name("heatleech_birth_f_1.gltf"), "Human")
        self.assertEqual(clipcat.race_from_name("xenogrub_birth_f_1_vco.gltf"), "Human")
        self.assertEqual(clipcat.race_from_name("heatleech_sleep_x_1.gltf"), "Heatleech")
        self.assertEqual(clipcat.race_from_name("mystery.gltf"), "")

    def test_length_read_from_clip(self):
        got = self.listed()
        self.assertAlmostEqual(got["OSF/TST/clips/drain_a.gltf"].seconds, 12.5, places=4)
        self.assertAlmostEqual(got["OSF/TST/clips/xenogrub_pump_x_1.gltf"].seconds, 4.0, places=4)

    def test_lists_clips_folder_and_folders_scenes_use(self):
        self.assertEqual(sorted(self.listed()), [
            "OSF/Shared/anims/pump_f.gltf",
            "OSF/TST/clips/drain_a.gltf", "OSF/TST/clips/drain_b.gltf", "OSF/TST/clips/xenogrub_pump_x_1.gltf"])

    def test_refs_are_stored_the_way_the_pack_lists_them(self):
        for ref in self.listed():
            self.assertTrue(ref.startswith("OSF/"))
            self.assertNotIn("\\", ref)
            self.assertTrue(os.path.isfile(scenepack.clip_file(self.pack, ref)))

    def test_role_race_first(self):
        mine, rest = clipcat.for_role(list(self.listed().values()), "Xenogrub")
        self.assertEqual(sorted(c.name for c in mine), ["drain_b.gltf", "xenogrub_pump_x_1.gltf"])
        self.assertEqual(len(rest), 2)
        mine, rest = clipcat.for_role(list(self.listed().values()), "")
        self.assertEqual((len(mine), len(rest)), (0, 4))

    def test_cached_until_the_file_changes(self):
        self.listed()
        ref = "OSF/TST/clips/drain_a.gltf"
        self.assertAlmostEqual(clipcat.cached_seconds(self.pack, ref), 12.5, places=4)
        path = scenepack.clip_file(self.pack, ref)
        write_clip(path, self.human, 20.0)
        os.utime(path, (time.time() + 5, time.time() + 5))
        self.assertAlmostEqual(self.listed()[ref].seconds, 20.0, places=4)
        self.assertIsNone(clipcat.cached_info(self.pack, "OSF/TST/clips/none.gltf"))

    def test_label_says_race_and_length(self):
        c = self.listed()["OSF/TST/clips/drain_b.gltf"]
        self.assertEqual(clipcat.label(c), "drain_b.gltf  (Xenogrub, 12.50 s)")

    @unittest.skipUnless(os.path.isfile(FFA_PACK), "FFA pack not on this machine")
    def test_real_ffa_clips_race_from_data_agrees_with_names(self):
        _t, data = scenepack.load_pack(FFA_PACK)
        clips = clipcat.list_clips(FFA_PACK, data, TEMPLATES)
        self.assertGreaterEqual(len(clips), 16)
        for c in clips:
            self.assertEqual(c.how, "data", c.ref)
            self.assertEqual(c.race, clipcat.race_from_name(c.file), c.ref)
            self.assertIsNotNone(c.seconds, c.ref)


class KnownTagTests(unittest.TestCase):
    def test_drain_and_pump_tags_known(self):
        for t in ("drain", "pump", "sif.word.drain", "sif.word.pump"):
            self.assertIn(t, scenepack.KNOWN_TAGS)
        order = list(scenepack.KNOWN_TAGS)
        self.assertEqual(order[order.index("tame") + 1:order.index("tame") + 3], ["drain", "pump"])

    @unittest.skipUnless(os.path.isfile(FFA_PACK), "FFA pack not on this machine")
    def test_checklist_covers_every_tag_in_the_ffa_pack(self):
        _t, data = scenepack.load_pack(FFA_PACK)
        used = {t for s in data["scenes"] for t in s.get("tags", [])}
        self.assertEqual(used - set(scenepack.KNOWN_TAGS), set())


if __name__ == "__main__":
    unittest.main()
