"""The clips a pack can use, for the Scene panel's clip pickers. Pure Python, no bpy.

Where clips are looked for (clip_folders): the pack's own "clips" folder beside the .osf.json,
and every folder the pack's scenes already list clips in. A clip is stored in the pack the way
OSF reads it: relative to the folder holding "OSF" (scenepack.clip_ref), e.g.
"OSF/FFA/clips/xenogrub_mate_f_1.gltf".

Which race a clip is for (race_of):
1. its own data: the clip's node names against each known race's template skeleton (the race
   whose template shares the most names, if at least MATCH_SHARE of the clip's nodes);
2. else its file name: "<race>_..._x" is that creature, "_f" / "_m" / "vco" is Human.
Which body a Human clip is for (body_from_name): its file name only ("vco" token: VCO, "m": male,
"f": female). The female, male and VCO skeletons share their node names, so the data cannot tell.
Its friendly name (display_name): the file name with the role tokens (f, m, x, vco) dropped and
the words capitalised: "heatleech_birth_f_1.gltf" is "Heatleech Birth 1".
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
    "Human": ("Human", "bone-names.json"),     # 2.5.86: a list of names; no human body is in the add-on
    "Xenogrub": ("LarvaA", "Grub.gltf"),
    "Heatleech": ("ParasiteA", "Heatleech.gltf"),
}
# 2.5.78: the other creature races are named like their templates folder; all its models' bones together
# tell a clip of any species on that skeleton.
RACE_TEMPLATES.update({n: (n,) for n, _ref in scenepack.KNOWN_RACES if n not in RACE_TEMPLATES})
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

    @property
    def body(self):
        return body_from_name(self.name) if self.race == "Human" else ""

    @property
    def title(self):
        return display_name(self.name)


def template_names(templates_dir):
    """{race: set of its template's node names}."""
    for race, parts in RACE_TEMPLATES.items():
        if race in _template_names:
            continue
        path, names = os.path.join(templates_dir, *parts), set()
        if path.endswith(".json"):
            try:
                with open(path, encoding="utf-8") as f:
                    names = {n for n in json.load(f) if isinstance(n, str)}
            except (OSError, ValueError):
                pass
            _template_names[race] = names - {""}
            continue
        files = [path] if path.endswith(".gltf") else [
            os.path.join(folder, n) for folder, _dirs, found in os.walk(path) for n in found if n.endswith(".gltf")]
        for file in files:
            try:
                with open(file, encoding="utf-8") as f:
                    names |= {n.get("name", "") for n in json.load(f).get("nodes", [])}
            except (OSError, ValueError):
                pass
        _template_names[race] = names - {""}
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


ROLE_TOKENS = {"f", "m", "x", "vco"}
BODIES = ("Female", "Male", "VCO")
WORDS = {"vco": "VCO", "osf": "OSF", "ff": "FF", "ffa": "FFA", "sif": "SIF"}


def _stem_tokens(filename):
    stem = os.path.splitext(os.path.basename(filename))[0]
    return [t for t in re.split(r"[_\-. ]+", stem) if t]


def body_from_name(filename):
    """"VCO", "Male", "Female" or "" from a clip's file name tokens."""
    tokens = {t.lower() for t in _stem_tokens(filename)}
    if "vco" in tokens:
        return "VCO"
    if "m" in tokens:
        return "Male"
    if "f" in tokens:
        return "Female"
    return ""


def display_name(filename):
    """A friendly name from a file name: role tokens dropped, words capitalised.

    "heatleech_birth_f_1.gltf" -> "Heatleech Birth 1"; "seed_drain_1_start_x.gltf" -> "Seed Drain 1 Start".
    A file name that is only role tokens keeps its stem.
    """
    tokens = _stem_tokens(filename)
    words = [t for t in tokens if t.lower() not in ROLE_TOKENS]
    if not words:
        return os.path.splitext(os.path.basename(filename))[0]
    def word(w):
        if w.lower() in WORDS:
            return WORDS[w.lower()]
        mixed = any(ch.isupper() for ch in w[1:]) and not w.isupper()
        return w if mixed else w.capitalize()
    return " ".join(word(w) for w in words)


def body_fits(info, body):
    """True when a clip suits a role's body choice ("" = any body). Clips whose name tells no body fit."""
    return not body or not info.body or info.body == body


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


def role_list(clips, race, body="", show_all=False):
    """[(ClipInfo, label, tooltip)] for a role's clip dropdown.

    Only this race's clips (that fit the body choice), then clips whose race is unknown; other
    races are left out unless show_all. A role with no known race (a custom race form) lists all.
    Labels are friendly names; a name that two listed clips share gets its file name added.
    """
    if not race:
        show_all = True
    mine = [c for c in clips if race and c.race == race and body_fits(c, body)]
    unknown = [c for c in clips if not c.race]
    other = [c for c in clips if c not in mine and c not in unknown] if show_all else []
    picked = mine + unknown + other

    def shown(c):
        text = c.title
        if c.body and c.body != "Female":
            text += f" ({c.body})"
        if c in unknown:
            text += "  (race unknown)"
        elif c in other:
            text += f"  ({c.race})"
        return text
    counts = {}
    for c in picked:   # two clips that would read the same get their file names added
        counts[shown(c)] = counts.get(shown(c), 0) + 1
    out = []
    for c in picked:
        text = shown(c)
        secs = f"{c.seconds:.2f} s" if c.seconds is not None else "length unknown"
        text += f"  \u00b7 {secs}"
        if counts[shown(c)] > 1:
            text += f"  \u00b7 {c.name}"
        out.append((c, text, tooltip(c)))
    return out


def tooltip(info):
    who = info.race or "race unknown"
    if info.body:
        who += f", {info.body.lower() if info.body != 'VCO' else 'VCO'}"
    return f"{info.name}  ({who})"


def label(info):
    secs = f"{info.seconds:.2f} s" if info.seconds is not None else "length unknown"
    race = info.race or "race unknown"
    return f"{info.name}  ({race}, {secs})"


def describe(ref, race, seconds):
    """The line under a picked clip: "Heatleech Birth 1: Human (female), 31.67 s"."""
    name = ref.replace("\\", "/").rsplit("/", 1)[-1]
    who = race or "race unknown"
    body = body_from_name(name) if race == "Human" else ""
    if body:
        who += f" ({body.lower() if body != 'VCO' else 'VCO'})"
    secs = f"{seconds:.2f} s" if seconds is not None else "length unknown"
    return f"{display_name(name)}: {who}, {secs}"


def cached_seconds(pack_path, ref):
    """The length if this clip was already read (no file reading: safe while drawing)."""
    hit = _cache.get(_key(scenepack.clip_file(pack_path, ref)))
    return hit[1][1] if hit else None


def cached_info(pack_path, ref):
    """(race, seconds, how) if this clip was already read, else None (no file reading)."""
    hit = _cache.get(_key(scenepack.clip_file(pack_path, ref)))
    return hit[1] if hit else None
