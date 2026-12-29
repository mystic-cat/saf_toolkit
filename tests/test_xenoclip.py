"""The part's bones as game nodes (xenoclip). The worked numbers are the vault note's Aceles example."""
import math
import unittest

import numpy as np

import xenoclip as xc


def bone(parent, head, tail):
    m = np.eye(4)
    y = np.array(tail, float) - np.array(head, float)
    y /= np.linalg.norm(y)
    x = np.array([1.0, 0.0, 0.0])
    m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = x, y, np.cross(x, y), head
    return {"parent": parent, "rest": m, "tail": tail}


def rig(size=2.0):
    bones = {"XP1_Anchor": bone(None, (0, 0, 0), (0, 0.1, 0)), "XP1_Sway": bone("XP1_Anchor", (0, 0, 0), (0, 0.06, 0)),
             "XP1_Open": bone("XP1_Anchor", (0, 0.05, 0), (0, 0.1, 0)), "XP1_Sac_01": bone("XP1_Anchor", (0, 0, -0.1), (0, 0, -0.2))}
    for i in range(5):
        bones[xc.CHAIN[i]] = bone(xc.CHAIN[i - 1] if i else "XP1_Sway", (0, 0.1 * i, 0), (0, 0.1 * (i + 1), 0))
    return xc.Rig(bones, size), bones


class NodeTests(unittest.TestCase):
    def test_nodes_leave_out_helpers_and_spring_bones(self):
        r, _b = rig()
        self.assertEqual(r.nodes()[0], "XP1_Anchor")
        self.assertNotIn("XP1_Sway", r.nodes())
        self.assertNotIn("XP1_Sac_01", r.nodes())
        self.assertEqual(r.parent("XP1_Chain_01"), "XP1_Anchor")

    def test_rest_puts_z_along_the_part_and_the_size_in_the_places(self):
        r, _b = rig(2.0)
        move, turn, size = r.keys({}, "XP1_Chain_02")
        np.testing.assert_allclose(move, (0, 0, 0.2), atol=1e-9)
        np.testing.assert_allclose(turn, (0, 0, 0, 1), atol=1e-9)
        np.testing.assert_allclose(size, (1, 1, 1), atol=1e-9)

    def test_a_blender_size_comes_out_in_the_nodes_axes(self):
        r, b = rig()
        pose = {"XP1_Chain_01": b["XP1_Chain_01"]["rest"] @ np.diag([0.7, 0.5, 0.7, 1.0])}
        _m, _t, size = r.keys(pose, "XP1_Chain_01")
        np.testing.assert_allclose(size, (0.7, 0.7, 0.5), atol=1e-9)

    def test_uneven_thickness_is_refused(self):
        r, b = rig()
        b2 = dict(b)
        tilted = xc.Rig({**b2, "XP1_Chain_05": bone("XP1_Chain_04", (0, 0.4, 0), (0, 0.5, 0.2))}, 1.0)
        pose = {"XP1_Chain_01": b["XP1_Chain_01"]["rest"] @ np.diag([0.7, 0.5, 0.3, 1.0])}
        with self.assertRaises(xc.XenoClipError):
            tilted.keys(pose, "XP1_Chain_01")

    def test_the_anchor_under_the_hang_bone(self):
        r, _b = rig(1.0)
        hang = np.eye(4)
        hang[:3, 3] = (0, 0, 1)
        pair = np.eye(4)
        pair[:3, 3] = (0, 0, 0.25)
        move, turn = r.anchor_under(pair, hang)
        np.testing.assert_allclose(move, (0, 0, -0.75), atol=1e-9)
        np.testing.assert_allclose(turn, (0, 0, 0, 1), atol=1e-9)


class FileTests(unittest.TestCase):
    def test_nodes_and_tracks_go_into_the_clip(self):
        import base64
        import struct
        times = [0.0, 1 / 30, 2 / 30]
        raw = struct.pack("<3f", *times)
        gltf = {"nodes": [{"name": "Root", "children": [1]}, {"name": "C_hips"}], "buffers": [{"byteLength": len(raw), "uri": "data:application/octet-stream;base64," + base64.b64encode(raw).decode()}],
                "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(raw)}], "accessors": [{"bufferView": 0, "componentType": 5126, "count": 3, "type": "SCALAR"}],
                "animations": [{"samplers": [{"input": 0, "output": 0}], "channels": []}]}
        r, _b = rig()
        self.assertEqual(xc.clip_times(gltf), [0.0, struct.unpack("<f", struct.pack("<f", 1 / 30))[0], struct.unpack("<f", struct.pack("<f", 2 / 30))[0]])
        tracks = {n: [r.keys({}, n)] * 3 for n in r.nodes() if n in xc.KEYED}
        added = xc.add_nodes(gltf, "C_hips", r, (np.zeros(3), np.array([0, 0, 0, 1.0])), tracks, xc.clip_times(gltf))
        self.assertEqual(len(added), 7)
        self.assertEqual(len(gltf["animations"][0]["channels"]), 18)
        anchor = xc.node_index(gltf, "XP1_Anchor")
        self.assertIn(anchor, gltf["nodes"][1]["children"])
        self.assertFalse(any(c["target"]["node"] == anchor for c in gltf["animations"][0]["channels"]))
        with self.assertRaises(xc.XenoClipError):
            xc.add_nodes(gltf, "C_hips", r, (np.zeros(3), np.array([0, 0, 0, 1.0])), tracks, xc.clip_times(gltf))


if __name__ == "__main__":
    unittest.main()
