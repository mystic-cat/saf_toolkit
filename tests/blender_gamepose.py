"""Headless Blender 3.6 test for Load Game Pose (gamepose.py + gamepose_bl.py).

Loads the add-on from this repo, imports the human template, then:
- proves the rig's bone frames equal the template skeleton's node frames (the conversion's
  identity AXIS / BONE_CORRECTION rest on this);
- loads tests/data/sample_pose.json and checks every posed bone lands on the capture,
  with the actor moved, turned and shown at size 0.75 in Blender;
- keys it, saves a pose asset, loads the recorded take as an action.

Run (factory settings, so the user's own Blender setup is not touched):
  "C:\\Program Files\\Blender Foundation\\Blender 3.6\\blender.exe" -b --factory-startup
      --python tests/blender_gamepose.py
Prints one PASS/FAIL line per check and exits 1 on any failure.
"""
import importlib.util
import json
import math
import os
import sys
import traceback

import bpy
from mathutils import Matrix, Quaternion, Vector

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


def template_node_worlds(path):
    """{name: world Matrix} of the template glTF's nodes, in Blender's Z-up frame."""
    with open(path, encoding="utf-8") as f:
        g = json.load(f)
    nodes = g["nodes"]
    parent = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
    cache = {}

    def world(i):
        if i not in cache:
            n = nodes[i]
            t = Vector(n.get("translation", [0, 0, 0]))
            r = n.get("rotation", [0, 0, 0, 1])
            m = Matrix.LocRotScale(t, Quaternion((r[3], r[0], r[1], r[2])), Vector(n.get("scale", [1, 1, 1])))
            cache[i] = world(parent[i]) @ m if i in parent else m
        return cache[i]
    y_to_z = Matrix.Rotation(math.pi / 2, 4, 'X')
    return {n.get("name"): y_to_z @ world(i) for i, n in enumerate(nodes)}


def worst(a, b):
    return max(abs(a[i][j] - b[i][j]) for i in range(4) for j in range(4))


def main():
    addon = load_addon()
    addon.register()
    gp = addon.gamepose
    check("operator registered", hasattr(bpy.ops.scene_forge, "load_game_pose"))

    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    scene = bpy.context.scene
    scene.ssf_selected_race = "Human"
    scene.ssf_selected_subfolder = "Female"
    scene.ssf_selected_model = "SFF Body.gltf"
    before = set(bpy.data.objects)
    bpy.ops.scene_forge.import_model()
    roots = [o for o in bpy.data.objects if o not in before and o.parent is None]
    check("human imported", len(roots) == 1)
    top = roots[0]
    arm = addon.utils.find_armature_in_hierarchy(top)

    # 1. The rest skeleton: bone world == template node world, all bones (no axis or bone correction).
    nodes = template_node_worlds(os.path.join(os.environ.get("SSF_USER_TEMPLATES", ""), "Human", "Female", "SFF Body.gltf"))
    errs = [worst(arm.matrix_world @ b.matrix_local, nodes[b.name]) for b in arm.data.bones if b.name in nodes]
    check("rest bones equal template node frames", errs and max(errs) < 1e-3,
          f"{len(errs)} bones, worst {max(errs) if errs else None:.2e}")

    # 2. Move, turn and size the actor; load the made-up pose.
    turn = Matrix(gp.ROOT_OBJECT_TURN)
    check("Root object carries the up turn", worst(top.matrix_world, turn) < 1e-6)
    actor = (Matrix.Translation((3.0, -2.0, 0.5)) @ Matrix.Rotation(math.radians(70), 4, 'Z')
             @ Matrix.Diagonal((0.75, 0.75, 0.75, 1.0)))
    top.matrix_world = actor @ turn
    bpy.context.view_layer.update()
    scene.ssf_export_target = top.name
    path = os.path.join(DATA, "sample_pose.json")
    res = bpy.ops.scene_forge.load_game_pose(filepath=path, key_pose=True, key_frame=1, save_to_library=True)
    check("load sample pose", 'FINISHED' in res)
    bpy.context.view_layer.update()

    cap = gp.load_capture(path)
    targets = gp.anchor(gp.capture_targets(cap), "Root", gp.identity())
    frame = actor
    errs = []
    for pb in arm.pose.bones:
        if pb.name in targets:
            want = frame @ Matrix(targets[pb.name])
            errs.append(worst(arm.matrix_world @ pb.matrix, want))
    check("every posed bone lands on the capture", errs and max(errs) < 1e-4,
          f"{len(errs)} bones, worst {max(errs):.2e}")
    hips_rest = (arm.matrix_world @ arm.data.bones["C_Hips"].matrix_local).translation
    hips_now = (arm.matrix_world @ arm.pose.bones["C_Hips"].matrix).translation
    check("hips sank by the sample's crouch (x0.75 size)", abs((hips_rest - hips_now).z - 0.18 * 0.75) < 1e-4,
          f"{(hips_rest - hips_now).z:.4f}")

    action = arm.animation_data.action if arm.animation_data else None
    check("keyed on frame 1", action is not None and any(
        fc.data_path == 'pose.bones["L_Thigh"].rotation_quaternion' for fc in action.fcurves))
    asset = bpy.data.actions.get("sample_pose")
    check("pose asset saved", asset is not None and asset.asset_data is not None and asset.use_fake_user)

    # 3. The recorded take as an action, put on the rig (2.5.11: an unassigned take left his
    #    rig static); the rig's own action is kept with a fake user.
    res = bpy.ops.scene_forge.load_game_pose(filepath=os.path.join(DATA, "sample_take.json"),
                                            take_frame=1, take_as_action=True)
    check("load sample take", 'FINISHED' in res)
    take = bpy.data.actions.get("sample_take")
    fc = take and take.fcurves.find('pose.bones["L_Calf"].rotation_quaternion', index=1)
    check("take action has one key per frame", fc is not None and len(fc.keyframe_points) == 6,
          fc and len(fc.keyframe_points))
    check("take plays on the rig, its own action kept (fake user)",
          arm.animation_data.action == take and action.use_fake_user and
          bpy.data.actions.get(action.name) is not None)

    # 3b. The same take with travel: the first frame equal, the last moved, along the actor's facing.
    res = bpy.ops.scene_forge.load_game_pose(filepath=os.path.join(DATA, "sample_take.json"),
                                            take_as_action=True, take_travel='TRAVEL')
    check("load sample take with travel", 'FINISHED' in res)
    walk = bpy.data.actions.get("sample_take.001")
    def hips_loc(act, k):
        return Vector([act.fcurves.find('pose.bones["C_Hips"].location', index=i).keyframe_points[k].co[1]
                       for i in range(3)])
    same_start = (hips_loc(walk, 0) - hips_loc(take, 0)).length
    moved = (hips_loc(walk, 5) - hips_loc(take, 5)).length
    check("travel take starts where the in-place take starts", same_start < 1e-4, f"{same_start:.2e}")
    # 5 steps of 0.05 m at size 0.75; bone-space length equals world length up to that size.
    check("travel take moved by the walk", abs(moved - 5 * 0.05) < 1e-3, f"{moved:.4f}")

    # 4. A file that is not a capture is refused without touching the pose.
    bad = os.path.join(bpy.app.tempdir or REPO, "not_a_capture.json")
    with open(bad, "w", encoding="utf-8") as f:
        json.dump({"format": "Other"}, f)
    try:
        res = bpy.ops.scene_forge.load_game_pose(filepath=bad)
        refused = 'CANCELLED' in res
    except RuntimeError:
        refused = True  # the operator's ERROR report raises in background mode
    check("other JSON refused", refused)
    os.remove(bad)

    addon.unregister()
    check("unregister", "SSF_OT_LoadGamePose" not in dir(bpy.types))


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)

failed = results.count(False)
print(f"GAMEPOSE {'PASS' if failed == 0 else 'FAIL'}: {len(results) - failed} passed, {failed} failed")
sys.stdout.flush()
os._exit(1 if failed else 0)
