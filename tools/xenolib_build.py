"""Build the add-on's xeno parts library (xenoparts/) from the working library (2.5.89).
Blender 3.6, no window. One slim .blend per piece: its rig and meshes, small preview maps packed inside,
the stowed and out poses kept on the rig, and on a cover the edge group Fit Edge to Body pulls.
The working files are only read.

  blender -b --python tools/xenolib_build.py -- <working library root> [piece key ...]
"""
import json
import os
import sys
import tempfile

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(REPO, "xenoparts")
MAP_SIZE = 1024
RIM_NEAR, RIM_FAR = 0.003, 0.022     # metres from the body: full pull, no pull
POSE_KEY, KIND_KEY, PIECE_KEY, RIM_GROUP, TINT_NODE = "ssf_xeno_poses", "ssf_xeno", "ssf_xeno_piece", "SSF_Rim", "SSF Tint"

HOLE = "surface/holes/%s"
PIECES = [
    # key, label, kind, source .blend, {material name start: (maps folder, colour, normal, rough, tinted)}
    ("B1", "Slit Sheath", "cover", "covers/B1_alpha/cover_final.blend", {"*": ("covers/B1_alpha", "bake_color.png", "bake_normal.png", "bake_rough.png", False)}),
    ("B1p", "Permanent Sheath", "cover", "covers/B1p_alpha/cover_final.blend", {"*": ("covers/B1p_alpha", "bake_color.png", "bake_normal.png", "bake_rough.png", False)}),
    ("B2", "Belly Mound", "cover", "covers/B2_alpha/cover_final.blend", {"*": ("covers/B2_alpha", "bake_color.png", "bake_normal.png", "bake_rough.png", False)}),
    ("B4", "Flap Dome", "cover", "covers/B4_alpha/cover_final.blend", {
        "XP1_Flesh": ("covers/B4_alpha/flesh", "bake_color.png", "bake_normal.png", "bake_rough.png", True),
        "*": ("covers/B4_alpha", "bake_color.png", "bake_normal.png", "bake_rough.png", False)}),
    ("B5", "Y Mound", "cover", "covers/B5_alpha/cover_final.blend", {
        "XP2_Flesh": ("covers/B5_alpha/flesh", "bake_color.png", "bake_normal.png", "bake_rough.png", True),
        "*": ("covers/B5_alpha", "bake_color.png", "bake_normal.png", "bake_rough.png", False)}),
    ("P1", "Bulb", "part", "holes/part_P1_bulb_hole_v3.blend", {"*": (HOLE % "P1_v5_shine07_hole3", "sample_color_light_f.png", "sample_normal_f.png", "sample_rough_f.png", True)}),
    ("P2a", "Ringed", "part", "holes/part_P2a_ringed_hole_v3.blend", {"*": (HOLE % "P2a_v1_shine07_hole2", "sample_color_light_f.png", "sample_normal_f.png", "sample_rough_f.png", True)}),
    ("P2b", "Ringed with Ridges", "part", "holes/part_P2b_ringed_ridges_hole_v3.blend", {"*": (HOLE % "P2b_v1_shine07_hole2", "sample_color_light_f.png", "sample_normal_f.png", "sample_rough_f.png", True)}),
    ("P3", "Tentacle", "part", "holes/part_P3_tentacle_hole_v3.blend", {"*": (HOLE % "P3_v1_shine07_hole2", "sample_color_light_f.png", "sample_normal_f.png", "sample_rough_f.png", True)}),
    ("P4", "Plated", "part", "holes/part_P4_plated_hole_v3.blend", {"*": (HOLE % "P4_v1_shine07_hole2", "sample_color_light_f.png", "sample_normal_f.png", "sample_rough_f.png", True)}),
    ("P5", "Forked", "part", "holes/part_P5_forked_hole_v3.blend", {"*": (HOLE % "P5_v1_shine07_hole2", "sample_color_light_f.png", "sample_normal_f.png", "sample_rough_f.png", True)}),
]
TINTS = ["rose", "blue", "green", "orange", "light_brown"]
DEFAULT_HUE = 19.0     # degrees: the default pink/red the tints are turned from


def small_image(path, name, data, tmp):
    """The map at preview size, as a JPEG packed in the .blend."""
    img = bpy.data.images.load(path)
    if max(img.size) > MAP_SIZE:
        img.scale(MAP_SIZE, MAP_SIZE)
    out = os.path.join(tmp, name + ".jpg")
    scene = bpy.context.scene
    scene.render.image_settings.file_format = 'JPEG'
    scene.render.image_settings.quality = 90
    scene.render.image_settings.color_mode = 'RGB'
    scene.view_settings.view_transform = 'Standard'
    img.save_render(out, scene=scene)
    bpy.data.images.remove(img)
    small = bpy.data.images.load(out)
    small.name = name
    small.colorspace_settings.name = 'Non-Color' if data else 'sRGB'
    small.pack()
    small.filepath = ""
    return small


def build_material(mat, folder, colour, normal, rough, tinted, key, tmp):
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (500, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (200, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    tag = key + "_" + mat.name
    tc = nt.nodes.new("ShaderNodeTexImage")
    tc.location = (-600, 200)
    tc.image = small_image(os.path.join(folder, colour), tag + "_colour", False, tmp)
    last = tc.outputs["Color"]
    if tinted:
        hue = nt.nodes.new("ShaderNodeHueSaturation")
        hue.name = hue.label = TINT_NODE
        hue.location = (-200, 200)
        nt.links.new(last, hue.inputs["Color"])
        last = hue.outputs["Color"]
    nt.links.new(last, bsdf.inputs["Base Color"])
    tr = nt.nodes.new("ShaderNodeTexImage")
    tr.location = (-600, -100)
    tr.image = small_image(os.path.join(folder, rough), tag + "_rough", True, tmp)
    nt.links.new(tr.outputs["Color"], bsdf.inputs["Roughness"])
    tn = nt.nodes.new("ShaderNodeTexImage")
    tn.location = (-600, -400)
    tn.image = small_image(os.path.join(folder, normal), tag + "_normal", True, tmp)
    nm = nt.nodes.new("ShaderNodeNormalMap")
    nm.location = (-200, -400)
    nt.links.new(tn.outputs["Color"], nm.inputs["Color"])
    nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    mat.use_backface_culling = True      # as the game draws it: fronts only


def pose_of(rig):
    return {pb.name: [round(v, 6) for row in pb.matrix_basis for v in row] for pb in rig.pose.bones}


def poses(rig):
    """The stowed and the out pose, each bone's own move from rest."""
    acts = {a.name: a for a in bpy.data.actions}
    scene = bpy.context.scene
    rig.animation_data_create()

    def at(action, frame):
        rig.animation_data.action = action
        scene.frame_set(int(frame))
        bpy.context.view_layer.update()
        got = pose_of(rig)
        rig.animation_data.action = None
        for pb in rig.pose.bones:
            pb.matrix_basis.identity()
        return got

    rest = pose_of(rig)
    out = {"stowed": at(acts["STOWED"], 1) if "STOWED" in acts else rest}
    hold = next((a for n, a in sorted(acts.items()) if n.endswith(("_out_hold", "_open_hold"))), None)
    emerge = next((a for n, a in sorted(acts.items()) if n.endswith("_emerge")), None)
    if hold is not None:
        out["out"] = at(hold, hold.frame_range[0])
    elif emerge is not None:
        # an emerge clip comes out and goes back in: the part is out and held just past its middle (2.5.90: the
        # last frame is shut again, so the flap dome never opened)
        out["out"] = at(emerge, round(emerge.frame_range[0] + 0.55 * (emerge.frame_range[1] - emerge.frame_range[0])))
    else:
        out["out"] = rest
    return out


FIT_ABOVE, FIT_REACH = 0.20, 0.30    # building: look for the skin from this far outside each point, this far in
FIT_ATTR = "ssf_fit_h"               # per point: its height above the skin it was shaped on (under it when negative)
GROUP = {"B1": "housing", "B1p": "housing", "B2": "housing", "B4": "housing", "B5": "opening"}
# a part under a mound leaves the opening straight down and bends to the front (the working library's mound clips):
# the first chain bone turns the part to point out of the body less the bend, the second bends the same again
PART_OUT = {"B2": {"bend_deg": 35.0, "opening_along": 0.004}, "B4": {"bend_deg": 35.0, "opening_along": -0.001}}
# A cover the part never leaves (his 12-29 ruling): stowed, the part stays in view at this share of its length
# and thickness, hangs by these degrees at each joint of its chain from the root outward, and the cover's
# mouth closes to this share round it. "sway" is for the game kit: how loose the stowed part swings.
# covers whose rim is a thin lip with an outside and an underside: the fit keeps the underside under the outside
RIM_UNDER = ("B1", "B1p")
PART_STOWED = {"B1p": {"length": 0.5, "thick": 0.7, "droop_deg": [0.0, 0.0, 18.0, 22.0, 22.0], "mouth": 0.7, "sway": "high"}}


def rim_group(mesh_obj, body):
    """What Fit Edge to Body needs: per point its height above the skin the cover was shaped on, along the cover's
    own in-and-out axis, and how much of a body's difference the point follows: all of it on or under the skin,
    fading to none a little way off it. On the body it was shaped on, the fit moves nothing."""
    dg = bpy.context.evaluated_depsgraph_get()
    ev = body.evaluated_get(dg)
    me = ev.to_mesh()
    to_local = mesh_obj.matrix_world.inverted() @ ev.matrix_world
    tree = BVHTree.FromPolygons([to_local @ v.co for v in me.vertices], [list(p.vertices) for p in me.polygons])
    ev.to_mesh_clear()
    group = mesh_obj.vertex_groups.new(name=RIM_GROUP)
    attr = mesh_obj.data.attributes.new(FIT_ATTR, 'FLOAT', 'POINT')
    down = Vector((0.0, 0.0, -1.0))
    n, far = 0, []
    for v in mesh_obj.data.vertices:
        # every outside-facing skin the line through the point meets; the one nearest the point is its skin
        # (the first one met from far out can be a leg)
        start, best = v.co + Vector((0.0, 0.0, FIT_ABOVE)), None
        gone = 0.0
        while gone < FIT_ABOVE + FIT_REACH:
            hit = tree.ray_cast(start - Vector((0.0, 0.0, gone)), down, FIT_ABOVE + FIT_REACH - gone)
            if hit[0] is None:
                break
            gone += hit[3]
            if hit[1].z > 0.0 and (best is None or abs(gone - FIT_ABOVE) < abs(best)):
                best = gone - FIT_ABOVE
            gone += 1e-4
        if best is None:
            attr.data[v.index].value = 9.0       # no skin under it: it follows nothing
            continue
        w = max(0.0, min(1.0, 1.0 - (best - RIM_NEAR) / (RIM_FAR - RIM_NEAR)))
        attr.data[v.index].value = best
        if w > 0.01:
            group.add([v.index], w, 'REPLACE')
            n += 1
            far.append(best)
    print("XENOLIB fit", mesh_obj.name, "points", len(mesh_obj.data.vertices), "following", n,
          "deepest_mm", round(min(far) * 1000, 1) if far else "")
    return n


def build(root, key, label, kind, source, maps, tmp):
    bpy.ops.wm.open_mainfile(filepath=os.path.join(root, source))
    rigs = [o for o in bpy.data.objects if o.type == 'ARMATURE']
    assert len(rigs) == 1, (key, [o.name for o in rigs])
    rig = rigs[0]
    meshes = [o for o in bpy.data.objects if o.type == 'MESH' and any(m.type == 'ARMATURE' and m.object == rig for m in o.modifiers)]
    body = next((o for o in bpy.data.objects if o.name.startswith("REF_")), None)
    rim = 0
    if kind == "cover" and body is not None:
        for o in meshes:     # the flesh inside the flaps too: it has to go with the skin round it
            rim += rim_group(o, body)
    both = poses(rig)
    for o in list(bpy.data.objects):
        if o is not rig and o not in meshes:
            bpy.data.objects.remove(o, do_unlink=True)
    for a in list(bpy.data.actions):
        bpy.data.actions.remove(a)
    if rig.animation_data is not None:
        rig.animation_data_clear()
    done = set()
    for o in meshes:
        world = o.matrix_world.copy()
        o.parent = rig
        o.parent_type = 'OBJECT'
        o.matrix_world = world
        o[KIND_KEY] = "mesh"
        for mat in o.data.materials:
            if mat is None or mat.name in done:
                continue
            done.add(mat.name)
            spec = next((v for k, v in maps.items() if k != "*" and mat.name.startswith(k)), maps["*"])
            build_material(mat, os.path.join(root, spec[0]), spec[1], spec[2], spec[3], spec[4], key, tmp)
    rig[KIND_KEY] = kind
    rig[PIECE_KEY] = key
    rig[POSE_KEY] = json.dumps(both, separators=(",", ":"))
    rig.name = "Xeno " + label
    bpy.ops.outliner.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, key + ".blend")
    bpy.ops.wm.save_as_mainfile(filepath=path, compress=True, copy=True)
    return {"key": key, "label": label, "kind": kind, "group": GROUP.get(key, ""), "part_out": PART_OUT.get(key), "part_stowed": PART_STOWED.get(key), "rim_under": key in RIM_UNDER, "file": key + ".blend", "source": "library/" + source,
            "bones": [b.name for b in rig.data.bones], "meshes": sorted(o.name for o in meshes),
            "points": sum(len(o.data.vertices) for o in meshes), "rim_points": rim,
            "tinted": sorted(n for n in done if any(k != "*" and n.startswith(k) for k in maps) or maps["*"][4])}


def main():
    args = sys.argv[sys.argv.index("--") + 1:]
    root, only = args[0], set(args[1:])
    tmp = tempfile.mkdtemp(prefix="ssf_xenolib_")
    listed = []
    for key, label, kind, source, maps in PIECES:
        if only and key not in only:
            continue
        listed.append(build(root, key, label, kind, source, maps, tmp))
        print("XENOLIB built", listed[-1])
        sys.stdout.flush()
    tints = {"default": {"label": "Default", "hue_deg": DEFAULT_HUE, "chroma": 1.0, "light": 1.0}}
    for name in TINTS:
        with open(os.path.join(root, "tints_deep", name + ".json"), encoding="utf-8") as fh:
            t = json.load(fh)
        tints[name] = {"label": name.replace("_", " ").title(), "hue_deg": t["hue_deg"], "chroma": t["chroma"], "light": t["light"]}
    if not only:
        data = {"schema": 1, "default_hue_deg": DEFAULT_HUE, "pieces": listed, "tints": tints}
        with open(os.path.join(OUT, "library.json"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(data, indent=1) + "\n")
        print("XENOLIB wrote library.json with", len(listed), "pieces")


main()
