"""Read a pack's clip so it can be shown on a rig in Blender (2.5.80). Pure Python, no bpy.

His words (12-23): "import an animation from the pack that way the skeleton, mesh and animation data
are in blender. Then I could add a new actor and create a new animation export", and a scene made of
the imported one and the new one "without duplicating animations".

What a clip is (read in the files, 12-23):
  * Gergel Ebanex 1.3.2 (written by SAF with fastgltf): a gzipped .glb, 204 nodes with NO parents and
    no rest, no scene, no skin; one animation keying every node's translation and rotation.
  * Ours (Blender's exporter): an embedded .gltf with the node tree, Root carrying the Y-up turn.
  In both, a channel's value is the bone's transform in its game parent's frame, and the toolkit's
  rigs have the game's bone frames (gamepose.py: proven for the rest skeleton). So a clip goes onto
  a rig bone by bone, by name, and needs no node tree of its own.
"""
import base64
import gzip
import json
import math
import os
import struct
import zlib

ROOT = "Root"
WRAPPERS = ("HumanExportRoot",)        # above Root in a game skeleton; identity in the game files
PATHS = ("translation", "rotation", "scale")
_SIZE = {"SCALAR": 1, "VEC3": 3, "VEC4": 4}
_FLOAT = 5126
UP_TURN = (-math.sqrt(0.5), 0.0, 0.0, math.sqrt(0.5))   # rigbuild.UP_TURN: x, y, z, w


class ClipReadError(ValueError):
    """The clip cannot be read; the text is for him."""


def load(path):
    """(glTF dict, [buffer bytes]) of a .gltf or .glb, gzipped or not, as OSF reads them."""
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
        if raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
    except (OSError, EOFError, zlib.error) as err:
        raise ClipReadError(f"{os.path.basename(path)} does not open: {err}")
    try:
        if raw[:4] == b"glTF":
            size, kind = struct.unpack_from("<I4s", raw, 12)
            if kind != b"JSON":
                raise ClipReadError(f"{os.path.basename(path)} is not a glTF file this toolkit can read")
            gltf = json.loads(raw[20:20 + size])
            rest, blob = raw[20 + size:], b""
            if len(rest) >= 8:
                n, kind = struct.unpack_from("<I4s", rest, 0)
                if kind[:3] == b"BIN":
                    blob = rest[8:8 + n]
            buffers = [blob]
        else:
            gltf = json.loads(raw.decode("utf-8-sig"))
            buffers = []
            for b in gltf.get("buffers", []):
                uri = b.get("uri", "")
                if uri.startswith("data:"):
                    buffers.append(base64.b64decode(uri.split(",", 1)[1]))
                else:
                    with open(os.path.join(os.path.dirname(path), uri), "rb") as fh:
                        buffers.append(fh.read())
    except (ValueError, OSError, struct.error) as err:
        if isinstance(err, ClipReadError):
            raise
        raise ClipReadError(f"{os.path.basename(path)} does not read: {err}")
    if not isinstance(gltf, dict):
        raise ClipReadError(f"{os.path.basename(path)} is not a glTF file")
    return gltf, buffers


def _accessor(gltf, buffers, index):
    try:
        a = gltf["accessors"][index]
        if a.get("componentType") != _FLOAT or "sparse" in a:
            raise ClipReadError("its keys are stored in a way this toolkit does not read (not plain floats)")
        n = _SIZE[a["type"]]
        v = gltf["bufferViews"][a["bufferView"]]
        data = buffers[v.get("buffer", 0)]
        start = v.get("byteOffset", 0) + a.get("byteOffset", 0)
        stride = v.get("byteStride") or 4 * n
        count = a["count"]
        if stride == 4 * n:
            flat = struct.unpack_from(f"<{count * n}f", data, start)
        else:
            flat = tuple(x for k in range(count) for x in struct.unpack_from(f"<{n}f", data, start + k * stride))
    except (KeyError, IndexError, TypeError, struct.error) as err:
        raise ClipReadError(f"its key data does not read: {err}")
    return n, flat


class Track:
    """One bone's keys: {path: (times, values)} with values as tuples of 3 or 4 floats."""

    __slots__ = ("name", "keys")

    def __init__(self, name):
        self.name, self.keys = name, {}

    def times(self):
        """Every key time of the bone, once, in order."""
        out = set()
        for times, _values in self.keys.values():
            out.update(times)
        return sorted(out)

    def moves(self, tol=1e-6):
        return any(max(abs(a - b) for v in values for a, b in zip(v, values[0])) > tol
                   for _t, values in self.keys.values() if values)


class Clip:
    """A clip's first animation, by bone name. OSF plays only the first animation of a file."""

    def __init__(self, tracks, name="", generator=""):
        self.tracks, self.name, self.generator = tracks, name, generator

    @property
    def seconds(self):
        ends = [t[-1] for tr in self.tracks.values() for t, _v in tr.keys.values() if t]
        return max(ends) if ends else 0.0

    @property
    def start(self):
        starts = [t[0] for tr in self.tracks.values() for t, _v in tr.keys.values() if t]
        return min(starts) if starts else 0.0

    def rate(self):
        """Keys per second of the densest bone (24 for Gergel Ebanex, 30 for ours), 0 when unknown."""
        best = 0
        for tr in self.tracks.values():
            for times, _v in tr.keys.values():
                if len(times) > best and times[-1] > times[0]:
                    best, span = len(times), times[-1] - times[0]
        return round((best - 1) / span, 3) if best > 1 else 0.0

    def bones(self):
        return [n for n in self.tracks if n != ROOT and n not in WRAPPERS]

    def root_note(self):
        """"" when the clip leaves the actor's origin alone, else what it does with it."""
        for name in WRAPPERS + (ROOT,):
            tr = self.tracks.get(name)
            if tr is not None and tr.moves():
                return f"{name} moves in this clip; it is shown standing still at the actor's origin"
        return ""


def read(path):
    """The Clip of a file; raises ClipReadError."""
    gltf, buffers = load(path)
    return clip_of(gltf, buffers, os.path.basename(path))


def clip_of(gltf, buffers, label="the clip"):
    anims = gltf.get("animations") or []
    if not anims:
        raise ClipReadError(f"{label} has no animation in it")
    anim, nodes = anims[0], gltf.get("nodes") or []
    tracks, read_ = {}, {}

    def keys(index):
        if index not in read_:
            read_[index] = _accessor(gltf, buffers, index)
        return read_[index]

    try:
        for ch in anim.get("channels", []):
            target = ch.get("target", {})
            path, node = target.get("path"), target.get("node")
            if path not in PATHS or node is None:
                continue
            name = nodes[node].get("name") or ""
            if not name:
                continue
            s = anim["samplers"][ch["sampler"]]
            _n, times = keys(s["input"])
            n, flat = keys(s["output"])
            if s.get("interpolation", "LINEAR") == "CUBICSPLINE":
                # in-tangent, value, out-tangent per key: the values alone, joined by straight lines
                flat = tuple(x for k in range(len(times)) for x in flat[(3 * k + 1) * n:(3 * k + 2) * n])
            values = [flat[k * n:(k + 1) * n] for k in range(len(times))]
            if len(values) != len(times) or not times:
                continue
            tracks.setdefault(name, Track(name)).keys[path] = (list(times), values)
    except (KeyError, IndexError, TypeError) as err:
        raise ClipReadError(f"{label}'s animation does not read: {err}")
    if not tracks:
        raise ClipReadError(f"{label}'s animation keys no named bone")
    return Clip(tracks, str(anim.get("name") or ""), str((gltf.get("asset") or {}).get("generator") or ""))


# ---------------------------------------------------------------------------------------------
# Values between keys
# ---------------------------------------------------------------------------------------------

def _place(times, t):
    """(index of the key at or before t, share of the way to the next)."""
    if t <= times[0]:
        return 0, 0.0
    if t >= times[-1]:
        return len(times) - 1, 0.0
    lo, hi = 0, len(times) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if times[mid] <= t:
            lo = mid
        else:
            hi = mid
    span = times[hi] - times[lo]
    return lo, (t - times[lo]) / span if span > 0 else 0.0


def value_at(times, values, t, turn=False):
    """The value at t, on a straight line between keys; a rotation takes the short way round."""
    i, f = _place(times, t)
    a = values[i]
    if f <= 0.0:
        return tuple(a)
    b = values[i + 1]
    if not turn:
        return tuple(x + (y - x) * f for x, y in zip(a, b))
    dot = sum(x * y for x, y in zip(a, b))
    if dot < 0.0:
        b, dot = tuple(-y for y in b), -dot
    if dot > 0.9995:
        out = [x + (y - x) * f for x, y in zip(a, b)]
    else:
        angle = math.acos(min(1.0, dot))
        sa = math.sin(angle)
        wa, wb = math.sin((1.0 - f) * angle) / sa, math.sin(f * angle) / sa
        out = [x * wa + y * wb for x, y in zip(a, b)]
    n = math.sqrt(sum(x * x for x in out)) or 1.0
    return tuple(x / n for x in out)


def samples(track, rest=None):
    """[(time, translation or None, rotation xyzw or None, scale or None)] at every key time of the
    bone. A path the clip does not key is None (the rig's own rest stays)."""
    out = []
    for t in track.times():
        row = [t]
        for path in PATHS:
            if path in track.keys:
                times, values = track.keys[path]
                row.append(value_at(times, values, t, turn=(path == "rotation")))
            else:
                row.append(None)
        out.append(tuple(row))
    return out


def fit(clip, bone_names):
    """(bones of the clip the rig has, bones of the clip the rig lacks), case as the rig has it."""
    by_lower = {}
    for n in bone_names:
        by_lower.setdefault(n.lower(), n)
    have, lack = {}, []
    for n in clip.bones():
        if n in bone_names:
            have[n] = n
        elif n.lower() in by_lower:
            have[n] = by_lower[n.lower()]
        else:
            lack.append(n)
    return have, lack


def fit_share(clip, bone_names):
    """How much of the clip a rig can show: bones it has over the clip's moving bones (0 to 1)."""
    names = set(bone_names)
    lower = {n.lower() for n in names}
    moving = [n for n in clip.bones() if clip.tracks[n].moves()]
    if not moving:
        moving = clip.bones()
    if not moving:
        return 0.0
    return sum(1 for n in moving if n in names or n.lower() in lower) / len(moving)
