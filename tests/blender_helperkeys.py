"""Headless Blender 3.6 test (2.5.72): hidden IK helper keys never stretch a part, and SF Export's
Start / Loop / End switch the animation like SF Model's buttons.
His case (12-21, female_idles.blend): belly_hold_crouch_1_start's keys ended at 30, but the hidden
SSF_IK_chain_* / SSF_IK_on_* bones had keys at 60, so the part switch set the timeline to 60.
Needs VCO and Starfield Geometry Bridge (as blender_ikset.py); LOCALAPPDATA at a scratch folder:
  blender.exe -b --factory-startup --python tests/blender_helperkeys.py
Checks:
- the fault rebuilt: helper keys at 60 make the Start 60 long, and (old behaviour, trim off) its
  clip is written 60 frames long;
- the part switch trims them: timeline 1 to 30, says so, frames 1 to 30 look exactly as before;
- Export Clip trims them too: the clip is 30 frames, matching the viewport;
- SF Export draws Start / Loop / End as the switch buttons; pressing Loop there puts the Loop on
  the rig, sets the timeline, the file name's part and its cue markers; Start again brings the
  Start's cue back;
- a hand-set range (Manual Frame Range) is left alone.
Prints PASS/FAIL per check, exits 1 on any failure.
"""
import os
import shutil
import sys
import tempfile
import traceback

import addon_utils
import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import blender_ikset as base  # noqa: E402  (its own run is behind __main__)
import blender_layout as lay  # noqa: E402

check, results = base.check, base.results


def clip_frames(path, names):
    return base.clip_world(path, names)[0]


def main():
    scratch = os.environ.get("LOCALAPPDATA", "")
    if "Temp" not in scratch and "tmp" not in scratch.lower():
        print("SKIP: LOCALAPPDATA must point at a scratch folder")
        return
    sys.path.append(os.path.join(os.environ["APPDATA"], "Blender Foundation", "Blender", "3.6", "scripts", "addons"))
    sys.path.insert(0, base.REPO)
    addon = base.load_addon()
    addon.register()
    ik, sets = addon.ikrig, addon.sets_bl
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
    ctx, scene = bpy.context, bpy.context.scene
    scene.render.fps = 30
    scene.ssf_selected_race, scene.ssf_selected_subfolder, scene.ssf_selected_model = "Human", "Female", "vco:VCO_F"
    before = set(bpy.data.objects)
    bpy.ops.scene_forge.import_model()
    top = next(o for o in bpy.data.objects if o not in before and o.parent is None)
    arm = addon.utils.find_armature_in_hierarchy(top)
    scene.ssf_export_target = top.name
    ctx.view_layer.objects.active = arm
    X, Y = Vector((1, 0, 0)), Vector((0, 1, 0))
    crouch = {"COM": 0.2, "R_Thigh": (X, -70), "R_Calf": (X, 110), "L_Thigh": (X, -70), "L_Calf": (X, 110),
              "R_Biceps": (Y, 30)}
    start = base.make_action(arm, "belly_hold_crouch_1_start", {1: {}, 30: crouch})
    loop = base.make_action(arm, "belly_hold_crouch_1_loop", {1: crouch, 60: crouch})
    names = base.game_names(arm)
    arm.animation_data.action = start
    scene.frame_set(1)
    check("IK on", bpy.ops.scene_forge.ik_add() == {'FINISHED'} and ik.has_controls(arm))
    bpy.ops.object.mode_set(mode='OBJECT')
    scene.ssf_set_name, scene.ssf_set_number = "belly_hold_crouch", 1
    bpy.ops.scene_forge.show_part(part='start')

    # The fault: the helpers keyed at 60 on the Start (the Loop's length), nothing else.
    helpers = [b.name for b in arm.data.bones if ik.is_helper(b.name)]
    scene.frame_set(60)
    for n in helpers:
        p = arm.pose.bones[n]
        p.keyframe_insert("location", frame=60, group=n)
        if p.rotation_mode == 'QUATERNION':
            p.keyframe_insert("rotation_quaternion", frame=60, group=n)
    scene.frame_set(1)
    print("NOTE helpers keyed:", len(helpers), sorted({n.split("_", 3)[-1] for n in helpers})[:8])
    check("rebuilt: the Start is 60 long, its seen keys end at 30",
          round(start.frame_range[1]) == 60 and round(ik.seen_range(start)[1]) == 30,
          (tuple(start.frame_range), ik.seen_range(start)))
    view = base.sample(scene, arm, start, range(1, 31), names)

    tmp = tempfile.mkdtemp(prefix="ssf_helperkeys_")
    scene.ssf_custom_export_path = tmp
    try:
        # Old behaviour (trim off) on a copy: proves the stray keys reach the clip's length.
        keep = ik.trim_helpers
        saved = start.copy()
        ik.trim_helpers = lambda _a: 0
        scene.ssf_clip_naming = 'OWN'
        scene.ssf_export_filename = "old_way"
        r = bpy.ops.scene_forge.export_clip()
        ik.trim_helpers = keep
        old = clip_frames(os.path.join(tmp, "old_way.gltf"), names)
        check("without the trim the clip is written 60 frames long (the stray keys do reach the clip)",
              r == {'FINISHED'} and max(old) - min(old) + 1 == 60, (r, min(old), max(old)))
        arm.animation_data.action = start
        start_was = saved   # the Start as it was, for the export case below

        # The part switch: Loop then Start.
        bpy.ops.scene_forge.show_part(part='loop')
        check("Loop shows 1 to 60", (scene.frame_start, scene.frame_end) == (1, 60))
        r = bpy.ops.scene_forge.show_part(part='start')
        check("Start again: timeline 1 to 30 (was 60)", r == {'FINISHED'} and
              (scene.frame_start, scene.frame_end) == (1, 30), (scene.frame_start, scene.frame_end))
        check("the trim is said", any(start.name == a and n > 0 for a, n in sets.TRIMMED), sets.TRIMMED)
        check("no helper key left past 30", round(start.frame_range[1]) == 30, tuple(start.frame_range))
        after = base.sample(scene, arm, start, range(1, 31), names)
        gap = base.worst_gap(after, view) * 1000
        check("frames 1 to 30 look exactly as before the trim", gap < 0.01, f"{gap:.4f} mm")

        # Export Clip on the untrimmed copy: trims and writes 30 frames.
        start_was.name = "belly_hold_crouch_9_start"
        arm.animation_data.action = start_was
        check("the copy still has the stray keys", round(start_was.frame_range[1]) == 60)
        scene.ssf_export_filename = "new_way"
        r = bpy.ops.scene_forge.export_clip()
        new = clip_frames(os.path.join(tmp, "new_way.gltf"), names)
        check("Export Clip trims them: 30 frames", r == {'FINISHED'} and max(new) - min(new) + 1 == 30,
              (r, min(new), max(new)))
        clip_gap = base.aligned(new, base.sample(scene, arm, start_was, range(1, 31), names)) * 1000
        check("the clip matches the viewport", clip_gap < 0.05, f"{clip_gap:.4f} mm")
        arm.animation_data.action = start
        scene.ssf_clip_naming = 'SET'

        # SF Export's part buttons.
        export = lay.draw(addon.ui.SSF_PT_Export, ctx)
        check("SF Export draws three part switch buttons and Whole",
              export["ops"].count("scene_forge.show_part") == 3 and "ssf_set_part" in export["props"],
              export["ops"])
        scene.frame_set(10)
        scene.timeline_markers.new("cue:sif.test", frame=10)
        bpy.ops.scene_forge.show_part(part='loop')
        stem, _p = sets.export_stem(ctx, top)
        check("Loop from SF Export: the Loop on the rig, timeline, file name and no Start cue",
              arm.animation_data.action == loop and (scene.frame_start, scene.frame_end) == (1, 60)
              and scene.ssf_set_part == 'LOOP' and "_loop_" in stem
              and not any(m.name == "cue:sif.test" for m in scene.timeline_markers), stem)
        bpy.ops.scene_forge.show_part(part='start')
        check("Start again: its cue is back", any(m.name == "cue:sif.test" and m.frame == 10
                                                 for m in scene.timeline_markers))
        scene.ssf_set_part = 'END'
        labels = lay.draw(addon.ui.SSF_PT_Export, ctx)["labels"]
        check("Part changed without switching: SF Export says what is on screen",
              any("On screen: the Start" in t for t in labels), labels)
        scene.ssf_set_part = 'START'

        # A hand-set range is his.
        manual = base.make_action(arm, "manual_1_start", {1: {}, 20: crouch})
        manual.use_frame_range, manual.frame_start, manual.frame_end = True, 1, 15
        manual.fcurves.new('pose.bones["SSF_IK_on_R_Biceps"].location', index=0).keyframe_points.insert(40, 0.0)
        check("a Manual Frame Range is left alone", ik.trim_helpers(manual) == 0
              and ik.seen_range(manual) == (1, 15))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)
passed = sum(results)
print(f"HELPERKEYS {'PASS' if results and all(results) else 'FAIL'}: {passed} passed, {len(results) - passed} failed")
sys.stdout.flush()
os._exit(0 if results and all(results) else 1)
