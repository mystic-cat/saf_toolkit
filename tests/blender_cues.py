"""Headless Blender test for cues from timeline markers.

Run:
  blender -b --factory-startup --python tests/blender_cues.py -- <out dir>

The SFF Body template gets a short action (frames 10 to 58 at 24 fps). Cues are placed with
the panel's operators, the clip is exported, and the cue list must be timed on the written
clip's own first and last key, with the lead and its clamp applied.
"""
import importlib.util
import json
import os
import sys
import traceback

import bpy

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


def main():
    addon = load_addon()
    addon.register()
    scene = bpy.context.scene
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    scene.render.fps = 24
    scene.frame_start, scene.frame_end = 1, 250

    scene.ssf_selected_race = "Human"
    scene.ssf_selected_subfolder = "Female"
    scene.ssf_selected_model = "SFF Body.gltf"
    before = set(bpy.data.objects)
    bpy.ops.scene_forge.import_model()
    new = [o for o in bpy.data.objects if o not in before]
    top = [o for o in new if o.parent is None][0]
    rig = [o for o in new if o.type == 'ARMATURE'][0]
    bone = rig.pose.bones["C_Spine"]
    bone.rotation_mode = 'XYZ'
    for frame, x in ((10, 0.0), (58, 0.4)):
        bone.rotation_euler = (x, 0.0, 0.0)
        bone.keyframe_insert("rotation_euler", frame=frame)
    check("action runs 10 to 58", tuple(rig.animation_data.action.frame_range) == (10.0, 58.0),
          tuple(rig.animation_data.action.frame_range))

    scene.ssf_export_target = top.name
    scene.ssf_custom_export_path = OUT
    scene.timeline_markers.new("F_20", frame=20)   # not a cue: left alone

    # Place cues with the panel's operators.
    scene.ssf_cue_beat = 'SEED'
    scene.ssf_cue_value = "0.5"
    scene.frame_set(34)
    bpy.ops.scene_forge.cue_add()
    scene.frame_set(50)
    bpy.ops.scene_forge.cue_add()
    scene.ssf_cue_beat = 'OTHER'
    scene.ssf_cue_other = "sif.born=1"
    scene.frame_set(12)
    bpy.ops.scene_forge.cue_add()
    scene.ssf_cue_beat = 'LATCH'
    scene.ssf_cue_value = ""
    scene.frame_set(40)
    bpy.ops.scene_forge.cue_add()
    names = sorted((m.frame, m.name) for m in scene.timeline_markers)
    check("markers named from the picker", names == [(12, "sif.born=1"), (20, "F_20"), (34, "sif.seed=0.5"),
                                                     (40, "sif.latch"), (50, "sif.seed=0.5")], names)

    found = addon.cues_bl.cue_markers(scene)
    check("panel lists the four cues in frame order", [m.frame for _i, m, _c in found] == [12, 34, 40, 50])

    # Move, give a value, delete, jump.
    latch = [i for i, m, c in found if c == "sif.latch"][0]
    scene.frame_set(42)
    bpy.ops.scene_forge.cue_move_here(index=latch)
    scene.ssf_cue_value = "1"
    bpy.ops.scene_forge.cue_set_value(index=latch)
    check("move and value", (scene.timeline_markers[latch].frame, scene.timeline_markers[latch].name) == (42, "sif.latch=1"))
    bpy.ops.scene_forge.cue_set_value(index=latch, value="0.25")
    props = bpy.ops.scene_forge.cue_set_value.get_rna_type().properties
    check("a cue's own value, typed in its box (2.5.32): the box and the redo panel show Value, not index",
          scene.timeline_markers[latch].name == "sif.latch=0.25" and not props["value"].is_hidden
          and props["index"].is_hidden, scene.timeline_markers[latch].name)
    other = scene.timeline_markers.new("cue:my.event", frame=30)
    index = list(scene.timeline_markers).index(other)
    refused = 'CANCELLED' in bpy.ops.scene_forge.cue_set_value(index=index)
    check("a non-SIF cue keeps its id", refused and scene.timeline_markers[index].name == "cue:my.event")
    scene.timeline_markers.remove(scene.timeline_markers[index])
    bpy.ops.scene_forge.cue_jump(index=latch)
    check("jump to cue", scene.frame_current == 42, scene.frame_current)
    bpy.ops.scene_forge.cue_delete(index=latch)
    check("delete", not any(m.name.startswith("sif.latch") for m in scene.timeline_markers))
    scene.ssf_cue_value = "nope"
    scene.ssf_cue_beat = 'SEED'
    check("bad value refused", 'CANCELLED' in bpy.ops.scene_forge.cue_add())
    scene.frame_set(1)

    # The panel draws (a stand-in layout checks every property and operator it names).
    seen = []

    class Layout:
        def __getattr__(self, name):
            def call(*args, **kw):
                if name == "prop":
                    assert hasattr(args[0], args[1]), args[1]
                if name == "operator":
                    group, op = args[0].split(".")
                    assert hasattr(getattr(bpy.ops, group), op), args[0]
                    seen.append(("text", kw.get("text")))
                seen.append((name, args[1] if name == "prop" else args[0] if args else kw.get("text")))
                return Layout()
            return call

    class Panel:
        layout = Layout()
    addon.cues_bl.SSF_PT_Cues.draw(Panel(), bpy.context)
    labels = [a for n, a in seen if n == "text"]
    check("panel draws, rows show the at", any("sif.seed=0.5  at" in (a or "") for a in labels), labels)

    # A marker outside the clip is reported, not written.
    scene.timeline_markers.new("sif.bite", frame=200)

    # Export with a lead of 0.5 s.
    scene.ssf_cue_lead = 0.5
    scene.ssf_clip_naming = 'OWN'
    scene.ssf_export_filename = "cue_clip"
    result = bpy.ops.scene_forge.export_clip()
    check("export", 'FINISHED' in result)
    path = os.path.join(OUT, "cue_clip.gltf")
    with open(path, encoding="utf-8") as fh:
        first, last = addon.contact.time_range(json.load(fh))
    check("Blender writes frame / fps", abs(first - 10 / 24) < 1e-5 and abs(last - 58 / 24) < 1e-5, (first, last))

    lane = json.loads(scene[addon.cues_bl.LAST_KEY])["cue_clip.gltf"]

    def want(frame):
        t = max(first, first + (frame - 10) / 24 - 0.5)
        return round(t / last, 4)
    expect = [{"at": want(12), "id": "sif.born=1"}, {"at": want(34), "id": "sif.seed=0.5"},
              {"at": want(50), "id": "sif.seed=0.5"}]
    check("cue list timed on the clip, lead applied", lane == expect, (lane, expect))
    check("lead clamped at the clip start", lane[0]["at"] == round(first / last, 4), lane[0])
    text = bpy.data.texts[addon.cues_bl.TEXT_NAME].as_string()
    check("text says what was written", "cue_clip.gltf: 3 cue(s), lead 0.5 s" in text and "Scene line:" in text
          and "lead clamped" in text, text)
    check("outside marker reported", "NOT WRITTEN: marker 'sif.bite' on frame 200" in text)

    # Turned off: nothing recorded for the next clip.
    scene.ssf_cues_on_export = False
    scene.ssf_clip_naming = 'OWN'
    scene.ssf_export_filename = "cue_off"
    bpy.ops.scene_forge.export_clip()
    check("off writes no cues", "cue_off.gltf" not in json.loads(scene[addon.cues_bl.LAST_KEY]))

    # 2.5.6: every-loop cues, and the beats SIF 2.3.4 adds.
    scene.ssf_cues_on_export = True
    scene.ssf_cue_lead = 0.0
    for m in list(scene.timeline_markers):
        scene.timeline_markers.remove(m)
    beats = [i[0] for i in addon.cues_bl.beat_items(None, bpy.context)]
    check("picker offers seed_gut and born", "SEED_GUT" in beats and "BORN" in beats, beats)
    scene.ssf_cue_beat = 'SUCKLE'
    scene.ssf_cue_value = ""
    scene.ssf_cue_every_loop = True
    scene.frame_set(20)
    bpy.ops.scene_forge.cue_add()
    scene.ssf_cue_beat = 'SEED_GUT'
    scene.ssf_cue_value = "0.25"
    scene.ssf_cue_every_loop = False
    scene.frame_set(30)
    bpy.ops.scene_forge.cue_add()
    names = sorted((m.frame, m.name) for m in scene.timeline_markers)
    check("every-loop marker named", names == [(20, "sif.suckle @loop"), (30, "sif.seed_gut=0.25")], names)
    gut = [i for i, m, c in addon.cues_bl.cue_markers(scene) if c == "sif.seed_gut=0.25"][0]
    bpy.ops.scene_forge.cue_toggle_loop(index=gut)
    scene.ssf_cue_value = "0.5"
    bpy.ops.scene_forge.cue_set_value(index=gut)
    check("toggle on, a new value keeps it", scene.timeline_markers[gut].name == "sif.seed_gut=0.5 @loop",
          scene.timeline_markers[gut].name)
    bpy.ops.scene_forge.cue_toggle_loop(index=gut)
    check("toggle off", scene.timeline_markers[gut].name == "sif.seed_gut=0.5")
    seen.clear()
    addon.cues_bl.SSF_PT_Cues.draw(Panel(), bpy.context)
    check("panel draws the toggle", any(a == "scene_forge.cue_toggle_loop" for n, a in seen if n == "operator"))
    scene.ssf_clip_naming = 'OWN'
    scene.ssf_export_filename = "cue_loop"
    bpy.ops.scene_forge.export_clip()
    lane = json.loads(scene[addon.cues_bl.LAST_KEY])["cue_loop.gltf"]
    check("export writes repeat only on the every-loop cue",
          [sorted(c.keys()) for c in lane] == [["at", "id", "repeat"], ["at", "id"]]
          and lane[0]["repeat"] == "loop" and lane[0]["id"] == "sif.suckle", lane)

    addon.unregister()
    check("unregistered", not hasattr(bpy.types.Scene, "ssf_cue_lead"))


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)
failed = results.count(False)
print(("CUES PASS" if failed == 0 else "CUES FAIL") + f": {results.count(True)} passed, {failed} failed")
sys.stdout.flush()
os._exit(0 if failed == 0 else 1)
