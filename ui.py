import bpy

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

        vbox = layout.box()
        vbox.label(text="VCO Body (read from your VCO install)", icon='ARMATURE_DATA')
        vbox.prop(scene, "ssf_vco_body", text="Body")
        vbox.operator("scene_forge.import_vco_body", icon='OUTLINER_OB_ARMATURE')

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
        box2.prop(scene, "ssf_custom_export_path", text="Export Path")
        box2.prop(scene, "ssf_export_filename", text="File Name")
        box2.operator("scene_forge.export_clip", icon='EXPORT')
