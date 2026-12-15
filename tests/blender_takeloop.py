"""Headless Blender 3.6 test: Load Game Pose "Trim to one loop" and Re-trim, on the VCO female.
Needs VCO and Starfield Geometry Bridge on this machine; skips with a note if either is missing.
No real recorded take exists yet: the takes are synthetic (tools/make_loop_take.py, built from
the real standing capture): a 1.9 s sway, 2.3 cycles at 15 fps with noise and jittered times;
the same walking forward 0.8 m/s; and a drift with no cycle in it.
Run (factory settings; LOCALAPPDATA pointed at a scratch folder so the VCO cache lands there):
  $env:LOCALAPPDATA = '<scratch>'
  "C:\\Program Files\\Blender Foundation\\Blender 3.6\\blender.exe" -b --factory-startup
      --python tests/blender_takeloop.py
Prints one PASS/FAIL line per check and exits 1 on any failure.
"""
import importlib.util
import json
import math
import os
import sys
import tempfile
import traceback

import addon_utils
import bpy

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + ((": " + str(detail)) if detail else ""))


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "scene_forge", os.path.join(REPO, "__init__.py"), submodule_search_locations=[REPO])
    module = importlib.util.module_from_spec(spec)
    sys.modules["scene_forge"] = module
    spec.loader.exec_module(module)
    return module


def keys_of(action):
    return {(fc.data_path, fc.array_index): [tuple(k.co) for k in fc.keyframe_points] for fc in action.fcurves}


def seam(action, only=None):
    """Worst difference between each channel's first and last key value."""
    worst = 0.0
    for (path, _i), pts in keys_of(action).items():
        if only and not only(path):
            continue
        worst = max(worst, abs(pts[0][1] - pts[-1][1]))
    return worst


def key_count(action):
    counts = {len(p) for p in keys_of(action).values()}
    return counts.pop() if len(counts) == 1 else sorted(counts)


class MockLayout:
    """Stands in for a panel layout: records labels, checks every drawn property exists."""

    def __init__(self, log=None):
        self.log = log if log is not None else {"labels": [], "props": [], "ops": [], "bad": []}
        self.enabled = True

    def box(self, **_kw):
        return MockLayout(self.log)

    def separator(self, **_kw):
        pass

    row = column = box

    def label(self, text="", icon='NONE'):
        self.log["labels"].append(text)

    def prop(self, data, name, **_kw):
        self.log["props"].append(name)
        if not hasattr(data, name):
            self.log["bad"].append(name)

    def operator(self, idname, **_kw):
        self.log["ops"].append(idname)
        rna = getattr(bpy.ops.scene_forge, idname.split(".")[1]).get_rna_type()
        allowed = {p.identifier for p in rna.properties}
        log = self.log

        class Op:
            def __setattr__(self, key, value):
                if key not in allowed:
                    log["bad"].append(f"{idname}.{key}")
        return Op()


def main():
    sys.path.append(os.path.join(os.environ["APPDATA"], "Blender Foundation", "Blender", "3.6", "scripts", "addons"))
    addon = load_addon()
    addon.register()
    gp, tl = addon.gamepose, addon.takeloop
    import make_loop_take as mk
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

    tmp = tempfile.mkdtemp(prefix="ssf_takeloop_")
    base = gp.load_capture(mk.REAL)
    paths = {}
    for key, cap in (("loop", mk.loop_take(base=base)), ("walk", mk.loop_take(base=base, travel=0.8)),
                     ("drift", mk.drift_take(base=base))):
        cap["name"] = f"synthetic_{key}"
        paths[key] = os.path.join(tmp, f"synthetic_{key}.json")
        with open(paths[key], "w", encoding="utf-8") as f:
            json.dump(cap, f)
    expect = tl.find_loop(gp.load_capture(paths["loop"]))
    n = gp.frame_count(gp.load_capture(paths["loop"]))

    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    scene = bpy.context.scene
    scene.ssf_selected_race = "Human"
    scene.ssf_selected_subfolder = "Female"
    scene.ssf_selected_model = "vco:VCO_F"
    before = set(bpy.data.objects)
    bpy.ops.scene_forge.import_model()
    top = [o for o in bpy.data.objects if o not in before and o.parent is None][0]
    arm = addon.utils.find_armature_in_hierarchy(top)
    scene.ssf_export_target = top.name

    # --- in place, trimmed
    res = bpy.ops.scene_forge.load_game_pose(filepath=paths["loop"], take_as_action=True, trim_loop=True)
    action = addon.gamepose_bl.take_action(arm)
    fps = scene.render.fps / scene.render.fps_base
    check("load synthetic take with Trim to one loop", 'FINISHED' in res and action is not None)
    check("take plays on the rig, scene at the take's 15 fps and its frame range",
          arm.animation_data.action == action and fps == 15 and
          scene.frame_start == math.floor(action.frame_start) and
          scene.frame_end == math.ceil(action.frame_end - 1e-6),
          f"{fps} fps, scene {scene.frame_start}-{scene.frame_end}, action {action.frame_range[:]}")
    check("loop found where the finder says", action["ssf_loop_found"] and
          (scene.ssf_loop_start, scene.ssf_loop_end) == (expect.start, expect.end),
          f"{scene.ssf_loop_start}-{scene.ssf_loop_end}, expected {expect.start}-{expect.end}")
    check("one cycle long (1.9 s within a frame)", abs(expect.seconds - 1.9) <= 1 / 15.0 and
          abs((action.frame_end - action.frame_start) / fps - expect.seconds) < 1e-4,
          f"{expect.seconds:.3f} s, action {action.frame_start:.2f}-{action.frame_end:.2f}")
    check("keys: one per cycle frame plus the repeated first", key_count(action) == expect.end - expect.start + 1,
          key_count(action))
    check("seamless: every channel's last key equals its first", seam(action) < 1e-5, f"{seam(action):.2e}")
    check("join error shown in degrees", "worst bone at the join" in action["ssf_loop_text"] and
          expect.join_deg < 2.0, action["ssf_loop_text"])
    check("action loops (cyclic, frame range set)", action.use_cyclic and action.use_frame_range)
    drawn = MockLayout()
    addon.gamepose_bl.draw_take_loop(drawn, bpy.context)
    log = drawn.log
    check("panel draws the Take box: name, choice, start/end, buttons",
          not log["bad"] and any(action.name in t for t in log["labels"]) and
          any("worst bone at the join" in t for t in log["labels"]) and
          {"ssf_loop_start", "ssf_loop_end", "ssf_loop_join_limit"} <= set(log["props"]) and
          log["ops"].count("scene_forge.retrim_take") == 3, log)
    full = MockLayout()
    addon.ui.SSF_PT_Poses.draw(type("P", (), {"layout": full})(), bpy.context)
    check("the SF Poses panel draws with the Take box in it", not full.log["bad"] and
          "scene_forge.retrim_take" in full.log["ops"], full.log["bad"])

    # --- his override: half a cycle (a visible jump), then back to the found loop, then whole
    res = bpy.ops.scene_forge.retrim_take(start=2, end=16)
    check("re-trim by hand without reloading", 'FINISHED' in res and key_count(action) == 15 and
          (scene.ssf_loop_start, scene.ssf_loop_end) == (2, 16), key_count(action))
    hand = tl.check_loop(gp.load_capture(paths["loop"]), 2, 16)
    check("hand trim reports its (large) join error", hand.join_deg > 5.0 and
          f"{hand.join_deg:.1f} deg" in action["ssf_loop_text"], action["ssf_loop_text"])
    res = bpy.ops.scene_forge.retrim_take(start=9, end=3)
    check("start after end refused, keys kept", 'CANCELLED' in res and key_count(action) == 15)
    res = bpy.ops.scene_forge.retrim_take(find=True)
    check("Find Loop puts the found loop back", 'FINISHED' in res and
          key_count(action) == expect.end - expect.start + 1 and seam(action) < 1e-5)
    res = bpy.ops.scene_forge.retrim_take(whole=True)
    check("Whole puts every recorded frame back", 'FINISHED' in res and key_count(action) == n and
          not action.use_cyclic, key_count(action))

    # --- the first real take (trimmed copy): the rig really moves, and an old action is kept
    mine = bpy.data.actions.new("his_own_action")
    arm.animation_data.action = mine
    res = bpy.ops.scene_forge.load_game_pose(filepath=os.path.join(REPO, "tests", "data", "real_idle_take_f.json"),
                                             take_as_action=True)
    real = addon.gamepose_bl.take_action(arm)
    check("real take: loads and plays on the rig", 'FINISHED' in res and arm.animation_data.action == real and
          len(real.fcurves) > 0 and key_count(real) == 30, key_count(real) if real else None)
    shown = {b.name for b in arm.data.bones if b.select}
    keyed = {fc.data_path.split('"')[1] for fc in real.fcurves}
    check("real take: exactly the keyed bones are selected (Only Show Selected shows the keys)",
          shown == keyed and len(shown) > 20, f"{len(shown)} selected, {len(keyed)} keyed")
    check("real take: the report gives the largest move", 8 < real["ssf_take_move_mm"] < 30,
          f"{real['ssf_take_move_mm']:.1f} mm {real['ssf_take_move_bone']}")
    check("real take: the rig's own action kept with a fake user", mine.use_fake_user and
          bpy.data.actions.get("his_own_action") is not None)
    check("real take: scene at 10 fps over the take's 3 s", scene.render.fps == 10 and
          scene.frame_end - scene.frame_start in (29, 30), (scene.render.fps, scene.frame_start, scene.frame_end))
    drawn = MockLayout()
    addon.gamepose_bl.draw_take_loop(drawn, bpy.context)
    check("real take: the Take box says it is playing and not trimmed",
          "Playing on the rig (its active action)" in drawn.log["labels"] and
          any("not trimmed" in t for t in drawn.log["labels"]), drawn.log["labels"])

    def head_at(frame):
        scene.frame_set(int(math.floor(frame)), subframe=frame - math.floor(frame))
        return (arm.matrix_world @ arm.pose.bones["C_Head"].head).copy()

    moved = (head_at(real.frame_end) - head_at(real.frame_start)).length
    check("real take: the body moves when the action plays (head between 5 and 50 mm)",
          0.005 < moved < 0.05, f"{moved * 1000:.1f} mm")
    arm.animation_data.action = None
    drawn = MockLayout()
    addon.gamepose_bl.draw_take_loop(drawn, bpy.context)
    check("Take box warns when the take is not on the rig and offers to put it back",
          any(t.startswith("Not on the rig") for t in drawn.log["labels"]) and
          "scene_forge.take_to_rig" in drawn.log["ops"], drawn.log["labels"])
    res = bpy.ops.scene_forge.take_to_rig()
    check("Play Take on Rig puts it back", 'FINISHED' in res and arm.animation_data.action == real)

    # --- no cycle: say so, trim nothing
    res = bpy.ops.scene_forge.load_game_pose(filepath=paths["drift"], take_as_action=True, trim_loop=True)
    drift = addon.gamepose_bl.take_action(arm)
    dn = gp.frame_count(gp.load_capture(paths["drift"]))
    check("no cycle: says so and trims nothing", 'FINISHED' in res and not drift["ssf_loop_found"] and
          key_count(drift) == dn and "no loop" in drift["ssf_loop_text"] and
          "nothing trimmed" in drift["ssf_loop_text"] and not drift.use_cyclic, drift["ssf_loop_text"])

    # --- with travel: the per-cycle travel is kept, not zeroed
    res = bpy.ops.scene_forge.load_game_pose(filepath=paths["walk"], take_as_action=True, trim_loop=True,
                                             take_travel='TRAVEL')
    walk = addon.gamepose_bl.take_action(arm)
    check("with travel: same loop found", 'FINISHED' in res and
          (scene.ssf_loop_start, scene.ssf_loop_end) == (expect.start, expect.end))
    check("with travel: the note says the travel is kept", "travel per loop" in walk["ssf_loop_text"] and
          "kept" in walk["ssf_loop_text"], walk["ssf_loop_text"])
    if arm.animation_data is None:
        arm.animation_data_create()
    arm.animation_data.action = walk

    def at(frame, bone):
        scene.frame_set(int(math.floor(frame)), subframe=frame - math.floor(frame))
        return arm.matrix_world @ arm.pose.bones[bone].matrix

    m0, m1 = at(walk.frame_start, "C_Hips"), at(walk.frame_end, "C_Hips")
    moved = (m1.translation - m0.translation).length
    want = 0.8 * expect.seconds
    check("with travel: the loop's end is its start moved on by one cycle's travel",
          abs(moved - want) < 0.01, f"moved {moved:.4f}, travel {want:.4f}")
    f0, f1 = at(walk.frame_start, "L_Forearm"), at(walk.frame_end, "L_Forearm")
    rel0, rel1 = m0.inverted() @ f0, m1.inverted() @ f1
    worst = max(abs(rel0[i][j] - rel1[i][j]) for i in range(4) for j in range(4))
    check("with travel: the body's pose at the end is the start pose", worst < 1e-4, f"{worst:.2e}")

    addon.unregister()


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)

failed = results.count(False)
print(f"TAKELOOP {'PASS' if failed == 0 else 'FAIL'}: {len(results) - failed} passed, {failed} failed")
sys.stdout.flush()
os._exit(1 if failed else 0)
