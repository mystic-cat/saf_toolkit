"""Re-root a clip at a contact point, so actors of any scale meet there (pure Python, no bpy).

OSF puts an actor's origin at the scene anchor plus the role's offset (world metres, not
scaled) and plays the clip's bone transforms inside the actor's skeleton, which the actor's
scale shrinks. A creature clip whose body travels 50 cm from its origin to her chest
travels 30 cm at scale 0.6 and misses her. Re-rooted, the contact point (a bone's head,
e.g. the grub's mouth) sits at the creature's origin and the body moves around it; the
role's offset then puts that point on her, and the creature shrinks about it.

reroot(gltf, bone, at_time=None):
  at_time None: the point is held at the origin on every frame (best while it is latched).
  at_time t: the clip is shifted once by the point's position at time t (the point is
  exact at that moment; travel before and after keeps its shape).
Only the translation of Root's children changes; a channel is added where one is missing
(OSF reads keyed transforms, not a node's rest values).
"""
import base64
import bisect
import math
import struct

FLOAT = 5126
COMPONENTS = {"SCALAR": 1, "VEC3": 3, "VEC4": 4}
DATA_PREFIX = "data:application/octet-stream;base64,"


class ContactError(Exception):
    pass


# ---------------------------------------------------------------- accessors

def _buffer_bytes(gltf, cache):
    if "buf" not in cache:
        buffers = gltf.get("buffers") or []
        if len(buffers) != 1 or not buffers[0].get("uri", "").startswith("data:"):
            raise ContactError("the clip needs one embedded buffer (export as .gltf embedded)")
        cache["buf"] = bytearray(base64.b64decode(buffers[0]["uri"].split(",", 1)[1]))
    return cache["buf"]


def read_accessor(gltf, index, cache):
    acc = gltf["accessors"][index]
    if acc.get("componentType") != FLOAT:
        raise ContactError(f"accessor {index} is not float")
    n = COMPONENTS[acc["type"]]
    view = gltf["bufferViews"][acc["bufferView"]]
    buf = _buffer_bytes(gltf, cache)
    stride = view.get("byteStride") or 4 * n
    start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    out = []
    for i in range(acc["count"]):
        vals = struct.unpack_from("<%df" % n, buf, start + i * stride)
        out.append(vals[0] if n == 1 else tuple(vals))
    return out


def append_accessor(gltf, values, kind, cache):
    """Append float data as a new bufferView + accessor; returns the accessor index."""
    n = COMPONENTS[kind]
    buf = _buffer_bytes(gltf, cache)
    while len(buf) % 4:
        buf.append(0)
    offset = len(buf)
    flat = [v for item in values for v in (item if n > 1 else (item,))]
    buf.extend(struct.pack("<%df" % len(flat), *flat))
    gltf["bufferViews"].append({"buffer": 0, "byteOffset": offset, "byteLength": 4 * len(flat)})
    acc = {"bufferView": len(gltf["bufferViews"]) - 1, "componentType": FLOAT,
           "count": len(values), "type": kind}
    if kind == "SCALAR":
        acc["min"], acc["max"] = [min(values)], [max(values)]
    gltf["accessors"].append(acc)
    return len(gltf["accessors"]) - 1


def compact(gltf, cache):
    """Rebuild the buffer with only the accessors the file uses (dropping replaced keys)."""
    buf = _buffer_bytes(gltf, cache)
    used = set()
    for anim in gltf.get("animations") or []:
        for smp in anim.get("samplers", []):
            used.update((smp["input"], smp["output"]))
    for mesh in gltf.get("meshes") or []:
        for prim in mesh.get("primitives", []):
            used.update(prim.get("attributes", {}).values())
            if "indices" in prim:
                used.add(prim["indices"])
            for target in prim.get("targets", []):
                used.update(target.values())
    for skin in gltf.get("skins") or []:
        if "inverseBindMatrices" in skin:
            used.add(skin["inverseBindMatrices"])
    accessors = gltf.get("accessors") or []
    views = gltf.get("bufferViews") or []
    new_buf, new_views, new_accs, remap = bytearray(), [], [], {}
    for old in sorted(used):
        acc = dict(accessors[old])
        view = views[acc["bufferView"]]
        n = COMPONENTS.get(acc["type"])
        size = {5126: 4, 5125: 4, 5123: 2, 5121: 1, 5122: 2, 5120: 1}[acc["componentType"]]
        elem = (n or {"MAT4": 16, "MAT3": 9, "MAT2": 4, "VEC2": 2}[acc["type"]]) * size
        stride = view.get("byteStride") or elem
        start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
        data = b"".join(bytes(buf[start + i * stride:start + i * stride + elem]) for i in range(acc["count"]))
        while len(new_buf) % 4:
            new_buf.append(0)
        new_view = {"buffer": 0, "byteOffset": len(new_buf), "byteLength": len(data)}
        if "target" in view:
            new_view["target"] = view["target"]
        new_buf.extend(data)
        new_views.append(new_view)
        acc["bufferView"] = len(new_views) - 1
        acc.pop("byteOffset", None)
        new_accs.append(acc)
        remap[old] = len(new_accs) - 1
    for anim in gltf.get("animations") or []:
        for smp in anim.get("samplers", []):
            smp["input"], smp["output"] = remap[smp["input"]], remap[smp["output"]]
    for mesh in gltf.get("meshes") or []:
        for prim in mesh.get("primitives", []):
            prim["attributes"] = {k: remap[v] for k, v in prim.get("attributes", {}).items()}
            if "indices" in prim:
                prim["indices"] = remap[prim["indices"]]
            if "targets" in prim:
                prim["targets"] = [{k: remap[v] for k, v in t.items()} for t in prim["targets"]]
    for skin in gltf.get("skins") or []:
        if "inverseBindMatrices" in skin:
            skin["inverseBindMatrices"] = remap[skin["inverseBindMatrices"]]
    gltf["accessors"], gltf["bufferViews"] = new_accs, new_views
    cache["buf"] = new_buf


def _flush(gltf, cache):
    if "buf" in cache:
        buf = cache["buf"]
        gltf["buffers"][0]["uri"] = DATA_PREFIX + base64.b64encode(bytes(buf)).decode("ascii")
        gltf["buffers"][0]["byteLength"] = len(buf)


# ---------------------------------------------------------------- maths

def _qmul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
            aw * bw - ax * bx - ay * by - az * bz)


def _qrot(q, v):
    x, y, z, w = q
    vx, vy, vz = v
    # v + 2w(q x v) + 2 q x (q x v)
    cx, cy, cz = y * vz - z * vy, z * vx - x * vz, x * vy - y * vx
    cx2, cy2, cz2 = y * cz - z * cy, z * cx - x * cz, x * cy - y * cx
    return (vx + 2 * (w * cx + cx2), vy + 2 * (w * cy + cy2), vz + 2 * (w * cz + cz2))


def _slerp(a, b, f):
    dot = sum(x * y for x, y in zip(a, b))
    if dot < 0:
        b, dot = tuple(-x for x in b), -dot
    if dot > 0.9995:
        r = tuple(x + f * (y - x) for x, y in zip(a, b))
    else:
        th = math.acos(dot)
        s = math.sin(th)
        wa, wb = math.sin((1 - f) * th) / s, math.sin(f * th) / s
        r = tuple(wa * x + wb * y for x, y in zip(a, b))
    n = math.sqrt(sum(x * x for x in r)) or 1.0
    return tuple(x / n for x in r)


def _sample(times, values, interp, t, path):
    if len(times) == 1 or t <= times[0]:
        return values[0]
    if t >= times[-1]:
        return values[-1]
    i = bisect.bisect_right(times, t) - 1
    if interp == "STEP":
        return values[i]
    f = (t - times[i]) / (times[i + 1] - times[i])
    if path == "rotation":
        return _slerp(values[i], values[i + 1], f)
    return tuple(a + f * (b - a) for a, b in zip(values[i], values[i + 1]))


# ---------------------------------------------------------------- re-root

def _parents(nodes):
    parent = {}
    for i, n in enumerate(nodes):
        for c in n.get("children", []):
            parent[c] = i
    return parent


def _tracks(gltf, anim, cache):
    """{(node, path): (times, values, interp)} for the clip's first animation."""
    out = {}
    for ch in anim.get("channels", []):
        s = anim["samplers"][ch["sampler"]]
        if s.get("interpolation", "LINEAR") == "CUBICSPLINE":
            raise ContactError("cubic-spline keys are not supported (export with sampling)")
        out[(ch["target"]["node"], ch["target"]["path"])] = (
            read_accessor(gltf, s["input"], cache), read_accessor(gltf, s["output"], cache),
            s.get("interpolation", "LINEAR"))
    return out


def point_track(gltf, bone, root_index, times, tracks):
    """The bone head's position in Root's space at each time."""
    nodes = gltf["nodes"]
    names = [n.get("name", "") for n in nodes]
    if bone not in names:
        raise ContactError(f"contact bone '{bone}' is not in the clip")
    parent = _parents(nodes)
    chain = []
    i = names.index(bone)
    while i != root_index:
        chain.append(i)
        if i not in parent:
            raise ContactError(f"contact bone '{bone}' is not under {names[root_index]}")
        i = parent[i]
    chain.reverse()

    def local(i, path, t, default):
        tr = tracks.get((i, path))
        return _sample(tr[0], tr[1], tr[2], t, path) if tr else tuple(nodes[i].get(path, default))

    out = []
    for t in times:
        pos, rot, scl = (0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0), (1.0, 1.0, 1.0)
        for i in chain:
            lt = local(i, "translation", t, (0.0, 0.0, 0.0))
            lr = local(i, "rotation", t, (0.0, 0.0, 0.0, 1.0))
            ls = local(i, "scale", t, (1.0, 1.0, 1.0))
            moved = _qrot(rot, tuple(a * b for a, b in zip(scl, lt)))
            pos = tuple(a + b for a, b in zip(pos, moved))
            rot = _qmul(rot, lr)
            scl = tuple(a * b for a, b in zip(scl, ls))
        out.append(pos)
    return out


def mid_track(gltf, bones, root_index, times, tracks):
    """The point halfway between the bones' heads (one bone: its head) in Root's space."""
    if isinstance(bones, str):
        bones = (bones,)
    each = [point_track(gltf, b, root_index, times, tracks) for b in bones]
    return [tuple(sum(p[k] for p in pts) / len(pts) for k in range(3)) for pts in zip(*each)]


def reroot(gltf, bone, at_time=None):
    """Re-root the first animation at the bone's head, or halfway between several bones' heads
    (2.5.42: the grub's mouth is between L_Mouth1 and R_Mouth1). Returns a report dict."""
    nodes = gltf.get("nodes") or []
    anims = gltf.get("animations") or []
    if not anims:
        raise ContactError("the clip has no animation")
    roots = [i for i, n in enumerate(nodes) if n.get("name", "").lower() == "root"]
    if len(roots) != 1:
        raise ContactError("the clip needs exactly one node named Root")
    root = roots[0]
    anim = anims[0]
    cache = {}
    tracks = _tracks(gltf, anim, cache)
    if any(node == root for node, _p in tracks):
        raise ContactError("Root itself is keyed; key COM (or the top bone) instead")
    if nodes[root].get("rotation") or any(abs(s - 1) > 1e-6 for s in nodes[root].get("scale", (1, 1, 1))):
        raise ContactError("Root carries a rotation or scale; run the clip fix first")

    times = sorted({t for tr in tracks.values() for t in tr[0]}) or [0.0]
    if at_time is None:
        shift = [tuple(-c for c in p) for p in mid_track(gltf, bone, root, times, tracks)]
    else:
        p0 = mid_track(gltf, bone, root, [at_time], tracks)[0]
        shift = [tuple(-c for c in p0)] * len(times)

    children = nodes[root].get("children", [])
    times_acc = append_accessor(gltf, times, "SCALAR", cache)
    for child in children:
        tr = tracks.get((child, "translation"))
        base = [(_sample(tr[0], tr[1], tr[2], t, "translation") if tr else
                 tuple(nodes[child].get("translation", (0.0, 0.0, 0.0)))) for t in times]
        values = [tuple(a + b for a, b in zip(v, d)) for v, d in zip(base, shift)]
        sampler = {"input": times_acc,
                   "output": append_accessor(gltf, values, "VEC3", cache), "interpolation": "LINEAR"}
        anim["samplers"].append(sampler)
        index = len(anim["samplers"]) - 1
        for ch in anim["channels"]:
            if ch["target"]["node"] == child and ch["target"]["path"] == "translation":
                ch["sampler"] = index
                break
        else:
            anim["channels"].append({"sampler": index, "target": {"node": child, "path": "translation"}})
    _drop_unused_samplers(anim)
    compact(gltf, cache)
    _flush(gltf, cache)
    moved = [math.sqrt(sum(c * c for c in d)) for d in shift]
    return {"bone": bone if isinstance(bone, str) else " and ".join(bone), "mode": "every frame" if at_time is None else "at %.3f s" % at_time,
            "children_shifted": [nodes[c].get("name", "") for c in children],
            "shift_min": min(moved), "shift_max": max(moved)}


def _drop_unused_samplers(anim):
    used = sorted({c["sampler"] for c in anim["channels"]})
    remap = {old: new for new, old in enumerate(used)}
    anim["samplers"] = [anim["samplers"][i] for i in used]
    for c in anim["channels"]:
        c["sampler"] = remap[c["sampler"]]


def time_range(gltf):
    """(first, last) key time of the first animation."""
    cache = {}
    anim = (gltf.get("animations") or [{}])[0]
    ts = [t for s in anim.get("samplers", []) for t in read_accessor(gltf, s["input"], cache)]
    return (min(ts), max(ts)) if ts else (0.0, 0.0)


PIVOT_MARK = "ssf_pivot"            # asset.extras: {"bone", "offset"} written by Pivot at Contact Point (2.5.58)
KNOWN_POINTS = (("L_Mouth1", "R_Mouth1"),)   # contact points of clips exported before the mark


def pivot_info(gltf, points=KNOWN_POINTS, near=0.01):
    """{"bone", "offset" or None, "how"} when the clip was exported with Pivot at Contact Point, else None.

    2.5.58: the grub's clips were pivoted (its mouth at the clip's origin, the body below it) but
    the scene's xeno role had no offset, so the grub sat under the floor in game. Clips from 2.5.58
    carry a mark; older ones are found by a known contact point (the grub's mouth pair) sitting at
    the clip's origin on some frame."""
    mark = ((gltf.get("asset") or {}).get("extras") or {}).get(PIVOT_MARK)
    if isinstance(mark, dict):
        return {"bone": mark.get("bone", ""), "offset": mark.get("offset"), "how": "marked"}
    nodes = gltf.get("nodes") or []
    anims = gltf.get("animations") or []
    roots = [i for i, n in enumerate(nodes) if n.get("name", "").lower() == "root"]
    if not anims or len(roots) != 1:
        return None
    names = {n.get("name", "") for n in nodes}
    cache = {}
    tracks = _tracks(gltf, anims[0], cache)
    times = sorted({t for tr in tracks.values() for t in tr[0]}) or [0.0]
    for pair in points:
        if not all(b in names for b in pair):
            continue
        try:
            mids = mid_track(gltf, pair, roots[0], times, tracks)
        except (ContactError, KeyError, IndexError, ValueError):
            continue
        if min(math.sqrt(sum(c * c for c in m)) for m in mids) < near:
            return {"bone": " and ".join(pair), "offset": None, "how": "found"}
    return None


def top_bone(gltf):
    """The single node under Root (COM), or None."""
    nodes = gltf.get("nodes") or []
    names = [n.get("name", "") for n in nodes]
    if "Root" not in names:
        return None
    kids = nodes[names.index("Root")].get("children", [])
    return names[kids[0]] if len(kids) == 1 else None


def keyed(gltf, name):
    """True when the first animation has a translation channel on the named node."""
    nodes = gltf.get("nodes") or []
    idx = [i for i, n in enumerate(nodes) if n.get("name") == name]
    anim = (gltf.get("animations") or [{}])[0]
    return bool(idx) and any(c["target"].get("node") == idx[0] and c["target"].get("path") == "translation"
                             for c in anim.get("channels", []))


def hold_keys(gltf, names):
    """Key each named node's translation and rotation at its rest value over the clip, when the first
    animation has no channel at all for it (2.5.60: OSF gives MARS no slot for a joint the clip does not key, so
    an unkeyed COM on the leech could not follow her chest). Returns the names keyed."""
    nodes = gltf.get("nodes") or []
    anims = gltf.get("animations") or []
    if not anims:
        return []
    anim, cache, done = anims[0], {}, []
    t0, t1 = time_range(gltf)
    times = [t0, t1] if t1 > t0 else [t0]
    times_acc = None
    for name in names:
        idx = next((i for i, n in enumerate(nodes) if n.get("name") == name), None)
        if idx is None:
            continue
        if any(c["target"].get("node") == idx for c in anim["channels"]):
            continue    # keyed already: it has its slot (the grub's COM, moved by the pivot)
        added = False
        for path, rest, kind in (("translation", (0.0, 0.0, 0.0), "VEC3"), ("rotation", (0.0, 0.0, 0.0, 1.0), "VEC4")):
            if any(c["target"].get("node") == idx and c["target"].get("path") == path for c in anim["channels"]):
                continue
            if times_acc is None:
                times_acc = append_accessor(gltf, times, "SCALAR", cache)
            value = tuple(nodes[idx].get(path, rest))
            anim["samplers"].append({"input": times_acc, "interpolation": "LINEAR",
                                     "output": append_accessor(gltf, [value] * len(times), kind, cache)})
            anim["channels"].append({"sampler": len(anim["samplers"]) - 1, "target": {"node": idx, "path": path}})
            added = True
        if added:
            done.append(name)
    if done:
        _flush(gltf, cache)
    return done
