"""Morph Follow (2.5.54): which clips bend her arms with her chest, and the file FF reads. Pure Python."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import morphfollow  # noqa: E402

ARMS = {"L_Wrist": {"clavicle": "L_Clavicle", "chain": ["L_Biceps", "L_Forearm", "L_Wrist"], "with": "L_Pecs"},
        "R_Wrist": {"clavicle": "R_Clavicle", "chain": ["R_Biceps", "R_Forearm", "R_Wrist"], "with": "R_Pecs"}}
L_ARM = {"clavicle": "L_Clavicle", "chain": ["L_Biceps", "L_Forearm", "L_Wrist"], "with": "L_Pecs"}
R_ARM = {"clavicle": "R_Clavicle", "chain": ["R_Biceps", "R_Forearm", "R_Wrist"], "with": "R_Pecs"}
LOOP = "OSF/FFA/clips/pump_milk_1_loop_f_vco.gltf"


def attach(prop, node, role="human"):
    return {"type": "osf.prop.attach", "prop": prop, "role": role, "source": {"form": "Starfield.esm|0x0000A4D3"},
            "attachmentNode": node, "position": [0, 0, 0], "rotation": [0, 0, 0]}


def pump_scene(start=("R_Wrist", "L_Wrist"), loop=("TF_Nipple_R", "TF_Nipple_L"), end=("R_Wrist", "L_Wrist")):
    """ffa.pump.milk.01 as Write Scene to Pack writes it (his 12-17 scene)."""
    def node(nid, clip, bones, edges):
        return {"id": nid, "stages": [{"clips": [f"OSF/FFA/clips/pump_milk_1_{clip}_f_vco.gltf"]}], "edges": edges,
                "action": [attach("pump", bones[0]), attach("pump2", bones[1])]}
    return {"id": "ffa.pump.milk.01", "name": "Pump Milk 1", "tags": ["ff"],
            "roles": [{"name": "human", "filters": {"race": "Starfield.esm|0x0000347D"}}], "entry": "in",
            "nodes": [node("in", "start", start, [{"to": "loop", "when": "end"}]),
                      node("loop", "loop", loop, [{"to": "out", "when": "advance"}]),
                      node("out", "end", end, [{"to": "$end", "when": "end"}])]}


class FollowTests(unittest.TestCase):
    def test_his_new_setup_pumps_in_her_hands_loop_ticked(self):
        scene = pump_scene(loop=("R_Wrist", "L_Wrist"))
        entry, clips, notes = morphfollow.follows(scene, ARMS, ["loop"])
        self.assertEqual(entry, {"parts": ["loop"], "arms": [L_ARM, R_ARM]})
        self.assertEqual(clips, {LOOP: {"scene": "ffa.pump.milk.01", "part": "loop", "arms": [L_ARM, R_ARM]}})
        self.assertEqual(notes, [])
        self.assertEqual(morphfollow.chest_points(entry), ["L_Pecs", "R_Pecs"])

    def test_nothing_ticked_nothing_on_a_tf_bone_follows_nothing(self):
        self.assertEqual(morphfollow.follows(pump_scene(loop=("R_Wrist", "L_Wrist")), ARMS, [])[:2], ({}, {}))

    def test_one_pump_in_one_hand_only_that_arm(self):
        s = pump_scene(loop=("R_Wrist", "L_Wrist"))
        s["nodes"][1]["action"] = s["nodes"][1]["action"][:1]     # only the right-hand pump
        entry, clips, _n = morphfollow.follows(s, ARMS, ["loop"])
        self.assertEqual(clips[LOOP]["arms"], [R_ARM])

    def test_ticked_with_nothing_in_her_hands_both_arms(self):
        s = pump_scene(loop=("R_Wrist", "L_Wrist"))
        s["nodes"][1]["action"] = []
        entry, clips, notes = morphfollow.follows(s, ARMS, ["loop"])
        self.assertEqual(clips[LOOP]["arms"], [L_ARM, R_ARM])
        self.assertTrue(any("both arms" in n for n in notes))

    def test_two_parts_ticked(self):
        entry, clips, _n = morphfollow.follows(pump_scene(loop=("R_Wrist", "L_Wrist")), ARMS, ["loop", "out"])
        self.assertEqual(entry["parts"], ["loop", "out"])
        self.assertEqual(clips["OSF/FFA/clips/pump_milk_1_end_f_vco.gltf"]["part"], "out")

    def test_old_way_pumps_on_the_nipples_counts_too(self):
        entry, clips, _n = morphfollow.follows(pump_scene(), ARMS, [])
        self.assertEqual(clips[LOOP]["arms"], [L_ARM, R_ARM])
        self.assertNotIn("follow", clips[LOOP])

    def test_old_way_the_arm_that_held_it_goes_with_that_nipple_side(self):
        _e, clips, _n = morphfollow.follows(pump_scene(start=("L_Wrist", "R_Wrist")), ARMS, [])
        arms = clips[LOOP]["arms"]
        self.assertIn(dict(L_ARM, **{"with": "R_Pecs"}), arms)
        self.assertIn(dict(R_ARM, **{"with": "L_Pecs"}), arms)

    def test_the_clip_of_the_role_holding_the_prop(self):
        s = pump_scene(loop=("R_Wrist", "L_Wrist"))
        s["roles"].insert(0, {"name": "xeno"})
        for n in s["nodes"]:
            n["stages"][0]["clips"].insert(0, {"path": "OSF/FFA/clips/grub_x.gltf", "speed": 1})
        _e, clips, _n = morphfollow.follows(s, ARMS, ["loop"])
        self.assertEqual(list(clips), [LOOP])


class CurveTests(unittest.TestCase):
    def test_weight_is_1_near_0_far_smooth_between(self):
        self.assertEqual(morphfollow.weight_of(0.005), 1.0)
        self.assertEqual(morphfollow.weight_of(0.01), 1.0)
        self.assertEqual(morphfollow.weight_of(0.10), 0.0)
        self.assertEqual(morphfollow.weight_of(0.4), 0.0)
        self.assertAlmostEqual(morphfollow.weight_of(0.055), 0.5)
        self.assertGreater(morphfollow.weight_of(0.03), morphfollow.weight_of(0.06))

    def test_start_ends_at_1_end_starts_at_1(self):
        self.assertEqual(morphfollow.curve([(0, 0), (1, 0.9)], "in")[-1], [1.0, 1.0])
        self.assertEqual(morphfollow.curve([(0, 0.8), (1, 0)], "out")[0], [0.0, 1.0])

    def test_straight_runs_are_left_out(self):
        c = morphfollow.curve([(0, 0), (0.5, 0), (1, 0), (1.5, 0.5), (2, 1), (2.5, 1), (3, 1)], "in")
        self.assertEqual(c, [[0.0, 0.0], [1.0, 0.0], [2.0, 1.0], [3.0, 1.0]])

    def test_part_of_an_animation_name(self):
        self.assertEqual(morphfollow.clipsets_part("pump_milk_1_loop"), "loop")
        self.assertEqual(morphfollow.clipsets_part("seed_drain_1_start_f"), "start")
        self.assertEqual(morphfollow.clipsets_part("idle"), "")


class FileTests(unittest.TestCase):
    def test_file_beside_the_pack(self):
        self.assertEqual(morphfollow.file_for(os.path.join("x", "FFA", "ffa.osf.json")),
                         os.path.join("x", "FFA", "ffa.morphfollow.json"))
        self.assertEqual(morphfollow.file_for("p/my.json"), os.path.join("p", "my.morphfollow.json"))

    def test_merge_keeps_other_scenes_and_replaces_this_one(self):
        old = {"schema": 1, "bones": {"TF_Nipple_L": {"A": [1, 0, 0]}, "TF_Other": {"B": [0, 1, 0]}},
               "scenes": {"other": {"parts": ["loop"]}, "ffa.pump.milk.01": {"parts": ["out"]}},
               "clips": {"o.gltf": {"scene": "other"}, "stale.gltf": {"scene": "ffa.pump.milk.01"}}}
        entry, clips, _n = morphfollow.follows(pump_scene(loop=("R_Wrist", "L_Wrist")), ARMS, ["loop"])
        new = morphfollow.merged(old, "ffa.pump.milk.01", entry, clips,
                                 bones={"L_Pecs": {"C": [0, 0, 1]}}, body="HumanFemale VCO", source={"vco": "3.1.3"})
        self.assertEqual(list(new)[:6], ["schema", "body", "source", "bones", "scenes", "clips"])
        # nipple-bone tables from before the design change are dropped
        self.assertEqual(new["bones"], {"L_Pecs": {"C": [0, 0, 1]}, "TF_Other": {"B": [0, 1, 0]}})
        self.assertEqual(new["scenes"]["other"], {"parts": ["loop"]})
        self.assertEqual(new["scenes"]["ffa.pump.milk.01"], entry)
        self.assertNotIn("stale.gltf", new["clips"])
        self.assertIn("o.gltf", new["clips"])
        self.assertIn("OSF/FFA/clips/pump_milk_1_loop_f_vco.gltf", new["clips"])

    def test_merge_without_entry_takes_the_scene_out(self):
        old = {"schema": 1, "bones": {}, "scenes": {"ffa.pump.milk.01": {}, "other": {}},
               "clips": {"a": {"scene": "ffa.pump.milk.01"}, "b": {"scene": "other"}}}
        new = morphfollow.merged(old, "ffa.pump.milk.01", {}, {})
        self.assertEqual(list(new["scenes"]), ["other"])
        self.assertEqual(list(new["clips"]), ["b"])

    def test_render_reads_back_the_same(self):
        entry, clips, _n = morphfollow.follows(pump_scene(loop=("R_Wrist", "L_Wrist")), ARMS, ["loop"])
        data = morphfollow.merged({}, "ffa.pump.milk.01", entry, clips,
                                  bones={"L_Pecs": {"VCO_BreastLarge": [0.04, 0.02, 0.018], "Thin": [-0.01, 0, -0.01]},
                                         "R_Pecs": {"VCO_BreastLarge": [0.04, 0.02, -0.018]}},
                                  body="HumanFemale VCO", source={"vco": "3.1.3"})
        text = morphfollow.render(data)
        self.assertEqual(json.loads(text), data)
        self.assertIn('      "VCO_BreastLarge": [0.04, 0.02, 0.018],\n', text)   # one morph per line
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "ffa.morphfollow.json")
            self.assertEqual(morphfollow.read(p), {})
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(text)
            self.assertEqual(morphfollow.read(p), data)



class YoungFollowsTests(unittest.TestCase):
    """2.5.59: the young nursing on her follows her nipple's morph shift (FF, MARS 0.4.7)."""

    SCENE = {"id": "ffa.xenogrub.nurse.01", "roles": [{"name": "human"}, {"name": "xeno"}],
             "nodes": [{"id": n, "stages": [{"clips": [f"OSF/FFA/clips/g_{p}_f_vco.gltf", f"OSF/FFA/clips/g_{p}_x.gltf"]}]}
                       for n, p in (("in", "start"), ("loop", "loop"), ("out", "end"))]}
    CHAIN = ["COM", "C_Spine", "C_Spine1", "C_Spine2", "C_Chest"]

    def test_her_clip_gets_chest_and_the_young_gets_its_bone(self):
        entry, clips, notes = morphfollow.young_follows(self.SCENE, ["in", "loop", "out"], 0, 1, "L_Pecs", self.CHAIN, "COM")
        self.assertEqual(entry, {"parts": ["in", "loop", "out"], "with": "L_Pecs", "bone": "COM"})
        self.assertEqual(clips["OSF/FFA/clips/g_loop_f_vco.gltf"]["chest"], [{"with": "L_Pecs", "chain": self.CHAIN}])
        self.assertEqual(clips["OSF/FFA/clips/g_start_x.gltf"]["young"], {"with": "L_Pecs", "bone": "COM", "parents": []})
        self.assertEqual(len(clips), 6)
        self.assertEqual(notes, [])

    def test_only_ticked_parts(self):
        entry, clips, _n = morphfollow.young_follows(self.SCENE, ["loop"], 0, 1, "L_Pecs", self.CHAIN, "COM")
        self.assertEqual(entry["parts"], ["loop"])
        self.assertEqual(sorted(clips), ["OSF/FFA/clips/g_loop_f_vco.gltf", "OSF/FFA/clips/g_loop_x.gltf"])
        self.assertEqual(morphfollow.young_follows(self.SCENE, [], 0, 1, "L_Pecs", self.CHAIN, "COM"), ({}, {}, []))

    def test_a_clip_with_arms_and_chest_keeps_both(self):
        arms = {"g": {"scene": "s", "part": "loop", "arms": [{"with": "R_Pecs"}]}}
        y = {"g": {"scene": "s", "part": "loop", "chest": [{"with": "L_Pecs", "chain": []}]},
             "y": {"scene": "s", "part": "loop", "young": {"with": "L_Pecs", "bone": "COM"}}}
        entry, clips = morphfollow.join({"parts": ["loop"], "arms": [{"with": "R_Pecs"}]}, arms, {"parts": ["loop"], "with": "L_Pecs"}, y)
        self.assertIn("arms", clips["g"])
        self.assertIn("chest", clips["g"])
        self.assertEqual(entry["young"]["with"], "L_Pecs")
        self.assertEqual(morphfollow.chest_points(entry), ["L_Pecs", "R_Pecs"])


if __name__ == "__main__":
    unittest.main()
