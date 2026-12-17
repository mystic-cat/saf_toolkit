"""Headless Blender 3.6 test: one pivot for the whole set (2.5.58).

The FF session's question (12-18): does the grub's clip plus one role offset put it where Blender has
it, at the first and last frame of each part? Before 2.5.58 his End was pinned at the mouth on every
frame (its own Contact setting), so in game the grub stayed in her lap instead of going back to the
floor. Now the Start pivots at its last frame and the End at its first, where they meet the Loop.

Run on a copy of his xenogrub_nurse_1.blend (15:55 or later: Pivot at Contact Point on, Partner set):
    blender.exe -b --factory-startup <copy> --python tests/blender_setpivot.py
LOCALAPPDATA pointed at a scratch folder; clips are written into scratch.
"""
import importlib.util
import json
import math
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


def main():
    scratch = os.environ.get("LOCALAPPDATA", "")
    if "temp" not in scratch.lower():
        print("SKIP: LOCALAPPDATA must point at a scratch folder\nRESULT 0/0 passed"); sys.stdout.flush()
        os._exit(0)
    sc0 = bpy.context.scene
    if not bpy.data.filepath or "xenogrub_nurse_1_end_x" not in bpy.data.actions \
            or not getattr(sc0, "ssf_contact_pivot", True) is not None:
        print("SKIP: run on a copy of his xenogrub_nurse_1.blend\nRESULT 0/0 passed"); sys.stdout.flush()
        os._exit(0)
    spec = importlib.util.spec_from_file_location(
        "scene_forge", os.path.join(REPO, "__init__.py"), submodule_search_locations=[REPO])
    addon = importlib.util.module_from_spec(spec)
    sys.modules["scene_forge"] = addon
    spec.loader.exec_module(addon)
    addon.register()
    op, contact = addon.operators, addon.contact
    scene = bpy.context.scene
    addon.track_bl._on_load()
    if not scene.ssf_contact_pivot or scene.ssf_partner is None:
        print("SKIP: this copy has no Pivot at Contact Point with a Partner\nRESULT 0/0 passed"); sys.stdout.flush()
        os._exit(0)
    grub = bpy.data.objects["Xenogrub Rig"]
    her = bpy.data.objects["HumanFemale VCO"]
    gtop, htop = op.top_of(grub), op.top_of(her)
    end = bpy.data.actions["xenogrub_nurse_1_end_x"]
    check("his End is set to hold the mouth on every frame (the bug's cause)", op.contact_settings(scene, end)[0] == 'EVERY')
    hold_before = [(a.name, a.ssf_contact_hold, a.ssf_contact_frame) for a in bpy.data.actions]

    scene.ssf_export_target = op.top_of(her).name
    scene.ssf_set_name, scene.ssf_set_number = "xenogrub_nurse", 1
    out = os.path.join(scratch, "setpivot")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(os.path.join(out, "clips"))
    os.makedirs(os.path.join(out, "sources"))
    scene.ssf_custom_export_path = os.path.join(out, "clips")
    scene.ssf_source_folder = os.path.join(out, "sources")
    scene.ssf_set_part = 'WHOLE'
    scene.ssf_set_save_mode = 'COPY'
    r = bpy.ops.scene_forge.save_export_set()
    text = "\n".join(l.body for l in bpy.data.texts["Scene Forge sets"].lines)
    print("\n".join(l for l in text.splitlines() if "pivot" in l.lower())[:1500])
    check("Save/Export Set", r == {'FINISHED'})
    check("his Contact settings are not changed", [(a.name, a.ssf_contact_hold, a.ssf_contact_frame)
                                                   for a in bpy.data.actions] == hold_before)

    size = addon.utils.actor_size(gtop)
    offsets = {}
    for part in ("start", "loop", "end"):
        path = os.path.join(out, "clips", f"xenogrub_nurse_1_{part}_x.gltf")
        g = json.load(open(path, encoding="utf-8"))
        mark = g["asset"]["extras"]["ssf_pivot"]
        offsets[part] = mark["offset"]
        root = [i for i, n in enumerate(g["nodes"]) if n.get("name") == "Root"][0]
        tracks = contact._tracks(g, g["animations"][0], {})
        t0, t1 = contact.time_range(g)
        act = bpy.data.actions[f"xenogrub_nurse_1_{part}_x"]
        grub.animation_data.action = act
        f0, f1 = int(act.frame_range[0]), int(act.frame_range[1])
        off = mark["offset"]
        h = math.radians(off["heading"])
        for label, t, f in (("first", t0, f0), ("last", t1, f1)):
            c = contact.point_track(g, "C_Head", root, [t], tracks)[0]
            x, y = c[0] * size, c[1] * size
            game = (off["x"] + x * math.cos(h) - y * math.sin(h), off["y"] + x * math.sin(h) + y * math.cos(h),
                    off["z"] + c[2] * size)
            want = op.in_actor_frame(htop, op.bone_head_world(bpy.context, grub, "C_Head", f))
            gap = math.sqrt(sum((a - b) ** 2 for a, b in zip(game, want)))
            check(f"{part} {label} frame: clip + role offset puts the grub's head where Blender has it",
                  gap < 0.01, f"{gap * 100:.2f} cm (game {tuple(round(v, 3) for v in game)}, "
                              f"blender {tuple(round(v, 3) for v in want)})")
    check("one role offset for all three parts", offsets["start"] == offsets["loop"] == offsets["end"], offsets)
    check("the report says Start and End pivot where they meet the Loop, at the same point (no warning)",
          text.count("the same point as the Loop's") == 2 and "cm from the Loop's" not in text)
    check("the actors are back on what they showed", grub.animation_data.action.name == "xenogrub_nurse_1_end_x")


try:
    main()
except Exception:
    traceback.print_exc()
    check("no exception", False)
print(f"RESULT {sum(results)}/{len(results)} passed")
sys.stdout.flush()
os._exit(0 if results and all(results) else 1)
