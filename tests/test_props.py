"""Scene Builder prop actions (2.5.49): scenepack.prop_track / apply_props. Pure Python."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import scenepack  # noqa: E402

PUMP = {"source": {"form": "Starfield.esm|0x0000A4D3"}, "attachmentNode": "L_Pecs",
        "position": [0.02, 0.0, 0.0], "rotation": [0.0, 90.0, 0.0]}


class PropTrackTests(unittest.TestCase):
    def test_attach_on_entry_destroy_on_exit_of_the_last(self):
        out = scenepack.prop_track(None, [("pump", "her", PUMP)], True)
        self.assertEqual(out[0], dict({"type": "osf.prop.attach", "prop": "pump", "role": "her"}, **PUMP))
        self.assertNotIn("at", out[0])     # node entry, OSF's default
        self.assertEqual(out[1], {"at": "exit", "type": "osf.prop.destroy", "prop": "pump", "role": "her"})

    def test_rewrite_replaces_only_these_props(self):
        old = [{"at": 0.5, "type": "osf.fade.out"},
               {"type": "osf.prop.attach", "prop": "pump", "attachmentNode": "Old"},
               {"type": "osf.prop.attach", "prop": "helmet", "attachmentNode": "R_AnimObject1"}]
        out = scenepack.prop_track(old, [("pump", "", PUMP)], False)
        self.assertEqual(out[0], old[0])
        self.assertEqual(out[1], old[2])
        self.assertEqual(out[2]["attachmentNode"], "L_Pecs")
        self.assertNotIn("role", out[2])
        self.assertEqual(len(out), 3)      # not the last node: no destroy

    def test_three_part_scene_gets_every_node(self):
        scene = scenepack.build_three_part(None, "p/x", "X", [], [{"name": "her"}],
                                           [(None, ["a.gltf"], []), (None, ["b.gltf"], []), (None, ["c.gltf"], [])])
        scenepack.apply_props(scene, [("pump", "her", PUMP), ("pump2", "her", PUMP)])
        kinds = [[(a["type"], a["prop"]) for a in n["action"]] for n in scene["nodes"]]
        self.assertEqual(kinds[0], [("osf.prop.attach", "pump"), ("osf.prop.attach", "pump2")])
        self.assertEqual(kinds[1], kinds[0])
        self.assertEqual(kinds[2], kinds[0] + [("osf.prop.destroy", "pump"), ("osf.prop.destroy", "pump2")])
        self.assertEqual(scenepack.check_scene(scene), [])

    def test_each_node_takes_its_parts_bone(self):
        # 2.5.52: hand in the Start, nipple in the Loop; End takes what it is given (the Loop's)
        hand = {"source": {"form": "Starfield.esm|0x0000A4D3"}, "attachmentNode": "L_Wrist", "position": [0, 0, 0], "rotation": [0, 0, 0]}
        nip = dict(hand, attachmentNode="TF_Nipple_L", position=[0.01, 0, 0])
        props = [("pump", "human", hand, {"start": ("human", hand), "loop": ("human", nip), "end": ("human", nip)})]
        scene = scenepack.apply_props({"nodes": [{"id": "in"}, {"id": "loop"}, {"id": "out"}]}, props)
        nodes = [[a["attachmentNode"] for a in n["action"] if a["type"] == "osf.prop.attach"] for n in scene["nodes"]]
        self.assertEqual(nodes, [["L_Wrist"], ["TF_Nipple_L"], ["TF_Nipple_L"]])
        self.assertEqual(scene["nodes"][1]["action"][0]["position"], [0.01, 0, 0])
        self.assertEqual(scene["nodes"][2]["action"][-1], {"at": "exit", "type": "osf.prop.destroy", "prop": "pump", "role": "human"})

    def test_stage_scene_gets_its_own_track_and_no_props_changes_nothing(self):
        scene = scenepack.build_scene(None, "p/y", "Y", [], [{"name": "her"}],
                                      [scenepack.build_stage(None, ["a.gltf"], [])])
        before = dict(scene)
        self.assertEqual(scenepack.apply_props(scene, []), before)
        scenepack.apply_props(scene, [("pump", "", PUMP)])
        self.assertEqual([a["type"] for a in scene["action"]], ["osf.prop.attach", "osf.prop.destroy"])
        self.assertEqual(scenepack.check_scene(scene), [])


if __name__ == "__main__":
    unittest.main()
