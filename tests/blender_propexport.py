"""Headless Blender 3.6 test: Save/Export Set keeps each prop's bone per part (2.5.53).

His words (12-17), after Save/Export Set on pump_milk_1: the Loop's pumps came back on her
wrists, and the Start's entry named a rig "Root". The export renames the rig "Root" and gives its
animations temp names while each clip is written; the swap per part ran then, could not find his
rig by name, left the pumps where they were and kept that as the part's bone.

Run on a copy of his pump_milk_1.blend (never his file itself):
    blender.exe -b --factory-startup <copy> --python tests/blender_propexport.py
LOCALAPPDATA pointed at a scratch folder.
"""
import importlib.util
import json
import os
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


def main():
    scratch = os.environ.get("LOCALAPPDATA", "")
    if "temp" not in scratch.lower() and "scratch" not in scratch.lower():
        print("SKIP: LOCALAPPDATA must point at a scratch folder"); sys.stdout.flush()
        os._exit(0)
    if not bpy.data.filepath or "pump_milk_1_loop" not in bpy.data.actions \
            or "Prop pump" not in bpy.data.objects:
        print("SKIP: run on a copy of his pump_milk_1.blend\nRESULT 0/0 passed"); sys.stdout.flush()
        os._exit(0)
    raw = [bpy.data.objects[n].get("ssf_prop_parts", "") for n in ("Prop pump", "Prop pump2")]
    had_root = any('"rig":"Root"' in r or '"rig": "Root"' in r for r in raw)
    addon = load_addon()
    addon.register()
    pb, tb = addon.props_bl, addon.track_bl
    ctx, scene = bpy.context, bpy.context.scene
    her = bpy.data.objects["HumanFemale VCO"]
    pumps = {"R": bpy.data.objects["Prop pump"], "L": bpy.data.objects["Prop pump2"]}
    tb._on_load()

    def part(name):
        r = bpy.ops.scene_forge.show_part(part=name)
        ctx.view_layer.update()
        return r == {'FINISHED'}

    def attach(root, bone):
        scene.ssf_prop_pick, scene.ssf_prop_rig, scene.ssf_prop_bone, scene.ssf_prop_bone2 = root, her, bone, ""
        scene.ssf_prop_snap = False
        return bpy.ops.scene_forge.attach_prop() == {'FINISHED'}

    def bones(root):
        return {k: (v.get("rig"), v.get("bone")) for k, v in pb.parts_of(root).items()}

    want = {"R": {"start": "R_Wrist", "loop": "TF_Nipple_R", "end": "R_Wrist"},
            "L": {"start": "L_Wrist", "loop": "TF_Nipple_L", "end": "L_Wrist"}}

    # His 12:25 save: the Start's entry names "Root" (left by the 2.5.52 export). Loading repairs it.
    print("his save had a Root entry:", had_root)
    tb.sync(scene)
    check("an entry naming a missing rig ('Root') now names her rig",
          all(v[0] == her.name for p in pumps.values() for v in bones(p).values()), bones(pumps["R"]))

    # The parts as he wants them: Start and End in her hands, Loop on her nipples.
    for side, root in pumps.items():
        for p in ("start", "loop", "end"):
            part(p)
            attach(root, want[side][p])
    part("loop")
    before = {s: json.loads(pumps[s][pb.PARTS_KEY]) for s in pumps}
    check("set up: Start wrist, Loop nipple, End wrist",
          all({k: v[1] for k, v in bones(pumps[s]).items()} == want[s] for s in pumps),
          {s: bones(pumps[s]) for s in pumps})
    check("set up: the Loop shows them on her nipples",
          pumps["R"].parent_bone == "TF_Nipple_R" and pumps["L"].parent_bone == "TF_Nipple_L")
    world = {s: pumps[s].matrix_world.copy() for s in pumps}

    # Save/Export Set, a copy into the scratch folder.
    out = os.path.join(scratch, "propexport")
    os.makedirs(os.path.join(out, "clips"), exist_ok=True)
    os.makedirs(os.path.join(out, "sources"), exist_ok=True)
    scene.ssf_custom_export_path = os.path.join(out, "clips")
    scene.ssf_source_folder = os.path.join(out, "sources")
    scene.ssf_set_save_mode = 'COPY'
    r = bpy.ops.scene_forge.save_export_set()
    clips = sorted(f for f in os.listdir(os.path.join(out, "clips")) if f.endswith(".gltf"))
    check("Save/Export Set wrote Start, Loop and End", r == {'FINISHED'} and len(clips) == 3, clips)
    ctx.view_layer.update()
    after = {s: json.loads(pumps[s][pb.PARTS_KEY]) for s in pumps}
    check("after the export every part keeps its bone and offset (nothing rewritten)", after == before,
          {s: bones(pumps[s]) for s in pumps})
    check("after the export no entry names 'Root'",
          all(v[0] == her.name for p in pumps.values() for v in bones(p).values()))
    check("after the export the Loop still shows them on her nipples",
          pumps["R"].parent_bone == "TF_Nipple_R" and pumps["L"].parent_bone == "TF_Nipple_L")
    moved = max((pumps[s].matrix_world.translation - world[s].translation).length for s in pumps)
    check("after the export the pumps are where they were", moved < 1e-5, f"{moved * 1000:.3f} mm")
    check("the hold is released after the export", not pb.held())

    # The scene writer gives each node its part's bone.
    for p in ("start", "loop", "end"):
        part(p)
        got = {s: pumps[s].parent_bone for s in pumps}
        check(f"{p.capitalize()} shows its own bones", got == {s: want[s][p] for s in pumps}, got)
    part("loop")
    entries = pb.part_entries(pumps["R"], [("human", "Human")])
    nodes = {p: e[1].get("attachmentNode") for p, (e) in entries.items()}
    check("scene nodes: in R_Wrist, loop TF_Nipple_R, out R_Wrist",
          nodes == {"start": "R_Wrist", "loop": "TF_Nipple_R", "end": "R_Wrist"}, nodes)

    # A stale name written by hand (or by 2.5.52) is used for the scene and repaired by the swap.
    d = pb.parts_of(pumps["L"])
    d["start"]["rig"] = "Root"
    pumps["L"][pb.PARTS_KEY] = json.dumps(d)
    entries = pb.part_entries(pumps["L"], [("human", "Human")])
    check("an entry naming 'Root' still writes its bone to the scene",
          entries.get("start", (None, {}))[1].get("attachmentNode") == "L_Wrist", entries.get("start"))
    part("start")
    check("an entry naming 'Root' still places the prop on its bone", pumps["L"].parent_bone == "L_Wrist")
    check("the swap repairs it", pb.parts_of(pumps["L"])["start"]["rig"] == her.name)

    # While held, the swap does nothing and remembers nothing.
    part("loop")
    with pb.parts_held():
        her.animation_data.action = bpy.data.actions["pump_milk_1_start"]
        tb.sync(scene)
        ctx.view_layer.update()
        held_bone = pumps["R"].parent_bone
    check("held: switching the animation leaves the prop alone", held_bone == "TF_Nipple_R", held_bone)
    tb.sync(scene)
    ctx.view_layer.update()
    check("released: the next swap puts it on the Start's bone", pumps["R"].parent_bone == "R_Wrist")
    check("released: the Loop's entry is still the nipple",
          pb.parts_of(pumps["R"])["loop"]["bone"] == "TF_Nipple_R")


try:
    main()
except Exception:
    traceback.print_exc()
    check("no exception", False)
print(f"RESULT {sum(results)}/{len(results)} passed")
sys.stdout.flush()
os._exit(0 if results and all(results) else 1)
