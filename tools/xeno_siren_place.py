"""Work out the Siren's proven placement for the add-on's starting set (2.5.87). Blender 3.6, no window.
The working library's files carry the Siren's body in the part's own frame (REF_Sirens_body), which is the
placement that passed in game. Matching that body onto the toolkit's Siren gives the pair's place on its
hip bone. Writes xenoparts/placements.json.

  blender -b --factory-startup --python tools/xeno_siren_place.py -- <a working library .blend with REF_Sirens_body>
"""
import importlib.util
import json
import os
import sys

import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.kdtree import KDTree

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_addon():
    spec = importlib.util.spec_from_file_location("scene_forge", os.path.join(REPO, "__init__.py"), submodule_search_locations=[REPO])
    module = importlib.util.module_from_spec(spec)
    sys.modules["scene_forge"] = module
    spec.loader.exec_module(module)
    return module


def kabsch(p, q):
    """Rotation and shift taking points p onto q (no size change)."""
    pc, qc = p.mean(0), q.mean(0)
    h = (p - pc).T @ (q - qc)
    u, _s, vt = np.linalg.svd(h)
    d = np.sign(np.linalg.det(vt.T @ u.T))
    r = vt.T @ np.diag([1.0, 1.0, d]) @ u.T
    return r, qc - r @ pc


def main():
    src = sys.argv[sys.argv.index("--") + 1]
    addon = load_addon()
    addon.register()
    xp, xb = addon.xenoparts, addon.xenoparts_bl
    scene = bpy.context.scene
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    with bpy.data.libraries.load(src) as (s, d):
        d.objects = ["REF_Sirens_body"]
    ref = d.objects[0]
    p = np.array([ref.matrix_world @ v.co for v in ref.data.vertices], dtype=float)
    bpy.data.objects.remove(ref)

    scene.ssf_selected_race = "QuadrupedA"
    scene.ssf_selected_model = "Sirens.gltf"
    bpy.ops.scene_forge.import_model()
    top = next(o for o in bpy.data.objects if o.parent is None)
    scene.ssf_export_target = top.name
    arm = addon.utils.find_armature_in_hierarchy(top)
    bone = xb.hip_bone(arm)
    bpy.context.view_layer.update()
    q = np.array([m.matrix_world @ v.co for m in xb.body_meshes(top) for v in m.data.vertices], dtype=float)
    tree = KDTree(len(q))
    for i, co in enumerate(q):
        tree.insert(co, i)
    tree.balance()

    start = xb.guess_place(bpy.context, top, arm, bone)
    r = np.array(start.to_3x3())
    t = np.array(start.translation)
    rms = 0.0
    for _round in range(60):
        moved = p @ r.T + t
        near = [tree.find(Vector(co)) for co in moved]
        dist = np.array([n[2] for n in near])
        keep = dist <= np.percentile(dist, 80)
        r, t = kabsch(p[keep], q[[n[1] for n in near]][keep])
        rms = float(np.sqrt((dist[keep] ** 2).mean()))
    moved = p @ r.T + t
    dist = np.array([tree.find(Vector(co))[2] for co in moved])
    print("SIREN PLACE: %d reference points on %d body points; after the match, median gap %.3f mm, 95%% under %.3f mm, worst %.3f mm (rms of kept %.3f mm)" % (
        len(p), len(q), np.median(dist) * 1000, np.percentile(dist, 95) * 1000, dist.max() * 1000, rms * 1000))
    world = Matrix(r.tolist()).to_4x4()
    world.translation = Vector(t.tolist())
    rel = xb.bone_world(arm, bone).inverted() @ world
    one = xp.IDENTITY
    rec = xp.record("Sirens", xp.NONE, xp.NONE, bone, xb._flat(rel), one, one,
                    readable={"pair_in_hip_bone": xb.readable(rel),
                              "note": "the placement that passed in game on the Siren (kit xenotest24), from the working library's body reference"})
    out = xp.shipped_path()
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps({"schema": 1, "placements": {xp.key_of("Sirens", xp.NONE, xp.NONE): rec}}, indent=1) + "\n")
    print("SIREN PLACE wrote", out, rec["readable"])
    ok = np.percentile(dist, 95) < 0.002
    sys.exit(0 if ok else 1)


main()
