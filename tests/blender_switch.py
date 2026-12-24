"""Headless Blender 3.6 test of Switch Rig to VCO on a COPY of a real SFF Body .blend
(needs VCO and Starfield Geometry Bridge; skips if either or the .blend is missing).

Run:
  "C:\\Program Files\\Blender Foundation\\Blender 3.6\\blender.exe" -b --factory-startup
      --python tests/blender_switch.py -- <scratch folder> [<source .blend>]
The source .blend is copied into the scratch folder first; only the copy is opened.
Checks: the switch saves under a new name and refuses the open file's own name, the copy
on disk is unchanged, the old actor is kept hidden, every shared bone keeps its world
turn on every frame, and the exported clip matches the clip converter's result (kept in
tests/ref_retarget.py as an independent reference) bone for bone.
"""
import hashlib
import importlib.util
import json
import math
import os
import shutil
import sys
import traceback

import addon_utils
import bpy

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "tests"))
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT = os.path.abspath(argv[0]) if argv else os.path.join(REPO, "tests", "_out")
SOURCE = argv[1] if len(argv) > 1 else r"D:\Dev\Starfield\work\animation\Animations\Xenogrub_Female_Mate_1.blend"
if not os.path.isfile(SOURCE):  # his old files moved to Animations\Old (12-15); only a copy is used
    SOURCE = os.path.join(os.path.dirname(SOURCE), "Old", os.path.basename(SOURCE))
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


def digest(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def export(addon, top, folder, name):
    scene = bpy.context.scene
    scene.ssf_export_target = top.name
    scene.ssf_custom_export_path = folder
    scene.ssf_clip_naming = 'OWN'
    scene.ssf_export_filename = name
    scene.ssf_contact_pivot = False
    result = bpy.ops.scene_forge.export_clip()
    return 'FINISHED' in result, os.path.join(folder, name + ".gltf")


def sample_rotations(gltf):
    """{node name: [(t, quat xyzw)]} from the first animation."""
    import contact
    cache = {}
    nodes = gltf["nodes"]
    anim = gltf["animations"][0]
    out = {}
    for ch in anim["channels"]:
        if ch["target"]["path"] != "rotation":
            continue
        s = anim["samplers"][ch["sampler"]]
        times = contact.read_accessor(gltf, s["input"], cache)
        vals = contact.read_accessor(gltf, s["output"], cache)
        out[nodes[ch["target"]["node"]]["name"]] = list(zip([t[0] if isinstance(t, (list, tuple)) else t for t in times], vals))
    return out


def qangle(a, b):
    dot = abs(sum(x * y for x, y in zip(a, b)))
    na = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(x * x for x in b))
    dot = min(1.0, dot / na)
    return math.degrees(2.0 * math.acos(dot))


def main():
    sys.path.append(os.path.join(os.environ["APPDATA"], "Blender Foundation", "Blender", "3.6", "scripts", "addons"))
    addon = load_addon()
    addon.register()
    gb = [m for m in addon_utils.modules() if getattr(m, "bl_info", {}).get("name") == addon.vco_import.GB_NAME]
    if not gb:
        print("SKIP no Geometry Bridge")
        return
    addon_utils.enable(gb[0].__name__, default_set=True)
    try:
        addon.vco.find_vco()
    except addon.vco.VcoError as err:
        print("SKIP no VCO:", err)
        return
    if not os.path.isfile(SOURCE):
        print("SKIP no source .blend:", SOURCE)
        return

    copy = os.path.join(OUT, "switch_copy.blend")
    saved = os.path.join(OUT, "switch_copy_VCO.blend")
    for p in (copy, saved):
        if os.path.exists(p):
            os.remove(p)
    shutil.copyfile(SOURCE, copy)
    bpy.ops.wm.open_mainfile(filepath=copy)
    before = digest(copy)

    rigs = [o for o in bpy.data.objects if o.type == 'ARMATURE' and len(o.data.bones) > 100]
    check("one human rig in the file", len(rigs) == 1, [r.name for r in rigs])
    old_rig = rigs[0]
    old_top = addon.operators.top_of(old_rig)
    old_top_name = old_top.name
    old_action_name = old_rig.animation_data.action.name
    old_keys = sum(len(fc.keyframe_points) for fc in old_rig.animation_data.action.fcurves)

    clips = os.path.join(OUT, "switch_clips")
    os.makedirs(clips, exist_ok=True)
    ok, old_clip = export(addon, old_top, clips, "before")
    check("export before the switch", ok)

    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    # Select the creature, as he did on Birth_1: the switch must still pick the human actor.
    creatures = [o for o in bpy.context.scene.objects if o.parent is None and o != old_top
                 and addon.utils.find_armature_in_hierarchy(o) is not None]
    creature_top = creatures[0] if creatures else None
    creature_action = None
    if creature_top:
        crig = addon.utils.find_armature_in_hierarchy(creature_top)
        creature_action = crig.animation_data.action.name if crig.animation_data and crig.animation_data.action else None
    bpy.context.view_layer.objects.active = creature_top or old_top
    bpy.context.scene.ssf_export_target = (creature_top or old_top).name     # 2.5.84: the Target is switched
    print("selected:", (creature_top or old_top).name)

    # Refuses to write over the open file.
    try:
        r = bpy.ops.scene_forge.switch_rig_to_vco('EXEC_DEFAULT', filepath=copy, body='VCO_F')
        refused = 'CANCELLED' in r
    except RuntimeError:
        refused = True
    check("refuses to overwrite the open file", refused)
    check("nothing changed by the refusal", old_rig.name in bpy.data.objects and digest(copy) == before)

    r = bpy.ops.scene_forge.switch_rig_to_vco('EXEC_DEFAULT', filepath=saved, body='VCO_F')
    check("switch finished", 'FINISHED' in r)
    print("summary:", addon.rigswitch.LAST_SUMMARY)
    check("saved under the new name", os.path.isfile(saved) and os.path.normcase(bpy.data.filepath) == os.path.normcase(saved),
          bpy.data.filepath)
    check("the original copy on disk is unchanged", digest(copy) == before)
    if creature_top:
        crig = addon.utils.find_armature_in_hierarchy(creature_top)
        check("the creature is left alone (visible, own action)",
              creature_top.name in bpy.context.view_layer.objects
              and crig.animation_data.action is not None and crig.animation_data.action.name == creature_action,
              creature_action)

    new_top = bpy.data.objects.get(old_top_name)
    check("new actor takes the old name", new_top is not None and "ssf_body" in new_top, new_top and dict(new_top.items()).keys())
    new_rig = addon.utils.find_armature_in_hierarchy(new_top)
    check("new actor stands where the old one did",
          max(abs(a - b) for ra, rb in zip(new_top.matrix_world, old_top.matrix_world) for a, b in zip(ra, rb)) < 1e-6)
    act = new_rig.animation_data.action if new_rig.animation_data else None
    check("new rig plays the action under its old name", act is not None and act.name == old_action_name, act and act.name)
    old_act = bpy.data.actions.get(old_action_name + addon.rigswitch.OLD_SUFFIX)
    check("old action kept as '<name> SFF' with a fake user", old_act is not None and old_act.use_fake_user)
    new_keys = sum(len(fc.keyframe_points) for fc in act.fcurves)
    frames_old = {k.co.x for fc in old_act.fcurves for k in fc.keyframe_points}
    frames_new = {k.co.x for fc in act.fcurves for k in fc.keyframe_points}
    check("keys only on the frames the old rig had keys", frames_new <= frames_old, (len(frames_new), len(frames_old)))
    print("keys old/new:", old_keys, new_keys)
    handle_types = {k.handle_left_type for fc in act.fcurves for k in fc.keyframe_points}
    print("handle types on the new keys:", handle_types)
    coll = bpy.data.collections.get(addon.rigswitch.OLD_COLLECTION)
    check("old actor kept in the hidden collection", coll is not None and old_rig.name in coll.objects and old_top in coll.objects[:])
    lc = addon.rigswitch._find_layer_collection(bpy.context.view_layer.layer_collection, coll)
    check("hidden collection excluded from the view layer", lc is not None and lc.exclude)

    lc.exclude, coll.hide_viewport = False, False  # Blender only updates rigs it shows
    bpy.context.view_layer.update()
    m = addon.rigswitch.measure(bpy.context, old_rig, new_rig, old_act, act)
    lc.exclude, coll.hide_viewport = True, True
    check("every shared bone keeps its world turn on every frame (< 0.05 deg)", m["max_degrees"] < 0.05, m)
    check("head, wrists, feet, hips land within 1 cm", m["max_metres"] < 0.01, m)

    ok, new_clip = export(addon, new_top, clips, "after")
    check("export after the switch", ok)
    ref_clip = os.path.join(clips, "reference.gltf")
    import contact
    import ref_retarget
    rig_path = [os.path.join(r, f) for r, _d, fs in os.walk(addon.vco_import.default_cache_root())
                for f in fs if f == "rig_vco_f.gltf"][0]
    ref_retarget.retarget_file(old_clip, ref_clip, rig_path, contact)
    with open(new_clip, encoding="utf-8") as fh:
        got = json.load(fh)
    with open(ref_clip, encoding="utf-8") as fh:
        ref = json.load(fh)
    a, b = sample_rotations(got), sample_rotations(ref)
    if a is None or b is None:
        check("clip comparison available", False, "contact has no accessor reader")
    else:
        worst, where = 0.0, None
        for name, keys in b.items():
            if name not in a or name.startswith(("TF_", "faceBone_")):
                continue
            mine = dict((round(t, 4), q) for t, q in a[name])
            for t, q in keys:
                k = round(t, 4)
                if k in mine:
                    d = qangle(mine[k], q)
                    if d > worst:
                        worst, where = d, (name, t)
        check("exported clip matches the clip converter's result (< 0.05 deg)", worst < 0.05, (round(worst, 4), where))
        missing = sorted(n for n in b if n not in a and not n.startswith(("TF_", "faceBone_")))
        print("in the reference clip, not in the switched clip:", missing)

    # The saved file reopens as a VCO file.
    bpy.ops.wm.open_mainfile(filepath=saved)
    top2 = bpy.data.objects.get(old_top_name)
    check("saved file reopens with the VCO actor and its action",
          top2 is not None and "ssf_body" in top2
          and addon.utils.find_armature_in_hierarchy(top2).animation_data.action.name == old_action_name)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        results.append(False)
    print(f"RESULT {sum(results)}/{len(results)}")
