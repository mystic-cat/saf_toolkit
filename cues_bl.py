"""Cues placed in Blender: timeline markers named for SIF beats, a panel to manage them,
and the cue list worked out for each exported clip (see cues.py for the rules)."""

import json

import bpy

from . import cues
from . import look
from . import utils
from . import vocab

TEXT_NAME = "Scene Forge cues"
LAST_KEY = "ssf_last_cues"   # scene property: JSON {clip file name: [{"at", "id"}]}


_keep = {"items": []}   # Blender needs the enum item strings kept alive while a dropdown is open


def beat_key(cid):
    """The dropdown's key for a cue id: sif.seed_gut -> SEED_GUT."""
    return (cid[len(cues.PREFIX):] if cid.startswith(cues.PREFIX) else cid).upper()


def beat_items(_self, _context):
    """Every cue in SIF's list with its hover text (2.5.64), then any typed id. The first twelve keep
    their old numbers, so a file saved before still shows the cue it was left on."""
    old = {b.upper(): i for i, b in enumerate(cues.BEATS)}
    items = []
    for i, e in enumerate(vocab.get().cues):
        key = beat_key(e["id"])
        items.append((key, vocab.label(e["id"], e), vocab.hover(e), old.get(key, 100 + i)))
    have = {it[0] for it in items}
    items += [(b.upper(), "sif." + b, f"SIF beat '{b}'", old[b.upper()]) for b in cues.BEATS if b.upper() not in have]
    items.append(('OTHER', "Other id...", "Type any cue id (e.g. mymod.flash). SIF reads only the cues in this list",
                  len(cues.BEATS)))
    if _keep["items"] != items:
        _keep["items"] = items
    return _keep["items"]


def picked_entry(scene):
    """The list's entry for the picked cue, or None (Other id, or a cue the list does not have)."""
    return next((e for e in vocab.get().cues if beat_key(e["id"]) == scene.ssf_cue_beat), None)


def cue_markers(scene):
    """[(index, marker, cue id)] for the scene's cue markers, in frame order."""
    out = []
    for i, m in enumerate(scene.timeline_markers):
        cid = cues.cue_id(m.name)
        if cid is not None:
            out.append((i, m, cid))
    out.sort(key=lambda e: (e[1].frame, e[0]))
    return out


def picked_name(scene, stop=False):
    """The marker name for the picked cue; stop: its =0, where the change stops."""
    entry = picked_entry(scene)
    if scene.ssf_cue_beat == 'OTHER':
        name = cues.make_other_name(scene.ssf_cue_other)
    elif entry is not None:
        value = "0" if stop and vocab.grouped(entry) else ""
        if not value and vocab.takes_value(entry):
            value = scene.ssf_cue_value.strip() or vocab.fixed_value(entry)
        name = (cues.make_marker_name(entry["id"][len(cues.PREFIX):], value) if entry["id"].startswith(cues.PREFIX)
                else cues.make_other_name(entry["id"]))
    else:
        name = cues.make_marker_name(scene.ssf_cue_beat.lower(), scene.ssf_cue_value)
    return cues.with_loop(name, scene.ssf_cue_every_loop)


def target_range(scene):
    """(start, end) frames of the export target's action, or the scene range."""
    top = scene.objects.get(scene.ssf_export_target) if scene.ssf_export_target != "NONE" else None
    rig = utils.find_armature_in_hierarchy(top) if top else None
    action = rig.animation_data.action if rig and rig.animation_data else None
    if action:
        return tuple(action.frame_range)
    return float(scene.frame_start), float(scene.frame_end)


def scene_fps(scene):
    return scene.render.fps / scene.render.fps_base


def _marker(scene, index):
    if 0 <= index < len(scene.timeline_markers):
        return scene.timeline_markers[index]
    return None


class SSF_OT_CueAdd(bpy.types.Operator):
    bl_idname = "scene_forge.cue_add"
    bl_label = "Add Cue Here"
    bl_options = {'REGISTER', 'UNDO'}
    stop: bpy.props.BoolProperty(default=False, options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def description(cls, _context, properties):
        if properties.stop:
            return "Put this cue's =0 on the current frame: the change its last start began stops here"
        return "Put the cue picked above on the current frame"

    def execute(self, context):
        scene = context.scene
        try:
            name = picked_name(scene, self.stop)
        except cues.CueError as err:
            self.report({'WARNING'}, str(err))
            return {'CANCELLED'}
        scene.timeline_markers.new(name, frame=scene.frame_current)
        self.report({'INFO'}, f"Cue {cues.cue_id(name)} on frame {scene.frame_current}")
        return {'FINISHED'}


class SSF_OT_CueJump(bpy.types.Operator):
    bl_idname = "scene_forge.cue_jump"
    bl_label = "Go to Cue"
    index: bpy.props.IntProperty()

    @classmethod
    def description(cls, context, properties):
        m = _marker(context.scene, properties.index)
        cid = cues.cue_id(m.name) if m is not None else None
        return (vocab.cue_hover(vocab.get(), cid) + "\n" if cid else "") + "Click to go to this cue's frame"

    def execute(self, context):
        m = _marker(context.scene, self.index)
        if m is None:
            return {'CANCELLED'}
        context.scene.frame_set(m.frame)
        return {'FINISHED'}


class SSF_OT_CueMoveHere(bpy.types.Operator):
    """Move this cue to the current frame"""
    bl_idname = "scene_forge.cue_move_here"
    bl_label = "Move Cue Here"
    bl_options = {'REGISTER', 'UNDO'}
    index: bpy.props.IntProperty()

    def execute(self, context):
        m = _marker(context.scene, self.index)
        if m is None:
            return {'CANCELLED'}
        m.frame = context.scene.frame_current
        return {'FINISHED'}


class SSF_OT_CueSetValue(bpy.types.Operator):
    """Edit this cue's value: a box opens with its value; type the new one and click OK (blank = equal share)"""
    bl_idname = "scene_forge.cue_set_value"
    bl_label = "Cue Value"
    bl_options = {'REGISTER', 'UNDO'}
    index: bpy.props.IntProperty(options={'HIDDEN'})
    value: bpy.props.StringProperty(name="Value", description="The cue's value, e.g. 0.5 (blank = equal share)")

    def invoke(self, context, _event):
        m = _marker(context.scene, self.index)
        beat, old = cues.split_id(cues.cue_id(m.name) or "") if m is not None else (None, "")
        if beat is None:
            self.report({'WARNING'}, "Only a sif.<beat> cue has a value; rename other cues in the timeline")
            return {'CANCELLED'}
        self.value = old
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        m = _marker(context.scene, self.index)
        if m is not None:
            self.layout.label(text=f"{cues.cue_id(m.name)} on frame {m.frame}")
        self.layout.prop(self, "value")

    def execute(self, context):
        scene = context.scene
        m = _marker(scene, self.index)
        if m is None:
            return {'CANCELLED'}
        beat, _old = cues.split_id(cues.cue_id(m.name) or "")
        if beat is None:
            self.report({'WARNING'}, "Only a sif.<beat> cue has a value; rename other cues in the timeline")
            return {'CANCELLED'}
        # Typed in the box (or the redo panel); run from a script without one: the Value field above.
        value = self.value if self.properties.is_property_set("value") else scene.ssf_cue_value
        try:
            m.name = cues.with_loop(cues.make_marker_name(beat, value), cues.cue_repeat(m.name) == "loop")
        except cues.CueError as err:
            self.report({'WARNING'}, str(err))
            return {'CANCELLED'}
        return {'FINISHED'}


class SSF_OT_CueToggleLoop(bpy.types.Operator):
    """Fire this cue on every pass of a looping stage, or only on the first pass"""
    bl_idname = "scene_forge.cue_toggle_loop"
    bl_label = "Every Loop"
    bl_options = {'REGISTER', 'UNDO'}
    index: bpy.props.IntProperty()

    def execute(self, context):
        m = _marker(context.scene, self.index)
        if m is None or cues.cue_id(m.name) is None:
            return {'CANCELLED'}
        m.name = cues.with_loop(m.name, cues.cue_repeat(m.name) != "loop")
        return {'FINISHED'}


class SSF_OT_CueDelete(bpy.types.Operator):
    """Delete this cue marker"""
    bl_idname = "scene_forge.cue_delete"
    bl_label = "Delete Cue"
    bl_options = {'REGISTER', 'UNDO'}
    index: bpy.props.IntProperty()

    def execute(self, context):
        scene = context.scene
        m = _marker(scene, self.index)
        if m is None:
            return {'CANCELLED'}
        scene.timeline_markers.remove(m)
        return {'FINISHED'}


class SSF_PT_Cues(bpy.types.Panel):
    bl_label = "Cues"
    bl_idname = "SSF_PT_Cues"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "SF Cues"

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        v = vocab.get()
        body = look.section(layout, "Cues For", 'OUTLINER_OB_ARMATURE')
        utils.draw_target(look.fields(body), context)
        for label, n in cues_elsewhere(scene):
            look.note(body, context, f"{n} cue{'s are' if n != 1 else ' is'} on {label}: make it the Target to see "
                                     f"{'them' if n != 1 else 'it'}", 'INFO', grey=False)

        box = look.section(layout, f"Add a Cue on Frame {scene.frame_current}", 'ADD')
        if v.problem:
            look.note(box, context, v.problem, 'ERROR')
        entry = picked_entry(scene)
        pairs = entry is not None and vocab.grouped(entry)
        col = look.fields(box)
        col.prop(scene, "ssf_cue_beat", text="Cue")
        if scene.ssf_cue_beat == 'OTHER':
            col.prop(scene, "ssf_cue_other", text="Id")
        elif entry is None or vocab.takes_value(entry):
            col.prop(scene, "ssf_cue_value", text="Share" if pairs else "Value")
            if not scene.ssf_cue_value.strip():
                fixed = vocab.fixed_value(entry) if entry is not None else ""
                look.note(box, context, f"Blank = {fixed}" if fixed else
                          "Blank = one steady change, first cue to last" if pairs else "Blank = equal share", 'INFO')
        col.prop(scene, "ssf_cue_every_loop")
        row = look.buttons(box, main=True)
        if pairs:
            row.operator("scene_forge.cue_add", text="Add Start Here", icon='MARKER_HLT').stop = False
            row.operator("scene_forge.cue_add", text="Add Stop (=0) Here", icon='MARKER').stop = True
        else:
            row.operator("scene_forge.cue_add", icon='MARKER_HLT').stop = False

        start, end = target_range(scene)
        fps = scene_fps(scene)
        first, last = cues.preview_times(start, end, fps)
        found = cue_markers(scene)
        box = look.section(layout, f"Cues in Frames {start:g} to {end:g} ({len(found)})", 'TIME')
        col = box.column(align=True)
        for index, m, cid in found:
            row = col.row(align=True)
            try:
                at, moved = cues.cue_at(m.frame, start, end, fps, first, last, scene.ssf_cue_lead)
                where = f"{at:.3f}" + (" *" if moved else "")
            except cues.CueError:
                where = "outside"
            split = row.split(factor=0.2)
            op = split.operator("scene_forge.cue_jump", text=f"{m.frame}", emboss=True)
            op.index = index
            name = split.row()
            name.alignment = 'LEFT'
            name.operator("scene_forge.cue_jump", text=f"{cid}  at {where}", emboss=False).index = index
            loop = cues.cue_repeat(m.name) == "loop"
            row.operator("scene_forge.cue_toggle_loop", text="", icon='FILE_REFRESH',
                         depress=loop).index = index
            row.operator("scene_forge.cue_set_value", text="", icon='GREASEPENCIL').index = index
            row.operator("scene_forge.cue_move_here", text="", icon='TRIA_DOWN_BAR').index = index
            row.operator("scene_forge.cue_delete", text="", icon='X').index = index
        if found:
            look.tip(box, context, "Click a frame number to go there. * = moved: lead clamp or clip end")
        else:
            look.note(box, context, "No cues on this animation yet")
        ids = [cid for _i, _m, cid in found]
        for name, total in vocab.shares(v, ids).items():
            good = abs(total - 1) <= 0.011
            box.label(text=f"{name} shares add up to {total:g}" + ("" if good else " (should be 1)"),
                      icon='CHECKMARK' if good else 'INFO')
        for w in vocab.check_cues(v, ids, whole=False):
            look.note(box, context, w, 'ERROR')

        box = look.section(layout, "When Exporting", 'EXPORT')
        col = look.fields(box)
        col.prop(scene, "ssf_cue_lead")
        col.prop(scene, "ssf_cues_on_export")


def _record(scene, clip, lane):
    try:
        last = json.loads(scene.get(LAST_KEY, "{}"))
    except ValueError:
        last = {}
    last[clip] = lane
    scene[LAST_KEY] = json.dumps(last)


# 2.5.54: cue markers belong to an animation. The timeline shows the cue markers of the animation on
# the Target's rig; switching it (Start / Loop / End, or the Action editor) keeps the timeline's
# markers on the animation left and shows the new one's. His words (12-17): "The cues should only be
# in the loop. I don't know why it's showing on start or end." The End was written while the
# timeline still showed the Loop's markers, so the End clip took the Loop's cues.
OWNER_KEY = "ssf_cue_owner"         # scene: the animation whose cue markers the timeline shows
OWNER_REF = "ssf_cue_owner_ref"     # scene: the same animation as a pointer, so a rename by hand is followed (2.5.82)
KEPT_KEY = "ssf_cue_markers"        # action: its own cue markers, JSON [[name, frame]] (gamepose_bl)


def _shown_action(scene):
    rig = None
    target = scene.objects.get(getattr(scene, "ssf_export_target", "") or "")
    if target is not None:
        rig = utils.find_armature_in_hierarchy(target)
    if rig is None or rig.animation_data is None or rig.animation_data.action is None:
        rig = next((o for o in scene.objects if o.type == 'ARMATURE' and o.animation_data
                    and o.animation_data.action), None)
    return rig.animation_data.action if rig is not None else None


def _kept(action):
    try:
        return [(str(n), int(f)) for n, f in json.loads(action.get(KEPT_KEY, "[]"))]
    except (ValueError, TypeError):
        return []


def cues_elsewhere(scene):
    """[(actor label, cue count)] for the other actors whose animation on screen holds cues (2.5.84,
    review 45: the cues are the Target's animation's, so they looked lost when the Target changed)."""
    out = []
    target = scene.objects.get(getattr(scene, "ssf_export_target", "") or "")
    for obj in scene.objects:
        if obj.parent is not None or obj is target:
            continue
        rig = utils.find_armature_in_hierarchy(obj)
        act = rig.animation_data.action if rig is not None and rig.animation_data else None
        n = len(_kept(act)) if act is not None else 0
        if n:
            out.append((utils.actor_label(obj), n))
    return out


def _loop_of(action):
    """The Loop animation of the action's set (seed_drain_1_start -> seed_drain_1_loop), or None."""
    from . import clipsets
    p = clipsets.parse(action.name)
    if not p.set or p.part == "loop":
        return None
    for a in bpy.data.actions:
        q = clipsets.parse(a.name)
        if q.set == p.set and q.number == p.number and q.part == "loop" and q.actor == p.actor:
            return a
    return None


def _drop_copied(scene, loop):
    """Clips of the Loop's set other than the Loop whose recorded cues are exactly the Loop clip's
    were written while the timeline showed the Loop's markers (before 2.5.54): they record none."""
    from . import clipsets
    try:
        last = json.loads(scene.get(LAST_KEY, "{}"))
    except ValueError:
        return
    lp = clipsets.parse(loop.name)
    loops = [v for k, v in last.items() if clipsets.parse(k).part == "loop" and clipsets.parse(k).set == lp.set
             and clipsets.parse(k).number == lp.number and v]
    changed = False
    for k, v in last.items():
        q = clipsets.parse(k)
        if q.set == lp.set and q.number == lp.number and q.part in ("start", "end") and v and v in loops:
            last[k] = []
            changed = True
    if changed:
        scene[LAST_KEY] = json.dumps(last)


def sync_markers(scene):
    """Show the cue markers of the animation on the Target's rig. True when the timeline changed.
    Not while a clip is written (the export shows each part's own) or Play Set plays."""
    from . import props_bl, track_bl
    if props_bl.held() or track_bl._playing:
        return False
    act = _shown_action(scene)
    if act is None or act.name.startswith(("SSF_TMP_", "SAF_TMP_", "ssf_tmp_")):
        return False
    owner = scene.get(OWNER_KEY)
    ref = scene.get(OWNER_REF)
    ref = ref if isinstance(ref, bpy.types.Action) else None
    if owner == act.name:
        if ref != act:
            scene[OWNER_REF] = act
        return False
    if owner and ref == act:
        # 2.5.82 (review): the animation was renamed by hand: the cues on the timeline are still its own
        scene[OWNER_KEY] = act.name
        return False
    markers = scene.timeline_markers
    mine = [(m.name, m.frame) for m in markers if cues.cue_id(m.name)]
    if owner is None:
        # First time in this file: cue markers made before 2.5.54 sit on the timeline for every part.
        # Every-loop cues are the Loop's; the rest stay with the animation shown.
        loop = _loop_of(act)
        give = [(n, f) for n, f in mine if cues.cue_repeat(n) == "loop"] if loop is not None else []
        if give:
            loop[KEPT_KEY] = json.dumps(_kept(loop) + [[n, f] for n, f in give])
            for m in [m for m in markers if (m.name, m.frame) in give]:
                markers.remove(m)
        if give:
            _drop_copied(scene, loop)
        scene[OWNER_KEY] = act.name
        scene[OWNER_REF] = act
        return bool(give)
    old = bpy.data.actions.get(owner) if owner else None
    if old is None and owner and ref is not None and ref.name in bpy.data.actions:
        old = ref               # renamed by hand, then another animation shown
    if old is not None:
        old[KEPT_KEY] = json.dumps([[n, f] for n, f in mine])
    scene[OWNER_REF] = act
    for m in [m for m in markers if cues.cue_id(m.name)]:
        markers.remove(m)
    for n, f in _kept(act):
        markers.new(n, frame=f)
    scene[OWNER_KEY] = act.name
    return True


def export_cues(context, top_root, export_path, action, first_time, last_time):
    """Work out the cue list for a written clip, record it, and return the export note."""
    scene = context.scene
    if not scene.ssf_cues_on_export:
        return ""
    markers = [(m.name, m.frame) for m in scene.timeline_markers]
    clip = export_path.replace("\\", "/").rsplit("/", 1)[-1]
    if not any(cues.cue_id(n) for n, _f in markers):
        # 2.5.54: a clip written without cues records none, so a list from an older export of the
        # same clip is not used by the Scene Builder (his End kept the Loop's cues, 12-17).
        _record(scene, clip, [])
        return ""
    if action:
        start, end = action.frame_range
    else:
        start, end = scene.frame_start, scene.frame_end
    fps = scene_fps(scene)
    found, skipped = cues.cues_from_markers(markers, start, end, fps, first_time, last_time, scene.ssf_cue_lead)
    lines = cues.report_lines(clip, found, skipped, scene.ssf_cue_lead, fps)
    block = bpy.data.texts.get(TEXT_NAME) or bpy.data.texts.new(TEXT_NAME)
    block.write("\n".join(lines) + "\n\n")
    _record(scene, clip, cues.lane(found))
    note = f" ({len(found)} cue(s): " + ", ".join(f"{c['id']} at {c['at']}" for c in found)
    if skipped:
        note += f"; {len(skipped)} marker(s) NOT written, see the '{TEXT_NAME}' text"
    return note + ")"


classes = (SSF_OT_CueAdd, SSF_OT_CueJump, SSF_OT_CueMoveHere, SSF_OT_CueSetValue, SSF_OT_CueToggleLoop,
           SSF_OT_CueDelete, SSF_PT_Cues)

PROPS = ("ssf_cue_beat", "ssf_cue_value", "ssf_cue_other", "ssf_cue_lead", "ssf_cues_on_export", "ssf_cue_every_loop")


def register_props():
    S = bpy.types.Scene
    S.ssf_cue_beat = bpy.props.EnumProperty(name="Cue", description="The cue to place; hover over one in the list for what it does", items=beat_items)
    S.ssf_cue_value = bpy.props.StringProperty(
        name="Value", description="The beat's share, e.g. 0.5. Blank = an equal share of the scene's cues of this beat (needs the new SIF.dll)",
        default="")
    S.ssf_cue_other = bpy.props.StringProperty(name="Cue Id", description="Any cue id, e.g. mymod.flash", default="")
    S.ssf_cue_lead = bpy.props.FloatProperty(
        name="Lead (s)", description="Fire every cue this many seconds earlier on export (never before the clip's start)",
        default=0.0, min=0.0, max=10.0, precision=2, step=5)
    S.ssf_cue_every_loop = bpy.props.BoolProperty(
        name="Every Loop", default=False,
        description="The new cue fires on every pass of a looping stage (\"repeat\": \"loop\"); off = the first pass only")
    S.ssf_cues_on_export = bpy.props.BoolProperty(
        name="Write Cues on Export", description="Work out the cue list from the timeline markers each time a clip is exported",
        default=True)


def unregister_props():
    for prop in PROPS:
        if hasattr(bpy.types.Scene, prop):
            delattr(bpy.types.Scene, prop)
