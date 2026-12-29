"""Pre-place a cover on every creature model of the add-on (2.5.90). Blender 3.6, no window.
For each model: bring it in, put a cover under its hips, size it to the creature (its hip height against
the Siren's), turn Fit Edge to Body on, and keep that as the species' starting placement in
xenoparts/placements.json, marked "proposed" (nobody has looked at it). A picture of each goes to the
pictures folder. A species that has a placement which is not "proposed" (the Siren's proven one) is left alone.

  blender -b --factory-startup --python tools/xeno_batch_place.py -- <pictures folder> [cover key] [race ...]
"""
import importlib.util
import json
import os
import sys

import bpy
from mathutils import Matrix, Vector

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_RACES = ("Human",)
AXES = [Vector(d) for d in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))]
# the Y mound was shaped on the Siren's rear: its place seen from the cover and part's place (the two working
# files' bodies compared, 2.5.91)
Y_FROM_HOUSING = Matrix(((-1.0, 0.0, 0.0, 0.0), (0.0, -0.8065215, -0.5912048, -0.4447554), (0.0, -0.5912048, 0.8065215, -0.1882515), (0.0, 0.0, 0.0, 1.0))).inverted()
SIREN_HIP_HEIGHT = 1.314       # metres, the toolkit's Siren at rest: the size every piece was made at


def load_addon():
    spec = importlib.util.spec_from_file_location("scene_forge", os.path.join(REPO, "__init__.py"), submodule_search_locations=[REPO])
    module = importlib.util.module_from_spec(spec)
    sys.modules["scene_forge"] = module
    spec.loader.exec_module(module)
    return module


def models(root):
    out = []
    for race in sorted(os.listdir(root)):
        folder = os.path.join(root, race)
        if not os.path.isdir(folder) or race in SKIP_RACES:
            continue
        for dirpath, _dirs, files in os.walk(folder):
            sub = os.path.relpath(dirpath, folder)
            for f in sorted(files):
                if f.lower().endswith((".gltf", ".glb")):
                    out.append((race, "" if sub == "." else sub.replace(os.sep, "/"), f))
    return out


def clear():
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    bpy.ops.outliner.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)


def lights(scene):
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    scene.collection.objects.link(cam)
    scene.camera = cam
    cam.data.clip_start = 0.02
    for rot, e in (((2.6, 0.2, 0.5), 3.0), ((2.2, -0.3, -2.2), 2.5), ((0.6, 0.0, 0.0), 1.5)):
        sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", 'SUN'))
        sun.data.energy = e
        sun.rotation_euler = rot
        scene.collection.objects.link(sun)
    return cam


def main():
    args = sys.argv[sys.argv.index("--") + 1:]
    pictures = args[0]
    cover = args[1] if len(args) > 1 else "B1"
    only = set(args[2:])
    os.makedirs(pictures, exist_ok=True)
    addon = load_addon()
    addon.register()
    xp, xb, utils = addon.xenoparts, addon.xenoparts_bl, addon.utils
    scene = bpy.context.scene
    scene.render.engine = 'BLENDER_EEVEE'
    scene.render.resolution_x, scene.render.resolution_y = 700, 540
    scene.world = bpy.data.worlds.new("w")
    scene.world.color = (0.25, 0.25, 0.25)
    path = xp.shipped_path()
    with open(path, encoding="utf-8") as fh:
        placed = json.load(fh)["placements"]
    report = []
    for race, sub, model in models(utils.get_templates_dir()):
        if only and race not in only:
            continue
        clear()
        try:
            scene.ssf_selected_race = race
            if sub:
                scene.ssf_selected_subfolder = sub
            scene.ssf_selected_model = model
            bpy.ops.scene_forge.import_model()
            top = next(o for o in bpy.data.objects if o.parent is None)
            scene.ssf_export_target = top.name
            arm = utils.find_armature_in_hierarchy(top)
            species = xb.species_of(top)
            key = xp.key_of(species, "housing")
            if key in placed and not placed[key].get("proposed"):
                report.append((race, model, species, "kept: placed by hand or proven"))
                continue
            bone = xb.hip_bone(arm)
            if not bone:
                report.append((race, model, species, "skipped: no hip bone"))
                continue
            bpy.context.view_layer.update()
            hips = arm.matrix_world @ arm.pose.bones[bone].head
            low = min((m.matrix_world @ Vector(c)).z for m in xb.body_meshes(top) for c in m.bound_box)
            height = hips.z - low
            size = max(0.3, min(2.5, height / SIREN_HIP_HEIGHT))
            scene.ssf_xeno_cover, scene.ssf_xeno_part, scene.ssf_xeno_state = cover, xp.NONE, "stowed"
            pair = xb.make_pair(bpy.context, top, arm, bone)
            bpy.context.view_layer.update()
            guess = xb.guess_place(bpy.context, top, arm, bone)
            loc, rot, _scale = guess.decompose()
            pair.matrix_world = Matrix.Translation(loc) @ rot.to_matrix().to_4x4() @ Matrix.Scale(size, 4)
            bpy.context.view_layer.update()
            rig = xb.append_piece(bpy.context, xp.piece(xb.library(), cover), pair)
            bpy.context.view_layer.update()
            xb.apply_state(rig, "stowed")
            xb.set_fit(top, rig, True)
            bpy.context.view_layer.update()
            dg = bpy.context.evaluated_depsgraph_get()
            near_skin = held = 0
            for mesh in xb.meshes_of(rig):
                body = xb.fit_body(mesh)
                if body is None:
                    continue
                inv = body.matrix_world.inverted()
                full = mesh.vertex_groups[xb.RIM_GROUP].index
                ev = mesh.evaluated_get(dg)
                for v in mesh.data.vertices:
                    if any(g.group == full and g.weight > 0.99 for g in v.groups):
                        w = mesh.matrix_world @ ev.data.vertices[v.index].co
                        at = inv @ w
                        _ok, near, _n, _f = body.closest_point_on_mesh(at)
                        held += 1
                        if ((body.matrix_world @ near) - w).length < 0.006 * max(size, 1.0):
                            near_skin += 1      # on the skin
                        else:                   # or buried in the body, which is as good: only a point left in the air is a miss
                            inside = 0
                            for d in AXES:
                                ok, _loc, normal, _face = body.ray_cast(at, d)
                                inside += bool(ok and d.dot(normal) > 0.0)
                            near_skin += inside >= 4
            on_skin = (100.0 * near_skin / held) if held else 0.0
            rel = xb.bone_world(arm, bone).inverted() @ pair.matrix_world
            rec = xp.record(species, xp.NONE, xp.NONE, bone, xb._flat(rel), xp.IDENTITY, xp.IDENTITY, fit=True,
                            readable={"pair_in_hip_bone": xb.readable(rel), "hip_height_m": round(height, 4), "edge_on_skin_percent": round(on_skin, 1),
                                      "note": f"pre-placed by tools/xeno_batch_place.py from {race}/{model}; nobody has looked at it"})
            rec["proposed"] = True
            placed[key] = rec
            y = json.loads(json.dumps(rec))      # the Y mound starts at the same spot: only one is on a model at a time
            y.update(group="opening", cover="B5", pair=xb._flat(rel @ Y_FROM_HOUSING))
            y["readable"] = {"note": "starting spot for the Y mound: on the rear, set against the species' cover and part as on the Siren; nobody has looked at it"}
            placed.setdefault(xp.key_of(species, "opening"), y)
            cam = lights(scene)
            at = pair.matrix_world.translation
            fwd = (pair.matrix_world.to_3x3() @ Vector((0, 1, 0))).normalized()
            side = (pair.matrix_world.to_3x3() @ Vector((1, 0, 0))).normalized()
            cam.location = at + (Vector((0, 0, -0.6)) + fwd * 0.4 + side * 0.3) * max(size, 0.6)
            cam.rotation_euler = (at - cam.location).to_track_quat('-Z', 'Y').to_euler()
            name = "".join(c if c.isalnum() else "_" for c in f"{race}_{species}")
            scene.render.filepath = os.path.join(pictures, name + ".png")
            bpy.ops.render.render(write_still=True)
            report.append((race, model, species, "placed: hip bone %s, hip height %.2f m, size %.2f, edge on or under the skin %.0f%%" % (bone, height, size, on_skin)))
        except Exception as err:      # one bad model must not stop the run
            report.append((race, model, "?", "FAILED: %s: %s" % (type(err).__name__, err)))
        print("BATCH", report[-1])
        sys.stdout.flush()
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps({"schema": 2, "placements": placed}, indent=1) + "\n")
    with open(os.path.join(pictures, "report.txt"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(" | ".join(r) for r in report) + "\n")
    print("BATCH DONE: %d models, %d placed, %d failed; %d placements in the file" % (
        len(report), sum(1 for r in report if r[3].startswith("placed")), sum(1 for r in report if r[3].startswith("FAILED")), len(placed)))


main()
