"""Turn the game's own human animations (.af in its archives) into PoseCapture files, so the Poses
window and Load Game Pose can put them on a rig.

  python tools/af_to_capture.py <out folder> <clip>[=name] ...     a clip is a path under
      meshes/actors/human/animations, e.g. furniture/bed/female/idle.af=bed_lie_loop_f
  python tools/af_to_capture.py --bed <out folder>                 her bed set
  python tools/af_to_capture.py --list <word>                      the archive's clips with that word

In the game's clips the Root bone itself walks (about 1 m to the bed), but OSF throws Root movement
away in an exported glTF. So the travel goes into the bones under Root and Root stays still. A clip
that travels TO a place (name=get_in..., or --end) keeps its LAST Root spot as the origin, every
other clip its first: the get-in, the lying loop and the get-up then share one spot, the bed's marker.

Nothing of the game is changed. Decoder ported from OSF's AFImport.cpp (research note
NATIVE-ANIMATIONS-RESEARCH-2026-12-18.md).
"""
import importlib.util
import json
import math
import os
import struct
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = r"C:\Program Files (x86)\Steam\steamapps\common\Starfield\Data"
ROOT = "meshes/actors/human/animations/"
RIG = "meshes/actors/human/characterassets/skeleton.rig"
GAME_FPS = 30.0
FPS = 24.0     # his Blender scenes: sampled here so every key lands on a whole frame
BED = "furniture/bed/female/"
BED_SET = (("leftenterfromstand", "bed_get_in_left_f", True), ("rightenterfromstand", "bed_get_in_right_f", True),
           ("idle", "bed_lie_loop_f", False), ("leftexittostand", "bed_get_up_left_f", False),
           ("rightexittostand", "bed_get_up_right_f", False))


def _ba2():
    spec = importlib.util.spec_from_file_location("sf_ba2", os.path.join(REPO, "ba2.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def qmul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz)


def qinv(q):
    return (-q[0], -q[1], -q[2], q[3])


def turn(q, v):
    return qmul(qmul(q, (*v, 0.0)), qinv(q))[:3]


def join(a, b):
    """Transform a then b under it; a transform is (translation, quaternion xyzw)."""
    return tuple(p + r for p, r in zip(a[0], turn(a[1], b[0]))), qmul(a[1], b[1])


def back(a):
    q = qinv(a[1])
    return tuple(-c for c in turn(q, a[0])), q


def read_rig(d):
    lo, hi = struct.unpack_from("<ff", d, 48)
    bones = []
    for i in range(struct.unpack_from("<H", d, 56)[0]):
        o = 80 + 96 * i
        w, x, y, z = struct.unpack_from("<4f", d, o)
        name = struct.unpack_from("<Q", d, o + 48)[0]
        bones.append((d[name:d.index(b"\0", name)].decode(), struct.unpack_from("<i", d, o + 56)[0],
                      (x, y, z, w), struct.unpack_from("<3f", d, o + 32)))
    return lo, hi, bones


def _signed7(b):
    return (b & 127) - 128 if (b & 127) >= 64 else b & 127


def read_af(d, rig):
    """(frames, {bone index: ([(frame, quaternion)], [(frame, translation)])}), bone-local."""
    lo, hi, bones = rig
    flags = d[36]
    count_size, key_size = 1 + ((flags >> 1) & 1), 1 + ((flags >> 2) & 1)
    _ver, n_bones, n_frames, n_atlas, fill, pre = struct.unpack_from("<hHHHHH", d, 40)
    i = 64

    def al(i, a):
        return (i + a - 1) // a * a
    if pre:
        n = struct.unpack_from("<I", d, i)[0]
        i += 4
        for _ in range(n):
            i = al(i, 2)
            c = struct.unpack_from("<H", d, i)[0]
            i = al(i + 2, 4) + 8 * c + 4 * n_frames
            i = al(i, 2) + 3 * c
    if fill:
        i = al(i, 4) + 4 * fill
    i = al(i, 4)
    atlas = d[i:i + n_atlas]
    i += n_atlas
    if sum(atlas) != n_bones:
        raise ValueError(f"bone table covers {sum(atlas)} of {n_bones} bones")

    def rd(i, n):
        i = al(i, n)
        return int.from_bytes(d[i:i + n], "little"), i + n
    half = math.sqrt(0.5)
    pos, out = 0, {}
    for j, run in enumerate(atlas):
        for _ in range(run):
            if j % 2:
                counts = []
                for _ in range(6):
                    v, i = rd(i, count_size)
                    counts.append(v)
                rc, rp, tc, tp, sc, pc = counts
                rk, tk = [], []
                for keys, n in ((rk, rc), (tk, tc), ([], sc + pc)):
                    for _ in range(n):
                        v, i = rd(i, key_size)
                        keys.append(v)
                rot_fine = [struct.unpack_from("<3b", d, i + 3 * k) for k in range(rc)]
                i += 3 * rc
                rot_coarse = []
                for _ in range(rp):
                    p = d[i:i + 4]
                    i += 4
                    rot_coarse += [p] * ((p[3] & 63) + 1)
                pos_fine = [struct.unpack_from("<3b", d, i + 3 * k) for k in range(tc)]
                i += 3 * tc
                pos_coarse = []
                for _ in range(tp):
                    i = al(i, 2)
                    p = struct.unpack_from("<3hH", d, i)
                    i += 8
                    pos_coarse += [p] * min(p[3], tc)
                if sc:
                    i = al(i, 2) + 2 * sc
                i += pc
                _name, _parent, rest_q, rest_t = bones[pos]
                quats, places = [], []
                for k, p, e in zip(rk, rot_coarse, rot_fine):
                    v = [half / 64 * _signed7(p[m]) + half / 16384 * e[m] * (8 if p[m] >> 7 else 1) for m in range(3)]
                    v.insert(p[3] >> 6, math.sqrt(max(0.0, 1 - sum(a * a for a in v))))
                    quats.append((k, qmul(rest_q, tuple(v))))
                for k, p, e in zip(tk, pos_coarse, pos_fine):
                    t = turn(rest_q, [p[m] * lo + e[m] * hi for m in range(3)])
                    places.append((k, tuple(rest_t[m] + t[m] for m in range(3))))
                out[pos] = (quats, places)
            pos += 1
    return n_frames, out


def at(keys, f, rest):
    if not keys:
        return rest
    if f <= keys[0][0]:
        return keys[0][1]
    for (a, x), (b, y) in zip(keys, keys[1:]):
        if a <= f <= b:
            u = (f - a) / (b - a) if b > a else 0.0
            if len(x) == 4 and sum(p * q for p, q in zip(x, y)) < 0:
                y = tuple(-q for q in y)
            r = tuple(p + (q - p) * u for p, q in zip(x, y))
            if len(x) == 4:
                n = math.sqrt(sum(p * p for p in r))
                r = tuple(p / n for p in r)
            return r
    return keys[-1][1]


def twist_x(q):
    """A turn's twist about X (swing and twist), in radians, -pi to pi."""
    a = 2 * math.atan2(q[0], q[3])
    return (a + math.pi) % (2 * math.pi) - math.pi


def euler_x(q):
    x, y, z, w = q
    return math.atan2(2 * (y * z + x * w), 1 - 2 * (x * x + y * y))


def twist_sources():
    """{twist bone: (the bone whose own turn it shares, share, how that turn is read)}: the shares
    Scene Forge's IK uses (ikrig.py)."""
    out = {}
    for s in "LR":
        for upper, shares, read in ((f"{s}_Biceps", (-0.73, -0.46), twist_x), (f"{s}_Thigh", (-0.90, -0.50), euler_x)):
            for end, share in zip(("_Twist", "_Twist1"), shares):
                out[upper + end] = (upper, share, read)
        for end, share in zip(("_Twist", "_Twist1", "_Twist2"), (0.28, 0.46, 0.84)):
            out[f"{s}_Wrist{end}"] = (f"{s}_Wrist", share, twist_x)
    return out


TWISTS = twist_sources()


def worlds(bones, tracks, f):
    """The pose on game frame f. The clips leave the twist bones at rest, as the game turns them
    itself while it plays; here they get their shares, or the shoulder and hip skin would cave in."""
    index = {b[0]: i for i, b in enumerate(bones)}
    out = []
    for i, (name, parent, q, t) in enumerate(bones):
        quats, places = tracks.get(i, ([], []))
        turned = at(quats, f, q)
        if name in TWISTS:
            source, share, read = TWISTS[name]
            k = index[source]
            own = qmul(qinv(bones[k][2]), at(tracks.get(k, ([], []))[0], f, bones[k][2]))
            if own[3] < 0:
                own = tuple(-c for c in own)
            a = share * read(own) / 2
            turned = qmul(q, (math.sin(a), 0.0, 0.0, math.cos(a)))
        local = (at(places, f, t), turned)
        out.append(local if parent < 0 else join(out[parent], local))
    return out


def flat(x):
    (tx, ty, tz), (x_, y, z, w) = x
    n = math.sqrt(x_ * x_ + y * y + z * z + w * w)
    x_, y, z, w = x_ / n, y / n, z / n, w / n
    return [round(v, 6) for v in (
        1 - 2 * (y * y + z * z), 2 * (x_ * y - z * w), 2 * (x_ * z + y * w),
        2 * (x_ * y + z * w), 1 - 2 * (x_ * x_ + z * z), 2 * (y * z - x_ * w),
        2 * (x_ * z - y * w), 2 * (y * z + x_ * w), 1 - 2 * (x_ * x_ + y * y), tx, ty, tz)] + [1]


def as_dict(x):
    v = flat(x)
    return {"r": v[:9], "t": v[9:12], "s": 1}


def convert(rig, data, name, source, to_end=False, single=None):
    """A PoseCapture dict: the whole clip, or one frame of it (single)."""
    bones = rig[2]
    n, tracks = read_af(data, rig)
    root = next(i for i, b in enumerate(bones) if b[0] == "Root")
    still = ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0))
    home = back(worlds(bones, tracks, n - 1 if to_end else 0)[root])

    def frame(f):
        w = [join(home, x) for x in worlds(bones, tracks, f)]
        w[root] = still
        return [still] + w
    first = frame(single or 0)
    parents = [-1] + [p + 1 for _n, p, _q, _t in bones]
    names = ["skeleton.nif"] + [b[0] for b in bones]
    cap = {"format": "PoseCapture", "formatVersion": 2, "name": name, "kind": "take" if single is None else "pose",
           "plugin": "af_to_capture", "source": source,
           "bones": [{"name": nm, "parent": p, "world": as_dict(w),
                      "local": as_dict(w if p < 0 else join(back(first[p]), w))}
                     for nm, p, w in zip(names, parents, first)]}
    if single is None:
        count = int(round((n - 1) / GAME_FPS * FPS)) + 1
        cap["frameCount"], cap["frameTime"] = count, 1 / FPS
        cap["frames"] = [{"t": f / FPS, "root": flat(still),
                          "world": [flat(x) for x in frame(min(n - 1, f * (n - 1) / max(1, count - 1)))]}
                         for f in range(count)]
    return cap


def main(argv):
    arc = _ba2().ArchiveSet([os.path.join(DATA, n) for n in sorted(os.listdir(DATA))
                           if n.startswith("Starfield - ") and n.endswith(".ba2")
                           and any(w in n for w in ("Animations", "Meshes", "Misc"))])
    if argv[:1] == ["--list"]:
        for a in arc.archives:
            for n in a.names():
                if n.endswith(".af") and ROOT in n and argv[1].lower() in n:
                    print(n.split(ROOT)[1])
        return
    rig = read_rig(arc.read(RIG))
    if argv[:1] == ["--bed"]:
        out = argv[1]
        jobs = [(BED + c + ".af", nm, end, None) for c, nm, end in BED_SET]
        jobs.append((BED + "idle.af", "bed_lie_f", False, 0))
    else:
        out, jobs = argv[0], []
        for a in argv[1:]:
            clip, _, nm = a.partition("=")
            nm = nm or os.path.splitext(clip)[0].replace("/", "_")
            jobs.append((clip, nm, "get_in" in nm, None))
    os.makedirs(out, exist_ok=True)
    for clip, nm, end, single in jobs:
        path = os.path.join(out, nm + ".json")
        if os.path.exists(path):
            old = json.load(open(path, encoding="utf-8"))
            if old.get("plugin") != "af_to_capture":
                sys.exit(f"{path} is a real capture; pick another name")
        cap = convert(rig, arc.read(ROOT + clip), nm, ROOT + clip, end, single)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(cap, fh, separators=(",", ":"))
        print(f"{nm}: {cap.get('frameCount', 1)} frame(s), {len(cap['bones'])} bones, {os.path.getsize(path) // 1024} KB")


if __name__ == "__main__":
    main(sys.argv[1:])
