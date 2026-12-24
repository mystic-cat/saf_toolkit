"""The three question boxes, clicked in a real Blender window with made-up key presses (2.5.85).

Blender without a window never runs an operator's invoke, so tests/blender_review.py cannot open the
boxes. This one needs a window and Blender's own event test switch:

  blender --factory-startup --enable-event-simulate --python tests/window_questions.py -- <result file>

A Blender window opens, the boxes come and go by themselves, and Blender closes. Esc is Cancel, Enter is OK.
"""
import importlib.util
import os
import sys
import tempfile
import traceback

import bpy

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else os.path.join(tempfile.gettempdir(), "ssf_window_questions.txt")
STEP = 0.7
lines = []
S = {}


def check(name, ok, detail=""):
    lines.append(("PASS " if ok else "FAIL ") + name + ((": " + str(detail)) if detail != "" else ""))
    print(lines[-1])


def load_addon():
    spec = importlib.util.spec_from_file_location("scene_forge", os.path.join(REPO, "__init__.py"),
                                                  submodule_search_locations=[REPO])
    mod = importlib.util.module_from_spec(spec)
    sys.modules["scene_forge"] = mod
    spec.loader.exec_module(mod)
    return mod


def main_window():
    return bpy.context.window_manager.windows[0]


def view3d(win):
    area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')
    return area, next(r for r in area.regions if r.type == 'WINDOW')


def over():
    win = main_window()
    area, region = view3d(win)
    return bpy.context.temp_override(window=win, area=area, region=region)


def mouse_to_middle():
    win = main_window()
    area, region = view3d(win)
    S["xy"] = (region.x + region.width // 2, region.y + region.height // 2)
    win.event_simulate('MOUSEMOVE', 'NOTHING', x=S["xy"][0], y=S["xy"][1])


def key(kind, win=None):
    win = win or main_window()
    x, y = S["xy"]
    win.event_simulate(kind, 'PRESS', x=x, y=y)
    win.event_simulate(kind, 'RELEASE', x=x, y=y)


def click(op):
    """Run an operator as a click in the panel would. Returns what Blender gave back."""
    try:
        with over():
            return set(op('INVOKE_DEFAULT'))
    except RuntimeError as err:
        return {"ERROR: " + str(err).strip()}


def read(path):
    with open(path, "rb") as fh:
        return fh.read()


# ---- the steps, one per timer tick ----

def setup():
    sf = S["sf"] = load_addon()
    sf.register()
    with over():
        scene = bpy.context.scene
        scene.ssf_selected_race = "Human"
        scene.ssf_selected_subfolder = "Female"
        scene.ssf_selected_model = "SFF Body.gltf"
        before = set(bpy.data.objects)
        bpy.ops.scene_forge.import_model()
        new = [o for o in bpy.data.objects if o not in before]
        top = S["top"] = [o for o in new if o.parent is None][0]
        rig = S["rig"] = [o for o in new if o.type == 'ARMATURE'][0]
        bone = rig.pose.bones["C_Spine"]
        bone.rotation_mode = 'XYZ'
        for frame, x in ((10, 0.0), (58, 0.4)):
            bone.rotation_euler = (x, 0.0, 0.0)
            bone.keyframe_insert("rotation_euler", frame=frame)
        rig.animation_data.action.name = "hug_1_loop_f"
        out = S["out"] = tempfile.mkdtemp(prefix="ssf_window_out_")
        S["ours"], _note = sf.operators.write_clip(bpy.context, top, out, "review_1_loop_f")
        S["foreign"] = os.path.join(out, "someone_elses_1_loop_f.gltf")
        with open(S["foreign"], "w") as fh:
            fh.write("{}")
        S["set_clip"] = os.path.join(out, "hug_1_loop_f.gltf")
        with open(S["set_clip"], "w") as fh:
            fh.write("{}")
        scene.ssf_export_target = top.name
        scene.ssf_custom_export_path = out
        scene.ssf_clip_naming = 'OWN'
        scene.ssf_export_filename = "someone_elses_1_loop_f"
    mouse_to_middle()


def export_ask():
    S["r"] = click(bpy.ops.scene_forge.export_clip)


def export_cancelled():
    check("Export OSF Clip: a box opens for a clip this file did not write", S["r"] == {'RUNNING_MODAL'}, S["r"])
    check("Export OSF Clip: nothing is written while the box is open", read(S["foreign"]) == b"{}")
    key('ESC')


def export_ask_again():
    check("Export OSF Clip: Cancel leaves the clip as it was", read(S["foreign"]) == b"{}")
    S["r"] = click(bpy.ops.scene_forge.export_clip)


def export_ok():
    key('RET')


def export_ours():
    check("Export OSF Clip: OK replaces the clip", read(S["foreign"]) != b"{}", len(read(S["foreign"])))
    bpy.context.scene.ssf_export_filename = "review_1_loop_f"
    with open(S["ours"], "ab") as fh:      # so a rewrite shows
        fh.write(b" ")
    S["size"] = os.path.getsize(S["ours"])
    S["r"] = click(bpy.ops.scene_forge.export_clip)
    check("Export OSF Clip: a clip this file wrote is replaced with no box",
          'FINISHED' in S["r"] and os.path.getsize(S["ours"]) != S["size"], S["r"])


def set_ask():
    scene = bpy.context.scene
    scene.ssf_clip_naming = 'SET'
    scene.ssf_set_name = "hug"
    scene.ssf_set_number = 1
    S["r"] = click(bpy.ops.scene_forge.save_export_set)


def set_cancelled():
    check("Save/Export Set: a box opens for a clip this file did not write", S["r"] == {'RUNNING_MODAL'}, S["r"])
    key('ESC')


def scene_ask():
    check("Save/Export Set: Cancel leaves the clip as it was", read(S["set_clip"]) == b"{}")
    with over():
        bpy.ops.scene_forge.scene_new()
    sd = S["sd"] = bpy.context.scene.ssf_scene
    sd.scene_name = "Not written yet"
    S["r"] = click(bpy.ops.scene_forge.scene_new)


def scene_cancelled():
    check("New Scene: a box opens when the scene has unwritten changes", S["r"] == {'RUNNING_MODAL'}, S["r"])
    key('ESC')


def scene_ask_again():
    check("New Scene: Cancel keeps the changes", S["sd"].scene_name == "Not written yet", S["sd"].scene_name)
    S["r"] = click(bpy.ops.scene_forge.scene_new)


def scene_ok():
    key('RET')


def scene_clean():
    check("New Scene: OK drops the changes", S["sd"].scene_name == "", S["sd"].scene_name)
    S["r"] = click(bpy.ops.scene_forge.scene_new)
    check("New Scene: no box when nothing is unwritten", 'FINISHED' in S["r"], S["r"])
    S["sd"].scene_name = "Not written yet"
    S["r"] = click(bpy.ops.scene_forge.scene_load)


def load_cancelled():
    check("Load Scene: a box opens when the scene has unwritten changes", S["r"] == {'RUNNING_MODAL'}, S["r"])
    key('ESC')


def switch_unsaved():
    check("Load Scene: Cancel keeps the changes", S["sd"].scene_name == "Not written yet", S["sd"].scene_name)
    S["r"] = click(bpy.ops.scene_forge.switch_rig_to_vco)
    check("Switch Rig to VCO: refused while the file is not saved",
          'CANCELLED' in S["r"] or any("Save this file first" in str(x) for x in S["r"]), S["r"])
    S["blend"] = os.path.join(S["out"], "window_questions.blend")
    with over():
        S["saved"] = set(bpy.ops.wm.save_as_mainfile(filepath=S["blend"]))


def switch_click_saved():
    check("the file is saved and not marked changed",
          os.path.isfile(S["blend"]) and bpy.data.filepath and not bpy.data.is_dirty,
          (S["saved"], os.path.isfile(S["blend"]), bpy.data.filepath, bpy.data.is_dirty))
    S["windows"] = len(bpy.context.window_manager.windows)
    S["r"] = click(bpy.ops.scene_forge.switch_rig_to_vco)


def switch_saved():
    wins = bpy.context.window_manager.windows
    check("Switch Rig to VCO: goes on to ask where to save once the file is saved",
          S["r"] == {'RUNNING_MODAL'}, (S["r"], len(wins) - S["windows"]))
    key('ESC', wins[-1])


STEPS = [setup, export_ask, export_cancelled, export_ask_again, export_ok, export_ours, set_ask, set_cancelled,
         scene_ask, scene_cancelled, scene_ask_again, scene_ok, scene_clean, load_cancelled, switch_unsaved,
         switch_click_saved, switch_saved]


def finish():
    passed = sum(1 for x in lines if x.startswith("PASS"))
    lines.append(f"RESULT {passed} of {len(lines)} passed")
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print(lines[-1])
    bpy.ops.wm.quit_blender()


def tick():
    i = S.get("i", 0)
    if i >= len(STEPS):
        finish()
        return None
    S["i"] = i + 1
    try:
        STEPS[i]()
    except Exception:   # noqa: BLE001
        lines.append(f"FAIL step {STEPS[i].__name__} raised: " + traceback.format_exc().strip().splitlines()[-1])
        print(traceback.format_exc())
        S["i"] = len(STEPS)
    return STEP


bpy.app.timers.register(tick, first_interval=2.0)
