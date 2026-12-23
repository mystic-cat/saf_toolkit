"""Tests for packbrowse.py: reading other authors' packs and making a patch beside them.

The installed example pack (Nexus 17739) is read when it is on this machine (never copied into the
repo); SSF_EXAMPLE_PACK points somewhere else. The small packs below cover every form without it."""
import copy
import gzip
import glob
import importlib
import json
import os
import struct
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
pb = importlib.import_module("sf_browse_pkg.packbrowse")
vocab = importlib.import_module("sf_browse_pkg.vocab")

HUMAN = "Starfield.esm|0x0000347D"
EXAMPLE = os.environ.get("SSF_EXAMPLE_PACK") or next(iter(sorted(glob.glob(
    os.path.expanduser(r"~\AppData\Roaming\Vortex\starfield\mods\Gergel Ebanex OSF Scene Pack*")))), "")

ENVELOPE = {
    "schema": 1, "name": "Demo - Floor", "pack": "Demo", "stripActors": True, "future": {"a": [1, 2.50]},
    "roles": {"m": {"equip": {"male": ["A.esm|0x1", "B.esm|0x2"]}, "preserveBones": ["L_X"]},
              "f": {"filters": {"keyword": "K.esm|0x3"}}, "x": {"preserveBones": []}},
    "scenes": [
        {"id": "demo.pair", "name": "Pair", "tags": ["demo", "mf"], "roles": ["m", "f"], "odd": None,
         "stages": [{"loops": 0, "name": "A", "tags": ["mf"], "clips": ["D/a1.glb", "D/a2.glb"]},
                    {"loops": 0, "name": "B", "tags": ["mf"], "clips": ["D/b1.glb", {"file": "D/b2.glb", "preserveBones": ["Q"]}],
                     "cue": [{"at": 0.5, "id": "other.mod", "role": "m", "delivery": "native"}]}]},
        {"id": "demo.either", "tags": ["demo", "mf", "mm"], "roles": ["m", "x"],
         "stages": [{"tags": ["mf"], "clips": ["D/c1.glb", "D/c2.glb"]}, {"tags": ["mm"], "clips": ["D/d1.glb", "D/d2.glb"]}]},
        {"id": "demo.three", "tags": ["mmf"], "roles": ["m", "f", "m"], "stages": [["D/e1.glb", "D/e2.glb", "D/e3.glb"]]},
        {"id": "demo.plain", "tags": [], "stages": [["D/a1.glb", "D/a2.glb"], ["D/b1.glb", "D/b2.glb"]]},
    ]}
NODES = {
    "schema": 2, "pack": "Demo Two", "clipRoot": "D", "tags": ["demo2"], "camera": "none",
    "sceneControls": {"disable": ["speed"]},
    "roles": {"speaker": {"mask": "upperBody"}},
    "nodes": [{"id": "two/a", "tags": ["go"], "roles": ["speaker", {"id": "speaker", "mask": None}],
               "sceneControls": {"disable": ["align"], "locked": True},
               "stages": [["a1.glb", "a2.glb"], {"loops": 2, "clips": ["b1.glb", "b2.glb"]}],
               "cue": [{"stage": 0, "atFrame": 3, "id": "x.y"}],
               "edges": [{"when": "end", "to": "two/b"}, {"when": "loops", "to": "two/A"}]},
              {"id": "two/b", "clip": "a1.glb"}]}


def write(folder, rel, data, before=""):
    path = os.path.join(folder, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(before + (data if isinstance(data, str) else json.dumps(data)))
    return path


def slurp(path):
    with open(path, "rb") as fh:
        return fh.read()


class Base(unittest.TestCase):
    def setUp(self):
        vocab.use_file(vocab.SHIPPED)
        self.v = vocab.get()
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name
        self.mods = os.path.join(self.tmp, "mods")
        write(self.mods, "One/OSF/demo.osf.json", ENVELOPE, "// a comment, \"quoted\"\n")
        write(self.mods, "Two/OSF/two.osf.json", NODES)
        write(self.mods, "Two/OSF/broken.osf.json", "{ nope")
        self.files = pb.scan(self.mods)
        self.scene = {s.id: s for f in self.files for s in f.scenes}

    def tearDown(self):
        vocab.use_file(None)
        self._tmp.cleanup()


class ReadTests(Base):
    def test_scan_finds_every_scene_and_says_what_does_not_read(self):
        self.assertEqual(sorted(self.scene), ["demo.either", "demo.pair", "demo.plain", "demo.three", "two/a", "two/b"])
        self.assertEqual([os.path.basename(f.path) for f in self.files if f.problem], ["broken.osf.json"])

    def test_roles_templates_and_names(self):
        self.assertEqual([r["name"] for r in self.scene["demo.three"].roles], ["m", "f", "m2"])
        self.assertEqual([r["name"] for r in self.scene["two/a"].roles], ["speaker", "speaker2"])
        self.assertNotIn("mask", self.scene["two/a"].roles[1])
        self.assertEqual(len(self.scene["demo.plain"].roles), 2)

    def test_clips_and_lengths(self):
        self.assertEqual(self.scene["two/a"].clips(), ["D/a1.glb", "D/a2.glb", "D/b1.glb", "D/b2.glb"])
        self.assertIn("D/b2.glb", self.scene["demo.pair"].clips())
        find = pb.ClipFinder(os.path.join(self.tmp, "nogame"))
        self.assertEqual(len(find.missing(self.scene["demo.pair"])), 4)
        body = json.dumps({"accessors": [{"max": [1.5]}], "animations": [{"samplers": [{"input": 0}]}]}).encode()
        body += b" " * (-len(body) % 4)
        glb = os.path.join(self.mods, "One", "D", "a1.glb")
        os.makedirs(os.path.dirname(glb))
        with open(glb, "wb") as fh:
            fh.write(struct.pack("<4sIII4s", b"glTF", 2, 20 + len(body), len(body), b"JSON") + body)
        find = pb.ClipFinder(os.path.join(self.tmp, "nogame"))
        self.assertEqual(len(find.missing(self.scene["demo.pair"])), 3)
        self.assertEqual(pb.clip_seconds(find.find(self.scene["demo.pair"].file.path, "D/a1.glb")), 1.5)
        with open(glb, "rb") as fh:
            zipped = gzip.compress(fh.read())
        for data, want in ((zipped, 1.5), (zipped[:40], None)):      # OSF reads gzipped clips (2.5.74)
            with open(glb, "wb") as fh:
                fh.write(data)
            self.assertEqual(pb.clip_seconds(glb), want)
        with open(glb, "wb") as fh:
            fh.write(b"glTF")
        self.assertIsNone(pb.clip_seconds(glb))

    def test_states(self):
        self.assertEqual(pb.state_of(self.scene["demo.pair"], self.v)[0], pb.NEEDS)
        self.assertEqual(pb.state_of(self.scene["demo.pair"], self.v, ["D/a1.glb"])[0], pb.BLOCKED)
        self.assertEqual(pb.state_of(self.scene["demo.three"], self.v)[0], pb.BLOCKED)
        done = copy.deepcopy(ENVELOPE)
        done["scenes"][0]["tags"].append("sif.word.mate")
        bed = copy.deepcopy(done)
        bed["anchor"] = {"base": ["Starfield.esm|0x1", {"form": "S.esm|0x2", "optional": True}]}
        lie = copy.deepcopy(bed)
        lie["scenes"][0]["tags"][-1] = "sif.word.lie_down"
        got = []
        for i, d in enumerate((done, bed, lie)):
            got.append(pb.PackFile(write(self.tmp, f"s{i}/OSF/x.osf.json", d)).scenes[0])
        self.assertEqual([pb.state_of(s, self.v)[0] for s in got[:2]], [pb.READY, pb.BLOCKED])
        self.assertEqual(got[1].furniture(), ["Starfield.esm|0x1", "S.esm|0x2"])
        self.assertFalse(any("furniture" in w for w in pb.blocks(got[2])))


class PatchTests(Base):
    def test_make_changes_only_what_it_says(self):
        s = self.scene["demo.pair"]
        p, notes = pb.make_patch(s, "mate", [HUMAN, HUMAN], loops=3)
        self.assertEqual(p.raw["id"], "ffp.demo.pair")
        self.assertEqual(p.raw["roles"], [{"id": "m", "filters": {"race": HUMAN}, "gender": "male"},
                                          {"id": "f", "filters": {"race": HUMAN}, "gender": "female"}])
        v = p.view()
        self.assertEqual(v.roles[0]["equip"], ENVELOPE["roles"]["m"]["equip"])
        self.assertEqual(v.roles[1]["filters"], {"keyword": "K.esm|0x3", "race": HUMAN})
        self.assertEqual(v.words, ["mate"])
        self.assertEqual([x.stage["loops"] for x in v.parts], [3, 3])
        self.assertEqual((notes, pb.lost(s, p), pb.check_patch(p, self.v)[1:]), ([], [], []))
        self.assertEqual(s.raw, ENVELOPE["scenes"][0])

    def test_stages_for_another_cast_are_left_out_and_said(self):
        p, notes = pb.make_patch(self.scene["demo.either"], "mate")
        self.assertEqual([x.clips for x in p.view().parts], [["D/c1.glb", "D/c2.glb"]])
        self.assertIn("1 of 2", notes[0])
        self.assertEqual(pb.lost(self.scene["demo.either"], p), [])
        both, _ = pb.make_patch(self.scene["demo.either"], "mate", sexes=["MALE", "ANY"])
        self.assertEqual(len(both.view().parts), 2)

    def test_cues(self):
        s = self.scene["demo.pair"]
        p, _ = pb.make_patch(s, "mate", [HUMAN, HUMAN])
        pb.add_cue(p, 1, "sif.seed=1", "FRACTION", 0.9)
        pb.add_cue(p, 1, "sif.contact", "FRACTION", 0.1, True)
        lane = p.raw["stages"][1]["cue"]
        self.assertEqual([c["at"] for c in lane], [0.1, 0.5, 0.9])
        self.assertEqual(lane[1], ENVELOPE["scenes"][0]["stages"][1]["cue"][0])
        pb.edit_cue(p, 1, 1, "other.mod", "FRAME", 12, False)
        self.assertIn({"atFrame": 12, "id": "other.mod", "role": "m", "delivery": "native"}, p.raw["stages"][1]["cue"])
        pb.remove_cue(p, 1, 0)
        self.assertEqual(len(p.raw["stages"][1]["cue"]), 2)
        for bad in (("FRACTION", 1.0), ("FRAME", -1)):
            with self.assertRaises(pb.PatchError):
                pb.add_cue(p, 0, "sif.seed", *bad)
        with self.assertRaises(pb.PatchError):
            pb.add_cue(p, 0, "sif.seed", "END", 0, True)
        self.assertEqual(pb.lost(s, p), [])

    def test_bare_stage_lists_and_no_roles(self):
        s = self.scene["demo.plain"]
        p, _ = pb.make_patch(s, "mate", [HUMAN, HUMAN], ["MALE", "FEMALE"])
        pb.add_cue(p, 0, "sif.seed", "FRACTION", 0.5)
        pb.set_loops(p, 1, 2)
        self.assertEqual(p.raw["stages"][0], {"clips": ["D/a1.glb", "D/a2.glb"], "cue": [{"at": 0.5, "id": "sif.seed"}]})
        self.assertEqual([pb.sex_of(r) for r in p.view().roles], ["MALE", "FEMALE"])
        self.assertEqual(pb.lost(s, p), [])

    def test_schema_2_node_becomes_its_own_file(self):
        s = self.scene["two/a"]
        p, _ = pb.make_patch(s, "mate", [HUMAN, HUMAN], ["FEMALE", "MALE"], loops=4)
        self.assertEqual(p.kind, "bare")
        self.assertNotIn("nodes", p.raw)
        self.assertEqual(p.raw["tags"], ["demo2", "go", "sif.word.mate"])
        self.assertEqual(p.raw["sceneControls"], {"disable": ["speed", "align"], "locked": True})
        self.assertEqual([e["to"] for e in p.raw["edges"]], ["two/b", "ffp.two/a"])
        self.assertEqual((p.raw["clipRoot"], p.raw["camera"], p.raw["roles"][0]["mask"]), ("D", "none", "upperBody"))
        self.assertEqual(p.raw["stages"], NODES["nodes"][0]["stages"])     # its timing is its routes'
        pb.add_cue(p, 0, "sif.seed", "FRAME", 5)
        pb.add_cue(p, 1, "sif.seed", "FRAME", 6)
        self.assertEqual(p.raw["cue"][1:], [{"atFrame": 5, "id": "sif.seed", "stage": 0}, {"atFrame": 6, "id": "sif.seed"}])
        self.assertEqual([len(x.cues()) for x in p.view().parts], [2, 1])
        said = " ".join(pb.check_patch(p, self.v))
        self.assertIn("give it a value", said)
        self.assertIn("goes on to two/b", said)
        self.assertEqual(pb.lost(s, p), [])

    def test_lost_catches_every_kind_of_damage(self):
        s = self.scene["demo.pair"]

        def broken(change):
            p, _ = pb.make_patch(s, "mate", [HUMAN, HUMAN])
            change(p)
            return pb.lost(s, p)
        self.assertEqual(broken(lambda p: p.raw["stages"][1]["clips"].__setitem__(1, "D/b2.glb")), ["stages"])
        self.assertEqual(broken(lambda p: p.raw["stages"].reverse()), ["stages"])
        self.assertEqual(broken(lambda p: p.raw["roles"].__setitem__(0, {"name": "m"})), ["roles"])
        self.assertEqual(broken(lambda p: p.raw["tags"].remove("mf")), ["tags"])
        self.assertEqual(broken(lambda p: p.raw.pop("odd")), ["odd"])
        self.assertEqual(broken(lambda p: p.top.pop("future")), ["the file's own settings"])
        self.assertTrue(broken(lambda p: p.top["roles"]["m"].pop("equip")))

    def test_bad_race_is_refused(self):
        with self.assertRaises(pb.PatchError):
            pb.make_patch(self.scene["demo.pair"], "mate", ["Human", ""])


class SetTests(Base):
    def make(self, *ids, pack="Demo"):
        ps = pb.PatchSet(os.path.join(self.tmp, "out"), pack)
        for i in ids:
            s = self.scene[i]
            ps.put(s, pb.make_patch(s, "mate", [HUMAN] * len(s.roles))[0])
        return ps

    def test_save_reopen_and_the_original_is_untouched(self):
        before = {f.path: slurp(f.path) for f in self.files}
        ps = self.make("demo.pair", "demo.either")
        path = ps.save()
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
            doc = json.loads(zf.read("OSF/SceneForgePatches/demo/One__OSF__demo.osf.json"))
        self.assertEqual(len(names), 2)
        self.assertTrue(any(n.startswith("SFSE/") and "needs Demo" in n for n in names))
        self.assertEqual({k: v for k, v in doc.items() if k not in ("scenes", "pack")},
                         {k: v for k, v in ENVELOPE.items() if k not in ("scenes", "pack")})
        again = pb.PatchSet(os.path.join(self.tmp, "out"), "Demo")
        for i in ("demo.pair", "demo.either"):
            self.assertEqual(again.get(i).raw, ps.get(i).raw)
            self.assertEqual(pb.lost(self.scene[i], again.get(i)), [])
            self.assertFalse(again.stale(self.scene[i]))
        self.assertEqual(before, {f.path: slurp(f.path) for f in self.files})
        again.remove("demo.pair")
        again.remove("demo.either")
        self.assertEqual(again.save(), "")
        self.assertFalse(os.path.exists(path))

    def test_schema_2_reopens(self):
        self.make("two/a", "two/b", pack="Demo Two").save()
        again = pb.PatchSet(os.path.join(self.tmp, "out"), "Demo Two")
        self.assertEqual(sorted(again.patches), ["two/a", "two/b"])
        self.assertEqual(pb.lost(self.scene["two/a"], again.get("two/a")), [])

    def test_a_changed_original_is_noticed(self):
        self.make("demo.pair").save()
        new = copy.deepcopy(ENVELOPE)
        new["roles"]["m"]["preserveBones"].append("New")
        s = pb.PackFile(write(self.mods, "One/OSF/demo.osf.json", new), self.mods).scenes
        ps = pb.PatchSet(os.path.join(self.tmp, "out"), "Demo")
        self.assertTrue(ps.stale(s[0]))
        ps.put(s[1], pb.make_patch(s[1], "mate")[0])
        with self.assertRaisesRegex(pb.PatchError, "demo.pair"):
            ps.save()

    def test_never_into_the_game_or_vortex_or_another_folder(self):
        s = self.scene["demo.pair"]
        for home in (os.path.join(self.tmp, "steamapps", "common", "Starfield", "Data"),
                     os.path.join(self.tmp, "Vortex", "starfield", "mods")):
            ps = pb.PatchSet(home, "Demo")
            ps.put(s, pb.make_patch(s, "mate")[0])
            with self.assertRaises(pb.PatchError):
                ps.save()
            self.assertFalse(os.path.exists(home))
        write(self.tmp, "out2/Demo FF patch/his.txt", "his")
        ps = pb.PatchSet(os.path.join(self.tmp, "out2"), "Demo")
        ps.put(s, pb.make_patch(s, "mate")[0])
        with self.assertRaises(pb.PatchError):
            ps.save()


class ReviewTests(Base):
    def test_reviewed_usual_cue_and_one_zip(self):
        home, s = os.path.join(self.tmp, "all"), self.scene["demo.pair"]
        with self.assertRaises(pb.PatchError):
            pb.pack_all(home)
        for pack in ("One", "Two"):
            ps = pb.PatchSet(home, pack)
            p, _ = pb.make_patch(s, "mate")
            self.assertTrue(pb.add_usual(p, "sif.seed", 0.8))
            self.assertFalse(pb.add_usual(p, "sif.seed=0.5", 0.5))      # it has a seed cue already
            self.assertEqual(p.view().parts[-1].cues()[-1][1], {"at": 0.8, "id": "sif.seed"})
            ps.put(s, p)
            ps.reviewed |= {s.id.lower(), "demo.skipped"}
            ps.save()
        empty = pb.PatchSet(home, "Three")                              # only skipped scenes so far
        empty.reviewed.add("x")
        empty.save()
        self.assertEqual(pb.PatchSet(home, "Three").reviewed, {"x"})
        self.assertEqual(pb.PatchSet(home, "One").reviewed, {s.id.lower(), "demo.skipped"})
        path, packs = pb.pack_all(home)
        self.assertEqual(packs, [("One", 1), ("Two", 1)])
        with zipfile.ZipFile(path) as zf:
            names = [n for n in zf.namelist() if n.endswith(".osf.json")]
            self.assertEqual(len(names), 2)
            for n in names:
                self.assertEqual(json.loads(zf.read(n))["scenes"][0]["id"], "ffp." + s.id)
        self.assertEqual(pb.pack_all(home)[1], packs)                   # its own zip is not taken in

    def test_new_scene_from_stages(self):
        folder = os.path.join(self.tmp, "mix", "OSF")
        os.makedirs(folder)

        def stage(n, *tags):
            return {"name": n, "clips": [n + "1.glb", {"file": n + "2.glb", "preserveBones": ["b"]}], "loops": 0, "tags": list(tags)}
        doc = {"schema": 1, "pack": "Mix", "stripActors": True, "roles": {"m": {"gender": "male", "equip": "A.esm|0x1"}, "f": {}, "x": {}},
               "scenes": [{"id": "a", "tags": ["floor", "one"], "roles": ["m", "f"], "stages": [stage("a0", "mf"), stage("a1", "mf")]},
                          {"id": "b", "tags": ["floor", "two"], "roles": ["m", "x"], "stages": [stage("b0", "mf"), stage("b1", "mm")]},
                          {"id": "c", "tags": ["floor"], "roles": ["m", "f", "m"], "stages": [stage("c0")]},
                          {"id": "d", "roles": ["m", "f"], "anchor": {"base": "S.esm|0x1"}, "stages": [stage("d0", "mf")]}]}
        path = os.path.join(folder, "mix.osf.json")

        def read():
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(doc, fh)
            return {s.id: s for f in pb.scan(folder) for s in f.scenes}
        scenes = read()
        recipe = {"id": pb.new_id("Mix", "My Scene"), "name": "My Scene", "stages": [["b", 0], ["a", 1], ["b", 0]]}
        new = pb.compose(recipe, scenes)
        self.assertEqual([p.stage["name"] for p in new.parts], ["b0", "a1", "b0"])
        self.assertEqual((new.id, new.tags), ("new.mix.my-scene", ["floor"]))
        for bad in (["b", 1], ["c", 0], ["d", 0], ["a", 9], ["gone", 0]):
            with self.assertRaises(pb.PatchError):
                pb.compose({**recipe, "stages": [["a", 0], bad]}, scenes)
        with self.assertRaises(pb.PatchError):
            pb.compose({**recipe, "stages": []}, scenes)
        p, _ = pb.make_patch(new, "mate", loops=1)
        pb.add_cue(p, 2, "sif.seed", "FRACTION", 0.8)
        home = os.path.join(self.tmp, "mixout")
        ps = pb.PatchSet(home, "Mix")
        ps.made[recipe["id"]] = recipe
        ps.put(new, p)
        a, _ = pb.make_patch(scenes["a"], "mate")
        ps.put(scenes["a"], a)
        ps.save()
        again = pb.PatchSet(home, "Mix")
        self.assertEqual(again.made, {recipe["id"]: recipe})
        self.assertFalse(again.stale(pb.compose(again.made[recipe["id"]], scenes)))
        self.assertEqual(pb.lost(new, again.get(new.id)), [])
        with zipfile.ZipFile(ps.zip) as zf:
            docs = [json.loads(zf.read(n)) for n in zf.namelist() if n.endswith(".osf.json")]
        self.assertEqual(len(docs), 1)
        got = next(s for s in docs[0]["scenes"] if s["id"] == "ffp.new.mix.my-scene")
        self.assertEqual((docs[0]["stripActors"], docs[0]["roles"]), (True, doc["roles"]))
        self.assertEqual([s["clips"] for s in got["stages"]], [stage(n)["clips"] for n in ("b0", "a1", "b0")])
        # a stage on screen leads back to the pack, also after one was left out
        pb.drop_stage(a, 0)
        self.assertEqual(pb.stage_origin(scenes["a"], a.view().parts[0]), ["a", 1])
        self.assertEqual(pb.stage_origin(new, p.view().parts[1]), ["a", 1])
        # the author changes a stage it uses
        doc["scenes"][0]["stages"][1]["clips"][0] = "other.glb"
        self.assertTrue(again.stale(pb.compose(recipe, read())))

    def test_seconds(self):
        self.assertEqual(pb.fraction_of(14.5, 18.0), 0.8056)
        self.assertEqual(pb.fraction_of(18.0, 18.0), 0.9999)
        for bad in ((19, 18.0), (1, None)):
            with self.assertRaises(pb.PatchError):
                pb.fraction_of(*bad)


@unittest.skipUnless(EXAMPLE and os.path.isdir(EXAMPLE), "the example pack is not installed here")
class ExamplePackTests(Base):
    def test_every_scene_round_trips(self):
        files = pb.scan(EXAMPLE)
        scenes = [s for f in files for s in f.scenes]
        self.assertGreater(len(scenes), 600)
        self.assertEqual([f.rel for f in files if f.problem], [])
        ps = pb.PatchSet(os.path.join(self.tmp, "out"), scenes[0].pack)
        for s in scenes:
            p, _ = pb.make_patch(s, "mate", [HUMAN] * len(s.roles), loops=2)
            pb.add_cue(p, len(p.view().parts) - 1, "sif.seed=1", "FRACTION", 0.9)
            ps.put(s, p)
        ps.save()
        again = pb.PatchSet(os.path.join(self.tmp, "out"), scenes[0].pack)
        self.assertEqual(len(again.patches), len(scenes))
        for s in scenes:
            p = again.get(s.id)
            self.assertEqual(pb.lost(s, p), [], s.id)
            # Independent of lost(): put the changed fields back by hand and compare with the file.
            want, got = copy.deepcopy(s.raw), copy.deepcopy(p.raw)
            got["id"], got["name"] = s.raw["id"], s.raw["name"]
            self.assertTrue(got.pop("unlisted"))
            got["tags"] = [t for t in got["tags"] if not t.startswith("sif.")]
            got["roles"] = [r if isinstance(r, str) else r["id"] for r in got["roles"]]
            clips = [st["clips"] for st in want["stages"]]
            for st in got["stages"]:
                st.pop("cue", None)
                st["loops"] = 0
                self.assertIn(st, want["stages"])
                self.assertIn(st["clips"], clips)
            want.pop("stages"), got.pop("stages")
            self.assertEqual(got, want, s.id)
            self.assertEqual({k: v for k, v in p.top.items()}, {k: v for k, v in s.file.data.items() if k != "scenes"})


if __name__ == "__main__":
    unittest.main()
