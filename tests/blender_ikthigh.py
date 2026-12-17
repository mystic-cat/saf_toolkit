"""Headless Blender 3.6 test: the thigh twist bones under IK Legs and Arms (2.5.40).
Needs VCO and Starfield Geometry Bridge; skips with a note if either is missing.
Run (factory settings; LOCALAPPDATA pointed at a scratch folder so the VCO cache lands there):
  $env:LOCALAPPDATA = '<scratch>'
  "C:\\Program Files\\Blender Foundation\\Blender 3.6\\blender.exe" -b --factory-startup
      --python tests/blender_ikthigh.py

His report (12-16): sitting cross-legged with the IK on wrung and tore the thigh at the hip, because
L_/R_Thigh_Twist and _Twist1 (children of the thigh) turned with the whole thigh. The game turns
them back by 0.90 and 0.50 of the thigh's own turn (ikrig.THIGH_TWIST_SHARES, measured on his
PoseCapture files). Checks, on a cross-legged sit made with the handles:
- each thigh twist bone shows its share of the thigh's turn (within 0.05 deg), and only the twist
  bones and their TF_ children differ from the pose without it;
- the hip skin: the worst squashed and stretched faces of the thigh, with and without it;
- the same at actor size 0.80;
- keyed, the clip turns the thigh twist bones as the viewport shows; Remove keeps the look;
- IK added before 2.5.40 (no thigh constraint, twist bones keyed as a game pose leaves them) is
  mended when the file opens: the twist bones take the game's share, nothing else moves;
- a rig without IK carries no constraint of ours.
Prints one PASS/FAIL line per check and exits 1 on any failure.
"""
import importlib.util
import json
import math
import os
import sys
import tempfile
import traceback

import addon_utils
import bpy
from mathutils import Quaternion, Vector

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
results = []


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


def import_body(scene):
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for act in list(bpy.data.actions):
        bpy.data.actions.remove(act)
    scene.ssf_selected_race = "Human"
    scene.ssf_selected_subfolder = "Female"
    scene.ssf_selected_model = "vco:VCO_F"
    before = set(bpy.data.objects)
    res = bpy.ops.scene_forge.import_model()
    tops = [o for o in bpy.data.objects if o not in before and o.parent is None]
    return res, tops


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
    legs = ik.LIMBS[:2]

    state = {}

    def fresh():
        res, tops = import_body(scene)
        top = tops[0]
        arm = addon.utils.find_armature_in_hierarchy(top)
        scene.ssf_export_target = top.name
        ctx.view_layer.objects.active = arm
        bpy.ops.object.mode_set(mode='POSE')
        state.update(top=top, arm=arm)
        return res, top, arm

    def thigh_x(arm, limb):
        """The thigh's own turn about its long axis as the game reads it (Euler XYZ, X), deg."""
        return math.degrees(ik._local_now(arm, limb[2][0]).to_3x3().to_euler('XYZ').x)

    def twist_rel(arm, name, thigh):
        pb = arm.pose.bones
        q = (pb[thigh].matrix.inverted() @ pb[name].matrix).to_quaternion()
        a = 2 * math.atan2(q.x, q.w)
        return math.degrees((a + math.pi) % (2 * math.pi) - math.pi)

    def twist_error(arm):
        """Worst |twist bone's turn on the thigh - share x thigh X| over both legs, and the rows."""
        worst, rows = 0.0, []
        for limb in legs:
            x = thigh_x(arm, limb)
            for n, share in ik.thigh_twists(arm, limb):
                got = twist_rel(arm, n, limb[2][0])
                worst = max(worst, abs(got - share * x))
                rows.append(f"{n} {got:.2f} (game {share * x:.2f})")
        return worst, rows

    def body_mesh(arm):
        return next(o for o in bpy.data.objects if o.type == 'MESH' and "Body" in o.name
                    and any(m.type == 'ARMATURE' and m.object == arm for m in o.modifiers))

    def hip_faces(mesh_obj, side):
        groups = {g.index for g in mesh_obj.vertex_groups if g.name in (
            f"{side}_Thigh_Twist", f"{side}_Thigh_Twist1", f"TF_Hip_Outer_{side}", f"TF_Thigh_Front_{side}",
            f"TF_Thigh_InnerUpper_{side}", f"TF_Thigh_Outer_{side}", f"TF_Thigh_Rear_{side}",
            f"TF_Thigh_InnerLower_{side}")}
        verts = {v.index for v in mesh_obj.data.vertices
                 if sum(g.weight for g in v.groups if g.group in groups) > 0.3}
        return [p.index for p in mesh_obj.data.polygons if all(i in verts for i in p.vertices)]

    def skin(mesh_obj, faces):
        """The faces' size and shape posed over rest: {"lo": smallest area ratio, "hi": largest edge
        stretch, "bad": share of faces squashed under half or stretched past double their area,
        "mean": mean |log2 area ratio|}."""
        dg = ctx.evaluated_depsgraph_get()
        ev = mesh_obj.evaluated_get(dg)
        me = ev.to_mesh()
        rest = mesh_obj.data
        lo, hi, bad, logs = 9.0, 0.0, 0, []
        for fi in faces:
            pr, pp = rest.polygons[fi], me.polygons[fi]
            if pr.area > 1e-10:
                ratio = max(pp.area / pr.area, 1e-6)
                lo = min(lo, ratio)
                logs.append(abs(math.log2(ratio)))
                bad += ratio < 0.5 or ratio > 2.0
            vs = list(pr.vertices)
            for a, b in zip(vs, vs[1:] + vs[:1]):
                r = (rest.vertices[a].co - rest.vertices[b].co).length
                if r > 1e-8:
                    hi = max(hi, (me.vertices[a].co - me.vertices[b].co).length / r)
        shear, sheared = [], 0
        for fi in faces:
            vs = list(rest.polygons[fi].vertices)
            worst_corner = 0.0
            for k in range(len(vs)):
                a, b, c = vs[k - 1], vs[k], vs[(k + 1) % len(vs)]
                r1, r2 = rest.vertices[a].co - rest.vertices[b].co, rest.vertices[c].co - rest.vertices[b].co
                p1, p2 = me.vertices[a].co - me.vertices[b].co, me.vertices[c].co - me.vertices[b].co
                if min(r1.length, r2.length, p1.length, p2.length) < 1e-9:
                    continue
                worst_corner = max(worst_corner, abs(math.degrees(p1.angle(p2) - r1.angle(r2))))
            shear.append(worst_corner)
            sheared += worst_corner > 30.0
        ev.to_mesh_clear()
        return {"lo": lo, "hi": hi, "bad": bad / max(1, len(logs)), "mean": sum(logs) / max(1, len(logs)),
                "shear": sum(shear) / max(1, len(shear)), "sheared": sheared / max(1, len(shear))}

    def mute_thighs(arm, muted):
        for limb in legs:
            for n, _s in ik.thigh_twists(arm, limb):
                for c in arm.pose.bones[n].constraints:
                    if c.name == ik.CONSTRAINT_TWIST:
                        c.mute = muted
        ctx.view_layer.update()

    def sit_cross_legged(arm, key_frame=None):
        """With the handles: hips down, each foot under the other knee, the knees out to the sides."""
        pb = arm.pose.bones
        dirs = ik.rest_directions(arm)
        up, fwd = dirs["up"], dirs["forward"]
        com = pb["COM"].matrix.copy()
        com.translation = com.translation - up * 0.62
        pb["COM"].matrix = com
        ctx.view_layer.update()
        if key_frame is not None:
            pb["COM"].keyframe_insert("location", frame=key_frame, group="COM")
        hips = {l[0]: pb[l[2][0]].head.copy() for l in legs}
        floor = min(pb[l[1]].head.dot(up) for l in legs)
        for limb in legs:
            other = hips["R" if limb[0] == "L" else "L"]
            own = hips[limb[0]]
            outward = (own - other)
            outward = (outward - up * outward.dot(up)).normalized()
            t = pb[ik.target_name(limb)]
            m = t.matrix.copy()
            spot = other + fwd * 0.28 - outward * 0.05
            m.translation = spot + up * (floor - spot.dot(up) + 0.06)
            t.matrix = m
            ctx.view_layer.update()
            p = pb[ik.pole_name(limb)]
            m = p.matrix.copy()
            m.translation = own + outward * 0.55 + fwd * 0.35 - up * 0.05
            p.matrix = m
            ctx.view_layer.update()

    try:
        # A rig without IK: nothing of ours on it (the twist bones ride the thigh as the rig has them).
        res, top, arm = fresh()
        check("VCO female imported", 'FINISHED' in res)
        pb = arm.pose.bones
        check("a rig without IK: no constraint on the thigh twist bones",
              not any(pb[n].constraints for s in "LR" for n in (f"{s}_Thigh_Twist", f"{s}_Thigh_Twist1")))
        check("the thigh twist bones are found, hip to knee, with the game's shares",
              [ik.thigh_twists(arm, l) for l in legs] ==
              [[(f"{s}_Thigh_Twist", -0.90), (f"{s}_Thigh_Twist1", -0.50)] for s in "LR"]
              and all(ik.thigh_twists(arm, l) == [] for l in ik.LIMBS[2:]),
              [ik.thigh_twists(arm, l) for l in ik.LIMBS])

        # Unkeyed, IK added at rest, then the sit made with the handles.
        r = bpy.ops.scene_forge.ik_add()
        check("Add IK Legs and Arms runs", r == {'FINISHED'} and ik.has_controls(arm))
        check("each thigh twist bone has the twist constraint on its thigh", all(
            any(c.name == ik.CONSTRAINT_TWIST and c.subtarget == l[2][0] for c in pb[n].constraints)
            for l in legs for n, _s in ik.thigh_twists(arm, l)) and not ik.missing_thigh_twists(arm))
        sit_cross_legged(arm)
        xs = {l[0]: thigh_x(arm, l) for l in legs}
        check("the sit turns both thighs strongly about their length (outward)", all(abs(x) > 40 for x in xs.values()),
              ", ".join(f"{k}_Thigh X {v:.1f} deg" for k, v in xs.items()))
        err_after, rows = twist_error(arm)
        mesh = body_mesh(arm)
        faces = {s: hip_faces(mesh, s) for s in "LR"}
        after_skin = {s: skin(mesh, faces[s]) for s in "LR"}
        heads_after = {p.name: (p.head.copy(), p.tail.copy()) for p in pb if not ik.is_control(p.name)}
        mute_thighs(arm, True)   # the pose as 2.5.39 showed it: the twist bones ride the whole thigh
        err_before, rows_before = twist_error(arm)
        before_skin = {s: skin(mesh, faces[s]) for s in "LR"}
        heads_before = {p.name: (p.head.copy(), p.tail.copy()) for p in pb if not ik.is_control(p.name)}
        mute_thighs(arm, False)
        moved = {n for n in heads_after if max((heads_after[n][0] - heads_before[n][0]).length,
                                               (heads_after[n][1] - heads_before[n][1]).length) > 1e-6}
        allowed = {n for l in legs for t, _s in ik.thigh_twists(arm, l)
                   for n in [t] + [c.name for c in arm.data.bones[t].children_recursive]}
        check("each thigh twist bone shows the game's share of its thigh's turn (2.5.39: none)",
              err_after < 0.05 and err_before > 20, f"worst off {err_after:.4f} deg (2.5.39 {err_before:.1f}); "
              + "; ".join(rows))
        check("only the thigh twist bones and their TF_ children change", moved and moved <= allowed,
              sorted(moved - allowed)[:5] or len(moved))
        for s in "LR":
            b, a = before_skin[s], after_skin[s]
            print(f"INFO hip skin {s} ({len(faces[s])} faces), 2.5.39 -> 2.5.40: faces squashed or stretched past "
                  f"x2 {b['bad'] * 100:.1f}% -> {a['bad'] * 100:.1f}%, mean |log2 area| {b['mean']:.3f} -> "
                  f"{a['mean']:.3f}, smallest area ratio {b['lo']:.3f} -> {a['lo']:.3f}, largest edge stretch "
                  f"{b['hi']:.2f} -> {a['hi']:.2f}, mean worst corner change {b['shear']:.1f} -> {a['shear']:.1f} deg, "
                  f"faces sheared past 30 deg {b['sheared'] * 100:.1f}% -> {a['sheared'] * 100:.1f}%")
        # The wringing shows as sheared faces and overstretched edges; the faces' size changes little
        # either way (the hip bent 90 deg folds the groin both ways, as it does in the game).
        check("the hip skin is less wrung than 2.5.39 showed: fewer sheared faces, less stretch", all(
            after_skin[s]["sheared"] < 0.85 * before_skin[s]["sheared"] and after_skin[s]["hi"] < before_skin[s]["hi"]
            and after_skin[s]["bad"] < before_skin[s]["bad"] for s in "LR"))
        state["skin"] = (before_skin, after_skin, err_before, err_after, xs)

        # Sized with the IK on: the shares hold.
        bpy.ops.object.mode_set(mode='OBJECT')
        scene.ssf_size_stage = 'CUSTOM'
        scene.ssf_actor_size = 0.8
        r = bpy.ops.scene_forge.set_actor_size()
        ctx.view_layer.update()
        err_s, _rows = twist_error(arm)
        check("at size 0.80 the thigh twist bones keep the game's share", r == {'FINISHED'} and err_s < 0.05,
              f"{r}, worst off {err_s:.4f} deg")
        scene.ssf_actor_size = 1.0
        bpy.ops.scene_forge.set_actor_size()

        # Keyed: the clip and Remove.
        res, top, arm = fresh()
        pb = arm.pose.bones
        bpy.ops.scene_forge.new_animation('EXEC_DEFAULT', name="thigh_clip", start='REST', frames=20)
        scene.frame_set(1)
        ctx.view_layer.objects.active = arm
        if arm.mode != 'POSE':
            bpy.ops.object.mode_set(mode='POSE')
        r = bpy.ops.scene_forge.ik_add()
        scene.frame_set(20)
        sit_cross_legged(arm, key_frame=20)
        ik.key_controls_now(arm, 20)
        tw_names = [n for l in legs for n, _s in ik.thigh_twists(arm, l)]
        view = {}
        for f in (1, 10, 20):
            scene.frame_set(f)
            view[f] = {n: twist_rel(arm, n, n.split("_Twist")[0]) for n in tw_names}
            view[f]["err"] = twist_error(arm)[0]
        check("keyed: the twist bones follow on keyed frames and between them",
              max(view[f]["err"] for f in view) < 0.05 and max(abs(view[20][n]) for n in tw_names) > 20,
              ", ".join(f"f{f} worst off {view[f]['err']:.4f}" for f in view))
        tmp = tempfile.mkdtemp(prefix="ssf_ikthigh_")
        scene.ssf_custom_export_path = tmp
        scene.ssf_clip_naming = 'OWN'
        scene.ssf_export_filename = "thigh_clip"
        scene.ssf_contact_pivot = False
        r = bpy.ops.scene_forge.export_clip()
        path = os.path.join(tmp, "thigh_clip.gltf")
        check("Export OSF Clip runs", r == {'FINISHED'} and os.path.isfile(path))
        import contact
        with open(path, "r", encoding="utf-8") as fh:
            gltf = json.load(fh)
        nodes = [n.get("name", "") for n in gltf["nodes"]]
        anim = gltf["animations"][0]
        worst_clip = 0.0
        for n in tw_names:
            idx = nodes.index(n)
            rest_q = Quaternion([gltf["nodes"][idx].get("rotation", [0, 0, 0, 1])[k] for k in (3, 0, 1, 2)])
            ch = [c for c in anim["channels"] if c["target"]["node"] == idx and c["target"]["path"] == "rotation"]
            vals = contact.read_accessor(gltf, anim["samplers"][ch[0]["sampler"]]["output"], {}) if ch else []
            for f in (1, 10, 20):
                v = vals[min(f - 1, len(vals) - 1)] if vals else gltf["nodes"][idx].get("rotation", [0, 0, 0, 1])
                d = Quaternion((v[3], v[0], v[1], v[2])) @ rest_q.inverted()
                a = math.degrees(d.angle)
                a = min(a, 360 - a)
                worst_clip = max(worst_clip, abs(a - abs(view[f][n])))
        check("the clip turns the thigh twist bones as the viewport shows", worst_clip < 0.05,
              f"worst {worst_clip:.4f} deg on frames 1, 10, 20")
        scene.frame_set(20)
        looks = {}
        for f in (1, 10, 20):
            scene.frame_set(f)
            looks[f] = {n: pb[n].matrix.copy() for n in tw_names}
        r = bpy.ops.scene_forge.ik_remove()
        gone = 0.0
        for f in (1, 20):
            scene.frame_set(f)
            gone = max([gone] + [math.degrees(pb[n].matrix.to_quaternion().rotation_difference(
                looks[f][n].to_quaternion()).angle) for n in tw_names])
        check("Remove keeps the thigh twist bones as shown, with no constraint left",
              r == {'FINISHED'} and gone < 0.05 and not any(pb[n].constraints for n in tw_names),
              f"worst {gone:.4f} deg on keyed frames 1 and 20")

        # IK added before 2.5.40: no thigh constraint, the twist bones keyed as a game pose left them.
        res, top, arm = fresh()
        pb = arm.pose.bones
        bpy.ops.scene_forge.new_animation('EXEC_DEFAULT', name="old_sit", start='REST', frames=20)
        game_left = {"L_Thigh_Twist": -6.85, "L_Thigh_Twist1": -3.86, "R_Thigh_Twist": -3.29, "R_Thigh_Twist1": -1.84}
        for f in (1, 20):
            scene.frame_set(f)
            for n, deg in game_left.items():
                pb[n].rotation_mode = 'QUATERNION'
                pb[n].rotation_quaternion = Quaternion((1, 0, 0), math.radians(deg))
                pb[n].keyframe_insert("rotation_quaternion", frame=f, group=n)
        scene.frame_set(1)
        r = bpy.ops.scene_forge.ik_add()
        scene.frame_set(20)
        sit_cross_legged(arm, key_frame=20)
        ik.key_controls_now(arm, 20)
        action = arm.animation_data.action
        for l in legs:
            for n, _s in ik.thigh_twists(arm, l):
                for c in [c for c in pb[n].constraints if c.name == ik.CONSTRAINT_TWIST]:
                    pb[n].constraints.remove(c)
        for fc in action.fcurves:   # their keys as a game pose leaves them (2.5.39's Add kept them)
            name = fc.data_path.split('"')[1] if fc.data_path.startswith('pose.bones["') else ""
            if name in game_left and fc.data_path.endswith("rotation_quaternion"):
                q = Quaternion((1, 0, 0), math.radians(game_left[name]))
                for kp in fc.keyframe_points:
                    kp.co[1] = kp.handle_left[1] = kp.handle_right[1] = q[fc.array_index]
                fc.update()
        other = [p.name for p in pb if not ik.is_control(p.name)
                 and p.name not in {n for l in legs for t, _s in ik.thigh_twists(arm, l)
                                    for n in [t] + [c.name for c in arm.data.bones[t].children_recursive]}]
        old = {}
        for f in (1, 10, 20):
            scene.frame_set(f)
            old[f] = {n: pb[n].matrix.copy() for n in other}
            old[f]["err"] = twist_error(arm)[0]
        scene.frame_set(20)
        check("IK from before 2.5.40 is seen as missing the thigh twist", len(ik.missing_thigh_twists(arm)) == 2
              and not ik.missing_twists(arm), old[20]["err"])
        done = addon.ik_bl.upgrade_all(ctx)
        note = arm.get(addon.ik_bl.NOTE_KEY, "")
        check("opening the file mends it, with a line in the panel", done and not ik.missing_thigh_twists(arm)
              and "thigh twist" in note, note)
        keep, err = 0.0, 0.0
        for f in (1, 10, 20):
            scene.frame_set(f)
            err = max(err, twist_error(arm)[0])
            keep = max([keep] + [(pb[n].matrix.translation - old[f][n].translation).length for n in other])
        check("after it the thigh twist bones show the game's share on every frame, nothing else moved",
              err < 0.05 and keep < 1e-6, f"worst off {err:.4f} deg (was {old[20]['err']:.1f} on frame 20), "
              f"other bones {keep * 1000:.4f} mm")
    except Exception:
        traceback.print_exc()
        check("no exception", False)

    fails = results.count(False)
    print(f"RESULT {len(results) - fails}/{len(results)} passed")
    sys.stdout.flush()
    os._exit(1 if fails else 0)


main()
