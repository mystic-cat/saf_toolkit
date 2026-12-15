"""Headless Blender 3.6 test of Play Set (a Xenogrub and a Heatleech in one file).
Run (factory settings; LOCALAPPDATA, BLENDER_USER_SCRIPTS and BLENDER_USER_CONFIG pointed at scratch folders):
  "C:\\Program Files\\Blender Foundation\\Blender 3.6\\blender.exe" -b --factory-startup
      --python tests/blender_playset.py
Checks: the plan is Start, Loop x N, End, for every actor that has them, a missing part skipped
with a plain line; each part shows the right animation on each actor at the right frame and
the text says which part plays; Stop (and the end of End) leaves the file exactly as it was:
the same animations on the rigs, no new action or NLA strip, every key the same, the frame
range and current frame, and an unkeyed pose edit; the same with IK Body Curve on (the rig
shows each part as it looks when that animation is on it); saving while it plays saves the
file as it was; Save/Export Set and Export OSF Clip stop it first and write the same clips as
without it. The timer itself is checked in a window by tools outside this test.
Prints one PASS/FAIL line per check and exits 1 on any failure.
"""
import importlib.util
import math
import os
import shutil
import sys
import tempfile
import traceback

import bpy
from mathutils import Quaternion, Vector

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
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


def add_creature(scene, race, model):
    scene.ssf_selected_race = race
    scene.ssf_selected_model = model
    before = set(bpy.data.objects)
    bpy.ops.scene_forge.import_model()
    new = [o for o in bpy.data.objects if o not in before]
    top = next(o for o in new if o.parent is None)
    arm = next(o for o in new if o.type == 'ARMATURE')
    return top, arm


def make_action(arm, name, keys):
    """An action keying every bone of arm: keys = {frame: {bone: degrees about X}}."""
    act = bpy.data.actions.new(name)
    x = Vector((1, 0, 0))
    for f, bends in keys.items():
        for b in arm.data.bones:
            d = bends.get(b.name, 0.0)
            q = Quaternion(x, math.radians(d))
            path = f'pose.bones["{b.name}"]'
            for i in range(4):
                fc = act.fcurves.find(path + ".rotation_quaternion", index=i) or \
                    act.fcurves.new(path + ".rotation_quaternion", index=i, action_group=b.name)
                fc.keyframe_points.insert(f, q[i])
            for i in range(3):
                fc = act.fcurves.find(path + ".location", index=i) or \
                    act.fcurves.new(path + ".location", index=i, action_group=b.name)
                fc.keyframe_points.insert(f, 0.0)
    return act


def fingerprint(scene):
    """Everything Play Set could change, rounded."""
    r = lambda v: tuple(round(x, 6) for x in v)
    acts = sorted((a.name, a.users, a.use_fake_user, a.id_root,
                   tuple(sorted((fc.data_path, fc.array_index, tuple(r(k.co) for k in fc.keyframe_points))
                                for fc in a.fcurves))) for a in bpy.data.actions)
    objs = []
    for o in sorted(scene.objects, key=lambda o: o.name):
        ad = o.animation_data
        row = [o.name, ad is not None, ad.action.name if ad and ad.action else None,
               len(ad.nla_tracks) if ad else 0, r(v for col in o.matrix_world for v in col)]
        if o.type == 'ARMATURE':
            row.append(tuple((p.name, r(p.location), r(p.rotation_quaternion), r(p.scale),
                              r(v for col in p.matrix for v in col)) for p in o.pose.bones))
        objs.append(tuple(row))
    return {"actions": acts, "objects": objs,
            "scene": (scene.frame_current, round(scene.frame_subframe, 4), scene.frame_start, scene.frame_end,
                      scene.use_preview_range, scene.frame_preview_start, scene.frame_preview_end,
                      sorted((m.name, m.frame) for m in scene.timeline_markers)),
            "counts": (len(bpy.data.actions), len(bpy.data.objects), len(bpy.data.curves))}


def close(a, b, tol=2e-6):
    """Equal, numbers within tol (evaluated matrices carry float noise)."""
    if isinstance(a, float) or isinstance(b, float):
        return isinstance(a, (int, float)) and isinstance(b, (int, float)) and abs(a - b) <= tol
    if isinstance(a, (tuple, list)) and isinstance(b, (tuple, list)):
        return len(a) == len(b) and all(close(x, y, tol) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(close(a[k], b[k], tol) for k in a)
    return a == b


def worst_gap(a, b, where=""):
    """(largest numeric difference, where, a, b) between two fingerprints."""
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        return (abs(a - b), where, a, b)
    if isinstance(a, dict):
        return max((worst_gap(a[k], b.get(k), f"{where}/{k}") for k in a), key=lambda t: t[0], default=(0, where, 0, 0))
    if isinstance(a, (tuple, list)) and isinstance(b, (tuple, list)):
        if len(a) != len(b):
            return (float("inf"), where + " length", len(a), len(b))
        name = a[0] if a and isinstance(a[0], str) else ""
        return max((worst_gap(x, y, f"{where}/{name or i}") for i, (x, y) in enumerate(zip(a, b))),
                   key=lambda t: t[0], default=(0, where, 0, 0))
    return (0, where, a, b) if a == b else (float("inf"), where, a, b)


def differs(a, b):
    out = [k for k in a if a[k] != b[k]]
    if "objects" in out:
        for x, y in zip(a["objects"], b["objects"]):
            if x != y:
                out.append([(i, str(u)[:300], str(v)[:300]) for i, (u, v) in enumerate(zip(x, y)) if u != v][:1])
    if "actions" in out:
        out += [(x[:4], y[:4]) for x, y in zip(a["actions"], b["actions"]) if x != y][:3]
    return out


def main():
    scratch = os.environ.get("LOCALAPPDATA", "")
    if "Temp" not in scratch and "tmp" not in scratch.lower():
        print("SKIP: LOCALAPPDATA must point at a scratch folder")
        return
    sys.path.insert(0, REPO)
    addon = load_addon()
    addon.register()
    ps, ik = addon.playset, addon.ikrig
    ctx = bpy.context
    scene = ctx.scene
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    gtop, grub = add_creature(scene, "LarvaA", "Grub.gltf")
    ltop, leech = add_creature(scene, "ParasiteA", "Heatleech.gltf")
    leech.location.x = 1.0
    scene.ssf_export_target = gtop.name
    actors = {t.name: a for t, _r, a, _v in addon.sets_bl.scene_actors(scene)}
    check("two actors: the grub (Target) is x, the Heatleech x2", actors.get(gtop.name) == "x"
          and actors.get(ltop.name) == "x2", actors)
    g = {"start": make_action(grub, "demo_1_start_x", {1: {"C_Spine8": 10}, 10: {"C_Spine8": 40}}),
         "loop": make_action(grub, "demo_1_loop_x", {1: {"C_Spine4": -20}, 8: {"C_Spine4": 20}}),
         "end": make_action(grub, "demo_1_end_x", {1: {"C_Neck": 30}, 6: {"C_Neck": 0}})}
    h = {"start": make_action(leech, "demo_1_start_x2", {1: {"C_spine3": 10}, 12: {"C_spine3": 30}}),
         "loop": make_action(leech, "demo_1_loop_x2", {1: {"C_body3": -15}, 8: {"C_body3": 15}})}
    own = make_action(grub, "grub_own", {1: {"C_Spine2": 5}, 30: {"C_Spine2": -5}})
    make_action(grub, "demo_2_start_x", {1: {}, 4: {"C_Spine8": 5}})
    grub.animation_data_create()
    grub.animation_data.action = own
    scene.frame_start, scene.frame_end = 5, 40
    scene.frame_set(17)
    grub.pose.bones["C_Spine5"].rotation_quaternion = Quaternion((0, 0, 1), math.radians(25))  # posed, not keyed
    ctx.view_layer.update()
    scene.ssf_set_name = "demo"
    scene.ssf_set_number = 1
    scene.ssf_play_loops = 2
    before = fingerprint(scene)

    # 1. The plan and the parts.
    st = ps.start(ctx, scene.ssf_play_loops, timer=False)
    parts = [(s["part"], s["pass"], s["of"], s["f0"], s["f1"]) for s in st["segs"]]
    check("the plan: Start, Loop twice, End; each part as long as its longest animation",
          parts == [("start", 1, 1, 1, 12), ("loop", 1, 2, 1, 8), ("loop", 2, 2, 1, 8), ("end", 1, 1, 1, 6)]
          and ps.length_frames(st) == 34, parts)
    check("a part an actor lacks is named in a plain line", any("has no End" in l and ltop.name in l for l in st["lines"]),
          st["lines"])
    seen, ok_cast, ok_pose = [], True, True
    for p in range(34):
        ps.show(st, p + 0.5)
        seg = st["segs"][st["seg"]]
        want_g, want_l = g[seg["part"]], h.get(seg["part"])
        fl = (want_l or own).fcurves.find('pose.bones["C_spine3"].rotation_quaternion', index=1) if want_l else None
        ok_cast &= grub.animation_data.action == own and leech.animation_data is None and (
            fl is None or abs(leech.pose.bones["C_spine3"].rotation_quaternion[1] - fl.evaluate(st["frame"])) < 1e-5)
        # the pose is the animation's own at that frame
        fc = want_g.fcurves.find('pose.bones["C_Spine8"].rotation_quaternion', index=1)
        ok_pose &= abs(grub.pose.bones["C_Spine8"].rotation_quaternion[1] - fc.evaluate(st["frame"])) < 1e-5
        text = ps.now_text(st)
        if not seen or seen[-1] != text.split(",")[0]:
            seen.append(text.split(",")[0])
    check("every frame: each actor shows its animation of the part playing (the Heatleech has none for End: it holds)",
          ok_cast and ok_pose)
    check("the line says which part is playing", seen == ["Playing demo_1: Start", "Playing demo_1: Loop 1 of 2",
                                                          "Playing demo_1: Loop 2 of 2", "Playing demo_1: End"], seen)
    during = fingerprint(scene)
    check("while playing: no new action or NLA strip, every key as it was",
          during["counts"] == before["counts"] and during["actions"] == before["actions"]
          and all(o[3] == 0 for o in during["objects"]) and during["scene"] == before["scene"],
          "no animation is put on a rig, the timeline does not move")
    check("after End it stops by itself", ps.show(st, 34.5) is False)
    ps.stop(ctx)
    after = fingerprint(scene)
    check("Stop: the file is exactly as before (animations on the rigs, keys, users, frame range, current "
          "frame, the unkeyed pose edit, no NLA, no new data)", after == before and not ps.playing(),
          differs(after, before))

    # 2. A set missing parts: plain lines, the rest still plays.
    scene.ssf_set_number = 2
    st = ps.start(ctx, 3, timer=False)
    check("a set with only a Start: Loop and End skipped with a plain line each",
          [s["part"] for s in st["segs"]] == ["start"]
          and any("No Loop animation of demo_2" in l for l in st["lines"])
          and any("No End animation of demo_2" in l for l in st["lines"]), st["lines"])
    ps.stop(ctx)
    scene.ssf_set_number = 3
    r = bpy.ops.scene_forge.play_set()
    check("a set not in the file: refused with a plain message, nothing changed",
          r == {'CANCELLED'} and fingerprint(scene) == before)
    scene.ssf_set_number = 1

    # 3. The buttons and the timer's start.
    r = bpy.ops.scene_forge.play_set()
    check("Play Set button starts it", r == {'FINISHED'} and ps.playing())
    r = bpy.ops.scene_forge.play_stop()
    check("Stop button puts it all back", r == {'FINISHED'} and not ps.playing() and fingerprint(scene) == before)

    # 4. Saving while it plays saves the file as it was.
    tmp = tempfile.mkdtemp(prefix="ssf_play_")
    try:
        ps.start(ctx, 2, timer=False)
        ps.show(ps._state, 20.5)
        path = os.path.join(tmp, "playing.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
        check("saving while it plays: it stops first and the file is as before", not ps.playing()
              and fingerprint(scene) == before)

        # 5. Export OSF Clip and Save/Export Set stop it first and write the same clips as without it.
        scene.ssf_custom_export_path = os.path.join(tmp, "a")
        scene.ssf_source_folder = os.path.join(tmp, "src_a")
        os.makedirs(scene.ssf_custom_export_path)
        os.makedirs(scene.ssf_source_folder)
        # Once first, so every animation of the set has been on its rig (Blender then counts it as
        # the rig's and the exporter carries its unused data in each clip: same as before Play Set).
        bpy.ops.scene_forge.save_export_set()
        shutil.rmtree(scene.ssf_custom_export_path)
        os.makedirs(scene.ssf_custom_export_path)
        scene.ssf_source_folder = os.path.join(tmp, "src_a2")
        os.makedirs(scene.ssf_source_folder)
        r1 = bpy.ops.scene_forge.save_export_set()
        clean = fingerprint(scene)
        ps.start(ctx, 2, timer=False)
        ps.show(ps._state, 15.5)
        scene.ssf_custom_export_path = os.path.join(tmp, "b")
        scene.ssf_source_folder = os.path.join(tmp, "src_b")
        os.makedirs(scene.ssf_custom_export_path)
        os.makedirs(scene.ssf_source_folder)
        r2 = bpy.ops.scene_forge.save_export_set()
        a_files = sorted(f for f in os.listdir(os.path.join(tmp, "a")) if f.endswith(".gltf"))
        b_files = sorted(f for f in os.listdir(os.path.join(tmp, "b")) if f.endswith(".gltf"))
        same = a_files == b_files and all(
            open(os.path.join(tmp, "a", f), "rb").read() == open(os.path.join(tmp, "b", f), "rb").read() for f in a_files)
        check("Save/Export Set while it plays: stops first, writes the same clips as without it, file as before",
              r1 == {'FINISHED'} and r2 == {'FINISHED'} and not ps.playing() and same and len(a_files) == 5
              and fingerprint(scene)["actions"] == clean["actions"], (r1, r2, a_files, b_files))
        ps.start(ctx, 2, timer=False)
        ps.show(ps._state, 25.5)
        scene.ssf_clip_naming = 'OWN'
        scene.ssf_export_filename = "own_clip"
        r = bpy.ops.scene_forge.export_clip()
        check("Export OSF Clip while it plays: stops first, exports the Target's own animation",
              r == {'FINISHED'} and not ps.playing() and grub.animation_data.action == own, r)
        scene.ssf_clip_naming = 'SET'
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # 6. With IK Body Curve on the grub: each part shows as it looks with that animation on.
    scene.frame_set(1)
    for o in ctx.view_layer.objects:
        o.select_set(False)
    ctx.view_layer.objects.active = grub
    for act in g.values():
        grub.animation_data.action = act
        scene.frame_set(1)
    grub.animation_data.action = g["start"]
    scene.frame_set(1)
    ik.add_controls(ctx, grub)
    for part in ("loop", "end"):     # key the handles in the other parts too, as posing them with IK on does
        grub.animation_data.action = g[part]
        for f in ik.keyed_frames(g[part]):
            scene.frame_set(f)
            ik.mute(grub, True)
            ctx.view_layer.update()
            basis = {p.name: p.matrix_basis.copy() for p in grub.pose.bones if not ik.is_control(p.name)}
            ik.mute(grub, False)
            ik.match_pose(ctx, grub, basis, key_frame=f)
    grub.animation_data.action = own
    scene.frame_set(17)
    ctx.view_layer.update()
    looks = {}
    for part, act in g.items():
        grub.animation_data.action = act
        for f in (1, 4):
            scene.frame_set(f)
            looks[(part, f)] = grub.pose.bones["C_Head"].matrix.copy()
    grub.animation_data.action = own
    scene.frame_set(17)
    ctx.view_layer.update()
    before_ik = fingerprint(scene)
    st = ps.start(ctx, 2, timer=False)
    worst = 0.0
    for p in range(34):
        ps.show(st, p + 0.5)
        key = (st["segs"][st["seg"]]["part"], st["frame"])
        if key in looks:
            worst = max(worst, (grub.pose.bones["C_Head"].matrix.translation - looks[key].translation).length)
    ps.stop(ctx)
    check("IK on: every part looks as it does with that animation on the rig", worst < 0.00001,
          f"{worst * 1000:.4f} mm")
    check("IK on: Stop leaves the file exactly as before (pose matrices to 0.000002)",
          close(fingerprint(scene), before_ik), worst_gap(fingerprint(scene), before_ik))


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)

failed = results.count(False)
print(f"PLAYSET {'PASS' if failed == 0 else 'FAIL'}: {len(results) - failed} passed, {failed} failed")
sys.stdout.flush()
os._exit(1 if failed else 0)
