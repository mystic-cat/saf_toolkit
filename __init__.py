bl_info = {
    "name": "Stellar Scene Forge",
    "author": "Mystic_Cat",
    "version": (2, 5, 124),
    "blender": (3, 6, 0),
    "location": "View3D > Sidebar > SF Model, SF Cues, SF Scene, SF Export",
    "description": "Author Starfield animations for OSF Animation: race rigs and VCO bodies, OSF-ready glTF clips.",
    "category": "Animation",
}

import importlib
import sys

import bpy
from bpy.app.handlers import persistent

# Load (or, after a reinstall in the same Blender session, reload) every part in
# dependency order. Without the reload Blender keeps the previous version's parts in
# memory and a reinstall fails until Blender is restarted.
_PARTS = ("places", "look", "folders", "clipfix", "contact", "markers", "rigswitch", "ba2", "rigbuild", "gamepose", "packclip", "takeloop", "vco", "utils", "cues", "clipsets", "vocab", "cues_bl", "scenepack", "interact", "clipcat", "scene_bl", "packbrowse", "browse_bl", "vco_import", "starter", "starter_bl", "ikrig", "bodyrig", "ik_bl", "sets_bl", "sizesets_bl", "playset", "gamepose_bl", "packimport_bl", "poselib", "poselib_bl", "sequence_bl", "track_bl", "props_bl", "interact_bl", "graph", "graph_bl", "copyanim_bl", "xenoparts", "xenoparts_bl", "operators", "ui")
for _part in _PARTS:
    _full = f"{__name__}.{_part}"
    if _full in sys.modules:
        importlib.reload(sys.modules[_full])
    else:
        importlib.import_module(_full)

from . import look  # noqa: E402
from . import folders  # noqa: E402
from . import clipfix  # noqa: E402
from . import contact  # noqa: E402
from . import rigswitch  # noqa: E402
from . import ba2  # noqa: E402
from . import rigbuild  # noqa: E402
from . import gamepose  # noqa: E402
from . import takeloop  # noqa: E402,F401
from . import vco  # noqa: E402
from . import utils  # noqa: E402
from . import cues  # noqa: E402
from . import clipsets  # noqa: E402,F401
from . import vocab  # noqa: E402,F401
from . import cues_bl  # noqa: E402
from . import scenepack  # noqa: E402
from . import interact  # noqa: E402,F401
from . import interact_bl  # noqa: E402
from . import graph_bl  # noqa: E402
from . import scene_bl  # noqa: E402
from . import packbrowse  # noqa: E402,F401
from . import browse_bl  # noqa: E402
from . import markers  # noqa: E402
from . import vco_import  # noqa: E402
from . import starter  # noqa: E402,F401
from . import starter_bl  # noqa: E402
from . import ikrig  # noqa: E402,F401
from . import ik_bl  # noqa: E402
from . import poselib_bl  # noqa: E402
from . import sequence_bl  # noqa: E402
from . import sets_bl  # noqa: E402
from . import sizesets_bl  # noqa: E402
from . import playset  # noqa: E402
from . import gamepose_bl  # noqa: E402
from . import packclip  # noqa: E402,F401
from . import packimport_bl  # noqa: E402
from . import track_bl  # noqa: E402
from . import props_bl  # noqa: E402
from . import copyanim_bl  # noqa: E402
from . import xenoparts  # noqa: E402,F401
from . import xenoparts_bl  # noqa: E402
from . import operators  # noqa: E402
from . import ui  # noqa: E402

class SSF_AddonPreferences(bpy.types.AddonPreferences):
    bl_idname = __name__

    vco_folder: bpy.props.StringProperty(
        name="VCO Folder",
        description="Folder holding VitruvianCharacterOverhaul.esm and its archives. Blank = find it (Vortex staging, then the game's Data folder)",
        default="",
        subtype='DIR_PATH'
    )
    game_data_folder: bpy.props.StringProperty(
        name="Starfield Data Folder",
        description="The game's Data folder (the head is the game's own mesh). Blank = the usual Steam folder",
        default="",
        subtype='DIR_PATH'
    )
    cache_folder: bpy.props.StringProperty(
        name="Cache Folder",
        description="Where VCO's skeleton, body and hands are unpacked for posing (your machine only). Blank = %LOCALAPPDATA%\\StellarSceneForge\\cache",
        default="",
        subtype='DIR_PATH'
    )

    pack_folder: bpy.props.StringProperty(
        name="Pack files", subtype='DIR_PATH', default="",
        description="Where pack file pickers open (the folder of the last pack file used)",
        update=folders.prefs_updater("pack", "pack_folder"))
    clips_folder: bpy.props.StringProperty(
        name="Clip export", subtype='DIR_PATH', default="",
        description="Where the export folder picker opens (the last folder clips were exported to)",
        update=folders.prefs_updater("clips", "clips_folder"))
    poses_folder: bpy.props.StringProperty(
        name="Game poses", subtype='DIR_PATH', default="",
        description="Where Load Game Pose opens (the folder of the last PoseCapture file loaded)",
        update=folders.prefs_updater("poses", "poses_folder"))
    blend_folder: bpy.props.StringProperty(
        name="Saved .blend files", subtype='DIR_PATH', default="",
        description="Where Switch Rig to VCO saves when the open file was never saved",
        update=folders.prefs_updater("blend", "blend_folder"))
    sources_folder: bpy.props.StringProperty(
        name="Set sources (one .blend per set)", subtype='DIR_PATH', default="",
        description="Where Save/Export Set keeps each set's .blend (<set>_<n>.blend)",
        update=folders.prefs_updater("sources", "sources_folder"))
    library_folder: bpy.props.StringProperty(
        name="Pose library (saved poses)", subtype='DIR_PATH', default="",
        description="Where Save Pose keeps poses; every .blend file lists them (blank: the work folder's Poses, if it exists)",
        update=folders.prefs_updater("library", "library_folder"))
    browse_folder: bpy.props.StringProperty(
        name="Pack Browser", subtype='DIR_PATH', default="",
        description="The folder of installed packs the Pack Browser last read",
        update=folders.prefs_updater("packs", "browse_folder"))
    patches_folder: bpy.props.StringProperty(
        name="FF patches", subtype='DIR_PATH', default="",
        description="Where the Pack Browser keeps its patches (blank: Documents\\Scene Forge Patches)",
        update=folders.prefs_updater("patches", "patches_folder"))

    def draw(self, context):
        layout = self.layout
        box = layout.box()
        box.label(text="Remembered folders (each file picker opens where that kind of file was last used)", icon='FILE_FOLDER')
        for _kind, (_label, attr) in folders.KINDS.items():
            box.prop(self, attr)
        box.label(text=f"Also kept in {folders.store_path()}", icon='INFO')
        layout.prop(self, "vco_folder")
        layout.prop(self, "game_data_folder")
        layout.prop(self, "cache_folder")
        layout.label(text="VCO bodies are read from your own install and shown for posing only; nothing of VCO's is copied into the add-on or any pack.", icon='INFO')


classes = (
    SSF_AddonPreferences,
    operators.SSF_OT_ImportModel,
    operators.SSF_OT_AddOwnModel,
    operators.SSF_OT_ImportVcoBody,
    operators.SSF_OT_NameFromRace,
    operators.SSF_OT_SwitchRigToVco,
    operators.SSF_OT_SetActorSize,
    gamepose_bl.SSF_OT_LoadGamePose,
    gamepose_bl.SSF_OT_RetrimTake,
    gamepose_bl.SSF_OT_TakeToRig,
    gamepose_bl.SSF_OT_GamePosePick,
    gamepose_bl.SSF_OT_NewAnimation,
    operators.SSF_OT_PickPath,
    operators.SSF_OT_ExportClip,
    operators.SSF_OT_OpenExportFolder,
) + look.classes + markers.classes + track_bl.classes + props_bl.classes + copyanim_bl.classes + ik_bl.classes + poselib_bl.classes + sequence_bl.classes + sets_bl.classes + sizesets_bl.classes + playset.classes + cues_bl.classes + scene_bl.classes + interact_bl.classes + graph_bl.classes + browse_bl.classes + packimport_bl.classes + starter_bl.classes + xenoparts_bl.classes
# The 3D view sidebar's tabs, in this order (Blender lists tabs in the order their first panel
# is registered): SF Model, SF Cues, SF Scene, SF Export. The Scene Builder, Poses and Attach are
# Properties editor pages (Scene tab), each opened in its own window (look.py).
PANELS = (ui.SSF_PT_Panel, cues_bl.SSF_PT_Cues, scene_bl.SSF_PT_SceneSummary, ui.SSF_PT_Export,
          ui.SSF_PT_Poses, ui.SSF_PT_Attach, scene_bl.SSF_PT_SceneData, browse_bl.SSF_PT_PackBrowser)
classes = tuple(c for c in classes if not issubclass(c, bpy.types.Panel)) + PANELS

# Text settings SAF Toolkit stored on each scene, and where they now live.
# (Its drop-down choices are stored as numbers that no longer mean anything, so they are not carried.)
OLD_SCENE_SETTINGS = (
    ("saf_custom_export_path", "ssf_custom_export_path"),
    ("saf_export_filename", "ssf_export_filename"),
)
MIGRATED_KEY = "ssf_migrated_from_saf"


def migrate_scene(scene):
    """Copy SAF Toolkit's text settings onto the new ones, once per scene. Returns the count copied."""
    if scene.get(MIGRATED_KEY):
        return 0
    copied = 0
    for old_key, new_attr in OLD_SCENE_SETTINGS:
        value = scene.get(old_key)
        if isinstance(value, str) and value.strip():
            setattr(scene, new_attr, value)
            copied += 1
    scene[MIGRATED_KEY] = 1
    return copied


@persistent
def _on_load(_dummy):
    for scene in bpy.data.scenes:
        if any(old_key in scene for old_key, _ in OLD_SCENE_SETTINGS):
            migrate_scene(scene)
        fill_remembered(scene)


def fill_remembered(scene):
    """2.5.57, his ask: the export folder (and the Scene panel's pack) carry over between .blend
    files. A blank one takes the last used; one saved in the file is kept as it is."""
    if not scene.ssf_custom_export_path.strip():
        last = folders.last_used("clips")
        if last:
            scene.ssf_custom_export_path = last
    sd = getattr(scene, "ssf_scene", None)
    if sd is not None:
        scene_bl.fill_sexes(sd)
    if sd is not None and not sd.pack_path.strip():
        last = folders.last_pack()
        if last:
            sd.pack_path = last


def _contact_pivot_on(self, context):
    """Ticking the pivot with no Contact Bone fills in the Xenogrub's mouth (2.5.42, his pick:
    halfway between L_Mouth1 and R_Mouth1) when an actor in the scene has both; he can change it."""
    if not self.ssf_contact_pivot or self.ssf_contact_bone or self.ssf_contact_bone2:
        return
    pair = operators.MOUTH_PAIR
    if any(o.type == 'ARMATURE' and all(b in o.data.bones for b in pair) for o in self.objects):
        self.ssf_contact_bone, self.ssf_contact_bone2 = pair


HOLD_STORE, FRAME_STORE = "ssf_contact_hold_v", "ssf_contact_frame_v"


def _scene():
    return getattr(bpy.context, "scene", None)


def _action_hold_get(self):
    if HOLD_STORE in self:
        return int(self[HOLD_STORE])
    scene = _scene()
    return 1 if scene is not None and scene.ssf_contact_hold == 'FRAME' else 0


def _action_hold_set(self, value):
    self[HOLD_STORE] = int(value)


def _action_frame_get(self):
    if FRAME_STORE in self:
        return int(self[FRAME_STORE])
    scene = _scene()
    return int(scene.ssf_contact_frame) if scene is not None else 1


def _action_frame_set(self, value):
    self[FRAME_STORE] = int(value)


def register():
    look.hide_scene_panels()
    for cls in classes:
        bpy.utils.register_class(cls)

    bpy.types.Scene.ssf_selected_race = bpy.props.EnumProperty(
        name="Race",
        description="Select the Race category folder from the add-on's templates folder",
        items=utils.get_race_items
    )
    bpy.types.Scene.ssf_selected_subfolder = bpy.props.EnumProperty(
        name="Variant",
        description="Select the sub-variant (e.g., Male/Female)",
        items=utils.get_subfolder_items
    )
    bpy.types.Scene.ssf_selected_model = bpy.props.EnumProperty(
        name="Model",
        description="Select the specific .gltf skeleton/mesh to import into the scene",
        items=utils.get_model_items
    )
    bpy.types.Scene.ssf_vco_body = bpy.props.EnumProperty(
        name="VCO Body",
        description="Which VCO body to import from your VCO install",
        items=utils.get_vco_body_items
    )
    bpy.types.Scene.ssf_export_target = bpy.props.EnumProperty(
        name="Target Actor",
        description="The actor the tools work on: New Animation, IK, poses, cues and the export "
                    "(the same Target on every tab and window)",
        items=utils.get_scene_root_objects,
        update=utils.target_picked
    )
    # 2.5.82 (review): the Target by object, so it stays the same actor when others come and go
    bpy.types.Scene.ssf_target_ref = bpy.props.PointerProperty(type=bpy.types.Object, options={'HIDDEN'})
    if utils.hold_target not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(utils.hold_target)
    bpy.types.Scene.ssf_custom_export_path = bpy.props.StringProperty(
        name="Export Path",
        description="Leave blank to export next to the .blend file, or pick a folder (the folder button opens where clips were last exported)",
        default="",
        update=folders.path_updater("clips", "ssf_custom_export_path")
    )
    bpy.types.Scene.ssf_clip_keep_physics = bpy.props.BoolProperty(
        name="Animate Physics Bones",
        description="Write the TF_ physics bones' keys into the clip. Off (the default): the clip leaves them out "
                    "and the game's physics moves breasts, butt and belly; on, they are held to the keys and go stiff",
        default=False
    )
    bpy.types.Scene.ssf_contact_pivot = bpy.props.BoolProperty(
        name="Pivot at Contact Point",
        description="Re-root the clip so the Contact Bone sits at the actor's origin; the actor then scales about that point and the role's scene offset places it",
        default=False,
        update=_contact_pivot_on
    )
    bpy.types.Scene.ssf_contact_bone = bpy.props.StringProperty(
        name="Contact Bone",
        description="The bone whose head is the contact point (e.g. a creature's mouth)",
        default=""
    )
    bpy.types.Scene.ssf_contact_bone2 = bpy.props.StringProperty(
        name="And Bone",
        description="Optional second bone: the contact point is halfway between the two heads "
                    "(e.g. the two halves of a mouth; a Xenogrub's L_Mouth1 and R_Mouth1 are filled in when both fields are empty)",
        default=""
    )
    bpy.types.Scene.ssf_contact_hold = bpy.props.EnumProperty(
        name="Hold",
        items=[
            ('EVERY', "Every Frame", "The point stays at the origin all clip; the body moves around it (latched contact)"),
            ('FRAME', "At Contact Frame", "Shift once so the point is at the origin on the Contact Frame; travel before and after keeps its shape"),
        ],
        default='EVERY'
    )
    bpy.types.Scene.ssf_contact_frame = bpy.props.IntProperty(
        name="Contact Frame",
        description="Frame where the two actors meet (used for the role offset, and for At Contact Frame)",
        default=1
    )
    # 2.5.42: Hold and Contact Frame belong to each animation (Start latches on its last frame,
    # Loop holds every frame, End lets go after frame 1). An animation not set yet shows and uses
    # the scene's values (files from before 2.5.42); setting a field stores it on that animation.
    bpy.types.Action.ssf_contact_hold = bpy.props.EnumProperty(
        name="Hold",
        description="For this animation: how the contact point is held when its clip is written",
        items=[
            ('EVERY', "Every Frame", "The point stays at the origin all clip; the body moves around it (latched contact)", 0),
            ('FRAME', "At Contact Frame", "Shift once so the point is at the origin on the Contact Frame; travel before and after keeps its shape", 1),
        ],
        get=_action_hold_get, set=_action_hold_set
    )
    bpy.types.Action.ssf_contact_frame = bpy.props.IntProperty(
        name="Contact Frame",
        description="For this animation: the frame (on its own timeline) where the two actors meet; "
                    "At Contact Frame shifts the clip so the point is at the origin there, and the role offset is measured there",
        get=_action_frame_get, set=_action_frame_set
    )
    bpy.types.Scene.ssf_partner = bpy.props.PointerProperty(
        name="Partner",
        description="The other actor, whose origin is the scene anchor: her rig or top object (then pick a Partner Bone), or a marker empty on her such as L_Nipple. Leave empty to skip the role offset",
        type=bpy.types.Object
    )
    bpy.types.Scene.ssf_contact_lands = bpy.props.EnumProperty(
        name="Mouth lands",
        description="Where the creature's contact point (its mouth) is put in the game, at any size",
        items=[('POSED', "Where I posed it",
                "Keeps the distance you animated: the point lands where it is on the Contact Frame, next to the partner"),
               ('ON_POINT', "On the partner's point",
                "Snaps onto the partner's point: the Partner marker object, or the Partner Bone")],
        default='POSED')
    bpy.types.Scene.ssf_partner_bone = bpy.props.StringProperty(
        name="Partner Bone",
        description="Her matching point (e.g. a nipple bone). Empty = where the Contact Bone is on the Contact Frame",
        default=""
    )
    bpy.types.Scene.ssf_size_stage = bpy.props.EnumProperty(
        name="Stage",
        description="The growth stage to pose at; Custom takes a typed size",
        items=utils.size_stage_items(),
        default="ADULT"
    )
    bpy.types.Scene.ssf_actor_size = bpy.props.FloatProperty(
        name="Size",
        description="A custom in-game scale (used when Stage is Custom)",
        default=1.0, min=0.05, max=3.0, precision=2, step=5
    )
    bpy.types.Scene.ssf_export_filename = bpy.props.StringProperty(
        name="Clip Name",
        description="File name for the exported clip (e.g., xenogrub_mate_f_1)",
        default="MyAnimation"
    )

    cues_bl.register_props()
    scene_bl.register_props()
    browse_bl.register_props()
    gamepose_bl.register_props()
    sets_bl.register_props()
    playset.register_props()
    interact_bl.register_props()
    graph_bl.register_props()
    ik_bl.register_handlers()
    poselib_bl.register_props()
    track_bl.register_props()
    track_bl.register_handlers()
    props_bl.register_props()
    xenoparts_bl.register_props()
    bpy.types.VIEW3D_HT_tool_header.prepend(ui.draw_top_bar)
    if _on_load not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_on_load)
    bpy.app.timers.register(_fill_folder_prefs, first_interval=0.1)


def _fill_folder_prefs():
    prefs = folders._prefs()
    if prefs is not None:
        folders.fill_prefs(prefs)
    return None


def unregister():
    if _on_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load)
    if utils.hold_target in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(utils.hold_target)
    bpy.types.VIEW3D_HT_tool_header.remove(ui.draw_top_bar)

    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
    look.show_scene_panels()

    cues_bl.unregister_props()
    browse_bl.unregister_props()
    scene_bl.unregister_props()
    gamepose_bl.unregister_props()
    graph_bl.unregister_props()
    interact_bl.unregister_props()
    playset.unregister_props()
    sets_bl.unregister_props()
    ik_bl.unregister_handlers()
    poselib_bl.unregister_props()
    track_bl.unregister_handlers()
    track_bl.unregister_props()
    props_bl.unregister_props()
    xenoparts_bl.unregister_props()
    del bpy.types.Scene.ssf_custom_export_path
    del bpy.types.Action.ssf_contact_hold
    del bpy.types.Action.ssf_contact_frame
    for prop in ("ssf_size_stage", "ssf_actor_size", "ssf_clip_keep_physics", "ssf_contact_pivot", "ssf_contact_bone", "ssf_contact_bone2", "ssf_contact_hold", "ssf_contact_frame",
                 "ssf_partner", "ssf_partner_bone", "ssf_contact_lands"):
        delattr(bpy.types.Scene, prop)
    del bpy.types.Scene.ssf_export_filename
    del bpy.types.Scene.ssf_selected_race
    del bpy.types.Scene.ssf_selected_subfolder
    del bpy.types.Scene.ssf_selected_model
    del bpy.types.Scene.ssf_export_target
    del bpy.types.Scene.ssf_vco_body


if __name__ == "__main__":
    register()
