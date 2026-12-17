"""Headless Blender 3.6 test of IK Legs and Arms on a real VCO Female body.
Needs VCO and Starfield Geometry Bridge on this machine; skips with a note if either is missing.
Run (factory settings; LOCALAPPDATA pointed at a scratch folder so the VCO cache lands there):
  $env:LOCALAPPDATA = '<scratch>'
  "C:\\Program Files\\Blender Foundation\\Blender 3.6\\blender.exe" -b --factory-startup
      --python tests/blender_ik.py
Checks: the game rig has no connected leg or arm bone (why Auto IK fails); adding the
controls moves nothing (posed, unkeyed and keyed actions, a recorded take); COM pulled down
bends both knees forward with the feet still; a foot or hand handle pulls its limb; taking
the controls off keeps the pose and keys; Export OSF Clip writes the deform bones where the
viewport shows them on every frame (and the same check fails on the plain keys, so it would
catch an export that ignored the IK); no control bone reaches the clip; his action, the
controls and the constraints are as they were after the export; turning a foot or hand handle
90 degrees on each axis leaves hip, knee and ankle (shoulder, elbow and wrist) where they are
while the foot (hand) turns, and moving one carries its knee (elbow) handle along; a rig with
2.5.21's handles is updated with every keyed pose kept; the tools that cannot work
with the controls on refuse with a plain message; an SFF Body template rig (no COM bone) is
refused with the way round it.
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


def game_bones(arm, ik):
    return [b.name for b in arm.data.bones if not ik.is_control(b.name)]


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


def import_body(scene, model):
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for act in list(bpy.data.actions):
        bpy.data.actions.remove(act)
    scene.ssf_selected_race = "Human"
    scene.ssf_selected_subfolder = "Female"
    scene.ssf_selected_model = model
    before = set(bpy.data.objects)
    res = bpy.ops.scene_forge.import_model()
    tops = [o for o in bpy.data.objects if o not in before and o.parent is None]
    return res, tops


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
        q = Quaternion((rv[3], rv[0], rv[1], rv[2]))
        m = q.to_matrix().to_4x4()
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


def main():
    scratch = os.environ.get("LOCALAPPDATA", "")
    if "Temp" not in scratch and "tmp" not in scratch.lower():
        print("SKIP: LOCALAPPDATA must point at a scratch folder (folders.json is written there)")
        return
    sys.path.append(os.path.join(os.environ["APPDATA"], "Blender Foundation", "Blender", "3.6", "scripts", "addons"))
    sys.path.insert(0, REPO)
    addon = load_addon()
    addon.register()
    ik = addon.ikrig
    gpb = addon.gamepose_bl
    check("the clip fix drops the same control prefix the rig uses",
          addon.clipfix.CONTROL_PREFIXES == (ik.CONTROL_PREFIX,))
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
    res, tops = import_body(scene, "vco:VCO_F")
    check("VCO female imported", 'FINISHED' in res and len(tops) == 1)
    top = tops[0]
    arm = addon.utils.find_armature_in_hierarchy(top)
    scene.ssf_export_target = top.name
    pb = arm.pose.bones
    limb_bones = [n for limb in ik.LIMBS for n in (*limb[2], limb[1])]
    connected = [n for n in limb_bones if arm.data.bones[n].use_connect]
    thigh = arm.data.bones["R_Thigh"]
    to_knee = (arm.data.bones["R_Calf"].head_local - thigh.head_local).normalized()
    along = (thigh.tail_local - thigh.head_local).normalized().dot(to_knee)
    check("the game rig: no leg or arm bone is connected, and R_Thigh's tail does not point at the knee",
          not connected and along < 0.5, f"{len(limb_bones)} bones, R_Thigh {thigh.length * 100:.1f} cm, "
          f"cos to knee {along:.2f}")
    names = game_bones(arm, ik)
    rest_local = {b.name: b.matrix_local.copy() for b in arm.data.bones}

    # 1. A posed, unkeyed rig: add, squat, pull, remove.
    scene.frame_set(1)
    pb["L_Thigh"].rotation_quaternion = Quaternion((1, 0, 0), math.radians(10)) @ pb["L_Thigh"].rotation_quaternion
    pb["R_Biceps"].rotation_quaternion = Quaternion((0, 0, 1), math.radians(15)) @ pb["R_Biceps"].rotation_quaternion
    ctx.view_layer.update()
    arm.pose.use_auto_ik = True
    before = snapshot(arm, names)
    r = bpy.ops.scene_forge.ik_add()
    check("Auto IK (his earlier try) is switched off", not arm.pose.use_auto_ik)
    check("Add IK Legs and Arms runs", r == {'FINISHED'} and ik.has_controls(arm))
    rest_after = max(max(abs(a - b) for ra, rb in zip(rest_local[n], arm.data.bones[n].matrix_local)
                         for a, b in zip(ra, rb)) for n in rest_local)
    check("the game bones' rest is untouched by adding bones", rest_after < 1e-6, rest_after)
    check("adding moves nothing (posed, unkeyed)", worst(arm, before, names) < (0.0005, 0.2), fmt(worst(arm, before, names)))
    check("COM is picked, pose mode", arm.mode == 'POSE' and arm.data.bones.active.name == "COM")
    controls = [b.name for b in arm.data.bones if ik.is_control(b.name)]
    check("controls do not deform", all(not arm.data.bones[n].use_deform for n in controls), len(controls))
    shown = sorted(n for n in controls if not arm.data.bones[n].hide)
    handled = list(ik.LIMBS) + list(ik.NECKS["human"])   # 2.5.33: Head and Neck too
    check("only the eleven handles are shown (feet, knees, hands, elbows, Head, Neck, Body)", shown == sorted(
        [ik.target_name(l) for l in handled] + [ik.pole_name(l) for l in handled] + [ik.BODY]), shown)

    dirs = ik.rest_directions(arm)
    feet = {n: pb[n].head.copy() for n in ("L_Foot", "R_Foot")}
    knees = {n: pb[n].head.copy() for n in ("L_Calf", "R_Calf")}
    com = pb["COM"].matrix.copy()
    for drop in (0.1, 0.25, 0.4):
        m = com.copy()
        m.translation = com.translation - dirs["up"] * drop
        pb["COM"].matrix = m
        ctx.view_layer.update()
        slid = max((pb[n].head - feet[n]).length for n in feet)
        fwd = {n: (pb[n].head - knees[n]).dot(dirs["forward"]) for n in knees}
        check(f"COM down {drop:.2f} m: the feet stay, both knees bend forward",
              slid < 0.001 and min(fwd.values()) > drop * 0.3,
              f"feet {slid * 1000:.2f} mm, knees forward {', '.join(f'{v * 100:.1f} cm' for v in fwd.values())}")
    lfoot = pb[ik.target_name(ik.LIMBS[0])]
    lfoot.location = (0, 0, 0)
    up = lfoot.matrix.copy()
    up.translation = up.translation + dirs["up"] * 0.2 + dirs["forward"] * 0.15
    lfoot.matrix = up
    ctx.view_layer.update()
    gap = (pb["L_Foot"].head - lfoot.head).length
    check("pulling the left foot handle: the foot goes with it", gap < 0.001, f"{gap * 1000:.2f} mm")
    hand = pb[ik.target_name(ik.LIMBS[3])]
    m = hand.matrix.copy()
    m.translation = m.translation + (pb["R_Biceps"].head - m.translation) * 0.3 + dirs["forward"] * 0.1
    hand.matrix = m
    ctx.view_layer.update()
    gap = (pb["R_Wrist"].head - hand.head).length
    check("pulling the right hand handle: the hand goes with it", gap < 0.001, f"{gap * 1000:.2f} mm")
    # Turning a hand or foot handle turns only the hand or foot (his 2.5.21 report: it moved the whole arm).
    for limb in ik.LIMBS:
        t = pb[ik.target_name(limb)]
        joints = (limb[2][0], limb[2][1], limb[1])
        base = {j: pb[j].head.copy() for j in joints}
        tip0 = pb[limb[1]].matrix.to_quaternion()
        q0 = t.rotation_quaternion.copy()
        moved, turned = 0.0, []
        for ax in ((1, 0, 0), (0, 1, 0), (0, 0, 1)):
            t.rotation_quaternion = q0 @ Quaternion(ax, math.radians(90))
            ctx.view_layer.update()
            moved = max(moved, max((pb[j].head - base[j]).length for j in joints))
            d = math.degrees(pb[limb[1]].matrix.to_quaternion().rotation_difference(tip0).angle)
            turned.append(min(d, 360 - d))
        t.rotation_quaternion = q0
        ctx.view_layer.update()
        what = ("hip, knee and ankle" if limb[5] == "Foot" else "shoulder, elbow and wrist")
        check(f"turning the {limb[4]}'s {limb[5].lower()} handle 90 deg on x, y and z: {what} do not move, "
              f"the {limb[5].lower()} turns", moved < 0.00001 and all(abs(a - 90) < 0.1 for a in turned),
              f"joints {moved * 1000:.4f} mm, {limb[5].lower()} turned {', '.join(f'{a:.2f}' for a in turned)} deg")
    # Moving a hand or foot handle (G) carries its elbow or knee handle along; the bend keeps its side.
    for limb in (ik.LIMBS[1], ik.LIMBS[3]):
        t, pole = pb[ik.target_name(limb)], pb[ik.pole_name(limb)]
        root, mid, tip = limb[2][0], limb[2][1], limb[1]
        line = pb[tip].head - pb[root].head
        side0 = ik._perp(pb[mid].head - pb[root].head, line).normalized()
        p0, keep = pole.head.copy(), t.matrix.copy()
        shift = (pb[root].head - t.head) * 0.25 + dirs["forward"] * 0.05
        m = keep.copy()
        m.translation = m.translation + shift
        t.matrix = m
        ctx.view_layer.update()
        carried = (pole.head - p0 - shift).length
        line = pb[tip].head - pb[root].head
        side1 = ik._perp(pb[mid].head - pb[root].head, line).normalized()
        check(f"moving the {limb[4]}'s {limb[5].lower()} handle carries its {limb[6].lower()} handle along, "
              "the bend keeps its side", carried < 0.00001 and side0.dot(side1) > 0.9,
              f"{limb[6].lower()} handle off by {carried * 1000:.4f} mm, bend side cos {side0.dot(side1):.3f}")
        t.matrix = keep
        ctx.view_layer.update()
    # Turning a hand handle about the forearm turns the forearm twist bones by their share (his
    # 2.5.22 report: the wrist pinched); a bend of the hand does not twist them.
    def twist_deg(child, parent):
        axis = (arm.data.bones[parent].matrix_local.inverted().to_3x3()
                @ (arm.data.bones[ik.LIMBS[3][1]].head_local - arm.data.bones[parent].head_local)) \
            if parent.startswith("R_") else (arm.data.bones[parent].matrix_local.inverted().to_3x3()
                                             @ (arm.data.bones[ik.LIMBS[2][1]].head_local - arm.data.bones[parent].head_local))
        rest = arm.data.bones[parent].matrix_local.inverted() @ arm.data.bones[child].matrix_local
        now = pb[parent].matrix.inverted() @ pb[child].matrix
        d = now.to_quaternion() @ rest.to_quaternion().inverted()
        a = axis.normalized()
        t = Quaternion((d.w, *(a * Vector((d.x, d.y, d.z)).dot(a)))).normalized()
        ang = 2 * math.atan2(Vector((t.x, t.y, t.z)).dot(a), t.w)
        return math.degrees((ang + math.pi) % (2 * math.pi) - math.pi)
    for limb in (ik.LIMBS[2], ik.LIMBS[3]):
        tw = ik.twist_bones(arm, limb)
        check(f"the {limb[4]} has its three forearm twist bones", [n for n, _s in tw] ==
              [f"{limb[0]}_Wrist_Twist", f"{limb[0]}_Wrist_Twist1", f"{limb[0]}_Wrist_Twist2"], tw)
        fore, wrist = limb[2][1], limb[1]
        t = pb[ik.target_name(limb)]
        joints = (limb[2][0], fore, wrist)
        base = {j: pb[j].head.copy() for j in joints}
        before = {n: twist_deg(n, fore) for n, _s in tw}
        hand0 = twist_deg(wrist, fore)
        keep = t.matrix.copy()
        axis = (pb[wrist].head - pb[fore].head).normalized()
        piv = Matrix.Translation(t.head)
        t.matrix = piv @ Matrix.Rotation(math.radians(90), 4, axis) @ piv.inverted() @ keep
        ctx.view_layer.update()
        hand = twist_deg(wrist, fore) - hand0
        got = {n: twist_deg(n, fore) - before[n] for n, _s in tw}
        moved = max((pb[j].head - base[j]).length for j in joints)
        check(f"{limb[4]}: a 90 deg twist of the hand handle turns the twist bones by their share, "
              "shoulder, elbow and wrist stay", abs(abs(hand) - 90) < 0.5 and moved < 0.00001
              and all(abs(got[n] - share * hand) < 0.5 for n, share in tw),
              f"hand {hand:.2f} deg; " + ", ".join(f"{n} {got[n]:.2f} (want {share * hand:.2f})" for n, share in tw)
              + f"; joints {moved * 1000:.4f} mm")
        t.matrix = keep
        ctx.view_layer.update()
        side = Vector(axis.orthogonal()).normalized()
        t.matrix = piv @ Matrix.Rotation(math.radians(60), 4, side) @ piv.inverted() @ keep
        ctx.view_layer.update()
        bend = {n: twist_deg(n, fore) - before[n] for n, _s in tw}
        hand_bend = twist_deg(wrist, fore) - hand0
        check(f"{limb[4]}: a 60 deg bend of the hand moves the twist bones only by their share of the "
              "hand's twist (none for the bend itself)",
              all(abs(bend[n] - share * hand_bend) < 0.5 for n, share in tw),
              f"hand twist changed {hand_bend:.2f} deg; " + ", ".join(f"{n} {bend[n]:.2f}" for n, _s in tw))
        t.matrix = keep
        ctx.view_layer.update()
    check("the legs have no twist bone on the calf (nothing to drive); their thigh twist bones are "
          "tests/blender_ikthigh.py's",
          ik.hand_twists(arm, ik.LIMBS[0]) == [] and ik.hand_twists(arm, ik.LIMBS[1]) == [])

    posed = snapshot(arm, names)
    r = bpy.ops.scene_forge.ik_remove()
    check("Remove IK Legs and Arms runs", r == {'FINISHED'} and not ik.has_controls(arm))
    check("removing keeps the pose as it looks", worst(arm, posed, names) < (0.0005, 0.2), fmt(worst(arm, posed, names)))
    check("no constraint and no control curve left", not any(p.constraints for p in pb)
          and not any(fc.data_path.startswith('pose.bones["SSF_IK_') for a in bpy.data.actions for fc in a.fcurves))

    # 2. A keyed animation (New Animation, two keyed poses), controls added between the keys.
    r = bpy.ops.scene_forge.new_animation('EXEC_DEFAULT', name="ik_clip", start='REST', frames=20)
    action = arm.animation_data.action
    scene.frame_set(20)
    pb["L_Thigh"].rotation_quaternion = Quaternion((1, 0, 0), math.radians(-35))
    pb["L_Calf"].rotation_quaternion = Quaternion((1, 0, 0), math.radians(40))
    pb["R_Forearm"].rotation_quaternion = Quaternion((0, 1, 0), math.radians(30))
    pb["COM"].location = (0.0, 0.0, 0.0)
    gpb.key_current(arm, names, 20)
    keyed = {f: None for f in (1, 20)}
    for f in keyed:
        scene.frame_set(f)
        keyed[f] = snapshot(arm, names)
    scene.frame_set(10)
    report = ik.add_controls(ctx, arm)
    check("adding on a keyed action: the in-betweens now follow the handles, and the change is reported",
          report["between"] is not None and report["keyed"] == 2,
          f"largest in-between change {fmt(report['between'])} (frame 10 is between the keys at 1 and 20)")
    for f in keyed:
        scene.frame_set(f)
        check(f"adding on a keyed action: nothing moves on keyed frame {f}", worst(arm, keyed[f], names) < (0.0005, 0.2),
              fmt(worst(arm, keyed[f], names)))
    # Squat on frame 20, key the hips.
    scene.frame_set(20)
    com = pb["COM"].matrix.copy()
    com.translation = com.translation - dirs["up"] * 0.3
    pb["COM"].matrix = com
    ctx.view_layer.update()
    pb["COM"].keyframe_insert("location", frame=20, group="COM")
    rh = pb[ik.target_name(ik.LIMBS[3])]
    axis = (pb["R_Wrist"].head - pb["R_Forearm"].head).normalized()
    piv = Matrix.Translation(rh.head)
    rh.matrix = piv @ Matrix.Rotation(math.radians(70), 4, axis) @ piv.inverted() @ rh.matrix
    ctx.view_layer.update()
    rh.keyframe_insert("rotation_quaternion", frame=20, group=rh.name)
    rh.keyframe_insert("location", frame=20, group=rh.name)
    twists = [n for n, _s in ik.twist_bones(arm, ik.LIMBS[3])]
    viewport, twist_view = {}, {}
    for f in range(1, 21):
        scene.frame_set(f)
        viewport[f] = {n: pb[n].head.copy() for n in names}
        twist_view[f] = {n: math.degrees(ik._local_now(arm, n).to_quaternion().angle) for n in twists}
    ik.mute(arm, True)
    plain = {}
    for f in range(1, 21):
        scene.frame_set(f)
        plain[f] = {n: pb[n].head.copy() for n in names}
    ik.mute(arm, False)
    scene.frame_set(7)
    curves_before = sorted((fc.data_path, fc.array_index, len(fc.keyframe_points)) for fc in action.fcurves)
    tmp = tempfile.mkdtemp(prefix="ssf_ik_")
    try:
        scene.ssf_custom_export_path = tmp
        scene.ssf_clip_naming = 'OWN'
        scene.ssf_export_filename = "ik_clip"
        scene.ssf_contact_pivot = False
        r = bpy.ops.scene_forge.export_clip()
        path = os.path.join(tmp, "ik_clip.gltf")
        check("Export OSF Clip with the controls on", r == {'FINISHED'} and os.path.isfile(path))
        pos, gltf = gltf_positions(path, names)
        node_names = [n.get("name", "") for n in gltf["nodes"]]
        check("no control bone in the clip", not any(n.startswith(ik.CONTROL_PREFIX) for n in node_names),
              [n for n in node_names if n.startswith("SSF")][:5])
        check("the clip's animation is his action", gltf["animations"][0].get("name") == "ik_clip"
              and len(gltf["animations"]) == 1, [a.get("name") for a in gltf["animations"]])
        frames = len(next(iter(pos.values())))
        # 2.5.35: no TF_ physics bone and none of the four twist helpers in the file (OSF holds every node)
        in_clip = [n for n in names if not n.startswith("TF_") and n not in addon.clipfix.GAME_DRIVEN_NODES]
        check("... and no node for a TF_ bone or a twist helper",
              not any(n.startswith("TF_") or n in addon.clipfix.GAME_DRIVEN_NODES for n in node_names))
        shared = [n for n in in_clip if n in pos]
        check("the clip has every frame, every deform bone the game does not move",
              frames == 20 and len(shared) == len(in_clip), (frames, len(shared), len(in_clip)))
        a = [tuple(viewport[f][n]) for f in range(1, 21) for n in shared]
        b = [tuple(pos[n][f - 1]) for f in range(1, 21) for n in shared]
        err = rigid_fit(a, b)
        check("the clip puts every deform bone where the viewport shows it, every frame", err < 0.0005,
              f"worst {err * 1000:.3f} mm over {len(shared)} bones x 20 frames")
        import contact
        anim = gltf["animations"][0]
        worst_tw, top_tw = 0.0, 0.0
        for n in twists:
            idx = node_names.index(n)
            rest_q = Quaternion([gltf["nodes"][idx].get("rotation", [0, 0, 0, 1])[k] for k in (3, 0, 1, 2)])
            ch = [c for c in anim["channels"] if c["target"]["node"] == idx and c["target"]["path"] == "rotation"]
            vals = contact.read_accessor(gltf, anim["samplers"][ch[0]["sampler"]]["output"], {}) if ch else []
            for f in range(1, 21):
                v = vals[f - 1] if vals else gltf["nodes"][idx].get("rotation", [0, 0, 0, 1])
                q = Quaternion((v[3], v[0], v[1], v[2]))
                a_clip = math.degrees((q @ rest_q.inverted()).angle)
                a_clip = min(a_clip, 360 - a_clip)
                worst_tw = max(worst_tw, abs(a_clip - twist_view[f][n]))
                top_tw = max(top_tw, twist_view[f][n])
        check("the clip turns the forearm twist bones as the viewport shows (hand twisted 70 deg on frame 20)",
              worst_tw < 0.05 and top_tw > 10, f"worst {worst_tw:.4f} deg, largest twist-bone turn {top_tw:.1f} deg")
        a2 = [tuple(plain[f][n]) for f in range(1, 21) for n in shared]
        err2 = rigid_fit(a2, b)
        check("the same check fails against the plain keys (it would catch an export without the IK)",
              err2 > 0.05, f"worst {err2 * 1000:.1f} mm")
        check("after the export: his action back on the rig, unchanged", arm.animation_data.action == action
              and action.name == "ik_clip"
              and sorted((fc.data_path, fc.array_index, len(fc.keyframe_points)) for fc in action.fcurves) == curves_before)
        check("after the export: controls and constraints on, none muted", ik.has_controls(arm) and all(
            not c.mute for p in pb for c in p.constraints) and scene.frame_current == 7)
        check("no stray action left by the export", sorted(bpy.data.actions.keys()) == sorted(
            k for k in bpy.data.actions.keys()) and not any(k.startswith("SSF_TMP_") for k in bpy.data.actions.keys()),
            list(bpy.data.actions.keys()))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # 2b. A file made by 2.5.21 (knee and elbow handles children of the foot and hand handles):
    # rebuilt here the 2.5.21 way, then updated as opening the file does; keyed poses stay.
    frames_all = ik.keyed_frames(action)
    want, poles, looks = {}, {}, {}
    for f in frames_all:
        scene.frame_set(f)
        want[f] = snapshot(arm, names)
        poles[f] = {l: pb[ik.pole_name(l)].head.copy() for l in ik.LIMBS}
    for f in range(1, 21):
        scene.frame_set(f)
        looks[f] = snapshot(arm, names)
    ctx.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='EDIT')
    for l in ik.LIMBS:
        arm.data.edit_bones[ik.pole_name(l)].parent = arm.data.edit_bones[ik.target_name(l)]
    bpy.ops.object.mode_set(mode='POSE')
    for l in ik.LIMBS:
        pole = pb[ik.pole_name(l)]
        for c in [c for c in pole.constraints if c.name == ik.CONSTRAINT_FOLLOW]:
            pole.constraints.remove(c)
    for f in frames_all:
        scene.frame_set(f)
        for l in ik.LIMBS:
            pole = pb[ik.pole_name(l)]
            m = pole.matrix.copy()
            m.translation = poles[f][l]
            pole.matrix = m
            ctx.view_layer.update()
            pole.keyframe_insert("location", frame=f, group=pole.name)
            pole.keyframe_insert("rotation_quaternion", frame=f, group=pole.name)
    for l in ik.LIMBS:     # 2.5.21 to 2.5.23 had no forearm twist constraint (the thighs' own
        for n, _s in ik.hand_twists(arm, l):   # update, 2.5.40, is tests/blender_ikthigh.py's)
            for c in [c for c in pb[n].constraints if c.name == ik.CONSTRAINT_TWIST]:
                pb[n].constraints.remove(c)
    for f in frames_all:   # the old file's look, which the update must keep
        scene.frame_set(f)
        want[f] = snapshot(arm, names)
    for f in range(1, 21):
        scene.frame_set(f)
        looks[f] = snapshot(arm, names)
    scene.frame_set(20)
    old = worst(arm, want[20], names)
    hand = pb[ik.target_name(ik.LIMBS[3])]
    elbow0 = pb["R_Forearm"].head.copy()
    q0 = hand.rotation_quaternion.copy()
    hand.rotation_quaternion = q0 @ Quaternion((1, 0, 0), math.radians(90))
    ctx.view_layer.update()
    swing = (pb["R_Forearm"].head - elbow0).length
    hand.rotation_quaternion = q0
    ctx.view_layer.update()
    check("the 2.5.21 handles rebuilt: same keyed pose, and a hand turn swings the elbow (his report)",
          len(ik.old_poles(arm)) == 4 and len(ik.missing_twists(arm)) == 2 and old < (0.0005, 0.2) and swing > 0.005,
          f"elbow swung {swing * 1000:.1f} mm")
    done = addon.ik_bl.upgrade_all(ctx)
    check("opening the file updates the handles by itself, with a line in the panel",
          len(done) == 2 and not ik.old_poles(arm) and not ik.missing_twists(arm)
          and "keyed poses kept" in arm.get(addon.ik_bl.NOTE_KEY, ""),
          arm.get(addon.ik_bl.NOTE_KEY))
    keyed_worst = (0.0, 0.0)
    for f in frames_all:
        scene.frame_set(f)
        keyed_worst = ik._most(keyed_worst, worst(arm, want[f], names))
    check("after the update every keyed pose is as it was", keyed_worst < (0.0005, 0.2),
          f"{fmt(keyed_worst)} over {len(frames_all)} keyed frames")
    between = (0.0, 0.0)
    for f in range(1, 21):
        if f not in frames_all:
            scene.frame_set(f)
            between = ik._most(between, worst(arm, looks[f], names))
    print(f"NOTE in-betweens after the update differ by at most {fmt(between)}")
    scene.frame_set(20)
    elbow0 = pb["R_Forearm"].head.copy()
    hand.rotation_quaternion = q0 @ Quaternion((1, 0, 0), math.radians(90))
    ctx.view_layer.update()
    swing = (pb["R_Forearm"].head - elbow0).length
    hand.rotation_quaternion = q0
    ctx.view_layer.update()
    check("after the update a hand turn leaves the elbow still", swing < 0.00001, f"{swing * 1000:.4f} mm")
    check("a second update finds nothing to do", addon.ik_bl.upgrade_all(ctx) == [])

    # 3. What refuses with the controls on.
    stop = addon.ik_bl.blocked(arm, "switch the rig")
    check("guard: Switch Rig to VCO refuses with a plain message", "Remove IK Legs and Arms" in stop, stop)
    r = bpy.ops.scene_forge.load_game_pose('EXEC_DEFAULT', filepath=os.path.join(DATA, "real_standing_idle_f.json"))
    check("guard: Load Game Pose refuses with the controls on", r == {'CANCELLED'})
    check("guard: Re-trim Take and Play Take on Rig refuse", bpy.ops.scene_forge.retrim_take() == {'CANCELLED'}
          and bpy.ops.scene_forge.take_to_rig() == {'CANCELLED'})
    check("guard: New Animation from the rest pose refuses",
          bpy.ops.scene_forge.new_animation('EXEC_DEFAULT', name="ik_rest", start='REST') == {'CANCELLED'})
    scene.frame_set(20)
    squat = snapshot(arm, names)
    r = bpy.ops.scene_forge.new_animation('EXEC_DEFAULT', name="ik_next", start='CURRENT', frames=30)
    check("New Animation from the current pose works with the controls on, nothing moves",
          r == {'FINISHED'} and worst(arm, squat, names) < (0.0005, 0.2), fmt(worst(arm, squat, names)))
    # Remove on the keyed squat: keyed frames keep their look.
    arm.animation_data.action = action
    looks = {}
    for f in (1, 20):
        scene.frame_set(f)
        looks[f] = snapshot(arm, names)
    scene.frame_set(10)
    report = ik.remove_controls(ctx, arm)
    for f in (1, 20):
        scene.frame_set(f)
        w = worst(arm, looks[f], names)
        check(f"removing on a keyed action keeps keyed frame {f} as it looked", w < (0.0005, 0.2), fmt(w))
    check("removing: the in-between change is measured and reported", report["between"] is not None,
          fmt(report["between"]))

    # 4. A recorded take (Load Game Pose, take as action), then the controls.
    r = bpy.ops.scene_forge.load_game_pose('EXEC_DEFAULT', filepath=os.path.join(DATA, "real_idle_take_f.json"))
    take = arm.animation_data.action
    check("a recorded take loads on the rig", r == {'FINISHED'} and take is not None)
    tk = ik.keyed_frames(take)
    snaps = {}
    for f in (tk[0], tk[len(tk) // 2], tk[-1]):
        scene.frame_set(f)
        snaps[f] = snapshot(arm, names)
    scene.frame_set(tk[0])
    pb["R_Thigh"].rotation_quaternion = Quaternion((1, 0, 0), math.radians(20)) @ pb["R_Thigh"].rotation_quaternion
    ctx.view_layer.update()
    edited = snapshot(arm, names)
    report = ik.add_controls(ctx, arm)
    check("adding on a take, the current frame posed but not keyed: it stays as posed", report["keyed_current"]
          and worst(arm, edited, names) < (0.0005, 0.2), fmt(worst(arm, edited, names)))
    check("adding on a take: every keyed frame exact", (report["move_m"], report["turn_deg"]) < (0.0005, 0.2)
          and (report["between"] is None or report["between"] < (0.0005, 0.2)),
          f"{fmt((report['move_m'], report['turn_deg']))} over {len(tk)} frames; in-betweens {report['between'] and fmt(report['between'])}")
    snaps[tk[0]] = edited
    ik.remove_controls(ctx, arm)
    for f, snap in snaps.items():
        scene.frame_set(f)
        w = worst(arm, snap, names)
        check(f"take frame {f} after add and remove: as it looked", w < (0.0005, 0.2), fmt(w))

    # 5. Survives save and reopen with the controls on.
    ik.add_controls(ctx, arm)
    arm_name = arm.name
    tmp = tempfile.mkdtemp(prefix="ssf_ik_")
    try:
        path = os.path.join(tmp, "work.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        arm2 = bpy.data.objects[arm_name]
        check("after save and reopen the controls are still on", ik.has_controls(arm2)
              and any(c.name == ik.CONSTRAINT for p in arm2.pose.bones for c in p.constraints))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # 6. An SFF Body template rig has no COM bone: refused with a plain message, nothing added.
    res, tops = import_body(bpy.context.scene, "SFF Body.gltf")
    sff = addon.utils.find_armature_in_hierarchy(tops[0])
    bpy.context.scene.ssf_export_target = tops[0].name
    try:
        ik.check_rig(sff)
        said = ""
    except ik.IkProblem as err:
        said = str(err)
    r = bpy.ops.scene_forge.ik_add()
    check("SFF Body rig: refused, says to switch the rig to VCO first, nothing added",
          r == {'CANCELLED'} and "Switch Rig to VCO" in said and not ik.has_controls(sff), said)

try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)

failed = results.count(False)
print(f"IK {'PASS' if failed == 0 else 'FAIL'}: {len(results) - failed} passed, {failed} failed")
sys.stdout.flush()
os._exit(1 if failed else 0)
