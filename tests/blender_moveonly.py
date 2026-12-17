"""Headless Blender 3.6 test: Bone Track "Move only" and the two-bone point (2.5.46), his setup.

His words (12-17): "I'm trying to link the grub to her hands, so it's body location tracks the
hand with her subtle breathing. Then I want nipple_l to be linked to between his mouth parts so
that I can animate and pull the head and it pulls on the linked anchor." and "I can't even key
frames for the head bone. It looks like everything is overwritten instead of just it's body
location."

Run on a copy of his file (never his file itself):
    blender.exe -b --factory-startup <copy of xenogrub_nurse_1.blend> --python tests/blender_moveonly.py
- The grub's SSF_IK_Body moves with her L_Wrist (Move only): it goes where her wrist goes and
  does not turn with it; his own body and head keys play on top.
- Her TF_Nipple_L moves with the point halfway between the grub's L_Mouth1 and R_Mouth1 (Move
  only, And Point Bone): pulling the grub's head pulls her nipple.
- Nothing moves when linked, no key changes, the clips show it, Remove Link leaves nothing behind,
  and the links survive save and reopen.
LOCALAPPDATA pointed at a scratch folder.
"""
import importlib.util
import json
import os
import sys
import tempfile
import traceback

import addon_utils
import bpy
from mathutils import Vector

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


def top_of(o):
    while o.parent:
        o = o.parent
    return o


def M(o, b):
    return (o.matrix_world @ o.pose.bones[b].matrix).copy()


def L(o, b):
    return M(o, b).translation.copy()


def keys_of(rig):
    act = rig.animation_data.action
    return [(fc.data_path, fc.array_index, tuple(tuple(k.co) for k in fc.keyframe_points)) for fc in act.fcurves]


def main():
    scratch = os.environ.get("LOCALAPPDATA", "")
    if "temp" not in scratch.lower() and "scratch" not in scratch.lower():
        print("SKIP: LOCALAPPDATA must point at a scratch folder"); sys.stdout.flush()
        os._exit(0)
    if not bpy.data.filepath:
        print("SKIP: run on a copy of his file\nRESULT 0/0 passed"); sys.stdout.flush()
        os._exit(0)
    addon = load_addon()
    addon.register()
    gb = [m for m in addon_utils.modules() if getattr(m, "bl_info", {}).get("name") == addon.vco_import.GB_NAME]
    if gb:
        addon_utils.enable(gb[0].__name__, default_set=True)
    tr, ops = addon.track_bl, addon.operators
    ctx, scene = bpy.context, bpy.context.scene
    out = tempfile.mkdtemp(prefix="ssf_move_", dir=scratch)
    her = bpy.data.objects["HumanFemale VCO"]
    grub = bpy.data.objects["Xenogrub Rig"]
    if not addon.markers.markers_of(her):
        addon.markers.add(ctx, her)
    her.animation_data.action = bpy.data.actions["xenogrub_nurse_1_start"]
    grub.animation_data.action = bpy.data.actions["xenogrub_nurse_1_start_x"]
    keys = {r.name: keys_of(r) for r in (her, grub)}
    at = 180
    scene.frame_set(at)
    mouth = lambda: (L(grub, "L_Mouth1") + L(grub, "R_Mouth1")) / 2.0
    before = {r.name: {p.name: L(r, p.name) for p in r.pose.bones} for r in (her, grub)}

    # Through the panel's Link button, as he would.
    scene.ssf_track_rig, scene.ssf_track_bone = grub, "SSF_IK_Body"
    scene.ssf_track_target, scene.ssf_track_target_bone = her, "L_Wrist"
    scene.ssf_track_mode = 'MOVE'
    r1 = bpy.ops.scene_forge.track_link()
    scene.ssf_track_rig, scene.ssf_track_bone = her, "TF_Nipple_L"
    scene.ssf_track_target, scene.ssf_track_target_bone, scene.ssf_track_target_bone2 = grub, "L_Mouth1", "R_Mouth1"
    r2 = bpy.ops.scene_forge.track_link()
    body_c, nip_c = tr.link_of(grub, "SSF_IK_Body"), tr.link_of(her, "TF_Nipple_L")
    check("Link (Move only): the grub's body to her wrist, her nipple to between the grub's mouth parts",
          r1 == r2 == {'FINISHED'} and body_c is not None and nip_c is not None)
    jump = max((before[r.name][n] - L(r, n)).length * 1000 for r in (her, grub) for n in before[r.name])
    check("nothing moves when linked (frame 180, both rigs)", jump < 0.01, f"{jump:.4f} mm")
    pivots = [o for o in scene.objects if o.get(tr.PIVOT_KEY)]
    check("two hidden pivots, left out of the Target list",
          len(pivots) == 2 and all(o.hide_get() for o in pivots)
          and not any(o.name in [i[0] for i in addon.utils.get_scene_root_objects(None, ctx)] for o in pivots),
          [o.name for o in pivots])
    names = [t for _r, _p, c in tr.links(scene) for t in [tr.describe(c, _p)]]
    check("the list names what each follows", any("L_Mouth1 and R_Mouth1" in t for t in names)
          and any("L_Wrist" in t for t in names), names)

    # Over Start: the body goes where her wrist goes and does not turn with it; her nipple keeps
    # its distance to the mouth point plus its own move on its parent.
    def own(fn):
        body_c.mute = nip_c.mute = True
        ctx.view_layer.update()
        v = fn()
        body_c.mute = nip_c.mute = False
        ctx.view_layer.update()
        return v

    scene.frame_set(at)
    w0, b0 = L(her, "L_Wrist"), own(lambda: M(grub, "SSF_IK_Body"))
    m0 = mouth()
    n0, nown0 = L(her, "TF_Nipple_L"), own(lambda: L(her, "TF_Nipple_L") - L(her, "TF_Breast_Lower_L"))
    gb_, gr_, gn_ = 0.0, 0.0, 0.0
    for f in range(1, 181, 9):
        scene.frame_set(f)
        ob = own(lambda: M(grub, "SSF_IK_Body"))
        want = ob.translation + (L(her, "L_Wrist") - w0)
        gb_ = max(gb_, (M(grub, "SSF_IK_Body").translation - want).length * 1000)
        gr_ = max(gr_, ob.to_quaternion().rotation_difference(M(grub, "SSF_IK_Body").to_quaternion()).angle * 57.2958)
        nown = own(lambda: L(her, "TF_Nipple_L") - L(her, "TF_Breast_Lower_L"))
        wantn = n0 + (mouth() - m0) + (nown - nown0)
        gn_ = max(gn_, (L(her, "TF_Nipple_L") - wantn).length * 1000)
    check("the body goes where her wrist goes, on every frame checked", gb_ < 0.01, f"{gb_:.4f} mm")
    check("the body does not turn with her wrist (its own turn only)", gr_ < 0.001, f"{gr_:.5f} deg")
    check("her nipple keeps its distance to the mouth point (plus its own move), every frame checked",
          gn_ < 0.01, f"{gn_:.4f} mm")
    check("no key changed", all(keys_of(r) == keys[r.name] for r in (her, grub)))

    # He pulls the head: her nipple comes along.
    scene.frame_set(at)
    hd = grub.pose.bones["SSF_IK_Head"]
    gap0 = L(her, "TF_Nipple_L") - mouth()
    mm0 = mouth()
    hd.location.y += 0.08
    ctx.view_layer.update()
    pulled = (mouth() - mm0).length * 1000
    gap = (L(her, "TF_Nipple_L") - mouth() - gap0).length * 1000
    check("pulling the grub's head pulls her nipple with the mouth", pulled > 5 and gap < 0.01,
          f"mouth moved {pulled:.1f} mm, nipple-to-mouth changed {gap:.4f} mm")
    # His head keys play (nothing overwrites them); on a copy of the animation, so his stays as it is.
    mine = grub.animation_data.action
    trial = mine.copy()
    grub.animation_data.action = trial
    hd.keyframe_insert("location", frame=at)
    scene.frame_set(at - 1)
    scene.frame_set(at)
    check("a key on the grub's head plays back (not overwritten)", (mouth() - mm0).length * 1000 > 5,
          f"{(mouth() - mm0).length * 1000:.1f} mm")
    grub.animation_data.action = mine
    bpy.data.actions.remove(trial)
    hd.location.y -= 0.08
    scene.frame_set(at)
    check("his animation is as it was", keys_of(grub) == keys[grub.name])

    # Clips: the grub (IK Body Curve baked) and hers with physics bones kept (the nipple is TF_).
    def clip_gap(rig, a, b, frames, label):
        top = top_of(rig)
        scene.ssf_export_target = top.name
        path, _n = ops.write_clip(ctx, top, out, label)
        g = json.load(open(path, encoding="utf-8"))
        nodes = g["nodes"]
        names_ = [n.get("name", "") for n in nodes]
        chans = {names_[c["target"]["node"]] for an in g["animations"] for c in an["channels"] if "node" in c["target"]}
        print(f"INFO {label}: {a} in clip {a in names_}, animated {a in chans}; {b} in clip {b in names_}")
        root = [i for i, n in enumerate(nodes) if n.get("name", "").lower() == "root"][0]
        tracks = addon.contact._tracks(g, g["animations"][0], {})
        t0 = addon.contact.time_range(g)[0]
        fps = scene.render.fps / scene.render.fps_base
        size = addon.utils.actor_size(top)
        worst = 0.0
        for f in frames:
            t = t0 + (f - 1) / fps
            scene.frame_set(f)
            pa = Vector(addon.contact.point_track(g, a, root, [t], tracks)[0])
            pb = Vector(addon.contact.point_track(g, b, root, [t], tracks)[0])
            worst = max(worst, abs((pa - pb).length * size - (L(rig, a) - L(rig, b)).length) * 1000)
        return worst

    g1 = clip_gap(grub, "C_Head", "C_Spine6", range(1, 181, 11), "move_grub")
    check("the grub's clip shows it (C_Head to C_Spine6 as in the view)", g1 < 0.7, f"{g1:.3f} mm")
    scene.ssf_clip_keep_physics = False
    g2 = clip_gap(her, "TF_Nipple_L", "C_Chest", range(1, 181, 11), "move_her")
    check("her clip (Keep physics bones off) shows her nipple pulled: TF_Nipple_L to C_Chest as in the view",
          g2 < 1.0, f"{g2:.3f} mm")
    g = json.load(open(os.path.join(out, "move_her.gltf"), encoding="utf-8"))
    tf = sorted(n.get("name", "") for n in g["nodes"] if n.get("name", "").startswith("TF_"))
    check("only the linked physics bone and its physics parent are in her clip; every other TF_ bone is left to the game",
          tf == ["TF_Breast_Lower_L", "TF_Nipple_L"], tf)
    check("no key changed by the exports", all(keys_of(r) == keys[r.name] for r in (her, grub)))

    # Save and reopen: the links still work.
    path = os.path.join(out, "reopened.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
    bpy.ops.wm.open_mainfile(filepath=path)
    ctx, scene = bpy.context, bpy.context.scene
    her, grub = bpy.data.objects["HumanFemale VCO"], bpy.data.objects["Xenogrub Rig"]
    scene.frame_set(at)
    w1, b1 = L(her, "L_Wrist"), L(grub, "SSF_IK_Body")
    hb = her.pose.bones["SSF_IK_L_Hand"]
    hb.location.x += 0.05
    ctx.view_layer.update()
    moved = ((L(grub, "SSF_IK_Body") - b1) - (L(her, "L_Wrist") - w1)).length * 1000
    hb.location.x -= 0.05
    ctx.view_layer.update()
    check("after save and reopen, the body still moves with her wrist", moved < 0.01, f"{moved:.4f} mm")

    # Remove Link: nothing left behind.
    for rig, pb, _c in list(tr.links(scene)):
        bpy.ops.scene_forge.track_unlink(rig=rig.name, bone=pb.name)
    check("Remove Link: no link and no pivot left",
          not tr.links(scene) and not [o for o in bpy.data.objects if o.get(tr.PIVOT_KEY)])
    # And Point Bone refuses with other modes.
    try:
        tr.link(ctx, her, "TF_Nipple_L", grub, "L_Mouth1", 'FOLLOW', "R_Mouth1")
        check("And Point Bone with Follow refuses", False)
    except ValueError as err:
        check("And Point Bone with Follow refuses", "Move only" in str(err), err)


try:
    main()
except Exception:
    traceback.print_exc()
    check("no exception", False)
print(f"RESULT {sum(results)}/{len(results)} passed")
sys.stdout.flush()
os._exit(0 if results and all(results) else 1)
