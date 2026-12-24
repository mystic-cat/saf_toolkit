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
    # 2.5.84: the Target list holds only actors (an object with a rig).
    listed = [i[0] for i in sf.utils.get_scene_root_objects(scene, bpy.context)]
    check("Cube, Light and Camera are not in the Target list", listed == [top.name], listed)
    # Two more actors: the Target must stay the same actor when one before it in the list goes.
    more = []
    for _ in range(2):
        had = set(bpy.data.objects)
        bpy.ops.scene_forge.import_model()
        more.append([o for o in bpy.data.objects if o not in had and o.parent is None][0])
    listed = [i[0] for i in sf.utils.get_scene_root_objects(scene, bpy.context)]
    goes, stays = sorted(more, key=lambda o: listed.index(o.name))
    scene.ssf_export_target = stays.name
    stays_name = stays.name
    for o in [goes] + list(goes.children_recursive):
        bpy.data.objects.remove(o, do_unlink=True)
    bpy.context.view_layer.update()
    sf.utils.hold_target(scene)
    check("the Target holds when an actor before it is deleted", scene.ssf_export_target == stays_name, scene.ssf_export_target)
    stays.name = "Renamed Actor"
    sf.utils.hold_target(scene)
    check("the Target follows a rename", scene.ssf_export_target == "Renamed Actor", scene.ssf_export_target)

    # 2.5.84: the cues of another actor's animation are named, not lost from sight.
    other_rig = sf.utils.find_armature_in_hierarchy(stays)
    other_act = bpy.data.actions.new("hug_1_loop_f2")
    other_rig.animation_data_create()
    other_rig.animation_data.action = other_act
    import json as _json
    other_act[sf.cues_bl.KEPT_KEY] = _json.dumps([["ssf.cue.x", 12], ["ssf.cue.y", 30]])
    scene.ssf_export_target = top.name
    check("picking another Target is kept", scene.ssf_target_ref == top)
    got = sf.cues_bl.cues_elsewhere(scene)
    check("the Cues panel can say where the other cues are", got == [(sf.utils.actor_label(stays), 2)], got)
    for o in [stays] + list(stays.children_recursive):
        bpy.data.objects.remove(o, do_unlink=True)
    bpy.data.actions.remove(other_act)
    bpy.context.view_layer.update()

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
    # 2.5.84: a clip this file wrote is known; one it did not write is asked about.
    foreign = os.path.join(out_dir, "someone_elses_1_loop_f.gltf")
    open(foreign, "w").write("{}")
    check("a clip written from this file is known as ours", sf.utils.made_here(path) and sf.utils.not_ours([path]) == [])
    check("a clip this file did not write is asked about", sf.utils.not_ours([path, foreign]) == [foreign])
    check("Pose mode on the rig is back after the export",
          bpy.context.view_layer.objects.active == rig and rig.mode == 'POSE' and rig.select_get(),
          (bpy.context.view_layer.objects.active.name, rig.mode))
    bpy.ops.object.mode_set(mode='OBJECT')

    # 2.5.84, the rulings on the review list.
    scene.ssf_set_name = "hug"
    scene.ssf_set_name = "week_end"
    check("a Set name holding a rule word is refused and the old name stays",
          scene.ssf_set_name == "hug" and "'end'" in scene.get("ssf_set_refused", ""), scene.ssf_set_name)
    scene.ssf_set_name = "weekend"
    check("a good Set name is taken and the note goes", scene.ssf_set_name == "weekend" and not scene.get("ssf_set_refused"))
    scene.ssf_set_name = "hug"

    sd = scene.ssf_scene
    sd.pack_path = ""
    check("a blank Pack File is no pack", sf.scene_bl.pack_path(sd) == "")
    bpy.ops.scene_forge.scene_new()
    bpy.ops.scene_forge.role_add()
    check("a second role starts as Human, named human2",
          [(x.name, x.race_pick) for x in sd.roles] == [("human", "HUMAN"), ("human2", "HUMAN")],
          [(x.name, x.race_pick) for x in sd.roles])
    sd.roles[1].race_pick = 'XENOGRUB'
    check("picking a creature race renames it xeno", sd.roles[1].name == "xeno", sd.roles[1].name)
    sd.roles[1].name = "the_pet"
    sd.roles[1].race_pick = 'HEATLEECH'
    check("a role name typed by hand is never touched", sd.roles[1].name == "the_pet", sd.roles[1].name)
    bpy.ops.scene_forge.scene_new()
    check("a new scene has nothing unwritten", not sf.scene_bl.unwritten(sd))
    sd.scene_name = "Changed"
    check("an edit shows as unwritten", sf.scene_bl.unwritten(sd))
    sd.scene_name = ""
    check("putting it back shows as written", not sf.scene_bl.unwritten(sd))

    gp = sf.gamepose_bl
    check("a take from before 2.5.84 is not called edited", not gp.take_edited(first))
    first[gp.TAKE_PRINT] = str(gp._print_of(first))
    check("a take as the tool wrote it is not edited", not gp.take_edited(first))
    first.fcurves[0].keyframe_points[0].co[1] += 0.25
    check("a key moved by hand shows the take as edited", gp.take_edited(first))
    del first[gp.TAKE_PRINT]

    short = sf.utils.long_report(["one", "two"])
    check("a short report is given whole", short == "one; two", short)
    long_lines = [f"line {i} " + "x" * 60 for i in range(12)]
    msg = sf.utils.long_report(long_lines, "Test")
    block = bpy.data.texts.get(sf.utils.REPORT_TEXT)
    check("a long report goes to a text block, whole",
          len(msg) <= 400 and sf.utils.REPORT_TEXT in msg and block is not None
          and all(x in block.as_string() for x in long_lines), len(msg))
    check("Switch Rig works on the Target", sf.operators.SSF_OT_SwitchRigToVco.subject(bpy.context) == top)

    # 2.5.85: the question boxes. Blender without a window never runs an operator's invoke, so the
    # boxes cannot be clicked here; what each box decides on is checked instead.
    scene.ssf_export_target = top.name
    rig.animation_data.action = first
    scene.ssf_custom_export_path = out_dir
    scene.ssf_clip_naming = 'OWN'
    scene.ssf_export_filename = "someone_elses_1_loop_f"
    planned = sf.operators.SSF_OT_ExportClip.planned_paths(None, bpy.context)
    check("Export OSF Clip would ask about a clip this file did not write",
          planned == [foreign] and sf.utils.not_ours(planned) == [foreign], planned)
    scene.ssf_export_filename = "review_1_loop_f"
    planned = sf.operators.SSF_OT_ExportClip.planned_paths(None, bpy.context)
    check("Export OSF Clip would not ask about a clip this file wrote",
          planned == [path] and sf.utils.not_ours(planned) == [], planned)
    scene.ssf_clip_naming = 'SET'
    named = sf.clipsets.parse(first.name)
    scene.ssf_set_name = named.set
    scene.ssf_set_number = named.number
    planned = sf.sets_bl.SSF_OT_SaveExportSet.planned_paths(None, bpy.context)
    check("Save/Export Set knows the clips it would write",
          [os.path.basename(x) for x in planned] == [f"{named.set}_{named.number}_loop_f.gltf"], (first.name, planned))
    open(planned[0], "w").write("{}") if planned else None
    check("Save/Export Set would ask about one this file did not write", sf.utils.not_ours(planned) == planned and planned)

    # 2.5.85: a VCO import that fails halfway takes out what it made.
    vi = sf.vco_import
    real = vi._import_vco_body

    def half(*_a, **_k):
        bpy.context.scene.collection.objects.link(bpy.data.objects.new("HalfMade", None))
        raise RuntimeError("bridge stopped")
    vi._import_vco_body = half
    count = len(bpy.data.objects)
    try:
        vi.import_vco_body(bpy.context, "VCO_FEMALE")
        said = ""
    except vi.ImportProblem as err:
        said = str(err)
    finally:
        vi._import_vco_body = real
    check("a VCO import that fails halfway leaves nothing behind",
          "bridge stopped" in said and len(bpy.data.objects) == count and "HalfMade" not in bpy.data.objects, said)

    # 2.5.85: a hidden rig is named instead of a clip written without it.
    rig.hide_set(True)
    try:
        sf.operators.write_clip(bpy.context, top, out_dir, "hidden_1_loop_f")
        said = ""
    except sf.operators.ClipNotReady as err:
        said = str(err)
    check("a hidden rig is refused with its name", "hidden" in said and rig.name in said
          and not os.path.isfile(os.path.join(out_dir, "hidden_1_loop_f.gltf")), said)
    rig.hide_set(False)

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
