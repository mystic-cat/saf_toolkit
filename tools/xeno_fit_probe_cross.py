"""Akila Apex (or CROSS species) saved housing: after the fit, how many underside rim points lie above the outside over them."""
import importlib.util, os, sys, bpy
from mathutils.kdtree import KDTree
REPO = os.environ.get("CROSS_REPO", "C:/AI/repos/saf_toolkit-scene")
spec = importlib.util.spec_from_file_location("scene_forge", os.path.join(REPO, "__init__.py"), submodule_search_locations=[REPO])
addon = importlib.util.module_from_spec(spec); sys.modules["scene_forge"] = addon; spec.loader.exec_module(addon); addon.register()
xb, xp, utils = addon.xenoparts_bl, addon.xenoparts, addon.utils
scene = bpy.context.scene
MODELS = {}
root = utils.get_templates_dir()
for race in sorted(os.listdir(root)):
    for dp, _d, files in os.walk(os.path.join(root, race)):
        for f in files:
            if f.lower().endswith(".gltf") and race != "Human":
                MODELS[xp.xeno_species(utils.species_of_model(race, f[:-5]), race)] = (race, os.path.relpath(dp, os.path.join(root, race)), f)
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
    mesh = next(m for m in xb.meshes_of(cover) if utils._clean(m.name).endswith("_Cover") or len(xb.meshes_of(cover)) == 1)
    bpy.context.view_layer.update()
    ev = mesh.evaluated_get(bpy.context.evaluated_depsgraph_get())
    rest = [v.co.copy() for v in mesh.data.vertices]
    norm = [v.normal.copy() for v in mesh.data.vertices]
    fit = [v.co.copy() for v in ev.data.vertices]
    idx = mesh.vertex_groups[xb.RIM_GROUP].index
    w = [next((g.weight for g in v.groups if g.group == idx), 0.0) for v in mesh.data.vertices]
    tops = [i for i in range(len(rest)) if w[i] > 0.01 and norm[i].z > 0.5]
    tree = KDTree(len(tops))
    for k, i in enumerate(tops):
        tree.insert(rest[i], k)
    tree.balance()
    allq = KDTree(len(rest))
    for i, co in enumerate(rest):
        allq.insert(co, i)
    allq.balance()
    pairs = crossed = 0; worst = 0.0
    for i in range(len(rest)):
        if w[i] <= 0.01 or norm[i].z > 0.5 or len(allq.find_range(rest[i], 1e-5)) > 1:
            continue
        for _co, k, _d in tree.find_n(rest[i], 8):
            j = tops[k]
            if 0.0 < rest[j].z - rest[i].z <= 0.03 and (rest[j].xy - rest[i].xy).length <= 0.012:
                pairs += 1
                gap = fit[j].z - fit[i].z
                if gap < -0.0001:
                    crossed += 1; worst = min(worst, gap)
                break
    allp = KDTree(len(rest))
    for i, co in enumerate(rest):
        allp.insert(co, i)
    allp.balance()
    twins = apart = 0; tw = 0.0
    for i in range(len(rest)):
        if w[i] <= 0.01:
            continue
        for _co, k, _d in allp.find_range(rest[i], 1e-5):
            if k < i:
                twins += 1
                d = abs(fit[i].z - fit[k].z)
                if d > 0.0002:
                    apart += 1; tw = max(tw, d)
                break
    print("CROSS twins %s: points lying on another %d, ending apart from it %d, worst %.1f mm" % (species, twins, apart, tw * 1000))
    flips = 0
    for p in mesh.data.polygons:
        if all(w[v] <= 0.01 for v in p.vertices):
            continue
        if p.normal.dot(ev.data.polygons[p.index].normal) < 0.5:
            flips += 1
    lead = [d.value for d in mesh.data.attributes[xb.LEAD_ATTR].data] if hasattr(xb, "LEAD_ATTR") and xb.LEAD_ATTR in mesh.data.attributes else list(range(len(rest)))
    kinds = {}
    for p in mesh.data.polygons:
        if all(w[v] <= 0.01 for v in p.vertices) or p.normal.dot(ev.data.polygons[p.index].normal) >= 0.5:
            continue
        key = "".join(sorted(("L" if lead[v] != v else ("T" if norm[v].z > 0.2 else ("S" if w[v] > 0.01 else "0"))) for v in p.vertices))
        kinds[key] = kinds.get(key, 0) + 1
        if len(kinds) < 4 and kinds[key] == 1:
            print("CROSS sample", key, [(round(rest[v].z, 3), round(fit[v].z - rest[v].z, 3), round(w[v], 2), round(norm[v].z, 2)) for v in p.vertices])
    print("CROSS tipped by point kinds (L led, T top, S self rim, 0 unmoved)", kinds)
    print("CROSS %s %s: underside points with an outside over them %d, come through it %d, worst %.1f mm; faces tipped past 60 deg %d" % (species, cover.get(xb.PIECE_KEY), pairs, crossed, worst * 1000, flips))
