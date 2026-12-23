"""Headless Blender test for the fixes from the pre-publication review (2.5.82).

Run:
  blender -b --factory-startup --python tests/blender_review.py
"""
import importlib.util
import os
import sys
import tempfile
import traceback

import bpy

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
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


def cue_names(scene, sf):
    return sorted((m.name, m.frame) for m in scene.timeline_markers if sf.cues.cue_id(m.name))


def main():
    sf = load_addon()
    sf.register()
    scene = bpy.context.scene
    # Blender's own start scene stays: the Cube must not be the Target after an import.
    scene.ssf_selected_race = "Human"
    scene.ssf_selected_subfolder = "Female"
    scene.ssf_selected_model = "SFF Body.gltf"
    before = set(bpy.data.objects)
    bpy.ops.scene_forge.import_model()
    new = [o for o in bpy.data.objects if o not in before]
    top = [o for o in new if o.parent is None][0]
    rig = [o for o in new if o.type == 'ARMATURE'][0]
    check("the imported model is the Target", scene.ssf_export_target == top.name, scene.ssf_export_target)

    bone = rig.pose.bones["C_Spine"]
    bone.rotation_mode = 'XYZ'
    for frame, x in ((10, 0.0), (58, 0.4)):
        bone.rotation_euler = (x, 0.0, 0.0)
        bone.keyframe_insert("rotation_euler", frame=frame)
    first = rig.animation_data.action
    first.name = "hug_1_loop_f"
    first.use_fake_user = False

    # Cues stay with an animation renamed by hand.
    sf.cues_bl.sync_markers(scene)
    scene.ssf_cue_beat = 'SEED'
    scene.ssf_cue_value = "0.5"
    scene.frame_set(34)
    bpy.ops.scene_forge.cue_add()
    scene.frame_set(50)
    bpy.ops.scene_forge.cue_add()
    sf.cues_bl.sync_markers(scene)
    placed = cue_names(scene, sf)
    check("two cues placed", len(placed) == 2, placed)
    first.name = "embrace_1_loop_f"
    changed = sf.cues_bl.sync_markers(scene)
    check("a rename by hand keeps the cues on the timeline", cue_names(scene, sf) == placed and not changed, cue_names(scene, sf))
    check("the owner follows the new name", scene.get(sf.cues_bl.OWNER_KEY) == "embrace_1_loop_f", scene.get(sf.cues_bl.OWNER_KEY))

    # Renamed, then another animation shown: the cues go to the renamed one and come back with it.
    first.name = "hold_1_loop_f"
    second = bpy.data.actions.new("other_1_loop_f")
    fc = second.fcurves.new('pose.bones["C_Spine"].rotation_euler', index=0)
    fc.keyframe_points.insert(1, 0.0)
    fc.keyframe_points.insert(20, 0.2)
    rig.animation_data.action = second
    sf.cues_bl.sync_markers(scene)
    check("the other animation shows no cues", cue_names(scene, sf) == [], cue_names(scene, sf))
    check("the renamed animation kept its cues", len(sf.cues_bl._kept(first)) == 2, sf.cues_bl._kept(first))
    rig.animation_data.action = first
    sf.cues_bl.sync_markers(scene)
    check("they are back when it is shown again", cue_names(scene, sf) == placed, cue_names(scene, sf))

    # A pack clip put on the rig does not drop the hand-keyed animation it replaces.
    first.use_fake_user = False
    sf.packimport_bl.show_action(bpy.context, rig, second)
    check("the animation a brought-in clip replaces is kept", first.use_fake_user)

    # Start, Loop, End: the animation switched away from is kept even when it is not of the set.
    stray = bpy.data.actions.new("my stray keys")
    fc = stray.fcurves.new('pose.bones["C_Spine"].rotation_euler', index=0)
    fc.keyframe_points.insert(1, 0.0)
    rig.animation_data.action = stray
    try:
        scene.ssf_export_target = top.name
        scene.ssf_set_name, scene.ssf_set_number = "other", 1
        sf.sets_bl.show_part(bpy.context, "loop")
        check("a stray animation is kept when a set's part is shown", stray.use_fake_user and rig.animation_data.action == second,
              rig.animation_data.action.name)
    except Exception as err:   # noqa: BLE001
        check("a stray animation is kept when a set's part is shown", False, repr(err))

    # The Set source folder no longer points at the author's machine.
    check("the default source folder is beside the file or in Documents",
          "Dev\\Starfield" not in sf.sets_bl.default_sources(), sf.sets_bl.default_sources())

    # The Target stays the actor he picked when other objects are deleted or added.
    scene.ssf_export_target = "Light"
    bpy.context.view_layer.update()
    extra = bpy.data.objects.new("Aaa", None)
    scene.collection.objects.link(extra)
    bpy.context.view_layer.update()
    sf.utils.hold_target(scene)
    check("the Target holds when an object is added", scene.ssf_export_target == "Light", scene.ssf_export_target)
    bpy.data.objects.remove(bpy.data.objects["Cube"], do_unlink=True)
    bpy.data.objects.remove(extra, do_unlink=True)
    bpy.context.view_layer.update()
    sf.utils.hold_target(scene)
    check("the Target holds when objects before it are deleted", scene.ssf_export_target == "Light", scene.ssf_export_target)
    bpy.data.objects["Light"].name = "Lamp"
    sf.utils.hold_target(scene)
    check("the Target follows a rename", scene.ssf_export_target == "Lamp", scene.ssf_export_target)
    scene.ssf_export_target = top.name
    check("picking another Target is kept", scene.ssf_target_ref == top)

    # Export leaves the mode and the selection as they were.
    out_dir = tempfile.mkdtemp(prefix="ssf_review_out_")
    rig.animation_data.action = first
    for o in bpy.context.view_layer.objects:
        o.select_set(o is rig)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode='POSE')
    try:
        path, _note = sf.operators.write_clip(bpy.context, top, out_dir, "review_1_loop_f")
        check("the clip is written", os.path.isfile(path), path)
    except Exception as err:   # noqa: BLE001
        check("the clip is written", False, repr(err))
    check("Pose mode on the rig is back after the export",
          bpy.context.view_layer.objects.active == rig and rig.mode == 'POSE' and rig.select_get(),
          (bpy.context.view_layer.objects.active.name, rig.mode))
    bpy.ops.object.mode_set(mode='OBJECT')

    # Pick Pack takes only a pack file.
    tmp = tempfile.mkdtemp(prefix="ssf_review_")
    side = os.path.join(tmp, "mine.sceneforge.json")
    open(side, "w").write("{}")
    was = scene.ssf_scene.pack_path
    res = bpy.ops.scene_forge.pick_path(kind='pack', filepath=side)
    if True:
        check("Pick Pack refuses a file that is not .osf.json", res == {'CANCELLED'} and scene.ssf_scene.pack_path == was, res)


try:
    main()
except Exception:   # noqa: BLE001
    traceback.print_exc()
    results.append(False)
print(f"RESULT {sum(results)} of {len(results)} passed")
