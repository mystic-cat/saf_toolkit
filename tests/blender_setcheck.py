"""Headless Blender 3.6 test: Save/Export Set from an IK rig writes clips that pass check_clips.
Needs VCO and Starfield Geometry Bridge on this machine; skips with a note if either is missing.
Run with LOCALAPPDATA pointed at a scratch folder:
  "C:\\Program Files\\Blender Foundation\\Blender 3.6\\blender.exe" -b --factory-startup
      --python tests/blender_setcheck.py
The rig is set up as in his seed_drain_1.blend (2.5.26 report): a VCO Female with IK Legs
and Arms on, three animations of a set plus an unrelated one, and the rig object itself
keyed with its own rest turn ('Object Transforms', as Insert Keyframe in Object Mode does),
Start keying its scale too. Checks: every clip passes tools/check_clips.py with one
animation, no root rotation and no IK bone; no SSF_TMP name is left in the file or the clip
and the file's animations keep their names; a rig object that really turns is refused, the
message says FAILED plainly, the clip from before is kept and no stray file is left.
Prints one PASS/FAIL line per check and exits 1 on any failure.
"""
import importlib.util
import json
import math
import os
import shutil
import sys
import tempfile
import traceback

import addon_utils
import bpy
from mathutils import Quaternion, Vector

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail != "" else ""))


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "scene_forge", os.path.join(REPO, "__init__.py"), submodule_search_locations=[REPO])
    module = importlib.util.module_from_spec(spec)
    sys.modules["scene_forge"] = module
    spec.loader.exec_module(module)
    return module


def key_object(obj, frames, scale=False):
    """Keys on the rig object itself, holding its rest (what Insert Keyframe in Object Mode makes)."""
    for f in frames:
        obj.keyframe_insert("location", frame=f, group="Object Transforms")
        obj.keyframe_insert("rotation_quaternion", frame=f, group="Object Transforms")
        if scale:
            obj.keyframe_insert("scale", frame=f, group="Object Transforms")


def make_part(arm, top, ik, name, frames, lift, scale=False):
    """An animation moving the IK handles and COM (the bake on export has work to do)."""
    act = bpy.data.actions.new(name)
    arm.animation_data_create()
    arm.animation_data.action = act
    pb = arm.pose.bones
    hand = pb[ik.target_name(ik.LIMBS[3])]
    foot = pb[ik.target_name(ik.LIMBS[0])]
    for i, f in enumerate(frames):
        pb["COM"].location = Vector((0, 0, -lift * i))
        hand.location = Vector((0, lift * i, 0))
        foot.location = Vector((lift * i * 0.5, 0, 0))
        for b in (pb["COM"], hand, foot):
            b.keyframe_insert("location", frame=f, group=b.name)
            b.keyframe_insert("rotation_quaternion", frame=f, group=b.name)
    key_object(top, frames, scale)
    for b in (pb["COM"], hand, foot):
        b.location = Vector()
    return act


def clip_facts(path):
    with open(path, "r", encoding="utf-8") as fh:
        g = json.load(fh)
    root = g["nodes"][g["scenes"][0]["nodes"][0]]
    return {"animations": [a["name"] for a in g["animations"]], "root_rotation": root.get("rotation"),
            "ik_nodes": [n["name"] for n in g["nodes"] if n.get("name", "").startswith("SSF_IK")],
            "temp_names": [n for n in json.dumps(g)[:200000].split('"') if n.startswith("SSF_TMP")][:3],
            "mb": round(os.path.getsize(path) / 1e6, 2)}


def main():
    scratch = os.environ.get("LOCALAPPDATA", "")
    if "Temp" not in scratch and "tmp" not in scratch.lower():
        print("SKIP: LOCALAPPDATA must point at a scratch folder (folders.json is written there)")
        return
    sys.path.append(os.path.join(os.environ["APPDATA"], "Blender Foundation", "Blender", "3.6", "scripts", "addons"))
    sys.path.insert(0, REPO)
    addon = load_addon()
    addon.register()
    ik = addon.ikrig
    sys.path.insert(0, os.path.join(REPO, "tools"))
    import check_clips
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
    scene.render.fps = 60
    scene.ssf_selected_race = "Human"
    scene.ssf_selected_subfolder = "Female"
    scene.ssf_selected_model = "vco:VCO_F"
    before = set(bpy.data.objects)
    bpy.ops.scene_forge.import_model()
    top = next(o for o in bpy.data.objects if o not in before and o.parent is None)
    arm = addon.utils.find_armature_in_hierarchy(top)
    top.rotation_mode = 'QUATERNION'
    scene.ssf_export_target = top.name
    ctx.view_layer.objects.active = arm
    r = bpy.ops.scene_forge.ik_add()
    check("IK Legs and Arms on", r == {'FINISHED'} and ik.has_controls(arm))
    bpy.ops.object.mode_set(mode='OBJECT')
    idle = make_part(arm, top, ik, "idle_loop_f", (1, 30), 0.0)
    parts = {"start": make_part(arm, top, ik, "seed_drain_1_start", (1, 30, 60), 0.05, scale=True),
             "end": make_part(arm, top, ik, "seed_drain_1_end", (1, 60), 0.04),
             "loop": make_part(arm, top, ik, "seed_drain_1_loop", (1, 35, 70), 0.03)}
    for a in bpy.data.actions:
        a.use_fake_user = True
    arm.animation_data.action = parts["loop"]
    names_before = sorted(a.name for a in bpy.data.actions)
    tmp = tempfile.mkdtemp(prefix="ssf_setcheck_")
    clips = os.path.join(tmp, "clips")
    os.makedirs(clips)
    scene.ssf_custom_export_path = clips
    scene.ssf_source_folder = os.path.join(tmp, "src")
    scene.ssf_set_name = "seed_drain"
    scene.ssf_set_number = 1
    try:
        r = bpy.ops.scene_forge.save_export_set()
        msg = bpy.data.texts["Scene Forge sets"].as_string().strip().splitlines()[0]
        files = sorted(f for f in os.listdir(clips) if f.endswith(".gltf"))
        check("Save/Export Set writes Start, Loop and End", r == {'FINISHED'} and len(files) == 3, (files, msg[:300]))
        check("the message says each clip passed the clip check", "each passed the clip check" in msg
              and "FAILED" not in msg, msg[:300])

        class Out:
            text = ""

            def write(self, s):
                Out.text += s
        checked, failed = check_clips.check([clips], out=Out())
        check("tools/check_clips.py passes all three", checked == 3 and failed == 0, Out.text.strip())
        facts = {f: clip_facts(os.path.join(clips, f)) for f in files}
        for f, x in facts.items():
            part = f.split("_")[3]
            check(f"{f}: one animation (its own), no root rotation, no IK bone, no SSF_TMP name",
                  x["animations"] == [f"seed_drain_1_{part}"] and x["root_rotation"] is None
                  and not x["ik_nodes"] and not x["temp_names"], x)
        check("the file's animations keep their names, no SSF_TMP left",
              sorted(a.name for a in bpy.data.actions) == names_before, sorted(a.name for a in bpy.data.actions))
        check("the IK is still on and Loop is still on the rig",
              ik.has_controls(arm) and arm.animation_data.action == parts["loop"])

        # A rig object that really turns: refused plainly, the clip from before kept.
        loop_path = os.path.join(clips, "seed_drain_1_loop_f_vco.gltf")
        good = open(loop_path, "rb").read()
        fc = next(c for c in parts["loop"].fcurves if c.data_path == "rotation_quaternion" and c.array_index == 3)
        fc.keyframe_points[1].co.y = 0.3
        fc.update()
        try:
            r = bpy.ops.scene_forge.save_export_set()
        except RuntimeError as err:   # reported as an ERROR (a pop-up in the window)
            r = str(err)
        msg = bpy.data.texts["Scene Forge sets"].as_string().strip().split("\n\n")[-1]
        check("it is reported as an error, not a passing note", "Error: 1 OF 3" in str(r), str(r)[:120])
        check("a rig object keyed to turn: the message says 1 OF 3 CLIP(S) FAILED and why",
              msg.startswith("1 OF 3 CLIP(S) FAILED") and "seed_drain_1_loop_f_vco" in msg
              and "Object Transforms" in msg, msg[:400])
        check("the Loop clip from before is kept, byte for byte; Start and End written; no stray file",
              open(loop_path, "rb").read() == good
              and sorted(os.listdir(clips)) == [f for f in sorted(os.listdir(clips)) if f.endswith((".gltf", ".json"))]
              and len([f for f in os.listdir(clips) if f.endswith(".gltf")]) == 3, sorted(os.listdir(clips)))
        check("tools/check_clips.py still passes the folder", check_clips.check([clips], out=Out())[1] == 0)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)
passed = sum(results)
print(f"SETCHECK {'PASS' if results and all(results) else 'FAIL'}: {passed} passed, {len(results) - passed} failed")
sys.stdout.flush()
os._exit(0 if results and all(results) else 1)
