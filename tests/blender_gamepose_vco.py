"""Headless Blender 3.6 test: Load Game Pose on a VCO body (the rig he animates on).
Needs VCO and Starfield Geometry Bridge on this machine; skips with a note if either is missing.
Run (factory settings; LOCALAPPDATA pointed at a scratch folder so the VCO cache lands there):
  $env:LOCALAPPDATA = '<scratch>'
  "C:\\Program Files\\Blender Foundation\\Blender 3.6\\blender.exe" -b --factory-startup
      --python tests/blender_gamepose_vco.py
The VCO import's top object is the armature itself, renamed (e.g. "VCOFemale"), carrying the
same up turn as a template's "Root". Up to 2.5.4 Load Game Pose looked for that turn by the
name "Root" only and laid a VCO body flat (head along -Y). Checks: the top carries the turn,
every capture bone the rig has lands on the capture with the actor moved, turned and sized,
and the body stands up (head above hips above feet).
Then the real standing capture (tests/data/real_standing_idle_f.json, PoseCapture 0.2.0): its
rotations are the transpose of its convention text. Read as stated (2.5.8 and before) the body
twisted into spirals; read as the file proves, every main bone stays near rest (under 50
degrees), the head is at standing height and the feet are on the floor. The check is also run
on the as-stated reading to show it catches the spirals.
Prints one PASS/FAIL line per check and exits 1 on any failure.
"""
import importlib.util
import math
import os
import sys
import traceback

import addon_utils
import bpy
from mathutils import Matrix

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


def worst(a, b):
    return max(abs(a[i][j] - b[i][j]) for i in range(4) for j in range(4))


def main():
    sys.path.append(os.path.join(os.environ["APPDATA"], "Blender Foundation", "Blender", "3.6", "scripts", "addons"))
    addon = load_addon()
    addon.register()
    gp = addon.gamepose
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
    scene.ssf_selected_race = "Human"
    scene.ssf_selected_subfolder = "Female"
    scene.ssf_selected_model = "vco:VCO_F"
    before = set(bpy.data.objects)
    res = bpy.ops.scene_forge.import_model()
    tops = [o for o in bpy.data.objects if o not in before and o.parent is None]
    check("VCO female imported", 'FINISHED' in res and len(tops) == 1, [o.name for o in tops])
    top = tops[0]
    arm = addon.utils.find_armature_in_hierarchy(top)
    check("top is not named Root", top.name.split(".")[0] != "Root", top.name)

    turn = Matrix(gp.ROOT_OBJECT_TURN)
    check("top carries the up turn", worst(top.matrix_world, turn) < 1e-6)
    check("Load Game Pose sees the turn", addon.gamepose_bl.carries_up_turn(top))

    actor = (Matrix.Translation((1.5, 2.0, 0.25)) @ Matrix.Rotation(math.radians(-40), 4, 'Z')
             @ Matrix.Diagonal((0.9, 0.9, 0.9, 1.0)))
    top.matrix_world = actor @ turn
    bpy.context.view_layer.update()
    scene.ssf_export_target = top.name
    path = os.path.join(DATA, "sample_pose.json")
    res = bpy.ops.scene_forge.load_game_pose(filepath=path, key_pose=True, key_frame=1)
    check("load sample pose", 'FINISHED' in res)
    bpy.context.view_layer.update()

    cap = gp.load_capture(path)
    targets = gp.anchor(gp.capture_targets(cap), "Root", gp.identity())
    errs = []
    for pb in arm.pose.bones:
        if pb.name in targets:
            errs.append(worst(arm.matrix_world @ pb.matrix, actor @ Matrix(targets[pb.name])))
    check("every capture bone on the VCO rig lands on the capture", errs and max(errs) < 1e-4,
          f"{len(errs)} bones, worst {max(errs) if errs else None:.2e}")

    inv = actor.inverted()

    def up(bone):
        return (inv @ arm.matrix_world @ arm.pose.bones[bone].head).z

    check("stands up: head above hips above feet", up("C_Head") > up("C_Hips") > up("L_Foot"),
          f"head {up('C_Head'):.3f}, hips {up('C_Hips'):.3f}, foot {up('L_Foot'):.3f}")

    real_capture_checks(addon, top, arm, actor)
    addon.unregister()


MAIN_BONES = ["L_Thigh", "R_Thigh", "L_Calf", "R_Calf", "L_Foot", "R_Foot", "C_Spine", "C_Spine1",
              "C_Spine2", "C_Neck", "C_Head", "L_Clavicle", "R_Clavicle", "L_Biceps", "R_Biceps",
              "L_Forearm", "R_Forearm", "L_Wrist", "R_Wrist", "L_Index1", "R_Index1"]


def load_real(addon, arm, as_stated):
    gp = addon.gamepose
    real = gp.rotation_layout
    if as_stated:   # how 2.5.8 and before read the file
        gp.rotation_layout = lambda cap: (False, {"as_stated": 0, "transposed": 0, "of": 0})
    try:
        for pb in arm.pose.bones:
            pb.matrix_basis.identity()
        res = bpy.ops.scene_forge.load_game_pose(filepath=os.path.join(DATA, "real_standing_idle_f.json"))
        bpy.context.view_layer.update()
    finally:
        gp.rotation_layout = real
    angles = {b: math.degrees(arm.pose.bones[b].matrix_basis.to_quaternion().angle)
              for b in MAIN_BONES if b in arm.pose.bones}
    return res, angles


def real_capture_checks(addon, top, arm, actor):
    res, angles = load_real(addon, arm, False)
    check("load real standing capture", 'FINISHED' in res)
    check("real capture: every main bone on the rig", len(angles) == len(MAIN_BONES),
          sorted(set(MAIN_BONES) - set(angles)))
    worst_bone = max(angles, key=angles.get)
    check("real capture: no bone twisted (all within 50 degrees of rest)", angles[worst_bone] < 50,
          f"worst {worst_bone} {angles[worst_bone]:.0f}")
    inv = actor.inverted()

    def up(bone):
        return (inv @ arm.matrix_world @ arm.pose.bones[bone].head).z

    feet = max(up("L_Foot"), up("R_Foot"))
    check("real capture: standing height, feet on the floor",
          1.5 < up("C_Head") < 1.75 and up("C_Head") > up("C_Hips") > feet and feet < 0.2,
          f"head {up('C_Head'):.3f}, hips {up('C_Hips'):.3f}, feet {feet:.3f}")
    _, bad = load_real(addon, arm, True)
    twisted = sorted(b for b, a in bad.items() if a > 80)
    check("the twist check catches the as-stated reading (5+ bones past 80 degrees)",
          len(twisted) >= 5, twisted)


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)

failed = results.count(False)
print(f"GAMEPOSE_VCO {'PASS' if failed == 0 else 'FAIL'}: {len(results) - failed} passed, {failed} failed")
sys.stdout.flush()
os._exit(1 if failed else 0)
