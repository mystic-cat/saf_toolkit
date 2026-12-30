"""Load game pose: put a PoseCapture.dll capture on the Target actor's rig (Blender side).

The math is in gamepose.py (pure Python, unit tested); this file only reads the rig, sets
pose bones and writes actions.
"""
import math
import os

import bpy
from bpy_extras.io_utils import ImportHelper
from mathutils import Matrix

from . import clipsets
from . import cues
from . import ik_bl
from . import sets_bl
from . import folders
from . import gamepose
from . import look
from . import takeloop
from . import utils

ANCHOR = "Root"


def _top(obj):
    while obj.parent:
        obj = obj.parent
    return obj


def carries_up_turn(top):
    """Whether the actor's top object carries the glTF Z-up to Y-up turn (gamepose.ROOT_OBJECT_TURN).

    Every top object the toolkit's importers make does: a template's "Root" empty, and a VCO
    body's armature, which the VCO import renames (e.g. "VCOFemale") and stamps with the race.
    Telling them by name alone laid a VCO body flat (found 12-14, tests/blender_gamepose_vco.py)."""
    return top.name.split(".")[0] == ANCHOR or bool(utils.get_race_stamp(top))


def target_actor(context):
    """(top object, armature) of the panel's Target, else of the active object."""
    scene = context.scene
    name = getattr(scene, "ssf_export_target", "NONE")
    top = scene.objects.get(name) if name and name != "NONE" else None
    if top is None and context.active_object is not None:
        top = _top(context.active_object)
    if top is None:
        return None, None
    return top, utils.find_armature_in_hierarchy(top)


def _rows(m):
    return [list(r) for r in m]


def rig_rest(armature):
    """(rest matrix_local per bone, parent per bone, bone names parents-first)."""
    rest, parent_of, order = {}, {}, []

    def walk(bone):
        order.append(bone.name)
        rest[bone.name] = _rows(bone.matrix_local)
        parent_of[bone.name] = bone.parent.name if bone.parent else None
        for child in bone.children:
            walk(child)
    for bone in armature.data.bones:
        if bone.parent is None:
            walk(bone)
    return rest, parent_of, order


def solve(context, top, armature, cap, frame=None, unit_mode='AUTO', travel=False, first=0, pose_frame=None):
    """Pose-bone basis matrices for one capture frame. Returns (basis, matched, unit_scale).

    unit_mode: 'AUTO' (measure), 'ONE' (as is) or a number (rig units per game unit).
    first, pose_frame: see gamepose.take_frame_targets.
    """
    rest, parent_of, order = rig_rest(armature)
    names = [b["name"] for b in cap["bones"]]
    matched = gamepose.match_names(names, order)
    if not matched:
        raise gamepose.CaptureError("no bone in the capture has a name the rig has")

    # The rig's frame relative to the actor's top object (Root): anchor matrix in armature space.
    arm_inv = armature.matrix_world.inverted()
    has_turn = carries_up_turn(top)
    anchor_obj = Matrix(gamepose.actor_frame(_rows(top.matrix_world), has_turn))
    root_in_arm = arm_inv @ anchor_obj

    unit = float(unit_mode) if isinstance(unit_mode, (int, float)) else 1.0
    if unit_mode == 'AUTO':
        rel = gamepose.relative_to_top(gamepose.worlds(cap, frame))
        by_capture = dict(zip(names, rel))
        rel_rig = [by_capture[matched[b]] for b in matched]
        top_inv = anchor_obj.inverted()
        heads = {b: list(top_inv @ armature.matrix_world @ armature.data.bones[b].head_local) for b in matched}
        unit, _pairs = gamepose.detect_unit_scale(rel_rig, list(matched), heads,
                                                  {b: parent_of[b] for b in matched})

    if frame is None:
        targets = gamepose.anchor(gamepose.capture_targets(cap, None, unit), ANCHOR, _rows(root_in_arm))
    else:
        targets = gamepose.take_frame_targets(cap, frame, unit, travel, ANCHOR, _rows(root_in_arm),
                                              first, pose_frame)
    wanted = {b: targets[c] for b, c in matched.items()}
    basis = gamepose.pose_basis(wanted, rest, parent_of, order)
    if cap.get("plugin") == "af_to_capture":
        # skeleton.rig's joints are not the body's (shoulder 1.4 cm, wrist 0.9 cm further out): keep the
        # rig's own places below COM, or the IK keeps the difference and the elbow slides as it bends.
        for bone in basis:
            up = parent_of.get(bone)
            while up and up != "COM":
                up = parent_of.get(up)
            if up:
                for i in range(3):
                    basis[bone][i][3] = 0.0
    return basis, matched, unit


def apply_pose(armature, basis, bones):
    for name in bones:
        armature.pose.bones[name].matrix_basis = Matrix(basis[name])


def _rotation_path(pb):
    if pb.rotation_mode == 'QUATERNION':
        return "rotation_quaternion", 4
    if pb.rotation_mode == 'AXIS_ANGLE':
        return "rotation_axis_angle", 4
    return "rotation_euler", 3


def _channels(pb, m):
    """[(data_path suffix, values)] for one basis matrix, in the pose bone's rotation mode."""
    loc, rot, scale = Matrix(m).decompose()
    path, _size = _rotation_path(pb)
    if path == "rotation_quaternion":
        r = list(rot)
    elif path == "rotation_axis_angle":
        axis, angle = rot.to_axis_angle()
        r = [angle, axis[0], axis[1], axis[2]]
    else:
        r = list(rot.to_euler(pb.rotation_mode))
    return [("location", list(loc)), (path, r), ("scale", list(scale))]


def write_action(action, armature, keyed):
    """keyed: [(frame, {bone: basis 4x4})]. Writes every channel of every listed bone."""
    if not keyed:
        return
    bones = list(keyed[0][1].keys())
    for name in bones:
        pb = armature.pose.bones[name]
        series = [(f, _channels(pb, basis[name])) for f, basis in keyed]
        for ch_index, (suffix, _vals) in enumerate(series[0][1]):
            path = f'pose.bones["{name}"].{suffix}'
            for axis in range(len(series[0][1][ch_index][1])):
                fc = action.fcurves.find(path, index=axis)
                if fc is None:
                    fc = action.fcurves.new(path, index=axis, action_group=name)
                points = []
                for f, chans in series:
                    points.extend((float(f), float(chans[ch_index][1][axis])))
                start = len(fc.keyframe_points)
                fc.keyframe_points.add(len(series))
                for k in range(len(series)):
                    kp = fc.keyframe_points[start + k]
                    kp.co = (points[2 * k], points[2 * k + 1])
                    kp.interpolation = 'LINEAR'
                fc.update()


def key_current(armature, bones, frame):
    """Key the bones' location, rotation and scale on frame; never the TF_ physics or helper
    bones (the game moves them; a key would hold them still in the clip)."""
    for name in bones:
        if name in armature.data.bones and utils.is_game_driven(armature.data.bones[name]):
            continue
        pb = armature.pose.bones[name]
        path, _ = _rotation_path(pb)
        for p in ("location", path, "scale"):
            pb.keyframe_insert(p, frame=frame, group=name)


def save_pose_asset(armature, basis, bones, name):
    """A one-frame action marked as an asset: what Blender 3.6's pose library lists."""
    action = bpy.data.actions.new(name)
    write_action(action, armature, [(1, {b: basis[b] for b in bones})])
    action.use_fake_user = True
    action.asset_mark()
    action.asset_data.description = "Game pose from PoseCapture"
    action.asset_data.tags.new("game pose")
    return action

def write_take(context, top, armature, cap, action, bones, unit, travel, plan):
    """Key the take into action. plan: [(frame whose pose is keyed, frame whose time and travel)]."""
    fps = context.scene.render.fps / context.scene.render.fps_base
    start = context.scene.frame_start
    times = gamepose.frame_times(cap)
    first = plan[0][1]
    t0 = times[first] if times else 0.0
    keyed = []
    for pose_frame, at in plan:
        b, _m, _u = solve(context, top, armature, cap, at, unit, travel, first,
                          None if pose_frame == at else pose_frame)
        keyed.append((start + (times[at] - t0) * fps, {n: b[n] for n in bones
                                                       if not utils.is_game_driven(armature.data.bones[n])}))
    for fc in list(action.fcurves):
        action.fcurves.remove(fc)
    write_action(action, armature, keyed)
    action.use_frame_range = True
    action.frame_start = keyed[0][0]
    action.frame_end = max(keyed[-1][0], keyed[0][0] + 1)
    return keyed


def apply_loop(context, top, armature, cap, action, bones, unit, travel, result):
    """Write the take trimmed to result (a takeloop.LoopResult), or whole when no loop was found.
    Returns the note for the report and stores what was chosen on the action and the scene."""
    n = gamepose.frame_count(cap)
    if result is not None and result.found:
        plan = takeloop.trim_plan(cap, result.start, result.end)
    else:
        plan = [(k, k) for k in range(n)]
    write_take(context, top, armature, cap, action, bones, unit, travel, plan)
    action.use_cyclic = bool(result is not None and result.found)
    if result is None:
        note = ""
    else:
        note = result.text()
        if result.found and travel:
            dist, yaw = takeloop.travel_per_cycle(cap, result.start, result.end)
            note += (f"; travel per loop {dist:.3f} m, turn {yaw:.1f} deg, kept: the last key is the "
                     f"first pose carried on by it (a plain repeat jumps back by that much)")
        elif not result.found:
            note += "; nothing trimmed"
    if result is None:
        note = "whole take, not trimmed (Find Loop searches it)"
    action["ssf_loop_found"] = bool(result is not None and result.found)
    action["ssf_loop_text"] = note
    action[TAKE_PRINT] = str(_print_of(action))     # 2.5.84: a later hand edit shows as a different print
    scene = context.scene
    if result is not None and result.end > result.start:
        scene.ssf_loop_start, scene.ssf_loop_end = result.start, result.end
    else:
        scene.ssf_loop_start, scene.ssf_loop_end = 0, max(0, n - 1)
    return note


def select_keyed(armature, bones):
    """Select the keyed bones (only those). The Dope Sheet and Action Editor show only selected
    bones' channels by default ("Only Show Selected"), and a fresh import selects none: his
    first take looked empty for that reason alone (12-14)."""
    keyed = set(bones)
    for b in armature.data.bones:
        b.select = b.name in keyed


def put_on_rig(armature, action):
    """Make action the rig's active action. Returns a note, naming the action it replaced
    (kept with a fake user so it is not lost when the file is saved)."""
    if armature.animation_data is None:
        armature.animation_data_create()
    old = armature.animation_data.action
    armature.animation_data.action = action
    if old is not None and old != action:
        old.use_fake_user = True
        return f"now playing on the rig; its action '{old.name}' kept (fake user)"
    return "now playing on the rig"


def match_scene(scene, action):
    """The scene's frame range set to the action's."""
    scene.frame_start = int(math.floor(action.frame_start))
    scene.frame_end = max(scene.frame_start + 1, int(math.ceil(action.frame_end - 1e-6)))


TAKE_PRINT = "ssf_take_print"     # on a take's animation: its keys as the tool last wrote them


def take_edited(action):
    """True when the take's keys were changed by hand since the tool wrote them (unknown, so False, for
    a take loaded before 2.5.84)."""
    had = action.get(TAKE_PRINT) if action is not None else None
    return had is not None and had != str(_print_of(action))


def take_action(armature):
    """The recorded take last loaded onto this rig (an action that knows its capture file)."""
    name = armature.get("ssf_take_action") if armature is not None else None
    action = bpy.data.actions.get(name) if name else None
    if action is None or "ssf_take_path" not in action:
        return None
    return action


class SSF_OT_LoadGamePose(bpy.types.Operator, ImportHelper):
    """Pose the Target actor's rig from a PoseCapture file written by the game"""
    bl_idname = "scene_forge.load_game_pose"
    bl_label = "Load Game Pose"
    bl_options = {'REGISTER', 'UNDO'}

    filename_ext = ".json"
    filter_glob: bpy.props.StringProperty(default="*.json", options={'HIDDEN'})

    key_pose: bpy.props.BoolProperty(
        name="Key on frame", default=False,
        description="Insert keys for every matched bone on the frame below")
    key_frame: bpy.props.IntProperty(name="Frame", default=1)
    save_to_library: bpy.props.BoolProperty(
        name="Save to pose library", default=False,
        description="Also store the pose as a pose asset (an action marked as asset) under the capture's name")
    take_frame: bpy.props.IntProperty(
        name="Take frame", default=0, min=0,
        description="For a recorded take: which recorded frame to use as the pose (0 = first)")
    take_travel: bpy.props.EnumProperty(
        name="Take", default='IN_PLACE',
        items=(('IN_PLACE', "In place", "The actor stays where it stands; only the body moves"),
               ('TRAVEL', "With travel", "The body moves through the scene as the actor moved in the game")),
    )
    take_as_action: bpy.props.BoolProperty(
        name="Recorded take as action", default=True,
        description="For a recorded take: also write every recorded frame into a new action named after the take")
    take_to_scene: bpy.props.BoolProperty(
        name="Play take on the rig", default=True,
        description="For a recorded take: make its action the rig's active action (any action the rig "
                    "had is kept with a fake user), and set the scene's frame rate and frame range to the take")
    trim_loop: bpy.props.BoolProperty(
        name="Trim to one loop", default=False,
        description="For a recorded take: find the cycle and cut the action to exactly one loop, "
                    "its first key repeated at the end")
    loop_join_limit: bpy.props.FloatProperty(
        name="Join limit", default=takeloop.JOIN_LIMIT_DEG, min=0.1, max=180.0, subtype='NONE',
        description="Worst bone mismatch in degrees at the loop's join above which no loop is "
                    "reported and nothing is trimmed")
    unit_mode: bpy.props.EnumProperty(
        name="Units", default='AUTO',
        items=(('AUTO', "Measure", "Measure game units against the rig's bone lengths"),
               ('ONE', "As is", "Use the capture's numbers as the rig's units")),
    )

    def invoke(self, context, event):
        self.filepath = folders.start_path("poses")
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "key_pose")
        row = layout.row()
        row.enabled = self.key_pose
        row.prop(self, "key_frame")
        layout.prop(self, "save_to_library")
        layout.prop(self, "take_frame")
        layout.prop(self, "take_as_action")
        row = layout.row()
        row.enabled = self.take_as_action
        row.prop(self, "take_to_scene")
        row = layout.row()
        row.enabled = self.take_as_action
        row.prop(self, "trim_loop")
        row = layout.row()
        row.enabled = self.take_as_action and self.trim_loop
        row.prop(self, "loop_join_limit")
        layout.prop(self, "take_travel")
        layout.prop(self, "unit_mode")

    def execute(self, context):
        top, armature = target_actor(context)
        if armature is None:
            self.report({'WARNING'}, "Pick an actor with a rig as the Target first.")
            return {'CANCELLED'}
        stop = ik_bl.blocked(armature, "load the game pose")
        if stop:
            self.report({'WARNING'}, stop)
            return {'CANCELLED'}
        folders.remember("poses", bpy.path.abspath(self.filepath))
        try:
            cap = gamepose.load_capture(self.filepath)
            frames = gamepose.frame_count(cap)
            frame = None
            if frames:
                frame = min(self.take_frame, frames - 1)
            basis, matched, unit = solve(context, top, armature, cap, frame, self.unit_mode)
        except gamepose.CaptureError as e:
            self.report({'ERROR'}, f"Load Game Pose: {e}")
            return {'CANCELLED'}

        name = cap.get("name") or os.path.splitext(os.path.basename(self.filepath))[0]
        bones = list(matched)
        apply_pose(armature, basis, bones)
        notes = [f"{len(bones)} of {len(armature.data.bones)} bones matched", gamepose.layout_note(cap)]
        if abs(unit - 1.0) > 1e-3:
            notes.append(f"units x{unit:.4g}")
        if self.key_pose:
            if armature.animation_data is None:
                armature.animation_data_create()
            key_current(armature, bones, self.key_frame)
            notes.append(f"keyed on {self.key_frame}")
        if self.save_to_library:
            action = save_pose_asset(armature, basis, bones, name)
            notes.append(f"pose asset '{action.name}'")
        if frames and self.take_as_action:
            travel = self.take_travel == 'TRAVEL'
            result = None
            if self.trim_loop:
                try:
                    result = takeloop.find_loop(cap, self.loop_join_limit)
                except gamepose.CaptureError as e:
                    result = takeloop.LoopResult(False, str(e))
            action = bpy.data.actions.new(name)
            action.use_fake_user = True
            action["ssf_take_path"] = bpy.path.abspath(self.filepath)
            action["ssf_take_travel"] = travel
            action["ssf_take_unit"] = float(unit)
            action["ssf_take_frames"] = frames
            scene = context.scene
            rate = gamepose.frame_rate(cap)
            old_fps = scene.render.fps / scene.render.fps_base
            if self.take_to_scene and rate and abs(rate - old_fps) > 1e-6:
                scene.render.fps, scene.render.fps_base = rate, 1.0
            action["ssf_take_to_scene"] = bool(self.take_to_scene)
            note = apply_loop(context, top, armature, cap, action, bones, unit, travel, result)
            armature["ssf_take_action"] = action.name
            how = "with travel" if travel else "in place"
            notes.append(f"take action '{action.name}' ({frames} frames, {how})")
            if note:
                notes.append(note)
            moved, bone = takeloop.largest_move(cap)
            notes.append(f"largest move {moved * 1000:.0f} mm ({bone})"
                         + (": small, hard to see in playback" if moved < 0.02 else ""))
            action["ssf_take_move_mm"] = moved * 1000.0
            action["ssf_take_move_bone"] = bone
            select_keyed(armature, bones)
            if self.take_to_scene:
                notes.append(put_on_rig(armature, action))
                match_scene(scene, action)
                fps_now = scene.render.fps / scene.render.fps_base
                notes.append(f"scene frames {scene.frame_start}-{scene.frame_end} at {fps_now:g} fps"
                             + (f" (was {old_fps:g})" if abs(fps_now - old_fps) > 1e-6 else ""))
                scene.frame_set(scene.frame_start)
            else:
                notes.append("not put on the rig (Play take on the rig was off)")
        armature["ssf_game_pose"] = name
        self.report({'INFO'}, f"Game pose '{name}': " + ", ".join(notes))
        return {'FINISHED'}


class SSF_OT_RetrimTake(bpy.types.Operator):
    """Cut the last loaded take again: from the start and end frames given, or find the loop anew"""
    bl_idname = "scene_forge.retrim_take"
    bl_label = "Re-trim Take"
    bl_options = {'REGISTER', 'UNDO'}

    start: bpy.props.IntProperty(name="Start", default=0, min=0,
                                 description="Recorded frame the loop starts on (0 = first)")
    end: bpy.props.IntProperty(name="End", default=1, min=0,
                               description="Recorded frame whose pose is the start again (its key becomes the start's pose)")
    find: bpy.props.BoolProperty(name="Find the loop", default=False,
                                 description="Search the take for the loop instead of using Start and End")
    whole: bpy.props.BoolProperty(name="Whole take", default=False,
                                  description="Put the whole take back, untrimmed")

    def execute(self, context):
        top, armature = target_actor(context)
        stop = ik_bl.blocked(armature, "re-trim the take")
        if stop:
            self.report({'WARNING'}, stop)
            return {'CANCELLED'}
        action = take_action(armature)
        if action is None:
            self.report({'WARNING'}, "Load a recorded take on the Target first (Load Game Pose, Recorded take as action).")
            return {'CANCELLED'}
        path = action["ssf_take_path"]
        try:
            cap = gamepose.load_capture(path)
            bones = list(gamepose.match_names([b["name"] for b in cap["bones"]], rig_rest(armature)[2]))
            if self.whole:
                result = None
            elif self.find:
                result = takeloop.find_loop(cap, context.scene.ssf_loop_join_limit)
            else:
                result = takeloop.check_loop(cap, self.start, self.end)
        except gamepose.CaptureError as e:
            self.report({'ERROR'}, f"Re-trim: {e} ({path})")
            return {'CANCELLED'}
        if result is not None and not result.found and not self.find:
            self.report({'WARNING'}, f"Re-trim: {result.reason}")
            return {'CANCELLED'}
        kept = ""
        if take_edited(action):
            # 2.5.84 (his ruling, review 14): the cut rewrote the take and dropped his hand edits. The
            # edited animation keeps its name and is kept; the new cut is a new animation.
            edited = action
            action = edited.copy()
            action.name = edited.name + "_cut"
            edited.use_fake_user = True
            armature["ssf_take_action"] = action.name
            if armature.animation_data is not None and armature.animation_data.action == edited:
                armature.animation_data.action = action
            kept = f". '{edited.name}' has your hand edits and is kept as it is; the new cut is '{action.name}'"
        note = apply_loop(context, top, armature, cap, action, bones, action["ssf_take_unit"],
                          bool(action["ssf_take_travel"]), result)
        if armature.animation_data is not None and armature.animation_data.action == action:
            match_scene(context.scene, action)
            context.scene.frame_set(context.scene.frame_current)
        self.report({'INFO'}, f"Take '{action.name}': " + (note or "whole take, untrimmed") + kept)
        return {'FINISHED'}


class SSF_OT_TakeToRig(bpy.types.Operator):
    """Make the last loaded take the rig's active action and set the scene's frame range to it"""
    bl_idname = "scene_forge.take_to_rig"
    bl_label = "Play Take on Rig"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        _top_obj, armature = target_actor(context)
        stop = ik_bl.blocked(armature, "play the take on the rig")
        if stop:
            self.report({'WARNING'}, stop)
            return {'CANCELLED'}
        action = take_action(armature)
        if action is None:
            self.report({'WARNING'}, "Load a recorded take on the Target first.")
            return {'CANCELLED'}
        note = put_on_rig(armature, action)
        select_keyed(armature, {fc.data_path.split('"')[1] for fc in action.fcurves if '"' in fc.data_path})
        match_scene(context.scene, action)
        context.scene.frame_set(context.scene.frame_start)
        self.report({'INFO'}, f"Take '{action.name}': {note}")
        return {'FINISHED'}


def draw_take_loop(layout, context):
    """The Take Loop box under Load Game Pose: what was chosen, and start/end to change it."""
    _top_obj, armature = target_actor(context)
    action = take_action(armature)
    if action is None:
        return
    scene = context.scene
    box = look.section(layout, f"Take: {action.name}", 'ACTION')
    playing = armature.animation_data.action if armature.animation_data else None
    if playing == action:
        box.label(text="Playing on the rig (its active action)", icon='PLAY')
    else:
        box.label(text=f"Not on the rig: it plays {repr(playing.name) if playing else 'nothing'}", icon='ERROR')
        look.button(box, "scene_forge.take_to_rig", "Play Take on Rig", 'PLAY')
    if "ssf_take_move_mm" in action:
        mm = action["ssf_take_move_mm"]
        box.label(text=f"Largest move {mm:.0f} mm ({action.get('ssf_take_move_bone', '')})"
                       + (": small" if mm < 20 else ""))
    look.tip(box, context, "Keys show for selected bones (Dope Sheet: Only Show Selected)")
    text = action.get("ssf_loop_text") or "whole take, not trimmed (Find Loop searches it)"
    for part in text.split("; "):
        box.label(text=part)
    row = look.buttons(box)
    row.prop(scene, "ssf_loop_start", text="Start")
    row.prop(scene, "ssf_loop_end", text="End")
    row = look.buttons(box)
    op = row.operator("scene_forge.retrim_take", text="Re-trim", icon='FILE_REFRESH')
    op.start, op.end, op.find, op.whole = scene.ssf_loop_start, scene.ssf_loop_end, False, False
    op = row.operator("scene_forge.retrim_take", text="Find Loop", icon='VIEWZOOM')
    op.find, op.whole = True, False
    op = row.operator("scene_forge.retrim_take", text="Whole", icon='LOOP_BACK')
    op.find, op.whole = False, True
    if take_edited(action):
        look.note(box, context, "Edited by hand since it was loaded: these three make a new animation and keep "
                                "this one", 'INFO', grey=False)
    look.fields(box).prop(scene, "ssf_loop_join_limit")


_pose_items = []   # kept alive while the dropdown is open


def pose_enum_items(_self, _context):
    import time
    items = []
    for path, kind, mtime in folders.list_captures(folders.folder_for("poses")):
        name = os.path.splitext(os.path.basename(path))[0]
        when = time.strftime("%d %b %H:%M", time.localtime(mtime))
        tag = {"take": "take", "pose": "pose"}.get(kind, "?")
        items.append((path, f"{name}  ({tag}, {when})", path, 'ANIM' if kind == "take" else 'POSE_HLT', len(items)))
    if not items:
        items = [('NONE', "(no captures in the game pose folder)", "", 'INFO', 0)]
    _pose_items[:] = items
    return _pose_items


class SSF_OT_GamePosePick(bpy.types.Operator):
    """Load one of the captures in the game pose folder (newest first; takes and poses marked)"""
    bl_idname = "scene_forge.game_pose_pick"
    bl_label = "Load Recent Game Pose"
    bl_options = {'REGISTER', 'UNDO'}
    bl_property = "capture"
    capture: bpy.props.EnumProperty(name="Capture", items=pose_enum_items)

    def invoke(self, context, _event):
        context.window_manager.invoke_search_popup(self)
        return {'RUNNING_MODAL'}

    def execute(self, _context):
        if self.capture == 'NONE' or not os.path.isfile(self.capture):
            return {'CANCELLED'}
        # the same load as the file browser's, with its default options (Trim to one loop: Redo panel)
        return bpy.ops.scene_forge.load_game_pose('EXEC_DEFAULT', filepath=self.capture)


# ---------------------------------------------------------------------------------------------
# New Animation: a fresh, empty action on the Target's rig
# ---------------------------------------------------------------------------------------------

CUES_KEPT_KEY = "ssf_cue_markers"   # on an action: JSON [[marker name, frame]], the cue markers it had


def clean_name(text):
    """A file-safe animation name: letters, digits, _ and -; spaces become _."""
    import re
    text = re.sub(r"\s+", "_", text.strip())
    return re.sub(r"[^A-Za-z0-9_\-]", "", text)


def take_cue_markers(scene, action):
    """Remove the scene's cue markers, storing them on action (if any) so they are not lost.
    Returns how many were taken. Other markers stay."""
    taken = [(m.name, m.frame) for m in scene.timeline_markers if cues.cue_id(m.name) is not None]
    if action is not None and taken:
        import json
        action[CUES_KEPT_KEY] = json.dumps(taken)
    for m in [m for m in scene.timeline_markers if cues.cue_id(m.name) is not None]:
        scene.timeline_markers.remove(m)
    if "ssf_cue_owner" in scene:   # 2.5.54 (cues_bl.OWNER_KEY): the new animation shows its own
        del scene["ssf_cue_owner"]
    return len(taken)


def rest_pose(armature):
    for pb in armature.pose.bones:
        pb.location = (0.0, 0.0, 0.0)
        pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
        pb.rotation_euler = (0.0, 0.0, 0.0)
        pb.rotation_axis_angle = (0.0, 0.0, 1.0, 0.0)
        pb.scale = (1.0, 1.0, 1.0)


def other_actor_name(name, actor, vco):
    """New Animation's name for an actor other than the Target: a name that follows the set rule
    gets the actor's token there (xenogrub_nurse_1_loop -> xenogrub_nurse_1_loop_x, as Save/Export
    Set reads it); any other name gets _token on the end."""
    p = clipsets.parse(name)
    if p.set and clipsets.compose(p.set, p.number, p.part, p.actor, p.vco) == name:
        return clipsets.compose(p.set, p.number, p.part, actor, vco)
    return f"{name}_{actor}" + ("_vco" if vco else "")


def _held_pose(armature, action=None):
    """Everything New Animation keys on a rig, as it shows now: each pose bone's own values,
    and the rig object's channels its animation (or `action`) keys (a creature's rig keyed at a scale)."""
    bones = {}
    for pb in armature.pose.bones:
        path, _n = _rotation_path(pb)
        bones[pb.name] = (pb.location.copy(), path, tuple(getattr(pb, path)), pb.scale.copy())
    obj = {}
    act = action or (armature.animation_data.action if armature.animation_data else None)
    for fc in (act.fcurves if act else []):
        path = fc.data_path
        if path.startswith("pose.") or "[" in path:
            continue
        try:
            obj[(path, fc.array_index)] = armature.path_resolve(path)[fc.array_index]
        except (ValueError, TypeError, IndexError, AttributeError):
            continue
    return bones, obj


def _key_held(armature, held, frame):
    bones, obj = held
    for name, (loc, path, rot, scale) in bones.items():
        pb = armature.pose.bones.get(name)
        if pb is None:
            continue
        pb.location, pb.scale = loc, scale
        setattr(pb, path, rot)
    key_current(armature, list(bones), frame)
    for (path, i), value in obj.items():
        prop = getattr(armature, path)
        prop[i] = value
        armature.keyframe_insert(path, index=i, frame=frame)


# 2.5.67, his words (12-19): "Clicking new animation sets up the actions needed for that animation with
# all the actors and names it appropriately" and "options for what kind of animation am I building".
STUB_KEY = "ssf_first_pose"     # on a part made but not animated yet: JSON {frames, print}
STAGES_KEY = "ssf_stages"       # on a stage's action: [first number, last number]

KINDS = (
    ('TREE', "Interaction", "An idle that waits for the player. You add the choices after: each plays a move and comes "
                            "back, or leads to another idle"),
    ('SET', "Start, Loop, End", "Three parts for every actor: get into it, a loop that repeats until the mod ends it, "
                                "get out of it"),
    ('STAGES', "Stages", "Clips played one after another, numbered in order (undress_1, undress_2, ...)"),
    ('ONE', "One clip", "One clip per actor that plays once from beginning to end"),
    ('EMOTE', "Emote", "One clip for the Target alone, for the player's animation wheel. It must end by itself"),
    ('PART', "Add a part", "Add a Start, a Loop, an End or the next stage to a set already in this file"),
    ('SAVED', "From saved", "A Start, Loop and End you saved before, copied into this set to tweak"),
    ('OWN', "Own name", "One clip per actor, named as you type it"),
)


def keyed_once(action):
    """True when the action has no key after its first keyed frame."""
    # not frame_range: Blender makes a one-key action's range a frame long
    frames = [fc.keyframe_points[i].co[0] for fc in action.fcurves if len(fc.keyframe_points) for i in (0, -1)]
    return not frames or max(frames) - min(frames) < 0.5


def _print_of(action):
    import zlib
    out = 0
    for fc in action.fcurves:
        for k in fc.keyframe_points:
            out = zlib.crc32(f"{fc.data_path}{fc.array_index}{k.co[0]:.2f}{k.co[1]:.5f}".encode(), out)
    return out


def stamp_stub(action, frames):
    import json
    action[STUB_KEY] = json.dumps({"frames": int(frames), "print": _print_of(action)})


def stub_frames(action):
    """The length asked for in New Animation while the part is not animated yet, else 0."""
    import json
    if action is None or STUB_KEY not in action or not keyed_once(action):
        return 0
    try:
        return int(json.loads(action[STUB_KEY])["frames"])
    except (ValueError, KeyError, TypeError):
        return 0


def untouched(action):
    """True when a part New Animation made still has exactly the first pose it was given."""
    import json
    return bool(stub_frames(action)) and json.loads(action[STUB_KEY]).get("print") == _print_of(action)


def _set_key(text):
    """A set name without the number, part or actor someone may have typed with it."""
    return clipsets.parse(text).set if text.strip() else ""


def free_number(scene, key):
    """The next number no animation of the file and no clip of the export folder uses."""
    names = [a.name for a in bpy.data.actions]
    folder, _p = utils.resolve_export_dir(scene)
    if folder and os.path.isdir(folder):
        names += os.listdir(folder)
    return clipsets.next_number(names, key)


def _stages_in_file(key):
    """The numbers of the set's stages in this file."""
    return sorted({n for a in bpy.data.actions if STAGES_KEY in a and clipsets.parse(a.name).set == key
                   for n in [clipsets.parse(a.name).number]})


def _parts_in_file(key, number):
    return {p.part for p in (clipsets.parse(a.name) for a in bpy.data.actions)
            if p.set == key and p.number == number and p.part}


def _saved_items(self, context):
    from . import sequence_bl
    return sequence_bl.items(self, context)


def _refill(self, context):
    """The box's Number (and the part to add) whenever the kind or the set name changes."""
    key = _set_key(self.set_name)
    if not key or self.kind == 'OWN':
        return
    if self.kind == 'SAVED' and key == clipsets.clean_set(context.scene.ssf_set_name) and any(
            untouched(x[2]) for x in sets_bl.set_actions(context.scene, key, context.scene.ssf_set_number)[0]):
        self.number = context.scene.ssf_set_number     # the set he is on still has empty parts to fill
        return
    if self.kind == 'TREE':
        return
    if self.kind != 'PART':
        self.number = free_number(context.scene, key)
        return
    numbers = [p.number for p in (clipsets.parse(a.name) for a in bpy.data.actions) if p.set == key]
    if numbers:
        self.number = context.scene.ssf_set_number if context.scene.ssf_set_number in numbers else max(numbers)
    if _stages_in_file(key):
        self.part = 'STAGE'
    else:
        have = _parts_in_file(key, self.number)
        self.part = next((e for p, e in (("start", 'START'), ("loop", 'LOOP'), ("end", 'END')) if p not in have), 'END')


class SSF_OT_NewAnimation(bpy.types.Operator):
    """Start a new animation: pick what kind it is and every animation it needs is made for every actor, named by the set rule. Each starts from the pose the actor shows now; the animations they had are kept, never deleted"""
    bl_idname = "scene_forge.new_animation"
    bl_label = "New Animation"
    bl_options = {'REGISTER', 'UNDO'}

    kind: bpy.props.EnumProperty(name="Kind", items=KINDS, default='OWN', update=_refill)
    set_name: bpy.props.StringProperty(
        name="Set", default="", update=_refill,
        description="What the animation is, without a number or part: xenogrub_mate")
    number: bpy.props.IntProperty(
        name="Number", default=0, min=0,
        description="Which one of this name it is. Filled with the next free number, counting the clips in the export folder")
    part: bpy.props.EnumProperty(name="Part", default='LOOP', items=(
        ('START', "Start", "Getting into it"), ('LOOP', "Loop", "Repeats until the mod ends it"),
        ('END', "End", "Getting out of it"), ('STAGE', "Next stage", "One more stage after the last one")))
    saved: bpy.props.EnumProperty(name="Saved sequence", items=_saved_items)
    use_start: bpy.props.BoolProperty(name="Start", default=True)
    use_loop: bpy.props.BoolProperty(name="Loop", default=True)
    use_end: bpy.props.BoolProperty(name="End", default=True)
    with_cues: bpy.props.BoolProperty(name="With its cues", default=True,
                                      description="Bring the cue markers saved with it (you can move or delete them after)")
    idle_name: bpy.props.StringProperty(name="First Idle", default="stand",
                                        description="What they do while they wait: stand, sit, lie")
    arrive: bpy.props.BoolProperty(name="Arrive with a move", default=False,
                                   description="A move that plays once before the first idle")
    stages: bpy.props.IntProperty(name="How many stages", default=3, min=2, max=20)
    start_frames: bpy.props.IntProperty(name="Start length", default=60, min=2, max=100000)
    loop_frames: bpy.props.IntProperty(name="Loop length", default=60, min=2, max=100000)
    end_frames: bpy.props.IntProperty(name="End length", default=60, min=2, max=100000)
    name: bpy.props.StringProperty(
        name="Name", default="new_animation",
        description="The new action's name; also put in Export Clip's File Name, so the export needs no typing")
    start: bpy.props.EnumProperty(
        name="Start From", default='CURRENT',
        items=(('CURRENT', "Current pose", "Key the pose the rig has now"),
               ('GAME', "Game pose", "Pose the rig from a capture in the game pose folder (a take: its first frame)"),
               ('REST', "Rest pose", "Clear every bone back to the rig's rest pose")))
    capture: bpy.props.EnumProperty(name="Game Pose", items=pose_enum_items)
    frames: bpy.props.IntProperty(name="Length (frames)", default=60, min=2, max=100000,
                                  description="The scene's frame range becomes 1 to this; change it any time")
    target_only: bpy.props.BoolProperty(
        name="Target only", default=False,
        description="Start the new animation on the Target only. Off: every actor in the file gets one, "
                    "each starting from the pose it shows now (the name typed goes to the Target; the "
                    "others get it with their actor token, e.g. _x)")

    def invoke(self, context, _event):
        scene = context.scene
        if not self.properties.is_property_set("kind"):
            self.kind = 'SET'
        if not self.set_name.strip() or self.kind == 'PART':
            self.set_name = scene.ssf_set_name or sets_bl.current_set(scene)[0]
        _refill(self, context)
        return context.window_manager.invoke_props_dialog(self, width=460)

    def plan(self, scene):
        """([(the Target's animation name, length in frames)], problem) for what the box says."""
        if self.kind == 'OWN':
            name = clean_name(self.name)
            return ([(name, self.frames)], "") if name else (
                [], "Give the animation a name (letters, digits, _ or -).")
        key = _set_key(self.set_name)
        if not key and not self.set_name.strip():
            return [], "Type a Set name: what the animation is, like xenogrub_mate."
        problem = clipsets.name_problem(self.set_name)     # 2.5.84: said, never shortened silently
        if problem:
            return [], problem[0].upper() + problem[1:] + "."
        number = self.number or free_number(scene, key)
        stem = clipsets.action_stem
        if self.kind == 'SET':
            return [(stem(key, number, "start"), self.start_frames), (stem(key, number, "loop"), self.loop_frames),
                    (stem(key, number, "end"), self.end_frames)], ""
        if self.kind == 'STAGES':
            return [(stem(key, number + i), self.frames) for i in range(self.stages)], ""
        if self.kind == 'PART':
            if self.part == 'STAGE':
                have = _stages_in_file(key)
                if not have:
                    return [], f"{key} has no stages in this file. Make them with the kind Stages."
                return [(stem(key, have[-1] + 1), self.frames)], ""
            if not _parts_in_file(key, number):
                return [], f"{clipsets.title(key, number)} has no Start, Loop or End in this file to add to."
            return [(stem(key, number, self.part.lower()), self.frames)], ""
        return [(stem(key, number), self.frames)], ""

    def draw(self, context):
        layout = self.layout
        grid = layout.grid_flow(row_major=True, columns=3, even_columns=True, align=True)
        grid.prop(self, "kind", expand=True)
        layout.label(text=next(k[2] for k in KINDS if k[0] == self.kind).split(":")[0].split(". ")[0], icon='INFO')
        col = look.fields(layout)
        if self.kind == 'TREE':
            from . import interact_bl
            interact_bl.draw_new(self, context, layout, col)
            return
        if self.kind == 'OWN':
            col.prop(self, "name")
        else:
            col.prop(self, "set_name")
            if not (self.kind == 'PART' and self.part == 'STAGE'):
                col.prop(self, "number")
            if self.kind == 'PART':
                col.row().prop(self, "part", expand=True)
            elif self.kind == 'STAGES':
                col.prop(self, "stages")
        if self.kind == 'SAVED':
            self._draw_saved(context, layout, col)
            return
        if self.kind == 'SET':
            row = col.row(align=True)
            row.prop(self, "start_frames", text="Start")
            row.prop(self, "loop_frames", text="Loop")
            row.prop(self, "end_frames", text="End")
        else:
            col.prop(self, "frames")
        if self.kind != 'PART':
            col.prop(self, "start")
            if self.start == 'GAME':
                col.prop(self, "capture", text="")
        if self.kind != 'EMOTE':
            col.prop(self, "target_only")
        box = look.section(layout, "It Will Make", 'ACTION')
        top, armature = target_actor(context)
        made, problem = self.plan(context.scene)
        if top is None or armature is None:
            problem = "Pick an actor with a rig as the Target first."
        if problem:
            look.note(box, context, problem, 'ERROR')
            return
        for label, names in self._rows(context, top, made):
            box.label(text=label, icon='ARMATURE_DATA')
            for name in names[:6]:
                box.label(text=name, icon='ERROR' if name in bpy.data.actions else 'BLANK1')
            if len(names) > 6:
                box.label(text=f"... and {len(names) - 6} more", icon='BLANK1')
        if any(n in bpy.data.actions for _l, names in self._rows(context, top, made) for n in names):
            box.label(text="A marked name is already in this file: change the Number", icon='ERROR')
        if len(made) > 1 or self.kind == 'PART':
            box.label(text="Each later part begins where the one before ends, once you have animated that one")
        for label in sets_bl.wrong_animation(context.scene):
            col = layout.column(align=True)
            col.label(text=f"{label} has another actor's animation on it.", icon='ERROR')
            col.label(text="Put its own back first: its pose now goes into the new animation.", icon='BLANK1')

    def _used_parts(self):
        return [p for p, on in (("start", self.use_start), ("loop", self.use_loop), ("end", self.use_end)) if on]

    def _draw_saved(self, context, layout, col):
        from . import sequence_bl
        col.prop(self, "saved")
        head = sequence_bl.load(self.saved) if self.saved not in ("", 'NONE') else None
        if head is None:
            layout.label(text="None saved yet: animate a set, then Save Sequence on SF Model", icon='ERROR')
            return
        have = sequence_bl.parts_of(head)
        row = layout.row(align=True)
        for p in clipsets.PARTS:
            sub = row.row(align=True)
            sub.enabled = p in have
            sub.prop(self, f"use_{p}", toggle=True)
        col = look.fields(layout)
        if any(head.get("cues", {}).values()):
            col.prop(self, "with_cues")
        col.prop(self, "target_only")
        box = look.section(layout, "It Will Make", 'ACTION')
        try:
            rows, _match, notes = sequence_bl.plan_use(context.scene, head, _set_key(self.set_name), self.number
                                                       or free_number(context.scene, _set_key(self.set_name)),
                                                       self._used_parts(), self.target_only)
        except sequence_bl.SequenceProblem as err:
            look.note(box, context, str(err), 'ERROR')
            return
        for top in dict.fromkeys(r[0] for r in rows):
            box.label(text=utils.actor_label(top), icon='ARMATURE_DATA')
            for r in [r for r in rows if r[0] == top]:
                box.label(text=r[3] + ("  (saved)" if r[4] else "  (empty, from its pose now)"), icon='BLANK1')
        for n in notes:
            look.note(box, context, n[0].upper() + n[1:], 'ERROR')

    def _use_saved(self, context):
        from . import sequence_bl
        key = _set_key(self.set_name)
        try:
            if clipsets.name_problem(self.set_name):
                raise sequence_bl.SequenceProblem(clipsets.name_problem(self.set_name))
            if self.saved in ("", 'NONE'):
                raise sequence_bl.SequenceProblem("No saved sequence picked: save one with Save Sequence first.")
            notes = sequence_bl.use(context, self.saved, key, self.number or free_number(context.scene, key),
                                    self._used_parts(), self.target_only, self.with_cues)
        except sequence_bl.SequenceProblem as err:
            self.report({'WARNING'}, str(err))
            return {'CANCELLED'}
        head = sequence_bl.load(self.saved)
        self.report({'INFO'}, f"{clipsets.title(key, context.scene.ssf_set_number)} made from '{head['name']}' (copies)"
                    + "".join(f"; {n}" for n in notes))
        return {'FINISHED'}

    def _rows(self, context, top, made):
        out = [(utils.actor_label(top), [n for n, _f in made])]
        for other in self._others(context, top, made[0][0]):
            t, _rig, _first = other
            out.append((utils.actor_label(t), [self._name_for(other, n) for n, _f in made]))
        return out

    def _name_for(self, other, name):
        _t, _rig, first = other
        p = clipsets.parse(first)
        return other_actor_name(name, p.actor, p.vco)

    def _others(self, context, top, name):
        """[(top, rig, new action name)] for the actors other than the Target."""
        if self.target_only or self.kind == 'EMOTE' or not name:
            return []
        return [(t, rig, other_actor_name(name, actor, vco))
                for t, rig, actor, vco in sets_bl.scene_actors(context.scene) if t != top and rig is not None]

    def execute(self, context):
        scene = context.scene
        top, armature = target_actor(context)
        if armature is None:
            self.report({'WARNING'}, "Pick an actor with a rig as the Target first.")
            return {'CANCELLED'}
        if self.kind == 'SAVED':
            return self._use_saved(context)
        if self.kind == 'TREE':
            from . import interact_bl
            return interact_bl.run_new(self, context)
        made, problem = self.plan(scene)
        if problem:
            self.report({'WARNING'}, problem)
            return {'CANCELLED'}
        name, frames = made[0]
        if self.kind == 'PART':
            self.start = 'CURRENT'
        others = self._others(context, top, name)
        rows = [[n for n, _f in made]] + [[self._name_for(o, n) for n, _f in made] for o in others]
        if self.kind == 'OWN':
            rows = [[name]] + [[o[2]] for o in others]
        every = [n for r in rows for n in r]
        taken = [n for n in every if n in bpy.data.actions]
        if len(set(every)) < len(every):
            self.report({'WARNING'}, "Two actors would get the same animation name; give the new one another name, "
                                     "or tick Target only.")
            return {'CANCELLED'}
        if taken:
            self.report({'WARNING'}, f"An animation named {', '.join(repr(n) for n in taken)} is already in this file; "
                                     "give the new one another name or number.")
            return {'CANCELLED'}
        if self.start != 'CURRENT':
            stop = ik_bl.blocked(armature, "start the new animation from the "
                                 + ("rest pose" if self.start == 'REST' else "game pose"))
            if stop:
                self.report({'WARNING'}, stop + " (Starting from the current pose works with it on.)")
                return {'CANCELLED'}
        if self.start == 'GAME' and (self.capture == 'NONE' or not os.path.isfile(self.capture)):
            self.report({'WARNING'}, "Pick a game pose, or start from the current or rest pose.")
            return {'CANCELLED'}
        notes = []
        # Every pose first, before any action or frame changes (each other actor would show its
        # own animation's frame 1 otherwise).
        held = {rig.name: _held_pose(rig) for _t, rig, _n in others}
        target_held = _held_pose(armature)
        if armature.animation_data is None:
            armature.animation_data_create()
        old = armature.animation_data.action
        n_cues = take_cue_markers(scene, old)
        if old is not None:
            old.use_fake_user = True
            notes.append(f"'{old.name}' kept" + (f" with its {n_cues} cue marker(s)" if n_cues else ""))
        elif n_cues:
            notes.append(f"{n_cues} cue marker(s) cleared")
        for key in ("ssf_take_action", "ssf_game_pose"):
            if key in armature:
                del armature[key]
        action = bpy.data.actions.new(name)
        action.use_fake_user = True
        armature.animation_data.action = action
        started = []
        for t, rig, new_name in others:
            if rig.animation_data is None:
                rig.animation_data_create()
            was = rig.animation_data.action
            if was is not None:
                was.use_fake_user = True
            for key in ("ssf_take_action", "ssf_game_pose"):
                if key in rig:
                    del rig[key]
            act = bpy.data.actions.new(new_name)
            act.use_fake_user = True
            rig.animation_data.action = act
            _key_held(rig, held[rig.name], 1)
            started.append(f"{utils.actor_label(t)} '{new_name}'" + (f" ('{was.name}' kept)" if was else ""))
        if self.start == 'CURRENT':
            _key_held(armature, target_held, 1)
        scene.frame_start, scene.frame_end = 1, frames
        scene.frame_set(1)
        if self.start == 'REST':
            rest_pose(armature)
        elif self.start == 'GAME':
            r = bpy.ops.scene_forge.load_game_pose('EXEC_DEFAULT', filepath=self.capture,
                                                   key_pose=False, take_as_action=False)
            if 'FINISHED' not in r:
                self.report({'WARNING'}, "The game pose did not load; the new action starts from the current pose")
            for key in ("ssf_take_action", "ssf_game_pose"):
                if key in armature:
                    del armature[key]
        if self.start != 'CURRENT':
            key_current(armature, [pb.name for pb in armature.pose.bones], 1)
        scene.ssf_export_filename = name
        sets_bl.fill_from_name(scene, name)
        if self.kind != 'OWN':
            scene.ssf_clip_naming = 'SET'
        if len(made) > 1 or self.kind == 'PART':
            self._other_parts([armature] + [rig for _t, rig, _n in others], rows, made)
            if self.kind == 'PART':
                sets_bl.show_part(context, "" if self.part == 'STAGE' else self.part.lower())
            if len(made) > 1:
                notes.append("also made: " + ", ".join(rows[0][1:]))
            notes.extend(sets_bl.CARRIED)
        start = {'CURRENT': "current pose", 'REST': "rest pose",
                 'GAME': f"game pose {os.path.splitext(os.path.basename(self.capture))[0]}"}[self.start]
        notes.append(f"start pose ({start}) keyed on frame 1, frames 1-{frames}")
        if started:
            notes.append("also from the pose each showed: " + ", ".join(started))
        self.report({'INFO'}, f"New animation '{action.name}' on {top.name}: " + "; ".join(notes))
        return {'FINISHED'}

    def _other_parts(self, rigs, rows, made):
        """The set's other animations: each rig's first one again (its one keyed pose), marked as not
        animated yet, so that showing it starts it where the part before ends."""
        numbers = None
        if self.kind == 'STAGES' or (self.kind == 'PART' and self.part == 'STAGE'):
            key = clipsets.parse(made[0][0]).set
            stage_acts = [a for a in bpy.data.actions if STAGES_KEY in a and clipsets.parse(a.name).set == key]
            mine = [clipsets.parse(n).number for n, _f in made]
            if self.kind == 'PART':
                mine += [clipsets.parse(a.name).number for a in stage_acts]
                for a in stage_acts:
                    a[STAGES_KEY] = [min(mine), max(mine)]
            numbers = [min(mine), max(mine)]
        for rig, names in zip(rigs, rows):
            first = rig.animation_data.action
            for k, (new, (_n, frames)) in enumerate(zip(names, made)):
                act = first
                if k:
                    act = first.copy()
                    act.name = new
                    act.use_fake_user = True
                if numbers:
                    act[STAGES_KEY] = numbers
                stamp_stub(act, frames)


def register_props():
    bpy.types.Scene.ssf_loop_start = bpy.props.IntProperty(
        name="Loop start", default=0, min=0,
        description="Recorded frame the take's loop starts on (0 = first recorded frame)")
    bpy.types.Scene.ssf_loop_end = bpy.props.IntProperty(
        name="Loop end", default=1, min=0,
        description="Recorded frame where the pose is the start again; its key becomes the start's pose")
    bpy.types.Scene.ssf_loop_join_limit = bpy.props.FloatProperty(
        name="Join limit", default=takeloop.JOIN_LIMIT_DEG, min=0.1, max=180.0,
        description="Find Loop: worst bone mismatch in degrees at the join above which no loop is reported")


def unregister_props():
    for prop in ("ssf_loop_start", "ssf_loop_end", "ssf_loop_join_limit"):
        delattr(bpy.types.Scene, prop)
