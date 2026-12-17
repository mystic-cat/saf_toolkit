"""Headless Blender 3.6 test: Save/Export Set gives every part of an actor the same joints (2.5.58).

His xenogrub nurse game run (12-18): her Loop clip had 200 joints and Start and End 198. The Loop's
Bone Track link on TF_Nipple_L (the grub's mouth) keeps that bone and TF_Breast_Lower_L in the Loop
only (2.5.46). OSF blends from the pose on screen only between clips with the same joints, so she
popped up between Start and Loop. Now every part keeps them, and a set whose parts still differ
is warned about.

Run on a copy of his xenogrub_nurse_1.blend:
    blender.exe -b --factory-startup <copy> --python tests/blender_samejoints.py
LOCALAPPDATA pointed at a scratch folder; clips are written into scratch.
"""
import importlib.util
import json
import os
import shutil
import sys
import traceback

import bpy

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + ((": " + str(detail)) if detail != "" else ""))
    sys.stdout.flush()


def joints(path):
    return {n.get("name", "") for n in json.load(open(path, encoding="utf-8")).get("nodes", [])}


def main():
    scratch = os.environ.get("LOCALAPPDATA", "")
    if "temp" not in scratch.lower():
        print("SKIP: LOCALAPPDATA must point at a scratch folder\nRESULT 0/0 passed"); sys.stdout.flush()
        os._exit(0)
    if not bpy.data.filepath or "xenogrub_nurse_1_loop" not in bpy.data.actions:
        print("SKIP: run on a copy of his xenogrub_nurse_1.blend\nRESULT 0/0 passed"); sys.stdout.flush()
        os._exit(0)
    spec = importlib.util.spec_from_file_location(
        "scene_forge", os.path.join(REPO, "__init__.py"), submodule_search_locations=[REPO])
    addon = importlib.util.module_from_spec(spec)
    sys.modules["scene_forge"] = addon
    spec.loader.exec_module(addon)
    addon.register()
    sets_bl = addon.sets_bl
    scene = bpy.context.scene
    addon.track_bl._on_load()
    her = bpy.data.objects["HumanFemale VCO"]
    top = her
    while top.parent is not None:
        top = top.parent
    scene.ssf_export_target = top.name
    scene.ssf_set_name, scene.ssf_set_number = "xenogrub_nurse", 1
    scene.ssf_clip_keep_physics = False
    out = os.path.join(scratch, "samejoints")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(os.path.join(out, "clips"))
    os.makedirs(os.path.join(out, "sources"))
    scene.ssf_custom_export_path = os.path.join(out, "clips")
    scene.ssf_source_folder = os.path.join(out, "sources")
    scene.ssf_set_part = 'WHOLE'
    scene.ssf_set_save_mode = 'COPY'

    plan, _p = sets_bl.set_actions(scene, "xenogrub_nurse", 1)
    held = sets_bl.same_joints(scene, plan)
    print("held by actor:", held)
    check("her set keeps TF_Nipple_L and TF_Breast_Lower_L in every part (the Loop's link)",
          held.get(top.name) == {"TF_Nipple_L", "TF_Breast_Lower_L"}, held)

    r = bpy.ops.scene_forge.save_export_set()
    text = "\n".join(l.body for l in bpy.data.texts["Scene Forge sets"].lines)
    print(text[-1500:])
    clips = os.path.join(out, "clips")
    files = sorted(f for f in os.listdir(clips) if f.endswith(".gltf"))
    print("written:", files)
    check("Save/Export Set wrote six clips", r == {'FINISHED'} and len(files) == 6, files)
    hers = {p: joints(os.path.join(clips, f"xenogrub_nurse_1_{p}_f_vco.gltf")) for p in ("start", "loop", "end")}
    grub = {p: joints(os.path.join(clips, f"xenogrub_nurse_1_{p}_x.gltf")) for p in ("start", "loop", "end")}
    print("her joints:", {p: len(j) for p, j in hers.items()}, "grub joints:", {p: len(j) for p, j in grub.items()})
    check("her Start, Loop and End have the same joints", hers["start"] == hers["loop"] == hers["end"],
          {p: len(j) for p, j in hers.items()})
    check("TF_Nipple_L and TF_Breast_Lower_L are in all three", all({"TF_Nipple_L", "TF_Breast_Lower_L"} <= j for j in hers.values()))
    check("no other physics bone is in them (TF_Nipple_R, TF_Breast_Lower_R out)",
          not any(b in j for j in hers.values() for b in ("TF_Nipple_R", "TF_Breast_Lower_R")))
    check("the grub's parts have the same joints too", grub["start"] == grub["loop"] == grub["end"])
    check("no joint warning for this set", "do not have the same joints" not in text)
    check("the note says what every part keeps", "every part keeps TF_Breast_Lower_L, TF_Nipple_L" in text)
    check("the links are put back on the part shown", her.animation_data.action.name in bpy.data.actions)

    # The warning itself, on two clips that differ.
    a, b = os.path.join(clips, "xenogrub_nurse_1_start_f_vco.gltf"), os.path.join(clips, "xenogrub_nurse_1_loop_f_vco.gltf")
    g = json.load(open(b, encoding="utf-8"))
    g["nodes"].append({"name": "TF_Extra"})
    odd = os.path.join(out, "odd_loop.gltf")
    json.dump(g, open(odd, "w", encoding="utf-8"))
    w = sets_bl.joint_layout_warnings({"Her": [("start", a), ("loop", odd)]})
    print(w)
    check("parts with different joints are warned about, naming the extra joint",
          len(w) == 1 and "TF_Extra" in w[0] and "Loop" in w[0])
    check("parts with the same joints are not", sets_bl.joint_layout_warnings({"Her": [("start", a), ("loop", b)]}) == [])


try:
    main()
except Exception:
    traceback.print_exc()
    check("no exception", False)
print(f"RESULT {sum(results)}/{len(results)} passed")
sys.stdout.flush()
os._exit(0 if results and all(results) else 1)
