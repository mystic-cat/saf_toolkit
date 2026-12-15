"""Headless Blender 3.6 test of Save Pose and the pose list (SF Poses), on a real VCO Female.
Needs VCO and Starfield Geometry Bridge; skips with a note if either is missing.
Run (factory settings; LOCALAPPDATA pointed at a scratch folder):
  "C:\\Program Files\\Blender Foundation\\Blender 3.6\\blender.exe" -b --factory-startup
      --python tests/blender_poselib.py
Checks:
- A pose is saved in one file with IK Legs and Arms on (handles pulled, not keyed), as it looks.
- In another file (File > New, the body imported again):
  - the pose is listed for the VCO body and not for a grub, whose own pose is listed only for it;
  - applied with the IK off, then on, on a frame between two keys, the body matches the saved
    look and the keyed frames either side are unchanged, and only that frame gets keys;
  - Key it off: nothing keyed;
  - Selected bones only changes just the picked arm;
  - a game pose (PoseCapture) is put on a frame the same way, with the IK on, and matches the
    same capture applied with the IK off.
- A pose saved for another rig is refused.
Prints one PASS/FAIL line per check and exits 1 on any failure.
"""
import importlib.util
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
DATA = os.path.join(REPO, "tests", "data")
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + ((": " + str(detail)) if detail else ""))
    sys.stdout.flush()


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "scene_forge", os.path.join(REPO, "__init__.py"), submodule_search_locations=[REPO])
    module = importlib.util.module_from_spec(spec)
    sys.modules["scene_forge"] = module
    spec.loader.exec_module(module)
    return module


def import_model(scene, race, variant, model):
    scene.ssf_selected_race = race
    if variant:
        scene.ssf_selected_subfolder = variant
    scene.ssf_selected_model = model
    before = set(bpy.data.objects)
    r = bpy.ops.scene_forge.import_model()
    tops = [o for o in bpy.data.objects if o not in before and o.parent is None]
    return r, tops[0] if tops else None


def look(arm, names):
    return {n: arm.pose.bones[n].matrix.copy() for n in names}


def worst(arm, before, names):
    pb = arm.pose.bones
    move = max((pb[n].matrix.translation - before[n].translation).length for n in names)
    turn = 0.0
    for n in names:
        d = pb[n].matrix.to_quaternion().rotation_difference(before[n].to_quaternion()).angle
        turn = max(turn, math.degrees(min(d, 2 * math.pi - d)))
    return move, turn


def fmt(mt):
    return f"{mt[0] * 1000:.3f} mm, {mt[1]:.3f} deg"


def keys_at(action, frame, prefix=None):
    n = 0
    for fc in action.fcurves:
        if prefix and not fc.data_path.startswith(prefix):
            continue
        n += sum(1 for kp in fc.keyframe_points if abs(kp.co.x - frame) < 1e-3)
    return n


def turn(pb, name, axis, deg):
    pb[name].rotation_mode = 'QUATERNION'
    pb[name].rotation_quaternion = Quaternion(axis, math.radians(deg)) @ pb[name].rotation_quaternion


def main():
    scratch = os.environ.get("LOCALAPPDATA", "")
    if "Temp" not in scratch and "tmp" not in scratch.lower():
        print("SKIP: LOCALAPPDATA must point at a scratch folder (folders.json is written there)")
        return
    sys.path.append(os.path.join(os.environ["APPDATA"], "Blender Foundation", "Blender", "3.6", "scripts", "addons"))
    addon = load_addon()
    addon.register()
    ik, plb, folders = addon.ikrig, addon.poselib_bl, addon.folders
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
    tmp = tempfile.mkdtemp(prefix="ssf_poselib_")
    try:
        library = os.path.join(tmp, "Poses")
        os.makedirs(library)
        folders.remember("library", library)
        poses = os.path.join(tmp, "PoseCapture")
        os.makedirs(poses)
        shutil.copyfile(os.path.join(DATA, "real_standing_idle_f.json"), os.path.join(poses, "standing_idle_f.json"))
        folders.remember("poses", poses)
        check("the library folder is the remembered one", plb.library_folder() == os.path.normpath(library))

        # --- File A: pose with the IK on, handles pulled (not keyed), save it.
        ctx = bpy.context
        scene = ctx.scene
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o, do_unlink=True)
        r, top = import_model(scene, "Human", "Female", "vco:VCO_F")
        arm = addon.utils.find_armature_in_hierarchy(top)
        scene.ssf_export_target = top.name
        bpy.ops.scene_forge.new_animation('EXEC_DEFAULT', name="file_a", start='REST', frames=20)
        bpy.ops.scene_forge.ik_add()
        pb = arm.pose.bones
        names = plb.game_bones(arm)
        scene.frame_set(1)
        dirs = ik.rest_directions(arm)
        com = pb["COM"].matrix.copy()
        com.translation -= dirs["up"] * 0.25
        pb["COM"].matrix = com
        hand = pb[ik.target_name(ik.LIMBS[3])]
        m = hand.matrix.copy()
        m.translation += dirs["forward"] * 0.15 + dirs["up"] * 0.1
        hand.matrix = m
        hand.rotation_quaternion = hand.rotation_quaternion @ Quaternion((1, 0, 0), math.radians(40))
        turn(pb, "C_Head", (1, 0, 0), 20)
        ctx.view_layer.update()
        saved_look = look(arm, names)
        kind, label = plb.rig_kind(top, arm)
        r = bpy.ops.scene_forge.pose_save('EXEC_DEFAULT', name="Deep squat, reach")
        listed = addon.poselib.list_poses(library, kind)
        check("Save Pose writes the pose for the VCO body, outside the .blend",
              r == {'FINISHED'} and [h["name"] for _p, h in listed] == ["Deep squat, reach"]
              and label == "VCO Female", (label, kind, [h["name"] for _p, h in listed]))
        squat = listed[0][0]
        r = bpy.ops.scene_forge.pose_save('EXEC_DEFAULT', name="deep squat reach")
        check("the same name again is refused unless Replace is ticked", r == {'CANCELLED'})

        # --- File B: a new file, the body imported again, an animation keyed on 1 and 20.
        bpy.ops.wm.read_homefile(use_empty=True)
        ctx = bpy.context
        scene = ctx.scene
        folders.remember("library", library)
        r, top = import_model(scene, "Human", "Female", "vco:VCO_F")
        arm = addon.utils.find_armature_in_hierarchy(top)
        pb = arm.pose.bones
        scene.ssf_export_target = top.name
        bpy.ops.scene_forge.new_animation('EXEC_DEFAULT', name="file_b", start='REST', frames=30)
        action = arm.animation_data.action
        scene.frame_set(20)
        turn(pb, "L_Thigh", (1, 0, 0), -30)
        turn(pb, "R_Forearm", (0, 1, 0), 25)
        addon.gamepose_bl.key_current(arm, names, 20)
        neighbours = {}
        for f in (1, 20):
            scene.frame_set(f)
            neighbours[f] = look(arm, names)
        check("another file lists the pose for the same body",
              [h["name"] for _p, h in addon.poselib.list_poses(plb.library_folder(), plb.rig_kind(top, arm)[0])]
              == ["Deep squat, reach"])

        def neighbours_kept(tag):
            w = (0.0, 0.0)
            for f, before in neighbours.items():
                scene.frame_set(f)
                w = ik._most(w, worst(arm, before, names))
            check(f"{tag}: keyed frames 1 and 20 unchanged", w < (0.00001, 0.001), fmt(w))

        # IK off, frame 10 (between the keys)
        scene.frame_set(10)
        scene.ssf_pose_key = True
        r = bpy.ops.scene_forge.pose_apply(path=squat)
        got = worst(arm, saved_look, names)
        check("IK off: applied on frame 10, the body matches the saved look", r == {'FINISHED'} and
              got < (0.00001, 0.001), fmt(got))
        keyable = [n for n in names if not addon.utils.is_game_driven(arm.data.bones[n])]   # 2.5.34: never TF_ or helpers
        check("IK off: only frame 10 got keys (every bone of the pose but physics and helpers)",
              keys_at(action, 10) >= len(keyable) * 10)
        scene.frame_set(11)
        scene.frame_set(10)
        got = worst(arm, saved_look, names)
        check("IK off: the keys hold it (frame changed and back)", got < (0.00001, 0.001), fmt(got))
        neighbours_kept("IK off")

        # Key it off: nothing keyed, the look is there until the frame changes
        scene.frame_set(5)
        scene.ssf_pose_key = False
        before_keys = sum(len(fc.keyframe_points) for fc in action.fcurves)
        r = bpy.ops.scene_forge.pose_apply(path=squat)
        got = worst(arm, saved_look, names)
        check("Key it off: the pose shows, no key added", r == {'FINISHED'} and got < (0.00001, 0.001)
              and sum(len(fc.keyframe_points) for fc in action.fcurves) == before_keys, fmt(got))
        scene.ssf_pose_key = True

        # IK on, frame 15 (between 10 and 20)
        scene.frame_set(15)
        r = bpy.ops.scene_forge.ik_add()
        keyed_before = {}
        for f in (1, 10, 20):
            scene.frame_set(f)
            keyed_before[f] = look(arm, names)
        scene.frame_set(15)
        r = bpy.ops.scene_forge.pose_apply(path=squat)
        got = worst(arm, saved_look, names)
        check("IK on: applied on frame 15, the body matches the saved look (handles placed)",
              r == {'FINISHED'} and got < (0.0001, 0.01), fmt(got))
        check("IK on: the handles are keyed on frame 15",
              keys_at(action, 15, f'pose.bones["{ik.CONTROL_PREFIX}') > 0)
        scene.frame_set(16)
        scene.frame_set(15)
        got = worst(arm, saved_look, names)
        check("IK on: the keys hold it (frame changed and back)", got < (0.0001, 0.01), fmt(got))
        w = (0.0, 0.0)
        for f, before in keyed_before.items():
            scene.frame_set(f)
            w = ik._most(w, worst(arm, before, names))
        check("IK on: keyed frames 1, 10 and 20 unchanged", w < (0.0001, 0.01), fmt(w))

        # Selected bones only: pick the left hand handle, apply a saved pose on frame 25
        scene.frame_set(25)
        before25 = look(arm, names)
        for b in arm.data.bones:
            b.select = False
        arm.data.bones[ik.target_name(ik.LIMBS[2])].select = True
        scene.ssf_pose_selected = True
        r = bpy.ops.scene_forge.pose_apply(path=squat)
        scene.ssf_pose_selected = False
        arm_bones = set(ik.LIMBS[2][2]) | {ik.LIMBS[2][1]}
        others = [n for n in names if n not in arm_bones and not any(
            arm.data.bones[n].parent_recursive and p.name in arm_bones for p in arm.data.bones[n].parent_recursive)]
        # the arm takes the saved pose relative to its shoulder (the body itself was not changed)
        root = ik.LIMBS[2][2][0]
        par = arm.pose.bones[root].parent.name
        rel_now = {n: pb[par].matrix.inverted() @ pb[n].matrix for n in arm_bones}
        rel_saved = {n: saved_look[par].inverted() @ saved_look[n] for n in arm_bones}
        mv = max((rel_now[n].translation - rel_saved[n].translation).length for n in arm_bones)
        tn = max(math.degrees(rel_now[n].to_quaternion().rotation_difference(rel_saved[n].to_quaternion()).angle)
                 for n in arm_bones)
        moved_arm = (mv, min(tn, 360 - tn))
        kept = worst(arm, before25, others)
        check("Selected bones only (left hand handle picked): the left arm takes the pose (relative to its shoulder), the rest stays",
              r == {'FINISHED'} and moved_arm < (0.0001, 0.05) and kept < (0.0001, 0.01),
              f"arm {fmt(moved_arm)}, rest {fmt(kept)}")

        # A game pose, IK off on a fresh frame, then IK on
        cap = os.path.join(poses, "standing_idle_f.json")
        r = bpy.ops.scene_forge.ik_remove()
        scene.frame_set(8)
        r = bpy.ops.scene_forge.game_pose_apply(path=cap)
        game_look = look(arm, names)
        check("a game pose goes on frame 8 with the IK off", r == {'FINISHED'})
        bpy.ops.scene_forge.ik_add()
        scene.frame_set(13)
        r = bpy.ops.scene_forge.game_pose_apply(path=cap)
        got = worst(arm, game_look, names)
        check("the same game pose on frame 13 with the IK on matches it", r == {'FINISHED'}
              and got < (0.0001, 0.01), fmt(got))
        scene.frame_set(8)
        got = worst(arm, game_look, names)
        check("frame 8 is unchanged by it", got < (0.0001, 0.01), fmt(got))

        # A creature: its own list
        r, grub = import_model(scene, "LarvaA", None, "Grub.gltf")
        grub_rig = addon.utils.find_armature_in_hierarchy(grub)
        scene.ssf_export_target = grub.name
        gkind, glabel = plb.rig_kind(grub, grub_rig)
        check("a grub does not list the VCO body's pose", glabel == "LarvaA"
              and addon.poselib.list_poses(library, gkind) == [], (glabel, gkind))
        r = bpy.ops.scene_forge.pose_save('EXEC_DEFAULT', name="Curl")
        check("the grub's own pose is listed for the grub only", r == {'FINISHED'}
              and [h["name"] for _p, h in addon.poselib.list_poses(library, gkind)] == ["Curl"]
              and len(addon.poselib.list_poses(library, kind)) == 1)
        r = bpy.ops.scene_forge.pose_apply(path=squat)
        check("a pose saved for another rig is refused", r == {'CANCELLED'})
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)

failed = results.count(False)
print(f"POSELIB {'PASS' if failed == 0 else 'FAIL'}: {len(results) - failed} passed, {failed} failed")
sys.stdout.flush()
os._exit(1 if failed else 0)
