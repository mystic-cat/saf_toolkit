import os
import re

import bpy

from . import clipfix
from . import utils
from . import vco_import

TMP_PREFIX = "SSF_TMP_"


def clean_name(name_str):
    return re.sub(r'\.\d+', '', name_str)


class SSF_OT_ImportModel(bpy.types.Operator):
    """Import the selected race template (skeleton and display mesh)"""
    bl_idname = "scene_forge.import_model"
    bl_label = "Import Selected Model"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        scene = context.scene
        race = scene.ssf_selected_race
        subfolder = scene.ssf_selected_subfolder
        filename = scene.ssf_selected_model

        if race == "NONE" or filename == "NONE":
            self.report({'WARNING'}, "Please select a valid Race and Model.")
            return {'CANCELLED'}

        if filename.startswith(utils.VCO_MODEL_PREFIX):
            return import_vco(self, context, filename[len(utils.VCO_MODEL_PREFIX):])

        target_dir = os.path.join(utils.get_templates_dir(), race)
        if subfolder and subfolder != "NONE" and os.path.isdir(os.path.join(target_dir, subfolder)):
            target_dir = os.path.join(target_dir, subfolder)

        filepath = os.path.join(target_dir, filename)
        if not os.path.exists(filepath):
            self.report({'ERROR'}, f"Could not find {filepath}")
            return {'CANCELLED'}

        bpy.ops.import_scene.gltf(
            filepath=filepath,
            guess_original_bind_pose=False,
            bone_heuristic='BLENDER'
        )

        for obj in context.selected_objects:
            if obj.parent is None:
                obj[utils.RACE_KEY] = f"{race}Race"
            if obj.type == 'ARMATURE':
                obj.data.display_type = 'OCTAHEDRAL'
                obj.show_in_front = True

        self.report({'INFO'}, f"Imported {filename} successfully.")
        return {'FINISHED'}


class SSF_OT_ImportVcoBody(bpy.types.Operator):
    """Import a VCO body from your own VCO install onto a posable rig (needs Starfield Geometry Bridge)"""
    bl_idname = "scene_forge.import_vco_body"
    bl_label = "Import VCO Body"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        return import_vco(self, context, context.scene.ssf_vco_body)


def import_vco(op, context, body_key):
    """Import a VCO body (shared by the Model list and the VCO operator)."""
    prefs = utils.get_prefs(context)
    try:
        top, _rig, _meshes, info = vco_import.import_vco_body(
            context, body_key,
            vco_folder=bpy.path.abspath(prefs.vco_folder) if prefs and prefs.vco_folder else "",
            cache_root=bpy.path.abspath(prefs.cache_folder) if prefs and prefs.cache_folder else "",
            game_data=bpy.path.abspath(prefs.game_data_folder) if prefs and prefs.game_data_folder else "")
    except vco_import.ImportProblem as err:
        op.report({'ERROR'}, str(err))
        return {'CANCELLED'}
    for obj in context.view_layer.objects:
        obj.select_set(False)
    top.select_set(True)
    context.view_layer.objects.active = top
    if top.name in [o.name for o in context.scene.objects]:
        context.scene.ssf_export_target = top.name
    note = f" ({len(info['unknown_groups'])} vertex groups without a bone, see the bone report)" if info["unknown_groups"] else ""
    op.report({'INFO'}, f"Imported {info['label']} {info['version']}: {info['bones']} bones{note}")
    return {'FINISHED'}


class SSF_OT_ExportClip(bpy.types.Operator):
    """Clean the target actor's names, export its animation as a glTF clip, and make the clip ready for OSF"""
    bl_idname = "scene_forge.export_clip"
    bl_label = "Export OSF Clip"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        scene = context.scene
        target_name = scene.ssf_export_target
        if target_name == "NONE" or target_name not in scene.objects:
            self.report({'WARNING'}, "Please select a valid Target Actor from the dropdown.")
            return {'CANCELLED'}
        top_root = scene.objects[target_name]

        export_dir, problem = utils.resolve_export_dir(scene)
        if problem:
            self.report({'WARNING'}, problem)
            return {'CANCELLED'}
        if not os.path.isdir(export_dir):
            self.report({'WARNING'}, "The export folder does not exist!")
            return {'CANCELLED'}

        custom_name = scene.ssf_export_filename.strip()
        if not custom_name:
            self.report({'WARNING'}, "Please type a clip file name before exporting!")
            return {'CANCELLED'}
        if custom_name.lower().endswith(".gltf"):
            custom_name = custom_name[:-5]

        export_path = os.path.join(export_dir, f"{custom_name}.gltf")
        result = export_actor_gltf(context, top_root, export_path)
        if result:
            self.report({'ERROR'}, result)
            return {'CANCELLED'}

        try:
            report = clipfix.fix_gltf_file(export_path, keyed_names=keyed_bone_names(top_root),
                                           prefer=own_action_name(top_root), drop_prefix=TMP_PREFIX)
        except clipfix.ClipError as err:
            self.report({'ERROR'}, f"Exported, but the clip is not OSF-ready: {err}")
            return {'CANCELLED'}

        note = ""
        if report.get("physics_channels_dropped"):
            note += f" ({report['physics_channels_dropped']} unkeyed physics and face bone channels left out)"
        if report["other_animations"]:
            note += f" ({len(report['other_animations'])} other action(s) in the file; OSF plays only '{report['first_animation']}')"
        self.report({'INFO'}, f"Exported OSF clip to {export_path}{note}")
        return {'FINISHED'}


def own_action_name(top_root):
    """The clean name of the actor's armature action (what the exporter writes), or None."""
    armature = utils.find_armature_in_hierarchy(top_root)
    if armature and armature.animation_data and armature.animation_data.action:
        return clean_name(armature.animation_data.action.name)
    return None


def keyed_bone_names(top_root):
    """Bone names with keys in the actor's actions (pose bone F-curves)."""
    names = set()
    stack = [top_root]
    while stack:
        obj = stack.pop()
        stack.extend(obj.children)
        action = obj.animation_data.action if obj.animation_data else None
        if obj.type != 'ARMATURE' or not action:
            continue
        for fc in action.fcurves:
            path = fc.data_path
            if path.startswith('pose.bones["'):
                names.add(clean_name(path.split('"')[1]))
    return names


def export_actor_gltf(context, top_root, export_path):
    """Export one actor hierarchy with pristine names. Returns '' or a problem."""
    if context.active_object and context.active_object.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')

    for obj in context.view_layer.objects:
        obj.select_set(False)

    utils.prepare_and_select_hierarchy(top_root)
    armature = utils.find_armature_in_hierarchy(top_root)

    hierarchy_objs = set()

    def collect(obj):
        hierarchy_objs.add(obj)
        for child in obj.children:
            collect(child)
    collect(top_root)

    renamed_others = []
    hierarchy_renamed = []
    export_result = {'CANCELLED'}

    try:
        # Move every other name out of the way so the target can take its clean names.
        for obj in bpy.data.objects:
            if obj not in hierarchy_objs:
                try:
                    renamed_others.append((obj, obj.name))
                    obj.name = TMP_PREFIX + obj.name
                except Exception:
                    pass
                if obj.data and not obj.data.name.startswith(TMP_PREFIX):
                    try:
                        renamed_others.append((obj.data, obj.data.name))
                        obj.data.name = TMP_PREFIX + obj.data.name
                    except Exception:
                        pass

        hierarchy_actions = set()
        for obj in hierarchy_objs:
            if obj.animation_data and obj.animation_data.action:
                hierarchy_actions.add(obj.animation_data.action)

        for act in bpy.data.actions:
            if act not in hierarchy_actions:
                try:
                    renamed_others.append((act, act.name))
                    act.name = TMP_PREFIX + act.name
                except Exception:
                    pass

        def apply_clean(item, force_root=False):
            if item and hasattr(item, 'name'):
                old_name = item.name
                new_name = "Root" if force_root else clean_name(old_name)
                if old_name != new_name:
                    hierarchy_renamed.append((item, old_name))
                    try:
                        item.name = new_name
                    except Exception:
                        pass

        for obj in hierarchy_objs:
            apply_clean(obj, force_root=(obj == top_root))
            apply_clean(obj.data)
            if obj.type == 'ARMATURE':
                for bone in obj.data.bones:
                    apply_clean(bone)
            if obj.animation_data and obj.animation_data.action:
                apply_clean(obj.animation_data.action)

        context.view_layer.objects.active = armature if armature else top_root
        context.view_layer.update()

        export_result = bpy.ops.export_scene.gltf(
            filepath=export_path,
            export_format='GLTF_EMBEDDED',
            use_selection=True,
            export_yup=True,
            export_apply=False,
            export_texcoords=False,
            export_normals=False,
            export_tangents=False,
            export_colors=False,
            export_materials='NONE',
            export_morph=False,
            export_skins=False,
            export_animations=True,
            export_animation_mode='ACTIONS',
            export_force_sampling=True,
            export_reset_pose_bones=True,
            export_optimize_animation_size=False,
            export_nla_strips=False
        )
    finally:
        for item, old_name in reversed(hierarchy_renamed):
            try:
                item.name = old_name
            except Exception:
                pass
        for item, old_name in reversed(renamed_others):
            try:
                item.name = old_name
            except Exception:
                pass

    if 'FINISHED' not in export_result:
        return "Blender's glTF exporter failed internally."
    if not os.path.exists(export_path):
        return f"Blender claimed it exported, but no file was found at {export_path}"
    return ""


class SSF_OT_OpenExportFolder(bpy.types.Operator):
    """Open the folder the clip will be saved to"""
    bl_idname = "scene_forge.open_export_folder"
    bl_label = "Open Export Folder"

    def execute(self, context):
        export_dir, problem = utils.resolve_export_dir(context.scene)
        if problem:
            self.report({'WARNING'}, problem)
            return {'CANCELLED'}
        if os.path.isdir(export_dir):
            bpy.ops.wm.path_open(filepath=export_dir)
        else:
            self.report({'WARNING'}, "The target directory does not exist yet.")
        return {'FINISHED'}
