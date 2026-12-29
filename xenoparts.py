"""Xeno parts (2.5.87): the library list and the saved placements. Pure Python, no bpy.

The library is in the add-on (xenoparts/): one .blend per cover or part and library.json naming them.
A placement is where he put a cover and a part on one species: kept per species and combination in a
file on his machine, outside the add-on so an update keeps it; the add-on may carry a starting set.
"""
import datetime
import json
import os

LIB_DIR = os.path.join(os.path.dirname(__file__), "xenoparts")
PLACEMENTS_ENV = "SSF_XENO_PLACEMENTS"
NONE = "NONE"
IDENTITY = [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0]
HIP_BONES = ("C_hips", "C_Hips", "C_hips1", "C_Hips1")
# different creatures that carry the same name in different families (2.5.97): their placements are kept
# apart by the family, or one would load the other's and saving one would replace the other's
SHARED_NAMES = ("Blob", "Glider")


def xeno_species(name, family):
    """The name a creature's placements are kept under."""
    family = family[:-4] if family.endswith("Race") else family
    return f"{name} ({family})" if name in SHARED_NAMES and family else name


# skeletons with no hip bone (his word, 12-29): the manta carries its pieces on a tail bone, the parasite
# (Heatleech) on the body bone that runs from C_body4 to C_body5, starting at its middle. Swimmers (his word, 12-29):
# between C_spine8 and C_spine9, on C_spine8.
OTHER_ANCHORS = ("C_tail4", "C_body4", "C_spine8")
MID_ANCHORS = {"C_body4": "C_body5", "C_spine8": "C_spine9"}      # start half way to this bone instead of at the anchor's own head


class XenoError(ValueError):
    """Something the user can fix; the text is for them."""


def load_library(folder=None):
    """The library list: {"pieces": [...], "tints": {...}}. Empty when the folder has none."""
    path = os.path.join(folder or LIB_DIR, "library.json")
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {"schema": 1, "pieces": [], "tints": {}, "default_hue_deg": 19.0}
    data.setdefault("pieces", [])
    data.setdefault("tints", {})
    return data


def pieces(lib, kind):
    return [p for p in lib["pieces"] if p.get("kind") == kind]


def piece(lib, key):
    return next((p for p in lib["pieces"] if p.get("key") == key), None)


def piece_file(lib_piece, folder=None):
    return os.path.join(folder or LIB_DIR, lib_piece["file"])


def tint_values(lib, name):
    """(hue, saturation, value) for a Hue Saturation node: 0.5 hue is no turn."""
    t = lib["tints"].get(name) or {}
    base = float(lib.get("default_hue_deg", 19.0))
    turn = (float(t.get("hue_deg", base)) - base) / 360.0
    return (0.5 + turn) % 1.0, float(t.get("chroma", 1.0)), float(t.get("light", 1.0))


# ---- placements ----

def placements_path(env=None):
    env = os.environ if env is None else env
    if env.get(PLACEMENTS_ENV):
        return env[PLACEMENTS_ENV]
    base = env.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "StellarSceneForge", "xeno_placements.json")


_saved = {"stamp": None, "by_species": {}}


def saved_groups(path=None):
    """{species: {"housing", "opening"}} for what he has saved himself (his file only, not the starting spots).
    Read again only when the file changes: the model list asks on every redraw."""
    path = path or placements_path()
    try:
        stamp = (path, os.path.getmtime(path))
    except OSError:
        stamp = (path, None)
    if stamp != _saved["stamp"]:
        found = {}
        if stamp[1] is not None:
            try:
                for rec in _read(path).values():
                    if not rec.get("proposed"):
                        found.setdefault(rec.get("species", ""), set()).add(rec.get("group", "housing"))
            except (OSError, ValueError, AttributeError):
                found = {}
        _saved.update(stamp=stamp, by_species=found)
    return _saved["by_species"]


# ---- the creature's own skin, to look at while placing (2.5.100) ----
# The game's skin pictures are the game's art: they are read from a folder on his PC, never shipped.
SKINS_ENV = "SSF_XENO_SKINS"
_skins = {"stamp": None, "map": {}}


def skins_dir(env=None):
    env = os.environ if env is None else env
    return env.get(SKINS_ENV) or os.path.join(os.path.dirname(placements_path(env)), "skins")


def skin_table(folder=None):
    """{material name as the model file has it, lower case: full path of its colour picture}, from skins.json."""
    folder = folder or skins_dir()
    index = os.path.join(folder, "skins.json")
    stamp = (index, os.path.getmtime(index) if os.path.isfile(index) else 0)
    if stamp != _skins["stamp"]:
        found = {}
        try:
            with open(index, encoding="utf-8") as fh:
                for name, picture in (json.load(fh).get("skins") or {}).items():
                    found[str(name).lower()] = os.path.join(folder, str(picture))
        except (OSError, ValueError, AttributeError):
            found = {}
        _skins.update(stamp=stamp, map=found)
    return _skins["map"]


def skin_base(material):
    """A material's name without the .001 Blender adds to a second one of the same name, in small letters."""
    name = material.lower()
    return name[:-4] if len(name) > 4 and name[-4] == "." and name[-3:].isdigit() else name


def skin_choices(material, table=None):
    """Every picture a material as Blender names it could mean, in the order of the game's own names. Blender
    cuts names at 63 letters, so two of the game's materials that differ only after that (Sirens _01 and _02)
    come in under one name, the second with .001."""
    table = skin_table() if table is None else table
    name = skin_base(material)
    if name in table:
        return [table[name]]
    if len(name) < 59:
        return []
    return [picture for full, picture in sorted(table.items()) if len(full) > 63 and full[:len(name)] == name]


def skin_for(material, table=None, nth=0):
    """The picture for a material as Blender names it; nth picks among materials whose cut names are the same."""
    found = skin_choices(material, table)
    return found[min(nth, len(found) - 1)] if found else ""


def gltf_mesh_materials(path):
    """{mesh name: [its materials' full names, one per material in the order its parts use them]} of a model
    file. Blender cuts a material's name at 63 letters or fewer, so the full name is read here."""
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return {}
    names = [m.get("name", "") for m in doc.get("materials", [])]
    out = {}
    for mesh in doc.get("meshes", []):
        used = []
        for part in mesh.get("primitives", []):
            index = part.get("material")
            name = names[index] if isinstance(index, int) and 0 <= index < len(names) else ""
            if name not in used:
                used.append(name)
        out.setdefault(mesh.get("name", ""), used)
    return out


def skin_rough(picture):
    """The shine picture that goes with a skin's colour picture (x_color.png -> x_rough.png), or "" when none."""
    if not picture.lower().endswith("_color.png"):
        return ""
    path = picture[:-len("_color.png")] + "_rough.png"
    return path if os.path.isfile(path) else ""


# ---- a species' own cover textures (2.5.104): made from the game's skin, so read from his PC, never shipped ----
COVERS_ENV = "SSF_XENO_COVERS"
COVER_MAPS = {"colour": "bake_color.png", "rough": "bake_rough.png", "normal": "bake_normal.png"}


def covers_dir(env=None):
    env = os.environ if env is None else env
    return env.get(COVERS_ENV) or os.path.join(os.path.dirname(placements_path(env)), "covers")


def cover_maps(species, cover, folder=None):
    """{"colour" / "rough" / "normal": picture path} for the maps this species has for this cover; {} when none."""
    where = os.path.join(folder or covers_dir(), species.replace(" ", "_"), cover)
    found = {kind: os.path.join(where, name) for kind, name in COVER_MAPS.items()}
    return {kind: path for kind, path in found.items() if os.path.isfile(path)}


_everything = {"stamp": None, "all": {}, "looked": 0.0, "gen": 0}
LOOK_EVERY = 1.0      # seconds between looks at the files: the lists ask for every creature on every redraw (2.5.99)


def forget_placements():
    """Look at the files again on the next ask (after a save)."""
    _everything["looked"] = 0.0


def all_placements():
    """His saves over the add-on's suggestions, read again only when either file changes."""
    import time
    now = time.monotonic()
    if _everything["stamp"] is not None and now - _everything["looked"] < LOOK_EVERY:
        return _everything["all"]
    _everything["looked"] = now
    files = (placements_path(), shipped_path())
    stamp = tuple((f, os.path.getmtime(f) if os.path.isfile(f) else 0) for f in files)
    if stamp != _everything["stamp"]:
        try:
            found = load_placements()
        except (XenoError, OSError, ValueError):
            found = {}
        _everything.update(stamp=stamp, all=found, gen=_everything["gen"] + 1)
    return _everything["all"]


def placements_gen():
    """A number that changes whenever the placements are read afresh, for callers that keep their own answers."""
    all_placements()
    return _everything["gen"]


def status_of(species, placements=None):
    """{"housing": how, "opening": how} for a species: "saved" (his own, done), "suggested" (worked out from his
    other placements, waiting for him to approve or change), or "" (nothing to load)."""
    placements = all_placements() if placements is None else placements
    out = {}
    for group in GROUPS:
        rec, how = find(placements, species, group)
        if how == "proposed":
            how = "suggested" if (group == "opening" or rec.get("cover", NONE) != NONE) else ""
        out[group] = how
    return out


def placed_mark(status):
    """The words the model list shows after a creature's name (2.5.97): done, to approve, or what is which."""
    cover, y = status.get("housing", ""), status.get("opening", "")
    if cover == y:
        return {"saved": "done", "suggested": "to approve", "": "not placed"}[cover]
    word = {"saved": "done", "suggested": "to approve", "": "not placed"}
    return f"cover {word[cover]}, Y {word[y]}"


def shipped_path(folder=None):
    return os.path.join(folder or LIB_DIR, "placements.json")


def _read(path):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as err:
        raise XenoError(f"the placements file cannot be read ({path}): {err}")
    got = data.get("placements", {}) if isinstance(data, dict) else {}
    return got if isinstance(got, dict) else {}


GROUPS = ("housing", "opening")      # a cover that houses a part, with its part; and an opening with no part (the Y mound)


def group_of(lib, cover):
    """Which of a species' two placements a cover belongs to. His ruling 12-28: "All of the covers EXCEPT for
    the 'Y' mound house a part. Every species will get one cover/part combination placement AND one 'Y' cover
    placement." No cover (a part alone) counts as housing."""
    if not cover or cover == NONE:
        return "housing"
    return (piece(lib, cover) or {}).get("group") or "housing"


def key_of(species, group):
    return "|".join((species or "?", group))


def _rank(r):
    return (not r.get("proposed"), r.get("cover", NONE) != NONE, r.get("saved", ""))


def _grouped(raw, lib):
    """Placements keyed species|group. Older files keyed species|cover|part: each record goes to its cover's
    group, his newest save winning; the species' general starting record serves as the housing one."""
    out = {}
    for r in raw.values():
        if not isinstance(r, dict) or not r.get("species"):
            continue
        group = r.get("group") or group_of(lib, r.get("cover"))
        new = key_of(r["species"], group)
        if new not in out or _rank(r) >= _rank(out[new]):
            out[new] = dict(r, group=group)
    return out


def load_placements(path=None, shipped=None, lib=None):
    """Every placement, keyed species|group: the add-on's starting set, then his own over it."""
    lib = lib or load_library()
    out = {}
    try:
        out.update(_grouped(_read(shipped or shipped_path()), lib))
    except XenoError:
        pass
    out.update(_grouped(_read(path or placements_path()), lib))
    return out


def find(placements, species, group):
    """(record, how) for one of a species' two placements: "saved" (his), "proposed" (a starting spot worked out
    for him to adjust), or (None, '')."""
    r = placements.get(key_of(species, group))
    if not r:
        return None, ""
    return r, ("proposed" if r.get("proposed") else "saved")


def record(species, cover, part, bone, pair, cover_local, part_local, *, group="housing", fit=False, tint="default",
           readable=None, sources=None, fit_file="", now=None):
    """One placement. pair: the pair's place in the hip bone's frame; the other two: each piece's
    place in the pair's frame. All 16 numbers, row by row."""
    for name, m in (("pair", pair), ("cover", cover_local), ("part", part_local)):
        if len(m) != 16:
            raise XenoError(f"the {name} placement is not 16 numbers")
    return {
        "species": species, "group": group, "cover": cover or NONE, "part": part or NONE, "bone": bone,
        "pair": [round(float(v), 6) for v in pair],
        "cover_local": [round(float(v), 6) for v in cover_local],
        "part_local": [round(float(v), 6) for v in part_local],
        "fit_edge": bool(fit), "fit_file": fit_file, "tint": tint,
        "readable": readable or {}, "sources": sources or {},
        "saved": (now or datetime.datetime.now()).strftime("%Y-%m-%d %H:%M:%S"),
    }


def save_placement(rec, path=None, lib=None):
    """Write one placement into his file: the species' one for that group, replacing the last. It names the cover
    and part chosen, so it is also the species' choice. The file is written whole."""
    path = path or placements_path()
    raw = _read(path)
    current = _grouped(raw, lib or load_library())
    if len(current) < len(raw):      # an older file kept one per cover and part: keep it whole beside the new one
        import shutil
        keep = os.path.splitext(path)[0] + "_before_two_groups.json"
        if not os.path.exists(keep):
            shutil.copyfile(path, keep)
    current[key_of(rec["species"], rec["group"])] = rec
    os.makedirs(os.path.dirname(path), exist_ok=True)
    text = json.dumps({"schema": 2, "placements": current}, indent=1, ensure_ascii=False) + "\n"
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.replace(tmp, path)
    forget_placements()
    return path


def fit_path(species, cover, path=None):
    """Where a cover's fitted shape for a species is kept, beside the placements file."""
    safe = "".join(c if c.isalnum() else "_" for c in f"{species}__{cover}")
    return os.path.join(os.path.dirname(path or placements_path()), "xeno_fits", safe + ".json")


def save_fit(species, cover, points, path=None):
    out = fit_path(species, cover, path)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    data = {"schema": 1, "species": species, "cover": cover, "space": "cover rig", "meshes": points}
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(data, separators=(",", ":")) + "\n")
    os.replace(tmp, out)
    return out
