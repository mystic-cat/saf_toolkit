"""IK Legs and Arms: the panel buttons (ikrig does the work)."""
import bpy

from . import bodyrig
from . import ikrig
from . import look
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
    """A rig with no legs IK knows: the body curve's (or none)."""
    return armature is not None and armature.type == 'ARMATURE' and ikrig.rig_set(armature) is None


def hips_label(armature):
    """What Pick Hips picks, in his words."""
    if bodyrig.is_body(armature):
        return "Body"
    entry = ikrig.rig_set(armature)
    if entry is not None and entry[0] != "human":
        return f"{entry[3]} and {', '.join(entry[5])} (the hips and the chest)"
    return "COM (the hips)"


def grab_hips(context, armature):
    """Pose mode on the rig with COM (the hips) picked, ready for G; on a creature, Body."""
    _to_object_mode(context)
    view = context.view_layer
    for obj in view.objects:
        obj.select_set(False)
    armature.hide_set(False)
    armature.select_set(True)
    from . import xenoparts_bl
    part = xenoparts_bl.rigs_of(xenoparts_bl.pair_of(armature)).get("part")
    if part is not None and xenoparts_bl.has_handles(part) and part.visible_get():
        part.select_set(True)
    view.objects.active = armature
    bpy.ops.object.mode_set(mode='POSE')
    if part is not None and part.select_get():
        for bone in part.data.bones:
            bone.select = bone.select_head = bone.select_tail = False
    for bone in armature.data.bones:
        bone.select = bone.select_head = bone.select_tail = False
    hips = armature.data.bones.get(bodyrig.BODY if bodyrig.is_body(armature) else ikrig.hips_of(armature))
    if hips is not None:
        hips.select = True
        armature.data.bones.active = hips
    entry = ikrig.rig_set(armature)
    for name in (entry[5] if entry is not None and not bodyrig.is_body(armature) else ()):
        if name in armature.data.bones:
            armature.data.bones[name].select = True


def _others_note(report):
    others = report.get("others") or []
    if not others:
        return []
    worst = max(w[0] for _n, _k, w in others)
    return [f"the handles are keyed in the file's other {len(others)} animation(s) of this rig too "
            f"({', '.join(n for n, _k, _w in others)}), each from its own poses, keyed frames as before "
            f"({worst * 1000:.2f} mm): switch animations freely with the IK on"]


FINGER_NOTE = ("orange handles on the tips of the face fingers and one Face Fingers handle in front of the "
               "face: Pick Face Fingers, G and R move and turn all of them, S spreads or closes them")


def _extra_words(limbs):
    """'Tail', 'Wing', ... of the given limbs, for a button or a help line."""
    kinds = (("Tail", "Tail"), ("Wing", "Wing"), ("Fin", "Fin"), ("Antenna", "Antenna"), ("ChinTentacle", "Tentacle"),
             ("Ear", "Ear"), ("Jaw", "Jaw"), ("Tongue", "Tongue"), ("Strand", "Strand"))
    seen = []
    for l in limbs:
        word = next((w for k, w in kinds if ikrig.is_extra(l) and l[5].startswith(k)), None) or (
            "Tail" if l[5] == "SideTail" else "Fin" if ikrig.is_extra(l) else None)
        if word and word not in seen:
            seen.append(word)
    return ", ".join(seen)


class SSF_OT_IkAdd(bpy.types.Operator):
    """Let you pose by pulling: grab COM (the hips) and move it down and the knees bend while the feet stay put; grab a foot or hand handle (orange) and the leg or arm follows. On a creature without legs: orange Body, Head and Tail handles bend the body along a curve, and each wing or fin has its own. Nothing moves when you add it; the clip export still writes plain game keys. The handles are keyed in every animation of this rig in the file, unless Only this animation is ticked"""
    bl_idname = "scene_forge.ik_add"
    bl_label = "Add IK Legs and Arms"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        armature = ik_rig(context)
        from . import xenoparts_bl
        try:
            ikrig.check_rig(armature)
            _to_object_mode(context)
            report = ikrig.add_controls(context, armature, only_this=getattr(context.scene, "ssf_ik_only_this", False))
        except ikrig.IkProblem as err:
            part = xenoparts_bl.rigs_of(xenoparts_bl.pair_of(armature)).get("part") if armature is not None else None
            if xenoparts_bl.can_have_handles(part) and not xenoparts_bl.has_handles(part):
                _to_object_mode(context)
                xenoparts_bl.add_handles(context, part)
                grab_hips(context, armature)
                self.report({'INFO'}, f"Added part IK handles on {part.name}.")
                return {'FINISHED'}
            self.report({'WARNING'}, str(err))
            return {'CANCELLED'}
        part = xenoparts_bl.rigs_of(xenoparts_bl.pair_of(armature)).get("part")
        if xenoparts_bl.can_have_handles(part) and not xenoparts_bl.has_handles(part):
            xenoparts_bl.add_handles(context, part)
        grab_hips(context, armature)
        if "added" in report:
            notes = []
            words = {l[4]: l for l in ikrig.wanted_limbs(armature)}
            added = [words[a] for a in report["added"] if a in words]
            if any(ikrig.is_neck(l) for l in added):
                notes.append(f"orange Head handle (on the head) and Neck handle (in front of the neck) on {armature.name}; "
                             "G on Head moves the head and the neck bends to follow, R on Head turns the head")
            extra = [l[4] for l in added if ikrig.is_extra(l)]
            if extra:
                notes.append(f"orange handles on {armature.name} for: {', '.join(extra)}")
            if any(ikrig.is_face(l) for l in added):
                notes.append(f"{FINGER_NOTE} on {armature.name}")
            if "whole body" in report["added"]:
                notes.append(f"orange Body handle on the ground under the hips of {armature.name}: Pick Body, G moves "
                             "the whole actor, R turns it in place")
            if report["keyed"] or report["others"]:
                notes.append(f"keyed on every keyed frame of '{ikrig._action(armature).name if ikrig._action(armature) else ''}'"
                             + (f" and of {len(report['others'])} other animation(s) of this rig "
                                f"({', '.join(n for n, _k, _w in report['others'])})" if report["others"] else ""))
            notes.append(f"largest change {report['move_m'] * 1000:.3f} mm, {report['turn_deg']:.3f} degrees; "
                         "the legs and arms are not touched")
            self.report({'INFO'}, "Added: " + "; ".join(notes))
            return {'FINISHED'}
        if "segments" in report:
            return self._creature(context, armature, report)
        if ikrig.is_legged_creature(armature):
            legs = [l for l in ikrig.limbs_of(armature) if ikrig.is_leg(l)]
            head = ", and the head" if any(ikrig.is_neck(l) for l in ikrig.limbs_of(armature)) else ""
            fingers = sum(1 for l in ikrig.limbs_of(armature) if ikrig.is_face(l))
            head += f", and the tips of the {fingers} face fingers" if fingers else ""
            extra = [l[4] for l in ikrig.limbs_of(armature) if ikrig.is_extra(l)]
            head += f", and {', '.join(extra)}" if extra else ""
            ride = ikrig.rig_set(armature)[4]
            stay = "the feet stay put" if any(l[5] not in ride for l in legs) else "the wings go with it"
            notes = [f"handles on {armature.name}: {', '.join(l[4] for l in legs)}{head}; "
                     f"{hips_label(armature)} are picked: press G to move the body, {stay}"]
            if any(ikrig.one_bone(l) for l in legs):
                notes.append("legs of one bone turn towards their handle (they have no knee to bend)")
        else:
            head = " and the head" if any(ikrig.is_neck(l) for l in ikrig.limbs_of(armature)) else ""
            notes = [f"handles on both feet and hands{head} of {armature.name}; COM (the hips) is picked: press G to move it"]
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
        notes += _others_note(report)
        self.report({'INFO'}, "IK Legs and Arms on: " + "; ".join(notes))
        return {'FINISHED'}


    def _creature(self, context, armature, report):
        sides = [k for k in report["segments"] if k not in ("Head", "Tail")]
        what = "the two tail tips" if any(k.endswith("_Tip") for k in sides) else f"{len(sides)} wings, fins or strands"
        notes = [f"orange handles Body, {', '.join(k for k in report['segments'] if k not in sides)}"
                 f"{', ' + what if sides else ''}, and a Mid handle on each part that bends, on {armature.name}; "
                 "Body is picked: G moves the creature, R turns it"]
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
        notes += _others_note(report)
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
        from . import xenoparts_bl
        part = xenoparts_bl.rigs_of(xenoparts_bl.pair_of(armature)).get("part")
        if xenoparts_bl.has_handles(part):
            xenoparts_bl.remove_handles(context, part)
        every = bool(getattr(context.scene, "ssf_ik_keep_between", False))
        report = ikrig.remove_controls(context, armature, every_frame=every)
        if keep is not None and keep.name in context.view_layer.objects and keep_mode == 'POSE' and keep.type == 'ARMATURE':
            context.view_layer.objects.active = keep
            bpy.ops.object.mode_set(mode='POSE')
        anims = report.get("animations") or []
        if every:
            frames = (f"; the legs and arms are keyed on every frame of {len(anims)} animation(s) "
                      f"({', '.join(f'{n} {k}' for n, k in anims)} frames), so the in-betweens keep the IK look")
        else:
            frames = (f" and keyed on the keyed frames of {len(anims)} animation(s) "
                      f"({', '.join(f'{n} {k}' for n, k in anims)})") if anims else ""
        between = ""
        if not every and report["between"] and report["between"][0] > 0.0005:
            between = (f" Between keys the limbs now turn from key to key: up to "
                       f"{report['between'][0] * 1000:.0f} mm from how they moved with the handles.")
        what = "IK Body Curve" if is_creature(armature) else "IK Legs and Arms"
        if not every and report["between"] and report["between"][0] > 0.0005:
            between += " (To keep the in-between look, undo and tick 'Keep the in-between look' before Remove.)"
        self.report({'INFO'}, f"{what} off {armature.name}: the pose is kept{frames}.{between}")
        return {'FINISHED'}


class SSF_OT_IkKeyAnimation(bpy.types.Operator):
    """Key the IK handles in the animation on the rig from its own keys (each keyed frame looks as its keys say). Needed only for an animation that came in without them, e.g. from another file"""
    bl_idname = "scene_forge.ik_key_animation"
    bl_label = "Key the IK Handles"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        armature = ik_rig(context)
        action = ikrig._action(armature) if armature is not None else None
        if action is None or not ikrig.has_controls(armature):
            self.report({'WARNING'}, "The Target's rig needs IK on and an animation on it.")
            return {'CANCELLED'}
        if ikrig.has_handle_keys(action):
            self.report({'INFO'}, f"'{action.name}' already has its IK handle keys.")
            return {'CANCELLED'}
        keep_mode = armature.mode
        _to_object_mode(context)
        n, worst = ikrig.key_action(context, armature, action)
        if keep_mode == 'POSE':
            context.view_layer.objects.active = armature
            bpy.ops.object.mode_set(mode='POSE')
        self.report({'INFO'}, f"IK handles keyed in '{action.name}' on its {n} keyed frame(s), "
                              f"from its own keys ({worst[0] * 1000:.2f} mm).")
        return {'FINISHED'}


def unkeyed_line(layout, armature):
    """With the IK on: keyed frames of the animation on the rig where a handle has no key
    (the pose he sees there lives only in the handles and is lost when they move)."""
    action = ikrig._action(armature)
    frames = ikrig.unkeyed_handle_frames(armature, action)
    if not frames:
        return
    col = layout.column(align=True)
    col.alert = True
    col.label(text="IK handles are not keyed: your pose is not saved", icon='ERROR')
    shown = ", ".join(str(f) for f in frames[:8]) + (" ..." if len(frames) > 8 else "")
    col.label(text=f"(frame {shown} of '{action.name}')")
    look.button(col, "scene_forge.ik_key_as_shown", icon='KEY_HLT')
    if not ikrig.has_handle_keys(action):
        look.buttons(layout).operator("scene_forge.ik_key_animation", text="Key the Handles from the Bone Keys (made before IK)",
                        icon='KEY_HLT')


class SSF_OT_IkKeyAsShown(bpy.types.Operator):
    """Key the IK handles on every keyed frame of the animation on the rig, each as the 3D view shows that frame now, so the pose is saved"""
    bl_idname = "scene_forge.ik_key_as_shown"
    bl_label = "Key the IK Handles as Shown"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        armature = ik_rig(context)
        if armature is None or not ikrig.has_controls(armature) or ikrig._action(armature) is None:
            self.report({'WARNING'}, "The Target's rig needs IK on and an animation on it.")
            return {'CANCELLED'}
        keep_mode = armature.mode
        _to_object_mode(context)
        frames = ikrig.key_handles_as_shown(context, armature)
        if keep_mode == 'POSE':
            context.view_layer.objects.active = armature
            bpy.ops.object.mode_set(mode='POSE')
        self.report({'INFO'}, f"IK handles keyed as shown on {len(frames)} frame(s) of "
                              f"'{ikrig._action(armature).name}': the pose is saved.")
        return {'FINISHED'}


class SSF_OT_IkGrabHips(bpy.types.Operator):
    """Pick COM, the hips bone: press G and move the mouse down to squat, R to turn the body"""
    bl_idname = "scene_forge.ik_grab_hips"
    bl_label = "Pick the Hips"
    bl_options = {'REGISTER', 'UNDO'}
    body: bpy.props.BoolProperty(default=False, options={'SKIP_SAVE'},
                                 description="Pick the Body handle (the whole actor) instead of the hips")
    fingers: bpy.props.BoolProperty(default=False, options={'SKIP_SAVE'},
                                    description="Pick the Face Fingers handle (every face finger) instead of the hips")

    def execute(self, context):
        armature = ik_rig(context)
        if armature is None:
            self.report({'WARNING'}, "Pick an actor with a rig as the Target first.")
            return {'CANCELLED'}
        pick = None
        if self.body and ikrig.has_limb_body(armature):
            pick = (ikrig.BODY, f"Body picked on {armature.name}: G moves all of it, R turns it in place.")
        elif self.fingers and ikrig.has_fingers(armature):
            pick = (ikrig.FINGERS, f"Face Fingers picked on {armature.name}: G and R move and turn every face "
                                   "finger, S spreads or closes them.")
        if pick:
            grab_hips(context, armature)
            for bone in armature.data.bones:
                bone.select = bone.select_head = bone.select_tail = False
            b = armature.data.bones[pick[0]]
            b.select = True
            armature.data.bones.active = b
            self.report({'INFO'}, pick[1])
            return {'FINISHED'}
        grab_hips(context, armature)
        what = hips_label(armature)
        self.report({'INFO'}, f"{what} picked on {armature.name}: press G, move the mouse, click to drop.")
        return {'FINISHED'}


class SSF_OT_IkSections(bpy.types.Operator):
    """Make scale work by body part: S on a body bone shrinks that part only, and pulls its bones together too. Scale keys you already have keep every bone's size on their frames, and their gaps close. Works in every animation of this rig"""
    bl_idname = "scene_forge.ik_sections"
    bl_label = "Turn On Shrink"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        armature = ik_rig(context)
        try:
            uneven = bodyrig.uneven_handles(context, armature) if bodyrig.is_body(armature) else []
            done = bodyrig.add_sections(context, armature)
        except ikrig.IkProblem as err:
            self.report({'WARNING'}, str(err))
            return {'CANCELLED'}
        text = f"Shrink is on for {armature.name}: scaling a body bone shrinks that part and closes its gaps"
        if done:
            text += ". Scale keys kept their size in " + ", ".join(f"{a} ({n} frames)" for a, n in done)
        if uneven:
            text += (". Look at the size there again, the handle is scaled unevenly: " + ", ".join(uneven))
        self.report({'WARNING' if uneven else 'INFO'}, text + ".")
        return {'FINISHED'}


class SSF_OT_IkShrink(bpy.types.Operator):
    """Set the picked body parts to this size on this frame, gaps included, and key it. Pick body bones, or a handle for its whole part (Head, Tail, a tip; Body for all)"""
    bl_idname = "scene_forge.ik_shrink"
    bl_label = "Shrink Picked"
    bl_options = {'REGISTER', 'UNDO'}
    normal: bpy.props.BoolProperty(default=False, options={'SKIP_SAVE', 'HIDDEN'})

    def execute(self, context):
        armature = ik_rig(context)
        if not bodyrig.sections_on(armature):
            self.report({'WARNING'}, "Click Turn On Shrink first.")
            return {'CANCELLED'}
        names = bodyrig.shrink_names(armature)
        if not names:
            self.report({'WARNING'}, f"Pick body bones (or an orange handle) of {armature.name} in Pose mode first.")
            return {'CANCELLED'}
        size = 1.0 if self.normal else context.scene.ssf_shrink_size
        start = bodyrig.shrink(context, armature, names, size)
        frame = context.scene.frame_current
        text = f"{len(names)} bone(s) at {size:.2f}, "
        text += f"keyed on frame {frame}" if ikrig._action(armature) is not None else "not keyed (no animation)"
        if start is not None:
            text += f"; their size before is keyed on frame {start}, so the change runs from there"
        self.report({'INFO'}, text + ".")
        return {'FINISHED'}


def draw_shrink(layout, context, armature):
    layout = look.group(layout, "Shrink a Body Part", 'FULLSCREEN_EXIT')
    if not bodyrig.sections_on(armature):
        look.button(layout, "scene_forge.ik_sections", icon='FULLSCREEN_EXIT')
        return
    look.fields(layout).prop(context.scene, "ssf_shrink_size", slider=True)
    row = look.buttons(layout)
    row.operator("scene_forge.ik_shrink", icon='FULLSCREEN_EXIT')
    row.operator("scene_forge.ik_shrink", text="Back to 1.0", icon='LOOP_BACK').normal = True


NOTE_KEY = "ssf_ik_note"
THIGH_NOTE = "The thigh twist bones now turn with the thigh as in the game (the hip no longer wrings). "
ARM_NOTE = "The upper arm twist bones now turn with the arm as in the game (the shoulder no longer caves in). "


def upgrade_all(context):
    """Rebuild 2.5.21's knee and elbow handles on every rig of the open file (keyed poses
    kept); a line for the panel is stored on each rig."""
    done = []
    for obj in list(context.view_layer.objects):
        if obj.type != 'ARMATURE' or not ikrig.has_controls(obj):
            continue
        unkeyed = [] if obj.get(ikrig.ONLY_THIS) else [
            a for a in ikrig.own_actions(context, obj)
            if not ikrig.has_handle_keys(a) and ikrig.keyed_frames(a) and a is not ikrig._action(obj)]
        if not (ikrig.old_poles(obj) or ikrig.missing_twists(obj) or unkeyed
                or not ikrig.has_scale_drivers(obj) or ikrig.size_unready(obj)
                or ikrig.missing_own_twists(obj)):
            continue
        what = []
        worst = 0.0
        own_note = ""
        try:
            # before the forearm twist, which then keeps the mended look
            own = ikrig.upgrade_own_twists(context, obj)
            if own:
                own_note = (THIGH_NOTE if own["thighs"] else "") + (ARM_NOTE if own["arms"] else "")
                done.append((obj.name, own))
                print(f"Scene Forge: IK thigh and upper arm twist of {obj.name} updated: {own}")
            for fix, label in ((ikrig.upgrade_poles, "knee and elbow handles"),
                               (ikrig.upgrade_twists, "forearm twist")):
                rep = fix(context, obj)
                if rep:
                    what.append(label)
                    worst = max(worst, rep["keyed_move_m"])
                    done.append((obj.name, rep))
                    print(f"Scene Forge: IK {label} of {obj.name} updated: {rep}")
            if ikrig.upgrade_size(context, obj):
                what.append("sizing with the IK on")
                print(f"Scene Forge: IK of {obj.name} now follows the actor's size")
            if ikrig.upgrade_scale(context, obj):
                what.append("scale with the IK on")
                print(f"Scene Forge: IK of {obj.name}: bone scale now shows with the IK on")
            if unkeyed:
                others = ikrig.key_missing(context, obj, skip=(ikrig._action(obj),))
                if others:
                    what.append("handles keyed in " + ", ".join(n for n, _k, _w in others))
                    worst = max([worst] + [w[0] for _n, _k, w in others])
                    done.append((obj.name, {"others": others}))
                    print(f"Scene Forge: IK handles of {obj.name} keyed in {others}")
        except Exception as err:  # never break opening a file
            obj[NOTE_KEY] = f"Could not update IK Legs and Arms ({err}); use Remove, then Add."
            continue
        if what:
            obj[NOTE_KEY] = (f"IK updated ({' and '.join(what)}), keyed poses kept ({worst * 1000:.2f} mm). "
                             + own_note + "Save to keep it.")
        elif own_note:
            obj[NOTE_KEY] = "IK updated: " + own_note + "Save to keep it."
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
    if ikrig.autokey_handles not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(ikrig.autokey_handles)
    if ikrig.forget_body_keys not in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.append(ikrig.forget_body_keys)
    bpy.types.Scene.ssf_shrink_size = bpy.props.FloatProperty(
        name="Part Size", default=0.7, min=0.05, max=2.0, precision=2,
        description="Size Shrink Picked gives the picked body parts (1.0 is their normal size)")
    bpy.types.Scene.ssf_ik_keep_between = bpy.props.BoolProperty(
        name="Keep the in-between look", default=False,
        description="Remove keys the legs and arms on every frame of each animation (not only its "
                    "keyed frames), so the frames between keys keep the look the handles gave them")
    bpy.types.Scene.ssf_ik_only_this = bpy.props.BoolProperty(
        name="Only this animation", default=False,
        description="Add IK keys the handles only in the animation shown. Off: in every animation of this rig in "
                    "the file. With it on, use Key the Handles in This Animation when you go to another one")
    if _after_load not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_after_load)
    bpy.app.timers.register(_upgrade_soon, first_interval=0.5)


def unregister_handlers():
    for h in list(bpy.app.handlers.depsgraph_update_post):
        if getattr(h, "__name__", "") == "autokey_handles":
            bpy.app.handlers.depsgraph_update_post.remove(h)
    for h in list(bpy.app.handlers.load_pre):
        if getattr(h, "__name__", "") == "forget_body_keys":
            bpy.app.handlers.load_pre.remove(h)
    if hasattr(bpy.types.Scene, "ssf_shrink_size"):
        del bpy.types.Scene.ssf_shrink_size
    if hasattr(bpy.types.Scene, "ssf_ik_keep_between"):
        del bpy.types.Scene.ssf_ik_keep_between
    if hasattr(bpy.types.Scene, "ssf_ik_only_this"):
        del bpy.types.Scene.ssf_ik_only_this
    if _after_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_after_load)


def draw_help(layout, context, lines):
    """How the handles work, under a heading of its own."""
    body = look.folded(layout, context, "How to pose", "howtopose")
    for line in lines if body is not None else []:
        look.note(body, context, line)


def draw_ik(layout, context):
    armature = ik_rig(context)
    if armature is None:
        look.note(layout, context, "IK: pick a Target with a rig", 'ERROR')
        row = look.buttons(layout)
        row.enabled = False
        row.operator("scene_forge.ik_add", text="Add IK Legs and Arms", icon='CON_KINEMATIC')
        return
    top = armature
    while top.parent is not None:
        top = top.parent
    who = utils.actor_label(top)
    layout.label(text=f"{'IK Body Curve' if is_creature(armature) else 'IK Legs and Arms'}: {who}",
                 icon='CON_SPLINEIK' if is_creature(armature) else 'CON_KINEMATIC')
    if is_creature(armature):
        if bodyrig.is_body(armature):
            row = look.buttons(layout)
            row.operator("scene_forge.ik_grab_hips", text="Pick Body", icon='BONE_DATA')
            row.operator("scene_forge.ik_remove", text="Remove IK Body Curve", icon='X')
            layout.prop(context.scene, "ssf_ik_keep_between")
            unkeyed_line(layout, armature)
            if bodyrig.old_head(armature):
                look.note(layout, context, "The Head handle turns only the jaw (made before 2.5.66). Click "
                          "Remove, then Add: the poses stay and Head turns the whole head.", 'ERROR')
            if bodyrig.missing(armature):
                look.note(layout, context, "This creature has more parts (fins, strands, a jaw) than it has handles (made before "
                          "2.5.79, a jaw before 2.5.120). For the rest, click Remove, then Add: the poses stay.")
            draw_shrink(layout, context, armature)
            jaw = bodyrig.jaw_of(armature)
            segs = bodyrig.find(armature)
            fins = any(s["anchor"] and not s["key"].endswith("_Tip") and not bodyrig.is_stiff(s) for s in segs)
            aimed = any(bodyrig.is_aimed(s) for s in segs)
            draw_help(layout, context, [
                "Orange handles: Body moves it all; Head and Tail bend the body.",
                "Mid handles shape the curve. R on Head or Tail turns only that end."]
                + (["Each wing, fin or strand has its own handle at its tip, and a Mid handle."] if fins else [])
                + (["Jaw: G on the handle at its tip opens the mouth."] if aimed else [])
                + ([f"To open the mouth, turn the bone {jaw}."] if jaw else []))
        else:
            look.button(layout, "scene_forge.ik_add", "Add IK Body Curve", 'CON_SPLINEIK')
            look.fields(layout).prop(context.scene, "ssf_ik_only_this")
        return
    legged = ikrig.is_legged_creature(armature)
    if ikrig.has_controls(armature):
        row = look.buttons(layout)
        row.operator("scene_forge.ik_grab_hips", text="Pick Hips" if legged else "Pick Hips (COM)", icon='BONE_DATA')
        if ikrig.has_limb_body(armature):
            row.operator("scene_forge.ik_grab_hips", text="Pick Body", icon='OBJECT_ORIGIN').body = True
        if ikrig.has_fingers(armature):
            look.button(layout, "scene_forge.ik_grab_hips", "Pick Face Fingers", 'HAND').fingers = True
        look.button(layout, "scene_forge.ik_remove", "Remove IK Legs and Arms", 'X')
        layout.prop(context.scene, "ssf_ik_keep_between")
        unkeyed_line(layout, armature)
        gone = ikrig.missing_limbs(armature)
        missing = (["Head and Neck IK"] if any(ikrig.is_neck(l) for l in gone) else []) + (
            ["Face Finger IK"] if any(ikrig.is_face(l) for l in gone) else []) + (
            [_extra_words(gone) + " IK"] if any(ikrig.is_extra(l) for l in gone) else []) + (
            ["Body Handle"] if ikrig.missing_body(armature) else [])
        if missing:
            look.button(layout, "scene_forge.ik_add", "Add " + " and ".join(missing), 'CON_KINEMATIC')
        lines = []
        if ikrig.has_limb_body(armature):
            lines.append("Body handle (on the ground): G moves the whole actor, R turns it in place.")
        if legged:
            entry = ikrig.rig_set(armature)
            lines += [f"Pick Hips, G down: the legs bend, the feet stay. {entry[3]} alone: the rear.",
                      "Orange handles: each foot and its knee. R on a foot turns only the foot."]
            if any(l[5] in entry[4] for l in ikrig.limbs_of(armature)):
                lines.append("Arm and wing handles go along with the body.")
        else:
            lines += ["Pull COM down: knees bend. Orange handles: feet, hands, knees, elbows.",
                      "Turn a hand or foot: pick its handle, press R. The arm or leg stays."]
        extra = [l for l in ikrig.limbs_of(armature) if ikrig.is_extra(l)]
        if extra:
            lines.append(f"{_extra_words(extra)}: G on the handle at the tip bends it; the Bend handle picks the side.")
        if any(ikrig.is_neck(l) for l in ikrig.limbs_of(armature)):
            lines.append("Head handle: G moves the head (the neck follows), R turns it.")
        if ikrig.has_fingers(armature):
            lines.append("Face Fingers: G, R move all; S spreads. A tip handle bends its finger.")
        draw_help(layout, context, lines)
        note = armature.get(NOTE_KEY)
        if note and note.startswith("IK updated"):
            body = look.folded(layout, context, "IK updated: save to keep it", "iknote", 'CHECKMARK')
            if body is not None:
                look.note(body, context, note)
        elif note:
            look.note(layout, context, note, 'ERROR')
    else:
        look.button(layout, "scene_forge.ik_add", "Add IK Legs and Arms", 'CON_KINEMATIC')
        look.fields(layout).prop(context.scene, "ssf_ik_only_this")


classes = (SSF_OT_IkAdd, SSF_OT_IkRemove, SSF_OT_IkKeyAnimation, SSF_OT_IkKeyAsShown, SSF_OT_IkGrabHips,
           SSF_OT_IkSections, SSF_OT_IkShrink)
