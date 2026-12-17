"""Headless Blender 3.6 test: contact per part and the skin markers (2.5.42).

His ask (12-16): the grub's mouth stays on her nipple in Start (latches on frame 180), Loop (held
every frame) and End (lets go after frame 1). Before 2.5.42 (proven on a copy of his file):
- one scene-wide Hold and Contact Frame served every part: Loop's clip (frames 1-2) was re-rooted
  "at 7.5 s", silently clamped to its last key;
- with the pivot on, Save/Export Set re-rooted HER clips too and failed them (the mouth bone is
  not on her rig);
- the role offset was measured on whatever animation her rig had on;
- the grub's Start was left out ("fits no actor"): it keyed 233 curves of her IK handles.
And he wanted markers on each nipple and both openings: the VCO body has none (its points are
bones, L_Nipple 30 mm inside the breast).

Two ways to run it:
- On a copy of his file (never his file itself), opened by Blender:
    blender.exe -b --factory-startup <copy of xenogrub_nurse_1.blend> --python tests/blender_contactparts.py
  Env SSF_TEST_MOUTH names the grub's contact bone (his pick; L_Mouth1 when unset, as in the tests).
- With no file: a VCO female and a Grub built here, with Start, Loop and End; and Switch Rig from
  the template body with the Partner on its L_Nipple empty.
Needs VCO and Starfield Geometry Bridge. LOCALAPPDATA pointed at a scratch folder.
"""
import glob
import importlib.util
import json
import math
import os
import sys
import tempfile
import traceback

import addon_utils
import bpy
from mathutils import Vector
from mathutils.kdtree import KDTree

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


def top_of(o):
    while o.parent:
        o = o.parent
    return o


def skin_gap(rig, marker, body):
    """mm from the marker to the nearest vertex of the posed body."""
    dg = bpy.context.evaluated_depsgraph_get()
    ev = body.evaluated_get(dg)
    me = ev.to_mesh()
    try:
        tree = KDTree(len(me.vertices))
        for v in me.vertices:
            tree.insert(body.matrix_world @ v.co, v.index)
        tree.balance()
        return tree.find(marker.evaluated_get(dg).matrix_world.translation)[2] * 1000.0
    finally:
        ev.to_mesh_clear()


def bone_points(rig):
    mw = rig.matrix_world
    return {p.name: (mw @ p.head).copy() for p in rig.pose.bones}


def clip(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def point_mm(addon, g, bone, times):
    nodes = g["nodes"]
    root = [i for i, n in enumerate(nodes) if n.get("name", "").lower() == "root"][0]
    tracks = addon.contact._tracks(g, g["animations"][0], {})
    return [1000.0 * math.sqrt(sum(c * c for c in p)) for p in addon.contact.mid_track(g, bone, root, times, tracks)]


def main():
    scratch = os.environ.get("LOCALAPPDATA", "")
    if "temp" not in scratch.lower() and "scratch" not in scratch.lower():
        print("SKIP: LOCALAPPDATA must point at a scratch folder (folders.json is written there)")
        os._exit(0)
    his = bool(bpy.data.filepath)
    addon = load_addon()
    addon.register()
    scene = bpy.context.scene
    ops = addon.operators
    mk = addon.markers
    out = tempfile.mkdtemp(prefix="ssf_contactparts_", dir=scratch)
    # His pick (12-16): halfway between L_Mouth1 and R_Mouth1, the default with no Contact Bone.
    mouth = tuple(os.environ.get("SSF_TEST_MOUTH", "L_Mouth1,R_Mouth1").split(","))

    def export_set(tag):
        folder = os.path.join(out, tag)
        os.makedirs(os.path.join(folder, "clips"))
        scene.ssf_custom_export_path = os.path.join(folder, "clips")
        scene.ssf_source_folder = os.path.join(folder, "sources")
        scene.ssf_set_save_mode = 'COPY'
        try:
            r = bpy.ops.scene_forge.save_export_set()
        except RuntimeError as err:
            r = {'ERROR'}
            print("INFO export said: " + str(err)[:900])
        text = bpy.data.texts.get("Scene Forge sets")
        msg = text.as_string().strip().split("\n\n")[-1] if text else ""
        return r, {os.path.basename(p): p for p in glob.glob(os.path.join(folder, "clips", "*.gltf"))}, msg

    def markers_on(rig, label, frames):
        body = mk.body_mesh(rig)
        have = mk.markers_of(rig)
        check(f"{label}: four markers (both nipples, front and back opening)",
              sorted(have) == ["Back_Opening", "Front_Opening", "L_Nipple", "R_Nipple"], sorted(have))
        check(f"{label}: visible, selectable, carried by three vertices of her body mesh",
              all(not m.hide_get() and not m.hide_select and m.parent is body and m.parent_type == 'VERTEX_3' for m in have.values()),
              {k: (m.parent.name, m.parent_type) for k, m in have.items()})
        worst = {}
        for f in frames:
            scene.frame_set(f)
            for k, m in have.items():
                worst[k] = max(worst.get(k, 0.0), skin_gap(rig, m, body))
        print(f"INFO {label}: marker to skin, worst over frames {frames}: "
              + ", ".join(f"{k} {v:.1f} mm" for k, v in sorted(worst.items())))
        check(f"{label}: every marker is on the skin within 1 mm on every frame", max(worst.values()) < 1.0, worst)
        scene.frame_set(frames[0])
        nip = rig.matrix_world @ rig.pose.bones["L_Nipple"].head
        shown = have["L_Nipple"].evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.translation
        return have, (shown - nip).length * 1000.0

    try:
        gb = [m for m in addon_utils.modules() if getattr(m, "bl_info", {}).get("name") == addon.vco_import.GB_NAME]
        if gb:
            addon_utils.enable(gb[0].__name__, default_set=True)
        if his:
            # --- A copy of his file: made before 2.5.42, no markers.
            her = next(o for o in bpy.data.objects if o.type == 'ARMATURE' and "L_Nipple" in o.data.bones)
            grub = next(o for o in bpy.data.objects if o.type == 'ARMATURE' and all(b in o.data.bones for b in mouth))
            acts = {a.name: a for a in bpy.data.actions}
            print("INFO his copy: actions " + ", ".join(f"{n} {tuple(int(x) for x in a.frame_range)}" for n, a in sorted(acts.items())))
            frames = (1, 90, 180)
            scene.frame_set(180)
            before = {r.name: bone_points(r) for r in (her, grub)}
            r = bpy.ops.scene_forge.add_markers()
            check("Add Markers runs on his file copy", r == {'FINISHED'}, r)
            scene.frame_set(180)
            after = {r.name: bone_points(r) for r in (her, grub)}
            moved = max((after[n][b] - p).length for n in before for b, p in before[n].items())
            check("Add Markers moves no bone", moved < 1e-6, f"{moved * 1000:.4f} mm")
            have, inside = markers_on(her, "his copy", frames)
            print(f"INFO his copy: the L_Nipple bone is {inside:.1f} mm from the L_Nipple marker (inside the breast)")
            r = bpy.ops.scene_forge.add_markers()
            check("a second Add Markers adds nothing", r == {'CANCELLED'} and len(mk.markers_of(her)) == 4)

            scene.frame_set(180)
            m = have["L_Nipple"].evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.translation
            gap = (ops.contact_point_world(bpy.context, grub, mouth, 180) - m).length * 1000.0
            print(f"INFO his copy: at frame 180 the grub's mouth ({' and '.join(mouth)}) is {gap:.1f} mm from her L_Nipple marker")

            # Contact per part: the grub carries the point, she is the anchor.
            scene.ssf_contact_bone = scene.ssf_contact_bone2 = ""
            scene.ssf_contact_pivot = True
            check("ticking the pivot fills in the grub's mouth (between L_Mouth1 and R_Mouth1)",
                  (scene.ssf_contact_bone, scene.ssf_contact_bone2) == ("L_Mouth1", "R_Mouth1"),
                  (scene.ssf_contact_bone, scene.ssf_contact_bone2))
            scene.ssf_contact_bone, scene.ssf_contact_bone2 = (list(mouth) + [""])[:2]
            scene.ssf_partner = have["L_Nipple"]
            scene.ssf_partner_bone = ""
            # 2.5.45: the choice is explicit. Where I posed it (the default) keeps his distance;
            # On her point snaps the mouth onto the marker.
            check("Mouth lands defaults to 'where I posed it'", scene.ssf_contact_lands == 'POSED')
            grub_top = top_of(grub)
            grub.animation_data.action = acts["xenogrub_nurse_1_start_x"]
            her.animation_data.action = acts["xenogrub_nurse_1_start"]
            o_posed = ops.role_offset(bpy.context, grub_top, grub, tuple(mouth), 180)
            scene.ssf_contact_lands = 'ON_POINT'
            o_point = ops.role_offset(bpy.context, grub_top, grub, tuple(mouth), 180)
            mouth_at = ops.in_actor_frame(top_of(her), ops.contact_point_world(bpy.context, grub, tuple(mouth), 180))
            gp = max(abs(o_posed[k] - mouth_at[i]) for i, k in enumerate("xyz")) * 1000.0
            moved = math.sqrt(sum((o_posed[k] - o_point[k]) ** 2 for k in "xyz")) * 1000.0
            check("where I posed it: the offset is the mouth where he posed it on frame 180 (his distance kept)",
                  gp < 0.1, f"{gp:.3f} mm")
            check("on her point: the offset moves by the mouth-to-marker gap he posed", abs(moved - gap) < 0.5,
                  f"{moved:.1f} mm (gap {gap:.1f} mm)")
            print(f"INFO his copy: 'on her point' moves the grub {moved:.1f} mm from where he posed it, onto the marker")
            start_x, loop_x = acts["xenogrub_nurse_1_start_x"], acts["xenogrub_nurse_1_loop_x"]
            start_x.ssf_contact_hold, start_x.ssf_contact_frame = 'FRAME', 180
            loop_x.ssf_contact_hold = 'EVERY'
            loop_x.ssf_contact_frame = 1
            her_before = {n: [tuple(k.co) for fc in acts[n].fcurves for k in fc.keyframe_points]
                          for n in ("xenogrub_nurse_1_start", "xenogrub_nurse_1_loop")}
            r, clips, msg = export_set("parts")
            print("INFO " + msg[:1500])
            check("Save/Export Set writes all four clips (the grub's Start too, her two not failed)",
                  sorted(clips) == ["xenogrub_nurse_1_loop_f_vco.gltf", "xenogrub_nurse_1_loop_x.gltf",
                                    "xenogrub_nurse_1_start_f_vco.gltf", "xenogrub_nurse_1_start_x.gltf"], sorted(clips))
            check("the grub's stray IK keys are named, not a reason to leave it out",
                  "IK control bones" in msg and "fits no actor" not in msg)
            g = clip(clips["xenogrub_nurse_1_start_x.gltf"])
            t0, t1 = addon.contact.time_range(g)
            fps = scene.render.fps / scene.render.fps_base
            d = point_mm(addon, g, mouth, [t0, t0 + 179 / fps])
            check("Start: the mouth is at the origin on frame 180 only (it crawls there)", d[1] < 0.01 and d[0] > 100, [round(x, 2) for x in d])
            g = clip(clips["xenogrub_nurse_1_loop_x.gltf"])
            t0, t1 = addon.contact.time_range(g)
            d = point_mm(addon, g, mouth, [t0, (t0 + t1) / 2, t1])
            check("Loop: the mouth is at the origin on every frame", max(d) < 0.01, [round(x, 2) for x in d])
            for n in ("xenogrub_nurse_1_start_f_vco.gltf", "xenogrub_nurse_1_loop_f_vco.gltf"):
                names = [nd.get("name", "") for nd in clip(clips[n])["nodes"]]
                check(f"{n}: hers is written as it is (not re-rooted) and carries no marker",
                      "not re-rooted" in msg and not any(x.endswith("_Marker") for x in names))
            check("her animations are unchanged", all(
                [tuple(k.co) for fc in acts[n].fcurves for k in fc.keyframe_points] == v for n, v in her_before.items()))
            offs = json.loads(scene.get(addon.scene_bl.OFFSETS_KEY, "{}"))
            check("both grub clips record a role offset", {"xenogrub_nurse_1_start_x.gltf", "xenogrub_nurse_1_loop_x.gltf"} <= set(offs), offs)
            # The offset is her marker in her upright frame, measured with her matching part on.
            her_top = top_of(her)
            want = {}
            for part, f in (("start", 180), ("loop", 1)):
                her.animation_data.action = acts[f"xenogrub_nurse_1_{part}"]
                scene.frame_set(f)
                want[part] = ops.in_actor_frame(her_top, have["L_Nipple"].evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.translation.copy())
            her.animation_data.action = acts["xenogrub_nurse_1_loop"]
            for part in ("start", "loop"):
                o = offs[f"xenogrub_nurse_1_{part}_x.gltf"]
                w = want[part]
                gapo = max(abs(o["x"] - w.x), abs(o["y"] - w.y), abs(o["z"] - w.z)) * 1000.0
                check(f"{part}: the role offset is her nipple marker with her {part} on", gapo < 0.1, f"{gapo:.3f} mm")
            # A Contact Frame outside the animation refuses that clip only.
            loop_x.ssf_contact_hold, loop_x.ssf_contact_frame = 'FRAME', 180
            r, clips, msg = export_set("outside")
            check("At Contact Frame 180 on the 2-frame Loop refuses that clip, says why, writes the rest",
                  "xenogrub_nurse_1_loop_x.gltf" not in clips and len(clips) == 3 and "outside" in msg, sorted(clips))
        else:
            if not gb:
                print("SKIP no Geometry Bridge")
                os._exit(0)
            for o in list(bpy.data.objects):
                bpy.data.objects.remove(o, do_unlink=True)
            scene.render.fps = 30

            def imp(race, model, sub=None):
                scene.ssf_selected_race = race
                if sub:
                    scene.ssf_selected_subfolder = sub
                scene.ssf_selected_model = model
                before = set(bpy.data.objects)
                bpy.ops.scene_forge.import_model()
                top = next(o for o in bpy.data.objects if o not in before and o.parent is None)
                return top, addon.utils.find_armature_in_hierarchy(top)

            # 1. Switch Rig from the template body with the Partner on its L_Nipple empty.
            ttop, trig = imp("Human", "SFF Body.gltf", "Female")
            act = bpy.data.actions.new("switch_test_1_start")
            trig.animation_data_create().action = act
            for pb in trig.pose.bones:   # Switch Rig wants a real animation (50+ bones)
                pb.rotation_mode = 'XYZ'
                for f, a in ((1, 0.0), (10, 0.05)):
                    pb.rotation_euler = (a, 0.0, 0.0)
                    pb.keyframe_insert("rotation_euler", frame=f)
            scene.ssf_partner = bpy.data.objects["L_Nipple"]
            new_top, new_rig, _m, info = addon.vco_import.import_vco_body(bpy.context, "VCO_F")
            check("a VCO import makes the four markers", sorted(info.get("markers", [])) == sorted(mk.NAMES), info.get("markers"))
            addon.rigswitch.switch(bpy.context, ttop, trig, new_top, new_rig, [act])
            check("Switch Rig moves a Partner on the template's L_Nipple to the L_Nipple marker",
                  scene.ssf_partner is not None and scene.ssf_partner.get(mk.MARKER_KEY) == "L_Nipple"
                  and top_of(scene.ssf_partner) is new_top, scene.ssf_partner.name if scene.ssf_partner else None)
            for o in list(bpy.data.objects):
                bpy.data.objects.remove(o, do_unlink=True)
            for a in list(bpy.data.actions):
                bpy.data.actions.remove(a)

            # 2. Her and a grub with Start (1-30, latch at 30), Loop (1-20), End (1-15, lets go).
            her_top, her = imp("Human", "vco:VCO_F", "Female")
            have, inside = markers_on(her, "built", (1,))
            print(f"INFO built: the L_Nipple bone is {inside:.1f} mm from the marker")
            gtop, grub = imp("LarvaA", "Grub.gltf")
            nip = have["L_Nipple"]
            lead = grub.pose.bones["C_Spine7"]
            lead.rotation_mode = 'XYZ'
            chest = her.pose.bones["C_Spine2"] if "C_Spine2" in her.pose.bones else her.pose.bones["C_Spine1"]
            chest.rotation_mode = 'XYZ'

            def mouth_to(target, frame):
                """Key the lead bone so the mouth lands on the world point at this frame."""
                scene.frame_set(frame)
                for _ in range(4):
                    bpy.context.view_layer.update()
                    m = sum((grub.matrix_world @ grub.pose.bones[b].head for b in mouth), Vector()) / len(mouth)
                    delta_world = target - m
                    delta_local = (grub.matrix_world @ lead.bone.matrix_local).to_3x3().inverted() @ delta_world
                    lead.location = lead.location + delta_local
                lead.keyframe_insert("location", frame=frame)

            parts = {}
            for part, (n, f_latch) in {"start": (30, 30), "loop": (20, None), "end": (15, 1)}.items():
                ha = bpy.data.actions.new(f"nurse_test_1_{part}")
                ga = bpy.data.actions.new(f"nurse_test_1_{part}_x")
                her.animation_data_create().action = ha
                grub.animation_data_create().action = ga
                for f in (1, n):   # her chest breathes: the nipple moves in every part
                    chest.rotation_euler = (0.0, 0.0, 0.05 if f == n else 0.0)
                    chest.keyframe_insert("rotation_euler", frame=f)
                lead.location = (0.0, 0.0, 0.0)
                if part == "start":
                    lead.keyframe_insert("location", frame=1)
                    scene.frame_set(n)
                    mouth_to(nip.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.translation.copy(), n)
                elif part == "loop":
                    for f in (1, 10, n):
                        scene.frame_set(f)
                        mouth_to(nip.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.translation.copy(), f)
                else:
                    scene.frame_set(1)
                    mouth_to(nip.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.translation.copy(), 1)
                    lead.location = lead.location + Vector((0.0, 0.0, 0.3))
                    lead.keyframe_insert("location", frame=n)
                parts[part] = (ha, ga)
            her.animation_data.action, grub.animation_data.action = parts["loop"]
            scene.ssf_export_target = her_top.name
            scene.ssf_set_name = "nurse_test"
            scene.ssf_set_number = 1
            scene.ssf_contact_bone = scene.ssf_contact_bone2 = ""   # empty: the mouth pair by default
            scene.ssf_contact_pivot = True
            scene.ssf_contact_bone = scene.ssf_contact_bone2 = ""
            scene.ssf_partner = nip
            scene.ssf_contact_lands = 'ON_POINT'
            scene.ssf_contact_hold, scene.ssf_contact_frame = 'FRAME', 30   # the scene's, from before 2.5.42
            ga = parts["start"][1]
            check("an animation not set yet shows the scene's Hold and Contact Frame",
                  ga.ssf_contact_hold == 'FRAME' and ga.ssf_contact_frame == 30)
            parts["loop"][1].ssf_contact_hold = 'EVERY'
            parts["loop"][1].ssf_contact_frame = 1
            parts["end"][1].ssf_contact_hold, parts["end"][1].ssf_contact_frame = 'FRAME', 1
            check("setting it on one animation leaves the others on the scene's",
                  ga.ssf_contact_frame == 30 and parts["end"][1].ssf_contact_frame == 1
                  and "ssf_contact_frame_v" not in ga)
            r, clips, msg = export_set("built")
            print("INFO " + msg[:1500])
            check("all six clips written (hers as they are)", len(clips) == 6, sorted(clips))
            fps = scene.render.fps / scene.render.fps_base
            for part, frame in (("start", 30), ("end", 1)):
                g = clip(clips[f"nurse_test_1_{part}_x.gltf"])
                t0, t1 = addon.contact.time_range(g)
                d = point_mm(addon, g, mouth, [t0 + (frame - 1) / fps, t0 if frame != 1 else t1])
                check(f"{part}: the mouth is at the origin on its own Contact Frame {frame} only", d[0] < 0.5 and d[1] > 50,
                      [round(x, 2) for x in d])
            g = clip(clips["nurse_test_1_loop_x.gltf"])
            t0, t1 = addon.contact.time_range(g)
            d = point_mm(addon, g, mouth, [t0, (t0 + t1) / 2, t1])
            check("loop: the mouth is at the origin on every frame", max(d) < 0.01, [round(x, 2) for x in d])
            offs = json.loads(scene.get(addon.scene_bl.OFFSETS_KEY, "{}"))
            her.animation_data.action, grub.animation_data.action = parts["loop"]
            for part, frame in (("start", 30), ("loop", 1), ("end", 1)):
                her.animation_data.action = parts[part][0]
                scene.frame_set(frame)
                w = ops.in_actor_frame(her_top, nip.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.translation.copy())
                o = offs[f"nurse_test_1_{part}_x.gltf"]
                gapo = max(abs(o["x"] - w.x), abs(o["y"] - w.y), abs(o["z"] - w.z)) * 1000.0
                check(f"{part}: the role offset is measured with her {part} on, on its Contact Frame", gapo < 0.1, f"{gapo:.3f} mm")
            her.animation_data.action = parts["loop"][0]
            # The old way would have measured every part with her Loop on at frame 30.
            scene.frame_set(30)
            old = ops.in_actor_frame(her_top, nip.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.translation.copy())
            o = offs["nurse_test_1_end_x.gltf"]
            print("INFO before 2.5.42 End's offset would have been %.1f mm off" % (
                1000 * max(abs(o["x"] - old.x), abs(o["y"] - old.y), abs(o["z"] - old.z))))
            names = [nd.get("name", "") for nd in clip(clips["nurse_test_1_loop_f_vco.gltf"])["nodes"]]
            check("her clip carries no marker", not any(x.endswith("_Marker") for x in names))
    except Exception:
        traceback.print_exc()
        check("no exception", False)

    fails = results.count(False)
    print(f"RESULT {len(results) - fails}/{len(results)} passed")
    sys.stdout.flush()
    os._exit(1 if fails else 0)


main()
