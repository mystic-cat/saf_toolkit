"""Tests for cues.py (timeline markers to OSF stage cues). Pure Python, no Blender.

  python -m unittest tests.test_cues        (from the repo folder)
"""
import json
import os
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import cues  # noqa: E402

FPS = 24.0
# His mate clip as Blender wrote it: frames 1 to 390, keys from 1/24 s to 16.25 s.
START, END = 1.0, 390.0
FIRST, LAST = 1 / 24, 16.25


class NameTests(unittest.TestCase):
    def test_marker_names(self):
        self.assertEqual(cues.make_marker_name("seed", "0.5"), "sif.seed=0.5")
        self.assertEqual(cues.make_marker_name("seed", ""), "sif.seed")
        self.assertEqual(cues.make_marker_name("suckle", "  "), "sif.suckle")
        with self.assertRaises(cues.CueError):
            cues.make_marker_name("seed", "half")
        with self.assertRaises(cues.CueError):
            cues.make_marker_name("", "1")

    def test_cue_ids(self):
        self.assertEqual(cues.cue_id("sif.seed=0.5"), "sif.seed=0.5")
        self.assertEqual(cues.cue_id("cue:sif.born=1"), "sif.born=1")
        self.assertEqual(cues.cue_id("cue:my.thing"), "my.thing")
        self.assertIsNone(cues.cue_id("F_01"))
        self.assertIsNone(cues.cue_id("sif."))
        self.assertIsNone(cues.cue_id("cue:"))
        self.assertEqual(cues.make_other_name("sif.born=1"), "sif.born=1")
        self.assertEqual(cues.make_other_name("my.thing"), "cue:my.thing")

    def test_split(self):
        self.assertEqual(cues.split_id("sif.seed=0.5"), ("seed", "0.5"))
        self.assertEqual(cues.split_id("sif.latch"), ("latch", ""))
        self.assertEqual(cues.split_id("my.thing"), (None, ""))

    def test_beats(self):
        for beat in ("seed", "implant", "contact", "latch", "deliver", "bite",
                     "struggle_start", "escaped", "failed", "suckle", "seed_gut", "born"):
            self.assertIn(beat, cues.BEATS)


class AtTests(unittest.TestCase):
    def at(self, frame, lead=0.0):
        return cues.cue_at(frame, START, END, FPS, FIRST, LAST, lead)

    def test_time_over_duration(self):
        # Frame 195 is at 195/24 = 8.125 s, half of 16.25 s.
        self.assertEqual(self.at(195), (0.5, ""))
        # The first frame is at its own key time, not 0.
        self.assertEqual(self.at(1)[0], round((1 / 24) / 16.25, 4))

    def test_matches_his_existing_cues(self):
        # His mate scene has cues at 0.5 and 0.9: frames 195 and 351 give those back.
        self.assertEqual(self.at(195)[0], 0.5)
        self.assertEqual(self.at(351)[0], 0.9)

    def test_lead_moves_earlier(self):
        at, note = self.at(195, lead=0.5)
        self.assertEqual(at, round((8.125 - 0.5) / 16.25, 4))
        self.assertEqual(note, "")

    def test_lead_clamps_at_clip_start(self):
        at, note = self.at(5, lead=2.0)
        self.assertEqual(at, round(FIRST / LAST, 4))
        self.assertIn("clamped", note)

    def test_last_frame_stays_below_one(self):
        at, note = self.at(390)
        self.assertEqual(at, cues.LAST_AT)
        self.assertLess(at, 1.0)
        self.assertIn("before the end", note)

    def test_outside_and_bad_input(self):
        for frame in (0, 391):
            with self.assertRaises(cues.CueError):
                self.at(frame)
        with self.assertRaises(cues.CueError):
            self.at(100, lead=-1)
        with self.assertRaises(cues.CueError):
            cues.cue_at(10, START, END, 0, FIRST, LAST)
        with self.assertRaises(cues.CueError):
            cues.cue_at(10, START, END, FPS, 0, 0)

    def test_preview_matches_blender_times(self):
        self.assertEqual(cues.preview_times(1, 390, 24), (1 / 24, 16.25))


class ListTests(unittest.TestCase):
    def test_markers_to_lane(self):
        markers = [("sif.seed=0.5", 351), ("F_10", 10), ("sif.seed=0.5", 195),
                   ("cue:sif.born=1", 100), ("sif.latch", 500)]
        found, skipped = cues.cues_from_markers(markers, START, END, FPS, FIRST, LAST)
        self.assertEqual([c["id"] for c in found], ["sif.born=1", "sif.seed=0.5", "sif.seed=0.5"])
        self.assertEqual([c["at"] for c in found][1:], [0.5, 0.9])
        self.assertEqual(len(skipped), 1)
        self.assertEqual(skipped[0][0], "sif.latch")
        self.assertEqual(cues.lane(found)[1], {"at": 0.5, "id": "sif.seed=0.5"})

    def test_lane_text_is_pack_style_and_parses(self):
        found, _ = cues.cues_from_markers([("sif.seed=0.5", 195), ("sif.seed=0.5", 351)],
                                          START, END, FPS, FIRST, LAST)
        text = cues.lane_text(found)
        # The exact line in ffa.osf.json for his mate scene.
        self.assertEqual(text, '"cue": [ { "at": 0.5, "id": "sif.seed=0.5" }, { "at": 0.9, "id": "sif.seed=0.5" } ]')
        self.assertEqual(json.loads("{" + text + "}")["cue"], cues.lane(found))

    def test_report_says_what_was_written(self):
        found, skipped = cues.cues_from_markers([("sif.seed", 195), ("sif.bite", 999)],
                                                START, END, FPS, FIRST, LAST, lead=0.25)
        lines = cues.report_lines("x.gltf", found, skipped, 0.25, FPS)
        text = "\n".join(lines)
        self.assertIn("1 cue(s), lead 0.25 s", text)
        self.assertIn("frame 195 -> at", text)
        self.assertIn("NOT WRITTEN: marker 'sif.bite'", text)
        self.assertIn("Scene line:", text)


class EveryLoopTests(unittest.TestCase):
    def test_marker_suffix(self):
        self.assertEqual(cues.with_loop("sif.suckle", True), "sif.suckle @loop")
        self.assertEqual(cues.with_loop("sif.suckle @loop", True), "sif.suckle @loop")
        self.assertEqual(cues.with_loop("sif.suckle @loop", False), "sif.suckle")
        self.assertEqual(cues.cue_id("sif.suckle @loop"), "sif.suckle")
        self.assertEqual(cues.cue_id("cue:my.thing @loop"), "my.thing")
        self.assertEqual(cues.cue_repeat("sif.suckle @loop"), "loop")
        self.assertEqual(cues.cue_repeat("sif.suckle"), "none")
        self.assertEqual(cues.cue_repeat("sif.seed=0.5@loop"), "none")  # needs the space

    def test_lane_writes_repeat_only_when_looping(self):
        found, skipped = cues.cues_from_markers([("sif.suckle @loop", 100), ("sif.seed=0.5", 195)],
                                                START, END, FPS, FIRST, LAST)
        self.assertEqual(skipped, [])
        lane = cues.lane(found)
        self.assertEqual(lane[0], {"at": lane[0]["at"], "id": "sif.suckle", "repeat": "loop"})
        self.assertEqual(lane[1], {"at": 0.5, "id": "sif.seed=0.5"})
        text = cues.lane_text(found)
        self.assertEqual(json.loads("{" + text + "}")["cue"], lane)
        self.assertIn("(every loop)", "\n".join(cues.report_lines("x.gltf", found, [], 0.0, FPS)))


if __name__ == "__main__":
    unittest.main()
