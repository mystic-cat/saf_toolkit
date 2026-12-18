import bpy

from . import gamepose_bl
from . import ik_bl
from . import poselib_bl
from . import playset
from . import sets_bl
from . import sizesets_bl
from . import props_bl
from . import utils


TAB_MODEL, TAB_POSES, TAB_CUES, TAB_SCENE, TAB_EXPORT = "SF Model", "SF Poses", "SF Cues", "SF Scene", "SF Export"
TAB_ATTACH = "SF Attach"


class SSF_PT_Panel(bpy.types.Panel):
    """SF Model: bring an actor in, switch it to VCO, start an animation, pose by pulling."""
    bl_label = "Model"
    bl_idname = "SSF_PT_Panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = TAB_MODEL

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        box = layout.box()
        box.label(text="Model Importer", icon='IMPORT')
        box.prop(scene, "ssf_selected_race", text="Race")
        if utils.race_has_subfolders(scene.ssf_selected_race):
            box.prop(scene, "ssf_selected_subfolder", text="Variant")
        box.prop(scene, "ssf_selected_model", text="Model")
        box.operator("scene_forge.import_model", text="Import Selected Model", icon='MESH_MONKEY')
        box.operator("scene_forge.switch_rig_to_vco", text="Switch Rig to VCO...", icon='ARMATURE_DATA')
        box = layout.box()
        box.label(text="Animate", icon='ACTION')
        utils.draw_target(box, context, offer_name=True)
        sizesets_bl.draw_sizes(box, context)
        sets_bl.draw_parts(box, context)
        box.operator("scene_forge.new_animation", text="New Animation...", icon='ACTION_TWEAK')
        box.operator("scene_forge.copy_animation_from_file", text="Copy Animation From File...", icon='APPEND_BLEND')
        ik_bl.draw_ik(box, context)


class SSF_PT_Poses(bpy.types.Panel):
    """SF Poses: game poses and recorded takes from PoseCapture."""
    bl_label = "Game Poses"
    bl_idname = "SSF_PT_Poses"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = TAB_POSES

    def draw(self, context):
        layout = self.layout
        utils.draw_target(layout, context)
        poselib_bl.draw_library(layout, context)
        box = layout.box()
        box.label(text="Whole rig, fresh start (IK off):", icon='ARMATURE_DATA')
        row = box.row(align=True)
        row.operator("scene_forge.load_game_pose", text="Load Game Pose...", icon='POSE_HLT')
        row.operator("scene_forge.game_pose_pick", text="", icon='DOWNARROW_HLT')
        gamepose_bl.draw_take_loop(layout, context)


class SSF_PT_Export(bpy.types.Panel):
    """SF Export: the Target, its size, where and how the clip is named, Export and Save/Export Set."""
    bl_label = "Export Clip"
    bl_idname = "SSF_PT_Export"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = TAB_EXPORT

    def draw_header(self, _context):
        self.layout.operator("scene_forge.open_export_folder", text="", icon='FILE_FOLDER', emboss=False)

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        box2 = layout.box()
        utils.draw_target(box2, context)
        target = scene.objects.get(scene.ssf_export_target)
        race = utils.get_race_stamp(target)
        if race:
            box2.label(text=f"Template: {race}", icon='INFO')
        row = box2.row(align=True)
        row.prop(scene, "ssf_size_stage", text="Size")
        if scene.ssf_size_stage == 'CUSTOM':
            row.prop(scene, "ssf_actor_size", text="")
        row.operator("scene_forge.set_actor_size", text="Set Size", icon='FULLSCREEN_ENTER')
        if target is not None:
            shown = utils.actor_size(target)
            if shown is None:
                box2.label(text="Target is not evenly scaled", icon='ERROR')
            elif abs(shown - 1.0) > 1e-4:
                box2.label(text=f"Target shown at size {shown:.2f}", icon='INFO')
        row = box2.row(align=True)
        row.prop(scene, "ssf_custom_export_path", text="Export Path")
        row.operator("scene_forge.pick_path", text="", icon='FILEBROWSER').kind = 'clips'
        sets_bl.draw_naming(box2, context)
        box2.prop(scene, "ssf_clip_keep_physics")
        if scene.ssf_clip_keep_physics:
            box2.label(text="Physics bones keyed: the game's physics cannot move them", icon='ERROR')
        row = box2.row()
        row.enabled = False
        row.label(text=f"Pivot at Contact Point: {'On' if scene.ssf_contact_pivot else 'Off'} (set on SF Attach)",
                  icon='PIVOT_CURSOR')
        sets_bl.draw_buttons(box2, context)
        playset.draw_play(layout, context)


class SSF_PT_Attach(bpy.types.Panel):
    """SF Attach (2.5.45): everything about attaching one model to another, in workflow order:
    markers on her body, the clip's pivot at the contact point, bones that track a point, her
    hands on what she holds. His words (12-17): "have all of these things with attaching models
    in one window. Like the SF model box. The controls are all over the place." """
    bl_label = "Attach"
    bl_idname = "SSF_PT_Attach"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = TAB_ATTACH

    def draw(self, context):
        from . import markers, track_bl
        layout = self.layout
        scene = context.scene
        box = layout.box()
        box.label(text="1. Markers", icon='EMPTY_DATA')
        shown = False
        for obj in scene.objects:
            if obj.type == 'ARMATURE' and markers.body_mesh(obj) is not None:
                n = len(markers.markers_of(obj))
                if n:
                    box.label(text=f"{utils.actor_label(_top(obj))}: {n} of {len(markers.NAMES)} markers")
                    shown = True
        if not shown:
            box.label(text="No markers yet")
        box.operator("scene_forge.add_markers", icon='EMPTY_DATA')
        box = layout.box()
        row = box.row()
        row.label(text="2. Pivot at Contact Point", icon='PIVOT_CURSOR')
        row.prop(scene, "ssf_contact_pivot", text="On")
        utils.draw_target(box, context)
        draw_contact(box, context)
        box = layout.box()
        box.label(text="3. Bone Track", icon='CON_TRACKTO')
        track_bl.draw_track(box, context)
        box = layout.box()
        box.label(text="4. Hands On", icon='VIEW_PAN')
        track_bl.draw_hands(box, context)
        box = layout.box()
        box.label(text="5. Props", icon='OBJECT_DATA')
        props_bl.draw_props(box, context)


def _top(obj):
    while obj.parent:
        obj = obj.parent
    return obj


def draw_contact(cbox, context):
    """Contact Bone / And Bone, the animation's Hold and Contact Frame, Partner (SF Attach)."""
    scene = context.scene
    cbox = cbox.column()
    target = scene.objects.get(scene.ssf_export_target)
    cbox.active = scene.ssf_contact_pivot
    rig = utils.find_armature_in_hierarchy(target) if target else None
    carrier = _contact_rig(scene, rig)
    if carrier:
        cbox.prop_search(scene, "ssf_contact_bone", carrier.data, "bones", text="Contact Bone")
        cbox.prop_search(scene, "ssf_contact_bone2", carrier.data, "bones", text="And Bone")
        if not scene.ssf_contact_bone and not scene.ssf_contact_bone2 and all(
                b in carrier.data.bones for b in ("L_Mouth1", "R_Mouth1")):
            cbox.label(text="Empty: between L_Mouth1 and R_Mouth1", icon='INFO')
        elif scene.ssf_contact_bone and scene.ssf_contact_bone2:
            cbox.label(text="The point is halfway between the two", icon='INFO')
    else:
        cbox.label(text="Pick a Target with a rig", icon='ERROR')
    # 2.5.42: Hold and Contact Frame are per animation: shown for the animation now on the
    # actor that carries the Contact Bone (else the Target's).
    action = carrier.animation_data.action if carrier and carrier.animation_data else None
    if action is not None:
        sub = cbox.box()
        sub.label(text=f"For '{action.name}':", icon='ACTION')
        sub.prop(action, "ssf_contact_hold", text="Hold")
        sub.prop(action, "ssf_contact_frame")
        first, last = int(round(action.frame_range[0])), int(round(action.frame_range[1]))
        if action.ssf_contact_hold == 'FRAME' and not first <= action.ssf_contact_frame <= last:
            sub.label(text=f"Outside this animation ({first} to {last})", icon='ERROR')
    else:
        cbox.prop(scene, "ssf_contact_hold", text="Hold")
        cbox.prop(scene, "ssf_contact_frame")
    cbox.prop(scene, "ssf_partner")
    partner = scene.ssf_partner
    her_rig = None
    if partner is not None:
        her_rig = partner if partner.type == 'ARMATURE' else utils.find_armature_in_hierarchy(partner)
    # 2.5.45: where the mouth lands is a choice of its own, not which object is in Partner.
    cbox.label(text="Mouth lands:")
    cbox.row(align=True).prop(scene, "ssf_contact_lands", expand=True)
    if scene.ssf_contact_lands == 'POSED':
        cbox.label(text="Keeps the distance you animated on the Contact Frame", icon='INFO')
    elif her_rig:
        cbox.prop_search(scene, "ssf_partner_bone", her_rig.data, "bones", text="Her Point Bone")
        if not scene.ssf_partner_bone:
            cbox.label(text="Pick her point bone (or a marker as Partner)", icon='ERROR')
    elif partner is not None:
        cbox.label(text=f"Her point: {partner.name}", icon='EMPTY_DATA')


def _contact_rig(scene, target_rig):
    """The rig that carries the Contact Bone (not the Partner's), else the Target's rig."""
    bones = [b for b in (scene.ssf_contact_bone, scene.ssf_contact_bone2) if b] or ["L_Mouth1", "R_Mouth1"]
    partner_top = None
    if scene.ssf_partner is not None:
        partner_top = scene.ssf_partner
        while partner_top.parent:
            partner_top = partner_top.parent
    if bones:
        for obj in scene.objects:
            if obj.type == 'ARMATURE' and all(b in obj.data.bones for b in bones):
                top = obj
                while top.parent:
                    top = top.parent
                if top is not partner_top:
                    return obj
    return target_rig


classes = (SSF_PT_Panel, SSF_PT_Poses, SSF_PT_Attach, SSF_PT_Export)
