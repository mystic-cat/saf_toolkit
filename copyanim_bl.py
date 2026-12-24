"""Copy Animation From File (2.5.56): a set's Start, Loop and End for the Target, from another .blend.

His words (12-17): "a better way for me to use existing animations". He appended xenogrub_nurse_1's
actions by hand and renamed them, and got the grub's End: in that file xenogrub_nurse_1_end keys the
grub's 46 bones and her End is xenogrub_nurse_1_end_f_vco. Names cannot be trusted, so animations are
picked by the bones they key: only those that fit the Target's rig are offered.
"""

import json
import os

import bpy

from . import clipsets
from . import cues
from . import sets_bl
from . import utils

PARTS = ("start", "loop", "end")
PART_NAMES = {"start": "Start", "loop": "Loop", "end": "End"}
KEPT_KEY = "ssf_cue_markers"      # cues_bl.KEPT_KEY: an action's own cue markers
OWNER_KEY = "ssf_cue_owner"       # cues_bl.OWNER_KEY: the action the timeline's cue markers belong to
REPLACED_SUFFIX = "_replaced"

_found = {"path": "", "sets": [], "items": []}   # the last file read; enum items kept alive here


def _bones(action):
    return {fc.data_path.split('"')[1] for fc in action.fcurves if fc.data_path.startswith('pose.bones["')}


def fit_score(action, rig):
    """How many of the rig's bones the action keys, or 0 when it keys bones the rig does not have
    (another actor's animation). SSF_IK_ handles the rig lacks are not counted (sets_bl.fits)."""
    if not sets_bl.fits(action, rig):
        return 0
    have = set(rig.data.bones.keys())
    return len({b for b in _bones(action) if b in have})


def _cue_list(action):
    try:
        return [[str(n), int(f)] for n, f in json.loads(action.get(KEPT_KEY, "[]"))]
    except (ValueError, TypeError):
        return []


def read_file(path, rig):
    """[{set, number, parts: {part: (action name, score, cue markers)}, label, ticks}] for every set in the
    .blend with at least one part whose animation fits `rig`. The file is read as a linked library and
    let go again; nothing of it stays in this file."""
    path = bpy.path.abspath(path)
    if not os.path.isfile(path):
        raise ValueError(f"no file {path}")
    if os.path.normcase(os.path.abspath(path)) == os.path.normcase(os.path.abspath(bpy.data.filepath or "")):
        raise ValueError("that is the file open now; pick another .blend")
    before = set(bpy.data.libraries)
    with bpy.data.libraries.load(path, link=True) as (src, dst):
        dst.actions = list(src.actions)
        dst.scenes = list(src.scenes[:1])
    libs = [lib for lib in bpy.data.libraries if lib not in before]
    try:
        actions = [a for a in dst.actions if a is not None]
        scene = dst.scenes[0] if dst.scenes and dst.scenes[0] is not None else None
        timeline = [[m.name, m.frame] for m in scene.timeline_markers if cues.cue_id(m.name)] if scene else []
        owner = scene.get(OWNER_KEY) if scene else None
        if scene is not None and owner is None and timeline:
            # A file from before 2.5.54: the timeline's markers belong to the Target's animation.
            top = scene.objects.get(getattr(scene, "ssf_export_target", "") or "")
            r = utils.find_armature_in_hierarchy(top) if top else None
            owner = r.animation_data.action.name if r and r.animation_data and r.animation_data.action else None
        ticks = []
        if scene is not None and hasattr(scene, "ssf_scene") and scene.ssf_scene.shape == 'THREE':
            ticks = [bool(getattr(st, "follow_chest", False)) for st in list(scene.ssf_scene.stages)[:3]]
        sets = {}
        cue_of = {}   # (set, number, part) -> cue markers, from any animation of that part (the grub's Loop holds them)
        for a in actions:
            p = clipsets.parse(a.name)
            if not p.set or p.part not in PARTS:
                continue
            own = _cue_list(a)
            if a.name == owner:
                own = own or timeline
            if own and (p.set, p.number, p.part) not in cue_of:
                cue_of[(p.set, p.number, p.part)] = own
            score = fit_score(a, rig)
            if not score:
                continue
            got = sets.setdefault((p.set, p.number), {})
            if p.part not in got or score > got[p.part][1]:
                got[p.part] = (a.name, score, int(round(a.frame_range[0])), int(round(a.frame_range[1])))
        out = []
        for (key, number), parts in sorted(sets.items()):
            label = f"{key}_{number}: " + ", ".join(
                f"{PART_NAMES[p]} {parts[p][0]}" for p in PARTS if p in parts)
            out.append({"set": key, "number": number, "label": label, "ticks": ticks,
                        "parts": {p: {"action": parts[p][0], "bones": parts[p][1],
                                      "frames": [parts[p][2], parts[p][3]],
                                      "cues": cue_of.get((key, number, p), [])} for p in parts}})
        return out
    finally:
        for lib in libs:
            bpy.data.libraries.remove(lib)


def target_names(scene):
    """{part: new action name} from the open file's Set fields, or None when no Set is typed."""
    key = clipsets.clean_set(scene.ssf_set_name) if scene.ssf_set_name.strip() else ""
    if not key:
        return None
    return {p: clipsets.action_stem(key, scene.ssf_set_number, p) for p in PARTS}


def copy_set(context, path, found, rig, replace=False):
    """Append the set's fitting parts, rename them to the open file's set, carry cue markers and the
    Hands follow chest ticks, put the Start (else the first part) on the Target. Returns (lines, problem)."""
    scene = context.scene
    names = target_names(scene)
    if names is None:
        return [], "Type the Set name and Number for this file first (SF Export > Set), e.g. heatleech_nurse 1"
    parts = [p for p in PARTS if p in found["parts"]]
    taken = [names[p] for p in parts if names[p] in bpy.data.actions]
    if taken and not replace:
        return [], (f"{', '.join(repr(n) for n in taken)} already in this file; tick 'Replace existing' "
                    "(the old ones are kept, renamed ..._replaced)")
    want = [found["parts"][p]["action"] for p in parts]
    before, libs_before = set(bpy.data.actions), set(bpy.data.libraries)
    with bpy.data.libraries.load(bpy.path.abspath(path), link=False) as (src, dst):
        missing = [n for n in want if n not in src.actions]
        dst.actions = [n for n in want if n in src.actions]
    for lib in [l for l in bpy.data.libraries if l not in libs_before]:
        # Appended animations are this file's own; the record of where they came from is let go.
        bpy.data.libraries.remove(lib)
    if missing:
        return [], f"{', '.join(missing)} not in {os.path.basename(path)} any more; read the file again"
    new = {a.name: a for a in bpy.data.actions if a not in before}
    lines = []
    for p in parts:
        src_name = found["parts"][p]["action"]
        # Appended under its own name, or with .001 when this file has one of that name already.
        act = next((a for n, a in new.items() if n == src_name or n.startswith(src_name + ".")), None)
        if act is None:
            return lines, f"{src_name} did not come in"
        old = bpy.data.actions.get(names[p])
        if old is not None and old is not act:
            old.name = names[p] + REPLACED_SUFFIX
            old.use_fake_user = True
            lines.append(f"'{names[p]}' already here: kept as '{old.name}'")
        act.name = names[p]
        act.use_fake_user = True
        cue = found["parts"][p]["cues"]
        if cue:
            act[KEPT_KEY] = json.dumps(cue)
        elif KEPT_KEY in act:
            del act[KEPT_KEY]
        lines.append(f"{PART_NAMES[p]}: '{src_name}' ({found['parts'][p]['bones']} of {rig.name}'s bones) "
                     f"copied as '{act.name}'" + (f", with {len(cue)} cue marker(s)" if cue else ""))
    # The Start goes on the Target; the timeline shows its frames and its cue markers.
    first = names["start"] if "start" in parts else names[parts[0]]
    act = bpy.data.actions[first]
    if rig.animation_data is None:
        rig.animation_data_create()
    if rig.animation_data.action is not None and rig.animation_data.action != act:
        rig.animation_data.action.use_fake_user = True   # 2.5.82 (review): what it replaces is kept
    rig.animation_data.action = act
    a, b = int(round(act.frame_range[0])), int(round(act.frame_range[1]))
    scene.frame_start, scene.frame_end = a, b
    scene.frame_set(a)
    part = clipsets.parse(first).part
    if part in sets_bl.PART_ENUM:
        scene.ssf_set_part = sets_bl.PART_ENUM[part]
    from . import track_bl
    track_bl.sync(scene)
    lines.append(f"'{first}' is on {rig.name} now; the other actors keep their animations")
    ticks = found.get("ticks") or []
    sd = getattr(scene, "ssf_scene", None)
    if any(ticks) and sd is not None and sd.shape == 'THREE' and len(sd.stages) >= 3:
        for i, on in enumerate(ticks[:3]):
            sd.stages[i].follow_chest = on
        lines.append("Hands follow chest ticked as in that file: "
                     + ", ".join(PART_NAMES[PARTS[i]] for i, on in enumerate(ticks[:3]) if on))
    elif any(ticks):
        lines.append("NOTE: that file ticks Hands follow chest on "
                     + ", ".join(PART_NAMES[PARTS[i]] for i, on in enumerate(ticks[:3]) if on)
                     + "; this file's Scene Builder has no Start, Loop, End scene to tick")
    return lines, ""


def _set_items(_self, _context):
    return _found["items"] or [('NONE', "(no set fits the Target)", "")]


class SSF_OT_CopyAnimationFromFile(bpy.types.Operator):
    """Copy a set's Start, Loop and End for the Target from another .blend file. Only animations whose keyed bones fit the Target's rig are offered (never another actor's), renamed to this file's Set and Number. The other actors' animations are left alone"""
    bl_idname = "scene_forge.copy_animation_from_file"
    bl_label = "Copy Animation From File"
    bl_options = {'REGISTER'}

    filepath: bpy.props.StringProperty(subtype='FILE_PATH')
    filter_glob: bpy.props.StringProperty(default="*.blend", options={'HIDDEN'})

    def invoke(self, context, _event):
        if _target(context)[1] is None:
            self.report({'WARNING'}, "Pick an actor with a rig as the Target first.")
            return {'CANCELLED'}
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        _top, rig = _target(context)
        if rig is None:
            self.report({'WARNING'}, "Pick an actor with a rig as the Target first.")
            return {'CANCELLED'}
        try:
            sets = read_file(self.filepath, rig)
        except (ValueError, OSError) as err:
            self.report({'ERROR'}, str(err))
            return {'CANCELLED'}
        if not sets:
            self.report({'WARNING'}, f"No animation in {os.path.basename(self.filepath)} fits {rig.name} "
                                     "(named as a set: name_1_start, _loop, _end)")
            return {'CANCELLED'}
        _found.update({"path": bpy.path.abspath(self.filepath), "sets": sets,
                       "items": [(str(i), s["label"], s["label"]) for i, s in enumerate(sets)]})
        if not bpy.app.background:
            bpy.ops.scene_forge.copy_animation_pick('INVOKE_DEFAULT')
        return {'FINISHED'}


class SSF_OT_CopyAnimationPick(bpy.types.Operator):
    """Copy the picked set's parts for the Target, renamed to this file's Set and Number"""
    bl_idname = "scene_forge.copy_animation_pick"
    bl_label = "Copy Animation"
    bl_options = {'REGISTER', 'UNDO'}

    source_set: bpy.props.EnumProperty(name="Copy", items=_set_items)
    replace: bpy.props.BoolProperty(
        name="Replace existing", default=False,
        description="This file already has animations of those names: rename them ..._replaced (kept) and copy in")

    def invoke(self, context, _event):
        if not _found["sets"]:
            return {'CANCELLED'}
        return context.window_manager.invoke_props_dialog(self, width=560)

    def _picked(self):
        try:
            return _found["sets"][int(self.source_set)]
        except (ValueError, IndexError):
            return None

    def draw(self, context):
        layout = self.layout
        layout.label(text=os.path.basename(_found["path"]), icon='FILE_BLEND')
        layout.prop(self, "source_set", text="")
        names = target_names(context.scene)
        s = self._picked()
        rig = _target(context)[1]
        if names is None:
            layout.label(text="Type this file's Set and Number first (SF Export > Set)", icon='ERROR')
        elif s is not None:
            for p in PARTS:
                if p in s["parts"]:
                    e = s["parts"][p]
                    row = layout.row()
                    row.label(text=f"{PART_NAMES[p]}: {e['action']}  ->  {names[p]}"
                                   + ("  (already here)" if names[p] in bpy.data.actions else ""))
                    if e["cues"]:
                        row.label(text=f"{len(e['cues'])} cue(s)", icon='MARKER_HLT')
                else:
                    layout.label(text=f"{PART_NAMES[p]}: none fits {rig.name if rig else 'the Target'}", icon='INFO')
        layout.prop(self, "replace")

    def execute(self, context):
        _top, rig = _target(context)
        s = self._picked()
        if rig is None or s is None:
            self.report({'WARNING'}, "Pick a set to copy (and an actor with a rig as the Target).")
            return {'CANCELLED'}
        lines, problem = copy_set(context, _found["path"], s, rig, self.replace)
        if problem:
            self.report({'WARNING'}, problem)
            return {'CANCELLED'}
        _found.update({"path": "", "sets": [], "items": []})
        notes = [l for l in lines if l.startswith("NOTE")]
        self.report({'INFO'}, utils.long_report([l for l in lines if not l.startswith("NOTE")] + notes, "Copy From File"))
        return {'FINISHED'}


def _target(context):
    from . import gamepose_bl
    return gamepose_bl.target_actor(context)


classes = (SSF_OT_CopyAnimationFromFile, SSF_OT_CopyAnimationPick)
