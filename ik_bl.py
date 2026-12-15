"""IK Legs and Arms: the panel buttons (ikrig does the work)."""
import bpy

from . import ikrig
from . import utils


def ik_rig(context):
    """The rig the buttons work on: the Target's, else the selected object's."""
    scene = context.scene
    target = scene.objects.get(getattr(scene, "ssf_export_target", "") or "")
    for obj in (target, context.active_object):
        if obj is None:
            continue
        top = obj
        while top.parent:
            top = top.parent
        rig = utils.find_armature_in_hierarchy(top)
        if rig is not None:
            return rig
    return None


def blocked(armature, what):
    """The plain message when a tool must not run with the controls on, else ''."""
    if ikrig.has_controls(armature):
        return (f"IK Legs and Arms is on for {armature.name}. Click 'Remove IK Legs and Arms' first "
                f"(the pose and keys stay as they look), then {what}, then add it again.")
    return ""


def _to_object_mode(context):
    obj = context.active_object
    if obj is not None and obj.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')


def grab_hips(context, armature):
    """Pose mode on the rig with COM (the hips) picked, ready for G."""
    _to_object_mode(context)
    view = context.view_layer
    for obj in view.objects:
        obj.select_set(False)
    armature.hide_set(False)
    armature.select_set(True)
    view.objects.active = armature
    bpy.ops.object.mode_set(mode='POSE')
    for bone in armature.data.bones:
        bone.select = bone.select_head = bone.select_tail = False
    hips = armature.data.bones.get(ikrig.HIPS)
    if hips is not None:
        hips.select = True
        armature.data.bones.active = hips


class SSF_OT_IkAdd(bpy.types.Operator):
    """Let you pose by pulling: grab COM (the hips) and move it down and the knees bend while the feet stay put; grab a foot or hand handle (orange) and the leg or arm follows. Nothing moves when you add it; the clip export still writes plain game keys"""
    bl_idname = "scene_forge.ik_add"
    bl_label = "Add IK Legs and Arms"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        armature = ik_rig(context)
        try:
            ikrig.check_rig(armature)
            _to_object_mode(context)
            report = ikrig.add_controls(context, armature)
        except ikrig.IkProblem as err:
            self.report({'WARNING'}, str(err))
            return {'CANCELLED'}
        grab_hips(context, armature)
        notes = [f"handles on both feet and hands of {armature.name}; COM (the hips) is picked: press G to move it"]
        if armature.pose.use_auto_ik:
            armature.pose.use_auto_ik = False  # it would turn the handles' parents while you drag
            notes.append("Auto IK switched off (the handles do its job)")
        if report["keyed"]:
            notes.append(f"handles keyed on the {report['keyed']} frame(s) that had keys"
                         + (" and on this frame (posed, not keyed)" if report["keyed_current"] else ""))
        notes.append(f"largest change {report['move_m'] * 1000:.2f} mm, {report['turn_deg']:.2f} degrees")
        if report["between"] and report["between"][0] > 0.0005:
            m, t = report["between"]
            notes.append(f"between keys the limbs now follow the handles: up to {m * 1000:.0f} mm from the old in-betweens")
        if report["defaulted"]:
            notes.append("straight " + " and ".join(report["defaulted"]) + ": bend set to the body's natural side")
        self.report({'INFO'}, "IK Legs and Arms on: " + "; ".join(notes))
        return {'FINISHED'}


class SSF_OT_IkRemove(bpy.types.Operator):
    """Take the pulling handles off. The pose and keys stay exactly as they look (the bent legs and arms are keyed as plain bone turns on every frame that had keys)"""
    bl_idname = "scene_forge.ik_remove"
    bl_label = "Remove IK Legs and Arms"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        armature = ik_rig(context)
        if not ikrig.has_controls(armature):
            self.report({'WARNING'}, "The Target's rig has no IK Legs and Arms to take off.")
            return {'CANCELLED'}
        keep = context.active_object
        keep_mode = keep.mode if keep is not None else 'OBJECT'
        _to_object_mode(context)
        report = ikrig.remove_controls(context, armature)
        if keep is not None and keep.name in context.view_layer.objects and keep_mode == 'POSE' and keep.type == 'ARMATURE':
            context.view_layer.objects.active = keep
            bpy.ops.object.mode_set(mode='POSE')
        frames = f" and keyed on its {report['keyed']} keyed frame(s)" if report["keyed"] else ""
        between = ""
        if report["between"] and report["between"][0] > 0.0005:
            between = (f" Between keys the limbs now turn from key to key: up to "
                       f"{report['between'][0] * 1000:.0f} mm from how they moved with the handles.")
        self.report({'INFO'}, f"IK Legs and Arms off {armature.name}: the pose is kept{frames}.{between}")
        return {'FINISHED'}


class SSF_OT_IkGrabHips(bpy.types.Operator):
    """Pick COM, the hips bone: press G and move the mouse down to squat, R to turn the body"""
    bl_idname = "scene_forge.ik_grab_hips"
    bl_label = "Pick the Hips"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        armature = ik_rig(context)
        if armature is None:
            self.report({'WARNING'}, "Pick an actor with a rig as the Target first.")
            return {'CANCELLED'}
        grab_hips(context, armature)
        self.report({'INFO'}, f"COM (the hips) picked on {armature.name}: press G, move the mouse, click to drop.")
        return {'FINISHED'}


def draw_ik(layout, context):
    armature = ik_rig(context)
    if ikrig.has_controls(armature):
        row = layout.row(align=True)
        row.operator("scene_forge.ik_grab_hips", text="Pick Hips (COM)", icon='BONE_DATA')
        row.operator("scene_forge.ik_remove", text="Remove IK Legs and Arms", icon='X')
        layout.label(text="Pull COM down: knees bend. Orange handles: feet, hands, knees, elbows.", icon='INFO')
    else:
        layout.operator("scene_forge.ik_add", text="Add IK Legs and Arms", icon='CON_KINEMATIC')


classes = (SSF_OT_IkAdd, SSF_OT_IkRemove, SSF_OT_IkGrabHips)
