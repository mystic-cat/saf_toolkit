"""Bone Track (2.5.43): tell a bone on any rig to track a point.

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

from . import utils

TRACK = "SSF Track"
MODES = [
    ('FOLLOW', "Follow", "Keep the pose it shows now and move with the point from here on, as if held by it"),
    ('STICK', "Stick", "Put the bone's head on the point"),
    ('AIM', "Aim", "Point the bone at the point"),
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


def describe(con):
    if con.target is None:
        return "nothing"
    return con.target.name + (f" / {con.subtarget}" if getattr(con, "subtarget", "") else "")


def target_matrix(context, obj, bone):
    """The point's world matrix as the view shows it (a marker rides her skin: evaluated)."""
    depsgraph = context.evaluated_depsgraph_get()
    if bone:
        ev = obj.evaluated_get(depsgraph)
        return ev.matrix_world @ ev.pose.bones[bone].matrix
    return obj.evaluated_get(depsgraph).matrix_world.copy()


def link(context, rig, bone, target, target_bone="", mode='FOLLOW'):
    """Make (or remake) the bone's link; returns the constraint. Raises ValueError."""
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
    pb = rig.pose.bones[bone]
    unlink(rig, bone)
    context.view_layer.update()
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
    context.view_layer.update()
    return con


def unlink(rig, bone):
    pb = rig.pose.bones.get(bone) if rig is not None and rig.type == 'ARMATURE' else None
    if pb is None:
        return False
    gone = [c for c in pb.constraints if c.name == TRACK]
    for c in gone:
        pb.constraints.remove(c)
    return bool(gone)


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
        description="The bone that tracks (e.g. the grub's head handle SSF_IK_Head, or her hand handle SSF_IK_L_Hand)")
    S.ssf_track_target = bpy.props.PointerProperty(
        name="Point", type=bpy.types.Object,
        description="What it tracks: a marker on her skin (L_Nipple_Marker), or another rig (then pick its bone)")
    S.ssf_track_target_bone = bpy.props.StringProperty(
        name="Point Bone", default="", description="The bone of that rig whose head is the point")
    S.ssf_track_mode = bpy.props.EnumProperty(name="How", items=MODES, default='FOLLOW')


def unregister_props():
    for p in ("ssf_track_rig", "ssf_track_bone", "ssf_track_target", "ssf_track_target_bone", "ssf_track_mode"):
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
                       s.ssf_track_mode)
        except ValueError as err:
            self.report({'WARNING'}, str(err).capitalize() + ".")
            return {'CANCELLED'}
        how = dict((k, n) for k, n, _d in MODES)[s.ssf_track_mode]
        self.report({'INFO'}, f"{s.ssf_track_bone} now tracks {describe(con)} ({how}). Nothing was keyed; "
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


def draw(layout, context):
    s = context.scene
    box = layout.box()
    box.label(text="Bone Track", icon='CON_TRACKTO')
    box.prop(s, "ssf_track_rig")
    if s.ssf_track_rig is not None:
        box.prop_search(s, "ssf_track_bone", s.ssf_track_rig.pose, "bones", text="Bone")
    box.prop(s, "ssf_track_target")
    if s.ssf_track_target is not None and s.ssf_track_target.type == 'ARMATURE':
        box.prop_search(s, "ssf_track_target_bone", s.ssf_track_target.pose, "bones", text="Point Bone")
    box.prop(s, "ssf_track_mode", expand=True)
    box.operator("scene_forge.track_link", icon='LINKED')
    for rig, pb, con in links(s):
        row = box.row(align=True)
        how = {'CHILD_OF': "follows", 'COPY_LOCATION': "sticks to", 'DAMPED_TRACK': "aims at"}.get(con.type, "tracks")
        row.label(text=f"{utils.actor_label(utils_top(rig))}: {pb.name} {how} {describe(con)}")
        op = row.operator("scene_forge.track_unlink", text="", icon='X')
        op.rig, op.bone = rig.name, pb.name


def utils_top(obj):
    while obj.parent:
        obj = obj.parent
    return obj


class SSF_PT_Track(bpy.types.Panel):
    """Bone Track under Game Poses."""
    bl_label = "Bone Track"
    bl_idname = "SSF_PT_Track"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "SF Poses"
    bl_parent_id = "SSF_PT_Poses"

    def draw(self, context):
        draw(self.layout, context)


classes = (SSF_OT_TrackLink, SSF_OT_TrackUnlink)
