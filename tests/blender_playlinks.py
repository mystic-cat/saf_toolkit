"""Headless Blender 3.6 test: Play Set turns each Bone Track link on only in its own part (2.5.51).

His words (12-17): "when I play the whole scene from SF Export for preview, the nipple tears
away in the 'start'." Play Set reads each part's keys without putting the part's animation on
the rig, so the links judged by the animation the rig held (his Loop) and stayed on in the Start.

Run on a copy of his file (never his file itself):
    blender.exe -b --factory-startup <copy of xenogrub_nurse_1.blend> --python tests/blender_playlinks.py
His set xenogrub_nurse_1 has Start (1-180), Loop (1-80) and End (1-150) for both actors, and two
links made in the Loop: her TF_Nipple_L follows the grub's mouth, the grub's SSF_IK_Body her L_Wrist.
LOCALAPPDATA pointed at a scratch folder.
"""
import importlib.util
import os
import sys
import traceback

import bpy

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
    tb, ps = addon.track_bl, addon.playset
    ctx, scene = bpy.context, bpy.context.scene
    her, grub = bpy.data.objects["HumanFemale VCO"], bpy.data.objects["Xenogrub Rig"]
    A = bpy.data.actions
    parts = {"start": ("xenogrub_nurse_1_start", "xenogrub_nurse_1_start_x"),
             "loop": ("xenogrub_nurse_1_loop", "xenogrub_nurse_1_loop_x"),
             "end": ("xenogrub_nurse_1_end_f_vco", "xenogrub_nurse_1_end")}
    scene.ssf_set_name = "xenogrub_nurse"
    scene.ssf_set_number = 1
    tb._on_load()

    def put(part):
        her.animation_data.action = A[parts[part][0]]
        grub.animation_data.action = A[parts[part][1]]
        tb.sync(scene)

    def where():
        return {"nipple": (her.matrix_world @ her.pose.bones["TF_Nipple_L"].matrix).translation.copy(),
                "body": (grub.matrix_world @ grub.pose.bones["SSF_IK_Body"].matrix).translation.copy()}

    frames = {"start": (1, 90, 180), "loop": (1, 40, 80), "end": (1, 75, 150)}
    truth = {}
    for part, fl in frames.items():
        put(part)
        for f in fl:
            scene.frame_set(f); scene.frame_set(f)
            truth[(part, f)] = where()
    put("loop")
    infl = {"loop": [round(c.influence, 3) for _r, _b, c in tb.links(scene)]}
    check("in Blender itself: links on in the Loop", infl["loop"] == [1.0, 1.0], infl)

    # His state when he pressed Play: both rigs on the Loop, frame 45.
    scene.frame_set(45)
    before_infl = [c.influence for _r, _b, c in tb.links(scene)]
    st = ps.start(ctx, 1, timer=False)
    offsets, start = {}, 0
    for seg in st["segs"]:
        offsets.setdefault(seg["part"], start)
        start += seg["f1"] - seg["f0"] + 1
    worst = {}
    for part, fl in frames.items():
        for f in fl:
            ps.show(st, offsets[part] + (f - st["segs"][[s["part"] for s in st["segs"]].index(part)]["f0"]) + 0.5)
            got = where()
            for k in got:
                d = (got[k] - truth[(part, f)][k]).length * 1000
                worst[(part, k)] = max(worst.get((part, k), 0.0), d)
        on = [round(c.influence, 3) for _r, _b, c in tb.links(scene)]
        want = [1.0, 1.0] if part == "loop" else [0.0, 0.0]
        check(f"Play, {part}: links {'on' if part == 'loop' else 'off'}", on == want, on)
    for part in frames:
        check(f"Play, {part}: her TF_Nipple_L where Blender shows it on that part",
              worst[(part, "nipple")] < 0.05, f"{worst[(part, 'nipple')]:.3f} mm")
        check(f"Play, {part}: the grub's body where Blender shows it on that part",
              worst[(part, "body")] < 0.05, f"{worst[(part, 'body')]:.3f} mm")
    ps.stop(ctx)
    after_infl = [c.influence for _r, _b, c in tb.links(scene)]
    check("Stop: both rigs back on the Loop",
          her.animation_data.action.name == parts["loop"][0] and grub.animation_data.action.name == parts["loop"][1])
    check("Stop: links as before Play", after_infl == before_infl, after_infl)
    check("Stop: nothing left overriding the links", not getattr(tb, "_playing", {}))


try:
    main()
except Exception:
    traceback.print_exc()
    check("no exception", False)
print(f"RESULT {sum(results)}/{len(results)} passed")
sys.stdout.flush()
os._exit(0 if results and all(results) else 1)
