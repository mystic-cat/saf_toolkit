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
import json
import math
import os
import re

import bpy
from mathutils import Matrix, Vector

from . import look
from . import utils

PROP_KEY = "ssf_prop"            # on the root: the model's archive path
ROLE_KEY = "ssf_prop_role"       # 'ATTACH' or 'REFERENCE'
ID_KEY = "ssf_prop_id"           # the scene-local OSF prop id
FORM_KEY = "ssf_prop_form"       # the OSF source form ("Plugin.esm|0xHEX"), his to set
COLLECTION = "SSF Props"

# key: (label, archive path, role, default OSF id, default source form)
PRESETS = {
    "CHAIR_WOOD": ("Chair: wooden (reference)", "meshes/furniture/chairs/generic/ak_chair_wood_01.nif",
                   'REFERENCE', "chair", ""),
    "CHAIR_OFFICE": ("Chair: office (reference)", "meshes/furniture/chairs/modern/chairofficemod01.nif",
                     'REFERENCE', "chair", ""),
    "STOOL": ("Stool (reference)", "meshes/furniture/chairs/generic/genstool01.nif", 'REFERENCE', "stool", ""),
    # 2.5.55, his words: "the prop model importer didn't include a bed. I need that." Mattress tops,
    # measured on import at the middle of the bed: double 0.62 m, single 0.60, ship 0.60, luxury 0.61,
    # futon 0.10 (blender_beds.py).
    "BED_DOUBLE": ("Bed: double (reference)", "meshes/furniture/beds/bed_double01.nif", 'REFERENCE', "bed", ""),
    "BED_SINGLE": ("Bed: single (reference)", "meshes/furniture/beds/bed_single01.nif", 'REFERENCE', "bed", ""),
    "BED_SHIP": ("Bed: ship (reference)", "meshes/setdressing/shipfurniture/beds/shipbed01.nif", 'REFERENCE', "bed", ""),
    "BED_LUXURY": ("Bed: luxury (reference)", "meshes/furniture/beds/ak_bed_luxury_01.nif", 'REFERENCE', "bed", ""),
    "BED_FUTON": ("Bed: futon (reference)", "meshes/furniture/beds/futonbed01.nif", 'REFERENCE', "bed", ""),
    # 2.5.84 (his ruling): his own mod's prop is last; a stranger meets a chair first.
    "PUMP": ("Oxygen rescue mask (Fertility Framework's breast pump)", "meshes/setdressing/oxygenrescuemask/oxygenrescuemask01.nif",
             'ATTACH', "pump", "Starfield.esm|0x0000A4D3"),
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
# 2.5.52: a bone per part. His words (12-17): "the 'start' scene can have them in her hands and
# she moves them to her chest. Then when the loop starts, they'll attach to the TF_Nipple_L and
# TF_Nipple_R." On the root: {part: {"rig", "bone", "local"}} with part start / loop / end, or
# "*" (the bone it rode before it had parts) and "" (an animation with no part). A part with no
# bone of its own keeps the one of the part before it. In game the same prop id is attached again
# on each part's node entry; OSF re-parents it to the new node (PropService AttachToResolvedTarget).
PARTS_KEY = "ssf_prop_parts"
SHOWN_KEY = "ssf_prop_shown"     # the part whose bone the prop rides in Blender now
ORDER = ("start", "loop", "end")
PART_LABEL = {"start": "Start", "loop": "Loop", "end": "End", "": "Whole", "*": "Every part"}


_held = [0]   # 2.5.53: > 0 while a clip is written (the bone swap per part waits)


class parts_held:
    """While a clip is written its rig is renamed "Root" and its animations get temp names: the
    swap per part must not run then. His words (12-17), after Save/Export Set: the Loop's pumps
    came back on her wrists, and the Start's entry named a rig "Root" that no longer existed."""

    def __enter__(self):
        _held[0] += 1
        return self

    def __exit__(self, *exc):
        _held[0] = max(0, _held[0] - 1)
        return False


def held():
    return _held[0] > 0


def parts_of(root):
    try:
        d = json.loads(root.get(PARTS_KEY, "") or "{}")
    except ValueError:
        return {}
    return d if isinstance(d, dict) else {}


def _save_parts(root, d):
    root[PARTS_KEY] = json.dumps(d, separators=(",", ":"))


def resolve(d, part):
    """The bone entry a part uses: its own, else the part before it, else the bone from before
    parts, else the first there is. None without entries."""
    if not d:
        return None
    if part in d:
        return d[part]
    if part in ORDER:
        for p in reversed(ORDER[:ORDER.index(part)]):
            if p in d:
                return d[p]
    if "*" in d:
        return d["*"]
    for p in ORDER + ("",):
        if p in d:
            return d[p]
    return None


def part_now(scene):
    """The set part the scene shows: Play Set's part while it plays, else the part named by the
    Target's animation (then any rig's). '' when no animation names a part."""
    from . import clipsets, track_bl
    names = list(track_bl._playing.values())
    if not names:
        rigs = []
        target = scene.objects.get(getattr(scene, "ssf_export_target", "") or "")
        if target is not None:
            rigs.append(utils.find_armature_in_hierarchy(target))
        rigs += [o for o in scene.objects if o.type == 'ARMATURE']
        for r in rigs:
            act = r.animation_data.action if r is not None and r.animation_data else None
            if act is not None:
                names.append(act.name)
    for n in names:
        p = clipsets.parse(n)
        if p.set and p.part:
            return p.part
    return ""


def _tail(rig, bone):
    return Matrix.Translation((0.0, rig.data.bones[bone].length, 0.0))


def local_now(root):
    """The prop in its bone's head frame, from its parenting alone (no pose needed)."""
    rig, bone = carrier(root)
    if rig is None:
        return None
    return _tail(rig, bone) @ root.matrix_parent_inverse @ root.matrix_basis


def _flat(m):
    return [round(v, 7) for row in m for v in row]


def _matrix(values):
    return Matrix([values[0:4], values[4:8], values[8:12], values[12:16]])


def _entry_now(root):
    rig, bone = carrier(root)
    if rig is None:
        return None
    return {"rig": rig.name, "bone": bone, "local": _flat(local_now(root)),
            "point": root.get("ssf_prop_point", bone)}


def _same(a, b):
    return (a is not None and b is not None and a.get("rig") == b.get("rig") and a.get("bone") == b.get("bone")
            and all(abs(x - y) < 1e-5 for x, y in zip(a.get("local", ()), b.get("local", ()))))


def rig_for(root, entry):
    """The rig an entry names; when no rig has that name now (an entry kept while an export had the
    rig renamed "Root", 2.5.52), the prop's own rig or the one rig with that bone. None if none."""
    if not entry:
        return None
    bone = entry.get("bone", "")
    rig = bpy.data.objects.get(entry.get("rig", ""))
    if rig is not None and rig.type == 'ARMATURE' and bone in rig.pose.bones:
        return rig
    p = root.parent if root is not None else None
    if p is not None and p.type == 'ARMATURE' and bone in p.pose.bones:
        return p
    hits = [o for o in bpy.data.objects if o.type == 'ARMATURE' and bone in o.pose.bones]
    return hits[0] if len(hits) == 1 else None


def repair(root):
    """Entries naming a rig that is not there get the rig they mean (2.5.53). True when changed."""
    d = parts_of(root)
    changed = False
    for e in d.values():
        if not isinstance(e, dict):
            continue
        rig = rig_for(root, e)
        if rig is not None and e.get("rig") != rig.name:
            e["rig"] = rig.name
            changed = True
    if changed:
        _save_parts(root, d)
    return changed


def _place(root, entry):
    rig = rig_for(root, entry)
    bone = entry.get("bone", "")
    if rig is None:
        return False
    root.parent = rig
    root.parent_type = 'BONE'
    root.parent_bone = bone
    root.matrix_parent_inverse = Matrix.Identity(4)
    root.matrix_basis = _tail(rig, bone).inverted() @ _matrix(entry["local"])
    root["ssf_prop_point"] = entry.get("point", bone)
    return True


def remember(root, part=None, scene=None):
    """Keep what he did in the part shown: a prop moved (or put on another bone) there gets that
    part's own entry. Returns True when stored."""
    if held():
        return False
    d = parts_of(root)
    if not d:
        return False
    shown = root.get(SHOWN_KEY, part if part is not None else "")
    cur = _entry_now(root)
    if cur is None or _same(resolve(d, shown), cur):
        return False
    d[shown] = cur
    _save_parts(root, d)
    return True


def sync_parts(scene):
    """Put each prop with parts on its bone for the part shown now. Returns True on a change."""
    if held():
        return False
    props = [r for r in props_in(scene) if PARTS_KEY in r]
    if not props:
        return False
    part = part_now(scene)
    changed = False
    for root in props:
        repair(root)
        shown = root.get(SHOWN_KEY)
        if shown == part:
            continue
        if shown is not None:
            remember(root)
        want = resolve(parts_of(root), part)
        if want is not None and not _same(want, _entry_now(root)):
            changed = _place(root, want) or changed
        root[SHOWN_KEY] = part
    return changed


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
    d = parts_of(root)
    if not d and carrier(root)[0] is not None:
        d["*"] = _entry_now(root)      # a prop attached before 2.5.52: that bone stays the default
    root.parent = rig
    root.parent_type = 'BONE'
    root.parent_bone = bone
    root.matrix_parent_inverse = Matrix.Identity(4)
    context.view_layer.update()
    root.matrix_world = world
    root["ssf_prop_point"] = f"{bone} and {bone2}" if bone2 else bone
    context.view_layer.update()
    # 2.5.52: this bone is for the part shown now (Start, Loop or End); the others keep theirs
    part = part_now(context.scene)
    d[part] = _entry_now(root)
    _save_parts(root, d)
    root[SHOWN_KEY] = part
    return part


def detach(context, root):
    """Off its bone. With parts (2.5.52): this part's own bone is forgotten and the part takes the
    bone of the part before it; the last one gone, it comes off and stays where it is.
    Returns the bone entry it rides now, or None."""
    root = prop_root(root)
    if root is None or root.parent is None:
        return None
    d = parts_of(root)
    if d:
        part = part_now(context.scene)
        d.pop(part, None)
        if part == "" or not any(k in d for k in ORDER + ("",)):
            d.pop("*", None)
        if d:
            _save_parts(root, d)
            want = resolve(d, part)
            _place(root, want)
            root[SHOWN_KEY] = part
            context.view_layer.update()
            return want
        del root[PARTS_KEY]
        if SHOWN_KEY in root:
            del root[SHOWN_KEY]
    world = root.matrix_world.copy()
    root.parent = None
    root.matrix_world = world
    if "ssf_prop_point" in root:
        del root["ssf_prop_point"]
    context.view_layer.update()
    return None


def carrier(root):
    """(rig, bone) the prop rides, or (None, '')."""
    if root is not None and root.parent is not None and root.parent.type == 'ARMATURE' \
            and root.parent_type == 'BONE' and root.parent_bone in root.parent.pose.bones:
        return root.parent, root.parent_bone
    return None, ""


def ridden_bones(armature):
    """Bones of this rig that carry a prop (in any part, 2.5.52)."""
    out = {o.parent_bone for o in armature.children
           if is_prop(o) and o.parent_type == 'BONE' and o.parent_bone}
    for o in bpy.data.objects:
        if is_prop(o):
            out.update(e.get("bone") for e in parts_of(o).values()
                       if isinstance(e, dict) and e.get("bone") and rig_for(o, e) == armature)
    return sorted(out)


def offset_of(root):
    """(position, rotation in degrees XYZ, scale): the prop in its bone's frame (head), as OSF's
    attach takes them. Blender units are metres; the game's node axes are assumed to be the
    bone's (unverified in game)."""
    rig, bone = carrier(root)
    if rig is None:
        return None
    return _offset(bone_world(rig, bone).inverted() @ root.matrix_world)


def _offset(local):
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
    return root.get(ID_KEY, "prop"), _osf(root, bone, off)


def _osf(root, bone, off):
    from .operators import clean_name
    pos, rot, scale = off
    entry = {"source": {"form": root.get(FORM_KEY) or ""},
             "attachmentNode": clean_name(bone), "position": pos, "rotation": rot}
    if abs(scale - 1.0) > 1e-4:
        entry["scale"] = scale
    return entry


def part_entries(root, roles):
    """{part: (role, entry)} for start, loop and end from the prop's parts (2.5.52); {} without
    parts. What he did in the part shown is kept first."""
    remember(root)
    d = parts_of(root)
    out = {}
    if not d:
        return out
    for part in ORDER:
        e = resolve(d, part)
        rig = rig_for(root, e)
        if rig is None:
            continue
        out[part] = (role_for(rig, roles), _osf(root, e["bone"], _offset(_matrix(e["local"]))))
    return out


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
    """([(prop id, role, entry, {part: (role, entry)})], notes, problems) for every prop carried by a bone (references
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
            problems.append(f"prop '{pid}' has no Form: type its item's form in Attach > 5. Props "
                            f"(Plugin.esm|0xHEX; the pump's is {PRESETS['PUMP'][4]})")
            continue
        if not FORM_RE.match(form):
            problems.append(f"prop '{pid}': Form '{form}' is not Plugin.esm|0xHEX")
            continue
        entry["source"] = {"form": form}
        by_part = part_entries(root, roles)
        for _r, e in by_part.values():
            e["source"] = {"form": form}
        out.append((pid, role, entry, by_part))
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
            part = attach(context, s.ssf_prop_pick, s.ssf_prop_rig, s.ssf_prop_bone, s.ssf_prop_bone2, s.ssf_prop_snap)
        except ValueError as err:
            self.report({'WARNING'}, str(err))
            return {'CANCELLED'}
        self.report({'INFO'}, f"{s.ssf_prop_pick.name} rides {s.ssf_prop_rig.name} / {s.ssf_prop_bone}"
                              + (f" in the {PART_LABEL[part]}" if part else ""))
        return {'FINISHED'}


class SSF_OT_DetachProp(bpy.types.Operator):
    """Take the prop off its bone; it stays where it is"""
    bl_idname = "scene_forge.detach_prop"
    bl_label = "Detach Prop"
    bl_options = {'REGISTER', 'UNDO'}

    prop_name: bpy.props.StringProperty()

    def execute(self, context):
        now = detach(context, bpy.data.objects.get(self.prop_name))
        if now is not None:
            self.report({'INFO'}, f"{self.prop_name}: in this part it now takes {now.get('bone')} from the part before")
        return {'FINISHED'}


class SSF_OT_SelectProp(bpy.types.Operator):
    """Select the prop (its root, the part to move and turn) so G and R move it; it keeps where you put it, per part"""
    bl_idname = "scene_forge.select_prop"
    bl_label = "Select Prop"
    bl_options = {'REGISTER', 'UNDO'}

    prop_name: bpy.props.StringProperty()

    def execute(self, context):
        root = bpy.data.objects.get(self.prop_name)
        if root is None or root.name not in context.view_layer.objects:
            return {'CANCELLED'}
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        for o in context.view_layer.objects:
            o.select_set(False)
        root.hide_set(False)
        root.select_set(True)
        context.view_layer.objects.active = root
        context.scene.ssf_prop_pick = root
        self.report({'INFO'}, f"{root.name} selected: G moves it, R turns it (in the 3D view)")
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


def draw_import(box, context):
    """Bring a prop in (SF Model)."""
    s = context.scene
    col = look.fields(box)
    col.prop(s, "ssf_prop_preset", text="Model")
    if s.ssf_prop_preset == 'PATH':
        col.prop(s, "ssf_prop_path", text="Path")
        col.prop(s, "ssf_prop_path_reference", text="Reference only (never carried)")
    look.button(box, "scene_forge.import_prop", icon='IMPORT')


def draw_props(box, context):
    """Props on bones, in their section of Attach."""
    s = context.scene
    props = props_in(s)
    if not props:
        look.note(box, context, "No props in this file. Bring one in on SF Model.", 'INFO')
        return
    sub = look.group(box, "Put a Prop on a Bone", 'LINKED')
    col = look.fields(sub)
    col.prop(s, "ssf_prop_pick", text="Prop")
    col.prop(s, "ssf_prop_rig", text="Rig")
    if s.ssf_prop_rig is not None and s.ssf_prop_rig.type == 'ARMATURE':
        col.prop_search(s, "ssf_prop_bone", s.ssf_prop_rig.pose, "bones", text="Bone")
        col.prop_search(s, "ssf_prop_bone2", s.ssf_prop_rig.pose, "bones", text="And Bone (halfway)")
    col.prop(s, "ssf_prop_snap", text="On the bone (else keeps where it is)")
    look.button(sub, "scene_forge.attach_prop", icon='LINKED')
    box = look.group(box, f"Props in This File ({len(props)})", 'OBJECT_DATA')
    for root in props:
        one = box.box().column()
        row = one.row()
        rig, bone = carrier(root)
        if root.get(ROLE_KEY) == 'REFERENCE':
            row.label(text=f"{root.name}: reference, never exported", icon='MESH_CUBE')
            continue
        if rig is None:
            row.label(text=f"{root.name}: on no bone", icon='OBJECT_DATA')
            row.operator("scene_forge.select_prop", text="", icon='RESTRICT_SELECT_OFF').prop_name = root.name
            continue
        row.label(text=f"{root.name} on {utils.actor_label(_top(rig))} / {bone}", icon='LINKED')
        row = row.row(align=True)
        row.operator("scene_forge.select_prop", text="", icon='RESTRICT_SELECT_OFF').prop_name = root.name
        row.operator("scene_forge.copy_prop_osf", text="", icon='COPYDOWN').prop_name = root.name
        row.operator("scene_forge.detach_prop", text="", icon='X').prop_name = root.name
        d = parts_of(root)
        if d:
            words = []
            for p in ORDER:
                e = resolve(d, p)
                own = p in d
                words.append(f"{PART_LABEL[p]}: {e.get('bone') if e else '-'}" + ("" if own else " (as before)"))
            one.label(text="   ".join(words))
        look.fields(one).prop(root, f'["{FORM_KEY}"]', text="Form")
        pos, rot, scale = offset_of(root)
        look.note(one, context, f"offset {pos} m, rot {rot} deg" + (f", scale {scale}" if abs(scale - 1) > 1e-4 else ""))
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


classes = (SSF_OT_ImportProp, SSF_OT_AttachProp, SSF_OT_DetachProp, SSF_OT_SelectProp, SSF_OT_CopyPropOSF)
