"""The pose library: saved poses, one small JSON file per pose, in a folder outside every .blend
(remembered like the other folders), so every .blend file sees the same poses.

A pose is stored for one rig kind: the body or creature it was saved from plus a short
fingerprint of its bone names. It is listed only for a rig of the same kind. Each bone keeps
the local transform (matrix_basis) that shows the pose as the viewport showed it when saved
(IK Legs and Arms included), so applying it on the same kind of rig puts every bone back.

Pure Python (no bpy), unit tested without Blender.
"""
import hashlib
import json
import os
import re
import time

SCHEMA = 1
SUFFIX = ".sfpose.json"
# Where poses go when no folder has been picked yet: his work folder when it exists, else
# the add-on's own folder under LOCALAPPDATA.
WORK_POSES = r"D:\Dev\Starfield\work\animation\Poses"


class PoseError(Exception):
    """The pose cannot be saved or read; the text is for him."""


def default_folder(env=None):
    env = os.environ if env is None else env
    if os.path.isdir(os.path.dirname(WORK_POSES)):
        return WORK_POSES
    base = env.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "StellarSceneForge", "poses")


def rig_label(race_stamp, body):
    """A friendly name for the rig kind: 'VCO Female' for a VCO body (its version dropped),
    else the race without 'Race' ('LarvaA', 'ParasiteA', 'Human')."""
    body = (body or "").strip()
    if body:
        words = body.split()
        while len(words) > 1 and re.fullmatch(r"v?\d[\w.\-]*", words[-1]):
            words.pop()
        return " ".join(words)
    race = (race_stamp or "").strip()
    if race.endswith("Race"):
        race = race[:-4]
    return race or "Rig"


def signature(bone_names):
    """Eight hex digits from the rig's bone names (order does not matter)."""
    text = "\n".join(sorted(bone_names))
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:8]


def slug(text):
    """A file-safe form of a name. 2.5.82 (review): a name with letters outside A to Z (Japanese, Cyrillic,
    accents) also gets six hex digits of its own, or every such pose shared the file "pose"."""
    text = (text or "").strip()
    s = re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_").lower()
    if any(c.isalnum() and not c.isascii() for c in text):
        mark = hashlib.sha1(text.lower().encode("utf-8")).hexdigest()[:6]
        return f"{s}_{mark}" if s else f"pose_{mark}"
    return s or "pose"


def kind_id(label, sig):
    return f"{slug(label)}-{sig}"


def file_name(kind, name):
    return f"{kind}__{slug(name)}{SUFFIX}"


def save(folder, kind, label, name, bones, overwrite=False, source=""):
    """Write a pose. bones: {bone name: 4x4 rows}. Returns the path."""
    name = (name or "").strip()
    if not name:
        raise PoseError("Type a name for the pose.")
    if not bones:
        raise PoseError("The rig has no bones to save.")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, file_name(kind, name))
    if os.path.exists(path) and not overwrite:
        raise PoseError(f"A pose named '{name}' is already saved for {label}; tick Replace or pick another name.")
    data = {"schema": SCHEMA, "name": name, "kind": kind, "rig": label,
            "saved": time.strftime("%Y-%m-%d %H:%M:%S"), "source": source,
            "bones": {b: [[float(v) for v in row] for row in m] for b, m in bones.items()}}
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1)
    os.replace(tmp, path)
    return path


def load(path):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as err:
        raise PoseError(f"Cannot read the pose file {os.path.basename(path)}: {err}")
    if not isinstance(data, dict) or data.get("schema") != SCHEMA or not isinstance(data.get("bones"), dict):
        raise PoseError(f"{os.path.basename(path)} is not a Scene Forge pose.")
    for b, m in data["bones"].items():
        if not (isinstance(m, list) and len(m) == 4 and all(isinstance(r, list) and len(r) == 4 for r in m)):
            raise PoseError(f"{os.path.basename(path)}: bone {b} is not a 4x4 transform.")
    return data


_cache = {}   # path -> (mtime, header)


def _header(path):
    mtime = os.path.getmtime(path)
    got = _cache.get(path)
    if got and got[0] == mtime:
        return got[1]
    try:
        data = load(path)
        head = {"name": data.get("name", ""), "kind": data.get("kind", ""), "rig": data.get("rig", ""),
                "saved": data.get("saved", ""), "bones": len(data["bones"])}
    except PoseError:
        head = None
    _cache[path] = (mtime, head)
    return head


def list_poses(folder, kind=None):
    """[(path, header)] of the poses in folder (for this kind only, if given), by name."""
    out = []
    try:
        names = os.listdir(folder)
    except OSError:
        return out
    for fn in names:
        if not fn.lower().endswith(SUFFIX):
            continue
        path = os.path.join(folder, fn)
        head = _header(path)
        if head is None or (kind is not None and head["kind"] != kind):
            continue
        out.append((path, head))
    out.sort(key=lambda x: x[1]["name"].lower())
    return out


def kinds_in(folder):
    """{kind: (label, count)} of every pose in folder (for the 'other rigs' line)."""
    out = {}
    for _path, head in list_poses(folder):
        label, n = out.get(head["kind"], (head["rig"], 0))
        out[head["kind"]] = (label, n + 1)
    return out
