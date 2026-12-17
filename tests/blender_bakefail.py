"""Headless Blender 3.6 test: a failed export bake leaves the scene as it was (2.5.45).

His words (12-17): "Fix the failed export now." The IK bake for a clip renames his action, makes
a baked copy, sets quaternion rotation, mutes the IK and the Bone Track links and changes frame.
A failure at any of those stages, or in the export that follows, must put all of it back: his
action under its own name with its own keys, no copy left over, rotation modes, every
constraint's mute, the pose and the frame.

Run on a copy of his file (never his file itself):
    blender.exe -b --factory-startup <copy of xenogrub_nurse_1.blend> --python tests/blender_bakefail.py
Her rig (IK Legs and Arms, a Bone Track link on her hand) and the grub (IK Body Curve) are each
failed at every stage (ikrig.FAIL_AT), and once with an animation that has no handle keys (so the
bake keys them first, then fails part way). Then a clip is written for real: still the same scene.
LOCALAPPDATA pointed at a scratch folder.
"""
import importlib.util
import os
import sys
import tempfile
import traceback

import addon_utils
import bpy

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
results = []
STAGES = ("key_partial", "key", "sample", "copy", "curves", "modes", "mute", "swap")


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


def top_of(o):
    while o.parent:
        o = o.parent
    return o


def snapshot(scene, rigs):
    """Everything a bake may touch, comparable with ==."""
    acts = sorted((a.name, a.users, tuple((fc.data_path, fc.array_index,
                                           tuple(round(v, 6) for k in fc.keyframe_points for v in k.co))
                                          for fc in a.fcurves)) for a in bpy.data.actions)
    per = []
    for r in rigs:
        per.append((r.name, r.animation_data.action.name if r.animation_data and r.animation_data.action else None,
                    tuple((p.name, p.rotation_mode) for p in r.pose.bones),
                    tuple((p.name, c.name, c.mute) for p in r.pose.bones for c in p.constraints),
                    tuple((p.name, tuple(v for row in p.matrix_basis for v in row)) for p in r.pose.bones)))
    return (scene.frame_current, scene.frame_subframe, acts, per)


POSE_TOL = 1e-5   # pose matrices re-evaluated from the same keys differ in the last float digits


def differ(a, b):
    """A short note of what differs ("" when the same; poses within POSE_TOL)."""
    if a[:2] != b[:2]:
        return f"frame {a[:2]} -> {b[:2]}"
    if a[2] != b[2]:
        na, nb = {x[0]: x for x in a[2]}, {x[0]: x for x in b[2]}
        return (f"actions: gone {sorted(set(na) - set(nb))}, new {sorted(set(nb) - set(na))}, "
                f"changed {[n for n in na if n in nb and na[n] != nb[n]][:4]}")
    for ra, rb in zip(a[3], b[3]):
        for i, what in enumerate(("name", "action", "rotation modes", "mutes")):
            if ra[i] != rb[i]:
                if isinstance(ra[i], tuple):
                    return f"{ra[0]} {what}: {[x for x, y in zip(ra[i], rb[i]) if x != y][:3]}"
                return f"{ra[0]} {what}: {ra[i]} -> {rb[i]}"
        moved = [(n, round(max(abs(x - y) for x, y in zip(ma, mb)), 6))
                 for (n, ma), (_n, mb) in zip(ra[4], rb[4]) if max(abs(x - y) for x, y in zip(ma, mb)) > POSE_TOL]
        if moved:
            return f"{ra[0]} pose: {sorted(moved, key=lambda m: -m[1])[:4]}"
    return ""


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
    gb = [m for m in addon_utils.modules() if getattr(m, "bl_info", {}).get("name") == addon.vco_import.GB_NAME]
    if gb:
        addon_utils.enable(gb[0].__name__, default_set=True)
    ik, tr = addon.ikrig, addon.track_bl
    scene, ctx = bpy.context.scene, bpy.context
    out = tempfile.mkdtemp(prefix="ssf_bakefail_", dir=scratch)
    her = bpy.data.objects["HumanFemale VCO"]
    grub = bpy.data.objects["Xenogrub Rig"]
    rigs = (her, grub)
    check("both rigs have their IK", ik.has_controls(her) and ik.has_controls(grub))
    scene.frame_set(97)
    tr.link(ctx, her, "SSF_IK_L_Hand", grub, "C_Spine7", 'FOLLOW')
    her.pose.bones["SSF_IK_L_Hand"].constraints[tr.TRACK].mute = True   # an unticked hold stays unticked
    tr.link(ctx, her, "SSF_IK_R_Hand", grub, "C_Spine", 'FOLLOW')

    def try_stage(rig, stage, label):
        before = snapshot(scene, rigs)
        ik.FAIL_AT[0] = stage
        raised = False
        try:
            with ik.baked_for_export(ctx, rig, addon.operators.TMP_PREFIX):
                pass
        except RuntimeError as err:
            raised = "forced" in str(err)
        finally:
            ik.FAIL_AT[0] = None
        after = snapshot(scene, rigs)
        return raised, not differ(before, after), differ(before, after)

    for rig in rigs:
        for stage in STAGES:
            if stage.startswith("key"):
                continue   # his actions have handle keys: the keying step is not run (below)
            raised, same, why = try_stage(rig, stage, rig.name)
            check(f"{rig.name}: a failure at '{stage}' leaves the scene as it was", raised and same,
                  why or "same")

    # An animation with no handle keys: the bake keys them first, so a failure after that (or
    # part way through it) must take those keys back too.
    src = her.animation_data.action
    bare = src.copy()
    bare.name = "xenogrub_nurse_1_bare_test"
    for fc in list(bare.fcurves):
        if fc.data_path.startswith('pose.bones["SSF_IK_'):
            bare.fcurves.remove(fc)
    her.animation_data.action = bare
    scene.frame_set(97)
    check("the test animation has no handle keys", not ik.has_handle_keys(bare))
    for stage in STAGES:
        raised, same, why = try_stage(her, stage, "bare")
        check(f"no handle keys: a failure at '{stage}' leaves the scene as it was (keys added by the bake taken back)",
              raised and not why, why or "same")
    check("the animation is still the one his scene uses", her.animation_data.action.name == "xenogrub_nurse_1_bare_test"
          and not ik.has_handle_keys(her.animation_data.action))

    # A failure in the export inside the bake (the with block): the bake still puts everything back.
    her.animation_data.action = src
    scene.frame_set(97)
    before = snapshot(scene, rigs)
    try:
        with ik.baked_for_export(ctx, her, addon.operators.TMP_PREFIX):
            raise ValueError("forced export failure (test)")
    except ValueError:
        pass
    check("a failed export inside the bake leaves the scene as it was", not differ(before, snapshot(scene, rigs)),
          differ(before, snapshot(scene, rigs)) or "same")

    # Through the real clip writer: the error comes out, no clip is left, the scene is the same.
    for stage in ("curves", "swap"):
        scene.ssf_export_target = top_of(her).name
        before = snapshot(scene, rigs)
        ik.FAIL_AT[0] = stage
        try:
            addon.operators.write_clip(ctx, top_of(her), out, f"fail_{stage}")
            check(f"Write clip with a failure at '{stage}' reports it", False)
        except RuntimeError as err:
            check(f"Write clip with a failure at '{stage}' reports it", "forced" in str(err), err)
        finally:
            ik.FAIL_AT[0] = None
        check(f"Write clip with a failure at '{stage}': no clip left, scene as it was",
              not os.path.exists(os.path.join(out, f"fail_{stage}.gltf")) and not differ(before, snapshot(scene, rigs)),
              differ(before, snapshot(scene, rigs)) or "same")

    # 2.5.50: with no handle keys, a failure AFTER the bake (the export, the clip check) takes back
    # the handle keys the bake added; a clip written for real keeps them.
    ops = addon.operators
    scene.ssf_export_target = top_of(her).name

    def bare_copy(tag):
        a = src.copy()
        a.name = "xenogrub_nurse_1_bare_" + tag
        a.use_fake_user = True     # 2.5.49 shields every set animation
        for fc in list(a.fcurves):
            if fc.data_path.startswith('pose.bones["SSF_IK_'):
                a.fcurves.remove(fc)
        her.animation_data.action = a
        scene.frame_set(97)
        return a.name

    def no_tmp():
        return not [a.name for a in bpy.data.actions if a.name.startswith(ops.TMP_PREFIX)]

    real_export, real_finish = ops.export_actor_gltf, ops.finish_clip
    for label, patch in (("the export", "export"), ("the clip check", "finish")):
        name = bare_copy(patch)
        before = snapshot(scene, rigs)
        if patch == "export":
            ops.export_actor_gltf = lambda *a, **k: "forced export failure (test)"
        else:
            def bad_finish(*a, **k):
                raise ops.ClipNotReady("forced clip check failure (test)")
            ops.finish_clip = bad_finish
        try:
            ops.write_clip(ctx, top_of(her), out, f"fail_after_{patch}")
            check(f"no handle keys, {label} fails: reported", False)
        except ops.ClipNotReady as err:
            check(f"no handle keys, {label} fails: reported", "forced" in str(err), err)
        finally:
            ops.export_actor_gltf, ops.finish_clip = real_export, real_finish
        act = her.animation_data.action
        check(f"no handle keys, {label} fails: the keys the bake added are taken back, nothing left over",
              act.name == name and not ik.has_handle_keys(act) and no_tmp() and not differ(before, snapshot(scene, rigs)),
              differ(before, snapshot(scene, rigs)) or [a.name for a in bpy.data.actions if a.name.startswith(ops.TMP_PREFIX)])
        check(f"no handle keys, {label} fails: the animation put back keeps its shield (2.5.51)", act.use_fake_user)
    name = bare_copy("ok")
    ops.write_clip(ctx, top_of(her), out, "ok_bare")
    act = her.animation_data.action
    check("no handle keys, clip written: the keyed handles stay (as before), nothing left over",
          act.name == name and ik.has_handle_keys(act) and no_tmp())

    # A put-back step that fails does not stop the others; its error still comes out.
    her.animation_data.action = src
    scene.frame_set(97)
    src_name = src.name
    mutes = {(p.name, c.name): c.mute for p in her.pose.bones for c in p.constraints}
    ik.FAIL_AT[0] = "put_modes"
    raised = False
    try:
        with ik.baked_for_export(ctx, her, ops.TMP_PREFIX):
            pass
    except RuntimeError as err:
        raised = "forced" in str(err)
    finally:
        ik.FAIL_AT[0] = None
    check("a put-back step fails: its error comes out", raised)
    check("a put-back step fails: the steps after it still ran (action, no copy, mutes, frame)",
          her.animation_data.action is src and src.name == src_name and no_tmp()
          and mutes == {(p.name, c.name): c.mute for p in her.pose.bones for c in p.constraints}
          and scene.frame_current == 97, (her.animation_data.action.name, scene.frame_current))

    # And a clip written for real still works and still leaves the scene as it was.
    for rig in rigs:
        before = snapshot(scene, rigs)
        scene.ssf_export_target = top_of(rig).name
        path, _n = addon.operators.write_clip(ctx, top_of(rig), out, f"ok_{rig.name.split()[0]}")
        check(f"{rig.name}: a clip written for real, scene as it was", os.path.exists(path)
              and not differ(before, snapshot(scene, rigs)), differ(before, snapshot(scene, rigs)) or "same")


try:
    main()
except Exception:
    traceback.print_exc()
    check("no exception", False)
print(f"RESULT {sum(results)}/{len(results)} passed")
sys.stdout.flush()
os._exit(0 if results and all(results) else 1)
