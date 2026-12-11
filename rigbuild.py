"""Build a skeleton-only glTF from a Starfield skeleton read out of a .nif.

Pure Python (no bpy). Input is the node tree Starfield Geometry Bridge's
MeshConverter.ImportNifAsJson returns for a skeleton .nif: each node has "name",
"matrix" (4x4, world space, Z up, metres), "scale" and "children".

Output matches how the bundled human template (templates/Human/Female/SFF Body.gltf,
a NifSkope glTF export) is laid out, so it imports and exports the same proven way:
- one node per bone, carrying the bone's LOCAL translation, rotation and scale,
  with the original game bone names (never Blender's .L/.R renaming);
- the top node is "Root" and carries the Z-up to Y-up turn (-90 degrees about X);
- the NIF's "HumanExportRoot" wrapper above "Root" is dropped (identity in the game files).
"""
import math

UP_TURN = [-math.sqrt(0.5), 0.0, 0.0, math.sqrt(0.5)]  # x, y, z, w: -90 degrees about X


class RigError(Exception):
    pass


def build_gltf(skeleton, scene_name="Skeleton"):
    """Return a glTF dict (nodes only) for the skeleton tree."""
    top = _find(skeleton, "Root") or skeleton
    nodes = []

    def add(node, parent_world):
        world = node["matrix"]
        index = len(nodes)
        entry = {"name": node["name"]}
        nodes.append(entry)
        if parent_world is None:
            entry["rotation"] = list(UP_TURN)
            entry["translation"] = [0.0, 0.0, 0.0]
        else:
            local = _mul(_inverse_rigid(parent_world), world)
            entry["translation"] = [local[0][3], local[1][3], local[2][3]]
            entry["rotation"] = _quat(local)
        scale = float(node.get("scale", 1.0) or 1.0)
        entry["scale"] = [scale, scale, scale]
        kids = [add(child, world) for child in node.get("children", [])]
        if kids:
            entry["children"] = kids
        return index

    add(top, None)
    names = [n["name"] for n in nodes]
    dupes = sorted({n for n in names if names.count(n) > 1})
    if dupes:
        raise RigError("bone names repeat: " + ", ".join(dupes[:10]))
    # A skin over every bone under Root makes Blender's glTF importer build one armature
    # (with no skin it imports empties). No mesh uses it and no bind matrices are needed:
    # the template is imported with guess_original_bind_pose off, so rest = node transforms.
    joints = list(range(1, len(nodes)))
    if not joints:
        raise RigError("the skeleton has no bones under Root")
    return {
        "asset": {"version": "2.0", "generator": "Stellar Scene Forge rigbuild"},
        "scene": 0,
        "scenes": [{"name": scene_name, "nodes": [0]}],
        "nodes": nodes,
        "skins": [{"joints": joints, "skeleton": joints[0]}],
    }


def merge_bones(main, extra, prefix):
    """Copy every bone whose name starts with prefix from extra into main, under the
    same-named parent. Bones main already has keep main's transforms. Returns the count added.
    """
    have = set(bone_names(main))
    added = 0

    def walk(node, parent_name):
        nonlocal added
        name = node.get("name", "")
        if name.startswith(prefix) and name not in have:
            parent = _find(main, parent_name)
            if parent is None:
                raise RigError(f"{name}: parent {parent_name} is not in the skeleton")
            parent.setdefault("children", []).append(_copy_tree(node))
            have.update(bone_names(node))
            added += len(bone_names(node))
            return
        for child in node.get("children", []):
            walk(child, name)
    walk(extra, None)
    return added


def _copy_tree(node):
    out = {k: v for k, v in node.items() if k != "children"}
    out["children"] = [_copy_tree(c) for c in node.get("children", [])]
    return out


def bone_names(skeleton):
    out = []

    def walk(node):
        out.append(node["name"])
        for child in node.get("children", []):
            walk(child)
    walk(skeleton)
    return out


def _find(node, name):
    if node.get("name") == name:
        return node
    for child in node.get("children", []):
        hit = _find(child, name)
        if hit:
            return hit
    return None


def _mul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]


def _inverse_rigid(m):
    """Inverse of a rotation plus translation (rotation part orthonormal)."""
    r = [[m[j][i] for j in range(3)] for i in range(3)]  # transpose
    t = [m[0][3], m[1][3], m[2][3]]
    out = [[r[i][0], r[i][1], r[i][2], -sum(r[i][k] * t[k] for k in range(3))] for i in range(3)]
    out.append([0.0, 0.0, 0.0, 1.0])
    return out


def _quat(m):
    """Unit quaternion [x, y, z, w] of the rotation part of m (columns normalised first)."""
    cols = []
    for j in range(3):
        length = math.sqrt(sum(m[i][j] ** 2 for i in range(3))) or 1.0
        cols.append([m[i][j] / length for i in range(3)])
    r = [[cols[j][i] for j in range(3)] for i in range(3)]
    trace = r[0][0] + r[1][1] + r[2][2]
    if trace > 0:
        s = math.sqrt(trace + 1.0) * 2
        w, x, y, z = 0.25 * s, (r[2][1] - r[1][2]) / s, (r[0][2] - r[2][0]) / s, (r[1][0] - r[0][1]) / s
    elif r[0][0] > r[1][1] and r[0][0] > r[2][2]:
        s = math.sqrt(1.0 + r[0][0] - r[1][1] - r[2][2]) * 2
        w, x, y, z = (r[2][1] - r[1][2]) / s, 0.25 * s, (r[0][1] + r[1][0]) / s, (r[0][2] + r[2][0]) / s
    elif r[1][1] > r[2][2]:
        s = math.sqrt(1.0 + r[1][1] - r[0][0] - r[2][2]) * 2
        w, x, y, z = (r[0][2] - r[2][0]) / s, (r[0][1] + r[1][0]) / s, 0.25 * s, (r[1][2] + r[2][1]) / s
    else:
        s = math.sqrt(1.0 + r[2][2] - r[0][0] - r[1][1]) * 2
        w, x, y, z = (r[1][0] - r[0][1]) / s, (r[0][2] + r[2][0]) / s, (r[1][2] + r[2][1]) / s, 0.25 * s
    norm = math.sqrt(x * x + y * y + z * z + w * w) or 1.0
    q = [x / norm, y / norm, z / norm, w / norm]
    if q[3] < 0:
        q = [-c for c in q]
    return q
