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


class WriteTests(unittest.TestCase):
    """Round trips on a copy of ffa.osf.json."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.pack = os.path.join(self.dir, "OSF", "FFA", "ffa.osf.json")
        os.makedirs(os.path.dirname(self.pack))
        shutil.copyfile(PACK, self.pack)
        with open(PACK, "rb") as fh:
            self.before = fh.read()
        self.now = datetime.datetime(2026, 12, 14, 15, 30, 0)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def read(self):
        with open(self.pack, "rb") as fh:
            return fh.read()

    def mate(self):
        _t, data = sp.load_pack(self.pack)
        return json.loads(json.dumps(sp.get_scene(data, MATE)))

    def spans_bytes(self, raw):
        text = raw.decode("utf-8")
        spans, _ = sp.scene_spans(text)
        data = json.loads(text)
        return {s["id"]: text[a:b] for (a, b), s in zip(spans, data["scenes"])}, text

    def test_unchanged_writes_nothing(self):
        report = sp.write_scene(self.pack, self.mate(), now=self.now)
        self.assertEqual(report["action"], "unchanged")
        self.assertEqual(self.read(), self.before)
        self.assertEqual(os.listdir(os.path.dirname(self.pack)), ["ffa.osf.json"])

    def test_cue_change_touches_only_that_scene(self):
        mate = self.mate()
        mate["stages"][0]["cue"] = [{"at": 0.25, "id": "sif.seed"}, {"at": 0.75, "id": "sif.seed"}]
        report = sp.write_scene(self.pack, mate, now=self.now)
        self.assertEqual(report["action"], "replaced")
        after = self.read()
        old, old_text = self.spans_bytes(self.before)
        new, new_text = self.spans_bytes(after)
        for sid in old:
            if sid != MATE:
                self.assertEqual(new[sid], old[sid], sid)
        self.assertIn('"cue": [ { "at": 0.25, "id": "sif.seed" }, { "at": 0.75, "id": "sif.seed" } ]', new[MATE])
        # Everything outside the mate scene's text is the same bytes.
        a = old_text.index(old[MATE])
        b = new_text.index(new[MATE])
        self.assertEqual(new_text[:b], old_text[:a])
        self.assertEqual(new_text[b + len(new[MATE]):], old_text[a + len(old[MATE]):])
        self.assertEqual(after.count(b"\r\n"), after.count(b"\n"))      # still CRLF only
        # Backup beside it, the old bytes, never loaded by OSF (name does not end in .osf.json).
        self.assertEqual(report["backup"], self.pack + ".bak-20261214-153000")
        with open(report["backup"], "rb") as fh:
            self.assertEqual(fh.read(), self.before)
        self.assertFalse(report["backup"].lower().endswith(".osf.json"))
        # Writing the original back gives the original file.
        _t, data = sp.load_pack(PACK)
        sp.write_scene(self.pack, sp.get_scene(data, MATE), now=self.now + datetime.timedelta(seconds=1))
        self.assertEqual(self.read(), self.before)

    def test_offset_and_hand_keys_kept(self):
        mate = self.mate()
        mate["roles"][1]["offset"] = {"x": -0.1058, "y": 0.0796, "z": 1.3184, "heading": 0.0}
        sp.write_scene(self.pack, mate, now=self.now)
        new, _ = self.spans_bytes(self.read())
        self.assertIn('{ "name": "xeno", "filters": { "race": "Starfield.esm|0x0029A905" }, '
                      '"offset": { "x": -0.1058, "y": 0.0796, "z": 1.3184, "heading": 0.0 } }', new[MATE])
        _t, data = sp.load_pack(self.pack)
        self.assertEqual(data["schema"], 1)
        self.assertTrue(data["stripActors"])

    def test_new_scene_added_at_the_end(self):
        scene = {"id": "ffa.test.01", "name": "Test", "tags": ["ff"],
                 "roles": [{"name": "human", "filters": {"race": "Starfield.esm|0x0000347D"}}],
                 "stages": [{"clips": ["OSF/FFA/clips/t.gltf"], "cue": [{"at": 0.5, "id": "sif.seed"}]}]}
        report = sp.write_scene(self.pack, scene, now=self.now)
        self.assertEqual(report["action"], "added")
        after = self.read().decode("utf-8")
        before = self.before.decode("utf-8")
        _t, data = sp.load_pack(self.pack)
        self.assertEqual(sp.scene_ids(data)[-1], "ffa.test.01")
        cut = before.rindex("    }") + len("    }")
        self.assertTrue(after.startswith(before[:cut] + ",\r\n    {\r\n      \"id\": \"ffa.test.01\""))
        self.assertTrue(after.endswith(before[cut:]))

    def test_refusals_write_nothing(self):
        bad = self.mate()
        bad["stages"][0]["clips"].pop()
        with self.assertRaises(sp.PackError):
            sp.write_scene(self.pack, bad, now=self.now)
        with open(self.pack, "wb") as fh:
            fh.write(self.before.replace(b'"schema": 1,', b'"schema": 1,,'))
        broken = self.read()
        with self.assertRaises(sp.PackError) as err:
            sp.write_scene(self.pack, sp.get_scene(json.loads(self.before), MATE), now=self.now)
        self.assertIn("does not parse", str(err.exception))
        self.assertEqual(self.read(), broken)
        self.assertEqual(os.listdir(os.path.dirname(self.pack)), ["ffa.osf.json"])

    def test_game_folder_refused(self):
        game = os.path.join(self.dir, "Data")
        os.makedirs(os.path.join(game, "OSF", "FFA"))
        target = os.path.join(game, "OSF", "FFA", "ffa.osf.json")
        shutil.copyfile(PACK, target)
        mate = self.mate()
        mate["name"] = "changed"
        with self.assertRaises(sp.PackError) as err:
            sp.write_scene(target, mate, game_data=game, now=self.now)
        self.assertIn("game or mod manager folder", str(err.exception))
        self.assertTrue(sp.is_game_folder(r"C:\Program Files (x86)\Steam\steamapps\common\Starfield\Data\OSF\x.osf.json"))
        self.assertFalse(sp.is_game_folder(PACK))

    def test_length_warning(self):
        stages = [["a.gltf", "b.gltf"], ["c.gltf", "d.gltf"]]
        lengths = {"a.gltf": 16.25, "b.gltf": 16.25, "c.gltf": 10.0, "d.gltf": 12.5}
        warnings = sp.length_warnings(stages, lengths)
        self.assertEqual(len(warnings), 1)
        self.assertIn("stage 2: d.gltf is 12.500 s but the first role's clip is 10.000 s", warnings[0])
        self.assertIn("could not read", sp.length_warnings([["x.gltf"]], {"x.gltf": None})[0])

class TimingTests(unittest.TestCase):
    """Stage timing as OSF 1.4.0 reads it (SceneRegistry.cpp ParseOsfStageList, DesugarLinear)."""

    def test_round_trip_every_form(self):
        for st in ({"clips": ["a"]}, {"loops": 3, "clips": ["a"]}, {"loops": 0, "clips": ["a"]},
                   {"timer": 6.0, "clips": ["a"]}, {"loops": 2, "timer": 4.5, "clips": ["a"]},
                   {"loops": 0, "timer": 3.0, "clips": ["a"]}):
            again = sp.build_stage(st, ["a"], None, sp.timing_of(st))
            self.assertEqual(again, st)

    def test_modes_write_their_keys(self):
        self.assertEqual(sp.build_stage({}, ["a"], None, ("ONCE", 5, 9.0)), {"clips": ["a"]})
        self.assertEqual(sp.build_stage({}, ["a"], None, ("COUNT", 3, 0.0)), {"loops": 3, "clips": ["a"]})
        self.assertEqual(sp.build_stage({}, ["a"], None, ("HOLD", 3, 0.0)), {"loops": 0, "clips": ["a"]})
        self.assertEqual(sp.build_stage({}, ["a"], None, ("TIMER", 1, 8.0)), {"timer": 8.0, "clips": ["a"]})
        self.assertEqual(sp.build_stage({"loops": 0, "clips": ["a"]}, ["a"], None, ("ONCE", 1, 0.0)), {"clips": ["a"]})
        with self.assertRaises(sp.PackError):
            sp.apply_timing({}, "SOMETIMES")

    def test_repeat_written_only_for_loop(self):
        st = sp.build_stage({}, ["a"], [{"at": 0.2, "id": "sif.suckle", "repeat": "loop"},
                                        {"at": 0.5, "id": "sif.seed=1", "repeat": "none"}], ("HOLD", 1, 0.0))
        self.assertEqual(st["cue"], [{"at": 0.2, "id": "sif.suckle", "repeat": "loop"}, {"at": 0.5, "id": "sif.seed=1"}])

    def test_problems_match_osf_load_errors(self):
        base = {"id": "a", "roles": [{"name": "h"}], "stages": [{"clips": ["c.gltf"]}]}

        def probs(**stage):
            sc = json.loads(json.dumps(base))
            sc["stages"][0].update(stage)
            return " | ".join(sp.check_scene(sc))
        self.assertEqual(probs(loops=0, timer=2.5), "")
        self.assertIn("whole number", probs(loops=1.5))
        self.assertIn("0 or more", probs(loops=-1))
        self.assertIn("seconds", probs(timer=-2))
        self.assertIn('"none" or "loop"', probs(cue=[{"at": 0.1, "id": "x", "repeat": "always"}]))
        self.assertIn("needs a number", probs(cue=[{"at": "enter", "id": "x", "repeat": "loop"}]))

    def test_warnings(self):
        sc = {"id": "a", "stages": [
            {"loops": 0, "clips": ["c"], "cue": [{"at": 0.2, "id": "sif.suckle"}]},
            {"clips": ["c"], "cue": [{"at": 0.2, "id": "sif.seed=1", "repeat": "loop"}]},
            {"loops": 3, "clips": ["c"], "cue": [{"at": 0.2, "id": "sif.suckle", "repeat": "loop"}]},
        ]}
        w = " | ".join(sp.timing_warnings(sc))
        self.assertIn("stage 1: cue sif.suckle fires on the first pass only", w)
        self.assertIn("stage 1 holds", w)
        self.assertIn("SIF.Step cannot move a stage list", w)
        self.assertIn("stage 2: cue sif.seed=1 is set to every loop but this part plays once", w)
        self.assertIn("stage 3: cue sif.suckle has no value and repeats", w)
        self.assertEqual(sp.timing_warnings({"id": "a", "stages": [{"clips": ["c"], "cue": [{"at": 0.5, "id": "sif.seed"}]}]}), [])

    def test_existing_pack_scenes_unchanged_by_timing(self):
        _t, data = sp.load_pack(PACK)
        for sc in data["scenes"]:
            for st in sc["stages"]:
                if isinstance(st, dict):
                    self.assertEqual(sp.build_stage(st, st["clips"], st.get("cue"), sp.timing_of(st)), st)


def read_text(path):
    with open(path, "rb") as fh:
        return fh.read().decode("utf-8")


HUMAN = "Starfield.esm|0x0000347D"
DRAIN_ROLES = [{"name": "human", "filters": {"race": HUMAN}}]


def drain_scene(**kw):
    parts = kw.pop("parts", [
        (None, ["OSF/FFA/clips/drain_in_f_1.gltf"], []),
        (None, ["OSF/FFA/clips/drain_loop_f_1.gltf"], [{"at": 0.5, "id": "sif.seed_gut=0.1", "repeat": "loop"}]),
        (None, ["OSF/FFA/clips/drain_out_f_1.gltf"], []),
    ])
    return sp.build_three_part(kw.pop("raw", None), "ffa.human.seeddrain.01", "Seed drain",
                               ["ff", "sif.word.seed_drain"], DRAIN_ROLES, parts)


class ThreePartTests(unittest.TestCase):
    """In, loop, out in OSF 1.4.0's graph form (SceneRegistry.cpp ParseOsfNode, ParseEdge, ValidateGraph)."""

    def test_written_form(self):
        sc = drain_scene()
        self.assertEqual(list(sc.keys()), ["id", "name", "tags", "roles", "entry", "nodes"])
        self.assertEqual(sc["entry"], "in")
        n_in, n_loop, n_out = sc["nodes"]
        self.assertEqual(n_in, {"id": "in", "stages": [{"clips": ["OSF/FFA/clips/drain_in_f_1.gltf"]}],
                                "edges": [{"to": "loop", "when": "end"}]})
        self.assertEqual(n_loop, {"id": "loop", "stages": [{"clips": ["OSF/FFA/clips/drain_loop_f_1.gltf"]}], "loops": 0,
                                  "cue": [{"at": 0.5, "id": "sif.seed_gut=0.1", "repeat": "loop"}],
                                  "edges": [{"id": "out", "label": "Out", "to": "out", "when": "advance", "default": True}]})
        self.assertEqual(n_out["edges"], [{"to": "$end", "when": "end"}])
        self.assertNotIn("loops", n_out)
        self.assertEqual(sp.check_scene(sc), [])
        self.assertEqual(sp.graph_warnings(sc), [])

    def test_recognised_and_round_trips(self):
        sc = drain_scene()
        parts = sp.three_part_nodes(sc)
        self.assertEqual([n["id"] for n in parts], ["in", "loop", "out"])
        again = sp.build_three_part(sc, sc["id"], sc["name"], sc["tags"], sc["roles"],
                                    [(n, sp.part_clips(n), n.get("cue")) for n in parts])
        self.assertEqual(again, sc)
        # Keys the panel does not show stay: a sound lane and a clip object's offset.
        loop = dict(parts[1])
        loop["sound"] = [{"at": "enter", "spec": "event:Breath"}]
        loop["stages"] = [{"clips": [{"path": "OSF/FFA/clips/drain_loop_f_1.gltf", "offset": {"y": 0.1}}]}]
        node = sp.build_part(loop, "loop", loop["stages"][0]["clips"], loop["cue"])
        self.assertEqual(node["sound"], loop["sound"])
        self.assertEqual(node["stages"][0]["clips"][0]["offset"], {"y": 0.1})
        # Not ours: other graphs are not taken as three-part scenes.
        for change in (lambda g: g.update(entry="loop"),
                       lambda g: g["nodes"][1].update(loops=2),
                       lambda g: g["nodes"][1]["edges"][0].update(id="exit"),
                       lambda g: g["nodes"].append({"id": "extra", "stages": [["x"]]}),
                       lambda g: g["nodes"][0].pop("stages") and g["nodes"][0].update(use="other.scene")):
            g = json.loads(json.dumps(sc))
            change(g)
            self.assertIsNone(sp.three_part_nodes(g))

    def test_stage_list_and_parts_never_both(self):
        sc = drain_scene()
        sc["stages"] = [{"clips": ["x"]}]
        self.assertIn("both parts (nodes) and stages", " | ".join(sp.check_scene(sc)))
        mate_like = {"id": "a", "stages": [{"clips": ["x"]}], "entry": "in", "nodes": [1]}
        flat = sp.build_scene(mate_like, "a", "", [], [], [{"clips": ["x"]}])
        self.assertNotIn("nodes", flat)
        self.assertNotIn("entry", flat)
        three = drain_scene(raw={"id": "a", "stages": [{"clips": ["x"]}], "priority": 5})
        self.assertNotIn("stages", three)
        self.assertEqual(three["priority"], 5)

    def test_osf_load_rules(self):
        def probs(change):
            sc = json.loads(json.dumps(drain_scene()))
            change(sc)
            return " | ".join(sp.check_scene(sc))
        n = lambda sc, i: sc["nodes"][i]  # noqa: E731
        cases = [
            (lambda sc: sc.pop("entry"), "needs 'entry'"),
            (lambda sc: sc.update(entry="start"), "entry 'start' is not a part"),
            (lambda sc: sc.update(id="a#b"), "scene id may not contain '#'"),
            (lambda sc: n(sc, 0).update(id="in#1"), "may not contain '#'"),
            (lambda sc: n(sc, 2).update(id="in"), "two parts share an id"),
            (lambda sc: n(sc, 0).update(use="x.y"), "both 'use' and 'stages'"),
            (lambda sc: n(sc, 0).pop("stages"), "needs 'stages'"),
            (lambda sc: n(sc, 1)["stages"][0].update(cue=[{"at": 0.1, "id": "x"}]), "go on the part"),
            (lambda sc: n(sc, 1)["stages"][0]["clips"].append("b.gltf"), "2 clip(s) but the scene has 1 role(s)"),
            (lambda sc: n(sc, 1)["stages"][0].update(clips=[""]), "empty clip"),
            (lambda sc: n(sc, 1)["edges"][0].pop("label"), "needs an id and a label"),
            (lambda sc: n(sc, 1)["edges"].append({"to": "out", "when": "end"}), "can never fire"),
            (lambda sc: n(sc, 0)["edges"].append({"to": "out", "when": "loops"}), "needs a counted loop"),
            (lambda sc: n(sc, 0)["edges"].append({"to": "out", "when": "timer"}), "timer above 0"),
            (lambda sc: n(sc, 0)["edges"].append({"to": "out", "when": "trigger:sif.x"}), "not on this part"),
            (lambda sc: n(sc, 0)["edges"].append({"to": "out", "when": "sometime"}), "unknown edge 'when'"),
            (lambda sc: n(sc, 1)["edges"].append({"id": "OUT", "label": "b", "to": "in", "when": "advance"}), "share the id"),
            (lambda sc: n(sc, 1)["edges"].append({"id": "b", "label": "b", "to": "in", "default": True}), "more than one default"),
            (lambda sc: n(sc, 0)["edges"][0].update(to="middle"), "goes to 'middle'"),
            (lambda sc: n(sc, 0)["edges"][0].pop("to"), "missing 'to'"),
            (lambda sc: n(sc, 1).update(loops=-1), "0 or more"),
            (lambda sc: n(sc, 1).update(loops=0.5), "whole number"),
            (lambda sc: n(sc, 1)["cue"][0].update(at=1.0), "outside [0, 1)"),
            (lambda sc: sc["roles"].append({"name": "human"}), "share a name"),
        ]
        for change, words in cases:
            self.assertIn(words, probs(change), words)

    def test_warnings(self):
        sc = drain_scene(parts=[(None, ["a"], [{"at": 0.2, "id": "sif.contact"}]),
                                (None, ["b"], [{"at": 0.5, "id": "sif.suckle"}]),
                                (None, ["c"], [{"at": 0.2, "id": "sif.born=1", "repeat": "loop"}])])
        sc["roles"] = []
        w = " | ".join(sp.graph_warnings(sc))
        self.assertIn("no roles", w)
        self.assertIn("part 'loop': cue sif.suckle fires on the first pass only", w)
        self.assertIn("part 'in': cue sif.contact has no value", w)
        self.assertIn("part 'out': cue sif.born=1 is set to every loop but this part plays once", w)

    def test_written_into_a_pack_copy(self):
        d = tempfile.mkdtemp()
        try:
            pack = os.path.join(d, "OSF", "FFA", "ffa.osf.json")
            os.makedirs(os.path.dirname(pack))
            shutil.copyfile(PACK, pack)
            before = read_text(pack)
            sc = drain_scene()
            rep = sp.write_scene(pack, sc, now=datetime.datetime(2026, 12, 14, 16, 0, 0))
            self.assertEqual(rep["action"], "added")
            text = read_text(pack)
            self.assertTrue(text.startswith(before[:before.rindex("}", 0, before.rindex("]"))]))
            _t, data = sp.load_pack(pack)
            self.assertEqual(sp.get_scene(data, sc["id"]), sc)
            self.assertIn('\n        { "id": "loop", ', text.replace("\r\n", "\n"))
            self.assertEqual(sp.write_scene(pack, sc)["action"], "unchanged")
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
