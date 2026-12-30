"""Interactions in Blender (2.5.122): idles that wait for the player, choices, and the moves between them.
The tree's rules are in interact.py (pure). The tree lives in the Scene Builder's scene (shape TREE): each
of its stages is a piece, so roles, tags, cues, Preview and Write Scene to Pack work as for any scene.

A piece's animations are a set by the file name rule (siren_pet_1_start_x), so the Start, Loop and End
buttons, the IK, the cues and the clip writer all see ordinary animations.

Poses (his plan, 12-30): a move's first frame is the first frame of the idle it leaves, its last frame that
of the idle it reaches, for every actor. A piece nobody has touched follows by itself; a piece he has
animated is never changed, only marked, until he clicks Match.
"""
import json
import math
import os
import time

import bpy

from . import clipsets
from . import folders
from . import gamepose_bl
from . import ikrig
from . import interact
from . import look
from . import playset
from . import scenepack
from . import sets_bl
from . import utils

FRESH_KEY = "ssf_piece_fresh"     # on an animation made for a piece: its keys' print then ("" once changed)
NAME_MAX = 63                     # Blender cuts a longer animation name
FAR_M, FAR_DEG = 0.003, 1.5       # two poses further apart than this do not meet
BLEND_S = 0.4                     # OSF's blend into a clip (osf-animation Scene.cpp)
FRESH = "not animated yet"


class Trouble(Exception):
    """An interaction step that cannot be done; the text is for him."""


# ---------------------------------------------------------------------------------------------
# The tree in the Scene Builder's fields
# ---------------------------------------------------------------------------------------------

def _raw(text):
    try:
        out = json.loads(text) if text else None
    except ValueError:
        return None
    return out if isinstance(out, dict) else None


def edge_dict(e):
    return {"id": e.edge_id, "label": e.label.strip(), "to": e.to, "when": e.when or "advance", "default": e.default,
            "finish": e.finish, "needs": e.needs.strip().lower(), "raw": _raw(e.raw)}


def pieces(sd, n_roles=None):
    """The tree as interact.py has it (cue None: the node's own cues stay)."""
    n = len(sd.roles) if n_roles is None else n_roles
    return [{"id": st.node_id, "kind": st.piece_kind or interact.IDLE,
             "clips": [c.path.strip().replace("\\", "/") for c in st.clips][:n], "cue": None,
             "edges": [edge_dict(e) for e in st.edges], "raw": _raw(st.raw)} for st in sd.stages]


def _put_edges(st, edges):
    st.edges.clear()
    for d in edges:
        e = st.edges.add()
        e.edge_id, e.label, e.to, e.when = d["id"], d["label"], d["to"], d["when"]
        e.default, e.finish, e.needs = d["default"], d["finish"], d["needs"]
        e.raw = json.dumps(d["raw"]) if d.get("raw") else ""


def _set_of(paths):
    """(set, number, part) when every clip of ours names the same one, else ("", 1, "")."""
    found = {(p.set, p.number, p.part) for p in (clipsets.parse(c) for c in paths if c.lower().endswith((".gltf", ".glb")))}
    return found.pop() if len(found) == 1 and next(iter(found))[0] else ("", 1, "")


def fill(sd, scene):
    """Put a pack's node scene in the panel. scene_bl.fill_scene has done the id, name and roles."""
    from . import scene_bl
    entry, found, tags = interact.read_scene(scene)
    scene_bl.set_tags(sd, tags)
    for p in found:
        st = sd.stages.add()
        scene_bl.fill_stage(st, {"clips": p["clips"], "cue": p["raw"].get("cue") or []}, len(sd.roles))
        st.raw = json.dumps(p["raw"])
        st.node_id, st.piece_kind = p["id"], p["kind"]
        st.set_name, st.set_number, st.set_part = _set_of(p["clips"])
        _put_edges(st, p["edges"])
    for i, role in enumerate(sd.roles):
        tokens = {clipsets.parse(st.clips[i].path).actor for st in sd.stages
                  if st.set_name and i < len(st.clips) and st.clips[i].path.strip()} - {""}
        role.actor = tokens.pop() if len(tokens) == 1 else ""
    sd.entry = entry
    sd.tree_name = interact.common_name([st.set_name for st in sd.stages if st.set_name])
    sd.shape = 'TREE'


def adopt(sd):
    """The Shape field was set to Interaction by hand: stages without a piece id become pieces."""
    if not len(sd.stages) or all(st.node_id for st in sd.stages):
        return
    n = len(sd.stages)
    three = n == 3 and any((_raw(st.raw) or {}).get("edges") for st in sd.stages)
    names = list(scenepack.PART_IDS) if three else [f"part_{i + 1}" for i in range(n)]
    for i, st in enumerate(sd.stages):
        idle = (i == 1) if three else st.timing == 'HOLD'
        to = names[i + 1] if i + 1 < n else interact.END
        st.node_id, st.piece_kind = names[i], interact.IDLE if idle else interact.MOVE
        if not three or "edges" not in (_raw(st.raw) or {}):
            st.raw = ""
        st.set_name, st.set_number, st.set_part = _set_of([c.path for c in st.clips])
        one = {"id": "", "label": "", "to": to, "when": "end", "default": False, "finish": False, "needs": "", "raw": None}
        if idle:
            one.update(id="out" if three else "next", label="Out" if three else "Next", when="advance", default=True)
        _put_edges(st, [one])
    sd.entry = names[0]


def build(scene, raw, tags, roles, notes, problems):
    """gather()'s scene dict for an interaction."""
    from . import scene_bl
    sd = scene.ssf_scene
    found = pieces(sd)
    for p, st in zip(found, sd.stages):
        if st.cue_source == 'KEEP':
            if p["raw"] is None:
                p["cue"] = scene_bl.stored_cues(st)
            continue
        lane, fallback = scene_bl.cue_choice(scene, st, notes)
        if fallback == scene_bl.NO_EXPORT_KEEP:
            continue
        p["cue"] = lane
    problems.extend(interact.problems(found, sd.entry))
    return interact.build_scene(raw if "nodes" in raw else {k: v for k, v in raw.items() if k != "cue"},
                                sd.scene_id.strip(), sd.scene_name.strip(), tags, roles, sd.entry, found)


def status_lines(sd):
    out = []
    fresh = [interact.title(st.node_id) for st in sd.stages if st.status == FRESH]
    if fresh:
        out.append("not animated yet, they only hold a pose: " + ", ".join(fresh))
    return out + [f"{interact.title(st.node_id)}: {st.status}" for st in sd.stages if st.status not in ("", FRESH)]


# ---------------------------------------------------------------------------------------------
# Animations and poses
# ---------------------------------------------------------------------------------------------

def cast_of(scene, st):
    """[(top, rig, action, part, actor, vco)] of a piece in this file."""
    if not st.set_name:
        return []
    return [x for x in sets_bl.set_actions(scene, st.set_name, st.set_number)[0] if x[3] == st.set_part]


def is_fresh(action):
    """True for an animation made for a piece whose keys nobody has changed."""
    return bool(action.get(FRESH_KEY)) and action[FRESH_KEY] == str(gamepose_bl._print_of(action))


def _stamp(action):
    action[FRESH_KEY] = str(gamepose_bl._print_of(action))


def _span(cast):
    a = min(int(math.floor(x[2].frame_range[0])) for x in cast)
    return a, max(a, max(int(math.ceil(x[2].frame_range[1])) for x in cast))


class Poser:
    """Look at pieces' poses without touching the file: every rig, animation, unkeyed pose edit and the
    timeline are back as they were on leaving (Play Set's own way)."""

    def __init__(self, scene):
        self.scene = scene

    def __enter__(self):
        playset.stop(bpy.context)
        rigs = [rig for _t, rig, _a, _v in sets_bl.scene_actors(self.scene)]
        self.st = {"scene": self.scene, "segs": [], "snap": playset._capture(self.scene, rigs), "cache": {}}
        return self

    def __exit__(self, *_exc):
        playset._restore(self.st["snap"])
        return False

    def pose(self, cast, frame):
        self.st["segs"] = [{"cast": {x[1]: x[2] for x in cast}}]
        playset._pose(self.st, 0, frame)

    def held(self, cast, end=False):
        """{rig name: what New Animation keys} of a piece's first or last frame."""
        self.pose(cast, _span(cast)[1 if end else 0])
        return {x[1].name: gamepose_bl._held_pose(x[1], x[2]) for x in cast}

    def seen(self, cast, end=False):
        """{rig name: {bone: world matrix}} as the clip would show it: no handles, no bones the game moves."""
        self.pose(cast, _span(cast)[1 if end else 0])
        out = {}
        for _top, rig, *_rest in cast:
            out[rig.name] = {pb.name: rig.matrix_world @ pb.matrix for pb in rig.pose.bones
                             if not pb.name.startswith(sets_bl.STRAY_PREFIX) and not utils.is_game_driven(pb.bone)}
        return out


def _apart(a, b):
    """(how far as text, or "") between two seen() poses of the actors both have."""
    worst = (0.0, "", "", "")
    for rig in a.keys() & b.keys():
        for bone in a[rig].keys() & b[rig].keys():
            m, n = a[rig][bone], b[rig][bone]
            far = (m.translation - n.translation).length
            turn = math.degrees(m.to_quaternion().rotation_difference(n.to_quaternion()).angle)
            turn = min(turn, 360.0 - turn)
            score = max(far / FAR_M, turn / FAR_DEG)
            if score > worst[0]:
                worst = (score, rig, bone, f"{far * 100:.1f} cm" if far / FAR_M >= turn / FAR_DEG else f"{turn:.0f} degrees")
    return f"{worst[2]} is {worst[3]} off" if worst[0] > 1.0 else ""


def _write_ends(action_rows, first, last):
    """Key the poses on the first and last frame of each (rig, action)."""
    for rig, action, f0, f1 in action_rows:
        if rig.animation_data is None:
            rig.animation_data_create()
        before = rig.animation_data.action
        rig.animation_data.action = action
        try:
            if first and rig.name in first:
                gamepose_bl._key_held(rig, first[rig.name], f0)
            if last and rig.name in last:
                gamepose_bl._key_held(rig, last[rig.name], f1)
        finally:
            rig.animation_data.action = before


def _neighbours(sd, i):
    """(the idle a move leaves or None, the piece it reaches or None) as stage indexes."""
    found = pieces(sd)
    came = [k for k in interact.into(found, i) if found[k]["kind"] == interact.IDLE and k != i]
    go = interact.onward(found[i])
    return (came[0] if came else None), (interact.index_of(found, go["to"]) if go else None)


def settle(scene, i, seen=None):
    """Bring a piece nobody has touched to the poses beside it, and first the pieces it depends on."""
    sd = scene.ssf_scene
    seen = set() if seen is None else seen
    if i is None or i in seen:
        return
    seen.add(i)
    st = sd.stages[i]
    mine = [x for x in cast_of(scene, st) if is_fresh(x[2])]
    if not mine:
        return
    first = last = None
    if st.piece_kind == interact.IDLE:
        # an idle nobody has animated takes the last frame of the move he has animated into it
        found = pieces(sd)
        for k in interact.into(found, i):
            cast = [x for x in cast_of(scene, sd.stages[k]) if not is_fresh(x[2])]
            if found[k]["kind"] == interact.MOVE and cast:
                with Poser(scene) as p:
                    first = last = p.held(cast, end=True)
                break
    else:
        src, dst = _neighbours(sd, i)
        settle(scene, src, seen)
        settle(scene, dst, seen)
        a = cast_of(scene, sd.stages[src]) if src is not None else []
        b = cast_of(scene, sd.stages[dst]) if dst is not None else []
        with Poser(scene) as p:
            first = p.held(a) if a else None
            last = p.held(b) if b else None
    if not first and not last:
        return
    rows = [(x[1], x[2], *_span([x])) for x in mine]
    with Poser(scene):
        _write_ends(rows, first, last)
    for x in mine:
        _stamp(x[2])


def check(scene, only=None):
    """Work out every piece's status (or the pieces in `only`): "", not animated yet, or what does not meet."""
    sd = scene.ssf_scene
    found = pieces(sd)
    todo = [i for i in range(len(found)) if only is None or i in only]
    kept = {}
    with Poser(scene) as p:
        def look_at(i, end=False):
            if (i, end) not in kept:
                cast = cast_of(scene, sd.stages[i])
                kept[i, end] = p.seen(cast, end) if cast else {}
            return kept[i, end]
        said = {}
        for i in todo:
            cast = cast_of(scene, sd.stages[i])
            if not cast:
                said[i] = ""
                continue
            if all(is_fresh(x[2]) for x in cast):
                said[i] = FRESH
                continue
            lines = []
            if found[i]["kind"] == interact.IDLE:
                gap = _apart(look_at(i), look_at(i, True))
                if gap:
                    lines.append(f"its last frame is not its first, so the loop jumps ({gap})")
            else:
                for k in interact.into(found, i):
                    if found[k]["kind"] != interact.IDLE:
                        continue
                    gap = _apart(look_at(k), look_at(i))
                    if gap:
                        lines.append(f"does not begin where {interact.title(found[k]['id'])} is ({gap})")
                go = interact.onward(found[i])
                k = interact.index_of(found, go["to"]) if go else None
                if k is not None and not all(is_fresh(x[2]) for x in cast_of(scene, sd.stages[k])):
                    gap = _apart(look_at(k), look_at(i, True))
                    if gap:
                        lines.append(f"does not end where {interact.title(found[k]['id'])} begins ({gap})")
            said[i] = "; ".join(lines)
    for i, text in said.items():
        sd.stages[i].status = text


def match(scene, i):
    """Key a piece's first and last frame to the poses beside it (an idle: its last frame to its first)."""
    sd = scene.ssf_scene
    st = sd.stages[i]
    cast = cast_of(scene, st)
    if not cast:
        raise Trouble(f"{interact.title(st.node_id)} has no animation in this file.")
    first = last = None
    with Poser(scene) as p:
        if st.piece_kind == interact.IDLE:
            last = p.held(cast)
        else:
            src, dst = _neighbours(sd, i)
            a = cast_of(scene, sd.stages[src]) if src is not None else []
            b = cast_of(scene, sd.stages[dst]) if dst is not None else []
            first = p.held(a) if a else None
            last = p.held(b) if b else None
    f0, f1 = _span(cast)
    with Poser(scene):
        _write_ends([(x[1], x[2], f0, f1) for x in cast], first, last)


def make_actions(scene, key, number, part, first, last, frames):
    """An animation for every actor that has none of this set and part yet, its first and last frame keyed.
    Returns the names made; what is in the file already is used as it is."""
    have = {x[0].name for x in sets_bl.set_actions(scene, key, number)[0] if x[3] == part}
    rows, made = [], []
    for top, rig, actor, vco in sets_bl.scene_actors(scene):
        if top.name in have or rig.name not in first:
            continue
        name = clipsets.compose(key, number, part, actor, vco)
        if len(name) > NAME_MAX:
            raise Trouble(f"'{name}' is too long for Blender; use shorter names.")
        action = bpy.data.actions.new(name)
        action.use_fake_user = True
        rows.append((rig, action, 1, frames))
        made.append(name)
    _write_ends(rows, first, last)
    for _rig, action, _a, _b in rows:
        _stamp(action)
    return made


def show(context, i):
    """Every actor on the piece's animation, the timeline on its frames, the Set fields on its set."""
    scene = context.scene
    sd = scene.ssf_scene
    playset.stop(context)
    left = shown(scene)
    settle(scene, i)
    st = sd.stages[i]
    if not cast_of(scene, st):
        raise Trouble(f"{interact.title(st.node_id)} has no animation in this file: it plays the pack's own clip.")
    scene.ssf_set_name, scene.ssf_set_number = st.set_name, st.set_number
    switched, missing, frames = sets_bl.show_part(context, st.set_part)
    found = pieces(sd)
    beside = {i} | ({left} | set(interact.into(found, left)) if left is not None else set())
    if left is not None:
        beside |= {k for k in (interact.index_of(found, e["to"]) for e in found[left]["edges"]) if k is not None}
    check(scene, beside)
    return switched, missing, frames


def shown(scene):
    """The stage index of the piece the Target's animation belongs to, or None."""
    top = scene.objects.get(scene.ssf_export_target or "")
    act = sets_bl._action(utils.find_armature_in_hierarchy(top)) if top else None
    if act is None:
        return None
    p = clipsets.parse(act.name)
    return next((i for i, st in enumerate(scene.ssf_scene.stages)
                 if st.set_name and (st.set_name, st.set_number, st.set_part) == (p.set, p.number, p.part)), None)


# ---------------------------------------------------------------------------------------------
# Making a tree
# ---------------------------------------------------------------------------------------------

def _add_piece(sd, piece_id, kind, key, number, part, edges):
    st = sd.stages.add()
    st.node_id, st.piece_kind = piece_id, kind
    st.set_name, st.set_number, st.set_part = key, number, part
    for _ in sd.roles:
        st.clips.add()
    _put_edges(st, edges)
    return st


def go_on(to):
    return {"id": "", "label": "", "to": to, "when": "end", "default": False, "finish": False, "needs": "", "raw": None}


def choice(eid, label, to, default=False):
    return {**go_on(to), "id": eid, "label": label, "when": "advance", "default": default}


def _race_of(top):
    """scenepack.KNOWN_RACES' name for an actor, "" when unknown."""
    from . import clipcat
    stamp = utils.get_race_stamp(top).lower()
    if stamp.startswith("human"):
        return "Human"
    stamp = stamp[:-4] if stamp.endswith("race") else stamp      # an import stamps QuadrupedARace
    return next((n for n, path in clipcat.RACE_TEMPLATES.items() if path[0].lower() == stamp), "")


def _roles_from_actors(scene, sd):
    from . import scene_bl
    actors = sets_bl.scene_actors(scene)
    actors.sort(key=lambda a: 0 if a[2][:1] in "fm" else 1)     # people first, as FF's scenes have them
    sd.roles.clear()
    seen = {}
    for top, _rig, actor, _vco in actors:
        race = _race_of(top)
        human = actor[:1] in ("f", "m")
        base = "human" if human else "xeno"
        seen[base] = seen.get(base, 0) + 1
        role = sd.roles.add()
        scene_bl._filling[0] = True
        try:
            role.name = base if seen[base] == 1 else f"{base}{seen[base]}"
            role.race_pick = race.upper() if race.upper() in scene_bl.RACE_REFS else ('HUMAN' if human else 'CUSTOM')
        finally:
            scene_bl._filling[0] = False
        role.sex = {'f': 'FEMALE', 'm': 'MALE'}.get(actor[:1], 'ANY')
        role.actor = actor


def names_problem(*names):
    """Why typed names cannot be used, "" when they can."""
    for n in names:
        if not clipsets.clean_set(n) or not interact.slug(n):
            return "Type a name: letters and digits."
        if any(c not in "abcdefghijklmnopqrstuvwxyz0123456789_" for c in clipsets.clean_set(n)):
            return f"'{n}' has a sign a file name cannot take: use letters, digits and spaces."
        why = clipsets.name_problem(n)
        if why:
            return why[0].upper() + why[1:] + "."
    return ""


def new_problem(scene, name, idle):
    from . import scene_bl
    sd = scene.ssf_scene
    why = names_problem(name, idle)
    if why:
        return why
    if not sets_bl.scene_actors(scene):
        return "Bring in the actors first: every one in the file gets the idle."
    if sd.shape == 'TREE' and len(sd.stages):
        return (f"This file already has the interaction {sd.scene_name or sd.scene_id}. Add choices to its idles, or click "
                "New Scene in the Scene Builder first (the animations stay in the file).")
    if scene_bl.unwritten(sd):
        return (f"The Scene Builder holds {sd.scene_id or 'a scene'} with changes not in the pack yet: write it, or click "
                "New Scene there first.")
    return ""


def new_tree(context, name, idle, frames, arrive=0):
    """Make the interaction with its first idle, for every actor, from the poses they show now."""
    from . import scene_bl
    scene = context.scene
    sd = scene.ssf_scene
    why = new_problem(scene, name, idle)
    if why:
        raise Trouble(why)
    playset.stop(context)
    stem, idle_word = clipsets.clean_set(name), clipsets.clean_set(idle)
    held = {rig.name: gamepose_bl._held_pose(rig) for _t, rig, _a, _v in sets_bl.scene_actors(scene)}
    key = f"{stem}_{idle_word}"
    number = gamepose_bl.free_number(scene, key)
    arrive_key = f"{stem}_arrive"
    arrive_n = gamepose_bl.free_number(scene, arrive_key)
    longest = max(len(clipsets.compose(k, 99, p, a, v)) for k, p in ((key, "loop"), (arrive_key, ""))
                  for _t, _r, a, v in sets_bl.scene_actors(scene))
    if longest > NAME_MAX:
        raise Trouble("Those names are too long for Blender; use shorter ones.")
    stem_id = sd.scene_id.strip() if sd.scene_id.strip().endswith(".") else ""   # New Pack leaves "<pack>."
    if not stem_id and scene_bl.pack_path(sd):
        pack = os.path.basename(scene_bl.pack_path(sd)).split(".")[0]
        stem_id = f"{interact.slug(pack)}." if interact.slug(pack) else ""
    scene_bl.fill_scene(sd, {})
    sd.raw, sd.loaded_from = "", ""
    scene_bl.mark_clean(sd)
    sd.shape = 'TREE'
    sd.scene_id = stem_id + stem
    sd.scene_name = clipsets.title(stem, 1).rsplit(" ", 1)[0]
    sd.tree_name = stem
    _roles_from_actors(scene, sd)
    made = []
    if arrive:
        _add_piece(sd, "arrive", interact.MOVE, arrive_key, arrive_n, "", [go_on(idle_word)])
        made += make_actions(scene, arrive_key, arrive_n, "", held, held, arrive)
    _add_piece(sd, idle_word, interact.IDLE, key, number, "loop", [])
    made += make_actions(scene, key, number, "loop", held, held, frames)
    sd.entry = sd.stages[0].node_id
    scene.ssf_clip_naming = 'SET'
    show(context, len(sd.stages) - 1)
    check(scene)
    return made


WAYS = (
    ('ONCE', "Play once, come back", "One move that begins and ends in this idle, like giving a treat"),
    ('SET', "Start, Loop, End", "A move into a new idle that loops, and a choice there that leads back out"),
    ('GOTO', "Go to another idle", "Lead to an idle this interaction already has"),
    ('LEAVE', "End the scene", "The interaction is over"),
)


def way_pieces(sd, i, way, label, key, stop_label):
    """[(piece id, kind, part)] a choice makes, their ids free in this tree."""
    used = [st.node_id for st in sd.stages]
    prefix = sd.tree_name + "_" if sd.tree_name else ""
    base = key[len(prefix):] if prefix and key.startswith(prefix) and len(key) > len(prefix) else key
    if way == 'SET':
        n, stem = 1, base
        while any(x.lower() in {u.lower() for u in used} for x in (stem, stem + "_start", stem + "_end")):
            n += 1
            stem = f"{base}_{n}"
        return [(stem + "_start", interact.MOVE, "start"), (stem, interact.IDLE, "loop"), (stem + "_end", interact.MOVE, "end")]
    return [(interact.unique(base, used), interact.MOVE, "")]


def choice_problem(scene, i, way, label, key, number, stop_label="Stop", to="", move=True):
    sd = scene.ssf_scene
    if not 0 <= i < len(sd.stages) or sd.stages[i].piece_kind != interact.IDLE:
        return "Choices go on an idle."
    if not interact.slug(label):
        return "Type what the player reads, like Pet."
    if way == 'GOTO' and interact.index_of(pieces(sd), to) in (None, i):
        return "Pick the idle it leads to."
    if way == 'SET' and not interact.slug(stop_label):
        return "Type what the choice back out says, like Stop."
    if way in ('GOTO', 'LEAVE') and not move:
        return ""
    why = names_problem(key)
    if why:
        return why
    parts = ("start", "loop", "end") if way == 'SET' else ("",)
    for st in sd.stages:
        if (st.set_name, st.set_number) == (clipsets.clean_set(key), number) and st.set_part in parts:
            return f"{interact.title(st.node_id)} already plays {clipsets.title(key, number)}: change the Set or the Number."
    if not cast_of(scene, sd.stages[i]):
        return (f"{interact.title(sd.stages[i].node_id)} has no animation in this file, so there is no pose to begin from. "
                "Bring its clip into Blender first (Pack Browser), or lead to another idle without a move.")
    longest = max((len(clipsets.compose(key, number, p, a, v)) for p in parts
                   for _t, _r, a, v in sets_bl.scene_actors(scene)), default=0)
    return "Those names are too long for Blender; use shorter ones." if longest > NAME_MAX else ""


def add_choice(context, i, way, label, key="", number=1, frames=60, loop_frames=60, end_frames=60, to="",
               move=True, stop_label="Stop", needs="", finish=False):
    """Add a choice to idle i and make what it leads to. Returns (names made, names used as they were)."""
    scene = context.scene
    sd = scene.ssf_scene
    key = clipsets.clean_set(key)
    why = choice_problem(scene, i, way, label, key, number, stop_label, to, move) or interact.fact_problem(needs)
    if why:
        raise Trouble(why)
    playset.stop(context)
    here = sd.stages[i]
    home = here.node_id
    eid = interact.unique(interact.slug(label), [e.edge_id for e in here.edges])
    first_one = not any(e.default for e in here.edges)
    made, used = [], []
    goal = interact.END if way == 'LEAVE' else to
    new = []
    if way in ('ONCE', 'SET') or move:
        with Poser(scene) as p:
            held = p.held(cast_of(scene, here))
            there = held
            if way == 'GOTO':
                cast = cast_of(scene, sd.stages[interact.index_of(pieces(sd), to)])
                there = p.held(cast) if cast else held
        new = way_pieces(sd, i, way, label, key, stop_label)
        lengths = {"start": frames, "loop": loop_frames, "end": end_frames, "": frames}
        for piece_id, kind, part in new:
            before = [x[2].name for x in sets_bl.set_actions(scene, key, number)[0] if x[3] == part]
            made += make_actions(scene, key, number, part, held, there, lengths[part])
            used += before
            if way == 'SET' and part == "start":
                edges = [go_on(new[1][0])]
            elif way == 'SET' and part == "loop":
                edges = [choice(interact.slug(stop_label), stop_label.strip(), new[2][0], default=True)]
            else:
                edges = [go_on(home if way in ('ONCE', 'SET') else goal)]
            _add_piece(sd, piece_id, kind, key, number, part, edges)
        here = sd.stages[i]      # adding to a collection can move its items
    e = here.edges.add()
    e.edge_id, e.label, e.to, e.when = eid, label.strip(), new[0][0] if new else goal, "advance"
    e.default, e.needs, e.finish = first_one, needs.strip().lower(), finish
    check(scene)
    return made, used


def prune(sd):
    """Take out the pieces nothing leads to any more; returns their titles. The animations stay in the file."""
    found = pieces(sd)
    keep = interact.reachable(found, sd.entry)
    gone = [i for i in range(len(found)) if i not in keep]
    for i in reversed(gone):
        sd.stages.remove(i)
    return [interact.title(found[i]["id"]) for i in gone]


# ---------------------------------------------------------------------------------------------
# Play: the interaction in the viewport, its choices clickable
# ---------------------------------------------------------------------------------------------

def _smooth(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3.0 - 2.0 * x)


def _pose_now(rigs):
    return {rig: ({p.name: tuple(tuple(getattr(p, k)) for k in playset._POSE_PROPS) for p in rig.pose.bones},
                  tuple(tuple(getattr(rig, k)) for k in playset._POSE_PROPS)) for rig in rigs}


def _ease(owner, was, w):
    """The owner's channels, w of the way from `was` to what they are now."""
    from mathutils import Euler, Quaternion, Vector
    loc, quat, euler, _aa, scale = was
    owner.location = Vector(loc).lerp(owner.location, w)
    owner.scale = Vector(scale).lerp(owner.scale, w)
    if owner.rotation_mode == 'QUATERNION':
        a, b = Quaternion(quat), owner.rotation_quaternion.copy()
        if a.magnitude > 1e-6 and b.magnitude > 1e-6:
            owner.rotation_quaternion = a.normalized().slerp(b.normalized(), w)
    elif owner.rotation_mode != 'AXIS_ANGLE':
        order = owner.rotation_mode
        a, b = Euler(euler, order).to_quaternion(), owner.rotation_euler.to_quaternion()
        owner.rotation_euler = a.slerp(b, w).to_euler(order, owner.rotation_euler)


def _mix(st):
    w = st["walk"]
    if w["from"] is None:
        return
    share = _smooth((w["now"] - w["blend0"]) / BLEND_S)
    if share >= 1.0:
        w["from"] = None
        return
    for rig, (bones, own) in w["from"].items():
        for pb in rig.pose.bones:
            _ease(pb, bones[pb.name], share)
        _ease(rig, own, share)


def _enter(st, i, t):
    """Piece i begins at t seconds."""
    w = st["walk"]
    w["piece"], w["t0"], w["pending"], w["passes"] = i, t, None, 0
    w["path"].append(w["tree"][i]["id"])
    cast = w["casts"][i]
    f0, f1 = _span(cast) if cast else (1, 1 + int(st["fps"]))
    st["segs"] = [{"cast": {x[1]: x[2] for x in cast}, "f0": f0, "f1": f1}]
    st["seg"], st["shown"] = 0, False


def _begin_blend(st, t):
    w = st["walk"]
    w["from"], w["blend0"] = _pose_now(st["snap"]["rigs"]), t


def _take(st, n, t):
    """Choice n of the idle playing, at t seconds. False when it ends the scene."""
    w = st["walk"]
    to = w["tree"][w["piece"]]["edges"][n]["to"]
    k = interact.index_of(w["tree"], to)
    if k is None:
        return False
    _begin_blend(st, t)
    _enter(st, k, t)
    return True


def _step(st, t):
    """Show the interaction t seconds after Play. False once it has ended."""
    w = st["walk"]
    w["now"] = t
    if w["over"]:
        return False
    for _guard in range(200):
        seg = st["segs"][0]
        length = max(1, seg["f1"] - seg["f0"]) / st["fps"]
        if t - w["t0"] < length:
            break
        piece, ended = w["tree"][w["piece"]], w["t0"] + length
        if piece["kind"] == interact.IDLE:
            if w["pending"] is not None:
                if not _take(st, w["pending"], ended):
                    return False
            else:
                w["t0"], w["passes"] = ended, w["passes"] + 1     # the loop again
            continue
        go = interact.onward(piece)
        k = interact.index_of(w["tree"], go["to"]) if go else None
        if k is None:
            return False
        _begin_blend(st, ended)
        _enter(st, k, ended)
    seg = st["segs"][0]
    frame = min(seg["f1"], seg["f0"] + int((t - w["t0"]) * st["fps"] + 1e-6))
    if frame != st["frame"] or not st["shown"] or w["from"] is not None:
        st["frame"], st["shown"] = frame, True
        playset._pose(st, 0, frame)
        playset._headers(_now(st) + "   (choices and Stop: SF Model, Interaction)")
    return True


def _now(st):
    w = st["walk"]
    piece = w["tree"][w["piece"]]
    text = f"Playing {interact.title(piece['id'])}, frame {st['frame']}"
    if w["pending"] is not None:
        text += f"; {piece['edges'][w['pending']]['label']} when the loop ends"
    return text


def walking():
    st = playset._state
    return st if st is not None and "walk" in st else None


def start_play(context, i, timer=True):
    playset.stop(context)
    scene = context.scene
    sd = scene.ssf_scene
    tree = pieces(sd)
    casts = [cast_of(scene, st) for st in sd.stages]
    if not casts[i]:
        raise Trouble(f"{interact.title(tree[i]['id'])} has no animation in this file to play.")
    none = [interact.title(p["id"]) for p, c in zip(tree, casts) if not c]
    lines = [f"No animation in this file, so the actors hold still for a second: {', '.join(none)}"] if none else []
    rigs = [rig for _t, rig, _a, _v in sets_bl.scene_actors(scene)]
    st = {"scene": scene, "title": sd.scene_name or sd.scene_id, "segs": [], "lines": lines,
          "snap": playset._capture(scene, rigs), "fps": scene.render.fps / (scene.render.fps_base or 1.0),
          "t0": time.perf_counter(), "seg": 0, "frame": -1, "shown": False, "cache": {},
          "step": _step, "now": _now, "mix": _mix,
          "walk": {"tree": tree, "casts": casts, "piece": i, "t0": 0.0, "pending": None, "passes": 0, "path": [],
                   "from": None, "blend0": 0.0, "now": 0.0, "over": False}}
    _enter(st, i, 0.0)
    playset._state = st
    _step(st, 0.0)
    if timer:
        bpy.app.timers.register(playset._tick, first_interval=playset.TIMER_S)
    return st


def press(scene, n, t=None):
    """A choice clicked while playing. Raises Trouble when the player could not take it now."""
    st = walking()
    if st is None:
        raise Trouble("Nothing is playing.")
    w = st["walk"]
    piece = w["tree"][w["piece"]]
    if piece["kind"] != interact.IDLE or not 0 <= n < len(piece["edges"]) or not interact.is_choice(piece["edges"][n]):
        raise Trouble("No choices during a move.")
    e = piece["edges"][n]
    if e["needs"] and not scene.ssf_play_needs:
        raise Trouble(f"{e['label']} needs {e['needs']}: tick Needs Met to try it.")
    if e["finish"]:
        w["pending"] = n
        return
    t = time.perf_counter() - st["t0"] if t is None else t
    if not _take(st, n, t):
        w["over"] = True


# ---------------------------------------------------------------------------------------------
# Operators
# ---------------------------------------------------------------------------------------------

class SSF_OT_PieceShow(bpy.types.Operator):
    """Work on this piece: every actor on its animation, the timeline on its frames. A piece nobody has animated takes the poses beside it"""
    bl_idname = "scene_forge.piece_show"
    bl_label = "Show Piece"
    bl_options = {'REGISTER', 'UNDO'}
    index: bpy.props.IntProperty()

    def execute(self, context):
        sd = context.scene.ssf_scene
        if not 0 <= self.index < len(sd.stages):
            return {'CANCELLED'}
        try:
            switched, missing, frames = show(context, self.index)
        except Trouble as err:
            self.report({'WARNING'}, str(err))
            return {'CANCELLED'}
        text = f"{interact.title(sd.stages[self.index].node_id)}: {len(switched)} actor(s), frames {frames[0]} to {frames[1]}"
        if missing:
            text += ". No animation of it for " + ", ".join(utils.actor_label(context.scene.objects[t]) for t in missing)
        self.report({'WARNING'} if missing else {'INFO'}, text)
        return {'FINISHED'}


_idle_items = []      # Blender needs the enum strings kept alive


def idle_items(self, context):
    sd = context.scene.ssf_scene
    _idle_items[:] = [(st.node_id, interact.title(st.node_id), "") for i, st in enumerate(sd.stages)
                      if st.piece_kind == interact.IDLE and i != self.index] or [('NONE', "(no other idle yet)", "")]
    return _idle_items


_filling = [False]     # the box fills its own fields: their update callbacks wait


def _fill_in(op, **values):
    _filling[0] = True
    try:
        for k, v in values.items():
            setattr(op, k, v)
    finally:
        _filling[0] = False


def _suggest(self, context):
    """The Set and Number follow the label until he types his own."""
    if self.typed_set or _filling[0]:
        return
    sd = context.scene.ssf_scene
    word = interact.slug(self.label)
    own = "_".join(w for w in (sd.tree_name, word) if w) if word else ""
    # a set he has already under the bare word (pet_1) is offered before a new siren_pet
    parts = {"start", "loop", "end"} if self.way == 'SET' else {""}
    have = {(p.set, p.part) for p in (clipsets.parse(a.name) for a in bpy.data.actions)}
    if word and not any((own, x) in have for x in parts) and any((word, x) in have for x in parts):
        own = word
    _fill_in(self, set_name=own)
    _renumber(self, context)


def _renumber(self, context):
    key = clipsets.clean_set(self.set_name)
    if not key:
        return
    sd = context.scene.ssf_scene
    taken = {st.set_number for st in sd.stages if st.set_name == key}
    parts = ("start", "loop", "end") if self.way == 'SET' else ("",)
    # animations of that name he has already, not in the tree yet, are used; else the next free number
    have = sorted({p.number for p in (clipsets.parse(a.name) for a in bpy.data.actions) if p.set == key and p.part in parts})
    free = [n for n in have if n not in taken]
    _fill_in(self, number=free[0] if free else gamepose_bl.free_number(context.scene, key))


def _way(self, context):
    _suggest(self, context)
    _renumber(self, context)


def _set_typed(self, context):
    if _filling[0]:
        return
    self.typed_set = True
    _renumber(self, context)


class SSF_OT_ChoiceAdd(bpy.types.Operator):
    """Add a choice the player gets in this idle, with the animations it needs for every actor"""
    bl_idname = "scene_forge.choice_add"
    bl_label = "Add Choice"
    bl_options = {'REGISTER', 'UNDO'}

    index: bpy.props.IntProperty(options={'HIDDEN'})
    label: bpy.props.StringProperty(name="Choice", description="What the player reads, e.g. Give Treat", update=_suggest)
    way: bpy.props.EnumProperty(name="It Will", items=WAYS, default='ONCE', update=_way)
    set_name: bpy.props.StringProperty(name="Set", update=_set_typed,
                                       description="The animations' name. A set you have in this file already is used as it is")
    number: bpy.props.IntProperty(name="Number", default=1, min=1)
    typed_set: bpy.props.BoolProperty(default=False, options={'HIDDEN'})
    frames: bpy.props.IntProperty(name="Length", default=60, min=2, max=100000)
    loop_frames: bpy.props.IntProperty(name="Loop", default=60, min=2, max=100000)
    end_frames: bpy.props.IntProperty(name="End", default=60, min=2, max=100000)
    stop_label: bpy.props.StringProperty(name="Way Back Out", default="Stop", description="The choice in the new idle that leads back here")
    to: bpy.props.EnumProperty(name="Idle", items=idle_items)
    move: bpy.props.BoolProperty(name="With a move", default=True,
                                 description="Off: straight there, the game blends the poses over 0.4 seconds")
    needs: bpy.props.StringProperty(name="Needs", description="Greyed for the player until the mod says this is so, "
                                                              "e.g. treat or treats>=1. Blank: always there")
    finish: bpy.props.BoolProperty(name="Finish the loop first",
                                   description="The loop now playing runs out before this begins. For longer loops")

    def invoke(self, context, _event):
        _fill_in(self, typed_set=False, label="", set_name="")
        return context.window_manager.invoke_props_dialog(self, width=440)

    def _to(self):
        return "" if self.way != 'GOTO' or self.to in ("", 'NONE') else self.to

    def draw(self, context):
        sd = context.scene.ssf_scene
        layout = self.layout
        if not 0 <= self.index < len(sd.stages):
            return
        here = interact.title(sd.stages[self.index].node_id)
        layout.label(text=f"In {here}, the player can:", icon=ICONS[interact.IDLE])
        look.fields(layout).prop(self, "label")
        col = layout.column(align=True)
        col.prop(self, "way", expand=True)
        col = look.fields(layout)
        if self.way == 'GOTO':
            col.prop(self, "to")
        if self.way in ('GOTO', 'LEAVE'):
            col.prop(self, "move")
        makes = self.way in ('ONCE', 'SET') or self.move
        if makes:
            col.prop(self, "set_name")
            col.prop(self, "number")
            if self.way == 'SET':
                row = col.row(align=True)
                row.prop(self, "frames", text="Start")
                row.prop(self, "loop_frames")
                row.prop(self, "end_frames")
                col.prop(self, "stop_label")
            else:
                col.prop(self, "frames")
        col.prop(self, "needs")
        col.prop(self, "finish")
        box = look.section(layout, "It Will Make", 'ACTION')
        if not self.label.strip():
            look.note(box, context, "Type the choice first", 'INFO')
            return
        why = choice_problem(context.scene, self.index, self.way, self.label, clipsets.clean_set(self.set_name), self.number,
                             self.stop_label, self._to(), self.move) or interact.fact_problem(self.needs)
        if why:
            look.note(box, context, why, 'ERROR')
            return
        if not makes:
            look.note(box, context, "No animation: it goes " + ("to " + interact.title(self._to()) if self.way == 'GOTO'
                                                                else "straight to the end"), 'INFO')
            return
        key = clipsets.clean_set(self.set_name)
        there = {(x[0].name, x[3]) for x in sets_bl.set_actions(context.scene, key, self.number)[0]}
        parts = ("start", "loop", "end") if self.way == 'SET' else ("",)
        for top, _rig, actor, vco in sets_bl.scene_actors(context.scene):
            box.label(text=utils.actor_label(top), icon='ARMATURE_DATA')
            for part in parts:
                box.label(text=clipsets.compose(key, self.number, part, actor, vco)
                          + ("  (in this file: used as it is)" if (top.name, part) in there else ""), icon='BLANK1')

    def execute(self, context):
        scene = context.scene
        sd = scene.ssf_scene
        try:
            made, used = add_choice(context, self.index, self.way, self.label, self.set_name, self.number, self.frames,
                                    self.loop_frames, self.end_frames, self._to(), self.move, self.stop_label, self.needs,
                                    self.finish)
        except Trouble as err:
            self.report({'WARNING'}, str(err))
            return {'CANCELLED'}
        text = f"{self.label.strip()} added to {interact.title(sd.stages[self.index].node_id)}"
        if made:
            text += f"; {len(made)} animation(s) made, each begins and ends where the idles are"
        if used:
            text += f"; used as they were: {', '.join(used)}"
        self.report({'INFO'}, text)
        return {'FINISHED'}


class SSF_OT_ChoiceEdit(bpy.types.Operator):
    """Change this choice: its words, whether Space takes it, what it needs, whether the loop runs out first, or take it out"""
    bl_idname = "scene_forge.choice_edit"
    bl_label = "Choice"
    bl_options = {'REGISTER', 'UNDO'}

    index: bpy.props.IntProperty(options={'HIDDEN'})
    edge: bpy.props.IntProperty(options={'HIDDEN'})
    label: bpy.props.StringProperty(name="Choice", description="What the player reads")
    default: bpy.props.BoolProperty(name="On Space", description="The Advance key takes this choice. One per idle")
    finish: bpy.props.BoolProperty(name="Finish the loop first",
                                   description="The loop now playing runs out before this begins. For longer loops")
    needs: bpy.props.StringProperty(name="Needs", description="Greyed for the player until the mod says this is so, "
                                                              "e.g. treat or treats>=1. Blank: always there")
    remove: bpy.props.BoolProperty(name="Take this choice out", description="With the pieces only it leads to. "
                                                                           "Their animations stay in the file")

    def _edge(self, context):
        sd = context.scene.ssf_scene
        try:
            return sd.stages[self.index], sd.stages[self.index].edges[self.edge]
        except IndexError:
            return None, None

    def invoke(self, context, _event):
        _st, e = self._edge(context)
        if e is None:
            return {'CANCELLED'}
        self.label, self.default, self.finish, self.needs, self.remove = e.label, e.default, e.finish, e.needs, False
        return context.window_manager.invoke_props_dialog(self, width=380)

    def draw(self, context):
        _st, e = self._edge(context)
        if e is None:
            return
        col = look.fields(self.layout)
        body = col.column()
        body.enabled = not self.remove
        body.prop(self, "label")
        body.prop(self, "default")
        body.prop(self, "finish")
        body.prop(self, "needs")
        why = interact.fact_problem(self.needs)
        if why:
            look.note(self.layout, context, why, 'ERROR')
        look.note(self.layout, context, f"Its id for mods is {e.edge_id}; that stays when the words change", 'INFO')
        look.fields(self.layout).prop(self, "remove")

    def execute(self, context):
        sd = context.scene.ssf_scene
        st, e = self._edge(context)
        if e is None:
            return {'CANCELLED'}
        playset.stop(context)
        if self.remove:
            label = e.label
            st.edges.remove(self.edge)
            gone = prune(sd)
            check(context.scene)
            self.report({'INFO'}, f"{label} taken out" + (f", with {', '.join(gone)}; their animations are still in the file"
                                                          if gone else ""))
            return {'FINISHED'}
        why = "Type what the player reads, like Pet." if not self.label.strip() else interact.fact_problem(self.needs)
        if why:
            self.report({'WARNING'}, why)
            return {'CANCELLED'}
        e.label, e.finish, e.needs = self.label.strip(), self.finish, self.needs.strip().lower()
        if self.default:
            for n, other in enumerate(st.edges):
                other.default = n == self.edge
        else:
            e.default = False
        return {'FINISHED'}


class SSF_OT_PieceMatch(bpy.types.Operator):
    """Key this piece's ends to the idles beside it, for every actor: a move's first and last frame, an idle's last frame to its first. The keys in between stay"""
    bl_idname = "scene_forge.piece_match"
    bl_label = "Match"
    bl_options = {'REGISTER', 'UNDO'}
    index: bpy.props.IntProperty()

    def execute(self, context):
        scene = context.scene
        sd = scene.ssf_scene
        if not 0 <= self.index < len(sd.stages):
            return {'CANCELLED'}
        try:
            match(scene, self.index)
        except Trouble as err:
            self.report({'WARNING'}, str(err))
            return {'CANCELLED'}
        scene.frame_set(scene.frame_current)
        check(scene)
        left = sd.stages[self.index].status
        name = interact.title(sd.stages[self.index].node_id)
        self.report({'WARNING'} if left else {'INFO'}, f"{name}: " + (left if left else "its ends meet the idles now"))
        return {'FINISHED'}


class SSF_OT_PiecesCheck(bpy.types.Operator):
    """Compare every move's first and last frame with the idles beside it, and every idle's last frame with its first. Changes nothing in the animations"""
    bl_idname = "scene_forge.pieces_check"
    bl_label = "Check Poses"
    bl_options = {'REGISTER'}

    def execute(self, context):
        sd = context.scene.ssf_scene
        check(context.scene)
        bad = [st for st in sd.stages if st.status not in ("", FRESH)]
        self.report({'WARNING'} if bad else {'INFO'}, f"{len(bad)} piece(s) do not meet" if bad else "Every piece meets the ones beside it")
        return {'FINISHED'}


class SSF_OT_PlayInteraction(bpy.types.Operator):
    """Play from the first piece, or from the one shown, as the game would: idles loop until you click a choice, and pieces blend over 0.4 seconds. Stop puts everything back"""
    bl_idname = "scene_forge.play_interaction"
    bl_label = "Play Interaction"
    bl_options = {'REGISTER'}
    here: bpy.props.BoolProperty(default=False, options={'SKIP_SAVE'})

    def execute(self, context):
        sd = context.scene.ssf_scene
        i = shown(context.scene) if self.here else interact.index_of(pieces(sd), sd.entry)
        if i is None:
            self.report({'WARNING'}, "The Target is not on a piece of the interaction." if self.here else "No interaction in this file yet.")
            return {'CANCELLED'}
        try:
            start_play(context, i)
        except Trouble as err:
            self.report({'WARNING'}, str(err))
            return {'CANCELLED'}
        return {'FINISHED'}


class SSF_OT_PlayChoice(bpy.types.Operator):
    """Take this choice, as the player would"""
    bl_idname = "scene_forge.play_choice"
    bl_label = "Choose"
    bl_options = {'REGISTER'}
    edge: bpy.props.IntProperty()

    def execute(self, context):
        try:
            press(context.scene, self.edge)
        except Trouble as err:
            self.report({'INFO'}, str(err))
            return {'CANCELLED'}
        return {'FINISHED'}


class SSF_OT_ExportInteraction(utils.OverwriteAsk, bpy.types.Operator):
    """Write every piece's clips for every actor, put them in the scene, save this file, and write the scene to the pack"""
    bl_idname = "scene_forge.export_interaction"
    bl_label = "Save/Export Interaction"
    bl_options = {'REGISTER'}

    def planned_paths(self, context):
        folder, problem = utils.resolve_export_dir(context.scene)
        if problem:
            return []
        return [os.path.join(folder, clipsets.compose(st.set_name, st.set_number, st.set_part, x[4], x[5]) + ".gltf")
                for st in context.scene.ssf_scene.stages for x in cast_of(context.scene, st)]

    def execute(self, context):
        try:
            text, bad = export(context)
        except Trouble as err:
            self.report({'WARNING'}, str(err))
            return {'CANCELLED'}
        self.report({'WARNING'} if bad else {'INFO'}, text)
        return {'FINISHED'}


def _role_for(sd, actor, race, taken):
    """The index of the role an actor plays: the one with its token, else the first free one of its race."""
    from . import scene_bl
    i = next((i for i, r in enumerate(sd.roles) if r.actor == actor and i not in taken), None)
    if i is None:
        i = next((i for i, r in enumerate(sd.roles) if not r.actor and i not in taken and scene_bl.race_name(r) == race), None)
    return i


def export(context):
    """(what was done, whether anything needs a look). Raises Trouble with nothing written."""
    from . import cues_bl, scene_bl
    scene = context.scene
    sd = scene.ssf_scene
    playset.stop(context)
    if sd.shape != 'TREE' or not len(sd.stages):
        raise Trouble("No interaction in this file yet: New Animation > Interaction.")
    export_dir, problem = utils.resolve_export_dir(scene)
    if problem or not os.path.isdir(export_dir):
        raise Trouble(problem or "The export folder does not exist!")
    pack = scene_bl.pack_path(sd)
    if pack and os.path.isfile(pack) and scenepack.clip_ref(pack, os.path.join(export_dir, "x.gltf")) is None:
        raise Trouble(f"The Export Path is outside the pack's folder ({scenepack.data_root(pack)}), so the scene could not "
                      "list the clips. Pick a folder inside it on SF Export.")
    folder = sets_bl.source_folder(scene)
    rule = clipsets.source_blend(folder, sd.tree_name or clipsets.clean_set(interact.slug(sd.scene_id)), 1)
    if scene.ssf_set_save_mode == 'THIS':
        how, why = clipsets.save_plan_this(bpy.data.filepath, rule)
        source = bpy.data.filepath or rule
    else:
        source = rule
        how, why = clipsets.save_plan(bpy.data.filepath, source, clipsets.copied_from(folder, source))
    if how == 'REFUSE':
        raise Trouble(f"Nothing written: {why}.")
    tree_wrong = interact.problems(pieces(sd), sd.entry)
    if tree_wrong:
        raise Trouble("Nothing written: " + "; ".join(tree_wrong) + ".")
    for i in range(len(sd.stages)):
        settle(scene, i)
    check(scene)
    jobs = [(i, st, cast_of(scene, st)) for i, st in enumerate(sd.stages)]
    if not any(cast for _i, _st, cast in jobs):
        raise Trouble("Nothing written: none of its pieces has an animation in this file.")
    roles, lost = {}, []
    for top, _rig, actor, _vco in sets_bl.scene_actors(scene):
        if not any(x[0] == top for _i, _st, cast in jobs for x in cast):
            continue
        k = _role_for(sd, actor, _race_of(top), roles.values())
        if k is None:
            lost.append(utils.actor_label(top))
        else:
            roles[top.name] = k
    if lost:
        raise Trouble(f"Nothing written: no role in the Scene Builder for {', '.join(lost)}. Add one of its race there.")
    if context.active_object is not None and context.active_object.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    keep_frame = scene.frame_current
    cues_bl.sync_markers(scene)
    every = [x for _i, _st, cast in jobs for x in cast]
    held = sets_bl.same_joints(scene, every)      # OSF only blends between clips with the same joints
    by_actor, written, notes, failed = {}, [], [], []
    # Pivot at Contact Point finds one point per set; an interaction has several sets and a role has one
    # offset, so the actors would jump between pieces. Every clip is written from where they stand here.
    pivot = bool(scene.ssf_contact_pivot)
    unlined = []
    if pivot:
        scene["ssf_contact_pivot"] = False
        unlined = [r.name for r in sd.roles if r.use_offset]
    try:
        for _i, st, cast in jobs:
            if not cast:
                continue
            lanes = [sets_bl.cues_of_part(scene, cast, x[2], x[3]) for x in cast]
            w, n, f, size = sets_bl.write_plan(context, export_dir, st.set_name, st.set_number, cast, lanes, held, by_actor,
                                               interact.title(st.node_id))
            written, notes, failed = written + w, notes + n, failed + f
            if size:
                notes.append(size)
    finally:
        if pivot:
            scene["ssf_contact_pivot"] = True
    scene.frame_set(keep_frame)
    folders.remember("clips", export_dir)
    have = {os.path.normcase(os.path.abspath(p)) for p in written}
    unlisted = False
    for _i, st, cast in jobs:
        for top, _rig, _act, part, actor, vco in cast:
            path = os.path.join(export_dir, clipsets.compose(st.set_name, st.set_number, part, actor, vco) + ".gltf")
            if os.path.normcase(os.path.abspath(path)) not in have:
                continue
            ref = scenepack.clip_ref(pack, path) if pack else None
            if ref is None:
                unlisted = True
                continue
            while len(st.clips) <= roles[top.name]:
                st.clips.add()
            st.clips[roles[top.name]].path = ref
            sd.roles[roles[top.name]].actor = actor
    refs = [r for r in (scenepack.clip_ref(pack, p) for p in written) if r] if pack else []
    if refs:
        clipsets.record_sources(pack, refs, source)
        sets_bl._sidecar_cache.clear()
    warned = sets_bl.joint_layout_warnings(by_actor)
    wrote = ""
    if failed:
        wrote = "the scene was not written to the pack, because of the failed clip(s)"
    elif unlisted or not pack:
        wrote = "no pack picked in the Scene Builder, so the scene is not in a pack yet"
    else:
        try:
            done = bpy.ops.scene_forge.scene_write('EXEC_DEFAULT') == {'FINISHED'}
        except RuntimeError as err:       # an operator's ERROR report raises when run from a script
            done, wrote = False, str(err).strip().replace("Error: ", "")
        wrote = f"{sd.scene_id} written to {os.path.basename(pack)}" if done else (
            f"the scene was NOT written to the pack: {wrote or 'see the text ' + scene_bl.PREVIEW_TEXT}")
    os.makedirs(folder, exist_ok=True)
    folders.remember("sources", folder)
    open_file = bpy.data.filepath
    if how == 'SAVE':
        bpy.ops.wm.save_mainfile()
    elif how == 'SAVE_AS':
        bpy.ops.wm.save_as_mainfile(filepath=source)
    else:
        bpy.ops.wm.save_as_mainfile(filepath=source, copy=True)
        clipsets.note_copy(folder, source, open_file)
    say = status_lines(sd)
    lines = [f"{len(failed)} CLIP(S) FAILED the clip check and were not written: " + "; ".join(failed)] if failed else []
    lines += [f"{sd.scene_name or sd.scene_id}: {len(written)} clip(s) written", wrote, f"file saved: {why}"]
    if pivot:
        lines.append("written without Pivot at Contact Point, so the actors stay lined up from piece to piece")
    if unlined:
        say.append(f"the role(s) {', '.join(unlined)} have an Offset from a pivoted clip; untick it, the clips no longer need it")
    lines += [f"to check: {s}" for s in say] + [f"WARNING: {w}" for w in warned]
    text = bpy.data.texts.get("Scene Forge sets") or bpy.data.texts.new("Scene Forge sets")
    text.write("\n".join(lines + notes) + "\n\n")
    return utils.long_report(lines, "Save/Export Interaction"), bool(failed or say or warned or "not" in wrote.lower())


# ---------------------------------------------------------------------------------------------
# Panels
# ---------------------------------------------------------------------------------------------

def draw_new(op, context, layout, col):
    """New Animation's box for the kind Interaction."""
    scene = context.scene
    col.prop(op, "set_name", text="Name")
    col.prop(op, "idle_name")
    col.prop(op, "frames")
    col.prop(op, "arrive")
    box = look.section(layout, "It Will Make", 'ACTION')
    why = new_problem(scene, op.set_name, op.idle_name)
    if why:
        look.note(box, context, why, 'ERROR')
        return
    stem = clipsets.clean_set(op.set_name)
    key = f"{stem}_{clipsets.clean_set(op.idle_name)}"
    for top, _rig, actor, vco in sets_bl.scene_actors(scene):
        box.label(text=utils.actor_label(top), icon='ARMATURE_DATA')
        if op.arrive:
            box.label(text=clipsets.compose(stem + "_arrive", gamepose_bl.free_number(scene, stem + "_arrive"), "", actor, vco), icon='BLANK1')
        box.label(text=clipsets.compose(key, gamepose_bl.free_number(scene, key), "loop", actor, vco), icon='BLANK1')
    look.note(box, context, "From the pose each actor shows now. Then add choices to the idle in the Interaction box.", 'INFO')


def run_new(op, context):
    try:
        made = new_tree(context, op.set_name, op.idle_name, op.frames, op.frames if op.arrive else 0)
    except Trouble as err:
        op.report({'WARNING'}, str(err))
        return {'CANCELLED'}
    op.report({'INFO'}, f"Interaction {context.scene.ssf_scene.scene_name} made: {', '.join(made)}. Add choices to its idle next")
    return {'FINISHED'}


ICONS = {interact.IDLE: 'FILE_REFRESH', interact.MOVE: 'FORWARD'}


def short_name(st, label=""):
    """A piece's name on its button: the choice above it says the rest."""
    if st.set_part in ("start", "end") and st.node_id.endswith("_" + st.set_part):
        return st.set_part.capitalize()
    if st.piece_kind == interact.MOVE and label and interact.slug(label) == st.node_id:
        return "Plays Once"
    return interact.title(st.node_id)


def draw_tree(layout, context):
    """The outline: idles and moves as buttons, each idle's choices under it."""
    scene = context.scene
    sd = scene.ssf_scene
    found = pieces(sd)
    now = shown(scene)
    col = layout.column(align=True)
    under = {}       # piece -> the words of the choice that leads to it, for a short name on its button
    for p in found:
        for e in p["edges"]:
            k = interact.index_of(found, e["to"]) if interact.is_choice(e) else None
            if k is not None:
                under.setdefault(k, e["label"])
    for depth, i, n, then in interact.outline(found, sd.entry):
        row = col.row(align=True)
        for _ in range(depth):       # one wide separator would also be a tall one
            row.separator(factor=1.0)
        goes = "" if not then else (", ends" if then == interact.END else f", to {interact.title(then)}")
        if n is None:
            st = sd.stages[i]
            name = short_name(st, under.get(i, ""))
            if name == "Plays Once" and any(sd.stages[k].node_id == then for k in interact.into(found, i)):
                goes = ""        # back to the idle it is drawn under
            row.operator("scene_forge.piece_show", text=name + goes, depress=(i == now),
                         icon=ICONS.get(st.piece_kind, 'DOT')).index = i
            if st.status == FRESH:
                row.label(text="", icon='KEYFRAME')
            elif st.status:
                sub = row.row(align=True)
                sub.alert = True
                sub.operator("scene_forge.piece_match", text="", icon='ERROR').index = i
            if st.piece_kind == interact.IDLE:
                row.operator("scene_forge.choice_add", text="", icon='ADD').index = i
        else:
            e = found[i]["edges"][n]
            row.alignment = 'LEFT'
            op = row.operator("scene_forge.choice_edit", text=f"{e['label'] or e['id']}{goes}", emboss=False,
                              icon='EVENT_SPACEKEY' if e["default"] else 'DISCLOSURE_TRI_RIGHT')
            op.index, op.edge = i, n
            if e["needs"]:
                row.label(text="", icon='LOCKED')
            if e["finish"]:
                row.label(text="", icon='SORTTIME')
    bad = [st for st in sd.stages if st.status not in ("", FRESH)]
    for st in bad[:4]:
        look.note(layout, context, f"{interact.title(st.node_id)} {st.status}", 'ERROR', inset=95)
    if bad:
        look.note(layout, context, "The red button keys the ends to meet; the keys between stay", 'INFO', inset=95)
    look.tip(layout, context, "A round arrow is an idle, a straight one a move. + adds a choice to an idle; click a choice "
                              "to change it. Key mark: not animated yet, it follows the poses beside it. Lock: it needs "
                              "something. Hourglass: the loop finishes first")


def draw_play(layout, context):
    body = look.section(layout, "Play the Interaction", 'PLAY')
    st = walking()
    if st is None:
        row = look.buttons(body)
        row.operator("scene_forge.play_interaction", icon='PLAY')
        row.operator("scene_forge.play_interaction", text="From Here").here = True
        return
    w = st["walk"]
    piece = w["tree"][w["piece"]]
    body.label(text=interact.title(piece["id"]), icon=ICONS[piece["kind"]])
    if piece["kind"] == interact.IDLE:
        col = body.column(align=True)
        for n, e in enumerate(piece["edges"]):
            if not interact.is_choice(e):
                continue
            row = col.row(align=True)
            row.enabled = not e["needs"] or context.scene.ssf_play_needs
            text = e["label"] or e["id"]
            if e["needs"] and not context.scene.ssf_play_needs:
                text += f" (needs {e['needs']})"
            row.operator("scene_forge.play_choice", text=text, depress=w["pending"] == n).edge = n
    else:
        look.note(body, context, "A move: no choices until the next idle", 'INFO')
    if any(e["needs"] for p in w["tree"] for e in p["edges"]):
        body.prop(context.scene, "ssf_play_needs")
    look.button(body, "scene_forge.play_stop", text="Stop Playing", icon='SNAP_FACE', main=True)
    for line in st["lines"]:
        look.note(body, context, line, 'INFO')


def draw_model(layout, context):
    """SF Model's Interaction box (only while the file has one)."""
    scene = context.scene
    sd = scene.ssf_scene
    if sd.shape != 'TREE' or not len(sd.stages):
        return
    body = look.section(layout, f"Interaction: {sd.scene_name or sd.scene_id}", 'OUTLINER')
    draw_tree(body, context)
    look.button(body, "scene_forge.pieces_check", icon='CHECKMARK')
    draw_play(layout, context)


def draw_builder(layout, context):
    """The Scene Builder's half for an interaction: the outline, then each piece's clips and cues."""
    from . import scene_bl
    scene = context.scene
    sd = scene.ssf_scene
    box = look.section(layout, f"Interaction ({len(sd.stages)} Pieces)", 'OUTLINER')
    if not len(sd.stages):
        look.note(box, context, "Make one with SF Model > Animation > New... > Interaction, or load a scene that has choices", 'INFO')
        return
    draw_tree(box, context)
    look.button(box, "scene_forge.export_interaction", icon='FILE_TICK', main=True)
    box = look.section(layout, "Clips and Cues of Each Piece", 'SEQUENCE', fold="treeclips", closed=True)
    if box is None:
        return
    look.buttons(box).prop(sd, "show_all_clips")
    for s, st in enumerate(sd.stages):
        sb = box.box()
        sb.label(text=interact.title(st.node_id), icon=ICONS.get(st.piece_kind, 'DOT'))
        sb = look.margins(sb)
        for n, c in enumerate(st.clips):
            if n < len(sd.roles):
                scene_bl.draw_clip_row(sb, sd, s, n, c)
        look.fields(sb).prop(st, "cue_source")
        lane, fallback = scene_bl.cue_choice(scene, st, [])
        if fallback:
            look.note(sb, context, fallback, 'INFO')
        for c in lane:
            sb.label(text=f"{c.get('id')}  at {c.get('at', c.get('atFrame'))}", icon='MARKER')


classes = (SSF_OT_PieceShow, SSF_OT_ChoiceAdd, SSF_OT_ChoiceEdit, SSF_OT_PieceMatch, SSF_OT_PiecesCheck,
           SSF_OT_PlayInteraction, SSF_OT_PlayChoice, SSF_OT_ExportInteraction)


def register_props():
    bpy.types.Scene.ssf_play_needs = bpy.props.BoolProperty(
        name="Needs Met", default=True,
        description="Play as if the player has what the choices need. Off: those choices are greyed, as in the game")


def unregister_props():
    del bpy.types.Scene.ssf_play_needs
