"""Props (2.5.49): game models brought into the scene and carried by a bone.

His words (12-17): "be sure that the scene forge session is making it so we can import props and
so that props can also attach to the bones like the grubs mouth." First props: the breast pump
(FF's pump item takes the vanilla oxygen rescue mask model, one per breast) and a chair to sit
her on, as a reference.

- Import: the .nif and its .mesh files are read from the game's own archives (read only) into the
  local cache and imported with the Starfield Geometry Bridge, as the VCO head is. A prop is one
  empty (its root) with the model's meshes under it.
- Attach: the root is parented to a bone of any rig (her hand, her AnimObject bones, the grub's
  mouth) keeping where it is, so its offset is his to move. "Halfway between two bones" puts it on
  the midpoint and parents it to the first bone: in game a prop rides one node (OSF
  attachmentNode), so the midpoint becomes that bone plus an offset.
- A prop is never in a clip; a Reference prop (the chair) is never exported at all.
- What OSF needs (prop id, model form, attachmentNode, position, rotation, scale) is shown on SF
  Attach and returned by osf_entry(). The axes and units of OSF's position and rotation in game
  are not yet checked against a scene in game.
"""
import math
import os
import re

import bpy
from mathutils import Matrix, Vector

from . import utils

PROP_KEY = "ssf_prop"            # on the root: the model's archive path
ROLE_KEY = "ssf_prop_role"       # 'ATTACH' or 'REFERENCE'
ID_KEY = "ssf_prop_id"           # the scene-local OSF prop id
FORM_KEY = "ssf_prop_form"       # the OSF source form ("Plugin.esm|0xHEX"), his to set
COLLECTION = "SSF Props"

# key: (label, archive path, role, default OSF id, default source form)
PRESETS = {
    "PUMP": ("Breast pump (oxygen rescue mask)", "meshes/setdressing/oxygenrescuemask/oxygenrescuemask01.nif",
             'ATTACH', "pump", "Starfield.esm|0x0000A4D3"),
    "CHAIR_WOOD": ("Chair: wooden (reference)", "meshes/furniture/chairs/generic/ak_chair_wood_01.nif",
                   'REFERENCE', "chair", ""),
    "CHAIR_OFFICE": ("Chair: office (reference)", "meshes/furniture/chairs/modern/chairofficemod01.nif",
                     'REFERENCE', "chair", ""),
    "STOOL": ("Stool (reference)", "meshes/furniture/chairs/generic/genstool01.nif", 'REFERENCE', "stool", ""),
}


class PropProblem(Exception):
    pass


def is_prop(obj):
    return obj is not None and PROP_KEY in obj


def prop_root(obj):
    """The prop's root for any of its objects, or None."""
    while obj is not None:
        if is_prop(obj):
            return obj
        obj = obj.parent
    return None


def props_in(scene):
    return sorted((o for o in scene.objects if is_prop(o)), key=lambda o: o.name)


def is_reference(obj):
    root = prop_root(obj)
    return root is not None and root.get(ROLE_KEY) == 'REFERENCE'


def unique_id(scene, base):
    used = {o.get(ID_KEY) for o in props_in(scene)}
    base = "".join(c if c.isalnum() or c in "_-." else "_" for c in base.lower()) or "prop"
    if base not in used:
        return base
    n = 2
    while f"{base}{n}" in used:
        n += 1
    return f"{base}{n}"


# --------------------------------------------------------------------------------------------
# Import
# --------------------------------------------------------------------------------------------
def unpack(nif, cache_root, game_data=""):
    """Copy the .nif and its .mesh files out of the game's archives into the cache (read only).
    A path to a loose .nif on disk is used as it is. Returns (nif path, assets folder)."""
    from . import ba2, vco
    if os.path.isfile(nif):
        return nif, os.path.dirname(nif)
    data = vco.find_game_data(game_data)
    paths = vco.game_archives(data)
    if not paths:
        raise PropProblem(f"no game mesh archives in {data}")
    game = ba2.ArchiveSet(paths)
    name = ba2.norm(nif)
    if not name.startswith("meshes/"):
        name = "meshes/" + name
    if not name.endswith(".nif"):
        raise PropProblem(f"'{nif}' is not a .nif")
    # 2.5.50 (review): keyed on the archives' names, sizes and dates, so a game update reads anew.
    import hashlib
    h = hashlib.sha1()
    for a in sorted(paths):
        st = os.stat(a)
        h.update(f"{os.path.basename(a)}|{st.st_size}|{int(st.st_mtime)}".encode())
    cache_dir = os.path.join(cache_root, f"props-{h.hexdigest()[:12]}")

    def get(n):
        out = os.path.join(cache_dir, *n.split("/"))
        if os.path.isfile(out):
            return out
        if game.find(n) is None:
            raise PropProblem(f"{n} is not in the game's mesh archives")
        return game.extract(n, cache_dir)

    path = get(name)
    with open(path, "rb") as fh:
        refs = vco.mesh_refs(fh.read())
    if not refs:
        raise PropProblem(f"{name} names no geometry")
    for ref in refs:
        get(ref)
    return path, cache_dir


def import_prop(context, nif, role='ATTACH', prop_id="prop", form="", cache_root="", game_data=""):
    """Import a game model as a prop at the 3D cursor. Returns its root (an empty)."""
    from . import vco_import
    try:
        vco_import.geometry_bridge()
    except vco_import.ImportProblem as err:
        raise PropProblem(str(err).replace("import VCO bodies", "import props"))
    path, assets = unpack(nif, cache_root or vco_import.default_cache_root(), game_data)
    if context.active_object and context.active_object.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    before, colls_before = set(bpy.data.objects), set(bpy.data.collections)
    result = bpy.ops.import_scene.custom_nif(filepath=path, directory=os.path.dirname(path) + os.sep,
                                             files=[{"name": os.path.basename(path)}],
                                             assets_folder=assets, max_lod=1)
    new = [o for o in bpy.data.objects if o not in before]
    if 'FINISHED' not in result or not any(o.type == 'MESH' for o in new):
        for o in new:
            bpy.data.objects.remove(o, do_unlink=True)
        raise PropProblem(f"the Geometry Bridge could not import {os.path.basename(path)}")
    for o in new:
        if o.type not in ('MESH', 'EMPTY'):
            bpy.data.objects.remove(o, do_unlink=True)
    new = [o for o in new if o.name in bpy.data.objects]
    tops = [o for o in new if o.parent is None or o.parent not in new]
    if len(tops) == 1 and tops[0].type == 'EMPTY':
        root = tops[0]
    else:
        root = bpy.data.objects.new("Prop", None)
        for o in tops:
            world = o.matrix_world.copy()
            o.parent = root
            o.matrix_world = world
        new.append(root)
    coll = bpy.data.collections.get(COLLECTION)
    if coll is None:
        coll = bpy.data.collections.new(COLLECTION)
        context.scene.collection.children.link(coll)
    elif coll.name not in context.scene.collection.children:
        context.scene.collection.children.link(coll)
    for o in new:
        for c in list(o.users_collection):
            c.objects.unlink(o)
        coll.objects.link(o)
        if o is not root:
            o.hide_select = True   # click the root to move it, never a piece of it
    for c in set(bpy.data.collections) - colls_before - {coll}:
        if not c.objects and not c.children:
            bpy.data.collections.remove(c)
    prop_id = unique_id(context.scene, prop_id)
    root.name = f"Prop {prop_id}"
    root[PROP_KEY] = nif if os.path.isfile(nif) else ("meshes/" + nif.replace("\\", "/").lower().split("meshes/", 1)[-1])
    root[ROLE_KEY] = role
    root[ID_KEY] = prop_id
    root[FORM_KEY] = form
    root.empty_display_type = 'ARROWS'
    root.empty_display_size = 0.05 if role == 'ATTACH' else 0.25
    root.location = context.scene.cursor.location if role == 'ATTACH' else (0.0, 0.0, 0.0)
    if role == 'REFERENCE':
        for o in new:
            if o.type == 'MESH':
                o.display_type = 'WIRE' if context.scene.ssf_prop_ref_wire else 'TEXTURED'
    context.view_layer.update()
    return root


# --------------------------------------------------------------------------------------------
# Attach
# --------------------------------------------------------------------------------------------
def bone_world(rig, bone):
    """The bone's frame in the world, at its head (the game node's origin)."""
    return rig.matrix_world @ rig.pose.bones[bone].matrix


def attach(context, root, rig, bone, bone2="", snap=False):
    """Parent the prop to a bone, keeping where it is (snap: onto the bone, or the midpoint of the
    two bones). Raises ValueError."""
    root = prop_root(root)
    if root is None:
        raise ValueError("pick a prop")
    if root.get(ROLE_KEY) == 'REFERENCE':
        raise ValueError("a Reference prop (a chair) stays on the floor: it is never carried")
    if rig is None or rig.type != 'ARMATURE' or bone not in rig.pose.bones:
        raise ValueError("pick a rig and one of its bones")
    if bone2 and (bone2 == bone or bone2 not in rig.pose.bones):
        bone2 = ""
    context.view_layer.update()
    world = root.matrix_world.copy()
    if snap or bone2:
        a = bone_world(rig, bone).translation
        point = (a + bone_world(rig, bone2).translation) * 0.5 if bone2 else a
        world = Matrix.Translation(point) @ Matrix.Translation(-world.translation) @ world
    root.parent = rig
    root.parent_type = 'BONE'
    root.parent_bone = bone
    root.matrix_parent_inverse = Matrix.Identity(4)
    context.view_layer.update()
    root.matrix_world = world
    root["ssf_prop_point"] = f"{bone} and {bone2}" if bone2 else bone
    context.view_layer.update()


def detach(context, root):
    root = prop_root(root)
    if root is None or root.parent is None:
        return
    world = root.matrix_world.copy()
    root.parent = None
    root.matrix_world = world
    if "ssf_prop_point" in root:
        del root["ssf_prop_point"]
    context.view_layer.update()


def carrier(root):
    """(rig, bone) the prop rides, or (None, '')."""
    if root is not None and root.parent is not None and root.parent.type == 'ARMATURE' \
            and root.parent_type == 'BONE' and root.parent_bone in root.parent.pose.bones:
        return root.parent, root.parent_bone
    return None, ""


def ridden_bones(armature):
    """Bones of this rig that carry a prop."""
    return sorted({o.parent_bone for o in armature.children
                   if is_prop(o) and o.parent_type == 'BONE' and o.parent_bone})


def offset_of(root):
    """(position, rotation in degrees XYZ, scale): the prop in its bone's frame (head), as OSF's
    attach takes them. Blender units are metres; the game's node axes are assumed to be the
    bone's (unverified in game)."""
    rig, bone = carrier(root)
    if rig is None:
        return None
    local = bone_world(rig, bone).inverted() @ root.matrix_world
    loc, rot, scl = local.decompose()
    eul = rot.to_euler('XYZ')
    return ([round(v, 4) for v in loc], [round(math.degrees(v), 2) for v in eul],
            round(sum(scl) / 3.0, 4))


def osf_entry(root):
    """The OSF props template entry for this prop: (id, dict). Raises ValueError when it is not
    carried by a bone or a Reference."""
    root = prop_root(root)
    if root is None or root.get(ROLE_KEY) == 'REFERENCE':
        raise ValueError("a Reference prop is never written")
    off = offset_of(root)
    if off is None:
        raise ValueError(f"{root.name} is not on a bone")
    from .operators import clean_name
    _rig, bone = carrier(root)
    pos, rot, scale = off
    entry = {"source": {"form": root.get(FORM_KEY) or ""},
             "attachmentNode": clean_name(bone), "position": pos, "rotation": rot}
    if abs(scale - 1.0) > 1e-4:
        entry["scale"] = scale
    return root.get(ID_KEY, "prop"), entry


def role_for(rig, roles):
    """The role name whose race is the carrying rig's ([(name, race name)]), or "" with one
    role or none matching (OSF then uses the first participant)."""
    stamp = utils.get_race_stamp(_top(rig)).lower()
    human = stamp.startswith("human")
    # A human rig goes to the Human role; a creature rig to the creature role (the rig's stamp
    # is its skeleton's folder: the grub's is LarvaARace, so names are matched only to tell
    # several creature roles apart).
    hits = [n for n, race in roles if race and (race.lower() == "human") == human]
    if len(hits) > 1 and not human:
        named = [n for n, race in roles if race and any(k in stamp for k in RACE_STAMPS.get(race.lower(), (race.lower(),)))]
        hits = named if named else hits
    return hits[0] if len(hits) == 1 else ""


RACE_STAMPS = {"xenogrub": ("xenogrub", "larvaa"), "heatleech": ("heatleech",)}


FORM_RE = re.compile(r"^[^|]+\.(esm|esp|esl)\|0x[0-9a-fA-F]{1,8}$", re.IGNORECASE)


def scene_props(scene, roles):
    """([(prop id, role, entry)], notes, problems) for every prop carried by a bone (references
    never). A prop without a usable Form is a problem: OSF refuses an empty source form, which
    could fail the whole pack file (2.5.50, review)."""
    out, notes, problems = [], [], []
    for root in props_in(scene):
        if root.get(ROLE_KEY) == 'REFERENCE':
            continue
        rig, _bone = carrier(root)
        if rig is None:
            notes.append(f"{root.name} is on no bone: not written")
            continue
        pid, entry = osf_entry(root)
        role = role_for(rig, roles)
        if not role and len(roles) > 1:
            notes.append(f"prop '{pid}': no single role has {utils.actor_label(_top(rig))}'s race; it goes on the first role")
        form = str(root.get(FORM_KEY, "")).strip()
        if not form:
            problems.append(f"prop '{pid}' has no Form: type its item's form on SF Attach > 5. Props "
                            f"(Plugin.esm|0xHEX; the pump's is {PRESETS['PUMP'][4]})")
            continue
        if not FORM_RE.match(form):
            problems.append(f"prop '{pid}': Form '{form}' is not Plugin.esm|0xHEX")
            continue
        entry["source"] = {"form": form}
        out.append((pid, role, entry))
    return out, notes, problems


# --------------------------------------------------------------------------------------------
# Operators and UI
# --------------------------------------------------------------------------------------------
def _preset_items(_self, _context):
    return [(k, v[0], v[1]) for k, v in PRESETS.items()] + [('PATH', "Other model (path)...", "A .nif path in the game's archives (meshes/...) or a .nif file on disk")]


class SSF_OT_ImportProp(bpy.types.Operator):
    """Bring a game model into the scene as a prop (read from the game's archives into the cache; nothing of the game is changed)"""
    bl_idname = "scene_forge.import_prop"
    bl_label = "Import Prop"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        s = context.scene
        if s.ssf_prop_preset == 'PATH':
            nif = s.ssf_prop_path.strip().strip('"')
            if not nif:
                self.report({'WARNING'}, "Type the model's path (meshes/....nif) or pick a .nif file.")
                return {'CANCELLED'}
            role = 'REFERENCE' if s.ssf_prop_path_reference else 'ATTACH'
            pid = os.path.splitext(os.path.basename(nif.replace("\\", "/")))[0]
            form = ""
            if os.path.isfile(bpy.path.abspath(nif)):
                nif = bpy.path.abspath(nif)
        else:
            _label, nif, role, pid, form = PRESETS[s.ssf_prop_preset]
        prefs = utils.get_prefs(context)
        try:
            root = import_prop(context, nif, role, pid, form,
                               cache_root=bpy.path.abspath(prefs.cache_folder) if prefs and prefs.cache_folder else "",
                               game_data=bpy.path.abspath(prefs.game_data_folder) if prefs and prefs.game_data_folder else "")
        except Exception as err:   # vco.VcoError, PropProblem, ba2 errors
            self.report({'ERROR'}, str(err))
            return {'CANCELLED'}
        for o in context.view_layer.objects:
            o.select_set(False)
        root.select_set(True)
        context.view_layer.objects.active = root
        s.ssf_prop_pick = root
        self.report({'INFO'}, f"{root.name}: " + ("a reference on the floor, never exported" if role == 'REFERENCE'
                                                  else "attach it to a bone below; move it to set its offset"))
        return {'FINISHED'}


class SSF_OT_AttachProp(bpy.types.Operator):
    """Put the prop on the bone: it rides the bone from now on, keeping where it is (or onto the bone with On the bone). Move the prop to set its offset"""
    bl_idname = "scene_forge.attach_prop"
    bl_label = "Attach Prop"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        s = context.scene
        try:
            attach(context, s.ssf_prop_pick, s.ssf_prop_rig, s.ssf_prop_bone, s.ssf_prop_bone2, s.ssf_prop_snap)
        except ValueError as err:
            self.report({'WARNING'}, str(err))
            return {'CANCELLED'}
        self.report({'INFO'}, f"{s.ssf_prop_pick.name} rides {s.ssf_prop_rig.name} / {s.ssf_prop_bone}")
        return {'FINISHED'}


class SSF_OT_DetachProp(bpy.types.Operator):
    """Take the prop off its bone; it stays where it is"""
    bl_idname = "scene_forge.detach_prop"
    bl_label = "Detach Prop"
    bl_options = {'REGISTER', 'UNDO'}

    prop_name: bpy.props.StringProperty()

    def execute(self, context):
        detach(context, bpy.data.objects.get(self.prop_name))
        return {'FINISHED'}


class SSF_OT_CopyPropOSF(bpy.types.Operator):
    """Copy the prop's OSF props entry (source, attachmentNode, position, rotation) to the clipboard"""
    bl_idname = "scene_forge.copy_prop_osf"
    bl_label = "Copy OSF Entry"

    prop_name: bpy.props.StringProperty()

    def execute(self, context):
        import json
        try:
            pid, entry = osf_entry(bpy.data.objects.get(self.prop_name))
        except ValueError as err:
            self.report({'WARNING'}, str(err))
            return {'CANCELLED'}
        form = entry["source"]["form"]
        if not FORM_RE.match(form):
            # 2.5.51: as the Scene Builder does, never hand out an entry the game rejects
            self.report({'WARNING'}, f"Set {pid}'s Form first (like Starfield.esm|0x0000A4D3); "
                                     f"{'it is empty' if not form else repr(form) + ' is not a form'}")
            return {'CANCELLED'}
        context.window_manager.clipboard = json.dumps({pid: entry}, indent=2)
        self.report({'INFO'}, f"Copied the '{pid}' props entry")
        return {'FINISHED'}


def draw_props(box, context):
    s = context.scene
    box.prop(s, "ssf_prop_preset", text="Model")
    if s.ssf_prop_preset == 'PATH':
        box.prop(s, "ssf_prop_path", text="Path")
        box.prop(s, "ssf_prop_path_reference", text="Reference only (never carried)")
    box.operator("scene_forge.import_prop", icon='IMPORT')
    props = props_in(s)
    if not props:
        return
    col = box.column(align=True)
    col.prop(s, "ssf_prop_pick", text="Prop")
    col.prop(s, "ssf_prop_rig", text="Rig")
    if s.ssf_prop_rig is not None and s.ssf_prop_rig.type == 'ARMATURE':
        col.prop_search(s, "ssf_prop_bone", s.ssf_prop_rig.pose, "bones", text="Bone")
        col.prop_search(s, "ssf_prop_bone2", s.ssf_prop_rig.pose, "bones", text="And Bone (halfway)")
    col.prop(s, "ssf_prop_snap", text="On the bone (else keeps where it is)")
    col.operator("scene_forge.attach_prop", icon='LINKED')
    for root in props:
        row = box.row(align=True)
        rig, bone = carrier(root)
        if root.get(ROLE_KEY) == 'REFERENCE':
            row.label(text=f"{root.name}: reference, never exported", icon='MESH_CUBE')
            continue
        if rig is None:
            row.label(text=f"{root.name}: on no bone", icon='OBJECT_DATA')
            continue
        row.label(text=f"{root.name} on {utils.actor_label(_top(rig))} / {bone}", icon='LINKED')
        row.operator("scene_forge.copy_prop_osf", text="", icon='COPYDOWN').prop_name = root.name
        row.operator("scene_forge.detach_prop", text="", icon='X').prop_name = root.name
        box.prop(root, f'["{FORM_KEY}"]', text="    Form")
        pos, rot, scale = offset_of(root)
        sub = box.row()
        sub.label(text=f"    offset {pos} m, rot {rot} deg" + (f", scale {scale}" if abs(scale - 1) > 1e-4 else ""))
    box.prop(s, "ssf_prop_ref_wire", text="References as wire")


def _top(o):
    while o.parent:
        o = o.parent
    return o


def _prop_poll(_self, obj):
    return is_prop(obj)


def _armature_poll(_self, obj):
    return obj.type == 'ARMATURE'


def _ref_wire(self, context):
    for root in props_in(context.scene):
        if root.get(ROLE_KEY) == 'REFERENCE':
            for o in root.children_recursive:
                if o.type == 'MESH':
                    o.display_type = 'WIRE' if self.ssf_prop_ref_wire else 'TEXTURED'


def register_props():
    S = bpy.types.Scene
    S.ssf_prop_preset = bpy.props.EnumProperty(name="Model", items=_preset_items)
    S.ssf_prop_path = bpy.props.StringProperty(name="Model path", subtype='FILE_PATH',
                                               description="meshes/....nif in the game's archives, or a .nif file on disk")
    S.ssf_prop_path_reference = bpy.props.BoolProperty(name="Reference only", default=False)
    S.ssf_prop_pick = bpy.props.PointerProperty(name="Prop", type=bpy.types.Object, poll=_prop_poll)
    S.ssf_prop_rig = bpy.props.PointerProperty(name="Rig", type=bpy.types.Object, poll=_armature_poll)
    S.ssf_prop_bone = bpy.props.StringProperty(name="Bone")
    S.ssf_prop_bone2 = bpy.props.StringProperty(name="And Bone",
                                                description="Optional: put the prop halfway between the two bones (it rides the first)")
    S.ssf_prop_snap = bpy.props.BoolProperty(name="On the bone", default=False)
    S.ssf_scene_write_props = bpy.props.BoolProperty(
        name="Write props", default=True,
        description="Scene Builder: write an osf.prop.attach for each prop on a bone (and a destroy at the end)")
    S.ssf_prop_ref_wire = bpy.props.BoolProperty(name="References as wire", default=False, update=_ref_wire)


def unregister_props():
    for p in ("ssf_prop_preset", "ssf_prop_path", "ssf_prop_path_reference", "ssf_prop_pick", "ssf_prop_rig",
              "ssf_prop_bone", "ssf_prop_bone2", "ssf_prop_snap", "ssf_prop_ref_wire", "ssf_scene_write_props"):
        if hasattr(bpy.types.Scene, p):
            delattr(bpy.types.Scene, p)


classes = (SSF_OT_ImportProp, SSF_OT_AttachProp, SSF_OT_DetachProp, SSF_OT_CopyPropOSF)
