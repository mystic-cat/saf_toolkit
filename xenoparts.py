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


def load_placements(path=None, shipped=None):
    """Every placement: the add-on's starting set, then his own over it."""
    out = {}
    try:
        out.update(_read(shipped or shipped_path()))
    except XenoError:
        pass
    out.update(_read(path or placements_path()))
    return out


def key_of(species, cover, part):
    return "|".join((species or "?", cover or NONE, part or NONE))


def family_of(lib, cover):
    """A cover's kind: "sheath" (it holds the part along the belly) or "mound" (an opening the part comes
    out of). Covers of one kind share a placement on a species; the two kinds never borrow each other's."""
    return (piece(lib, cover) or {}).get("family", "") if cover and cover != NONE else ""


def find(placements, species, cover, part, lib=None):
    """(record, how exact) for a species: this cover and part; else this cover; else a cover of the same
    kind (2.5.89: a sheath and a mound sit and turn differently, so each kind has its own); else this
    part with no cover; else the species' general starting place; else whatever it has, as a start only.
    (None, '') when the species has none."""
    exact = placements.get(key_of(species, cover, part))
    if exact:
        return exact, "exact"
    mine = [r for r in placements.values() if isinstance(r, dict) and r.get("species") == species]
    mine.sort(key=lambda r: (not r.get("proposed"), r.get("saved", "")), reverse=True)
    has_cover = bool(cover) and cover != NONE
    if has_cover:
        for r in mine:
            if r.get("cover") == cover:
                return r, "cover"
        kind = family_of(lib, cover) if lib else ""
        if kind:
            for r in mine:
                if family_of(lib, r.get("cover")) == kind:
                    return r, "kind"
    elif part and part != NONE:
        for r in mine:
            if r.get("part") == part and r.get("cover", NONE) == NONE:
                return r, "part"
    for r in mine:
        if r.get("cover", NONE) == NONE:
            return r, "species"
    return (mine[0], "other") if mine else (None, "")


def record(species, cover, part, bone, pair, cover_local, part_local, *, fit=False, tint="default",
           readable=None, sources=None, fit_file="", now=None):
    """One placement. pair: the pair's place in the hip bone's frame; the other two: each piece's
    place in the pair's frame. All 16 numbers, row by row."""
    for name, m in (("pair", pair), ("cover", cover_local), ("part", part_local)):
        if len(m) != 16:
            raise XenoError(f"the {name} placement is not 16 numbers")
    return {
        "species": species, "cover": cover or NONE, "part": part or NONE, "bone": bone,
        "pair": [round(float(v), 6) for v in pair],
        "cover_local": [round(float(v), 6) for v in cover_local],
        "part_local": [round(float(v), 6) for v in part_local],
        "fit_edge": bool(fit), "fit_file": fit_file, "tint": tint,
        "readable": readable or {}, "sources": sources or {},
        "saved": (now or datetime.datetime.now()).strftime("%Y-%m-%d %H:%M:%S"),
    }


def save_placement(rec, path=None):
    """Write one placement into his file, keeping the others. The file is written whole."""
    path = path or placements_path()
    current = _read(path)
    current[key_of(rec["species"], rec["cover"], rec["part"])] = rec
    os.makedirs(os.path.dirname(path), exist_ok=True)
    text = json.dumps({"schema": 1, "placements": current}, indent=1, ensure_ascii=False) + "\n"
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.replace(tmp, path)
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
