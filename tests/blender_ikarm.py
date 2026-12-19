"""Headless Blender 3.6 test: the upper arm twist bones under IK Legs and Arms (2.5.66).
Needs VCO and Starfield Geometry Bridge; skips with a note if either is missing.
Run as tests/blender_ikthigh.py (factory settings, LOCALAPPDATA pointed at a scratch folder).

His report (12-18): a forward reach caved the shoulder in. The deltoid hangs on L_/R_Biceps_Twist,
which turned with the whole arm; the game turns it and _Twist1 back (ikrig.ARM_TWIST_SHARES).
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
from mathutils import Quaternion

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


def twist_x(q):
    a = 2 * math.atan2(q.x, q.w)
    return math.degrees((a + math.pi) % (2 * math.pi) - math.pi)


def main():
    if "temp" not in os.environ.get("LOCALAPPDATA", "").lower():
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
    arms = ik.LIMBS[2:]

    def fresh(name):
        for obj in list(bpy.data.objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        for act in list(bpy.data.actions):
            bpy.data.actions.remove(act)
        scene.ssf_selected_race, scene.ssf_selected_subfolder = "Human", "Female"
        scene.ssf_selected_model = "vco:VCO_F"
        bpy.ops.scene_forge.import_model()
        top = next(o for o in bpy.data.objects if o.parent is None)
        arm = addon.utils.find_armature_in_hierarchy(top)
        scene.ssf_export_target = top.name
        ctx.view_layer.objects.active = arm
        bpy.ops.scene_forge.new_animation('EXEC_DEFAULT', name=name, start='REST', frames=20)
        scene.frame_set(1)
        if arm.mode != 'POSE':
            bpy.ops.object.mode_set(mode='POSE')
        return arm

    def rel(arm, name):
        return ik._local_now(arm, name).to_quaternion()

    def off(arm):
        """Worst |twist bone's turn - its share of the arm's twist| of both arms, deg."""
        return max(abs(twist_x(rel(arm, n)) - share * twist_x(rel(arm, l[2][0])))
                   for l in arms for n, share in ik.arm_twists(arm, l))

    def reach(arm, forward, up, across, key_frame=None):
        """Both hands to a spot from the shoulder, in shares of the arm's length; elbows out."""
        pb = arm.pose.bones
        d = ik.rest_directions(arm)
        u, f = d["up"], d["forward"]
        sh = {l[0]: pb[l[2][0]].head.copy() for l in arms}
        for l in arms:
            side = sh[l[0]] - sh["R" if l[0] == "L" else "L"]
            side = (side - u * side.dot(u)).normalized()
            length = (pb[l[2][0]].bone.head_local - pb[l[2][1]].bone.head_local).length * 2
            for name, spot in ((ik.target_name(l), (f * forward + u * up - side * across) * length),
                               (ik.pole_name(l), (f * 0.3 + side * 0.9 - u * 0.2) * length)):
                m = pb[name].matrix.copy()
                m.translation = sh[l[0]] + spot
                pb[name].matrix = m
                ctx.view_layer.update()
        if key_frame is not None:
            ik.key_controls_now(arm, key_frame)

    try:
        arm = fresh("arm_clip")
        pb = arm.pose.bones
        names = [n for l in arms for n, _s in ik.arm_twists(arm, l)]
        check("the upper arm twist bones are found, shoulder to elbow; the legs have none",
              names == [f"{s}_Biceps{e}" for s in "LR" for e in ("_Twist", "_Twist1")]
              and not any(ik.arm_twists(arm, l) for l in ik.LIMBS[:2]), names)
        check("without IK: no constraint on them", not any(pb[n].constraints for n in names))
        rest = {p.name: p.matrix.copy() for p in pb}
        bpy.ops.scene_forge.ik_add()
        check("adding IK moves nothing", max((pb[n].matrix.translation - m.translation).length
                                             for n, m in rest.items()) < 1e-4)
        check("each has the twist constraint on its upper arm", not ik.missing_own_twists(arm) and all(
            any(c.name == ik.CONSTRAINT_TWIST and c.subtarget == l[2][0] for c in pb[n].constraints)
            for l in arms for n, _s in ik.arm_twists(arm, l)))

        turns = {}
        for label, spot in (("forward", (0.75, 0.0, 0.1)), ("up", (0.1, 0.8, 0.0)), ("across", (0.4, 0.0, 0.5)),
                            ("down", (0.1, -0.85, 0.0))):
            reach(arm, *spot)
            turns[label] = (max(abs(twist_x(rel(arm, l[2][0]))) for l in arms), off(arm))
        check("forward, up, across and down: each takes its share of the arm's twist", all(
            t[1] < 0.05 for t in turns.values()) and turns["forward"][0] > 30,
            ", ".join(f"{k}: arm twists {a:.0f}, off {e:.4f}" for k, (a, e) in turns.items()))

        # No jump: the hands go from low in front to high overhead in small steps.
        worst, last = 0.0, None
        for i in range(81):
            a = math.radians(-70 + i * 2)
            reach(arm, 0.8 * math.cos(a), 0.8 * math.sin(a), 0.1)
            now = {n: rel(arm, n) for n in names}
            if last:
                for n in names:
                    d = math.degrees(now[n].rotation_difference(last[n]).angle)
                    worst = max(worst, min(d, 360 - d))
            last = now
        check("a slow raise from low to overhead never makes them jump", worst < 12, f"largest step {worst:.1f} deg")

        # Keyed: viewport, clip and Remove agree.
        scene.frame_set(1)
        reach(arm, 0.1, -0.85, 0.0, key_frame=1)
        scene.frame_set(20)
        reach(arm, 0.75, 0.0, 0.1, key_frame=20)
        view, err, looks = {}, 0.0, {}
        for f in (1, 10, 20):
            scene.frame_set(f)
            view[f] = {n: twist_x(rel(arm, n)) for n in names}
            looks[f] = {n: pb[n].matrix.copy() for n in names}
            err = max(err, off(arm))
        check("keyed: they follow on keyed frames and between them", err < 0.05
              and max(abs(v) for v in view[20].values()) > 20, f"off {err:.4f}")
        tmp = tempfile.mkdtemp(prefix="ssf_ikarm_")
        scene.ssf_custom_export_path, scene.ssf_clip_naming = tmp, 'OWN'
        scene.ssf_export_filename, scene.ssf_contact_pivot = "arm_clip", False
        bpy.ops.scene_forge.export_clip()
        import contact
        with open(os.path.join(tmp, "arm_clip.gltf"), encoding="utf-8") as fh:
            gltf = json.load(fh)
        nodes = [n.get("name", "") for n in gltf["nodes"]]
        anim = gltf["animations"][0]
        bad = 0.0
        for n in names:
            i = nodes.index(n)
            ch = next(c for c in anim["channels"] if c["target"] == {"node": i, "path": "rotation"})
            vals = contact.read_accessor(gltf, anim["samplers"][ch["sampler"]]["output"], {})
            r = gltf["nodes"][i].get("rotation", [0, 0, 0, 1])
            for f in (1, 10, 20):
                x, y, z, w = vals[min(f - 1, len(vals) - 1)]
                d = math.degrees((Quaternion((w, x, y, z)) @ Quaternion((r[3], *r[:3])).inverted()).angle)
                bad = max(bad, abs(min(d, 360 - d) - abs(view[f][n])))
        check("the clip turns them as the viewport shows", bad < 0.05, f"worst {bad:.4f} deg")
        bpy.ops.scene_forge.ik_remove()
        gone = 0.0
        for f in (1, 20):
            scene.frame_set(f)
            gone = max([gone] + [math.degrees(pb[n].matrix.to_quaternion().rotation_difference(
                looks[f][n].to_quaternion()).angle) for n in names])
        check("Remove keeps them as shown, with no constraint left", gone < 0.05
              and not any(pb[n].constraints for n in names), f"worst {gone:.4f} deg")

        # IK added before 2.5.66.
        arm = fresh("old_reach")
        pb = arm.pose.bones
        bpy.ops.scene_forge.ik_add()
        scene.frame_set(20)
        reach(arm, 0.75, 0.0, 0.1, key_frame=20)
        for n in names:
            for c in [c for c in pb[n].constraints if c.name == ik.CONSTRAINT_TWIST]:
                pb[n].constraints.remove(c)
        mine = {n for t in names for n in [t] + [c.name for c in arm.data.bones[t].children_recursive]}
        old = {}
        for f in (1, 10, 20):
            scene.frame_set(f)
            old[f] = {p.name: p.matrix.translation.copy() for p in pb if p.name not in mine}
        before = off(arm)
        check("an older file: the two arms are seen as missing them", len(ik.missing_own_twists(arm)) == 2 and before > 20)
        addon.ik_bl.upgrade_all(ctx)
        note = arm.get(addon.ik_bl.NOTE_KEY, "")
        keep, err = 0.0, 0.0
        for f in (1, 10, 20):
            scene.frame_set(f)
            err = max(err, off(arm))
            keep = max([keep] + [(pb[n].matrix.translation - t).length for n, t in old[f].items()])
        check("opening it mends the shoulders, with a line in the panel, and moves nothing else",
              err < 0.05 and keep < 1e-6 and "shoulder" in note and "thigh" not in note and not ik.missing_own_twists(arm),
              f"off {before:.1f} -> {err:.4f} deg, others {keep * 1000:.4f} mm; {note}")
    except Exception:
        traceback.print_exc()
        check("no exception", False)
    fails = results.count(False)
    print(f"RESULT {len(results) - fails}/{len(results)} passed")
    sys.stdout.flush()
    os._exit(1 if fails else 0)


main()
