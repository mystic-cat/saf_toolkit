"""Headless Blender 3.6 test of IK on every creature model (2.5.77).
Run with LOCALAPPDATA pointed at a scratch folder; name families after -- to run part of it, or a
slice of one (MantaA:1/2 and MantaA:2/2); the parts do not depend on each other and can run side by side:
  "C:\\Program Files\\Blender Foundation\\Blender 3.6\\blender.exe" -b --factory-startup
      --python tests/blender_ikxeno.py -- FlyerA HopperA
Per model, on an animation keyed on frames 1 and 20 with every bone turned a little:
- Add IK finds every limb the model has and moves nothing on the keyed frames;
- with legs: hips down, every foot stays where it is (a leg without a foot bone by its foot tip on
  the skin; the Critters' legs of one bone only turn towards it) and every leg moves;
- without legs: Body moves everything alike, and a handle bends its own part;
- sized to a half with the IK on, the pose keeps its shape;
- Remove keeps the look on the keyed frames and leaves nothing behind; Add again moves nothing.
Per family, on its first model: Export OSF Clip writes what the view shows, no IK bone in the clip.
"""
import importlib.util
import math
import os
import sys
import tempfile
import traceback

import bpy
from mathutils import Matrix, Quaternion, Vector

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tests"))
sys.path.append(REPO)
FAMILIES = ["BipedA", "Critter", "FloaterA", "FlyerA", "HexapodA", "HopperA", "LarvaA", "MantaA", "MantidA",
            "OctopedeA", "ParasiteA", "QuadrupedA", "QuadrupedB", "QuadrupedC", "SwimmerA", "Terrormorph"]
# Legs (arms and wings not counted) every model of the family must get.
LEGS = {"BipedA": 2, "Critter": 8, "FlyerA": 0, "HexapodA": 6, "HopperA": 6, "MantidA": 4, "OctopedeA": 8,
        "QuadrupedA": 4, "QuadrupedB": 4, "QuadrupedC": 4, "Terrormorph": 6}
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


def main():
    scratch = os.environ.get("LOCALAPPDATA", "")
    if "Temp" not in scratch and "tmp" not in scratch.lower():
        print("SKIP: LOCALAPPDATA must point at a scratch folder (folders.json is written there)")
        return
    asked = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    check("every family asked for is one the tool has", {a.split(":")[0] for a in asked} <= set(FAMILIES), asked)
    addon = load_addon()
    addon.register()
    ik, body = addon.ikrig, addon.bodyrig
    ctx = bpy.context
    scene = ctx.scene
    scene.render.fps = 30
    out_dir = tempfile.mkdtemp(prefix="ssf_ikxeno_")

    def mode_object():
        if ctx.object is not None and ctx.object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

    def game(rig):
        return [b.name for b in rig.data.bones if not ik.is_control(b.name)]

    def snap(rig):
        ctx.view_layer.update()
        return {n: rig.pose.bones[n].matrix.copy() for n in game(rig)}

    def gap(rig, before):
        now = snap(rig)
        move = max((now[n].translation - m.translation).length for n, m in before.items())
        turn = max(math.degrees(ik._angle(now[n], m)) for n, m in before.items())
        return move, turn

    def over(rig, want):
        worst = (0.0, 0.0)
        for f, w in want.items():
            scene.frame_set(f)
            worst = ik._most(worst, gap(rig, w))
        return worst

    def model(race, name):
        mode_object()
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o, do_unlink=True)
        for a in list(bpy.data.actions):
            bpy.data.actions.remove(a)
        scene.frame_set(1)
        scene.ssf_selected_race = race
        scene.ssf_selected_model = name
        bpy.ops.scene_forge.import_model()
        top = next(o for o in bpy.data.objects if o.parent is None and o.type != 'CURVE')
        rig = addon.utils.find_armature_in_hierarchy(top)
        scene.ssf_export_target = top.name
        bpy.ops.scene_forge.new_animation('EXEC_DEFAULT', name="xeno_1_start_x", start='CURRENT', frames=20,
                                          target_only=True)
        mode_object()
        for f in (1, 20):
            scene.frame_set(f)
            for i, p in enumerate(rig.pose.bones):
                p.rotation_mode = 'QUATERNION'
                if f == 20:
                    axis = Vector((1, 0.4 * (i % 3), 0.3 * (i % 2))).normalized()
                    p.rotation_quaternion = Quaternion(axis, 0.09 * (1 if i % 2 else -1))
                p.keyframe_insert("location", frame=f)
                p.keyframe_insert("rotation_quaternion", frame=f)
        return top, rig

    bad = {}

    def note(what, name, ok, detail):
        bad.setdefault(what, [])
        if not ok:
            bad[what].append((name, detail))

    def r3(v):
        return tuple(round(x, 4) for x in v)

    for part in asked or FAMILIES:
        race, _c, piece = part.partition(":")
        k, _c, n = piece.partition("/")
        bad.clear()
        folder = os.path.join(REPO, "templates", race)
        names = sorted(f for f in os.listdir(folder) if f.endswith(".gltf"))
        if piece:
            names = names[int(k) - 1::int(n)]
        for index, name in enumerate(names):
            try:
                top, rig = model(race, name)
                want = {}
                for f in (1, 20):
                    scene.frame_set(f)
                    want[f] = snap(rig)
                r = bpy.ops.scene_forge.ik_add()
                mode_object()
                note("Add IK runs", name, r == {'FINISHED'} and ik.has_controls(rig), r)
                w = over(rig, want)
                note("adding moves nothing on the keyed frames", name, w[0] < 0.0005 and w[1] < 0.05, r3(w))
                scene.frame_set(20)
                pb = rig.pose.bones
                loose = 0.0005
                if race in LEGS:
                    ride = ik.rig_set(rig)[4]
                    legs = [l for l in ik.limbs_of(rig) if ik.is_leg(l) and l[5] not in ride]
                    note("every leg has its handles", name, len(legs) >= LEGS[race]
                         and set(ik.limbs_of(rig)) == set(ik.wanted_limbs(rig)), [l[4] for l in legs])
                    tips = {l: ik.end_now(rig, l) for l in legs}
                    knees = {l: pb[l[2][0]].matrix.copy() for l in legs}
                    height = max((ik._limb_length(rig, l) for l in legs), default=0.5) * 0.12
                    down = rig.matrix_world.to_3x3().inverted() @ Vector((0, 0, -1)) * height
                    entry = ik.rig_set(rig)
                    for n in (entry[3], *entry[5]):
                        pb[n].location = pb[n].location + pb[n].bone.matrix_local.to_3x3().inverted() @ down
                    ctx.view_layer.update()
                    whole = [l for l in legs if not ik.one_bone(l)]
                    slip = max(((ik.end_now(rig, l) - tips[l]).length for l in whole), default=0.0)
                    note("hips down: every foot stays put", name, slip < 0.002, round(slip * 1000, 3))
                    turned = min((math.degrees(ik._angle(pb[l[2][0]].matrix, m)) for l, m in knees.items()), default=9)
                    note("... and every leg moves", name, turned > 0.05, round(turned, 3))
                    for l in whole:   # the leg follows its handle, and the leg only
                        h = pb[ik.target_name(l)]
                        up = (pb[l[2][0]].head - h.head) * 0.1
                        at = h.matrix.copy()
                        at.translation += up
                        h.matrix = at
                    ctx.view_layer.update()
                    miss = max(((ik.end_now(rig, l) - tips[l]).length for l in whole), default=1)
                    reach = max(((ik.end_now(rig, l) - pb[ik.target_name(l)].head).length for l in whole), default=0)
                    note("a foot handle moved: its foot goes with it", name, reach < 0.002 and miss > 1e-4,
                         (round(reach * 1000, 3), round(miss * 1000, 3)))
                else:
                    segs = body.find(rig)
                    note("the body curve is on, with a handle per part", name, body.is_body(rig)
                         and set(body.handle_names(segs)) == set(ik.handle_names(rig)), ik.handle_names(rig))
                    before = snap(rig)
                    h = pb[body.BODY]
                    shift = Matrix.Translation((0.3, 0.1, -0.2)) @ Matrix.Rotation(0.6, 4, 'Z')
                    keep = h.matrix.copy()
                    h.matrix = shift @ keep
                    g = gap(rig, {n: shift @ m for n, m in before.items()})
                    note("Body carries every bone alike", name, g[0] < 0.001 and g[1] < 0.1, r3(g))
                    h.matrix = keep
                    h.scale = (1, 1, 1)      # setting a matrix leaves rounding in the unkeyed scale
                    ctx.view_layer.update()
                    for seg in segs:
                        e = pb[body.end_name(seg)]
                        keep = e.matrix.copy()
                        e.matrix = Matrix.Translation(Vector((0.04, 0.0, 0.05))) @ keep
                        now = snap(rig)
                        moved = {n for n in now if (now[n].translation - before[n].translation).length > 1e-4}
                        other = {n for s in segs if s is not seg and s["anchor"] is None for n in s["bones"]}
                        note("a handle bends its own part", name, seg["end"] in moved
                             and (seg["anchor"] or not moved & other), (seg["key"], sorted(moved & other)[:4]))
                        e.matrix = keep
                        e.scale = (1, 1, 1)
                        ctx.view_layer.update()
                    r = bpy.ops.scene_forge.ik_sections()
                    mode_object()
                    w = over(rig, want)
                    # 1 mm: Blender's Spline IK measures a dead straight chain a little differently in the
                    # mode Shrink uses (0.66 mm at the tip of a manta's 1.6 m wing); it stays in the keys.
                    loose = 0.001
                    note("Turn On Shrink moves nothing", name, r == {'FINISHED'} and w[0] < loose and w[1] < 0.05, r3(w))
                    end = segs[-1]["end"]
                    pb[end].scale = (0.5, 0.5, 0.5)
                    ctx.view_layer.update()
                    size = pb[end].matrix.to_scale()
                    note("... and a bone shrunk to a half shows at a half", name, abs(size[0] - 0.5) < 0.01, r3(size))
                    pb[end].scale = (1, 1, 1)
                    ctx.view_layer.update()
                scene.frame_set(1)
                scene.frame_set(20)
                # Half the size, IK on: the same shape (the pose is measured inside the rig).
                size = top.scale.copy()
                top.scale = size * 0.5
                w = over(rig, want)
                top.scale = size
                note("sized to a half with the IK on: the same shape", name, w[0] < 0.001 and w[1] < 0.1, r3(w))
                if index == 0:
                    scene.ssf_custom_export_path = out_dir
                    scene.ssf_clip_naming = 'OWN'
                    scene.ssf_export_filename = f"xeno_{race}"
                    r = bpy.ops.scene_forge.export_clip()
                    mode_object()
                    path = os.path.join(out_dir, f"xeno_{race}.gltf")
                    ok = r == {'FINISHED'} and os.path.exists(path)
                    detail = r
                    if ok:
                        detail = clip_gap(path, rig, scene, ik, game(rig))
                        ok = detail[0] < 0.0005 and not detail[1]
                    note("Export OSF Clip writes what the view shows, no IK bone", name, ok, detail)
                bpy.ops.scene_forge.ik_remove()
                mode_object()
                w = over(rig, want)
                left = [b.name for b in rig.data.bones if ik.is_control(b.name)] + [
                    o.name for o in bpy.data.objects if o.name.startswith(ik.CONTROL_PREFIX)]
                note("Remove keeps the look and leaves nothing behind", name,
                     not left and w[0] < loose and w[1] < 0.05, (r3(w), left[:3]))
                bpy.ops.scene_forge.ik_add()
                mode_object()
                w = over(rig, want)
                note("Add again moves nothing", name, w[0] < loose and w[1] < 0.05, r3(w))
            except Exception as err:
                note("no error", name, False, repr(err)[:300])
                traceback.print_exc()
        for what, fails in bad.items():
            check(f"{part} ({len(names)} models): {what}", not fails, fails[:6] if fails else "")


def clip_gap(path, rig, scene, ik, names):
    """(largest difference in the distances between bones, clip against view; IK bones in the clip)."""
    import json
    import contact
    with open(path, encoding="utf-8") as fh:
        g = json.load(fh)
    cache, nodes = {}, g["nodes"]
    anim = g["animations"][0]
    keys = {}
    for ch in anim["channels"]:
        s = anim["samplers"][ch["sampler"]]
        keys[(ch["target"]["node"], ch["target"]["path"])] = contact.read_accessor(g, s["output"], cache)
    parent = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
    index = {n.get("name"): i for i, n in enumerate(nodes)}
    count = max(len(v) for v in keys.values())

    def local(i, k):
        n = nodes[i]

        def at(what, rest):
            v = keys.get((i, what))
            return v[min(k, len(v) - 1)] if v else n.get(what, rest)
        q = at("rotation", (0, 0, 0, 1))
        return Matrix.LocRotScale(Vector(at("translation", (0, 0, 0))), Quaternion((q[3], q[0], q[1], q[2])),
                                  Vector(at("scale", (1, 1, 1))))

    def world(i, k):
        m = local(i, k)
        while i in parent:
            i = parent[i]
            m = local(i, k) @ m
        return m.translation
    names = [n for n in names if n in index][:40]
    first = int(rig.animation_data.action.frame_range[0])
    worst = 0.0
    for k in range(0, count, 5):
        scene.frame_set(first + k)
        a = [world(index[n], k) for n in names]
        b = [rig.pose.bones[n].head for n in names]
        worst = max([worst] + [abs((a[i] - a[0]).length - (b[i] - b[0]).length) for i in range(len(names))])
    return worst, [n.get("name") for n in nodes if n.get("name", "").startswith(ik.CONTROL_PREFIX)]


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)
passed = sum(results)
print(f"IKXENO {'PASS' if results and all(results) else 'FAIL'}: {passed} passed, {len(results) - passed} failed")
sys.stdout.flush()
os._exit(0 if results and all(results) else 1)
