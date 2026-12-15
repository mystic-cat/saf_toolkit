import bpy

from . import gamepose_bl
from . import ik_bl
from . import utils


class SSF_PT_Panel(bpy.types.Panel):
    bl_label = "Stellar Scene Forge"
    bl_idname = "SSF_PT_Panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'Scene Forge'

    def draw(self, context):
        layout = self.layout
        scene = context.scene

        # --- IMPORT ---
        layout.label(text="Model Importer", icon='IMPORT')
        box = layout.box()
        box.prop(scene, "ssf_selected_race", text="Race")
        if utils.race_has_subfolders(scene.ssf_selected_race):
            box.prop(scene, "ssf_selected_subfolder", text="Variant")
        box.prop(scene, "ssf_selected_model", text="Model")
        box.operator("scene_forge.import_model", text="Import Selected Model", icon='MESH_MONKEY')
        box.operator("scene_forge.switch_rig_to_vco", text="Switch Rig to VCO...", icon='ARMATURE_DATA')
        box.operator("scene_forge.new_animation", text="New Animation...", icon='ACTION_TWEAK')
        ik_bl.draw_ik(box, context)
        row = box.row(align=True)
        row.operator("scene_forge.load_game_pose", text="Load Game Pose...", icon='POSE_HLT')
        row.operator("scene_forge.game_pose_pick", text="", icon='DOWNARROW_HLT')
        gamepose_bl.draw_take_loop(box, context)


        layout.separator()

        # --- EXPORT ---
        row = layout.row()
        row.label(text="Export Clip", icon='EXPORT')
        row.operator("scene_forge.open_export_folder", text="", icon='FILE_FOLDER')

        box2 = layout.box()
        box2.prop(scene, "ssf_export_target", text="Target")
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
        box2.prop(scene, "ssf_export_filename", text="File Name")
        cbox = box2.box()
        cbox.prop(scene, "ssf_contact_pivot")
        if scene.ssf_contact_pivot:
            rig = utils.find_armature_in_hierarchy(target) if target else None
            if rig:
                cbox.prop_search(scene, "ssf_contact_bone", rig.data, "bones", text="Contact Bone")
            else:
                cbox.label(text="Pick a Target with a rig", icon='ERROR')
            cbox.prop(scene, "ssf_contact_hold", text="Hold")
            cbox.prop(scene, "ssf_contact_frame")
            cbox.prop(scene, "ssf_partner")
            partner = scene.ssf_partner
            her_rig = None
            if partner is not None:
                her_rig = partner if partner.type == 'ARMATURE' else utils.find_armature_in_hierarchy(partner)
            if her_rig:
                cbox.prop_search(scene, "ssf_partner_bone", her_rig.data, "bones", text="Partner Bone")
            elif partner is not None:
                cbox.label(text=f"Her point: {partner.name}", icon='EMPTY_DATA')
        box2.operator("scene_forge.export_clip", icon='EXPORT')
