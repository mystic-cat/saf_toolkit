"""IK Body Curve: pose a long creature without legs by pulling handles, the Xenogrub (LarvaA,
every model) and the Heatleech (ParasiteA); since 2.5.77 also the floaters, mantas and swimmers, whose
wings and fins get a curve each (_family).

These rigs have no COM bone (COM is the armature object), no connected bone and no bone whose
tail points at its child, so the spine cannot take Blender's IK directly. As IK Legs and Arms
does on VCO, each half of the body gets a hidden helper chain, joint on joint with the game
spine. The chain lies along a smooth curve (Blender's Spline IK) through three points: its
start, a Mid handle and an end handle (Head or Tail). The game bones copy riders on the chain.
The body's two halves start at the Body handle. The Heatleech's two tail tips are curves of
their own, starting where they leave the tail.

- Moving Body carries the whole creature, turning it turns the whole creature.
- Head and Tail pull the ends; the chain keeps its length, so the head stops where the body
  ends (like an arm that cannot reach). Their Mid handles shape the curve.
- Where C_Head is only the lower jaw (_skull), Head holds the skull and the jaw rides along.
- A jaw (2.5.120) is one bone that turns towards a handle on its tip, as on the creatures with legs.
- Turning Head or Tail turns only the head or the last tail bone (as the hand on VCO).
- Adding moves nothing on keyed frames; Remove and the clip export bake plain keys (ikrig).
"""
import math

import re

import bpy
from mathutils import Matrix, Vector

from . import ikrig

P = ikrig.CONTROL_PREFIX
BODY = P + "Body"
SAME_M = 1e-4          # joints closer than this are one joint (the grub's C_Spine and C_hips)
MIN_JOINTS = 3         # a half needs at least two helper bones
LONG_SIDE = 3          # a side chain this long is a leg: not a body-curve creature


def is_body(armature):
    """True when the rig has the body-curve controls."""
    return (armature is not None and armature.type == 'ARMATURE' and BODY in armature.data.bones
            and not armature.data.bones[BODY].get(ikrig.BODY_MARK))   # a legged rig's Body (2.5.36)


# ---- finding the body on a creature rig (names and tree, no table per model) ----

def _kids(bone):
    return [c for c in bone.children if not ikrig.is_control(c.name)]


def _depth(bone, prefix):
    kids = [c for c in _kids(bone) if c.name.startswith(prefix)]
    return 1 + max((_depth(c, prefix) for c in kids), default=0)


def _line(bone, prefix):
    """bone and the longest run of `prefix` bones under it, parents first."""
    out = [bone]
    while True:
        kids = [c for c in _kids(out[-1]) if c.name.startswith(prefix)]
        if not kids:
            return out
        out.append(max(kids, key=lambda c: (_depth(c, prefix), (c.head_local - out[-1].head_local).length)))


def _groups(line):
    """The line's bones grouped by joint (bones that share a head share a joint)."""
    groups = [[line[0].name]]
    last = line[0].head_local
    for b in line[1:]:
        if (b.head_local - last).length < SAME_M:
            groups[-1].append(b.name)
        else:
            groups.append([b.name])
            last = b.head_local
    return groups


def _segment(key, line, anchor=None, parent=None):
    return {"key": key, "bones": [b.name for b in line], "end": line[-1].name,
            "groups": _groups(line), "anchor": anchor, "parent": parent or BODY}


# The larvae whose C_Head is only the lower jaw (2.5.66), by the skin's name, and the bone their skull
# hangs on: a Head handle on C_Head tore the jaw off the face. Found by turning the head of every
# LarvaA model and looking. Not told from the skin's weights: the Morion reads the same, and its
# C_Head is a whole head under a shell.
SKULLS = {"LarvaA_AmberCrawler": "C_Spine9", "LarvaA_Symmetrical": "C_Neck", "LarvaA_Macaroni": "C_Neck"}


def _skull(armature, line):
    """The bone of the front line the Head handle holds: the last one, C_Head, or the skull's bone."""
    names = [b.name for b in line]
    for o in bpy.data.objects:
        if o.type == 'MESH' and any(m.type == 'ARMATURE' and m.object == armature for m in o.modifiers):
            for skin, bone in SKULLS.items():
                if bone in names and (o.name.startswith(skin) or o.data.name.startswith(skin)):
                    return bone
    return names[-1]


def _front(armature, line):
    """The front line up to the Head handle's bone: as built when the controls are on (older files
    keep the handle on C_Head until Remove and Add), else up to the skull."""
    if is_body(armature):
        ridden = [i for i, b in enumerate(line) if rider_name(b.name) in armature.data.bones]
        return line[:ridden[-1] + 1] if ridden else line
    if len(_groups(line)) < MIN_JOINTS:
        return line
    names = [b.name for b in line]
    cut = line[:names.index(_skull(armature, line)) + 1]
    return cut if len(_groups(cut)) >= MIN_JOINTS else line


def jaw_of(armature):
    """C_Head's name when the Head handle holds a bone behind it (C_Head is the jaw, posed by itself)."""
    if not is_body(armature) or _family(armature):
        return None
    end = find(armature)[0]["end"]
    b = armature.data.bones[end]
    if "head" in end.lower():
        return None
    return next((c.name for c in b.children_recursive if "head" in c.name.lower() and c.name.startswith("C_")), None)


def old_head(armature):
    """True when the curve is from before 2.5.66 and its Head handle still holds the lower jaw."""
    if not is_body(armature):
        return False
    heads = [b for b in armature.data.bones if b.name == "C_Head" and rider_name(b.name) in armature.data.bones]
    if not heads:
        return False
    line = [heads[0]]
    while line[0].parent is not None:
        line.insert(0, line[0].parent)
    return _skull(armature, line) != "C_Head"


# Floaters, mantas and swimmers (2.5.77): the root bone of the front part, of the long back part, and
# whether their side chains (wings, fins) get a curve each. A part too short to bend (a swimmer's neck,
# a floater's top) is one stiff piece with one handle; the bones past it turn by themselves.
def _family(armature):
    """(front roots, back root) of a floater, manta or swimmer, else None."""
    bones = armature.data.bones
    roots = [b.name for b in bones if b.parent is None and not ikrig.is_control(b.name)]
    have = set(roots)
    if have == {"C_spine", "C_neck"}:
        return ["C_neck"], "C_spine"                      # swimmer
    if have == {"C_spine", "C_tail"}:
        return ["C_spine"], "C_tail"                      # manta
    if "C_hips" in have and have <= {"C_hips", "C_spine", "C_BodyDeform_Def"} and not any(
            b.name.startswith(("L_", "R_")) and _depth(b, b.name[:2]) >= LONG_SIDE for b in bones):
        return [n for n in ("C_spine", "C_BodyDeform_Def") if n in have], "C_hips"   # floater
    return None


def _stem_line(bone):
    """bone and the bones numbered after it (C_hips, C_hips2, ... C_Hips5), parents first."""
    stem = bone.name.rstrip("0123456789").lower()
    out = [bone]
    while True:
        kid = next((c for c in _kids(out[-1]) if c.name.rstrip("0123456789").lower() == stem), None)
        if kid is None:
            return out
        out.append(kid)


def _bendable(line):
    """The whole line when it has joints to bend, else its first joint's bones (a stiff piece)."""
    groups = _groups(line)
    return line if len(groups) >= MIN_JOINTS else line[:len(groups[0])]


def _find_family(armature, family):
    bones = armature.data.bones
    fronts, back = family
    segs = []
    if fronts:
        line = _bendable(_stem_line(bones[fronts[0]]))
        seg = _segment("Head", line)
        if is_stiff(seg):   # a floater's deform bone sits on its top's joint and goes with it
            seg["bones"] = [n for n in fronts[1:]] + seg["bones"]
            seg["groups"] = [list(seg["bones"])]
        segs.append(seg)
    segs.append(_segment("Tail", _bendable(_stem_line(bones[back]))))
    on_body = {n for s in segs for n in s["bones"]}
    names = set()
    for b in bones:   # wings and fins: a curve each, starting on the body bone they hang from
        if ikrig.is_control(b.name) or not b.name.startswith(("L_", "R_")) or b.parent is None:
            continue
        if b.parent.name.startswith(b.name[:2]) or b.parent.name not in on_body:
            continue
        line = _stem_line(b)
        if len(_groups(line)) >= 2:      # 2.5.79: a fin of two bones too
            segs.append(_side(b.name.rstrip("0123456789"), line, b.parent.name))
            names.update(n.name for n in line)
    # tail fins, antennae and loose strands (2.5.79), jaws (2.5.120)
    for side, word, _plain, line in ikrig.extra_lines(armature):
        parent = bones[line[0]].parent
        jaw = word == "Jaw"
        if parent is None or names & set(line) or on_body & set(line):
            continue
        # a swimmer's jaw hangs on C_head, which no handle holds: it goes with the neck by itself
        loose = parent.name not in on_body | names
        if loose and not (jaw and any(p.name in on_body for p in parent.parent_recursive)):
            continue
        line = [bones[n] for n in line]
        seg = _side(word if side == "C" else f"{side}_{word}", line, parent.name)
        seg["loose"] = loose
        # a file whose IK is from 2.5.117 to 2.5.119 holds a manta's jaw by its joint
        seg["aim"] = jaw and is_stiff(seg) and (not is_body(armature) or end_name(seg) not in bones
                                                or helper_name(seg, 0) in bones)
        segs.append(seg)
        names.update(n.name for n in line)
    return segs


def _side(key, line, anchor):
    seg = _segment(key, line, anchor=anchor)
    seg["parent"] = anchor_name(seg)      # its handles go with the body
    seg["side"] = True
    return seg


def is_stiff(seg):
    """One joint: a stiff piece held by its end handle (no Mid handle, no curve)."""
    return len(seg["groups"]) < 2


def is_aimed(seg):
    """A jaw (2.5.120): one bone that turns towards the handle on its tip, never off its joint."""
    return bool(seg.get("aim"))


def is_loose(seg):
    """It hangs on a bone no handle holds (a swimmer's C_head), and takes its size from that bone."""
    return bool(seg.get("loose"))


def missing(armature):
    """With the IK on: the parts (fins of two bones, tail fins, strands: 2.5.79) it was made without."""
    if not is_body(armature):
        return []
    return [s["key"] for s in find(armature, every=True) if end_name(s) not in armature.data.bones]


def find(armature, every=False):
    """The body's segments: Head (front half), Tail (back half), then the tail tips if any. With the
    IK on, those it was made with (every: all this version would give it).
    Raises ikrig.IkProblem with a plain message when the rig is not such a creature."""
    if armature is None or armature.type != 'ARMATURE':
        raise ikrig.IkProblem("Pick an actor with a rig as the Target first.")
    bones = armature.data.bones
    roots = [b for b in bones if b.parent is None and not ikrig.is_control(b.name)]
    not_body = (f"{armature.name} is not a rig IK knows: IK Legs and Arms works on a VCO body and "
                "the game's creatures with legs, the body curve on its creatures without.")
    family = _family(armature)
    if family:
        segs = _find_family(armature, family)
        if every or not is_body(armature):
            return segs
        return [s for s in segs if end_name(s) in bones]
    if len(roots) != 2 or not all(r.name.startswith("C_") for r in roots):
        raise ikrig.IkProblem(not_body)
    lines = [_line(r, "C_") for r in roots]
    heads = [next((i for i, b in enumerate(line) if "head" in b.name.lower()), None) for line in lines]
    if (heads[0] is None) == (heads[1] is None):
        raise ikrig.IkProblem(not_body)
    f = 0 if heads[0] is not None else 1
    front = _front(armature, lines[f][:heads[f] + 1])
    back = lines[1 - f]
    segs = [_segment("Head", front), _segment("Tail", back)]
    used = {b.name for b in front} | {b.name for b in back}
    for kid in sorted(_kids(back[-1]), key=lambda b: b.name):
        side = kid.name[:2]
        if side in ("L_", "R_"):
            tip = _line(kid, side)
            if len(_groups(tip)) >= MIN_JOINTS:
                segs.append(_segment(side[0] + "_Tip", tip, anchor=back[-1].name, parent=P + "Tail"))
                used |= {b.name for b in tip}
    if any(len(s["groups"]) < MIN_JOINTS for s in segs[:2]):
        raise ikrig.IkProblem(not_body)
    for b in bones:
        if b.name in used or ikrig.is_control(b.name) or not b.name.startswith(("L_", "R_")):
            continue
        if b.parent is not None and b.parent.name.startswith(b.name[:2]):
            continue
        if _depth(b, b.name[:2]) >= LONG_SIDE:
            raise ikrig.IkProblem(
                f"{armature.name} has legs or arms ({b.name}) that are not a game creature's; IK "
                "knows the game's own skeletons.")
    return segs


def game_bones(armature):
    """The game bones the body curve moves, parents first."""
    return [n for s in find(armature) for n in s["bones"]]


# ---- names ----

def end_name(seg):
    return P + seg["key"]


def mid_name(seg):
    return P + seg["key"] + "_Mid"


def helper_name(seg, i):
    return f"{P}chain_{seg['key']}_{i}"


def rider_name(game):
    return f"{P}on_{game}"


def anchor_name(seg):
    return f"{P}at_{seg['bones'][0]}"


def handle_names(segs):
    return [BODY] + [n for s in segs for n in ((end_name(s),) if is_stiff(s) else (end_name(s), mid_name(s)))]


def curve_name(armature, seg):
    return f"{P}curve_{armature.name}_{seg['key']}"


def _start(seg):
    """The bone the segment's curve starts on: Body, or the anchor on the bone a tail tip leaves."""
    return anchor_name(seg) if seg["anchor"] else BODY


def carrier_name(seg, i):
    """The control bone rider i hangs on: its helper, or a stiff piece's own handle."""
    return end_name(seg) if is_stiff(seg) and not is_aimed(seg) else helper_name(seg, i)


def _riders(seg):
    """[(helper index, game bone)]: each game bone rides the helper starting at its joint; the
    last joint's bones ride the last helper (at its tail)."""
    g = seg["groups"]
    out = []
    for i, group in enumerate(g):
        for name in group:
            out.append((max(0, min(i, len(g) - 2)), name))
    return out


def curves_of(armature):
    """The curve objects of the rig's body curve."""
    return [o for o in bpy.data.objects if o.type == 'CURVE' and o.name.startswith(P)
            and any(m.type == 'HOOK' and m.object == armature for m in o.modifiers)]


# ---- building ----

def _point(armature, seg, i):
    bones = armature.data.bones
    return bones[seg["groups"][i][0]].head_local.copy()


def _make_bones(context, armature, segs):
    tips = {s["key"]: ikrig.foot_tip(armature, s["end"]) for s in segs if is_aimed(s)}
    view = context.view_layer
    keep_active = view.objects.active
    keep_mode = armature.mode
    view.objects.active = armature
    bpy.ops.object.mode_set(mode='EDIT')
    try:
        eb = armature.data.edit_bones
        layer = [i for i, on in enumerate(armature.data.layers) if on][:1] or [0]
        layers = [i == layer[0] for i in range(32)]
        made = []
        body_segs = [s for s in segs if not s["anchor"]]
        head, tail = body_segs[0], body_segs[-1]
        p_front, p_back = eb[head["bones"][0]].head.copy(), eb[tail["bones"][0]].head.copy()
        front_end, back_end = eb[head["end"]].head.copy(), eb[tail["end"]].head.copy()
        span = front_end - back_end
        if span.length < 0.05:   # a round body: both parts start and end in the middle
            span = max((b.head - p_front for b in eb), key=lambda v: v.length).copy()
            span = span if span.length > 0.05 else Vector((0.0, 0.0, 0.3))
        length = max(span.length, 0.05)
        along = span.normalized()
        body = eb.new(BODY)
        body.head = (p_front + p_back) / 2
        body.tail = body.head + along * length * 0.25
        made.append(body)
        for seg in segs:
            pts = [eb[g[0]].head.copy() for g in seg["groups"]] + ([tips[seg["key"]]] if is_aimed(seg) else [])
            seg_len = sum((pts[i + 1] - pts[i]).length for i in range(len(pts) - 1))
            size = max(seg_len * 0.3, 0.04) if not is_stiff(seg) or is_aimed(seg) else length * 0.4
            if seg["anchor"]:
                a = eb.new(anchor_name(seg))
                a.head = pts[0]
                a.tail = pts[0] + (pts[-1] - pts[0]).normalized() * size * 0.5
                a.parent = eb[seg["anchor"]]
                made.append(a)
                start = a
            else:
                start = body
            prev = start
            helpers = []
            for i in range(len(pts) - 1):
                h = eb.new(helper_name(seg, i))
                h.head, h.tail = pts[i], pts[i + 1]
                h.parent = prev
                h.use_connect = i > 0
                helpers.append(h)
                prev = h
            parent = eb[seg["parent"]]
            end_game = eb[seg["end"]]
            e = eb.new(end_name(seg))
            e.head, e.tail, e.roll = end_game.head.copy(), end_game.tail.copy(), end_game.roll
            if is_aimed(seg):
                e.head, e.tail = pts[-1], pts[-1] + (end_game.tail - end_game.head)
                e.roll = end_game.roll
            e.length = size
            e.parent = parent
            for i, game in _riders(seg):
                g = eb[game]
                r = eb.new(rider_name(game))
                r.head, r.tail, r.roll = g.head.copy(), g.tail.copy(), g.roll
                r.parent = helpers[i] if helpers else e
                made.append(r)
            if is_stiff(seg):
                made.extend(helpers + [e])
                continue
            m = eb.new(mid_name(seg))
            m.head = (pts[0] + pts[-1]) / 2
            m.tail = m.head + (pts[-1] - pts[0]).normalized() * size * 0.6
            m.parent = parent
            made.extend(helpers + [e, m])
        for bone in made:
            bone.use_deform = False
            bone.layers = layers
    finally:
        bpy.ops.object.mode_set(mode='POSE' if keep_mode == 'POSE' else 'OBJECT')
        view.objects.active = keep_active
    handles = set(handle_names(segs))
    group = armature.pose.bone_groups.get(ikrig.GROUP) or armature.pose.bone_groups.new(name=ikrig.GROUP)
    group.color_set = 'THEME02'  # orange
    for b in armature.data.bones:
        if not ikrig.is_control(b.name):
            continue
        pbone = armature.pose.bones[b.name]
        pbone.rotation_mode = 'QUATERNION'
        if b.name in handles:
            pbone.bone_group = group
            b.show_wire = True
        else:
            b.hide = True


def _make_curves(context, armature, segs):
    """Per segment a hidden curve object through its start, Mid and end, each point hooked to its
    bone. Not parented to the actor, so the clip export never sees it."""
    bones = armature.data.bones
    pb = armature.pose.bones
    collections = list(armature.users_collection) or [context.scene.collection]
    for seg in segs:
        if is_stiff(seg):
            continue
        name = curve_name(armature, seg)
        old = bpy.data.objects.get(name)
        if old is not None:
            bpy.data.objects.remove(old, do_unlink=True)
        data = bpy.data.curves.new(name, 'CURVE')
        data.dimensions = '3D'
        spline = data.splines.new('NURBS')
        spline.points.add(2)
        spline.order_u = 3
        spline.use_endpoint_u = True
        hooks = (_start(seg), mid_name(seg), end_name(seg))
        points = (_point(armature, seg, 0), bones[mid_name(seg)].head_local, _point(armature, seg, -1))
        for i, p in enumerate(points):
            spline.points[i].co = (p.x, p.y, p.z, 1.0)
        obj = bpy.data.objects.new(name, data)
        for c in collections:
            c.objects.link(obj)
        obj.matrix_world = armature.matrix_world.copy()
        follow_rig(obj, armature)
        for i, bone in enumerate(hooks):
            mod = obj.modifiers.new(f"{P}hook_{i}", 'HOOK')
            mod.object, mod.subtarget = armature, bone
            mod.vertex_indices_set([i])
            # a point follows its bone from the bone's rest (curve and rig share their space now;
            # the hook keeps following if the actor moves later)
            mod.matrix_inverse = bones[bone].matrix_local.inverted()
        obj.hide_select = True
        obj.hide_render = True
        try:
            obj.hide_set(True)
        except RuntimeError:
            pass
        n = len(seg["groups"]) - 1
        c = pb[helper_name(seg, n - 1)].constraints.new('SPLINE_IK')
        c.name = ikrig.CONSTRAINT
        c.target = obj
        c.chain_count = n
        c.use_curve_radius = False
        c.use_even_divisions = False
        c.use_chain_offset = False
        c.y_scale_mode = 'NONE'
        c.xz_scale_mode = 'NONE'


def _constrain(armature, segs):
    """The game bones copy their riders; each end bone turns with its handle and sits on its
    rider (the handle's whole transform, then the rider's place: no Euler step, which loses up
    to half a degree near gimbal lock, as on the Heatleech's head)."""
    pb = armature.pose.bones
    for seg in segs:
        if is_aimed(seg):
            c = pb[helper_name(seg, 0)].constraints.new('IK')
            c.name = ikrig.CONSTRAINT
            c.target, c.subtarget = armature, end_name(seg)
            c.chain_count = 1
            c.use_stretch = False
        for _i, game in _riders(seg):
            if game == seg["end"] and not is_aimed(seg):
                c = pb[game].constraints.new('COPY_TRANSFORMS')
                c.name = ikrig.CONSTRAINT_TURN
                c.target, c.subtarget = armature, end_name(seg)
                c.target_space = c.owner_space = 'POSE'
                c = pb[game].constraints.new('COPY_LOCATION')
            else:
                c = pb[game].constraints.new('COPY_TRANSFORMS')
            c.name = ikrig.CONSTRAINT
            c.target, c.subtarget = armature, rider_name(game)
            c.target_space = c.owner_space = 'POSE'
    add_end_scale(armature, segs)


def add_end_scale(armature, segs=None):
    """An end bone turns with its handle and sits on its rider; its scale comes from the rider
    too (driven: its own scale, the handles'), 2.5.31."""
    pb = armature.pose.bones
    for seg in (segs or find(armature)):
        end = pb[seg["end"]]
        if is_aimed(seg) or any(c.name == ikrig.CONSTRAINT_SCALE for c in end.constraints):
            continue
        c = end.constraints.new('COPY_SCALE')
        c.name = ikrig.CONSTRAINT_SCALE
        c.target, c.subtarget = armature, rider_name(seg["end"])
        c.target_space = c.owner_space = 'POSE'


def scale_pairs(armature):
    """[(game bone, rider, extra expression, {var: handle})]: on top of its own scale each bone
    takes Body's scale (the whole creature, on the bones that start a half), its half's Mid
    handle's (the whole half) and its end handle's on a ramp (1 where the half starts, the
    handle's scale at the end bone): S on Head or Tail tapers the half in one move."""
    segs = find(armature)
    bones = armature.data.bones
    every = set(game_bones(armature))
    out = []
    for seg in segs:
        n = len(seg["groups"])
        where = {b: gi for gi, g in enumerate(seg["groups"]) for b in g}

        def ramp(name):
            return where[name] / (n - 1) if n > 1 else 1.0
        for _i, game in _riders(seg):
            handles = {"e": end_name(seg)}
            expr = f"*(1+(e-1)*{ramp(game):.6g})"
            parent = bones[game].parent
            if parent is not None and parent.name in where:
                expr += f"/(1+(e-1)*{ramp(parent.name):.6g})"
            else:
                if not is_stiff(seg):
                    handles["m"] = mid_name(seg)
                    expr += "*m"
                if parent is None or (parent.name not in every and not is_loose(seg)):
                    handles["b"] = BODY
                    expr += "*b"
            out.append((game, rider_name(game), expr, handles))
    return out


def _key(pbone, frame):
    pbone.keyframe_insert("location", frame=frame, group=pbone.name)
    pbone.keyframe_insert("rotation_quaternion", frame=frame, group=pbone.name)
    action = ikrig._action(pbone.id_data)
    if action is not None and action.fcurves.find(f'pose.bones["{pbone.name}"].scale', index=0) is not None:
        pbone.keyframe_insert("scale", frame=frame, group=pbone.name)


def _set(context, pbone, m, key_frame):
    """Place a handle at `m` (its place and turn); its own scale stays 1: a handle's scale
    tapers its half (2.5.31), and the bones already show their own."""
    pbone.matrix = m
    pbone.scale = (1.0, 1.0, 1.0)
    ikrig._update(context)
    if key_frame is not None:
        _key(pbone, key_frame)


def _half_way(points):
    """The point half way along the polyline `points`."""
    lengths = [(points[i + 1] - points[i]).length for i in range(len(points) - 1)]
    goal = sum(lengths) / 2
    for i, l in enumerate(lengths):
        if goal <= l or i == len(lengths) - 1:
            t = goal / l if l > 1e-9 else 0.0
            return points[i].lerp(points[i + 1], min(1.0, t))
        goal -= l
    return points[-1]


def _place(context, armature, segs, want, key_frame=None):
    """Handles where `want` (game bones' pose matrices) has the body: Body with the front half's
    first bone, each end handle on its end bone, each Mid handle so the curve runs through the
    joint half way along. Keyed on key_frame if given."""
    pb = armature.pose.bones
    bones = armature.data.bones

    def carried(bone, by, by_matrix):
        return by_matrix @ bones[by].matrix_local.inverted() @ bones[bone].matrix_local

    root = segs[0]["end"] if is_stiff(segs[0]) else segs[0]["bones"][0]
    _set(context, pb[BODY], carried(BODY, root, want[root]), key_frame)
    for seg in segs:
        at = carried(end_name(seg), seg["end"], want[seg["end"]])   # an aimed handle: on the bone's tip
        _set(context, pb[end_name(seg)], at, key_frame)
        if is_stiff(seg):
            continue
        if seg["anchor"]:
            start = carried(anchor_name(seg), seg["anchor"], want[seg["anchor"]]).translation
        else:
            start = pb[BODY].matrix @ bones[BODY].matrix_local.inverted() @ _point(armature, seg, 0)
        joints = [start] + [want[g[0]].translation.copy() for g in seg["groups"][1:]]
        mid_point = 2 * _half_way(joints) - (joints[0] + joints[-1]) / 2
        parent = seg["parent"]
        m = carried(mid_name(seg), parent, pb[parent].matrix)
        m.translation = mid_point
        _set(context, pb[mid_name(seg)], m, key_frame)


def _fit_riders(context, armature, segs, want, key_frame=None):
    """Turn and shift the riders so every game bone sits exactly where `want` has it (the curve
    only comes close). Segment by segment: a tail tip's chain hangs on the tail's last bone."""
    pb = armature.pose.bones
    for seg in segs:
        ikrig._update(context)
        for i, game in _riders(seg):
            rider = pb[rider_name(game)]
            helper = pb[carrier_name(seg, i)]
            m = rider.bone.matrix_local.inverted() @ helper.bone.matrix_local @ helper.matrix.inverted() @ want[game]
            loc, rot, _scale = m.decompose()
            rider.location = loc
            rider.rotation_quaternion = rot
            if key_frame is not None:
                _key(rider, key_frame)
    ikrig._update(context)


def add_controls(context, armature):
    """As ikrig.add_controls, for the body curve. Returns a report dict."""
    segs = find(armature)
    if ikrig.has_controls(armature):
        raise ikrig.IkProblem(f"{armature.name} already has IK on.")
    scene = context.scene
    cur = scene.frame_current
    action = ikrig._action(armature)
    frames = ikrig.keyed_frames(action)
    edited = bool(frames) and ikrig.unkeyed_edits(armature, action, cur)
    key_frames = sorted(set(frames) | ({cur} if edited else set()))
    pb = armature.pose.bones
    ikrig._update(context)
    names = [p.name for p in pb]
    want = {cur: {n: pb[n].matrix.copy() for n in names}}
    basis = {n: pb[n].matrix_basis.copy() for n in names}
    _make_bones(context, armature, segs)
    for n, m in basis.items():
        pb[n].matrix_basis = m
    ikrig._update(context)
    _make_curves(context, armature, segs)
    ikrig._update(context)
    if key_frames and cur not in key_frames:
        del want[cur]
    if not key_frames or cur in key_frames:
        _place(context, armature, segs, want[cur], key_frame=cur if key_frames else None)
    for f in key_frames:
        if f == cur:
            continue
        scene.frame_set(f)
        want[f] = {n: pb[n].matrix.copy() for n in names}
        _place(context, armature, segs, want[f], key_frame=f)
    _constrain(armature, segs)
    ikrig.add_scale_drivers(armature)
    for f in (key_frames or [cur]):
        if key_frames:
            scene.frame_set(f)
        _fit_riders(context, armature, segs, want[f], key_frame=f if key_frames else None)
    keyed_worst = (0.0, 0.0)
    for f in (key_frames or [cur]):
        if key_frames:
            scene.frame_set(f)
        ikrig._update(context)
        keyed_worst = ikrig._most(keyed_worst, ikrig._deviation(armature, want[f], names))
    between = None
    if key_frames:
        start, end = action.frame_range
        others = [f for f in range(int(math.floor(start)), int(math.ceil(end)) + 1) if f not in key_frames]
        for f in others:
            scene.frame_set(f)
            plain = ikrig._plain(context, armature, names)
            between = ikrig._most(between or (0.0, 0.0), ikrig._deviation(armature, plain, names))
        scene.frame_set(cur)
    return {"segments": [s["key"] for s in segs], "handles": handle_names(segs), "keyed": len(key_frames),
            "keyed_current": edited, "move_m": keyed_worst[0], "turn_deg": keyed_worst[1], "between": between}


def match_pose(context, armature, basis, key_frame=None):
    """As ikrig.match_pose, for the body curve."""
    segs = find(armature)
    pb = armature.pose.bones
    names = [p.name for p in pb if not ikrig.is_control(p.name)]
    ikrig.mute(armature, True)
    for n, m in basis.items():
        if n in pb and not ikrig.is_control(n):
            pb[n].matrix_basis = m
    ikrig._update(context)
    want = {n: pb[n].matrix.copy() for n in names}
    _place(context, armature, segs, want, key_frame=key_frame)
    if sections_on(armature):
        set_sections(armature, want, key_frame)
    ikrig.mute(armature, False)
    _fit_riders(context, armature, segs, want, key_frame=key_frame)
    return ikrig._deviation(armature, want, names)


def picked(armature, name):
    """The game bones a picked handle stands for (Body: all; Head, Tail, a tip or a Mid: its segment)."""
    segs = find(armature)
    if name == BODY:
        return {n for s in segs for n in s["bones"]}
    for s in segs:
        if name in (end_name(s), mid_name(s)):
            return set(s["bones"])
    return set()


# The curve object stays out of the actor (the clip export never sees it), but its place, turn
# and size follow the rig object (2.5.39). Before, it kept the place and size the rig had when
# the IK was added: sizing the actor afterwards (Set Size, or S on its top object) left the
# curve at the old size and the Spline IK bent the body to it.
FOLLOW_RIG = P + "follow rig"


def follow_rig(obj, armature):
    for c in [c for c in obj.constraints if c.name == FOLLOW_RIG]:
        obj.constraints.remove(c)
    c = obj.constraints.new('COPY_TRANSFORMS')
    c.name = FOLLOW_RIG
    c.target = armature
    return c


def curves_not_following(armature):
    """Curve objects made before 2.5.39 (they do not follow the rig's size)."""
    return [o for o in curves_of(armature) if not any(c.name == FOLLOW_RIG for c in o.constraints)]


def remove_curves(armature):
    """Delete the rig's curve objects and their data."""
    for obj in curves_of(armature):
        data = obj.data
        bpy.data.objects.remove(obj, do_unlink=True)
        if data is not None and data.users == 0:
            bpy.data.curves.remove(data)


# --------------------------------------------------------------------------------------------
# Shrink by section (2.5.62). His words (12-18): "The tools needs to be able to shrink bones and
# the distance between bones ... just shrink parts of their body on frames and return it to the
# normal scale (1.0)." Before, the Spline IK laid the chain out at full length whatever the
# bones' scale, and S on a bone shrank everything after it.
# With sections on, a body bone's own scale is the size of its section alone: its neighbours
# keep theirs, and the helper to the next joint carries the same scale, so the gap closes too
# (Spline IK's own "bone original" mode). Nothing compensates with a second key, so in-between
# frames are exact. Blender keeps it all: ordinary drivers and constraint settings.
# --------------------------------------------------------------------------------------------

def sections_on(armature):
    if not is_body(armature):
        return False
    spline = [c for p in armature.pose.bones if ikrig.is_control(p.name)
              for c in p.constraints if c.type == 'SPLINE_IK']
    return bool(spline) and all(c.y_scale_mode == 'BONE_ORIGINAL' for c in spline)


def _factors(segs, seg, index):
    """(expression, {var: handle}): what the handles' scale does to the joint at `index`."""
    n = len(seg["groups"])
    ramp = index / (n - 1) if n > 1 else 1.0
    handles = {"e": end_name(seg), "m": mid_name(seg), "b": BODY}
    expr = f"*(1+(e-1)*{ramp:.6g})*m*b"
    if is_stiff(seg):
        del handles["m"]
        expr = f"*(1+(e-1)*{ramp:.6g})*b"
    if is_loose(seg):            # its parent shows every size above it
        return f"*(1+(e-1)*{ramp:.6g})", {"e": end_name(seg)}
    if seg["anchor"]:            # a tail tip (or fin) goes with the joint it leaves
        host = next(s for s in segs if seg["anchor"] in s["bones"])
        at = next(i for i, g in enumerate(host["groups"]) if seg["anchor"] in g)
        place = at / (len(host["groups"]) - 1) if not is_stiff(host) else 1.0
        handles["t"] = end_name(host)
        expr += f"*(1+(t-1)*{place:.6g})" if place < 1.0 else "*t"
        if not is_stiff(host):
            handles["u"] = mid_name(host)
            expr += "*u"
    return expr, handles


def section_drivers(armature):
    segs = find(armature)
    pb = armature.pose.bones

    def drive(bone, i, setup, expr, handles):
        fc = pb[bone].driver_add("scale", i)
        for mod in list(fc.modifiers):
            fc.modifiers.remove(mod)
        d = fc.driver
        d.type = 'SCRIPTED'
        setup(d)
        for var, handle in handles.items():
            ikrig._prop_var(d, var, armature, f'pose.bones["{handle}"].scale[{i}]')
        d.expression = expr

    for seg in segs:
        for j in range(len(seg["groups"]) - 1):
            helper, game = helper_name(seg, j), seg["groups"][j][-1]
            extra, handles = _factors(segs, seg, j)
            pb[helper].driver_remove("scale")

            # One even scale on the helper (an uneven one would skew the bone on it); a handle
            # he scaled on one axis only counts by its mean here, by its axes on the riders.
            def own(d, game=game, handles=handles):
                for var, bone in {"o": game, **handles}.items():
                    for k in range(3):
                        ikrig._prop_var(d, f"{var}{k}", armature, f'pose.bones["{bone}"].scale[{k}]')
            even = "(o0+o1+o2)/3" + re.sub(r"[a-z]", lambda v: f"({v[0]}0+{v[0]}1+{v[0]}2)/3", extra)
            for i in range(3):
                drive(helper, i, own, even, {})
        where = {b: gi for gi, g in enumerate(seg["groups"]) for b in g}
        for j, game in _riders(seg):
            extra, handles = _factors(segs, seg, where[game])
            rider = rider_name(game)
            pb[rider].driver_remove("scale")
            for i in range(3):
                def shown(d, game=game, i=i, j=j):
                    ikrig._prop_var(d, "o", armature, f'pose.bones["{game}"].scale[{i}]')
                    ikrig._transform_var(d, "p", armature, seg["anchor"] if is_loose(seg) else "")
                    ikrig._transform_var(d, "h", armature, carrier_name(seg, j))
                drive(rider, i, shown, "o*p/h" + extra, handles)


def _mean(scale):
    return (abs(scale[0] * scale[1] * scale[2])) ** (1 / 3)


def _loose_bones(armature):
    """{bone: the bone it hangs on} of the parts that take their size from it (is_loose)."""
    return {s["bones"][0]: s["anchor"] for s in find(armature) if is_loose(s)}


def _to_sections(armature, read):
    """{bone: section scale} from inherited scales: read(name) gives a bone's own scale."""
    bones, every = armature.data.bones, set(game_bones(armature))
    loose = _loose_bones(armature)
    out = {}
    for n in game_bones(armature):
        s = Vector(read(n))
        p = bones[n].parent if n not in loose else None      # a loose part keeps its own scale
        while p is not None and p.name in every:
            s *= _mean(read(p.name))
            p = p.parent
        out[n] = s
    return out


def _convert_action(armature, action):
    """Rewrite the action's scale keys from inherited to section scale: each keyed frame shows
    every bone at the size it had. Returns the frames rewritten."""
    every = game_bones(armature)
    curves = {n: [action.fcurves.find(f'pose.bones["{n}"].scale', index=i) for i in range(3)] for n in every}
    frames = sorted({k.co.x for cs in curves.values() for c in cs if c is not None for k in c.keyframe_points})
    got = {f: _to_sections(armature, lambda n, f=f: [c.evaluate(f) if c is not None else 1.0 for c in curves[n]])
           for f in frames}
    if all(abs(v - 1.0) < 1e-6 for by in got.values() for s in by.values() for v in s):
        return 0
    for n in every:
        if not any(curves[n]) and all(abs(v - 1.0) < 1e-6 for f in frames for v in got[f][n]):
            continue
        for i in range(3):
            c = curves[n][i] or action.fcurves.new(f'pose.bones["{n}"].scale', index=i, action_group=n)
            for f in frames:
                c.keyframe_points.insert(f, got[f][n][i], options={'FAST'})
            c.update()
    return len(frames)


def uneven_handles(context, armature):
    """The rig's animations that scale a handle by different amounts per axis: their sizes
    change a little when sections go on (the handle's own numbers then show exactly)."""
    out = []
    for act in ikrig.own_actions(context, armature):
        for h in ikrig.handle_names(armature):
            cs = [act.fcurves.find(f'pose.bones["{h}"].scale', index=i) for i in range(3)]
            frames = {k.co.x for c in cs if c is not None for k in c.keyframe_points}
            if any(max(v) - min(v) > 1e-3 for v in
                   ([c.evaluate(f) if c is not None else 1.0 for c in cs] for f in frames)):
                out.append(f"{h} in {act.name}")
    return out


def add_sections(context, armature):
    """Turn sections on for this rig, in every animation of it. Returns [(animation, frames)]
    whose scale keys were rewritten."""
    if not is_body(armature):
        raise ikrig.IkProblem("Add IK Body Curve first (creatures without legs).")
    if sections_on(armature):
        return []
    scene = context.scene
    pb = armature.pose.bones
    action = ikrig._action(armature)
    with ikrig.quiet():
        now = _to_sections(armature, lambda n: tuple(pb[n].scale))
        actions = ikrig.own_actions(context, armature)
        done = [(a.name, f) for a in actions for f in [_convert_action(armature, a)] if f]
        for n, s in now.items():
            pb[n].scale = s
        for seg in find(armature):
            for j in range(len(seg["groups"]) - 1):
                armature.data.bones[helper_name(seg, j)].inherit_scale = 'NONE'
                for c in pb[helper_name(seg, j)].constraints:
                    if c.type == 'SPLINE_IK':
                        c.y_scale_mode = c.xz_scale_mode = 'BONE_ORIGINAL'
        section_drivers(armature)
        ikrig._update(context)
        if action is not None and done:
            scene.frame_set(scene.frame_current, subframe=scene.frame_subframe)
    return done


def set_sections(armature, want, key_frame=None):
    """Sections on: give each body bone the section scale that shows it at its size in `want`
    (the handles' own scale is 1, as _set leaves it)."""
    pb = armature.pose.bones
    action = ikrig._action(armature)
    loose = _loose_bones(armature)
    for n in game_bones(armature):
        s = want[n].to_scale()
        if n in loose:
            s = s / max(_mean(want[loose[n]].to_scale()), 1e-6)
        pb[n].scale = s
        if key_frame is not None and (any(abs(v - 1.0) > 1e-5 for v in s) or (
                action is not None and action.fcurves.find(f'pose.bones["{n}"].scale', index=0) is not None)):
            pb[n].keyframe_insert("scale", frame=key_frame, group=n)


def shrink_names(armature):
    """The bones Shrink works on from what is picked: a handle counts as its part of the body; a
    bone off the curve under a picked one goes with it already."""
    out = set()
    for b in armature.data.bones:
        if b.select and not b.hide:
            out |= picked(armature, b.name) if ikrig.is_control(b.name) else {b.name}
    every = set(game_bones(armature)) - set(_loose_bones(armature))

    def carried(name):
        p = armature.data.bones[name].parent
        while p is not None:
            if p.name in out:
                return True
            p = p.parent
        return False
    return sorted(n for n in out if n in every or not carried(n))


def _hold_scale(action, pbone, frame):
    """Key the bone's scale on `frame` at the value it has there. False when it has a key there."""
    path = f'pose.bones["{pbone.name}"].scale'
    curves = [action.fcurves.find(path, index=i) for i in range(3)]
    if all(c is not None and any(abs(k.co.x - frame) < 0.01 for k in c.keyframe_points) for c in curves):
        return False
    for i, c in enumerate(curves):
        value = c.evaluate(frame) if c is not None else pbone.scale[i]
        c = c or action.fcurves.new(path, index=i, action_group=pbone.name)
        c.keyframe_points.insert(frame, value)
        c.update()
    return True


def shrink(context, armature, names, size, key=True):
    """Set the bones' section size, keyed on the current frame. Their size on the keyed frame
    before is keyed there first, so the change runs from that frame and not from further back.
    Returns the frame the change starts from, or None."""
    pb = armature.pose.bones
    frame = context.scene.frame_current
    action = ikrig._action(armature)
    earlier = [f for f in ikrig.keyed_frames(action) if f < frame]
    start = None
    with ikrig.quiet():
        for n in names:
            if key and action is not None:
                if earlier and _hold_scale(action, pb[n], earlier[-1]):
                    start = earlier[-1]
                pb[n].scale = (size, size, size)
                pb[n].keyframe_insert("scale", frame=frame, group=n)
            else:
                pb[n].scale = (size, size, size)
        ikrig._update(context)
        if key and action is not None and frame in ikrig.unkeyed_handle_frames(armature, action):
            ikrig.key_controls_now(armature, frame)
    return start
