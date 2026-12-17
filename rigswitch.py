"""Switch an actor in an open .blend from the SFF Body template to a VCO body.

The VCO body is imported where the old actor stands. Each animation on the old rig is
carried onto the VCO rig at the frames the old one has keys, keeping every bone's
world-space turn away from its rest (same rule as the clip converter it replaces):
    delta(f) = W_old(f) * inverse(Rest_old)        (world space)
    W_new(f) = delta(f) * Rest_new                  (rotation)
Positions follow the new rig's own bone lengths, plus any travel the old rig keys
(the hips' movement, or a bone slid on purpose), in the same world direction.

The old actor is kept, hidden, in its own collection; its action is renamed
"<name> SFF" and kept with a fake user. Nothing is deleted.
"""
import bpy
import mathutils

from . import markers
from . import utils

OLD_COLLECTION = "SFF Body (before VCO)"
OLD_SUFFIX = " SFF"
LAST_SUMMARY = {}


# Bones every human body has; a creature rig (the grub, a leech) lacks them.
HUMAN_BONES = ("C_Head", "C_Spine2", "L_Thigh", "R_Thigh", "L_Wrist", "R_Wrist", "L_Foot", "R_Foot")
MIN_CARRIED = 50


class SwitchProblem(Exception):
    pass


def is_human_rig(rig):
    return rig is not None and rig.type == 'ARMATURE' and all(b in rig.data.bones for b in HUMAN_BONES)


def human_actors(scene, find_rig):
    """Top objects in the scene whose rig is a human body not yet switched."""
    out = []
    for obj in scene.objects:
        if obj.parent is None and "ssf_body" not in obj and is_human_rig(find_rig(obj)):
            out.append(obj)
    return out


def _hierarchy(top):
    out, stack = [], [top]
    while stack:
        obj = stack.pop()
        out.append(obj)
        stack.extend(obj.children)
    return out


def _ordered(bones):
    return sorted(bones, key=lambda b: len(b.parent_recursive))


def _keyed(action):
    """{bone name: sorted keyed frames} and {bone name: set of channel names keyed}."""
    frames, channels = {}, {}
    for fc in action.fcurves:
        path = fc.data_path
        if not path.startswith('pose.bones["'):
            continue
        name = path.split('"')[1]
        frames.setdefault(name, set()).update(k.co.x for k in fc.keyframe_points)
        channels.setdefault(name, set()).add(path.rsplit(".", 1)[1])
    return {n: sorted(f) for n, f in frames.items()}, channels


def actions_of(rig):
    ad = rig.animation_data
    acts = []
    if ad and ad.action:
        acts.append(ad.action)
    if ad:
        for track in ad.nla_tracks:
            for strip in track.strips:
                if strip.action and strip.action not in acts:
                    acts.append(strip.action)
    return acts


def solve_frame(old_rig, new_rig, shared):
    """New rig's pose-bone bases {name: (quat, loc, scale)} for the old rig's current pose.

    Also returns the world matrices the new rig takes, for checking.
    """
    ow, nw = old_rig.matrix_world, new_rig.matrix_world
    old_world = {pb.name: ow @ pb.matrix for pb in old_rig.pose.bones}
    new_world, out = {}, {}
    for bone in _ordered(new_rig.data.bones):
        name = bone.name
        parent_world = new_world[bone.parent.name] if bone.parent else nw
        rest_rel = (bone.parent.matrix_local.inverted() @ bone.matrix_local) if bone.parent else bone.matrix_local
        if name not in shared:
            new_world[name] = parent_world @ rest_rel
            continue
        opb = old_rig.pose.bones[name]
        ob = opb.bone
        old_rest_world = ow @ ob.matrix_local
        new_rest_world = nw @ bone.matrix_local
        want_rot = (old_world[name].to_quaternion() @ old_rest_world.to_quaternion().inverted()
                    @ new_rest_world.to_quaternion())
        base_rot = (rest_rel.to_quaternion().inverted() @ parent_world.to_quaternion().inverted() @ want_rot)
        # Travel: the old basis offset, seen in world space, put into the new bone's rest frame.
        old_parent_world = (ow @ opb.parent.matrix) if opb.parent else ow
        old_rest_rel = (ob.parent.matrix_local.inverted() @ ob.matrix_local) if ob.parent else ob.matrix_local
        travel = old_parent_world.to_quaternion() @ (old_rest_rel.to_quaternion() @ opb.location)
        loc = rest_rel.to_quaternion().inverted() @ (parent_world.to_quaternion().inverted() @ travel)
        scale = opb.scale.copy()
        basis = mathutils.Matrix.LocRotScale(loc, base_rot, scale)
        new_world[name] = parent_world @ rest_rel @ basis
        out[name] = (base_rot.normalized(), loc, scale)
    return out, new_world, old_world


def bone_map(old_rig, new_rig, name):
    """k = inverse(old rest turn) * new rest turn, in world space. When the bone's parent has
    the same name in both rigs (or both are top bones), the new basis is exactly
    k^-1 * old basis * k for the turn and k^-1 * old offset for the travel."""
    ob, nb = old_rig.data.bones[name], new_rig.data.bones[name]
    old_parent = ob.parent.name if ob.parent else None
    new_parent = nb.parent.name if nb.parent else None
    if old_parent != new_parent:
        return None
    k = ((old_rig.matrix_world @ ob.matrix_local).to_quaternion().inverted()
         @ (new_rig.matrix_world @ nb.matrix_local).to_quaternion())
    return k.normalized()


def _quat_matrix(k):
    """The 4x4 linear map q -> k^-1 q k on (w, x, y, z), so whole curves map at once."""
    ki = k.inverted()
    cols = []
    for e in ((1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 1, 0), (0, 0, 0, 1)):
        q = ki @ mathutils.Quaternion(e) @ k
        cols.append((q.w, q.x, q.y, q.z))
    return [[cols[c][r] for c in range(4)] for r in range(4)]


def _curves(action, name, prop, size):
    path = f'pose.bones["{name}"].{prop}'
    found = [action.fcurves.find(path, index=i) for i in range(size)]
    return path, found


def _same_timing(curves):
    """All channels keyed at the same frames with the same handle x positions."""
    if any(c is None for c in curves):
        return False
    first = curves[0]
    if any(m.type != 'CYCLES' for c in curves for m in c.modifiers):
        return False
    for c in curves[1:]:
        if len(c.keyframe_points) != len(first.keyframe_points):
            return False
        for a, b in zip(first.keyframe_points, c.keyframe_points):
            if (abs(a.co.x - b.co.x) > 1e-6 or abs(a.handle_left.x - b.handle_left.x) > 1e-6
                    or abs(a.handle_right.x - b.handle_right.x) > 1e-6):
                return False
    return True


def _write_mapped(new_act, name, path, src, matrix):
    """New curves = matrix * old curves, key by key and handle by handle (exact for
    curves evaluated channel by channel). Auto-clamped handles become Aligned so
    Blender keeps the mapped shape instead of re-clamping it."""
    size = len(src)
    for r in range(size):
        fc = new_act.fcurves.new(path, index=r, action_group=name)
        fc.extrapolation = src[0].extrapolation
        if src[0].modifiers:
            fc.modifiers.new('CYCLES')
        n = len(src[0].keyframe_points)
        fc.keyframe_points.add(n)
        for i in range(n):
            ks = [c.keyframe_points[i] for c in src]
            k0, kp = ks[0], fc.keyframe_points[i]

            def mix(attr):
                return sum(matrix[r][c] * getattr(ks[c], attr).y for c in range(size))
            kp.co = (k0.co.x, mix("co"))
            kp.handle_left = (k0.handle_left.x, mix("handle_left"))
            kp.handle_right = (k0.handle_right.x, mix("handle_right"))
            kp.interpolation = k0.interpolation
            kp.easing = k0.easing
            for side in ("handle_left_type", "handle_right_type"):
                t = getattr(ks[r], side)
                setattr(kp, side, 'ALIGNED' if t in ('AUTO_CLAMPED', 'AUTO') else t)
        fc.update()


def carry_action(context, old_rig, new_rig, action, new_name):
    """Build the new rig's version of one action; returns (new action, report dict).

    Bones whose parent matches map their curves exactly (keys and handles). Any other
    bone is solved frame by frame at the frames its old curves have keys.
    """
    frames, channels = _keyed(action)
    shared = {b.name for b in new_rig.data.bones} & {b.name for b in old_rig.data.bones}
    keyed_shared = shared & set(frames)
    left = sorted(set(frames) - shared)

    new_act = bpy.data.actions.new(new_name)
    for attr in ("use_frame_range", "frame_start", "frame_end", "use_cyclic"):
        if hasattr(action, attr):
            try:
                setattr(new_act, attr, getattr(action, attr))
            except (AttributeError, TypeError):
                pass
    for pb in new_rig.pose.bones:
        pb.rotation_mode = 'QUATERNION'

    sampled = set()
    for name in sorted(keyed_shared):
        k = bone_map(old_rig, new_rig, name)
        rot_path, rot = _curves(action, name, "rotation_quaternion", 4)
        loc_path, loc = _curves(action, name, "location", 3)
        scl_path, scl = _curves(action, name, "scale", 3)
        has_rot, has_loc = any(rot), any(loc)
        if (k is None or old_rig.pose.bones[name].rotation_mode != 'QUATERNION'
                or (has_rot and not _same_timing(rot)) or (has_loc and not _same_timing(loc))
                or (any(scl) and not _same_timing(scl))):
            sampled.add(name)
            continue
        if has_rot:
            _write_mapped(new_act, name, rot_path, rot, _quat_matrix(k))
        if has_loc:
            m3 = k.inverted().to_matrix()
            _write_mapped(new_act, name, loc_path, loc, [[m3[r][c] for c in range(3)] for r in range(3)])
        if any(scl):
            _write_mapped(new_act, name, scl_path, scl, [[1.0 if r == c else 0.0 for c in range(3)] for r in range(3)])

    if sampled:
        _sample_bones(context, old_rig, new_rig, action, new_act, sampled, frames, channels, shared)
    return new_act, {"bones": len(keyed_shared), "exact": len(keyed_shared) - len(sampled),
                     "sampled": sorted(sampled), "left": left}


def _sample_bones(context, old_rig, new_rig, action, new_act, names, frames, channels, shared):
    """Solve the given bones frame by frame, keyed where each was keyed before."""
    old_ad = old_rig.animation_data or old_rig.animation_data_create()
    keep_action = old_ad.action
    old_ad.action = action
    new_ad = new_rig.animation_data or new_rig.animation_data_create()
    keep_new = new_ad.action
    new_ad.action = new_act
    scene = context.scene
    keep_frame = (scene.frame_current, scene.frame_subframe)
    last_q = {}
    try:
        for f in sorted({f for n in names for f in frames[n]}):
            whole = int(f)
            scene.frame_set(whole, subframe=f - whole)
            bases, _nw, _ow = solve_frame(old_rig, new_rig, shared)
            for name in names:
                if f not in frames[name]:
                    continue
                q, loc, scale = bases[name]
                prev = last_q.get(name)
                if prev is not None and prev.dot(q) < 0.0:
                    q = -q
                last_q[name] = q
                pb = new_rig.pose.bones[name]
                pb.rotation_quaternion = q
                pb.location = loc
                pb.scale = scale
                pb.keyframe_insert("rotation_quaternion", frame=f, group=name)
                pb.keyframe_insert("location", frame=f, group=name)
                if "scale" in channels.get(name, ()):
                    pb.keyframe_insert("scale", frame=f, group=name)
    finally:
        old_ad.action = keep_action
        new_ad.action = keep_new
        scene.frame_set(keep_frame[0], subframe=keep_frame[1])


def measure(context, old_rig, new_rig, old_action, new_action, step=1):
    """Largest world-turn difference (degrees) between what each shared bone should do
    and what the new rig does, over every frame of the action."""
    import math
    shared = {b.name for b in new_rig.data.bones} & {b.name for b in old_rig.data.bones}
    frames, _ch = _keyed(old_action)
    shared &= set(frames)
    ow, nw = old_rig.matrix_world, new_rig.matrix_world
    old_ad = old_rig.animation_data
    new_ad = new_rig.animation_data
    keep = (old_ad.action, new_ad.action, context.scene.frame_current)
    old_ad.action, new_ad.action = old_action, new_action
    start, end = (int(round(v)) for v in old_action.frame_range)
    worst, worst_at = 0.0, None
    worst_move = 0.0
    try:
        for f in range(start, end + 1, step):
            context.scene.frame_set(f)
            for name in shared:
                ob, nb = old_rig.pose.bones[name], new_rig.pose.bones[name]
                want = ((ow @ ob.matrix).to_quaternion() @ (ow @ ob.bone.matrix_local).to_quaternion().inverted()
                        @ (nw @ nb.bone.matrix_local).to_quaternion())
                got = (nw @ nb.matrix).to_quaternion()
                d = want.rotation_difference(got)
                ang = math.degrees(2.0 * math.atan2(math.sqrt(d.x * d.x + d.y * d.y + d.z * d.z), abs(d.w)))
                if ang > worst:
                    worst, worst_at = ang, (name, f)
            for name in ("C_Head", "L_Wrist", "R_Wrist", "L_Foot", "R_Foot", "C_Hips"):
                if name in shared:
                    a = (ow @ old_rig.pose.bones[name].matrix).translation
                    b = (nw @ new_rig.pose.bones[name].matrix).translation
                    worst_move = max(worst_move, (a - b).length)
    finally:
        old_ad.action, new_ad.action = keep[0], keep[1]
        context.scene.frame_set(keep[2])
    return {"max_degrees": worst, "at": worst_at, "max_metres": worst_move}


def stash_old(context, old_top):
    """Move the old actor into a hidden collection; rename its top and actions."""
    coll = bpy.data.collections.get(OLD_COLLECTION)
    if coll is None:
        coll = bpy.data.collections.new(OLD_COLLECTION)
        context.scene.collection.children.link(coll)
    for obj in _hierarchy(old_top):
        for c in list(obj.users_collection):
            c.objects.unlink(obj)
        coll.objects.link(obj)
    coll.hide_viewport = True
    coll.hide_render = True
    lc = _find_layer_collection(context.view_layer.layer_collection, coll)
    if lc:
        lc.exclude = True
    return coll


def _find_layer_collection(lc, coll):
    if lc.collection == coll:
        return lc
    for child in lc.children:
        found = _find_layer_collection(child, coll)
        if found:
            return found
    return None


def switch(context, old_top, old_rig, new_top, new_rig, actions):
    """Carry every action over, stand the new actor where the old one was, hide the old one,
    and point the panel's settings at the new actor. Returns a summary dict."""
    scene = context.scene
    try:
        target_was = scene.ssf_export_target
    except (TypeError, ValueError):
        target_was = ""
    new_top.matrix_world = old_top.matrix_world.copy()
    context.view_layer.update()

    active = old_rig.animation_data.action if old_rig.animation_data else None
    carried, left, bones, notes, sampled = {}, set(), 0, [], set()
    for act in actions:
        name = act.name
        act.name = name + OLD_SUFFIX
        act.use_fake_user = True
        new_act, rep = carry_action(context, old_rig, new_rig, act, name)
        new_act.use_fake_user = act is not active
        carried[act] = new_act
        left.update(rep["left"])
        bones = max(bones, rep["bones"])
        sampled.update(rep["sampled"])
    if bones < MIN_CARRIED:
        raise SwitchProblem(f"only {bones} bones matched the VCO body; is {old_top.name} a human actor?")
    first = active if active in carried else actions[0]
    (new_rig.animation_data or new_rig.animation_data_create()).action = carried[first]
    check = measure(context, old_rig, new_rig, first, carried[first])

    old_name = old_top.name
    old_top.name = old_name + OLD_SUFFIX
    # The VCO body takes the actor's name (sets and the Target follow it), unless that was only
    # an import's generic name (Root, Root.001): then it keeps its species name.
    if utils._clean(old_name) not in utils.GENERIC_TOP_NAMES:
        new_top.name = old_name

    old_objs = set(_hierarchy(old_top))
    new_objs = {utils_clean(o.name): o for o in _hierarchy(new_top)}
    # The Target list is built from names, so set it again after the renames.
    try:
        scene.ssf_export_target = new_top.name if target_was in ("", old_name) else target_was
    except (TypeError, ValueError):
        notes.append("Pick the export Target again.")
    partner = scene.ssf_partner
    if partner is not None and partner in old_objs:
        pname = utils_clean(partner.name)
        if partner == old_top:
            scene.ssf_partner = new_top
        elif partner == old_rig:
            scene.ssf_partner = new_rig
        elif pname in new_objs:
            scene.ssf_partner = new_objs[pname]
        elif markers.FROM_TEMPLATE.get(pname) in new_objs:
            # 2.5.42: the template's nipple or opening empty becomes the marker on her skin (her
            # L_Nipple bone is 30 mm inside the breast).
            scene.ssf_partner = new_objs[markers.FROM_TEMPLATE[pname]]
        elif pname in new_rig.data.bones:
            scene.ssf_partner = new_rig
            scene.ssf_partner_bone = pname
        else:
            notes.append(f"Partner '{partner.name}' has no match on the VCO body; pick it again.")
    stash_old(context, old_top)
    global LAST_SUMMARY
    LAST_SUMMARY = {"actions": len(carried), "bones": bones, "left": sorted(left), "sampled": sorted(sampled),
            "check": check, "notes": notes}
    return LAST_SUMMARY


def utils_clean(name):
    import re
    return re.sub(r'\.\d+$', '', name)
