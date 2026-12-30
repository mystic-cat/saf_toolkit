"""Interactions (2.5.122): one OSF scene that branches. Pure Python (no bpy), unit tested.

His words (12-30): "Actors walk into position. Keys appear on screen, one of them is 'Pet' ... transitions
smoothly ... into a 'loop' of the petting with new hotkeys", and for the names: Interaction, Idle, Move.

An interaction is a list of pieces, each one OSF node:
  * an IDLE loops and waits ("loops": 0); its "advance" edges are the choices the player gets;
  * a MOVE plays once and goes on by itself (an "end" edge) to an idle, or to "$end".
A piece: {"id", "kind", "clips": [ref per role], "cue": list or None (None: the node's own cues stay),
"edges": [edge], "raw": the node as the pack had it, or None}. An edge: {"id", "label", "to", "when",
"default", "finish", "needs", "raw"}.

Two things OSF has no field for are kept as tags of the scene, which SIF will read (a SIF that does not
know them says so in its log and ignores them, Library.cpp):
  sif.choice.<piece>.<choice>.finish_loop     the loop now playing runs out before the choice is taken
  sif.choice.<piece>.<choice>.needs.<fact>    shown greyed until the mod passes the fact
"""
import copy
import re

try:
    from . import scenepack
except ImportError:
    import scenepack

IDLE, MOVE = "IDLE", "MOVE"
END = "$end"
TAG = "sif.choice."
_FACT = re.compile(r"[a-z0-9_]+((>=|<=|!=|=|>|<)[a-z0-9_.\-]+)?\Z")


def slug(text):
    """A label as an id: "Give Treat!" -> give_treat."""
    return "_".join(re.findall(r"[a-z0-9]+", str(text).lower()))


def title(piece_id):
    """pet_start -> "Pet Start"."""
    return " ".join(w.capitalize() for w in re.split(r"[_\-. ]+", piece_id) if w) or "(no name)"


def unique(want, used):
    """want, else want_2, want_3 ...; case does not count (OSF's ids ignore it)."""
    have = {u.lower() for u in used}
    want = want or "piece"
    return next(n for n in [want] + [f"{want}_{i}" for i in range(2, 9999)] if n.lower() not in have)


def fact_problem(text):
    """Why a typed "needs" cannot be used, "" when it can."""
    t = text.strip().lower()
    if not t or _FACT.match(t):
        return ""
    return (f"'{text.strip()}' cannot be a need: use one word, like treat, or a word with a number, like treats>=1 "
            "(letters, digits and _ only)")


# ---------------------------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------------------------

def refusal(scene):
    """Why a node scene cannot be opened as an interaction without losing something, "" when it can."""
    nodes = scene.get("nodes")
    if not isinstance(nodes, list) or not nodes:
        return "it has no parts (nodes)"
    ids = []
    for i, n in enumerate(nodes):
        if not isinstance(n, dict) or not n.get("id"):
            return f"its part {i + 1} has no id"
        if "use" in n:
            return f"its part '{n['id']}' borrows another part's clips (\"use\")"
        stages = n.get("stages")
        if not isinstance(stages, list) or not stages or not scenepack.part_clips(n):
            return f"its part '{n['id']}' has no clips of its own"
        if any(not isinstance(e, dict) for e in n.get("edges") or []):
            return f"its part '{n['id']}' has a link that is not an object"
        ids.append(str(n["id"]).lower())
    if len(ids) != len(set(ids)):
        return "two of its parts share an id"
    return ""


def kind_of(node):
    """IDLE for a node that holds or offers a choice, else MOVE."""
    if any(str(e.get("when", "advance")).lower() == "advance" for e in node.get("edges") or []):
        return IDLE
    stages = node.get("stages") or []
    last = stages[-1] if stages and isinstance(stages[-1], dict) else {}
    holds = scenepack.timing_of(node)[0] == "HOLD" or (
        "loops" not in node and "timer" not in node and scenepack.timing_of(last)[0] == "HOLD")
    return IDLE if holds else MOVE


def read_edge(raw):
    return {"id": str(raw.get("id", "")), "label": str(raw.get("label", "")), "to": str(raw.get("to", "")),
            "when": str(raw.get("when", "advance")), "default": bool(raw.get("default")), "finish": False, "needs": "",
            "raw": raw}


def is_choice(edge):
    return str(edge.get("when") or "advance").lower() == "advance"


def read_scene(scene):
    """(entry, pieces, the scene's tags without the choice tags) of a node scene."""
    why = refusal(scene)
    if why:
        raise scenepack.PackError(f"{scene.get('id')} cannot be opened as an interaction: {why}")
    pieces = []
    for n in scene["nodes"]:
        pieces.append({"id": str(n["id"]), "kind": kind_of(n), "clips": [scenepack.clip_path(c) for c in scenepack.part_clips(n)],
                       "cue": None, "edges": [read_edge(e) for e in n.get("edges") or []], "raw": n})
    tags = []
    for t in scene.get("tags") or []:
        if not _take_tag(pieces, str(t)):
            tags.append(t)
    return str(scene.get("entry", "")), pieces, tags


def choice_tags(pieces):
    """The tags that hold every choice's finish and needs, in piece order."""
    out = []
    for p in pieces:
        for e in p["edges"]:
            if not is_choice(e):
                continue
            head = f"{TAG}{p['id']}.{e['id']}.".lower()
            if e.get("finish"):
                out.append(head + "finish_loop")
            if (e.get("needs") or "").strip():
                out.append(head + "needs." + e["needs"].strip().lower())
    return out


def _take_tag(pieces, tag):
    """Put a choice tag on its choice; False when it is another tag, or names no choice here (it stays a tag)."""
    low = tag.lower()
    if not low.startswith(TAG):
        return False
    for p in pieces:
        for e in p["edges"]:
            head = f"{TAG}{p['id']}.{e['id']}.".lower()
            if not is_choice(e) or not low.startswith(head):
                continue
            rest = low[len(head):]
            if rest == "finish_loop" and not e["finish"]:
                e["finish"] = True
                return True
            if rest.startswith("needs.") and not e["needs"] and not fact_problem(rest[6:]):
                e["needs"] = rest[6:]
                return True
    return False


# ---------------------------------------------------------------------------------------------
# Building
# ---------------------------------------------------------------------------------------------

def merge_clip(old, path):
    """The clip as the pack had it when it is still the same file (its offset, length and other settings
    stay); a new file keeps the settings that are the role's, not the old file's length or animation."""
    if not isinstance(old, dict):
        return path
    if scenepack.clip_path(old) == path:
        return old
    kept = {k: v for k, v in old.items() if k not in ("path", "file", "sec", "anim")}
    return {"file": path, **kept} if kept else path


def build_edge(edge):
    raw = edge.get("raw")
    out = dict(raw) if raw else {}
    choice = is_choice(edge)
    if edge["id"]:
        out["id"] = edge["id"]
    else:
        out.pop("id", None)
    if edge["label"]:
        out["label"] = edge["label"]
    else:
        out.pop("label", None)
    out["to"] = edge["to"]
    if not choice or not raw or "when" in raw:
        out["when"] = edge["when"] or "advance"
    if edge.get("default"):
        out["default"] = True
    elif out.get("default"):
        out.pop("default")
    if not raw:
        out = {k: out[k] for k in ("id", "label", "to", "when", "default") if k in out}
    return out


def _is_own_cue(c):
    """A cue this tool could have written: only at, id and repeat."""
    return isinstance(c, dict) and set(c) <= {"at", "id", "repeat"}


def build_node(piece):
    raw = piece.get("raw")
    node = copy.deepcopy(raw) if raw else {}
    node["id"] = piece["id"]
    old = node.get("stages") if isinstance(node.get("stages"), list) and node["stages"] else [{}]
    had = scenepack.part_clips(node) if raw else []
    clips = [merge_clip(had[i] if i < len(had) else None, c) for i, c in enumerate(piece["clips"])]
    if isinstance(old[0], list):
        node["stages"] = [clips] + old[1:]
    else:
        node["stages"] = [{**old[0], "clips": clips}] + old[1:]
    if kind_of({**node, "edges": []}) != piece["kind"]:
        if piece["kind"] == IDLE:
            node.pop("timer", None)
            node["loops"] = 0
        else:
            node.pop("loops", None)
            node.pop("timer", None)
    if piece.get("cue") is not None:
        cue = [c for c in node.get("cue") or [] if not _is_own_cue(c)] + scenepack.lane_entries(piece["cue"])
        if cue:
            node["cue"] = cue
        else:
            node.pop("cue", None)
    if piece["edges"] or "edges" in node:
        node["edges"] = [build_edge(e) for e in piece["edges"]]
    if not raw:
        node = {k: node[k] for k in ("id", "stages", "loops", "cue", "edges") if k in node}
    return node


def build_scene(raw, scene_id, name, tags, roles, entry, pieces):
    """The scene dict of an interaction, from the original (kept keys, kept order) and the panel's fields."""
    scene = dict(raw) if raw else {}
    for k in ("stages", "clip", "linearStages"):
        scene.pop(k, None)
    scene["id"] = scene_id
    if raw and "name" not in raw and (not name or name == scene_id):
        scene.pop("name", None)
    else:
        scene["name"] = name or scene_id
    scene["tags"] = list(tags) + choice_tags(pieces)
    if raw and "tags" not in raw and not scene["tags"]:
        scene.pop("tags")
    scene["roles"] = list(roles)
    scene["entry"] = entry
    scene["nodes"] = [build_node(p) for p in pieces]
    if not raw:
        scene = {k: scene[k] for k in ("id", "name", "tags", "roles", "entry", "nodes")}
    return scene


# ---------------------------------------------------------------------------------------------
# The tree
# ---------------------------------------------------------------------------------------------

def index_of(pieces, piece_id):
    low = str(piece_id).lower()
    return next((i for i, p in enumerate(pieces) if p["id"].lower() == low), None)


def onward(piece):
    """Where a move goes by itself: the first edge that is not a choice, or None."""
    return next((e for e in piece["edges"] if not is_choice(e)), None)


def into(pieces, i):
    """The indexes of the pieces with an edge to piece i, in order."""
    low = pieces[i]["id"].lower()
    return [k for k, p in enumerate(pieces) if any(e["to"].lower() == low for e in p["edges"])]


def reachable(pieces, entry):
    start = index_of(pieces, entry)
    seen, todo = set(), [] if start is None else [start]
    while todo:
        i = todo.pop()
        if i in seen:
            continue
        seen.add(i)
        todo += [k for k in (index_of(pieces, e["to"]) for e in pieces[i]["edges"]) if k is not None]
    return seen


def can_end(pieces):
    """The indexes of the pieces the scene can end from (a move with no link ends it too)."""
    out = {i for i, p in enumerate(pieces)
           if any(e["to"] == END for e in p["edges"]) or (p["kind"] == MOVE and not p["edges"])}
    grew = True
    while grew:
        more = {i for i, p in enumerate(pieces) if i not in out
                and any(index_of(pieces, e["to"]) in out for e in p["edges"])}
        out |= more
        grew = bool(more)
    return out


def outline(pieces, entry):
    """The tree as rows for a panel: [(depth, piece index, edge index or None, then)].

    A row with an edge index is a choice of that idle; without one it is the piece itself, drawn once.
    then: "" when what follows is drawn below, else where the row leads (a piece id drawn already, or $end)."""
    rows, drawn = [], set()

    def where(target):
        """"" if the target is still to be drawn, else its id."""
        k = index_of(pieces, target)
        return target if k is None or k in drawn else ""

    def visit(i, depth):
        while i is not None and i not in drawn:
            drawn.add(i)
            p = pieces[i]
            go = onward(p)
            then = where(go["to"]) if go else ""
            rows.append((depth, i, None, then))
            for n, e in enumerate(p["edges"]):
                if is_choice(e):
                    stop = where(e["to"])
                    rows.append((depth + 1, i, n, stop))
                    if not stop:
                        visit(index_of(pieces, e["to"]), depth + 2)
            i = index_of(pieces, go["to"]) if go and not then else None

    visit(index_of(pieces, entry), 0)
    for i in range(len(pieces)):       # pieces nothing leads to
        visit(i, 0)
    return rows


def default_only(edges, keep):
    """The defaults of an idle's choices with only `keep` (an index, or None) ticked."""
    return [is_choice(e) and n == keep for n, e in enumerate(edges)]


# ---------------------------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------------------------

def problems(pieces, entry):
    """What makes the interaction not work (it is not written)."""
    out = []
    if not pieces:
        return ["the interaction has no idle yet"]
    if index_of(pieces, entry) is None:
        out.append("the interaction does not say where it begins")
    for p in pieces:
        where = title(p["id"])
        if p["kind"] == MOVE and onward(p) is None:
            out.append(f"{where} does not lead anywhere: a move goes on to an idle, or ends the scene")
        for e in p["edges"]:
            if is_choice(e):
                why = fact_problem(e.get("needs") or "")
                if why:
                    out.append(f"{where}, choice '{e['label'] or e['id']}': {why}")
                if "." in e["id"] and (e.get("needs") or e.get("finish")):
                    out.append(f"{where}, choice '{e['label'] or e['id']}': its id has a dot, so its need cannot be kept")
    return out


def warnings(pieces, entry):
    """What loads but may not be meant."""
    out = []
    seen, ends = reachable(pieces, entry), can_end(pieces)
    for i, p in enumerate(pieces):
        where = title(p["id"])
        if i not in seen:
            out.append(f"{where} is never reached: no choice or move leads to it")
            continue
        if p["kind"] == IDLE and not p["edges"]:
            out.append(f"{where} has no choices: only the End key leaves it")
        elif i not in ends:
            out.append(f"{where} never leads to the end: only the End key stops the scene from there")
        if p["kind"] == IDLE and any(is_choice(e) for e in p["edges"]) and not any(e["default"] for e in p["edges"]):
            out.append(f"{where}: no choice is on Space, so the Advance key does nothing there")
    if choice_tags(pieces):
        out.append("needs and Finish the loop first are kept in the pack, but the game does not follow them until "
                   "SIF has its choice keys")
    return out


def common_name(sets):
    """The words every set name begins with: siren_stand, siren_pet -> siren."""
    words = [s.split("_") for s in sets if s]
    if not words:
        return ""
    out = []
    for group in zip(*words):
        if len(set(group)) > 1:
            break
        out.append(group[0])
    return "_".join(out)
