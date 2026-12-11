"""Headless Blender test for Pivot at Contact Point.

Run:
  blender -b --factory-startup --python tests/blender_contact.py -- <out dir>

She is the SFF Body template at the origin; a LarvaA grub stands beside her and its COM
head travels and turns toward her chest over frames 1-30. Exported with the pivot, the grub's mouth must sit
at the clip's origin (every frame, or on the contact frame), and the role offset must
equal where the mouth (or her chosen bone) is in her frame on the contact frame.
"""
import importlib.util
import json
import math
import os
import sys
import traceback

import bpy
import mathutils

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT = os.path.abspath(argv[0]) if argv else os.path.join(REPO, "tests", "_out")
os.makedirs(OUT, exist_ok=True)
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
    return mod


def import_template(scene, race, variant, model):
    scene.ssf_selected_race = race
    if variant:
        scene.ssf_selected_subfolder = variant
    scene.ssf_selected_model = model
    before = set(bpy.data.objects)
    bpy.ops.scene_forge.import_model()
    new = [o for o in bpy.data.objects if o not in before]
    top = [o for o in new if o.parent is None][0]
    rig = [o for o in new if o.type == 'ARMATURE'][0]
    return top, rig


def mouth_track(addon, path, times):
    with open(path, encoding="utf-8") as fh:
        g = json.load(fh)
    root = [i for i, n in enumerate(g["nodes"]) if n.get("name") == "Root"][0]
    tracks = addon.contact._tracks(g, g["animations"][0], {})
    return addon.contact.point_track(g, "L_Mouth1", root, times, tracks), g


def length(v):
    return math.sqrt(sum(c * c for c in v))


def main():
    addon = load_addon()
    addon.register()
    scene = bpy.context.scene
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    scene.render.fps = 30
    scene.frame_start, scene.frame_end = 1, 30

    her_top, her_rig = import_template(scene, "Human", "Female", "SFF Body.gltf")
    grub_top, grub_rig = import_template(scene, "LarvaA", None, "Grub.gltf")
    grub_top.location = (0.4, -0.6, 0.0)
    # Turn the grub 90 degrees about world Z on top of the template's base turn.
    grub_top.matrix_world = mathutils.Matrix.Rotation(math.radians(90), 4, 'Z') @ grub_top.matrix_world
    grub_top.location = (0.4, -0.6, 0.0)
    bpy.context.view_layer.update()

    # The grub's head-side root bone travels and turns toward her (COM is the rig object here).
    lead = grub_rig.pose.bones["C_Spine7"]
    lead.rotation_mode = 'XYZ'
    for frame, loc, rot in ((1, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)), (30, (0.15, 0.35, -0.2), (0.4, 0.0, 0.3))):
        lead.location = loc
        lead.rotation_euler = rot
        lead.keyframe_insert("location", frame=frame)
        lead.keyframe_insert("rotation_euler", frame=frame)

    mouth_world = addon.operators.bone_head_world(bpy.context, grub_rig, "L_Mouth1", 30)
    chest_world = addon.operators.bone_head_world(bpy.context, her_rig, "C_Chest", 30)
    mouth_start = addon.operators.bone_head_world(bpy.context, grub_rig, "L_Mouth1", 1)
    check("the mouth travels in the blend", (mouth_world - mouth_start).length > 0.2, round((mouth_world - mouth_start).length, 3))

    scene.ssf_export_target = grub_top.name
    scene.ssf_custom_export_path = OUT
    scene.ssf_contact_pivot = True
    scene.ssf_contact_bone = "L_Mouth1"
    scene.ssf_contact_frame = 30
    scene.ssf_partner = her_top
    fps = 30.0
    times = [f / fps for f in (1, 10, 20, 30)]  # the exporter writes frame / fps

    # 1. Every frame, offset from the grub's own mouth.
    scene.ssf_contact_hold = 'EVERY'
    scene.ssf_partner_bone = ""
    scene.ssf_export_filename = "grub_every"
    result = bpy.ops.scene_forge.export_clip()
    check("export every frame", 'FINISHED' in result)
    path = os.path.join(OUT, "grub_every.gltf")
    track, g = mouth_track(addon, path, times)
    worst = max(length(p) for p in track)
    check("mouth at the origin on every frame", worst < 1e-4, worst)
    plain_path = os.path.join(OUT, "grub_plain.gltf")
    scene.ssf_contact_pivot = False
    scene.ssf_export_filename = "grub_plain"
    bpy.ops.scene_forge.export_clip()
    plain, _g = mouth_track(addon, plain_path, times)
    check("without the pivot the mouth travels in the clip", length([a - b for a, b in zip(plain[-1], plain[0])]) > 0.2)
    scene.ssf_contact_pivot = True

    offset = addon.operators.role_offset(bpy.context, grub_top, grub_rig, "L_Mouth1", 30)
    want = mouth_world - her_top.matrix_world.translation  # she stands unturned at the origin
    check("role offset = the mouth in her frame on the contact frame",
          max(abs(offset["x"] - want.x), abs(offset["y"] - want.y), abs(offset["z"] - want.z)) < 1e-3, (offset, tuple(round(c, 4) for c in want)))
    check("role heading = the grub's turn relative to her", abs(offset["heading"] - 90.0) < 0.01, offset["heading"])
    text = bpy.data.texts.get(addon.operators.OFFSETS_TEXT)
    check("offset written to the text block", text is not None and '"offset"' in text.as_string())

    # Where the actors meet in game terms: the grub's origin at the offset, its mouth at origin
    # + s * clip point (rotated by heading); at any scale that is the offset itself.
    for s in (0.6, 1.0):
        game_mouth = [o + s * p for o, p in zip((offset["x"], offset["y"], offset["z"]), track[-1])]
        check(f"meets at scale {s}", length([a - b for a, b in zip(game_mouth, want)]) < 1e-3)

    # 2. Partner bone: the offset is her bone, not the grub's mouth.
    scene.ssf_partner_bone = "C_Chest"
    offset2 = addon.operators.role_offset(bpy.context, grub_top, grub_rig, "L_Mouth1", 30)
    want2 = chest_world - her_top.matrix_world.translation
    check("partner bone offset = her bone in her frame",
          max(abs(offset2["x"] - want2.x), abs(offset2["y"] - want2.y), abs(offset2["z"] - want2.z)) < 1e-3, offset2)

    # 2b. Partner a marker empty on her (her L_Nipple), and her turned: the offset follows her frame.
    nipple = bpy.data.objects["L_Nipple"]
    scene.ssf_partner = nipple
    nipple_world = addon.operators.at_frame(bpy.context, 30, lambda: nipple.matrix_world.translation.copy())
    offset3 = addon.operators.role_offset(bpy.context, grub_top, grub_rig, "L_Mouth1", 30)
    check("marker empty offset = the empty in her frame",
          max(abs(offset3["x"] - nipple_world.x), abs(offset3["y"] - nipple_world.y), abs(offset3["z"] - nipple_world.z)) < 1e-3, offset3)
    check("her nipple is in front of her and up", offset3["y"] > 0.03 and 1.2 < offset3["z"] < 1.45 and offset3["x"] < 0, offset3)
    her_top.matrix_world = mathutils.Matrix.Rotation(math.radians(30), 4, 'Z') @ her_top.matrix_world
    bpy.context.view_layer.update()
    offset4 = addon.operators.role_offset(bpy.context, grub_top, grub_rig, "L_Mouth1", 30)
    check("her turn does not move her own marker in her frame",
          max(abs(offset4[k] - offset3[k]) for k in ("x", "y", "z")) < 1e-3, offset4)
    check("heading follows her turn", abs(offset4["heading"] - 60.0) < 0.01, offset4["heading"])
    her_top.matrix_world = mathutils.Matrix.Rotation(math.radians(-30), 4, 'Z') @ her_top.matrix_world
    bpy.context.view_layer.update()
    scene.ssf_partner = her_top
    scene.ssf_partner_bone = ""

    # 3. At contact frame: exact on frame 30, earlier frames keep their travel.
    scene.ssf_contact_hold = 'FRAME'
    scene.ssf_export_filename = "grub_frame"
    result = bpy.ops.scene_forge.export_clip()
    check("export at contact frame", 'FINISHED' in result)
    track3, _g = mouth_track(addon, os.path.join(OUT, "grub_frame.gltf"), times)
    check("mouth at the origin on the contact frame", length(track3[-1]) < 1e-4, length(track3[-1]))
    travel_plain = [a - b for a, b in zip(plain[-1], plain[0])]
    travel_frame = [a - b for a, b in zip(track3[-1], track3[0])]
    check("travel keeps its shape", length([a - b for a, b in zip(travel_plain, travel_frame)]) < 1e-4)

    # 4. Bad bone named.
    scene.ssf_contact_bone = "NoSuchBone"
    scene.ssf_export_filename = "grub_bad"
    try:
        result = bpy.ops.scene_forge.export_clip()
        refused = 'CANCELLED' in result
    except RuntimeError as err:  # an ERROR report raises in background mode
        refused = "Contact Bone" in str(err)
    check("missing contact bone refused", refused)

    check("frame put back", scene.frame_current == 1, scene.frame_current)
    addon.unregister()


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)
failed = results.count(False)
print(("CONTACT PASS" if failed == 0 else "CONTACT FAIL") + f": {results.count(True)} passed, {failed} failed")
sys.stdout.flush()
os._exit(0 if failed == 0 else 1)
