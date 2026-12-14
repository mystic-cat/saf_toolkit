"""Load game pose: put a PoseCapture.dll capture on the Target actor's rig (Blender side).

The math is in gamepose.py (pure Python, unit tested); this file only reads the rig, sets
pose bones and writes actions.
"""
import os

import bpy
from bpy_extras.io_utils import ImportHelper
from mathutils import Matrix

from . import gamepose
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


def solve(context, top, armature, cap, frame=None, unit_mode='AUTO', travel=False):
    """Pose-bone basis matrices for one capture frame. Returns (basis, matched, unit_scale).

    unit_mode: 'AUTO' (measure), 'ONE' (as is) or a number (rig units per game unit).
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
        targets = gamepose.take_frame_targets(cap, frame, unit, travel, ANCHOR, _rows(root_in_arm))
    wanted = {b: targets[c] for b, c in matched.items()}
    basis = gamepose.pose_basis(wanted, rest, parent_of, order)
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
    for name in bones:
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
    unit_mode: bpy.props.EnumProperty(
        name="Units", default='AUTO',
        items=(('AUTO', "Measure", "Measure game units against the rig's bone lengths"),
               ('ONE', "As is", "Use the capture's numbers as the rig's units")),
    )

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "key_pose")
        row = layout.row()
        row.enabled = self.key_pose
        row.prop(self, "key_frame")
        layout.prop(self, "save_to_library")
        layout.prop(self, "take_frame")
        layout.prop(self, "take_as_action")
        layout.prop(self, "take_travel")
        layout.prop(self, "unit_mode")

    def execute(self, context):
        top, armature = target_actor(context)
        if armature is None:
            self.report({'WARNING'}, "Pick an actor with a rig as the Target first.")
            return {'CANCELLED'}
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
            fps = context.scene.render.fps / context.scene.render.fps_base
            start = context.scene.frame_start
            keyed = []
            times = gamepose.frame_times(cap)
            t0 = times[0] if times else 0.0
            for i in range(frames):
                b, _m, _u = solve(context, top, armature, cap, i, unit, self.take_travel == 'TRAVEL')
                keyed.append((start + (times[i] - t0) * fps, {n: b[n] for n in bones}))
            action = bpy.data.actions.new(name)
            action.use_fake_user = True
            write_action(action, armature, keyed)
            how = "with travel" if self.take_travel == 'TRAVEL' else "in place"
            notes.append(f"take action '{action.name}' ({frames} frames, {how})")
        armature["ssf_game_pose"] = name
        self.report({'INFO'}, f"Game pose '{name}': " + ", ".join(notes))
        return {'FINISHED'}
