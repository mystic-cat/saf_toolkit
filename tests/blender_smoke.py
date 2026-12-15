"""Headless Blender 3.6 smoke test for Stellar Scene Forge.

Loads the add-on straight from this repo under its real id (scene_forge), then:
register, import a human and a creature template, key a pose, export an OSF clip,
check the clip, carry old SAF Toolkit scene settings over on load, unregister.

Run (factory settings, so the user's own Blender setup is not touched):
  "C:\\Program Files\\Blender Foundation\\Blender 3.6\\blender.exe" -b --factory-startup
      --python tests/blender_smoke.py -- <scratch folder>
Prints one PASS/FAIL line per check and exits 1 on any failure.
"""
import importlib.util
import json
import os
import re
import sys
import traceback

import bpy

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT = os.path.abspath(argv[0]) if argv else os.path.join(REPO, "tests", "_out")
os.makedirs(OUT, exist_ok=True)

results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(("PASS " if ok else "FAIL ") + name + ((": " + str(detail)) if detail else ""))


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "scene_forge", os.path.join(REPO, "__init__.py"), submodule_search_locations=[REPO])
    module = importlib.util.module_from_spec(spec)
    sys.modules["scene_forge"] = module
    spec.loader.exec_module(module)
    return module


def clear_scene():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)


def import_template(race, variant, model):
    scene = bpy.context.scene
    scene.ssf_selected_race = race
    if variant:
        scene.ssf_selected_subfolder = variant
    scene.ssf_selected_model = model
    before = set(bpy.data.objects)
    result = bpy.ops.scene_forge.import_model()
    new = [o for o in bpy.data.objects if o not in before]
    roots = [o for o in new if o.parent is None]
    return result, new, roots


def export_clip(root, name):
    scene = bpy.context.scene
    scene.ssf_export_target = root.name
    scene.ssf_custom_export_path = OUT
    scene.ssf_clip_naming = 'OWN'
    scene.ssf_export_filename = name
    result = bpy.ops.scene_forge.export_clip()
    return result, os.path.join(OUT, name + ".gltf")


def key_pose(armature):
    bpy.context.view_layer.objects.active = armature
    bone = armature.pose.bones[min(5, len(armature.pose.bones) - 1)]
    bone.rotation_mode = 'QUATERNION'
    for frame, angle in ((1, 0.0), (15, 0.4), (30, 0.0)):
        bone.rotation_quaternion = (1.0, angle, 0.0, 0.0)
        bone.keyframe_insert("rotation_quaternion", frame=frame)
    return bone.name


def check_clip(label, path, root_name_expected="Root"):
    with open(path, encoding="utf-8") as fh:
        gltf = json.load(fh)
    roots = [n for n in gltf["nodes"] if n.get("name") == root_name_expected]
    check(label + " top node named Root", len(roots) == 1)
    check(label + " root has no rotation", roots and "rotation" not in roots[0])
    anims = gltf.get("animations", [])
    check(label + " has an animation", len(anims) >= 1)
    if anims:
        most = max(len(a["channels"]) for a in anims)
        check(label + " body animation first", len(anims[0]["channels"]) == most)
    check(label + " no meshes", not gltf.get("meshes"))
    names = [n.get("name", "") for n in gltf["nodes"]]
    check(label + " no .001 names", not any("." in n and n.rsplit(".", 1)[1].isdigit() for n in names))


def main():
    addon = load_addon()
    addon.register()
    check("register", hasattr(bpy.types.Scene, "ssf_export_target") and hasattr(bpy.ops.scene_forge, "export_clip"))
    check("panel class registered", hasattr(bpy.types, "SSF_PT_Panel"))
    check("no SAF classes left", not any(n.startswith(("SAF_OT_", "SAF_PT_")) for n in dir(bpy.types)))

    # Human > Male is offered even with no Human/Male template folder (Git and the zip keep no
    # empty folder), so VCO Male and Male Erect can be picked (2.5.8).
    scene = bpy.context.scene
    scene.ssf_selected_race = "Human"
    variants = [i[0] for i in addon.utils.get_subfolder_items(None, bpy.context)]
    check("Human offers Female and Male", "Female" in variants and "Male" in variants, variants)
    scene.ssf_selected_subfolder = "Male"
    models = [i[0] for i in addon.utils.get_model_items(None, bpy.context)]
    check("Human Male lists VCO Male and Male Erect", "vco:VCO_M" in models and "vco:VCO_M_ERECT" in models, models)
    scene.ssf_selected_subfolder = "Female"

    clear_scene()
    for race, variant, model, clip in (("Human", "Female", "SFF Body.gltf", "smoke_human"),
                                       ("LarvaA", "", "Grub.gltf", "smoke_grub")):
        result, new, roots = import_template(race, variant, model)
        check(f"import {race}/{model}", 'FINISHED' in result and len(roots) == 1, f"{len(new)} objects")
        if not roots:
            continue
        root = roots[0]
        check(f"{race} stamped", root.get("ssf_race") == race + "Race")
        armature = addon.utils.find_armature_in_hierarchy(root)
        check(f"{race} has armature", armature is not None)
        if armature is None:
            continue
        # A name clash on purpose: the export must still write clean names.
        clash = bpy.data.objects.new(root.name, None)
        bone = key_pose(armature)
        # A leftover from an old SAF export, as his .blend files carry: it fits the rig.
        stale = armature.animation_data.action.copy()
        stale.name = "SAF_TMP_SAF_TMP_COMAction"
        stale.use_fake_user = True
        before = (root.name, armature.name, clash.name, [b.name for b in armature.data.bones])
        result, path = export_clip(root, clip)
        check(f"export {race}", 'FINISHED' in result and os.path.exists(path), path)
        if os.path.exists(path):
            check_clip(race, path)
            with open(path, encoding="utf-8") as fh:
                anames = [a.get("name", "") for a in json.load(fh)["animations"]]
            own = re.sub(r"\.\d+", "", armature.animation_data.action.name)
            check(f"{race} own action first, no other actor's", anames[0] == own
                  and not any(n.startswith(("SSF_TMP_", "SAF_TMP_")) for n in anames), anames)
            check(f"{race} final clip check passes", addon.clipfix.check_file(path) == ([], []),
                  addon.clipfix.check_file(path))
        after = (root.name, armature.name, clash.name, [b.name for b in armature.data.bones])
        check(f"{race} names restored", after == before, f"{before[:3]} -> {after[:3]}")
        clear_scene()

    # Old SAF Toolkit settings are carried over when a file is opened.
    scene = bpy.context.scene
    scene.ssf_custom_export_path = ""
    if addon.MIGRATED_KEY in scene:
        del scene[addon.MIGRATED_KEY]
    scene["saf_custom_export_path"] = "//old_exports/"
    scene["saf_export_filename"] = "OldClipName"
    blend = os.path.join(OUT, "smoke_old_settings.blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend)
    bpy.ops.wm.open_mainfile(filepath=blend)
    scene = bpy.context.scene
    check("old export path carried", scene.ssf_custom_export_path == "//old_exports/", scene.ssf_custom_export_path)
    check("old clip name carried", scene.ssf_export_filename == "OldClipName", scene.ssf_export_filename)

    # An object stamped by the old add-on is still recognised.
    old = bpy.data.objects.new("OldRig", None)
    old["saf_race"] = "HumanRace"
    check("old race stamp read", addon.utils.get_race_stamp(old) == "HumanRace")

    addon.unregister()
    check("unregister", not hasattr(bpy.types.Scene, "ssf_export_target"))

    # Reinstall in the same session over an older version (his 12-11 error): an old
    # operators module without the newer classes is still in memory.
    import types
    stale = types.ModuleType("scene_forge.operators")
    sys.modules["scene_forge.operators"] = stale
    try:
        again = load_addon()
        again.register()
        check("reinstall over a stale old version", hasattr(bpy.ops.scene_forge, "import_vco_body")
              and hasattr(again.operators, "SSF_OT_ImportVcoBody"))
        again.unregister()
    except Exception as err:
        check("reinstall over a stale old version", False, err)


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)

failed = results.count(False)
print(f"SMOKE {'PASS' if failed == 0 else 'FAIL'}: {len(results) - failed} passed, {failed} failed")
sys.stdout.flush()
os._exit(1 if failed else 0)
