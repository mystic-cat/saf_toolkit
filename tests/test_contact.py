"""Tests for contact.py (re-root a clip at a contact point)."""
import base64
import math
import os
import struct
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import contact  # noqa: E402


def make_clip(com_root_keyed=False):
    """Root -> COM -> Neck -> Mouth. COM travels and turns; Neck turns; Mouth is a fixed offset."""
    times = [0.0, 0.5, 1.0]
    com_t = [(0.0, 0.2, 0.0), (0.25, 0.2, 0.1), (0.5, 0.25, 0.2)]
    half = [0.0, 0.3, 0.6]
    com_r = [(0.0, math.sin(a / 2), 0.0, math.cos(a / 2)) for a in half]
    neck_r = [(math.sin(a / 2), 0.0, 0.0, math.cos(a / 2)) for a in (0.0, 0.4, -0.2)]
    blobs = [times, com_t, com_r, neck_r]
    kinds = ["SCALAR", "VEC3", "VEC4", "VEC4"]
    data = bytearray()
    views, accs = [], []
    for blob, kind in zip(blobs, kinds):
        flat = [v for item in blob for v in (item if isinstance(item, tuple) else (item,))]
        views.append({"buffer": 0, "byteOffset": len(data), "byteLength": 4 * len(flat)})
        data.extend(struct.pack("<%df" % len(flat), *flat))
        accs.append({"bufferView": len(views) - 1, "componentType": 5126, "count": len(blob), "type": kind})
    gltf = {
        "nodes": [
            {"name": "Root", "children": [1]},
            {"name": "COM", "translation": [0, 0.2, 0], "children": [2]},
            {"name": "C_Neck", "translation": [0, 0, 0.3], "children": [3]},
            {"name": "L_Mouth1", "translation": [0.05, 0.02, 0.1]},
        ],
        "buffers": [{"uri": contact.DATA_PREFIX + base64.b64encode(bytes(data)).decode(), "byteLength": len(data)}],
        "bufferViews": views, "accessors": accs,
        "animations": [{"name": "Grub", "samplers": [
            {"input": 0, "output": 1}, {"input": 0, "output": 2}, {"input": 0, "output": 3}],
            "channels": [
                {"sampler": 0, "target": {"node": 1, "path": "translation"}},
                {"sampler": 1, "target": {"node": 1, "path": "rotation"}},
                {"sampler": 2, "target": {"node": 2, "path": "rotation"}}]}],
    }
    if com_root_keyed:
        gltf["animations"][0]["channels"].append({"sampler": 0, "target": {"node": 0, "path": "translation"}})
    return gltf


def mouth_positions(gltf, times):
    cache = {}
    tracks = contact._tracks(gltf, gltf["animations"][0], cache)
    return contact.point_track(gltf, "L_Mouth1", 0, times, tracks)


def length(v):
    return math.sqrt(sum(c * c for c in v))


class RerootTests(unittest.TestCase):
    def test_every_frame_holds_point_at_origin(self):
        g = make_clip()
        before = mouth_positions(g, [0.0, 0.5, 1.0])
        self.assertGreater(length(before[2]), 0.3)  # the mouth travels before the re-root
        report = contact.reroot(g, "L_Mouth1")
        for t in (0.0, 0.25, 0.5, 0.75, 1.0):
            self.assertLess(length(mouth_positions(g, [t])[0]), 1e-2, t)
        for t in (0.0, 0.5, 1.0):
            self.assertLess(length(mouth_positions(g, [t])[0]), 1e-5, t)
        self.assertEqual(report["children_shifted"], ["COM"])

    def test_two_bones_hold_their_midpoint(self):
        # 2.5.42: the grub's mouth is halfway between L_Mouth1 and R_Mouth1 (his pick).
        g = make_clip()
        report = contact.reroot(g, ("C_Neck", "L_Mouth1"))
        cache = {}
        tracks = contact._tracks(g, g["animations"][0], cache)
        for t in (0.0, 0.5, 1.0):
            mid = contact.mid_track(g, ("C_Neck", "L_Mouth1"), 0, [t], tracks)[0]
            self.assertLess(length(mid), 1e-5, t)
            self.assertGreater(length(mouth_positions(g, [t])[0]), 0.01)   # the mouth alone is off it
        self.assertEqual(report["bone"], "C_Neck and L_Mouth1")

    def test_at_time_shifts_once(self):
        g = make_clip()
        before = mouth_positions(g, [0.0, 0.5, 1.0])
        contact.reroot(g, "L_Mouth1", at_time=0.5)
        after = mouth_positions(g, [0.0, 0.5, 1.0])
        self.assertLess(length(after[1]), 1e-5)
        # travel keeps its shape: every frame moved by the same vector
        d0 = tuple(a - b for a, b in zip(after[0], before[0]))
        d2 = tuple(a - b for a, b in zip(after[2], before[2]))
        self.assertLess(length(tuple(a - b for a, b in zip(d0, d2))), 1e-5)

    def test_rotations_untouched(self):
        g = make_clip()
        cache = {}
        rot_before = contact._tracks(g, g["animations"][0], cache)[(1, "rotation")][1]
        contact.reroot(g, "L_Mouth1")
        rot_after = contact._tracks(g, g["animations"][0], {})[(1, "rotation")][1]
        self.assertEqual(rot_before, rot_after)

    def test_missing_bone_named(self):
        with self.assertRaises(contact.ContactError):
            contact.reroot(make_clip(), "R_Nipple")

    def test_keyed_root_refused(self):
        with self.assertRaises(contact.ContactError):
            contact.reroot(make_clip(com_root_keyed=True), "L_Mouth1")

    def test_scaled_actor_meets_at_point(self):
        """Why: at actor scale s the point's travel shrinks; re-rooted, it stays at the origin."""
        g = make_clip()
        contact.reroot(g, "L_Mouth1")
        for s in (0.6, 1.0, 1.4):
            for p in mouth_positions(g, [0.0, 0.5, 1.0]):
                self.assertLess(length(tuple(s * c for c in p)), 1e-5)


if __name__ == "__main__":
    unittest.main()
