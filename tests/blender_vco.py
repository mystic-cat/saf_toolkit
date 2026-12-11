"""Headless Blender 3.6 test of the VCO body import (needs VCO and Starfield Geometry
Bridge installed on this machine; skips with a note if either is missing).

Run (factory settings; LOCALAPPDATA pointed at a scratch folder so the cache lands there):
  set LOCALAPPDATA=<scratch>   (PowerShell: $env:LOCALAPPDATA = '<scratch>')
  "C:\\Program Files\\Blender Foundation\\Blender 3.6\\blender.exe" -b --factory-startup
      --python tests/blender_vco.py -- <scratch folder>
Checks per body: import through the operator, stamp, bone names are game names,
vertex groups all bind, physics bones hidden, the body follows a posed bone, an
exported clip uses game bone names with rest rotations equal to the skeleton .nif's.
"""
import importlib.util
import json
import math
import os
import re
import sys
import traceback

import addon_utils
import bpy

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT = os.path.abspath(argv[0]) if argv else os.path.join(REPO, "tests", "_out")
os.makedirs(OUT, exist_ok=True)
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


def main():
    sys.path.append(os.path.join(os.environ["APPDATA"], "Blender Foundation", "Blender", "3.6", "scripts", "addons"))
    addon = load_addon()
    addon.register()
    gb_ok = any(getattr(m, "bl_info", {}).get("name") == addon.vco_import.GB_NAME for m in addon_utils.modules())
    if gb_ok:
        for m in addon_utils.modules():
            if getattr(m, "bl_info", {}).get("name") == addon.vco_import.GB_NAME:
                addon_utils.enable(m.__name__, default_set=True)
    try:
        folder = addon.vco.find_vco()
    except addon.vco.VcoError as err:
        print("SKIP no VCO:", err)
        return
    if not gb_ok:
        print("SKIP no Geometry Bridge")
        return
    check("VCO found", True, folder)
    check("cache under LOCALAPPDATA", addon.vco_import.default_cache_root().startswith(os.environ["LOCALAPPDATA"]))

    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)

    for key in ("VCO_F", "VCO_M", "VCO_M_ERECT"):
        scene = bpy.context.scene
        # Through the Model Importer, as he uses it: Human > Female / Male > the VCO entry.
        scene.ssf_selected_race = "Human"
        scene.ssf_selected_subfolder = "Female" if key == "VCO_F" else "Male"
        listed = [i[0] for i in addon.utils.get_model_items(None, bpy.context)]
        check(f"{key} listed under Human {scene.ssf_selected_subfolder}", "vco:" + key in listed, listed)
        scene.ssf_selected_model = "vco:" + key
        before = set(bpy.data.objects)
        result = bpy.ops.scene_forge.import_model()
        new = [o for o in bpy.data.objects if o not in before]
        check(f"{key} import", 'FINISHED' in result, f"{len(new)} objects")
        tops = [o for o in new if o.parent is None]
        rigs = [o for o in new if o.type == 'ARMATURE']
        meshes = [o for o in new if o.type == 'MESH']
        check(f"{key} one top, one rig, body hands head", len(tops) == 1 and len(rigs) == 1 and len(meshes) == 3,
              (len(tops), len(rigs), len(meshes)))
        if not (tops and rigs and meshes):
            continue
        top, rig = tops[0], rigs[0]
        check(f"{key} stamped", top.get("ssf_race") == "HumanRace" and top.get("ssf_body", "").startswith("VCO"),
              top.get("ssf_body"))
        names = [b.name for b in rig.data.bones]
        check(f"{key} game bone names", "L_Forearm" in names and "R_Thigh" in names
              and not any(n.endswith((".L", ".R")) for n in names), len(names))
        unbound = [g.name for m in meshes for g in m.vertex_groups if g.name not in names]
        check(f"{key} every vertex group has a bone", not unbound, unbound[:8])
        face = [b for b in rig.data.bones if b.name.startswith("faceBone_")]
        check(f"{key} face bones added, hidden", len(face) == 46 and all(not b.layers[0] for b in face)
              and not rig.data.layers[2], len(face))
        visible = [b for b in rig.data.bones if b.layers[0]]
        longest = max(visible, key=lambda b: b.length)
        check(f"{key} no oversized visible bone", longest.length < 0.4, (longest.name, round(longest.length, 3)))
        check(f"{key} helpers hidden", all(not rig.data.bones[n].layers[0] for n in ("Camera", "CamTargetParent", "AnimObjectA", "C_Waist") if n in rig.data.bones)
              and rig.data.bones["COM"].layers[0] and not rig.data.layers[3])
        tf = [b for b in rig.data.bones if b.name.startswith("TF_")]
        check(f"{key} physics bones on hidden layer", all(not b.layers[0] for b in tf) and not rig.data.layers[1], len(tf))
        text = bpy.data.texts.get(f"{top.name} bones")
        check(f"{key} bone report", text is not None and "bone report" in text.as_string())

        # The body follows a posed bone, and sits around the rig.
        body = [m for m in meshes if "Body" in m.name][0]
        dg = bpy.context.evaluated_depsgraph_get()
        rest = [body.matrix_world @ v.co for v in body.evaluated_get(dg).data.vertices]
        zs = [p.z for p in rest]
        head_z = (rig.matrix_world @ rig.data.bones["C_Head"].head_local).z
        check(f"{key} body stands under the head bone", -0.05 < min(zs) < 0.1 and 1.3 < max(zs) < head_z + 0.1,
              (round(min(zs), 3), round(max(zs), 3), round(head_z, 3)))
        # The upper arm is whatever bone the forearm hangs from (VCO's L_Arm is a helper under the forearm).
        upper = rig.data.bones["L_Forearm"].parent.name
        pb = rig.pose.bones[upper]
        pb.rotation_mode = 'XYZ'
        for frame, angle in ((1, 0.0), (20, -1.0)):
            pb.rotation_euler = (0.0, 0.0, angle)
            pb.keyframe_insert("rotation_euler", frame=frame)
        scene.frame_set(20)
        dg.update()
        posed = [body.matrix_world @ v.co for v in body.evaluated_get(dg).data.vertices]
        moved = sum(1 for a, b in zip(rest, posed) if (a - b).length > 0.02)
        check(f"{key} body follows the arm ({upper})", moved > 300, moved)
        # The head is attached: it follows the neck.
        head = [m for m in meshes if "Head" in m.name][0]
        hrest = [head.matrix_world @ v.co for v in head.evaluated_get(dg).data.vertices]
        hz = [p.z for p in hrest]
        head_bone_z = (rig.matrix_world @ rig.data.bones["C_Head"].head_local).z
        check(f"{key} head mesh spans the head bone", min(hz) < head_bone_z < max(hz) and 0.25 < max(hz) - min(hz) < 0.5,
              (round(min(hz), 3), round(head_bone_z, 3), round(max(hz), 3)))
        npb = rig.pose.bones["C_Neck"]
        npb.rotation_mode = 'XYZ'
        npb.rotation_euler = (0.0, 0.0, 0.6)
        bpy.context.view_layer.update()
        dg.update()
        hposed = [head.matrix_world @ v.co for v in head.evaluated_get(dg).data.vertices]
        hmoved = sum(1 for a, b in zip(hrest, hposed) if (a - b).length > 0.02)
        check(f"{key} head follows the neck", hmoved > 0.8 * len(hrest), (hmoved, len(hrest)))
        npb.rotation_euler = (0.0, 0.0, 0.0)
        scene.frame_set(1)

        # Export: game names, Root without rotation, rest rotations equal the skeleton .nif's.
        scene.ssf_export_target = top.name
        scene.ssf_custom_export_path = OUT
        scene.ssf_export_filename = f"vco_{key.lower()}"
        result = bpy.ops.scene_forge.export_clip()
        path = os.path.join(OUT, f"vco_{key.lower()}.gltf")
        check(f"{key} export", 'FINISHED' in result and os.path.exists(path))
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                clip = json.load(fh)
            nodes = clip["nodes"]
            root = [n for n in nodes if n.get("name") == "Root"]
            check(f"{key} clip Root has no rotation", len(root) == 1 and "rotation" not in root[0])
            cnames = [n.get("name", "") for n in nodes]
            check(f"{key} clip names are game names", "L_Forearm" in cnames
                  and not any(n.endswith((".L", ".R")) for n in cnames))
            check(f"{key} clip has no meshes", not clip.get("meshes"))
            anames = [a.get("name", "") for a in clip["animations"]]
            own = re.sub(r"\.\d+", "", rig.animation_data.action.name)
            check(f"{key} own action first, no other actor's", anames[0] == own and not any(n.startswith("SSF_TMP_") for n in anames), anames)
            driven = {nodes[c["target"]["node"]].get("name", "") for c in clip["animations"][0]["channels"]}
            check(f"{key} no channels on unkeyed TF_ or face bones",
                  not any(n.startswith(("TF_", "faceBone_")) for n in driven))
            check(f"{key} clip carries the face bone nodes", sum(1 for n in cnames if n.startswith("faceBone_")) == 46)
            check(f"{key} body bones still driven", "C_Head" in driven and "L_Forearm" in driven)
            rig_path = [f for f in os.listdir(addon.vco_import.default_cache_root()) if f.startswith("vco-")]
            ref = None
            for d in rig_path:
                p = os.path.join(addon.vco_import.default_cache_root(), d, f"rig_{key.lower()}.gltf")
                if os.path.exists(p):
                    with open(p, encoding="utf-8") as fh:
                        ref = {n["name"]: n for n in json.load(fh)["nodes"]}
            worst = rest_rotation_error(clip, ref, ("C_Head", "C_Spine", "R_Thigh", "L_Forearm", "R_Calf", "C_Neck"))
            check(f"{key} clip rest rotations equal the skeleton", worst is not None and worst < 1e-3, worst)
        for obj in list(bpy.data.objects):
            bpy.data.objects.remove(obj, do_unlink=True)

    # Convert Clips to VCO on a copy of a real SFF-made clip (the FF pack itself is never touched).
    import shutil
    ff = r"D:\Dev\Starfield\mods\fertility-framework-animations\OSF\FFA\clips\xenogrub_mate_f_1.gltf"
    if os.path.isfile(ff):
        work = os.path.join(OUT, "convert")
        os.makedirs(work, exist_ok=True)
        src = os.path.join(work, "xenogrub_mate_f_1.gltf")
        shutil.copyfile(ff, src)
        with open(src, "rb") as fh:
            before_bytes = fh.read()
        result = bpy.ops.scene_forge.convert_clips_to_vco('EXEC_DEFAULT', directory=work,
                                                         files=[{"name": "xenogrub_mate_f_1.gltf"}], body='VCO_F')
        out = os.path.join(work, "xenogrub_mate_f_1_vco.gltf")
        check("convert to VCO Female", 'FINISHED' in result and os.path.isfile(out))
        with open(src, "rb") as fh:
            check("original clip unchanged", fh.read() == before_bytes)
        with open(out, encoding="utf-8") as fh:
            conv = json.load(fh)
        rig_path = [os.path.join(r, f) for r, _d, fs in os.walk(addon.vco_import.default_cache_root())
                    for f in fs if f == "rig_vco_f.gltf"][0]
        with open(rig_path, encoding="utf-8") as fh:
            rig_nodes = {n["name"]: n for n in json.load(fh)["nodes"]}
        arm = [n for n in conv["nodes"] if n["name"] == "L_Arm"][0]
        check("converted clip carries VCO's rest for L_Arm",
              max(abs(a - b) for a, b in zip(arm["rotation"], rig_nodes["L_Arm"]["rotation"])) < 1e-6)
        check("converted clip's Root has no rotation", "rotation" not in [n for n in conv["nodes"] if n["name"] == "Root"][0])
        try:
            again = bpy.ops.scene_forge.convert_clips_to_vco('EXEC_DEFAULT', directory=work,
                                                            files=[{"name": "xenogrub_mate_f_1_vco.gltf"}], body='VCO_F')
            refused = 'CANCELLED' in again
        except RuntimeError:
            refused = True
        check("a converted clip is not converted twice", refused)

    addon.unregister()


def rest_rotation_error(clip, ref, bone_names):
    """Largest difference between a bone's first sampled rotation and the skeleton's rest."""
    if not ref:
        return None
    import base64
    import struct
    nodes = clip["nodes"]
    index = {n.get("name"): i for i, n in enumerate(nodes)}
    buf = clip["buffers"][0]["uri"]
    data = base64.b64decode(buf.split(",", 1)[1])
    worst = 0.0
    found = 0
    anim = clip["animations"][0]
    for ch in anim["channels"]:
        node = ch["target"].get("node")
        if ch["target"]["path"] != "rotation" or nodes[node].get("name") not in bone_names:
            continue
        acc = clip["accessors"][anim["samplers"][ch["sampler"]]["output"]]
        view = clip["bufferViews"][acc["bufferView"]]
        start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
        q = struct.unpack_from("<4f", data, start)
        r = ref[nodes[node]["name"]]["rotation"]
        dot = abs(sum(a * b for a, b in zip(q, r)))
        worst = max(worst, 1.0 - min(1.0, dot))
        found += 1
    return worst if found else None


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)

failed = results.count(False)
print(f"VCO {'PASS' if failed == 0 else 'FAIL'}: {len(results) - failed} passed, {failed} failed")
sys.stdout.flush()
os._exit(1 if failed else 0)
