"""Headless Blender 3.6 test: the Start and End fade her arm IK in and out (2.5.55).

His game test (12-17): "At the end of the 'start' animation, they were in the wrong position, then
they 'snapped' to the correct position." Only the Loop clip was in ffa.morphfollow.json, so MARS's
IK switched on all at once. FF's MARS 0.4.6 reads a per-clip "weights" curve [[seconds, weight]].
With Start, Loop and End ticked Hands follow chest, the Start's curve rises from 0 to 1 as the cups
reach her nipples, the End's falls from 1 to 0 as they leave, the Loop has none.

Run on a copy of his pump_milk_1.blend from 14:05 or later (pumps on her wrists in every part):
    blender.exe -b --factory-startup <copy> --python tests/blender_morphweights.py
LOCALAPPDATA pointed at a scratch folder. Needs VCO installed and the Geometry Bridge add-on.
"""
import addon_utils
import importlib.util
import json
import os
import shutil
import sys
import traceback

import bpy
from mathutils import Vector

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACK = r"D:\Dev\Starfield\mods\fertility-framework-animations\OSF\FFA\ffa.osf.json"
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
    if not bpy.data.filepath or "pump_milk_1_loop" not in bpy.data.actions or "Prop pump" not in bpy.data.objects:
        print("SKIP: run on a copy of his pump_milk_1.blend\nRESULT 0/0 passed"); sys.stdout.flush()
        os._exit(0)
    gb = next((m.__name__ for m in addon_utils.modules()
               if getattr(m, "bl_info", {}).get("name") == "Starfield Geometry Bridge"), None)
    if gb is None:
        print("SKIP: the Geometry Bridge add-on is not installed\nRESULT 0/0 passed"); sys.stdout.flush()
        os._exit(0)
    addon_utils.enable(gb, default_set=False)
    import hashlib
    pack_hash = hashlib.sha256(open(PACK, "rb").read()).hexdigest()
    his_mf = os.path.join(os.path.dirname(PACK), "ffa.morphfollow.json")
    his_mf_hash = hashlib.sha256(open(his_mf, "rb").read()).hexdigest() if os.path.isfile(his_mf) else ""
    addon = load_addon()
    addon.register()
    import importlib
    mf = importlib.import_module("scene_forge.morphfollow")
    mfb = importlib.import_module("scene_forge.morphfollow_bl")
    pb, tb = addon.props_bl, addon.track_bl
    ctx, scene = bpy.context, bpy.context.scene
    her = bpy.data.objects["HumanFemale VCO"]
    pumps = {"R": bpy.data.objects["Prop pump"], "L": bpy.data.objects["Prop pump2"]}
    tb._on_load()
    if pumps["R"].parent_bone != "R_Wrist" or pumps["L"].parent_bone != "L_Wrist":
        print("SKIP: the pumps are not on her wrists in this copy\nRESULT 0/0 passed"); sys.stdout.flush()
        os._exit(0)
    bpy.ops.scene_forge.show_part(part="start")
    scene.frame_set(30)
    out = os.path.join(scratch, "morphweights", "OSF", "FFA")
    shutil.rmtree(os.path.join(scratch, "morphweights"), ignore_errors=True)
    os.makedirs(out)
    pack = os.path.join(out, "ffa.osf.json")
    shutil.copy2(PACK, pack)
    mfile = os.path.join(out, "ffa.morphfollow.json")
    sd = scene.ssf_scene
    sd.pack_path = pack
    for st in sd.stages:
        st.follow_chest = True
    r = bpy.ops.scene_forge.scene_write('EXEC_DEFAULT')
    report = "\n".join(l.body for l in bpy.data.texts["Scene Forge scene"].lines)
    print("\n".join(l for l in report.splitlines() if "Morph Follow" in l or "NOTE" in l))
    check("Write Scene to Pack with all three parts ticked", r == {'FINISHED'})
    data = json.load(open(mfile, encoding="utf-8"))
    base = "OSF/FFA/clips/pump_milk_1_%s_f_vco.gltf"
    st_c, lp_c, en_c = (data["clips"].get(base % p) for p in ("start", "loop", "end"))
    check("three clip entries: in, loop, out", st_c and lp_c and en_c
          and [st_c["part"], lp_c["part"], en_c["part"]] == ["in", "loop", "out"])
    check("scenes entry lists all three parts", data["scenes"]["ffa.pump.milk.01"]["parts"] == ["in", "loop", "out"])
    check("same arms in all three", st_c["arms"] == lp_c["arms"] == en_c["arms"] and len(lp_c["arms"]) == 2)
    check("the Loop has no curve (1 throughout)", "weights" not in lp_c)
    sw, ew = st_c.get("weights", []), en_c.get("weights", [])
    print("start weights", sw)
    print("end weights", ew)
    fps = scene.render.fps / scene.render.fps_base
    acts = {p: bpy.data.actions["pump_milk_1_" + p] for p in ("start", "end")}
    length = {p: (a.frame_range[1] - a.frame_range[0]) / fps for p, a in acts.items()}
    check("Start curve: 0 while her hands are away, 1 at its last frame",
          sw and sw[0][1] == 0.0 and sw[-1][1] == 1.0 and sw[0][0] == 0.0 and abs(sw[-1][0] - length["start"]) < 1e-3, sw)
    check("End curve: 1 at frame 0, 0 at its end",
          ew and ew[0] == [0.0, 1.0] and ew[-1][1] == 0.0 and abs(ew[-1][0] - length["end"]) < 1e-3, ew)
    check("weights stay in 0..1 and times rise", all(0 <= w <= 1 for _t, w in sw + ew)
          and all(a[0] < b[0] for c in (sw, ew) for a, b in zip(c, c[1:])))
    check("the Start rises once: never falls", all(b[1] >= a[1] - 0.05 for a, b in zip(sw, sw[1:])), sw)
    check("the End falls once: never rises", all(b[1] <= a[1] + 0.05 for a, b in zip(ew, ew[1:])), ew)
    check("his part and frame are put back (Start, frame 30)",
          her.animation_data.action.name == "pump_milk_1_start" and scene.frame_current == 30,
          (her.animation_data.action.name, scene.frame_current))

    # Independent: the cup-to-nipple distance at a few Start frames, from the Loop's first frame seat.
    bpy.ops.scene_forge.show_part(part="loop")
    scene.frame_set(int(acts["start"].frame_range[0]) if False else int(bpy.data.actions["pump_milk_1_loop"].frame_range[0]))
    seat = {s: pumps[s].matrix_world.inverted() @ (her.matrix_world @ her.pose.bones["TF_Nipple_" + s].head) for s in "RL"}
    bpy.ops.scene_forge.show_part(part="start")
    a0 = int(acts["start"].frame_range[0])
    dist = {}
    for f in (a0, a0 + 40, int(acts["start"].frame_range[1])):
        scene.frame_set(f)
        dist[f] = max((her.matrix_world @ her.pose.bones["TF_Nipple_" + s].head - pumps[s].matrix_world @ seat[s]).length
                      for s in "RL")
    print("start cup-to-nipple distance (cm):", {f: round(d * 100, 2) for f, d in dist.items()})

    def at(curve, t):
        for (t0, w0), (t1, w1) in zip(curve, curve[1:]):
            if t0 <= t <= t1:
                return w0 + (w1 - w0) * (t - t0) / (t1 - t0) if t1 > t0 else w1
        return curve[-1][1] if t > curve[-1][0] else curve[0][1]
    for f, d in dist.items():
        t = (f - a0) / fps
        if f == int(acts["start"].frame_range[1]):
            continue
        check(f"Start frame {f}: the curve agrees with a direct distance ({d * 100:.1f} cm) within 0.05",
              abs(at(sw, t) - mf.weight_of(d)) < 0.05, (round(at(sw, t), 3), round(mf.weight_of(d), 3)))
    check("Start's last frame: the cups are on her nipples (within 1 cm)", dist[int(acts["start"].frame_range[1])] <= 0.01,
          f"{dist[int(acts['start'].frame_range[1])] * 100:.2f} cm")

    # Only the Loop ticked: no Start or End entries.
    for i, st in enumerate(sd.stages):
        st.follow_chest = (i == 1)
    bpy.ops.scene_forge.scene_write('EXEC_DEFAULT')
    data = json.load(open(mfile, encoding="utf-8"))
    check("only the Loop ticked: only the Loop clip, no curve",
          [k for k, v in data["clips"].items() if v.get("scene") == "ffa.pump.milk.01"] == [base % "loop"]
          and "weights" not in data["clips"][base % "loop"])
    check("his pack file was not touched", hashlib.sha256(open(PACK, "rb").read()).hexdigest() == pack_hash)
    check("the Morph Follow file beside his pack was not touched",
          (hashlib.sha256(open(his_mf, "rb").read()).hexdigest() if os.path.isfile(his_mf) else "") == his_mf_hash)


try:
    main()
except Exception:
    traceback.print_exc()
    check("no exception", False)
print(f"RESULT {sum(results)}/{len(results)} passed")
sys.stdout.flush()
os._exit(0 if results and all(results) else 1)
