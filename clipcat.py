"""The clips a pack can use, for the Scene panel's clip pickers. Pure Python, no bpy.

Where clips are looked for (clip_folders): the pack's own "clips" folder beside the .osf.json,
and every folder the pack's scenes already list clips in. A clip is stored in the pack the way
OSF reads it: relative to the folder holding "OSF" (scenepack.clip_ref), e.g.
"OSF/FFA/clips/xenogrub_mate_f_1.gltf".

Which race a clip is for (race_of):
1. its own data: the clip's node names against each known race's template skeleton (the race
   whose template shares the most names, if at least MATCH_SHARE of the clip's nodes);
2. else its file name: "<race>_..._x" is that creature, "_f" / "_m" / "vco" is Human.
Its length (seconds) is read from the same file, as Write Scene to Pack reads it
(contact.time_range: the first animation's last key). Both are cached by file and mtime.
"""
import json
import os
import re

try:
    from . import contact, scenepack
except ImportError:
    import contact
    import scenepack

# race (scenepack.KNOWN_RACES name) -> its template, under the add-on's templates folder
RACE_TEMPLATES = {
    "Human": ("Human", "Female", "SFF Body.gltf"),
    "Xenogrub": ("LarvaA", "Grub.gltf"),
    "Heatleech": ("ParasiteA", "Heatleech.gltf"),
}
MATCH_SHARE = 0.6
_cache = {}            # file -> (mtime, info)
_template_names = {}   # race -> set of node names


class ClipInfo:
    def __init__(self, ref, file, race="", seconds=None, how=""):
        self.ref = ref          # as the pack lists it
        self.file = file        # absolute path
        self.race = race        # "" when unknown
        self.seconds = seconds  # None when unreadable
        self.how = how          # "data", "name" or ""

    @property
    def name(self):
        return self.ref.rsplit("/", 1)[-1]


def template_names(templates_dir):
    """{race: set of its template's node names}."""
    for race, parts in RACE_TEMPLATES.items():
        if race in _template_names:
            continue
        try:
            with open(os.path.join(templates_dir, *parts), encoding="utf-8") as f:
                _template_names[race] = {n.get("name", "") for n in json.load(f).get("nodes", [])} - {""}
        except (OSError, ValueError):
            _template_names[race] = set()
    return _template_names


def race_from_data(gltf, names_by_race):
    nodes = {n.get("name", "") for n in gltf.get("nodes", [])} - {""}
    if not nodes:
        return ""
    best, share = "", 0.0
    for race, names in names_by_race.items():
        if names:
            s = len(nodes & names) / len(nodes)
            if s > share:
                best, share = race, s
    return best if share >= MATCH_SHARE else ""


def race_from_name(filename):
    stem = os.path.splitext(os.path.basename(filename))[0].lower()
    tokens = re.split(r"[_\-. ]+", stem)
    creature = [r for r in RACE_TEMPLATES if r != "Human" and stem.startswith(r.lower())]
    if "x" in tokens and creature:
        return creature[0]
    if {"f", "m", "vco"} & set(tokens):
        return "Human"
    return ""


def _key(file):
    return os.path.normcase(os.path.normpath(os.path.abspath(file)))


def read_clip(file, templates_dir):
    """(race, seconds, how) for one clip file, cached by mtime."""
    file = _key(file)
    try:
        mtime = os.path.getmtime(file)
    except OSError:
        return "", None, ""
    hit = _cache.get(file)
    if hit and hit[0] == mtime:
        return hit[1]
    race, seconds, how = "", None, ""
    try:
        with open(file, encoding="utf-8") as f:
            gltf = json.load(f)
        race = race_from_data(gltf, template_names(templates_dir))
        how = "data" if race else ""
        try:
            seconds = contact.time_range(gltf)[1]
        except Exception:  # noqa: BLE001  (a clip without a readable animation)
            seconds = None
    except (OSError, ValueError):
        pass
    if not race:
        race = race_from_name(file)
        how = "name" if race else ""
    _cache[file] = (mtime, (race, seconds, how))
    return race, seconds, how


def clip_folders(pack_path, pack_data=None):
    """Absolute folders to look in: the pack's clips folder, then those its scenes use."""
    out = []
    own = os.path.join(os.path.dirname(os.path.abspath(pack_path)), "clips")
    if os.path.isdir(own):
        out.append(os.path.normpath(own))
    for ref in pack_refs(pack_data or {}):
        folder = os.path.normpath(os.path.dirname(scenepack.clip_file(pack_path, ref)))
        if folder not in out and os.path.isdir(folder):
            out.append(folder)
    return out


def pack_refs(pack_data):
    """Every clip path the pack's scenes list (stages and graph nodes)."""
    refs = []

    def walk(o):
        if isinstance(o, dict):
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
        elif isinstance(o, str) and o.lower().endswith((".gltf", ".glb")) and o not in refs:
            refs.append(o)
    walk(pack_data.get("scenes", []))
    return refs


def list_clips(pack_path, pack_data, templates_dir):
    """[ClipInfo] for every .gltf/.glb in the clip folders that the pack can list, by name."""
    seen, out = set(), []
    for folder in clip_folders(pack_path, pack_data):
        for fn in sorted(os.listdir(folder)):
            if not fn.lower().endswith((".gltf", ".glb")):
                continue
            file = os.path.join(folder, fn)
            ref = scenepack.clip_ref(pack_path, file)
            if ref is None or ref in seen:
                continue
            seen.add(ref)
            race, seconds, how = read_clip(file, templates_dir)
            out.append(ClipInfo(ref, file, race, seconds, how))
    return out


def for_role(clips, race):
    """(clips for this race, the rest); unknown-race clips go with the rest."""
    mine = [c for c in clips if race and c.race == race]
    rest = [c for c in clips if c not in mine]
    return mine, rest


def label(info):
    secs = f"{info.seconds:.2f} s" if info.seconds is not None else "length unknown"
    race = info.race or "race unknown"
    return f"{info.name}  ({race}, {secs})"


def cached_seconds(pack_path, ref):
    """The length if this clip was already read (no file reading: safe while drawing)."""
    hit = _cache.get(_key(scenepack.clip_file(pack_path, ref)))
    return hit[1][1] if hit else None


def cached_info(pack_path, ref):
    """(race, seconds, how) if this clip was already read, else None (no file reading)."""
    hit = _cache.get(_key(scenepack.clip_file(pack_path, ref)))
    return hit[1] if hit else None
