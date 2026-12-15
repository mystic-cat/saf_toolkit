"""IK Legs and Arms: the panel buttons (ikrig does the work)."""
import bpy

from . import bodyrig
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


def is_creature(armature):
    """A rig with no human legs and arms: the body curve's (or none)."""
    return armature is not None and armature.type == 'ARMATURE' and len(ikrig.limbs_of(armature)) < len(ikrig.LIMBS)


def grab_hips(context, armature):
    """Pose mode on the rig with COM (the hips) picked, ready for G; on a creature, Body."""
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
    hips = armature.data.bones.get(bodyrig.BODY if bodyrig.is_body(armature) else ikrig.HIPS)
    if hips is not None:
        hips.select = True
        armature.data.bones.active = hips


class SSF_OT_IkAdd(bpy.types.Operator):
    """Let you pose by pulling: grab COM (the hips) and move it down and the knees bend while the feet stay put; grab a foot or hand handle (orange) and the leg or arm follows. On a Xenogrub or the Heatleech: orange Body, Head and Tail handles bend the body along a curve. Nothing moves when you add it; the clip export still writes plain game keys"""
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
        if "segments" in report:
            return self._creature(context, armature, report)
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


    def _creature(self, context, armature, report):
        tips = [k for k in report["segments"] if k.endswith("_Tip")]
        notes = [f"orange handles Body, Head, Tail{', the two tail tips' if tips else ''} and a Mid handle "
                 f"on each half on {armature.name}; Body is picked: G moves the creature, R turns it"]
        if armature.pose.use_auto_ik:
            armature.pose.use_auto_ik = False
            notes.append("Auto IK switched off (the handles do its job)")
        if report["keyed"]:
            notes.append(f"handles keyed on the {report['keyed']} frame(s) that had keys"
                         + (" and on this frame (posed, not keyed)" if report["keyed_current"] else ""))
        notes.append(f"largest change {report['move_m'] * 1000:.2f} mm, {report['turn_deg']:.2f} degrees")
        if report["between"] and report["between"][0] > 0.0005:
            notes.append(f"between keys the body now follows the handles: up to "
                         f"{report['between'][0] * 1000:.0f} mm from the old in-betweens")
        self.report({'INFO'}, "IK Body Curve on: " + "; ".join(notes))
        return {'FINISHED'}


class SSF_OT_IkRemove(bpy.types.Operator):
    """Take the pulling handles off. The pose and keys stay exactly as they look (the bent legs and arms are keyed as plain bone turns on every frame that had keys)"""
    bl_idname = "scene_forge.ik_remove"
    bl_label = "Remove IK Legs and Arms"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        armature = ik_rig(context)
        if not ikrig.has_controls(armature):
            self.report({'WARNING'}, "The Target's rig has no IK to take off.")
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
        what = "IK Body Curve" if is_creature(armature) else "IK Legs and Arms"
        self.report({'INFO'}, f"{what} off {armature.name}: the pose is kept{frames}.{between}")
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
        what = "Body" if bodyrig.is_body(armature) else "COM (the hips)"
        self.report({'INFO'}, f"{what} picked on {armature.name}: press G, move the mouse, click to drop.")
        return {'FINISHED'}


NOTE_KEY = "ssf_ik_note"


def upgrade_all(context):
    """Rebuild 2.5.21's knee and elbow handles on every rig of the open file (keyed poses
    kept); a line for the panel is stored on each rig."""
    done = []
    for obj in list(context.view_layer.objects):
        if obj.type != 'ARMATURE' or not (ikrig.old_poles(obj) or ikrig.missing_twists(obj)):
            continue
        what = []
        worst = 0.0
        try:
            for fix, label in ((ikrig.upgrade_poles, "knee and elbow handles"),
                               (ikrig.upgrade_twists, "forearm twist")):
                rep = fix(context, obj)
                if rep:
                    what.append(label)
                    worst = max(worst, rep["keyed_move_m"])
                    done.append((obj.name, rep))
                    print(f"Scene Forge: IK {label} of {obj.name} updated: {rep}")
        except Exception as err:  # never break opening a file
            obj[NOTE_KEY] = f"Could not update IK Legs and Arms ({err}); use Remove, then Add."
            continue
        if what:
            obj[NOTE_KEY] = (f"IK updated ({' and '.join(what)}), keyed poses kept ({worst * 1000:.2f} mm). "
                             "Save to keep it.")
    return done


def _upgrade_soon():
    try:
        upgrade_all(bpy.context)
    except Exception as err:
        print("Scene Forge: IK handle update skipped:", err)
    return None


@bpy.app.handlers.persistent
def _after_load(_dummy):
    bpy.app.timers.register(_upgrade_soon, first_interval=0.2)


def register_handlers():
    if _after_load not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_after_load)
    bpy.app.timers.register(_upgrade_soon, first_interval=0.5)


def unregister_handlers():
    if _after_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_after_load)


def draw_ik(layout, context):
    armature = ik_rig(context)
    if is_creature(armature):
        if bodyrig.is_body(armature):
            row = layout.row(align=True)
            row.operator("scene_forge.ik_grab_hips", text="Pick Body", icon='BONE_DATA')
            row.operator("scene_forge.ik_remove", text="Remove IK Body Curve", icon='X')
            layout.label(text="Orange handles: Body moves it all; Head and Tail bend the body.", icon='INFO')
            layout.label(text="Mid handles shape the curve. R on Head or Tail turns only that end.", icon='INFO')
        else:
            layout.operator("scene_forge.ik_add", text="Add IK Body Curve", icon='CON_SPLINEIK')
        return
    if ikrig.has_controls(armature):
        row = layout.row(align=True)
        row.operator("scene_forge.ik_grab_hips", text="Pick Hips (COM)", icon='BONE_DATA')
        row.operator("scene_forge.ik_remove", text="Remove IK Legs and Arms", icon='X')
        layout.label(text="Pull COM down: knees bend. Orange handles: feet, hands, knees, elbows.", icon='INFO')
        layout.label(text="Turn a hand or foot: pick its handle, press R. The arm or leg stays.", icon='INFO')
        note = armature.get(NOTE_KEY)
        if note:
            layout.label(text=note, icon='CHECKMARK' if note.startswith("IK updated") else 'ERROR')
    else:
        layout.operator("scene_forge.ik_add", text="Add IK Legs and Arms", icon='CON_KINEMATIC')


classes = (SSF_OT_IkAdd, SSF_OT_IkRemove, SSF_OT_IkGrabHips)
