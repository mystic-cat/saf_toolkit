"""Save Pose and the pose list (the Poses window): poses saved outside the .blend, for every file, and
game poses (PoseCapture) put on the current frame the same way, with IK Legs and Arms on or off.
poselib does the file work; ikrig places the handles when the IK is on."""
import os

import bpy
from mathutils import Matrix

from . import folders
from . import gamepose
from . import gamepose_bl
from . import bodyrig
from . import ikrig
from . import look
from . import poselib
from . import utils

MAX_ROWS = 40


def library_folder():
    return folders.folder_for("library") or poselib.default_folder()


def rig_kind(top, armature):
    """(kind id, friendly label) of a rig: its body or creature, and its bone names."""
    label = poselib.rig_label(utils.get_race_stamp(top), str(top.get("ssf_body", "")) if top else "")
    return poselib.kind_id(label, poselib.signature(game_bones(armature))), label


def game_bones(armature):
    return [b.name for b in armature.data.bones if not ikrig.is_control(b.name)]


def current_look(context, armature):
    """{game bone: matrix_basis} that shows the pose as the viewport shows it now: the bones'
    own values, or with IK Legs and Arms on, what the handles make of them."""
    names = game_bones(armature)
    context.view_layer.update()
    if ikrig.has_controls(armature):
        return ikrig.visual_locals(context, armature, names, keep_body=True)
    return {n: armature.pose.bones[n].matrix_basis.copy() for n in names}


def picked_bones(armature):
    """The game bones he has picked; a picked foot or hand handle counts as its leg or arm (a
    body-curve handle as its half of the body, Body as the whole body)."""
    out = set()
    for b in armature.data.bones:
        if not b.select:
            continue
        if not ikrig.is_control(b.name):
            out.add(b.name)
            continue
        for limb in ikrig.limbs_of(armature):
            if b.name in (ikrig.target_name(limb), ikrig.pole_name(limb)):
                out.update((*limb[2], limb[1]))
        if bodyrig.is_body(armature):
            out.update(bodyrig.picked(armature, b.name))
    return out


def apply_basis(context, armature, basis, key=True, only=None):
    """Put `basis` ({bone: matrix_basis}) on the current frame. only: a set of bones to change
    (the rest keep the look they have now). Keys that frame only if key. Returns a report."""
    scene = context.scene
    frame = scene.frame_current
    pb = armature.pose.bones
    use = {n: Matrix(m) for n, m in basis.items() if n in pb and not ikrig.is_control(n)
           and (only is None or n in only)}
    missing = len([n for n in basis if n not in pb])
    if not use:
        raise poselib.PoseError("None of the pose's bones is on this rig" if only is None
                                else "None of the picked bones is in the pose")
    if key and armature.animation_data is None:
        armature.animation_data_create()
    report = {"bones": len(use), "missing": missing, "frame": frame, "keyed": bool(key), "ik": False}
    if ikrig.has_controls(armature):
        full = current_look(context, armature)
        full.update(use)
        move, turn = ikrig.match_pose(context, armature, full, key_frame=frame if key else None)
        report.update(ik=True, move_m=move, turn_deg=turn)
    else:
        for n, m in use.items():
            pb[n].matrix_basis = m
        context.view_layer.update()
    if key:
        gamepose_bl.key_current(armature, list(use), frame)
    return report


def game_pose_basis(context, top, armature, path):
    """{bone: matrix_basis} of a PoseCapture file (a recorded take: its first frame)."""
    cap = gamepose.load_capture(path)
    frame = 0 if gamepose.frame_count(cap) else None
    names = [n for n in game_bones(armature)]
    # solve() works on the plain bones; the controls are not in a capture
    basis, matched, _unit = gamepose_bl.solve(context, top, armature, cap, frame, 'AUTO')
    return {b: Matrix(basis[b]) for b in matched if b in names}


def _target(context, op):
    top, armature = gamepose_bl.target_actor(context)
    if armature is None:
        op.report({'WARNING'}, "Pick an actor with a rig as the Target first.")
    return top, armature


def _say(report, what):
    bits = [f"{what} on frame {report['frame']}", f"{report['bones']} bones"]
    if report["ik"]:
        bits.append(f"IK handles placed (off by {report['move_m'] * 1000:.2f} mm at most)")
    bits.append("keyed" if report["keyed"] else "not keyed")
    if report["missing"]:
        bits.append(f"{report['missing']} of the pose's bones are not on this rig")
    return ", ".join(bits)


class SSF_OT_PoseSave(bpy.types.Operator):
    """Save the Target's pose as it looks now (IK handles included) to the pose library, for every .blend file"""
    bl_idname = "scene_forge.pose_save"
    bl_label = "Save Pose"
    bl_options = {'REGISTER'}

    name: bpy.props.StringProperty(name="Name", default="")
    replace: bpy.props.BoolProperty(name="Replace a pose of the same name", default=False)

    def invoke(self, context, _event):
        _top, armature = gamepose_bl.target_actor(context)
        act = armature.animation_data.action if armature is not None and armature.animation_data else None
        self.name = f"{act.name} {context.scene.frame_current}" if act else f"Pose {context.scene.frame_current}"
        self.replace = False
        return context.window_manager.invoke_props_dialog(self, width=360)

    def draw(self, context):
        top, armature = gamepose_bl.target_actor(context)
        self.layout.prop(self, "name")
        self.layout.prop(self, "replace")
        if armature is not None:
            self.layout.label(text=f"For {rig_kind(top, armature)[1]}, saved in {library_folder()}", icon='INFO')

    def execute(self, context):
        top, armature = _target(context, self)
        if armature is None:
            return {'CANCELLED'}
        kind, label = rig_kind(top, armature)
        look = current_look(context, armature)
        act = armature.animation_data.action if armature.animation_data else None
        source = f"{os.path.basename(bpy.data.filepath) or 'unsaved file'}, " \
                 f"{act.name if act else 'no animation'}, frame {context.scene.frame_current}"
        try:
            path = poselib.save(library_folder(), kind, label, self.name,
                                {n: [list(r) for r in m] for n, m in look.items()},
                                overwrite=self.replace, source=source)
        except (poselib.PoseError, OSError) as err:
            self.report({'WARNING'}, str(err))
            return {'CANCELLED'}
        folders.remember("library", os.path.dirname(path))
        self.report({'INFO'}, f"Pose '{self.name.strip()}' saved for {label} ({len(look)} bones): {path}")
        return {'FINISHED'}


class SSF_OT_PoseApply(bpy.types.Operator):
    """Put this saved pose on the Target at the current frame (other frames are not touched); with IK Legs and Arms on, the handles are placed to match"""
    bl_idname = "scene_forge.pose_apply"
    bl_label = "Apply Pose"
    bl_options = {'REGISTER', 'UNDO'}

    path: bpy.props.StringProperty(options={'HIDDEN'})

    def execute(self, context):
        top, armature = _target(context, self)
        if armature is None:
            return {'CANCELLED'}
        scene = context.scene
        try:
            data = poselib.load(self.path)
            if data.get("kind") != rig_kind(top, armature)[0]:
                raise poselib.PoseError(f"'{data.get('name')}' was saved for {data.get('rig')}, not this rig.")
            only = picked_bones(armature) if scene.ssf_pose_selected else None
            if only is not None and not only:
                raise poselib.PoseError("Selected bones only is ticked, but no bone is picked.")
            rep = apply_basis(context, armature, {n: Matrix(m) for n, m in data["bones"].items()},
                              key=scene.ssf_pose_key, only=only)
        except poselib.PoseError as err:
            self.report({'WARNING'}, str(err))
            return {'CANCELLED'}
        self.report({'INFO'}, _say(rep, f"Pose '{data['name']}'"))
        return {'FINISHED'}


class SSF_OT_PoseDelete(bpy.types.Operator):
    """Delete this saved pose from the pose library (its file is removed; every .blend file loses it)"""
    bl_idname = "scene_forge.pose_delete"
    bl_label = "Delete Saved Pose"
    bl_options = {'REGISTER'}

    path: bpy.props.StringProperty(options={'HIDDEN'})

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, _context):
        if not self.path.endswith(poselib.SUFFIX) or not os.path.isfile(self.path):
            return {'CANCELLED'}
        try:
            os.remove(self.path)
        except OSError as err:   # 2.5.82 (review)
            self.report({'ERROR'}, f"Not deleted: {os.path.basename(self.path)} is in use or read-only ({err.strerror or err})")
            return {'CANCELLED'}
        self.report({'INFO'}, f"Deleted {os.path.basename(self.path)}")
        return {'FINISHED'}


class SSF_OT_GamePoseApply(bpy.types.Operator):
    """Put this game pose on the Target at the current frame (other frames are not touched); works with IK Legs and Arms on. A recorded take gives its first frame"""
    bl_idname = "scene_forge.game_pose_apply"
    bl_label = "Apply Game Pose to This Frame"
    bl_options = {'REGISTER', 'UNDO'}

    path: bpy.props.StringProperty(options={'HIDDEN'})

    def execute(self, context):
        top, armature = _target(context, self)
        if armature is None:
            return {'CANCELLED'}
        scene = context.scene
        try:
            basis = game_pose_basis(context, top, armature, self.path)
            only = picked_bones(armature) if scene.ssf_pose_selected else None
            if only is not None and not only:
                raise poselib.PoseError("Selected bones only is ticked, but no bone is picked.")
            rep = apply_basis(context, armature, basis, key=scene.ssf_pose_key, only=only)
        except (poselib.PoseError, gamepose.CaptureError) as err:
            self.report({'WARNING'}, str(err))
            return {'CANCELLED'}
        name = os.path.splitext(os.path.basename(self.path))[0]
        self.report({'INFO'}, _say(rep, f"Game pose '{name}'"))
        return {'FINISHED'}


def draw_library(left, right, context):
    """The saved poses (left) and the game poses (right), for the Poses window."""
    scene = context.scene
    top, armature = gamepose_bl.target_actor(context)
    box = look.section(left, "Pose Library", 'ASSET_MANAGER')
    if armature is None:
        look.note(box, context, "Pick an actor with a rig as the Target", 'INFO')
        return
    from . import sequence_bl
    sequence_bl.draw_library(left, context)
    kind, label = rig_kind(top, armature)
    row = look.buttons(box, main=True)
    row.operator("scene_forge.pose_save", text="Save Pose...", icon='ADD')
    row.operator("scene_forge.pick_path", text="Library Folder...", icon='FILE_FOLDER').kind = 'library'
    col = box.column()
    col.prop(scene, "ssf_pose_key")
    col.prop(scene, "ssf_pose_selected")
    folder = library_folder()
    poses = poselib.list_poses(folder, kind)
    box = look.group(box, f"Saved poses for {label} ({len(poses)})", 'POSE_HLT')
    look.tip(box, context, f"Click one to put it on frame {scene.frame_current}")
    if len(poses) > 8:
        box.prop(scene, "ssf_pose_filter", text="", icon='VIEWZOOM')
    words = scene.ssf_pose_filter.lower().split()
    shown = [(p, h) for p, h in poses if all(w in h["name"].lower() for w in words)]
    for path, head in shown[:MAX_ROWS]:
        row = look.buttons(box)
        row.operator("scene_forge.pose_apply", text=head["name"], icon='POSE_HLT').path = path
        row.operator("scene_forge.pose_delete", text="", icon='X', emboss=False).path = path
    if len(shown) > MAX_ROWS:
        look.note(box, context, f"{len(shown) - MAX_ROWS} more: type in the search box to narrow the list")
    if not poses:
        look.note(box, context, "None yet: pose the body, then Save Pose", 'INFO')

    box = look.section(right, "Game Poses", 'POSE_HLT')
    look.tip(box, context, "Click one to put it on this frame")
    caps = folders.list_captures(folders.folder_for("poses"))
    for path, kind_c, _mtime in caps[:MAX_ROWS]:
        name = os.path.splitext(os.path.basename(path))[0]
        text = name + (" (take, first frame)" if kind_c == "take" else "")
        look.button(box, "scene_forge.game_pose_apply", text, 'ANIM' if kind_c == "take" else 'POSE_HLT').path = path
    if not caps:
        look.note(box, context, "No captures in the game pose folder", 'INFO')


def register_props():
    S = bpy.types.Scene
    S.ssf_pose_key = bpy.props.BoolProperty(
        name="Key it", default=True,
        description="Key the pose on the current frame when you click it (untick to try a pose without keying)")
    S.ssf_pose_selected = bpy.props.BoolProperty(
        name="Selected bones only", default=False,
        description="Change only the bones you have picked (a foot or hand handle counts as its leg or arm)")
    S.ssf_pose_filter = bpy.props.StringProperty(name="Search", default="", options={'TEXTEDIT_UPDATE'})


def unregister_props():
    for p in ("ssf_pose_key", "ssf_pose_selected", "ssf_pose_filter"):
        if hasattr(bpy.types.Scene, p):
            delattr(bpy.types.Scene, p)


classes = (SSF_OT_PoseSave, SSF_OT_PoseApply, SSF_OT_PoseDelete, SSF_OT_GamePoseApply)
