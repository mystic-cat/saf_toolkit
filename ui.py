import bpy

from . import gamepose_bl
from . import ik_bl
from . import interact_bl
from . import look
from . import poselib_bl
from . import playset
from . import sets_bl
from . import sizesets_bl
from . import starter_bl
from . import props_bl
from . import xenoparts_bl
from . import utils


TAB_MODEL, TAB_CUES, TAB_SCENE, TAB_EXPORT = "SF Model", "SF Cues", "SF Scene", "SF Export"


class SSF_PT_Panel(bpy.types.Panel):
    """SF Model: everything about a model: bring it in, size it, animate it, pose it, attach to it.
    His words (12-18): "SF Model has all of the things for spawning in a model/prop. Manipulating or
    attaching things to a model. Scaling the model. Posing the model." """
    bl_label = "Model"
    bl_idname = "SSF_PT_Panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = TAB_MODEL

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        body = look.section(layout, "Model to Work On", 'OUTLINER_OB_ARMATURE')
        utils.draw_target(look.fields(body), context, offer_name=True, buttons=body)
        draw_size(body, context)

        body = look.section(layout, "Bring In a Model", 'IMPORT', fold="import")
        if body is not None:
            col = look.fields(body)
            col.prop(scene, "ssf_selected_race", text="Race")
            if utils.race_has_subfolders(scene.ssf_selected_race):
                col.prop(scene, "ssf_selected_subfolder", text="Variant")
            col.prop(scene, "ssf_selected_model", text="Model")
            if xenoparts_bl.import_gender_options(scene):
                col.prop(scene, "ssf_import_xeno_gender", text="Gender")
            look.button(body, "scene_forge.import_model", "Import Model", 'IMPORT', main=True)
            look.button(body, "scene_forge.add_own_model", "Add Your Own Model...", 'FILE_FOLDER')
            look.button(body, "scene_forge.switch_rig_to_vco", "Switch Rig to VCO...", 'ARMATURE_DATA')
        body = look.section(layout, "Bring In a Prop", 'OBJECT_DATA', fold="prop", closed=True)
        if body is not None:
            props_bl.draw_import(body, context)

        xenoparts_bl.draw(layout, context)

        body = look.section(layout, "Animation", 'ACTION')
        sets_bl.draw_parts(body, context)
        row = look.buttons(body)
        row.operator("scene_forge.new_animation", text="New...", icon='ADD')
        row.operator("scene_forge.copy_animation_from_file", text="Copy From File...", icon='APPEND_BLEND')
        look.button(body, "scene_forge.sequence_save", "Save Sequence...", 'ASSET_MANAGER')

        interact_bl.draw_model(layout, context)

        body = look.section(layout, "Pose with Handles (IK)", 'CON_KINEMATIC')
        ik_bl.draw_ik(body, context)

        body = look.section(layout, "Poses and Attaching", 'WINDOW')
        row = look.buttons(body, main=True)
        row.operator("scene_forge.open_page", text="Poses...", icon='POSE_HLT').page = 'POSES'
        row.operator("scene_forge.open_page", text="Attach...", icon='LINKED').page = 'ATTACH'
        look.tip(body, context, "Each opens in its own window. Poses: saved and game poses. "
                                 "Attach: contact point, bone tracking, hands and props.")
        starter_bl.draw_setup(layout, context)


def draw_top_bar(self, context):
    """The Target in the 3D view's top bar (2.5.68, his ask 12-19: switch it without scrolling SF Model).
    A sidebar cannot hold a box in place while it scrolls; this bar never scrolls."""
    scene = context.scene
    if not any(o.parent is None and utils.find_armature_in_hierarchy(o) is not None for o in scene.objects):
        return
    row = self.layout.row(align=True)
    field = row.row(align=True)
    field.ui_units_x = 9
    field.prop(scene, "ssf_export_target", text="", icon='OUTLINER_OB_ARMATURE')
    tips = look.is_open(scene, look.TIPS, True)
    op = row.operator("scene_forge.fold", text="", icon='QUESTION', depress=tips)
    op.key, op.closed = look.TIPS, True
    self.layout.separator()


def draw_size(body, context):
    """The model's size: the set's size buttons, or a size picked by hand."""
    scene = context.scene
    if sizesets_bl.draw_sizes(body, context):
        open_ = look.is_open(scene, "handsize", True)
        op = look.button(body, "scene_forge.fold", "Another Size", emboss=False,
                         icon='DISCLOSURE_TRI_DOWN' if open_ else 'DISCLOSURE_TRI_RIGHT')
        op.key, op.closed = "handsize", True
        if open_:
            _hand_size(look.margins(body), context)
        return
    _hand_size(body, context)


def _hand_size(body, context):
    scene = context.scene
    col = look.fields(body)
    col.prop(scene, "ssf_size_stage", text="Size")
    if scene.ssf_size_stage == 'CUSTOM':
        col.prop(scene, "ssf_actor_size", text="Scale")
    look.button(body, "scene_forge.set_actor_size", "Set Size", 'FULLSCREEN_ENTER')
    size_line(body, context)


def size_line(body, context):
    target = context.scene.objects.get(context.scene.ssf_export_target)
    if target is None:
        return
    shown = utils.actor_size(target)
    if shown is None:
        look.note(body, context, "Target is not evenly scaled", 'ERROR')
    elif abs(shown - 1.0) > 1e-4:
        look.note(body, context, f"Target shown at size {shown:.2f}", 'INFO')


class _Page:
    """A page in its own window: a Properties editor on the Scene tab (look.py)."""
    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_context = "scene"
    page = ""

    @classmethod
    def poll(cls, context):
        return look.page_of(getattr(context, "screen", None)) == cls.page


class SSF_PT_Poses(_Page, bpy.types.Panel):
    """Poses (opened from SF Model): the pose library, game poses and recorded takes."""
    bl_label = "Poses (Stellar Scene Forge)"
    bl_idname = "SSF_PT_Poses"
    page = 'POSES'

    def draw(self, context):
        left, right = look.columns(self.layout, context)
        body = look.section(left, "Model to Pose", 'OUTLINER_OB_ARMATURE')
        utils.draw_target(look.fields(body), context)
        poselib_bl.draw_library(left, right, context)
        body = look.section(right, "Load Onto the Whole Rig (IK off)", 'ARMATURE_DATA')
        row = look.buttons(body)
        row.operator("scene_forge.load_game_pose", text="Load Game Pose...", icon='FILE_FOLDER')
        row.operator("scene_forge.game_pose_pick", text="Recent", icon='DOWNARROW_HLT')
        gamepose_bl.draw_take_loop(right, context)


class SSF_PT_Export(bpy.types.Panel):
    """SF Export: the Target, where and how the clip is named, Export and Save/Export Set."""
    bl_label = "Export Clip"
    bl_idname = "SSF_PT_Export"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = TAB_EXPORT

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        body = look.section(layout, "What to Export", 'OUTLINER_OB_ARMATURE')
        utils.draw_target(look.fields(body), context)
        race = utils.get_race_stamp(scene.objects.get(scene.ssf_export_target))
        if race:
            look.note(body, context, f"Template: {race}", 'INFO')
        size_line(body, context)
        look.fields(body).prop(scene, "ssf_clip_keep_physics")
        if scene.ssf_clip_keep_physics:
            look.note(body, context, "Physics bones keyed: the game's physics cannot move them", 'ERROR')
        look.note(body, context, f"Pivot at Contact Point: {'On' if scene.ssf_contact_pivot else 'Off'} "
                                 "(set in Attach, on SF Model)", 'PIVOT_CURSOR', grey=True)

        body = look.section(layout, "Where", 'FILE_FOLDER')
        row = look.fields(body).row(align=True)
        row.prop(scene, "ssf_custom_export_path", text="Export Path")
        row.operator("scene_forge.pick_path", text="", icon='FILEBROWSER').kind = 'clips'
        if not scene.ssf_custom_export_path.strip():      # 2.5.84: never a folder he cannot see
            where = utils.export_dir_shown(scene)
            look.note(body, context, f"Blank: clips go to {where}" if where else
                      "Blank: save this file first, or set an Export Path", 'INFO', grey=False)
        look.button(body, "scene_forge.open_export_folder", "Open Folder", 'FILE_FOLDER')
        sets_bl.draw_naming(layout, context)

        body = look.section(layout, "Export", 'EXPORT')
        from . import packimport_bl
        kept = packimport_bl.pack_clip_of(scene.objects.get(scene.ssf_export_target))
        if kept is not None:
            look.note(body, context, f"'{kept.name}' is a pack's own clip ({kept[packimport_bl.PACK_CLIP]}). "
                                     "It is not exported again: the Scene Builder lists the original.", 'INFO')
            look.button(body, "scene_forge.pack_clip_release", icon='UNLINKED')
        sets_bl.draw_buttons(body, context)
        if scene.ssf_scene.shape == 'TREE':
            interact_bl.draw_play(layout, context)
        playset.draw_play(layout, context)


class SSF_PT_Attach(_Page, bpy.types.Panel):
    """Attach (2.5.45; its own window from SF Model since 2.5.65): everything about attaching one model
    to another, in workflow order: markers on her body, the clip's pivot at the contact point, bones
    that track a point, her hands on what she holds, props."""
    bl_label = "Attach (Stellar Scene Forge)"
    bl_idname = "SSF_PT_Attach"
    page = 'ATTACH'

    def draw(self, context):
        from . import markers, track_bl
        left, right = look.columns(self.layout, context)
        scene = context.scene
        body = look.section(left, "1. Markers", 'EMPTY_DATA', fold="markers")
        if body is not None:
            shown = False
            for obj in scene.objects:
                if obj.type == 'ARMATURE' and markers.body_mesh(obj) is not None:
                    n = len(markers.markers_of(obj))
                    if n:
                        body.label(text=f"{utils.actor_label(_top(obj))}: {n} of {len(markers.NAMES)} markers")
                        shown = True
            if not shown:
                look.note(body, context, "No markers yet")
            look.button(body, "scene_forge.add_markers", icon='ADD')
        body = look.section(left, "2. Pivot at Contact Point", 'PIVOT_CURSOR', fold="pivot")
        if body is not None:
            col = look.fields(body)
            col.prop(scene, "ssf_contact_pivot", text="On")
            utils.draw_target(col, context)
            draw_contact(body, context)
        body = look.section(right, "3. Bone Track", 'CON_TRACKTO', fold="track")
        if body is not None:
            track_bl.draw_track(body, context)
        body = look.section(right, "4. Hands On", 'VIEW_PAN', fold="hands")
        if body is not None:
            track_bl.draw_hands(body, context)
        body = look.section(right, "5. Props", 'OBJECT_DATA', fold="props")
        if body is not None:
            props_bl.draw_props(body, context)


def _top(obj):
    while obj.parent:
        obj = obj.parent
    return obj


def draw_contact(body, context):
    """Contact Bone / And Bone, the animation's Hold and Contact Frame, Partner (Attach)."""
    scene = context.scene
    body = body.column()
    target = scene.objects.get(scene.ssf_export_target)
    body.active = scene.ssf_contact_pivot
    rig = utils.find_armature_in_hierarchy(target) if target else None
    carrier = _contact_rig(scene, rig)
    if carrier:
        col = look.fields(body)
        col.prop_search(scene, "ssf_contact_bone", carrier.data, "bones", text="Contact Bone")
        col.prop_search(scene, "ssf_contact_bone2", carrier.data, "bones", text="And Bone")
        if not scene.ssf_contact_bone and not scene.ssf_contact_bone2 and all(
                b in carrier.data.bones for b in ("L_Mouth1", "R_Mouth1")):
            look.tip(body, context, "Empty: between L_Mouth1 and R_Mouth1")
        elif scene.ssf_contact_bone and scene.ssf_contact_bone2:
            look.tip(body, context, "The point is halfway between the two")
    else:
        look.note(body, context, "Pick a Target with a rig", 'ERROR')
    # 2.5.42: Hold and Contact Frame are per animation: shown for the animation now on the
    # actor that carries the Contact Bone (else the Target's).
    action = carrier.animation_data.action if carrier and carrier.animation_data else None
    if action is not None:
        sub = look.group(body, f"For '{action.name}':", 'ACTION')
        col = look.fields(sub)
        col.prop(action, "ssf_contact_hold", text="Hold")
        col.prop(action, "ssf_contact_frame")
        first, last = int(round(action.frame_range[0])), int(round(action.frame_range[1]))
        if action.ssf_contact_hold == 'FRAME' and not first <= action.ssf_contact_frame <= last:
            look.note(sub, context, f"Outside this animation ({first} to {last})", 'ERROR')
    else:
        col = look.fields(body)
        col.prop(scene, "ssf_contact_hold", text="Hold")
        col.prop(scene, "ssf_contact_frame")
    partner = scene.ssf_partner
    her_rig = None
    if partner is not None:
        her_rig = partner if partner.type == 'ARMATURE' else utils.find_armature_in_hierarchy(partner)
    sub = look.group(body, "Where the Mouth Lands", 'EMPTY_DATA')
    look.fields(sub).prop(scene, "ssf_partner")
    # 2.5.45: where the mouth lands is a choice of its own, not which object is in Partner.
    look.buttons(sub).prop(scene, "ssf_contact_lands", expand=True)
    if scene.ssf_contact_lands == 'POSED':
        look.tip(sub, context, "Keeps the distance you animated on the Contact Frame")
    elif her_rig:
        look.fields(sub).prop_search(scene, "ssf_partner_bone", her_rig.data, "bones", text="Her Point Bone")
        if not scene.ssf_partner_bone:
            look.note(sub, context, "Pick her point bone (or a marker as Partner)", 'ERROR')
    elif partner is not None:
        look.note(sub, context, f"Her point: {partner.name}", 'EMPTY_DATA')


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
