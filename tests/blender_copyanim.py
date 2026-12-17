"""Headless Blender 3.6 test: Copy Animation From File (2.5.56).

His words (12-17): "a better way for me to use existing animations". He appended xenogrub_nurse_1's
actions and renamed them by hand and got the grub's End: in that file xenogrub_nurse_1_end keys the
grub's 46 bones and her End is xenogrub_nurse_1_end_f_vco. Animations are picked by the bones they key.

Run on a copy of his xenogrub_nurse_1.blend, with paths to two more copies after "--":
    blender.exe -b --factory-startup dst.blend --python tests/blender_copyanim.py -- <src grub copy> <pump src copy, all parts ticked> <pump dst copy>
LOCALAPPDATA pointed at a scratch folder.
"""
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import traceback

import bpy

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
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


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def bones(action):
    return {fc.data_path.split('"')[1] for fc in action.fcurves if fc.data_path.startswith('pose.bones["')}


def grub_part():
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if len(args) < 3 or "xenogrub_nurse_1_end_f_vco" not in bpy.data.actions:
        print("SKIP: run on a copy of his xenogrub_nurse_1.blend with three copies after --\nRESULT 0/0 passed")
        sys.stdout.flush()
        os._exit(0)
    src, pump_src, pump_dst = args[:3]
    src_hash = sha(src)
    addon = load_addon()
    addon.register()
    ca, tb = addon.copyanim_bl, addon.track_bl
    ctx, scene = bpy.context, bpy.context.scene
    tb._on_load()
    her = bpy.data.objects["HumanFemale VCO"]
    grub = bpy.data.objects["Xenogrub Rig"]
    top = her
    while top.parent is not None:
        top = top.parent
    scene.ssf_export_target = top.name
    grub_act = grub.animation_data.action.name
    own_before = {a.name: len(a.fcurves) for a in bpy.data.actions}

    sets = ca.read_file(src, her)
    print("offered:", [s["label"] for s in sets])
    s = next((x for x in sets if x["set"] == "xenogrub_nurse" and x["number"] == 1), None)
    check("the file offers xenogrub_nurse_1 for her", s is not None)
    picked = {p: e["action"] for p, e in s["parts"].items()}
    check("her parts: Start xenogrub_nurse_1_start, Loop xenogrub_nurse_1_loop, End xenogrub_nurse_1_end_f_vco",
          picked == {"start": "xenogrub_nurse_1_start", "loop": "xenogrub_nurse_1_loop", "end": "xenogrub_nurse_1_end_f_vco"},
          picked)
    check("the grub's End (xenogrub_nurse_1_end, 46 grub bones) is not offered",
          "xenogrub_nurse_1_end" not in json.dumps(sets).replace("xenogrub_nurse_1_end_f_vco", ""))
    check("the Loop brings the set's 4 suckle cue markers (kept on the grub's Loop in that file)",
          len(s["parts"]["loop"]["cues"]) == 4 and all("suckle" in n for n, _f in s["parts"]["loop"]["cues"]),
          s["parts"]["loop"]["cues"])
    check("nothing of that file is left linked", len(bpy.data.libraries) == 0, list(bpy.data.libraries))

    # Through the buttons: the file read (its file browser), then the set picked in the dialog.
    r = bpy.ops.scene_forge.copy_animation_from_file('EXEC_DEFAULT', filepath=src)
    check("the file button reads the file for the dialog", r == {'FINISHED'} and ca._found["sets"] == sets
          and len(bpy.data.libraries) == 0)
    r = bpy.ops.scene_forge.copy_animation_pick('EXEC_DEFAULT', source_set=str(sets.index(s)))
    check("refused with no Set typed", r == {'CANCELLED'} and "heatleech_nurse_1_start" not in bpy.data.actions)
    scene.ssf_set_name, scene.ssf_set_number = "heatleech_nurse", 1
    r = bpy.ops.scene_forge.copy_animation_pick('EXEC_DEFAULT', source_set=str(sets.index(s)))
    check("Copy Animation From File", r == {'FINISHED'})
    new = {p: bpy.data.actions.get(f"heatleech_nurse_1_{p}") for p in ("start", "loop", "end")}
    check("heatleech_nurse_1_start, _loop, _end are in the file", all(new.values()))
    src_counts = {"start": 192, "loop": 164, "end": 164}
    check("each is her animation (her bone counts 192, 164, 164)",
          {p: len(bones(a)) for p, a in new.items()} == src_counts, {p: len(bones(a)) for p, a in new.items()})
    check("the End fits her rig, not the grub's",
          addon.sets_bl.fits(new["end"], her) and not addon.sets_bl.fits(new["end"], grub))
    check("frame ranges kept (180, 80, 150)",
          [int(new[p].frame_range[1]) for p in ("start", "loop", "end")] == [180, 80, 150])
    check("the Start is on her rig", her.animation_data.action == new["start"])
    check("the grub's rig is left alone", grub.animation_data.action.name == grub_act)
    check("the file's own animations are untouched",
          all(bpy.data.actions[n] and len(bpy.data.actions[n].fcurves) == c for n, c in own_before.items()))
    check("the copies are kept on save (fake user)", all(a.use_fake_user for a in new.values()))
    check("the timeline runs the Start's frames", (scene.frame_start, scene.frame_end) == (1, 180))
    check("nothing of that file is left linked after the copy", len(bpy.data.libraries) == 0)

    bpy.ops.scene_forge.show_part(part="loop")
    marks = sorted((m.name, m.frame) for m in scene.timeline_markers if addon.cues.cue_id(m.name))
    check("Loop shown: her Loop with the 4 suckle cue markers on the timeline",
          her.animation_data.action == new["loop"] and len(marks) == 4, marks)
    bpy.ops.scene_forge.show_part(part="end")
    check("End shown: her End, no cue markers",
          her.animation_data.action == new["end"]
          and not [m for m in scene.timeline_markers if addon.cues.cue_id(m.name)])
    bpy.ops.scene_forge.show_part(part="start")

    # Again: refused without the tick; with it, the old ones are kept as ..._replaced.
    bpy.ops.scene_forge.copy_animation_from_file('EXEC_DEFAULT', filepath=src)
    r = bpy.ops.scene_forge.copy_animation_pick('EXEC_DEFAULT', source_set=str(sets.index(s)))
    check("copied again without 'Replace existing': refused, nothing changed",
          r == {'CANCELLED'} and "heatleech_nurse_1_start_replaced" not in bpy.data.actions)
    r = bpy.ops.scene_forge.copy_animation_pick('EXEC_DEFAULT', source_set=str(sets.index(s)), replace=True)
    check("with 'Replace existing': copied, the old ones kept as ..._replaced",
          r == {'FINISHED'} and all(f"heatleech_nurse_1_{p}_replaced" in bpy.data.actions for p in ("start", "loop", "end"))
          and her.animation_data.action.name == "heatleech_nurse_1_start")
    check("no .001 names left", not [a.name for a in bpy.data.actions if a.name.startswith("xenogrub_nurse_1") and "." in a.name])

    # The open file itself is refused.
    try:
        ca.read_file(bpy.data.filepath, her)
        check("the open file itself is refused", False)
    except ValueError:
        check("the open file itself is refused", True)
    check("the source file is unchanged", sha(src) == src_hash)

    # Part 2, in its own Blender: the pump set into another pump copy; the ticks and the Loop's cues carry.
    r = subprocess.run([bpy.app.binary_path, "-b", "--factory-startup", pump_dst, "--python", os.path.abspath(__file__),
                        "--", "pump", pump_src], capture_output=True, text=True, timeout=900)
    out = [l for l in r.stdout.splitlines() if l.startswith(("PASS", "FAIL", "pump"))]
    print("\n".join(out))
    for l in out:
        if l.startswith(("PASS", "FAIL")):
            results.append(l.startswith("PASS"))
    check("pump part ran", any(l.startswith("PASS") for l in out) and not any("Traceback" in l for l in r.stdout.splitlines()),
          r.stderr[-800:] if r.returncode else "")


def pump_part():
    pump_src = sys.argv[sys.argv.index("--") + 2]
    src_hash = sha(pump_src)
    addon = load_addon()
    addon.register()
    ca, tb = addon.copyanim_bl, addon.track_bl
    scene = bpy.context.scene
    tb._on_load()
    her = bpy.data.objects["HumanFemale VCO"]
    sd = scene.ssf_scene
    for st in sd.stages:
        st.follow_chest = False
    scene.ssf_set_name, scene.ssf_set_number = "pump_milk", 2
    sets = ca.read_file(pump_src, her)
    s = next(x for x in sets if x["set"] == "pump_milk" and x["number"] == 1)
    print("pump offered:", s["label"], "ticks", s["ticks"])
    check("pump: the Loop's cues come from that file's timeline (the Loop was shown there)",
          [n for n, _f in s["parts"]["loop"]["cues"]] == ["cue:milk_pump @loop", "cue:milk_pump @loop"], s["parts"]["loop"]["cues"])
    lines, problem = ca.copy_set(bpy.context, pump_src, s, her)
    print("pump", lines, problem)
    check("pump: copied as pump_milk_2_start, _loop, _end",
          not problem and all(f"pump_milk_2_{p}" in bpy.data.actions for p in ("start", "loop", "end")))
    check("pump: Hands follow chest ticked on Start, Loop and End as in that file",
          [st.follow_chest for st in sd.stages] == [True, True, True])
    bpy.ops.scene_forge.show_part(part="loop")
    marks = sorted((m.name, m.frame) for m in scene.timeline_markers if addon.cues.cue_id(m.name))
    check("pump: Loop shown, its two milk_pump cues", marks == [("cue:milk_pump @loop", 20), ("cue:milk_pump @loop", 40)], marks)
    bpy.ops.scene_forge.show_part(part="start")
    check("pump: Start shown, no cues", not [m for m in scene.timeline_markers if addon.cues.cue_id(m.name)])
    check("pump: the source file is unchanged", sha(pump_src) == src_hash)


try:
    if "--" in sys.argv and sys.argv[sys.argv.index("--") + 1:][:1] == ["pump"]:
        pump_part()
    else:
        grub_part()
except Exception:
    traceback.print_exc()
    check("no exception", False)
print(f"RESULT {sum(results)}/{len(results)} passed")
sys.stdout.flush()
os._exit(0 if results and all(results) else 1)
