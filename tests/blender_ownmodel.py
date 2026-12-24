"""Headless Blender 3.6 test: your own models (2.5.86).
No human body is in the add-on. A model of your own is copied to a folder on your machine
(SSF_USER_TEMPLATES, else %LOCALAPPDATA%\\StellarSceneForge\\templates) and is then in the lists.
- with an empty own folder: Human is still a Race, Female and Male its Variants, no .gltf model
  listed for it, the Pack Browser does not offer an SFF Body;
- Add Your Own Model copies the .gltf and the .bin it names; a .gltf whose .bin is missing, or
  that names a file outside its folder, is refused and nothing is copied;
- after adding: the model is listed, Import Model brings it in, the Pack Browser offers it.
The made-up model is a creature template from the add-on, copied under another name.
"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile

import bpy

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = tempfile.mkdtemp(prefix="ssf_own_")
OWN = os.path.join(WORK, "own")
os.environ["SSF_USER_TEMPLATES"] = OWN
os.environ["LOCALAPPDATA"] = WORK
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + ((": " + str(detail)) if detail != "" else ""))
    sys.stdout.flush()


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "scene_forge", os.path.join(REPO, "__init__.py"), submodule_search_locations=[REPO])
    module = importlib.util.module_from_spec(spec)
    sys.modules["scene_forge"] = module
    spec.loader.exec_module(module)
    return module


def keys(items):
    return [i[0] for i in items]


def main():
    addon = load_addon()
    addon.register()
    utils, ops, pi = addon.utils, addon.operators, addon.packimport_bl
    scene = bpy.context.scene

    # 1. Nothing of your own yet.
    check("no human body file is in the add-on",
          not [f for _d, _s, fs in os.walk(os.path.join(REPO, "templates", "Human")) for f in fs
               if f.lower().endswith((".gltf", ".glb", ".bin"))])
    races = keys(utils.get_race_items(None, bpy.context))
    check("Human is still a Race", "Human" in races and "LarvaA" in races, races[:6])
    check("Female and Male are its Variants", utils.subfolder_names("Human") == ["Female", "Male"],
          utils.subfolder_names("Human"))
    scene.ssf_selected_race = "Human"
    scene.ssf_selected_subfolder = "Female"
    models = keys(utils.get_model_items(None, bpy.context))
    check("no .gltf model listed for Human yet", not [m for m in models if m.lower().endswith((".gltf", ".glb"))], models)
    check("the Pack Browser's template is not there yet", not os.path.isfile(utils.find_template(*pi.HUMAN_TEMPLATE)))

    # 2. A made-up model of your own: a creature template under another name, with its .bin.
    src_dir = os.path.join(WORK, "src")
    os.makedirs(src_dir)
    donor = os.path.join(REPO, "templates", "LarvaA", "Grub.gltf")
    with open(donor, encoding="utf-8") as fh:
        data = json.load(fh)
    uris = [b["uri"] for b in data.get("buffers", []) if b.get("uri")]
    for uri in uris:
        shutil.copy2(os.path.join(os.path.dirname(donor), uri), os.path.join(src_dir, uri))
    mine = os.path.join(src_dir, "SFF Body.gltf")
    with open(mine, "w", encoding="utf-8") as fh:
        json.dump(data, fh)

    broken = os.path.join(src_dir, "No Bin.gltf")
    bad = json.loads(json.dumps(data))
    bad["buffers"][0]["uri"] = "missing.bin"
    with open(broken, "w", encoding="utf-8") as fh:
        json.dump(bad, fh)
    try:
        res = bpy.ops.scene_forge.add_own_model(filepath=broken)
    except RuntimeError as err:
        res = str(err)
    check("a .gltf whose .bin is missing is refused with its name, nothing copied",
          "missing.bin" in str(res) and not os.path.exists(os.path.join(OWN, "Human", "Female", "No Bin.gltf")), res)

    outside = os.path.join(src_dir, "Outside.gltf")
    bad["buffers"][0]["uri"] = "../elsewhere.bin"
    with open(outside, "w", encoding="utf-8") as fh:
        json.dump(bad, fh)
    try:
        ops.own_model_files(outside)
        refused = False
    except ValueError:
        refused = True
    check("a .gltf that names a file outside its folder is refused", refused)

    res = bpy.ops.scene_forge.add_own_model(filepath=mine)
    target = os.path.join(OWN, "Human", "Female")
    there = sorted(os.listdir(target)) if os.path.isdir(target) else []
    check("Add Your Own Model copies the .gltf and its .bin under Human, Female",
          res == {'FINISHED'} and "SFF Body.gltf" in there and all(u in there for u in uris), there)
    check("the source files are left where they were", os.path.isfile(mine))

    # 3. It is in the lists and can be brought in.
    models = keys(utils.get_model_items(None, bpy.context))
    check("the model is in the Model list", "SFF Body.gltf" in models, models)
    check("and it is the picked model", scene.ssf_selected_model == "SFF Body.gltf", scene.ssf_selected_model)
    scene.ssf_selected_subfolder = "Male"
    models = keys(utils.get_model_items(None, bpy.context))
    check("not listed under the other Variant", "SFF Body.gltf" not in models, models)
    scene.ssf_selected_subfolder = "Female"
    scene.ssf_selected_model = "SFF Body.gltf"
    before = set(bpy.data.objects)
    res = bpy.ops.scene_forge.import_model()
    new = [o for o in bpy.data.objects if o not in before]
    check("Import Model brings it in", res == {'FINISHED'} and any(o.type == 'ARMATURE' for o in new), (res, len(new)))
    check("the Pack Browser's template is found now", os.path.isfile(utils.find_template(*pi.HUMAN_TEMPLATE)))

    # 4. A race without Variants: the model goes straight under the race.
    scene.ssf_selected_race = "LarvaA"
    extra = os.path.join(src_dir, "My Grub.gltf")
    shutil.copy2(mine, extra)
    res = bpy.ops.scene_forge.add_own_model(filepath=extra)
    models = keys(utils.get_model_items(None, bpy.context))
    check("a creature of your own is listed with the add-on's own",
          res == {'FINISHED'} and "My Grub.gltf" in models and "Grub.gltf" in models, models[:6])
    clash = os.path.join(src_dir, "Grub.gltf")
    shutil.copy2(mine, clash)
    try:
        res = bpy.ops.scene_forge.add_own_model(filepath=clash)
    except RuntimeError as err:
        res = str(err)
    check("a file named like one of the add-on's models is refused, with the name",
          "already has a model named Grub.gltf" in str(res) and not os.path.exists(os.path.join(OWN, "LarvaA", "Grub.gltf")), res)
    check("the add-on's own folder was not written to",
          not os.path.exists(os.path.join(REPO, "templates", "LarvaA", "My Grub.gltf")))


try:
    main()
except Exception:  # noqa: BLE001
    import traceback
    traceback.print_exc()
    results.append(False)
print(f"RESULT {sum(results)} of {len(results)} checks passed")
shutil.rmtree(WORK, ignore_errors=True)
