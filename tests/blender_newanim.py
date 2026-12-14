"""Headless Blender 3.6 test for New Animation (gamepose_bl.SSF_OT_NewAnimation), 2.5.18.

Imports the human template, loads a recorded take onto it with cue markers on the timeline, then
starts a new animation and checks: a fresh action on the rig named as typed, the take's action kept
(fake user) with its cue markers stored on it, the take state and cue markers cleared, other markers
kept, the frame range reset, the start pose keyed on frame 1 (current, rest or a game pose), the
name put in Export Clip's File Name, and everything still there after save and reopen.

Run with LOCALAPPDATA pointing at a scratch folder (the remembered folders file is written there):
  "C:\\Program Files\\Blender Foundation\\Blender 3.6\\blender.exe" -b --factory-startup
      --python tests/blender_newanim.py
"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import traceback

import bpy

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(REPO, "tests", "data")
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


def keyed_frames(action):
    return sorted({k.co[0] for fc in action.fcurves for k in fc.keyframe_points})


def keyed_bones(action):
    return {fc.data_path.split('"')[1] for fc in action.fcurves if fc.data_path.startswith("pose.bones")}


def main():
    scratch = os.environ.get("LOCALAPPDATA", "")
    if "Temp" not in scratch and "tmp" not in scratch.lower():
        print("SKIP: LOCALAPPDATA must point at a scratch folder (folders.json is written there)")
        return
    addon = load_addon()
    addon.register()
    gpb = addon.gamepose_bl
    check("operator registered", hasattr(bpy.ops.scene_forge, "new_animation"))

    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    scene = bpy.context.scene
    scene.ssf_selected_race = "Human"
    scene.ssf_selected_subfolder = "Female"
    scene.ssf_selected_model = "SFF Body.gltf"
    before = set(bpy.data.objects)
    bpy.ops.scene_forge.import_model()
    top = [o for o in bpy.data.objects if o not in before and o.parent is None][0]
    arm = addon.utils.find_armature_in_hierarchy(top)
    scene.ssf_export_target = top.name

    # A take on the rig, with cue markers and one plain marker.
    r = bpy.ops.scene_forge.load_game_pose('EXEC_DEFAULT', filepath=os.path.join(DATA, "real_idle_take_f.json"))
    take = arm.animation_data.action
    check("take loaded and playing", r == {'FINISHED'} and take is not None and gpb.take_action(arm) == take)
    scene.timeline_markers.new("sif.seed=0.5", frame=20)
    scene.timeline_markers.new("cue:my.event", frame=30)
    scene.timeline_markers.new("camera note", frame=10)

    tmp = tempfile.mkdtemp(prefix="ssf_newanim_")
    try:
        # 1. From the current pose.
        r = bpy.ops.scene_forge.new_animation('EXEC_DEFAULT', name="seed drain 1 start", start='CURRENT', frames=90)
        new = arm.animation_data.action
        check("a fresh action on the rig, named as typed (file-safe)", r == {'FINISHED'} and new is not take
              and new.name == "seed_drain_1_start", new.name if new else None)
        check("the take's action is kept, not deleted", take.name in bpy.data.actions and take.use_fake_user)
        check("the new action is kept too (fake user)", new.use_fake_user)
        check("take state cleared: no Take box", gpb.take_action(arm) is None and "ssf_take_action" not in arm
              and "ssf_game_pose" not in arm)
        names = [m.name for m in scene.timeline_markers]
        check("cue markers cleared, other markers kept", names == ["camera note"], names)
        kept = json.loads(take.get(gpb.CUES_KEPT_KEY, "[]"))
        check("the old action holds its cue markers", sorted(kept) == [["cue:my.event", 30], ["sif.seed=0.5", 20]], kept)
        check("frame range reset", (scene.frame_start, scene.frame_end, scene.frame_current) == (1, 90, 1))
        check("start pose keyed on frame 1, every bone", keyed_frames(new) == [1.0]
              and keyed_bones(new) == {b.name for b in arm.pose.bones}, (keyed_frames(new), len(keyed_bones(new))))
        check("the name goes to Export Clip's File Name", scene.ssf_export_filename == "seed_drain_1_start")

        # 2. From the rest pose.
        arm.pose.bones[0].location = (0.1, 0.2, 0.3)
        r = bpy.ops.scene_forge.new_animation('EXEC_DEFAULT', name="rest_try", start='REST', frames=40)
        moved = max(max(abs(v) for v in pb.location) for pb in arm.pose.bones)
        check("rest: every bone back to rest, keyed", r == {'FINISHED'} and moved < 1e-6
              and arm.animation_data.action.name == "rest_try", moved)
        check("the first new action is kept", "seed_drain_1_start" in bpy.data.actions)

        # 3. From a game pose in the game pose folder.
        addon.folders.remember("poses", os.path.join(DATA, "real_standing_idle_f.json"))
        cap = os.path.join(DATA, "real_standing_idle_f.json")
        items = [i[0] for i in gpb.pose_enum_items(None, bpy.context)]
        check("game pose choices come from the game pose folder", cap in [os.path.normpath(i) for i in items]
              or cap in items, items[:3])
        pick = next(i for i in items if os.path.normpath(i) == os.path.normpath(cap))
        r = bpy.ops.scene_forge.new_animation('EXEC_DEFAULT', name="from_game", start='GAME', capture=pick, frames=30)
        turned = max(abs(pb.rotation_quaternion[0] - 1.0) for pb in arm.pose.bones)
        check("game pose: the rig posed from the capture and keyed on frame 1", r == {'FINISHED'} and turned > 1e-3
              and keyed_frames(arm.animation_data.action) == [1.0], turned)
        check("game pose: no take state left behind", gpb.take_action(arm) is None and "ssf_game_pose" not in arm)

        check("a name already in the file is refused, nothing changed",
              bpy.ops.scene_forge.new_animation('EXEC_DEFAULT', name="rest_try") == {'CANCELLED'}
              and arm.animation_data.action.name == "from_game")
        check("an empty name is refused", bpy.ops.scene_forge.new_animation('EXEC_DEFAULT', name="  ?? ") == {'CANCELLED'})

        # 4. Everything survives save and reopen.
        take_name = take.name
        path = os.path.join(tmp, "work.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        acts = set(bpy.data.actions.keys())
        check("after save and reopen: the take and every new action are in the file",
              {take_name, "seed_drain_1_start", "rest_try", "from_game"} <= acts, acts)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)

failed = results.count(False)
print(f"NEWANIM {'PASS' if failed == 0 else 'FAIL'}: {len(results) - failed} passed, {failed} failed")
sys.stdout.flush()
os._exit(1 if failed else 0)
