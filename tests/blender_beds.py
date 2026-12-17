"""Headless Blender 3.6 test: the bed presets import (2.5.55).

His words (12-17): "the prop model importer didn't include a bed. I need that." Each bed preset is
read from the game's archives (read only, into a scratch cache) and imported by the Geometry Bridge;
the mattress top (highest point in the middle third of the bed) is printed for lining her up.

    blender.exe -b --factory-startup --python tests/blender_beds.py
LOCALAPPDATA pointed at a scratch folder. Needs Starfield's archives and the Geometry Bridge add-on.
"""
import addon_utils
import importlib.util
import os
import sys
import traceback

import bpy
from mathutils import Vector

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOPS = {"BED_DOUBLE": 0.62, "BED_SINGLE": 0.60, "BED_SHIP": 0.60, "BED_LUXURY": 0.61, "BED_FUTON": 0.10}
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + ((": " + str(detail)) if detail != "" else ""))
    sys.stdout.flush()


def main():
    scratch = os.environ.get("LOCALAPPDATA", "")
    if "temp" not in scratch.lower() and "scratch" not in scratch.lower():
        print("SKIP: LOCALAPPDATA must point at a scratch folder\nRESULT 0/0 passed"); sys.stdout.flush()
        os._exit(0)
    gb = next((m.__name__ for m in addon_utils.modules()
               if getattr(m, "bl_info", {}).get("name") == "Starfield Geometry Bridge"), None)
    if gb is None:
        print("SKIP: the Geometry Bridge add-on is not installed\nRESULT 0/0 passed"); sys.stdout.flush()
        os._exit(0)
    addon_utils.enable(gb, default_set=False)
    spec = importlib.util.spec_from_file_location(
        "scene_forge", os.path.join(REPO, "__init__.py"), submodule_search_locations=[REPO])
    addon = importlib.util.module_from_spec(spec)
    sys.modules["scene_forge"] = addon
    spec.loader.exec_module(addon)
    addon.register()
    pb = addon.props_bl
    cache = os.path.join(scratch, "beds-cache")
    items = [k for k, _n, _d in pb._preset_items(None, None)]
    for key, top_want in TOPS.items():
        label, nif, role, pid, form = pb.PRESETS[key]
        check(f"{label}: offered in the importer, a reference, no form", key in items and role == 'REFERENCE' and not form)
        root = pb.import_prop(bpy.context, nif, role, pid, form, cache)
        bpy.context.view_layer.update()
        meshes = [o for o in root.children_recursive if o.type == 'MESH']
        pts = [o.matrix_world @ v.co for o in meshes for v in o.data.vertices]
        lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
        hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
        cx, cy, wx, wy = (lo.x + hi.x) / 2, (lo.y + hi.y) / 2, (hi.x - lo.x) / 6, (hi.y - lo.y) / 6
        top = max(p.z for p in pts if abs(p.x - cx) < wx and abs(p.y - cy) < wy)
        print(f"{label}: {hi.x - lo.x:.2f} x {hi.y - lo.y:.2f} m, floor {lo.z:.3f}, mattress top {top:.3f} m, "
              f"highest {hi.z:.3f} m, {len(pts)} vertices")
        check(f"{label}: imports as one prop with geometry, standing on the floor",
              pb.is_prop(root) and len(pts) > 500 and abs(lo.z) < 0.01, (len(pts), round(lo.z, 3)))
        check(f"{label}: mattress top {top:.3f} m (as written in the report: {top_want})", abs(top - top_want) < 0.01)
        for o in [root] + list(root.children_recursive):
            bpy.data.objects.remove(o, do_unlink=True)


try:
    main()
except Exception:
    traceback.print_exc()
    check("no exception", False)
print(f"RESULT {sum(results)}/{len(results)} passed")
sys.stdout.flush()
os._exit(0 if results and all(results) else 1)
