"""Unit tests for interact (interactions: idles, moves and choices). python -m unittest tests.test_interact"""
import copy
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import interact  # noqa: E402
import scenepack  # noqa: E402

FFA = os.environ.get("SSF_FFA_PACK", r"D:\Dev\Starfield\mods\fertility-framework-animations\OSF\FFA\ffa.osf.json")


def edge(to, when="end", eid="", label="", **kw):
    return {"id": eid, "label": label, "to": to, "when": when, "default": False, "finish": False, "needs": "", "raw": None, **kw}


def piece(pid, kind, *edges, clips=("OSF/x/a.gltf", "OSF/x/b.gltf")):
    return {"id": pid, "kind": kind, "clips": list(clips), "cue": [], "edges": list(edges), "raw": None}


def siren():
    I, M = interact.IDLE, interact.MOVE
    return [
        piece("arrive", M, edge("stand")),
        piece("stand", I, edge("pet_start", "advance", "pet", "Pet"),
              edge(interact.END, "advance", "leave", "Leave", default=True)),
        piece("pet_start", M, edge("pet")),
        piece("pet", I, edge("pet_end", "advance", "stop", "Stop", default=True),
              edge("treat", "advance", "give_treat", "Give Treat", needs="treat"),
              edge("harder", "advance", "pet_harder", "Pet Harder", finish=True)),
        piece("pet_end", M, edge("stand")),
        piece("treat", M, edge("pet")),
        piece("harder", I, edge("pet", "advance", "ease_off", "Ease Off", default=True)),
    ]


ROLES = [{"name": "human"}, {"name": "xeno"}]


def built(pieces=None, entry="arrive"):
    return interact.build_scene(None, "p.siren", "Siren", ["sif.word.social"], ROLES, entry, pieces or siren())


class Build(unittest.TestCase):
    def test_a_new_interaction_is_a_scene_osf_takes(self):
        s = built()
        self.assertEqual(scenepack.check_scene(s), [])
        self.assertEqual(interact.problems(siren(), "arrive"), [])
        by = {n["id"]: n for n in s["nodes"]}
        self.assertEqual(by["stand"]["loops"], 0)
        self.assertNotIn("loops", by["treat"])
        self.assertEqual(by["treat"]["edges"], [{"to": "pet", "when": "end"}])
        self.assertEqual(by["stand"]["edges"][0], {"id": "pet", "label": "Pet", "to": "pet_start", "when": "advance"})

    def test_finish_and_needs_are_tags_and_come_back(self):
        s = built()
        self.assertEqual(s["tags"], ["sif.word.social", "sif.choice.pet.give_treat.needs.treat",
                                     "sif.choice.pet.pet_harder.finish_loop"])
        entry, pieces, tags = interact.read_scene(s)
        self.assertEqual((entry, tags), ("arrive", ["sif.word.social"]))
        pet = pieces[3]
        self.assertEqual([(e["needs"], e["finish"]) for e in pet["edges"]], [("", False), ("treat", False), ("", True)])

    def test_reading_and_building_again_is_the_same(self):
        s = built()
        entry, pieces, tags = interact.read_scene(copy.deepcopy(s))
        self.assertEqual(interact.build_scene(s, s["id"], s["name"], tags, s["roles"], entry, pieces), s)

    def test_a_choice_tag_for_no_choice_stays_a_tag(self):
        s = built()
        s["tags"].append("sif.choice.gone.x.finish_loop")
        self.assertEqual(interact.read_scene(s)[2], ["sif.word.social", "sif.choice.gone.x.finish_loop"])

    def test_cues_with_a_role_are_kept_when_the_exported_ones_change(self):
        face = {"at": "enter", "role": "human", "id": "osf.face.X", "delivery": "native"}
        p = piece("stand", interact.IDLE)
        p["raw"] = {"id": "stand", "stages": [{"clips": ["a", "b"]}], "loops": 0, "cue": [face, {"at": 0.5, "id": "sif.old"}]}
        p["cue"] = [{"at": 0.25, "id": "sif.new"}]
        self.assertEqual(interact.build_node(p)["cue"], [face, {"at": 0.25, "id": "sif.new"}])

    def test_a_swapped_clip_drops_the_old_files_length_only(self):
        old = {"file": "a.af", "sec": 4.5, "offset": {"y": -1}}
        self.assertEqual(interact.merge_clip(old, "a.af"), old)
        self.assertEqual(interact.merge_clip(old, "b.gltf"), {"file": "b.gltf", "offset": {"y": -1}})


class Tree(unittest.TestCase):
    def test_outline_draws_each_piece_once_and_says_where_it_goes_back(self):
        ps = siren()
        rows = interact.outline(ps, "arrive")
        text = [(d, ps[i]["id"] if e is None else ps[i]["edges"][e]["label"], then) for d, i, e, then in rows]
        self.assertEqual(text, [
            (0, "arrive", ""), (0, "stand", ""),
            (1, "Pet", ""), (2, "pet_start", ""), (2, "pet", ""),
            (3, "Stop", ""), (4, "pet_end", "stand"),
            (3, "Give Treat", ""), (4, "treat", "pet"),
            (3, "Pet Harder", ""), (4, "harder", ""), (5, "Ease Off", "pet"),
            (1, "Leave", "$end")])

    def test_checks(self):
        ps = siren()
        self.assertEqual([w for w in interact.warnings(ps, "arrive") if "SIF" not in w], [])
        ps[4]["edges"] = []
        self.assertTrue(any("Pet End does not lead anywhere" in p for p in interact.problems(ps, "arrive")))
        ps = siren()
        ps.append(piece("lost", interact.IDLE))
        self.assertTrue(any("Lost is never reached" in w for w in interact.warnings(ps, "arrive")))
        trap = [piece("a", interact.IDLE, edge("a", "advance", "x", "X", default=True))]
        self.assertTrue(any("never leads to the end" in w for w in interact.warnings(trap, "a")))

    def test_needs(self):
        for good in ("", "treat", "treats>=1", "place=ship"):
            self.assertEqual(interact.fact_problem(good), "")
        for bad in ("two words", "a.b.c", "x>=", "é"):
            self.assertTrue(interact.fact_problem(bad))

    def test_names(self):
        self.assertEqual(interact.slug("Give Treat!"), "give_treat")
        self.assertEqual(interact.unique("Pet", ["pet", "pet_2"]), "Pet_3")
        self.assertEqual(interact.common_name(["siren_stand", "siren_pet", "siren_pet_harder"]), "siren")
        self.assertEqual(interact.common_name(["pet", "stand"]), "")


@unittest.skipUnless(os.path.isfile(FFA), "no FFA pack here")
class RealPack(unittest.TestCase):
    """Every node scene of the FFA pack, the hand-made lie-down included, read and built again."""

    def test_every_node_scene_comes_back_unchanged(self):
        text, data = scenepack.load_pack(FFA)
        seen = 0
        for s in data["scenes"]:
            if "nodes" not in s:
                continue
            seen += 1
            entry, pieces, tags = interact.read_scene(copy.deepcopy(s))
            out = interact.build_scene(s, s["id"], s.get("name", ""), tags, s["roles"], entry, pieces)
            self.assertEqual(json.dumps(out), json.dumps(s), s["id"])
            self.assertEqual(scenepack.replace_scene_text(text, out), (text, "unchanged"))
            self.assertEqual(interact.problems(pieces, entry), [], s["id"])
        self.assertGreater(seen, 10)

    def test_a_new_choice_changes_only_its_own_scene(self):
        text, data = scenepack.load_pack(FFA)
        s = scenepack.get_scene(data, "ffa.bed.lie_down.f.left")
        entry, pieces, tags = interact.read_scene(copy.deepcopy(s))
        back = pieces[interact.index_of(pieces, "back")]
        back["edges"].append(edge("lie", "advance", "nap", "Nap"))
        out = interact.build_scene(s, s["id"], s["name"], tags, s["roles"], entry, pieces)
        self.assertEqual(scenepack.check_scene(out), [])
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "p.osf.json")
            with open(path, "wb") as fh:
                fh.write(text.encode("utf-8"))
            self.assertEqual(scenepack.write_scene(path, out)["action"], "replaced")
            after = scenepack.load_pack(path)[1]
        self.assertEqual([x for x in after["scenes"] if x["id"] != s["id"]], [x for x in data["scenes"] if x["id"] != s["id"]])


if __name__ == "__main__":
    unittest.main()
