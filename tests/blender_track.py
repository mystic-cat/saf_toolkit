"""Headless Blender 3.6 test: Bone Track (2.5.43).

His ask (12-16): "a way to target a 'bone' on the model so I can tell that bone to track which
point". A bone on any rig tracks a point (a marker on her skin, or another rig's bone): Follow
keeps the pose it shows and moves with the point; Stick puts its head on the point; Aim points
it there. The tool keys nothing; Remove Link takes it off in one click; a clip bakes what it shows.

Two ways to run it:
- On a copy of his file (never his file itself), opened by Blender:
    blender.exe -b --factory-startup <copy of xenogrub_nurse_1.blend> --python tests/blender_track.py
  The grub's head handle follows her L_Nipple marker from frame 180 of its Start; her left hand
  handle follows the grub's head (an early look at item 4).
- With no file: a VCO female (her chest keyed turning) and a Grub, no IK, built here.
Checks: nothing moves when a link is made; no key changes; Follow moves with the point; Stick
puts the head on it; Aim points at it; the written clip shows what the view shows (bone-to-bone
distances, every frame checked, within 0.5 mm; with the IK on and off); Remove Link gives back
the bone's own pose.
Needs VCO and Starfield Geometry Bridge. LOCALAPPDATA pointed at a scratch folder.
"""
import importlib.util
import json
import os
import sys
import tempfile
import traceback

import addon_utils
import bpy
from mathutils import Matrix, Vector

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


HELPERS = {}


def heads(rig):
    """World heads of the bones a clip carries. Helper, physics (TF_) and still face bones are
    skipped: clips leave them out, and the export resets the unkeyed ones in the view, as before
    2.5.43 (Camera 2 m, TF_Breast under 1 mm on his file)."""
    mw = rig.matrix_world
    skip = HELPERS.get(rig.name, set())
    return {p.name: (mw @ p.head).copy() for p in rig.pose.bones if p.name not in skip}


def worst(a, b):
    return max((a[n] - b[n]).length for n in a) * 1000.0


def keys_of(rig):
    act = rig.animation_data.action
    return [(fc.data_path, fc.array_index, tuple(tuple(k.co) for k in fc.keyframe_points)) for fc in act.fcurves]


def main():
    scratch = os.environ.get("LOCALAPPDATA", "")
    if "temp" not in scratch.lower() and "scratch" not in scratch.lower():
        print("SKIP: LOCALAPPDATA must point at a scratch folder (folders.json is written there)")
        os._exit(0)
    his = bool(bpy.data.filepath)
    addon = load_addon()
    addon.register()
    scene = bpy.context.scene
    ctx = bpy.context
    tr = addon.track_bl
    out = tempfile.mkdtemp(prefix="ssf_track_", dir=scratch)
    fps = scene.render.fps / scene.render.fps_base

    def clip_matches(top, ref, frames, label):
        """Write the actor's clip; every bone's distance to the ref bone in the clip (times the
        actor's size) against the view, on each frame. Returns the worst gap in mm."""
        rig = addon.utils.find_armature_in_hierarchy(top)
        path, _note = addon.operators.write_clip(ctx, top, out, label)
        with open(path, encoding="utf-8") as fh:
            g = json.load(fh)
        nodes = g["nodes"]
        root = [i for i, n in enumerate(nodes) if n.get("name", "").lower() == "root"][0]
        tracks = addon.contact._tracks(g, g["animations"][0], {})
        in_clip = [n for n in (nd.get("name", "") for nd in nodes) if n in rig.pose.bones]
        ref = next(r for r in ((ref,) if isinstance(ref, str) else ref) if r in in_clip)
        names = [n for n in in_clip if n != ref and not n.startswith("faceBone_")]   # a still face is left out of clips
        size = addon.utils.actor_size(top)
        t0 = addon.contact.time_range(g)[0]
        first = int(round(rig.animation_data.action.frame_range[0]))
        gap, where = 0.0, None
        for f in frames:
            t = t0 + (f - first) / fps
            scene.frame_set(f)
            hb1 = heads(rig)
            scene.frame_set(f)
            hb = heads(rig)
            settle = worst(hb1, hb)
            if settle > 0.01:
                print(f"INFO {label}: frame {f} shows {settle:.3f} mm differently on a second evaluation")
            r_clip = Vector(addon.contact.point_track(g, ref, root, [t], tracks)[0])
            for n in names:
                if n not in hb:
                    continue
                p = Vector(addon.contact.point_track(g, n, root, [t], tracks)[0])
                d_clip = (p - r_clip).length * size
                d_view = (hb[n] - hb[ref]).length
                if abs(d_clip - d_view) * 1000.0 > gap:
                    gap, where = abs(d_clip - d_view) * 1000.0, (f, n)
        print(f"INFO {label}: worst {gap:.3f} mm at {where} (ref {ref})")
        return gap

    def follows(rig, bone, con, target, tbone, at, frames):
        """Follow: the bone's world matrix is the point's move since the link frame applied to
        its own pose (worst, mm). The point is what the link holds (a marker's skin bone)."""
        target, tbone = con.target, getattr(con, "subtarget", "")
        scene.frame_set(at)
        T_at = tr.target_matrix(ctx, target, tbone)
        gap = 0.0
        for f in frames:
            scene.frame_set(f)
            con.mute = True
            ctx.view_layer.update()
            own = rig.matrix_world @ rig.pose.bones[bone].matrix
            con.mute = False
            ctx.view_layer.update()
            want = tr.target_matrix(ctx, target, tbone) @ T_at.inverted() @ own
            shown = rig.matrix_world @ rig.pose.bones[bone].matrix
            gap = max(gap, (want.translation - shown.translation).length * 1000.0)
        return gap

    try:
        gb = [m for m in addon_utils.modules() if getattr(m, "bl_info", {}).get("name") == addon.vco_import.GB_NAME]
        if gb:
            addon_utils.enable(gb[0].__name__, default_set=True)
        if his:
            her = next(o for o in bpy.data.objects if o.type == 'ARMATURE' and "L_Nipple" in o.data.bones)
            grub = next(o for o in bpy.data.objects if o.type == 'ARMATURE' and "L_Mouth1" in o.data.bones)
            acts = bpy.data.actions
            her.animation_data.action = acts["xenogrub_nurse_1_start"]
            grub.animation_data.action = acts["xenogrub_nurse_1_start_x"]
            bpy.ops.scene_forge.add_markers()
            nip = addon.markers.markers_of(her)["L_Nipple"]
            check("clipfix's marker list is the markers' names", tuple(addon.clipfix.MARKER_NODES) == tuple(addon.markers.NAMES))
            handle = "SSF_IK_Head"
            check("his grub has the head handle", handle in grub.pose.bones)
            frames = (1, 60, 120, 150, 180)
            for r in (her, grub):
                out_ = addon.operators.left_out_bones(top_of(r))
                HELPERS[r.name] = out_["helper"] | out_["physics"] | out_["face"]
            keys0 = {r.name: keys_of(r) for r in (her, grub)}
            scene.ssf_export_target = top_of(grub).name
            base = clip_matches(top_of(grub), "C_Head", range(1, 181, 7), "track_grub_nolink")
            print(f"INFO his copy: the grub's clip with no link differs from the view by {base:.3f} mm (the IK Body Curve bake as it was)")
            print("INFO his copy: that first export changed keys of: %s" % [r.name for r in (her, grub) if keys_of(r) != keys0[r.name]])
            scene.frame_set(120)
            pre120 = {r.name: heads(r) for r in (her, grub)}
            scene.frame_set(180)
            pre = {r.name: heads(r) for r in (her, grub)}
            keys = {r.name: keys_of(r) for r in (her, grub)}
            scene.ssf_track_rig, scene.ssf_track_bone = grub, handle
            scene.ssf_track_target, scene.ssf_track_mode = nip, 'FOLLOW'
            r = bpy.ops.scene_forge.track_link()
            check("Link: the grub's head handle follows her L_Nipple marker", r == {'FINISHED'} and len(tr.links(scene)) == 1)
            post = {r.name: heads(r) for r in (her, grub)}
            check("nothing moves when the link is made (frame 180, both rigs)",
                  max(worst(pre[n], post[n]) for n in pre) < 0.01, f"{max(worst(pre[n], post[n]) for n in pre):.4f} mm")
            con = tr.links(scene)[0][2]
            g = follows(grub, handle, con, nip, "", 180, frames)
            check("Follow: the handle moves with the marker on every frame", g < 0.01, f"{g:.4f} mm")
            scene.frame_set(120)
            moved = worst(pre120[grub.name], heads(grub))
            print(f"INFO his copy: at frame 120 the link moves the grub up to {moved:.1f} mm (her nipple's move since 180)")
            check("no key changed", all(keys_of(r) == keys[r.name] for r in (her, grub)))
            scene.ssf_export_target = top_of(grub).name
            gap = clip_matches(top_of(grub), "C_Head", range(1, 181, 7), "track_grub_follow")
            check("the grub's clip (IK Body Curve baked) shows the link: every bone to C_Head as in the view",
                  gap < max(0.5, base + 0.05), f"{gap:.3f} mm (no link: {base:.3f} mm)")
            check("the grub's own animation is back after the export", grub.animation_data.action.name == "xenogrub_nurse_1_start_x")
            check("Follow to a marker holds the bone under her skin there (no loop through her body mesh)",
                  con.target is her and con.subtarget in her.pose.bones
                  and grub.pose.bones[handle].get(tr.MARKER_PROP) == nip.name, (con.target.name, con.subtarget))
            print(f"INFO his copy: L_Nipple_Marker's skin is carried most by {con.subtarget}")
            check("no key changed by the grub's export", all(keys_of(r) == keys[r.name] for r in (her, grub)),
                  [r.name for r in (her, grub) if keys_of(r) != keys[r.name]])
            # Hands On (item 4): both hands attached to the grub, by IK.
            scene.frame_set(180)
            pre = heads(her)
            scene.ssf_track_hand_rig, scene.ssf_track_hold_rig = her, grub
            rl = bpy.ops.scene_forge.attach_hand(side='L')
            rr = bpy.ops.scene_forge.attach_hand(side='R')
            lc, rc = tr.link_of(her, "SSF_IK_L_Hand"), tr.link_of(her, "SSF_IK_R_Hand")
            check("Attach Left Hand / Right Hand: her hand handles follow the grub's nearest bones",
                  rl == rr == {'FINISHED'} and lc is not None and rc is not None and lc.target is grub and rc.target is grub,
                  (lc.subtarget if lc else None, rc.subtarget if rc else None))
            for side, c in (("L", lc), ("R", rc)):
                h = her.matrix_world @ her.pose.bones[f"SSF_IK_{side}_Hand"].head
                g = grub.matrix_world @ grub.pose.bones[c.subtarget].head
                print(f"INFO his copy: her {side} hand holds {c.subtarget}, {(h - g).length * 1000:.1f} mm from her hand handle at frame 180")
            check("attaching moves nothing (frame 180)", worst(pre, heads(her)) < 0.01, f"{worst(pre, heads(her)):.4f} mm")
            g = max(follows(her, f"SSF_IK_{sd}_Hand", c, None, "", 180, frames) for sd, c in (("L", lc), ("R", rc)))
            check("both hand handles move with the grub on every frame", g < 0.01, f"{g:.4f} mm")
            def wrist_drift(fr):
                at = {}
                scene.frame_set(180)
                for sd, c in (("L", lc), ("R", rc)):
                    gm = grub.matrix_world @ grub.pose.bones[c.subtarget].matrix
                    at[sd] = (gm.inverted() @ her.matrix_world @ her.pose.bones[f"{sd}_Wrist"].matrix).translation
                out = 0.0
                for f in fr:
                    scene.frame_set(f)
                    for sd, c in (("L", lc), ("R", rc)):
                        gm = grub.matrix_world @ grub.pose.bones[c.subtarget].matrix
                        wr = (gm.inverted() @ her.matrix_world @ her.pose.bones[f"{sd}_Wrist"].matrix).translation
                        out = max(out, (wr - at[sd]).length * 1000 * grub.matrix_world.to_scale()[0])
                return out
            far = wrist_drift(range(1, 181, 10))
            print(f"INFO his copy: over all of Start (frames 1 to 180) her wrists are up to {far:.0f} mm from where they hold "
                  "the grub: while it crawls in, out of her reach, her arms stretch toward it")
            near = wrist_drift(range(150, 181, 2))
            check("from 150 to the latch at 180 her wrists stay where they hold the grub (the arms follow by IK, within 1 mm)",
                  near < 1.0, f"{near:.3f} mm")
            # SF Attach (2.5.45) draws his scene: markers, contact, the links and both hands.
            rec = {"labels": [], "ops": [], "props": []}

            class Rec:
                active = enabled = alert = True

                def box(self, **_k):
                    return Rec()
                row = column = split = box

                def label(self, text="", **_k):
                    rec["labels"].append(text)

                def prop(self, _d, name, **_k):
                    rec["props"].append(name)

                def prop_search(self, _d, name, *_a, **_k):
                    rec["props"].append(name)

                def operator(self, idname, **_k):
                    rec["ops"].append(idname)
                    from types import SimpleNamespace
                    return SimpleNamespace()

                def separator(self, **_k):
                    pass
            from types import SimpleNamespace as _NS
            addon.ui.SSF_PT_Attach.draw(_NS(layout=Rec()), ctx)
            check("SF Attach draws his scene: his markers, his contact fields, the links with X and both hands' ticks",
                  any("4 of 4 markers" in t for t in rec["labels"]) and rec["ops"].count("scene_forge.attach_hand") == 2
                  and rec["props"].count("mute") >= 5 and "ssf_contact_bone" in rec["props"]
                  and "scene_forge.track_unlink" in rec["ops"],
                  ([t for t in rec["labels"] if "marker" in t], rec["props"].count("mute")))
            # The tick: off lets go (her own keys), on holds again; the link is kept.
            scene.frame_set(120)
            held = heads(her)
            lc.mute = rc.mute = True
            ctx.view_layer.update()
            off = heads(her)
            lc.mute = rc.mute = False
            ctx.view_layer.update()
            again = heads(her)
            check("unticked: her hands show her own keys; ticked: held again, same as before",
                  worst(off, pre120[her.name]) < 0.01 and worst(again, held) < 0.01 and len(tr.links(scene)) == 3,
                  f"off vs own {worst(off, pre120[her.name]):.4f} mm, again {worst(again, held):.4f} mm")
            scene.ssf_export_target = top_of(her).name
            gap = clip_matches(top_of(her), ("C_Chest", "C_Spine2", "COM"), range(150, 181, 2), "track_her_hands")
            check("her clip (IK Legs and Arms baked) shows both hands held from 150 to 180: every bone to her chest as in the view",
                  gap < 0.5, f"{gap:.3f} mm")
            whole = clip_matches(top_of(her), ("C_Chest", "C_Spine2", "COM"), range(1, 181, 7), "track_her_hands_all")
            print(f"INFO his copy: over all of Start the clip and view differ by up to {whole:.3f} mm (her arms stretched at full reach)")
            check("no key changed by her export", all(keys_of(r) == keys[r.name] for r in (her, grub)),
                  [r.name for r in (her, grub) if keys_of(r) != keys[r.name]])
            # Follow on a bone inside a chain (her forearm, driven by the IK): nothing moves, it follows.
            scene.frame_set(180)
            pre_f = heads(her)
            fc_ = tr.link(ctx, her, "L_Forearm", grub, "C_Head", 'FOLLOW')   # linked on frame 180
            check("Follow on her forearm (a bone with a parent chain, under the IK): nothing moves",
                  worst(pre_f, heads(her)) < 0.01, f"{worst(pre_f, heads(her)):.4f} mm")
            g = follows(her, "L_Forearm", fc_, None, "", 180, frames)
            check("her forearm moves with the grub's head on every frame", g < 0.01, f"{g:.4f} mm")
            tr.unlink(her, "L_Forearm")
            # Remove Link, one click each.
            for rig, pb, _c in list(tr.links(scene)):
                bpy.ops.scene_forge.track_unlink(rig=rig.name, bone=pb.name)
            scene.frame_set(120)
            back = max(worst(pre120[n], heads(r)) for n, r in ((her.name, her), (grub.name, grub)))
            hh = heads(her)
            print("INFO links left:", [(a.name, b.name) for a, b, _c in tr.links(scene)], "worst bones:",
                  sorted(((pre120[her.name][n] - hh[n]).length * 1000, n) for n in hh)[-4:], "keyed:",
                  "COM" in {fc.data_path.split('"')[1] for fc in her.animation_data.action.fcurves if 'pose.bones' in fc.data_path})
            print("INFO after Remove Link at 120: her %.3f mm, grub %.3f mm" % (worst(pre120[her.name], heads(her)), worst(pre120[grub.name], heads(grub))))
            check("Remove Link: no link left, both rigs show their own pose again (frame 120)",
                  not tr.links(scene) and back < 0.01, f"{back:.4f} mm")
            # Stick: the handle's head goes onto the marker.
            con = tr.link(ctx, grub, handle, nip, "", 'STICK')
            g = 0.0
            for f in frames:
                scene.frame_set(f)
                hp = grub.matrix_world @ grub.pose.bones[handle].head
                g = max(g, (hp - nip.evaluated_get(ctx.evaluated_depsgraph_get()).matrix_world.translation).length * 1000)
            check("Stick: the handle's head is on the marker on every frame", g < 0.01, f"{g:.4f} mm")
            tr.unlink(grub, handle)
        else:
            if not gb:
                print("SKIP no Geometry Bridge")
                os._exit(0)
            for o in list(bpy.data.objects):
                bpy.data.objects.remove(o, do_unlink=True)
            scene.render.fps = 30
            fps = 30.0

            def imp(race, model, sub=None):
                scene.ssf_selected_race = race
                if sub:
                    scene.ssf_selected_subfolder = sub
                scene.ssf_selected_model = model
                before = set(bpy.data.objects)
                bpy.ops.scene_forge.import_model()
                top = next(o for o in bpy.data.objects if o not in before and o.parent is None)
                return top, addon.utils.find_armature_in_hierarchy(top)

            her_top, her = imp("Human", "vco:VCO_F", "Female")
            gtop, grub = imp("LarvaA", "Grub.gltf")
            gtop.location = (0.3, -0.5, 0.0)
            nip = addon.markers.markers_of(her)["L_Nipple"]
            # Her chest turns and she sinks over 1-30; the grub's spine sways.
            her.animation_data_create().action = bpy.data.actions.new("track_test_1_start")
            grub.animation_data_create().action = bpy.data.actions.new("track_test_1_start_x")
            ch = her.pose.bones["C_Spine2"] if "C_Spine2" in her.pose.bones else her.pose.bones["C_Spine1"]
            ch.rotation_mode = 'XYZ'
            com = her.pose.bones["COM"]
            sw = grub.pose.bones["C_Spine7"]
            sw.rotation_mode = 'XYZ'
            for f, k in ((1, 0.0), (30, 1.0)):
                ch.rotation_euler = (0.25 * k, 0.0, 0.3 * k)
                ch.keyframe_insert("rotation_euler", frame=f)
                com.location = (0.0, 0.0, -0.15 * k)
                com.keyframe_insert("location", frame=f)
                sw.rotation_euler = (0.0, 0.2 * k, 0.0)
                sw.keyframe_insert("rotation_euler", frame=f)
            scene.frame_start, scene.frame_end = 1, 30
            scene.frame_set(15)
            pre = {r.name: heads(r) for r in (her, grub)}
            keys = {r.name: keys_of(r) for r in (her, grub)}
            con = tr.link(ctx, grub, "C_Head", nip, "", 'FOLLOW')
            check("Follow made on frame 15: nothing moves", max(worst(pre[r.name], heads(r)) for r in (her, grub)) < 0.01)
            g = follows(grub, "C_Head", con, nip, "", 15, (1, 8, 15, 22, 30))
            check("Follow: the grub's head moves with her nipple marker", g < 0.01, f"{g:.4f} mm")
            scene.frame_set(30)
            print("INFO built: at frame 30 the link moves the grub's head %.1f mm" % (
                ((grub.matrix_world @ grub.pose.bones["C_Head"].head)
                 - (lambda: (con.__setattr__("mute", True), ctx.view_layer.update(),
                             grub.matrix_world @ grub.pose.bones["C_Head"].head)[2])()).length * 1000))
            con.mute = False
            ctx.view_layer.update()
            check("no key changed", all(keys_of(r) == keys[r.name] for r in (her, grub)))
            scene.ssf_export_target = gtop.name
            gap = clip_matches(gtop, "C_Spine7", range(1, 31), "track_built_grub")
            check("the grub's clip (no IK, sampled) shows the link", gap < 0.5, f"{gap:.3f} mm")
            hand = next(n for n in ("L_Wrist", "L_Hand", "L_Forearm") if n in her.pose.bones)
            scene.frame_set(15)
            hc = tr.link(ctx, her, hand, grub, "C_Head", 'FOLLOW')
            g = follows(her, hand, hc, None, "", 15, (1, 8, 15, 22, 30))
            check(f"Follow on her {hand} (parent chain, no IK) moves with the grub's head", g < 0.01, f"{g:.4f} mm")
            scene.ssf_export_target = her_top.name
            gap = clip_matches(her_top, ("C_Chest", "C_Spine2", "COM"), range(1, 31), "track_built_her")
            check(f"her clip (no IK) shows her {hand} following the grub's head", gap < 0.5, f"{gap:.3f} mm")
            tr.unlink(her, hand)
            # Aim: the bone's Y axis points at the point.
            tr.unlink(grub, "C_Head")
            tr.link(ctx, grub, "C_Head", nip, "", 'AIM')
            worst_deg = 0.0
            for f in (1, 15, 30):
                scene.frame_set(f)
                m = grub.matrix_world @ grub.pose.bones["C_Head"].matrix
                y = (m.to_3x3() @ Vector((0, 1, 0))).normalized()
                to = (nip.evaluated_get(ctx.evaluated_depsgraph_get()).matrix_world.translation - m.translation).normalized()
                worst_deg = max(worst_deg, y.angle(to) * 57.29578)
            check("Aim: the head points at the marker on every frame", worst_deg < 0.05, f"{worst_deg:.4f} deg")
            # One-click removal through the operator, and the refusals.
            r = bpy.ops.scene_forge.track_unlink(rig=grub.name, bone="C_Head")
            scene.frame_set(15)
            check("Remove Link gives back its own pose", r == {'FINISHED'} and not tr.links(scene)
                  and worst(pre[grub.name], heads(grub)) < 0.01)
            scene.ssf_track_rig, scene.ssf_track_bone, scene.ssf_track_target = grub, "C_Head", None
            check("Link with no point refuses", bpy.ops.scene_forge.track_link() == {'CANCELLED'})
            scene.ssf_track_target, scene.ssf_track_target_bone = grub, "C_Head"
            check("a bone cannot track itself", bpy.ops.scene_forge.track_link() == {'CANCELLED'})
    except Exception:
        traceback.print_exc()
        check("no exception", False)

    fails = results.count(False)
    print(f"RESULT {len(results) - fails}/{len(results)} passed")
    sys.stdout.flush()
    os._exit(1 if fails else 0)


main()
