"""Headless Blender test (2.5.80): our own clip brought in from the installed pack onto a VCO body.
Needs VCO, Starfield Geometry Bridge and our pack in the game's Data folder; skips with a note if not.
Run: blender -b --factory-startup --python tests/blender_packimport_vco.py
SSF_OWN_PACK: the folder holding our pack (default: the game's Data/OSF/FFA).
SSF_PICTURES: a folder; three frames of the brought-in clip are rendered there.
The pack and the game folder are only read."""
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

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tests"))
import clip_maker  # noqa: E402

PACK = os.environ.get("SSF_OWN_PACK") or r"C:\Program Files (x86)\Steam\steamapps\common\Starfield\Data\OSF\FFA"
CLIP = os.environ.get("SSF_OWN_CLIP", "female_rollover_1_f_vco.gltf")
PICTURES = os.environ.get("SSF_PICTURES", "")
WORK = tempfile.mkdtemp(prefix="ssf_packvco_")
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + ((": " + str(detail)) if detail != "" else ""))


def load_addon():
    spec = importlib.util.spec_from_file_location("scene_forge", os.path.join(REPO, "__init__.py"),
                                                  submodule_search_locations=[REPO])
    mod = importlib.util.module_from_spec(spec)
    sys.modules["scene_forge"] = mod
    spec.loader.exec_module(mod)
    mod.register()
    return mod


def pictures(top, rig, frames, stem):
    scene = bpy.context.scene
    cam_data = bpy.data.cameras.new("PictureCam")
    cam = bpy.data.objects.new("PictureCam", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    light = bpy.data.objects.new("PictureSun", bpy.data.lights.new("PictureSun", 'SUN'))
    scene.collection.objects.link(light)
    scene.render.engine = 'BLENDER_WORKBENCH'
    scene.render.resolution_x, scene.render.resolution_y = 900, 700
    scene.display.shading.light = 'STUDIO'
    rig.show_in_front = False
    rig.hide_render = True
    out = []
    for f in frames:
        scene.frame_set(int(round(f)))
        bpy.context.view_layer.update()
        hips = rig.matrix_world @ rig.pose.bones["C_Hips"].head
        cam.location = hips + Vector((2.6, -2.6, 1.6))
        cam.rotation_euler = (hips - cam.location).to_track_quat('-Z', 'Y').to_euler()
        scene.render.filepath = os.path.join(PICTURES, f"{stem}_frame{int(round(f)):03d}.png")
        bpy.ops.render.render(write_still=True)
        out.append(scene.render.filepath)
    return out


def main():
    sys.path.append(os.path.join(os.environ["APPDATA"], "Blender Foundation", "Blender", "3.6", "scripts", "addons"))
    sf = load_addon()
    pi, pb = sf.packimport_bl, sf.packbrowse
    gb = [m for m in addon_utils.modules() if getattr(m, "bl_info", {}).get("name") == sf.vco_import.GB_NAME]
    try:
        sf.vco.find_vco()
    except sf.vco.VcoError as err:
        print("SKIP no VCO:", err)
        return
    if not gb:
        print("SKIP no Geometry Bridge")
        return
    if not os.path.isdir(PACK):
        print("SKIP our pack is not at", PACK)
        return
    addon_utils.enable(gb[0].__name__, default_set=True)
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for a in list(bpy.data.actions):
        bpy.data.actions.remove(a)
    bpy.context.scene.render.fps = 30

    # Our pack, read the way the Pack Browser reads any pack.
    files = pb.scan(PACK)
    found = None
    for f in files:
        for s in f.scenes:
            for i, p in enumerate(s.parts):
                if any(pb.clip_name(c).lower().endswith(CLIP.lower()) for c in p.clips):
                    found = found or (s, i)
    check(f"a scene of our pack uses {CLIP}", found is not None, [f.rel for f in files])
    if found is None:
        return
    scene, index = found
    part = scene.parts[index]
    finder = pb.ClipFinder()
    rows = pi.stage_rows(scene, part, finder)
    print(f"INFO scene {scene.id}, {part.label}: {[(r['name'], r['ref'], r['offset']) for r in rows]}")
    clip = pi.read_clip(rows[0]["file"])
    offered = pi.choices(bpy.context, clip, scene.id, 0, rows[0]["sex"])
    print("INFO offered:", [o[1] for o in offered])
    check("a VCO body is offered", any(k.startswith("NEW:V|") for k, _t in offered), offered)
    pick = next(k for k, _t in offered if k == "NEW:V|VCO_F")

    lines, touched = pi.bring(bpy.context, scene, part, finder, {0: pick})
    for line in lines:
        print("INFO", line)
    check("the stage came in on one actor", len(touched) == 1, lines)
    top = touched[0]
    rig = sf.utils.find_armature_in_hierarchy(top)
    meshes = [o for o in top.children_recursive if o.type == 'MESH']
    check("skeleton, body mesh and animation are in the file",
          rig is not None and meshes and rig.animation_data and pi.is_pack_clip(rig.animation_data.action),
          (rig.name if rig else None, [m.name for m in meshes]))
    action = rig.animation_data.action
    check("the animation carries the path our pack lists", action[pi.PACK_CLIP] == rows[0]["ref"], action[pi.PACK_CLIP])
    check("the file took the clip's 24 frames a second", bpy.context.scene.render.fps == 24, bpy.context.scene.render.fps)
    lack = [ln for ln in lines if "not on this body" in ln]
    check("every bone of the clip is on the VCO body", not lack, lack)
    yaw = math.degrees(sf.operators.actor_yaw(top))
    want = rows[0]["offset"] or {}
    check("she stands at the clip's own offset",
          abs(top.matrix_world.translation.y - float(want.get("y", 0.0))) < 1e-4 and
          abs((yaw - float(want.get("heading", 0.0)) + 180.0) % 360.0 - 180.0) < 1e-2, (tuple(top.matrix_world.translation), yaw, want))

    # The same animation read by Blender's importer on the VCO rig's own skeleton file.
    built = sf.vco_import.build_rig("VCO_F")
    with open(built["rig_path"], encoding="utf-8") as fh:
        skeleton = json.load(fh)
    tracks = {b: tr.keys for b, tr in clip.tracks.items() if b != "Root"}
    path = os.path.join(WORK, "oracle.gltf")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(clip_maker.on_skeleton(skeleton, tracks), fh)
    before, acts = set(bpy.data.objects), set(bpy.data.actions)
    bpy.ops.import_scene.gltf(filepath=path, guess_original_bind_pose=False, bone_heuristic='BLENDER')
    new = [o for o in bpy.data.objects if o not in before]
    o_rig = next(o for o in new if o.type == 'ARMATURE')
    o_top = next(o for o in new if o.parent is None)
    o_top.matrix_world = top.matrix_world.copy()
    fps = bpy.context.scene.render.fps
    for a in [a for a in bpy.data.actions if a not in acts]:
        for fc in a.fcurves:
            for kp in fc.keyframe_points:
                kp.co.x += 1.0 - clip.start * fps
            fc.update()
    first, last = action.frame_range
    worst, where = 0.0, ""
    for f in sorted({first, last, round((first + last) / 2), round(first + (last - first) * 0.25), round(first + (last - first) * 0.8)}):
        bpy.context.scene.frame_set(int(f))
        bpy.context.view_layer.update()
        for pbone in rig.pose.bones:
            other = o_rig.pose.bones.get(pbone.name)
            if other is None:
                continue
            a, b = rig.matrix_world @ pbone.matrix, o_rig.matrix_world @ other.matrix
            d = max(abs(a[i][j] - b[i][j]) for i in range(4) for j in range(4))
            if d > worst:
                worst, where = d, f"{pbone.name} at frame {f:g}"
    check(f"every bone where Blender's own import puts it on the VCO rig (worst {worst:.6f})", worst < 2e-4, where)
    for o in new:
        bpy.data.objects.remove(o, do_unlink=True)

    # She is a body in a pose, not a pile: head, hips and feet within a body's reach, above the floor.
    for f in (first, round((first + last) / 2), last):
        bpy.context.scene.frame_set(int(f))
        bpy.context.view_layer.update()
        head = rig.matrix_world @ rig.pose.bones["C_Head"].head
        hips = rig.matrix_world @ rig.pose.bones["C_Hips"].head
        foot = rig.matrix_world @ rig.pose.bones["L_Foot"].head
        ok = 0.3 < (head - hips).length < 0.9 and 0.4 < (foot - hips).length < 1.1 and min(head.z, hips.z, foot.z) > -0.2
        check(f"frame {int(f)}: head, hips and foot a body apart, above the floor", ok,
              (round((head - hips).length, 3), round((foot - hips).length, 3), round(hips.z, 3)))

    # 2.5.81: IK on a clip keyed on every frame (his report 12-23: "It seems to have froze").
    import time
    bpy.context.scene.frame_set(int(first))
    shown = [m for o in top.children_recursive if o.type == 'MESH' for m in o.modifiers if m.type == 'ARMATURE' and m.show_viewport]
    began = time.time()
    report = sf.ikrig.add_controls(bpy.context, rig)
    took = time.time() - began
    check(f"IK added on all {report['keyed']} keyed frames in {took:.1f} s", report["keyed"] == 80 and took < 30.0, took)
    check("no keyed frame moved", report["move_m"] < 1e-3 and report["turn_deg"] < 0.5, (report["move_m"], report["turn_deg"]))
    check("the body's skin is deformed again afterwards", shown and all(m.show_viewport for m in shown), len(shown))
    sf.ikrig.remove_controls(bpy.context, rig)
    check("the skin is still on after Remove IK", all(m.show_viewport for m in shown))

    # 2.5.84: Only this animation. A second animation of the rig gets no handle keys.
    shown_act = rig.animation_data.action
    second = bpy.data.actions.new("only_this_2_loop_f")
    for i in range(3):
        fc = second.fcurves.new('pose.bones["L_Thigh"].rotation_quaternion', index=i + 1)
        fc.keyframe_points.insert(1, 0.0)
        fc.keyframe_points.insert(20, 0.1)
    second.use_fake_user = True
    listed = second in sf.ikrig.own_actions(bpy.context, rig)
    sf.ikrig.add_controls(bpy.context, rig, only_this=True)
    check("Only this animation: the other animation gets no handle keys",
          listed and not sf.ikrig.has_handle_keys(second) and sf.ikrig.has_handle_keys(shown_act)
          and rig.get(sf.ikrig.ONLY_THIS) == 1, (listed, sf.ikrig.has_handle_keys(second)))
    sf.ikrig.remove_controls(bpy.context, rig)
    sf.ikrig.add_controls(bpy.context, rig)
    check("without it, every animation of the rig is keyed",
          sf.ikrig.has_handle_keys(second) and sf.ikrig.ONLY_THIS not in rig, sf.ikrig.has_handle_keys(second))
    sf.ikrig.remove_controls(bpy.context, rig)
    bpy.data.actions.remove(second)

    if PICTURES:
        os.makedirs(PICTURES, exist_ok=True)
        try:
            made = pictures(top, rig, (first, round((first + last) / 2), last), os.path.splitext(CLIP)[0])
            print("INFO pictures:", made)
        except Exception as err:   # noqa: BLE001  (no picture is not a failed test)
            print("INFO no pictures:", err)


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)
print(f"RESULT {sum(results)} of {len(results)} passed")
sys.exit(0 if all(results) else 1)
