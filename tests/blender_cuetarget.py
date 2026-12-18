"""Headless Blender 3.6 test: Save/Export Set writes the cues whoever the Target is (2.5.63).

His juvenile release (12-18) lost its 12 cues because the Target was the Heatleech at the export.
Run on a copy of his heatleech_womb_release.blend (never the file itself), LOCALAPPDATA at a
scratch folder:
    blender.exe -b --factory-startup <copy> --python tests/blender_cuetarget.py"""
import importlib.util
import json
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


def main():
    scratch = os.environ.get("LOCALAPPDATA", "")
    if ("temp" not in scratch.lower() and "scratch" not in scratch.lower()) or not bpy.data.filepath \
            or "animation" in os.path.dirname(bpy.data.filepath).lower():
        print("SKIP: a copy of his file, LOCALAPPDATA at a scratch folder\nRESULT 0/0 passed")
        sys.stdout.flush()
        os._exit(0)
    spec = importlib.util.spec_from_file_location(
        "scene_forge", os.path.join(REPO, "__init__.py"), submodule_search_locations=[REPO])
    addon = importlib.util.module_from_spec(spec)
    sys.modules["scene_forge"] = addon
    spec.loader.exec_module(addon)
    addon.register()
    cb, scene = addon.cues_bl, bpy.context.scene
    out = os.path.join(scratch, "cuetarget")
    os.makedirs(out, exist_ok=True)
    scene.ssf_source_folder = out
    scene.ssf_custom_export_path = out
    scene.ssf_contact_pivot = False
    scene.ssf_set_name, scene.ssf_set_number = "heatleech_release_juvenile", 1
    her, leech = bpy.data.actions["heatleech_release_juvenile_1"], bpy.data.actions["heatleech_release_juvenile_1_x"]
    top = {t: next(o.parent or o for o in scene.objects if o.type == 'ARMATURE' and o.animation_data
                   and o.animation_data.action is a) for t, a in (("her", her), ("leech", leech))}

    def target(who):
        scene.ssf_export_target = top[who].name
        cb.sync_markers(scene)
        return sorted((m.name, m.frame) for m in scene.timeline_markers if addon.cues.cue_id(m.name))

    def export():
        bpy.ops.scene_forge.save_export_set()
        last = json.loads(scene[cb.LAST_KEY])
        return [[(c["at"], c["id"]) for c in last["heatleech_release_juvenile_1_%s.gltf" % s]] for s in ("f_vco", "x")]
    mine = target("her")
    check("his 12 cues are on her animation", len(mine) == 12, len(mine))
    a = export()
    check("Target her: 12 cues", len(a[0]) == 12)
    none = target("leech")
    b = export()
    check("Target the Heatleech, its timeline empty: the same 12 cues on both clips", not none and b[0] == a[0] and b[1] == a[0],
          (len(none), len(b[0]), len(b[1])))
    check("the Heatleech's timeline is still empty after", target("leech") == [])
    check("her cues are still hers", target("her") == mine)
    # the other way round: cues placed on the Heatleech's animation
    target("leech")
    her[cb.KEPT_KEY] = "[]"
    scene.timeline_markers.new("sif.deliver=1", frame=200)
    check("cues placed on the Heatleech: both clips have them", [len(v) for v in export()] == [1, 1])
    target("her")
    check("... with her as the Target too", [len(v) for v in export()] == [1, 1])
    check("... and her own timeline stays empty", target("her") == [])


try:
    main()
except Exception:
    traceback.print_exc()
    check("no exception", False)
print(f"RESULT {sum(results)}/{len(results)} passed")
sys.stdout.flush()
os._exit(0 if results and all(results) else 1)
