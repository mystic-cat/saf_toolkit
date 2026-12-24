"""Import a VCO body (from the user's own VCO install) onto a posable rig.

Route, proven 2026-12-11 in Blender 3.6 with VCO 3.1.3:
1. vco.unpack copies skeleton.nif, skeleton_facebones.nif, the body and hands .nif
   and their .mesh files (VCO), and the head (the game's own), unchanged, into a local cache.
2. Starfield Geometry Bridge's MeshConverter reads skeleton.nif; rigbuild turns it
   into a skeleton glTF laid out like the bundled human template (game bone names,
   local transforms, Z-up turn on Root), which imports through the same glTF path
   as every template.
3. Geometry Bridge imports the body and hands; their vertex groups get their game
   names back (it renames L_X to X.L), its own armature is deleted, and the meshes
   are bound to the rig.
Nothing is modified or saved outside the cache, and meshes are never exported.
"""
import importlib
import json
import os
import tempfile

import addon_utils
import bpy

from . import markers

from . import rigbuild
from . import utils
from . import vco

GB_NAME = "Starfield Geometry Bridge"
PHYSICS_PREFIX = "TF_"
FACE_PREFIX = "faceBone_"
FACE_LAYER = 2
PHYSICS_LAYER = 1
HELPER_LAYER = utils.HELPER_LAYER
# Non-deforming bones draw at this length (m). The glTF importer gives leaf and helper
# bones lengths up to 1.7 m, which bury the body. Length is display only: a bone's head
# and orientation, the only things a clip uses, are kept.
HELPER_LENGTH = 0.08
KEEP_VISIBLE = ("Root", "COM")


class ImportProblem(Exception):
    pass


def default_cache_root():
    base = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
    return os.path.join(base, "StellarSceneForge", "cache")


def geometry_bridge():
    """The enabled Geometry Bridge module name, or raise with what to do."""
    for mod in addon_utils.modules():
        info = getattr(mod, "bl_info", {})
        if info.get("name") == GB_NAME:
            loaded = addon_utils.check(mod.__name__)[1]
            if not loaded:
                raise ImportProblem(f"Enable the '{GB_NAME}' add-on (Preferences, Add-ons) to import VCO bodies.")
            return mod.__name__
    raise ImportProblem(f"The '{GB_NAME}' add-on is needed to import VCO bodies and is not installed.")


def tidy_helper_bones(context, rig, meshes):
    """Shorten non-deforming bones and hide the ones nothing deforms under.

    Returns the number of bones moved to the hidden helper layer.
    """
    deform = set()
    for m in meshes:
        deform |= {g.name for g in m.vertex_groups}

    def drives_deform(bone):
        return bone.name in deform or any(drives_deform(c) for c in bone.children)

    hidden = 0
    for bone in rig.data.bones:
        if bone.name in KEEP_VISIBLE or bone.name.startswith((PHYSICS_PREFIX, FACE_PREFIX)):
            continue
        if not drives_deform(bone):
            bone.layers[HELPER_LAYER] = True
            bone.layers[0] = False
            hidden += 1
    rig.data.layers[HELPER_LAYER] = False

    shorten = {b.name for b in rig.data.bones if b.name not in deform and b.length > HELPER_LENGTH}
    if shorten:
        previous = context.view_layer.objects.active
        context.view_layer.objects.active = rig
        bpy.ops.object.mode_set(mode='EDIT')
        for eb in rig.data.edit_bones:
            if eb.name in shorten:
                eb.length = HELPER_LENGTH
        bpy.ops.object.mode_set(mode='OBJECT')
        context.view_layer.objects.active = previous
    return hidden


def build_rig(body_key, vco_folder="", cache_root="", game_data=""):
    """Unpack the body's files and write its rig glTF (game names, template layout).

    Returns a dict: rig_path, cache_dir, label, version, folder, nif_paths, face_bones.
    """
    if body_key not in vco.BODIES:
        raise ImportProblem(f"Unknown body {body_key}")
    gb = geometry_bridge()
    try:
        folder = vco.find_vco(vco_folder)
        data = vco.find_game_data(game_data)
        cache_dir, skel_path, face_path, nif_paths = vco.unpack(folder, body_key, cache_root or default_cache_root(), data)
    except (vco.VcoError, OSError) as err:
        raise ImportProblem(str(err))
    label = vco.BODIES[body_key][0]
    converter = importlib.import_module(gb + ".MeshConverter")

    def read_skeleton(path):
        raw = converter.ImportNifAsJson(path, False, os.path.join(cache_dir, "havok_debug.txt"))
        if not raw:
            raise ImportProblem(f"{GB_NAME} could not read {path}")
        return json.loads(raw)

    skeleton = read_skeleton(skel_path)
    try:
        face_bones = rigbuild.merge_bones(skeleton, read_skeleton(face_path), FACE_PREFIX)
        rig_gltf = rigbuild.build_gltf(skeleton, scene_name=label)
    except rigbuild.RigError as err:
        raise ImportProblem(f"VCO skeleton: {err}")
    rig_path = os.path.join(cache_dir, f"rig_{body_key.lower()}.gltf")
    with open(rig_path, "w", encoding="utf-8") as fh:
        json.dump(rig_gltf, fh)
    return {"rig_path": rig_path, "cache_dir": cache_dir, "label": label, "version": vco.version_label(folder),
            "folder": folder, "nif_paths": nif_paths, "face_bones": face_bones}


def import_vco_body(context, body_key, vco_folder="", cache_root="", game_data=""):
    """Import the body; returns (top object, armature, meshes, info dict).

    2.5.85 (review 10): an import that fails halfway left the rig and the meshes read so far in the
    file, with no stamp. Every object and collection it made is taken out again, and an error from
    Blender or the Geometry Bridge is given as an ImportProblem (the callers show those)."""
    objects, collections = set(bpy.data.objects), set(bpy.data.collections)
    try:
        return _import_vco_body(context, body_key, vco_folder, cache_root, game_data)
    except Exception as err:
        for o in [o for o in bpy.data.objects if o not in objects]:
            try:
                bpy.data.objects.remove(o, do_unlink=True)
            except (ReferenceError, RuntimeError):
                pass
        for c in [c for c in bpy.data.collections if c not in collections]:
            if not c.objects and not c.children:
                bpy.data.collections.remove(c)
        if isinstance(err, (ImportProblem, vco.VcoError)):
            raise
        raise ImportProblem(f"The VCO body could not be imported ({err}); nothing was left in the file")


def _import_vco_body(context, body_key, vco_folder="", cache_root="", game_data=""):
    built = build_rig(body_key, vco_folder, cache_root, game_data)
    rig_path, cache_dir, label = built["rig_path"], built["cache_dir"], built["label"]
    version, folder, nif_paths, face_bones = built["version"], built["folder"], built["nif_paths"], built["face_bones"]
    gb = geometry_bridge()

    if context.active_object and context.active_object.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')

    # 1. The rig (written by build_rig).
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=rig_path, guess_original_bind_pose=False, bone_heuristic='BLENDER')
    rig_objs = [o for o in bpy.data.objects if o not in before]
    tops = [o for o in rig_objs if o.parent is None]
    armatures = [o for o in rig_objs if o.type == 'ARMATURE']
    if len(tops) != 1 or len(armatures) != 1:
        raise ImportProblem(f"VCO rig import gave {len(tops)} top objects and {len(armatures)} armatures")
    top, rig = tops[0], armatures[0]
    target_coll = rig.users_collection[0]
    bone_names = {b.name for b in rig.data.bones}

    # 2. Body and hands.
    meshes = []
    unknown_groups = set()
    for nif in nif_paths:
        before = set(bpy.data.objects)
        colls_before = set(bpy.data.collections)
        directory = os.path.dirname(nif) + os.sep
        result = bpy.ops.import_scene.custom_nif(filepath=nif, directory=directory,
                                                 files=[{"name": os.path.basename(nif)}],
                                                 assets_folder=cache_dir, max_lod=1)
        new = [o for o in bpy.data.objects if o not in before]
        new_meshes = [o for o in new if o.type == 'MESH']
        if 'FINISHED' not in result or not new_meshes:
            for o in new:
                bpy.data.objects.remove(o, do_unlink=True)
            raise ImportProblem(f"{GB_NAME} could not import {os.path.basename(nif)}")
        for m in new_meshes:
            world = m.matrix_world.copy()
            for group in m.vertex_groups:
                group.name = vco.revert_side_name(group.name)
                if group.name not in bone_names:
                    unknown_groups.add(group.name)
            for mod in list(m.modifiers):
                if mod.type == 'ARMATURE':
                    m.modifiers.remove(mod)
            for coll in list(m.users_collection):
                coll.objects.unlink(m)
            target_coll.objects.link(m)
            m.parent = rig
            m.matrix_world = world
            mod = m.modifiers.new("Armature", 'ARMATURE')
            mod.object = rig
            base = os.path.basename(nif).lower()
            m.name = f"{label} {'Hands' if 'hands' in base else 'Head' if 'head' in base else 'Body'}"
            m.hide_select = True  # posing reference only: click the bones, not the skin
            meshes.append(m)
        for o in new:
            if o.type != 'MESH':
                bpy.data.objects.remove(o, do_unlink=True)
        for coll in set(bpy.data.collections) - colls_before:
            if not coll.objects and not coll.children:
                bpy.data.collections.remove(coll)

    # 3. Display and stamps.
    rig.data.display_type = 'OCTAHEDRAL'
    rig.show_in_front = True
    physics = 0
    for bone in rig.data.bones:
        if bone.name.startswith(PHYSICS_PREFIX):
            bone.layers[PHYSICS_LAYER] = True
            bone.layers[0] = False
            physics += 1
        elif bone.name.startswith(FACE_PREFIX):
            bone.layers[FACE_LAYER] = True
            bone.layers[0] = False
    rig.data.layers[PHYSICS_LAYER] = False
    rig.data.layers[FACE_LAYER] = False
    helpers = tidy_helper_bones(context, rig, meshes)
    top[utils.RACE_KEY] = "HumanRace"
    top["ssf_body"] = f"{label} {version}".strip()
    top.name = label.replace(" ", "").replace("(", "_").replace(")", "")
    utils.name_actor(top)   # HumanFemale VCO; the export still writes the top as Root

    info = {
        "label": label, "version": version, "folder": folder, "cache": cache_dir,
        "bones": len(bone_names), "physics_bones": physics, "face_bones": face_bones, "helper_bones": helpers,
        "meshes": [m.name for m in meshes],
        "unknown_groups": sorted(unknown_groups),
    }
    # 2.5.42: markers on the skin of each nipple and both openings (front and back).
    try:
        info["markers"] = markers.add(context, rig)
    except Exception as err:  # a marker must never cost the import
        info["markers"] = []
        info["marker_problem"] = str(err)
    _write_report(top.name, info, bone_names)
    return top, rig, meshes, info


def _write_report(name, info, bone_names):
    """A text block comparing the VCO rig's bones with the bundled human template."""
    template = utils.find_template("Human", "Female", "SFF Body.gltf")      # there only if you added it (2.5.86)
    lines = [f"{info['label']} {info['version']} bone report", f"VCO folder: {info['folder']}",
             f"Bones: {info['bones']} ({info['physics_bones']} TF_ physics bones on hidden bone layer 2, "
             f"{info['face_bones']} faceBone_ bones on hidden bone layer 3)",
             f"{info['helper_bones']} helper bones nothing deforms under (cameras, weapon points, tail stubs) on hidden bone layer 4.",
             "Head: the game's own head mesh (VCO ships none). Clips leave out the physics bones and the four twist helpers entirely (the game drives them), never animate the other helper bones, and animate face bones only when the face moves.", ""]
    if info["unknown_groups"]:
        lines.append("Vertex groups with no matching bone: " + ", ".join(info["unknown_groups"]))
        lines.append("")
    if os.path.isfile(template):
        with open(template, encoding="utf-8") as fh:
            tnames = {n.get("name") for n in json.load(fh).get("nodes", []) if n.get("name")}
        lines.append("In VCO, not in the SFF Body template: " + ", ".join(sorted(bone_names - tnames)))
        lines.append("")
        lines.append("In the SFF Body template, not in VCO: " + ", ".join(sorted(tnames - bone_names - {"Root"})))
    text = bpy.data.texts.get(f"{name} bones") or bpy.data.texts.new(f"{name} bones")
    text.clear()
    text.write("\n".join(lines) + "\n")
