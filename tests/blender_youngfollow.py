"""Headless Blender 3.6 test: the young nursing on her follows her chest (2.5.59).

His words (12-18, via FF): "Now we just need the dynamic offset of the young during nursing with IK
like the pumps." FF's MARS 0.4.7 reads, in ffa.morphfollow.json: on her clips "chest" (the pec on the
linked nipple's side and her chain to it), on the young's clips "young" (the pec and the young's top
bone) and on the young's Start and End a "weights" curve (1 with its mouth on her nipple, 0 at 10 cm).

Run on a copy of his xenogrub_nurse_1.blend or heatleech_nurse_1.blend:
    blender.exe -b --factory-startup <copy> --python tests/blender_youngfollow.py
LOCALAPPDATA pointed at a scratch folder. Needs VCO installed and the Geometry Bridge add-on.
"""
import addon_utils
import hashlib
import importlib
import importlib.util
import json
import os
import shutil
import sys
import traceback

import bpy

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACK = r"D:\Dev\Starfield\mods\fertility-framework-animations\OSF\FFA\ffa.osf.json"
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + ((": " + str(detail)) if detail != "" else ""))
    sys.stdout.flush()


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest() if os.path.isfile(p) else ""


def main():
    scratch = os.environ.get("LOCALAPPDATA", "")
    if "temp" not in scratch.lower():
        print("SKIP: LOCALAPPDATA must point at a scratch folder\nRESULT 0/0 passed"); sys.stdout.flush()
        os._exit(0)
    kind = next((k for k in ("xenogrub", "heatleech") if f"{k}_nurse_1_loop_x" in bpy.data.actions), None)
    if not bpy.data.filepath or kind is None:
        print("SKIP: run on a copy of his xenogrub_nurse_1.blend or heatleech_nurse_1.blend\nRESULT 0/0 passed")
        sys.stdout.flush()
        os._exit(0)
    gb = next((m.__name__ for m in addon_utils.modules()
               if getattr(m, "bl_info", {}).get("name") == "Starfield Geometry Bridge"), None)
    if gb is None:
        print("SKIP: the Geometry Bridge add-on is not installed\nRESULT 0/0 passed"); sys.stdout.flush()
        os._exit(0)
    addon_utils.enable(gb, default_set=False)
    his_mf = os.path.join(os.path.dirname(PACK), "ffa.morphfollow.json")
    pack_hash, mf_hash = sha(PACK), sha(his_mf)
    spec = importlib.util.spec_from_file_location(
        "scene_forge", os.path.join(REPO, "__init__.py"), submodule_search_locations=[REPO])
    addon = importlib.util.module_from_spec(spec)
    sys.modules["scene_forge"] = addon
    spec.loader.exec_module(addon)
    addon.register()
    mf = importlib.import_module("scene_forge.morphfollow")
    mfb = importlib.import_module("scene_forge.morphfollow_bl")
    tb = addon.track_bl
    ctx, scene = bpy.context, bpy.context.scene
    tb._on_load()
    her = bpy.data.objects["HumanFemale VCO"]
    young_name = {"xenogrub": "Xenogrub Rig", "heatleech": "Heatleech Rig"}[kind]
    scene_id = f"ffa.{kind}.nurse.01"

    link = mfb.young_link(scene, her)
    print("link:", link and (link[0].name, link[1].name, link[2], link[3]))
    check("her TF_Nipple_L link leads to the young", link is not None and link[0].name == young_name and link[3] == "TF_Nipple_L")
    check("her chain to L_Pecs is COM .. C_Chest",
          mfb.chest_chain(her, "L_Pecs") == ["COM", "C_Spine", "C_Spine1", "C_Spine2", "C_Chest"],
          mfb.chest_chain(her, "L_Pecs"))

    # A scratch pack with his clips beside it, so the young's top bone is read from its clips.
    root = os.path.join(scratch, "youngfollow")
    shutil.rmtree(root, ignore_errors=True)
    out = os.path.join(root, "OSF", "FFA")
    os.makedirs(os.path.join(out, "clips"))
    pack = os.path.join(out, "ffa.osf.json")
    shutil.copy2(PACK, pack)
    if os.path.isfile(his_mf):
        shutil.copy2(his_mf, os.path.join(out, "ffa.morphfollow.json"))
    src = os.path.join(os.path.dirname(PACK), "clips")
    for f in os.listdir(src):
        if f.startswith(f"{kind}_nurse_1_"):
            shutil.copy2(os.path.join(src, f), os.path.join(out, "clips", f))
    mfile = os.path.join(out, "ffa.morphfollow.json")
    before = json.load(open(mfile, encoding="utf-8")) if os.path.isfile(mfile) else {}

    sd = scene.ssf_scene
    sd.pack_path = pack
    sd.scene_pick = scene_id
    r = bpy.ops.scene_forge.scene_load()
    check(f"his {scene_id} loads from the scratch pack", r == {'FINISHED'} and sd.shape == 'THREE')
    bpy.ops.scene_forge.show_part(part="start")
    scene.frame_set(40)
    for st in sd.stages:
        st.follow_chest = False
        st.follow_young = True
    try:
        r = bpy.ops.scene_forge.scene_write('EXEC_DEFAULT')
    except RuntimeError as err:
        r = {str(err)}
    report = "\n".join(l.body for l in bpy.data.texts["Scene Forge scene"].lines)
    print("\n".join(l for l in report.splitlines() if "Morph Follow" in l or "NOTE" in l or "WARNING" in l))
    check("Write Scene to Pack with Young follows chest on all three parts", r == {'FINISHED'}, r)
    data = json.load(open(mfile, encoding="utf-8"))
    base = f"OSF/FFA/clips/{kind}_nurse_1_%s_%s.gltf"
    sc = data["scenes"].get(scene_id, {})
    print("scene entry:", sc)
    check("scene entry: the young follows in in, loop, out with L_Pecs and COM",
          sc.get("young") == {"parts": ["in", "loop", "out"], "with": "L_Pecs", "bone": "COM"}, sc)
    check("no hands entry for this scene (no arms ticked)", "arms" not in sc and "parts" not in sc)
    chain = ["COM", "C_Spine", "C_Spine1", "C_Spine2", "C_Chest"]
    for p, node in (("start", "in"), ("loop", "loop"), ("end", "out")):
        h, y = data["clips"].get(base % (p, "f_vco"), {}), data["clips"].get(base % (p, "x"), {})
        check(f"{p}: her clip has chest L_Pecs with her chain, no weights",
              h.get("chest") == [{"with": "L_Pecs", "chain": chain}] and h.get("part") == node and "weights" not in h, h)
        check(f"{p}: the young's clip has young L_Pecs on COM, no parents",
              y.get("young") == {"with": "L_Pecs", "bone": "COM", "parents": []}, y)
    lw = data["clips"][base % ("loop", "x")]
    sw, ew = data["clips"][base % ("start", "x")].get("weights", []), data["clips"][base % ("end", "x")].get("weights", [])
    print("start weights", sw)
    print("end weights", ew)
    check("the young's Loop has no curve", "weights" not in lw)
    fps = scene.render.fps / scene.render.fps_base
    ln = {p: (bpy.data.actions[f"{kind}_nurse_1_{p}_x"].frame_range[1] - bpy.data.actions[f"{kind}_nurse_1_{p}_x"].frame_range[0]) / fps
          for p in ("start", "end")}
    check("Start curve: 0 on the floor, 1 at its last frame", sw and sw[0][1] == 0.0 and sw[-1][1] == 1.0
          and abs(sw[-1][0] - ln["start"]) < 1e-3, sw)
    check("End curve: 1 at frame 0, 0 at its end", ew and ew[0] == [0.0, 1.0] and ew[-1][1] == 0.0
          and abs(ew[-1][0] - ln["end"]) < 1e-3, ew)
    check("weights in 0..1, times rising", all(0 <= w <= 1 for _t, w in sw + ew)
          and all(a[0] < b[0] for c in (sw, ew) for a, b in zip(c, c[1:])))
    check("the measured table has L_Pecs", "L_Pecs" in data.get("bones", {}) and len(data["bones"]["L_Pecs"]) > 0,
          len(data.get("bones", {}).get("L_Pecs", {})))
    other = {k: v for k, v in data["clips"].items() if v.get("scene") != scene_id}
    check("other scenes' entries are kept (the pumps)",
          other == {k: v for k, v in (before.get("clips") or {}).items() if v.get("scene") != scene_id})
    check("his part and frame are put back (Start, frame 40)",
          her.animation_data.action.name == f"{kind}_nurse_1_start" and scene.frame_current == 40,
          (her.animation_data.action.name, scene.frame_current))
    check("the report names the young", f"the young ({young_name}) follows her TF_Nipple_L" in report)

    # 2.5.60: OSF gives MARS no slot for an unkeyed joint. The pack's leech clips do not key COM: warned.
    src_keyed = {p: addon.contact.keyed(json.load(open(os.path.join(out, "clips", f"{kind}_nurse_1_{p}_x.gltf"),
                                                         encoding="utf-8")), "COM") for p in ("start", "loop", "end")}
    print("COM keyed in his pack's young clips:", src_keyed)
    warned = [l for l in report.splitlines() if l.startswith("WARNING:") and "does not key COM" in l]
    check("a warning for each young clip of his pack that does not key COM",
          len(warned) == sum(not v for v in src_keyed.values()), warned)
    # Save/Export Set with the ticks on writes COM keys into the young's clips; then no warning.
    top = her
    while top.parent is not None:
        top = top.parent
    scene.ssf_export_target = top.name
    scene.ssf_set_name, scene.ssf_set_number = f"{kind}_nurse", 1
    scene.ssf_custom_export_path = os.path.join(out, "clips")
    os.makedirs(os.path.join(root, "sources"), exist_ok=True)
    scene.ssf_source_folder = os.path.join(root, "sources")
    scene.ssf_set_part = 'WHOLE'
    scene.ssf_set_save_mode = 'COPY'
    r = bpy.ops.scene_forge.save_export_set()
    sets_text = "\n".join(l.body for l in bpy.data.texts["Scene Forge sets"].lines)
    check("Save/Export Set", r == {'FINISHED'})
    after = {}
    for p in ("start", "loop", "end"):
        g = json.load(open(os.path.join(out, "clips", f"{kind}_nurse_1_{p}_x.gltf"), encoding="utf-8"))
        after[p] = addon.contact.keyed(g, "COM")
    check("after the export every young clip keys COM", all(after.values()), after)
    check("the export note says COM was keyed only where it was not before",
          ("keyed at rest so the young can follow" in sets_text) == (not all(src_keyed.values())))
    her_com = json.load(open(os.path.join(out, "clips", f"{kind}_nurse_1_loop_f_vco.gltf"), encoding="utf-8"))
    check("her clips are written as before (no young keys note on her)",
          "HumanFemale VCO" not in [l.split(":")[0] for l in sets_text.splitlines() if "keyed at rest" in l])
    bpy.ops.scene_forge.scene_write('EXEC_DEFAULT')
    report2 = "\n".join(l.body for l in bpy.data.texts["Scene Forge scene"].lines)
    check("Write Scene to Pack again: no COM warning", "does not key COM" not in report2)

    # Reload: the ticks come back from the file.
    for st in sd.stages:
        st.follow_young = False
    bpy.ops.scene_forge.scene_load()
    check("Load Scene ticks Young follows chest from the file", all(st.follow_young for st in list(sd.stages)[:3])
          and not any(st.follow_chest for st in list(sd.stages)[:3]))

    # Only the Loop: no curves, two clips.
    for i, st in enumerate(sd.stages):
        st.follow_young = (i == 1)
    bpy.ops.scene_forge.scene_write('EXEC_DEFAULT')
    data = json.load(open(mfile, encoding="utf-8"))
    mine = sorted(k for k, v in data["clips"].items() if v.get("scene") == scene_id)
    check("only the Loop ticked: her Loop and the young's Loop, no curve",
          mine == sorted([base % ("loop", "f_vco"), base % ("loop", "x")]) and all("weights" not in data["clips"][k] for k in mine), mine)
    check("his pack file was not touched", sha(PACK) == pack_hash)
    check("the Morph Follow file beside his pack was not touched", sha(his_mf) == mf_hash)


try:
    main()
except Exception:
    traceback.print_exc()
    check("no exception", False)
print(f"RESULT {sum(results)}/{len(results)} passed")
sys.stdout.flush()
os._exit(0 if results and all(results) else 1)
