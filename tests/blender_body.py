"""Headless Blender 3.6 test of IK Body Curve on the Xenogrub (every LarvaA model) and the Heatleech.
Run (factory settings; LOCALAPPDATA pointed at a scratch folder):
  $env:LOCALAPPDATA = '<scratch>'
  "C:\\Program Files\\Blender Foundation\\Blender 3.6\\blender.exe" -b --factory-startup
      --python tests/blender_body.py
Checks: the body is found from the names and the tree (two halves from the middle, the head
half, the Heatleech's two tail tips); adding moves nothing on keyed frames; the curve objects
are hidden and outside the actor; curling the grub bends the half smoothly with every bone
keeping its length and the other half still; turning the Head handle turns only the head;
Body carries and turns the whole creature; Export OSF Clip writes every bone where the
viewport shows it with the body curve on (the open question: does Spline IK survive the
export bake), and the same check fails on the plain keys; no control bone or curve reaches the
clip; Remove keeps the look and takes the curves away; a saved pose applies with it on; it
survives save and reopen; lifting the Heatleech's head and tail lifts them with the tail
tips attached; every LarvaA model takes it; a rig that is no game creature is refused.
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

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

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


def snapshot(arm, names):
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


def import_creature(scene, race, model):
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for act in list(bpy.data.actions):
        bpy.data.actions.remove(act)
    for cu in list(bpy.data.curves):
        bpy.data.curves.remove(cu)
    scene.ssf_selected_race = race
    scene.ssf_selected_model = model
    before = set(bpy.data.objects)
    res = bpy.ops.scene_forge.import_model()
    tops = [o for o in bpy.data.objects if o not in before and o.parent is None]
    top = tops[0]
    arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
    scene.ssf_export_target = top.name
    ctx = bpy.context
    for o in ctx.view_layer.objects:
        o.select_set(False)
    ctx.view_layer.objects.active = arm
    arm.select_set(True)
    return res, top, arm


def gltf_positions(path, names):
    """{name: [Vector per sampled frame]}: node world positions from the clip's own keys."""
    import contact
    with open(path, "r", encoding="utf-8") as fh:
        gltf = json.load(fh)
    cache = {}
    nodes = gltf["nodes"]
    anim = gltf["animations"][0]
    tracks = {}
    count = 0
    for ch in anim["channels"]:
        s = anim["samplers"][ch["sampler"]]
        vals = contact.read_accessor(gltf, s["output"], cache)
        tracks[(ch["target"]["node"], ch["target"]["path"])] = vals
        count = max(count, len(vals))
    parent = {}
    for i, n in enumerate(nodes):
        for c in n.get("children", []):
            parent[c] = i

    def local(i, k):
        n = nodes[i]
        t = tracks.get((i, "translation"))
        r = tracks.get((i, "rotation"))
        s = tracks.get((i, "scale"))
        tv = Vector(t[min(k, len(t) - 1)] if t else n.get("translation", (0, 0, 0)))
        rv = r[min(k, len(r) - 1)] if r else n.get("rotation", (0, 0, 0, 1))
        sv = s[min(k, len(s) - 1)] if s else n.get("scale", (1, 1, 1))
        m = Quaternion((rv[3], rv[0], rv[1], rv[2])).to_matrix().to_4x4()
        for a in range(3):
            m.col[a] *= sv[a]
        m.translation = tv
        return m

    index = {n.get("name"): i for i, n in enumerate(nodes)}
    out = {}
    for name in names:
        if name not in index:
            continue
        frames = []
        for k in range(count):
            i = index[name]
            m = local(i, k)
            while i in parent:
                i = parent[i]
                m = local(i, k) @ m
            frames.append(m.translation.copy())
        out[name] = frames
    return out, gltf


def rigid_fit(a, b):
    """Best rotation + shift taking point list a onto b (Kabsch); returns the worst residual (m)."""
    A, B = np.array(a), np.array(b)
    ca, cb = A.mean(0), B.mean(0)
    u, _s, vt = np.linalg.svd((A - ca).T @ (B - cb))
    d = np.sign(np.linalg.det(vt.T @ u.T))
    rot = vt.T @ np.diag([1, 1, d]) @ u.T
    res = (rot @ (A - ca).T).T + cb - B
    return float(np.max(np.linalg.norm(res, axis=1)))


def axes(arm, segs):
    """Forward (tail to head), up (world up) and side, in the rig's pose space."""
    bones = arm.data.bones
    fwd = (bones[segs[0]["end"]].head_local - bones[segs[1]["end"]].head_local).normalized()
    up = (arm.matrix_world.inverted().to_3x3() @ Vector((0, 0, 1))).normalized()
    up = (up - fwd * up.dot(fwd)).normalized()
    return fwd, up, fwd.cross(up).normalized()


def keyed_anim(ctx, arm, names, poses, name):
    """An action with every game bone keyed on each frame of poses ({frame: {bone: (axis, deg)}})."""
    pb = arm.pose.bones
    if arm.animation_data is None:
        arm.animation_data_create()
    act = bpy.data.actions.new(name)
    arm.animation_data.action = act
    for f, bends in sorted(poses.items()):
        ctx.scene.frame_set(f)
        for n in names:
            pb[n].rotation_mode = 'QUATERNION'
            pb[n].location = (0, 0, 0)
            pb[n].rotation_quaternion = (1, 0, 0, 0)
        for n, (axis, deg) in bends.items():
            pb[n].rotation_quaternion = Quaternion(axis, math.radians(deg))
        for n in names:
            pb[n].keyframe_insert("location", frame=f, group=n)
            pb[n].keyframe_insert("rotation_quaternion", frame=f, group=n)
    return act


def move(ctx, pbone, delta):
    pbone.matrix = Matrix.Translation(delta) @ pbone.matrix
    ctx.view_layer.update()


def turn(ctx, pbone, axis, deg):
    m = pbone.matrix.copy()
    piv = Matrix.Translation(m.translation)
    pbone.matrix = piv @ Matrix.Rotation(math.radians(deg), 4, axis) @ piv.inverted() @ m
    ctx.view_layer.update()


def bends(arm, seg, body):
    """Angles (deg) between successive helper bones of a segment."""
    pb = arm.pose.bones
    n = len(seg["groups"]) - 1
    dirs = [(pb[body.helper_name(seg, i)].tail - pb[body.helper_name(seg, i)].head).normalized() for i in range(n)]
    return [math.degrees(dirs[i].angle(dirs[i + 1], 0.0)) for i in range(n - 1)]


def lengths(arm, seg, body):
    pb = arm.pose.bones
    return [pb[body.helper_name(seg, i)].length for i in range(len(seg["groups"]) - 1)]


def joints(arm, seg):
    pb = arm.pose.bones
    return [pb[g[0]].head.copy() for g in seg["groups"]]


def export_check(ctx, arm, body, ik, names, frames, label):
    """Export the action with the body curve on; the clip against the viewport, every frame."""
    scene = ctx.scene
    pb = arm.pose.bones
    action = arm.animation_data.action
    viewport, plain = {}, {}
    for f in frames:
        scene.frame_set(f)
        viewport[f] = {n: pb[n].head.copy() for n in names}
    ik.mute(arm, True)
    for f in frames:
        scene.frame_set(f)
        plain[f] = {n: pb[n].head.copy() for n in names}
    ik.mute(arm, False)
    scene.frame_set(frames[0])
    curves_before = sorted((fc.data_path, fc.array_index, len(fc.keyframe_points)) for fc in action.fcurves)
    tmp = tempfile.mkdtemp(prefix="ssf_body_")
    try:
        scene.ssf_custom_export_path = tmp
        scene.ssf_clip_naming = 'OWN'
        scene.ssf_export_filename = "body_clip"
        scene.ssf_contact_pivot = False
        r = bpy.ops.scene_forge.export_clip()
        path = os.path.join(tmp, "body_clip.gltf")
        check(f"{label}: Export OSF Clip with the body curve on", r == {'FINISHED'} and os.path.isfile(path))
        pos, gltf = gltf_positions(path, names)
        node_names = [n.get("name", "") for n in gltf["nodes"]]
        check(f"{label}: no control bone and no curve in the clip",
              not any(n.startswith(ik.CONTROL_PREFIX) for n in node_names),
              [n for n in node_names if n.startswith("SSF")][:5])
        shared = [n for n in names if n in pos]
        count = len(next(iter(pos.values())))
        check(f"{label}: the clip has every frame and every bone", count == len(frames) and len(shared) == len(names),
              (count, len(frames), len(shared), len(names)))
        a = [tuple(viewport[f][n]) for k, f in enumerate(frames) for n in shared]
        b = [tuple(pos[n][k]) for k, f in enumerate(frames) for n in shared]
        err = rigid_fit(a, b)
        check(f"{label}: the clip puts every bone where the viewport shows it, every frame "
              "(Spline IK survives the export bake)", err < 0.0005,
              f"worst {err * 1000:.4f} mm over {len(shared)} bones x {len(frames)} frames")
        a2 = [tuple(plain[f][n]) for f in frames for n in shared]
        err2 = rigid_fit(a2, b)
        check(f"{label}: the same check fails against the plain keys (it would catch an export without the curve)",
              err2 > 0.005, f"worst {err2 * 1000:.1f} mm")
        check(f"{label}: after the export his action, the curves and the constraints are as they were",
              arm.animation_data.action == action and action.name == "body_clip"
              and sorted((fc.data_path, fc.array_index, len(fc.keyframe_points)) for fc in action.fcurves) == curves_before
              and len(body.curves_of(arm)) >= 2 and all(not c.mute for p in pb for c in p.constraints)
              and not any(k.startswith("SSF_TMP_") for k in bpy.data.actions.keys()))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    scratch = os.environ.get("LOCALAPPDATA", "")
    if "Temp" not in scratch and "tmp" not in scratch.lower():
        print("SKIP: LOCALAPPDATA must point at a scratch folder (folders.json is written there)")
        return
    sys.path.insert(0, REPO)
    addon = load_addon()
    addon.register()
    ik, body = addon.ikrig, addon.bodyrig
    ctx = bpy.context
    scene = ctx.scene

    # 1. The Xenogrub (LarvaA Grub): found from names and tree.
    res, top, arm = import_creature(scene, "LarvaA", "Grub.gltf")
    check("Grub imported", 'FINISHED' in res)
    segs = body.find(arm)
    check("the grub's body: the head half and the tail half from the middle",
          [s["key"] for s in segs] == ["Head", "Tail"]
          and segs[0]["bones"] == ["C_Spine7", "C_Spine8", "C_Spine9", "C_Neck", "C_Head"]
          and segs[1]["bones"] == ["C_Spine6", "C_Spine5", "C_Spine4", "C_Spine3", "C_Spine2", "C_Spine1",
                                   "C_Spine", "C_hips", "C_hips1"]
          and ["C_Spine", "C_hips"] in segs[1]["groups"],
          [(s["key"], s["bones"]) for s in segs])
    names = [b.name for b in arm.data.bones]
    pb = arm.pose.bones
    fwd, up, side = axes(arm, segs)
    rest_heads = {n: arm.data.bones[n].head_local.copy() for n in names}

    # A keyed animation (two keyed poses), the body curve added between the keys.
    x = Vector((1, 0, 0))
    act = keyed_anim(ctx, arm, names, {1: {"C_Spine8": (x, 12), "C_Spine4": (x, -10), "C_Neck": (x, 8)},
                                       20: {"C_Spine9": (x, -15), "C_Spine3": (x, 12), "C_hips1": (x, 20)}},
                     "body_clip")
    scene.frame_set(10)
    keyed = {}
    for f in (1, 20):
        scene.frame_set(f)
        keyed[f] = snapshot(arm, names)
    scene.frame_set(10)
    r = bpy.ops.scene_forge.ik_add()
    check("Add IK Body Curve on the grub", r == {'FINISHED'} and ik.has_controls(arm) and body.is_body(arm)
          and arm.data.bones.active is not None and arm.data.bones.active.name == body.BODY)
    curves = body.curves_of(arm)
    check("two hidden curve objects, outside the actor (the export never sees them)",
          len(curves) == 2 and all(c.hide_get() and c.parent is None and c.hide_render for c in curves),
          [c.name for c in curves])
    kept = (0.0, 0.0)
    for f in (1, 20):
        scene.frame_set(f)
        kept = ik._most(kept, worst(arm, keyed[f], names))
    check("adding moves nothing on the keyed frames", kept < (0.00001, 0.01), fmt(kept))
    handles = body.handle_names(segs)
    check("the orange handles: Body, Head, Head_Mid, Tail, Tail_Mid",
          handles == [body.BODY, "SSF_IK_Head", "SSF_IK_Head_Mid", "SSF_IK_Tail", "SSF_IK_Tail_Mid"]
          and all(pb[h].bone_group and pb[h].bone_group.name == ik.GROUP and not arm.data.bones[h].hide for h in handles)
          and all(arm.data.bones[b.name].hide for b in arm.data.bones if ik.is_control(b.name) and b.name not in handles))

    # Curl the grub: the head round to one side (Head handle swung 120 degrees round the
    # body's middle, its Mid handle 60 degrees).
    scene.frame_set(1)
    before = snapshot(arm, names)
    base_len = {s["key"]: lengths(arm, s, body) for s in segs}
    centre = pb[body.BODY].head.copy()
    for h, deg in (("SSF_IK_Head", 120), ("SSF_IK_Head_Mid", 60)):
        p = pb[h].head - centre
        target = Matrix.Rotation(math.radians(deg), 3, up) @ p
        move(ctx, pb[h], target - p)
    b = bends(arm, segs[0], body)
    stretch = max(abs(x - y) for x, y in zip(lengths(arm, segs[0], body), base_len["Head"]))
    tail_still = max((pb[n].matrix.translation - before[n].translation).length for n in segs[1]["bones"])
    head_moved = (pb["C_Head"].head - before["C_Head"].translation).length
    check("curl the grub: the head half bends smoothly round (no joint takes it all), every bone keeps "
          "its length, the tail half stays", sum(b) > 45 and max(b) < 0.6 * sum(b) and stretch < 0.00001
          and tail_still < 0.00001 and head_moved > 0.05,
          f"bends {[round(v, 1) for v in b]} deg (total {sum(b):.0f}); length change {stretch * 1000:.4f} mm; "
          f"head moved {head_moved * 1000:.0f} mm; tail half {tail_still * 1000:.4f} mm")
    on_curve = (pb["C_Head"].head - pb[body.helper_name(segs[0], len(segs[0]['groups']) - 2)].tail).length
    check("the head sits on the end of the curve", on_curve < 0.002, f"{on_curve * 1000:.3f} mm")
    curled = snapshot(arm, names)

    # Turning the Head handle turns only the head (and what hangs on it); the spine stays.
    spine = [n for n in segs[0]["bones"] if n != "C_Head"] + segs[1]["bones"]
    ok_turn, detail = True, []
    for axis in ((1, 0, 0), (0, 1, 0), (0, 0, 1)):
        keep = pb["SSF_IK_Head"].matrix.copy()
        q0 = pb["C_Head"].matrix.to_quaternion()
        turn(ctx, pb["SSF_IK_Head"], Vector(axis), 90)
        moved = max((pb[n].matrix.translation - curled[n].translation).length for n in spine + ["C_Head"])
        turned = [math.degrees(pb[n].matrix.to_quaternion().rotation_difference(curled[n].to_quaternion()).angle)
                  for n in spine]
        hd = math.degrees(q0.rotation_difference(pb["C_Head"].matrix.to_quaternion()).angle)
        mouth = (pb["L_Mouth1"].head - curled["L_Mouth1"].translation).length
        ok_turn &= moved < 0.00001 and max(turned) < 0.01 and abs(hd - 90) < 0.1 and mouth > 0.001
        detail.append(f"{axis}: head {hd:.1f} deg, spine {moved * 1000:.4f} mm / {max(turned):.3f} deg")
        pb["SSF_IK_Head"].matrix = keep
        ctx.view_layer.update()
    check("turning the Head handle 90 deg on each axis turns only the head; the spine stays", ok_turn, "; ".join(detail))

    # Body carries and turns the whole creature.
    move(ctx, pb[body.BODY], up * 0.05 + side * 0.03)
    shifted = max((pb[n].matrix.translation - curled[n].translation - (up * 0.05 + side * 0.03)).length for n in names)
    move(ctx, pb[body.BODY], -(up * 0.05 + side * 0.03))
    turn(ctx, pb[body.BODY], up, 90)
    err = rigid_fit([tuple(curled[n].translation) for n in names], [tuple(pb[n].head) for n in names])
    spun = (pb["C_Head"].head - curled["C_Head"].translation).length
    turn(ctx, pb[body.BODY], up, -90)
    check("Body: G carries the whole grub, R turns the whole grub (its shape kept)",
          shifted < 0.00001 and err < 0.00001 and spun > 0.05,
          f"move off {shifted * 1000:.4f} mm; turn keeps the shape to {err * 1000:.4f} mm, head swung {spun * 1000:.0f} mm")

    # The Head handle pushed in towards the middle: the body keeps its length (no crush).
    keep = pb["SSF_IK_Head"].matrix.copy()
    move(ctx, pb["SSF_IK_Head"], (centre - pb["SSF_IK_Head"].head) * 0.5)
    stretch = max(abs(x - y) for x, y in zip(lengths(arm, segs[0], body), base_len["Head"]))
    finite = all(all(math.isfinite(v) for v in pb[n].head) for n in names)
    check("the Head handle pushed in: no bone squashed or stretched", stretch < 0.00001 and finite,
          f"length change {stretch * 1000:.4f} mm")
    pb["SSF_IK_Head"].matrix = keep
    ctx.view_layer.update()

    # Key the curl on frame 20 (handles keyed there) and export.
    scene.frame_set(20)
    for h, deg in (("SSF_IK_Head", 100), ("SSF_IK_Head_Mid", 50), ("SSF_IK_Tail", -40)):
        p = pb[h].head - pb[body.BODY].head
        move(ctx, pb[h], Matrix.Rotation(math.radians(deg), 3, up) @ p - p)
    turn(ctx, pb["SSF_IK_Head"], up, 70)
    for h in handles:
        pb[h].keyframe_insert("location", frame=20, group=h)
        pb[h].keyframe_insert("rotation_quaternion", frame=20, group=h)
    export_check(ctx, arm, body, ik, names, list(range(1, 21)), "grub")

    # Save Pose with it on, apply on another frame: the same look.
    scene.frame_set(20)
    look_20 = snapshot(arm, names)
    saved = addon.poselib_bl.current_look(ctx, arm)
    scene.frame_set(5)
    rep = addon.poselib_bl.apply_basis(ctx, arm, saved, key=True)
    got = worst(arm, look_20, names)
    rel = rigid_fit([tuple(look_20[n].translation) for n in names], [tuple(pb[n].head) for n in names])
    scene.frame_set(1)
    k1 = worst(arm, keyed[1], names)
    check("a pose saved with the body curve on applies on another frame with it on (keyed there only)",
          rel < 0.00005 and got[1] < 0.05 and k1 < (0.00001, 0.01), f"{fmt(got)}; frame 1 still {fmt(k1)}; {rep}")

    # Survives save and reopen.
    scene.frame_set(20)
    look_20 = snapshot(arm, names)
    arm_name = arm.name
    tmp = tempfile.mkdtemp(prefix="ssf_body_")
    try:
        path = os.path.join(tmp, "grub.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        ctx = bpy.context
        scene = ctx.scene
        arm = bpy.data.objects[arm_name]
        scene.frame_set(1)
        scene.frame_set(20)
        again = worst(arm, look_20, names)
        check("after save and reopen: the body curve is on and frame 20 looks the same",
              body.is_body(arm) and len(body.curves_of(arm)) == 2 and again < (0.00001, 0.01), fmt(again))
        pb = arm.pose.bones
        for o in ctx.view_layer.objects:
            o.select_set(False)
        ctx.view_layer.objects.active = arm

        # Remove: every keyed frame keeps its look; curves and control bones gone.
        frames = ik.keyed_frames(arm.animation_data.action)
        looks = {}
        for f in frames:
            scene.frame_set(f)
            looks[f] = snapshot(arm, names)
        scene.frame_set(20)
        r = bpy.ops.scene_forge.ik_remove()
        left = (0.0, 0.0)
        for f in frames:
            scene.frame_set(f)
            left = ik._most(left, worst(arm, looks[f], names))
        check("Remove IK Body Curve: every keyed frame keeps its look; no handle, helper, curve or constraint left",
              r == {'FINISHED'} and left < (0.00001, 0.01) and not ik.has_controls(arm)
              and not body.curves_of(arm) and not any(o.name.startswith(ik.CONTROL_PREFIX) for o in bpy.data.objects)
              and not any(c for p in arm.pose.bones for c in p.constraints), f"{fmt(left)} on frames {frames}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # 2. The Heatleech: two tail tips; lift the head and the tail.
    res, top, arm = import_creature(scene, "ParasiteA", "Heatleech.gltf")
    segs = body.find(arm)
    check("the Heatleech's body: head half, tail half and the two tail tips",
          [s["key"] for s in segs] == ["Head", "Tail", "L_Tip", "R_Tip"]
          and segs[0]["bones"][-1] == "C_head" and segs[1]["bones"][-1] == "C_tail3"
          and segs[2]["bones"] == ["L_tailtip", "L_tailtip1", "L_tailtip2", "L_tailtip3", "L_tailtip4"]
          and segs[3]["anchor"] == "C_tail3",
          [(s["key"], s["bones"][0], s["bones"][-1]) for s in segs])
    names = [b.name for b in arm.data.bones]
    pb = arm.pose.bones
    fwd, up, side = axes(arm, segs)
    act = keyed_anim(ctx, arm, names, {1: {"C_spine3": (x, 8), "C_body4": (x, -6)},
                                       20: {"C_spine5": (x, -10), "C_tail2": (x, 10), "L_tailtip2": (x, 15)}},
                     "body_clip")
    keyed = {}
    for f in (1, 20):
        scene.frame_set(f)
        keyed[f] = snapshot(arm, names)
    scene.frame_set(1)
    r = bpy.ops.scene_forge.ik_add()
    kept = (0.0, 0.0)
    for f in (1, 20):
        scene.frame_set(f)
        kept = ik._most(kept, worst(arm, keyed[f], names))
    handles = body.handle_names(segs)
    check("Add IK Body Curve on the Heatleech: nothing moves on the keyed frames; four curves",
          r == {'FINISHED'} and kept < (0.00001, 0.01) and len(body.curves_of(arm)) == 4
          and "SSF_IK_L_Tip" in handles and "SSF_IK_R_Tip_Mid" in handles, fmt(kept))
    scene.frame_set(1)
    before = snapshot(arm, names)
    rest_gap = {s: (arm.data.bones[s + "tailtip"].head_local - arm.data.bones["C_tail3"].head_local).length
                for s in ("L_", "R_")}
    move(ctx, pb["SSF_IK_Head"], up * 0.15)
    move(ctx, pb["SSF_IK_Tail"], up * 0.15)
    rise_head = (pb["C_head"].head - before["C_head"].translation).dot(up)
    rise_tail = (pb["C_tail3"].head - before["C_tail3"].translation).dot(up)
    middle = max((pb[n].head - before[n].translation).length for n in ("C_spine", "C_body"))
    gaps = {s: abs((pb[s + "tailtip"].head - pb["C_tail3"].head).length - rest_gap[s]) for s in ("L_", "R_")}
    tips_up = min((pb[s + "tailtip4"].head - before[s + "tailtip4"].translation).dot(up) for s in ("L_", "R_"))
    check("lift the Heatleech's head and tail: both rise, the middle stays, the tail tips stay on the tail and rise with it",
          rise_head > 0.08 and rise_tail > 0.08 and middle < 0.00001 and max(gaps.values()) < 0.0005 and tips_up > 0.05,
          f"head up {rise_head * 1000:.0f} mm, tail end up {rise_tail * 1000:.0f} mm, middle {middle * 1000:.4f} mm, "
          f"tips on the tail to {max(gaps.values()) * 1000:.3f} mm, tip ends up {tips_up * 1000:.0f} mm")
    lifted = snapshot(arm, names)
    move(ctx, pb["SSF_IK_L_Tip"], side * 0.2)
    l_moved = (pb["L_tailtip4"].head - lifted["L_tailtip4"].translation).length
    others = max((pb[n].head - lifted[n].translation).length for n in names
                 if not n.startswith("L_tailtip"))
    check("the L_Tip handle swings the left tail tip only", l_moved > 0.05 and others < 0.00001,
          f"left tip end {l_moved * 1000:.0f} mm, everything else {others * 1000:.4f} mm")
    for h in handles:
        pb[h].keyframe_insert("location", frame=1, group=h)
        pb[h].keyframe_insert("rotation_quaternion", frame=1, group=h)
    export_check(ctx, arm, body, ik, names, list(range(1, 21)), "Heatleech")
    frames = ik.keyed_frames(arm.animation_data.action)
    looks = {}
    for f in frames:
        scene.frame_set(f)
        looks[f] = snapshot(arm, names)
    r = bpy.ops.scene_forge.ik_remove()
    left = (0.0, 0.0)
    for f in frames:
        scene.frame_set(f)
        left = ik._most(left, worst(arm, looks[f], names))
    check("Remove on the Heatleech keeps every keyed frame's look", r == {'FINISHED'} and left < (0.00001, 0.01)
          and not body.curves_of(arm), fmt(left))

    # 3. Every LarvaA model: found, added with nothing moving, the head pulls, removed as it looked.
    folder = os.path.join(REPO, "templates", "LarvaA")
    models = sorted(f for f in os.listdir(folder) if f.endswith(".gltf"))
    rows, bad = [], []
    for model in models:
        try:
            res, top, arm = import_creature(scene, "LarvaA", model)
            segs = body.find(arm)
            names = [b.name for b in arm.data.bones]
            pb = arm.pose.bones
            keyed_anim(ctx, arm, names, {1: {"C_Spine8": (x, 10)}, 10: {"C_Spine4": (x, -12)}}, "a")
            looks = {}
            for f in (1, 10):
                scene.frame_set(f)
                looks[f] = snapshot(arm, names)
            scene.frame_set(1)
            ik.add_controls(ctx, arm)
            kept = (0.0, 0.0)
            for f in (1, 10):
                scene.frame_set(f)
                kept = ik._most(kept, worst(arm, looks[f], names))
            fwd, up, side = axes(arm, segs)
            h0 = pb[segs[0]["end"]].head.copy()
            move(ctx, pb["SSF_IK_Head"], side * 0.1)
            pulled = (pb[segs[0]["end"]].head - h0).length
            bpy.ops.pose.select_all(action='DESELECT') if ctx.mode == 'POSE' else None
            scene.frame_set(10)
            ik.remove_controls(ctx, arm)
            left = (0.0, 0.0)
            for f in (1, 10):
                scene.frame_set(f)
                left = ik._most(left, worst(arm, looks[f], names))
            ok = kept < (0.00001, 0.01) and left < (0.00001, 0.01) and pulled > 0.02 and not body.curves_of(arm)
            rows.append(f"{model[:-5]} {len(names)} bones {len(segs[0]['bones'])}+{len(segs[1]['bones'])}: "
                        f"kept {kept[0] * 1000:.4f} mm, head pulled {pulled * 1000:.0f} mm, removed {left[0] * 1000:.4f} mm")
            if not ok:
                bad.append(model)
        except Exception as err:
            bad.append(f"{model}: {err}")
    for row in rows:
        print("  " + row)
    check(f"every LarvaA model ({len(models)}) takes the body curve: nothing moves on keyed frames, the Head "
          "handle pulls, Remove keeps the look", len(models) == 16 and not bad, bad or f"{len(rows)} models")

    # 3b. The larvae whose C_Head is only the lower jaw (2.5.66): Head turns the skull, jaw included.
    for model, end in (("Amber Crawler", "C_Spine9"), ("Symmetrical", "C_Neck"), ("Macaroni", "C_Neck"),
                       ("Morion", "C_Head"), ("Grub", "C_Head")):
        res, top, arm = import_creature(scene, "LarvaA", model + ".gltf")
        names = [b.name for b in arm.data.bones]
        pb = arm.pose.bones
        keyed_anim(ctx, arm, names, {1: {}, 10: {"C_Head": (x, 12)}}, "jaw")
        looks = {}
        for f in (1, 10):
            scene.frame_set(f)
            looks[f] = snapshot(arm, names)
        skull = body._skull
        body._skull = lambda _a, line: line[-1].name   # as 2.5.65 built it
        ik.add_controls(ctx, arm)
        body._skull = skull
        old = body.old_head(arm)
        ended = body.find(arm)[0]["end"]
        ik.remove_controls(ctx, arm)
        ik.add_controls(ctx, arm)
        kept = (0.0, 0.0)
        for f in (1, 10):
            scene.frame_set(f)
            kept = ik._most(kept, worst(arm, looks[f], names))
        scene.frame_set(1)
        was = {n: pb[n].matrix.copy() for n in ("C_Spine9", "C_Neck", "C_Head")}
        h = pb["SSF_IK_Head"]
        h.matrix = h.matrix @ Matrix.Rotation(math.radians(30), 4, 'X')
        ctx.view_layer.update()
        on = [n for n in ("C_Spine9", "C_Neck", "C_Head")
              if abs(min(a := math.degrees(was[n].to_quaternion().rotation_difference(
                  pb[n].matrix.to_quaternion()).angle), 360 - a) - 30) < 1]
        want = {"C_Spine9": ["C_Spine9", "C_Neck", "C_Head"], "C_Neck": ["C_Neck", "C_Head"], "C_Head": ["C_Head"]}[end]
        stiff = (was[want[0]].inverted() @ was["C_Head"]).translation - (
            pb[want[0]].matrix.inverted() @ pb["C_Head"].matrix).translation
        check(f"{model}: the Head handle turns {' + '.join(want)} as one piece; an older curve is "
              f"{'flagged' if end != 'C_Head' else 'left alone'}, and Remove then Add keeps the poses, jaw too",
              body.find(arm)[0]["end"] == end and on == want and stiff.length < 1e-5 and ended == "C_Head"
              and old == (end != "C_Head") and (body.jaw_of(arm) == "C_Head") == old and kept < (0.00001, 0.01),
              f"{on}, old {old}, kept {fmt(kept)}")

    # 4. A rig with legs that is no game creature's is refused with a plain message, nothing added
    # (every game creature takes IK from 2.5.77: tests/blender_ikxeno.py; here its leg bones are renamed).
    res, top, arm = import_creature(scene, "QuadrupedB", "Loxodonta.gltf")
    for b in arm.data.bones:
        if b.name[2:] in ("Thigh", "Calf"):
            b.name = b.name + "_Other"
    try:
        ik.check_rig(arm)
        said = ""
    except ik.IkProblem as err:
        said = str(err)
    r = bpy.ops.scene_forge.ik_add()
    check("a rig with legs IK does not know: refused, says why, nothing added",
          r == {'CANCELLED'} and "game's own skeletons" in said and not ik.has_controls(arm) and not body.curves_of(arm), said)


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)

failed = results.count(False)
print(f"BODY {'PASS' if failed == 0 else 'FAIL'}: {len(results) - failed} passed, {failed} failed")
sys.stdout.flush()
os._exit(1 if failed else 0)
