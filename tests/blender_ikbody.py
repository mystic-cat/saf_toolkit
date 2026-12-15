"""Headless Blender 3.6 test of the whole-body handle (2.5.36).
Needs VCO and Starfield Geometry Bridge; skips with a note if either is missing.
Her (VCO Female), the Terrormorph and the Sirens:
- Add IK puts a Body handle on the ground under the hips; nothing moves on the keyed frames;
- G on Body moves the whole actor, R on Body turns it in place: every bone keeps its place
  relative to the others (nothing stretches), feet, hands and head go with it;
- keying the body keys Body; the not-keyed warning covers it;
- Export OSF Clip: the move ends up on COM, the Root node has no rotation, the clip shows what
  the view shows and passes check_clips;
- Remove (keyed frames, every frame) keeps the look;
- IK from before 2.5.36 (no Body): the IK box offers Add Body Handle; it moves nothing on any
  keyed frame of either animation and keys Body there; Pick Body picks it.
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
    scene.render.fps = 30
    out_dir = tempfile.mkdtemp(prefix="ssf_ikbody_")

    def mode_object():
        if ctx.object is not None and ctx.object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

    def imp(race, model, sub=None):
        mode_object()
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

    def world(rig, names):
        return {n: rig.matrix_world @ rig.pose.bones[n].matrix for n in names}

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

    def anim(top, rig, name, k1, hips):
        target(top, rig)
        scene.frame_set(1)
        bpy.ops.scene_forge.new_animation('EXEC_DEFAULT', name=name, start='CURRENT', frames=40)
        mode_object()
        pb = rig.pose.bones
        for f, k in ((1, 0.0), (20, 1.0)):
            scene.frame_set(f)
            pb[hips].location = Vector((0, 0, -0.08 * k * k1))
            pb[hips].rotation_quaternion = Quaternion((0, 0, 1), 0.2 * k * k1)
            for p in pb:
                if not p.bone.hide and not ik.is_control(p.name) and not p.name.startswith("TF_"):
                    p.keyframe_insert("location", frame=f)
                    p.keyframe_insert("rotation_quaternion", frame=f)
        ctx.view_layer.update()
        return rig.animation_data.action

    def rigid(rig, before, after, names, pivot=None, turn=None, move=None):
        """Worst error (m) of `after` against `before` moved rigidly (turned about pivot, then moved)."""
        w = 0.0
        for n in names:
            p = before[n].translation.copy()
            if turn is not None:
                p = pivot + turn @ (p - pivot)
            if move is not None:
                p = p + move
            w = max(w, (after[n].translation - p).length)
        return w

    for race, model, sub, label in (("Human", "vco:VCO_F", "Female", "her"), ("Terrormorph", "Base.gltf", None, "Terrormorph"),
                                    ("QuadrupedA", "Sirens.gltf", None, "Sirens")):
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o, do_unlink=True)
        for a in list(bpy.data.actions):
            bpy.data.actions.remove(a)
        top, rig = imp(race, model, sub)
        hips = ik.hips_of(rig)
        a1 = anim(top, rig, f"{label}_a", 1.0, hips)
        a2 = anim(top, rig, f"{label}_b", -0.6, hips)
        rig.animation_data.action = a1
        before = shown(rig, [a1, a2])
        target(top, rig)
        scene.frame_set(20)
        r = bpy.ops.scene_forge.ik_add()
        mode_object()
        pb = rig.pose.bones
        mw = rig.matrix_world
        body_w = mw @ rig.data.bones[ik.BODY].head_local if ik.BODY in rig.data.bones else Vector()
        hips_w = mw @ rig.data.bones[hips].head_local
        check(f"{label}: Add IK puts a Body handle on the ground under the hips",
              r == {'FINISHED'} and ik.has_limb_body(rig) and ik.BODY in ik.handle_names(rig)
              and abs(body_w.x - hips_w.x) < 1e-4 and abs(body_w.y - hips_w.y) < 1e-4 and body_w.z < hips_w.z - 0.2,
              (tuple(round(v, 3) for v in body_w), tuple(round(v, 3) for v in hips_w)))
        w = worst_vs(rig, before)
        check(f"{label}: ... and moves nothing on any keyed frame of both animations", w[0] < 0.0005 and w[1] < 0.05,
              f"{w[0] * 1000:.4f} mm, {w[1]:.4f} deg")
        check(f"{label}: Body is not a body curve (the creature tools leave it alone)", not addon.bodyrig.is_body(rig))

        # G and R on Body, frame 30 (between keys).
        # the bones Body carries: everything under COM (her) or under the root bones (creatures);
        # her Root-level helpers (cameras, AnimObjects) stay, and clips never animate them
        carried = set(ik.body_followers(rig))
        names = [n for n in game(rig) if any(a.name in carried for a in [rig.data.bones[n]] + list(rig.data.bones[n].parent_recursive))]
        scene.frame_set(30)
        target(top, rig)
        b0 = world(rig, names)
        move = Vector((0.3, -0.2, 0.05))
        body = pb[ik.BODY]
        body.matrix = mw.inverted() @ Matrix.Translation(move) @ mw @ body.matrix
        ctx.view_layer.update()
        b1 = world(rig, names)
        e = rigid(rig, b0, b1, names, move=move)
        check(f"{label}: G on Body moves the whole actor, nothing stretches", e < 0.001, f"{e * 1000:.3f} mm")
        pivot = mw @ pb[ik.BODY].head
        turn = Quaternion((0, 0, 1), math.radians(60))
        spin = Matrix.Translation(pivot) @ turn.to_matrix().to_4x4() @ Matrix.Translation(-pivot)
        body.matrix = mw.inverted() @ spin @ mw @ body.matrix
        ctx.view_layer.update()
        b2 = world(rig, names)
        e = rigid(rig, b1, b2, names, pivot=pivot, turn=turn.to_matrix())
        check(f"{label}: R on Body turns the whole actor in place about the handle, nothing stretches",
              e < 0.001, f"{e * 1000:.3f} mm")
        look = addon.poselib_bl.current_look(ctx, rig)
        addon.poselib_bl.apply_basis(ctx, rig, look, key=False)
        b3 = world(rig, names)
        e = rigid(rig, b2, b3, names)
        check(f"{label}: with Body moved, a pose saved and applied again shows the same (no double move)",
              e < 0.001, f"{e * 1000:.3f} mm")
        # key the body only: Body gets keyed; drop its key: the warning
        pb[hips].keyframe_insert("location", frame=30)
        ctx.view_layer.update()
        keyed = ik._key_frames_of(rig.animation_data.action, {ik.BODY})
        check(f"{label}: keying the body on frame 30 keys Body there too", 30 in keyed.get(ik.BODY, ()))
        with ik.quiet():
            for c in [c for c in rig.animation_data.action.fcurves if c.data_path.startswith(f'pose.bones["{ik.BODY}"]')]:
                for kp in [k for k in c.keyframe_points if int(round(k.co.x)) == 30]:
                    c.keyframe_points.remove(kp)
        holder = type("P", (), {})()
        holder.layout = Recorder()
        ui.SSF_PT_Panel.draw(holder, ctx)
        check(f"{label}: the IK box warns when Body is not keyed",
              ("label", "IK handles are not keyed: your pose is not saved") in holder.layout.log)
        bpy.ops.scene_forge.ik_key_as_shown()
        mode_object()
        check(f"{label}: ... one click keys it", not ik.unkeyed_handle_frames(rig))
        check(f"{label}: Pick Body is in the IK box",
              ("operator", "scene_forge.ik_grab_hips", "Pick Body") in holder.layout.log)

        # Export: the move on COM, nothing on Root.
        pts = [n for n in ("COM", hips, "L_Foot", "R_Hand", "C_Head", "C_Head1", "L_Wrist", "C_Spine2") if n in rig.data.bones]
        pts = list(dict.fromkeys(pts))
        scene.ssf_custom_export_path = out_dir
        scene.ssf_clip_naming = 'OWN'
        scene.ssf_export_filename = f"ikbody_{label}"
        target(top, rig)
        r = bpy.ops.scene_forge.export_clip()
        mode_object()
        path = os.path.join(out_dir, f"ikbody_{label}.gltf")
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
        with open(path, "r", encoding="utf-8") if os.path.exists(path) else open(os.devnull) as fh:
            g = json.load(fh) if os.path.exists(path) else {"nodes": [], "animations": []}
        root = [n for n in g["nodes"] if n.get("name") == "Root"]
        root_i = [i for i, n in enumerate(g["nodes"]) if n.get("name") == "Root"]
        root_anim = [c for a in g["animations"][:1] for c in a["channels"]
                     if c["target"]["node"] in root_i and c["target"]["path"] in ("rotation", "scale")]
        com_i = [i for i, n in enumerate(g["nodes"]) if n.get("name") in ik.body_followers(rig) and i not in root_i]
        com_anim = [c for a in g["animations"][:1] for c in a["channels"] if c["target"]["node"] in com_i]
        check(f"{label}: Export OSF Clip writes what the view shows (Body moved and turned), no IK bone",
              r == {'FINISHED'} and best is not None and best < 0.0005 and not any(n.startswith("SSF_") for n in node_names), best)
        check(f"{label}: ... the Root node has no rotation, no scale and no rotation or scale keys; COM (the creatures' root bones) carries the move",
              root and not any(abs(v) > 1e-6 for v in root[0].get("rotation", [0, 0, 0, 1])[:3])
              and not root_anim and com_anim, (root[:1], len(root_anim), len(com_anim)))
        problems, _w = addon.clipfix.check_file(path) if os.path.exists(path) else (["no file"], [])
        check(f"{label}: ... and passes check_clips", not problems, problems)

        # Remove keeps the look.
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
            check(f"{label}: Remove ({'every frame' if every else 'keyed frames'}) keeps the look with Body moved, "
                  f"{len(acts)} animations", r == {'FINISHED'} and not ik.has_controls(rig) and w[0] < 0.0005 and w[1] < 0.05
                  and not any(c.name == ik.CONSTRAINT_BODY for p in rig.pose.bones for c in p.constraints),
                  f"{w[0] * 1000:.4f} mm, {w[1]:.4f} deg")

        # IK from before 2.5.36: Add Body Handle.
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o, do_unlink=True)
        for a in list(bpy.data.actions):
            bpy.data.actions.remove(a)
        top, rig = imp(race, model, sub)
        a1 = anim(top, rig, f"{label}_c", 1.0, hips)
        a2 = anim(top, rig, f"{label}_d", -0.6, hips)
        rig.animation_data.action = a1
        keep = ik._ensure_body
        ik._ensure_body = lambda context, armature: False   # as 2.5.35 made it
        try:
            target(top, rig)
            bpy.ops.scene_forge.ik_add()
            mode_object()
        finally:
            ik._ensure_body = keep
        pb = rig.pose.bones
        leg = next(l for l in ik.limbs_of(rig) if l[0] == "L")
        scene.frame_set(20)
        pb[ik.target_name(leg)].location = pb[ik.target_name(leg)].location + Vector((0.05, 0, 0))
        pb[ik.target_name(leg)].keyframe_insert("location", frame=20)
        ctx.view_layer.update()
        before = shown(rig, [a1, a2])
        keys0 = {c.data_path + str(c.array_index): [tuple(k.co) for k in c.keyframe_points]
                 for a in (a1, a2) for c in a.fcurves if c.data_path.startswith('pose.bones["SSF_IK')}
        holder = type("P", (), {})()
        holder.layout = Recorder()
        target(top, rig)
        ui.SSF_PT_Panel.draw(holder, ctx)
        check(f"{label}: IK from 2.5.35: the IK box offers Add Body Handle",
              ("operator", "scene_forge.ik_add", "Add Body Handle") in holder.layout.log and ik.missing_body(rig))
        r = bpy.ops.scene_forge.ik_add()
        mode_object()
        w = worst_vs(rig, before)
        check(f"{label}: Add Body Handle moves nothing on any keyed frame of either animation",
              r == {'FINISHED'} and ik.has_limb_body(rig) and w[0] < 0.0005 and w[1] < 0.05,
              f"{w[0] * 1000:.4f} mm, {w[1]:.4f} deg")
        after = {c.data_path + str(c.array_index): [tuple(k.co) for k in c.keyframe_points]
                 for a in (a1, a2) for c in a.fcurves if c.data_path.startswith('pose.bones["SSF_IK')}
        check(f"{label}: ... keys Body on every keyed frame of both, the other handle keys as they were",
              not ik.unkeyed_handle_frames(rig, a1) and not ik.unkeyed_handle_frames(rig, a2)
              and all(after.get(k) == v for k, v in keys0.items()),
              (ik.unkeyed_handle_frames(rig, a1), ik.unkeyed_handle_frames(rig, a2)))
        target(top, rig)
        bpy.ops.scene_forge.ik_grab_hips(body=True)
        check(f"{label}: Pick Body picks the Body handle", rig.data.bones.active is not None
              and rig.data.bones.active.name == ik.BODY and rig.mode == 'POSE')
        mode_object()


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)
passed = sum(results)
print(f"IKBODY {'PASS' if results and all(results) else 'FAIL'}: {passed} passed, {len(results) - passed} failed")
sys.stdout.flush()
os._exit(0 if results and all(results) else 1)
