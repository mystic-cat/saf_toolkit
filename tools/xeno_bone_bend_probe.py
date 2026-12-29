"""Bend the body like a swim stroke; for each candidate bone, how far do the skin points round a piece slip from a piece riding that bone (mm)."""
import importlib.util, os, sys, json, math, bpy
import numpy as np
from mathutils import Matrix, Vector
REPO = "C:/AI/repos/saf_toolkit-scene"
spec = importlib.util.spec_from_file_location("scene_forge", os.path.join(REPO, "__init__.py"), submodule_search_locations=[REPO])
addon = importlib.util.module_from_spec(spec); sys.modules["scene_forge"] = addon; spec.loader.exec_module(addon); addon.register()
xp, xb, utils = addon.xenoparts, addon.xenoparts_bl, addon.utils
scene = bpy.context.scene
P = json.load(open(xp.placements_path(), encoding="utf-8"))["placements"]
for sp in open(os.environ["LIST"]).read().split(","):
    for o in list(bpy.data.objects): bpy.data.objects.remove(o, do_unlink=True)
    scene.ssf_selected_race = "SwimmerA"; scene.ssf_selected_model = sp + ".gltf"
    bpy.ops.scene_forge.import_model()
    top = next(o for o in bpy.data.objects if o.parent is None)
    arm = utils.find_armature_in_hierarchy(top); bpy.context.view_layer.update()
    aw = arm.matrix_world.copy()
    spine = ["C_spine"] + ["C_spine%d" % i for i in range(2, 15)]; spine = [n for n in spine if n in arm.pose.bones]
    spots = {}
    for g in ("housing", "opening"):
        r = P[xp.key_of(sp, g)]
        m = xb.bone_world(arm, r["bone"]) @ xb._matrix(r["pair"])
        size = sum(m.to_scale()) / 3; at = m.translation; pts = []
        for body in xb.body_meshes(top):
            names = {x.index: x.name for x in body.vertex_groups}
            for v in body.data.vertices:
                w = body.matrix_world @ v.co
                if (w - at).length < 0.14 * size:
                    ws = [(names[x.group], x.weight) for x in v.groups if x.weight > 0 and names[x.group] in arm.pose.bones]
                    if ws: pts.append((w.copy(), ws))
        spots[g] = (at.copy(), pts)
    rest = {b.name: (aw @ b.matrix).copy() for b in arm.pose.bones}
    slip = {g: {} for g in spots}
    axis_name = {}
    poses = [("side", 1, 0), ("side", -1, 0), ("side wave", 1, 1), ("up", 1, 0), ("up", -1, 0)]
    for kind, sign, wave in poses:
        for b in arm.pose.bones: b.matrix_basis = Matrix.Identity(4)
        for k, n in enumerate(spine):
            pb = arm.pose.bones[n]
            world_axis = Vector((0, 0, 1)) if kind.startswith("side") else Vector((1, 0, 0))
            local = (aw @ pb.bone.matrix_local).to_3x3().normalized().inverted() @ world_axis
            deg = 8.0 * sign * (math.cos(k * math.pi / 6) if wave else 1)
            pb.rotation_mode = 'QUATERNION'
            pb.matrix_basis = Matrix.Rotation(math.radians(deg), 4, local)
        bpy.context.view_layer.update()
        T = {b.name: (aw @ b.matrix) @ rest[b.name].inverted() for b in arm.pose.bones}
        for g, (at, pts) in spots.items():
            moved = []
            for w, ws in pts:
                tot = sum(x for _n, x in ws); q = Vector((0, 0, 0))
                for n, x in ws: q += (T[n] @ w) * (x / tot)
                moved.append(q)
            cand = set(spine) | {n for _w, ws in pts for n, x in ws if x > 0.3}
            for c in cand:
                d = sum((T[c] @ w - q).length for (w, _), q in zip(pts, moved)) / max(len(pts), 1)
                slip[g].setdefault(c, []).append(d * 1000)
    for g in spots:
        r = P[xp.key_of(sp, g)]
        rank = sorted((round(sum(v) / len(v), 1), c) for c, v in slip[g].items())
        now = next(a for a, c in rank if c == r["bone"])
        print("BEND", json.dumps({"sp": sp, "g": g, "pts": len(spots[g][1]), "now": r["bone"], "slip_now": now, "best": rank[:3]}))
