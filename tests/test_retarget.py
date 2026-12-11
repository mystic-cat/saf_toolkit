"""Tests for retarget.py (convert a clip to another skeleton's rest pose)."""
import base64
import math
import os
import struct
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import contact  # noqa: E402
import ref_retarget as retarget  # noqa: E402


def q_axis(axis, deg):
    s = math.sin(math.radians(deg) / 2)
    return tuple(a * s for a in axis) + (math.cos(math.radians(deg) / 2),)


def make_clip():
    """Root -> COM -> C_Spine -> L_Arm (+ toe marker the target lacks). COM travels, spine and arm turn."""
    times = [0.0, 1.0]
    com_t = [(0.0, 0.0, 1.0), (0.2, 0.1, 1.0)]
    spine_r = [q_axis((1, 0, 0), 0), q_axis((1, 0, 0), 30)]
    arm_r = [q_axis((0, 0, 1), 10), q_axis((0, 1, 0), 50)]
    blobs = [(times, "SCALAR"), (com_t, "VEC3"), (spine_r, "VEC4"), (arm_r, "VEC4")]
    data, views, accs = bytearray(), [], []
    for blob, kind in blobs:
        flat = [v for item in blob for v in (item if isinstance(item, tuple) else (item,))]
        views.append({"buffer": 0, "byteOffset": len(data), "byteLength": 4 * len(flat)})
        data.extend(struct.pack("<%df" % len(flat), *flat))
        accs.append({"bufferView": len(views) - 1, "componentType": 5126, "count": len(blob), "type": kind})
    nodes = [
        {"name": "Root", "children": [1]},
        {"name": "COM", "translation": [0, 0, 1.0], "children": [2]},
        {"name": "C_Spine", "translation": [0, 0, 0.1], "rotation": list(q_axis((0, 0, 1), 5)), "children": [3, 4]},
        {"name": "L_Arm", "translation": [0.2, 0, 0.3], "rotation": list(q_axis((0, 0, 1), 10))},
        {"name": "L_bigtoe1", "translation": [0.1, 0, 0]},
    ]
    # 50+ shared bones are required; pad with static leaves under C_Spine.
    for k in range(60):
        nodes[2]["children"].append(len(nodes))
        nodes.append({"name": f"Pad{k}", "translation": [0, 0, 0.01 * k]})
    return {
        "nodes": nodes,
        "buffers": [{"uri": contact.DATA_PREFIX + base64.b64encode(bytes(data)).decode(), "byteLength": len(data)}],
        "bufferViews": views, "accessors": accs,
        "animations": [{"name": "A", "samplers": [{"input": 0, "output": i} for i in (1, 2, 3)],
                        "channels": [{"sampler": 0, "target": {"node": 1, "path": "translation"}},
                                     {"sampler": 1, "target": {"node": 2, "path": "rotation"}},
                                     {"sampler": 2, "target": {"node": 3, "path": "rotation"}}]}],
    }


def target_rest():
    rest = retarget.rest_pose(make_clip())
    rest.pop("L_bigtoe1")
    rest["Root"] = ((0, 0, 0), (-math.sqrt(0.5), 0, 0, math.sqrt(0.5)), (1, 1, 1))  # rig Root's Z-up turn
    rest["COM"] = ((0, 0, 1.1), rest["COM"][1], (1, 1, 1))                         # taller body
    rest["C_Spine"] = ((0, 0, 0.12), q_axis((0, 0, 1), 5), (1, 1, 1))
    rest["L_Arm"] = ((0.22, 0, 0.33), q_axis((1, 0, 0), 24), (1, 1, 1))            # a different rest turn
    return rest


def worlds(g, t):
    nodes = g["nodes"]
    names = [n["name"] for n in nodes]
    tracks = contact._tracks(g, g["animations"][0], {})
    par = contact._parents(nodes)
    out = {}
    for i in range(len(nodes)):
        chain = []
        j = i
        while j is not None:
            chain.append(j)
            j = par.get(j)
        rot = (0, 0, 0, 1)
        for j in reversed(chain):
            tr = tracks.get((j, "rotation"))
            local = contact._sample(tr[0], tr[1], tr[2], t, "rotation") if tr else tuple(nodes[j].get("rotation", (0, 0, 0, 1)))
            rot = contact._qmul(rot, local)
        out[names[i]] = rot
    return out


def ang(a, b):
    na = math.sqrt(sum(x * x for x in a)); nb = math.sqrt(sum(x * x for x in b))
    d = min(1.0, abs(sum(x * y for x, y in zip(a, b))) / (na * nb))
    return math.degrees(2 * math.atan2(math.sqrt(max(0.0, 1 - d * d)), d))


class RetargetTests(unittest.TestCase):
    def test_world_turn_kept_on_new_rest(self):
        src = make_clip()
        dst = make_clip()
        retarget.retarget(dst, target_rest(), contact)
        rest_src = make_clip()
        rest_src["animations"][0]["channels"] = []
        rest_dst = make_clip()
        retarget.retarget(rest_dst, target_rest(), contact)
        rest_dst["animations"][0]["channels"] = []
        for t in (0.0, 0.5, 1.0):
            ws, wd = worlds(src, t), worlds(dst, t)
            rs, rd = worlds(rest_src, 0), worlds(rest_dst, 0)
            for name in ("C_Spine", "L_Arm"):
                ds = contact._qmul(ws[name], retarget._qinv(rs[name]))
                dd = contact._qmul(wd[name], retarget._qinv(rd[name]))
                self.assertLess(ang(ds, dd), 1e-3, (name, t))

    def test_rest_and_lengths_from_target(self):
        g = make_clip()
        report = retarget.retarget(g, target_rest(), contact)
        arm = g["nodes"][3]
        self.assertAlmostEqual(arm["translation"][0], 0.22, places=6)
        self.assertEqual(report["bones_left"], ["L_bigtoe1"])
        root = g["nodes"][0]
        self.assertNotIn("rotation", root)  # the rig's Z-up turn must not leak in

    def test_com_travel_kept_on_new_height(self):
        g = make_clip()
        retarget.retarget(g, target_rest(), contact)
        tr = contact._tracks(g, g["animations"][0], {})[(1, "translation")]
        self.assertAlmostEqual(tr[1][0][2], 1.1, places=5)
        self.assertAlmostEqual(tr[1][1][0], 0.2, places=5)
        self.assertAlmostEqual(tr[1][1][2], 1.1, places=5)

    def test_not_a_human_refused(self):
        with self.assertRaises(retarget.RetargetError):
            retarget.retarget(make_clip(), {"COM": ((0, 0, 1), (0, 0, 0, 1), (1, 1, 1))}, contact)


if __name__ == "__main__":
    unittest.main()
