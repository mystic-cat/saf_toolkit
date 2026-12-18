"""Unit tests for clipsets (no Blender needed).

Run from the repo root:  python -m unittest discover -s tests
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import clipsets  # noqa: E402

FFA_CLIPS = os.path.join(r"D:\Dev\Starfield\mods\fertility-framework-animations\OSF\FFA", "clips")


class Clip:
    def __init__(self, name, race):
        self.name, self.race = name, race
        self.ref = "OSF/FFA/clips/" + name


class ParseTest(unittest.TestCase):
    def test_stage_is_the_last_set_word(self):
        self.assertEqual(clipsets.split_stage("heatleech_carry_newborn"), ("heatleech_carry", "newborn"))
        self.assertEqual(clipsets.split_stage("heatleech_carry"), ("heatleech_carry", ""))
        self.assertEqual(clipsets.split_stage("adult"), ("adult", ""))
        p = clipsets.parse("heatleech_carry_juvenile_1_start_f_vco")
        self.assertEqual((clipsets.split_stage(p.set), p.number, p.part),
                         (("heatleech_carry", "juvenile"), 1, "start"))
        names = [f"heatleech_carry_{s}_1" for s in clipsets.STAGES]
        self.assertEqual(clipsets.near_misses(names, "heatleech_carry_newborn", 1), [])

    def test_rule_names(self):
        p = clipsets.parse("seed_drain_1_start_f.gltf")
        self.assertEqual((p.set, p.number, p.part, p.actor, p.vco), ("seed_drain", 1, "start", "f", False))
        p = clipsets.parse("seed_drain_1_end_f_vco.gltf")
        self.assertEqual((p.set, p.number, p.part, p.actor, p.vco), ("seed_drain", 1, "end", "f", True))
        p = clipsets.parse("seed_drain_2_loop_x2")
        self.assertEqual((p.set, p.number, p.part, p.actor), ("seed_drain", 2, "loop", "x2"))

    def test_ffa_names_group_without_renaming(self):
        self.assertEqual(clipsets.parse("heatleech_birth_f_1.gltf").key, ("heatleech_birth", 1))
        self.assertEqual(clipsets.parse("heatleech_birth_x_1.gltf").key, ("heatleech_birth", 1))
        p = clipsets.parse("xenogrub_birth_f_1_vco.gltf")
        self.assertEqual((p.key, p.actor, p.vco, p.part), (("xenogrub_birth", 1), "f", True, ""))
        self.assertEqual(clipsets.parse("xeno_tame_small_f.gltf").key, ("xeno_tame_small", 1))

    def test_action_names_from_new_animation(self):
        p = clipsets.parse("seed_drain_1_start")
        self.assertEqual((p.set, p.number, p.part, p.actor), ("seed_drain", 1, "start", ""))

    def test_compose_round_trip(self):
        self.assertEqual(clipsets.compose("Seed Drain", 1, "start", "f", True), "seed_drain_1_start_f_vco")
        self.assertEqual(clipsets.compose("seed_drain", 3, "", "x"), "seed_drain_3_x")
        for stem in ("seed_drain_1_start_f", "seed_drain_1_loop_x2", "a_b_c_4_end_m_vco"):
            p = clipsets.parse(stem)
            self.assertEqual(clipsets.compose(p.set, p.number, p.part, p.actor, p.vco), stem)

    def test_title_and_next_number(self):
        self.assertEqual(clipsets.title("seed_drain", 1), "Seed Drain 1")
        names = ["seed_drain_1_start_f.gltf", "seed_drain_2_start_f.gltf", "other_5_x.gltf"]
        self.assertEqual(clipsets.next_number(names, "Seed Drain"), 3)
        self.assertEqual(clipsets.next_number(names, "new_set"), 1)


class ActorTest(unittest.TestCase):
    def test_tokens_from_the_rig(self):
        self.assertEqual(clipsets.actor_token("HumanRace", "VCO Female 1.2"), ("f", True))
        self.assertEqual(clipsets.actor_token("HumanRace", "VCO Male (erect) 1.2"), ("m", True))
        self.assertEqual(clipsets.actor_token("HumanRace", ""), ("f", False))
        self.assertEqual(clipsets.actor_token("XenogrubRace", ""), ("x", False))

    def test_second_actor_of_a_kind(self):
        self.assertEqual(clipsets.number_actors(["f", "x", "f", "x", "x"]), ["f", "x", "f2", "x2", "x3"])


class FillTest(unittest.TestCase):
    clips = [Clip(n, r) for n, r in (
        ("seed_drain_1_start_f.gltf", "Human"), ("seed_drain_1_loop_f.gltf", "Human"),
        ("seed_drain_1_end_f.gltf", "Human"), ("seed_drain_1_start_f_vco.gltf", "Human"),
        ("seed_drain_1_loop_f_vco.gltf", "Human"), ("seed_drain_1_end_f_vco.gltf", "Human"),
        ("seed_drain_1_start_x.gltf", "Xenogrub"), ("seed_drain_1_loop_x.gltf", "Xenogrub"),
        ("seed_drain_1_end_x.gltf", "Xenogrub"),
        ("heatleech_birth_f_1.gltf", "Human"), ("heatleech_birth_x_1.gltf", "Heatleech"),
        ("duo_1_f.gltf", "Human"), ("duo_1_f2.gltf", "Human"))]

    def test_three_parts_two_roles(self):
        got, problems = clipsets.fill_set(self.clips, "seed_drain", 1, [("Human", ""), ("Xenogrub", "")],
                                          list(clipsets.PARTS))
        self.assertEqual(problems, [])
        self.assertEqual(got[(0, 0)], "OSF/FFA/clips/seed_drain_1_start_f.gltf")
        self.assertEqual(got[(2, 1)], "OSF/FFA/clips/seed_drain_1_end_x.gltf")

    def test_vco_body_takes_the_vco_clips(self):
        got, problems = clipsets.fill_set(self.clips, "seed_drain", 1, [("Human", "VCO"), ("Xenogrub", "")],
                                          list(clipsets.PARTS))
        self.assertEqual(problems, [])
        self.assertEqual(got[(1, 0)], "OSF/FFA/clips/seed_drain_1_loop_f_vco.gltf")

    def test_same_race_roles_take_f_then_f2(self):
        got, problems = clipsets.fill_set(self.clips, "duo", 1, [("Human", ""), ("Human", "")], [""])
        self.assertEqual(problems, [])
        self.assertEqual((got[(0, 0)], got[(0, 1)]), ("OSF/FFA/clips/duo_1_f.gltf", "OSF/FFA/clips/duo_1_f2.gltf"))

    def test_missing_part_is_named(self):
        got, problems = clipsets.fill_set(self.clips, "heatleech_birth", 1, [("Human", ""), ("Heatleech", "")],
                                          list(clipsets.PARTS))
        self.assertTrue(problems and "Start" in problems[0], problems)

    def test_sets_for_lists_only_complete_sets(self):
        three = [t for _k, _n, t, _g in clipsets.sets_for(self.clips, [("Human", ""), ("Xenogrub", "")],
                                                           list(clipsets.PARTS))]
        self.assertEqual(three, ["Seed Drain 1"])
        whole = [t for _k, _n, t, _g in clipsets.sets_for(self.clips, [("Human", ""), ("Heatleech", "")], [""])]
        self.assertEqual(whole, ["Heatleech Birth 1"])

    @unittest.skipUnless(os.path.isdir(FFA_CLIPS), "FFA repo not on this machine")
    def test_real_ffa_whole_sets(self):
        names = sorted(n for n in os.listdir(FFA_CLIPS) if n.endswith(".gltf"))
        sets = clipsets.sets_of(names)
        self.assertIn(("xenogrub_birth", 1), sets)
        actors = sorted((p.actor, p.vco) for _n, p in sets[("xenogrub_birth", 1)])
        self.assertEqual(actors, [("f", False), ("f", True), ("x", False)])


class SourceTest(unittest.TestCase):
    def test_guess_source(self):
        blends = [r"A\Heatleech_Female_Birth_1.blend", r"A\Heatleech_Female_Nurse_1.blend",
                  r"A\Xenogrub_Female_Birth_1.blend", r"A\Xenogrub_Female_Birth_1_VCO.blend"]
        self.assertEqual(clipsets.guess_source("heatleech_birth_f_1.gltf", blends), blends[0])
        self.assertEqual(clipsets.guess_source("xenogrub_birth_x_1.gltf", blends), blends[2])
        self.assertEqual(clipsets.guess_source("xenogrub_birth_f_1_vco.gltf", blends), blends[3])
        self.assertIsNone(clipsets.guess_source("seed_drain_1_start_f.gltf", blends))

    def test_sidecar_beside_the_pack(self):
        self.assertEqual(clipsets.sidecar_path(os.path.join("X", "ffa.osf.json")),
                         os.path.join("X", "ffa.sceneforge.json"))
        with tempfile.TemporaryDirectory() as d:
            pack = os.path.join(d, "ffa.osf.json")
            clipsets.record_sources(pack, ["OSF/FFA/clips/a_1_f.gltf"], r"D:\w\a_1.blend")
            side = clipsets.load_sidecar(pack)
            self.assertEqual(clipsets.source_of(side, "OSF/FFA/clips/a_1_f.gltf"), (r"D:\w\a_1.blend", "recorded"))
            blend = clipsets.source_blend(d, "b", 2)
            open(blend, "wb").close()
            self.assertEqual(clipsets.source_of(side, "OSF/FFA/clips/b_2_loop_x.gltf", d), (blend, "by name"))
            self.assertEqual(clipsets.source_of(side, "OSF/FFA/clips/c_1_x.gltf", d), ("", ""))

    def test_save_plan(self):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "seed_drain_1.blend")
            base = os.path.join(d, "human_seed_drain_1.blend")
            self.assertEqual(clipsets.save_plan(src, src, "")[0], "SAVE")
            self.assertEqual(clipsets.save_plan("", src, "")[0], "SAVE_AS")
            self.assertEqual(clipsets.save_plan(base, src, "")[0], "COPY")
            open(src, "wb").close()
            self.assertEqual(clipsets.save_plan(base, src, "")[0], "REFUSE")
            clipsets.note_copy(d, src, base)
            self.assertEqual(clipsets.save_plan(base, src, clipsets.copied_from(d, src))[0], "COPY")


    def test_one_file(self):
        with tempfile.TemporaryDirectory() as d:
            rule = clipsets.source_blend(d, "xenogrub_release", 1)
            work = os.path.join(d, "xenogrub_womb_release.blend")
            self.assertEqual(clipsets.save_plan_this(work, rule)[0], "SAVE")
            self.assertEqual(clipsets.save_plan_this("", rule)[0], "SAVE_AS")
            open(rule, "wb").close()    # the 2.5.31 copy
            self.assertEqual(clipsets.save_plan_this("", rule)[0], "REFUSE")
            self.assertEqual(clipsets.save_plan_this(work, rule)[0], "SAVE")
            clipsets.note_copy(d, rule, work)
            self.assertEqual(clipsets.previous_source(d, "xenogrub_release", 1), rule)
            ref = "OSF/FFA/clips/xenogrub_release_1_start_x.gltf"
            # an old sidecar entry pointing at the copy still opens it
            self.assertEqual(clipsets.source_of({"sources": {ref: rule}}, ref, d), (rule, "recorded"))
            self.assertEqual(clipsets.source_of({"sources": {}}, ref, d), (rule, "by name"))
            open(work, "wb").close()
            clipsets.note_source(d, "xenogrub_release", 1, work)
            self.assertEqual(clipsets.set_source(d, "xenogrub_release", 1), work)
            self.assertEqual(clipsets.copied_from(d, rule), work)   # the old note is kept
            self.assertEqual(clipsets.source_of({"sources": {}}, ref, d), (work, "recorded"))
            self.assertEqual(clipsets.previous_source(d, "xenogrub_release", 1), work)

    def test_near_misses(self):
        names = ["xenogrub_release_1_start", "xenogrub_release_1_loop", "xenogrub_release_ 1_x",
                 "xenogrub_release_1_start_x", "xenogrub_relase_1_end_x", "xenogrub_release_1_loop_x.001",
                 "xenogrub_release_2_start", "xenogrub_carry_1_start_x", "seed_drain_1_start"]
        got = dict(clipsets.near_misses(names, "xenogrub_release", 1))
        self.assertEqual(sorted(got), ["xenogrub_relase_1_end_x", "xenogrub_release_ 1_x",
                                       "xenogrub_release_1_loop_x.001"])
        self.assertIn("written as xenogrub_release_1_x", got["xenogrub_release_ 1_x"])
        self.assertIn("whole-scene", got["xenogrub_release_ 1_x"])
        self.assertIn("left out", got["xenogrub_relase_1_end_x"])
        self.assertEqual(clipsets.near_misses(["seed_drain_1_start", "seed_drain_1_start_x"], "seed_drain", 1), [])


if __name__ == "__main__":
    unittest.main()
