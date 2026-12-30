"""Headless Blender 3.6 test of IK Legs on the Terrormorph and Quadruped A (and C), 2.5.32.
Run with LOCALAPPDATA pointed at a scratch folder:
  "C:\\Program Files\\Blender Foundation\\Blender 3.6\\blender.exe" -b --factory-startup
      --python tests/blender_ikcreatures.py
Per rig (Terrormorph Base first, for the takedowns; Quadruped A on the Sirens, his pick), on an
animation keyed the way he keys (A, I, Location and Rotation) on frames 1 and 20, with the other
creature's IK on and a VCO Female with IK Legs and Arms and a keyed crouch in the same file (her
IK, handle keys and crouch must come through every creature step):
- the rig is known and every leg gets a foot and a knee handle (Terrormorph: hind legs, arms,
  three-bone spider legs);
- adding moves nothing on the keyed frames; a second animation of the rig gets its handles keyed;
- Pick Hips picks C_hips and C_spine; G down 0.3 m: every foot stays put (within 1 mm) and the
  legs bend; a foot handle moved carries the foot, every leg bone keeps its length;
  R on a foot handle turns only that foot;
- keying only the hips on a new frame keys every handle there; the IK box warns when the handles
  are not keyed and one click keys them;
- Export OSF Clip writes the legs as the viewport shows them (distances between the feet and
  the hips, every frame) and the clip passes check_clips;
- Remove (keyed frames, and every frame) keeps the look and leaves the other rig's handle keys;
  Add again moves nothing;
Then every Terrormorph and Quadruped A model, and one Quadruped C, takes IK without a move.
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
sys.path.insert(0, os.path.join(REPO, "tests"))
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + ((": " + str(detail)) if detail != "" else ""))
    sys.stdout.flush()


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "scene_forge", os.path.join(REPO, "__init__.py"), submodule_search_locations=[REPO])
    module = importlib.util.module_from_spec(spec)
    sys.modules["scene_forge"] = module
    spec.loader.exec_module(module)
    return module


def clip_world(path, names, fps):
    """{frame: {name: world position}} from the clip's own keys."""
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
        sv = s[1][min(k, len(s[1]) - 1)] if s else n.get("scale", (1, 1, 1))
        for a in range(3):
            m.col[a] *= sv[a]
        m.translation = tv
        return m

    out = {}
    for k, t in enumerate(times):
        frame = round(t * fps) + 1
        out[frame] = {}
        for name in names:
            i = index[name]
            m = local(i, k)
            while i in parent:
                i = parent[i]
                m = local(i, k) @ m
            out[frame][name] = m.translation.copy()
    return out, [n.get("name", "") for n in nodes]


def main():
    scratch = os.environ.get("LOCALAPPDATA", "")
    if "Temp" not in scratch and "tmp" not in scratch.lower():
        print("SKIP: LOCALAPPDATA must point at a scratch folder (folders.json is written there)")
        return
    sys.path.insert(0, REPO)
    addon = load_addon()
    addon.register()
    ik, ikb, ui = addon.ikrig, addon.ik_bl, addon.ui
    from ui_recorder import Recorder
    ctx = bpy.context
    scene = ctx.scene
    scene.render.fps = 30
    out_dir = tempfile.mkdtemp(prefix="ssf_ikcreatures_")

    def mode_object():
        if ctx.object is not None and ctx.object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

    def imp(race, model, sub=None):
        scene.ssf_selected_race = race
        if sub:
            scene.ssf_selected_subfolder = sub
        scene.ssf_selected_model = model
        before = set(bpy.data.objects)
        bpy.ops.scene_forge.import_model()
        top = next(o for o in bpy.data.objects if o not in before and o.parent is None)
        return top, addon.utils.find_armature_in_hierarchy(top)

    def target(top, rig):
        mode_object()
        scene.ssf_export_target = top.name
        for o in ctx.view_layer.objects:
            o.select_set(False)
        ctx.view_layer.objects.active = rig
        rig.select_set(True)

    def game(rig):
        return [b.name for b in rig.data.bones if not ik.is_control(b.name)]

    def snap(rig, names):
        return {n: rig.pose.bones[n].matrix.copy() for n in names}

    def gap(rig, before, names):
        pb = rig.pose.bones
        move = max((pb[n].matrix.translation - before[n].translation).length for n in names)
        turn = 0.0
        for n in names:
            d = pb[n].matrix.to_quaternion().rotation_difference(before[n].to_quaternion()).angle
            turn = max(turn, math.degrees(min(d, 2 * math.pi - d)))
        return move, turn

    def pose_and_key(top, rig, name, seed):
        """An animation keyed as he keys: game bones turned, the hips lowered, A, I, LocRot."""
        target(top, rig)
        scene.frame_set(1)
        bpy.ops.scene_forge.new_animation('EXEC_DEFAULT', name=name, start='CURRENT', frames=40,
            target_only=True)   # each actor set up on its own (2.5.41: the default is every actor)
        mode_object()
        pb = rig.pose.bones
        legs = ik.limbs_of(rig)
        for f, amount in ((1, 0.0), (20, 1.0)):
            scene.frame_set(f)
            for i, limb in enumerate(legs):
                for j, n in enumerate(limb[2]):
                    q = Quaternion(Vector((1, 0.3 * j, 0.2 * (i % 2))).normalized(), amount * (0.08 + 0.03 * seed) * (1 if j else -1))
                    pb[n].rotation_mode = 'QUATERNION'
                    pb[n].rotation_quaternion = q
            pb["C_hips"].location = Vector((0, 0, 0)) if not amount else Vector((0.02, -0.05, 0.03))
            for p in pb:
                if not p.bone.hide and not ik.is_control(p.name):
                    p.keyframe_insert("location", frame=f)
                    p.keyframe_insert("rotation_quaternion", frame=f)
        ctx.view_layer.update()
        return rig.animation_data.action

    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    tm_top, tm = imp("Terrormorph", "Base.gltf")
    qa_top, qa = imp("QuadrupedA", "Sirens.gltf")
    qa_top.location.x += 4.0
    ctx.view_layer.update()
    # Her, with IK Legs and Arms on and a crouch keyed on 1 and 40 (as in blender_ikkeys).
    her_top = her = None
    gb = [m for m in addon_utils.modules() if getattr(m, "bl_info", {}).get("name") == addon.vco_import.GB_NAME]
    try:
        addon.vco.find_vco()
        has_vco = bool(gb)
    except addon.vco.VcoError:
        has_vco = False
    if has_vco:
        addon_utils.enable(gb[0].__name__, default_set=True)
        her_top, her = imp("Human", "vco:VCO_F", "Female")
        her_top.location.x -= 4.0
        target(her_top, her)
        scene.frame_set(1)
        bpy.ops.scene_forge.new_animation('EXEC_DEFAULT', name="terror_takedown_1_start", start='CURRENT', frames=40,
            target_only=True)   # each actor set up on its own (2.5.41: the default is every actor)
        mode_object()
        bpy.ops.scene_forge.ik_add()
        mode_object()
        hpb = her.pose.bones
        lf, rf = ik.target_name(ik.LIMBS[0]), ik.target_name(ik.LIMBS[1])
        for f, (drop, spread) in ((1, (0.0, 0.0)), (40, (0.35, 0.15))):
            scene.frame_set(f)
            hpb["COM"].location = Vector((0, 0, -drop))
            hpb[lf].location = Vector((spread, 0, 0))
            hpb[rf].location = Vector((-spread, 0, 0))
            for p in hpb:
                if not p.bone.hide:
                    p.keyframe_insert("location", frame=f)
                    p.keyframe_insert("rotation_quaternion", frame=f)
        ctx.view_layer.update()
    else:
        print("NOTE no VCO or Geometry Bridge on this machine: her part is skipped")

    def her_state():
        """(IK on, her handle curves, {frame: [L_Foot, R_Foot, COM world positions]}) or None."""
        if her is None:
            return None
        h = bpy.data.objects[her_name]
        act = h.animation_data.action
        curves = sorted(c.data_path + str(c.array_index) for c in act.fcurves if 'SSF_IK' in c.data_path)
        pos = {}
        keep = scene.frame_current
        for f in (1, 40):
            scene.frame_set(f)
            pos[f] = [(h.matrix_world @ h.pose.bones[n].head).copy() for n in ("L_Foot", "R_Foot", "COM")]
        scene.frame_set(keep)
        return ik.has_controls(h), curves, pos

    def her_kept(before, label):
        if before is None:
            return
        now = her_state()
        moved = max((a - b).length for f in before[2] for a, b in zip(before[2][f], now[2][f]))
        check(f"{label}: her IK, her {len(before[1])} handle curves and her crouch are untouched",
              now[0] and now[1] == before[1] and len(before[1]) >= 8 and moved < 1e-5,
              f"{moved * 1000:.4f} mm, curves {len(before[1])} -> {len(now[1])}")
    her_name = her.name if her is not None else ""
    her0 = her_state()
    check("the Terrormorph is known: hind legs, arms and spider legs",
          ik.rig_set(tm) and ik.rig_set(tm)[0] == "terrormorph" and len([l for l in ik.limbs_of(tm) if ik.is_leg(l)]) == 6,
          [l[4] for l in ik.limbs_of(tm)])
    check("Quadruped A (Sirens) is known: front and back legs",
          ik.rig_set(qa) and ik.rig_set(qa)[0] == "quadruped" and len([l for l in ik.limbs_of(qa) if ik.is_leg(l)]) == 4,
          [l[4] for l in ik.limbs_of(qa)])
    acts = {"tm": pose_and_key(tm_top, tm, "terror_takedown_1_start_x", 0),
            "qa": pose_and_key(qa_top, qa, "anky_nurse_1_loop_x", 1)}
    seconds = {"tm": pose_and_key(tm_top, tm, "terror_takedown_1_end_x", 2),
               "qa": pose_and_key(qa_top, qa, "anky_nurse_1_end_x", 3)}
    tm.animation_data.action, qa.animation_data.action = acts["tm"], acts["qa"]
    rigs = {"tm": (tm_top, tm, "Terrormorph"), "qa": (qa_top, qa, "Sirens")}
    check("Sirens is the Quadruped A skeleton (its legs found by the same names)", ik.rig_set(qa)[0] == "quadruped")
    want = {}
    for key, (top, rig, label) in rigs.items():
        names = game(rig)
        want[key] = {}
        for f in (1, 20):
            scene.frame_set(f)
            want[key][f] = snap(rig, names)
    for key, (top, rig, label) in rigs.items():
        target(top, rig)
        scene.frame_set(20)
        r = bpy.ops.scene_forge.ik_add()
        mode_object()
        legs = ik.limbs_of(rig)
        handles = ik.handle_names(rig)
        check(f"{label}: Add IK Legs and Arms runs, a foot and a knee handle per leg",
              r == {'FINISHED'} and ik.BODY in handles
              and len([h for h in handles if h not in (ik.BODY, ik.FINGERS)]) == 2 * len(legs) - sum(ik.is_face(l) or ik.one_bone(l) for l in legs)
              and all(ik.target_name(l) in handles and (ik.is_face(l) or ik.one_bone(l) or ik.pole_name(l) in handles) for l in legs), sorted(handles))
        worst = (0.0, 0.0)
        for f in (1, 20):
            scene.frame_set(f)
            m = gap(rig, want[key][f], game(rig))
            worst = (max(worst[0], m[0]), max(worst[1], m[1]))
        check(f"{label}: adding moves nothing on the keyed frames", worst[0] < 0.0005 and worst[1] < 0.05,
              f"{worst[0] * 1000:.4f} mm, {worst[1]:.4f} deg")
        check(f"{label}: the rig's second animation has its handles keyed too",
              ik.has_handle_keys(seconds[key]) and not ik.unkeyed_handle_frames(rig, seconds[key]))
        check(f"{label}: Pick Hips picks C_hips and C_spine (C_hips active)",
              rig.data.bones.active and rig.data.bones.active.name == "C_hips"
              and rig.data.bones["C_spine"].select and rig.data.bones["C_hips"].select)
        mode_object()
        her_kept(her0, f"{label}: Add IK with her in the file (Target on the creature)")

    # Posing with the handles (on the Terrormorph's frame 30, the quadruped's 30).
    for key, (top, rig, label) in rigs.items():
        target(top, rig)
        pb = rig.pose.bones
        legs = [l for l in ik.limbs_of(rig) if ik.is_leg(l)]  # the legs (the head rides on the chest)
        scene.frame_set(30)
        tips = {l[1]: pb[l[1]].head.copy() for l in legs}
        lengths = {n: (pb[n].tail - pb[n].head).length for l in legs for n in l[2]}
        joints = {l: [pb[n].head.copy() for n in l[2]] for l in legs}
        for n in ("C_hips", "C_spine"):
            down = rig.matrix_world.to_3x3().inverted() @ Vector((0, 0, -0.3))  # world down, in pose space
            pb[n].location = pb[n].location + pb[n].bone.matrix_local.to_3x3().inverted() @ down
        ctx.view_layer.update()
        feet = max((pb[t].head - tips[t]).length for t in tips)
        bent = min(max((pb[n].head - j).length for n, j in zip(l[2][1:], joints[l][1:])) for l in legs)
        check(f"{label}: hips down 0.3 m, every foot stays put and every leg bends",
              feet < 0.001 and bent > 0.01, f"feet {feet * 1000:.3f} mm, least knee move {bent * 1000:.1f} mm")
        kept = max(abs((pb[n].tail - pb[n].head).length - lengths[n]) for n in lengths)
        check(f"{label}: ... every leg bone keeps its length", kept < 1e-4, kept)
        legb = legs[-1]
        h = pb[ik.target_name(legb)]
        h.location = h.location + Vector((0.12, 0.05, 0.08))
        ctx.view_layer.update()
        hm = h.head
        check(f"{label}: a foot handle moved ({legb[4]}): its foot comes along",
              (pb[legb[1]].head - hm).length < 0.002, f"{(pb[legb[1]].head - hm).length * 1000:.3f} mm")
        before = snap(rig, legb[2])
        tip_before = pb[legb[1]].matrix.copy()
        h.rotation_quaternion = Quaternion((0, 0, 1), 0.5) @ h.rotation_quaternion
        ctx.view_layer.update()
        moved = gap(rig, before, legb[2])
        d = pb[legb[1]].matrix.to_quaternion().rotation_difference(tip_before.to_quaternion()).angle
        check(f"{label}: R on that foot handle turns only the foot, the leg stays",
              moved[0] < 1e-5 and moved[1] < 0.01 and math.degrees(d) > 20, (moved, math.degrees(d)))
        # Keying only the hips on frame 30 keys every handle there.
        pb["C_hips"].keyframe_insert("location", frame=30)
        ctx.view_layer.update()
        keyed = ik._key_frames_of(rig.animation_data.action, set(ik.handle_names(rig)))
        check(f"{label}: keying only the hips on frame 30 keys every handle there",
              all(30 in keyed.get(n, ()) for n in ik.handle_names(rig)), {k: sorted(v) for k, v in keyed.items()})
        mode_object()

    # The warning: handles never keyed (as an animation from elsewhere).
    top, rig, label = rigs["qa"]
    target(top, rig)
    act = rig.animation_data.action
    with ik.quiet():
        saved = [(c.data_path, c.array_index, [tuple(k.co) for k in c.keyframe_points])
                 for c in act.fcurves if c.data_path.startswith('pose.bones["SSF_IK')]
        for c in [c for c in act.fcurves if c.data_path.startswith('pose.bones["SSF_IK')]:
            act.fcurves.remove(c)
    holder = type("P", (), {})()
    holder.layout = Recorder()
    ui.SSF_PT_Panel.draw(holder, ctx)
    log = holder.layout.log
    check("Sirens: the IK box says the handles are not keyed and offers the fix",
          ("label", "IK handles are not keyed: your pose is not saved") in log
          and any(e[0] == "operator" and e[1] == "scene_forge.ik_key_as_shown" for e in log),
          [e for e in log if e[0] == "label"][:12])
    r = bpy.ops.scene_forge.ik_key_as_shown()
    check("... one click keys them", r == {'FINISHED'} and not ik.unkeyed_handle_frames(rig))
    mode_object()

    # Export writes what the view shows.
    for key, (top, rig, label) in rigs.items():
        target(top, rig)
        legs = ik.limbs_of(rig)
        pts = ["C_hips", "C_spine"] + [l[1] for l in legs] + [ik.knee_of(l) for l in legs]
        scene.ssf_custom_export_path = out_dir
        scene.ssf_clip_naming = 'OWN'
        scene.ssf_export_filename = f"ik_{key}"
        r = bpy.ops.scene_forge.export_clip()
        mode_object()
        path = os.path.join(out_dir, f"ik_{key}.gltf")
        if r != {'FINISHED'} or not os.path.exists(path):
            check(f"{label}: Export OSF Clip writes the clip", False, r)
            continue
        clip, node_names = clip_world(path, pts, scene.render.fps)
        first, last = (int(v) for v in rig.animation_data.action.frame_range)
        view = {}
        for f in range(first, last + 1):
            scene.frame_set(f)
            view[f] = {n: rig.pose.bones[n].head.copy() for n in pts}

        def dists(d):
            return [(d[a] - d[b]).length for i, a in enumerate(pts) for b in pts[i + 1:]]
        best = None
        for off in range(-2, 3):
            pairs = [(k, k + off) for k in clip if k + off in view]
            if len(pairs) < len(clip) - 1:
                continue
            w = max(abs(x - y) for k, v in pairs for x, y in zip(dists(clip[k]), dists(view[v])))
            if best is None or w < best[0]:
                best = (w, off)
        check(f"{label}: Export OSF Clip writes the legs as the viewport shows them, every frame",
              best is not None and best[0] < 0.0005 and len(clip) == last - first + 1,
              (best, len(clip), last - first + 1))
        check(f"{label}: ... no IK bone in the clip", not any(n.startswith("SSF_") for n in node_names))
    sys.path.insert(0, os.path.join(REPO, "tools"))
    import check_clips

    class Out:
        text = ""

        def write(self, t):
            Out.text += t
    checked, failed = check_clips.check([out_dir], out=Out())
    check("both clips pass check_clips", checked == 2 and failed == 0, Out.text.strip()[-400:])

    # Remove keeps the look, only on that rig; Add again moves nothing.
    snapfile = os.path.join(out_dir, "snap.blend")
    bpy.ops.wm.save_as_mainfile(filepath=snapfile, copy=True)
    keep = {k: (rigs[k][0].name, rigs[k][1].name, rigs[k][1].animation_data.action.name) for k in rigs}
    for every in (False, True):
        for key in ("tm", "qa"):
            bpy.ops.wm.open_mainfile(filepath=snapfile)
            ctx = bpy.context
            scene = ctx.scene
            top, rig = bpy.data.objects[keep[key][0]], bpy.data.objects[keep[key][1]]
            other = "qa" if key == "tm" else "tm"
            orig = bpy.data.objects[keep[other][1]]
            oact = orig.animation_data.action
            ocurves = sorted(c.data_path + str(c.array_index) for c in oact.fcurves if 'SSF_IK' in c.data_path)
            label = rigs[key][2]
            her1 = her_state()
            frames = ik.keyed_frames(rig.animation_data.action)
            names = game(rig)
            shown = {}
            for f in frames:
                scene.frame_set(f)
                shown[f] = snap(rig, names)
            target(top, rig)
            scene.ssf_ik_keep_between = every
            r = bpy.ops.scene_forge.ik_remove()
            mode_object()
            worst = (0.0, 0.0)
            for f in frames:
                scene.frame_set(f)
                m = gap(rig, shown[f], names)
                worst = (max(worst[0], m[0]), max(worst[1], m[1]))
            ocurves2 = sorted(c.data_path + str(c.array_index) for c in oact.fcurves if 'SSF_IK' in c.data_path)
            how = "every frame" if every else "keyed frames"
            check(f"{label}: Remove ({how}) keeps the look on every keyed frame, no IK bone left",
                  r == {'FINISHED'} and not ik.has_controls(rig) and worst[0] < 0.0005 and worst[1] < 0.05,
                  f"{worst[0] * 1000:.4f} mm, {worst[1]:.4f} deg")
            check(f"{label}: ... the other creature keeps its IK and handle keys",
                  ik.has_controls(orig) and ocurves == ocurves2 and ocurves, len(ocurves))
            her_kept(her1, f"{label}: ... Remove ({how})")
            if not every:
                target(top, rig)
                r = bpy.ops.scene_forge.ik_add()
                mode_object()
                worst = (0.0, 0.0)
                for f in frames:
                    scene.frame_set(f)
                    m = gap(rig, shown[f], names)
                    worst = (max(worst[0], m[0]), max(worst[1], m[1]))
                check(f"{label}: Add again moves nothing", r == {'FINISHED'} and worst[0] < 0.0005,
                      f"{worst[0] * 1000:.4f} mm, {worst[1]:.4f} deg")
                her_kept(her1, f"{label}: ... Remove then Add")

    # Every model takes it.
    ctx = bpy.context
    scene = ctx.scene
    scene.render.fps = 30
    models = [("Terrormorph", m) for m in ("Anomaly.gltf", "Base.gltf", "Plated.gltf")]
    models += [("QuadrupedA", m) for m in sorted(os.listdir(os.path.join(REPO, "templates", "QuadrupedA")))
               if m.endswith(".gltf")]
    models += [("QuadrupedC", "Piglet.gltf")]
    bad = []
    for race, model in models:
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o, do_unlink=True)
        for a in list(bpy.data.actions):
            bpy.data.actions.remove(a)
        try:
            top, rig = imp(race, model)
            act = pose_and_key(top, rig, "t_1_start_x", 1)
            names = game(rig)
            scene.frame_set(20)
            before = snap(rig, names)
            r = bpy.ops.scene_forge.ik_add()
            mode_object()
            scene.frame_set(20)
            m = gap(rig, before, names)
            if r != {'FINISHED'} or m[0] > 0.0005 or m[1] > 0.05:
                bad.append((model, r, round(m[0] * 1000, 4), round(m[1], 4)))
        except Exception as err:
            bad.append((model, repr(err)))
    check(f"every Terrormorph and Quadruped A model and a Quadruped C ({len(models)}) takes IK without a move",
          not bad, bad)


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)
passed = sum(results)
print(f"IKCREATURES {'PASS' if results and all(results) else 'FAIL'}: {passed} passed, {len(results) - passed} failed")
sys.stdout.flush()
os._exit(0 if results and all(results) else 1)
