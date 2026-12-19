"""Tests for vocab.py: the tag and cue list, hover texts, size bands and the checks before writing."""
import importlib
import json
import os
import sys
import tempfile
import types
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if "sf_vocab_pkg" not in sys.modules:
    pkg = types.ModuleType("sf_vocab_pkg")
    pkg.__path__ = [REPO]
    sys.modules["sf_vocab_pkg"] = pkg
vocab = importlib.import_module("sf_vocab_pkg.vocab")


class Base(unittest.TestCase):
    def setUp(self):
        vocab.use_file(vocab.SHIPPED)
        self.v = vocab.get()

    def tearDown(self):
        vocab.use_file(None)


class FileTests(Base):
    def test_every_entry_has_hover_text(self):
        for e in self.v.tags + self.v.words + self.v.actor_facts + self.v.scene_facts + self.v.cues:
            self.assertTrue(vocab.hover(e), e)

    def test_new_entries_show_up_and_a_broken_file_falls_back(self):
        with open(vocab.SHIPPED, encoding="utf-8") as fh:
            data = json.load(fh)
        data["cues"].append({"id": "sif.wave", "value": "none", "status": "built", "use": "A wave."})
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "v.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(data, fh)
            vocab.use_file(path)
            self.assertIn("A wave.", vocab.cue_hover(vocab.get(), "sif.wave"))
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("{ broken")
            vocab.use_file(path)
            v = vocab.get()
            self.assertTrue(v.cue("sif.seed") and v.problem and not v.live)

    def test_planned_and_unread_say_so(self):
        self.assertIn("NOT LIVE YET", vocab.cue_hover(self.v, "sif.strip_top"))
        self.assertIn("Nothing reads", vocab.cue_hover(self.v, "milk_pump"))


class TagTests(Base):
    def test_examples_match_their_own_pattern(self):
        for e in self.v.tags:
            self.assertEqual(vocab.match(self.v, e["example"])[0], e, e["example"])

    def test_fill(self):
        p = "sif.role.<role>.not.<condition>"
        self.assertEqual(vocab.fill(p, {"role": "xeno", "condition": vocab.condition("size=<n>", ">", "0.58")}),
                         "sif.role.xeno.not.size>0.58")
        with self.assertRaises(vocab.VocabError):
            vocab.fill(p, {"role": "", "condition": "young"})
        with self.assertRaises(vocab.VocabError):
            vocab.condition("size=<n>", ">", "big")
        self.assertEqual(vocab.fill("sif.role.<role>.keyword.<plugin>|0x<id>",
                                    {"role": "xeno", "plugin": "Starfield.esm", "id": "0x0009EB73"}),
                         "sif.role.xeno.keyword.starfield.esm|0x0009eb73")

    def test_good_tags_pass(self):
        tags = ["ff", "sif.word.drain", "sif.fact.drain=hold", "sif.role.human.fact.bond>=2", "sif.role.2.fact.young"]
        self.assertEqual(vocab.check_tags(self.v, tags, ["human", "xeno"]), [])
        self.assertEqual(vocab.check_tags(self.v, ["ff", "test"], ["role1"]), [])   # not a SIF scene

    def test_role1_for_human(self):
        out = vocab.check_tags(self.v, ["sif.word.mate", "sif.role.human.fact.young"], ["role1"])
        self.assertTrue(any("no role named human" in w for w in out) and any("role1; FF" in w for w in out), out)

    def test_bad_tags(self):
        for tag, words in (("sif.word.wombcarry", "not a word"), ("sif.wrod.mate", "not a tag"),
                           ("sif.word.undress", "not live yet"), ("sif.fact.drain=maybe", "no mod passes")):
            out = vocab.check_tags(self.v, ["sif.word.mate", tag], ["human"])
            self.assertTrue(len(out) == 1 and words in out[0], (tag, out))
        self.assertIn("never finds", vocab.check_tags(self.v, ["sif.fact.drain=hold"], ["human"])[0])


class SizeTests(Base):
    def test_bands_are_the_packs(self):
        self.assertEqual(vocab.size_tags("xeno", "HEAT", "newborn"), ["sif.role.xeno.not.size>0.58"])
        self.assertEqual(vocab.size_tags("xeno", "XENO", "juvenile"),
                         ["sif.role.xeno.not.size<0.68", "sif.role.xeno.not.size>0.82"])
        self.assertEqual(vocab.size_tags("xeno", "XENO", "adult"), ["sif.role.xeno.not.size<0.95"])

    def test_each_size_plays_its_own_scene_only(self):
        for group in vocab.STAGE_SIZES:
            for a in vocab.STAGES:
                for b in vocab.STAGES:
                    fits = vocab.size_fits(vocab.size_tags("xeno", group, a), "xeno", 2, vocab.stage_size(group, b))
                    self.assertEqual(fits, a == b, (group, a, b))

    def test_newborn_clips_with_juvenile_tags(self):
        roles = [("human", "Human"), ("xeno", "Xenogrub")]
        clips = [["OSF/FFA/clips/xenogrub_release_newborn_1_f_vco.gltf", "OSF/FFA/clips/xenogrub_release_newborn_1_x.gltf"]]
        out = vocab.check_sizes(vocab.size_tags("xeno", "XENO", "juvenile"), roles, clips)
        self.assertTrue(len(out) == 1 and "shut that size out" in out[0], out)
        self.assertEqual(vocab.check_sizes(vocab.size_tags("xeno", "XENO", "newborn"), roles, clips), [])
        self.assertIn("every size", vocab.check_sizes([], roles, clips)[0])


class CueTests(Base):
    def check(self, *cids, **kw):
        return vocab.check_cues(self.v, list(cids), **kw)

    def test_good_lanes(self):
        self.assertEqual(self.check("sif.implant=.4", "sif.implant=0", "sif.implant=.6", "sif.implant=0"), [])
        self.assertEqual(self.check("sif.deliver=.33", "sif.deliver=0", "sif.deliver=.33", "sif.deliver=0",
                                    "sif.deliver=.34", "sif.deliver=0", "sif.born=1"), [])
        self.assertEqual(self.check("sif.implant", "sif.implant", "sif.seed=0.5", "osf.prop.attach"), [])

    def test_strip(self):
        out = self.check("strip")
        self.assertTrue(len(out) == 1 and "without the sif." in out[0], out)

    def test_only_stops(self):
        out = self.check(*["sif.implant=0"] * 4)
        self.assertTrue(len(out) == 1 and "no start" in out[0], out)

    def test_pairs(self):
        self.assertIn("two sif.implant starts", self.check("sif.implant=.5", "sif.implant=.5", "sif.implant=0")[0])
        self.assertIn("after it to stop", self.check("sif.implant=1")[0])
        self.assertIn("add up to 0.9", self.check("sif.implant=.9", "sif.implant=0")[0])
        self.assertEqual(self.check("sif.implant=.9", "sif.implant=0", whole=False), [])
        self.assertIn("some have a value", self.check("sif.implant=1", "sif.implant=0", "sif.implant")[0])

    def test_values(self):
        self.assertIn("takes no value", self.check("sif.suckle=1")[0])
        self.assertIn("not a cue SIF knows", self.check("sif.strip")[0])


class IdTests(Base):
    def clips(self, *stages):
        return [[f"OSF/FFA/clips/xenogrub_release_{s}1_{who}.gltf" for who in ("f_vco", "x")] for s in stages]

    def test_matching(self):
        self.assertEqual(vocab.check_id("ffa.xenogrub.release.juvenile.01", "Xenogrub Release Juvenile 1",
                                        self.clips("juvenile_")), [])
        self.assertEqual(vocab.check_id("ffa.xenogrub.nurse.01", "Xenogrub nurse", self.clips("")), [])

    def test_the_slip_of_12_18(self):
        out = vocab.check_id("ffa.xenogrub.release.newborn.01", "Xenogrub Release Newborn 1", self.clips("juvenile_"))
        self.assertEqual(out, ["the Id says newborn but the clips are the juvenile's",
                               "the Name says newborn but the clips are the juvenile's"])

    def test_id_without_a_size(self):
        self.assertIn("does not say newborn", vocab.check_id("ffa.xenogrub.release.01", "", self.clips("newborn_"))[0])

    def test_mixed(self):
        self.assertIn("different sizes", vocab.check_id("a", "b", self.clips("newborn_", "juvenile_"))[0])


if __name__ == "__main__":
    unittest.main()
