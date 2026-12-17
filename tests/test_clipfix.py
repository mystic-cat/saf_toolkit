"""Unit tests for clipfix (no Blender needed).

Run from the repo root:  python -m unittest discover -s tests
"""
import copy
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import clipfix  # noqa: E402


def make_gltf():
    return {
        "nodes": [
            {"name": "Root", "rotation": [0.7071, 0, 0, 0.7071], "children": [1]},
            {"name": "COM"},
            {"name": "Prop"},
        ],
        "animations": [
            {"name": "PropAction", "channels": [{"target": {"node": 2, "path": "translation"}}]},
            {"name": "BodyAction", "channels": [
                {"target": {"node": 1, "path": "translation"}},
                {"target": {"node": 1, "path": "rotation"}},
            ]},
        ],
    }


def physics_gltf():
    return {
        "nodes": [{"name": "Root"}, {"name": "C_Spine"}, {"name": "TF_Belly"}, {"name": "TF_Butt_L"},
                  {"name": "faceBone_Jaw"}],
        "animations": [{"name": "Body", "samplers": [{"input": 0, "output": i} for i in range(5)],
                        "channels": [{"sampler": i, "target": {"node": n, "path": "rotation"}}
                                     for i, n in enumerate((1, 2, 3, 1, 4))]}],
    }


class PhysicsTests(unittest.TestCase):
    def test_unkeyed_physics_channels_dropped(self):
        g = physics_gltf()
        removed = clipfix.drop_unkeyed_physics(g, {"C_Spine"})
        self.assertEqual(removed, 3)
        anim = g["animations"][0]
        self.assertEqual([g["nodes"][c["target"]["node"]]["name"] for c in anim["channels"]], ["C_Spine", "C_Spine"])
        self.assertEqual([c["sampler"] for c in anim["channels"]], [0, 1])
        self.assertEqual([s["output"] for s in anim["samplers"]], [0, 3])

    def test_keyed_physics_bone_kept(self):
        g = physics_gltf()
        self.assertEqual(clipfix.drop_unkeyed_physics(g, {"TF_Belly", "faceBone_Jaw"}), 1)
        names = [g["nodes"][c["target"]["node"]]["name"] for c in g["animations"][0]["channels"]]
        self.assertIn("TF_Belly", names)
        self.assertNotIn("TF_Butt_L", names)
        self.assertIn("faceBone_Jaw", names)


    def test_drop_channels_leaves_the_named_bones_unanimated(self):
        g = physics_gltf()
        self.assertEqual(clipfix.drop_channels(g, {"TF_Belly", "TF_Butt_L"}), 2)
        anim = g["animations"][0]
        self.assertEqual([g["nodes"][c["target"]["node"]]["name"] for c in anim["channels"]],
                         ["C_Spine", "C_Spine", "faceBone_Jaw"])
        self.assertEqual([s["output"] for s in anim["samplers"]], [0, 3, 4])
        self.assertEqual(len(g["nodes"]), 5)   # the skeleton stays whole

    def test_check_fails_a_clip_animating_physics_bones(self):
        g = physics_gltf()
        problems, _w = clipfix.check_gltf(g)
        self.assertTrue(any("TF_ physics bones are in the clip" in p for p in problems), problems)
        problems, warnings = clipfix.check_gltf(g, allow_physics=True)
        self.assertFalse(any("TF_" in p for p in problems))
        self.assertTrue(any("TF_ physics bones are in the clip" in w for w in warnings))
        clipfix.drop_channels(g, {"TF_Belly", "TF_Butt_L"})
        problems, _w = clipfix.check_gltf(g)
        self.assertTrue(any("TF_ physics bones are in the clip" in p for p in problems), problems)  # nodes still there
        clipfix.drop_nodes(g, ("TF_",))
        problems, _w = clipfix.check_gltf(g)
        self.assertFalse(any("TF_" in p for p in problems), problems)
        self.assertEqual([n["name"] for n in g["nodes"]], ["Root", "C_Spine", "faceBone_Jaw"])


class FixTests(unittest.TestCase):
    def test_strips_root_rotation_and_moves_body_first(self):
        gltf = make_gltf()
        report = clipfix.fix_gltf_data(gltf)
        self.assertNotIn("rotation", gltf["nodes"][0])
        self.assertEqual(gltf["animations"][0]["name"], "BodyAction")
        self.assertEqual(report["roots_fixed"], ["Root"])
        self.assertTrue(report["moved_to_first"])
        self.assertEqual(report["other_animations"], ["PropAction"])

    def test_prefer_own_action_and_drop_others(self):
        gltf = make_gltf()
        gltf["animations"].append({"name": "SSF_TMP_OtherActorAction", "channels": [
            {"target": {"node": 1, "path": "rotation"}}] * 5})
        report = clipfix.fix_gltf_data(gltf, prefer="PropAction", drop_prefix="SSF_TMP_")
        self.assertEqual([a["name"] for a in gltf["animations"]], ["PropAction", "BodyAction"])
        self.assertEqual(report["dropped_animations"], ["SSF_TMP_OtherActorAction"])

    def test_refuses_when_only_other_actors_actions(self):
        gltf = make_gltf()
        for a in gltf["animations"]:
            a["name"] = "SSF_TMP_" + a["name"]
        with self.assertRaises(clipfix.ClipError):
            clipfix.fix_gltf_data(gltf, drop_prefix="SSF_TMP_")

    def test_other_nodes_keep_rotation(self):
        gltf = make_gltf()
        gltf["nodes"][1]["rotation"] = [0, 0, 0, 1]
        clipfix.fix_gltf_data(gltf)
        self.assertIn("rotation", gltf["nodes"][1])

    def test_old_export_root_name_is_fixed(self):
        gltf = make_gltf()
        gltf["nodes"][0]["name"] = "HumanExportRoot"
        clipfix.fix_gltf_data(gltf)
        self.assertNotIn("rotation", gltf["nodes"][0])

    def test_refuses_animated_root_rotation(self):
        gltf = make_gltf()
        gltf["animations"][1]["channels"].append({"target": {"node": 0, "path": "rotation"}})
        with self.assertRaises(clipfix.ClipError):
            clipfix.fix_gltf_data(gltf)

    def test_refuses_file_without_animation(self):
        gltf = make_gltf()
        gltf["animations"] = []
        with self.assertRaises(clipfix.ClipError):
            clipfix.fix_gltf_data(gltf)

    def test_already_fixed_clip_is_unchanged(self):
        gltf = make_gltf()
        clipfix.fix_gltf_data(gltf)
        again = copy.deepcopy(gltf)
        report = clipfix.fix_gltf_data(again)
        self.assertEqual(again, gltf)
        self.assertFalse(report["moved_to_first"])
        self.assertEqual(report["roots_fixed"], [])

    def test_file_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "clip.gltf")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(make_gltf(), fh)
            clipfix.fix_gltf_file(path)
            with open(path, encoding="utf-8") as fh:
                saved = json.load(fh)
            self.assertEqual(saved["animations"][0]["name"], "BodyAction")

    def test_refuses_glb(self):
        with self.assertRaises(clipfix.ClipError):
            clipfix.fix_gltf_file("clip.glb")


class CheckTests(unittest.TestCase):
    """The final check every export and the pack build run."""

    def test_raw_export_fails_on_root_rotation_and_order(self):
        problems, _ = clipfix.check_gltf(make_gltf())
        self.assertTrue(any("rotation" in p for p in problems))
        self.assertTrue(any("not first" in p for p in problems))

    def test_fixed_clip_passes(self):
        gltf = make_gltf()
        clipfix.fix_gltf_data(gltf)
        self.assertEqual(clipfix.check_gltf(gltf), ([], []))

    def test_identity_rotation_passes_and_scale_fails(self):
        gltf = make_gltf()
        clipfix.fix_gltf_data(gltf)
        gltf["nodes"][0]["rotation"] = [0, 0, 0, 1]
        self.assertEqual(clipfix.check_gltf(gltf)[0], [])
        gltf["nodes"][0]["scale"] = [0.5, 0.5, 0.5]
        self.assertTrue(any("scale" in p for p in clipfix.check_gltf(gltf)[0]))

    def test_scene_top_node_is_checked_whatever_its_name(self):
        gltf = make_gltf()
        clipfix.fix_gltf_data(gltf)
        gltf["nodes"][0]["name"] = "Armature"
        gltf["nodes"][0]["rotation"] = [0.7071, 0, 0, 0.7071]
        gltf["scenes"] = [{"nodes": [0]}]
        self.assertTrue(any("rotation" in p for p in clipfix.check_gltf(gltf)[0]))

    def test_leftover_temp_animation_is_a_warning(self):
        gltf = make_gltf()
        clipfix.fix_gltf_data(gltf)
        gltf["animations"].append({"name": "SAF_TMP_COMAction", "channels": [{}, {}]})
        problems, warnings = clipfix.check_gltf(gltf)
        self.assertEqual(problems, [])
        self.assertIn("SAF_TMP_COMAction", warnings[0])

    def test_temp_copy_first_fails(self):
        gltf = make_gltf()
        clipfix.fix_gltf_data(gltf)
        gltf["animations"].insert(0, {"name": "SSF_TMP_COMAction", "channels": [{}, {}]})
        self.assertTrue(any("temp copy" in p for p in clipfix.check_gltf(gltf)[0]))

    def test_fix_drops_old_and_new_temp_names(self):
        gltf = make_gltf()
        gltf["animations"] += [{"name": "SAF_TMP_A", "channels": [{}]}, {"name": "SSF_TMP_B", "channels": [{}]}]
        report = clipfix.fix_gltf_data(gltf, prefer="BodyAction", drop_prefix=clipfix.TMP_PREFIXES)
        self.assertEqual(sorted(report["dropped_animations"]), ["SAF_TMP_A", "SSF_TMP_B"])
        self.assertEqual(clipfix.check_gltf(gltf), ([], []))

    def test_own_action_with_old_temp_name_is_kept(self):
        gltf = make_gltf()
        gltf["animations"][1]["name"] = "SAF_TMP_COMAction"
        report = clipfix.fix_gltf_data(gltf, prefer="SAF_TMP_COMAction", drop_prefix=clipfix.TMP_PREFIXES)
        self.assertEqual(report["first_animation"], "SAF_TMP_COMAction")
        self.assertEqual(clipfix.check_gltf(gltf)[0], [])

    def test_strip_scale_removes_even_root_scale(self):
        gltf = make_gltf()
        gltf["nodes"][0]["scale"] = [0.6, 0.6, 0.6]
        self.assertTrue(any("scale" in p for p in clipfix.check_gltf(gltf)[0]))
        report = clipfix.fix_gltf_data(gltf, strip_scale=True)
        self.assertEqual(report["root_scale"], 0.6)
        self.assertNotIn("scale", gltf["nodes"][0])
        self.assertEqual(clipfix.check_gltf(gltf), ([], []))

    def test_scale_kept_without_strip_and_refused_by_check(self):
        gltf = make_gltf()
        gltf["nodes"][0]["scale"] = [0.6, 0.6, 0.6]
        clipfix.fix_gltf_data(gltf)
        self.assertIn("scale", gltf["nodes"][0])
        self.assertTrue(clipfix.check_gltf(gltf)[0])

    def test_strip_scale_refuses_uneven_or_animated(self):
        gltf = make_gltf()
        gltf["nodes"][0]["scale"] = [0.6, 0.5, 0.6]
        with self.assertRaises(clipfix.ClipError):
            clipfix.fix_gltf_data(gltf, strip_scale=True)
        gltf = make_gltf()
        gltf["nodes"][0]["scale"] = [0.6, 0.6, 0.6]
        gltf["animations"][1]["channels"].append({"target": {"node": 0, "path": "scale"}})
        with self.assertRaises(clipfix.ClipError):
            clipfix.fix_gltf_data(gltf, strip_scale=True)

    def test_check_clips_tool_names_the_failing_file(self):
        import io
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
        import check_clips
        with tempfile.TemporaryDirectory() as folder:
            good = make_gltf()
            clipfix.fix_gltf_data(good)
            for name, data in (("good.gltf", good), ("bad.gltf", make_gltf())):
                with open(os.path.join(folder, name), "w", encoding="utf-8") as fh:
                    json.dump(data, fh)
            out = io.StringIO()
            self.assertEqual(check_clips.check([folder], out), (2, 1))
            self.assertIn("FAIL", out.getvalue())
            self.assertIn("bad.gltf", out.getvalue())
            self.assertNotIn("good.gltf", out.getvalue())


class DropControlNodesTest(unittest.TestCase):
    """IK Legs and Arms' control bones never reach a clip."""

    def gltf(self):
        return {
            "scenes": [{"nodes": [0]}],
            "nodes": [
                {"name": "Root", "children": [1]},
                {"name": "COM", "children": [2, 3, 5]},
                {"name": "L_Thigh"},
                {"name": "SSF_IK_L_Foot", "children": [4]},
                {"name": "SSF_IK_L_Knee"},
                {"name": "R_Thigh"},
            ],
            "animations": [{"name": "clip", "samplers": [{"input": i, "output": i} for i in range(5)],
                            "channels": [{"sampler": i, "target": {"node": n, "path": "rotation"}}
                                         for i, n in enumerate((1, 2, 3, 4, 5))]}],
        }

    def test_control_nodes_and_their_channels_go(self):
        g = self.gltf()
        gone = clipfix.drop_nodes(g, clipfix.CONTROL_PREFIXES)
        self.assertEqual(gone, ["SSF_IK_L_Foot", "SSF_IK_L_Knee"])
        self.assertEqual([n["name"] for n in g["nodes"]], ["Root", "COM", "L_Thigh", "R_Thigh"])
        self.assertEqual(g["nodes"][1]["children"], [2, 3])
        anim = g["animations"][0]
        self.assertEqual([(c["sampler"], c["target"]["node"]) for c in anim["channels"]], [(0, 1), (1, 2), (2, 3)])
        self.assertEqual([s["input"] for s in anim["samplers"]], [0, 1, 4])
        self.assertEqual(clipfix.check_gltf(g)[0], [])

    def test_no_control_nodes_changes_nothing(self):
        g = self.gltf()
        del g["nodes"][3:5]
        g["nodes"][1]["children"] = [2, 3]
        g["animations"][0]["channels"] = g["animations"][0]["channels"][:2]
        before = copy.deepcopy(g)
        self.assertEqual(clipfix.drop_nodes(g, clipfix.CONTROL_PREFIXES), [])
        self.assertEqual(g, before)

    def test_check_flags_a_clip_with_control_bones(self):
        problems, _w = clipfix.check_gltf(self.gltf())
        self.assertTrue(any("IK control bones" in p for p in problems), problems)

    def test_check_refuses_a_leaked_marker(self):
        # 2.5.43 backstop: a contact marker that slipped into a clip fails the check.
        g = self.gltf()
        g["nodes"].append({"name": "L_Nipple_Marker"})
        problems, _w = clipfix.check_gltf(g)
        self.assertTrue(any("contact markers" in p for p in problems), problems)
        self.assertFalse(any("contact markers" in p for p in clipfix.check_gltf(self.gltf())[0]))

    def test_linked_physics_bone_kept_alone(self):
        # 2.5.46: a physics bone held by a Bone Track link (and its TF_ parent) stays; the other
        # TF_ bones go, as before; with nothing linked every TF_ bone goes.
        def tree():
            return {"nodes": [{"name": "L_Pecs", "children": [1, 3]},
                              {"name": "TF_Breast_Lower_L", "children": [2]},
                              {"name": "TF_Nipple_L"},
                              {"name": "TF_Breast_Upper_L", "children": [4]},
                              {"name": "TF_Breast_Tip_Upper_L"}],
                    "scenes": [{"nodes": [0]}], "animations": []}
        g = tree()
        gone = clipfix.drop_nodes(g, ("TF_",), keep={"TF_Breast_Lower_L", "TF_Nipple_L"})
        self.assertEqual(sorted(gone), ["TF_Breast_Tip_Upper_L", "TF_Breast_Upper_L"])
        self.assertEqual([n["name"] for n in g["nodes"]], ["L_Pecs", "TF_Breast_Lower_L", "TF_Nipple_L"])
        self.assertEqual(g["nodes"][1]["children"], [2])
        g = tree()
        clipfix.drop_nodes(g, ("TF_",))
        self.assertEqual([n["name"] for n in g["nodes"]], ["L_Pecs"])

    def test_check_allows_only_linked_physics(self):
        g = self.gltf()
        g["nodes"] += [{"name": "TF_Nipple_L"}, {"name": "TF_Breast_Upper_L"}]
        problems, warnings = clipfix.check_gltf(g, linked_physics={"TF_Nipple_L"})
        self.assertTrue(any("TF_Breast_Upper_L" in p for p in problems), problems)
        self.assertFalse(any("TF_Nipple_L" in p for p in problems), problems)
        self.assertTrue(any("TF_Nipple_L" in w and "on purpose" in w for w in warnings), warnings)
        g["nodes"].pop()
        problems, _w = clipfix.check_gltf(g, linked_physics={"TF_Nipple_L"})
        self.assertFalse(any("physics" in p for p in problems), problems)


if __name__ == "__main__":
    unittest.main()


def keyed_root_gltf(root_rotations, other=True):
    """His seed_drain_1 clips (2.5.26): the rig object itself keyed with its own rest turn,
    so the root has a rotation channel; plus another actor's animation with its own data."""
    import contact
    g = {"nodes": [{"name": "Root", "rotation": [-0.70710688829422, 0, 0, 0.7071066498756409], "children": [1]},
                   {"name": "COM"}],
         "buffers": [{"uri": contact.DATA_PREFIX, "byteLength": 0}], "bufferViews": [], "accessors": []}
    cache = {"buf": bytearray()}
    times = contact.append_accessor(g, [0.0, 0.5, 1.0], "SCALAR", cache)
    rot = contact.append_accessor(g, root_rotations, "VEC4", cache)
    zero = contact.append_accessor(g, [(0.0, 0.0, 0.0)] * 3, "VEC3", cache)
    com = contact.append_accessor(g, [(0.0, 0.1 * i, 0.0) for i in range(3)], "VEC3", cache)
    g["animations"] = [{"name": "seed_drain_1_start", "samplers": [
        {"input": times, "output": rot}, {"input": times, "output": zero}, {"input": times, "output": com}],
        "channels": [{"sampler": 0, "target": {"node": 0, "path": "rotation"}},
                     {"sampler": 1, "target": {"node": 0, "path": "translation"}},
                     {"sampler": 2, "target": {"node": 1, "path": "translation"}}]}]
    if other:
        big = contact.append_accessor(g, [(1.0, 2.0, 3.0)] * 500, "VEC3", cache)
        g["animations"].append({"name": "SSF_TMP_SSF_TMP_seed_drain_1_end", "samplers": [
            {"input": times, "output": big}, {"input": times, "output": rot}],
            "channels": [{"sampler": 0, "target": {"node": 1, "path": "translation"}},
                         {"sampler": 1, "target": {"node": 0, "path": "rotation"}},
                         {"sampler": 1, "target": {"node": 0, "path": "scale"}}]})
    contact._flush(g, cache)
    return g


class KeyedRootTests(unittest.TestCase):
    REST = [(-0.70710688829422, 0.0, 0.0, 0.7071066498756409)] * 3

    def test_rest_held_root_keys_dropped_and_clip_passes(self):
        g = keyed_root_gltf(self.REST)
        size = len(json.dumps(g))
        self.assertTrue(clipfix.check_gltf(g)[0])          # fails as written by 2.5.26
        report = clipfix.fix_gltf_data(g, prefer="seed_drain_1_start", drop_prefix=clipfix.TMP_PREFIXES)
        self.assertEqual(report["static_root_channels_dropped"],
                         ["seed_drain_1_start: rotation", "seed_drain_1_start: translation"])
        self.assertEqual(report["roots_fixed"], ["Root"])
        self.assertEqual([a["name"] for a in g["animations"]], ["seed_drain_1_start"])
        self.assertEqual(clipfix.check_gltf(g), ([], []))
        self.assertLess(len(json.dumps(g)), size / 2)      # the other animation's data went too
        import contact
        anim = g["animations"][0]
        self.assertEqual(len(anim["samplers"]), 1)
        self.assertAlmostEqual(contact.read_accessor(g, anim["samplers"][0]["output"], {})[2][1], 0.2, places=6)

    def test_negated_quaternion_counts_as_the_same_turn(self):
        g = keyed_root_gltf([tuple(-v for v in self.REST[0])] * 3, other=False)
        clipfix.fix_gltf_data(g)
        self.assertEqual(clipfix.check_gltf(g), ([], []))

    def test_root_that_really_turns_is_still_refused(self):
        turning = [self.REST[0], (-0.6, 0.0, 0.0, 0.8), self.REST[0]]
        with self.assertRaises(clipfix.ClipError) as err:
            clipfix.fix_gltf_data(keyed_root_gltf(turning, other=False))
        self.assertIn("Object Transforms", str(err.exception))
