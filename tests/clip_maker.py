"""Small clips for the pack import tests: the same animation written the two ways packs hold them.
Pure Python."""
import base64
import gzip
import json
import math
import struct


def quat(axis, angle):
    s = math.sin(angle / 2.0)
    n = math.sqrt(sum(a * a for a in axis)) or 1.0
    return (axis[0] / n * s, axis[1] / n * s, axis[2] / n * s, math.cos(angle / 2.0))


def qmul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz)


def _pack(gltf_accessors, views, blob, values, kind):
    flat = [x for v in values for x in (v if isinstance(v, (tuple, list)) else (v,))]
    data = struct.pack(f"<{len(flat)}f", *flat)
    views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(data)})
    acc = {"bufferView": len(views) - 1, "componentType": 5126, "count": len(values), "type": kind}
    if kind == "SCALAR":
        acc["min"], acc["max"] = [min(flat)], [max(flat)]
    gltf_accessors.append(acc)
    blob += data
    return len(gltf_accessors) - 1


def animation(tracks, node_index, accessors, views, blob, name="Animation"):
    """tracks: {bone: {path: (times, values)}}; node_index: {bone: node}. Appends to the lists and blob."""
    channels, samplers = [], []
    for bone, paths in tracks.items():
        for path, (times, values) in paths.items():
            t = _pack(accessors, views, blob, list(times), "SCALAR")
            v = _pack(accessors, views, blob, list(values), "VEC4" if path == "rotation" else "VEC3")
            samplers.append({"input": t, "output": v, "interpolation": "LINEAR"})
            channels.append({"sampler": len(samplers) - 1, "target": {"node": node_index[bone], "path": path}})
    return {"name": name, "channels": channels, "samplers": samplers}


def flat_glb(tracks, extra=("HumanExportRoot", "Root"), zipped=True):
    """The way SAF writes a clip: nodes with names only, no parents, binary .glb, gzipped."""
    names = list(extra) + [n for n in tracks if n not in extra]
    accessors, views, blob = [], [], bytearray()
    all_tracks = dict(tracks)
    for n in extra:
        all_tracks.setdefault(n, {"translation": ((0.0, 1.0), ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0))),
                                  "rotation": ((0.0, 1.0), ((0.0, 0.0, 0.0, 1.0), (0.0, 0.0, 0.0, 1.0)))})
    anim = animation(all_tracks, {n: i for i, n in enumerate(names)}, accessors, views, blob)
    gltf = {"asset": {"generator": "fastgltf", "version": "2.0"}, "nodes": [{"name": n} for n in names],
            "animations": [anim], "accessors": accessors, "bufferViews": views,
            "buffers": [{"byteLength": len(blob)}], "extensions": {}}
    text = json.dumps(gltf).encode("utf-8")
    text += b" " * (-len(text) % 4)
    body = bytes(blob) + b"\0" * (-len(blob) % 4)
    raw = (struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(text) + 8 + len(body))
           + struct.pack("<I4s", len(text), b"JSON") + text + struct.pack("<I4s", len(body), b"BIN\0") + body)
    return gzip.compress(raw) if zipped else raw


def on_skeleton(skeleton, tracks, name="oracle"):
    """A copy of a skeleton glTF (as loaded) with the animation added in a second buffer: what Blender's
    own importer reads, for comparing against."""
    out = json.loads(json.dumps(skeleton))
    index = {n.get("name"): i for i, n in enumerate(out["nodes"])}
    accessors, views, blob = [], [], bytearray()
    anim = animation({b: p for b, p in tracks.items() if b in index}, index, accessors, views, blob, name)
    a0, v0, b0 = len(out.setdefault("accessors", [])), len(out.setdefault("bufferViews", [])), len(out.setdefault("buffers", []))
    for v in views:
        v["buffer"] = b0
    for a in accessors:
        a["bufferView"] += v0
    for s in anim["samplers"]:
        s["input"] += a0
        s["output"] += a0
    out["accessors"] += accessors
    out["bufferViews"] += views
    out["buffers"].append({"byteLength": len(blob),
                           "uri": "data:application/octet-stream;base64," + base64.b64encode(bytes(blob)).decode("ascii")})
    out["animations"] = [anim]
    return out
