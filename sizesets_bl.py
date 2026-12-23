"""Size sets (2.5.61): one .blend holds a set of animations per size of the young.

His words (12-18): "I would have a button for working on the 'newborn' set, that would load the
right action, set the scale, etc." A size's set is named <set>_<stage>_<n>, e.g.
heatleech_carry_newborn_1 and heatleech_carry_juvenile_1: ordinary sets to every other tool
(Start / Loop / End, Play Set, Save/Export Set, Pick Set). The stage in the name gives the size
(utils.SIZE_STAGES, FF's table), so nothing else is stored in the file."""
import json

import bpy

from . import clipsets
from . import cues
from . import cues_bl
from . import look
from . import sets_bl
from . import utils

STAGE_NAMES = {"newborn": "Newborn", "juvenile": "Juvenile", "adolescent": "Adolescent", "adult": "Adult"}


class SizeProblem(Exception):
    """Nothing was changed; the text is for him."""


def young_of(scene):
    """(top, problem): the creature whose size the sets are for: the Target when it is a
    creature, else the only creature in the file."""
    creatures = [top for top, _rig, actor, _vco in sets_bl.scene_actors(scene) if actor.startswith("x")]
    if not creatures:
        return None, "no creature in this file"
    if len(creatures) > 1 and creatures[0].name != scene.ssf_export_target:
        return None, "more than one creature: pick the young as the Target"
    return creatures[0], ""


def current(scene):
    """(base set, stage or '', number) of the set being worked on."""
    key, number, _part = sets_bl.current_set(scene)
    base, stage = clipsets.split_stage(key)
    return base, stage, number


def plan_of(scene, base, stage, number):
    return sets_bl.set_actions(scene, clipsets.join_stage(base, stage), number)


def stages_made(scene, base, number):
    """The stages that have a set in this file."""
    made = set()
    for act in bpy.data.actions:
        p = clipsets.parse(act.name)
        b, stage = clipsets.split_stage(p.set)
        if stage and b == base and p.number == number and not act.name.startswith(sets_bl.clipsets_tmp()):
            made.add(stage)
    return made


def size_of(top, stage):
    return utils.stage_row(top, stage)[1]


def scale_keys(top):
    act = top.animation_data.action if top.animation_data else None
    return act is not None and any(fc.data_path == "scale" for fc in act.fcurves)


def check_sizable(top):
    if scale_keys(top):
        raise SizeProblem(f"{top.name} has scale keys; remove them first so the size holds.")


def put_size(scene, top, stage):
    key, size = utils.stage_row(top, stage)
    utils.set_actor_size(top, size)
    if scene.ssf_export_target == top.name:
        scene.ssf_size_stage = key     # SF Export's Size shows the same choice
    return size


def show(context, base, stage, number):
    """Every actor on this size's animations, the young at its size, the Set fields and the
    timeline to match. Returns (switched, missing, size)."""
    scene = context.scene
    top, problem = young_of(scene)
    if top is None:
        raise SizeProblem(problem[0].upper() + problem[1:] + ".")
    check_sizable(top)
    plan, _problems = plan_of(scene, base, stage, number)
    parts = {p for _t, _r, _a, p, _ac, _v in plan}
    if not parts:
        raise SizeProblem(f"No animation of {clipsets.join_stage(base, stage)}_{number} fits an actor here.")
    now = sets_bl.shown_part(scene)
    part = now if now in parts else next(p for p in clipsets.PARTS + ("",) if p in parts)
    scene.ssf_set_name = clipsets.join_stage(base, stage)
    scene.ssf_set_number = number
    size = put_size(scene, top, stage)
    scene.ssf_set_part = sets_bl.ENUM_OF[part]
    switched, missing, _frames = sets_bl.show_part(context, part)
    context.view_layer.update()
    return switched, missing, size


def _keep_cues(scene):
    """Write the timeline's cue markers onto the animation they belong to, so a copy has them."""
    cues_bl.sync_markers(scene)
    owner = bpy.data.actions.get(scene.get(cues_bl.OWNER_KEY, ""))
    if owner is not None:
        owner[cues_bl.KEPT_KEY] = json.dumps([[m.name, m.frame] for m in scene.timeline_markers
                                              if cues.cue_id(m.name) is not None])


def _new_names(plan, base, stage, number):
    out = []
    for _top, _rig, act, part, _actor, _vco in plan:
        p = clipsets.parse(act.name)
        out.append((act, clipsets.compose(clipsets.join_stage(base, stage), number, part, p.actor, p.vco)))
    names = [n for _a, n in out]
    taken = sorted({n for n in names if n in bpy.data.actions})
    if taken or len(set(names)) < len(names):
        raise SizeProblem("These animation names are already used: " + ", ".join(taken or sorted(names)) + ".")
    return out


def make(context, stage, use_shown):
    """Make the stage's set from the set being worked on: a copy of each of its animations, or
    (use_shown, for a set with no size yet) those animations themselves, renamed.
    Returns the notes for the message."""
    from . import track_bl
    scene = context.scene
    base, now, number = current(scene)
    top, problem = young_of(scene)
    if top is None:
        raise SizeProblem(problem[0].upper() + problem[1:] + ".")
    check_sizable(top)
    if use_shown and now:
        raise SizeProblem(f"This set is already the {STAGE_NAMES[now]} set; copy it instead.")
    plan, problems = plan_of(scene, base, now, number)
    if not plan:
        raise SizeProblem(f"No animation of {clipsets.join_stage(base, now)}_{number} in this file yet.")
    named = _new_names(plan, base, stage, number)
    _keep_cues(scene)
    notes = list(problems)
    if use_shown:
        owner = scene.get(cues_bl.OWNER_KEY)
        for act, name in named:
            old = act.name
            act.name = name
            act.use_fake_user = True
            if owner == old:
                scene[cues_bl.OWNER_KEY] = name
        notes.append(f"{len(named)} animation(s) renamed; clips already exported keep their old names")
    else:
        sources = {a.name for a, _n in named}
        links = [pb.name for _rig, pb, _c in track_bl.links(scene) if pb.get(track_bl.ACTION_PROP) in sources]
        for act, name in named:
            new = act.copy()
            new.name = name
            new.use_fake_user = True
            for k in [k for k in new.keys() if k.startswith("ssf_pack_")]:
                del new[k]          # 2.5.82 (review): a copy is his own, not the pack's clip
        notes.append(f"{len(named)} animation(s) copied")
        if links:
            notes.append(f"Bone Track links stay with the set they were made in ({', '.join(sorted(set(links)))}); "
                         "a bone holds one link in the whole file")
    return notes


class held_size:
    """While a size's clips are written, its young is at that size whatever the view shows; the
    view's size comes back after. A set with no size in its name is written as shown."""

    def __init__(self, context, set_key):
        self.context = context
        self.stage = clipsets.split_stage(set_key)[1]
        self.top = None
        self.note = ""

    def __enter__(self):
        if not self.stage:
            return self
        top, _problem = young_of(self.context.scene)
        if top is None or scale_keys(top):
            return self
        size = size_of(top, self.stage)
        if all(abs(v - size) < 1e-4 for v in top.scale):
            return self
        self.top, self.was, self.stamp = top, tuple(top.scale), top.get("ssf_size")
        utils.set_actor_size(top, size)
        self.context.view_layer.update()
        self.note = f"{top.name} written at its {STAGE_NAMES[self.stage]} size {size:.2f}"
        return self

    def __exit__(self, *_exc):
        if self.top is not None:
            self.top.scale = self.was
            if self.stamp is None:
                self.top.pop("ssf_size", None)
            else:
                self.top["ssf_size"] = self.stamp
            self.context.view_layer.update()
        return False


class SSF_OT_SizeSet(bpy.types.Operator):
    """Work on this size: every actor on its animations, the young at its size, the Set name and the timeline to match. A size with no set yet is made from the one you are on, after asking"""
    bl_idname = "scene_forge.size_set"
    bl_label = "Make This Size's Set"
    bl_options = {'REGISTER', 'UNDO'}

    stage: bpy.props.EnumProperty(items=[(s, STAGE_NAMES[s], "") for s in clipsets.STAGES], options={'HIDDEN'})
    how: bpy.props.EnumProperty(
        name="From", default='COPY',
        items=[('COPY', "Copy", "Copy the animations you are on; they stay as they are"),
               ('USE', "Use these", "The animations you are on are this size: rename them, no copy")])

    def invoke(self, context, _event):
        scene = context.scene
        base, now, number = current(scene)
        if not base or self.stage in stages_made(scene, base, number):
            return self.execute(context)
        top, _problem = young_of(scene)
        shown = utils.actor_size(top) if top is not None else None
        fits = shown is not None and abs(shown - size_of(top, self.stage)) < 1e-3
        self.how = 'USE' if not now and fits else 'COPY'
        return context.window_manager.invoke_props_dialog(self, width=380)

    def draw(self, context):
        base, now, number = current(context.scene)
        layout = self.layout
        layout.label(text=f"Makes {clipsets.join_stage(base, self.stage)}_{number}", icon='ADD')
        layout.label(text=f"From {clipsets.join_stage(base, now)}_{number}")
        if not now:
            layout.row().prop(self, "how", expand=True)
            layout.label(text="Renames these animations" if self.how == 'USE' else "These animations stay as they are",
                         icon='INFO')

    def execute(self, context):
        from . import playset
        playset.stop(context)
        scene = context.scene
        base, now, number = current(scene)
        if not base:
            self.report({'WARNING'}, "Name the set first: New Animation (like heatleech_carry_1), or Set on SF Export.")
            return {'CANCELLED'}
        try:
            notes = []
            if self.stage not in stages_made(scene, base, number):
                notes = make(context, self.stage, self.how == 'USE' and not now)
            switched, missing, size = show(context, base, self.stage, number)
        except SizeProblem as err:
            self.report({'WARNING'}, str(err))
            return {'CANCELLED'}
        text = f"{STAGE_NAMES[self.stage]}, size {size:.2f}: " + ", ".join(f"{t} on {a}" for t, a in switched)
        if missing:
            text += ". No animation of this size for " + ", ".join(missing)
        if notes:
            text += ". " + "; ".join(notes)
        self.report({'WARNING'} if missing else {'INFO'}, text + ".")
        return {'FINISHED'}


def draw_sizes(layout, context):
    """The Size buttons (SF Model > Animate), shown when the file has a creature and a named set.
    Returns whether they were drawn."""
    scene = context.scene
    top, problem = young_of(scene)
    base, now, number = current(scene)
    if not base or (top is None and not problem.startswith("more")):
        return False
    if top is None:
        look.note(layout, context, "Sizes: " + problem, 'INFO')
        return False
    made = stages_made(scene, base, number)
    col = layout.column(align=True)
    col.label(text=f"{top.name} size:")
    for i, stage in enumerate(clipsets.STAGES):
        if i % 2 == 0:      # two to a line: four do not fit a sidebar
            row = col.row(align=True)
        op = row.operator("scene_forge.size_set", text=f"{STAGE_NAMES[stage]} {size_of(top, stage):.2f}",
                          icon='NONE' if stage in made else 'ADD', depress=(stage == now))
        op.stage = stage
    if now in made:
        shown = utils.actor_size(top)
        want = size_of(top, now)
        if shown is None or abs(shown - want) > 1e-3:
            look.note(layout, context, f"{top.name} is not at {want:.2f}: click {STAGE_NAMES[now]}", 'ERROR')
        key = clipsets.join_stage(base, now)
        off = [t.name for t, rig, _a, _v in sets_bl.scene_actors(scene) if sets_bl._action(rig) is not None
               and clipsets.parse(sets_bl._action(rig).name).key != (key, number)]
        if off:
            look.note(layout, context, f"{', '.join(off)} not on this size's animation: click {STAGE_NAMES[now]}", 'ERROR')
    return True


classes = (SSF_OT_SizeSet,)
