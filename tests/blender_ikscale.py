"""Headless Blender 3.6 test: scaling bones with the IK on (2.5.31, his question of 12-15).
Needs VCO and Starfield Geometry Bridge on this machine; skips with a note if either is missing.
Run with LOCALAPPDATA pointed at a scratch folder:
  "C:\\Program Files\\Blender Foundation\\Blender 3.6\\blender.exe" -b --factory-startup
      --python tests/blender_ikscale.py
A Xenogrub with IK Body Curve and a VCO Female with IK Legs and Arms in one file.
Checks:
- S on a body bone (keyed Scale) shows with the curve on, its children follow as with the
  IK off, and the curve still places the bone (its head does not move);
- S on the Tail handle tapers the half (1 where it starts, the handle's scale at its end);
- keying only a bone's scale on a new frame keys the handles there (the guard covers scale);
- Export OSF Clip writes the scale the viewport shows;
- Remove (keyed frames, and every frame) and Add again keep the scaled look;
- Set Size works with the curve on and keeps the handle keys;
- her thigh and forearm scale shows with IK Legs and Arms on, the foot stays on its handle.
Prints one PASS/FAIL line per check and exits 1 on any failure.
"""
import importlib.util
import json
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
    sys.stdout.flush()


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "scene_forge", os.path.join(REPO, "__init__.py"), submodule_search_locations=[REPO])
    module = importlib.util.module_from_spec(spec)
    sys.modules["scene_forge"] = module
    spec.loader.exec_module(module)
    return module


def clip_scales(path, names):
    """{frame: {name: world scale (average)}} from the clip's own keys."""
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
        frame = round(t * bpy.context.scene.render.fps) + 1
        out[frame] = {}
        for name in names:
            i = index[name]
            m = local(i, k)
            while i in parent:
                i = parent[i]
                m = local(i, k) @ m
            sc = m.to_scale()
            out[frame][name] = (sc.x + sc.y + sc.z) / 3
    return out


def main():
    scratch = os.environ.get("LOCALAPPDATA", "")
    if "Temp" not in scratch and "tmp" not in scratch.lower():
        print("SKIP: LOCALAPPDATA must point at a scratch folder (folders.json is written there)")
        return
    sys.path.append(os.path.join(os.environ["APPDATA"], "Blender Foundation", "Blender", "3.6", "scripts", "addons"))
    sys.path.insert(0, REPO)
    addon = load_addon()
    addon.register()
    ik, br = addon.ikrig, addon.bodyrig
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
    out_dir = tempfile.mkdtemp(prefix="ssf_ikscale_")

    def imp(race, model, sub=None):
        scene.ssf_selected_race = race
        if sub:
            scene.ssf_selected_subfolder = sub
        scene.ssf_selected_model = model
        before = set(bpy.data.objects)
        bpy.ops.scene_forge.import_model()
        return next(o for o in bpy.data.objects if o not in before and o.parent is None)

    def mode_object():
        if ctx.object is not None and ctx.object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

    def scale_of(rig, n):
        s = rig.pose.bones[n].matrix.to_scale()
        return (s.x + s.y + s.z) / 3

    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    her = imp("Human", "vco:VCO_F", "Female")
    arm = addon.utils.find_armature_in_hierarchy(her)
    grub = imp("LarvaA", "Grub.gltf")
    g = addon.utils.find_armature_in_hierarchy(grub)
    scene.ssf_export_target = grub.name
    ctx.view_layer.objects.active = g
    scene.frame_set(1)
    bpy.ops.scene_forge.new_animation('EXEC_DEFAULT', name="grub_squeeze_x", start='CURRENT', frames=40)
    mode_object()
    bpy.ops.scene_forge.ik_add()
    mode_object()
    pb = g.pose.bones
    act = g.animation_data.action
    segs = br.find(g)
    tail = segs[1]
    body = br.game_bones(g)
    sp6, sp5 = tail["bones"][0], tail["bones"][1]
    scene.frame_set(20)
    for h in br.handle_names(segs):
        br._key(pb[h], 20)
    ctx.view_layer.update()
    head_before = pb[sp6].matrix.translation.copy()
    # 1. S on a body bone, keyed Scale (as he would: the bone picked, S 0.5, I Scale)
    pb[sp6].scale = (0.5, 0.5, 0.5)
    pb[sp6].keyframe_insert("scale", frame=20)
    ctx.view_layer.update()
    check("S 0.5 on a body bone shows with the curve on (2.5.30: 1.0)", abs(scale_of(g, sp6) - 0.5) < 1e-4,
          round(scale_of(g, sp6), 4))
    check("... its child follows as with the IK off (0.5) and keeps its own scale 1",
          abs(scale_of(g, sp5) - 0.5) < 1e-4 and tuple(pb[sp5].scale) == (1.0, 1.0, 1.0), round(scale_of(g, sp5), 4))
    check("... and the curve still places it (its head stays)",
          (pb[sp6].matrix.translation - head_before).length < 1e-5,
          f"{(pb[sp6].matrix.translation - head_before).length * 1000:.4f} mm")
    scene.frame_set(1)
    check("... frame 1 keeps scale 1", abs(scale_of(g, sp6) - 1) < 1e-4, round(scale_of(g, sp6), 4))
    # 2. S on the Tail handle tapers the half
    scene.frame_set(20)
    pb[sp6].scale = (1, 1, 1)
    pb[sp6].keyframe_insert("scale", frame=20)
    pb[br.end_name(tail)].scale = (0.5, 0.5, 0.5)
    pb[br.end_name(tail)].keyframe_insert("scale", frame=20)
    ctx.view_layer.update()
    ramp = [round(scale_of(g, n), 3) for n in tail["bones"]]
    check("S 0.5 on the Tail handle tapers the half: 1 where it starts, 0.5 at its end, falling",
          abs(ramp[0] - 1) < 1e-3 and abs(ramp[-1] - 0.5) < 1e-3 and all(a >= b - 1e-6 for a, b in zip(ramp, ramp[1:])),
          ramp)
    check("... the head half is untouched", all(abs(scale_of(g, n) - 1) < 1e-4 for n in segs[0]["bones"]))
    # 3. the guard covers scale: keying only a bone's scale on a new frame keys the handles there
    scene.frame_set(30)
    ctx.view_layer.update()
    pb[sp5].scale = (0.8, 0.8, 0.8)
    pb[sp5].keyframe_insert("scale", frame=30)
    ctx.view_layer.update()
    keyed = ik._key_frames_of(act, set(ik.handle_names(g)))
    check("keying only a bone's scale on frame 30 keys every handle there (scale too)",
          all(30 in keyed.get(h, ()) for h in ik.handle_names(g))
          and act.fcurves.find(f'pose.bones["{br.end_name(tail)}"].scale', index=0) is not None,
          {h: sorted(v) for h, v in keyed.items()})
    check("... and nothing is left unkeyed", not ik.unkeyed_handle_frames(g), ik.unkeyed_handle_frames(g))
    frames = (1, 20, 30, 40)

    def view():
        out = {}
        for f in frames:
            scene.frame_set(f)
            out[f] = {n: scale_of(g, n) for n in body}
        return out

    def pos():
        out = {}
        for f in frames:
            scene.frame_set(f)
            out[f] = {n: pb[n].matrix.translation.copy() for n in body}
        return out
    shown, shown_pos = view(), pos()
    # 4. Export writes it
    scene.ssf_custom_export_path = out_dir
    scene.ssf_export_target = grub.name
    scene.ssf_clip_naming = 'OWN'
    scene.ssf_export_filename = "grub_squeeze_x"
    r = bpy.ops.scene_forge.export_clip()
    path = os.path.join(out_dir, "grub_squeeze_x.gltf")
    clip = clip_scales(path, body) if os.path.exists(path) else {}
    every_frame = {}
    first, last = (int(v) for v in g.animation_data.action.frame_range)
    for f in range(first, last + 1):
        scene.frame_set(f)
        every_frame[f] = {n: scale_of(g, n) for n in body}
    # the clip's own frame numbering: line its samples up with the viewport's frames
    keys = sorted(clip)
    best = None
    for off in range(-3, 4):
        pairs = [(k, k + off) for k in keys if k + off in every_frame]
        if len(pairs) < len(keys) - 1:
            continue
        w = max(abs(clip[k][n] - every_frame[v][n]) for k, v in pairs for n in body)
        if best is None or w < best[0]:
            best = (w, off, len(pairs))
    gap = best[0] if best else 9
    check("Export OSF Clip writes the scale the viewport shows on every frame", r == {'FINISHED'} and gap < 1e-4
          and len(keys) == last - first + 1, (round(gap, 7), len(keys)))
    sys.path.insert(0, os.path.join(REPO, "tools"))
    import check_clips

    class Out:
        text = ""

        def write(self, t):
            Out.text += t
    checked, failed = check_clips.check([out_dir], out=Out())
    check("... and the clip passes check_clips", checked == 1 and failed == 0, Out.text.strip()[-300:])
    # 5. Remove (both ways) and Add keep it
    snap = os.path.join(out_dir, "snap.blend")
    bpy.ops.wm.save_as_mainfile(filepath=snap, copy=True)
    names = (grub.name, g.name, act.name, her.name, arm.name)
    for every in (False, True):
        bpy.ops.wm.open_mainfile(filepath=snap)
        ctx = bpy.context
        scene = ctx.scene
        g = bpy.data.objects[names[1]]
        pb = g.pose.bones
        scene.ssf_export_target = names[0]
        ctx.view_layer.objects.active = g
        scene.ssf_ik_keep_between = every
        r = bpy.ops.scene_forge.ik_remove()
        mode_object()
        after = view()
        worst = max(abs(after[f][n] - shown[f][n]) for f in frames for n in body)
        check(f"Remove ({'every frame' if every else 'keyed frames'}) keeps the scale it showed",
              r == {'FINISHED'} and not ik.has_controls(g) and worst < 1e-4, round(worst, 6))
        if not every:
            r = bpy.ops.scene_forge.ik_add()
            mode_object()
            again = view()
            worst = max(abs(again[f][n] - shown[f][n]) for f in frames for n in body)
            moved = max((pos()[f][n] - shown_pos[f][n]).length for f in (1, 20, 30, 40) for n in body)
            check("... and Add again keeps it (scale, and every keyed pose within 0.5 mm)",
                  r == {'FINISHED'} and worst < 1e-4 and moved < 0.0005,
                  (round(worst, 6), f"{moved * 1000:.3f} mm"))
            # 6. Set Size with the curve on
            n_before = len([fc for fc in g.animation_data.action.fcurves if "SSF_IK" in fc.data_path])
            scene.ssf_size_stage = 'CUSTOM'
            scene.ssf_actor_size = 0.5
            r = bpy.ops.scene_forge.set_actor_size()
            n_after = len([fc for fc in g.animation_data.action.fcurves if "SSF_IK" in fc.data_path])
            top = bpy.data.objects[names[0]]
            scene.frame_set(20)
            check("Set Size works with the curve on and keeps the handle keys",
                  r == {'FINISHED'} and ik.has_controls(g) and n_after == n_before and n_before > 0
                  and not ik.unkeyed_handle_frames(g),
                  (r, n_before, n_after, tuple(round(v, 3) for v in top.scale)))
    # 7. her limbs
    bpy.ops.wm.open_mainfile(filepath=snap)
    ctx = bpy.context
    scene = ctx.scene
    arm = bpy.data.objects[names[4]]
    scene.ssf_export_target = names[3]
    ctx.view_layer.objects.active = arm
    bpy.ops.scene_forge.ik_add()
    mode_object()
    hp = arm.pose.bones
    ctx.view_layer.update()
    foot = hp["L_Foot"].matrix.translation.copy()
    hand = hp["L_Wrist"].matrix.translation.copy()
    for n in ("L_Thigh", "L_Forearm"):
        hp[n].scale = (0.8, 0.8, 0.8)
    ctx.view_layer.update()
    check("her: S 0.8 on the thigh and the forearm shows with IK on (2.5.30: 1.0)",
          abs(scale_of(arm, "L_Thigh") - 0.8) < 1e-4 and abs(scale_of(arm, "L_Forearm") - 0.8) < 1e-4,
          (round(scale_of(arm, "L_Thigh"), 4), round(scale_of(arm, "L_Forearm"), 4)))
    hp["L_Thigh"].keyframe_insert("scale", frame=scene.frame_current)
    check("... the calf follows the thigh as with the IK off; foot and hand stay on their handles",
          abs(scale_of(arm, "L_Calf") - 0.8) < 1e-4 and (hp["L_Foot"].matrix.translation - foot).length < 1e-5
          and (hp["L_Wrist"].matrix.translation - hand).length < 1e-5,
          (round(scale_of(arm, "L_Calf"), 4), f"{(hp['L_Foot'].matrix.translation - foot).length * 1000:.3f} mm"))

    if arm.animation_data and arm.animation_data.action:
        r = bpy.ops.scene_forge.ik_remove()
        mode_object()
        check("her: Remove keeps the keyed thigh scale (0.8) and the calf's",
              r == {'FINISHED'} and abs(scale_of(arm, "L_Thigh") - 0.8) < 1e-4 and abs(scale_of(arm, "L_Calf") - 0.8) < 1e-4,
              (round(scale_of(arm, "L_Thigh"), 4), round(scale_of(arm, "L_Calf"), 4)))
    # 8. the Heatleech: a Mid handle scales its whole half evenly, a tail tip's end its tip
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    leech = imp("ParasiteA", "Heatleech.gltf")
    h = addon.utils.find_armature_in_hierarchy(leech)
    scene.ssf_export_target = leech.name
    ctx.view_layer.objects.active = h
    bpy.ops.scene_forge.ik_add()
    mode_object()
    lp = h.pose.bones
    lsegs = br.find(h)
    lp[br.mid_name(lsegs[0])].scale = (0.6, 0.6, 0.6)
    lp[br.end_name(lsegs[2])].scale = (0.5, 0.5, 0.5)
    ctx.view_layer.update()
    head_half = [round(scale_of(h, n), 4) for n in lsegs[0]["bones"]]
    tip = [round(scale_of(h, n), 3) for n in lsegs[2]["bones"]]
    check("Heatleech: S 0.6 on Head_Mid scales the head half evenly; the other halves stay",
          all(abs(v - 0.6) < 1e-4 for v in head_half)
          and all(abs(scale_of(h, n) - 1) < 1e-4 for n in lsegs[1]["bones"]), head_half)
    check("... S 0.5 on a tail tip's handle tapers that tip only", abs(tip[0] - 1) < 1e-3 and abs(tip[-1] - 0.5) < 1e-3
          and all(abs(scale_of(h, n) - 1) < 1e-4 for n in lsegs[3]["bones"]), tip)


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)
passed = sum(results)
print(f"IKSCALE {'PASS' if results and all(results) else 'FAIL'}: {passed} passed, {len(results) - passed} failed")
sys.stdout.flush()
os._exit(0 if results and all(results) else 1)
