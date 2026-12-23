"""Read one scene from an OSF pack file (.osf.json) and write it back, leaving the rest of
the file exactly as it was (pure Python, no bpy).

Scene fields used here, checked in OSF Animation 1.4.0's source (tag v1.4.0,
src/Registry/SceneRegistry.cpp):
  * scene: "id" (required), "name" (defaults to the id), "tags" (array of strings),
    "roles" (array), "stages" (array); other keys are kept as they are.
  * role: "name", "filters": { "race": string or array of "Plugin|0xID", "keyword", "gender" },
    "offset": { "x", "y", "z" metres, "heading" degrees } (ParseRole, ParseOffsetField);
    other keys are kept.
  * stage: { "clips": [one per role], "cue": [ { "at", "id", "repeat" } ] }; other keys are kept.
  * stage timing (ParseOsfStageList, DesugarLinear): no "timer" and no "loops" = play once;
    "loops": N (N >= 1) = N times; "loops": 0 = hold (loop until advanced or stopped);
    "timer": S = S seconds, looping; timer and loops together = whichever comes first.
  * cue "repeat": "none" (default) or "loop"; without "loop" a cue fires on the first pass of a
    looping stage only (Animation/Scene.cpp).
  * OSF only loads files whose name ends in ".osf.json" (scan in SceneRegistry.cpp), so the
    backup written beside the pack ("<file>.bak-<time>") is never loaded as a pack.

Three-part scenes (in, loop, out) use OSF's graph form (SceneRegistry.cpp ParseOsfNode,
ParseEdge, ValidateGraph; docs/SCENE_SCHEMA.md "Graph scenes"), because SIF.Step(interaction,
branch) calls OSF.NavigateScene, which only follows a named "advance" edge, and a stage list's
stages have no named edge:
  "entry": "in",
  "nodes": [ { "id": "in",   "stages": [ { "clips": [...] } ], "cue": [...],
               "edges": [ { "to": "loop", "when": "end" } ] },
             { "id": "loop", "stages": [ { "clips": [...] } ], "loops": 0, "cue": [...],
               "edges": [ { "id": "out", "label": "Out", "to": "out", "when": "advance", "default": true } ] },
             { "id": "out",  "stages": [ { "clips": [...] } ], "cue": [...],
               "edges": [ { "to": "$end", "when": "end" } ] } ]
In a node the cues sit on the node, not on its stage (OSF refuses lanes on a stage inside a node).
The "out" edge is the default, so the player's advance key also takes it.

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
    # 2.5.78: every other creature skeleton the add-on has a model of, by its folder's name. Read from the
    # RACE records of Starfield.esm, 2026-12-23 (each names its skeleton's folder). One race covers every
    # species on that skeleton. New ones go at the end: .blend files keep the place in this list.
    ("BipedA", "Starfield.esm|0x00243BFC"),
    ("Critter", "Starfield.esm|0x000176B6"),
    ("FloaterA", "Starfield.esm|0x0002E9BB"),
    ("FlyerA", "Starfield.esm|0x00243E11"),
    ("HexapodA", "Starfield.esm|0x002CCAAA"),
    ("HopperA", "Starfield.esm|0x0000A1D7"),
    ("MantaA", "Starfield.esm|0x0028B3E4"),
    ("MantidA", "Starfield.esm|0x0029F8A3"),
    ("OctopedeA", "Starfield.esm|0x00015B13"),
    ("QuadrupedA", "Starfield.esm|0x00050301"),
    ("QuadrupedB", "Starfield.esm|0x002CCAB0"),
    ("QuadrupedC", "Starfield.esm|0x00261647"),
    ("SwimmerA", "Starfield.esm|0x0026AECC"),
    ("Terrormorph", "Starfield.esm|0x0021A8D7"),
)
KNOWN_TAGS = ("ff", "social", "intimate", "furniture", "sleep", "birth", "nurse", "tame", "drain", "pump",
              "xeno", "vco",
              "sif.word.mate", "sif.word.sleep_mate", "sif.word.birth", "sif.word.birth_vco",
              "sif.word.nurse", "sif.word.tame", "sif.word.drain", "sif.word.pump", "sif.word.womb_carry",
              "sif.word.womb_release")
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
        if key in ("roles", "nodes") and isinstance(value, list) and value and all(isinstance(r, dict) for r in value):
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


def role_sex(role):
    """ANY, FEMALE or MALE: a role's "gender" or "filters.gender" (docs/SCENE_SCHEMA.md; m and f work too)."""
    g = role.get("gender") or (role.get("filters") or {}).get("gender") or ""
    return {"f": "FEMALE", "female": "FEMALE", "m": "MALE", "male": "MALE"}.get(str(g).lower(), "ANY")


def build_role(raw, name, race, offset, sex=None):
    """A role dict from the original (kept keys) and the panel's name, race text, offset (or None) and
    sex (ANY, FEMALE or MALE; None leaves it as it is)."""
    role = dict(raw) if raw else {}
    if sex is not None and sex != role_sex(role):
        role.pop("gender", None)
        if isinstance(role.get("filters"), dict):
            role["filters"] = {k: v for k, v in role["filters"].items() if k != "gender"}
        if sex != "ANY":
            role["gender"] = sex.lower()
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
        # A new role in the pack's key order: name, gender, filters, offset.
        role = {k: role[k] for k in ("name", "gender", "filters", "offset") if k in role}
    return role


TIMING_MODES = ("ONCE", "COUNT", "HOLD", "TIMER")


def timing_of(stage):
    """(mode, loops, timer) of a stage or node, so writing it back gives the same keys.

    ONCE: neither key. COUNT: "loops" N >= 1 (timer > 0 = also stop after that many seconds).
    HOLD: "loops": 0 (timer > 0 written too, if it was there). TIMER: "timer" alone."""
    stage = stage if isinstance(stage, dict) else {}
    has_l, has_t = "loops" in stage, "timer" in stage
    loops = stage.get("loops", 0)
    timer = stage.get("timer", 0.0)
    loops = loops if isinstance(loops, int) and not isinstance(loops, bool) else 0
    timer = float(timer) if isinstance(timer, (int, float)) and not isinstance(timer, bool) else 0.0
    if not has_l and not has_t:
        return "ONCE", 1, 0.0
    if not has_l:
        return "TIMER", 1, timer
    if loops == 0:
        return "HOLD", 1, timer if has_t else 0.0
    return "COUNT", loops, timer if has_t else 0.0


def apply_timing(stage, mode, loops=1, timer=0.0):
    """Set (or take away) the stage's "loops" and "timer" keys for a mode; returns the stage."""
    if mode not in TIMING_MODES:
        raise PackError(f"unknown stage timing '{mode}'")
    stage.pop("loops", None)
    stage.pop("timer", None)
    if mode == "COUNT":
        stage["loops"] = max(1, int(loops))
    elif mode == "HOLD":
        stage["loops"] = 0
    if mode == "TIMER" or (mode in ("COUNT", "HOLD") and timer and timer > 0):
        stage["timer"] = round(float(timer), 4)
    return stage


def lane_entries(cue_lane):
    """The written cue list: {"at", "id"} plus "repeat" only when it is "loop"."""
    out = []
    for c in cue_lane or []:
        e = {"at": c["at"], "id": c["id"]}
        if c.get("repeat") == "loop":
            e["repeat"] = "loop"
        out.append(e)
    return out


def build_stage(raw, clips, cue_lane, timing=None):
    """A stage dict: clips per role, the cue list (None = no "cue" key) and, when timing is
    given as (mode, loops, timer), its "loops" / "timer" keys."""
    stage = dict(raw) if raw else {}
    stage["clips"] = list(clips)
    if cue_lane:
        stage["cue"] = lane_entries(cue_lane)
    else:
        stage.pop("cue", None)
    if timing is not None:
        apply_timing(stage, *timing)
    if not raw:
        stage = {k: stage[k] for k in ("timer", "loops", "clips", "cue") if k in stage}
    return stage


GRAPH_KEYS = ("nodes", "entry", "linearStages")


PROP_TYPES = ("osf.prop.attach", "osf.prop.destroy")


def prop_track(old, props, last):
    """A node's action list with these props written (2.5.49): the node's other actions kept,
    earlier attach/destroy actions of the same prop ids replaced. Each prop attaches on node entry
    (no "at": OSF's default, shared by the node's stages; reattaching the same id only moves it),
    and on the last node it is destroyed on exit. props: [(prop id, role name or "", entry)] with
    entry the OSF fields (source, attachmentNode, position, rotation, scale)."""
    ids = {pid for pid, _r, _e in props}
    out = [a for a in (old if isinstance(old, list) else [])
           if not (isinstance(a, dict) and str(a.get("type", "")).lower() in PROP_TYPES and a.get("prop") in ids)]
    for pid, role, entry in props:
        a = {"type": "osf.prop.attach", "prop": pid}
        if role:
            a["role"] = role
        a.update(entry)
        out.append(a)
    if last:
        for pid, role, _entry in props:
            a = {"at": "exit", "type": "osf.prop.destroy", "prop": pid}
            if role:
                a["role"] = role
            out.append(a)
    return out


NODE_PART = {"in": "start", "loop": "loop", "out": "end"}


def apply_props(scene, props):
    """Write the props' actions into a built scene: each node of a three-part scene, else the
    scene's own action track. No props: nothing changes (actions he wrote stay).
    props: [(id, role, entry)] or [(id, role, entry, {part: (role, entry)})]: a three-part
    scene's node takes its part's bone and offset (2.5.52), else the prop's own."""
    if not props:
        return scene

    def for_part(part):
        out = []
        for p in props:
            pid, role, entry = p[0], p[1], p[2]
            by_part = p[3] if len(p) > 3 and p[3] else {}
            role, entry = by_part.get(part, (role, entry))
            out.append((pid, role, entry))
        return out

    nodes = scene.get("nodes")
    if isinstance(nodes, list) and nodes:
        for i, node in enumerate(nodes):
            if isinstance(node, dict):
                part = NODE_PART.get(node.get("id"), "")
                node["action"] = prop_track(node.get("action"), for_part(part), i == len(nodes) - 1)
    else:
        scene["action"] = prop_track(scene.get("action"), for_part(""), True)
    return scene


def build_scene(raw, scene_id, name, tags, roles, stages):
    """The scene dict from the original (kept keys, kept order) and the panel's fields."""
    scene = dict(raw) if raw else {}
    for k in GRAPH_KEYS + ("clip",):
        scene.pop(k, None)
    scene["id"] = scene_id
    scene["name"] = name or scene_id
    scene["tags"] = list(tags)
    scene["roles"] = list(roles)
    scene["stages"] = list(stages)
    if not raw:
        scene = {k: scene[k] for k in ("id", "name", "tags", "roles", "stages")}
    return scene


# ---------------------------------------------------------------------------------------------
# Three-part scenes: in, loop, out (OSF graph form)
# ---------------------------------------------------------------------------------------------

PART_IDS = ("in", "loop", "out")
EXIT_ID = "out"
EXIT_LABEL = "Out"


def part_edges(part):
    if part == "in":
        return [{"to": "loop", "when": "end"}]
    if part == "loop":
        return [{"id": EXIT_ID, "label": EXIT_LABEL, "to": "out", "when": "advance", "default": True}]
    return [{"to": "$end", "when": "end"}]


def build_part(raw, part, clips, cue_lane):
    """One node of a three-part scene. Keys the panel does not show (sound, action, camera,
    a clip object's own keys) are kept from raw; id, the stage's clips, loops, cue and edges are set."""
    node = dict(raw) if raw else {}
    node["id"] = part
    old_stages = node.get("stages") if isinstance(node.get("stages"), list) else []
    stage = dict(old_stages[0]) if old_stages and isinstance(old_stages[0], dict) else {}
    for k in ("cue", "action", "sound", "camera", "loops", "timer"):
        stage.pop(k, None)
    stage["clips"] = list(clips)
    node["stages"] = [stage]
    node.pop("use", None)
    node.pop("loops", None)
    node.pop("timer", None)
    if part == "loop":
        node["loops"] = 0
    if cue_lane:
        node["cue"] = lane_entries(cue_lane)
    else:
        node.pop("cue", None)
    node["edges"] = part_edges(part)
    if not raw:
        node = {k: node[k] for k in ("id", "stages", "loops", "cue", "edges") if k in node}
    return node


def build_three_part(raw, scene_id, name, tags, roles, parts):
    """The scene dict for a three-part scene. parts: [(raw node or None, clips, cue lane)] for in, loop, out."""
    if len(parts) != 3:
        raise PackError("a three-part scene needs exactly three parts: in, loop and out")
    scene = dict(raw) if raw else {}
    for k in ("stages", "clip", "linearStages"):
        scene.pop(k, None)
    scene["id"] = scene_id
    scene["name"] = name or scene_id
    scene["tags"] = list(tags)
    scene["roles"] = list(roles)
    scene["entry"] = "in"
    scene["nodes"] = [build_part(r, pid, c, q) for pid, (r, c, q) in zip(PART_IDS, parts)]
    if not raw:
        scene = {k: scene[k] for k in ("id", "name", "tags", "roles", "entry", "nodes")}
    return scene


def three_part_nodes(scene):
    """[in, loop, out] node dicts when the scene is a three-part scene this tool writes, else None."""
    nodes = scene.get("nodes")
    if not isinstance(nodes, list) or len(nodes) != 3 or scene.get("entry") != "in":
        return None
    by_id = {n.get("id"): n for n in nodes if isinstance(n, dict)}
    if set(by_id) != set(PART_IDS):
        return None
    out = [by_id[p] for p in PART_IDS]
    for part, node in zip(PART_IDS, out):
        st = node.get("stages")
        if "use" in node or not isinstance(st, list) or len(st) != 1:
            return None
        if node.get("edges") != part_edges(part):
            return None
        if timing_of(node)[0] != ("HOLD" if part == "loop" else "ONCE") or "timer" in node:
            return None
    return out


def part_clips(node):
    st = (node.get("stages") or [{}])[0]
    if isinstance(st, list):
        return st
    if isinstance(st, dict):
        return st.get("clips") or []
    return []


def graph_problems(scene):
    """OSF 1.4.0's load errors for a graph scene (SceneRegistry.cpp ParseOsfNode, ParseEdge,
    ValidateGraph), plus "both forms" and reserved ids."""
    problems = []
    nodes = scene.get("nodes")
    if not isinstance(nodes, list) or not nodes:
        return ["'nodes' must be a non-empty list"]
    entry = scene.get("entry")
    if not entry:
        problems.append("a three-part scene needs 'entry'")
    n_roles = len(scene.get("roles") or [])
    ids = []
    for i, nd in enumerate(nodes):
        if not isinstance(nd, dict):
            problems.append(f"node {i + 1} is not an object")
            continue
        nid = str(nd.get("id", ""))
        where = f"part '{nid or i + 1}'"
        if not nid:
            problems.append(f"node {i + 1} has no id")
        if "#" in nid:
            problems.append(f"{where}: an id may not contain '#'")
        ids.append(nid.lower())
        has_use = isinstance(nd.get("use"), str) and nd.get("use")
        has_stages = "stages" in nd
        if has_use and has_stages:
            problems.append(f"{where} has both 'use' and 'stages'")
        if not has_use and not has_stages:
            problems.append(f"{where} needs 'stages'")
        for j, st in enumerate(nd.get("stages") or [] if has_stages else []):
            clips = st if isinstance(st, list) else st.get("clips") if isinstance(st, dict) else None
            if isinstance(st, dict) and any(k in st for k in ("cue", "action", "sound", "camera")):
                problems.append(f"{where}: cues on a stage inside a part are refused by OSF; they go on the part")
            if not clips:
                problems.append(f"{where} has no clips")
            elif any(not clip_path(c) for c in clips):
                problems.append(f"{where} has an empty clip")
            elif n_roles and len(clips) != n_roles:
                problems.append(f"{where} has {len(clips)} clip(s) but the scene has {n_roles} role(s)")
        problems.extend(timing_problems(nd, where))
        problems.extend(cue_problems(nd.get("cue"), where))
        mode, _loops, timer = timing_of(nd)
        cue_ids = {str(c.get("id", "")).lower() for c in nd.get("cue") or [] if isinstance(c, dict)}
        edge_ids, defaults, timer_edge = set(), 0, False
        for e in nd.get("edges") or []:
            if not isinstance(e, dict) or not e.get("to"):
                problems.append(f"{where}: an edge is missing 'to'")
                continue
            when = str(e.get("when", "advance")).lower()
            if when not in ("end", "loops", "timer", "advance") and not when.startswith("trigger:"):
                problems.append(f"{where}: unknown edge 'when' '{when}'")
            if when == "advance" and (not e.get("id") or not e.get("label")):
                problems.append(f"{where}: a branch (advance edge) needs an id and a label")
            if when == "end" and mode == "HOLD":
                problems.append(f"{where}: an 'end' edge on a holding part can never fire")
            if when == "loops" and mode != "COUNT":
                problems.append(f"{where}: a 'loops' edge needs a counted loop")
            if when == "timer":
                timer_edge = True
            if when.startswith("trigger:") and when[8:] not in cue_ids:
                problems.append(f"{where}: edge waits for cue '{when[8:]}', which is not on this part")
            if e.get("default"):
                defaults += 1
            if e.get("id"):
                if str(e["id"]).lower() in edge_ids:
                    problems.append(f"{where}: two edges share the id '{e['id']}'")
                edge_ids.add(str(e["id"]).lower())
        if defaults > 1:
            problems.append(f"{where}: more than one default branch")
        if timer_edge and not (timer and timer > 0):
            problems.append(f"{where}: a 'timer' edge needs a timer above 0")
    if len(ids) != len(set(ids)):
        problems.append("two parts share an id")
    if entry and str(entry).lower() not in ids:
        problems.append(f"entry '{entry}' is not a part")
    for nd in nodes:
        if isinstance(nd, dict):
            for e in nd.get("edges") or []:
                if isinstance(e, dict) and e.get("to") and e["to"] != "$end" and str(e["to"]).lower() not in ids:
                    problems.append(f"part '{nd.get('id')}': edge goes to '{e['to']}', which is not a part")
    return problems


def graph_warnings(scene):
    """Loads in OSF but may not do what was meant (three-part scenes and SIF)."""
    out = []
    if not scene.get("roles"):
        out.append("no roles: SIF.dll cannot count the actors of a three-part scene without them and leaves it out")
    for nd in scene.get("nodes") or []:
        if not isinstance(nd, dict):
            continue
        where = f"part '{nd.get('id')}'"
        out.extend(lane_warnings(nd, where))
        for c in nd.get("cue") or []:
            cid = str(c.get("id", "")) if isinstance(c, dict) else ""
            if cid.lower().startswith("sif.") and "=" not in cid and c.get("repeat") != "loop":
                out.append(f"{where}: cue {cid} has no value; SIF.dll counts cues on stage lists only, "
                           "so in a three-part scene its share count is 0; give it a value")
    return out


def check_scene(scene):
    """Problems that would make OSF 1.4.0 refuse the scene (empty list = fine)."""
    problems = []
    sid = scene.get("id", "")
    if not sid:
        problems.append("the scene needs an id")
    if "#" in str(sid):
        problems.append("the scene id may not contain '#'")
    if "nodes" in scene and ("stages" in scene or "clip" in scene):
        problems.append("the scene has both parts (nodes) and stages; OSF takes one")
    if "nodes" in scene:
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
        return problems + graph_problems(scene)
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
        elif any(not clip_path(c) for c in clips):
            problems.append(f"stage {i + 1} has an empty clip")
        if n_roles and len(clips) != n_roles:
            problems.append(f"stage {i + 1} has {len(clips)} clip(s) but the scene has {n_roles} role(s)")
        problems.extend(timing_problems(st, f"stage {i + 1}"))
        problems.extend(cue_problems(st.get("cue"), f"stage {i + 1}"))
    return problems


def timing_problems(st, where):
    """OSF 1.4.0's load errors for "loops" and "timer" on a stage or node."""
    out = []
    if "loops" in st:
        lp = st["loops"]
        if not isinstance(lp, int) or isinstance(lp, bool):
            out.append(f"{where}: loops must be a whole number (0 = hold)")
        elif lp < 0:
            out.append(f"{where}: loops must be 0 or more (0 = hold)")
    if "timer" in st:
        tm = st["timer"]
        if not isinstance(tm, (int, float)) or isinstance(tm, bool) or tm < 0:
            out.append(f"{where}: timer must be a number of seconds, 0 or more")
    return out


def cue_problems(lane, where):
    out = []
    for c in lane or []:
        if not isinstance(c, dict):
            out.append(f"{where}: a cue is not an object")
            continue
        at = c.get("at")
        if isinstance(at, (int, float)) and not isinstance(at, bool) and not (0 <= at < 1):
            out.append(f"{where}: cue {c.get('id')} at {at} is outside [0, 1)")
        if not c.get("id"):
            out.append(f"{where}: a cue has no id")
        rp = str(c.get("repeat", "none")).lower()
        if rp not in ("none", "loop"):
            out.append(f"{where}: cue {c.get('id')} repeat must be \"none\" or \"loop\"")
        elif rp == "loop" and not isinstance(at, (int, float)):
            out.append(f"{where}: cue {c.get('id')} repeats every loop but its at is '{at}'; "
                       "every-loop needs a number (a fraction of the clip)")
    return out


def loops_more_than_once(st):
    mode, loops, _timer = timing_of(st)
    return mode in ("HOLD", "TIMER") or (mode == "COUNT" and loops > 1)


def timing_warnings(scene):
    """Things that load fine in OSF but may not do what was meant (stage list scenes)."""
    out = []
    stages = scene.get("stages") or []
    for i, st in enumerate(stages):
        if not isinstance(st, dict):
            continue
        where = f"stage {i + 1}"
        out.extend(lane_warnings(st, where))
        mode, _loops, _timer = timing_of(st)
        if mode == "HOLD" and not st.get("timer"):
            out.append(f"{where} holds: it loops until the player advances (space) or the scene is stopped. "
                       "SIF.Step cannot move a stage list (its stages have no named branch); "
                       "for a scene a mod steps out of, make it a three-part scene")
    return out


def lane_warnings(st, where):
    out = []
    looping = loops_more_than_once(st)
    for c in st.get("cue") or []:
        if not isinstance(c, dict):
            continue
        cid = str(c.get("id", ""))
        rp = str(c.get("repeat", "none")).lower()
        if looping and rp != "loop":
            out.append(f"{where}: cue {cid} fires on the first pass only; tick Every Loop to fire it each pass")
        if not looping and rp == "loop":
            out.append(f"{where}: cue {cid} is set to every loop but this part plays once")
        if rp == "loop" and cid.lower().startswith("sif.") and "=" not in cid:
            out.append(f"{where}: cue {cid} has no value and repeats; SIF counts one pass of the cues, "
                       "so equal shares do not add up over the loops; give it a value")
    return out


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


def is_manager_folder(path):
    """2.5.83 (review): a mod manager's own folder. What is written there can be lost at its next deploy."""
    p = os.path.abspath(path).replace("\\", "/").lower() + "/"
    return "/vortex/" in p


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
    if is_game_folder(path, game_data) or is_manager_folder(path):
        raise PackError("that pack file is in the game or mod manager folder; pick the pack in your own work folder "
                        "instead (New Pack makes one), then install it from there")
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


def clip_path(clip):
    """The clip's path, whether the pack gives it as text or as an object. 2.5.82 (review): OSF reads
    an object's "file" (its docs/SCENE_SCHEMA.md and ContentRegistry.cpp); the panel read and wrote
    "path", which OSF does not know. "path" is still read, for packs this tool wrote before."""
    if isinstance(clip, str):
        return clip
    if isinstance(clip, dict):
        return str(clip.get("file") or clip.get("path") or "")
    return ""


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
