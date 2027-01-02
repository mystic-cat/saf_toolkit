"""Xeno parts in Blender (2.5.89): put a cover and a part from the add-on's library on the creature being
worked on, place and size them by hand, and save that placement for the species and the combination.

In the scene: one empty, the pair's handle, rides the creature's hip bone; the cover's rig and the part's
rig are its children, each with its meshes. Moving the handle moves both; moving a rig moves that piece.
His ask (12-28): "the stellar forge toolkit can import the two assets while I'm working with a model.
I can position, place, size, etc. That way I have drop down choosers for the whole part created."
"""
import json
import math
import os
import re
import shutil
import subprocess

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
FIT_ATTR = "ssf_fit_h"         # on a cover's points: the height above the skin it was shaped on (the library tool writes it)
ROOM_ATTR = "ssf_fit_room"   # on the outer layer's points: how wide the band the fit works in is there (piece units)
FIT_SQUEEZE = 0.5            # the fit may lift the edge by this share of that width, no more
UNDER_ATTR = "ssf_fit_under"   # on the same points: how far below the unmoved part each hangs
FIT_SHOULDER = 1.5
LEAD_ATTR = "ssf_fit_lead"     # on a point of a rim's underside: the point of its outside it moves with
LEAD_REACH = 0.03              # how far above it that outside point may lie (piece units)
LEAD_SIDE = 0.012              # and how far to the side
LEAD_UNDER = 0.35              # a point facing away by less than this is the lip's side or underside: it follows
LEAD_FACING = 0.5              # a point facing away from the body by more than this (its normal's z) is the outside
EASE_ATTR = "ssf_fit_ease"     # 1 on a sheath's wall between its edge and the part the fit leaves alone: the move is evened out there
EASE_TURNS = 6
EASE_PAST = 0.02
TWIN_ATTR = "ssf_fit_twin"     # on a point of the back-face layer: the point it lies on, whose move it takes exactly
FIT_TIP = 0.5        # a face the fit tips further than this (the cosine: 60 degrees) moves as one piece instead
FIT_MARGIN, FIT_REACH = 0.06, 0.30  # the fit looks for the skin from this far outside where it was, this far in
MOVE_ATTR, REST_ATTR = "ssf_fit_move", "ssf_fit_rest"   # written by the fit on the outer layer for the inner one
GROUP_KEY = "ssf_xeno_group"   # on the pair: which of the species' two placements it is
GROUP_LABEL = {"housing": "Cover and Part", "opening": "Y Mound"}
KINDS = ("cover", "part")
FORWARD_BONES = ("C_Chest", "C_chest", "C_Spine2", "C_spine2", "C_Spine1", "C_spine1", "C_Spine", "C_spine",
                 "C_Neck", "C_neck", "C_Head", "C_head")

_lib = None
_items = {"cover": [], "part": [], "tint": [], "gender": []}   # Blender needs the enum strings kept alive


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
        out += [(p["key"], p["label"], f"{p['label']} ({p['points']} points)") for p in xenoparts.pieces(library(), kind)
                if p.get("group", "housing") != "opening"]      # the Y mound has its own group: never beside a part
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
    found = next((low[n] for n in sorted(low) if "hips" in n), "")
    return found or next((n for n in xenoparts.OTHER_ANCHORS if n in arm.pose.bones), "")


def anchor_point(arm, bone):
    """Where on the creature the anchor bone's starting spot is looked for: the bone's head, or for a body
    bone picked as 'between two bones', half way to the next one."""
    at = arm.matrix_world @ arm.pose.bones[bone].head
    other = xenoparts.MID_ANCHORS.get(bone)
    if other and other in arm.pose.bones:
        at = (at + arm.matrix_world @ arm.pose.bones[other].head) / 2.0
    return at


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
    return xenoparts.xeno_species(utils.species_name(top) or utils._clean(top.name), utils.get_race_stamp(top))


def bone_world(arm, bone):
    return arm.matrix_world @ arm.pose.bones[bone].matrix


CARRY_NEAR = (0.14, 0.25, 0.5)     # the skin looked at round a piece, by its size; the wider ones only when it hangs off the body
CARRY_POINTS = 8                   # fewer skin points than this say nothing
CARRY_BETTER = 0.75                # a save changes bone only when the new one leaves less than this share of the slip


def _can_carry(name):
    """A bone a piece in the middle of the body may hang on: not one of a left and right pair, not a helper."""
    return not (name.startswith(("L_", "R_", "LookAt")) or name.endswith(("_L", "_R")) or "Twist" in name)


def carry_slip(arm, top, pair):
    """{bone: slip} for the bones this pair could hang on: how far, in metres for each radian, the skin under it
    would slide from it when the creature's joints turn (each joint and direction counted alike). Worked out from
    the skin's own weights, in the pose the creature stands in. Empty when no skin is near."""
    import numpy as np
    at = np.array(pair.matrix_world.translation)
    size = sum(abs(v) for v in pair.matrix_world.to_scale()) / 3.0
    bones = arm.data.bones
    dg = bpy.context.evaluated_depsgraph_get()
    skins = []
    for body in body_meshes(top):
        n = len(body.data.vertices)
        ev = body.evaluated_get(dg)
        mesh = ev.data if len(ev.data.vertices) == n else body.data
        co = np.empty(n * 3)
        mesh.vertices.foreach_get("co", co)
        m = np.array(body.matrix_world)
        co = co.reshape(n, 3) @ m[:3, :3].T + m[:3, 3]
        skins.append((body, co, np.linalg.norm(co - at, axis=1)))
    for near in CARRY_NEAR:
        points, weights = [], []
        for body, co, far in skins:
            names = {g.index: g.name for g in body.vertex_groups}
            for i in np.nonzero(far < near * size)[0]:
                w = {names[g.group]: g.weight for g in body.data.vertices[int(i)].groups
                     if g.weight > 0.0 and names.get(g.group) in bones}
                total = sum(w.values())
                if total > 0.0:
                    points.append(co[i])
                    weights.append({k: v / total for k, v in w.items()})
        if len(points) >= CARRY_POINTS:
            break
    else:
        return {}
    points = np.array(points)
    share, turned = {}, {}             # share: of the skin here each bone carries; turned: how much of each point a joint moves
    for i, w in enumerate(weights):
        for name, v in w.items():
            share[name] = share.get(name, 0.0) + v / len(weights)
            b = bones[name]
            while b is not None:
                turned.setdefault(b.name, np.zeros(len(points)))[i] += v
                b = b.parent
    skin_bones = {g.name for body, _c, _f in skins for g in body.vertex_groups}
    could = {n for n in turned if n in skin_bones and _can_carry(n) and (share.get(n, 0.0) > 0.02 or n not in share)}
    if pair.parent_bone in bones:
        could.add(pair.parent_bone)
    above = {}
    for name in could:
        b, up = bones[name], set()
        while b is not None:
            up.add(b.name)
            b = b.parent
        above[name] = up
    joints = set(turned).union(*above.values()) if above else set()
    world = arm.matrix_world
    reach = {}                         # squared distance a point moves for a small turn, summed over the three directions
    for j in joints:
        arm_to = points - np.array(world @ arm.pose.bones[j].head)
        reach[j] = 2.0 * (arm_to ** 2).sum(axis=1)
    none = np.zeros(len(points))
    return {name: float(np.sqrt(sum(((turned.get(j, none) - (j in up)) ** 2 * reach[j]).mean() for j in joints)))
            for name, up in above.items()}


def best_bone(arm, top, pair):
    """The bone this pair should hang on: the one it is on, unless another keeps it clearly closer to its skin."""
    now = pair.parent_bone
    slip = carry_slip(arm, top, pair)
    if not slip:
        return now
    best = min(sorted(slip), key=slip.get)
    return best if now not in slip or slip[best] < CARRY_BETTER * slip[now] else now


def hang_on(context, arm, pair, bone):
    """Move the pair to another bone; it stays exactly where it is."""
    where = pair.matrix_world.copy()
    pair.parent_bone = bone
    context.view_layer.update()
    pair.matrix_world = where
    context.view_layer.update()


def _flat(m):
    return [v for row in m for v in row]


def _matrix(values):
    return Matrix([values[0:4], values[4:8], values[8:12], values[12:16]])


# ---- placing ----

def guess_place(context, top, arm, bone):
    """Where a pair goes on a species nobody has placed yet: on the underside straight below the
    hips, the part pointing down and its front to the creature's head."""
    hips = anchor_point(arm, bone)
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
    # 2.5.112: as three angles, a pair squared on the midline (the middle angle exactly a quarter turn) came
    # back from a saved placement turned by up to 14 degrees: 158 of his 232 saves did
    pair.rotation_mode = 'QUATERNION'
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


def _stow_in_view(rig, kept):
    """A part its cover never hides, stowed: shorter and thinner, and hanging down in a curve (2.5.110, his
    ruling on the permanent sheath: the part reduces by about half in length and 30% in thickness and droops)."""
    for mesh in meshes_of(rig):
        mesh.hide_viewport = mesh.hide_render = False
    chain = [n for n in ("XP1_Chain_01", "XP1_Chain_02", "XP1_Chain_03", "XP1_Chain_04", "XP1_Chain_05") if n in rig.pose.bones]
    if not chain:
        return
    down = rig.matrix_world.to_3x3().inverted() @ Vector((0.0, 0.0, -1.0))      # which way it hangs, in the part's own space
    droop = list(kept.get("droop_deg", ())) + [0.0] * len(chain)
    shrink = Matrix.Diagonal((float(kept.get("thick", 1.0)), float(kept.get("length", 1.0)), float(kept.get("thick", 1.0)), 1.0))
    for n, name in enumerate(chain):
        bone = rig.data.bones[name]
        rest = bone.matrix_local.to_3x3()
        along = rest.col[1].normalized()
        axis = along.cross(down)
        turn = Matrix.Identity(4)
        if axis.length > 1e-4 and droop[n]:
            turn = (rest.inverted() @ Matrix.Rotation(math.radians(droop[n]), 3, axis.normalized()) @ rest).to_4x4()
        rig.pose.bones[name].matrix_basis = turn @ shrink if n == 0 else turn


def apply_state(rig, state, cover=None, housed=True):
    """Stowed or out: each bone's own move from rest, as the library keeps it. Nothing is keyed.
    cover: the library entry of the cover a part is housed in. Under a mound the part leaves the opening
    straight down and bends to the front (2.5.90: it ran straight on through the mound's side)."""
    try:
        poses = json.loads(rig.get(POSE_KEY, "{}")).get(state, {})
    except ValueError:
        poses = {}
    for pb in rig.pose.bones:
        pb.matrix_basis = _matrix(poses[pb.name]) if pb.name in poses else Matrix.Identity(4)
    kept = (cover or {}).get("part_stowed") if state == "stowed" else None
    if rig.get(KEY) != "part":
        # a cover its part never leaves closes its mouth round the smaller part (2.5.110, his ruling)
        if kept and housed and "XP1_Open" in rig.pose.bones:
            m = float(kept.get("mouth", 1.0))
            rig.pose.bones["XP1_Open"].matrix_basis = Matrix.Diagonal((m, 1.0, m, 1.0))
        return
    if kept:
        _stow_in_view(rig, kept)
        return
    # the part's stowed pose was shaped for the slit sheath and poked out of every other cover; in game the
    # stowed model keeps the part inside the body, so here it is simply not drawn
    for mesh in meshes_of(rig):
        mesh.hide_viewport = mesh.hide_render = (state == "stowed")
    out = (cover or {}).get("part_out")
    chain = [b for b in ("XP1_Chain_01", "XP1_Chain_02", "XP1_Chain_05") if b in rig.data.bones]
    if state != "out" or not out or len(chain) < 3:
        return
    bones = rig.data.bones
    axis = (bones[chain[2]].head_local - bones[chain[0]].head_local).normalized()
    turn = 90.0 - math.degrees(math.atan2(axis.z, axis.y))       # to point out of the body
    bend = float(out.get("bend_deg", 35.0))
    seg = bones[chain[1]].head_local.dot(axis)
    sh = float(out.get("opening_along", 0.0)) + 0.010
    fh = sh / seg if seg > 1e-6 else 0.0
    ra = math.radians(bend)
    slide = (1 - fh) * sh * math.sin(ra) + fh * (seg * math.sin(ra) - (seg - sh) * math.sin(2 * ra))   # keeps it centred in the opening
    for name, deg, move in ((chain[0], turn - bend, Vector((0.0, -slide, 0.0))), (chain[1], -bend, None)):
        rest = bones[name].matrix_local.to_3x3()
        quat = (rest.inverted() @ Matrix.Rotation(math.radians(deg), 3, 'X') @ rest).to_quaternion()
        loc = rest.inverted() @ move if move is not None else Vector()
        rig.pose.bones[name].matrix_basis = Matrix.LocRotScale(loc, quat, None)


def pose_pair(pair, state):
    have = rigs_of(pair)
    cover = xenoparts.piece(library(), have["cover"].get(PIECE_KEY)) if "cover" in have else None
    for rig in have.values():
        apply_state(rig, state, cover, "part" in have)
    if has_handles(have.get("part")):
        rig = have["part"]
        _handle_ik(rig, False)      # the state's own pose first, then the handles go to where it left the chain
        settle_handles(bpy.context, rig)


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


def fit_body(mesh):
    """The body a fitted cover mesh follows, or None."""
    mod = mesh.modifiers.get(FIT_MOD)
    nodes = mod.node_group.nodes if mod is not None and mod.node_group is not None else {}
    if "Lead" in nodes:
        return fit_body(nodes["Lead"].inputs[0].default_value)
    return nodes["Body"].inputs[0].default_value if "Body" in nodes else None


def _fit_room(mesh):
    """Store on a cover's points how wide the band the fit works in is where each lies: the distance to the
    nearest point the fit never moves, plus the distance to the nearest point of the edge itself. Found once,
    when the fit is switched on."""
    from mathutils.kdtree import KDTree
    index = mesh.vertex_groups[RIM_GROUP].index
    weight = [next((g.weight for g in v.groups if g.group == index), 0.0) for v in mesh.data.vertices]

    def tree_of(points):
        tree = KDTree(len(points))
        for i, co in enumerate(points):
            tree.insert(co, i)
        tree.balance()
        return tree
    still = [v.co for v, w in zip(mesh.data.vertices, weight) if w <= 0.01]
    edge = [v.co for v, w in zip(mesh.data.vertices, weight) if w >= 0.99]
    room = [1.0] * len(weight)          # a cover the fit moves all of has nothing to hold on to
    under = [1.0] * len(weight)
    if still and edge:
        calm, rim = tree_of(still), tree_of(edge)
        for i, v in enumerate(mesh.data.vertices):
            near = calm.find(v.co)
            room[i] = near[2] + rim.find(v.co)[2]
            under[i] = max(0.0, near[0].z - v.co.z)      # how far below the unmoved part it hangs
    attrs = mesh.data.attributes
    for name, values in ((ROOM_ATTR, room), (UNDER_ATTR, under)):
        attr = attrs.get(name) or attrs.new(name, 'FLOAT', 'POINT')
        attr.data.foreach_set("value", values)
    # A rim has an outside and an underside, a few millimetres apart. Each found its own move and its own
    # limits, so on a steep body the underside travelled less than the outside over it and came through it:
    # dark slivers at the rim (2.5.114, measured on the Akila Apex sheath: outside 45 mm, underside 26 to 37).
    # A point of the underside moves exactly as the outside point over it does.
    lead = list(range(len(weight)))
    # only on a cover whose rim is such a lip (the sheaths): on a mound or dome the same rule tipped more
    # faces than it saved (measured on his 106 fitted covers, 12-29)
    piece = xenoparts.piece(library(), mesh.parent.get(PIECE_KEY) if mesh.parent is not None else "") or {}
    twin = list(range(len(weight)))
    tops = [(i, v) for i, v in enumerate(mesh.data.vertices) if weight[i] > 0.01 and v.normal.z > LEAD_FACING] if piece.get("rim_under") else []
    if tops:
        over = tree_of([v.co for _i, v in tops])
        for i, v in enumerate(mesh.data.vertices):
            if weight[i] <= 0.01 or v.normal.z > LEAD_UNDER:
                continue
            for _co, k, _dist in over.find_n(v.co, 8):             # the nearest outside point that lies over it
                top = tops[k][1]
                if 0.0 < top.co.z - v.co.z <= LEAD_REACH and (top.co.xy - v.co.xy).length <= LEAD_SIDE:
                    lead[i] = tops[k][0]
                    break
    if piece.get("rim_under"):
        # the sheath's wall is drawn twice, a second layer facing in on the very same points: each of those
        # takes the move of the point it lies on, exactly, or the one shows through the other (dark streaks
        # down the flank, measured on the Akila Apex)
        every = tree_of([v.co for v in mesh.data.vertices])
        for i, v in enumerate(mesh.data.vertices):
            if weight[i] <= 0.01:
                continue
            same = [k for _co, k, _d in every.find_range(v.co, 1e-5) if k != i]
            if same and min(same) < i:
                twin[i] = min(same)
    # up a sheath's short wall the move fell away by 10 to 13 mm across one 5 mm face, and the wall folded along
    # that step: thin dark lines down the flank (measured on the Akila Apex). The move is evened out there.
    ease = [0.0] * len(weight)
    if piece.get("rim_under"):
        # and a little way past it (EASE_PAST) into the part the fit otherwise leaves alone, or the band is too
        # short to even anything out in
        band = [v.co for v, w in zip(mesh.data.vertices, weight) if w > 0.01]
        near = tree_of(band) if band else None
        for i, v in enumerate(mesh.data.vertices):
            if weight[i] < 0.99 and near is not None and near.find(v.co)[2] <= EASE_PAST:
                ease[i] = 1.0
    attr = attrs.get(EASE_ATTR) or attrs.new(EASE_ATTR, 'FLOAT', 'POINT')
    attr.data.foreach_set("value", ease)
    attr = attrs.get(TWIN_ATTR) or attrs.new(TWIN_ATTR, 'INT', 'POINT')
    attr.data.foreach_set("value", twin)
    attr = attrs.get(LEAD_ATTR) or attrs.new(LEAD_ATTR, 'INT', 'POINT')
    attr.data.foreach_set("value", lead)


def _fit_nodes(body):
    """The fit as nodes. For each point: from a little outside where the skin it was shaped on lay, look in along
    the cover's own axis for this body's skin; the difference is how far the point should move. Where no skin is
    met (the cover overhangs the body, or a leg is in the way) the answer comes from the points round it, and
    the whole field is smoothed, so no step or dent stands in the cover (2.5.90, his 12-28 report)."""
    nt = bpy.data.node_groups.new(FIT_MOD, 'GeometryNodeTree')
    nt.inputs.new('NodeSocketGeometry', "Geometry")
    nt.outputs.new('NodeSocketGeometry', "Geometry")
    new, link = nt.nodes.new, nt.links.new
    gin, gout = new('NodeGroupInput'), new('NodeGroupOutput')
    info = new('GeometryNodeObjectInfo')
    info.name = "Body"
    info.transform_space = 'RELATIVE'
    info.inputs[0].default_value = body

    def named(name):
        node = new('GeometryNodeInputNamedAttribute')
        node.data_type = 'FLOAT'
        node.inputs["Name"].default_value = name
        return next(o for o in node.outputs if o.enabled and o.name == "Attribute")

    def math(op, a, b):
        node = new('ShaderNodeMath')
        node.operation = op
        for socket, value in zip(node.inputs, (a, b)):
            if isinstance(value, float):
                socket.default_value = value
            else:
                link(value, socket)
        return node.outputs[0]

    def blur(value):
        node = new('GeometryNodeBlurAttribute')
        node.data_type = 'FLOAT'
        link(value, next(i for i in node.inputs if i.enabled and i.name == "Value"))
        node.inputs["Iterations"].default_value = 12
        return next(o for o in node.outputs if o.enabled and o.name == "Value")

    height = named(FIT_ATTR)
    up = new('ShaderNodeCombineXYZ')
    link(math('SUBTRACT', FIT_MARGIN, height), up.inputs["Z"])
    start = new('ShaderNodeVectorMath')
    start.operation = 'ADD'
    link(new('GeometryNodeInputPosition').outputs[0], start.inputs[0])
    link(up.outputs[0], start.inputs[1])
    ray = new('GeometryNodeRaycast')
    link(info.outputs["Geometry"], ray.inputs["Target Geometry"])
    link(start.outputs[0], ray.inputs["Source Position"])
    ray.inputs["Ray Direction"].default_value = (0.0, 0.0, -1.0)
    ray.inputs["Ray Length"].default_value = FIT_MARGIN + FIT_REACH
    facing = new('ShaderNodeSeparateXYZ')
    link(ray.outputs["Hit Normal"], facing.inputs[0])
    found = math('MULTIPLY', ray.outputs["Is Hit"], math('GREATER_THAN', facing.outputs["Z"], 0.0))   # the skin's outside only
    found = math('MULTIPLY', found, math('LESS_THAN', height, 1.0))                                     # and only points that had skin under them
    move = math('MULTIPLY', math('SUBTRACT', FIT_MARGIN, ray.outputs["Hit Distance"]), found)
    move = math('DIVIDE', blur(move), math('MAXIMUM', blur(found), 0.05))
    # How far the edge is lifted is held to the width of the band the fit works in there (_fit_room): lifting it
    # far out of a body it was sunk into folded the wall over (2.5.109). How far it is pulled DOWN to the body is
    # not held (2.5.117): 2.5.109 to 2.5.116 held that too, and on 36 covers he had already placed the edge then
    # stopped short of the skin, torn off and jagged (his report, Trapmaw). The dent beside a dome's flaps, which
    # that was meant to cure, is kept away by the shoulder rule below.
    move = math('MINIMUM', move, math('MULTIPLY', named(ROOM_ATTR), FIT_SQUEEZE))
    move = math('MULTIPLY', move, named(RIM_GROUP))
    # and a point of the wall level with the unmoved part (the dome's shoulder beside its flaps) is pulled down
    # by no more than FIT_SHOULDER times how far below that part it hangs; the edge itself is not held
    free = math('MULTIPLY', math('POWER', named(RIM_GROUP), 8.0), FIT_REACH)
    move = math('MAXIMUM', move, math('MULTIPLY', math('ADD', math('MULTIPLY', named(UNDER_ATTR), FIT_SHOULDER), free), -1.0))
    even = new('GeometryNodeBlurAttribute')
    even.data_type = 'FLOAT'
    link(move, next(i for i in even.inputs if i.enabled and i.name == "Value"))
    even.inputs["Iterations"].default_value = EASE_TURNS
    evened = next(o for o in even.outputs if o.enabled and o.name == "Value")
    move = math('ADD', move, math('MULTIPLY', named(EASE_ATTR), math('SUBTRACT', evened, move)))
    # kept on the points, with where each point was, so the cover's other layers can move exactly as this one does
    was = new('GeometryNodeCaptureAttribute')          # which way each face looked before the fit, for the check below
    was.data_type = 'FLOAT_VECTOR'
    was.domain = 'FACE'
    link(gin.outputs[0], was.inputs["Geometry"])
    link(new('GeometryNodeInputNormal').outputs[0], next(i for i in was.inputs if i.enabled and i.name == "Value"))
    keep = new('GeometryNodeStoreNamedAttribute')
    keep.data_type = 'FLOAT'
    keep.inputs["Name"].default_value = MOVE_ATTR
    link(was.outputs["Geometry"], keep.inputs["Geometry"])
    link(move, next(i for i in keep.inputs if i.enabled and i.name == "Value"))
    rest = new('GeometryNodeStoreNamedAttribute')
    rest.data_type = 'FLOAT_VECTOR'
    rest.inputs["Name"].default_value = REST_ATTR
    link(keep.outputs["Geometry"], rest.inputs["Geometry"])
    link(new('GeometryNodeInputPosition').outputs[0], next(i for i in rest.inputs if i.enabled and i.name == "Value"))
    offset = new('ShaderNodeCombineXYZ')
    link(move, offset.inputs["Z"])
    put = new('GeometryNodeSetPosition')
    link(rest.outputs["Geometry"], put.inputs["Geometry"])
    link(offset.outputs[0], put.inputs["Offset"])
    # Where the skin is steep against the cover's axis, the two rows of a thin lip get moves further apart than
    # the lip is tall, and its faces turn over: black slivers at the rim (2.5.109, found on the Akila Apex and
    # Trihorn sheaths). Every face the fit has tipped past FIT_TIP moves as one piece instead, by the mean of
    # its own points, so it keeps the shape it was made with.
    def on_faces(value):
        node = new('GeometryNodeFieldOnDomain')
        node.data_type = 'FLOAT'
        node.domain = 'FACE'
        link(value, next(i for i in node.inputs if i.enabled and i.name == "Value"))
        return next(o for o in node.outputs if o.enabled and o.name == "Value")

    same = new('ShaderNodeVectorMath')
    same.operation = 'DOT_PRODUCT'
    link(new('GeometryNodeInputNormal').outputs[0], same.inputs[0])
    link(next(o for o in was.outputs if o.enabled and o.name == "Attribute"), same.inputs[1])
    tipped = math('LESS_THAN', same.outputs["Value"], FIT_TIP)
    moved = named(MOVE_ATTR)
    share = on_faces(tipped)                                   # at a point: the share of its faces that tipped
    whole = math('DIVIDE', on_faces(math('MULTIPLY', tipped, moved)), math('MAXIMUM', share, 1e-6))
    mine = math('MULTIPLY', math('GREATER_THAN', share, 0.0), math('GREATER_THAN', named(RIM_GROUP), 0.01))   # never a point the fit leaves alone
    flat = math('ADD', moved, math('MULTIPLY', mine, math('SUBTRACT', whole, moved)))
    flat = math('MAXIMUM', flat, math('MULTIPLY', math('ADD', math('MULTIPLY', named(UNDER_ATTR), FIT_SHOULDER),
                                                       math('MULTIPLY', math('POWER', named(RIM_GROUP), 8.0), FIT_REACH)), -1.0))   # the shoulder stays held
    keep2 = new('GeometryNodeStoreNamedAttribute')
    keep2.data_type = 'FLOAT'
    keep2.inputs["Name"].default_value = MOVE_ATTR
    link(put.outputs["Geometry"], keep2.inputs["Geometry"])
    link(flat, next(i for i in keep2.inputs if i.enabled and i.name == "Value"))
    # last, the rim's underside never travels less far down than the outside point over it (see _fit_room):
    # only the points that would have come through the outside are changed
    leader = new('GeometryNodeInputNamedAttribute')
    leader.data_type = 'INT'
    leader.inputs["Name"].default_value = LEAD_ATTR
    twinned = new('GeometryNodeInputNamedAttribute')
    twinned.data_type = 'INT'
    twinned.inputs["Name"].default_value = TWIN_ATTR
    stage = keep2
    # twice by the outside over it (a leader may itself have been moved), then the back-face layer by its twin
    for index, exact in ((leader, False), (leader, False), (twinned, True)):
        led = new('GeometryNodeSampleIndex')
        led.data_type = 'FLOAT'
        led.domain = 'POINT'
        link(stage.outputs["Geometry"], led.inputs["Geometry"])
        link(named(MOVE_ATTR), next(i for i in led.inputs if i.enabled and i.name == "Value"))
        link(next(o for o in index.outputs if o.enabled and o.name == "Attribute"), led.inputs["Index"])
        theirs = next(o for o in led.outputs if o.enabled and o.name == "Value")
        kept = new('GeometryNodeStoreNamedAttribute')
        kept.data_type = 'FLOAT'
        kept.inputs["Name"].default_value = MOVE_ATTR
        link(stage.outputs["Geometry"], kept.inputs["Geometry"])
        link(theirs if exact else math('MINIMUM', named(MOVE_ATTR), theirs), next(i for i in kept.inputs if i.enabled and i.name == "Value"))
        stage = kept
    keep2 = stage
    rested = new('GeometryNodeInputNamedAttribute')
    rested.data_type = 'FLOAT_VECTOR'
    rested.inputs["Name"].default_value = REST_ATTR
    offset2 = new('ShaderNodeCombineXYZ')
    link(named(MOVE_ATTR), offset2.inputs["Z"])
    there = new('ShaderNodeVectorMath')
    there.operation = 'ADD'
    link(next(o for o in rested.outputs if o.enabled and o.name == "Attribute"), there.inputs[0])
    link(offset2.outputs[0], there.inputs[1])
    put2 = new('GeometryNodeSetPosition')
    link(keep2.outputs["Geometry"], put2.inputs["Geometry"])
    link(there.outputs[0], put2.inputs["Position"])
    link(put2.outputs["Geometry"], gout.inputs[0])
    return nt


FOLLOW_RINGS = (0.008, 0.019, 0.030)   # the move is averaged over rings of this reach round each point (piece units)
FOLLOW_SPOKES = 8
FOLLOW_PLACES = len(FOLLOW_RINGS) * FOLLOW_SPOKES
FOLLOW_FADE = 0.020    # by this far from the outer layer the move is the averaged one
FOLLOW_HOLD = 0.004    # points this close to the outer layer (piece units, metres at size 1) keep its exact move
FOLLOW_ATTR = "ssf_follow_"


def _follow_prepare(mesh, lead):
    """Store on the inner layer, per point: the outer layer's points nearest to the ring places round it (three
    to a vector, as whole numbers) and how firmly it holds to the outer layer's exact move (1 touching, 0 away)."""
    from mathutils.kdtree import KDTree
    to = mesh.matrix_world.inverted() @ lead.matrix_world
    outer = [to @ v.co for v in lead.data.vertices]
    tree = KDTree(len(outer))
    for i, co in enumerate(outer):
        tree.insert(co, i)
    tree.balance()
    faces = BVHTree.FromPolygons(outer, [tuple(p.vertices) for p in lead.data.polygons])
    rings = [Vector((r * math.cos((k + 0.5 * n) * 2.0 * math.pi / FOLLOW_SPOKES), r * math.sin((k + 0.5 * n) * 2.0 * math.pi / FOLLOW_SPOKES), 0.0))
             for n, r in enumerate(FOLLOW_RINGS) for k in range(FOLLOW_SPOKES)]
    count = len(mesh.data.vertices)
    places = [[0.0] * (count * 3) for _ in range(FOLLOW_PLACES // 3)]
    hold = [0.0] * count
    for i, v in enumerate(mesh.data.vertices):
        for n, aside in enumerate(rings):
            places[n // 3][i * 3 + n % 3] = float(tree.find(v.co + aside)[1])
        found = faces.find_nearest(v.co)
        gap = found[3] if found[0] is not None else FOLLOW_FADE
        hold[i] = min(1.0, max(0.0, (FOLLOW_FADE - gap) / (FOLLOW_FADE - FOLLOW_HOLD)))
    attrs = mesh.data.attributes
    for n, values in enumerate(places):
        name = f"{FOLLOW_ATTR}{n}"
        attr = attrs.get(name) or attrs.new(name, 'FLOAT_VECTOR', 'POINT')
        attr.data.foreach_set("vector", values)
    attr = attrs.get(FOLLOW_ATTR + "hold") or attrs.new(FOLLOW_ATTR + "hold", 'FLOAT', 'POINT')
    attr.data.foreach_set("value", hold)


def _follow_nodes(lead):
    """The fit for a cover's second layer (the flesh inside a flap dome or a Y mound): each point moves as the
    outer layer does at the nearest place on it, so the two layers never part (2.5.91, his 12-28 report: the
    Y mound's inner pad came away from its ring).

    Away from the outer layer the nearest place on it jumps from one side to the other, and neighbouring points
    got moves millimetres apart: a pinch in the cushion (his 12-29 report, Octohorse). So the move is averaged
    over rings of places round each point, by place and not along the mesh (the layer is loose pieces whose
    touching points must agree), and only points that touch the outer layer keep its exact move (2.5.98).

    Which places those are never changes, so they are found once when the fit is switched on (_follow_prepare)
    and each step only reads the outer layer's move at them (2.5.101): finding them on every step made moving
    the cover ten to twenty times slower (his report: rotating was stuttery)."""
    nt = bpy.data.node_groups.new(FIT_MOD, 'GeometryNodeTree')
    nt.inputs.new('NodeSocketGeometry', "Geometry")
    nt.outputs.new('NodeSocketGeometry', "Geometry")
    new, link = nt.nodes.new, nt.links.new
    gin, gout = new('NodeGroupInput'), new('NodeGroupOutput')
    info = new('GeometryNodeObjectInfo')
    info.name = "Lead"
    info.transform_space = 'RELATIVE'
    info.inputs[0].default_value = lead

    def named(name, kind):
        node = new('GeometryNodeInputNamedAttribute')
        node.data_type = kind
        node.inputs["Name"].default_value = name
        return next(o for o in node.outputs if o.enabled and o.name == "Attribute")

    def math_(op, a, b=None):
        node = new('ShaderNodeMath')
        node.operation = op
        for socket, value in zip(node.inputs, (a, b)):
            if value is None:
                continue
            if isinstance(value, (int, float)):
                socket.default_value = value
            else:
                link(value, socket)
        return node.outputs[0]

    def out(node, name):
        return next(o for o in node.outputs if o.enabled and o.name == name)

    def inp(node, name):
        return next(i for i in node.inputs if i.enabled and i.name == name)

    back = new('GeometryNodeSetPosition')          # the outer layer as it was before its fit and its bones moved it
    link(info.outputs["Geometry"], back.inputs["Geometry"])
    link(named(REST_ATTR, 'FLOAT_VECTOR'), back.inputs["Position"])
    near = new('GeometryNodeSampleNearestSurface')         # the one question put to the outer layer each step
    near.data_type = 'FLOAT'
    link(back.outputs["Geometry"], near.inputs["Mesh"])
    link(named(MOVE_ATTR, 'FLOAT'), inp(near, "Value"))
    total = None
    for n in range(FOLLOW_PLACES // 3):                    # the places found once, by _follow_prepare
        apart = new('ShaderNodeSeparateXYZ')
        link(named(f"{FOLLOW_ATTR}{n}", 'FLOAT_VECTOR'), apart.inputs[0])
        for axis in apart.outputs:
            at = new('GeometryNodeSampleIndex')
            at.data_type, at.domain = 'FLOAT', 'POINT'
            link(info.outputs["Geometry"], at.inputs["Geometry"])
            link(named(MOVE_ATTR, 'FLOAT'), inp(at, "Value"))
            link(axis, at.inputs["Index"])
            total = out(at, "Value") if total is None else math_('ADD', total, out(at, "Value"))
    mix = new('ShaderNodeMix')
    mix.data_type = 'FLOAT'
    link(named(FOLLOW_ATTR + "hold", 'FLOAT'), mix.inputs["Factor"])
    link(math_('DIVIDE', total, float(FOLLOW_PLACES)), mix.inputs["A"])
    link(out(near, "Value"), mix.inputs["B"])
    offset = new('ShaderNodeCombineXYZ')
    link(out(mix, "Result"), offset.inputs["Z"])
    put = new('GeometryNodeSetPosition')
    link(gin.outputs[0], put.inputs["Geometry"])
    link(offset.outputs[0], put.inputs["Offset"])
    link(put.outputs["Geometry"], gout.inputs[0])
    return nt


def set_fit(top, rig, on):
    """Make the cover's edge follow the body's skin (live, so it follows his moves), or stop.
    2.5.89: the edge is no longer pulled onto the skin. Each point near the edge moves in or out by how
    much the skin under it differs from the skin the cover was shaped on, so on that body nothing moves,
    the opening and flaps go with their surroundings, and nothing tears. It works on the cover's rest
    shape, before its bones pose it."""
    done = 0
    every = meshes_of(rig)
    lead = next((m for m in every if utils._clean(m.name).endswith("_Cover")), every[0] if every else None)
    for mesh in sorted(every, key=lambda m: m is not lead):
        for name in (FIT_MOD, "SSF Fit Tuck"):
            old = mesh.modifiers.get(name)
            if old is not None:
                group = getattr(old, "node_group", None)
                mesh.modifiers.remove(old)
                if group is not None and group.users == 0:
                    bpy.data.node_groups.remove(group)
        if not on or RIM_GROUP not in mesh.vertex_groups or FIT_ATTR not in mesh.data.attributes:
            continue
        body = nearest_body(top, rig.matrix_world.translation)
        if body is None:
            raise xenoparts.XenoError("the model has no body mesh to fit the edge to")
        mod = mesh.modifiers.new(FIT_MOD, 'NODES')
        if mesh is lead or not fit_is_on(rig) or FIT_MOD not in lead.modifiers:
            _fit_room(mesh)
            mod.node_group = _fit_nodes(body)
        else:
            _follow_prepare(mesh, lead)
            mod.node_group = _follow_nodes(lead)
        while mesh.modifiers.find(FIT_MOD) > 0:
            mesh.modifiers.move(mesh.modifiers.find(FIT_MOD), mesh.modifiers.find(FIT_MOD) - 1)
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

_placed = {"stamp": None, "all": {}}


def placements():
    """Every placement, read again only when a file changed (the panel asks on every redraw)."""
    import os
    stamp = tuple(os.path.getmtime(f) if os.path.isfile(f) else 0 for f in (xenoparts.placements_path(), xenoparts.shipped_path()))
    stamp += (xenoparts.placements_path(),)
    if _placed["stamp"] != stamp:
        try:
            _placed["all"] = xenoparts.load_placements(lib=library())
        except xenoparts.XenoError:
            _placed["all"] = {}
        _placed["stamp"] = stamp
    return _placed["all"]


def wanted(scene):
    """(group, {"cover": key, "part": key}) the panel asks for."""
    group = scene.ssf_xeno_group
    if group == "opening":
        cover = next((p["key"] for p in xenoparts.pieces(library(), "cover") if p.get("group") == "opening"), xenoparts.NONE)
        return group, {"cover": cover, "part": xenoparts.NONE}
    return group, {"cover": scene.ssf_xeno_cover, "part": scene.ssf_xeno_part}


def y_button_text(how):
    """The Y mound side has one button; it says so when the species has a saved Y mound (2.5.92, his word)."""
    return {"saved": "Load Saved Y Mound", "proposed": "Load Suggested Y Mound"}.get(how, "Add Y Mound")


LOADED_KEY = "ssf_xeno_suggested"


def _stamp(pair):
    """Where the pair and its pieces are and which pieces they are, as plain numbers and words."""
    have = rigs_of(pair)
    out = [v for row in pair.matrix_basis for v in row]
    for kind in KINDS:
        out += [v for row in have[kind].matrix_basis for v in row] if kind in have else [0.0] * 16
    return out, ",".join((have[k].get(PIECE_KEY) if k in have else xenoparts.NONE) for k in KINDS)


def untouched(arm, pair, rec):
    """True while what is on the model is still exactly the suggestion that was loaded: same pieces, not moved."""
    if pair is None or rec is None or LOADED_KEY not in pair or pair.parent_bone != rec.get("bone"):
        return False
    numbers, pieces = _stamp(pair)
    was = list(pair[LOADED_KEY])
    return pair.get(LOADED_KEY + "_pieces") == pieces and len(was) == len(numbers) \
        and max(abs(a - b) for a, b in zip(was, numbers)) < 1e-5


def names_of(rec):
    lib = library()
    return " + ".join((xenoparts.piece(lib, rec.get(k)) or {}).get("label", "") for k in KINDS
                      if rec.get(k, xenoparts.NONE) != xenoparts.NONE) or "nothing"


class SSF_OT_XenoAdd(bpy.types.Operator):
    """Put the chosen pieces on the model being worked on, where this species has them saved. A model carries one at a time: the cover with its part, or the Y mound"""
    bl_idname = "scene_forge.xeno_add"
    bl_label = "Add to Model"
    bl_options = {'REGISTER', 'UNDO'}

    saved: bpy.props.BoolProperty(default=False, options={'SKIP_SAVE'},
                                  description="Bring back the cover and part saved for this species, where they were saved")

    def execute(self, context):
        scene = context.scene
        top, arm = target(context)
        if arm is None:
            self.report({'WARNING'}, "Pick the creature as the model to work on first.")
            return {'CANCELLED'}
        bone = hip_bone(arm)
        if not bone:
            self.report({'WARNING'}, f"{top.name} has no bone chosen to carry the parts yet.")
            return {'CANCELLED'}
        lib = library()
        group = scene.ssf_xeno_group
        species = species_of(top)
        rec, how = xenoparts.find(placements(), species, group)
        if rec is not None and rec.get("bone") not in arm.pose.bones:
            rec, how = None, ""
        if self.saved:
            if rec is None or (group == "housing" and rec.get("cover", xenoparts.NONE) == xenoparts.NONE):
                self.report({'WARNING'}, f"Nothing is saved or suggested for {species} here yet.")
                return {'CANCELLED'}
            if group == "housing":
                for kind in KINDS:
                    try:
                        setattr(scene, "ssf_xeno_" + kind, rec.get(kind, xenoparts.NONE))
                    except TypeError:
                        self.report({'ERROR'}, f"The saved {kind} is not in the library any more.")
                        return {'CANCELLED'}
        group, want = wanted(scene)
        if all(v == xenoparts.NONE for v in want.values()):
            self.report({'WARNING'}, "Choose a cover or a part first.")
            return {'CANCELLED'}
        if context.active_object is not None and context.active_object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        context.view_layer.update()
        pair = pair_of(arm)
        kept, fit, placed = {}, False, ""
        try:
            if pair is not None and (self.saved or pair.get(GROUP_KEY, "housing") != group):
                for rig in list(rigs_of(pair).values()):     # one at a time: the other group's pieces come off
                    remove_rig(rig)
                fresh = True
            else:
                fresh = pair is None
            if pair is None:
                pair = make_pair(context, top, arm, rec["bone"] if rec is not None else bone)
                context.view_layer.update()
            if fresh:
                if rec is not None:
                    if pair.parent_bone != rec["bone"]:      # a save names the bone that carries it (2.5.96)
                        pair.parent_bone = rec["bone"]
                        context.view_layer.update()
                    pair.matrix_world = bone_world(arm, rec["bone"]) @ _matrix(rec["pair"])
                    fit = bool(rec.get("fit_edge"))
                    placed = how
                else:
                    pair.matrix_world = guess_place(context, top, arm, bone)
            else:
                have = rigs_of(pair)
                fit = fit_is_on(have.get("cover"))
                for kind, rig in have.items():
                    kept[kind] = rig.matrix_basis.copy()
                    if rig.get(PIECE_KEY) != want[kind]:
                        remove_rig(rig)
            pair[GROUP_KEY] = group
            have = rigs_of(pair)
            for kind in KINDS:
                if want[kind] == xenoparts.NONE or kind in have:
                    continue
                rig = append_piece(context, xenoparts.piece(lib, want[kind]), pair)
                if kind in kept:
                    rig.matrix_basis = kept[kind]
                elif fresh and rec is not None:
                    rig.matrix_basis = _matrix(rec[kind + "_local"])
                have[kind] = rig
            context.view_layer.update()
            if "cover" in have:
                dress_cover(have["cover"], species)
            pose_pair(pair, scene.ssf_xeno_state)
            if fresh and rec is not None and placed == "saved" and rec.get("tint"):
                try:                     # his saved colour comes back with his placement (2.5.105: it loaded as Default)
                    scene.ssf_xeno_tint = rec["tint"]
                except TypeError:        # a colour the library no longer has: the one chosen now stays
                    pass
            apply_tint(have.values(), scene.ssf_xeno_tint)
            if "cover" in have:
                set_fit(top, have["cover"], fit)
        except xenoparts.XenoError as err:
            self.report({'ERROR'}, str(err))
            return {'CANCELLED'}
        pair[STATE_KEY] = scene.ssf_xeno_state
        pair[TINT_KEY] = scene.ssf_xeno_tint
        from . import ikrig
        if ikrig.has_controls(arm) and can_have_handles(have.get("part")) and not has_handles(have["part"]):
            add_handles(context, have["part"])
        select_only(context, pair)
        context.view_layer.update()
        if fresh and placed == "proposed":      # remembered, so the panel can offer Approve until he changes it
            pair[LOADED_KEY], pair[LOADED_KEY + "_pieces"] = _stamp(pair)
        elif LOADED_KEY in pair:
            del pair[LOADED_KEY]
        what = GROUP_LABEL[group].lower()
        if not fresh:
            self.report({'INFO'}, "Swapped; where you have it now is kept. Save Placement keeps it for this species.")
        elif placed == "saved":
            self.report({'INFO'}, f"Placed where the {what} is saved on {species}.")
        elif placed == "proposed":
            self.report({'INFO'}, f"This {what} is a suggestion for {species}, worked out from your other placements. Approve it as it is, or change it and save.")
        else:
            self.report({'INFO'}, f"No placement for {species} yet: placed at the starting spot. Move it, then Save Placement.")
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


def midline(arm):
    """(the body's sideways direction, where its middle is along it): from the centre bones."""
    side = (arm.matrix_world.to_3x3() @ Vector((1.0, 0.0, 0.0))).normalized()
    mids = sorted((arm.matrix_world @ b.head).dot(side) for b in arm.pose.bones if b.name.startswith("C_"))
    return side, (mids[len(mids) // 2] if mids else arm.matrix_world.translation.dot(side))


def centred(world, side, mid):
    """A placement put exactly on the body's midline and squared to it: no sideways shift, no lean. Its place
    along the body, its tilt and its size are kept. Returns (the new placement, metres it was to one side,
    degrees it leaned)."""
    loc, rot, scale = world.decompose()
    off = loc.dot(side) - mid
    basis = rot.to_matrix()
    x, z = basis.col[0].normalized(), basis.col[2].normalized()
    lean = math.degrees(math.acos(min(1.0, abs(x.dot(side)))))
    new_z = z - side * z.dot(side)
    if new_z.length < 1e-6:          # it points straight sideways: nothing sensible to square it to
        return Matrix.Translation(-side * off) @ world, off, lean
    new_x = side if x.dot(side) >= 0 else -side
    new_z.normalize()
    new_y = new_z.cross(new_x).normalized()
    turn = Matrix((new_x, new_y, new_z)).transposed().to_4x4()
    return Matrix.Translation(loc - side * off) @ turn @ Matrix.Diagonal(scale).to_4x4(), off, lean


class SSF_OT_XenoCentre(bpy.types.Operator):
    """Put what is on the model exactly on the middle of the body and square it up, so nothing sits to one side or leans. Where it is along the body, its tilt and its size are kept"""
    bl_idname = "scene_forge.xeno_centre"
    bl_label = "Centre on Body"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        _top, arm = target(context)
        pair = pair_of(arm) if arm is not None else None
        if pair is None or not rigs_of(pair):
            self.report({'WARNING'}, "Add a cover or a part to the model first.")
            return {'CANCELLED'}
        if context.active_object is not None and context.active_object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        context.view_layer.update()
        side, mid = midline(arm)
        new, off, lean = centred(pair.matrix_world, side, mid)
        pair.matrix_world = new
        context.view_layer.update()
        for rig in rigs_of(pair).values():          # a piece he moved on its own comes back to the middle too
            rig.matrix_world = centred(rig.matrix_world, side, mid)[0]
        context.view_layer.update()
        self.report({'INFO'}, "Centred: it was %.1f mm to one side and leaning %.1f degrees." % (1000.0 * abs(off), lean))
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
    """Save what is on the model as this species' choice, and where it sits. A species keeps two: its cover with a part, and its Y mound"""
    bl_idname = "scene_forge.xeno_save"
    bl_label = "Save Placement"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        top, arm = target(context)
        pair = pair_of(arm)
        have = rigs_of(pair)
        if not have:
            self.report({'WARNING'}, "Add a cover or a part to the model first.")
            return {'CANCELLED'}
        context.view_layer.update()
        lib = library()
        # the piece may have been moved far along the body from the bone it started on: it is hung on the bone that
        # carries the skin under it, in place (2.5.116, his word; 45 of his saves had to be moved by hand)
        was = pair.parent_bone
        bone = best_bone(arm, top, pair)
        if bone != was:
            hang_on(context, arm, pair, bone)
        species = species_of(top)
        rel = bone_world(arm, bone).inverted() @ pair.matrix_world
        local = {k: (have[k].matrix_basis.copy() if k in have else Matrix.Identity(4)) for k in KINDS}
        keys = {k: (have[k].get(PIECE_KEY) if k in have else xenoparts.NONE) for k in KINDS}
        fit = fit_is_on(have.get("cover"))
        try:
            fit_file = ""
            if fit:
                fit_file = xenoparts.save_fit(species, keys["cover"], fitted_points(context, have["cover"]))
            group = pair.get(GROUP_KEY) or xenoparts.group_of(lib, keys["cover"])
            rec = xenoparts.record(
                species, keys["cover"], keys["part"], bone, _flat(rel), _flat(local["cover"]), _flat(local["part"]),
                group=group, fit=fit, tint=context.scene.ssf_xeno_tint, fit_file=fit_file,
                readable={"pair_in_hip_bone": readable(rel), "cover_in_pair": readable(local["cover"]),
                          "part_in_pair": readable(local["part"]), "state_when_saved": context.scene.ssf_xeno_state},
                sources={k: (xenoparts.piece(lib, keys[k]) or {}).get("source", "") for k in KINDS})
            path = xenoparts.save_placement(rec)
        except (xenoparts.XenoError, OSError) as err:
            self.report({'ERROR'}, f"Not saved: {err}")
            return {'CANCELLED'}
        self.report({'INFO'}, f"Saved as {species}'s {GROUP_LABEL[group].lower()} ({names_of(rec)})"
                    + (f". It now follows {bone}, not {was}, to stay on the skin" if bone != was else "") + f": {path}")
        return {'FINISHED'}


# ---- posing handles (2.5.111, his word: the part's bones were hard to position and animate) ----
# Two handle bones on the part's own rig: the first three chain bones reach for the middle handle, the last two
# for the tip handle. He drags and keys the handles; the chain's own bones carry no keys until a clip is baked.
HANDLE_GROUP = "SSF Xeno Handles"
HANDLES = (("Handle_Part_Middle", "XP1_Chain_03", 3), ("Handle_Part_Tip", "XP1_Chain_05", 2))
HANDLE_IK = "SSF Handle"
HANDLE_PARENT = "XP1_Anchor"
SHEATH_COVERS = ("B1", "B1p")
SHEATH_BONE = "XP1_Tube"
SHEATH_BONE_FALLBACK = "XP1_Open"
SHEATH_ANCHOR = "SSF_Sheath_Anchor"
SHEATH_CON_LOC = "SSF Sheath Follow Loc"
SHEATH_CON_ROT = "SSF Sheath Follow Rot"
CHAIN = ("XP1_Chain_01", "XP1_Chain_02", "XP1_Chain_03", "XP1_Chain_04", "XP1_Chain_05")


def _sheath_bone_name(cover):
    if cover is None:
        return None
    if SHEATH_BONE in cover.pose.bones:
        return SHEATH_BONE
    if SHEATH_BONE_FALLBACK in cover.pose.bones:
        return SHEATH_BONE_FALLBACK
    return None


def _sheath_cover(part_rig):
    """Sibling B1/B1p sheath cover rig for a part rig, or None."""
    pair = part_rig.parent if part_rig is not None else None
    cover = rigs_of(pair).get("cover") if pair is not None else None
    if cover is not None and cover.get(PIECE_KEY) in SHEATH_COVERS and _sheath_bone_name(cover) is not None:
        return cover
    return None


def _sheath_follow_set(part_rig, on):
    cover = _sheath_cover(part_rig)
    bname = _sheath_bone_name(cover)
    if cover is None or bname is None:
        return
    pb = cover.pose.bones[bname]
    for cname in (SHEATH_CON_LOC, SHEATH_CON_ROT):
        con = pb.constraints.get(cname)
        if con is not None:
            con.mute = not on
    cover.update_tag()


def has_handles(rig):
    return rig is not None and rig.type == 'ARMATURE' and all(n in rig.pose.bones for n, _b, _c in HANDLES)


def can_have_handles(rig):
    return rig is not None and rig.get(KEY) == "part" and all(b in rig.pose.bones for _n, b, _c in HANDLES)


def _handle_ik(rig, on):
    for _name, bone, _count in HANDLES:
        con = rig.pose.bones[bone].constraints.get(HANDLE_IK)
        if con is not None:
            con.mute = not on
    rig.update_tag()                # a muted constraint is not noticed without this
    _sheath_follow_set(rig, on)


def settle_handles(context, rig):
    """Put each handle where its chain bone ends now, so a pose set another way (Stowed, Out, a loaded pose)
    is kept when the handles take over again."""
    if not has_handles(rig):
        return
    _handle_ik(rig, False)
    context.view_layer.update()
    ends = {name: rig.pose.bones[bone].tail.copy() for name, bone, _c in HANDLES}
    for name, _bone, _count in HANDLES:
        pb = rig.pose.bones[name]
        m = pb.bone.matrix_local.copy()
        m.translation = ends[name]
        pb.matrix = m
        context.view_layer.update()
    # a chain bone sized unevenly (the stowed look in a permanent sheath) cannot be solved toward a handle:
    # the reach misses by centimetres. There the state's own pose holds and the handles wait beside it.
    _handle_ik(rig, not _chain_sized(rig))
    context.view_layer.update()


def _chain_sized(rig):
    return any(max(abs(v - 1.0) for v in rig.pose.bones[n].matrix_basis.to_scale()) > 1e-3 for n in CHAIN if n in rig.pose.bones)


def handles_held(rig):
    """True while the part's own pose holds and the handles do nothing (see settle_handles)."""
    return has_handles(rig) and _chain_sized(rig)


def add_handles(context, rig):
    """Give a part its two posing handles. Returns how many were made (0 when it had them)."""
    if not can_have_handles(rig) or has_handles(rig):
        return 0
    before = context.view_layer.objects.active
    if before is not None and before.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    cover = _sheath_cover(rig)
    select_only(context, rig)
    bpy.ops.object.mode_set(mode='EDIT')
    ebones = rig.data.edit_bones
    for name, bone, _count in HANDLES:
        end = ebones[bone]
        eb = ebones.new(name)
        eb.head = end.tail
        eb.tail = end.tail + (end.tail - end.head).normalized() * (end.length * 0.6)
        eb.roll = end.roll
        eb.parent = ebones.get(HANDLE_PARENT)
        eb.use_connect = False
        eb.use_deform = False
    bpy.ops.object.mode_set(mode='OBJECT')
    if cover is not None:
        bname = _sheath_bone_name(cover)
        cpb = cover.pose.bones[bname]
        for cname in (SHEATH_CON_LOC, SHEATH_CON_ROT):
            old = cpb.constraints.get(cname)
            if old is not None:
                cpb.constraints.remove(old)
        crot = cpb.constraints.new('COPY_ROTATION')
        crot.name = SHEATH_CON_ROT
        crot.target, crot.subtarget = rig, "XP1_Chain_01"
        crot.target_space = 'LOCAL'
        crot.owner_space = 'LOCAL'
        crot.mix_mode = 'AFTER'
        crot.influence = 0.90 if bname == SHEATH_BONE else 0.50
        crot.mute = True
        c1 = rig.pose.bones.get("XP1_Chain_01")
        if c1 is not None:
            lim = math.radians(35.0 if bname == SHEATH_BONE else 8.0)
            c1.use_ik_limit_x = c1.use_ik_limit_y = c1.use_ik_limit_z = True
            c1.ik_min_x = c1.ik_min_y = c1.ik_min_z = -lim
            c1.ik_max_x = c1.ik_max_y = c1.ik_max_z = lim
    group = rig.pose.bone_groups.get(HANDLE_GROUP) or rig.pose.bone_groups.new(name=HANDLE_GROUP)
    group.color_set = 'THEME01'
    rig.data.show_group_colors = True
    for name, bone, count in HANDLES:
        pb = rig.pose.bones[name]
        pb.bone_group = group
        pb.rotation_mode = 'QUATERNION'
        pb.lock_scale = (True, True, True)
        pb.bone.show_wire = True            # drawn as the creature's own IK handles are
        con = rig.pose.bones[bone].constraints.new('IK')
        con.name = HANDLE_IK
        con.target, con.subtarget = rig, name
        con.chain_count = count
        con.use_tail = True
        con.use_stretch = False
        con.mute = True
    rig["ssf_handles_front"] = bool(rig.show_in_front)
    rig.show_in_front = True
    # 2.5.113, his word: the handles look like the creature's, and nothing else on the part can be grabbed
    rig["ssf_handles_draw"] = rig.data.display_type
    rig.data.display_type = 'OCTAHEDRAL'
    names = {n for n, _b, _c in HANDLES}
    for b in rig.data.bones:
        b.hide = b.name not in names
    settle_handles(context, rig)
    return len(HANDLES)


def baked_pose(context, rig, bones=None):
    """{bone: its own matrix as posed now, constraints included, written as plain keys would hold it}."""
    context.view_layer.update()
    out = {}
    for name in (bones or [b.name for b in rig.pose.bones if b.bone.use_deform]):
        pb = rig.pose.bones[name]
        out[name] = rig.convert_space(pose_bone=pb, matrix=pb.matrix, from_space='POSE', to_space='LOCAL')
    return out


def remove_handles(context, rig):
    """Take the handles off and leave the chain posed as it stood."""
    if not has_handles(rig):
        return 0
    keep = baked_pose(context, rig, [b for b in CHAIN if b in rig.pose.bones])
    cover = _sheath_cover(rig)
    bname = _sheath_bone_name(cover)
    keep_sheath = baked_pose(context, cover, [bname]) if (cover is not None and bname is not None) else {}
    if cover is not None and bname is not None:
        cpb = cover.pose.bones[bname]
        for cname in (SHEATH_CON_LOC, SHEATH_CON_ROT):
            con = cpb.constraints.get(cname)
            if con is not None:
                cpb.constraints.remove(con)
        if bname in keep_sheath:
            cpb.matrix_basis = keep_sheath[bname]
    for _name, bone, _count in HANDLES:
        pb = rig.pose.bones[bone]
        con = pb.constraints.get(HANDLE_IK)
        if con is not None:
            pb.constraints.remove(con)
    c1 = rig.pose.bones.get("XP1_Chain_01")
    if c1 is not None:
        c1.use_ik_limit_x = c1.use_ik_limit_y = c1.use_ik_limit_z = False
    for bone, m in keep.items():
        rig.pose.bones[bone].matrix_basis = m
    before = context.view_layer.objects.active
    if before is not None and before.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    select_only(context, rig)
    bpy.ops.object.mode_set(mode='EDIT')
    for name in [n for n, _b, _c in HANDLES] + [SHEATH_ANCHOR]:
        eb = rig.data.edit_bones.get(name)
        if eb is not None:
            rig.data.edit_bones.remove(eb)
    bpy.ops.object.mode_set(mode='OBJECT')
    group = rig.pose.bone_groups.get(HANDLE_GROUP)
    if group is not None:
        rig.pose.bone_groups.remove(group)
    rig.show_in_front = bool(rig.get("ssf_handles_front", False))
    for b in rig.data.bones:
        b.hide = False
    if "ssf_handles_draw" in rig:
        rig.data.display_type = rig["ssf_handles_draw"]
        del rig["ssf_handles_draw"]
    if "ssf_handles_front" in rig:
        del rig["ssf_handles_front"]
    context.view_layer.update()
    return len(HANDLES)


def key_handles(rig, frame):
    """A key on both handles at this frame. Returns how many bones were keyed."""
    done = 0
    for name, _bone, _count in HANDLES:
        pb = rig.pose.bones.get(name)
        if pb is None:
            continue
        pb.keyframe_insert("location", frame=frame, group=name)
        pb.keyframe_insert("rotation_quaternion", frame=frame, group=name)
        done += 1
    return done


_part_keys = {}     # the creature's animation -> the frames it had keys on, last time it was looked at


PART_ACTION_SUFFIX = "_xpart"


def part_action_for(part_rig, creature_action, create=True, adopt_generic=False):
    """Return the paired xeno-part Action (<creature_action>_xpart) for a creature's Action."""
    if part_rig is None or creature_action is None:
        return None
    want = creature_action.name + PART_ACTION_SUFFIX
    existing = bpy.data.actions.get(want)
    if existing is not None:
        existing.use_fake_user = True
        return existing
    if adopt_generic and part_rig.animation_data is not None and part_rig.animation_data.action is not None:
        cur = part_rig.animation_data.action
        if not cur.name.endswith(PART_ACTION_SUFFIX) and (cur.name.endswith("Action") or cur.name.startswith(part_rig.name)):
            cur.name = want
            cur.use_fake_user = True
            return cur
    if not create:
        return None
    act = bpy.data.actions.new(want)
    act.use_fake_user = True
    return act


def sync_part_action(creature_rig, creature_action, create=True, adopt_generic=False):
    """Keep an attached xeno part rig's active Action paired with its creature's Action."""
    if creature_rig is None:
        return None
    part = rigs_of(pair_of(creature_rig)).get("part")
    if part is None:
        return None
    if part.animation_data is not None and part.animation_data.action is not None:
        part.animation_data.action.use_fake_user = True
    if creature_action is None:
        if part.animation_data is not None:
            part.animation_data.action = None
        return None
    act = part_action_for(part, creature_action, create=create, adopt_generic=adopt_generic)
    if act is not None:
        if part.animation_data is None:
            part.animation_data_create()
        part.animation_data.action = act
    elif part.animation_data is not None:
        part.animation_data.action = None
    return act


@bpy.app.handlers.persistent
def autokey_part_handles(scene, depsgraph):
    """A key on the creature is a key on its part: when a frame of the creature's animation gains a key, the
    part's handles are keyed there as they stand (2.5.113, his word: one capture per pose, not two; with two
    creatures in a scene each one's part follows its own creature's keys)."""
    from . import ikrig
    try:
        changed = {u.id.original for u in depsgraph.updates if isinstance(u.id, bpy.types.Action)}
    except ReferenceError:
        return
    if not changed or ikrig._quiet[0]:
        return
    for arm in scene.objects:
        if arm.type != 'ARMATURE' or arm.animation_data is None or arm.animation_data.action not in changed:
            continue
        part = rigs_of(pair_of(arm)).get("part")
        if not has_handles(part):
            continue
        action = arm.animation_data.action
        sync_part_action(arm, action, create=True, adopt_generic=True)
        now = set(ikrig.keyed_frames(action))
        before = _part_keys.get(action.as_pointer())
        _part_keys[action.as_pointer()] = now
        if before is None:
            before = now - {scene.frame_current}        # first look: only the frame he is on can be new
        mine = part.animation_data.action if part.animation_data else None
        have = set(ikrig.keyed_frames(mine)) if mine is not None else set()
        for frame in sorted(now - before - have):
            if frame == scene.frame_current:            # elsewhere the handles are not showing that frame's pose
                with ikrig.quiet():
                    key_handles(part, frame)


@bpy.app.handlers.persistent
def forget_part_keys(*_args):
    _part_keys.clear()


class SSF_OT_XenoHandles(bpy.types.Operator):
    """Pose the part by dragging two handles, its middle and its tip, instead of turning its bones one at a time"""
    bl_idname = "scene_forge.xeno_handles"
    bl_label = "Posing Handles"
    bl_options = {'REGISTER', 'UNDO'}

    do: bpy.props.EnumProperty(items=[("pose", "Pose", ""), ("key", "Key", ""), ("reset", "Reset", ""), ("remove", "Remove", "")], default="pose")

    def execute(self, context):
        _top, arm = target(context)
        pair = pair_of(arm)
        rig = rigs_of(pair).get("part")
        if not can_have_handles(rig):
            self.report({'WARNING'}, "Put a part on the model first.")
            return {'CANCELLED'}
        if not rig.visible_get():
            self.report({'WARNING'}, "The part is hidden. Pick Out, or unhide it, first.")
            return {'CANCELLED'}
        if self.do == "remove":
            remove_handles(context, rig)
            self.report({'INFO'}, "Handles removed. The part keeps the pose it had.")
            return {'FINISHED'}
        if self.do == "reset":
            for pb in rig.pose.bones:
                pb.matrix_basis = Matrix.Identity(4)
            cover = _sheath_cover(rig)
            if cover is not None:
                for pb in cover.pose.bones:
                    pb.matrix_basis = Matrix.Identity(4)
            pose_pair(pair, context.scene.ssf_xeno_state)
            if has_handles(rig):
                settle_handles(context, rig)
            context.view_layer.update()
            self.report({'INFO'}, "Part pose reset to neutral.")
            return {'FINISHED'}
        if self.do == "key":
            if not has_handles(rig):
                self.report({'WARNING'}, "Add the handles first.")
                return {'CANCELLED'}
            frame = context.scene.frame_current
            key_handles(rig, frame)
            self.report({'INFO'}, f"Part pose keyed at frame {frame}.")
            return {'FINISHED'}
        add_handles(context, rig)
        if context.active_object is not None and context.active_object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        select_only(context, rig)
        bpy.ops.object.mode_set(mode='POSE')
        for pb in rig.pose.bones:
            pb.bone.select = pb.name == HANDLES[-1][0]
        rig.data.bones.active = rig.data.bones[HANDLES[-1][0]]
        self.report({'INFO'}, "Drag the tip or the middle handle with G. A key on the creature keys the part with it.")
        return {'FINISHED'}


# ---- the part's motion inside the creature's clip (2.5.112, his word: one seamless export per scene) ----
ROOT_TURN = Matrix.Rotation(-math.pi / 2.0, 4, 'X')


def clip_rigs(top):
    """The cover and part rigs on this creature whose motion belongs in its clip: those he has keyed."""
    arm = utils.find_armature_in_hierarchy(top)
    have = rigs_of(pair_of(arm))
    keyed = [r for r in have.values() if r.animation_data is not None and r.animation_data.action is not None
             and len(r.animation_data.action.fcurves)]
    return (arm, have) if keyed else (arm, {})


def _clip_bones(have):
    """The bones of both rigs as the one model the game wears, and which rig poses each."""
    bones, owner = {}, {}
    for kind in ("part", "cover"):              # the part first: its anchor is the one the pair shares
        rig = have.get(kind)
        if rig is None:
            continue
        for b in rig.data.bones:
            if b.name in bones or not b.name.startswith("XP"):      # the posing handles are his, not the game's
                continue
            bones[b.name] = {"parent": b.parent.name if b.parent else None,
                             "rest": [list(row) for row in b.matrix_local], "tail": list(b.tail_local)}
            owner[b.name] = rig
    return bones, owner


def add_to_clip(context, top, path, first_frame, fps):
    """Write the keyed part and cover into the creature's clip just exported. Returns a note for the export
    message ('' when there was nothing to add); raises xenoclip.XenoClipError naming what cannot be written."""
    from . import xenoclip
    arm, have = clip_rigs(top)
    if not have:
        return ""
    pair = pair_of(arm)
    for kind, rig in have.items():
        if max(abs(a - b) for ra, rb in zip(rig.matrix_basis, Matrix.Identity(4)) for a, b in zip(ra, rb)) > 1e-4:
            raise xenoclip.XenoClipError(
                f"the {kind} is moved, turned or sized on its own (Cover Only or Part Only), and the game model has "
                "no place for that yet; set it back to match the pair, or remove its keys")
    bone = pair.parent_bone
    bones, owner = _clip_bones(have)
    rig = xenoclip.Rig(bones, 1.0)
    rel = bone_world(arm, bone).inverted() @ pair.matrix_world          # where the pair sits on its bone, pose or no pose
    # the game's space is the model's world as it came in: its top object stands turned a quarter about X,
    # and wherever he has since moved the creature must not move the part on its bone
    frame = ROOT_TURN @ top.matrix_world.inverted() @ arm.matrix_world @ arm.data.bones[bone].matrix_local @ rel
    size = sum(abs(v) for v in frame.to_scale()) / 3.0
    rig = xenoclip.Rig(bones, size)
    with open(path, encoding="utf-8") as fh:
        times = xenoclip.clip_times(json.load(fh))
    if not times:
        raise xenoclip.XenoClipError("the creature's clip has no frames")
    keyed = [n for n in rig.nodes() if n in xenoclip.KEYED]
    tracks = {n: [] for n in keyed}
    scene = context.scene
    was = (scene.frame_current, scene.frame_subframe)
    try:
        for t in times:
            at = first_frame + (t - times[0]) * fps
            scene.frame_set(int(math.floor(at)), subframe=at - math.floor(at))
            context.view_layer.update()
            pose = {n: [list(row) for row in owner[n].pose.bones[n].matrix] for n in bones}
            for n in keyed:
                tracks[n].append(rig.keys(pose, n))
    finally:
        scene.frame_set(was[0], subframe=was[1])
    hang = re.sub(r'\.\d+', '', bone)
    added = xenoclip.add_to_file(path, hang, rig, [list(row) for row in frame], tracks, times)
    return f" (with the xeno part's own motion: {len(keyed)} bones under {hang}, {len(added)} added)"


def dress_cover(rig, species, reload=False):
    """Give a cover the species' own hide where its maps are on this PC (2.5.104, his word: the cover looked
    light beside the body because every cover wore the library's Siren hide). The outer layer only: the flesh
    inside is the same for every species. Returns how many pictures were put on."""
    maps = xenoparts.cover_maps(species, rig.get(PIECE_KEY) or "")
    done = 0
    if not maps:
        return 0
    for mesh in meshes_of(rig):
        if not utils._clean(mesh.name).endswith("_Cover"):
            continue
        for slot in mesh.material_slots:
            mat = slot.material
            if mat is None or not mat.use_nodes:
                continue
            for node in mat.node_tree.nodes:
                if node.type != 'TEX_IMAGE' or not node.outputs[0].links:
                    continue
                to = node.outputs[0].links[0]
                kind = {"Base Color": "colour", "Roughness": "rough"}.get(to.to_socket.name) or ("normal" if to.to_node.type == 'NORMAL_MAP' else "")
                if kind not in maps:
                    continue
                space = node.image.colorspace_settings.name if node.image else ("sRGB" if kind == "colour" else "Non-Color")
                try:
                    img = bpy.data.images.load(maps[kind], check_existing=True)
                    if reload:
                        img.reload()
                    node.image = img
                    node.image.colorspace_settings.name = space
                    done += 1
                except RuntimeError:        # a picture that will not load leaves the library's own in place
                    pass
    return done


# ---- the creature's own skin (2.5.100, his word: he could not pick a colour without seeing the species) ----
SKIN_NODE = "SSF Skin"


GAME_MATERIAL = "ssf_game_material"     # on a material: its full name in the game, which Blender's own name cuts short


def stamp_materials(filepath, objects):
    """Write on each material of a model just brought in its full name from the model file. Two of the game's
    materials that differ only at the end of a long name (Sirens _01 and _02) come in under names cut to the
    same letters, and both halves of the body wore the first one's skin (2.5.109, his report)."""
    table = xenoparts.gltf_mesh_materials(filepath)
    for obj in objects:
        if obj.type != 'MESH':
            continue
        name = obj.data.name
        if name not in table and len(name) > 4 and name[-4] == "." and name[-3:].isdigit():
            name = name[:-4]            # a second model with a mesh of the same name: Blender added .001
        names = table.get(name)
        if not names or len(names) != len(obj.material_slots):
            continue
        for slot, full in zip(obj.material_slots, names):
            cut = xenoparts.skin_base(slot.material.name) if slot.material is not None else ""
            if cut and full.lower().startswith(cut[:55]):       # the same material, by what is left of its name
                slot.material[GAME_MATERIAL] = full


def skin_pictures(top):
    """[(material, picture path)] for the body materials of a model that have a skin picture on this PC."""
    table = xenoparts.skin_table()
    out, seen = [], set()
    for mesh in body_meshes(top):
        for slot in mesh.material_slots:
            mat = slot.material
            if mat is None or mat.name in seen:
                continue
            seen.add(mat.name)
            picture = xenoparts.skin_for(mat.get(GAME_MATERIAL) or mat.name, table)
            if picture and os.path.isfile(picture):
                out.append((mat, picture))
    return out


def skin_is_on(top):
    return any(mat.use_nodes and SKIN_NODE in mat.node_tree.nodes for mesh in body_meshes(top)
               for mat in (s.material for s in mesh.material_slots) if mat is not None)


SKIN_ROUGH_NODE = "SSF Skin Shine"
SKIN_METAL = "ssf_skin_metal"      # on a body material: its metal value from before the skin went on


def set_skin(context, top, on):
    """Put the creature's own skin picture on its body, or take it off again. Returns how many materials have it."""
    done = 0
    for mesh in body_meshes(top):
        for slot in mesh.material_slots:
            mat = slot.material
            if mat is not None and mat.use_nodes and SKIN_NODE in mat.node_tree.nodes:
                mat.node_tree.nodes.remove(mat.node_tree.nodes[SKIN_NODE])
                if SKIN_ROUGH_NODE in mat.node_tree.nodes:      # the shader's own shine value comes back by itself
                    mat.node_tree.nodes.remove(mat.node_tree.nodes[SKIN_ROUGH_NODE])
                shader = next((n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
                if shader is not None and SKIN_METAL in mat:
                    shader.inputs["Metallic"].default_value = mat[SKIN_METAL]
                    del mat[SKIN_METAL]
    if not on:
        return 0
    for mat, picture in skin_pictures(top):
        mat.use_nodes = True
        nodes = mat.node_tree.nodes
        shader = next((n for n in nodes if n.type == 'BSDF_PRINCIPLED'), None)
        if shader is None:
            continue
        node = nodes.new('ShaderNodeTexImage')
        node.name = node.label = SKIN_NODE
        node.location = (shader.location.x - 320, shader.location.y)
        node.image = bpy.data.images.load(picture, check_existing=True)
        node.image.alpha_mode = 'NONE'
        mat.node_tree.links.new(node.outputs["Color"], shader.inputs["Base Color"])
        # The model files give no metal value, so the importer makes the body full metal, and metal draws its
        # colour dark and saturated: the Octohorse came out dark red-brown, not its own tan (2.5.107).
        metal = shader.inputs["Metallic"]
        if not metal.is_linked and metal.default_value > 0.0:
            mat[SKIN_METAL] = metal.default_value
            metal.default_value = 0.0
        # the creature's own shine, where its picture is beside the colour one (2.5.108, his word: the body's
        # shine is matched to the creature's skin; without the picture the imported value stays)
        rough = xenoparts.skin_rough(picture)
        if rough and not shader.inputs["Roughness"].is_linked:
            shine = nodes.new('ShaderNodeTexImage')
            shine.name = shine.label = SKIN_ROUGH_NODE
            shine.location = (shader.location.x - 320, shader.location.y - 300)
            shine.image = bpy.data.images.load(rough, check_existing=True)
            shine.image.colorspace_settings.name = 'Non-Color'
            mat.node_tree.links.new(shine.outputs["Color"], shader.inputs["Roughness"])
        nodes.active = node            # what the viewport's Texture colour shows
        done += 1
    if done:
        # Solid view shows neither the skin nor the chosen colour of the parts: Material Preview shows both
        # (2.5.106, his word; before, Solid was put into its texture mode, which showed the skin but no colour)
        for area in (context.screen.areas if context.screen else ()):
            if area.type == 'VIEW_3D':
                for space in area.spaces:
                    if space.type == 'VIEW_3D' and space.shading.type == 'SOLID':
                        space.shading.type = 'MATERIAL'
    return done


def skin_after_import(context, tops):
    """Called when a model is brought in: its skin goes on when Show Skin is ticked."""
    if not getattr(context.scene, "ssf_show_skin", False):
        return
    for top in tops:
        try:
            set_skin(context, top, True)
        except (RuntimeError, OSError):     # a picture that will not load must not stop the import
            pass


def _skin_changed(self, context):
    top, _arm = target(context)
    if top is not None:
        set_skin(context, top, self.ssf_show_skin)


COVER_BATCH_SCRIPT = r"D:\Dev\Starfield\scratch\xeno-parts\tool\xeno_covers_batch.py"
_cover_bake = {"proc": None, "species": ""}


def _cover_bake_running():
    proc = _cover_bake.get("proc")
    return proc is not None and proc.poll() is None


def _reload_species_covers(context, species):
    """Reload any cover images on disk for this species and refresh the active cover in the viewport."""
    stem = species.replace(" ", "_")
    marker = os.path.normcase(os.path.join("covers", stem))
    for img in bpy.data.images:
        fp = bpy.path.abspath(img.filepath) if img.filepath else ""
        if fp and marker in os.path.normcase(fp) and os.path.isfile(fp):
            try:
                img.reload()
            except RuntimeError:
                pass
    top, arm = target(context)
    if top is not None and arm is not None and species_of(top) == species:
        have = rigs_of(pair_of(arm))
        if "cover" in have:
            dress_cover(have["cover"], species, reload=True)
    if context.screen:
        for area in context.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()


class SSF_OT_XenoRebuildCover(bpy.types.Operator):
    """Save this placement, rebuild this species' cover textures in the background, and reload them in Blender"""
    bl_idname = "scene_forge.xeno_rebuild_cover"
    bl_label = "Rebuild Cover Skin"

    _timer = None
    _species = ""

    def invoke(self, context, event):
        if _cover_bake_running():
            self.report({'WARNING'}, f"Already rebuilding cover skin for {_cover_bake.get('species')}.")
            return {'CANCELLED'}
        if not os.path.isfile(COVER_BATCH_SCRIPT):
            self.report({'ERROR'}, f"Cover batch script not found: {COVER_BATCH_SCRIPT}")
            return {'CANCELLED'}
        py = shutil.which("python") or shutil.which("py")
        if not py:
            self.report({'ERROR'}, "System Python not found on PATH.")
            return {'CANCELLED'}
        top, arm = target(context)
        if top is None or arm is None:
            self.report({'WARNING'}, "Pick a creature first.")
            return {'CANCELLED'}
        have = rigs_of(pair_of(arm))
        if "cover" not in have:
            self.report({'WARNING'}, "Add a cover to the model first.")
            return {'CANCELLED'}
        # Save latest placement and fitted cover shape so the batch script bakes the current state
        if bpy.ops.scene_forge.xeno_save() != {'FINISHED'}:
            return {'CANCELLED'}
        species = species_of(top)
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            proc = subprocess.Popen(
                [py, COVER_BATCH_SCRIPT, species, "--with-sheaths"],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, creationflags=flags)
        except OSError as err:
            self.report({'ERROR'}, f"Could not start cover rebuild: {err}")
            return {'CANCELLED'}
        _cover_bake["proc"] = proc
        _cover_bake["species"] = species
        self._species = species
        self._timer = context.window_manager.event_timer_add(0.5, window=context.window)
        context.window_manager.modal_handler_add(self)
        self.report({'INFO'}, f"Rebuilding cover skin for {species} in the background...")
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        if event.type != 'TIMER':
            return {'PASS_THROUGH'}
        proc = _cover_bake.get("proc")
        if proc is None:
            self._finish(context)
            return {'CANCELLED'}
        rc = proc.poll()
        if rc is None:
            return {'PASS_THROUGH'}
        out = ""
        try:
            out, _ = proc.communicate(timeout=1)
        except Exception:
            pass
        species = self._species
        self._finish(context)
        if rc == 0:
            _reload_species_covers(context, species)
            summary = [ln.strip() for ln in (out or "").splitlines() if ln.strip().startswith(("DONE", "END", "FAIL", "HELD"))]
            tail = summary[-1] if summary else "done"
            self.report({'INFO'}, f"Rebuilt cover skin for {species} ({tail}).")
        else:
            lines = [ln.strip() for ln in (out or "").splitlines() if ln.strip()]
            tail = lines[-1][:180] if lines else f"exit code {rc}"
            self.report({'ERROR'}, f"Cover rebuild failed for {species}: {tail}")
        return {'FINISHED'}

    def _finish(self, context):
        if self._timer is not None:
            context.window_manager.event_timer_remove(self._timer)
            self._timer = None
        _cover_bake["proc"] = None
        _cover_bake["species"] = ""
        if context.screen:
            for area in context.screen.areas:
                if area.type == 'VIEW_3D':
                    area.tag_redraw()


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
    if pair is not None:
        pose_pair(pair, self.ssf_xeno_state)
        pair[STATE_KEY] = self.ssf_xeno_state


def _tint_changed(self, context):
    _top, arm = target(context)
    pair = pair_of(arm)
    apply_tint(rigs_of(pair).values(), self.ssf_xeno_tint)
    if pair is not None:
        pair[TINT_KEY] = self.ssf_xeno_tint


def _sized(which):
    """What a size slider works on: the pair (both pieces together), or one piece's rig."""
    _top, arm = target(bpy.context)
    pair = pair_of(arm) if arm is not None else None
    if pair is None:
        return None
    return pair if which == "pair" else rigs_of(pair).get(which)


def size_of(obj):
    return sum(abs(v) for v in obj.scale) / 3.0


def set_size(obj, value):
    """One number for all three directions, keeping any stretch he gave it by hand (S then X, Y or Z)."""
    now = size_of(obj)
    if now < 1e-9:
        obj.scale = (value, value, value)
    else:
        obj.scale = tuple(v * value / now for v in obj.scale)


def _size_prop(which, name, description):
    def get(_self):
        obj = _sized(which)
        return size_of(obj) if obj is not None else 1.0

    def put(_self, value):
        obj = _sized(which)
        if obj is not None:
            set_size(obj, value)

    return bpy.props.FloatProperty(name=name, description=description, get=get, set=put, min=0.01, soft_min=0.2,
                                   soft_max=3.0, step=1, precision=3, options={'SKIP_SAVE'})


SIZE_PROPS = {"pair": "ssf_xeno_size", "cover": "ssf_xeno_cover_size", "part": "ssf_xeno_part_size"}


def import_gender_options(scene):
    """Saved gender options for the currently selected Race/Model in Bring In a Model."""
    race = getattr(scene, "ssf_selected_race", "NONE")
    filename = getattr(scene, "ssf_selected_model", "NONE")
    if race in ("", "NONE", "Human") or filename in ("", "NONE") or filename.startswith(utils.VCO_MODEL_PREFIX):
        return ()
    if not library()["pieces"]:
        return ()
    species = xenoparts.xeno_species(utils.species_of_model(race, os.path.splitext(filename)[0]), race)
    data = placements()
    opts = []
    rec_m, how_m = xenoparts.find(data, species, "housing")
    if rec_m is not None and how_m == "saved" and rec_m.get("cover", xenoparts.NONE) != xenoparts.NONE:
        opts.append(("MALE", "Male", f"Import with saved Cover and Part for {species}"))
    rec_f, how_f = xenoparts.find(data, species, "opening")
    if rec_f is not None and how_f == "saved" and rec_f.get("cover", xenoparts.NONE) != xenoparts.NONE:
        opts.append(("FEMALE", "Female", f"Import with saved Y Mound for {species}"))
    if not opts:
        return ()
    return (("NONE", "None", "Import creature body only"),) + tuple(opts)


def _gender_items(self, context):
    scene = context.scene if context else None
    opts = import_gender_options(scene) if scene else ()
    _items["gender"] = list(opts) if opts else [("NONE", "None", "Import creature body only")]
    return _items["gender"]


def attach_after_import(context, tops):
    """Attach the selected Male or Female saved placement right after Import Model."""
    scene = context.scene
    choice = getattr(scene, "ssf_import_xeno_gender", "NONE")
    if choice not in ("MALE", "FEMALE") or not tops:
        return
    if not import_gender_options(scene):
        return
    group = "housing" if choice == "MALE" else "opening"
    valid_ids = {o[0] for o in import_gender_options(scene)}
    if choice not in valid_ids:
        return
    scene.ssf_xeno_group = group
    try:
        bpy.ops.scene_forge.xeno_add(saved=True)
    except Exception:
        pass


def register_props():
    S = bpy.types.Scene
    if autokey_part_handles not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(autokey_part_handles)
    if forget_part_keys not in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.append(forget_part_keys)
    S.ssf_xeno_group = bpy.props.EnumProperty(
        name="Placing", items=[("housing", "Cover and Part", "A cover that houses a part, with its part"),
                               ("opening", "Y Mound", "The Y mound, an opening with no part")], default="housing")
    S.ssf_xeno_cover = bpy.props.EnumProperty(name="Cover", items=_piece_items("cover"),
                                              description="What the part rests in: a sheath or a mound")
    S.ssf_xeno_part = bpy.props.EnumProperty(name="Part", items=_piece_items("part"), description="The part itself")
    S.ssf_xeno_tint = bpy.props.EnumProperty(name="Colour", items=_tint_items, update=_tint_changed)
    S.ssf_import_xeno_gender = bpy.props.EnumProperty(
        name="Gender", items=_gender_items,
        description="Attach this species' saved Male (Cover and Part) or Female (Y Mound) piece on import")
    S.ssf_xeno_state = bpy.props.EnumProperty(
        name="Shown", items=[("stowed", "Stowed", "The part hidden inside, the cover shut"),
                             ("out", "Out", "The part out, the cover open")],
        default="out", update=_state_changed)
    S.ssf_show_skin = bpy.props.BoolProperty(
        name="Show Skin", default=True, update=_skin_changed,
        description="Show the creature's own skin on its body, from the skin pictures on this PC, so you can see what it looks like")
    _register_sizes()


def _register_sizes():
    S = bpy.types.Scene
    S.ssf_xeno_size = _size_prop("pair", "Size", "The size of everything placed here, cover and part together. Saved with the placement")
    S.ssf_xeno_cover_size = _size_prop("cover", "Cover Size", "The cover's own size, on top of Size. Saved with the placement")
    S.ssf_xeno_part_size = _size_prop("part", "Part Size", "The part's own size, on top of Size. Saved with the placement")


def unregister_props():
    S = bpy.types.Scene
    for lst, name in ((bpy.app.handlers.depsgraph_update_post, "autokey_part_handles"), (bpy.app.handlers.load_pre, "forget_part_keys")):
        for h in list(lst):
            if getattr(h, "__name__", "") == name:
                lst.remove(h)
    for name in ("ssf_xeno_group", "ssf_xeno_cover", "ssf_xeno_part", "ssf_xeno_tint", "ssf_xeno_state", "ssf_show_skin", "ssf_import_xeno_gender", *SIZE_PROPS.values()):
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
    if skin_pictures(top):
        look.fields(body).prop(scene, "ssf_show_skin", text="Show Skin")
    row = look.fields(body).row(align=True)
    row.prop(scene, "ssf_xeno_group", expand=True)
    group, want = wanted(scene)
    col = look.fields(body)
    if group == "housing":
        col.prop(scene, "ssf_xeno_cover", text="Cover")
        col.prop(scene, "ssf_xeno_part", text="Part")
    col.prop(scene, "ssf_xeno_tint", text="Colour")
    on_model = have and pair.get(GROUP_KEY, "housing") == group
    same = on_model and all((have[k].get(PIECE_KEY) if k in have else xenoparts.NONE) == want[k] for k in KINDS)
    species = species_of(top)
    rec, how = xenoparts.find(placements(), species, group)
    if not same:
        text = "Swap to These" if on_model else ("Add to Model" if group == "housing" else y_button_text(how))
        look.button(body, "scene_forge.xeno_add", text, 'IMPORT', main=True)
    if how and group == "housing" and rec.get("cover", xenoparts.NONE) != xenoparts.NONE \
            and not (on_model and all((have[k].get(PIECE_KEY) if k in have else xenoparts.NONE) == rec.get(k) for k in KINDS)):
        op = body.operator("scene_forge.xeno_add", text=f"Load {'Saved' if how == 'saved' else 'Suggested'}: {names_of(rec)}", icon='FILE_REFRESH')
        op.saved = True
    if not on_model:
        if have:
            look.tip(body, context, "The model carries one at a time. Adding this takes the other off; its saved placement is kept.")
        else:
            look.tip(body, context, "Each species keeps two placements: its cover with a part, and its Y mound.")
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
    look.button(sub, "scene_forge.xeno_centre", "Centre on Body", 'ALIGN_CENTER')
    sizes = look.fields(sub)
    if "part" in have:
        sizes.prop(scene, SIZE_PROPS["pair"], text="Size, Both", slider=True)
        sizes.prop(scene, SIZE_PROPS["cover"], text="Cover Only", slider=True)
        sizes.prop(scene, SIZE_PROPS["part"], text="Part Only", slider=True)
    else:
        sizes.prop(scene, SIZE_PROPS["pair"], text="Size", slider=True)
    if can_have_handles(have.get("part")):
        pose = look.group(body, "Pose the Part", 'POSE_HLT')
        if has_handles(have["part"]):
            row = look.buttons(pose)
            row.operator("scene_forge.xeno_handles", text="Pose", icon='POSE_HLT').do = "pose"
            row.operator("scene_forge.xeno_handles", text="Key Part Pose", icon='KEY_HLT').do = "key"
            row.operator("scene_forge.xeno_handles", text="Reset Pose", icon='LOOP_BACK').do = "reset"
            if handles_held(have["part"]):
                look.tip(pose, context, "Stowed in this cover the part hangs on its own. The handles work when it is Out.")
            else:
                look.tip(pose, context, "Drag the tip or the middle handle with G. A key on the creature keys the part with it.")
            look.button(pose, "scene_forge.xeno_handles", "Remove Handles", 'X').do = "remove"
        else:
            look.button(pose, "scene_forge.xeno_handles", "Add Posing Handles", 'POSE_HLT').do = "pose"
            look.tip(pose, context, "Two handles, the middle and the tip. The part bends to follow them.")
    if "cover" in have:
        on = fit_is_on(have["cover"])
        row = look.buttons(body)
        row.operator("scene_forge.xeno_fit", text="Fit Edge to Body", icon='MOD_SHRINKWRAP', depress=on)
    if how == "proposed" and untouched(arm, pair, rec):
        look.tip(body, context, "This is a suggestion worked out from your other placements. Approve it as it is, or change it and save.")
        look.button(body, "scene_forge.xeno_save", f"Approve {GROUP_LABEL[group]} for {species}", 'CHECKMARK', main=True)
    else:
        look.button(body, "scene_forge.xeno_save", f"Save {GROUP_LABEL[group]} for {species}", 'FILE_TICK', main=True)
    if "cover" in have and os.path.isfile(COVER_BATCH_SCRIPT):
        row = look.buttons(body)
        if _cover_bake_running():
            row.enabled = False
            row.operator("scene_forge.xeno_rebuild_cover", text=f"Rebuilding {_cover_bake.get('species', '')}...", icon='TIME')
        else:
            row.operator("scene_forge.xeno_rebuild_cover", text="Rebuild Cover Skin", icon='IMAGE_RGB')
    look.button(body, "scene_forge.xeno_remove", "Remove from Model", 'TRASH')


classes = (SSF_OT_XenoAdd, SSF_OT_XenoSelect, SSF_OT_XenoCentre, SSF_OT_XenoHandles, SSF_OT_XenoFit, SSF_OT_XenoSave, SSF_OT_XenoRebuildCover, SSF_OT_XenoRemove)
