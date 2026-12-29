"""Rewrite the fitted shape of every saved placement that has Fit Edge to Body on, with the installed fit.
Placements are not touched. The xeno_fits folder is copied aside first."""
import importlib.util, json, os, shutil, sys, time
import bpy
REPO = "C:/AI/repos/saf_toolkit-scene"
spec = importlib.util.spec_from_file_location("scene_forge", os.path.join(REPO, "__init__.py"), submodule_search_locations=[REPO])
addon = importlib.util.module_from_spec(spec); sys.modules["scene_forge"] = addon; spec.loader.exec_module(addon); addon.register()
xp, xb, utils = addon.xenoparts, addon.xenoparts_bl, addon.utils
scene = bpy.context.scene
path = xp.placements_path()
fits = os.path.join(os.path.dirname(path), "xeno_fits")
keep = fits + time.strftime("_before_refresh_%Y-%m-%d_%H%M%S")
shutil.copytree(fits, keep)
print("REFRESH backup", keep, len(os.listdir(keep)))
his = json.load(open(path, encoding="utf-8"))["placements"]
MODELS = {}
root = utils.get_templates_dir()
for race in sorted(os.listdir(root)):
    for dp, _d, files in os.walk(os.path.join(root, race)):
        for f in files:
            if f.lower().endswith(".gltf") and race != "Human":
                MODELS[xp.xeno_species(utils.species_of_model(race, f[:-5]), race)] = (race, os.path.relpath(dp, os.path.join(root, race)), f)
done = skipped = failed = 0
for key in sorted(his):
    rec = his[key]
    if not rec.get("fit_edge") or (os.environ.get("SSF_REFRESH_COVERS") and rec.get("cover") not in os.environ["SSF_REFRESH_COVERS"].split(",")):
        skipped += 1; continue
    try:
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o, do_unlink=True)
        bpy.ops.outliner.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)
        race, sub, model = MODELS[rec["species"]]
        scene.ssf_selected_race = race
        if sub != ".":
            scene.ssf_selected_subfolder = sub.replace(os.sep, "/")
        scene.ssf_selected_model = model
        bpy.ops.scene_forge.import_model()
        top = next(o for o in bpy.data.objects if o.parent is None)
        scene.ssf_export_target = top.name
        arm = utils.find_armature_in_hierarchy(top)
        scene.ssf_xeno_group = rec["group"]
        scene.ssf_xeno_state = rec["readable"].get("state_when_saved", "stowed")
        if rec["group"] == "housing":
            bpy.ops.scene_forge.xeno_add(saved=True)
        else:
            bpy.ops.scene_forge.xeno_add()
        pair = xb.pair_of(arm)
        cover = xb.rigs_of(pair)["cover"]
        want = xb.bone_world(arm, rec["bone"]) @ xb._matrix(rec["pair"])
        off = (pair.matrix_world.translation - want.translation).length
        if cover.get(xb.PIECE_KEY) != rec["cover"] or off > 1e-4 or not xb.fit_is_on(cover):
            raise RuntimeError("did not load as saved: cover %s, off %.5f, fit %s" % (cover.get(xb.PIECE_KEY), off, xb.fit_is_on(cover)))
        bpy.context.view_layer.update()
        out = xp.save_fit(rec["species"], rec["cover"], xb.fitted_points(bpy.context, cover))
        same = os.path.normcase(os.path.normpath(out)) == os.path.normcase(os.path.normpath(rec.get("fit_file") or ""))
        done += 1
        print("REFRESH ok", key, "" if same else "FILE NAME DIFFERS %s vs %s" % (out, rec.get("fit_file")))
    except Exception as err:
        failed += 1
        print("REFRESH FAILED", key, type(err).__name__, err)
    sys.stdout.flush()
print("REFRESH DONE refreshed %d, fit off %d, failed %d" % (done, skipped, failed))
