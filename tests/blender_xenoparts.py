"""Headless Blender 3.6 test: xeno parts on a creature (2.5.87).
- the library is in the add-on: 5 covers, 6 parts, 6 colours, each file there;
- Add to Model puts the chosen cover and part on the creature's hip bone, with their bones; the Siren
  gets the placement that passed in game, from the add-on's starting set;
- Stowed and Out pose the pieces differently and key nothing; a colour turns the part's tint;
- moving the pair, Save Placement, Remove, Add again: they come back where they were saved;
- swapping the part keeps the placement; Fit Edge to Body pulls the cover's edge and stops again;
- another species with no saved placement gets them under its own hips;
- a clip export of the creature has no xeno bone in it.
Pictures go to tests/_out/xenoparts/ when SSF_XENO_PICTURES is set.
"""
import importlib.util
import json
import os
import sys
import tempfile

import bpy
from mathutils import Matrix, Vector
from types import SimpleNamespace

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = tempfile.mkdtemp(prefix="ssf_xeno_")
os.environ["SSF_XENO_PLACEMENTS"] = os.path.join(WORK, "cfg", "xeno_placements.json")
os.environ["LOCALAPPDATA"] = WORK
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


class Log:
    """Stands in for a layout: records what the section draws."""

    def __init__(self, log=None):
        self.log = log if log is not None else {"labels": [], "ops": [], "props": []}
        self.active = self.enabled = True
        self.alert = False

    def box(self, **_kw):
        return Log(self.log)

    row = split = column = grid_flow = box

    def separator(self, **_kw):
        pass

    def label(self, text="", **_kw):
        self.log["labels"].append(text)

    def prop(self, _data, name, **_kw):
        self.log["props"].append(name)

    def operator(self, idname, text="", **_kw):
        self.log["ops"].append((idname, text))
        return SimpleNamespace()


def drawn(xb, scene):
    scene["ssf_fold_xeno"] = 0
    for key in list(scene.keys()):
        if key.endswith("xeno"):
            scene[key] = 0
    log = Log()
    xb.draw(log, bpy.context)
    return log.log


def bring(scene, model):
    scene.ssf_selected_race = "QuadrupedA"
    scene.ssf_selected_model = model
    before = set(bpy.data.objects)
    bpy.ops.scene_forge.import_model()
    tops = [o for o in bpy.data.objects if o not in before and o.parent is None]
    scene.ssf_export_target = tops[0].name
    return tops[0]


def picture(name, pair):
    if not os.environ.get("SSF_XENO_PICTURES"):
        return
    out = os.path.join(REPO, "tests", "_out", "xenoparts")
    os.makedirs(out, exist_ok=True)
    scene = bpy.context.scene
    at = pair.matrix_world.translation
    if scene.camera is None:
        cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
        scene.collection.objects.link(cam)
        scene.camera = cam
        sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", 'SUN'))
        sun.data.energy = 3.0
        sun.rotation_euler = (2.4, 0.3, 0.6)
        scene.collection.objects.link(sun)
        sun2 = bpy.data.objects.new("sun2", bpy.data.lights.new("sun2", 'SUN'))
        sun2.data.energy = 2.0
        sun2.rotation_euler = (0.9, 0.0, -0.8)
        scene.collection.objects.link(sun2)
    cam = scene.camera
    side = (pair.matrix_world.to_3x3() @ Vector((1.0, 0.0, 0.0))).normalized()
    cam.data.clip_start = 0.05
    cam.location = at + side * 1.7 + Vector((0.0, 0.0, -0.25))
    cam.rotation_euler = (at - cam.location).to_track_quat('-Z', 'Y').to_euler()
    scene.render.engine = 'BLENDER_EEVEE'
    scene.render.resolution_x, scene.render.resolution_y = 1100, 800
    scene.render.filepath = os.path.join(out, name + ".png")
    bpy.ops.render.render(write_still=True)


def main():
    addon = load_addon()
    addon.register()
    xp, xb = addon.xenoparts, addon.xenoparts_bl
    scene = bpy.context.scene
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)

    lib = xb.library()
    covers, parts = xp.pieces(lib, "cover"), xp.pieces(lib, "part")
    check("the library has 5 covers, 6 parts and 6 colours", (len(covers), len(parts), len(lib["tints"])) == (5, 6, 6),
          (len(covers), len(parts), len(lib["tints"])))
    check("every piece's file is in the add-on", all(os.path.isfile(xp.piece_file(p)) for p in lib["pieces"]))

    top = bring(scene, "Sirens.gltf")
    arm = addon.utils.find_armature_in_hierarchy(top)
    bones_before = len(arm.data.bones)
    scene.ssf_xeno_cover, scene.ssf_xeno_part = "B1", "P1"
    scene.ssf_xeno_state = "out"
    addon.look.is_open = lambda *_a, **_k: True      # the section unfolded
    got = drawn(xb, scene)
    check("before anything is added the section shows the three choosers and Add to Model",
          got["props"] == ["ssf_xeno_cover", "ssf_xeno_part", "ssf_xeno_tint"]
          and [o for o in got["ops"] if o[0] == "scene_forge.xeno_add"] == [("scene_forge.xeno_add", "Add to Model")], got)
    res = bpy.ops.scene_forge.xeno_add()
    got = drawn(xb, scene)
    ops = [o[0] for o in got["ops"]]
    check("with the pieces on, it shows Stowed and Out, the three move buttons, the fit, Save and Remove, and no Add",
          "ssf_xeno_state" in got["props"] and ops.count("scene_forge.xeno_select") == 3 and "scene_forge.xeno_add" not in ops
          and all(n in ops for n in ("scene_forge.xeno_fit", "scene_forge.xeno_save", "scene_forge.xeno_remove"))
          and ("scene_forge.xeno_save", "Save Placement for Sirens") in got["ops"], got["ops"])
    scene.ssf_xeno_part = "P3"
    check("changing a chooser offers Swap to These", ("scene_forge.xeno_add", "Swap to These") in drawn(xb, scene)["ops"])
    scene.ssf_xeno_part = "P1"
    pair = xb.pair_of(arm)
    have = xb.rigs_of(pair)
    check("Add to Model puts a cover and a part on the Siren", res == {'FINISHED'} and set(have) == {"cover", "part"}, res)
    check("the pair rides the hip bone", pair.parent == arm and pair.parent_type == 'BONE' and pair.parent_bone == "C_hips",
          (pair.parent_type, pair.parent_bone))
    check("the creature's own rig is not changed", len(arm.data.bones) == bones_before)
    check("each piece has its own bones and meshes bound to them",
          "XP1_Chain_05" in have["part"].data.bones and "XP1_Open" in have["cover"].data.bones
          and all(any(m.type == 'ARMATURE' and m.object == r for m in o.modifiers) for r in have.values() for o in xb.meshes_of(r)))
    shipped = json.load(open(xp.shipped_path(), encoding="utf-8"))["placements"]["Sirens|NONE|NONE"]
    proven = xb.bone_world(arm, "C_hips") @ xb._matrix(shipped["pair"])
    gap = max(abs(a - b) for ra, rb in zip(pair.matrix_world, proven) for a, b in zip(ra, rb))
    check("the Siren gets the placement that passed in game, from the add-on's starting set", gap < 1e-5, gap)
    picture("siren_B1_P1_guess_out", pair)

    tip = have["part"].pose.bones["XP1_Chain_05"]
    bpy.context.view_layer.update()
    out_tip = (have["part"].matrix_world @ tip.matrix).translation.copy()
    scene.ssf_xeno_state = "stowed"
    bpy.context.view_layer.update()
    stowed_tip = (have["part"].matrix_world @ tip.matrix).translation.copy()
    check("Stowed and Out pose the part differently", (out_tip - stowed_tip).length > 0.05, round((out_tip - stowed_tip).length, 3))
    check("nothing is keyed by the switch", all(r.animation_data is None or r.animation_data.action is None for r in have.values()))
    picture("siren_B1_P1_guess_stowed", pair)
    scene.ssf_xeno_state = "out"

    node = xb.meshes_of(have["part"])[0].data.materials[0].node_tree.nodes[xb.TINT_NODE]
    scene.ssf_xeno_tint = "blue"
    check("a colour turns the part's tint", abs(node.inputs["Hue"].default_value - 0.5) > 0.2, round(node.inputs["Hue"].default_value, 3))
    scene.ssf_xeno_tint = "default"
    check("Default puts it back", abs(node.inputs["Hue"].default_value - 0.5) < 1e-6)

    # his hand: move and size the pair, nudge the part
    pair.matrix_world = Matrix.Translation((0.0, 0.07, 0.03)) @ pair.matrix_world @ Matrix.Scale(1.2, 4)
    have["part"].location = (0.0, 0.01, 0.0)
    bpy.context.view_layer.update()
    placed, part_local = pair.matrix_world.copy(), have["part"].matrix_basis.copy()
    res = bpy.ops.scene_forge.xeno_save()
    path = xp.placements_path()
    saved = json.load(open(path, encoding="utf-8"))["placements"] if os.path.isfile(path) else {}
    check("Save Placement writes one record for Sirens, B1, P1", res == {'FINISHED'} and list(saved) == ["Sirens|B1|P1"], list(saved))
    rec = saved.get("Sirens|B1|P1", {})
    check("the record names the bone, the library sources and readable numbers",
          rec.get("bone") == "C_hips" and rec.get("sources", {}).get("part", "").endswith("part_P1_bulb_hole_v3.blend")
          and abs(rec["readable"]["pair_in_hip_bone"]["scale"][0] - 1.2) < 1e-3, rec.get("readable"))

    scene.ssf_xeno_part = "P3"
    res = bpy.ops.scene_forge.xeno_add()
    have = xb.rigs_of(pair)
    check("swapping the part keeps the placement", res == {'FINISHED'} and have["part"].get(xb.PIECE_KEY) == "P3"
          and (pair.matrix_world.translation - placed.translation).length < 1e-5
          and (have["part"].matrix_basis.translation - part_local.translation).length < 1e-6)
    check("the swapped-out part is gone", len([o for o in bpy.data.objects if o.get(xb.KEY) == "part"]) == 1)

    cover_mesh = next(o for o in xb.meshes_of(have["cover"]) if xb.RIM_GROUP in o.vertex_groups)
    dg = bpy.context.evaluated_depsgraph_get()
    before = [v.co.copy() for v in cover_mesh.evaluated_get(dg).data.vertices]
    res = bpy.ops.scene_forge.xeno_fit()
    dg = bpy.context.evaluated_depsgraph_get()
    after = [v.co.copy() for v in cover_mesh.evaluated_get(dg).data.vertices]
    moved = sum(1 for a, b in zip(before, after) if (a - b).length > 1e-5)
    check("Fit Edge to Body moves the cover's edge points", res == {'FINISHED'} and xb.fit_is_on(have["cover"]) and moved > 100, moved)
    body = cover_mesh.modifiers[xb.FIT_MOD].target
    rim = cover_mesh.vertex_groups[xb.RIM_GROUP].index
    full = [v.index for v in cover_mesh.data.vertices if any(g.group == rim and g.weight > 0.999 for g in v.groups)]
    depths = []
    for i in full[:400]:
        w = cover_mesh.matrix_world @ after[i]
        _ok, near, normal, _f = body.closest_point_on_mesh(body.matrix_world.inverted() @ w)
        depths.append(-(w - body.matrix_world @ near).dot((body.matrix_world.to_3x3() @ normal).normalized()))
    names = {g.index: g.name for g in cover_mesh.vertex_groups}
    opening = [v.index for v in cover_mesh.data.vertices
               if any(names[g.group] in ("XP1_Open", "XP1_Lip_L", "XP1_Lip_R") and g.weight > 0.5 for g in v.groups)]
    shifted = max((before[i] - after[i]).length for i in opening)
    check("the fit leaves the opening's points alone", opening and shifted < 1e-6, (len(opening), shifted))
    pair.matrix_world = Matrix.Translation((0.0, 0.0, -0.08)) @ pair.matrix_world
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    later = [v.co.copy() for v in cover_mesh.evaluated_get(dg).data.vertices]
    check("moved clear of the body with the fit on, the opening keeps its shape",
          max((later[i] - before[i]).length for i in opening) < 1e-6)
    depths = []
    for i in full:
        w = cover_mesh.matrix_world @ later[i]
        _ok, near, normal, _f = body.closest_point_on_mesh(body.matrix_world.inverted() @ w)
        depths.append(-(w - body.matrix_world @ near).dot((body.matrix_world.to_3x3() @ normal).normalized()))
    depths.sort()
    check("moved clear of the body, the full-weight edge points are under the skin, none more than 1 mm in the air",
          depths and depths[0] > -0.001 and depths[len(depths) // 20] > 0.001, (len(depths), round(depths[0], 5), round(depths[len(depths) // 2], 5)) if depths else "")
    pair.matrix_world = Matrix.Translation((0.0, 0.0, 0.08)) @ pair.matrix_world
    bpy.context.view_layer.update()
    picture("siren_B1_P3_moved_fit", pair)
    res = bpy.ops.scene_forge.xeno_save()
    fits = os.listdir(os.path.join(WORK, "cfg", "xeno_fits")) if os.path.isdir(os.path.join(WORK, "cfg", "xeno_fits")) else []
    check("saving with the fit on keeps the fitted shape too", res == {'FINISHED'} and fits == ["Sirens__B1.json"], fits)
    bpy.ops.scene_forge.xeno_fit()
    check("clicking again stops the fit", not xb.fit_is_on(have["cover"]))

    for key in ("B1", "B1p", "B2", "B4", "B5"):
        bpy.ops.scene_forge.xeno_remove()
        scene.ssf_xeno_cover, scene.ssf_xeno_part = key, "P1"
        bpy.ops.scene_forge.xeno_add()
        pair_k = xb.pair_of(arm)
        cover_k = xb.rigs_of(pair_k)["cover"]
        bpy.context.view_layer.update()
        dg = bpy.context.evaluated_depsgraph_get()
        shape0 = {m.name: [v.co.copy() for v in m.evaluated_get(dg).data.vertices] for m in xb.meshes_of(cover_k)}
        outside = {}
        for m in xb.meshes_of(cover_k):
            for i, co in enumerate(shape0[m.name]):
                at = body.matrix_world.inverted() @ (m.matrix_world @ co)
                inside = 0
                for d in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
                    ok, _loc, normal, _f = body.ray_cast(at, d)
                    inside += bool(ok and Vector(d).dot(normal) > 0.0)
                outside[(m.name, i)] = inside < 4
        bpy.ops.scene_forge.xeno_fit()
        pair_k.matrix_world = Matrix.Translation((0.0, 0.02, -0.03)) @ pair_k.matrix_world
        bpy.context.view_layer.update()
        dg = bpy.context.evaluated_depsgraph_get()
        worst_move, moving, pulled = 0.0, 0, 0
        for m in xb.meshes_of(cover_k):
            names_k = {g.index: g.name for g in m.vertex_groups}
            now = [v.co.copy() for v in m.evaluated_get(dg).data.vertices]
            for v in m.data.vertices:
                bones = [(names_k[g.group], g.weight) for g in v.groups if names_k[g.group] not in (xb.RIM_GROUP, xb.FULL_GROUP)]
                total = sum(w for _n, w in bones)
                other = sum(w for n, w in bones if not n.endswith("_Anchor"))
                d = (now[v.index] - shape0[m.name][v.index]).length
                if total > 0 and other / total > 0.1 and outside[(m.name, v.index)]:
                    moving += 1
                    worst_move = max(worst_move, d)
                elif d > 1e-5:
                    pulled += 1
        check(f"{key}: with the fit on and the cover moved, no point outside the body that the opening, lips, flaps or sac hold is pulled; the edge is",
              moving > 0 and worst_move < 1e-6 and pulled > 50, (moving, worst_move, pulled))
    scene.ssf_xeno_cover, scene.ssf_xeno_part = "B1", "P3"
    bpy.ops.scene_forge.xeno_remove()
    bpy.ops.scene_forge.xeno_add()
    pair = xb.pair_of(arm)
    have = xb.rigs_of(pair)

    res = bpy.ops.scene_forge.xeno_remove()
    check("Remove takes every piece off", res == {'FINISHED'} and not [o for o in bpy.data.objects if xb.is_xeno(o)])
    scene.ssf_xeno_part = "P1"
    bpy.ops.scene_forge.xeno_add()
    pair = xb.pair_of(arm)
    have = xb.rigs_of(pair)
    bpy.context.view_layer.update()
    check("Add again puts them back where they were saved",
          (pair.matrix_world.translation - placed.translation).length < 1e-4
          and abs(pair.matrix_world.to_scale()[0] - placed.to_scale()[0]) < 1e-4
          and (have["part"].matrix_basis.translation - part_local.translation).length < 1e-5,
          tuple(round(v, 4) for v in pair.matrix_world.translation))
    scene.ssf_xeno_cover, scene.ssf_xeno_part = "B5", "P2a"
    bpy.ops.scene_forge.xeno_remove()
    bpy.ops.scene_forge.xeno_add()
    pair = xb.pair_of(arm)
    check("another combination on the same species starts from the species' saved place",
          (pair.matrix_world.translation - placed.translation).length < 1e-4)
    picture("siren_B5_P2a_saved_place", pair)

    # the clip export leaves the parts out
    arm.animation_data_create()
    act = bpy.data.actions.new("xeno_test_clip")
    arm.animation_data.action = act
    arm.pose.bones["C_hips"].keyframe_insert("location", frame=1)
    arm.pose.bones["C_hips"].keyframe_insert("location", frame=10)
    out = os.path.join(WORK, "clip.gltf")
    problem = addon.operators.export_actor_gltf(bpy.context, top, out)
    names = []
    for f in os.listdir(WORK):
        if f.lower().endswith((".gltf", ".glb")):
            raw = open(os.path.join(WORK, f), "rb").read()
            names.append((f, b"XP1_" in raw or b"XP2_" in raw or b"Xeno" in raw))
    check("a clip export of the creature has no xeno bone in it", names and not any(bad for _f, bad in names), (problem, names))
    check("the pieces keep their names after the export", xb.pair_of(arm) is not None and len(xb.rigs_of(xb.pair_of(arm))) == 2)

    # a species nobody placed
    other = bring(scene, "Exorunner.gltf")
    arm2 = addon.utils.find_armature_in_hierarchy(other)
    other.location = (0.0, 8.0, 0.0)
    bpy.context.view_layer.update()
    scene.ssf_xeno_cover, scene.ssf_xeno_part = "B2", "P4"
    res = bpy.ops.scene_forge.xeno_add()
    pair2 = xb.pair_of(arm2)
    hips2 = arm2.matrix_world @ arm2.pose.bones[pair2.parent_bone].head
    check("a species with nothing saved gets them under its own hips",
          res == {'FINISHED'} and pair2 is not None and abs(pair2.matrix_world.translation.y - hips2.y) < 0.05
          and pair2.matrix_world.translation.z < hips2.z, tuple(round(v, 3) for v in pair2.matrix_world.translation))
    check("the first creature keeps its own pair", xb.pair_of(arm) is not None and xb.pair_of(arm) != pair2)
    picture("exorunner_B2_P4_guess", pair2)

    addon.unregister()
    print(f"\n{sum(results)}/{len(results)} checks passed")
    sys.exit(0 if all(results) else 1)


try:
    main()
except Exception:
    import traceback
    traceback.print_exc()
    sys.exit(1)
