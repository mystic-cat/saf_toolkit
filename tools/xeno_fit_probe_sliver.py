"""What he would see: looking at a fitted cover from outside, how many sight lines land first on the BACK of a rim face
(with no front face lying on the same spot). That is the dark sliver."""
import importlib.util, os, sys, bpy, math
from mathutils import Vector
from mathutils.bvhtree import BVHTree
REPO = os.environ.get("CROSS_REPO", "C:/AI/repos/saf_toolkit-scene")
spec = importlib.util.spec_from_file_location("scene_forge", os.path.join(REPO, "__init__.py"), submodule_search_locations=[REPO])
addon = importlib.util.module_from_spec(spec); sys.modules["scene_forge"] = addon; spec.loader.exec_module(addon); addon.register()
xb, xp, utils = addon.xenoparts_bl, addon.xenoparts, addon.utils
if os.environ.get("LEAD_UNDER") and hasattr(xb, "LEAD_UNDER"):
    xb.LEAD_UNDER = float(os.environ["LEAD_UNDER"])
scene = bpy.context.scene
MODELS = {}
root = utils.get_templates_dir()
for race in sorted(os.listdir(root)):
    for dp, _d, files in os.walk(os.path.join(root, race)):
        for f in files:
            if f.lower().endswith(".gltf") and race != "Human":
                MODELS[xp.xeno_species(utils.species_of_model(race, f[:-5]), race)] = (race, os.path.relpath(dp, os.path.join(root, race)), f)
DIRS = [Vector(d).normalized() for d in ((0, 0, -1), (0.6, 0, -1), (-0.6, 0, -1), (0, 0.6, -1), (0, -0.6, -1), (1, 0, -0.5), (-1, 0, -0.5), (0, 1, -0.5), (0, -1, -0.5))]
total = [0, 0]
for species in os.environ.get("CROSS", "Akila Apex").split(","):
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    race, sub, model = MODELS[species]
    scene.ssf_selected_race = race
    if sub != ".":
        scene.ssf_selected_subfolder = sub.replace(os.sep, "/")
    scene.ssf_selected_model = model
    bpy.ops.scene_forge.import_model()
    top = next(o for o in bpy.data.objects if o.parent is None)
    scene.ssf_export_target = top.name
    arm = utils.find_armature_in_hierarchy(top)
    scene.ssf_xeno_group = "housing"; scene.ssf_xeno_state = "out"
    bpy.ops.scene_forge.xeno_add(saved=True)
    cover = xb.rigs_of(xb.pair_of(arm))["cover"]
    mesh = max(xb.meshes_of(cover), key=lambda m: len(m.data.vertices))
    bpy.context.view_layer.update()
    ev = mesh.evaluated_get(bpy.context.evaluated_depsgraph_get())
    idx = mesh.vertex_groups[xb.RIM_GROUP].index
    w = [next((g.weight for g in v.groups if g.group == idx), 0.0) for v in mesh.data.vertices]
    verts = [v.co.copy() for v in ev.data.vertices]
    polys = [tuple(p.vertices) for p in ev.data.polygons]
    normals = [p.normal.copy() for p in ev.data.polygons]
    rim = [any(w[v] > 0.01 for v in p) for p in polys]
    from mathutils.kdtree import KDTree
    kd = KDTree(len(verts))
    for i, v in enumerate(mesh.data.vertices):
        kd.insert(v.co, i)
    kd.balance()
    twin = {}
    for i, v in enumerate(mesh.data.vertices):
        for _co, k, _d in kd.find_range(v.co, 1e-5):
            if k < i and (verts[k] - verts[i]).length < 5e-5:
                twin[i] = k; break
    keep = [fi for fi, p in enumerate(polys) if not all(v in twin for v in p)]     # a second layer still lying exactly on the first is never seen
    print("SLIVER second-layer faces still lying on the first: %d of %d" % (len(polys) - len(keep), len(polys)))
    polys = [polys[fi] for fi in keep]; normals = [normals[fi] for fi in keep]; rim = [rim[fi] for fi in keep]; ids = keep
    tree = BVHTree.FromPolygons(verts, polys)
    xs = [v.x for v in verts]; ys = [v.y for v in verts]; zs = [v.z for v in verts]
    centre = Vector(((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, (min(zs) + max(zs)) / 2))
    span = max(max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs))
    shown = looked = 0; where = {}
    for d in DIRS:
        a = d.cross(Vector((0, 1, 0)) if abs(d.y) < 0.9 else Vector((1, 0, 0))).normalized(); b = d.cross(a)
        n = 220
        for iu in range(n):
            for iv in range(n):
                o = centre - d * span * 2 + a * ((iu / (n - 1) - 0.5) * span * 1.2) + b * ((iv / (n - 1) - 0.5) * span * 1.2)
                loc, _nrm, face, dist = tree.ray_cast(o, d)
                if face is None or not rim[face]:
                    continue
                looked += 1
                if normals[face].dot(d) < 0:
                    continue                      # a front face: fine
                front = False; at = loc
                for _k in range(4):               # is a front face lying on the same spot (the wall is drawn twice)?
                    loc2, _n2, f2, d2 = tree.ray_cast(at + d * 1e-6, d)
                    if f2 is None or (loc2 - loc).length > 0.0003:
                        break
                    if normals[f2].dot(d) < 0:
                        front = True; break
                    at = loc2
                if not front:
                    shown += 1; where[ids[face]] = where.get(ids[face], 0) + 1
    total[0] += shown; total[1] += looked
    worst = sorted(where.items(), key=lambda kv: -kv[1])[:6]
    print("SLIVER %s %s: sight lines onto the rim %d, landing on a back face %d (%.2f%%); polygons most seen from behind %s" % (
        species, cover.get(xb.PIECE_KEY), looked, shown, 100.0 * shown / max(looked, 1), worst))
print("SLIVER TOTAL back %d of %d" % (total[0], total[1]))
