"""Headless Blender 3.6 test: each part keeps its own cue markers (2.5.54).

His words (12-17): "The cues should only be in the loop. I don't know why it's showing on start or
end." His 13:18 Save/Export Set ran with the End shown; the timeline's cue markers (the Loop's two
milk_pump beats) were written as the End clip's cues, and Write Scene to Pack put them on the End node.

Run on a copy of his pump_milk_1.blend (13:25 or later; never his file itself):
    blender.exe -b --factory-startup <copy> --python tests/blender_cueparts.py
LOCALAPPDATA pointed at a scratch folder.
"""
import importlib.util
import json
import os
import shutil
import sys
import traceback

import bpy

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACK = r"D:\Dev\Starfield\mods\fertility-framework-animations\OSF\FFA\ffa.osf.json"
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
    if "temp" not in scratch.lower() and "scratch" not in scratch.lower():
        print("SKIP: LOCALAPPDATA must point at a scratch folder"); sys.stdout.flush()
        os._exit(0)
    sc0 = bpy.context.scene
    if not bpy.data.filepath or "pump_milk_1_end" not in bpy.data.actions or "ssf_cue_owner" in sc0 \
            or not any("milk_pump" in m.name for m in sc0.timeline_markers):
        print("SKIP: run on a copy of his pump_milk_1.blend from 13:25 (markers on the timeline, from before 2.5.54)"
              "\nRESULT 0/0 passed"); sys.stdout.flush()
        os._exit(0)
    her = bpy.data.objects["HumanFemale VCO"]
    before = [(m.name, m.frame) for m in sc0.timeline_markers if m.name.startswith("cue:")]
    shown_before = her.animation_data.action.name
    print("his file: shows", shown_before, "cue markers", before)
    addon = load_addon()
    addon.register()
    tb, cb = addon.track_bl, addon.cues_bl
    ctx, scene = bpy.context, bpy.context.scene
    tb._on_load()
    tb.sync(scene)

    def markers():
        return sorted((m.name, m.frame) for m in scene.timeline_markers if m.name.startswith("cue:"))

    def part(name):
        bpy.ops.scene_forge.show_part(part=name)
        ctx.view_layer.update()
        return markers()

    loop_cues = sorted(before)
    check("his file showed the End with the Loop's every-loop markers on the timeline",
          shown_before == "pump_milk_1_end" and len(before) == 2)
    check("opened in 2.5.54: the End shows no cue markers", markers() == [], markers())
    check("the every-loop markers went to the Loop animation",
          sorted(tuple(x) for x in json.loads(bpy.data.actions["pump_milk_1_loop"].get(cb.KEPT_KEY, "[]"))) == loop_cues)
    check("Loop shows its two cues", part("loop") == loop_cues)
    check("Start shows none", part("start") == [])
    check("End shows none", part("end") == [])
    check("Loop again: its two cues", part("loop") == loop_cues)

    # His file recorded the Loop's cues for the End clip too: dropped, so a write before any export is right.
    last0 = json.loads(scene.get("ssf_last_cues", "{}"))
    check("the End clip's copied record of the Loop's cues is dropped on opening",
          last0.get("pump_milk_1_end_f_vco.gltf") == [] and len(last0.get("pump_milk_1_loop_f_vco.gltf", [])) == 2, last0)
    out0 = os.path.join(scratch, "cueparts0", "OSF", "FFA")
    shutil.rmtree(os.path.join(scratch, "cueparts0"), ignore_errors=True)
    os.makedirs(out0)
    shutil.copy2(PACK, os.path.join(out0, "ffa.osf.json"))
    scene.ssf_scene.pack_path = os.path.join(out0, "ffa.osf.json")
    bpy.ops.scene_forge.scene_write('EXEC_DEFAULT')
    d0 = json.load(open(os.path.join(out0, "ffa.osf.json"), encoding="utf-8"))
    s0 = next(s for s in d0["scenes"] if s["id"] == "ffa.pump.milk.01")
    c0 = {n["id"]: n.get("cue") for n in s0["nodes"]}
    check("written before any export: cues on the loop node only",
          bool(c0.get("loop")) and not c0.get("in") and not c0.get("out"), c0)

    # A cue added in the Start stays the Start's.
    part("start")
    scene.timeline_markers.new("cue:sif.seed", frame=10)
    check("added in the Start: Loop still shows only its two", part("loop") == loop_cues)
    check("back to the Start: the added cue is there", part("start") == [("cue:sif.seed", 10)])
    for m in [m for m in scene.timeline_markers if m.name == "cue:sif.seed"]:
        scene.timeline_markers.remove(m)

    # The Action editor (no button): the timeline follows too.
    her.animation_data.action = bpy.data.actions["pump_milk_1_loop"]
    tb.sync(scene)
    check("switched in the Action editor to the Loop: its cues", markers() == loop_cues)
    her.animation_data.action = bpy.data.actions["pump_milk_1_end"]
    tb.sync(scene)
    check("switched to the End: none", markers() == [])

    # Save/Export Set with the End shown (as he did at 13:18), into scratch.
    out = os.path.join(scratch, "cueparts")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(os.path.join(out, "clips"))
    os.makedirs(os.path.join(out, "sources"))
    scene.ssf_custom_export_path = os.path.join(out, "clips")
    scene.ssf_source_folder = os.path.join(out, "sources")
    scene.ssf_set_save_mode = 'COPY'
    r = bpy.ops.scene_forge.save_export_set()
    last = json.loads(scene.get("ssf_last_cues", "{}"))
    print("recorded:", last)
    check("Save/Export Set wrote three clips", r == {'FINISHED'} and
          len([f for f in os.listdir(os.path.join(out, "clips")) if f.endswith(".gltf")]) == 3)
    check("recorded: the Loop clip has its two cues", len(last.get("pump_milk_1_loop_f_vco.gltf", [])) == 2)
    check("recorded: the End clip has none (the stale copy of the Loop's is gone)",
          last.get("pump_milk_1_end_f_vco.gltf") == [])
    check("recorded: the Start clip has none", last.get("pump_milk_1_start_f_vco.gltf", []) == [])
    check("after the export the End still shows none", markers() == [])

    # Write Scene to Pack into a scratch copy of the pack: cues only on the loop node.
    pdir = os.path.join(out, "OSF", "FFA")
    os.makedirs(pdir)
    pack = os.path.join(pdir, "ffa.osf.json")
    shutil.copy2(PACK, pack)
    scene.ssf_scene.pack_path = pack
    bpy.ops.scene_forge.scene_write('EXEC_DEFAULT')
    data = json.load(open(pack, encoding="utf-8"))
    sc = next(s for s in data["scenes"] if s["id"] == "ffa.pump.milk.01")
    cue_by_node = {n["id"]: n.get("cue") for n in sc["nodes"]}
    print("cues by node:", cue_by_node)
    check("the written scene has cues on the loop node only",
          bool(cue_by_node.get("loop")) and not cue_by_node.get("in") and not cue_by_node.get("out"), cue_by_node)


try:
    main()
except Exception:
    traceback.print_exc()
    check("no exception", False)
print(f"RESULT {sum(results)}/{len(results)} passed")
sys.stdout.flush()
os._exit(0 if results and all(results) else 1)
