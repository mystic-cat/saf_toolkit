"""Headless Blender 3.6 test: an actor sized with the IK on (2.5.39).
Needs VCO and Starfield Geometry Bridge; skips with a note if either is missing.

The rule: at size s every bone (head and tail) and every deformed vertex, taken about the top
object, is its full-size place times s. Per species (her, the Xenogrub, the Heatleech, the three
Terrormorphs with their face fingers, Quadruped A and C), on keyed posed frames and between them:
- IK added at 1.00, then Set Size to each of the species' stage sizes and a custom size, then S on
  the top object by hand, then back to 1.00;
- sized first, then IK added, then sized again and back to 1.00;
- at the small size a handle moved and keyed: the clip exported there equals the clip exported at
  1.00; Remove IK keeps the look at that size; saved and opened again it still does, and its clip
  equals the first one.
Set SSF_SPECIES to a comma list of labels to run some of them.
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
worst_table = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + ((": " + str(detail)) if detail != "" else ""))


def load_addon():
    spec = importlib.util.spec_from_file_location("scene_forge", os.path.join(REPO, "__init__.py"),
                                                  submodule_search_locations=[REPO])
    mod = importlib.util.module_from_spec(spec)
    sys.modules["scene_forge"] = mod
    spec.loader.exec_module(mod)
    return mod


SPECIES = (
    # label, race, model, subfolder, sizes (the species' stages and a custom one)
    ("her", "Human", "vco:VCO_F", "Female", (0.8,)),
    ("Xenogrub", "LarvaA", "Maggot.gltf", None, (0.60, 0.75, 0.90, 0.4)),
    ("Heatleech", "ParasiteA", "Heatleech.gltf", None, (0.50, 0.67, 0.83, 0.4)),
    ("Terrormorph Base", "Terrormorph", "Base.gltf", None, (0.20, 0.47, 0.73, 0.4)),
    ("Terrormorph Anomaly", "Terrormorph", "Anomaly.gltf", None, (0.20, 0.47, 0.73, 0.4)),
    ("Terrormorph Plated", "Terrormorph", "Plated.gltf", None, (0.20, 0.47, 0.73, 0.4)),
    ("Quadruped A", "QuadrupedA", "Sirens.gltf", None, (0.20, 0.47, 0.73, 0.4)),
    ("Quadruped C", "QuadrupedC", "Piglet.gltf", None, (0.20, 0.47, 0.73, 0.4)),
)
TOL = 0.0005   # m


def clip_channels(path):
    import contact
    with open(path, "r", encoding="utf-8") as fh:
        g = json.load(fh)
    cache = {}
    out = {}
    anim = g["animations"][0]
    for ch in anim["channels"]:
        s = anim["samplers"][ch["sampler"]]
        name = g["nodes"][ch["target"]["node"]].get("name")
        out[(name, ch["target"]["path"])] = (contact.read_accessor(g, s["input"], cache),
                                             contact.read_accessor(g, s["output"], cache))
    return out, g


def clip_gap(a, b):
    """Largest difference between two clips' keys: (mm of translation, degrees of rotation, where)."""
    if set(a) != set(b):
        return float("inf"), float("inf"), sorted(set(a) ^ set(b))[:4]
    mm, deg, where = 0.0, 0.0, None
    for k in a:
        ta, va = a[k]
        tb, vb = b[k]
        if len(ta) != len(tb):
            return float("inf"), float("inf"), (k, len(ta), len(tb))
        for i, (x, y) in enumerate(zip(va, vb)):
            if k[1] == "rotation":
                # the angle between them from the chord (acos of a dot near 1 magnifies float noise)
                sign = 1.0 if sum(p * q for p, q in zip(x, y)) >= 0 else -1.0
                chord = math.sqrt(sum((p - sign * q) ** 2 for p, q in zip(x, y)))
                d = math.degrees(4 * math.asin(min(1.0, chord / 2)))
                if d > deg:
                    deg, where = d, (k, i)
            else:
                d = max(abs(p - q) for p, q in zip(x, y)) * 1000
                if d > mm:
                    mm = d
    return mm, deg, where


def clips_equal(g):
    return g[0] < 0.1 and g[1] < 0.05


def main():
    scratch = os.environ.get("LOCALAPPDATA", "")
    if "Temp" not in scratch and "tmp" not in scratch.lower():
        print("SKIP: LOCALAPPDATA must point at a scratch folder")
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
    only = [x.strip() for x in os.environ.get("SSF_SPECIES", "").split(",") if x.strip()]
    out_dir = tempfile.mkdtemp(prefix="ssf_iksize_")
    state = {"ctx": bpy.context}

    def ctx():
        return bpy.context

    def scene():
        return bpy.context.scene

    def mode_object():
        c = ctx()
        if c.object is not None and c.object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

    def clear():
        mode_object()
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o, do_unlink=True)
        for a in list(bpy.data.actions):
            bpy.data.actions.remove(a)
        for c in list(bpy.data.curves):
            bpy.data.curves.remove(c)

    def imp(race, model, sub):
        clear()
        sc = scene()
        sc.ssf_selected_race = race
        if sub:
            sc.ssf_selected_subfolder = sub
        sc.ssf_selected_model = model
        before = set(bpy.data.objects)
        bpy.ops.scene_forge.import_model()
        top = next(o for o in bpy.data.objects if o not in before and o.parent is None)
        return top, addon.utils.find_armature_in_hierarchy(top)

    def target(top, rig):
        mode_object()
        sc = scene()
        sc.ssf_export_target = top.name
        for o in ctx().view_layer.objects:
            o.select_set(False)
        ctx().view_layer.objects.active = rig
        rig.select_set(True)

    def anim(top, rig, label):
        target(top, rig)
        sc = scene()
        sc.frame_set(1)
        bpy.ops.scene_forge.new_animation('EXEC_DEFAULT', name=f"size_{label.split()[0]}", start='CURRENT', frames=40)
        mode_object()
        pb = rig.pose.bones
        hips = ik.hips_of(rig) if ik.rig_set(rig) else next(b.name for b in rig.data.bones if b.parent is None)
        for f, k in ((1, 0.0), (20, 1.0)):
            sc.frame_set(f)
            pb[hips].location = Vector((0.0, 0.0, -0.05 * k))
            for p in pb:
                if not p.bone.hide and not ik.is_control(p.name) and not p.name.startswith("TF_"):
                    if p.name != hips and p.parent is not None:
                        p.rotation_quaternion = Quaternion((1, 0, 0), 0.08 * k)
                    p.keyframe_insert("location", frame=f)
                    p.keyframe_insert("rotation_quaternion", frame=f)
        ctx().view_layer.update()

    def meshes(top):
        return [o for o in top.children_recursive if o.type == 'MESH' and any(m.type == 'ARMATURE' for m in o.modifiers)]

    def points(top, rig, frames=(1, 20, 30)):
        sc = scene()
        out = {}
        dg = ctx().evaluated_depsgraph_get()
        for f in frames:
            sc.frame_set(f)
            origin = top.matrix_world.translation.copy()
            mw = rig.matrix_world
            for p in rig.pose.bones:
                if not ik.is_control(p.name):
                    out[(f, p.name, "h")] = mw @ p.head - origin
                    out[(f, p.name, "t")] = mw @ p.tail - origin
            if f == 20:
                for m in meshes(top):
                    ev = m.evaluated_get(dg)
                    me = ev.to_mesh()
                    w = ev.matrix_world
                    for i in range(0, len(me.vertices), 5):
                        out[(f, m.name, i)] = w @ me.vertices[i].co - origin
                    ev.to_mesh_clear()
        return out

    def gap(ref, now, s):
        w, where = 0.0, None
        for k, v in ref.items():
            if k in now:
                d = (now[k] - v * s).length
                if d > w:
                    w, where = d, k
        return w, where

    def set_size(top, rig, s):
        target(top, rig)
        sc = scene()
        sc.ssf_size_stage = 'CUSTOM'
        sc.ssf_actor_size = s
        r = bpy.ops.scene_forge.set_actor_size()
        mode_object()
        return r

    def add_ik(top, rig):
        target(top, rig)
        scene().frame_set(20)
        r = bpy.ops.scene_forge.ik_add()
        mode_object()
        return r

    def export(top, rig, name):
        sc = scene()
        sc.ssf_custom_export_path = out_dir
        sc.ssf_clip_naming = 'OWN'
        sc.ssf_export_filename = name
        target(top, rig)
        r = bpy.ops.scene_forge.export_clip()
        mode_object()
        path = os.path.join(out_dir, f"{name}.gltf")
        return r, path

    for label, race, model, sub, sizes in SPECIES:
        if only and label not in only:
            continue
        worst = {}

        def record(order, s, e):
            key = (order, s)
            worst[key] = max(worst.get(key, 0.0), e)

        # reference: full size, no IK
        top, rig = imp(race, model, sub)
        anim(top, rig, label)
        ref = points(top, rig)

        # 1. IK at 1.00, then sizes
        r = add_ik(top, rig)
        e = gap(ref, points(top, rig), 1.0)
        check(f"{label}: IK added at 1.00 moves nothing", r == {'FINISHED'} and e[0] < TOL, f"{e[0] * 1000:.3f} mm {e[1]}")
        # IK as 2.5.38 and before made it: sizing breaks it; the update on opening the file mends it
        for p in rig.pose.bones:
            for c in p.constraints:
                if c.name == ik.CONSTRAINT_BODY:
                    c.use_scale_x = c.use_scale_y = c.use_scale_z = False
        for o in addon.bodyrig.curves_of(rig):
            for c in [c for c in o.constraints if c.name == addon.bodyrig.FOLLOW_RIG]:
                o.constraints.remove(c)
        set_size(top, rig, sizes[0])
        broken = gap(ref, points(top, rig), sizes[0])
        keys0 = {(a.name, fc.data_path, fc.array_index): [tuple(k.co) for k in fc.keyframe_points]
                 for a in bpy.data.actions for fc in a.fcurves}
        done = addon.ik_bl.upgrade_all(ctx())
        fixed = gap(ref, points(top, rig), sizes[0])
        keys1 = {(a.name, fc.data_path, fc.array_index): [tuple(k.co) for k in fc.keyframe_points]
                 for a in bpy.data.actions for fc in a.fcurves}
        record("IK from 2.5.38, sized", sizes[0], broken[0])
        record("IK from 2.5.38, sized, after the update", sizes[0], fixed[0])
        check(f"{label}: IK as 2.5.38 made it, sized {sizes[0]:.2f}: broken ({broken[0] * 1000:.1f} mm); the update on "
              "opening the file mends it, no key changed",
              broken[0] > 0.001 and fixed[0] < TOL and keys0 == keys1 and not ik.size_unready(rig)
              and "sizing with the IK on" in rig.get(addon.ik_bl.NOTE_KEY, ""),
              f"{fixed[0] * 1000:.3f} mm {fixed[1]}; {rig.get(addon.ik_bl.NOTE_KEY, '')}")
        set_size(top, rig, 1.0)
        for s in sizes:
            r = set_size(top, rig, s)
            e = gap(ref, points(top, rig), s)
            record("IK then size", s, e[0])
            check(f"{label}: IK on, Set Size {s:.2f}: every bone and vertex at full size times {s:.2f}",
                  r == {'FINISHED'} and e[0] < TOL, f"{e[0] * 1000:.3f} mm {e[1]}")
        s_hand = sizes[1] if len(sizes) > 1 else 0.65
        target(top, rig)
        top.scale = (s_hand, s_hand, s_hand)
        ctx().view_layer.update()
        e = gap(ref, points(top, rig), s_hand)
        record("IK then S by hand", s_hand, e[0])
        check(f"{label}: IK on, S {s_hand:.2f} on the top object by hand: the same", e[0] < TOL, f"{e[0] * 1000:.3f} mm {e[1]}")
        r = set_size(top, rig, 1.0)
        e = gap(ref, points(top, rig), 1.0)
        record("IK then size", 1.0, e[0])
        check(f"{label}: ... and back to 1.00: as it was", r == {'FINISHED'} and e[0] < TOL, f"{e[0] * 1000:.3f} mm {e[1]}")

        # 2. at the small size: move a handle, key it, export; the same at 1.00
        s = sizes[-1]
        set_size(top, rig, s)
        sc = scene()
        sc.frame_set(20)
        pb = rig.pose.bones
        handle = next((h for h in ik.handle_names(rig) if h not in (ik.BODY, ik.FINGERS) and "_Mid" not in h), None)
        target(top, rig)
        h = pb[handle]
        h.location = h.location + Vector((0.0, 0.03, 0.0))
        ctx().view_layer.update()
        bpy.ops.scene_forge.ik_key_as_shown()
        mode_object()
        small_ref = points(top, rig, frames=(1, 20))
        r1, p_small = export(top, rig, f"small_{label.replace(' ', '_')}")
        set_size(top, rig, 1.0)
        r2, p_full = export(top, rig, f"full_{label.replace(' ', '_')}")
        g = clip_gap(clip_channels(p_small)[0], clip_channels(p_full)[0]) if r1 == r2 == {'FINISHED'} else (float("inf"), float("inf"), None)
        check(f"{label}: handle moved and keyed at {s:.2f}: its clip equals the clip exported at 1.00",
              clips_equal(g), g)
        probs = addon.clipfix.check_file(p_small)[0] if os.path.exists(p_small) else ["no file"]
        check(f"{label}: ... and passes check_clips", not probs, probs)
        set_size(top, rig, s)
        before = points(top, rig, frames=(1, 20))
        e = gap(small_ref, before, 1.0)
        check(f"{label}: sized to 1.00 and back to {s:.2f}: the pose with the moved handle is as it was",
              e[0] < TOL, f"{e[0] * 1000:.3f} mm {e[1]}")
        target(top, rig)
        sc.ssf_ik_keep_between = True   # every frame: the in-betweens keep the IK look, as the clip does
        r = bpy.ops.scene_forge.ik_remove()
        mode_object()
        e = gap(before, points(top, rig, frames=(1, 20)), 1.0)
        check(f"{label}: Remove IK (every frame) at {s:.2f} keeps the look", r == {'FINISHED'} and e[0] < TOL, f"{e[0] * 1000:.3f} mm {e[1]}")
        path = os.path.join(out_dir, f"{label.replace(' ', '_')}.blend")
        names = (top.name, rig.name)
        bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
        bpy.ops.wm.open_mainfile(filepath=path)
        top, rig = bpy.data.objects[names[0]], bpy.data.objects[names[1]]
        e = gap(before, points(top, rig, frames=(1, 20)), 1.0)
        check(f"{label}: ... saved and opened again: still", e[0] < TOL, f"{e[0] * 1000:.3f} mm {e[1]}")
        r3, p_again = export(top, rig, f"again_{label.replace(' ', '_')}")
        g = clip_gap(clip_channels(p_small)[0], clip_channels(p_again)[0]) if r3 == {'FINISHED'} else (float("inf"), float("inf"), None)
        check(f"{label}: ... and its clip equals the one exported with the IK on", clips_equal(g), g)

        # 3. sized first, then IK
        top, rig = imp(race, model, sub)
        anim(top, rig, label)
        s0 = sizes[0]
        set_size(top, rig, s0)
        r = add_ik(top, rig)
        e = gap(ref, points(top, rig), s0)
        record("size then IK", s0, e[0])
        check(f"{label}: Set Size {s0:.2f}, then IK: every bone and vertex at full size times {s0:.2f}",
              r == {'FINISHED'} and e[0] < TOL, f"{e[0] * 1000:.3f} mm {e[1]}")
        for s in tuple(sizes[1:]) + (1.0,):
            set_size(top, rig, s)
            e = gap(ref, points(top, rig), s)
            record("size then IK", s, e[0])
            check(f"{label}: ... then Set Size {s:.2f}: the same", e[0] < TOL, f"{e[0] * 1000:.3f} mm {e[1]}")
        for (order, s), e in sorted(worst.items()):
            worst_table.append((label, order, s, e))


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)
for label, order, s, e in worst_table:
    print(f"TABLE {label} | {order} | {s:.2f} | {e * 1000:.3f} mm")
passed = sum(results)
print(f"IKSIZE {'PASS' if results and all(results) else 'FAIL'}: {passed} passed, {len(results) - passed} failed")
sys.stdout.flush()
os._exit(0 if results and all(results) else 1)
