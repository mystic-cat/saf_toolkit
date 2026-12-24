"""Write made-up PoseCapture files for tests, from the human template's own skeleton.

They are NOT game data: the rest skeleton is read from your own SFF Body.gltf (SSF_USER_TEMPLATES/Human/Female)
(node transforms, turned back into the NIF's Z-up frame), a few bones are bent, and the result
is written in the plugin's format (format version 1) so the importer can be tested before a
real capture exists.

  python tools/make_sample_capture.py            writes tests/data/sample_pose.json and sample_take.json
"""
import json
import math
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE = os.path.join(os.environ.get("SSF_USER_TEMPLATES", ""), "Human", "Female", "SFF Body.gltf")   # your own copy; set SSF_USER_TEMPLATES
OUT = os.path.join(REPO, "tests", "data")

# The actor stands here in the made-up world, turned 30 degrees, so tests prove it drops out.
ACTOR_AT = [1520.0, -342.5, 12.25]
ACTOR_YAW = math.radians(30.0)
# Bends applied in each bone's own frame: name -> (axis, degrees).
BENDS = {
    "C_Spine": ("x", 12.0),
    "L_Thigh": ("x", -35.0),
    "L_Calf": ("x", 50.0),
    "R_Biceps": ("y", 25.0),
    "C_Head": ("z", 15.0),
}
HIPS_DROP = 0.18  # the hips sink this far (metres) like a crouch
WALK_STEP = 0.05  # in the take the actor walks this far forward (its own +Y) per frame


def _quat_matrix(x, y, z, w):
    return [
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w), 0.0],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w), 0.0],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y), 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ]


def _mul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]


def _trs(node):
    t = node.get("translation", [0, 0, 0])
    r = node.get("rotation", [0, 0, 0, 1])
    s = node.get("scale", [1, 1, 1])
    m = _quat_matrix(*r)
    for i in range(3):
        for j in range(3):
            m[i][j] *= s[j]
        m[i][3] = t[i]
    return m


def _axis_rot(axis, deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    if axis == "x":
        return [[1, 0, 0, 0], [0, c, -s, 0], [0, s, c, 0], [0, 0, 0, 1]]
    if axis == "y":
        return [[c, 0, s, 0], [0, 1, 0, 0], [-s, 0, c, 0], [0, 0, 0, 1]]
    return [[c, -s, 0, 0], [s, c, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]


def _inverse_rigid(m):
    r = [[m[j][i] for j in range(3)] for i in range(3)]
    t = [m[0][3], m[1][3], m[2][3]]
    out = [[r[i][0], r[i][1], r[i][2], -sum(r[i][k] * t[k] for k in range(3))] for i in range(3)]
    out.append([0.0, 0.0, 0.0, 1.0])
    return out


def _xf(m):
    return {"r": [round(m[i][j], 7) for i in range(3) for j in range(3)],
            "t": [round(m[i][3], 7) for i in range(3)], "s": 1.0}


def _flat(m):
    x = _xf(m)
    return x["r"] + x["t"] + [x["s"]]


def rest_tree(template=TEMPLATE):
    """[(name, parent index, local 4x4)] of every node in the template, top first, Z-up frame."""
    with open(template, "r", encoding="utf-8") as f:
        g = json.load(f)
    nodes = g["nodes"]
    parent = {}
    for i, n in enumerate(nodes):
        for c in n.get("children", []):
            parent[c] = i
    top = next(i for i, n in enumerate(nodes) if n.get("name") == "Root")
    out = []

    def walk(i, p):
        local = _trs(nodes[i])
        if p == -1:
            local = [[1.0 if a == b else 0.0 for b in range(4)] for a in range(4)]  # drop the Y-up turn
        me = len(out)
        out.append((nodes[i].get("name", f"node{i}"), p, local))
        for c in nodes[i].get("children", []):
            if "mesh" not in nodes[c]:
                walk(c, me)
    walk(top, -1)
    return out


def build(tree, amount=1.0, unit=1.0, walked=0.0):
    """Bones (name, parent, local, world) for the pose at `amount` of the bends, in game units.
    walked: how far (metres) the actor has walked forward along its own +Y."""
    actor = _mul([[1, 0, 0, ACTOR_AT[0]], [0, 1, 0, ACTOR_AT[1]], [0, 0, 1, ACTOR_AT[2]], [0, 0, 0, 1]],
                 _axis_rot("z", math.degrees(ACTOR_YAW)))
    actor = _mul(actor, [[1, 0, 0, 0], [0, 1, 0, walked * unit], [0, 0, 1, 0], [0, 0, 0, 1]])
    # Node 0 is the actor's 3D root (the plugin's data3D); the template's Root hangs under it.
    names = ["skeleton.nif"] + [n for n, _, _ in tree]
    parents = [-1] + [p + 1 for _, p, _ in tree]
    locals_ = [actor]
    for name, _, local in tree:
        m = [row[:] for row in local]
        for i in range(3):
            m[i][3] *= unit
        if name in BENDS:
            axis, deg = BENDS[name]
            m = _mul(m, _axis_rot(axis, deg * amount))
        if name == "C_Hips":
            m[2][3] -= HIPS_DROP * amount * unit
        locals_.append(m)
    worlds = []
    for i, m in enumerate(locals_):
        worlds.append(m if parents[i] < 0 else _mul(worlds[parents[i]], m))
    return names, parents, locals_, worlds


def capture(kind, name, frames=None, unit=1.0):
    tree = rest_tree()
    names, parents, locals_, worlds = build(tree, 1.0, unit)
    bones = []
    for i, n in enumerate(names):
        bones.append({"name": n, "parent": parents[i], "parentName": names[parents[i]] if parents[i] >= 0 else "",
                      "rigIndex": i - 1, "local": _xf(locals_[i]), "world": _xf(worlds[i])})
    cap = {
        "format": "PoseCapture", "formatVersion": 2, "plugin": "sample", "game": "1.16.244.0",
        "name": name, "kind": kind, "captured": "2026-12-13T00:00:00",
        "sample": "MADE UP for tests from the human template; not game data",
        "actor": {"formId": "00000014", "isPlayer": True, "race": "HumanRace", "raceFormId": "00000000",
                  "sex": "female", "refScale": 1.0, "rootWorldScale": 1.0},
        "convention": {"units": "game units", "r": "3x3 rotation, row-major, column vectors"},
        "rig": {"found": True, "boneCount": len(bones) - 1, "nodeEntries": len(bones) - 1},
        "bones": bones,
    }
    if frames:
        out = []
        for k in range(frames):
            amount = 0.5 + 0.5 * math.sin(2 * math.pi * k / frames)
            _, _, loc, wor = build(tree, amount, unit, walked=k * WALK_STEP)
            inv_root = _inverse_rigid(wor[0])
            out.append({"t": round(k / 30.0, 6), "root": _flat(wor[0]),
                        "world": [_flat(_mul(inv_root, m)) for m in wor]})
        cap.update({"frameCount": frames, "frameTime": 1 / 30.0, "stopReason": "time reached", "frames": out})
    return cap


def main():
    os.makedirs(OUT, exist_ok=True)
    for fname, cap in (("sample_pose.json", capture("pose", "sample_pose")),
                       ("sample_take.json", capture("take", "sample_take", frames=6))):
        path = os.path.join(OUT, fname)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(cap, f, separators=(",", ":"))
            f.write("\n")
        print("wrote", path, len(cap["bones"]), "bones", cap.get("frameCount", 0), "frames")
    return 0


if __name__ == "__main__":
    sys.exit(main())
