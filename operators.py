import json
import math
import os
import re

import bpy
import mathutils

from . import clipfix
from . import contact
from . import folders
from . import ikrig
from . import props_bl
from . import ik_bl
from . import markers
from . import sets_bl
from . import cues_bl
from . import scene_bl
from . import rigswitch
from . import utils
from . import vco_import
from . import xenoparts_bl

TMP_PREFIX = clipfix.TMP_PREFIXES[0]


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

        tops = import_template(context, race, subfolder, filename)
        if tops is None:
            self.report({'ERROR'}, f"Could not find {template_path(race, subfolder, filename)}")
            return {'CANCELLED'}
        if tops and tops[0].name in context.scene.objects:
            scene.ssf_export_target = tops[0].name      # 2.5.82 (review): as a VCO import does
        from . import xenoparts_bl
        xenoparts_bl.skin_after_import(context, tops)      # the creature's own skin, when its picture is on this PC
        xenoparts_bl.attach_after_import(context, tops)    # auto-attach Male/Female placement if selected
        self.report({'INFO'}, f"Imported {filename} as {', '.join(t.name for t in tops)}; it is the Target now.")
        return {'FINISHED'}


def template_path(race, subfolder, filename):
    return utils.find_template(race, subfolder, filename)


def own_model_files(source):
    """The model file and the data files it names next to it (a .gltf's .bin and pictures)."""
    import json
    files = [source]
    if source.lower().endswith(".gltf"):
        with open(source, encoding="utf-8") as fh:
            data = json.load(fh)
        for entry in list(data.get("buffers", [])) + list(data.get("images", [])):
            uri = entry.get("uri", "") if isinstance(entry, dict) else ""
            if not uri or uri.startswith("data:"):
                continue
            from urllib.parse import unquote
            uri = unquote(uri)
            if os.path.isabs(uri) or ".." in uri.replace("\\", "/").split("/"):
                raise ValueError(f"{os.path.basename(source)} names a file outside its own folder ({uri})")
            path = os.path.join(os.path.dirname(source), uri)
            if not os.path.isfile(path):
                raise ValueError(f"{os.path.basename(source)} needs {uri}, which is not next to it")
            files.append(path)
    return files


def add_own_model(source, race, subfolder, root=None):
    """Copy a model into your own models folder under Race/Variant. Returns the new path."""
    import shutil
    if not source.lower().endswith((".gltf", ".glb")):
        raise ValueError("Pick a .gltf or .glb file")
    files = own_model_files(source)
    root = root or utils.get_user_templates_dir()
    target = os.path.join(root, race, subfolder) if subfolder and subfolder != "NONE" else os.path.join(root, race)
    name = os.path.basename(source)
    bundled = os.path.join(utils.get_templates_dir(), race)
    if subfolder and subfolder != "NONE" and os.path.isdir(os.path.join(bundled, subfolder)):
        bundled = os.path.join(bundled, subfolder)
    if os.path.isdir(bundled) and name.lower() in {f.lower() for f in os.listdir(bundled)}:
        raise ValueError(f"the add-on already has a model named {name} here; rename your file first")
    os.makedirs(target, exist_ok=True)
    base = os.path.dirname(source)
    for path in files:
        dest = os.path.join(target, os.path.relpath(path, base))
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        if os.path.normcase(os.path.abspath(dest)) != os.path.normcase(os.path.abspath(path)):
            shutil.copy2(path, dest)
    return os.path.join(target, os.path.basename(source))


class SSF_OT_AddOwnModel(bpy.types.Operator):
    """Add a model of your own (a .gltf or .glb on the game's skeleton) to the Model list, under the Race and Variant picked above. It is copied to a folder on your machine and stays there when the add-on is updated"""
    bl_idname = "scene_forge.add_own_model"
    bl_label = "Add Your Own Model"
    bl_options = {'REGISTER'}

    filepath: bpy.props.StringProperty(subtype='FILE_PATH')
    filter_glob: bpy.props.StringProperty(default="*.gltf;*.glb", options={'HIDDEN'})

    def invoke(self, context, _event):
        if context.scene.ssf_selected_race in ("", "NONE"):
            self.report({'WARNING'}, "Pick a Race first.")
            return {'CANCELLED'}
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        scene = context.scene
        race, subfolder = scene.ssf_selected_race, scene.ssf_selected_subfolder
        if race in ("", "NONE"):
            self.report({'WARNING'}, "Pick a Race first.")
            return {'CANCELLED'}
        if not utils.race_has_subfolders(race):
            subfolder = ""
        source = bpy.path.abspath(self.filepath)
        if not os.path.isfile(source):
            self.report({'ERROR'}, "Pick a .gltf or .glb file.")
            return {'CANCELLED'}
        root = utils.get_user_templates_dir()
        had = os.path.isfile(os.path.join(root, race, subfolder, os.path.basename(source)) if subfolder
                             else os.path.join(root, race, os.path.basename(source)))
        try:
            path = add_own_model(source, race, subfolder)
        except (OSError, ValueError) as err:
            self.report({'ERROR'}, f"Not added: {err}")
            return {'CANCELLED'}
        try:
            scene.ssf_selected_model = os.path.basename(path)
        except TypeError:
            pass
        where = f"{race}, {subfolder}" if subfolder else race
        self.report({'INFO'}, f"{'Replaced your earlier' if had else 'Added'} {os.path.basename(path)} under {where}. It is in the Model list now; "
                              f"the copy is in {os.path.dirname(path)}")
        return {'FINISHED'}


def import_template(context, race, subfolder, filename):
    """Import a race template (skeleton and display mesh), stamped and named. Returns its top
    objects, or None when the file is not there. Shared by Import Selected Model and the Pack Browser."""
    filepath = template_path(race, subfolder, filename)
    if not os.path.exists(filepath):
        return None
    if context.active_object and context.active_object.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(
        filepath=filepath,
        guess_original_bind_pose=False,
        bone_heuristic='BLENDER'
    )
    xenoparts_bl.stamp_materials(filepath, [o for o in bpy.data.objects if o not in before])
    tops = []
    for obj in [o for o in bpy.data.objects if o not in before]:
        if obj.parent is None:
            obj[utils.RACE_KEY] = f"{race}Race"
            obj[utils.MODEL_KEY] = os.path.splitext(os.path.basename(filename))[0]
            tops.append(obj)
        if obj.type == 'ARMATURE':
            obj.data.display_type = 'OCTAHEDRAL'
            obj.show_in_front = True
    for top in tops:
        utils.name_actor(top)
    return tops


class SSF_OT_ImportVcoBody(bpy.types.Operator):
    """Import a VCO body from your own VCO install onto a posable rig (needs Starfield Geometry Bridge)"""
    bl_idname = "scene_forge.import_vco_body"
    bl_label = "Import VCO Body"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        return import_vco(self, context, context.scene.ssf_vco_body)


class SSF_OT_NameFromRace(bpy.types.Operator):
    """Name the Target from its race or species (Xenogrub, Heatleech, HumanFemale VCO; a second one 'Xenogrub 2'), and its armature '<name> Rig'. Clips are the same as before: the export still writes the names the import gave"""
    bl_idname = "scene_forge.name_from_race"
    bl_label = "Name from Race"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        scene = context.scene
        top = scene.objects.get(scene.ssf_export_target or "")
        if top is None:
            self.report({'WARNING'}, "Pick the actor as the Target first.")
            return {'CANCELLED'}
        old = top.name
        new = utils.name_actor(top)
        if not new:
            self.report({'WARNING'}, f"{old} has no race stamp from an import; rename it by hand.")
            return {'CANCELLED'}
        scene.ssf_export_target = new   # the Target list is built from names
        self.report({'INFO'}, f"{old} is now {new}; its clips export as before.")
        return {'FINISHED'}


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


class SSF_OT_PickPath(bpy.types.Operator):
    """Pick a file or folder, starting where that kind was last used"""
    bl_idname = "scene_forge.pick_path"
    bl_label = "Pick"
    bl_options = {'REGISTER', 'UNDO'}

    kind: bpy.props.EnumProperty(
        items=(('pack', "Pack file", "The pack's .osf.json"),
               ('clips', "Export folder", "The folder clips are exported to"),
               ('sources', "Source folder", "The folder each set's .blend is kept in"),
               ('library', "Pose library", "The folder saved poses are kept in (every .blend file lists them)")),
        options={'HIDDEN'})
    filepath: bpy.props.StringProperty(subtype='FILE_PATH', options={'SKIP_SAVE'})
    directory: bpy.props.StringProperty(subtype='DIR_PATH', options={'SKIP_SAVE'})
    filter_glob: bpy.props.StringProperty(default="*.json", options={'HIDDEN'})
    filter_folder: bpy.props.BoolProperty(default=True, options={'HIDDEN'})

    def invoke(self, context, event):
        if self.kind == 'pack':
            current = context.scene.ssf_scene.pack_path.strip()
            self.filter_glob = "*.json"
            self.filepath = (bpy.path.abspath(current) if current and os.path.isfile(bpy.path.abspath(current))
                             else folders.start_path("pack"))
        else:
            self.filter_glob = ""
            self.filepath = folders.start_path(self.kind)
            if self.kind == 'library' and not folders.folder_for("library"):
                from . import poselib
                folder = poselib.default_folder()
                os.makedirs(folder, exist_ok=True)
                self.filepath = folder + os.sep
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        if self.kind == 'pack':
            path = bpy.path.abspath(self.filepath)
            if not os.path.isfile(path) or not path.lower().endswith(".osf.json"):
                # 2.5.82 (review): any other .json (the tool's own note file) is not a pack OSF loads
                self.report({'WARNING'}, "Pick the pack's .osf.json file (its name ends in .osf.json).")
                return {'CANCELLED'}
            context.scene.ssf_scene.pack_path = path
        else:
            path = bpy.path.abspath(self.directory or os.path.dirname(self.filepath))
            if not os.path.isdir(path):
                self.report({'WARNING'}, "Pick a folder.")
                return {'CANCELLED'}
            if self.kind == 'sources':
                context.scene.ssf_source_folder = path
            elif self.kind == 'library':
                pass   # remembered below; the pose list reads it from there
            else:
                context.scene.ssf_custom_export_path = path
        folders.remember(self.kind, path)
        return {'FINISHED'}


class SSF_OT_SwitchRigToVco(bpy.types.Operator):
    """Put a VCO body in place of the Target (an SFF Body actor), carry its animation over, and save the result as a new .blend (the file you have open is not overwritten). Save this file first"""
    bl_idname = "scene_forge.switch_rig_to_vco"
    bl_label = "Switch Rig to VCO"
    bl_options = {'REGISTER'}

    filepath: bpy.props.StringProperty(subtype='FILE_PATH', options={'SKIP_SAVE'})
    filter_glob: bpy.props.StringProperty(default="*.blend", options={'HIDDEN'})
    check_existing: bpy.props.BoolProperty(default=True, options={'HIDDEN'})
    body: bpy.props.EnumProperty(
        name="Body",
        items=[('VCO_F', "VCO Female", "For a female actor"),
               ('VCO_M', "VCO Male", "For a male actor"),
               ('VCO_M_ERECT', "VCO Male (erect)", "For a male actor (same skeleton as VCO Male)")],
        default='VCO_F')

    @staticmethod
    def subject(context):
        """The actor to switch: the Target (2.5.84, review 38; it was whatever was selected)."""
        scene = context.scene
        top = scene.objects.get(getattr(scene, "ssf_export_target", "") or "")
        if top is None or utils.find_armature_in_hierarchy(top) is None:
            return None
        return top

    @classmethod
    def poll(cls, context):
        if cls.subject(context) is None:
            cls.poll_message_set("Pick the actor to switch as the Target first (an actor with a rig)")
            return False
        return True

    def invoke(self, context, event):
        if bpy.data.is_dirty or not bpy.data.filepath:
            # Review 11: a switch that fails halfway is undone with File > Revert, which loses unsaved work.
            self.report({'ERROR'}, "Save this file first (Ctrl S), then Switch Rig. The switch changes a lot, and "
                                   "the way back if it fails is File > Revert, which would lose unsaved work")
            return {'CANCELLED'}
        if bpy.data.filepath:
            stem = os.path.splitext(os.path.basename(bpy.data.filepath))[0]
            self.filepath = os.path.join(os.path.dirname(bpy.data.filepath), stem + "_VCO.blend")
        else:
            self.filepath = folders.start_path("blend", "untitled_VCO.blend")
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def draw(self, context):
        self.layout.prop(self, "body")
        self.layout.label(text="Saves as a new file; this one is not changed on disk.", icon='INFO')

    def execute(self, context):
        path = bpy.path.abspath(self.filepath)
        if not path.lower().endswith(".blend"):
            path += ".blend"
        if bpy.data.filepath and os.path.normcase(os.path.abspath(path)) == os.path.normcase(os.path.abspath(bpy.data.filepath)):
            self.report({'ERROR'}, "Pick a different name or folder: this would overwrite the file you have open.")
            return {'CANCELLED'}
        folders.remember("blend", path)
        old_top = self.subject(context)
        if old_top is None:
            self.report({'ERROR'}, "Pick the actor to switch as the Target first (an actor with a rig).")
            return {'CANCELLED'}
        old_rig = utils.find_armature_in_hierarchy(old_top)
        if "ssf_body" in old_top:
            self.report({'ERROR'}, f"{old_top.name} is already a VCO body.")
            return {'CANCELLED'}
        picked_note = ""
        if not rigswitch.is_human_rig(old_rig):
            # The Target is a creature: switch the one human actor in the scene, or ask.
            humans = rigswitch.human_actors(context.scene, utils.find_armature_in_hierarchy)
            if len(humans) != 1:
                self.report({'ERROR'}, f"{old_top.name} is not a human actor. Make the human actor the Target"
                            + (f" (found {len(humans)})." if humans else "; none found in this scene."))
                return {'CANCELLED'}
            picked_note = f" (the Target was {old_top.name}, a creature; switched the human actor {humans[0].name})"
            old_top = humans[0]
            old_rig = utils.find_armature_in_hierarchy(old_top)
        stop = ik_bl.blocked(old_rig, "switch the rig")
        if stop:
            self.report({'ERROR'}, stop)
            return {'CANCELLED'}
        actions = rigswitch.actions_of(old_rig)
        if not actions:
            self.report({'ERROR'}, f"{old_rig.name} has no animation to carry over.")
            return {'CANCELLED'}
        if context.active_object and context.active_object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        prefs = utils.get_prefs(context)
        try:
            new_top, new_rig, _meshes, info = vco_import.import_vco_body(
                context, self.body,
                vco_folder=bpy.path.abspath(prefs.vco_folder) if prefs and prefs.vco_folder else "",
                cache_root=bpy.path.abspath(prefs.cache_folder) if prefs and prefs.cache_folder else "",
                game_data=bpy.path.abspath(prefs.game_data_folder) if prefs and prefs.game_data_folder else "")
        except vco_import.ImportProblem as err:
            self.report({'ERROR'}, str(err))
            return {'CANCELLED'}
        try:
            summary = rigswitch.switch(context, old_top, old_rig, new_top, new_rig, actions)
        except Exception as err:  # the file on disk is untouched; say how to get back
            self.report({'ERROR'}, f"Switch failed, nothing saved ({err}). Use File > Revert to put this file back as it was saved.")
            return {'CANCELLED'}
        bpy.ops.wm.save_as_mainfile(filepath=path, check_existing=False)
        m = summary["check"]
        msg = (f"Switched to {info['label']} {info['version']}{picked_note}: {summary['actions']} animation(s), "
               f"{summary['bones']} bones; largest difference {m['max_degrees']:.3f} degrees. "
               f"Saved as {path}. Old actor kept, hidden, in '{rigswitch.OLD_COLLECTION}'.")
        if summary["left"]:
            msg += " Not on the VCO rig, not carried: " + ", ".join(summary["left"])
        if summary["notes"]:
            msg += " " + " ".join(summary["notes"])
        self.report({'INFO'}, msg)
        return {'FINISHED'}


class SSF_OT_SetActorSize(bpy.types.Operator):
    """Show the Target actor at its in-game size: scale its top object evenly about where it stands"""
    bl_idname = "scene_forge.set_actor_size"
    bl_label = "Set Size"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        scene = context.scene
        name = scene.ssf_export_target
        if name == "NONE" or name not in scene.objects:
            self.report({'WARNING'}, "Pick the actor as the Target first.")
            return {'CANCELLED'}
        top = scene.objects[name]
        size = round(utils.stage_size(scene), 4)
        if top.animation_data and top.animation_data.action and any(
                fc.data_path == "scale" for fc in top.animation_data.action.fcurves):
            self.report({'WARNING'}, f"{top.name} has scale keys; remove them first so the size holds.")
            return {'CANCELLED'}
        utils.set_actor_size(top, size)
        self.report({'INFO'}, f"{top.name} shown at size {size:.2f}. Pose and export at this size; "
                              f"the game must show this actor at {size:.2f} for the clip to line up.")
        return {'FINISHED'}


class SSF_OT_ExportClip(utils.OverwriteAsk, bpy.types.Operator):
    """Clean the target actor's names, export its animation as a glTF clip, and make the clip ready for OSF"""
    bl_idname = "scene_forge.export_clip"
    bl_label = "Export OSF Clip"
    bl_options = {'REGISTER', 'UNDO'}

    def planned_paths(self, context):
        scene = context.scene
        top = scene.objects.get(scene.ssf_export_target or "")
        folder, problem = utils.resolve_export_dir(scene)
        if top is None or problem:
            return []
        stem, problem = sets_bl.export_stem(context, top)
        return [] if problem else [os.path.join(folder, f"{stem}.gltf")]

    def execute(self, context):
        from . import playset
        playset.stop(context)  # export the animation that was on before Play Set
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
        custom_name, problem = sets_bl.export_stem(context, top_root)
        if problem:
            self.report({'WARNING'}, problem)
            return {'CANCELLED'}
        folders.remember("clips", export_dir)
        try:
            # 2.5.61: a size set's clip is written at that size, whatever the view shows
            from . import clipsets, sizesets_bl
            with sizesets_bl.held_size(context, clipsets.parse(own_action_name(top_root) or "").set) as held:
                export_path, note = write_clip(context, top_root, export_dir, custom_name)
            if held.note:
                note += f" ({held.note})"
        except ClipNotReady as err:
            self.report({'ERROR'}, str(err))
            return {'CANCELLED'}
        except (OSError, RuntimeError) as err:   # 2.5.82 (review): a locked clip, a read-only folder, the glTF add-on off
            self.report({'ERROR'}, f"Not exported: {err}. Check the clip is not open elsewhere, {export_dir} can be "
                                   "written, and Blender's glTF 2.0 add-on is on (Preferences > Add-ons)")
            return {'CANCELLED'}
        self.report({'INFO'}, f"Exported OSF clip to {export_path}{note}")
        return {'FINISHED'}


class view_kept:
    """2.5.83 (review): the export works in Object mode with only the actor selected; afterwards the
    mode, the active object and the selection are as he had them (Pose mode on his rig, his bones)."""

    def __init__(self, context):
        self.context = context

    def __enter__(self):
        c = self.context
        self.active = c.view_layer.objects.active
        self.mode = self.active.mode if self.active is not None else 'OBJECT'
        self.selected = [o for o in c.view_layer.objects if o.select_get()]
        return self

    def __exit__(self, *_exc):
        c = self.context
        try:
            if c.view_layer.objects.active is not None and c.view_layer.objects.active.mode != 'OBJECT':
                bpy.ops.object.mode_set(mode='OBJECT')
            for o in c.view_layer.objects:
                o.select_set(o in self.selected)
            if self.active is not None and self.active.name in c.view_layer.objects:
                c.view_layer.objects.active = self.active
                if self.mode != 'OBJECT' and not self.active.hide_get():
                    bpy.ops.object.mode_set(mode=self.mode)
        except (RuntimeError, ReferenceError, TypeError):
            pass        # the clip is written; a view that cannot be put back is not worth an error
        return False


def write_clip(context, top_root, export_dir, stem):
    """Write the actor's current action as <export_dir>/<stem>.gltf, OSF-ready.
    Returns (path, note for the message); raises ClipNotReady."""
    with view_kept(context):
        return _write_clip(context, top_root, export_dir, stem)


def _write_clip(context, top_root, export_dir, stem):
    if utils.actor_size(top_root) is None:
        raise ClipNotReady(f"{top_root.name} is not evenly scaled; use Set Size.")
    export_path = os.path.join(export_dir, f"{stem}.gltf")
    armature = utils.find_armature_in_hierarchy(top_root)
    own = _action_of(armature)
    from . import packimport_bl
    if packimport_bl.is_pack_clip(_action_of(armature)):
        # 2.5.80: a clip brought in from a pack is listed by scenes as the pack's own file
        act = _action_of(armature)
        raise ClipNotReady(f"{top_root.name}'s animation '{act.name}' is the pack's own clip "
                           f"({act[packimport_bl.PACK_CLIP]}): not written again, scenes list the original. "
                           "To change it and export your own, use Make It My Own Animation (SF Export)")
    trimmed = ikrig.trim_helpers(_action_of(armature))   # 2.5.72: the clip is as long as the keys he sees
    from . import track_bl
    if track_bl.sync(context.scene):   # 2.5.47: links on only in their own animation
        context.view_layer.update()
    # A clip that fails the fix or the check is never left in the folder: the clip there
    # before (if any) is put back, so a bad file cannot reach a pack unnoticed.
    kept = export_path + ".ssf_prev"
    had = os.path.exists(export_path)
    if had:
        os.replace(export_path, kept)
    done = False
    baked = None
    try:
        # 2.5.53: the prop swap per part waits while the rig is renamed and its animation baked
        with props_bl.parts_held(), ikrig.baked_for_export(context, armature, TMP_PREFIX) as baked:
            result = export_actor_gltf(context, top_root, export_path)
        if result:
            raise ClipNotReady(result)
        try:
            note = finish_clip(context, top_root, export_path)
        except ClipNotReady as err:
            raise ClipNotReady(f"{os.path.basename(export_path)} failed the clip check and was not written "
                               f"({'the clip from before is kept' if had else 'no file left'}): {err}")
        # 2.5.112: a keyed xeno part or cover rides in the creature's own clip, under the bone it hangs from
        from . import xenoclip
        try:
            act_now = _action_of(armature)
            first = act_now.frame_range[0] if act_now is not None else context.scene.frame_start
            note += xenoparts_bl.add_to_clip(context, top_root, export_path, first,
                                             context.scene.render.fps / context.scene.render.fps_base)
        except xenoclip.XenoClipError as err:
            raise ClipNotReady(f"{os.path.basename(export_path)} was not written "
                               f"({'the clip from before is kept' if had else 'no file left'}): the xeno part: {err}")
        done = True
    finally:
        settle_error = None
        if baked is not None:
            try:
                baked.settle(done)    # 2.5.50: a clip not written takes back the handle keys
            except Exception as err:  # 2.5.51: the file clean-up below still runs
                settle_error = err
        if done:
            if had:
                os.remove(kept)
        else:
            if os.path.exists(export_path):
                os.remove(export_path)
            if had:
                os.replace(kept, export_path)
        if settle_error is not None and done:   # else the clip's own error is the one he sees
            raise settle_error
    if trimmed:
        note += f" (removed {trimmed} hidden IK helper key(s) past the keys you can see)"
    utils.note_written(own, export_path)
    return export_path, note + baked.note


def _action_of(armature):
    return armature.animation_data.action if armature is not None and armature.animation_data else None


SET_HELD = {}   # 2.5.58: actor top name -> physics bones every part of the set being written keeps


class ClipNotReady(Exception):
    """A written clip failed the fix, the contact pivot or the final check."""


def young_follows_here(context, top_root):
    """True when this actor is the young her TF_Nipple link follows and the Scene Builder has Young
    follows chest ticked on this clip's part (2.5.60)."""
    from . import clipsets, morphfollow_bl, scene_bl
    sd = getattr(context.scene, "ssf_scene", None)
    parts = scene_bl.young_parts(sd) if sd is not None else []
    if not parts:
        return False
    part = clipsets.parse(own_action_name(top_root) or "").part
    if {"start": "in", "loop": "loop", "end": "out"}.get(part) not in parts:
        return False
    link = morphfollow_bl.young_link(context.scene, morphfollow_bl.her_rig(context))
    return link is not None and link[0] is utils.find_armature_in_hierarchy(top_root)


def finish_clip(context, top_root, export_path):
    """Every clip writer ends here: clip fix, contact pivot if on, then a check of the file.

    Returns the note for the export message; raises ClipNotReady naming what failed.
    """
    scene = context.scene
    size = utils.actor_size(top_root)
    if size is None:
        raise ClipNotReady(f"{top_root.name} is not evenly scaled; use Set Size")
    sized = abs(size - 1.0) > 1e-4
    keep_physics = bool(getattr(scene, "ssf_clip_keep_physics", False))
    out = left_out_bones(top_root, keep_physics)
    # 2.5.46: a physics bone a Bone Track link moves (her nipple pulled by the grub's mouth) is
    # kept in the clip on its own, with its TF_ parents; the other physics bones stay out.
    held = {clean_name(n) for n in ikrig.linked_physics(utils.find_armature_in_hierarchy(top_root))}
    # 2.5.58: Save/Export Set gives every part of one actor the same physics bones (see sets_bl.same_joints)
    held |= SET_HELD.get(top_root.name, set())
    out["physics"] -= held
    try:
        report = clipfix.fix_gltf_file(export_path, keyed_names=keyed_bone_names(top_root),
                                       prefer=own_action_name(top_root), drop_prefix=clipfix.TMP_PREFIXES,
                                       strip_scale=sized, drop_node_prefixes=clipfix.CONTROL_PREFIXES + (
                                           () if keep_physics else (clipfix.PHYSICS_PREFIX,) + clipfix.GAME_DRIVEN_NODES),
                                       leave_out=set().union(*out.values()), keep_nodes=held)
    except clipfix.ClipError as err:
        raise ClipNotReady(str(err))
    note = ""
    if scene.ssf_contact_pivot:
        try:
            if contact_actor_of(context, top_root):
                note += contact_pivot(context, top_root, export_path)
            else:
                note += f" (not re-rooted: {top_root.name} is the anchor; the contact point is on the other actor)"
        except (contact.ContactError, ValueError) as err:
            raise ClipNotReady(f"the contact-point pivot failed: {err}")
    if young_follows_here(context, top_root):
        # 2.5.60: MARS moves the young's top bone (COM) with her nipple's morph shift; OSF gives it a
        # slot only when the clip keys it. The leech's clips did not key COM.
        with open(export_path, "r", encoding="utf-8") as fh:
            gltf = json.load(fh)
        bone = contact.top_bone(gltf)
        got = contact.hold_keys(gltf, [bone]) if bone else []
        if got:
            with open(export_path, "w", encoding="utf-8") as fh:
                json.dump(gltf, fh)
            note += f" ({', '.join(got)} keyed at rest so the young can follow her chest in game)"
    problems, warnings = clipfix.check_file(export_path, allow_physics=keep_physics, linked_physics=held)
    if problems:
        raise ClipNotReady("; ".join(problems))
    gone = [n for n in report.get("dropped_nodes", []) if not n.startswith(clipfix.CONTROL_PREFIXES)]
    if gone:
        note += f" ({len(gone)} physics and twist bones left out of the clip so the game moves them)"
    if report.get("left_out_channels"):
        parts = [f"{len(out[k])} {label}" for k, label in (("helper", "helper"), ("face", "still face")) if out[k]]
        if parts:
            note += f" (left unanimated: {', '.join(parts)} bones)"
    if sized:
        note += f" (posed at size {size:.2f}: it lines up when the game shows this actor at {size:.2f})"
    if report.get("physics_channels_dropped"):
        note += f" ({report['physics_channels_dropped']} unkeyed physics and face bone channels left out)"
    if report["other_animations"]:
        note += f" ({len(report['other_animations'])} other action(s) in the file; OSF plays only '{report['first_animation']}')"
    for warning in warnings:
        note += f" ({warning})"
    note += clip_cues(context, top_root, export_path)
    scene[scene_bl.LAST_EXPORT_KEY] = export_path
    return note


def clip_cues(context, top_root, export_path):
    """The cue list from the timeline markers, timed on the written clip's own keys."""
    with open(export_path, "r", encoding="utf-8") as fh:
        gltf = json.load(fh)
    first, last = contact.time_range(gltf)
    armature = utils.find_armature_in_hierarchy(top_root)
    action = armature.animation_data.action if armature and armature.animation_data else None
    return cues_bl.export_cues(context, top_root, export_path, action, first, last)


def top_of(obj):
    while obj.parent:
        obj = obj.parent
    return obj


def at_frame(context, frame, fn):
    """Evaluate fn() with the scene on a frame, then put the scene's frame back."""
    scene = context.scene
    keep = (scene.frame_current, scene.frame_subframe)
    scene.frame_set(frame)
    try:
        return fn()
    finally:
        scene.frame_set(keep[0], subframe=keep[1])


def bone_head_world(context, armature, bone, frame):
    """World position of a pose bone's head at a frame."""
    return at_frame(context, frame, lambda: (armature.matrix_world @ armature.pose.bones[bone].head).copy())


def actor_yaw(top):
    """The actor's turn about world Z. Templates' top objects carry a -90 degree X base turn;
    the X axis is unchanged by it, so the yaw is read from where X points."""
    x_axis = top.matrix_world.to_3x3() @ mathutils.Vector((1.0, 0.0, 0.0))
    return math.atan2(x_axis.y, x_axis.x)


def in_actor_frame(top, point):
    """A world point in the actor's upright frame: origin at the top object, +Z up, turned by its yaw."""
    yaw = actor_yaw(top)
    d = point - top.matrix_world.translation
    c, s = math.cos(-yaw), math.sin(-yaw)
    return mathutils.Vector((c * d.x - s * d.y, s * d.x + c * d.y, d.z))


def partner_point(context, frame):
    """Her point in world space on the frame, or None when the offset comes from the creature.

    Partner an armature (or her top object): Partner Bone's head, None if blank.
    Partner an empty with no rig under it (e.g. her L_Nipple marker): the empty itself.
    """
    scene = context.scene
    partner = scene.ssf_partner
    her_rig = partner if partner.type == 'ARMATURE' else utils.find_armature_in_hierarchy(partner)
    if her_rig is None:
        # Evaluated: a marker rides her skin (a vertex parent), which only the evaluated scene knows.
        return at_frame(context, frame, lambda: partner.evaluated_get(
            context.evaluated_depsgraph_get()).matrix_world.translation.copy())
    if not scene.ssf_partner_bone:
        return None
    if scene.ssf_partner_bone not in her_rig.pose.bones:
        raise ValueError(f"partner bone '{scene.ssf_partner_bone}' is not in {her_rig.name}")
    return bone_head_world(context, her_rig, scene.ssf_partner_bone, frame)


def role_offset(context, top_root, armature, bone, frame):
    """The creature role's OSF offset so its re-rooted origin lands on her point.

    Measured in her upright actor frame (her origin = the scene anchor): x/y/z in metres,
    heading in degrees (the creature's turn relative to her). None without a partner.
    """
    partner = context.scene.ssf_partner
    if partner is None:
        return None
    her_top = top_of(partner)
    # 2.5.45: an explicit choice (before, it hung on which object was in Partner): "Where I
    # posed it" keeps the distance he animated; "On her point" snaps onto the marker or bone.
    lands = getattr(context.scene, "ssf_contact_lands", 'POSED')
    point = partner_point(context, frame) if lands == 'ON_POINT' else None
    if point is None:
        point = contact_point_world(context, armature, (bone,) if isinstance(bone, str) else bone, frame)
    local = in_actor_frame(her_top, point)
    heading = math.degrees(actor_yaw(top_root) - actor_yaw(her_top))
    heading = (heading + 180.0) % 360.0 - 180.0
    return {"x": round(local.x, 4), "y": round(local.y, 4), "z": round(local.z, 4), "heading": round(heading, 2)}


MOUTH_PAIR = ("L_Mouth1", "R_Mouth1")


def contact_bones(scene, armature):
    """The bones whose heads make the contact point on this rig: the Contact Bone (and the second
    bone when set: the point is halfway between). With none picked, a rig with both mouth bones
    (the Xenogrub, his pick 12-16) defaults to halfway between L_Mouth1 and R_Mouth1. Empty when
    this rig does not carry the point."""
    picked = tuple(b for b in (scene.ssf_contact_bone, getattr(scene, "ssf_contact_bone2", "")) if b)
    if armature is None:
        return ()
    bones = armature.pose.bones
    if picked:
        return picked if all(b in bones for b in picked) else ()
    return MOUTH_PAIR if all(b in bones for b in MOUTH_PAIR) else ()


def contact_point_world(context, armature, bones, frame):
    heads = [bone_head_world(context, armature, b, frame) for b in bones]
    return sum(heads, mathutils.Vector()) / len(heads)


def contact_actor_of(context, top_root):
    """True when this actor's clip is the one re-rooted at the Contact Bone (2.5.42).

    The pivot is set once for the scene but only one actor carries the contact point (the grub's
    mouth); the other (her, the Partner's actor) is the anchor and is written as it is. Before
    2.5.42 Save/Export Set re-rooted every actor's clip and failed hers. An actor that is the
    Partner's is the anchor; an actor whose rig has the bone carries it; when no actor in the
    scene has the bone, the pick is wrong and the clip fails as before."""
    scene = context.scene
    partner = scene.ssf_partner
    if partner is not None and top_of(partner) is top_of(top_root):
        return False
    if contact_bones(scene, utils.find_armature_in_hierarchy(top_root)):
        return True
    others = [o for o in scene.objects if o.parent is None and o is not top_of(top_root)]
    for other in others:
        if contact_bones(scene, utils.find_armature_in_hierarchy(other)):
            return False
    raise ValueError(f"pick a Contact Bone of {top_root.name}'s rig")


SEAT_TOLERANCE_M = 0.01


def set_seat(context, armature, bones, action):
    """(frame, note) for a Start or End of a set with a Loop for the same actor: the frame where it
    meets the Loop (Start: its last frame, End: its first), and a note saying how far the contact
    point there is from the Loop's (its Contact Frame, or its first frame when held every frame).
    None for a Loop, a whole clip, or a set with no Loop."""
    from . import clipsets
    if action is None:
        return None
    p = clipsets.parse(action.name)
    if not p.set or p.part not in ("start", "end"):
        return None
    loop = next((a for a in bpy.data.actions if a is not action and not a.name.startswith(TMP_PREFIX)
                 and (lambda q: q.set == p.set and q.number == p.number and q.part == "loop"
                      and q.actor == p.actor)(clipsets.parse(a.name))), None)
    if loop is None:
        return None
    a0, a1 = int(round(action.frame_range[0])), int(round(action.frame_range[1]))
    frame = a1 if p.part == "start" else a0
    lhold, lframe = contact_settings(context.scene, loop)
    l0, l1 = int(round(loop.frame_range[0])), int(round(loop.frame_range[1]))
    seat_frame = lframe if lhold == 'FRAME' and l0 <= lframe <= l1 else l0
    here = contact_point_world(context, armature, bones, frame)
    # Every actor of the set shows its Loop for the seat: the grub's body follows her hands
    # (Bone Track links), so her rig must play her Loop too.
    swapped = []
    for o in context.scene.objects:
        a = o.animation_data.action if o.type == 'ARMATURE' and o.animation_data else None
        if a is None:
            continue
        q = clipsets.parse(a.name)
        if q.set != p.set or q.number != p.number or q.part != p.part:
            continue
        twin = loop if o is armature else next(
            (b for b in bpy.data.actions if not b.name.startswith(TMP_PREFIX)
             and (lambda r: r.set == p.set and r.number == p.number and r.part == "loop"
                  and r.actor == q.actor)(clipsets.parse(b.name))), None)
        if twin is not None:
            swapped.append((o, a))
            o.animation_data.action = twin
    try:
        there = contact_point_world(context, armature, bones, seat_frame)
    finally:
        for o, a in swapped:
            o.animation_data.action = a
    gap = (here - there).length
    where = f"the {'last' if p.part == 'start' else 'first'} frame ({frame}), where it meets {loop.name}"
    if gap > SEAT_TOLERANCE_M:
        note = (f"pivot at {where}; WARNING: the contact point there is {gap * 100:.1f} cm from the Loop's "
                f"(frame {seat_frame}), so with one role offset this part is off by that much")
    else:
        note = f"pivot at {where}, the same point as the Loop's"
    return frame, note


def contact_settings(scene, action):
    """(hold, frame) for this animation: its own (2.5.42), else the scene's."""
    if action is None:
        return scene.ssf_contact_hold, scene.ssf_contact_frame
    return action.ssf_contact_hold, action.ssf_contact_frame


def contact_pivot(context, top_root, export_path):
    """Re-root the written clip at the contact bone; returns the note for the export message."""
    scene = context.scene
    armature = utils.find_armature_in_hierarchy(top_root)
    bones = contact_bones(scene, armature)
    if not bones:
        raise ValueError(f"pick a Contact Bone of {top_root.name}'s rig")
    action = armature.animation_data.action if armature.animation_data else None
    hold, frame = contact_settings(scene, action)
    first, last = (int(round(action.frame_range[0])), int(round(action.frame_range[1]))) if action else (scene.frame_start, scene.frame_end)
    seat_note = ""
    seat = set_seat(context, armature, bones, action)
    if seat is not None:
        # 2.5.58: one pivot for the whole set. The Start and End pivot where they meet the Loop (the
        # Start's last frame, the End's first), so one role offset puts every part where it is posed.
        # His End was pinned at the mouth on every frame: in game the grub stayed in her lap.
        hold, frame, seat_note = 'FRAME', seat[0], seat[1]
    inside = first <= frame <= last
    if hold == 'FRAME' and not inside:
        raise ValueError(f"its Contact Frame {frame} is outside '{action.name if action else 'the scene'}' "
                         f"(frames {first} to {last}); set this animation's own Contact Frame")
    with open(export_path, "r", encoding="utf-8") as fh:
        gltf = json.load(fh)
    at_time = None
    if hold == 'FRAME':
        fps = scene.render.fps / scene.render.fps_base
        at_time = contact.time_range(gltf)[0] + (frame - first) / fps
    rep = contact.reroot(gltf, tuple(clean_name(b) for b in bones), at_time=at_time)
    offset_frame = frame if inside else first
    offset = role_offset(context, top_root, armature, bones, offset_frame)
    # 2.5.58: the clip says it was pivoted (and the role offset that puts it back), so Write Scene to
    # Pack can fill a role offset left blank instead of the creature landing under the floor.
    gltf.setdefault("asset", {}).setdefault("extras", {})[contact.PIVOT_MARK] = {"bone": rep["bone"], "offset": offset}
    with open(export_path, "w", encoding="utf-8") as fh:
        json.dump(gltf, fh, separators=(",", ":"))
    where = f"frame {frame}" if hold == 'FRAME' else "every frame"
    if not inside:
        where += f"; role offset measured on frame {offset_frame}, its Contact Frame {frame} is outside it"
    lines = [f"{os.path.basename(export_path)}: re-rooted at {rep['bone']} ({where}, {rep['mode']})."]
    if seat_note:
        lines.append(seat_note)
    note = f" (re-rooted at {rep['bone']}, {where}" + (f"; {seat_note}" if seat_note else "")
    if offset:
        text = '"offset": {"x": %s, "y": %s, "z": %s, "heading": %s}' % (offset["x"], offset["y"], offset["z"], offset["heading"])
        lines.append("This clip's role in the scene: " + text)
        try:
            recorded = json.loads(scene.get(scene_bl.OFFSETS_KEY, "{}"))
        except ValueError:
            recorded = {}
        recorded[os.path.basename(export_path)] = offset
        scene[scene_bl.OFFSETS_KEY] = json.dumps(recorded)
        note += "; role " + text
    note += ")"
    block = bpy.data.texts.get(OFFSETS_TEXT) or bpy.data.texts.new(OFFSETS_TEXT)
    block.write("\n".join(lines) + "\n\n")
    return note


OFFSETS_TEXT = "Scene Forge contact offsets"


def own_action_name(top_root):
    """The clean name of the actor's armature action (what the exporter writes), or None."""
    armature = utils.find_armature_in_hierarchy(top_root)
    if armature and armature.animation_data and armature.animation_data.action:
        return clean_name(armature.animation_data.action.name)
    return None


def left_out_bones(top_root, keep_physics=False):
    """{"physics", "helper", "face": set of clean bone names} a clip leaves unanimated, whatever
    is keyed in the file: the TF_ physics springs (unless kept on purpose), the helper bones
    nothing deforms under (hidden bone layer 4 on a VCO body: cameras, weapon points, tail
    stubs), and the face bones when the face does not move in the animation (a face held as the
    start pose left it; the game's own face runs). The FF pack's working clips carry no TF_ and
    no helper bones, and the face held or not at all."""
    out = {"physics": set(), "helper": set(), "face": set()}
    armature = utils.find_armature_in_hierarchy(top_root)
    if armature is None:
        return out
    for b in armature.data.bones:
        name = clean_name(b.name)
        if name.startswith(clipfix.PHYSICS_PREFIX):
            if not keep_physics:
                out["physics"].add(name)
        elif utils.is_helper_bone(b):
            out["helper"].add(name)
    action = armature.animation_data.action if armature.animation_data else None
    moving = set()
    if action is not None:
        for fc in action.fcurves:
            path = fc.data_path
            if not path.startswith('pose.bones["faceBone_'):
                continue
            values = [k.co[1] for k in fc.keyframe_points]
            if values and max(values) - min(values) > 1e-4:
                moving.add(clean_name(path.split('"')[1]))
    out["face"] = {clean_name(b.name) for b in armature.data.bones
                   if clean_name(b.name).startswith("faceBone_") and clean_name(b.name) not in moving}
    return out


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
        # 2.5.46: a bone moved only by its Bone Track link (baked into the clip) counts as keyed.
        names.update(clean_name(n) for n in ikrig._linked_bones(obj))
        # 2.5.49: a bone carrying a prop keeps its channels (its node is the prop's attachmentNode);
        # never a physics bone, which a clip would stop.
        names.update(clean_name(n) for n in props_bl.ridden_bones(obj) if not n.startswith("TF_"))
    return names


def export_actor_gltf(context, top_root, export_path):
    """Export one actor hierarchy with pristine names. Returns '' or a problem."""
    if context.active_object and context.active_object.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')

    for obj in context.view_layer.objects:
        obj.select_set(False)

    # 2.5.85 (review 21): a hidden rig cannot be selected, so the clip came out without it; one in a
    # collection left out of the view layer gave a Python error.
    rig_now = utils.find_armature_in_hierarchy(top_root)
    for obj in (top_root, rig_now):
        if obj is None:
            continue
        if obj.name not in context.view_layer.objects:
            return (f"{obj.name} is in a collection that is switched off for this view layer; tick the collection "
                    "in the Outliner first")
        if not obj.visible_get():
            return f"{obj.name} is hidden; unhide it first (the eye in the Outliner, or Alt H in the 3D view)"
    utils.prepare_and_select_hierarchy(top_root)
    for obj in top_root.children_recursive:
        if markers.is_marker(obj) or props_bl.prop_root(obj) is not None or xenoparts_bl.is_xeno(obj):
            obj.select_set(False)   # posing and Partner targets, props, xeno parts (2.5.87): never in a clip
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
        # list(): Blender keeps names sorted, so renaming while walking the live collection meets
        # the same ID again and stacks the prefix (SSF_TMP_SSF_TMP_..., seen in 2.5.26 clips).
        for obj in list(bpy.data.objects):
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

        for act in list(bpy.data.actions):
            if act not in hierarchy_actions:
                try:
                    renamed_others.append((act, act.name))
                    act.name = TMP_PREFIX + act.name
                except Exception:
                    pass

        def apply_clean(item, force_root=False):
            if item and hasattr(item, 'name'):
                old_name = item.name
                # An actor named from its species writes the name its import gave (COM, ...).
                kept = item.get(utils.EXPORT_NAME_KEY) if isinstance(item, bpy.types.Object) else None
                new_name = "Root" if force_root else (str(kept) if kept else clean_name(old_name))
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
            export_anim_single_armature=False,   # 2.5.122: only the animation on the rig is baked, not every one in the file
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
