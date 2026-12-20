"""Headless Blender 3.6 test: a converted game pose keeps the rig's own arm lengths (2.5.70).
Needs VCO and Starfield Geometry Bridge; skips with a note if either is missing.
Run as tests/blender_gamepose_vco.py (factory settings, LOCALAPPDATA pointed at a scratch folder).

His report (12-20): the elbow creased in the bed scenes. tools/af_to_capture.py places joints from
skeleton.rig (shoulder 1.4 cm, wrist 0.9 cm further out than the body), the IK kept the difference
and the forearm slid into the upper arm as the arm straightened. Here a real capture gets the same
errors: marked as converted it must not slide; unmarked it must, which shows the check catches it.
Prints one PASS/FAIL line per check and exits 1 on any failure.
"""
import importlib.util
import json
import os
import sys
import tempfile
import traceback

import addon_utils
import bpy
from mathutils import Vector

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REAL = os.path.join(REPO, "tests", "data", "real_standing_idle_f.json")
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + ((": " + str(detail)) if detail != "" else ""))


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "scene_forge", os.path.join(REPO, "__init__.py"), submodule_search_locations=[REPO])
    module = importlib.util.module_from_spec(spec)
    sys.modules["scene_forge"] = module
    spec.loader.exec_module(module)
    return module


def shifted(folder, name, plugin):
    """The real capture with the wrists 0.9 cm and the upper arms 1.4 cm further out."""
    with open(REAL, encoding="utf-8") as fh:
        cap = json.load(fh)
    cap["plugin"] = plugin
    at = {b["name"]: b["world"]["t"] for b in cap["bones"]}
    new = {}
    for s in "LR":
        for bone, parent, far in ((f"{s}_Biceps", f"{s}_Clavicle", 0.014), (f"{s}_Wrist", f"{s}_Forearm", 0.009)):
            p = Vector(at[bone])
            new[bone] = list(p + (p - Vector(at[parent])).normalized() * far)
    for b in cap["bones"]:
        if b["name"] in new:
            b["world"]["t"] = new[b["name"]]
    path = os.path.join(folder, name + ".json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(cap, fh)
    return path


def slide(arm, s):
    """How far the forearm sits from its place on the upper arm (cm)."""
    upper, fore = arm.pose.bones[s + "_Biceps"], arm.pose.bones[s + "_Forearm"]
    rest = upper.bone.matrix_local.inverted() @ fore.bone.matrix_local
    return (rest.inverted() @ upper.matrix.inverted() @ fore.matrix).translation.length * 100


def moved_arm(addon, arm, path):
    """Load the pose, add the IK, pull both hands to 60% and to 99% of the arm. Worst slide in cm."""
    if addon.ikrig.has_controls(arm):
        addon.ikrig.remove_controls(bpy.context, arm)
    for pb in arm.pose.bones:
        pb.matrix_basis.identity()
    check("load " + os.path.basename(path),
          'FINISHED' in bpy.ops.scene_forge.load_game_pose(filepath=path, key_pose=False))
    bpy.context.view_layer.update()
    off = max(arm.pose.bones[f"{s}_{n}"].location.length * 100 for s in "LR" for n in ("Biceps", "Forearm", "Wrist"))
    addon.ikrig.add_controls(bpy.context, arm)
    worst = 0.0
    for share in (0.6, 0.99):
        for s in "LR":
            pb = arm.pose.bones
            hand, root = pb[f"SSF_IK_{s}_Hand"], pb[s + "_Biceps"].head.copy()
            bones = arm.data.bones
            reach = ((bones[s + "_Forearm"].head_local - bones[s + "_Biceps"].head_local).length
                     + (bones[s + "_Wrist"].head_local - bones[s + "_Forearm"].head_local).length)
            m = hand.matrix.copy()
            m.translation = root + (pb[s + "_Wrist"].head - root).normalized() * reach * share
            hand.matrix = m
            bpy.context.view_layer.update()
            worst = max(worst, slide(arm, s))
    return off, worst


def main():
    if "temp" not in os.environ.get("LOCALAPPDATA", "").lower():
        print("SKIP: LOCALAPPDATA must point at a scratch folder")
        return
    sys.path.append(os.path.join(os.environ["APPDATA"], "Blender Foundation", "Blender", "3.6", "scripts", "addons"))
    addon = load_addon()
    addon.register()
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
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    scene = bpy.context.scene
    scene.ssf_selected_race, scene.ssf_selected_subfolder = "Human", "Female"
    scene.ssf_selected_model = "vco:VCO_F"
    bpy.ops.scene_forge.import_model()
    top = next(o for o in bpy.data.objects if o.parent is None)
    arm = addon.utils.find_armature_in_hierarchy(top)
    scene.ssf_export_target = top.name
    with tempfile.TemporaryDirectory() as folder:
        off, worst = moved_arm(addon, arm, shifted(folder, "converted", "af_to_capture"))
        check("converted pose: arm joints at the rig's own places", off < 0.01, f"{off:.3f} cm")
        check("converted pose: the elbow does not slide", worst < 0.05, f"{worst:.3f} cm")
        off, worst = moved_arm(addon, arm, shifted(folder, "unmarked", "0.2.0"))
        check("the check catches the old slide", off > 0.5 and worst > 0.5, f"off {off:.2f}, slide {worst:.2f} cm")


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)

failed = results.count(False)
print(f"BEDARM {'PASS' if failed == 0 else 'FAIL'}: {len(results) - failed} passed, {failed} failed")
sys.stdout.flush()
os._exit(1 if failed else 0)
