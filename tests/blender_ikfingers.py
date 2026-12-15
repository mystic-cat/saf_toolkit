"""Headless Blender 3.6 test of the Terrormorph face-finger IK (2.5.37).
Needs Starfield Geometry Bridge; skips with a note if it is missing.
Base, Anomaly and Plated:
- Add IK puts a handle on each of the seven face finger tips and one Face Fingers handle; the
  bend handles are hidden; nothing moves on any keyed frame of two animations;
- a tip handle bends its finger (no stretch), the others stay;
- G, R and S on Face Fingers move, turn and spread every tip handle together, the fingers follow;
- the head, the jaw (its two fingers) and the Body handle carry the fingers;
- keying, the not-keyed warning, Pick Face Fingers;
- Export OSF Clip writes what the view shows (finger bones keyed, no IK bone), passes check_clips;
- Remove (keyed frames, every frame) keeps the look;
- a Terrormorph with IK from before 2.5.37: Add Face Finger IK moves nothing on any keyed frame.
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
from mathutils import Matrix, Quaternion, Vector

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
        print("SKIP: LOCALAPPDATA must point at a scratch folder")
        return
    sys.path.append(os.path.join(os.environ["APPDATA"], "Blender Foundation", "Blender", "3.6", "scripts", "addons"))
    sys.path.insert(0, REPO)
    addon = load_addon()
    addon.register()
    ik, ui = addon.ikrig, addon.ui
    from ui_recorder import Recorder
    gb = [m for m in addon_utils.modules() if getattr(m, "bl_info", {}).get("name") == addon.vco_import.GB_NAME]
    if not gb:
        print("SKIP no Geometry Bridge")
        return
    addon_utils.enable(gb[0].__name__, default_set=True)
    ctx = bpy.context
    scene = ctx.scene
    scene.render.fps = 30
    out_dir = tempfile.mkdtemp(prefix="ssf_ikfingers_")

    def mode_object():
        if ctx.object is not None and ctx.object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

    def imp(model):
        mode_object()
        scene.ssf_selected_race = "Terrormorph"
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

    def shown(rig, acts):
        keep = rig.animation_data.action
        out = {}
        for a in acts:
            rig.animation_data.action = a
            for f in ik.keyed_frames(a):
                scene.frame_set(f)
                out[(a.name, f)] = {n: rig.pose.bones[n].matrix.copy() for n in game(rig)}
        rig.animation_data.action = keep
        return out

    def worst_vs(rig, before):
        keep = rig.animation_data.action
        w = (0.0, 0.0)
        pb = rig.pose.bones
        for (an, f), pose in before.items():
            rig.animation_data.action = bpy.data.actions[an]
            scene.frame_set(f)
            for n, m in pose.items():
                d = pb[n].matrix.to_quaternion().rotation_difference(m.to_quaternion()).angle
                w = (max(w[0], (pb[n].matrix.translation - m.translation).length),
                     max(w[1], math.degrees(min(d, 2 * math.pi - d))))
        rig.animation_data.action = keep
        return w

    def anim(top, rig, name, k1):
        target(top, rig)
        scene.frame_set(1)
        bpy.ops.scene_forge.new_animation('EXEC_DEFAULT', name=name, start='CURRENT', frames=40)
        mode_object()
        pb = rig.pose.bones
        for f, k in ((1, 0.0), (20, 1.0)):
            scene.frame_set(f)
            pb["C_hips"].location = Vector((0, 0, -0.06 * k * k1))
            for n in (b.name for b in rig.data.bones if "faceFinger" in b.name and b.name[-1] in "123"):
                pb[n].rotation_quaternion = Quaternion((1, 0, 0), 0.25 * k * k1)   # curl the fingers
            pb["C_Jaw"].rotation_quaternion = Quaternion((1, 0, 0), 0.15 * k * k1)
            for p in pb:
                if not p.bone.hide and not ik.is_control(p.name) and not p.name.startswith("TF_"):
                    p.keyframe_insert("location", frame=f)
                    p.keyframe_insert("rotation_quaternion", frame=f)
        ctx.view_layer.update()
        return rig.animation_data.action

    def heads(rig, names):
        return {n: (rig.matrix_world @ rig.pose.bones[n].head).copy() for n in names}

    def lengths(rig, fingers):
        pb = rig.pose.bones
        out = {}
        for l in fingers:
            joints = [pb[n].head for n in l[2]] + [pb[l[1]].head]
            out[l[1]] = [(joints[i + 1] - joints[i]).length for i in range(len(joints) - 1)]
        return out

    def stretch(a, b):
        return max(abs(x - y) for k in a for x, y in zip(a[k], b[k]))

    def reached(rig, fingers):
        """Worst gap (m) of a tip from its handle, a finger stretched out straight excepted."""
        pb = rig.pose.bones
        w = 0.0
        for l in fingers:
            gap = (pb[l[1]].head - pb[ik.target_name(l)].head).length
            reach = sum(ik._limb_length(rig, l) for _ in [0])
            if (pb[ik.target_name(l)].head - pb[l[2][0]].head).length < reach * 0.98:
                w = max(w, gap)
        return w

    for model in ("Base.gltf", "Anomaly.gltf", "Plated.gltf"):
        label = model.split(".")[0]
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o, do_unlink=True)
        for a in list(bpy.data.actions):
            bpy.data.actions.remove(a)
        top, rig = imp(model)
        face = ik.face_fingers(rig)
        fingers = face[2] if face else ()
        check(f"{label}: seven face fingers of four bones found",
              len(fingers) == 7 and all(len(l[2]) == 3 for l in fingers), [l[4] for l in fingers])
        a1 = anim(top, rig, f"{label}_a", 1.0)
        a2 = anim(top, rig, f"{label}_b", -0.6)
        rig.animation_data.action = a1
        before = shown(rig, [a1, a2])
        target(top, rig)
        scene.frame_set(20)
        r = bpy.ops.scene_forge.ik_add()
        mode_object()
        pb = rig.pose.bones
        handles = set(ik.handle_names(rig))
        check(f"{label}: Add IK puts a handle on each finger tip and a Face Fingers handle; bend handles hidden",
              r == {'FINISHED'} and ik.FINGERS in handles and all(ik.target_name(l) in handles for l in fingers)
              and not any(ik.pole_name(l) in handles for l in fingers) and ik.FINGERS_JAW not in handles,
              sorted(h for h in handles if "Finger" in h))
        w = worst_vs(rig, before)
        check(f"{label}: ... and moves nothing on any keyed frame of both animations", w[0] < 0.0005 and w[1] < 0.05,
              f"{w[0] * 1000:.4f} mm, {w[1]:.4f} deg")

        scene.frame_set(30)
        target(top, rig)
        mw = rig.matrix_world
        tips = [l[1] for l in fingers]
        len0 = lengths(rig, fingers)
        # a tip handle bends its finger
        one = fingers[0]
        h0 = heads(rig, tips)
        t = pb[ik.target_name(one)]
        root = pb[one[2][0]].head
        t.matrix = Matrix.Translation((root - t.head) * 0.15) @ t.matrix
        ctx.view_layer.update()
        h1 = heads(rig, tips)
        others = max((h1[n] - h0[n]).length for n in tips if n != one[1])
        check(f"{label}: a tip handle bends its finger to it, the other fingers stay, nothing stretches",
              (h1[one[1]] - h0[one[1]]).length > 0.005 and reached(rig, [one]) < 0.001 and others < 1e-5
              and stretch(len0, lengths(rig, fingers)) < 0.0005,
              (round((h1[one[1]] - h0[one[1]]).length, 4), reached(rig, [one]), others, stretch(len0, lengths(rig, fingers))))
        # G, R, S on Face Fingers
        g = pb[ik.FINGERS]
        tw0 = heads(rig, [ik.target_name(l) for l in fingers])

        def carried(before_m, before_h):
            """Each tip handle moved as its carrier (Face Fingers, or its jaw twin) moved."""
            out = {}
            for l in fingers:
                n = ik.target_name(l)
                c = rig.data.bones[n].parent.name
                out[n] = (mw @ pb[c].matrix) @ (mw @ before_m[c]).inverted() @ before_h[n]
            return out

        def carriers():
            return {n: pb[n].matrix.copy() for n in (ik.FINGERS, ik.FINGERS_JAW)}
        c0 = carriers()
        pivot = mw @ g.head
        inward = (mw @ pb["C_Head"].head - pivot).normalized() * 0.02
        g.matrix = mw.inverted() @ Matrix.Translation(inward) @ mw @ g.matrix
        ctx.view_layer.update()
        tw1 = heads(rig, [ik.target_name(l) for l in fingers])
        exp = carried(c0, tw0)
        e = max((tw1[n] - exp[n]).length for n in tw0)
        head_ones = [ik.target_name(l) for l in fingers if rig.data.bones[ik.target_name(l)].parent.name == ik.FINGERS]
        e = max(e, max((tw1[n] - tw0[n] - inward).length for n in head_ones))
        twin = max(abs(x - y) for r1, r2 in zip(ik._local_now(rig, ik.FINGERS_JAW), ik._local_now(rig, ik.FINGERS)) for x, y in zip(r1, r2))
        check(f"{label}: the jaw fingers' hidden twin takes Face Fingers' own move (as seen from the jaw)", twin < 1e-6, twin)
        c1 = carriers()
        check(f"{label}: G on Face Fingers moves all seven tip handles, the fingers follow, nothing stretches",
              e < 1e-5 and reached(rig, fingers) < 0.001 and stretch(len0, lengths(rig, fingers)) < 0.0005,
              (e, reached(rig, fingers)))
        pivot = mw @ g.head
        turn = Matrix.Rotation(math.radians(15), 4, (mw.to_3x3() @ (g.tail - g.head)).normalized())
        spin = Matrix.Translation(pivot) @ turn @ Matrix.Translation(-pivot)
        g.matrix = mw.inverted() @ spin @ mw @ g.matrix
        ctx.view_layer.update()
        tw2 = heads(rig, [ik.target_name(l) for l in fingers])
        exp = carried(c1, tw1)
        e = max((tw2[n] - exp[n]).length for n in tw1)
        e = max(e, max((tw2[n] - (spin @ tw1[n])).length for n in head_ones))
        c2 = carriers()
        check(f"{label}: R on Face Fingers turns all seven about it, the fingers follow",
              e < 1e-5 and reached(rig, fingers) < 0.001 and stretch(len0, lengths(rig, fingers)) < 0.0005,
              (e, reached(rig, fingers)))
        g.scale = (1.15, 1.15, 1.15)
        ctx.view_layer.update()
        tw3 = heads(rig, [ik.target_name(l) for l in fingers])
        exp = carried(c2, tw2)
        e = max((tw3[n] - exp[n]).length for n in tw2)
        e = max(e, max(((tw3[n] - pivot) - (tw2[n] - pivot) * 1.15).length for n in head_ones))
        check(f"{label}: S on Face Fingers spreads the tip handles from it, nothing stretches",
              e < 1e-5 and stretch(len0, lengths(rig, fingers)) < 0.0005, (e, stretch(len0, lengths(rig, fingers))))
        # head, jaw and Body carry them
        for bone, which in (("C_Head", fingers), ("C_Jaw", [l for l in fingers if "faceFingerD" in l[1]])):
            hb = pb[bone]
            rel0 = {n: (mw @ hb.matrix).inverted() @ (mw @ pb[n].head) for n in [l[1] for l in which]}
            stay0 = heads(rig, [l[1] for l in fingers if l not in which])
            hb.rotation_quaternion = Quaternion((1, 0, 0), 0.2) @ hb.rotation_quaternion
            ctx.view_layer.update()
            rel1 = {n: (mw @ hb.matrix).inverted() @ (mw @ pb[n].head) for n in rel0}
            e = max((rel1[n] - rel0[n]).length for n in rel0)
            stay = max([(v - heads(rig, [n])[n]).length for n, v in stay0.items()] or [0.0])
            check(f"{label}: turning {bone} carries its {len(which)} fingers with it" + (", the others stay" if stay0 else ""),
                  len(which) and e < 0.001 and stay < 1e-5, (e, stay))
        b = pb[ik.BODY]
        h0 = heads(rig, tips)
        move = Vector((0.2, 0.1, 0.0))
        b.matrix = mw.inverted() @ Matrix.Translation(move) @ mw @ b.matrix
        ctx.view_layer.update()
        h1 = heads(rig, tips)
        e = max((h1[n] - h0[n] - move).length for n in tips)
        check(f"{label}: G on Body carries the face fingers", e < 0.001, e)
        # key with the body, the warning, Pick
        pb["C_hips"].keyframe_insert("location", frame=30)
        ctx.view_layer.update()
        keyed = ik._key_frames_of(rig.animation_data.action, {ik.FINGERS, ik.target_name(one)})
        check(f"{label}: keying the body keys Face Fingers and the tip handles there",
              all(30 in keyed.get(n, ()) for n in (ik.FINGERS, ik.target_name(one))))
        with ik.quiet():
            for c in [c for c in rig.animation_data.action.fcurves if c.data_path.startswith(f'pose.bones["{ik.FINGERS}"]')]:
                for kp in [k for k in c.keyframe_points if int(round(k.co.x)) == 30]:
                    c.keyframe_points.remove(kp)
        holder = type("P", (), {})()
        holder.layout = Recorder()
        ui.SSF_PT_Panel.draw(holder, ctx)
        check(f"{label}: the IK box warns when Face Fingers is not keyed, and has Pick Face Fingers",
              ("label", "IK handles are not keyed: your pose is not saved") in holder.layout.log
              and ("operator", "scene_forge.ik_grab_hips", "Pick Face Fingers") in holder.layout.log)
        bpy.ops.scene_forge.ik_key_as_shown()
        mode_object()
        check(f"{label}: ... one click keys it", not ik.unkeyed_handle_frames(rig))
        target(top, rig)
        bpy.ops.scene_forge.ik_grab_hips(fingers=True)
        check(f"{label}: Pick Face Fingers picks it", rig.data.bones.active is not None
              and rig.data.bones.active.name == ik.FINGERS and rig.mode == 'POSE')
        mode_object()

        # Export
        pts = [l[1] for l in fingers] + [l[2][1] for l in fingers] + ["C_Head", "C_hips"]
        scene.ssf_custom_export_path = out_dir
        scene.ssf_clip_naming = 'OWN'
        scene.ssf_export_filename = f"ikfingers_{label}"
        target(top, rig)
        r = bpy.ops.scene_forge.export_clip()
        mode_object()
        path = os.path.join(out_dir, f"ikfingers_{label}.gltf")
        clip, node_names = clip_world(path, pts, scene.render.fps) if os.path.exists(path) else ({}, [])
        first, last = (int(v) for v in rig.animation_data.action.frame_range)
        view = {}
        for f in range(first, last + 1):
            scene.frame_set(f)
            view[f] = {n: rig.pose.bones[n].head.copy() for n in pts}

        def dists(dd):
            return [(dd[a] - dd[b]).length for i, a in enumerate(pts) for b in pts[i + 1:]]
        best = None
        for off in range(-2, 3):
            pairs = [(k, k + off) for k in clip if k + off in view]
            if clip and len(pairs) >= len(clip) - 1:
                gw = max(abs(x - y) for k, v in pairs for x, y in zip(dists(clip[k]), dists(view[v])))
                best = gw if best is None else min(best, gw)
        g_ = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {"nodes": [], "animations": []}
        idx = {n.get("name"): i for i, n in enumerate(g_["nodes"])}
        keyed_nodes = {c["target"]["node"] for a in g_["animations"][:1] for c in a["channels"]}
        check(f"{label}: Export OSF Clip writes what the view shows, the finger bones keyed, no IK bone",
              r == {'FINISHED'} and best is not None and best < 0.0005 and not any(n.startswith("SSF_") for n in node_names)
              and all(idx.get(n) in keyed_nodes for l in fingers for n in (*l[2], l[1])), best)
        problems, _w = addon.clipfix.check_file(path) if os.path.exists(path) else (["no file"], [])
        check(f"{label}: ... and passes check_clips", not problems, problems)

        # Remove
        snapfile = os.path.join(out_dir, f"{label}.blend")
        bpy.ops.wm.save_as_mainfile(filepath=snapfile, copy=True)
        names0 = (top.name, rig.name)
        for every in (False, True):
            bpy.ops.wm.open_mainfile(filepath=snapfile)
            ctx = bpy.context
            scene = ctx.scene
            top, rig = bpy.data.objects[names0[0]], bpy.data.objects[names0[1]]
            acts = [a for a in ik.own_actions(ctx, rig) if ik.keyed_frames(a)]
            before = shown(rig, acts)
            target(top, rig)
            scene.ssf_ik_keep_between = every
            r = bpy.ops.scene_forge.ik_remove()
            mode_object()
            w = worst_vs(rig, before)
            check(f"{label}: Remove ({'every frame' if every else 'keyed frames'}) keeps the look, {len(acts)} animations",
                  r == {'FINISHED'} and not ik.has_controls(rig) and w[0] < 0.0005 and w[1] < 0.05,
                  f"{w[0] * 1000:.4f} mm, {w[1]:.4f} deg")

        # IK from before 2.5.37
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o, do_unlink=True)
        for a in list(bpy.data.actions):
            bpy.data.actions.remove(a)
        top, rig = imp(model)
        a1 = anim(top, rig, f"{label}_c", 1.0)
        a2 = anim(top, rig, f"{label}_d", -0.6)
        rig.animation_data.action = a1
        keep = dict(ik.FACE_FINGERS)
        ik.FACE_FINGERS.clear()   # as 2.5.36 made it
        try:
            target(top, rig)
            bpy.ops.scene_forge.ik_add()
            mode_object()
        finally:
            ik.FACE_FINGERS.update(keep)
        pb = rig.pose.bones
        leg = next(l for l in ik.limbs_of(rig) if ik.is_leg(l))
        scene.frame_set(20)
        pb[ik.target_name(leg)].location = pb[ik.target_name(leg)].location + Vector((0.05, 0, 0))
        pb[ik.target_name(leg)].keyframe_insert("location", frame=20)
        pb[ik.BODY].location = Vector((0.1, 0.0, 0.05))
        pb[ik.BODY].keyframe_insert("location", frame=20)
        ctx.view_layer.update()
        before = shown(rig, [a1, a2])
        keys0 = {c.data_path + str(c.array_index): [tuple(k.co) for k in c.keyframe_points]
                 for a in (a1, a2) for c in a.fcurves if c.data_path.startswith('pose.bones["SSF_IK')}
        holder = type("P", (), {})()
        holder.layout = Recorder()
        target(top, rig)
        ui.SSF_PT_Panel.draw(holder, ctx)
        check(f"{label}: IK from 2.5.36: the IK box offers Add Face Finger IK",
              ("operator", "scene_forge.ik_add", "Add Face Finger IK") in holder.layout.log
              and len(ik.missing_limbs(rig)) == 7, ik.missing_limbs(rig))
        r = bpy.ops.scene_forge.ik_add()
        mode_object()
        w = worst_vs(rig, before)
        check(f"{label}: Add Face Finger IK moves nothing on any keyed frame of either animation",
              r == {'FINISHED'} and ik.has_fingers(rig) and not ik.missing_limbs(rig) and w[0] < 0.0005 and w[1] < 0.05,
              f"{w[0] * 1000:.4f} mm, {w[1]:.4f} deg")
        after = {c.data_path + str(c.array_index): [tuple(k.co) for k in c.keyframe_points]
                 for a in (a1, a2) for c in a.fcurves if c.data_path.startswith('pose.bones["SSF_IK')}
        check(f"{label}: ... keys the finger handles on every keyed frame of both, the other handle keys as they were",
              not ik.unkeyed_handle_frames(rig, a1) and not ik.unkeyed_handle_frames(rig, a2)
              and all(after.get(k) == v for k, v in keys0.items()),
              (ik.unkeyed_handle_frames(rig, a1), ik.unkeyed_handle_frames(rig, a2)))


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)
passed = sum(results)
print(f"IKFINGERS {'PASS' if results and all(results) else 'FAIL'}: {passed} passed, {len(results) - passed} failed")
sys.stdout.flush()
os._exit(0 if results and all(results) else 1)
