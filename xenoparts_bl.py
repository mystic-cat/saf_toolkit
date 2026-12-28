"""Xeno parts in Blender (2.5.87): put a cover and a part from the add-on's library on the creature being
worked on, place and size them by hand, and save that placement for the species and the combination.

In the scene: one empty, the pair's handle, rides the creature's hip bone; the cover's rig and the part's
rig are its children, each with its meshes. Moving the handle moves both; moving a rig moves that piece.
His ask (12-28): "the stellar forge toolkit can import the two assets while I'm working with a model.
I can position, place, size, etc. That way I have drop down choosers for the whole part created."
"""
import json
import math

import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

from . import look
from . import utils
from . import xenoparts

KEY = "ssf_xeno"               # on every object of a pair: "pair", "cover", "part" or "mesh"
PIECE_KEY = "ssf_xeno_piece"   # on a rig: the library key
POSE_KEY = "ssf_xeno_poses"    # on a rig: the stowed and out poses
STATE_KEY = "ssf_xeno_state"   # on the pair
TINT_KEY = "ssf_xeno_tint"     # on the pair
RIM_GROUP = "SSF_Rim"
TINT_NODE = "SSF Tint"
FIT_MOD = "SSF Fit Edge"
FIT_DEPTH = 0.003              # metres the fitted edge sits under the body's skin
TUCK_MOD = "SSF Fit Tuck"       # second step of the fit: any fully held point still outside the skin goes under it
FULL_GROUP = "SSF_RimFull"
KINDS = ("cover", "part")
FORWARD_BONES = ("C_Chest", "C_chest", "C_Spine2", "C_spine2", "C_Spine1", "C_spine1", "C_Spine", "C_spine",
                 "C_Neck", "C_neck", "C_Head", "C_head")

_lib = None
_items = {"cover": [], "part": [], "tint": []}   # Blender needs the enum strings kept alive


def library():
    global _lib
    if _lib is None:
        _lib = xenoparts.load_library()
    return _lib


def is_xeno(obj):
    return obj is not None and KEY in obj


def _piece_items(kind):
    def items(_self, _context):
        out = [(xenoparts.NONE, "None", f"No {kind}")]
        out += [(p["key"], p["label"], f"{p['label']} ({p['points']} points)") for p in xenoparts.pieces(library(), kind)]
        _items[kind][:] = out
        return out
    return items


def _tint_items(_self, _context):
    out = [(k, v.get("label", k), "The colour of the part and of a cover's inner flesh") for k, v in library()["tints"].items()]
    out = out or [("default", "Default", "")]
    _items["tint"][:] = out
    return out


# ---- finding things ----

def target(context):
    """(top, armature) of the model being worked on, or (None, None)."""
    scene = context.scene
    top = scene.objects.get(scene.ssf_export_target or "")
    if top is None or is_xeno(top):
        return None, None
    return top, utils.find_armature_in_hierarchy(top)


def hip_bone(arm):
    for name in xenoparts.HIP_BONES:
        if name in arm.pose.bones:
            return name
    low = {b.name.lower(): b.name for b in arm.pose.bones}
    return next((low[n] for n in sorted(low) if "hips" in n), "")


def pair_of(arm):
    if arm is None:
        return None
    return next((o for o in arm.children if o.get(KEY) == "pair"), None)


def rigs_of(pair):
    """{"cover": rig, "part": rig} of what the pair has."""
    return {o.get(KEY): o for o in pair.children if o.get(KEY) in KINDS} if pair is not None else {}


def meshes_of(rig):
    return [o for o in rig.children if o.type == 'MESH']


def body_meshes(top):
    return [o for o in top.children_recursive if o.type == 'MESH' and not is_xeno(o) and not is_xeno(o.parent)]


def species_of(top):
    return utils.species_name(top) or utils._clean(top.name)


def bone_world(arm, bone):
    return arm.matrix_world @ arm.pose.bones[bone].matrix


def _flat(m):
    return [v for row in m for v in row]


def _matrix(values):
    return Matrix([values[0:4], values[4:8], values[8:12], values[12:16]])


# ---- placing ----

def guess_place(context, top, arm, bone):
    """Where a pair goes on a species nobody has placed yet: on the underside straight below the
    hips, the part pointing down and its front to the creature's head."""
    hips = (arm.matrix_world @ arm.pose.bones[bone].head)
    fwd = None
    for name in FORWARD_BONES:
        if name in arm.pose.bones:
            d = (arm.matrix_world @ arm.pose.bones[name].head) - hips
            d.z = 0.0
            if d.length > 1e-4:
                fwd = d.normalized()
                break
    if fwd is None:
        fwd = Vector((0.0, -1.0, 0.0))
    size = sum(arm.matrix_world.to_scale()) / 3.0
    at = hips - Vector((0.0, 0.0, 0.3 * size))
    dg = context.evaluated_depsgraph_get()
    best = None
    for mesh in body_meshes(top):
        try:
            tree = BVHTree.FromObject(mesh, dg)
        except Exception:
            continue
        inv = mesh.matrix_world.inverted()
        start = inv @ (hips - Vector((0.0, 0.0, 10.0 * size)))
        end = inv @ hips
        hit = tree.ray_cast(start, (end - start).normalized(), (end - start).length)
        if hit[0] is not None:
            world = mesh.matrix_world @ hit[0]
            if best is None or world.z < best.z:
                best = world
    if best is not None:
        at = best
    z = Vector((0.0, 0.0, -1.0))
    x = fwd.cross(z).normalized()
    m = Matrix((x, fwd, z)).transposed().to_4x4()
    return Matrix.Translation(at) @ m @ Matrix.Diagonal((size, size, size, 1.0))


def make_pair(context, top, arm, bone):
    pair = bpy.data.objects.new(utils.unique_name(f"{top.name} Xeno Parts"), None)
    pair.empty_display_type = 'ARROWS'
    pair.empty_display_size = 0.12
    pair[KEY] = "pair"
    (top.users_collection[0] if top.users_collection else context.scene.collection).objects.link(pair)
    pair.parent = arm
    pair.parent_type = 'BONE'
    pair.parent_bone = bone
    return pair


def append_piece(context, lib_piece, pair):
    """The piece's rig and meshes from the library, under the pair. Returns the rig."""
    path = xenoparts.piece_file(lib_piece)
    try:
        with bpy.data.libraries.load(path, link=False) as (src, dst):
            dst.objects = list(src.objects)
    except OSError as err:
        raise xenoparts.XenoError(f"the library file for {lib_piece['label']} cannot be read: {err}")
    got = [o for o in dst.objects if o is not None]
    rig = next((o for o in got if o.type == 'ARMATURE'), None)
    if rig is None:
        for o in got:
            bpy.data.objects.remove(o)
        raise xenoparts.XenoError(f"the library file for {lib_piece['label']} has no rig in it")
    col = pair.users_collection[0]
    for o in got:
        col.objects.link(o)
    rig.name = utils.unique_name(f"{pair.name} {lib_piece['label']}")
    rig[KEY] = lib_piece["kind"]
    rig[PIECE_KEY] = lib_piece["key"]
    rig.parent = pair
    rig.matrix_parent_inverse = Matrix.Identity(4)
    rig.matrix_basis = Matrix.Identity(4)
    for o in got:
        if o is not rig:
            o[KEY] = "mesh"
    return rig


def remove_rig(rig):
    for o in list(rig.children_recursive) + [rig]:
        data = o.data
        bpy.data.objects.remove(o, do_unlink=True)
        if data is not None and data.users == 0:
            (bpy.data.meshes if isinstance(data, bpy.types.Mesh) else bpy.data.armatures).remove(data)


def apply_state(rig, state):
    """Stowed or out: each bone's own move from rest, as the library keeps it. Nothing is keyed."""
    try:
        poses = json.loads(rig.get(POSE_KEY, "{}")).get(state, {})
    except ValueError:
        poses = {}
    for pb in rig.pose.bones:
        pb.matrix_basis = _matrix(poses[pb.name]) if pb.name in poses else Matrix.Identity(4)


def apply_tint(rigs, tint):
    hue, sat, val = xenoparts.tint_values(library(), tint)
    for rig in rigs:
        for mesh in meshes_of(rig):
            for mat in mesh.data.materials:
                node = mat.node_tree.nodes.get(TINT_NODE) if mat is not None and mat.node_tree else None
                if node is not None:
                    node.inputs["Hue"].default_value = hue
                    node.inputs["Saturation"].default_value = sat
                    node.inputs["Value"].default_value = val


def fit_is_on(rig):
    return any(FIT_MOD in o.modifiers for o in meshes_of(rig)) if rig is not None else False


def nearest_body(top, point):
    best, best_d = None, None
    for mesh in body_meshes(top):
        ok, where, _n, _i = mesh.closest_point_on_mesh(mesh.matrix_world.inverted() @ point)
        if ok:
            d = ((mesh.matrix_world @ where) - point).length
            if best_d is None or d < best_d:
                best, best_d = mesh, d
    return best


def set_fit(top, rig, on):
    """Pull the cover's edge onto the body's skin (a live modifier, so it follows his moves), or stop."""
    done = 0
    for mesh in meshes_of(rig):
        for name in (FIT_MOD, TUCK_MOD):
            old = mesh.modifiers.get(name)
            if old is not None:
                mesh.modifiers.remove(old)
        if not on or RIM_GROUP not in mesh.vertex_groups:
            continue
        body = nearest_body(top, rig.matrix_world.translation)
        if body is None:
            raise xenoparts.XenoError("the model has no body mesh to fit the edge to")
        mod = mesh.modifiers.new(FIT_MOD, 'SHRINKWRAP')
        mod.target = body
        # 2.5.88: straight along the cover's own in-and-out axis, not to the nearest skin: the nearest skin
        # pulled the edge sideways into folds and tore the doubled walls apart
        mod.wrap_method = 'PROJECT'
        mod.use_project_x = mod.use_project_y = False
        mod.use_project_z = True
        mod.use_negative_direction = True      # toward the body only: an edge already under the skin stays there
        mod.use_positive_direction = False
        mod.cull_face = 'BACK'                  # never onto the skin's inside: that dragged tucked points deep in
        mod.project_limit = 0.30                # a cover held well clear of the body still reaches it
        mod.offset = -FIT_DEPTH                 # just under the skin: an edge lying in the skin flickers through it
        mod.vertex_group = RIM_GROUP
        # where the skin is steep (the fold beside a leg) the straight pull leaves specks poking out: the
        # fully held points that are still outside go to the nearest skin, a move of a millimetre or two
        rim = mesh.vertex_groups[RIM_GROUP].index
        full = mesh.vertex_groups.get(FULL_GROUP) or mesh.vertex_groups.new(name=FULL_GROUP)
        full.remove([v.index for v in mesh.data.vertices])
        full.add([v.index for v in mesh.data.vertices if any(g.group == rim and g.weight > 0.99 for g in v.groups)], 1.0, 'REPLACE')
        tuck = mesh.modifiers.new(TUCK_MOD, 'SHRINKWRAP')
        tuck.target = body
        tuck.wrap_method = 'NEAREST_SURFACEPOINT'
        tuck.wrap_mode = 'INSIDE'
        tuck.offset = FIT_DEPTH
        tuck.vertex_group = FULL_GROUP
        done += 1
    return done


def readable(m):
    loc, rot, scale = m.decompose()
    e = rot.to_euler('XYZ')
    return {"position_m": [round(v, 5) for v in loc], "rotation_deg_xyz": [round(math.degrees(v), 3) for v in e],
            "scale": [round(v, 5) for v in scale]}


def fitted_points(context, rig):
    """Each cover mesh's points as shown now, in the cover rig's frame."""
    dg = context.evaluated_depsgraph_get()
    inv = rig.matrix_world.inverted()
    out = {}
    for mesh in meshes_of(rig):
        ev = mesh.evaluated_get(dg)
        m = inv @ ev.matrix_world
        out[utils._clean(mesh.name)] = [[round(c, 5) for c in (m @ v.co)] for v in ev.data.vertices]
    return out


# ---- operators ----

class SSF_OT_XenoAdd(bpy.types.Operator):
    """Put the chosen cover and part on the model being worked on. If it has some already, swap to the chosen ones and keep where you placed them"""
    bl_idname = "scene_forge.xeno_add"
    bl_label = "Add to Model"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        scene = context.scene
        top, arm = target(context)
        if arm is None:
            self.report({'WARNING'}, "Pick the creature as the model to work on first.")
            return {'CANCELLED'}
        bone = hip_bone(arm)
        if not bone:
            self.report({'WARNING'}, f"{top.name} has no hip bone to carry the parts.")
            return {'CANCELLED'}
        lib = library()
        want = {"cover": scene.ssf_xeno_cover, "part": scene.ssf_xeno_part}
        if all(v == xenoparts.NONE for v in want.values()):
            self.report({'WARNING'}, "Choose a cover or a part first.")
            return {'CANCELLED'}
        if context.active_object is not None and context.active_object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        context.view_layer.update()
        pair = pair_of(arm)
        rec, how, kept, fit = None, "", {}, False
        try:
            if pair is None:
                pair = make_pair(context, top, arm, bone)
                context.view_layer.update()
                rec, how = xenoparts.find(xenoparts.load_placements(), species_of(top), want["cover"], want["part"])
                if rec and rec.get("bone") in arm.pose.bones:
                    pair.matrix_world = bone_world(arm, rec["bone"]) @ _matrix(rec["pair"])
                    fit = bool(rec.get("fit_edge"))
                else:
                    rec, how = None, ""
                    pair.matrix_world = guess_place(context, top, arm, bone)
            else:
                have = rigs_of(pair)
                fit = fit_is_on(have.get("cover"))
                for kind, rig in have.items():
                    kept[kind] = rig.matrix_basis.copy()
                    if rig.get(PIECE_KEY) != want[kind]:
                        remove_rig(rig)
            have = rigs_of(pair)
            for kind in KINDS:
                if want[kind] == xenoparts.NONE or kind in have:
                    continue
                rig = append_piece(context, xenoparts.piece(lib, want[kind]), pair)
                if kind in kept:
                    rig.matrix_basis = kept[kind]
                elif rec is not None:
                    rig.matrix_basis = _matrix(rec[kind + "_local"])
                have[kind] = rig
            context.view_layer.update()
            for rig in have.values():
                apply_state(rig, scene.ssf_xeno_state)
            apply_tint(have.values(), scene.ssf_xeno_tint)
            if "cover" in have:
                set_fit(top, have["cover"], fit)
        except xenoparts.XenoError as err:
            self.report({'ERROR'}, str(err))
            return {'CANCELLED'}
        pair[STATE_KEY] = scene.ssf_xeno_state
        pair[TINT_KEY] = scene.ssf_xeno_tint
        select_only(context, pair)
        if kept:
            self.report({'INFO'}, "Swapped; your placement is kept.")
        elif rec is not None:
            said = {"exact": "this combination", "cover": "this cover", "part": "this part", "species": "this species"}[how]
            self.report({'INFO'}, f"Placed where you saved {said} on {species_of(top)}.")
        else:
            self.report({'INFO'}, f"No saved placement for {species_of(top)} yet: placed under the hips. Move it, then Save Placement.")
        return {'FINISHED'}


def select_only(context, obj):
    for o in context.view_layer.objects:
        o.select_set(False)
    if obj.name in context.view_layer.objects:
        obj.select_set(True)
        context.view_layer.objects.active = obj


class SSF_OT_XenoSelect(bpy.types.Operator):
    """Select what to move, turn or size (G, R, S): both pieces together, the cover alone or the part alone"""
    bl_idname = "scene_forge.xeno_select"
    bl_label = "Select"
    bl_options = {'REGISTER', 'UNDO'}

    which: bpy.props.EnumProperty(items=[("pair", "Both", ""), ("cover", "Cover", ""), ("part", "Part", "")])

    def execute(self, context):
        _top, arm = target(context)
        pair = pair_of(arm)
        obj = pair if self.which == "pair" else rigs_of(pair).get(self.which)
        if obj is None:
            self.report({'WARNING'}, "That is not on this model.")
            return {'CANCELLED'}
        if context.active_object is not None and context.active_object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        select_only(context, obj)
        return {'FINISHED'}


class SSF_OT_XenoFit(bpy.types.Operator):
    """Pull the cover's edge onto the body's skin, so it sits flush on a body it was not shaped for. It follows the cover as you move it. Click again to stop"""
    bl_idname = "scene_forge.xeno_fit"
    bl_label = "Fit Edge to Body"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        top, arm = target(context)
        cover = rigs_of(pair_of(arm)).get("cover")
        if cover is None:
            self.report({'WARNING'}, "This model has no cover to fit.")
            return {'CANCELLED'}
        on = not fit_is_on(cover)
        try:
            done = set_fit(top, cover, on)
        except xenoparts.XenoError as err:
            self.report({'ERROR'}, str(err))
            return {'CANCELLED'}
        if on and not done:
            self.report({'WARNING'}, "This cover has no edge to fit.")
            return {'CANCELLED'}
        self.report({'INFO'}, "The cover's edge now follows the body." if on else "The cover has its own shape again.")
        return {'FINISHED'}


class SSF_OT_XenoSave(bpy.types.Operator):
    """Save where the cover and part sit, for this species and this combination. The next time you add them to this species they go here"""
    bl_idname = "scene_forge.xeno_save"
    bl_label = "Save Placement"
    bl_options = {'REGISTER'}

    def execute(self, context):
        top, arm = target(context)
        pair = pair_of(arm)
        have = rigs_of(pair)
        if not have:
            self.report({'WARNING'}, "Add a cover or a part to the model first.")
            return {'CANCELLED'}
        context.view_layer.update()
        lib = library()
        bone = pair.parent_bone
        species = species_of(top)
        rel = bone_world(arm, bone).inverted() @ pair.matrix_world
        local = {k: (have[k].matrix_basis.copy() if k in have else Matrix.Identity(4)) for k in KINDS}
        keys = {k: (have[k].get(PIECE_KEY) if k in have else xenoparts.NONE) for k in KINDS}
        fit = fit_is_on(have.get("cover"))
        try:
            fit_file = ""
            if fit:
                fit_file = xenoparts.save_fit(species, keys["cover"], fitted_points(context, have["cover"]))
            rec = xenoparts.record(
                species, keys["cover"], keys["part"], bone, _flat(rel), _flat(local["cover"]), _flat(local["part"]),
                fit=fit, tint=context.scene.ssf_xeno_tint, fit_file=fit_file,
                readable={"pair_in_hip_bone": readable(rel), "cover_in_pair": readable(local["cover"]),
                          "part_in_pair": readable(local["part"]), "state_when_saved": context.scene.ssf_xeno_state},
                sources={k: (xenoparts.piece(lib, keys[k]) or {}).get("source", "") for k in KINDS})
            path = xenoparts.save_placement(rec)
        except (xenoparts.XenoError, OSError) as err:
            self.report({'ERROR'}, f"Not saved: {err}")
            return {'CANCELLED'}
        self.report({'INFO'}, f"Saved for {species}: {path}")
        return {'FINISHED'}


class SSF_OT_XenoRemove(bpy.types.Operator):
    """Take the cover and part off this model. Saved placements are kept"""
    bl_idname = "scene_forge.xeno_remove"
    bl_label = "Remove from Model"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        _top, arm = target(context)
        pair = pair_of(arm)
        if pair is None:
            return {'CANCELLED'}
        for rig in list(rigs_of(pair).values()):
            remove_rig(rig)
        bpy.data.objects.remove(pair, do_unlink=True)
        return {'FINISHED'}


# ---- the choosers ----

def _state_changed(self, context):
    _top, arm = target(context)
    pair = pair_of(arm)
    for rig in rigs_of(pair).values():
        apply_state(rig, self.ssf_xeno_state)
    if pair is not None:
        pair[STATE_KEY] = self.ssf_xeno_state


def _tint_changed(self, context):
    _top, arm = target(context)
    pair = pair_of(arm)
    apply_tint(rigs_of(pair).values(), self.ssf_xeno_tint)
    if pair is not None:
        pair[TINT_KEY] = self.ssf_xeno_tint


def register_props():
    S = bpy.types.Scene
    S.ssf_xeno_cover = bpy.props.EnumProperty(name="Cover", items=_piece_items("cover"),
                                              description="What the part rests in: a sheath or a mound")
    S.ssf_xeno_part = bpy.props.EnumProperty(name="Part", items=_piece_items("part"), description="The part itself")
    S.ssf_xeno_tint = bpy.props.EnumProperty(name="Colour", items=_tint_items, update=_tint_changed)
    S.ssf_xeno_state = bpy.props.EnumProperty(
        name="Shown", items=[("stowed", "Stowed", "The part hidden inside, the cover shut"),
                             ("out", "Out", "The part out, the cover open")],
        default="out", update=_state_changed)


def unregister_props():
    S = bpy.types.Scene
    for name in ("ssf_xeno_cover", "ssf_xeno_part", "ssf_xeno_tint", "ssf_xeno_state"):
        if hasattr(S, name):
            delattr(S, name)


def draw(layout, context):
    """The Xeno Parts section of SF Model."""
    if not library()["pieces"]:
        return
    body = look.section(layout, "Xeno Parts", 'MOD_SKIN', fold="xeno", closed=True)
    if body is None:
        return
    scene = context.scene
    top, arm = target(context)
    if arm is None:
        look.note(body, context, "Pick a creature as the model to work on first.", 'INFO')
        return
    pair = pair_of(arm)
    have = rigs_of(pair)
    col = look.fields(body)
    col.prop(scene, "ssf_xeno_cover", text="Cover")
    col.prop(scene, "ssf_xeno_part", text="Part")
    col.prop(scene, "ssf_xeno_tint", text="Colour")
    same = have and all((have[k].get(PIECE_KEY) if k in have else xenoparts.NONE) == getattr(scene, "ssf_xeno_" + k) for k in KINDS)
    if not same:
        look.button(body, "scene_forge.xeno_add", "Swap to These" if have else "Add to Model", 'IMPORT', main=True)
    if not have:
        look.tip(body, context, "Adds the cover and part under the hips. A species you saved before gets them where you put them.")
        return
    row = look.fields(body).row(align=True)
    row.prop(scene, "ssf_xeno_state", expand=True)
    sub = look.group(body, "Move, Turn, Size", 'ORIENTATION_GIMBAL')
    row = look.buttons(sub)
    row.operator("scene_forge.xeno_select", text="Both").which = "pair"
    if "cover" in have:
        row.operator("scene_forge.xeno_select", text="Cover").which = "cover"
    if "part" in have:
        row.operator("scene_forge.xeno_select", text="Part").which = "part"
    look.tip(sub, context, "Pick what to move, then G to move, R to turn, S to size.")
    if "cover" in have:
        on = fit_is_on(have["cover"])
        row = look.buttons(body)
        row.operator("scene_forge.xeno_fit", text="Fit Edge to Body", icon='MOD_SHRINKWRAP', depress=on)
    look.button(body, "scene_forge.xeno_save", f"Save Placement for {species_of(top)}", 'FILE_TICK', main=True)
    look.button(body, "scene_forge.xeno_remove", "Remove from Model", 'TRASH')


classes = (SSF_OT_XenoAdd, SSF_OT_XenoSelect, SSF_OT_XenoFit, SSF_OT_XenoSave, SSF_OT_XenoRemove)
