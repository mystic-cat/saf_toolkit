"""Bone Track (2.5.43) and Hands On (2.5.44): tell a bone on any rig to track a point.

Hands On (his item 4, 12-16: "her hands are holding the grub. So we need the hands attached to
the grub in their fixed position so if the grub moves, the hands follow with IK"): Attach Left
Hand / Attach Right Hand link her hand handle (Follow) to the grub's bone nearest it now; the
tick beside each turns the hold off and on (the link is kept), X removes it.

His ask (12-16): "a way to target a 'bone' on the model so I can tell that bone to track which
point". He picks a bone (the grub's head handle, her hand handle, any bone) and a point (a marker
on her skin, or a bone on another rig), and the bone tracks it:
- Follow (the default): the bone keeps the pose it shows now and moves with the point from here
  on, as if held by it (a Child Of, set so nothing moves when it is made). He poses the bone as
  before; his moves are on top of the hold.
- Stick: the bone's head goes onto the point (a Copy Location).
- Aim: the bone points at the point (a Damped Track).
The tool only sets the link; it keys nothing and changes no key. Remove Link takes it off in one
click and the bone shows its own keys again. A clip bakes what the link shows (the glTF export
samples every frame with the constraints on; with the IK on, the IK bake carries it).
"""
import bpy

from . import look
from . import utils

TRACK = "SSF Track"
MODES = [
    ('FOLLOW', "Follow: keeps its distance", "Keeps the pose and distance it shows now and moves with the point from here on, as if held by it"),
    ('MOVE', "Move only: goes along, doesn't turn",
     "Goes where the point goes without turning with it; your own keys play on top. A bone that hangs off "
     "another (the grub's head on its body) keeps its distance to the point whatever its parent does"),
    ('STICK', "Stick: sits on the point", "Puts the bone's head on the point"),
    ('AIM', "Aim: points at it", "Points the bone at the point"),
]
KIND = {'FOLLOW': 'CHILD_OF', 'STICK': 'COPY_LOCATION', 'AIM': 'DAMPED_TRACK'}


def links(scene):
    """[(rig, pose bone, constraint)] for every Bone Track in the scene."""
    out = []
    for obj in scene.objects:
        if obj.type != 'ARMATURE':
            continue
        for pb in obj.pose.bones:
            for c in pb.constraints:
                if c.name == TRACK:
                    out.append((obj, pb, c))
    return out


def describe(con, pb=None):
    if con.target is None:
        return "nothing"
    text = con.target.name + (f" / {con.subtarget}" if getattr(con, "subtarget", "") else "")
    if pb is not None and pb.get(POINT_PROP):
        text = pb[POINT_PROP]
    if pb is not None and pb.get(MARKER_PROP):
        text = f"{pb[MARKER_PROP]} ({text})"
    return text


def target_matrix(context, obj, bone):
    """The point's world matrix as the view shows it (a marker rides her skin: evaluated)."""
    depsgraph = context.evaluated_depsgraph_get()
    if bone:
        ev = obj.evaluated_get(depsgraph)
        return ev.matrix_world @ ev.pose.bones[bone].matrix
    return obj.evaluated_get(depsgraph).matrix_world.copy()


def link(context, rig, bone, target, target_bone="", mode='FOLLOW', target_bone2=""):
    """Make (or remake) the bone's link; returns the constraint. Raises ValueError.
    The link acts only in the animation the rig plays now (2.5.47)."""
    con = _link(context, rig, bone, target, target_bone, mode, target_bone2)
    _stamp(rig, rig.pose.bones[bone])
    sync(context.scene)
    context.view_layer.update()
    return con


def _link(context, rig, bone, target, target_bone="", mode='FOLLOW', target_bone2=""):
    if rig is None or rig.type != 'ARMATURE' or bone not in rig.pose.bones:
        raise ValueError("pick a rig and one of its bones")
    if target is None:
        raise ValueError("pick the point to track (a marker, or another rig and a bone)")
    if target.type == 'ARMATURE':
        if not target_bone or target_bone not in target.pose.bones:
            raise ValueError(f"pick a bone of {target.name} to track")
        if target is rig and target_bone == bone:
            raise ValueError("a bone cannot track itself")
    else:
        target_bone = ""
    if target_bone2 == target_bone:
        target_bone2 = ""
    if target_bone2:
        if target.type != 'ARMATURE' or target_bone2 not in target.pose.bones:
            raise ValueError(f"'{target_bone2}' is not a bone of {target.name}")
        if mode != 'MOVE':
            raise ValueError("And Point Bone (halfway between two bones) works with Move only")
    pb = rig.pose.bones[bone]
    unlink(rig, bone)
    marker_name = ""
    if mode in ('FOLLOW', 'MOVE'):
        carried = skin_bone(target)
        if carried is not None:
            # A marker rides her skin, which her whole pose moves: following it from a bone her
            # hands may hold makes a loop Blender cannot order (his hands on the grub, the grub
            # on her nipple). Follow keeps its offset anyway, so it holds the bone that carries
            # that skin instead, the same move without the loop (2.5.44).
            marker_name, target, target_bone = target.name, carried[0], carried[1]
    context.view_layer.update()
    if mode == 'MOVE':
        con = _move_only(context, rig, pb, target, target_bone, target_bone2)
        if marker_name:
            pb[MARKER_PROP] = marker_name
        context.view_layer.update()
        return con
    con = pb.constraints.new(KIND[mode])
    con.name = TRACK
    con.target = target
    if target_bone:
        con.subtarget = target_bone
    if mode == 'FOLLOW':
        # Nothing moves now: the hold starts from where the point is on this frame.
        # Blender's Child Of on a bone works in the rig's space: its Set Inverse is the point's
        # inverse times the rig's own matrix.
        con.inverse_matrix = target_matrix(context, target, target_bone).inverted() @ rig.matrix_world
    elif mode == 'AIM':
        con.track_axis = 'TRACK_Y'
    if marker_name:
        pb[MARKER_PROP] = marker_name
    elif MARKER_PROP in pb:
        del pb[MARKER_PROP]
    context.view_layer.update()
    return con


MARKER_PROP = "ssf_track_marker"
ACTION_PROP = "ssf_track_action"   # on the bone: the animation the link acts in (2.5.47)
ACTION_REF = "ssf_track_action_ref"   # the same animation as a pointer, so a rename is followed (2.5.49)


def _stamp(rig, pb):
    """Remember the animation the rig plays now as the link's (name and pointer)."""
    ad = rig.animation_data
    act = ad.action if ad is not None else None
    if act is None:
        for key in (ACTION_PROP, ACTION_REF):
            if key in pb:
                del pb[key]
        return ""
    pb[ACTION_PROP] = act.name
    try:
        pb[ACTION_REF] = act
    except (TypeError, ValueError):
        pass
    return act.name


def follow_rename(pb):
    """His animation renamed: the link follows it (not while a bake runs, when his animation
    carries a temp name). True when the stored name changed."""
    ref = pb.get(ACTION_REF)
    if not isinstance(ref, bpy.types.Action) or ref.name.startswith(("SSF_TMP_", "SAF_TMP_")):
        return False
    if pb.get(ACTION_PROP) != ref.name:
        pb[ACTION_PROP] = ref.name
        return True
    return False


def missing_action(pb):
    """The name of the link's animation when it is no longer in this file, else ''."""
    want = pb.get(ACTION_PROP, "")
    if not want or want in bpy.data.actions:
        return ""
    if any(a.name.endswith("IK_" + want) for a in bpy.data.actions):
        return ""
    return want


def _action_name(rig):
    ad = rig.animation_data if rig is not None else None
    return ad.action.name if ad is not None and ad.action is not None else ""


def acts_in(rig, pb, action_name=None):
    """True when the link on pb acts in the animation (by default the one the rig plays now).
    His words (12-17), on links made for the Loop: "If I switch back to the start or to the new
    end, will this break?" A link remembers the animation it was made in and is off in others."""
    want = pb.get(ACTION_PROP, "")
    if not want:
        return True
    if action_name is None:
        action_name = _playing.get(rig.name) if rig is not None else None
    now = _action_name(rig) if action_name is None else action_name
    # During a clip's bake the rig plays a copy named as his animation; his own is renamed
    # with a temp prefix (ssf_tmp_IK_<name>): both count as his animation.
    return now == want or now.endswith("IK_" + want)


# 2.5.51: Play Set shows each part's keys without putting the part's animation on the rig. His
# words (12-17): "when I play the whole scene from SF Export for preview, the nipple tears away in
# the 'start'." While it plays, the links judge by the part it shows: {rig name: animation name}.
_playing = {}


def play_as(scene, cast):
    """Play Set shows these animations now ({rig name: animation name}); links follow them."""
    if cast != _playing:
        _playing.clear()
        _playing.update(cast)
        sync(scene)


def play_done(scene=None):
    """Play Set stopped: links judge by the rigs' own animations again."""
    _playing.clear()
    if scene is not None:
        sync(scene)


def sync(scene):
    """Turn each link on in its own animation and off in the others (its influence; the tick
    beside it stays his on/off). Returns True when anything changed."""
    changed = False
    for obj in scene.objects:
        if obj.type != 'ARMATURE':
            continue
        for pb in obj.pose.bones:
            if ACTION_PROP not in pb and not any(c.name == TRACK for c in pb.constraints):
                continue
            changed = follow_rename(pb) or changed
            want = 1.0 if acts_in(obj, pb) else 0.0
            for c in pb.constraints:
                if c.name == TRACK and abs(c.influence - want) > 1e-6:
                    c.influence = want
                    changed = True
    from . import props_bl   # 2.5.52: props ride the bone of the part shown
    changed = props_bl.sync_parts(scene) or changed
    from . import cues_bl    # 2.5.54: the timeline shows the cue markers of the animation shown
    changed = cues_bl.sync_markers(scene) or changed
    return changed


def adopt_actions(scene):
    """Links made before 2.5.47 remember no animation: they take the one the rig plays when the
    file is opened (his file was saved on the Loop). Returns the bones stamped."""
    out = []
    for obj in scene.objects:
        if obj.type != 'ARMATURE':
            continue
        act = _action_name(obj)
        for pb in obj.pose.bones:
            if act and ACTION_PROP not in pb and any(c.name == TRACK for c in pb.constraints):
                _stamp(obj, pb)
                out.append(f"{obj.name}/{pb.name}")
    return out


_busy = [False]


@bpy.app.handlers.persistent
def _on_update(scene, _depsgraph=None):
    if _busy[0]:
        return
    _busy[0] = True
    try:
        sync(scene)
    finally:
        _busy[0] = False


@bpy.app.handlers.persistent
def _on_load(_dummy=None):
    for scene in bpy.data.scenes:
        adopt_actions(scene)
        sync(scene)


def is_active(rig, pb, con):
    """The link acts now: ticked on and in this animation."""
    return not con.mute and acts_in(rig, pb)
PIVOT_KEY = "ssf_track_pivot"     # on the pivot empty (True), and on the bone (the pivot's name)
POINT_PROP = "ssf_track_point"    # on the bone: what the pivot follows, for the list


def _world_loc(context, obj, bone):
    return target_matrix(context, obj, bone).translation.copy()


def _move_only(context, rig, pb, target, target_bone, target_bone2=""):
    """Move only (2.5.46). His words (12-17): "It's body would track the hands, the head tracks
    the nipple" and "everything is overwritten instead of just it's body location".

    The bone goes as far as the point has gone since now, and nothing turns: its own pose and
    keys (and its parent's) play as before, plus that move. A bone that hangs off another also
    takes back its parent's move since now, so the grub's head keeps its distance to her nipple
    while its body goes with her hand.
    A hidden pivot empty adds it up: it sits at (point now - point then) [- (parent now - parent
    then)], and the bone adds the pivot's place to its own (Copy Location, offset, world).
    """
    piv = bpy.data.objects.new(f"SSF_Pivot {rig.name} {pb.name}", None)
    piv.empty_display_size = 0.01
    piv.hide_render = True
    piv[PIVOT_KEY] = True
    context.scene.collection.objects.link(piv)
    base = -_world_loc(context, target, target_bone)
    c = piv.constraints.new('COPY_LOCATION')
    c.name = TRACK
    c.target = target
    if target_bone:
        c.subtarget = target_bone
    c.use_offset = True
    if target_bone2:
        # Halfway between two bones (the grub's mouth parts): half of each one's move.
        base = (base - _world_loc(context, target, target_bone2)) / 2.0
        c.influence = 0.5
        cb = piv.constraints.new('COPY_LOCATION')
        cb.name = TRACK + " 2"
        cb.target, cb.subtarget = target, target_bone2
        cb.use_offset = True
        cb.influence = 0.5
    if pb.parent is not None:
        base += _world_loc(context, rig, pb.parent.name)
        c2 = piv.constraints.new('COPY_LOCATION')
        c2.name = TRACK + " parent"
        c2.target, c2.subtarget = rig, pb.parent.name
        c2.use_offset = True
        c2.invert_x = c2.invert_y = c2.invert_z = True
    piv.location = base
    con = pb.constraints.new('COPY_LOCATION')
    con.name = TRACK
    con.target = piv
    con.use_offset = True
    con.target_space = con.owner_space = 'WORLD'
    pb[PIVOT_KEY] = piv.name
    pb[POINT_PROP] = target.name + (f" / {target_bone}" if target_bone else "") + \
        (f" and {target_bone2}" if target_bone2 else "")
    context.view_layer.update()
    try:
        piv.hide_set(True)      # hidden in the view; still worked out (a hidden-in-viewport one is not)
    except RuntimeError:
        pass
    return con


def pivot_of(pb):
    name = pb.get(PIVOT_KEY) if pb is not None else None
    return bpy.data.objects.get(name) if name else None


def held_point(con, pb=None):
    """(object, bone) the link follows: through the pivot when there is one."""
    piv = pivot_of(pb) if pb is not None else None
    if piv is not None and piv.constraints:
        c = piv.constraints[0]
        return c.target, getattr(c, "subtarget", "")
    return con.target, getattr(con, "subtarget", "")


def skin_bone(obj):
    """(rig, bone) that carries a marker's skin most (the heaviest weight on its first vertex),
    or None when obj is not a marker on a skinned body."""
    if obj is None or obj.type != 'EMPTY' or not obj.get("ssf_marker") or obj.parent_type != 'VERTEX_3':
        return None
    body = obj.parent
    rig = next((m.object for m in body.modifiers if m.type == 'ARMATURE' and m.object), None)
    if rig is None:
        return None
    names = {g.index: g.name for g in body.vertex_groups}
    v = body.data.vertices[obj.parent_vertices[0]]
    weights = sorted(((g.weight, names.get(g.group, "")) for g in v.groups), reverse=True)
    for _w, name in weights:
        if name in rig.pose.bones:
            return rig, name
    return None


def unlink(rig, bone):
    pb = rig.pose.bones.get(bone) if rig is not None and rig.type == 'ARMATURE' else None
    if pb is None:
        return False
    gone = [c for c in pb.constraints if c.name == TRACK]
    for c in gone:
        pb.constraints.remove(c)
    piv = pivot_of(pb)
    if piv is not None:
        bpy.data.objects.remove(piv)
    for key in (MARKER_PROP, PIVOT_KEY, POINT_PROP, ACTION_PROP, ACTION_REF):
        if key in pb:
            del pb[key]
    return bool(gone)


def hand_bone(rig, side):
    """Her hand's bone to attach (2.5.44): the IK hand handle with the IK on (the arm then
    follows by IK), else the wrist itself. None when the rig has no such arm."""
    from . import ikrig
    if rig is None or rig.type != 'ARMATURE':
        return None
    for limb in ikrig.LIMBS:
        if limb[0] == side and limb[5] == "Hand":
            handle = ikrig.target_name(limb)
            if handle in rig.pose.bones:
                return handle
            return limb[1] if limb[1] in rig.pose.bones else None
    return None


def nearest_point(context, rig, bone, point_rig=None):
    """(rig, bone) on another actor whose head is nearest the bone's head now: what the hand
    holds. point_rig limits it to that rig (the grub). None when there is no other rig."""
    here = rig.matrix_world @ rig.pose.bones[bone].head
    own = utils_top(rig)
    best = None
    for obj in context.scene.objects:
        if obj.type != 'ARMATURE' or utils_top(obj) is own or (point_rig is not None and obj is not point_rig):
            continue
        for pb in obj.pose.bones:
            if not pb.bone.use_deform or pb.name.startswith(("SSF_IK_", "TF_", "faceBone_")):
                continue
            d = (obj.matrix_world @ pb.head - here).length
            if best is None or d < best[0]:
                best = (d, obj, pb.name)
    return (best[1], best[2]) if best else None


def link_of(rig, bone):
    pb = rig.pose.bones.get(bone) if rig is not None else None
    return next((c for c in pb.constraints if c.name == TRACK), None) if pb else None


class muted_for_bake:
    """While the IK bake writes the bones' shown pose as keys, their links are off (the keys
    already hold what the link shows; left on, it would apply twice)."""

    def __init__(self, armature, names):
        self.cons = [c for n in names if n in armature.pose.bones
                     for c in armature.pose.bones[n].constraints if c.name == TRACK and not c.mute]

    def __enter__(self):
        for c in self.cons:
            c.mute = True
        return self

    def __exit__(self, *_exc):
        for c in self.cons:
            c.mute = False
        return False


def _armature_poll(_self, obj):
    return obj.type == 'ARMATURE'


def register_props():
    S = bpy.types.Scene
    S.ssf_track_rig = bpy.props.PointerProperty(
        name="Rig", type=bpy.types.Object, poll=_armature_poll,
        description="The rig whose bone will track the point")
    S.ssf_track_bone = bpy.props.StringProperty(
        name="Bone", default="",
        description="The bone that tracks (e.g. a creature's head handle SSF_IK_Head, or a hand handle SSF_IK_L_Hand)")
    S.ssf_track_target = bpy.props.PointerProperty(
        name="Point", type=bpy.types.Object,
        description="What it tracks: a marker object on another actor's skin, or another rig (then pick its bone)")
    S.ssf_track_target_bone = bpy.props.StringProperty(
        name="Point Bone", default="", description="The bone of that rig whose head is the point")
    S.ssf_track_target_bone2 = bpy.props.StringProperty(
        name="And Point Bone", default="",
        description="With Move only: a second bone; the point is halfway between the two (e.g. the two halves of a mouth)")
    S.ssf_track_mode = bpy.props.EnumProperty(name="How", items=MODES, default='FOLLOW')
    S.ssf_track_hand_rig = bpy.props.PointerProperty(
        name="Holder", type=bpy.types.Object, poll=_armature_poll,
        description="The rig whose hands hold the other actor")
    S.ssf_track_hold_rig = bpy.props.PointerProperty(
        name="Held Actor", type=bpy.types.Object, poll=_armature_poll,
        description="The rig the holder's hands hold; empty: the nearest bone of any other actor")


def register_handlers():
    for lst, fn in ((bpy.app.handlers.depsgraph_update_post, _on_update),
                    (bpy.app.handlers.frame_change_pre, _on_update),
                    (bpy.app.handlers.load_post, _on_load)):
        if fn not in lst:
            lst.append(fn)


def unregister_handlers():
    for lst, fn in ((bpy.app.handlers.depsgraph_update_post, _on_update),
                    (bpy.app.handlers.frame_change_pre, _on_update),
                    (bpy.app.handlers.load_post, _on_load)):
        while fn in lst:
            lst.remove(fn)


def unregister_props():
    for p in ("ssf_track_rig", "ssf_track_bone", "ssf_track_target", "ssf_track_target_bone", "ssf_track_target_bone2", "ssf_track_mode",
              "ssf_track_hand_rig", "ssf_track_hold_rig"):
        if hasattr(bpy.types.Scene, p):
            delattr(bpy.types.Scene, p)


class SSF_OT_TrackLink(bpy.types.Operator):
    """Link the bone to the point: it tracks it from now on. Nothing is keyed; Remove Link takes it off"""
    bl_idname = "scene_forge.track_link"
    bl_label = "Link"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        s = context.scene
        try:
            con = link(context, s.ssf_track_rig, s.ssf_track_bone, s.ssf_track_target, s.ssf_track_target_bone,
                       s.ssf_track_mode, s.ssf_track_target_bone2 if s.ssf_track_mode == 'MOVE' else "")
        except ValueError as err:
            self.report({'WARNING'}, str(err).capitalize() + ".")
            return {'CANCELLED'}
        how = dict((k, n) for k, n, _d in MODES)[s.ssf_track_mode]
        self.report({'INFO'}, f"{s.ssf_track_bone} now tracks {describe(con, s.ssf_track_rig.pose.bones[s.ssf_track_bone])} ({how}). Nothing was keyed; "
                              "Remove Link takes it off.")
        return {'FINISHED'}


class SSF_OT_TrackUnlink(bpy.types.Operator):
    """Take this link off: the bone shows its own keys again"""
    bl_idname = "scene_forge.track_unlink"
    bl_label = "Remove Link"
    bl_options = {'REGISTER', 'UNDO'}

    rig: bpy.props.StringProperty()
    bone: bpy.props.StringProperty()

    def execute(self, context):
        rig = bpy.data.objects.get(self.rig)
        if not unlink(rig, self.bone):
            self.report({'WARNING'}, f"{self.bone} has no link.")
            return {'CANCELLED'}
        context.view_layer.update()
        self.report({'INFO'}, f"{self.bone} no longer tracks anything.")
        return {'FINISHED'}


class SSF_OT_AttachHand(bpy.types.Operator):
    """Attach the holder's hand to the bone of the other actor nearest it now (the one being held): it keeps its pose here and follows that bone from now on, the arm by IK. Nothing is keyed; untick it to let go, X to remove"""
    bl_idname = "scene_forge.attach_hand"
    bl_label = "Attach Hand"
    bl_options = {'REGISTER', 'UNDO'}

    side: bpy.props.EnumProperty(items=[('L', "Left", ""), ('R', "Right", "")])

    def execute(self, context):
        s = context.scene
        rig = s.ssf_track_hand_rig
        bone = hand_bone(rig, self.side)
        if bone is None:
            self.report({'WARNING'}, "Pick the Holder (a human rig with arms) in Hands On.")
            return {'CANCELLED'}
        point_rig = s.ssf_track_hold_rig
        found = nearest_point(context, rig, bone, point_rig)
        if found is None:
            self.report({'WARNING'}, "No other actor's bone to hold.")
            return {'CANCELLED'}
        con = link(context, rig, bone, found[0], found[1], 'FOLLOW')
        side = "left" if self.side == 'L' else "right"
        self.report({'INFO'}, f"The {side} hand ({bone}) now follows {describe(con)}; nothing was keyed.")
        return {'FINISHED'}


def draw_hands(hb, context):
    """Hands On, in its section of Attach."""
    s = context.scene
    col = look.fields(hb)
    col.prop(s, "ssf_track_hand_rig", text="Holder")
    col.prop(s, "ssf_track_hold_rig", text="Held actor")
    rig = s.ssf_track_hand_rig
    for side, label in (('L', "Left Hand"), ('R', "Right Hand")):
        bone = hand_bone(rig, side)
        row = look.buttons(hb)
        if bone is None:
            row.label(text=f"{label}: pick the Holder")
            continue
        con = link_of(rig, bone)
        op = row.operator("scene_forge.attach_hand", text=("Re-attach " if con else "Attach ") + label, icon='LINKED')
        op.side = side
        if con is not None:
            row.prop(con, "mute", text="", invert_checkbox=True, icon='CHECKBOX_HLT' if not con.mute else 'CHECKBOX_DEHLT')
            un = row.operator("scene_forge.track_unlink", text="", icon='X')
            un.rig, un.bone = rig.name, bone


def draw_track(box, context):
    """Bone Track, in its section of Attach."""
    s = context.scene
    col = look.fields(box)
    col.prop(s, "ssf_track_rig")
    if s.ssf_track_rig is not None:
        col.prop_search(s, "ssf_track_bone", s.ssf_track_rig.pose, "bones", text="Bone")
    col.prop(s, "ssf_track_target")
    if s.ssf_track_target is not None and s.ssf_track_target.type == 'ARMATURE':
        col.prop_search(s, "ssf_track_target_bone", s.ssf_track_target.pose, "bones", text="Point Bone")
        if s.ssf_track_mode == 'MOVE':
            col.prop_search(s, "ssf_track_target_bone2", s.ssf_track_target.pose, "bones", text="And Point Bone")
    col.column(align=True).prop(s, "ssf_track_mode", expand=True)
    look.button(box, "scene_forge.track_link", icon='LINKED', main=True)
    if links(s):
        box = look.group(box, "Linked Now", 'LINKED')
    for rig, pb, con in links(s):
        row = box.row(align=True)
        row.prop(con, "mute", text="", invert_checkbox=True)
        how = "moves with" if pb.get(PIVOT_KEY) else \
            {'CHILD_OF': "follows", 'COPY_LOCATION': "sticks to", 'DAMPED_TRACK': "aims at"}.get(con.type, "tracks")
        row.label(text=f"{utils.actor_label(utils_top(rig))}: {pb.name} {how} {describe(con, pb)}")
        gone = missing_action(pb)
        if gone:
            sub = box.row()
            sub.alert = True
            sub.label(text=f"    made on {gone}, which is not in this file: link it again on its animation",
                      icon='ERROR')
        elif pb.get(ACTION_PROP):
            sub = box.row()
            sub.active = acts_in(rig, pb)
            sub.label(text=f"    only in {pb[ACTION_PROP]}" + ("" if acts_in(rig, pb) else " (off now)"),
                      icon='ACTION')
        op = row.operator("scene_forge.track_unlink", text="", icon='X')
        op.rig, op.bone = rig.name, pb.name


def utils_top(obj):
    while obj.parent:
        obj = obj.parent
    return obj


classes = (SSF_OT_TrackLink, SSF_OT_TrackUnlink, SSF_OT_AttachHand)
