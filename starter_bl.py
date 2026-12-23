"""Getting started (2.5.78): New Pack and Zip Pack in the Scene Builder, and Check Setup on SF Model."""
import os

import bpy

from . import folders
from . import look
from . import scene_bl
from . import starter
from . import vco
from . import vco_import

_setup = {"rows": None}     # what Check Setup found last; not kept in the .blend


def packs_home():
    """The folder New Pack starts with: Documents, else the user's own folder."""
    from . import places
    home = os.path.expanduser("~")
    docs = places.documents()        # 2.5.83: where Windows has it (OneDrive may have moved it)
    return docs if os.path.isdir(docs) else home


def keep_in(sd):
    return bpy.path.abspath(sd.new_pack_in).strip() if sd.new_pack_in.strip() else packs_home()


class SSF_OT_PackNew(bpy.types.Operator):
    """Make the folders and the empty pack file, and set the Scene Builder and the clip export to them"""
    bl_idname = "scene_forge.pack_new"
    bl_label = "Make Pack"
    bl_options = {'REGISTER'}

    def execute(self, context):
        scene = context.scene
        sd = scene.ssf_scene
        try:
            path, clips = starter.new_pack(keep_in(sd), sd.new_pack_name, sd.new_pack_undress,
                                           scene_bl.game_data_folder(context))
        except (starter.StartError, scene_bl.scenepack.PackError, OSError) as err:
            self.report({'ERROR'}, f"No pack made: {err}")
            return {'CANCELLED'}
        sd.pack_path = path
        scene.ssf_custom_export_path = clips
        if not sd.scene_id.strip():         # a scene being built stays as it is
            if not len(sd.roles):
                scene_bl.new_scene(sd)
            sd.scene_id = starter.ident(sd.new_pack_name).lower() + "."
        sd.new_pack_name = ""
        scene[look.FOLD_KEY + "newpack"] = 1
        self.report({'INFO'}, f"Made {path}. Clips now export to {clips}")
        return {'FINISHED'}


class SSF_OT_PackZip(bpy.types.Operator):
    """Check the pack's clips and zip its OSF folder, ready to install with a mod manager (backups and .blend files stay out)"""
    bl_idname = "scene_forge.pack_zip"
    bl_label = "Zip Pack"
    bl_options = {'REGISTER'}

    def execute(self, context):
        path = scene_bl.pack_path(context.scene.ssf_scene)
        try:
            r = starter.zip_pack(path, game_data=scene_bl.game_data_folder(context))
        except (starter.StartError, OSError) as err:
            self.report({'ERROR'}, f"No zip made: {err}")
            return {'CANCELLED'}
        text = f"{r['scenes']} scene(s) and {r['clips']} clip(s) in {r['zip']}"
        if r["unused"]:
            text += f". {len(r['unused'])} more clip(s) that no scene plays are in it too, e.g. {r['unused'][0]}"
        if r["beside"]:
            text += f". Only the OSF folder is zipped, not {', '.join(r['beside'][:3])}"
        self.report({'WARNING'} if r["beside"] else {'INFO'}, text)
        return {'FINISHED'}


def draw_new_pack(layout, context, sd):
    """New Pack, folded away once a pack is picked."""
    body = look.section(layout, "New Pack", 'NEWFOLDER', fold="newpack", closed=bool(scene_bl.pack_path(sd)))
    if body is None:
        return
    col = look.fields(body)
    col.prop(sd, "new_pack_name")
    col.prop(sd, "new_pack_in")
    col.prop(sd, "new_pack_undress")
    if starter.ident(sd.new_pack_name):
        look.note(body, context, "Makes " + starter.pack_paths(keep_in(sd), sd.new_pack_name)[0], 'INFO')
    look.button(body, "scene_forge.pack_new", icon='ADD', main=True)


# ---------------------------------------------------------------------------------------------
# Check Setup
# ---------------------------------------------------------------------------------------------

def check_setup(context):
    """[(ok, name, text)]: what the tool and the game need, and what each is for."""
    rows = []
    v = bpy.app.version
    rows.append((v[:2] == (3, 6), f"Blender {v[0]}.{v[1]}",
                 "the version this tool is made for" if v[:2] == (3, 6)
                 else "this tool is made for Blender 3.6; imports and exports are not tested in others"))
    try:
        vco_import.geometry_bridge()
        rows.append((True, vco_import.GB_NAME, "reads the game's own models"))
    except vco_import.ImportProblem as err:
        rows.append((False, vco_import.GB_NAME, f"{err} Creatures and the SFF Body work without it."))
    prefs = folders._prefs()
    try:
        folder = vco.find_vco(bpy.path.abspath(getattr(prefs, "vco_folder", "") or ""))
        rows.append((True, "VCO", folder))
    except vco.VcoError as err:
        rows.append((False, "VCO", f"{err} Only the VCO bodies need it."))
    try:
        data = vco.find_game_data(bpy.path.abspath(getattr(prefs, "game_data_folder", "") or ""))
        rows.append((True, "Starfield Data folder", data))
        rows += starter.game_checks(data)
    except vco.VcoError as err:
        rows.append((False, "Starfield Data folder", str(err)))
    return rows


class SSF_OT_CheckSetup(bpy.types.Operator):
    """Look for what the tool and your scenes need: Blender's version, Geometry Bridge, VCO, the game and OSF Animation"""
    bl_idname = "scene_forge.check_setup"
    bl_label = "Check Setup"
    bl_options = {'REGISTER'}

    def execute(self, context):
        _setup["rows"] = check_setup(context)
        gone = [name for ok, name, _text in _setup["rows"] if not ok]
        self.report({'WARNING'} if gone else {'INFO'},
                    f"To look at: {', '.join(gone)}" if gone else "Everything was found")
        return {'FINISHED'}


class SSF_OT_OpenPrefs(bpy.types.Operator):
    """Open Blender's preferences at this add-on, where the VCO and game folders are set"""
    bl_idname = "scene_forge.open_prefs"
    bl_label = "Folders in Preferences..."
    bl_options = {'REGISTER'}

    def execute(self, _context):
        bpy.ops.preferences.addon_show(module=__package__)
        return {'FINISHED'}


def draw_setup(layout, context):
    body = look.section(layout, "Setup", 'PREFERENCES', fold="setup", closed=True)
    if body is None:
        return
    row = look.buttons(body)
    row.operator("scene_forge.check_setup", icon='VIEWZOOM')
    row.operator("scene_forge.open_prefs", icon='PREFERENCES')
    for ok, name, text in _setup["rows"] or ():
        look.note(body, context, f"{name}: {text}", 'CHECKMARK' if ok else 'ERROR', grey=ok)


classes = (SSF_OT_PackNew, SSF_OT_PackZip, SSF_OT_CheckSetup, SSF_OT_OpenPrefs)
