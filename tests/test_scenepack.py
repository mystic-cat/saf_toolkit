"""Tests for scenepack.py (one scene in an OSF pack file). Pure Python, no Blender.

  python -m unittest tests.test_scenepack        (from the repo folder)

Uses a copy of his ffa.osf.json kept in tests/data (copied 2026-12-14 from
fertility-framework-animations b755b4c), so the tests never touch the real pack.
"""
import datetime
import json
import os
import shutil
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import scenepack as sp  # noqa: E402

PACK = os.path.join(REPO, "tests", "data", "ffa.osf.json")
MATE = "ffa.xenogrub.mate.01"


class ReadTests(unittest.TestCase):
    def setUp(self):
        self.text, self.data = sp.load_pack(PACK)

    def test_scenes(self):
        ids = sp.scene_ids(self.data)
        self.assertEqual(len(ids), 9)
        self.assertIn(MATE, ids)
        mate = sp.get_scene(self.data, MATE)
        self.assertEqual(mate["stages"][0]["cue"], [{"at": 0.5, "id": "sif.seed=0.5"}, {"at": 0.9, "id": "sif.seed=0.5"}])

    def test_spans_cover_each_scene(self):
        spans, (a, b) = sp.scene_spans(self.text)
        self.assertEqual(len(spans), 9)
        for (s, e), scene in zip(spans, self.data["scenes"]):
            self.assertEqual(json.loads(self.text[s:e]), scene)
        self.assertEqual(self.text[a], "[")
        self.assertEqual(self.text[b - 1], "]")

    def test_render_is_his_layout(self):
        spans, _ = sp.scene_spans(self.text)
        for (s, e), scene in zip(spans, self.data["scenes"]):
            self.assertEqual(sp.render_scene(scene, nl="\r\n").lstrip(" "), self.text[s:e], scene["id"])

    def test_refuses_bad_files(self):
        with self.assertRaises(sp.PackError):
            sp.parse('{"scenes": [ {"id": "a"}, ]}')
        with self.assertRaises(sp.PackError):
            sp.parse('{"name": "x"}')
        with self.assertRaises(sp.PackError):
            sp.parse('{"scenes": [ {"name": "no id"} ]}')

    def test_spans_survive_tricky_strings(self):
        text = '{ "note": "a ] } [ \\" {", "scenes": [ { "id": "a", "name": "x]}" }, {"id":"b"} ] }'
        spans, _ = sp.scene_spans(text)
        self.assertEqual([json.loads(text[s:e])["id"] for s, e in spans], ["a", "b"])


class BuildTests(unittest.TestCase):
    def test_role_keeps_unknown_keys(self):
        raw = {"name": "human", "gender": "female", "filters": {"race": "Starfield.esm|0x0000347D", "keyword": "K|0x1"}}
        role = sp.build_role(raw, "human", "Starfield.esm|0x0000347D", {"x": 0.1, "y": 0, "z": 1, "heading": 0})
        self.assertEqual(role["gender"], "female")
        self.assertEqual(role["filters"]["keyword"], "K|0x1")
        self.assertEqual(role["offset"]["x"], 0.1)
        self.assertEqual(list(role.keys()), ["name", "gender", "filters", "offset"])

    def test_new_role_order_and_race_list(self):
        role = sp.build_role({}, "xeno", "A.esm|0x1, B.esm|0x2", None)
        self.assertEqual(role, {"name": "xeno", "filters": {"race": ["A.esm|0x1", "B.esm|0x2"]}})
        self.assertEqual(sp.race_text(role["filters"]["race"]), "A.esm|0x1, B.esm|0x2")

    def test_stage_and_scene(self):
        st = sp.build_stage({"clips": ["a"], "timer": 5}, ["x", "y"], [{"at": 0.5, "id": "sif.seed", "frame": 9}])
        self.assertEqual(st, {"clips": ["x", "y"], "timer": 5, "cue": [{"at": 0.5, "id": "sif.seed"}]})
        self.assertNotIn("cue", sp.build_stage({"clips": [], "cue": [1]}, ["x"], []))
        sc = sp.build_scene({}, "a.b", "", ["ff"], [], [st])
        self.assertEqual(list(sc.keys()), ["id", "name", "tags", "roles", "stages"])
        self.assertEqual(sc["name"], "a.b")

    def test_unchanged_mate_builds_equal(self):
        _t, data = sp.load_pack(PACK)
        mate = sp.get_scene(data, MATE)
        roles = [sp.build_role(r, r["name"], sp.race_text(r["filters"]["race"]), r.get("offset")) for r in mate["roles"]]
        stages = [sp.build_stage(s, s["clips"], s.get("cue")) for s in mate["stages"]]
        self.assertEqual(sp.build_scene(mate, mate["id"], mate["name"], mate["tags"], roles, stages), mate)

    def test_checks(self):
        good = {"id": "a", "roles": [{"name": "h", "filters": {"race": "Starfield.esm|0x0000347D"}}],
                "stages": [{"clips": ["c.gltf"], "cue": [{"at": 0.5, "id": "sif.seed"}]}]}
        self.assertEqual(sp.check_scene(good), [])
        bad = json.loads(json.dumps(good))
        bad["roles"].append({"name": "h", "filters": {"race": "Starfield|ZZ"}})
        bad["stages"][0]["cue"][0]["at"] = 1.0
        problems = " | ".join(sp.check_scene(bad))
        for words in ("share a name", "not a plugin", "1 clip(s) but the scene has 2", "outside [0, 1)"):
            self.assertIn(words, problems)

    def test_clip_paths(self):
        pack = os.path.join("D:" + os.sep, "Dev", "anims", "OSF", "FFA", "ffa.osf.json")
        self.assertEqual(sp.clip_ref(pack, os.path.join("D:" + os.sep, "Dev", "anims", "OSF", "FFA", "clips", "x.gltf")),
                         "OSF/FFA/clips/x.gltf")
        self.assertIsNone(sp.clip_ref(pack, os.path.join("C:" + os.sep, "temp", "x.gltf")))
        self.assertTrue(sp.clip_file(pack, "OSF/FFA/clips/x.gltf").replace("\\", "/").endswith("anims/OSF/FFA/clips/x.gltf"))


if __name__ == "__main__":
    unittest.main()
