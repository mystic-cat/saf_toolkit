"""Headless Blender 3.6 test: Write Scene to Pack writes ffa.morphfollow.json (2.5.54).

FF's design (12-17, his "Yes, hands and IK"): the pumps ride her hands; in a part ticked Hands follow
chest, MARS bends each arm so the wrist moves with the morph shift of her nipple, measured in the
rest frame of L_Pecs / R_Pecs. Scene Forge measures the table from VCO's own body morph file (her
Blender body has no shape keys) and writes which clips bend which arms.

Run on a copy of his pump_milk_1.blend (never his file itself):
    blender.exe -b --factory-startup <copy> --python tests/blender_morphfollow.py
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

    def part(name):
        bpy.ops.scene_forge.show_part(part=name)
        ctx.view_layer.update()

    def attach(root, bone):
        scene.ssf_prop_pick, scene.ssf_prop_rig, scene.ssf_prop_bone, scene.ssf_prop_bone2 = root, her, bone, ""
        scene.ssf_prop_snap = False
        return bpy.ops.scene_forge.attach_prop() == {'FINISHED'}

    # His new set-up (FF's design, his "Yes, hands and IK"): the pumps in her hands in every part,
    # the Loop ticked Hands follow chest.
    for side, root in pumps.items():
        for p in ("start", "loop", "end"):
            part(p)
            attach(root, f"{side}_Wrist")
    part("loop")
    check("pumps on her wrists in every part, Loop shown",
          pumps["R"].parent_bone == "R_Wrist" and pumps["L"].parent_bone == "L_Wrist")

    # The pack: a scratch copy of the FFA pack, with a Morph Follow file already holding another scene.
    out = os.path.join(scratch, "morphfollow", "OSF", "FFA")
    shutil.rmtree(os.path.join(scratch, "morphfollow"), ignore_errors=True)
    os.makedirs(out)
    pack = os.path.join(out, "ffa.osf.json")
    shutil.copy2(PACK, pack)
    mfile = os.path.join(out, "ffa.morphfollow.json")
    with open(mfile, "w", encoding="utf-8") as fh:
        json.dump({"schema": 1, "_note": "FF test", "offsets": {"TF_Nipple_L": {"always": [0.03, 0.03, 0.03]}},
                   "bones": {"TF_Other": {"X": [0, 0, 0.01]}},
                   "scenes": {"ffa.other.01": {"parts": ["loop"], "follow": ["TF_Other"], "arms": []}},
                   "clips": {"OSF/FFA/clips/other.gltf": {"scene": "ffa.other.01", "part": "loop"}}}, fh)
    sd = scene.ssf_scene
    sd.pack_path = pack
    check("his Scene Builder holds ffa.pump.milk.01 (Start, Loop, End)",
          sd.scene_id == "ffa.pump.milk.01" and sd.shape == 'THREE', (sd.scene_id, sd.shape))
    scene.ssf_scene_write_props = True
    for i, st in enumerate(sd.stages):
        st.follow_chest = (i == 1)          # the Loop: Hands follow chest
    r = bpy.ops.scene_forge.scene_write('EXEC_DEFAULT')
    check("Write Scene to Pack", r == {'FINISHED'})
    text = bpy.data.texts.get("Scene Forge scene")
    report = "\n".join(l.body for l in text.lines) if text else ""
    print(report[:1500])
    check("the report names the Morph Follow file", "Morph Follow:" in report and "ffa.morphfollow.json" in report)
    check("the Morph Follow file is beside the pack", os.path.isfile(mfile))
    data = json.load(open(mfile, encoding="utf-8"))

    loop_clip = "OSF/FFA/clips/pump_milk_1_loop_f_vco.gltf"
    arms = [{"clavicle": "L_Clavicle", "chain": ["L_Biceps", "L_Forearm", "L_Wrist"], "with": "L_Pecs"},
            {"clavicle": "R_Clavicle", "chain": ["R_Biceps", "R_Forearm", "R_Wrist"], "with": "R_Pecs"}]
    check("scenes: ffa.pump.milk.01, her arms follow L_Pecs / R_Pecs in the loop",
          data["scenes"].get("ffa.pump.milk.01") == {"parts": ["loop"], "arms": arms},
          data["scenes"].get("ffa.pump.milk.01"))
    check("clips: the Loop clip, spelled as the pack spells it, with its arms (no 'follow')",
          data["clips"].get(loop_clip) == {"scene": "ffa.pump.milk.01", "part": "loop", "arms": arms},
          data["clips"].get(loop_clip))
    check("no nipple-bone tables in the file", not any(k.startswith("TF_Nipple") for k in data["bones"]))
    pack_data = json.load(open(pack, encoding="utf-8"))
    sc = next(s for s in pack_data["scenes"] if s["id"] == "ffa.pump.milk.01")
    loop_node = next(n for n in sc["nodes"] if n["id"] == "loop")
    check("the clip is the Loop node's clip in the written pack", loop_node["stages"][0]["clips"][0] == loop_clip)
    check("only the Loop clip follows (Start and End not ticked)",
          [k for k, v in data["clips"].items() if v.get("scene") == "ffa.pump.milk.01"] == [loop_clip])
    check("the other scene and its clip are kept",
          "ffa.other.01" in data["scenes"] and "OSF/FFA/clips/other.gltf" in data["clips"]
          and data["bones"].get("TF_Other") == {"X": [0, 0, 0.01]})
    check("source: VCO's body morph file, weighted skin, 2 mm",
          data["source"].get("morphs") == "meshes/morphs/human/female/chargen/body/morph.dat"
          and data["source"].get("measure") == "weighted_skin" and data["source"].get("threshold_m") == 0.002
          and data["source"].get("vco"), data["source"])
    check("body: her rig", data.get("body") == her.name)
    check("keys FF wrote itself are kept (_note, offsets)",
          data.get("_note") == "FF test" and data.get("offsets") == {"TF_Nipple_L": {"always": [0.03, 0.03, 0.03]}})
    L, R = data["bones"].get("L_Pecs", {}), data["bones"].get("R_Pecs", {})
    print("L_Pecs", len(L), "morphs:", list(L)[:12])
    check("source: the point is her nipple skin on each side",
          data["source"].get("point") == {"L_Pecs": "TF_Nipple_L", "R_Pecs": "TF_Nipple_R"}, data["source"].get("point"))
    check("many morphs move each nipple (over 20)", len(L) > 20 and len(R) > 20, (len(L), len(R)))
    check("every listed morph moves it more than 2 mm",
          all(Vector(v).length > 0.002 for t in (L, R) for v in t.values()))
    for name in ("VCO_BreastLarge", "VCO_BreastGravity", "VCO_BreastsLowerFullness", "Overweight", "Thin", "Strong"):
        check(f"{name} is in the table", name in L and name in R)
    check("BreastsLarge is not (VCO's body has no such morph)", "BreastsLarge" not in L)
    same_names = set(L) == set(R)
    worst = max((abs(abs(a) - abs(b)), k) for k in L if k in R for a, b in zip(L[k], R[k]))
    check("left and right mirror (same morphs, each axis the same size within 2 mm; VCO's own body is not exact)",
          same_names and worst[0] < 0.002, f"largest difference {worst[0] * 1000:.2f} mm ({worst[1]})")

    # Independent measure for three morphs: a plain loop over her skin, no numpy.
    conv = mfb._converter()
    files, _folder = mfb.morph_files(ctx)
    raw = conv.ImportMorphAsNumpy(files[0][1])
    keys = list(raw["shapeKeys"])
    body = bpy.data.objects[data["source"]["body_mesh"]]
    for bone, skin, table in (("L_Pecs", "TF_Nipple_L", L), ("R_Pecs", "TF_Nipple_R", R)):
        gi = body.vertex_groups[skin].index
        weights = [(v.index, g.weight) for v in body.data.vertices for g in v.groups if g.group == gi and g.weight > 0]
        rest = (her.matrix_world @ her.data.bones[bone].matrix_local).to_3x3().normalized()
        for name in ("VCO_BreastLarge", "Overweight", "VCO_BreastGravity"):
            d = raw["deltaPositions"][keys.index(name)]
            tot = sum(w for _i, w in weights)
            s = Vector((0, 0, 0))
            for i, w in weights:
                s += Vector((float(d[i][0]), float(d[i][1]), float(d[i][2]))) * w
            local = rest.inverted() @ (body.matrix_world.to_3x3().normalized() @ (s / tot))
            gap = (local - Vector(table[name])).length
            check(f"{bone} {name} matches a direct measure within 0.1 mm", gap < 0.0001, f"{gap * 1000:.4f} mm")

    # Written again unchanged: nothing written, no backup.
    baks = [f for f in os.listdir(out) if f.startswith("ffa.morphfollow.json.bak")]
    bpy.ops.scene_forge.scene_write('EXEC_DEFAULT')
    baks2 = [f for f in os.listdir(out) if f.startswith("ffa.morphfollow.json.bak")]
    report = "\n".join(l.body for l in bpy.data.texts["Scene Forge scene"].lines)
    check("first write made a backup of the old file", len(baks) == 1, baks)
    check("written again unchanged: nothing written, no new backup",
          baks2 == baks and "already says this" in report, baks2)

    # Loaded again from the pack: the Loop's tick comes back from the Morph Follow file.
    for st in sd.stages:
        st.follow_chest = False
    sd.scene_pick = "ffa.pump.milk.01"
    bpy.ops.scene_forge.scene_load()
    check("Load Scene ticks Hands follow chest on the Loop only (from the file)",
          [st.follow_chest for st in sd.stages] == [False, True, False], [st.follow_chest for st in sd.stages])

    # The 2.5.53 way (pumps on her nipples in the Loop, nothing ticked) still lists the Loop.
    part("loop")
    attach(pumps["R"], "TF_Nipple_R")
    attach(pumps["L"], "TF_Nipple_L")
    for st in sd.stages:
        st.follow_chest = False
    bpy.ops.scene_forge.scene_write('EXEC_DEFAULT')
    data = json.load(open(mfile, encoding="utf-8"))
    check("pumps on her nipples, nothing ticked: the Loop still follows, same arms",
          data["clips"].get(loop_clip, {}).get("arms") == arms, data["clips"].get(loop_clip))

    # Back in her hands, nothing ticked: the scene is taken out of the file, the other kept.
    attach(pumps["R"], "R_Wrist")
    attach(pumps["L"], "L_Wrist")
    bpy.ops.scene_forge.scene_write('EXEC_DEFAULT')
    data = json.load(open(mfile, encoding="utf-8"))
    check("nothing follows: the scene and its clip are taken out, the other kept",
          "ffa.pump.milk.01" not in data["scenes"] and loop_clip not in data["clips"]
          and "ffa.other.01" in data["scenes"], (list(data["scenes"]), list(data["clips"])))
    import hashlib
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
