"""Headless Blender 3.6 test: New Animation starts every actor in the file from its pose now (2.5.41).

His report (12-16): at frame 180 he ran New Animation on her rig, then on the grub; the grub came
out in its frame-1 crawl pose. New Animation jumped to frame 1 before keying, so every actor but the
Target showed its own animation's frame 1. Now one New Animation gives every actor a new action,
each keyed on frame 1 with the pose it showed when the button was pressed.

Two ways to run it:
- On a copy of his file (never his file itself), opened by Blender:
    blender.exe -b --factory-startup <copy of xenogrub_nurse_1.blend> --python tests/blender_newanim_all.py
  It goes to the last frame of the scene, makes the Target the actor whose action has no actor
  token, and runs New Animation named <set>_<n>_loop.
- With no file: two actors built here (VCO female with IK Legs and Arms, a Xenogrub with the IK Body
  Curve), each with its own keyed animation; also Target only and the name refusal.
Needs VCO and Starfield Geometry Bridge. LOCALAPPDATA pointed at a scratch folder.
Checks: every rig at frame 1 of its new action matches the pose it showed (bone heads and tails in
the world, within 0.1 mm, also after playing to another frame and back); the names follow the set
rule; the old actions are unchanged and kept (fake user); a name already taken refuses the whole
operation and changes nothing. Prints INFO with what the old frame-1 jump would have given.
"""
import importlib.util
import math
import os
import sys
import traceback

import addon_utils
import bpy
from mathutils import Vector

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
results = []
TOL = 0.0001   # m


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + ((": " + str(detail)) if detail != "" else ""))


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "scene_forge", os.path.join(REPO, "__init__.py"), submodule_search_locations=[REPO])
    module = importlib.util.module_from_spec(spec)
    sys.modules["scene_forge"] = module
    spec.loader.exec_module(module)
    return module


def rigs():
    return [o for o in bpy.data.objects if o.type == 'ARMATURE' and o.animation_data and o.animation_data.action]


def points(rig):
    mw = rig.matrix_world
    return {p.name: ((mw @ p.head).copy(), (mw @ p.tail).copy()) for p in rig.pose.bones}


def gap(a, b):
    worst, where = 0.0, None
    for n, (h, t) in a.items():
        if n in b:
            d = max((h - b[n][0]).length, (t - b[n][1]).length)
            if d > worst:
                worst, where = d, n
    return worst, where


def action_data(act):
    return sorted((fc.data_path, fc.array_index, tuple(tuple(k.co) for k in fc.keyframe_points)) for fc in act.fcurves)


def main():
    scratch = os.environ.get("LOCALAPPDATA", "")
    if "Temp" not in scratch and "tmp" not in scratch.lower():
        print("SKIP: LOCALAPPDATA must point at a scratch folder (folders.json is written there)")
        return
    his = bool(bpy.data.filepath)
    sys.path.append(os.path.join(os.environ["APPDATA"], "Blender Foundation", "Blender", "3.6", "scripts", "addons"))
    sys.path.insert(0, REPO)
    addon = load_addon()
    addon.register()
    ctx = bpy.context
    scene = ctx.scene
    clipsets = addon.clipsets

    def mode_object():
        if ctx.object is not None and ctx.object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

    def top_of(o):
        while o.parent is not None:
            o = o.parent
        return o

    def run(name, frame, target_only=False):
        """New Animation at frame on the Target; returns (result, {rig: shown before}, {rig: old action
        data}, {rig: frame-1 pose of its old action})."""
        scene.frame_set(frame)
        shown = {r.name: points(r) for r in rigs()}
        olds = {r.name: r.animation_data.action for r in rigs()}
        old_data = {n: action_data(a) for n, a in olds.items()}
        scene.frame_set(1)
        at_one = {r.name: points(r) for r in rigs()}
        scene.frame_set(frame)
        mode_object()
        r = bpy.ops.scene_forge.new_animation('EXEC_DEFAULT', name=name, start='CURRENT', frames=60,
                                              target_only=target_only)
        return r, shown, olds, old_data, at_one

    def held(shown, label):
        """Each rig at frame 1 of its new action, and again after playing to 30 and back."""
        out = {}
        for f in (1, 30, 1):
            scene.frame_set(f)
            if f == 1:
                for rg in rigs():
                    if rg.name in shown:
                        out[rg.name] = max(out.get(rg.name, (0.0, None)), gap(shown[rg.name], points(rg)),
                                           key=lambda x: x[0])
        for n, (w, where) in out.items():
            check(f"{label}: {n} at frame 1 of its new animation shows the pose it had", w < TOL,
                  f"{w * 1000:.4f} mm ({where})")
        return out

    try:
        if his:
            # --- A copy of his file
            last = scene.frame_end
            actors = rigs()
            target_rig = next((r for r in actors if not clipsets.parse(r.animation_data.action.name).actor), actors[0])
            scene.ssf_export_target = top_of(target_rig).name
            p = clipsets.parse(target_rig.animation_data.action.name)
            name = clipsets.compose(p.set, p.number, "loop")
            print(f"INFO his file copy: frame {last}, Target {top_of(target_rig).name}, "
                  + ", ".join(f"{r.name}: '{r.animation_data.action.name}'" for r in actors))
            r, shown, olds, old_data, at_one = run(name, last)
            check("New Animation runs on his file copy", r == {'FINISHED'}, r)
            for n in shown:
                w, where = gap(shown[n], at_one[n])
                print(f"INFO {n}: its old animation's frame 1 is {w * 1000:.1f} mm from its frame-{last} pose "
                      f"({where}): what the frame-1 jump gave every actor but the Target")
            want = {target_rig.name: name}
            for top, rg, actor, vco in addon.sets_bl.scene_actors(scene):
                if rg.name != target_rig.name and rg.name in shown:
                    want[rg.name] = clipsets.compose(p.set, p.number, "loop", actor, vco)
            got = {rg.name: rg.animation_data.action.name for rg in rigs() if rg.name in shown}
            check("each actor's new animation is named by the set rule", got == want, got)
            held(shown, "his file")
            check("the start animations are unchanged and kept (fake user)", all(
                action_data(a) == old_data[n] and a.use_fake_user and a.name in bpy.data.actions
                for n, a in olds.items()), [a.name for a in olds.values()])
            n_before = len(bpy.data.actions)
            on = {rg.name: rg.animation_data.action.name for rg in rigs()}
            r = bpy.ops.scene_forge.new_animation('EXEC_DEFAULT', name=name, start='CURRENT', frames=60)
            check("the same name again is refused, and nothing changes", r == {'CANCELLED'}
                  and len(bpy.data.actions) == n_before
                  and on == {rg.name: rg.animation_data.action.name for rg in rigs()})
        else:
            # --- Two actors built here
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
            ik = addon.ikrig

            def imp(race, model, sub=None):
                scene.ssf_selected_race = race
                if sub:
                    scene.ssf_selected_subfolder = sub
                scene.ssf_selected_model = model
                before = set(bpy.data.objects)
                bpy.ops.scene_forge.import_model()
                return next(o for o in bpy.data.objects if o not in before and o.parent is None)

            her = imp("Human", "vco:VCO_F", "Female")
            arm = addon.utils.find_armature_in_hierarchy(her)
            scene.ssf_export_target = her.name
            ctx.view_layer.objects.active = arm
            bpy.ops.scene_forge.new_animation('EXEC_DEFAULT', name="test_nurse_1_start", start='CURRENT', frames=40,
                                              target_only=True)
            mode_object()
            bpy.ops.scene_forge.ik_add()
            mode_object()
            grub = imp("LarvaA", "Grub.gltf")
            grig = addon.utils.find_armature_in_hierarchy(grub)
            scene.ssf_export_target = grub.name
            check("Target only: only the Target gets a new animation", her.name != grub.name and
                  bpy.ops.scene_forge.new_animation('EXEC_DEFAULT', name="test_nurse_1_start_x", start='CURRENT',
                                                    frames=40, target_only=True) == {'FINISHED'}
                  and arm.animation_data.action.name == "test_nurse_1_start"
                  and grig.animation_data.action.name == "test_nurse_1_start_x")
            mode_object()
            bpy.ops.scene_forge.ik_add()
            mode_object()
            # each actor keyed differently on 1 and 40: her crouch, the grub bent by its handles
            hp = arm.pose.bones
            gp = grig.pose.bones
            lf = ik.target_name(ik.LIMBS[0])
            ghandles = [b.name for b in grig.data.bones if ik.is_control(b.name) and not b.hide]
            for f, k in ((1, 0.0), (40, 1.0)):
                scene.frame_set(f)
                hp["COM"].location = Vector((0, 0, -0.3 * k))
                hp[lf].location = Vector((0.15 * k, 0, 0.1 * k))
                for p in hp:
                    if not p.bone.hide:
                        p.keyframe_insert("location", frame=f)
                        p.keyframe_insert("rotation_quaternion", frame=f)
                for i, n in enumerate(ghandles):
                    gp[n].location = Vector((0.04 * k * (i % 3 - 1), 0.03 * k, 0.05 * k * (i % 2)))
                    gp[n].keyframe_insert("location", frame=f)
            ctx.view_layer.update()
            scene.ssf_export_target = her.name
            r, shown, olds, old_data, at_one = run("test_nurse_1_loop", 30)
            check("New Animation runs (all actors)", r == {'FINISHED'}, r)
            for n in shown:
                w, where = gap(shown[n], at_one[n])
                print(f"INFO {n}: frame 1 of its old animation is {w * 1000:.1f} mm from its frame-30 pose ({where})")
            check("the moves are big enough to show the old frame-1 jump", all(
                gap(shown[n], at_one[n])[0] > 0.02 for n in shown))
            got = {arm.name: arm.animation_data.action.name, grig.name: grig.animation_data.action.name}
            check("names: the Target's as typed, the grub's with its token", got ==
                  {arm.name: "test_nurse_1_loop", grig.name: "test_nurse_1_loop_x"}, got)
            held(shown, "built here")
            check("the IK handles are keyed in the new animations", all(
                any(fc.data_path.startswith(f'pose.bones["{ik.CONTROL_PREFIX}') for fc in rg.animation_data.action.fcurves)
                for rg in (arm, grig)))
            check("the old animations are unchanged and kept (fake user)", all(
                action_data(a) == old_data[n] and a.use_fake_user for n, a in olds.items()))
            bpy.data.actions.new("other_name_1_loop_x")   # the grub's name taken: the whole run refuses
            n_before = len(bpy.data.actions)
            scene.frame_set(20)
            r = bpy.ops.scene_forge.new_animation('EXEC_DEFAULT', name="other_name_1_loop", start='CURRENT', frames=60)
            check("a name taken for any actor refuses the whole run, nothing changes", r == {'CANCELLED'}
                  and len(bpy.data.actions) == n_before and arm.animation_data.action.name == "test_nurse_1_loop"
                  and "other_name_1_loop" not in bpy.data.actions)
            check("a name off the set rule gets _token on the end",
                  addon.gamepose_bl.other_actor_name("new_animation", "x", False) == "new_animation_x"
                  and addon.gamepose_bl.other_actor_name("seed_drain_2_start_f", "x", False) == "seed_drain_2_start_x"
                  and addon.gamepose_bl.other_actor_name("seed_drain_2", "f", True) == "seed_drain_2_f_vco")
    except Exception:
        traceback.print_exc()
        check("no exception", False)

    fails = results.count(False)
    print(f"RESULT {len(results) - fails}/{len(results)} passed")
    sys.stdout.flush()
    os._exit(1 if fails else 0)


main()
