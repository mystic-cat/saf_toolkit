"""Headless Blender 3.6 test: imports are named from their race or species (2.5.35).
Needs VCO and Starfield Geometry Bridge; skips with a note if either is missing.
- Maggot (the FF's Xenogrub) twice, Grub, Terrormorph, Sirens, Heatleech, VCO Female twice: Xenogrub, Xenogrub 2, Terrormorph,
  Sirens, Heatleech, HumanFemale VCO, HumanFemale VCO 2; armatures '<name> Rig'; tokens x and f;
  the bone report named after the actor;
- an actor imported with the old names (Root, COM, VCOFemale) keeps them through save and open;
  the Animate box offers Name from Race; after it, the clip is the same file as before, node for
  node and key for key;
- New Animation, the IK, set export and check_clips on the named actors.
"""
import importlib.util
import json
import math
import os
import sys
import tempfile
import traceback

import addon_utils
import bpy
from mathutils import Quaternion, Vector

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tests"))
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




def main():
    scratch = os.environ.get("LOCALAPPDATA", "")
    if "Temp" not in scratch and "tmp" not in scratch.lower():
        print("SKIP: LOCALAPPDATA must point at a scratch folder")
        return
    sys.path.append(os.path.join(os.environ["APPDATA"], "Blender Foundation", "Blender", "3.6", "scripts", "addons"))
    sys.path.insert(0, REPO)
    addon = load_addon()
    addon.register()
    utils, ui = addon.utils, addon.ui
    from ui_recorder import Recorder
    gb = [m for m in addon_utils.modules() if getattr(m, "bl_info", {}).get("name") == addon.vco_import.GB_NAME]
    try:
        addon.vco.find_vco()
    except addon.vco.VcoError as err:
        print("SKIP no VCO:", err)
        return
    if not gb:
        print("SKIP no Geometry Bridge")
        return
    addon_utils.enable(gb[0].__name__, default_set=True)
    ctx = bpy.context
    scene = ctx.scene
    scene.render.fps = 30
    out_dir = tempfile.mkdtemp(prefix="ssf_names_")

    def imp(race, model, sub=None):
        if ctx.object is not None and ctx.object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        scene.ssf_selected_race = race
        if sub:
            scene.ssf_selected_subfolder = sub
        scene.ssf_selected_model = model
        before = set(bpy.data.objects)
        bpy.ops.scene_forge.import_model()
        top = next(o for o in bpy.data.objects if o not in before and o.parent is None)
        return top, utils.find_armature_in_hierarchy(top)

    got = []
    for race, model, sub in (("LarvaA", "Maggot.gltf", None), ("LarvaA", "Maggot.gltf", None),
                             ("Terrormorph", "Base.gltf", None), ("QuadrupedA", "Sirens.gltf", None),
                             ("ParasiteA", "Heatleech.gltf", None), ("LarvaA", "Grub.gltf", None),
                             ("Human", "vco:VCO_F", "Female"),
                             ("Human", "vco:VCO_F", "Female")):
        top, rig = imp(race, model, sub)
        got.append((top, rig))
    names = [t.name for t, _r in got]
    check("imports are named from their race or species, a second one numbered", names == [
        "Xenogrub", "Xenogrub 2", "Terrormorph", "Sirens", "Heatleech", "Grub", "HumanFemale VCO", "HumanFemale VCO 2"], names)
    check("... a template's armature is '<name> Rig'", [r.name for _t, r in got[:2]] == ["Xenogrub Rig", "Xenogrub 2 Rig"],
          [r.name for _t, r in got[:5]])
    check("... the old import names are kept for the export",
          got[0][0].get(utils.EXPORT_NAME_KEY) == "Root" and got[0][1].get(utils.EXPORT_NAME_KEY) == "COM"
          and got[6][0].get(utils.EXPORT_NAME_KEY) == "VCOFemale")
    check("... actor tokens as before (x for creatures, f vco for her)",
          [addon.sets_bl.rig_token(t)[0] for t, _r in got] == ["x"] * 6 + ["f", "f"]
          and addon.sets_bl.rig_token(got[6][0])[1])
    check("... the Target list names them", all(any(i[0] == t.name for i in utils.get_scene_root_objects(None, ctx))
                                              for t, _r in got))
    check("... the bone report is named after her", bpy.data.texts.get("HumanFemale VCO bones") is not None)

    # Old names: an import as 2.5.34 made it.
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    keep = utils.name_actor
    utils.name_actor = lambda top: ""
    try:
        old = [imp("LarvaA", "Maggot.gltf"), imp("Human", "vco:VCO_F", "Female")]
    finally:
        utils.name_actor = keep
    del old[0][0][utils.MODEL_KEY]   # his older imports carry no model stamp: found from the mesh
    check("(the old-style imports are Root with COM, and VCOFemale)",
          old[0][0].name == "Root" and old[0][1].name == "COM" and old[1][0].name == "VCOFemale",
          [o[0].name for o in old])
    for top, rig in old:
        scene.ssf_export_target = top.name
        ctx.view_layer.objects.active = rig
        scene.frame_set(1)
        bpy.ops.scene_forge.new_animation('EXEC_DEFAULT', name="name_test", start='CURRENT', frames=20,
            target_only=True)   # each actor set up on its own (2.5.41: the default is every actor)
        if ctx.object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        pb = rig.pose.bones
        for f, a in ((1, 0.0), (20, 1.0)):
            scene.frame_set(f)
            hips = pb["COM"] if "COM" in pb else next(p for p in pb if p.parent is None)
            hips.location = Vector((0, 0, -0.1 * a))
            hips.keyframe_insert("location", frame=f)
    path = os.path.join(out_dir, "old.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    ctx = bpy.context
    scene = ctx.scene
    tops = sorted(o.name for o in bpy.data.objects if o.parent is None and utils.find_armature_in_hierarchy(o))
    check("opening a file keeps the old names (nothing renamed)", tops == ["Root", "VCOFemale"]
          and bpy.data.objects.get("COM") is not None, tops)

    def export(top, sub):
        if ctx.object is not None and ctx.object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        scene.ssf_export_target = top.name
        ctx.view_layer.objects.active = utils.find_armature_in_hierarchy(top)
        scene.ssf_custom_export_path = os.path.join(out_dir, sub)
        os.makedirs(scene.ssf_custom_export_path, exist_ok=True)
        scene.ssf_clip_naming = 'OWN'
        scene.ssf_export_filename = "clip_" + ("f_vco" if top.get("ssf_body") else "x")
        r = bpy.ops.scene_forge.export_clip()
        return r, os.path.join(scene.ssf_custom_export_path, scene.ssf_export_filename + ".gltf")

    before = {}
    for name in ("Root", "VCOFemale"):
        r, p = export(bpy.data.objects[name], "before")
        with open(p, "rb") as fh:
            before[name] = (r, fh.read())
    holder = type("P", (), {})()
    holder.layout = Recorder()
    scene.ssf_export_target = "Root"
    ui.SSF_PT_Panel.draw(holder, ctx)
    offered = any(e[:2] == ("operator", "scene_forge.name_from_race") for e in holder.layout.log)
    check("the Animate box offers Name from Race for an old-named Target", offered,
          [e for e in holder.layout.log if "name_from" in str(e)][:2])
    after_names = {}
    for name in ("Root", "VCOFemale"):
        scene.ssf_export_target = name
        r = bpy.ops.scene_forge.name_from_race()
        after_names[name] = scene.ssf_export_target
        check(f"Name from Race on {name}", r == {'FINISHED'}, scene.ssf_export_target)
    check("... names them Xenogrub (rig 'Xenogrub Rig') and HumanFemale VCO, the Target follows",
          after_names == {"Root": "Xenogrub", "VCOFemale": "HumanFemale VCO"}
          and bpy.data.objects.get("Xenogrub Rig") is not None, after_names)
    for old_name, new_name in after_names.items():
        r, p = export(bpy.data.objects[new_name], "after")
        with open(p, "rb") as fh:
            same = fh.read() == before[old_name][1]
        check(f"... {new_name}'s clip is the same file as before the rename, byte for byte",
              r == {'FINISHED'} and before[old_name][0] == {'FINISHED'} and same)
    holder = type("P", (), {})()
    holder.layout = Recorder()
    scene.ssf_export_target = "Xenogrub"
    ui.SSF_PT_Panel.draw(holder, ctx)
    check("... and the button is gone once named",
          not any(e[:2] == ("operator", "scene_forge.name_from_race") for e in holder.layout.log))

    # The IK and the set name on named actors.
    for name in ("Xenogrub", "HumanFemale VCO"):
        top = bpy.data.objects[name]
        rig = utils.find_armature_in_hierarchy(top)
        if ctx.object is not None and ctx.object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        scene.ssf_export_target = name
        ctx.view_layer.objects.active = rig
        r = bpy.ops.scene_forge.ik_add()
        if ctx.object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        check(f"IK on {name}", r == {'FINISHED'} and (addon.ikrig.has_controls(rig) or addon.bodyrig.is_body(rig)))
        r2, p = export(top, "ik")
        problems, _w = addon.clipfix.check_file(p) if os.path.exists(p) else (["no file"], [])
        check(f"... its clip exports and passes the check", r2 == {'FINISHED'} and not problems, problems)


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)
passed = sum(results)
print(f"NAMES {'PASS' if results and all(results) else 'FAIL'}: {passed} passed, {len(results) - passed} failed")
sys.stdout.flush()
os._exit(0 if results and all(results) else 1)
