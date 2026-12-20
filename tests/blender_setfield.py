"""Headless Blender 3.6 test: Set and Number on SF Model > Animation are SF Export's fields (2.5.71).
Run: blender.exe -b --factory-startup --python tests/blender_setfield.py
(LOCALAPPDATA pointed at a scratch folder.) Prints PASS/FAIL per check, exits 1 on any failure."""
import os
import sys
import traceback

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import blender_layout as base  # noqa: E402  (its own run is behind __main__)

check, draw = base.check, base.draw


def main():
    addon = base.load_addon()
    addon.register()
    ctx, scene, sets = bpy.context, bpy.context.scene, addon.sets_bl
    fields = {"ssf_set_name", "ssf_set_number"}
    buttons = {"scene_forge.fill_set_from_animation", "scene_forge.next_set_number"}
    model, export = draw(addon.ui.SSF_PT_Panel, ctx), draw(addon.ui.SSF_PT_Export, ctx)
    for name, log in (("SF Model", model), ("SF Export", export)):
        check(f"{name} draws Set, Number and their buttons once",
              all(log["props"].count(f) == 1 for f in fields) and all(log["ops"].count(b) == 1 for b in buttons))
    scene.ssf_clip_naming = 'OWN'
    check("SF Model keeps them with Own file name on SF Export",
          fields <= set(draw(addon.ui.SSF_PT_Panel, ctx)["props"]))
    scene.ssf_clip_naming = 'SET'

    arm = bpy.data.armatures.new("rig")
    rig = bpy.data.objects.new("rig", arm)
    top = bpy.data.objects.new("actor", None)
    for o in (top, rig):
        scene.collection.objects.link(o)
    rig.parent = top
    ctx.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode='EDIT')
    arm.edit_bones.new("COM").tail = (0, 0, 1)
    bpy.ops.object.mode_set(mode='OBJECT')
    rig.animation_data_create()
    acts = {}
    for stem in ("walk_1", "walk_2", "sit_1"):
        for part in ("start", "loop", "end"):
            a = bpy.data.actions.new(f"{stem}_{part}")
            for f in (1, 20):
                a.fcurves.find('pose.bones["COM"].location', index=0) or \
                    a.fcurves.new('pose.bones["COM"].location', index=0)
                a.fcurves[0].keyframe_points.insert(f, f / 20)
            acts[a.name] = a
    scene.ssf_export_target = top.name
    rig.animation_data.action = acts["walk_2_loop"]
    show = bpy.ops.scene_forge.show_part

    scene.ssf_set_name, scene.ssf_set_number = "sit", 1
    note = [t for t in draw(addon.ui.SSF_PT_Panel, ctx)["labels"] if "walk_2" in t]
    check("another set on screen: said so", sets.other_set_shown(scene) == "walk_2" and note, note)
    r = bpy.ops.scene_forge.fill_set_from_animation()
    check("the button takes set and number from the animation on screen",
          r == {'FINISHED'} and (scene.ssf_set_name, scene.ssf_set_number) == ("walk", 2)
          and not sets.other_set_shown(scene))
    seen = []
    for part in ("start", "loop", "end"):
        show(part=part)
        seen.append(rig.animation_data.action.name)
    check("Start, Loop and End then cycle that set", seen == ["walk_2_start", "walk_2_loop", "walk_2_end"], seen)
    scene.ssf_set_number = 1
    show(part='loop')
    check("changing Number moves the buttons to that set", rig.animation_data.action.name == "walk_1_loop")
    scene.ssf_set_name = ""
    labels = draw(addon.ui.SSF_PT_Panel, ctx)["labels"]
    check("Set blank: the set taken from the animation is named", "Set: walk_1" in labels)


try:
    main()
except Exception:
    traceback.print_exc()
    check("ran to the end", False)
base.finish()
