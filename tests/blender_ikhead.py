"""Headless Blender 3.6 test of the head and neck IK (2.5.33).
Needs VCO and Starfield Geometry Bridge on this machine; skips with a note if either is missing.
Run with LOCALAPPDATA pointed at a scratch folder:
  "C:\\Program Files\\Blender Foundation\\Blender 3.6\\blender.exe" -b --factory-startup
      --python tests/blender_ikhead.py
Her (VCO Female):
- Add IK Legs and Arms on a keyed animation puts a Head and a Neck handle on her too, and moves
  nothing on the keyed frames;
- G on Head: the head follows, both neck bones bend, every neck bone keeps its length, the
  chest stays; R on Head turns only the head;
- keying only her body on a new frame keys Head and Neck too; the IK box warns when they are
  not keyed;
- IK added before 2.5.33 (no head handles) with a keyed crouch in two animations: the IK box
  offers "Add Head and Neck IK"; it moves nothing on any keyed frame of either animation, keys
  the new handles on every keyed frame of both, and leaves the leg and arm handle keys as they
  were;
- Export OSF Clip writes the neck and head as the view shows them, and the clip passes check_clips;
- Remove (keyed frames, every frame) keeps the look; Add again moves nothing.
Then the Terrormorph and the Sirens: the Head handle moves the head and the neck follows,
and adding it to their IK from 2.5.32 moves nothing.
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
    out_dir = tempfile.mkdtemp(prefix="ssf_ikhead_")
    NECKS = dict(ik.NECKS)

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

    def shown(rig, acts):
        """{(action, frame): pose} on every keyed frame of the actions."""
        keep = rig.animation_data.action
        out = {}
        for a in acts:
            rig.animation_data.action = a
            for f in ik.keyed_frames(a):
                scene.frame_set(f)
                out[(a.name, f)] = snap(rig, game(rig))
        rig.animation_data.action = keep
        return out

    def worst_vs(rig, before):
        keep = rig.animation_data.action
        w = (0.0, 0.0)
        for (an, f), pose in before.items():
            rig.animation_data.action = bpy.data.actions[an]
            scene.frame_set(f)
            m = gap(rig, pose, list(pose))
            w = (max(w[0], m[0]), max(w[1], m[1]))
        rig.animation_data.action = keep
        return w

    def her_anim(top, rig, name, bow, bones=("C_Neck", "C_Neck1", "C_Head")):
        """A keyed animation: frame 1 rest, frame 20 a bow of the neck and a crouch (as he keys)."""
        target(top, rig)
        scene.frame_set(1)
        bpy.ops.scene_forge.new_animation('EXEC_DEFAULT', name=name, start='CURRENT', frames=40)
        mode_object()
        pb = rig.pose.bones
        for f, k in ((1, 0.0), (20, 1.0)):
            scene.frame_set(f)
            for n, axis, a in zip(bones, ((1, 0, 0), (1, 0, 0.3), (0, 1, 0)), (0.25, 0.2, 0.3)):
                pb[n].rotation_mode = 'QUATERNION'
                pb[n].rotation_quaternion = Quaternion(Vector(axis).normalized(), a * k * bow)
            if "COM" in pb:
                pb["COM"].location = Vector((0, 0, -0.1 * k))
            for p in pb:
                if not p.bone.hide:
                    p.keyframe_insert("location", frame=f)
                    p.keyframe_insert("rotation_quaternion", frame=f)
        ctx.view_layer.update()
        return rig.animation_data.action

    her_top, her = imp("Human", "vco:VCO_F", "Female")
    neck = ik.NECKS["human"][0]
    a1 = her_anim(her_top, her, "undress_top_1", 1.0)
    a2 = her_anim(her_top, her, "undress_top_2", -0.7)
    her.animation_data.action = a1
    before = shown(her, [a1, a2])
    target(her_top, her)
    scene.frame_set(20)
    r = bpy.ops.scene_forge.ik_add()
    mode_object()
    handles = ik.handle_names(her)
    check("Add IK Legs and Arms puts a Head and a Neck handle on her (11 handles with Body)",
          r == {'FINISHED'} and ik.target_name(neck) in handles and ik.pole_name(neck) in handles and len(handles) == 11,
          sorted(handles))
    w = worst_vs(her, before)
    check("... and moves nothing on any keyed frame of either animation", w[0] < 0.0005 and w[1] < 0.05,
          f"{w[0] * 1000:.4f} mm, {w[1]:.4f} deg")
    check("the Head handle rides on her chest", her.data.bones[ik.target_name(neck)].parent.name == "C_Chest")

    # Posing with the Head handle on frame 30.
    pb = her.pose.bones
    scene.frame_set(30)
    target(her_top, her)
    neck_bones = list(neck[2])
    lengths = {n: (pb[n].tail - pb[n].head).length for n in neck_bones + ["C_Head"]}
    turns = snap(her, neck_bones + ["C_Chest", "C_Neck_Twist"])
    h = pb[ik.target_name(neck)]
    move = her.matrix_world.to_3x3().inverted() @ Vector((0, -0.04, -0.03))   # forward and down a little
    goal = pb["C_Head"].head + move
    h.location = h.location + h.bone.matrix_local.to_3x3().inverted() @ move
    ctx.view_layer.update()
    bent = [gap(her, turns, [n])[1] for n in neck_bones]
    check("G on Head: the head follows", (pb["C_Head"].head - goal).length < 0.001,
          f"{(pb['C_Head'].head - goal).length * 1000:.3f} mm")
    check("... both neck bones share the bend", all(b > 1.0 for b in bent), [round(b, 2) for b in bent])
    check("... every neck bone keeps its length, the chest stays",
          max(abs((pb[n].tail - pb[n].head).length - lengths[n]) for n in lengths) < 1e-4
          and gap(her, turns, ["C_Chest"])[0] < 1e-6)
    check("... C_Neck_Twist rides on C_Neck",
          ((pb["C_Neck"].matrix.inverted() @ pb["C_Neck_Twist"].matrix).translation
           - (turns["C_Neck"].inverted() @ turns["C_Neck_Twist"]).translation).length < 1e-5)
    keep = snap(her, neck_bones)
    head_before = pb["C_Head"].matrix.copy()
    h.rotation_quaternion = Quaternion((0, 0, 1), 0.4) @ h.rotation_quaternion
    ctx.view_layer.update()
    d = pb["C_Head"].matrix.to_quaternion().rotation_difference(head_before.to_quaternion()).angle
    check("R on Head turns only the head", gap(her, keep, neck_bones)[1] < 0.01 and math.degrees(d) > 20,
          (gap(her, keep, neck_bones), math.degrees(d)))
    pb["COM"].keyframe_insert("location", frame=30)
    ctx.view_layer.update()
    keyed = ik._key_frames_of(her.animation_data.action, set(ik.handle_names(her)))
    check("keying only her body on frame 30 keys Head and Neck there too",
          all(30 in keyed.get(n, ()) for n in (ik.target_name(neck), ik.pole_name(neck))))
    with ik.quiet():
        for c in [c for c in her.animation_data.action.fcurves if ik.target_name(neck) in c.data_path]:
            c.keyframe_points.remove(c.keyframe_points[-1])
    holder = type("P", (), {})()
    holder.layout = Recorder()
    ui.SSF_PT_Panel.draw(holder, ctx)
    check("the IK box warns when the Head handle is not keyed",
          ("label", "IK handles are not keyed: your pose is not saved") in holder.layout.log)
    bpy.ops.scene_forge.ik_key_as_shown()
    mode_object()
    check("... and one click keys it", not ik.unkeyed_handle_frames(her))

    # Export writes the neck and head as the view shows them.
    pts = ["C_Chest", "C_Neck", "C_Neck1", "C_Head", "L_Foot", "R_Wrist"]
    scene.ssf_custom_export_path = out_dir
    scene.ssf_clip_naming = 'OWN'
    scene.ssf_export_filename = "ikhead_f"
    r = bpy.ops.scene_forge.export_clip()
    mode_object()
    path = os.path.join(out_dir, "ikhead_f.gltf")
    clip, node_names = clip_world(path, pts, scene.render.fps) if os.path.exists(path) else ({}, [])
    first, last = (int(v) for v in her.animation_data.action.frame_range)
    view = {}
    for f in range(first, last + 1):
        scene.frame_set(f)
        view[f] = {n: her.pose.bones[n].head.copy() for n in pts}

    def dists(dd):
        return [(dd[a] - dd[b]).length for i, a in enumerate(pts) for b in pts[i + 1:]]
    best = None
    for off in range(-2, 3):
        pairs = [(k, k + off) for k in clip if k + off in view]
        if clip and len(pairs) >= len(clip) - 1:
            gw = max(abs(x - y) for k, v in pairs for x, y in zip(dists(clip[k]), dists(view[v])))
            best = gw if best is None else min(best, gw)
    check("Export OSF Clip writes the neck and head as the viewport shows them, every frame, no IK bone",
          r == {'FINISHED'} and best is not None and best < 0.0005 and not any(n.startswith("SSF_") for n in node_names),
          best)
    sys.path.insert(0, os.path.join(REPO, "tools"))
    import check_clips

    class Out:
        text = ""

        def write(self, t):
            Out.text += t
    checked, failed = check_clips.check([out_dir], out=Out())
    check("... and the clip passes check_clips", checked == 1 and failed == 0, Out.text.strip()[-300:])

    # Remove keeps the look; Add again moves nothing.
    snapfile = os.path.join(out_dir, "snap.blend")
    bpy.ops.wm.save_as_mainfile(filepath=snapfile, copy=True)
    names0 = (her_top.name, her.name)
    for every in (False, True):
        bpy.ops.wm.open_mainfile(filepath=snapfile)
        ctx = bpy.context
        scene = ctx.scene
        her_top, her = bpy.data.objects[names0[0]], bpy.data.objects[names0[1]]
        acts = [a for a in ik.own_actions(ctx, her) if ik.keyed_frames(a)]
        before = shown(her, acts)
        target(her_top, her)
        scene.ssf_ik_keep_between = every
        r = bpy.ops.scene_forge.ik_remove()
        mode_object()
        w = worst_vs(her, before)
        how = "every frame" if every else "keyed frames"
        check(f"Remove ({how}) keeps the head and neck (and all) on every keyed frame of {len(acts)} animations",
              r == {'FINISHED'} and not ik.has_controls(her) and w[0] < 0.0005 and w[1] < 0.05,
              f"{w[0] * 1000:.4f} mm, {w[1]:.4f} deg")
        if not every:
            target(her_top, her)
            r = bpy.ops.scene_forge.ik_add()
            mode_object()
            w = worst_vs(her, before)
            check("Add again moves nothing", r == {'FINISHED'} and w[0] < 0.0005, f"{w[0] * 1000:.4f} mm")

    # IK from before 2.5.33 (no head handles): Add Head and Neck IK.
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    for a in list(bpy.data.actions):
        bpy.data.actions.remove(a)
    her_top, her = imp("Human", "vco:VCO_F", "Female")
    a1 = her_anim(her_top, her, "carry_1", 1.0)
    a2 = her_anim(her_top, her, "carry_2", -0.7)
    her.animation_data.action = a1
    ik.NECKS.clear()   # as 2.5.32 made it
    try:
        target(her_top, her)
        bpy.ops.scene_forge.ik_add()
        mode_object()
    finally:
        ik.NECKS.update(NECKS)
    pb = her.pose.bones
    lf = ik.target_name(ik.LIMBS[0])
    for f, (drop, spread) in ((1, (0.0, 0.0)), (40, (0.3, 0.12))):
        scene.frame_set(f)
        pb["COM"].location = Vector((0, 0, -drop))
        pb[lf].location = Vector((spread, 0, 0))
        for p in pb:
            if not p.bone.hide:
                p.keyframe_insert("location", frame=f)
                p.keyframe_insert("rotation_quaternion", frame=f)
    ctx.view_layer.update()
    limb_keys = {c.data_path + str(c.array_index): [tuple(k.co) for k in c.keyframe_points]
                 for a in (a1, a2) for c in a.fcurves if c.data_path.startswith('pose.bones["SSF_IK')}
    before = shown(her, [a1, a2])
    holder = type("P", (), {})()
    holder.layout = Recorder()
    target(her_top, her)
    ui.SSF_PT_Panel.draw(holder, ctx)
    check("IK from 2.5.32: the IK box offers Add Head and Neck IK",
          ("operator", "scene_forge.ik_add", "Add Head and Neck IK") in holder.layout.log
          and ik.missing_limbs(her) == [neck])
    scene.frame_set(25)
    r = bpy.ops.scene_forge.ik_add()
    mode_object()
    w = worst_vs(her, before)
    check("Add Head and Neck IK moves nothing on any keyed frame of either animation",
          r == {'FINISHED'} and w[0] < 0.0005 and w[1] < 0.05, f"{w[0] * 1000:.4f} mm, {w[1]:.4f} deg")
    check("... the new handles are keyed on every keyed frame of both, nothing left unkeyed",
          not ik.missing_limbs(her) and not ik.unkeyed_handle_frames(her, a1) and not ik.unkeyed_handle_frames(her, a2),
          (ik.unkeyed_handle_frames(her, a1), ik.unkeyed_handle_frames(her, a2)))
    after = {c.data_path + str(c.array_index): [tuple(k.co) for k in c.keyframe_points]
             for a in (a1, a2) for c in a.fcurves if c.data_path.startswith('pose.bones["SSF_IK')}
    check("... the leg and arm handle keys are as they were",
          all(after.get(k) == v for k, v in limb_keys.items()) and limb_keys)

    # The Terrormorph and the Sirens.
    for race, model, label in (("Terrormorph", "Base.gltf", "Terrormorph"), ("QuadrupedA", "Sirens.gltf", "Sirens")):
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o, do_unlink=True)
        for a in list(bpy.data.actions):
            bpy.data.actions.remove(a)
        top, rig = imp(race, model)
        cneck = ik.NECKS[ik.rig_set(rig)[0]][0]
        a1 = her_anim(top, rig, "t_1_start_x", 0.8, (cneck[2][0], cneck[2][1], cneck[1]))
        before = shown(rig, [a1])
        ik.NECKS.clear()
        try:
            target(top, rig)
            bpy.ops.scene_forge.ik_add()
            mode_object()
        finally:
            ik.NECKS.update(NECKS)
        target(top, rig)
        r = bpy.ops.scene_forge.ik_add()
        mode_object()
        w = worst_vs(rig, before)
        check(f"{label}: Add Head and Neck IK on its 2.5.32 IK moves nothing on the keyed frames",
              r == {'FINISHED'} and not ik.missing_limbs(rig) and w[0] < 0.0005 and w[1] < 0.05
              and not ik.unkeyed_handle_frames(rig), f"{w[0] * 1000:.4f} mm, {w[1]:.4f} deg")
        pb = rig.pose.bones
        scene.frame_set(30)
        target(top, rig)
        lengths = {n: (pb[n].tail - pb[n].head).length for n in cneck[2]}
        turns = snap(rig, list(cneck[2]))
        h = pb[ik.target_name(cneck)]
        move = rig.matrix_world.to_3x3().inverted() @ Vector((0, -0.05, -0.12))  # down and back: within reach
        goal = pb[cneck[1]].head + move
        h.location = h.location + h.bone.matrix_local.to_3x3().inverted() @ move
        ctx.view_layer.update()
        bent = [gap(rig, turns, [n])[1] for n in cneck[2]]
        check(f"{label}: G on Head moves the head ({cneck[1]}), the neck bends to follow, lengths kept",
              (pb[cneck[1]].head - goal).length < 0.002 and sum(b > 0.5 for b in bent) >= 2
              and max(abs((pb[n].tail - pb[n].head).length - lengths[n]) for n in lengths) < 1e-4,
              (f"{(pb[cneck[1]].head - goal).length * 1000:.3f} mm", [round(b, 2) for b in bent]))
        mode_object()
        # a fresh Add (no IK yet) includes the head too
        snapf = os.path.join(out_dir, f"{label}.blend")
        bpy.ops.wm.save_as_mainfile(filepath=snapf, copy=True)
        target(top, rig)
        bpy.ops.scene_forge.ik_remove()
        mode_object()
        target(top, rig)
        r = bpy.ops.scene_forge.ik_add()
        mode_object()
        w = worst_vs(rig, before)
        check(f"{label}: Add IK on a rig without it includes Head and Neck, moves nothing",
              r == {'FINISHED'} and ik.target_name(cneck) in ik.handle_names(rig) and w[0] < 0.0005,
              f"{w[0] * 1000:.4f} mm")


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)
passed = sum(results)
print(f"IKHEAD {'PASS' if results and all(results) else 'FAIL'}: {passed} passed, {len(results) - passed} failed")
sys.stdout.flush()
os._exit(0 if results and all(results) else 1)
