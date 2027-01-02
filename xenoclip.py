"""Xeno part and cover bones inside a creature's scene clip (2.5.112). No Blender in here.

The game plays a clip on the creature and finds the worn part's bones under the bone it hangs from, so a
hand-posed part goes into the creature's own clip as nodes under that bone. The game's nodes are not
Blender's bones: a chain node has Z along the part, the size sits in the node places, and the cover and the
part share one anchor. The maths is the kit builder's, written out in the vault note
XENO-CLIP-NODE-FRAMES.md and proven there against a kit clip; tests/test_xenoclip.py holds its worked
example. The one-clip form is NOT proven in game yet.
"""

import base64
import json
import math
import struct

import numpy as np

CHAIN = ("XP1_Chain_01", "XP1_Chain_02", "XP1_Chain_03", "XP1_Chain_04", "XP1_Chain_05")
ANCHOR = "XP1_Anchor"
NO_NODE = ("XP1_Sway", "XP1_Sac_Sway")          # in the Blender rig only: their children hang one up
NEVER = ("XP1_Sac_01", "XP1_Bulb", "XP1_SwayTarget")     # the game's springs move these: never in a clip
KEYED = CHAIN + ("XP1_Tube", "XP1_Open")           # what a clip may key today (the kits' proven set + sheath tube bend)


class XenoClipError(Exception):
    pass


def turn_to(a, b):
    """The smallest turn that takes unit vector a onto unit vector b."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    v = np.cross(a, b)
    c = float(a @ b)
    if np.linalg.norm(v) < 1e-9:
        return np.eye(3)
    k = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + k + k @ k / (1 + c)


def quat_of(r):
    """A turn as x, y, z, w."""
    r = np.asarray(r, float)
    w = math.sqrt(max(0.0, 1 + r[0, 0] + r[1, 1] + r[2, 2])) / 2
    if w > 1e-6:
        q = np.array([(r[2, 1] - r[1, 2]) / (4 * w), (r[0, 2] - r[2, 0]) / (4 * w), (r[1, 0] - r[0, 1]) / (4 * w), w])
    else:
        _vals, vecs = np.linalg.eigh(r + r.T)
        v = vecs[:, -1]
        q = np.array([v[0], v[1], v[2], 0.0])
    return q / np.linalg.norm(q)


def matrix_of(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


class Rig:
    """The bones of the part and the cover at rest, as one game model has them.
    bones: {name: {"parent": name or None, "rest": 4x4 (matrix_local), "tail": xyz}}; size: the pair's size."""

    def __init__(self, bones, size):
        self.bones = {n: {"parent": b.get("parent"), "rest": np.asarray(b["rest"], float),
                          "tail": np.asarray(b.get("tail", (0, 0, 0)), float)} for n, b in bones.items()}
        self.size = float(size)
        chain = [n for n in CHAIN if n in self.bones]
        self.turn = np.eye(3)
        if chain:
            head = self.bones[chain[0]]["rest"][:3, 3]
            d = self.bones[chain[-1]]["tail"] - head
            if np.linalg.norm(d) < 1e-9:
                raise XenoClipError("the part's chain has no length")
            self.turn = turn_to((0.0, 0.0, 1.0), d / np.linalg.norm(d))

    def parent(self, name):
        p = self.bones[name]["parent"]
        while p in NO_NODE:
            p = self.bones[p]["parent"]
        return p

    def nodes(self):
        """Every bone that is a node in game, parents first."""
        out, left = [], [n for n in self.bones if n not in NO_NODE and n not in NEVER]
        while left:
            for n in list(left):
                if self.parent(n) is None or self.parent(n) in out:
                    out.append(n)
                    left.remove(n)
                    break
            else:
                raise XenoClipError("the part's bones do not form a tree")
        return out

    def frame(self, name):
        """The node's rest frame in the anchor's space (the rig's space times the size)."""
        m = np.eye(4)
        m[:3, 3] = self.size * self.bones[name]["rest"][:3, 3]
        if name in CHAIN:
            m[:3, :3] = self.turn
        elif not name.endswith("_Anchor"):
            m[:3, :3] = self.bones[name]["rest"][:3, :3]
            m[:3, :3] /= np.linalg.norm(m[:3, :3], axis=0)
        return m

    def _world(self, pose, name):
        s = np.diag([self.size] * 3 + [1.0])
        si = np.diag([1 / self.size] * 3 + [1.0])
        rest = self.bones[name]["rest"]
        return s @ np.asarray(pose.get(name, rest), float) @ np.linalg.inv(rest) @ si @ self.frame(name)

    def keys(self, pose, name):
        """A pose ({bone: 4x4 in the rig's space, as pose_bone.matrix}) to the node's move, turn (x y z w), size."""
        p = self.parent(name)
        local = np.linalg.inv(self._world(pose, p)) @ self._world(pose, name) if p else self._world(pose, name)
        size = np.linalg.norm(local[:3, :3], axis=0)
        if size.min() < 1e-8:
            raise XenoClipError(f"{name} is sized to nothing")
        r = local[:3, :3] / size
        if np.abs(r.T @ r - np.eye(3)).max() > 2e-3:
            raise XenoClipError(f"{name} is sized unevenly across its width; a clip can only hold a bone that is as "
                                "thick one way as the other")
        if np.linalg.det(r) < 0:
            raise XenoClipError(f"{name} is turned inside out")
        return local[:3, 3].copy(), quat_of(r), size

    def anchor_under(self, pair_frame, hang_frame, name=ANCHOR):
        """The anchor's move and turn under the bone it hangs from. Both frames in one and the same space:
        the pair's frame with its size in it, the hang bone's node from the creature's glTF."""
        f, h = np.asarray(pair_frame, float), np.asarray(hang_frame, float)
        s = float(np.linalg.norm(f[:3, 0]))
        fr = f[:3, :3] / s
        hr = h[:3, :3] / np.linalg.norm(h[:3, :3], axis=0)
        head = self.frame(name)[:3, 3]
        return hr.T @ (f[:3, 3] + fr @ head - h[:3, 3]), quat_of(hr.T @ fr)


# ---- the clip file ----
def _nodes_world(gltf, index, skip_root_turn=True):
    nodes = gltf["nodes"]
    parent = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}

    def world(i):
        n = nodes[i]
        m = np.eye(4)
        if "matrix" in n:
            m = np.array(n["matrix"], float).reshape(4, 4).T
        elif not (skip_root_turn and n.get("name") == "Root"):
            m[:3, :3] = matrix_of(n.get("rotation", [0, 0, 0, 1])) * np.array(n.get("scale", [1, 1, 1]), float)
            m[:3, 3] = n.get("translation", [0, 0, 0])
        return world(parent[i]) @ m if i in parent else m
    return world(index)


def node_index(gltf, name):
    return next((i for i, n in enumerate(gltf["nodes"]) if n.get("name") == name), None)


def hang_frame(gltf, bone):
    """The hang bone's node as a matrix in the creature's own space (Root's turn left out), at rest."""
    i = node_index(gltf, bone)
    if i is None:
        raise XenoClipError(f"the clip has no bone called {bone} for the part to hang from")
    return _nodes_world(gltf, i)


def _buffer(gltf):
    if len(gltf.get("buffers", [])) != 1 or not str(gltf["buffers"][0].get("uri", "")).startswith("data:"):
        raise XenoClipError("the clip does not keep its numbers inside the file")
    return bytearray(base64.b64decode(gltf["buffers"][0]["uri"].split(",", 1)[1]))


def clip_times(gltf, animation=0):
    """The times (seconds) of the clip's longest track."""
    data = _buffer(gltf)
    best = []
    for sampler in gltf["animations"][animation]["samplers"]:
        acc = gltf["accessors"][sampler["input"]]
        if acc["count"] > len(best):
            view = gltf["bufferViews"][acc["bufferView"]]
            at = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
            best = list(struct.unpack_from("<%df" % acc["count"], data, at))
    return best


def add_nodes(gltf, hang, rig, anchor, tracks, times, animation=0, anchor_name=ANCHOR):
    """Put the part's nodes under the hang bone and their keys in the clip. Changes gltf in place.
    anchor: (move, turn). tracks: {node: [(move, turn, size) per time]} for the keyed nodes; every other node
    is written at rest with no keys. Returns the names of the nodes added."""
    hang_i = node_index(gltf, hang)
    if hang_i is None:
        raise XenoClipError(f"the clip has no bone called {hang} for the part to hang from")
    names = rig.nodes()
    if any(node_index(gltf, n) is not None for n in names):
        raise XenoClipError("the clip already holds the part's bones")
    for n, rows in tracks.items():
        if len(rows) != len(times):
            raise XenoClipError(f"{n} has {len(rows)} poses for {len(times)} frames")
    data = _buffer(gltf)
    nodes, first = gltf["nodes"], len(gltf["nodes"])
    index = {n: first + k for k, n in enumerate(names)}
    rest = {}
    for n in names:
        if rig.parent(n) is None:
            move, turn, size = anchor[0], anchor[1], np.ones(3)
        else:
            move, turn, size = rig.keys(rest, n)
        nodes.append({"name": anchor_name if rig.parent(n) is None else n, "translation": [float(v) for v in move],
                      "rotation": [float(v) for v in turn], "scale": [float(v) for v in size]})
    for n in names:
        p = rig.parent(n)
        owner = nodes[hang_i] if p is None else nodes[index[p]]
        owner.setdefault("children", []).append(index[n])

    def put(values, kind, minmax=False):
        while len(data) % 4:
            data.append(0)
        flat = [float(v) for row in values for v in (row if kind != "SCALAR" else [row])]
        start = len(data)
        data.extend(struct.pack("<%df" % len(flat), *flat))
        gltf["bufferViews"].append({"buffer": 0, "byteOffset": start, "byteLength": len(flat) * 4})
        acc = {"bufferView": len(gltf["bufferViews"]) - 1, "componentType": 5126, "count": len(values), "type": kind}
        if minmax:
            acc["min"], acc["max"] = [min(flat)], [max(flat)]
        gltf["accessors"].append(acc)
        return len(gltf["accessors"]) - 1

    anim = gltf["animations"][animation]
    if tracks:
        time_acc = put(list(times), "SCALAR", minmax=True)
        for n in names:
            if n not in tracks:
                continue
            rows = tracks[n]
            turns, last = [], None
            for _m, q, _s in rows:                       # the same turn has two signs: keep to one
                q = np.asarray(q, float)
                if last is not None and float(q @ last) < 0:
                    q = -q
                turns.append(q)
                last = q
            for path, values, kind in (("translation", [r[0] for r in rows], "VEC3"), ("rotation", turns, "VEC4"),
                                       ("scale", [r[2] for r in rows], "VEC3")):
                anim["samplers"].append({"input": time_acc, "output": put(values, kind), "interpolation": "LINEAR"})
                anim["channels"].append({"sampler": len(anim["samplers"]) - 1, "target": {"node": index[n], "path": path}})
            nodes[index[n]]["translation"] = [float(v) for v in rows[0][0]]      # the file's rest is its first frame
            nodes[index[n]]["rotation"] = [float(v) for v in turns[0]]
            nodes[index[n]]["scale"] = [float(v) for v in rows[0][2]]
    gltf["buffers"][0]["byteLength"] = len(data)
    gltf["buffers"][0]["uri"] = "data:application/octet-stream;base64," + base64.b64encode(bytes(data)).decode("ascii")
    return [nodes[index[n]]["name"] for n in names]


def add_to_file(path, hang, rig, pair_frame, tracks, times=None, anchor_name=ANCHOR):
    with open(path, encoding="utf-8") as fh:
        gltf = json.load(fh)
    anchor = rig.anchor_under(pair_frame, hang_frame(gltf, hang), next(n for n in rig.nodes() if rig.parent(n) is None))
    added = add_nodes(gltf, hang, rig, anchor, tracks, times if times is not None else clip_times(gltf), anchor_name=anchor_name)
    tmp = path + ".ssf_tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(gltf, fh)
    import os
    os.replace(tmp, path)
    return added
