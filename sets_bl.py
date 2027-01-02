"""Clip sets in Blender: Export's Set, Number, Part and Actor; Save/Export Set; Pick Set;
Open Source and Link Source. The rule and the sidecar live in clipsets (pure Python)."""
import json
import os

import bpy
from bpy.app.handlers import persistent

from . import clipsets
from . import cues
from . import folders
from . import look
from . import scenepack
from . import utils

PART_ITEMS = [('START', "Start", "The Start part: plays once"),
              ('LOOP', "Loop", "The Loop part: repeats until a mod sends \"out\""),
              ('END', "End", "The End part: plays once and ends the scene"),
              ('WHOLE', "Whole", "A clip that is the whole scene (no part in the file name)")]
PART_OF = {'START': "start", 'LOOP': "loop", 'END': "end", 'WHOLE': ""}
ENUM_OF = {v: k for k, v in PART_OF.items()}


def default_sources():
    """2.5.82 (review): with no Source Folder set and none remembered, the folder of this .blend, or
    Documents for a file never saved. (It was a folder on the author's own machine.)"""
    if bpy.data.filepath:
        return os.path.dirname(bpy.data.filepath)
    from . import places
    return places.documents()


_pending = {}          # Open Source: what to pick once the file is open
_sidecar_cache = {}
_enum_keep = {}


# --------------------------------------------------------------------------------------------
# Actors and names
# --------------------------------------------------------------------------------------------

def rig_token(top):
    """(actor, vco) by the rig: f or m for a human body (vco for a VCO body), x for a creature."""
    return clipsets.actor_token(utils.get_race_stamp(top), str(top.get("ssf_body", "")))


def scene_actors(scene):
    """[(top, rig, actor, vco)]: the Target first, then the other actors by name; a second
    actor of the same kind gets a digit (f2, x2)."""
    target = scene.objects.get(scene.ssf_export_target or "")
    tops = [o for o in scene.objects if o.parent is None and utils.find_armature_in_hierarchy(o) is not None]
    tops.sort(key=lambda o: (o != target, o.name))
    tokens = [rig_token(t) for t in tops]
    numbered = clipsets.number_actors([a for a, _v in tokens])
    return [(t, utils.find_armature_in_hierarchy(t), a, v) for t, a, (_a0, v) in zip(tops, numbered, tokens)]


def _action(rig):
    return rig.animation_data.action if rig is not None and rig.animation_data else None


def current_set(scene, top=None):
    """(set, number, part) from the Set fields, else from the Target's animation name; set '' if neither."""
    if scene.ssf_set_name.strip():
        return clipsets.clean_set(scene.ssf_set_name), scene.ssf_set_number, PART_OF[scene.ssf_set_part]
    top = top or scene.objects.get(scene.ssf_export_target or "")
    act = _action(utils.find_armature_in_hierarchy(top)) if top else None
    if act is not None:
        p = clipsets.parse(act.name)
        if p.set:
            return p.set, p.number, p.part
    return "", 1, ""


def actor_of(scene, top):
    if not scene.ssf_actor_auto and scene.ssf_actor_token.strip():
        text = scene.ssf_actor_token.strip().lower()
        p = clipsets.parse("a_" + text)
        return (p.actor or text), p.vco
    for t, _rig, a, v in scene_actors(scene):
        if t == top:
            return a, v
    return rig_token(top)


def export_stem(context, top):
    """(file stem, problem) for Export OSF Clip: the set rule, or his own File Name."""
    scene = context.scene
    if scene.ssf_clip_naming == 'OWN':
        name = scene.ssf_export_filename.strip()
        if not name:
            return "", "Please type a clip file name before exporting!"
        return (name[:-5] if name.lower().endswith(".gltf") else name), ""
    key, number, part = current_set(scene, top)
    if not key:
        return "", ("Type a Set name (or name the animation like seed_drain_1_start with New Animation), "
                    "or pick 'Own file name'.")
    actor, vco = actor_of(scene, top)
    return clipsets.compose(key, number, part, actor, vco), ""


def fill_from_name(scene, name):
    """New Animation and Fill From Animation: the Set fields from an animation's name."""
    p = clipsets.parse(name)
    if not p.set:
        return False
    scene.ssf_set_name = p.set
    scene.ssf_set_number = p.number
    scene.ssf_set_part = ENUM_OF.get(p.part, 'WHOLE')
    return True


# --------------------------------------------------------------------------------------------
# Save/Export Set
# --------------------------------------------------------------------------------------------

def _bones(action):
    return {fc.data_path.split('"')[1] for fc in action.fcurves if fc.data_path.startswith('pose.bones["')}


def stray_controls(action, rig):
    """IK control bones the animation keys that this rig does not have (2.5.42). His grub's Start
    carried 233 curves of her IK Legs and Arms' handles (SSF_IK_L_Hand, ...): never written to a
    clip, they made Save/Export Set leave the grub's Start out as fitting no actor."""
    have = set(rig.data.bones.keys())
    return sorted(b for b in _bones(action) if b.startswith(STRAY_PREFIX) and b not in have)


STRAY_PREFIX = "SSF_IK_"


def fits(action, rig):
    have = set(rig.data.bones.keys())
    bones = {b for b in _bones(action) if b in have or not b.startswith(STRAY_PREFIX)}
    return bool(bones) and bones <= have


def set_actions(scene, key, number):
    """([(top, rig, action, part, actor, vco)], problems): every animation of the set in this file
    with the actor it belongs to. An animation named with an actor (..._start_x) goes to that
    actor; one without goes to the actor whose rig it fits (the Target when several fit)."""
    actors = scene_actors(scene)
    plan, problems, seen = [], [], {}
    for act in sorted(bpy.data.actions, key=lambda a: a.name):
        if act.name.startswith(clipsets_tmp()):
            continue
        p = clipsets.parse(act.name)
        if p.set != key or p.number != number:
            continue
        if p.actor:
            who = [a for a in actors if a[2] == p.actor and fits(act, a[1])]
        else:
            who = [a for a in actors if fits(act, a[1])]
            if len(who) > 1:
                who = who[:1] if who[0][0].name == scene.ssf_export_target else []
                if not who:
                    problems.append(f"'{act.name}' fits more than one actor; name it with the actor (e.g. {act.name}_f2)")
                    continue
        if not who:
            problems.append(f"'{act.name}' fits no actor in this scene; left out")
            continue
        top, rig, actor, vco = who[0]
        stray = stray_controls(act, rig)
        if stray:
            problems.append(f"'{act.name}' keys {len(stray)} IK control bones {rig.name} does not have "
                            f"({', '.join(stray[:3])}{', ...' if len(stray) > 3 else ''}); they are left out of the clip")
        if (top.name, p.part) in seen:
            problems.append(f"two animations for {top.name}'s {p.part or 'whole'} part: "
                            f"'{seen[(top.name, p.part)]}' and '{act.name}'; only the first is written")
            continue
        seen[(top.name, p.part)] = act.name
        plan.append((top, rig, act, p.part, actor, vco))
    order = {"start": 0, "loop": 1, "end": 2, "": 3}
    plan.sort(key=lambda x: (order.get(x[3], 4), x[0].name))
    return plan, problems


def rig_warnings(scene):
    """Plain warnings about the animations on the scene's rigs (2.5.32): one animation on two
    rigs (picked from the Action list on the wrong actor), or an animation on a rig it does not
    fit (it keys bones that rig does not have)."""
    on = {}
    out = []
    for top, rig, _actor, _vco in scene_actors(scene):
        act = _action(rig)
        if act is None:
            continue
        on.setdefault(act.name, []).append(top)
        if not fits(act, rig) and _bones(act):
            out.append(f"'{act.name}' is on {utils.actor_label(top)} but keys bones that rig does not have "
                       "(picked from the Action list on the wrong actor?)")
    for name, tops in sorted(on.items()):
        if len(tops) > 1:
            out.append(f"'{name}' is on {len(tops)} rigs ({', '.join(utils.actor_label(t) for t in tops)}): "
                       "each actor needs its own animation (New Animation)")
    return out


def wrong_animation(scene):
    """The actors (by label) showing an animation that is another actor's: it keys bones their rig
    does not have, or an earlier actor shows the same one."""
    seen, out = set(), []
    for top, rig, _actor, _vco in scene_actors(scene):
        act = _action(rig)
        if act is None:
            continue
        if act.name in seen or (_bones(act) and not fits(act, rig)):
            out.append(utils.actor_label(top))
        seen.add(act.name)
    return out


def name_warnings(scene, key, number):
    """Animation names that nearly follow the set rule but not quite (clipsets.near_misses)."""
    names = [a.name for a in bpy.data.actions if not a.name.startswith(clipsets_tmp())]
    return [text for _n, text in clipsets.near_misses(names, key, number)]


def clipsets_tmp():
    from . import clipfix
    return clipfix.TMP_PREFIXES[0]


def cues_of_part(scene, plan, action, part):
    """[(marker name, frame)] for an animation's clip: its own cue markers, else those of another
    actor's animation of the same part. The cues are the scene's: they are placed on one actor.

    2.5.63 (his juvenile release, 12-18): it was written with the Heatleech as the Target, so the
    timeline showed the leech's empty list and her clip, on her rig, was written without its cues."""
    from . import cues_bl
    owner = scene.get(cues_bl.OWNER_KEY)

    def own(act):
        if act.name == owner:
            return [(m.name, m.frame) for m in scene.timeline_markers if cues.cue_id(m.name)]
        return cues_bl._kept(act)
    found = own(action)
    for _top, _rig, other, other_part, _actor, _vco in plan:
        if found:
            break
        if other is not action and other_part == part:
            found = own(other)
    return found


class cue_markers_of:
    """While an animation is written, the timeline shows the cue markers `own`; the timeline's
    cue markers come back after."""

    def __init__(self, scene, own):
        self.scene, self.own = scene, own

    def __enter__(self):
        markers = self.scene.timeline_markers
        self.saved = [(m.name, m.frame) for m in markers if cues.cue_id(m.name)]
        for m in [m for m in markers if cues.cue_id(m.name)]:
            markers.remove(m)
        for name, frame in self.own:
            markers.new(name, frame=int(frame))
        return self

    def __exit__(self, *_exc):
        markers = self.scene.timeline_markers
        for m in [m for m in markers if cues.cue_id(m.name)]:
            markers.remove(m)
        for name, frame in self.saved:
            markers.new(name, frame=frame)
        return False


def same_joints(scene, plan):
    """{actor top name: physics bones} that every part of the actor keeps in this set (2.5.58).

    His xenogrub nurse game run (12-18): her Loop clip had 200 joints and Start and End 198, because
    the Loop's Bone Track link on TF_Nipple_L keeps it and TF_Breast_Lower_L in that clip only
    (2.5.46). OSF blends from the pose on screen only between clips with the same joints
    (osf-animation Graph.cpp, sameJointLayout); otherwise from the engine pose, so she stood up
    between Start and Loop. Now a physics bone a link keeps in one part is kept in all of them."""
    from . import ikrig, operators
    out = {}
    parts = {}
    for top, rig, action, _part, _actor, _vco in plan:
        parts.setdefault(top.name, []).append((rig, action))
    for top_name, items in parts.items():
        if len(items) < 2:
            continue
        rig = items[0][0]
        made = rig.animation_data is None
        if made:
            rig.animation_data_create()
        current = rig.animation_data.action
        union = set()
        try:
            for _rig, action in items:
                rig.animation_data.action = action
                union |= {operators.clean_name(n) for n in ikrig.linked_physics(rig)}
        finally:
            if made:
                rig.animation_data_clear()
            else:
                rig.animation_data.action = current
        if union:
            out[top_name] = union
    return out


def joint_layout_warnings(by_actor):
    """Plain lines for actors whose written parts do not have the same joints (2.5.58)."""
    out = []
    for top_name, items in sorted(by_actor.items()):
        if len(items) < 2:
            continue
        joints = {}
        for part, path in items:
            try:
                with open(path, encoding="utf-8") as fh:
                    joints[part or "whole"] = {n.get("name", "") for n in json.load(fh).get("nodes", [])}
            except (OSError, ValueError):
                continue
        if len({frozenset(v) for v in joints.values()}) <= 1:
            continue
        every = set.intersection(*joints.values())
        diff = "; ".join(f"{PART_NAMES.get(p, p)} has {len(j)} ({', '.join(sorted(j - every)[:4]) or 'none extra'})"
                         for p, j in joints.items())
        out.append(f"{top_name}'s clips do not have the same joints ({diff}). OSF only blends between parts "
                   "with the same joints; between these it starts from the engine pose (she pops).")
    return out


def source_folder(scene):
    folder = bpy.path.abspath(scene.ssf_source_folder).strip() if scene.ssf_source_folder.strip() else ""
    return os.path.normpath(folder or folders.folder_for("sources") or default_sources())


def pack_of(scene):
    from . import scene_bl
    return scene_bl.pack_path(scene.ssf_scene)


def same_part_on(plan, top, part):
    """Put each other actor's animation of this part on its rig; returns what to put back."""
    back = []
    for other_top, other_rig, other_act, other_part, _a, _v in plan:
        if other_top is top or other_part != part:
            continue
        had = other_rig.animation_data is not None
        before = _action(other_rig)
        if before is other_act:
            continue
        if not had:
            other_rig.animation_data_create()
        other_rig.animation_data.action = other_act
        back.append((other_rig, had, before))
    return back


def put_back(swapped):
    for rig, had, before in swapped:
        if had:
            rig.animation_data.action = before
        else:
            rig.animation_data_clear()


PART_NAMES = {"start": "Start", "loop": "Loop", "end": "End"}
PART_ENUM = {"start": 'START', "loop": 'LOOP', "end": 'END'}


TRIMMED = []   # [(animation, keys)] the last show_part took off the hidden IK helpers (2.5.72)
CARRIED = []   # what the last show_part said about a part starting where the one before ended


def _before(scene, key, number, part):
    """The animations of the part (or stage) before this one that are animated already."""
    from . import gamepose_bl
    if part in ("loop", "end"):
        wanted, plan = {"loop": ("start",), "end": ("loop",)}[part], set_actions(scene, key, number)[0]
    elif not part:
        wanted, plan = ("",), set_actions(scene, key, number - 1)[0]
        plan = [x for x in plan if gamepose_bl.STAGES_KEY in x[2]]
    else:
        return []
    return [x for x in plan if x[3] in wanted and not gamepose_bl.keyed_once(x[2])]


def carry_pose(scene, key, number, part, now):
    """A part New Animation made and nobody has touched starts where the part before it ends
    (2.5.67): its first pose is keyed again from that part's last frame, every actor's at once."""
    from . import gamepose_bl
    CARRIED.clear()
    now = [x for x in now if gamepose_bl.untouched(x[2])]   # each actor for itself (2.5.69)
    if not now:
        return
    before = _before(scene, key, number, part)
    if not before:
        return
    for _top, rig, act, _p, _a, _v in before:
        if rig.animation_data is None:
            rig.animation_data_create()
        rig.animation_data.action = act
    scene.frame_set(max(int(round(x[2].frame_range[1])) for x in before))
    held = {rig.name: gamepose_bl._held_pose(rig) for _t, rig, _act, _p, _a, _v in before}
    for _top, rig, act, _p, _a, _v in now:
        if rig.name not in held:
            continue
        frames = gamepose_bl.stub_frames(act)
        rig.animation_data.action = act
        gamepose_bl._key_held(rig, held[rig.name], 1)
        gamepose_bl.stamp_stub(act, frames)
    CARRIED.append(f"starts where {PART_NAMES.get(before[0][3], f'stage {number - 1}')} ends")


def show_part(context, part):
    """Put every actor on the set's animation for this part and the timeline on its frames.

    His words (12-17): "add me a way to swap all of the dopesheets at once. Some way I can swap
    to animating on the 'start' animation so it flips the actors and timelines to the correct
    one." The set is the one the Set fields (or the Target's animation) name. Returns (switched
    [(actor top name, animation name)], missing [actor top names with no animation of this part],
    (first, last) or None). Raises ValueError when no set is named."""
    scene = context.scene
    key, number, _part = current_set(scene)
    if not key:
        raise ValueError("no set: type a Set name on SF Export (or put an animation of the set, "
                         "e.g. seed_drain_1_start, on the Target)")
    plan, _problems = set_actions(scene, key, number)
    from . import track_bl
    track_bl.adopt_actions(scene)    # links not yet stamped keep the animation shown now
    switched, first, last = [], None, None
    for _top, _rig, act, _p, _actor, _vco in plan:
        # 2.5.49 (review): the animation switched away from keeps a user, or Blender drops it
        # on save: every animation of the set gets its shield (fake user).
        act.use_fake_user = True
    from . import gamepose_bl
    from . import ikrig
    from . import packimport_bl
    TRIMMED.clear()
    for _top, _rig, act, p, _actor, _vco in plan:
        if p == part:
            n = ikrig.trim_helpers(act)    # 2.5.72: hidden helper keys never stretch the part
            if n:
                TRIMMED.append((act.name, n))
    carry_pose(scene, key, number, part, [x for x in plan if x[3] == part])
    for top, rig, act, p, _actor, _vco in plan:
        if p != part:
            continue
        if rig.animation_data is None:
            rig.animation_data_create()
        if rig.animation_data.action is not None and rig.animation_data.action != act:
            rig.animation_data.action.use_fake_user = True   # 2.5.82 (review): an animation outside the set too
        rig.animation_data.action = act
        from . import xenoparts_bl
        xenoparts_bl.sync_part_action(rig, act, create=True, adopt_generic=True)
        packimport_bl.go_home(rig, act)
        switched.append((top.name, act.name))
        a, b = int(round(act.frame_range[0])), int(round(act.frame_range[1]))
        b = max(b, gamepose_bl.stub_frames(act))   # made but not animated yet: the length asked for
        first = a if first is None else min(first, a)
        last = b if last is None else max(last, b)
    have = {t for t, _a in switched}
    missing = [top.name for top, _rig, _actor, _vco in scene_actors(scene) if top.name not in have]
    if first is not None:
        scene.frame_start, scene.frame_end = first, last
        scene.frame_set(first)
        scene.ssf_set_part = PART_ENUM.get(part, 'WHOLE')
    try:
        from . import track_bl
        track_bl.sync(scene)
    except Exception:
        pass
    return switched, missing, (first, last) if first is not None else None


def shown_part(scene):
    """The part the Target's animation is (start, loop, end), or ''."""
    top = scene.objects.get(scene.ssf_export_target or "")
    act = _action(utils.find_armature_in_hierarchy(top)) if top else None
    return clipsets.parse(act.name).part if act is not None else ""


def shown_stages(scene):
    """(first, last, shown) when the Target shows a stage New Animation made, else None."""
    from . import gamepose_bl
    top = scene.objects.get(scene.ssf_export_target or "")
    act = _action(utils.find_armature_in_hierarchy(top)) if top else None
    if act is None or gamepose_bl.STAGES_KEY not in act:
        return None
    first, last = act[gamepose_bl.STAGES_KEY]
    return int(first), int(last), clipsets.parse(act.name).number


class SSF_OT_ExportStages(bpy.types.Operator):
    """Save/Export every stage, one after another, then show the stage you were on"""
    bl_idname = "scene_forge.export_stages"
    bl_label = "Save/Export All Stages"
    bl_options = {'REGISTER'}

    def execute(self, context):
        stages = shown_stages(context.scene)
        if stages is None:
            self.report({'WARNING'}, "The Target is not on a stage.")
            return {'CANCELLED'}
        first, last, shown = stages
        done, left = [], []
        for n in range(first, last + 1):
            if bpy.ops.scene_forge.show_part(stage=n) == {'FINISHED'} and \
                    bpy.ops.scene_forge.save_export_set() == {'FINISHED'}:
                done.append(str(n))
            else:
                left.append(str(n))
        bpy.ops.scene_forge.show_part(stage=shown)
        text = f"Stages written: {', '.join(done) or 'none'}"
        if left:
            text += f". NOT written: {', '.join(left)} (not animated yet, or see the text 'Scene Forge sets')"
        self.report({'WARNING'} if left else {'INFO'}, text)
        return {'FINISHED'} if done else {'CANCELLED'}


class SSF_OT_ShowPart(bpy.types.Operator):
    """Switch every actor to this part of the set (its animation in the Dope Sheet) and the timeline to its frames. Nothing is keyed or changed in the animations"""
    bl_idname = "scene_forge.show_part"
    bl_label = "Show Part"
    bl_options = {'REGISTER', 'UNDO'}

    part: bpy.props.EnumProperty(items=[('start', "Start", ""), ('loop', "Loop", ""), ('end', "End", "")])
    stage: bpy.props.IntProperty(default=0, options={'HIDDEN'})   # a stage's number (2.5.67), else 0

    def execute(self, context):
        scene = context.scene
        try:
            if self.stage:
                key, _n, _p = current_set(scene)
                scene.ssf_set_name, scene.ssf_set_number = key, self.stage
            switched, missing, frames = show_part(context, "" if self.stage else self.part)
        except ValueError as err:
            self.report({'WARNING'}, str(err))
            return {'CANCELLED'}
        name = f"Stage {self.stage}" if self.stage else PART_NAMES[self.part]
        if not switched:
            self.report({'WARNING'}, f"No {name} animation in this set yet. Make it with New Animation, kind Add a part.")
            return {'CANCELLED'}
        text = f"{name}: " + ", ".join(f"{utils.actor_label(context.scene.objects[t])} on {a}" for t, a in switched)
        text += f"; frames {frames[0]} to {frames[1]}"
        if CARRIED:
            text += "; " + CARRIED[0]
        for act_name, n in TRIMMED:
            text += f"; removed {n} hidden IK helper key(s) past the keys you can see in {act_name}"
        if missing:
            text += f". No {name} for " + ", ".join(utils.actor_label(context.scene.objects[t]) for t in missing) + \
                " (left as it was)"
        self.report({'WARNING'} if missing else {'INFO'}, text)
        return {'FINISHED'}


SET_LAST, SET_REFUSED = "ssf_set_last", "ssf_set_refused"
_set_guard = [False]


def set_name_typed(self, _context):
    """2.5.84 (his ruling): a Set name holding a word of the naming rule is refused, with the reason
    under the field; the name it had stays."""
    if _set_guard[0]:
        return
    problem = clipsets.name_problem(self.ssf_set_name)
    if not problem:
        self[SET_LAST] = self.ssf_set_name
        self[SET_REFUSED] = ""
        return
    _set_guard[0] = True
    try:
        self.ssf_set_name = self.get(SET_LAST, "")
    finally:
        _set_guard[0] = False
    self[SET_REFUSED] = problem


def draw_set(col, scene):
    """Set and Number, the same fields on SF Model and SF Export (2.5.71): what is typed or taken
    from the animation on one tab shows on the other."""
    row = col.row(align=True)
    row.prop(scene, "ssf_set_name", text="Set")
    row.operator("scene_forge.fill_set_from_animation", text="", icon='ACTION')
    row = col.row(align=True)
    row.prop(scene, "ssf_set_number", text="Number")
    row.operator("scene_forge.next_set_number", text="", icon='ADD')
    if scene.get(SET_REFUSED):
        look.note(col, bpy.context, scene[SET_REFUSED], 'ERROR')


def other_set_shown(scene):
    """'<set>_<n>' when the Target's animation is of another set than the Set fields name, else ''."""
    if not scene.ssf_set_name.strip():
        return ""
    top = scene.objects.get(scene.ssf_export_target or "")
    act = _action(utils.find_armature_in_hierarchy(top)) if top else None
    p = clipsets.parse(act.name) if act is not None else None
    if p is None or not p.set or (p.set, p.number) == current_set(scene)[:2]:
        return ""
    return f"{p.set}_{p.number}"


def draw_part_choice(col, context):
    """SF Export's Part (2.5.72): Start, Loop and End switch every actor like SF Model's buttons
    (his ask 12-21: export the three parts one after another without leaving SF Export). Whole
    is only the name's part. With stages, the Part field as before."""
    scene = context.scene
    if shown_stages(scene):
        col.row().prop(scene, "ssf_set_part", expand=True)
        return
    row = col.row(align=True)
    for part in ("start", "loop", "end"):
        row.operator("scene_forge.show_part", text=PART_NAMES[part],
                     depress=(scene.ssf_set_part == PART_ENUM[part])).part = part
    row.prop_enum(scene, "ssf_set_part", 'WHOLE')
    other = other_set_shown(scene)
    now = shown_part(scene)
    if other:
        look.note(col, context, f"On screen: {other}. Click a part to switch to this set, or the "
                                "button beside Set to take the one on screen", 'ERROR')
    elif now and scene.ssf_set_part != 'WHOLE' and PART_ENUM.get(now) != scene.ssf_set_part:
        look.note(col, context, f"On screen: the {PART_NAMES[now]}. Click {PART_NAMES[now]} or the part "
                                "you want to write", 'ERROR')


def draw_parts(layout, context):
    """Start / Loop / End buttons: every actor at once (SF Model > Animate)."""
    scene = context.scene
    key, number, _p = current_set(scene)
    draw_set(look.fields(layout), scene)
    if key and not scene.ssf_set_name.strip():
        layout.label(text=f"Set: {key}_{number}")
    other = other_set_shown(scene)
    if other:
        look.note(layout, context, f"On screen: {other}. The button beside Set switches to it", 'INFO', grey=False)
    stages = shown_stages(scene)
    if stages:
        grid = layout.grid_flow(row_major=True, columns=5, even_columns=True, align=True)
        for n in range(stages[0], stages[1] + 1):
            grid.operator("scene_forge.show_part", text=f"Stage {n}", depress=(n == stages[2])).stage = n
        return
    now = shown_part(scene)
    row = layout.row(align=True)
    for part in ("start", "loop", "end"):
        op = row.operator("scene_forge.show_part", text=PART_NAMES[part], depress=(now == part))
        op.part = part


def write_plan(context, export_dir, key, number, plan, part_cues, held_by_top, by_actor, label=""):
    """Write a set's animations as clips: (paths written, notes, failures, the size's note). Each clip is
    added to by_actor {top name: [(part, path)]}; held_by_top: physics bones every clip keeps (same_joints).
    label: what an interaction calls the piece, for the joint warning."""
    from . import operators, packimport_bl, props_bl, sizesets_bl
    scene = context.scene
    written, notes, failed = [], [], []
    operators.SET_HELD.clear()
    operators.SET_HELD.update(held_by_top)
    # 2.5.53: props keep the part he sees while every part is written; 2.5.61: a size set at its own size
    with props_bl.parts_held(), sizesets_bl.held_size(context, key) as held_size:
        try:
            for (top, rig, action, part, actor, vco), own_cues in zip(plan, part_cues):
                current = _action(rig)
                stood = rig.matrix_basis.copy()
                made = rig.animation_data is None   # an actor with no animation yet
                stem = clipsets.compose(key, number, part, actor, vco)
                # 2.5.42: every other actor shows its own animation of the same part while this clip is
                # written, so the role offset is measured on her Loop for the grub's Loop, not on
                # whatever animation her rig had on.
                swapped = same_part_on(plan, top, part)
                from . import xenoparts_bl
                xpart_rig = xenoparts_bl.rigs_of(xenoparts_bl.pair_of(rig)).get("part")
                xpart_cur = xpart_rig.animation_data.action if (xpart_rig is not None and xpart_rig.animation_data is not None) else None
                try:
                    if made:
                        rig.animation_data_create()
                    rig.animation_data.action = action
                    xenoparts_bl.sync_part_action(rig, action, create=False, adopt_generic=True)
                    packimport_bl.go_home(rig, action)
                    with cue_markers_of(scene, own_cues):
                        path, note = operators.write_clip(context, top, export_dir, stem)
                    written.append(path)
                    by_actor.setdefault(top.name, []).append((label or part, path))
                    if note.strip():
                        notes.append(f"{stem}:{note}")
                except operators.ClipNotReady as err:
                    failed.append(str(err))
                finally:
                    if made:
                        rig.animation_data_clear()
                    else:
                        rig.animation_data.action = current
                    if xpart_rig is not None and xpart_rig.animation_data is not None:
                        xpart_rig.animation_data.action = xpart_cur
                    rig.matrix_basis = stood
                    put_back(swapped)
        finally:
            operators.SET_HELD.clear()
    return written, notes, failed, held_size.note


class SSF_OT_SaveExportSet(utils.OverwriteAsk, bpy.types.Operator):
    """Write every animation of the set in this file, for every actor (Start, Loop and End, named by the set rule), then save this file as the set's source (or, with 'Save a copy', a copy in the source folder)"""
    bl_idname = "scene_forge.save_export_set"
    bl_label = "Save/Export Set"
    bl_options = {'REGISTER'}

    def planned_paths(self, context):
        scene = context.scene
        key, number, _part = current_set(scene)
        folder, problem = utils.resolve_export_dir(scene)
        if not key or problem:
            return []
        return [os.path.join(folder, clipsets.compose(key, number, part, actor, vco) + ".gltf")
                for _top, _rig, _action, part, actor, vco in set_actions(scene, key, number)[0]]

    def execute(self, context):
        from . import playset
        playset.stop(context)  # write the set as it was before Play Set
        scene = context.scene
        key, number, _part = current_set(scene)
        if not key:
            self.report({'WARNING'}, "Type a Set name, or put an animation of the set (e.g. seed_drain_1_start) on the Target.")
            return {'CANCELLED'}
        export_dir, problem = utils.resolve_export_dir(scene)
        if problem or not os.path.isdir(export_dir):
            self.report({'WARNING'}, problem or "The export folder does not exist!")
            return {'CANCELLED'}
        folder = source_folder(scene)
        rule = clipsets.source_blend(folder, key, number)
        one_file = scene.ssf_set_save_mode == 'THIS'
        if one_file:
            how, why = clipsets.save_plan_this(bpy.data.filepath, rule)
            source = bpy.data.filepath or rule
            before = clipsets.previous_source(folder, key, number) if os.path.isdir(folder) else ""
        else:
            source = rule
            how, why = clipsets.save_plan(bpy.data.filepath, source, clipsets.copied_from(folder, source))
            before = ""
        if how == 'REFUSE':
            self.report({'WARNING'}, f"Nothing written: {why}.")
            return {'CANCELLED'}
        if not os.path.isdir(folder) and not os.path.isdir(os.path.dirname(folder)):
            self.report({'WARNING'}, f"The source folder {folder} does not exist (nor its parent).")
            return {'CANCELLED'}
        plan, problems = set_actions(scene, key, number)
        problems = rig_warnings(scene) + name_warnings(scene, key, number) + problems
        from . import gamepose_bl
        # 2.5.67: a part New Animation made that no actor is animated in yet. (An actor that only
        # holds still in a part the others move in is written as ever.)
        moving = {x[3] for x in plan if not gamepose_bl.stub_frames(x[2])}
        stubs = [x for x in plan if x[3] not in moving]
        if stubs:
            names = ", ".join(x[2].name for x in stubs)
            plan = [x for x in plan if x not in stubs]
            if not plan:
                self.report({'WARNING'}, f"Nothing written: not animated yet (only a first pose): {names}.")
                return {'CANCELLED'}
            problems.append(f"not animated yet (only a first pose), so left out: {names}")
        if not plan:
            self.report({'WARNING'}, f"No animation of {clipsets.title(key, number)} in this file "
                                     f"(name them like {clipsets.action_stem(key, number, 'start')}).")
            return {'CANCELLED'}
        if context.active_object is not None and context.active_object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        keep_frame = scene.frame_current
        from . import cues_bl
        cues_bl.sync_markers(scene)   # the timeline belongs to the Target's animation from here on
        part_cues = [cues_of_part(scene, plan, p[2], p[3]) for p in plan]
        held_by_top = same_joints(scene, plan)
        by_actor = {}
        written, notes, failed, held_size = write_plan(context, export_dir, key, number, plan, part_cues,
                                                       held_by_top, by_actor)
        scene.frame_set(keep_frame)
        layout_warnings = joint_layout_warnings(by_actor)
        for top_name, bones in sorted(held_by_top.items()):
            notes.append(f"{top_name}: every part keeps {', '.join(sorted(bones))} (a Bone Track link moves "
                         "it in one part), so the parts blend into each other in game")
        if held_size:
            notes.append(held_size)
        folders.remember("clips", export_dir)
        pack = pack_of(scene)
        refs = [scenepack.clip_ref(pack, p) for p in written] if pack else []
        refs = [r for r in refs if r]
        if refs:
            clipsets.record_sources(pack, refs, source)
            _sidecar_cache.clear()
        os.makedirs(folder, exist_ok=True)
        folders.remember("sources", folder)
        names = ", ".join(os.path.basename(p) for p in written)
        msg = ""
        if failed:
            msg = (f"{len(failed)} OF {len(plan)} CLIP(S) FAILED the clip check and were not written: "
                   + "; ".join(failed) + ". ")
        msg += (f"{clipsets.title(key, number)}: {len(written)} clip(s) written ({names})"
                + (", each passed the clip check" if written else "") + f"; source saved: {why}.")
        if before and not clipsets.same_file(before, source):
            msg += (f" The set's source was {before}; it is now {os.path.basename(source)}. "
                    f"{os.path.basename(before)} is not changed (delete it when you no longer need it).")
        if not refs and written:
            msg += " (No pack loaded in the Scene panel, or the clips are outside it: the source link is by name only.)"
        if problems:
            msg += " Problems: " + "; ".join(problems)
        if layout_warnings:
            msg += " WARNING: " + " ".join(layout_warnings)
        text = bpy.data.texts.get("Scene Forge sets") or bpy.data.texts.new("Scene Forge sets")
        text.write(msg + "\n" + "\n".join(notes) + "\n\n")
        open_file = bpy.data.filepath
        if how == 'SAVE':
            bpy.ops.wm.save_mainfile()
        elif how == 'SAVE_AS':
            bpy.ops.wm.save_as_mainfile(filepath=source)
        else:
            bpy.ops.wm.save_as_mainfile(filepath=source, copy=True)
            clipsets.note_copy(folder, source, open_file)
        if one_file:
            clipsets.note_source(folder, key, number, bpy.data.filepath)
        self.report({'ERROR'} if failed else {'WARNING'} if problems or layout_warnings else {'INFO'}, msg)
        return {'FINISHED'} if written else {'CANCELLED'}


class SSF_OT_FillSetFromAnimation(bpy.types.Operator):
    """Fill Set, Number and Part from the Target's animation name (seed_drain_1_start: Set seed_drain, 1, Start)"""
    bl_idname = "scene_forge.fill_set_from_animation"
    bl_label = "From Animation"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        scene = context.scene
        top = scene.objects.get(scene.ssf_export_target or "")
        act = _action(utils.find_armature_in_hierarchy(top)) if top else None
        if act is None or not fill_from_name(scene, act.name):
            self.report({'WARNING'}, "The Target's animation has no set in its name (like seed_drain_1_start).")
            return {'CANCELLED'}
        return {'FINISHED'}


class SSF_OT_NextSetNumber(bpy.types.Operator):
    """The next number not yet used by this set's clips or animations"""
    bl_idname = "scene_forge.next_set_number"
    bl_label = "Next Free Number"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        scene = context.scene
        names = [a.name for a in bpy.data.actions]
        folder, _p = utils.resolve_export_dir(scene)
        if folder and os.path.isdir(folder):
            names += os.listdir(folder)
        if not scene.ssf_set_name.strip():      # 2.5.82 (review): it did nothing visible
            self.report({'WARNING'}, "Type a Set name first; the next free number is counted for that set.")
            return {'CANCELLED'}
        scene.ssf_set_number = clipsets.next_number(names, scene.ssf_set_name)
        self.report({'INFO'}, f"{scene.ssf_set_name.strip()}: the next free number is {scene.ssf_set_number}")
        return {'FINISHED'}


def draw_naming(layout, context):
    """The Export box's naming: Set, Number, Part, Actor and the file it writes, or his own name."""
    scene = context.scene
    outer, layout = layout, look.section(layout, "Name", 'SORTALPHA')
    look.buttons(layout).prop(scene, "ssf_clip_naming", expand=True)
    if scene.ssf_clip_naming == 'OWN':
        look.fields(layout).prop(scene, "ssf_export_filename", text="File Name")
        return
    col = look.fields(layout)
    draw_set(col, scene)
    draw_part_choice(col, context)
    col.prop(scene, "ssf_actor_auto", text="Actor from rig")
    if not scene.ssf_actor_auto:
        col.prop(scene, "ssf_actor_token", text="Actor")
    top = scene.objects.get(scene.ssf_export_target or "")
    if top is not None:
        stem, problem = export_stem(context, top)
        look.note(layout, context, f"Writes {stem}.gltf" if stem else problem, 'FILE' if stem else 'ERROR')
    key, number, _part = current_set(scene, top)
    warn = rig_warnings(scene)
    if warn:
        col = layout.column(align=True)
        col.alert = True
        for text in warn[:4]:
            look.note(col, context, text, 'ERROR')
        if len(warn) > 4:
            look.note(col, context, f"... and {len(warn) - 4} more (Save/Export Set lists them all)")
    # 2.5.39: a name that does not follow the set rule is a note about the name, not an error
    # (it read as a failed Size change on the Heatleech, 12-16)
    notes = name_warnings(scene, key, number) if key else []
    if notes:
        col = layout.column(align=True)
        for text in notes[:3]:
            look.note(col, context, "Name note: " + text, 'INFO')
        if len(notes) > 3:
            look.note(col, context, f"... and {len(notes) - 3} more name notes (Save/Export Set lists them all)")
    layout = look.section(outer, "Saving the .blend with the Set", 'FILE_BLEND')
    row = look.fields(layout).row(align=True)
    row.prop(scene, "ssf_source_folder", text="Sources")
    row.operator("scene_forge.pick_path", text="", icon='FILEBROWSER').kind = 'sources'
    look.buttons(layout).prop(scene, "ssf_set_save_mode", expand=True)
    if scene.ssf_set_save_mode == 'THIS':
        name = os.path.basename(bpy.data.filepath) if bpy.data.filepath else ""
        look.note(layout, context, f"Save/Export Set saves {name}: one file per set" if name
                  else "Never saved: Save/Export Set saves it in Sources by the set's name", 'INFO')


def draw_buttons(layout, _context):
    row = look.buttons(layout, main=True)
    row.operator("scene_forge.export_clip", icon='EXPORT')
    if _context.scene.ssf_clip_naming == 'SET':
        row.operator("scene_forge.save_export_set", icon='FILE_TICK')
        if shown_stages(_context.scene):
            row.operator("scene_forge.export_stages", icon='FILE_TICK')
    if _context.scene.ssf_scene.shape == 'TREE':
        look.button(layout, "scene_forge.export_interaction", icon='FILE_TICK', main=True)


# --------------------------------------------------------------------------------------------
# Pick Set (Scene panel)
# --------------------------------------------------------------------------------------------

def _scene_parts(sd):
    return list(clipsets.PARTS) if sd.shape == 'THREE' else [""]


def _roles(sd):
    from . import scene_bl
    return [(scene_bl.race_name(r), scene_bl.role_body(r)) for r in sd.roles]


def set_items(_self, context):
    from . import scene_bl
    sd = context.scene.ssf_scene
    found = clipsets.sets_for(scene_bl.pack_clips(sd), _roles(sd), _scene_parts(sd))
    items = [(f"{k}|{n}", t, f"Fills every part for every role from {t}") for k, n, t, _g in found]
    _enum_keep["sets"] = items or [('NONE', "(no set has a clip for every part and role)", "")]
    return _enum_keep["sets"]


class SSF_OT_PickSet(bpy.types.Operator):
    """Fill every part for every role from one set of clips (only sets with a clip for each are listed)"""
    bl_idname = "scene_forge.pick_set"
    bl_label = "Pick Set"
    bl_options = {'REGISTER', 'UNDO'}
    bl_property = "set"
    set: bpy.props.EnumProperty(name="Set", items=set_items)

    def invoke(self, context, _event):
        context.window_manager.invoke_search_popup(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        from . import scene_bl
        if self.set == 'NONE' or "|" not in self.set:
            return {'CANCELLED'}
        sd = context.scene.ssf_scene
        key, number = self.set.rsplit("|", 1)
        got, problems = clipsets.fill_set(scene_bl.pack_clips(sd), key, int(number), _roles(sd), _scene_parts(sd))
        if problems:
            self.report({'WARNING'}, "; ".join(problems))
            return {'CANCELLED'}
        for (pi, ri), ref in got.items():
            scene_bl.set_clip(sd, pi, ri, ref)
        self.report({'INFO'}, f"{clipsets.title(key, int(number))}: {len(got)} clip(s) filled")
        return {'FINISHED'}


# --------------------------------------------------------------------------------------------
# Sources on a clip row
# --------------------------------------------------------------------------------------------

def sidecar(pack):
    path = clipsets.sidecar_path(pack)
    try:
        key = (path, os.path.getmtime(path))
    except OSError:
        key = (path, None)
    if _sidecar_cache.get("key") != key:
        _sidecar_cache["key"] = key
        _sidecar_cache["data"] = clipsets.load_sidecar(pack) if key[1] is not None else {"names": {}, "sources": {}}
    return _sidecar_cache["data"]


def source_for(context, ref):
    pack = pack_of(context.scene)
    if not pack:
        return "", ""
    return clipsets.source_of(sidecar(pack), ref, source_folder(context.scene))


def draw_source(layout, context, ref, stage, role):
    path, how = source_for(context, ref)
    row = look.buttons(layout)
    if path:
        row.label(text=f"Made in {os.path.basename(path)}" + (" (by name)" if how == "by name" else ""), icon='FILE_BLEND')
        row.operator("scene_forge.open_source", text="Open Source", icon='FILEBROWSER').ref = ref
    else:
        row.label(text="Source: not recorded", icon='QUESTION')
        row.operator("scene_forge.link_source", text="Link Source...", icon='LINKED').ref = ref


class SSF_OT_OpenSource(bpy.types.Operator):
    """Open the .blend this clip was made in, with its animation on the rig. Save this file first: opening another file does not ask"""
    bl_idname = "scene_forge.open_source"
    bl_label = "Open Source"
    ref: bpy.props.StringProperty(options={'HIDDEN'})

    def execute(self, context):
        path, _how = source_for(context, self.ref)
        if not path or not os.path.isfile(path):
            self.report({'WARNING'}, f"No source .blend found for {self.ref}.")
            return {'CANCELLED'}
        # Headless Blender keeps is_dirty on even after a save (PROVEN, 3.6.23): no one to lose work there.
        if bpy.data.is_dirty and not bpy.app.background:
            self.report({'WARNING'}, "This file has unsaved changes; save it first (Ctrl+S), then Open Source.")
            return {'CANCELLED'}
        p = clipsets.parse(self.ref)
        _pending.clear()
        _pending.update({"stem": clipsets.action_stem(p.set, p.number, p.part), "actor": p.actor,
                         "vco": p.vco})
        _pending["path"] = os.path.normcase(os.path.abspath(path))
        try:
            bpy.ops.wm.open_mainfile(filepath=path)
        except RuntimeError as err:   # 2.5.82 (review): the next file opened by hand is not treated as this one
            _pending.clear()
            self.report({'ERROR'}, f"Could not open {path}: {err}")
            return {'CANCELLED'}
        return {'FINISHED'}


@persistent
def _after_open(_dummy):
    """Open Source: put the clip's animation on its actor and make that actor the Target."""
    if not _pending:
        return
    want = dict(_pending)
    _pending.clear()
    if want.get("path") and os.path.normcase(os.path.abspath(bpy.data.filepath or "")) != want["path"]:
        return      # another file was opened: nothing of Open Source applies to it
    scene = bpy.context.scene
    names = [want["stem"] + "_" + want["actor"], want["stem"]] if want["actor"] else [want["stem"]]
    act = next((bpy.data.actions[n] for n in names if n in bpy.data.actions), None)
    if act is None:
        return
    actors = scene_actors(scene)
    who = [a for a in actors if a[2] == want["actor"] and fits(act, a[1])] or [a for a in actors if fits(act, a[1])]
    if not who:
        return
    top, rig = who[0][0], who[0][1]
    if rig.animation_data is None:
        rig.animation_data_create()
    rig.animation_data.action = act
    from . import xenoparts_bl
    xenoparts_bl.sync_part_action(rig, act, create=False, adopt_generic=True)
    try:
        scene.ssf_export_target = top.name
    except TypeError:
        pass
    fill_from_name(scene, act.name)
    start, end = act.frame_range
    scene.frame_start, scene.frame_end = int(start), max(int(start) + 1, int(end))


class SSF_OT_LinkSource(bpy.types.Operator):
    """Say which .blend this clip was made in (recorded beside the pack; your .blend is not moved or changed)"""
    bl_idname = "scene_forge.link_source"
    bl_label = "Link Source"
    bl_options = {'REGISTER'}
    ref: bpy.props.StringProperty(options={'HIDDEN'})
    filepath: bpy.props.StringProperty(subtype='FILE_PATH', options={'SKIP_SAVE'})
    filter_glob: bpy.props.StringProperty(default="*.blend", options={'HIDDEN'})

    def invoke(self, context, _event):
        folder = source_folder(context.scene)
        blends = []
        for root in (folder, os.path.dirname(folder)):
            if os.path.isdir(root):
                blends += [os.path.join(root, f) for f in os.listdir(root) if f.lower().endswith(".blend")]
        guess = clipsets.guess_source(self.ref, blends)
        self.filepath = guess or (folder + os.sep if os.path.isdir(folder) else "")
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        pack = pack_of(context.scene)
        path = bpy.path.abspath(self.filepath)
        if not pack or not os.path.isfile(pack):
            self.report({'WARNING'}, "Load the pack in the Scene panel first; the link is kept beside it.")
            return {'CANCELLED'}
        if not path.lower().endswith(".blend") or not os.path.isfile(path):
            self.report({'WARNING'}, "Pick a .blend file.")
            return {'CANCELLED'}
        clipsets.record_sources(pack, [self.ref], path)
        _sidecar_cache.clear()
        self.report({'INFO'}, f"{os.path.basename(self.ref)}: source {path} (kept in {os.path.basename(clipsets.sidecar_path(pack))})")
        return {'FINISHED'}


classes = (SSF_OT_SaveExportSet, SSF_OT_FillSetFromAnimation, SSF_OT_NextSetNumber, SSF_OT_PickSet,
           SSF_OT_OpenSource, SSF_OT_LinkSource, SSF_OT_ShowPart, SSF_OT_ExportStages)


def register_props():
    S = bpy.types.Scene
    S.ssf_clip_naming = bpy.props.EnumProperty(
        name="Clip Name",
        items=[('SET', "By Set", "Name the clip by the set rule: <set>_<n>_<part>_<actor>.gltf"),
               ('OWN', "Own file name", "Type the clip's file name yourself")],
        default='SET')
    S.ssf_set_name = bpy.props.StringProperty(
        name="Set", default="", update=set_name_typed,
        description="The set's name, e.g. seed_drain. Blank: taken from the Target's animation name (seed_drain_1_start)")
    S.ssf_set_number = bpy.props.IntProperty(name="Number", default=1, min=1, max=999,
                                             description="The set's number (seed_drain_1, seed_drain_2, ...)")
    S.ssf_set_part = bpy.props.EnumProperty(name="Part", items=PART_ITEMS, default='START')
    S.ssf_actor_auto = bpy.props.BoolProperty(
        name="Actor from rig", default=True,
        description="f or m for a human body (plus vco for a VCO body), x for a creature, a digit for a second one")
    S.ssf_actor_token = bpy.props.StringProperty(name="Actor", default="f",
                                                 description="The actor part of the file name: f, m, x, f2, x2, f_vco")
    S.ssf_set_save_mode = bpy.props.EnumProperty(
        name="Source",
        items=[('THIS', "Save this file", "Save/Export Set saves the open file and records it as the set's "
                "source: one file per set (a file never saved is saved in Sources as <set>_<n>.blend)"),
               ('COPY', "Save a copy", "Save/Export Set saves a copy as <set>_<n>.blend in Sources and "
                "leaves the open file as it is (the way before 2.5.32)")],
        default='THIS')
    S.ssf_source_folder = bpy.props.StringProperty(
        name="Source Folder", default="",   # its own button browses: no second one
        update=folders.path_updater("sources", "ssf_source_folder"),
        description="Where each set's .blend is kept (<set>_<n>.blend). Blank: the remembered folder, "
                    "else the folder of this .blend")
    if _after_open not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_after_open)


def unregister_props():
    for prop in ("ssf_clip_naming", "ssf_set_name", "ssf_set_number", "ssf_set_part", "ssf_actor_auto",
                 "ssf_actor_token", "ssf_source_folder", "ssf_set_save_mode"):
        delattr(bpy.types.Scene, prop)
    if _after_open in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_after_open)
