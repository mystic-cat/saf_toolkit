"""Contact markers on the VCO female (2.5.42): one on each nipple and one on each opening.

The VCO body has no empties: its nipple and opening points are bones (L_Nipple, R_Nipple on the
shown layer; C_GenitalsRoot, L_Vag, R_Vag, C_Anus_* on a hidden one), and none of them is on the
skin. Measured on his file (12-16): L_Nipple sits 30 mm inside the breast; the nipple's skin rides
TF_Nipple_L (a physics bone the game moves, left out of clips). The body has no shape keys in
Blender (the game's breast and belly morphs never reach it), so a vertex parent would follow
nothing a bone parent does not.

So each marker is an empty placed ON THE SKIN (the body vertex nearest the point, measured in the
rest pose) and carried by that vertex and its two nearest (a three-vertex parent on the body
mesh): it follows the skin as the rig bends it, at every size. A bone parent was tried first:
the nipples stayed within 0.6 mm of the skin, but in his sitting poses the front opening drifted
16 mm off it (the skin there rides the thighs, not C_GenitalsRoot). A body without a mesh falls
back to the bone parent (L_Nipple, R_Nipple, C_GenitalsRoot).
Markers are posing and Partner targets only: the clip never carries them.
"""
import bpy
from mathutils import Matrix, Vector
from mathutils.kdtree import KDTree

MARKER_KEY = "ssf_marker"
SIZE = 0.012   # m, the sphere's radius as shown

# (name, kind, parent bone, the bones whose head centre is the point; the first group found wins)
MARKERS = (
    ("L_Nipple_Marker", "L_Nipple", "L_Nipple", (("TF_Nipple_L",), ("L_Nipple",))),
    ("R_Nipple_Marker", "R_Nipple", "R_Nipple", (("TF_Nipple_R",), ("R_Nipple",))),
    ("Front_Opening_Marker", "Front_Opening", "C_GenitalsRoot", (("L_Vag", "R_Vag"),)),
    ("Back_Opening_Marker", "Back_Opening", "C_GenitalsRoot", (("C_Anus_F", "C_Anus_B", "C_Anus_LC", "C_Anus_RC"),)),
)
NAMES = tuple(m[0] for m in MARKERS)

# A Partner on an old template body's empty goes to the marker on the VCO body (Switch Rig).
FROM_TEMPLATE = {
    "L_Nipple": "L_Nipple_Marker", "R_Nipple": "R_Nipple_Marker",
    "L_Vag": "Front_Opening_Marker", "R_Vag": "Front_Opening_Marker", "C_GenitalsRoot": "Front_Opening_Marker",
    "C_Anus_F": "Back_Opening_Marker", "C_Anus_B": "Back_Opening_Marker", "C_Anus_LC": "Back_Opening_Marker",
    "C_Anus_RC": "Back_Opening_Marker", "C_Anus_Deep": "Back_Opening_Marker",
}


def is_marker(obj):
    return obj is not None and obj.type == 'EMPTY' and bool(obj.get(MARKER_KEY))


def markers_of(rig):
    """{kind: marker object} on this rig (on its body mesh, or on the rig itself)."""
    return {o[MARKER_KEY]: o for o in rig.children_recursive if is_marker(o)}


def body_mesh(rig):
    meshes = [o for o in rig.children if o.type == 'MESH'
              and any(m.type == 'ARMATURE' and m.object is rig for m in o.modifiers)]
    named = [m for m in meshes if m.name.rstrip(".0123456789").endswith("Body")]
    pool = named or meshes
    return max(pool, key=lambda m: len(m.data.vertices)) if pool else None


def missing(rig):
    """The markers this rig can take and does not have yet."""
    if rig is None or rig.type != 'ARMATURE':
        return []
    have = markers_of(rig)
    bones = rig.data.bones
    return [m for m in MARKERS if m[1] not in have and m[2] in bones
            and any(all(b in bones for b in group) for group in m[3])]


def _point(rig, groups):
    for group in groups:
        if all(b in rig.pose.bones for b in group):
            heads = [rig.matrix_world @ rig.pose.bones[b].head for b in group]
            return sum(heads, Vector()) / len(heads)
    return None


def add(context, rig):
    """Add the missing markers to the rig; returns the names made. Nothing on the rig moves."""
    todo = missing(rig)
    if not todo:
        return []
    body = body_mesh(rig)
    keep = rig.data.pose_position
    rig.data.pose_position = 'REST'
    made = []
    try:
        context.view_layer.update()
        tree = None
        if body is not None:
            depsgraph = context.evaluated_depsgraph_get()
            evaluated = body.evaluated_get(depsgraph)
            mesh = evaluated.to_mesh()
            try:
                tree = KDTree(len(mesh.vertices))
                for v in mesh.vertices:
                    tree.insert(body.matrix_world @ v.co, v.index)
                tree.balance()
            finally:
                evaluated.to_mesh_clear()
        coll = rig.users_collection[0] if rig.users_collection else context.scene.collection
        for name, kind, parent_bone, groups in todo:
            point = _point(rig, groups)
            near = tree.find_n(point, 3) if tree is not None else []
            if near:
                point = Vector(near[0][0])
            obj = bpy.data.objects.new(name, None)
            obj.empty_display_type = 'SPHERE'
            obj.empty_display_size = SIZE
            obj.show_in_front = True
            obj[MARKER_KEY] = kind
            coll.objects.link(obj)
            if len(near) == 3:
                # On the skin itself: the three nearest body vertices carry it, so it follows the
                # skin as the rig bends it (the opening moves off any bone when she sits).
                obj.parent = body
                obj.parent_type = 'VERTEX_3'
                obj.parent_vertices = [near[0][1], near[1][1], near[2][1]]
            else:
                obj.parent = rig
                obj.parent_type = 'BONE'
                obj.parent_bone = parent_bone
            context.view_layer.update()
            _place(context, obj, point, rig)
            made.append(obj.name)
    finally:
        rig.data.pose_position = keep
        context.view_layer.update()
    return made


def _place(context, obj, point, rig):
    """Put the marker at the world point, turned and sized as the rig, kept by its parent.

    Measured from the evaluated scene: Blender cannot work out a vertex parent's matrix from
    Python (the deformed vertices live in the evaluated mesh), so the marker is first put at its
    parent's own frame and the rest is set relative to what Blender shows there."""
    obj.matrix_parent_inverse.identity()
    obj.matrix_basis.identity()
    context.view_layer.update()
    shown = obj.evaluated_get(context.evaluated_depsgraph_get()).matrix_world.copy()
    loc, rot, scale = rig.matrix_world.decompose()
    obj.matrix_basis = shown.inverted() @ Matrix.LocRotScale(point, rot, scale)
    context.view_layer.update()


def remove(rig):
    gone = 0
    for obj in list(markers_of(rig).values()):
        bpy.data.objects.remove(obj, do_unlink=True)
        gone += 1
    return gone


class SSF_OT_AddMarkers(bpy.types.Operator):
    """Add contact markers on the skin of each nipple and both openings (front and back) to every VCO female in the scene that lacks them. They ride the body (bone-parented) and can be the Partner; clips never carry them"""
    bl_idname = "scene_forge.add_markers"
    bl_label = "Add Markers"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from . import sets_bl
        if context.active_object is not None and context.active_object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        done = []
        for top, rig, _actor, _vco in sets_bl.scene_actors(context.scene):
            made = add(context, rig)
            if made:
                done.append(f"{top.name}: {', '.join(made)}")
        if not done:
            self.report({'INFO'}, "Every actor that can take markers has them already (VCO female bodies).")
            return {'CANCELLED'}
        self.report({'INFO'}, "Markers added on the skin. " + "; ".join(done))
        return {'FINISHED'}


classes = (SSF_OT_AddMarkers,)
