"""Reference clip converter, kept for tests only (the add-on now switches the rig inside the .blend: rigswitch.py).

Converts a clip made on one human skeleton (e.g. the SFF Body template) to another (a VCO body).

Pure Python, no bpy. Clips bind to bones by name, and VCO keeps the game's bone names, so
the clip's tree stays as it is; what changes is each bone's rest pose and length.

For every bone the converted clip keeps the bone's world-space turn away from its rest:
    delta(t) = W_src(t) * inverse(Rest_src)          (world rotations, FK down the tree)
    W_dst(t) = delta(t) * Rest_dst
    local_dst(t) = inverse(W_dst(parent, t)) * W_dst(t)
so an arm raised 40 degrees is raised 40 degrees on the new body, even where the two
skeletons' rest poses differ (VCO's wrist twists and L_Arm/R_Arm helpers).
Translations take the target's rest (its bone lengths), plus any travel the source keys
away from its own rest (COM's movement, or a bone the author slid), in the parent's frame.
Bones the target does not have (SFF's toe bones, scene markers) are left as they are.
"""
import json
import math


class RetargetError(Exception):
    pass


def _qinv(q):
    return (-q[0], -q[1], -q[2], q[3])


def _qnorm(q):
    n = math.sqrt(sum(x * x for x in q)) or 1.0
    q = tuple(x / n for x in q)
    return q if q[3] >= 0 else tuple(-x for x in q)


def rest_pose(gltf):
    """{name: (translation, rotation, scale)} from a glTF's nodes."""
    out = {}
    for n in gltf.get("nodes", []):
        out[n.get("name", "")] = (tuple(n.get("translation", (0.0, 0.0, 0.0))),
                                  tuple(n.get("rotation", (0.0, 0.0, 0.0, 1.0))),
                                  tuple(n.get("scale", (1.0, 1.0, 1.0))))
    return out


def retarget(gltf, target_rest, contact_mod):
    """Convert the clip in place to the target rest pose. Returns a report dict.

    contact_mod: the contact module (accessor IO and quaternion maths).
    """
    C = contact_mod
    nodes = gltf.get("nodes") or []
    anims = gltf.get("animations") or []
    if not anims:
        raise RetargetError("the clip has no animation")
    names = [n.get("name", "") for n in nodes]
    roots = [i for i, n in enumerate(names) if n.lower() == "root"]
    if len(roots) != 1:
        raise RetargetError("the clip needs exactly one node named Root")
    shared = [i for i, n in enumerate(names) if n in target_rest and i != roots[0]]
    if len(shared) < 50:
        raise RetargetError(f"only {len(shared)} bones match the target; is this a human clip?")

    anim = anims[0]
    cache = {}
    tracks = C._tracks(gltf, anim, cache)
    times = sorted({t for tr in tracks.values() for t in tr[0]}) or [0.0]
    parent = C._parents(nodes)
    src_rest = rest_pose(gltf)

    # Top-down order from Root.
    order = []
    stack = [roots[0]]
    while stack:
        i = stack.pop()
        order.append(i)
        stack.extend(reversed(nodes[i].get("children", [])))

    def src_local(i, path, t):
        tr = tracks.get((i, path))
        if tr:
            return C._sample(tr[0], tr[1], tr[2], t, path)
        default = {"translation": (0.0, 0.0, 0.0), "rotation": (0.0, 0.0, 0.0, 1.0), "scale": (1.0, 1.0, 1.0)}[path]
        return tuple(nodes[i].get(path, default))

    shared_set = set(shared)

    def dst_rest(i):
        # Only shared bones take the target's rest; Root and the clip's own extras keep theirs
        # (the target rig's Root carries a Z-up turn the clip's Root does not).
        return target_rest[names[i]] if i in shared_set else src_rest[names[i]]

    # World rest rotations of both skeletons along the clip's tree.
    rest_w_src, rest_w_dst = {}, {}
    for i in order:
        p = parent.get(i)
        ps = rest_w_src.get(p, (0.0, 0.0, 0.0, 1.0))
        pd = rest_w_dst.get(p, (0.0, 0.0, 0.0, 1.0))
        rest_w_src[i] = C._qmul(ps, src_rest[names[i]][1])
        rest_w_dst[i] = C._qmul(pd, dst_rest(i)[1])

    new_rot = {i: [] for i in shared}
    new_tr = {i: [] for i in shared}
    for t in times:
        w_src, w_dst = {}, {}
        for i in order:
            p = parent.get(i)
            w_src[i] = C._qmul(w_src.get(p, (0.0, 0.0, 0.0, 1.0)), src_local(i, "rotation", t))
            if i in new_rot:
                delta = C._qmul(w_src[i], _qinv(rest_w_src[i]))
                w_dst[i] = C._qmul(delta, rest_w_dst[i])
                local = _qnorm(C._qmul(_qinv(w_dst.get(p, (0.0, 0.0, 0.0, 1.0))), w_dst[i]))
                new_rot[i].append(local)
                moved = tuple(a - b for a, b in zip(src_local(i, "translation", t), src_rest[names[i]][0]))
                new_tr[i].append(tuple(a + b for a, b in zip(dst_rest(i)[0], moved)))
            else:
                w_dst[i] = C._qmul(w_dst.get(p, (0.0, 0.0, 0.0, 1.0)), src_local(i, "rotation", t))

    times_acc = C.append_accessor(gltf, times, "SCALAR", cache)

    def write(i, path, values, kind):
        sampler = {"input": times_acc,
                   "output": C.append_accessor(gltf, values, kind, cache), "interpolation": "LINEAR"}
        anim["samplers"].append(sampler)
        index = len(anim["samplers"]) - 1
        for ch in anim["channels"]:
            if ch["target"]["node"] == i and ch["target"]["path"] == path:
                ch["sampler"] = index

    rest_changed = 0
    for i in shared:
        if (i, "rotation") in tracks:
            write(i, "rotation", new_rot[i], "VEC4")
        if (i, "translation") in tracks:
            write(i, "translation", new_tr[i], "VEC3")
        t_r, r_r, s_r = dst_rest(i)
        if any(abs(a - b) > 1e-6 for a, b in zip(t_r + r_r, src_rest[names[i]][0] + src_rest[names[i]][1])):
            rest_changed += 1
        nodes[i]["translation"] = list(t_r)
        nodes[i]["rotation"] = list(r_r)
        nodes[i]["scale"] = list(s_r)
    C._drop_unused_samplers(anim)
    C.compact(gltf, cache)
    C._flush(gltf, cache)
    return {"bones_converted": len(shared), "bones_with_new_rest": rest_changed,
            "bones_left": [names[i] for i in range(len(nodes)) if i not in shared_set and i != roots[0]],
            "frames": len(times)}


def retarget_file(src_path, dst_path, target_rig_gltf, contact_mod):
    """Read src_path, convert to the rest pose in target_rig_gltf, write dst_path."""
    with open(src_path, encoding="utf-8") as fh:
        gltf = json.load(fh)
    with open(target_rig_gltf, encoding="utf-8") as fh:
        target = rest_pose(json.load(fh))
    report = retarget(gltf, target, contact_mod)
    with open(dst_path, "w", encoding="utf-8") as fh:
        json.dump(gltf, fh, separators=(",", ":"))
    return report
