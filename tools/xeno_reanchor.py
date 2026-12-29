"""His file: back up, give the shared-name Glider its family, move listed saves onto the bone that carries the skin.
env RE_LIST = "Species:group:bone,..." """
import importlib.util, json, os, shutil, sys, time
import bpy
REPO = "C:/AI/repos/saf_toolkit-scene"
spec = importlib.util.spec_from_file_location("scene_forge", os.path.join(REPO, "__init__.py"), submodule_search_locations=[REPO])
addon = importlib.util.module_from_spec(spec); sys.modules["scene_forge"] = addon; spec.loader.exec_module(addon); addon.register()
xp, xb, utils = addon.xenoparts, addon.xenoparts_bl, addon.utils
scene = bpy.context.scene
MODELS = {}
root = utils.get_templates_dir()
for race in sorted(os.listdir(root)):
    if race == "Human":
        continue
    for dp, _d, files in os.walk(os.path.join(root, race)):
        for f in files:
            if f.lower().endswith(".gltf"):
                MODELS[xp.xeno_species(utils.species_of_model(race, f[:-5]), race)] = (race, os.path.relpath(dp, os.path.join(root, race)), f)
path = xp.placements_path()
keep = os.path.splitext(path)[0] + time.strftime("_before_reanchor_%Y-%m-%d_%H%M%S.json")
shutil.copyfile(path, keep)
doc = json.load(open(path, encoding="utf-8"))
P = doc["placements"]
for key in list(P):
    rec = P[key]
    if rec["species"] == "Glider" and rec["bone"] == "C_Hips":      # his Glider is the six-legged one
        rec["species"] = "Glider (HexapodA)"
        P[xp.key_of(rec["species"], rec["group"])] = P.pop(key)
        print("REANCHOR renamed", key, "to", rec["species"])
for item in filter(None, os.environ.get("RE_LIST", "").split(",")):
    species, group, new = item.split(":")
    rec = P[xp.key_of(species, group)]
    if rec["bone"] == new:
        continue
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    race, sub, model = MODELS[species]
    scene.ssf_selected_race = race
    if sub != ".":
        scene.ssf_selected_subfolder = sub.replace(os.sep, "/")
    scene.ssf_selected_model = model
    bpy.ops.scene_forge.import_model()
    top = next(o for o in bpy.data.objects if o.parent is None)
    arm = utils.find_armature_in_hierarchy(top)
    assert xb.species_of(top) == species and new in arm.pose.bones, (xb.species_of(top), species, new)
    bpy.context.view_layer.update()
    world = xb.bone_world(arm, rec["bone"]) @ xb._matrix(rec["pair"])
    rel = xb.bone_world(arm, new).inverted() @ world
    back = xb.bone_world(arm, new) @ rel
    off = max(abs(back[r][c] - world[r][c]) for r in range(4) for c in range(4))
    rec["readable"]["moved_from_bone"] = rec["bone"]
    rec["bone"], rec["pair"] = new, xb._flat(rel)
    rec["readable"]["pair_in_hip_bone"] = xb.readable(rel)
    print("REANCHOR", species, group, "now on", new, "same spot to", off)
with open(path, "w", encoding="utf-8", newline="\n") as fh:
    fh.write(json.dumps(doc, indent=1) + "\n")
print("REANCHOR DONE backup", keep, len(P))
