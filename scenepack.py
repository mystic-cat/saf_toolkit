"""Read one scene from an OSF pack file (.osf.json) and write it back, leaving the rest of
the file exactly as it was (pure Python, no bpy).

Scene fields used here, checked in OSF Animation 1.4.0's source (tag v1.4.0,
src/Registry/SceneRegistry.cpp):
  * scene: "id" (required), "name" (defaults to the id), "tags" (array of strings),
    "roles" (array), "stages" (array); other keys are kept as they are.
  * role: "name", "filters": { "race": string or array of "Plugin|0xID", "keyword", "gender" },
    "offset": { "x", "y", "z" metres, "heading" degrees } (ParseRole, ParseOffsetField);
    other keys are kept.
  * stage: { "clips": [one per role], "cue": [ { "at", "id" } ] }; other keys are kept.
  * OSF only loads files whose name ends in ".osf.json" (scan in SceneRegistry.cpp), so the
    backup written beside the pack ("<file>.bak-<time>") is never loaded as a pack.

Writing replaces only the text of the one scene object inside "scenes" (or adds one at the
end); every other byte of the file stays the same. The new scene text is written in the
pack's own layout: one key per line, roles one per line, everything else on one line.
"""

import datetime
import json
import os
import shutil

KNOWN_RACES = (
    ("Human", "Starfield.esm|0x0000347D"),
    ("Xenogrub", "Starfield.esm|0x0029A905"),
    ("Heatleech", "Starfield.esm|0x002AAD58"),
)
KNOWN_TAGS = ("ff", "social", "intimate", "furniture", "sleep", "birth", "nurse", "tame", "xeno", "vco",
              "sif.word.mate", "sif.word.sleep_mate", "sif.word.birth", "sif.word.birth_vco",
              "sif.word.nurse", "sif.word.tame", "sif.word.greet")
OFFSET_KEYS = ("x", "y", "z", "heading")
# Folders a pack must never be written into (the game's own Data folder).
GAME_MARKERS = ("steamapps/common/starfield", "/starfield/data/")


class PackError(ValueError):
    """A pack file that cannot be read or written safely."""


# ---------------------------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------------------------

def read_text(path):
    with open(path, "rb") as fh:
        raw = fh.read()
    if raw.startswith(b"\xef\xbb\xbf"):
        raise PackError(f"{os.path.basename(path)} starts with a byte-order mark; save it as plain UTF-8 first")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as err:
        raise PackError(f"{os.path.basename(path)} is not UTF-8 text: {err}")


def parse(text, name="the pack file"):
    try:
        data = json.loads(text)
    except ValueError as err:
        raise PackError(f"{name} does not parse as JSON ({err}); nothing was written")
    if not isinstance(data, dict) or not isinstance(data.get("scenes"), list):
        raise PackError(f"{name} has no \"scenes\" list")
    for i, s in enumerate(data["scenes"]):
        if not isinstance(s, dict) or not isinstance(s.get("id"), str):
            raise PackError(f"{name}: scene {i + 1} is not an object with an id")
    return data


def load_pack(path):
    """(text, data) of a pack file; raises PackError if it cannot be used."""
    if not os.path.isfile(path):
        raise PackError(f"no pack file at {path}")
    text = read_text(path)
    return text, parse(text, os.path.basename(path))


def scene_ids(data):
    return [s["id"] for s in data["scenes"]]


def get_scene(data, scene_id):
    for s in data["scenes"]:
        if s["id"] == scene_id:
            return s
    return None


# ---------------------------------------------------------------------------------------------
# Locating the scenes in the text
# ---------------------------------------------------------------------------------------------

def _skip_string(text, i):
    """i at an opening quote; returns the index after the closing quote."""
    i += 1
    while i < len(text):
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if c == '"':
            return i + 1
        i += 1
    raise PackError("a string in the pack file is not closed")


def _skip_ws(text, i):
    while i < len(text) and text[i] in " \t\r\n":
        i += 1
    return i


def _value_end(text, i):
    """i at the start of a JSON value; returns the index after it."""
    c = text[i]
    if c == '"':
        return _skip_string(text, i)
    if c in "{[":
        depth = 0
        while i < len(text):
            c = text[i]
            if c == '"':
                i = _skip_string(text, i)
                continue
            if c in "{[":
                depth += 1
            elif c in "}]":
                depth -= 1
                if depth == 0:
                    return i + 1
            i += 1
        raise PackError("a bracket in the pack file is not closed")
    j = i
    while j < len(text) and text[j] not in ",}] \t\r\n":
        j += 1
    return j


def scene_spans(text):
    """[(start, end)] text spans of each object in the top-level "scenes" array, and the span
    of the array itself as the last item: ([spans], (array_start, array_end))."""
    i = _skip_ws(text, 0)
    if i >= len(text) or text[i] != "{":
        raise PackError("the pack file is not a JSON object")
    i += 1
    while True:
        i = _skip_ws(text, i)
        if text[i] == "}":
            raise PackError("the pack file has no \"scenes\" list")
        key_end = _skip_string(text, i)
        key = json.loads(text[i:key_end])
        i = _skip_ws(text, key_end)
        if text[i] != ":":
            raise PackError("unexpected text after a key in the pack file")
        i = _skip_ws(text, i + 1)
        end = _value_end(text, i)
        if key == "scenes":
            if text[i] != "[":
                raise PackError("\"scenes\" is not a list")
            spans = []
            j = _skip_ws(text, i + 1)
            while text[j] != "]":
                vend = _value_end(text, j)
                spans.append((j, vend))
                j = _skip_ws(text, vend)
                if text[j] == ",":
                    j = _skip_ws(text, j + 1)
            return spans, (i, end)
        i = _skip_ws(text, end)
        if text[i] == ",":
            i += 1


# ---------------------------------------------------------------------------------------------
# Writing text in the pack's layout
# ---------------------------------------------------------------------------------------------

def inline(value):
    """One-line JSON in the pack's style: {"a": 1} -> { "a": 1 }; ["a", "b"] stays tight;
    a list holding objects gets spaces: [ { ... } ]."""
    if isinstance(value, dict):
        if not value:
            return "{}"
        return "{ " + ", ".join(json.dumps(k, ensure_ascii=False) + ": " + inline(v) for k, v in value.items()) + " }"
    if isinstance(value, list):
        if not value:
            return "[]"
        if any(isinstance(v, (dict, list)) for v in value):
            return "[ " + ", ".join(inline(v) for v in value) + " ]"
        return "[" + ", ".join(inline(v) for v in value) + "]"
    return json.dumps(value, ensure_ascii=False)


def render_scene(scene, nl="\n", indent="    ", step="  "):
    """A scene object as the pack writes it, without trailing comma or newline."""
    inner = indent + step
    lines = [indent + "{"]
    keys = list(scene.keys())
    for n, key in enumerate(keys):
        value = scene[key]
        comma = "," if n < len(keys) - 1 else ""
        if key == "roles" and isinstance(value, list) and value and all(isinstance(r, dict) for r in value):
            lines.append(inner + json.dumps(key) + ": [")
            for m, role in enumerate(value):
                lines.append(inner + step + inline(role) + ("," if m < len(value) - 1 else ""))
            lines.append(inner + "]" + comma)
        else:
            lines.append(inner + json.dumps(key) + ": " + inline(value) + comma)
    lines.append(indent + "}")
    return nl.join(lines)


def newline_of(text):
    return "\r\n" if "\r\n" in text else "\n"


def indent_before(text, pos):
    """The spaces in front of the value at pos on its line."""
    line_start = text.rfind("\n", 0, pos) + 1
    lead = text[line_start:pos]
    return lead if lead.strip() == "" else "    "


# ---------------------------------------------------------------------------------------------
# Building a scene from the panel's fields
# ---------------------------------------------------------------------------------------------

def race_value(text):
    """"A, B" -> ["A", "B"]; one entry -> "A"; blank -> None."""
    refs = [p.strip() for p in (text or "").split(",") if p.strip()]
    if not refs:
        return None
    return refs[0] if len(refs) == 1 else refs


def race_text(value):
    if isinstance(value, list):
        return ", ".join(value)
    return value or ""


def check_race_ref(ref):
    """'Plugin.esm|0xID' or a problem string."""
    if "|" not in ref:
        return f"race '{ref}' is not in the form Plugin.esm|0x00000000"
    plugin, form = ref.split("|", 1)
    if not plugin.lower().endswith((".esm", ".esp", ".esl")):
        return f"race '{ref}': '{plugin}' is not a plugin file name"
    try:
        int(form, 16)
    except ValueError:
        return f"race '{ref}': '{form}' is not a hex form id"
    return ""


def offset_value(x, y, z, heading):
    return {"x": round(float(x), 4), "y": round(float(y), 4), "z": round(float(z), 4),
            "heading": round(float(heading), 4)}


def build_role(raw, name, race, offset):
    """A role dict from the original (kept keys) and the panel's name, race text and offset (or None)."""
    role = dict(raw) if raw else {}
    if name:
        role["name"] = name
    else:
        role.pop("name", None)
    filters = dict(role.get("filters") or {})
    rv = race_value(race)
    if rv is None:
        filters.pop("race", None)
    else:
        filters["race"] = rv
    if filters:
        role["filters"] = filters
    else:
        role.pop("filters", None)
    if offset is None:
        role.pop("offset", None)
    else:
        role["offset"] = offset
    if not raw:
        # A new role in the pack's key order: name, filters, offset.
        role = {k: role[k] for k in ("name", "filters", "offset") if k in role}
    return role


def build_stage(raw, clips, cue_lane):
    """A stage dict: clips per role, and the cue list (None = no "cue" key)."""
    stage = dict(raw) if raw else {}
    stage["clips"] = list(clips)
    if cue_lane:
        stage["cue"] = [{"at": c["at"], "id": c["id"]} for c in cue_lane]
    else:
        stage.pop("cue", None)
    if not raw:
        stage = {k: stage[k] for k in ("clips", "cue") if k in stage}
    return stage


def build_scene(raw, scene_id, name, tags, roles, stages):
    """The scene dict from the original (kept keys, kept order) and the panel's fields."""
    scene = dict(raw) if raw else {}
    scene["id"] = scene_id
    scene["name"] = name or scene_id
    scene["tags"] = list(tags)
    scene["roles"] = list(roles)
    scene["stages"] = list(stages)
    if not raw:
        scene = {k: scene[k] for k in ("id", "name", "tags", "roles", "stages")}
    return scene


def check_scene(scene):
    """Problems that would make OSF 1.4.0 refuse the scene (empty list = fine)."""
    problems = []
    sid = scene.get("id", "")
    if not sid:
        problems.append("the scene needs an id")
    if not scene.get("stages"):
        problems.append("the scene needs at least one stage")
    n_roles = len(scene.get("roles") or [])
    names = [r.get("name", "") for r in scene.get("roles") or []]
    named = [n for n in names if n]
    if len(named) != len(set(named)):
        problems.append("two roles share a name")
    for r in scene.get("roles") or []:
        rv = (r.get("filters") or {}).get("race")
        for ref in ([rv] if isinstance(rv, str) else rv or []):
            p = check_race_ref(ref)
            if p:
                problems.append(p)
    for i, st in enumerate(scene.get("stages") or []):
        clips = st.get("clips") or []
        if not clips:
            problems.append(f"stage {i + 1} has no clips")
        elif any(not (c if isinstance(c, str) else c.get("path", "") if isinstance(c, dict) else "") for c in clips):
            problems.append(f"stage {i + 1} has an empty clip")
        if n_roles and len(clips) != n_roles:
            problems.append(f"stage {i + 1} has {len(clips)} clip(s) but the scene has {n_roles} role(s)")
        for c in st.get("cue") or []:
            at = c.get("at")
            if isinstance(at, (int, float)) and not (0 <= at < 1):
                problems.append(f"stage {i + 1}: cue {c.get('id')} at {at} is outside [0, 1)")
            if not c.get("id"):
                problems.append(f"stage {i + 1}: a cue has no id")
    return problems


# ---------------------------------------------------------------------------------------------
# Writing the pack
# ---------------------------------------------------------------------------------------------

def is_game_folder(path, game_data=""):
    p = os.path.abspath(path).replace("\\", "/").lower() + "/"
    if any(m in p for m in GAME_MARKERS):
        return True
    if game_data:
        g = os.path.abspath(game_data).replace("\\", "/").lower().rstrip("/") + "/"
        if p.startswith(g):
            return True
    return False


def replace_scene_text(text, scene):
    """The new pack text with this scene replaced (by id) or added at the end.

    Returns (new_text, action) where action is "replaced", "added" or "unchanged"."""
    data = parse(text)
    spans, (arr_start, arr_end) = scene_spans(text)
    if len(spans) != len(data["scenes"]):
        raise PackError("could not line up the scenes in the text with the parsed file")
    nl = newline_of(text)
    ids = scene_ids(data)
    if scene["id"] in ids:
        i = ids.index(scene["id"])
        if data["scenes"][i] == scene:
            return text, "unchanged"
        start, end = spans[i]
        new = render_scene(scene, nl=nl, indent=indent_before(text, start)).lstrip(" ")
        out = text[:start] + new + text[end:]
        action = "replaced"
    else:
        if spans:
            last_start, last_end = spans[-1]
            ind = indent_before(text, last_start)
            out = text[:last_end] + "," + nl + render_scene(scene, nl=nl, indent=ind) + text[last_end:]
        else:
            close = arr_end - 1
            ind = "    "
            out = text[:arr_start + 1] + nl + render_scene(scene, nl=nl, indent=ind) + nl + "  " + text[close:]
        action = "added"
    # Prove it: the file parses, this scene is what we meant, every other scene is untouched.
    check = parse(out)
    if get_scene(check, scene["id"]) != scene:
        raise PackError("the written scene did not read back the same; nothing was written")
    others_before = [s for s in data["scenes"] if s["id"] != scene["id"]]
    others_after = [s for s in check["scenes"] if s["id"] != scene["id"]]
    if others_before != others_after:
        raise PackError("another scene would have changed; nothing was written")
    if {k: v for k, v in data.items() if k != "scenes"} != {k: v for k, v in check.items() if k != "scenes"}:
        raise PackError("the pack's own settings would have changed; nothing was written")
    return out, action


def backup_path(path, now=None):
    stamp = (now or datetime.datetime.now()).strftime("%Y%m%d-%H%M%S")
    return f"{path}.bak-{stamp}"


def write_scene(path, scene, game_data="", now=None):
    """Write one scene into the pack file. Returns a report dict:
    {"action", "path", "backup", "scene_text"}. Raises PackError, writing nothing, when the
    file does not parse, sits in the game folder, or the result would touch anything else."""
    if is_game_folder(path, game_data):
        raise PackError("that pack file is in the game folder; write the repo's pack file instead")
    problems = check_scene(scene)
    if problems:
        raise PackError("; ".join(problems))
    text, _data = load_pack(path)
    out, action = replace_scene_text(text, scene)
    report = {"action": action, "path": path, "backup": "", "scene_text": render_scene(scene)}
    if action == "unchanged":
        return report
    bak = backup_path(path, now)
    shutil.copy2(path, bak)
    with open(path, "rb") as fh:
        if fh.read().decode("utf-8") != text:
            raise PackError("the pack file changed while writing; nothing was written")
    tmp = path + ".tmp-scene-forge"
    with open(tmp, "wb") as fh:
        fh.write(out.encode("utf-8"))
    os.replace(tmp, path)
    report["backup"] = bak
    return report


# ---------------------------------------------------------------------------------------------
# Clip paths and lengths
# ---------------------------------------------------------------------------------------------

def data_root(pack_path):
    """The folder pack clip paths are relative to: the one holding the "OSF" folder."""
    parts = os.path.abspath(pack_path).replace("\\", "/").split("/")
    for i in range(len(parts) - 1, -1, -1):
        if parts[i].lower() == "osf":
            return "/".join(parts[:i]) or "/"
    return os.path.dirname(os.path.abspath(pack_path))


def clip_ref(pack_path, clip_file):
    """The path a pack lists for a clip file: "OSF/FFA/clips/x.gltf", or None if the clip is not
    under the pack's data root."""
    root = data_root(pack_path).replace("\\", "/").rstrip("/") + "/"
    f = os.path.abspath(clip_file).replace("\\", "/")
    if f.lower().startswith(root.lower()):
        return f[len(root):]
    return None


def clip_file(pack_path, ref):
    return os.path.join(data_root(pack_path), *ref.split("/"))


def length_warnings(stages, lengths, tolerance=0.001):
    """stages: [[clip ref per role]]; lengths: {ref: seconds or None}. Warnings for stages whose
    roles' clips differ in length (OSF times cues on the first role's clip) or cannot be read."""
    out = []
    for i, clips in enumerate(stages):
        known = [(c, lengths.get(c)) for c in clips]
        missing = [c for c, n in known if n is None]
        for c in missing:
            out.append(f"stage {i + 1}: could not read the length of {c}")
        have = [(c, n) for c, n in known if n is not None]
        if len(have) > 1:
            first = have[0][1]
            for c, n in have[1:]:
                if abs(n - first) > tolerance:
                    out.append(f"stage {i + 1}: {c} is {n:.3f} s but the first role's clip is {first:.3f} s; "
                               "OSF times the cues on the first role's clip")
    return out
