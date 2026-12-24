"""Headless Blender 3.6 test: one Target field on SF Model, SF Poses, SF Cues and SF Export (2.5.29).
Run (factory settings; LOCALAPPDATA, BLENDER_USER_SCRIPTS and BLENDER_USER_CONFIG pointed at scratch folders):
  "C:\\Program Files\\Blender Foundation\\Blender 3.6\\blender.exe" -b --factory-startup
      --python tests/blender_target.py
A Xenogrub and a Heatleech in one file. Each panel is drawn into a recording layout. Checks:
every tab shows the same Target property (SF Model's Animate box above New Animation); the
IK box names the rig it works on and its button follows the field when it changes (set on
any tab, it is the one scene property); a Target without a rig says so.
Prints one PASS/FAIL line per check and exits 1 on any failure.
"""
import importlib.util
import os
import sys
import traceback

import bpy

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tests"))
from ui_recorder import Recorder  # noqa: E402
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + ((": " + str(detail)) if detail else ""))


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "scene_forge", os.path.join(REPO, "__init__.py"), submodule_search_locations=[REPO])
    module = importlib.util.module_from_spec(spec)
    sys.modules["scene_forge"] = module
    spec.loader.exec_module(module)
    return module


def draw(panel_cls, context):
    holder = type("P", (), {})()
    holder.layout = Recorder()
    panel_cls.draw(holder, context)
    return holder.layout.log


def main():
    scratch = os.environ.get("LOCALAPPDATA", "")
    if "Temp" not in scratch and "tmp" not in scratch.lower():
        print("SKIP: LOCALAPPDATA must point at a scratch folder (folders.json is written there)")
        return
    sys.path.insert(0, REPO)
    addon = load_addon()
    addon.register()
    ui, cues_bl = addon.ui, addon.cues_bl
    ctx = bpy.context
    scene = ctx.scene
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    tops = {}
    for race, model in (("LarvaA", "Grub.gltf"), ("ParasiteA", "Heatleech.gltf")):
        scene.ssf_selected_race = race
        scene.ssf_selected_model = model
        before = set(bpy.data.objects)
        bpy.ops.scene_forge.import_model()
        tops[race] = next(o for o in bpy.data.objects if o not in before and o.parent is None)
    grub, leech = tops["LarvaA"], tops["ParasiteA"]
    rig = {k: addon.utils.find_armature_in_hierarchy(t) for k, t in tops.items()}
    who = {k: addon.utils.actor_label(t) for k, t in tops.items()}
    items = [i[1] for i in addon.utils.get_scene_root_objects(None, ctx)]
    check("the Target list says which actor is which", sorted(items) == sorted(who.values())
          and who == {"LarvaA": "Grub", "ParasiteA": "Heatleech"}, items)   # 2.5.35: named from the model
    print("WHO", who)
    panels = {"SF Model": ui.SSF_PT_Panel, "Poses": ui.SSF_PT_Poses, "SF Cues": cues_bl.SSF_PT_Cues,
              "SF Export": ui.SSF_PT_Export}
    for obj in bpy.data.objects:
        obj.select_set(False)
    ctx.view_layer.objects.active = None

    scene.ssf_export_target = grub.name
    logs = {k: draw(p, ctx) for k, p in panels.items()}
    check("every tab shows the Target field (one property, ssf_export_target)",
          all(("prop", "ssf_export_target", "Target") in log for log in logs.values()),
          {k: ("prop", "ssf_export_target", "Target") in log for k, log in logs.items()})
    model = logs["SF Model"]
    at = model.index(("prop", "ssf_export_target", "Target"))
    new = next(i for i, e in enumerate(model) if e[0] == "operator" and e[1] == "scene_forge.new_animation")
    check("on SF Model it is under Model to Work On, above New Animation",
          model[at - 1] == ("label", "Model to Work On") and at < new, model[max(0, at - 1):new + 1])
    label = [e for e in model if e[0] == "label" and e[1].startswith("IK ")]
    add = [e for e in model if e[0] == "operator" and e[1] == "scene_forge.ik_add"]
    check("Target the grub: the IK box says 'IK Body Curve: <the grub>' and offers Add IK Body Curve",
          label == [("label", f"IK Body Curve: {who['LarvaA']}")] and add[0][2] == "Add IK Body Curve",
          (label, add))

    scene.ssf_export_target = leech.name     # as if changed on SF Export
    model = draw(ui.SSF_PT_Panel, ctx)
    label = [e for e in model if e[0] == "label" and e[1].startswith("IK ")]
    check("changed (on any tab): SF Model's IK box follows it to the Heatleech",
          label == [("label", f"IK Body Curve: {who['ParasiteA']}")], label)
    ctx.view_layer.objects.active = rig["ParasiteA"]
    r = bpy.ops.scene_forge.ik_add()
    bpy.ops.object.mode_set(mode='OBJECT')
    check("Add works on the rig the field names (the Heatleech), not the other",
          r == {'FINISHED'} and addon.ikrig.has_controls(rig["ParasiteA"])
          and not addon.ikrig.has_controls(rig["LarvaA"]))
    model = draw(ui.SSF_PT_Panel, ctx)
    check("with it on, the box shows Remove IK Body Curve for the Heatleech",
          ("operator", "scene_forge.ik_remove", "Remove IK Body Curve") in model)
    scene.ssf_export_target = grub.name
    model = draw(ui.SSF_PT_Panel, ctx)
    check("back to the grub: the box names the grub and offers Add again (the Heatleech keeps its IK)",
          ("label", f"IK Body Curve: {who['LarvaA']}") in model
          and ("operator", "scene_forge.ik_add", "Add IK Body Curve") in model)

    bpy.ops.mesh.primitive_cube_add()
    cube = ctx.active_object
    for obj in bpy.data.objects:
        obj.select_set(False)
    ctx.view_layer.objects.active = None
    # 2.5.84: an object with no rig is not offered as the Target (it was, and the IK box said so).
    listed = [i[0] for i in addon.utils.get_scene_root_objects(scene, ctx)]
    check("an object with no rig is not in the Target list", cube.name not in listed and grub.name in listed, listed)


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)
passed = sum(results)
print(f"TARGET {'PASS' if results and all(results) else 'FAIL'}: {passed} passed, {len(results) - passed} failed")
sys.stdout.flush()
os._exit(0 if results and all(results) else 1)
