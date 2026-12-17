"""Headless Blender 3.6 test: Start / Loop / End switch every actor at once (2.5.48).

His words (12-17): "add me a way to swap all of the dopesheets at once. Some way I can swap to
animating on the 'start' animation so it flips the actors and timelines to the correct one."

Run on a copy of his file (never his file itself):
    blender.exe -b --factory-startup <copy of xenogrub_nurse_1.blend> --python tests/blender_showpart.py
His set xenogrub_nurse_1 has a Start (both actors) and a Loop (both actors), no End yet.
LOCALAPPDATA pointed at a scratch folder.
"""
import importlib.util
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


def keys(act):
    return [(fc.data_path, fc.array_index, tuple(tuple(k.co) for k in fc.keyframe_points)) for fc in act.fcurves]


def main():
    scratch = os.environ.get("LOCALAPPDATA", "")
    if "temp" not in scratch.lower() and "scratch" not in scratch.lower():
        print("SKIP: LOCALAPPDATA must point at a scratch folder"); sys.stdout.flush()
        os._exit(0)
    if not bpy.data.filepath:
        print("SKIP: run on a copy of his file\nRESULT 0/0 passed"); sys.stdout.flush()
        os._exit(0)
    addon = load_addon()
    addon.register()
    ctx, scene = bpy.context, bpy.context.scene
    her, grub = bpy.data.objects["HumanFemale VCO"], bpy.data.objects["Xenogrub Rig"]
    tr = addon.track_bl
    scene.ssf_set_name = ""             # the set comes from the Target's animation
    scene.ssf_export_target = "HumanFemale VCO" if "HumanFemale VCO" in scene.objects and \
        scene.objects["HumanFemale VCO"].parent is None else addon.sets_bl.scene_actors(scene)[0][0].name
    before = {a.name: keys(a) for a in bpy.data.actions}

    r = bpy.ops.scene_forge.show_part(part='start')
    check("Start: both actors on their Start", r == {'FINISHED'}
          and her.animation_data.action.name == "xenogrub_nurse_1_start"
          and grub.animation_data.action.name == "xenogrub_nurse_1_start_x",
          (her.animation_data.action.name, grub.animation_data.action.name))
    check("Start: the timeline is Start's frames, on its first frame",
          (scene.frame_start, scene.frame_end, scene.frame_current) == (1, 180, 1),
          (scene.frame_start, scene.frame_end, scene.frame_current))
    check("Start: the export Part is Start", scene.ssf_set_part == 'START')
    check("Start: the Loop's Bone Track links are off", all(c.influence == 0.0 for _r, _p, c in tr.links(scene)),
          [c.influence for _r, _p, c in tr.links(scene)])
    check("the buttons show Start as the part on", addon.sets_bl.shown_part(scene) == "start")

    r = bpy.ops.scene_forge.show_part(part='loop')
    check("Loop: both actors on their Loop", r == {'FINISHED'}
          and her.animation_data.action.name == "xenogrub_nurse_1_loop"
          and grub.animation_data.action.name == "xenogrub_nurse_1_loop_x")
    lo, hi = (int(round(v)) for v in bpy.data.actions["xenogrub_nurse_1_loop"].frame_range)
    check("Loop: the timeline is the Loop's frames", (scene.frame_start, scene.frame_end) == (lo, hi),
          (scene.frame_start, scene.frame_end))
    check("Loop: its links are on again", all(c.influence == 1.0 for _r, _p, c in tr.links(scene)))

    has_end = any(a.name.startswith("xenogrub_nurse_1_end") for a in bpy.data.actions)
    r = bpy.ops.scene_forge.show_part(part='end')
    if has_end:
        check("End: both actors on their End", r == {'FINISHED'})
    else:
        check("End with no End animation yet: refused, nothing changed", r == {'CANCELLED'}
              and her.animation_data.action.name == "xenogrub_nurse_1_loop" and (scene.frame_start, scene.frame_end) == (lo, hi))
    check("no animation's keys changed", all(keys(a) == before[a.name] for a in bpy.data.actions if a.name in before))

    # 2.5.49 (review): with no shields, switching parts and saving keeps every part.
    for a in bpy.data.actions:
        a.use_fake_user = False
    bpy.ops.scene_forge.show_part(part='start')
    bpy.ops.scene_forge.show_part(part='loop')
    set_names = sorted(a.name for a in bpy.data.actions if a.name.startswith("xenogrub_nurse_1_"))
    check("every animation of the set has its shield after a switch",
          all(bpy.data.actions[n].use_fake_user for n in set_names), set_names)
    path = os.path.join(os.environ["LOCALAPPDATA"], "showpart_again.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
    bpy.ops.wm.open_mainfile(filepath=path)
    again = sorted(a.name for a in bpy.data.actions if a.name.startswith("xenogrub_nurse_1_"))
    check("switched, saved, reopened: every part still there", again == set_names, again)
    scene = bpy.context.scene
    her = bpy.data.objects["HumanFemale VCO"]

    # His typed Set name wins over the Target's animation; a set with nothing in the file refuses.
    scene.ssf_set_name = "no_such_set"
    r = bpy.ops.scene_forge.show_part(part='start')
    check("a Set name with no animations here: refused, nothing changed",
          r == {'CANCELLED'} and her.animation_data.action.name == "xenogrub_nurse_1_loop")
    scene.ssf_set_name = ""


try:
    main()
except Exception:
    traceback.print_exc()
    check("no exception", False)
print(f"RESULT {sum(results)}/{len(results)} passed")
sys.stdout.flush()
os._exit(0 if results and all(results) else 1)
