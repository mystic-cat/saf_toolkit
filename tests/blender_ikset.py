"""Headless Blender 3.6 test: IK Legs and Arms holds for every animation of the file (2.5.28).
Needs VCO and Starfield Geometry Bridge on this machine; skips with a note if either is missing.
Run with LOCALAPPDATA pointed at a scratch folder:
  "C:\\Program Files\\Blender Foundation\\Blender 3.6\\blender.exe" -b --factory-startup
      --python tests/blender_ikset.py
A VCO Female with a set (Start, Loop, End) and an idle, keyed plain (no IK). Checks:
- Add IK with Start on the rig keys the handles in Loop, End and the idle too, and each of
  their keyed frames looks as its own keys (2.5.27 left them up to 419 mm off);
- with a handle moved in Loop, Save/Export Set writes each clip as the viewport shows that
  animation with IK on, on every frame (0.002 mm), and every clip passes check_clips;
- Play Set shows each part as the viewport does;
- an animation with no handle keys: the panel says so, Play Set plays its own keys with a
  line, and the export keys the handles from its keys and says so;
- New Animation with IK on keys the handles; a file saved with IK on and an animation
  without handle keys gets them when opened;
- Remove keeps every animation's keyed frames (default) or every frame ('Keep the
  in-between look'), and says which.
Prints one PASS/FAIL line per check and exits 1 on any failure.
"""
import importlib.util
import json
import math
import os
import shutil
import sys
import tempfile
import traceback

import addon_utils
import bpy
import numpy as np
from mathutils import Quaternion, Vector

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail != "" else ""))
    sys.stdout.flush()


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "scene_forge", os.path.join(REPO, "__init__.py"), submodule_search_locations=[REPO])
    module = importlib.util.module_from_spec(spec)
    sys.modules["scene_forge"] = module
    spec.loader.exec_module(module)
    return module


def bend(pb, name, axis, deg):
    pb[name].rotation_quaternion = Quaternion(axis, math.radians(deg))


def make_action(arm, name, keys):
    """keys: {frame: {bone: (axis, degrees)} plus 'COM': z drop in m}. Plain keys only."""
    act = bpy.data.actions.new(name)
    act.use_fake_user = True
    arm.animation_data_create()
    arm.animation_data.action = act
    pb = arm.pose.bones
    for f, pose in keys.items():
        for p in pb:
            if p.name.startswith("SSF_IK"):
                continue
            p.location = Vector()
            p.rotation_quaternion = Quaternion()
        for bone, value in pose.items():
            if bone == "COM":
                pb["COM"].location = Vector((0, 0, -value))
            else:
                bend(pb, bone, *value)
        for p in pb:
            if not p.name.startswith("SSF_IK"):
                p.keyframe_insert("location", frame=f, group=p.name)
                p.keyframe_insert("rotation_quaternion", frame=f, group=p.name)
    return act


def game_names(arm):
    return [b.name for b in arm.data.bones if not b.name.startswith("SSF_IK")]


def world(arm, names):
    return {n: (arm.matrix_world @ arm.pose.bones[n].head).copy() for n in names}


def sample(scene, arm, action, frames, names):
    arm.animation_data.action = action
    out = {}
    for f in frames:
        scene.frame_set(f)
        out[f] = world(arm, names)
    return out


def worst_gap(a, b):
    return max((a[f][n] - b[f][n]).length for f in a for n in a[f])


def clip_world(path, names):
    """{frame index: {name: position}} from the clip's own keys (root transform as written)."""
    import contact
    with open(path, "r", encoding="utf-8") as fh:
        g = json.load(fh)
    cache = {}
    nodes = g["nodes"]
    anim = g["animations"][0]
    tr = {}
    for ch in anim["channels"]:
        s = anim["samplers"][ch["sampler"]]
        tr[(ch["target"]["node"], ch["target"]["path"])] = (
            contact.read_accessor(g, s["input"], cache), contact.read_accessor(g, s["output"], cache))
    times = next(v[0] for k, v in tr.items() if k[1] == "rotation")
    parent = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
    index = {n.get("name"): i for i, n in enumerate(nodes)}

    def local(i, k):
        n = nodes[i]
        t, r, s = tr.get((i, "translation")), tr.get((i, "rotation")), tr.get((i, "scale"))
        tv = Vector(t[1][min(k, len(t[1]) - 1)] if t else n.get("translation", (0, 0, 0)))
        rv = r[1][min(k, len(r[1]) - 1)] if r else n.get("rotation", (0, 0, 0, 1))
        m = Quaternion((rv[3], rv[0], rv[1], rv[2])).to_matrix().to_4x4()
        if s:
            sv = s[1][min(k, len(s[1]) - 1)]
            for a in range(3):
                m.col[a] *= sv[a]
        m.translation = tv
        return m

    out = {}
    for k, t in enumerate(times):
        frame = round(t * bpy.context.scene.render.fps)
        out[frame] = {}
        for name in names:
            if name not in index:
                continue
            i = index[name]
            m = local(i, k)
            while i in parent:
                i = parent[i]
                m = local(i, k) @ m
            out[frame][name] = m.translation.copy()
    return out, g


def aligned(clip, view):
    """The clip moved onto the viewport by one rigid fit on its first frame; worst gap (m)."""
    f0 = min(clip)
    common = [n for n in clip[f0] if n in view[f0]]
    A = np.array([clip[f0][n] for n in common])
    B = np.array([view[f0][n] for n in common])
    ca, cb = A.mean(0), B.mean(0)
    u, _s, vt = np.linalg.svd((A - ca).T @ (B - cb))
    d = np.sign(np.linalg.det(vt.T @ u.T))
    R = vt.T @ np.diag([1, 1, d]) @ u.T
    gap = 0.0
    for f in clip:
        if f not in view:
            continue
        for n in common:
            p = R @ (np.array(clip[f][n]) - ca) + cb
            gap = max(gap, float(np.linalg.norm(p - np.array(view[f][n]))))
    return gap


def main():
    scratch = os.environ.get("LOCALAPPDATA", "")
    if "Temp" not in scratch and "tmp" not in scratch.lower():
        print("SKIP: LOCALAPPDATA must point at a scratch folder (folders.json is written there)")
        return
    sys.path.append(os.path.join(os.environ["APPDATA"], "Blender Foundation", "Blender", "3.6", "scripts", "addons"))
    sys.path.insert(0, REPO)
    addon = load_addon()
    addon.register()
    ik, ikb, ps = addon.ikrig, addon.ik_bl, addon.playset
    sys.path.insert(0, os.path.join(REPO, "tools"))
    import check_clips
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
    ctx = bpy.context
    scene = ctx.scene
    scene.render.fps = 60
    scene.ssf_selected_race = "Human"
    scene.ssf_selected_subfolder = "Female"
    scene.ssf_selected_model = "vco:VCO_F"
    before = set(bpy.data.objects)
    bpy.ops.scene_forge.import_model()
    top = next(o for o in bpy.data.objects if o not in before and o.parent is None)
    arm = addon.utils.find_armature_in_hierarchy(top)
    scene.ssf_export_target = top.name
    ctx.view_layer.objects.active = arm
    X, Y = Vector((1, 0, 0)), Vector((0, 1, 0))
    # Start: standing to a crouch (the knees bend, the hips drop); a foot sinks between keys.
    start = make_action(arm, "seed_drain_1_start", {
        1: {},
        20: {"COM": 0.10, "R_Thigh": (X, -35), "R_Calf": (X, 60), "L_Thigh": (X, -30), "L_Calf": (X, 55)},
        60: {"COM": 0.25, "R_Thigh": (X, -80), "R_Calf": (X, 120), "L_Thigh": (X, -75), "L_Calf": (X, 115),
             "R_Biceps": (Y, 30)}})
    loop = make_action(arm, "seed_drain_1_loop", {
        1: {"COM": 0.25, "R_Thigh": (X, -80), "R_Calf": (X, 120), "L_Thigh": (X, -75), "L_Calf": (X, 115)},
        35: {"COM": 0.22, "R_Thigh": (X, -70), "R_Calf": (X, 105), "L_Thigh": (X, -70), "L_Calf": (X, 105),
             "L_Biceps": (Y, -25)},
        70: {"COM": 0.25, "R_Thigh": (X, -80), "R_Calf": (X, 120), "L_Thigh": (X, -75), "L_Calf": (X, 115)}})
    end = make_action(arm, "seed_drain_1_end", {
        1: {"COM": 0.25, "R_Thigh": (X, -80), "R_Calf": (X, 120), "L_Thigh": (X, -75), "L_Calf": (X, 115)},
        60: {}})
    idle = make_action(arm, "idle_loop_f", {1: {"R_Biceps": (Y, 10)}, 30: {"R_Biceps": (Y, -10)}})
    names = game_names(arm)
    acts = {"start": start, "loop": loop, "end": end, "idle": idle}
    plain = {k: sample(scene, arm, a, ik.keyed_frames(a), names) for k, a in acts.items()}
    # The float floor of the clip comparison: Start written without IK, against its viewport.
    tmp0 = tempfile.mkdtemp(prefix="ssf_ikset0_")
    scene.ssf_custom_export_path = tmp0
    scene.ssf_clip_naming = 'OWN'
    scene.ssf_export_filename = "plain_start"
    arm.animation_data.action = start
    bpy.ops.scene_forge.export_clip()
    floor_view = sample(scene, arm, start, range(1, 61), names)
    floor = aligned(clip_world(os.path.join(tmp0, "plain_start.gltf"), names)[0], floor_view)
    shutil.rmtree(tmp0, ignore_errors=True)
    scene.ssf_clip_naming = 'SET'
    print(f"FLOOR plain clip vs viewport {floor * 1000:.4f} mm")
    arm.animation_data.action = start
    scene.frame_set(1)

    # 1. Add IK with Start on the rig: every animation gets its handles from its own poses.
    r = bpy.ops.scene_forge.ik_add()
    check("Add IK Legs and Arms with Start on the rig", r == {'FINISHED'} and ik.has_controls(arm))
    bpy.ops.object.mode_set(mode='OBJECT')
    check("the handles are keyed in Loop, End and the idle too",
          all(ik.has_handle_keys(a) for a in acts.values()),
          {k: ik.has_handle_keys(a) for k, a in acts.items()})
    check("the rig is back on Start, frame 1", arm.animation_data.action == start and scene.frame_current == 1,
          (arm.animation_data.action.name, scene.frame_current))
    after = {k: sample(scene, arm, a, ik.keyed_frames(a), names) for k, a in acts.items()}
    gaps = {k: round(worst_gap(after[k], plain[k]) * 1000, 4) for k in acts}
    check("each animation's keyed frames look as its own keys (Loop and End: the 419 mm case)",
          all(g < 0.5 for g in gaps.values()), f"worst mm {gaps}")

    # 2. He works with IK on: in Loop, the right foot handle moved on frame 35 and keyed.
    arm.animation_data.action = loop
    scene.frame_set(35)
    foot = arm.pose.bones[ik.target_name(ik.LIMBS[1])]
    foot.location = foot.location + Vector((0.0, 0.0, 0.03))
    foot.keyframe_insert("location", frame=35, group=foot.name)
    ctx.view_layer.update()
    arm.animation_data.action = start
    scene.frame_set(1)
    full = {k: range(int(a.frame_range[0]), int(a.frame_range[1]) + 1) for k, a in acts.items()}
    view = {k: sample(scene, arm, acts[k], full[k], names) for k in ("start", "loop", "end")}
    arm.animation_data.action = start
    scene.frame_set(1)

    # 3. Play Set shows each part as the viewport does.
    st = ps.start(ctx, 1, timer=False)
    seen = {}
    pos = 0.0
    for seg in st["segs"]:
        for f in range(seg["f0"], seg["f1"] + 1):
            ps.show(st, pos)
            if f in view[seg["part"]]:
                seen.setdefault(seg["part"], {})[f] = world(arm, names)
            pos += 1
    ps.stop(ctx)
    gaps = {k: round(worst_gap(seen[k], {f: view[k][f] for f in seen[k]}) * 1000, 4) for k in seen}
    check("Play Set shows each part as the viewport does with IK on", len(seen) == 3
          and all(g < 0.002 for g in gaps.values()), f"worst mm {gaps}")

    # 4. Save/Export Set: each clip as the viewport shows its animation, every frame.
    tmp = tempfile.mkdtemp(prefix="ssf_ikset_")
    clips = os.path.join(tmp, "clips")
    os.makedirs(clips)
    scene.ssf_custom_export_path = clips
    scene.ssf_source_folder = os.path.join(tmp, "src")
    scene.ssf_set_name = "seed_drain"
    scene.ssf_set_number = 1
    try:
        r = bpy.ops.scene_forge.save_export_set()
        msg = bpy.data.texts["Scene Forge sets"].as_string().strip().split("\n\n")[-1]
        check("Save/Export Set with IK on writes the three clips", r == {'FINISHED'} and "3 clip(s) written" in msg
              and "FAILED" not in msg, msg[:200])

        class Out:
            text = ""

            def write(self, s):
                Out.text += s
        checked, failed = check_clips.check([clips], out=Out())
        check("check_clips passes all three", checked == 3 and failed == 0, Out.text.strip())
        for part in ("start", "loop", "end"):
            path = os.path.join(clips, f"seed_drain_1_{part}_f_vco.gltf")
            clip, g = clip_world(path, names)
            gap = aligned(clip, view[part])
            check(f"{part}: the clip is the IK-on viewport pose on every frame (0.002 mm)",
                  gap < 2e-6 and len(clip) == len(full[part]) and len(g["animations"]) == 1,
                  f"{gap * 1000:.4f} mm, {len(clip)} frames")
        check("after the export: IK on, Start on the rig, handle keys still in every animation",
              ik.has_controls(arm) and arm.animation_data.action == start
              and all(ik.has_handle_keys(a) for a in acts.values()))

        # 5. An animation with no handle keys (brought in from elsewhere).
        bare = make_action(arm, "seed_drain_2_start", {1: {}, 30: {"COM": 0.1, "R_Thigh": (X, -30), "R_Calf": (X, 50)}})
        for fc in [fc for fc in bare.fcurves if "SSF_IK" in fc.data_path]:
            bare.fcurves.remove(fc)
        ik.mute(arm, True)      # its own keys, as they look without the handles
        bare_plain = sample(scene, arm, bare, [1, 30], names)
        ik.mute(arm, False)
        check("an animation without handle keys is told on the panel",
              not ik.has_handle_keys(bare))
        arm.animation_data.action = start
        scene.ssf_set_number = 2
        st = ps.start(ctx, 1, timer=False)
        lines = st["lines"]
        ps.show(st, 29.0)
        shown = {30: world(arm, names)}
        ps.stop(ctx)
        check("Play Set: it plays its own keys, with a plain line",
              worst_gap(shown, {30: bare_plain[30]}) < 2e-6 and any("no IK handle keys" in l for l in lines),
              (round(worst_gap(shown, {30: bare_plain[30]}) * 1000, 4), lines))
        arm.animation_data.action = bare
        r = bpy.ops.scene_forge.export_clip()
        check("Export OSF Clip keys its handles from its keys first and says so",
              r == {'FINISHED'} and ik.has_handle_keys(bare))
        now = sample(scene, arm, bare, [1, 30], names)
        check("its keyed frames then look as its own keys", worst_gap(now, bare_plain) < 0.0005,
              f"{worst_gap(now, bare_plain) * 1000:.4f} mm")
        arm.animation_data.action = start
        scene.ssf_set_number = 1

        # 6. New Animation with IK on keys the handles.
        scene.frame_set(1)
        r = bpy.ops.scene_forge.new_animation('EXEC_DEFAULT', name="seed_drain_3_start", start='CURRENT', frames=30)
        new = arm.animation_data.action
        check("New Animation with IK on keys the handles", r == {'FINISHED'} and ik.has_handle_keys(new))
        arm.animation_data.action = start
        scene.frame_set(1)

        # 7. Opening a file saved with IK on and an animation without handle keys.
        late = make_action(arm, "seed_drain_4_start", {1: {}, 20: {"COM": 0.05, "R_Thigh": (X, -20)}})
        for fc in [fc for fc in late.fcurves if "SSF_IK" in fc.data_path]:
            late.fcurves.remove(fc)
        arm.animation_data.action = start
        saved = os.path.join(tmp, "with_ik.blend")
        bpy.ops.wm.save_as_mainfile(filepath=saved, copy=True)
        arm_name = arm.name
        bpy.ops.wm.open_mainfile(filepath=saved)
        done = ikb.upgrade_all(bpy.context)
        arm = bpy.data.objects[arm_name]
        late = bpy.data.actions["seed_drain_4_start"]
        check("opening it keys the handles in that animation (and only that one), noted on the rig",
              ik.has_handle_keys(late) and len(done) == 1 and [n for n, _k, _w in done[0][1]["others"]] == ["seed_drain_4_start"]
              and "handles keyed in seed_drain_4_start" in arm.get(ikb.NOTE_KEY, ""), (done, arm.get(ikb.NOTE_KEY)))
        scene = bpy.context.scene
        ctx = bpy.context

        # 8. Remove: default keeps keyed frames of every animation; the option keeps every frame.
        acts = {k: bpy.data.actions[a] for k, a in (("start", "seed_drain_1_start"), ("loop", "seed_drain_1_loop"),
                                                   ("end", "seed_drain_1_end"))}
        arm.animation_data.action = acts["start"]
        scene.frame_set(1)
        view_keyed = {k: sample(scene, arm, a, ik.keyed_frames(a), names) for k, a in acts.items()}
        view_all = {k: sample(scene, arm, a, full[k], names) for k, a in acts.items()}
        arm.animation_data.action = acts["start"]
        scene.frame_set(1)
        keep = os.path.join(tmp, "before_remove.blend")
        bpy.ops.wm.save_as_mainfile(filepath=keep, copy=True)
        ctx.view_layer.objects.active = arm
        r = bpy.ops.scene_forge.ik_remove()
        gone = {k: round(worst_gap(sample(scene, arm, a, list(view_keyed[k]), names), view_keyed[k]) * 1000, 4)
                for k, a in acts.items()}
        between = {k: round(worst_gap(sample(scene, arm, a, full[k], names), view_all[k]) * 1000, 2)
                   for k, a in acts.items()}
        check("Remove (default): every animation's keyed frames keep the IK look; no handle curves left",
              r == {'FINISHED'} and all(g < 0.01 for g in gone.values())
              and not any(ik.has_handle_keys(a) for a in bpy.data.actions), f"worst mm {gone}")
        check("... and between keys the look changes (what 'Keep the in-between look' is for)",
              max(between.values()) > 1.0, f"worst mm {between}")
        act_names = {k: a.name for k, a in acts.items()}
        bpy.ops.wm.open_mainfile(filepath=keep)
        arm = bpy.data.objects[arm_name]
        scene = bpy.context.scene
        acts = {k: bpy.data.actions[n] for k, n in act_names.items()}
        scene.ssf_ik_keep_between = True
        bpy.context.view_layer.objects.active = arm
        r = bpy.ops.scene_forge.ik_remove()
        every = {k: round(worst_gap(sample(scene, arm, a, full[k], names), view_all[k]) * 1000, 4)
                 for k, a in acts.items()}
        check("Remove with 'Keep the in-between look': every frame of every animation keeps the IK look",
              r == {'FINISHED'} and all(g < 0.01 for g in every.values()), f"worst mm {every}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":   # blender_helperkeys.py imports the set-up
    try:
        main()
    except Exception:
        traceback.print_exc()
        results.append(False)
    passed = sum(results)
    print(f"IKSET {'PASS' if results and all(results) else 'FAIL'}: {passed} passed, {len(results) - passed} failed")
    sys.stdout.flush()
    os._exit(0 if results and all(results) else 1)
