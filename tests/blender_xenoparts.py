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

import math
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


def bring(scene, model, race="QuadrupedA"):
    scene.ssf_selected_race = race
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
    check("before anything is added the section shows the group switch, the three choosers and Add to Model",
          got["props"] == ["ssf_xeno_group", "ssf_xeno_cover", "ssf_xeno_part", "ssf_xeno_tint"]
          and [o for o in got["ops"] if o[0] == "scene_forge.xeno_add"] == [("scene_forge.xeno_add", "Add to Model")], got)
    res = bpy.ops.scene_forge.xeno_add()
    got = drawn(xb, scene)
    ops = [o[0] for o in got["ops"]]
    check("with the pieces on, it shows Stowed and Out, the three move buttons, the fit, Save and Remove, and no Add",
          "ssf_xeno_state" in got["props"] and ops.count("scene_forge.xeno_select") == 3 and "scene_forge.xeno_add" not in ops
          and all(n in ops for n in ("scene_forge.xeno_fit", "scene_forge.xeno_save", "scene_forge.xeno_remove"))
          and ("scene_forge.xeno_save", "Save Cover and Part for Sirens") in got["ops"], got["ops"])
    # the size sliders (2.5.93, his word): one number each for both, the cover alone, the part alone
    pair_s, rigs_s = xb.pair_of(arm), xb.rigs_of(xb.pair_of(arm))
    before_s = {k: tuple(o.scale) for k, o in (("pair", pair_s), ("cover", rigs_s["cover"]), ("part", rigs_s["part"]))}
    start_s = scene.ssf_xeno_size
    scene.ssf_xeno_size = start_s * 1.5
    scene.ssf_xeno_part_size = 0.8
    scene.ssf_xeno_cover_size = 1.2
    check("the size sliders set both, the cover alone and the part alone",
          abs(xb.size_of(pair_s) - start_s * 1.5) < 1e-5 and abs(xb.size_of(rigs_s["part"]) - 0.8) < 1e-5
          and abs(xb.size_of(rigs_s["cover"]) - 1.2) < 1e-5 and abs(scene.ssf_xeno_part_size - 0.8) < 1e-5,
          (round(xb.size_of(pair_s), 4), round(xb.size_of(rigs_s["cover"]), 4), round(xb.size_of(rigs_s["part"]), 4)))
    rigs_s["part"].scale = (1.0, 2.0, 1.0)
    scene.ssf_xeno_part_size = 2.0
    check("a size slider keeps a stretch made by hand", abs(rigs_s["part"].scale[1] / rigs_s["part"].scale[0] - 2.0) < 1e-5, tuple(rigs_s["part"].scale))
    pair_s.scale, rigs_s["cover"].scale, rigs_s["part"].scale = before_s["pair"], before_s["cover"], before_s["part"]
    check("the panel shows the three size sliders", all(n in got["props"] for n in xb.SIZE_PROPS.values()), got["props"])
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
    shipped = json.load(open(xp.shipped_path(), encoding="utf-8"))["placements"]["Sirens|housing"]
    proven = xb.bone_world(arm, "C_hips") @ xb._matrix(shipped["pair"])
    y_start = json.load(open(xp.shipped_path(), encoding="utf-8"))["placements"]["Sirens|opening"]
    y_spot = xb.bone_world(arm, "C_hips") @ xb._matrix(y_start["pair"])      # the rear, where the Y mound was shaped
    gap = max(abs(a - b) for ra, rb in zip(pair.matrix_world, proven) for a, b in zip(ra, rb))
    check("the Siren gets the placement that passed in game, from the add-on's starting set", gap < 1e-5, gap)
    picture("siren_B1_P1_guess_out", pair)

    tip = have["part"].pose.bones["XP1_Chain_05"]
    bpy.context.view_layer.update()
    out_tip = (have["part"].matrix_world @ tip.matrix).translation.copy()
    scene.ssf_xeno_state = "stowed"
    bpy.context.view_layer.update()
    stowed_tip = (have["part"].matrix_world @ tip.matrix).translation.copy()
    check("Stowed hides the part's meshes and Out shows them again",
          all(m.hide_viewport and m.hide_render for m in xb.meshes_of(have["part"])))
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
    rec = saved.get("Sirens|housing", {})
    check("Save Placement writes the Siren's cover and part: B1 with P1", res == {'FINISHED'} and list(saved) == ["Sirens|housing"]
          and (rec.get("cover"), rec.get("part"), rec.get("group")) == ("B1", "P1", "housing"), list(saved))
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

    def shape(rig):
        bpy.context.view_layer.update()
        dg = bpy.context.evaluated_depsgraph_get()
        return {m.name: [m.matrix_world @ v.co for v in m.evaluated_get(dg).data.vertices] for m in xb.meshes_of(rig)}

    def follows(mesh):
        g = mesh.vertex_groups[xb.RIM_GROUP].index
        return {v.index: next((x.weight for x in v.groups if x.group == g), 0.0) for v in mesh.data.vertices}

    def skin_gap(body, world):
        """How far a world point is from the body's skin."""
        _ok, near, _n, _f = body.closest_point_on_mesh(body.matrix_world.inverted() @ world)
        return (body.matrix_world @ near - world).length

    cover_mesh = next(o for o in xb.meshes_of(have["cover"]) if xb.RIM_GROUP in o.vertex_groups)
    res = bpy.ops.scene_forge.xeno_fit()
    check("Fit Edge to Body turns on, before the cover's bones pose it", res == {'FINISHED'} and xb.fit_is_on(have["cover"])
          and cover_mesh.modifiers[0].name == xb.FIT_MOD and xb.fit_body(cover_mesh) is not None)
    bpy.ops.scene_forge.xeno_fit()
    check("clicking again stops the fit and leaves no nodes behind", not xb.fit_is_on(have["cover"])
          and not [g for g in bpy.data.node_groups if g.name.startswith(xb.FIT_MOD)])

    # every cover, on the body it was shaped on and then lifted and slid: his 12-28 faults
    for key in ("B1", "B1p", "B2", "B4", "B5"):
        bpy.ops.scene_forge.xeno_remove()
        scene.ssf_xeno_group = "opening" if key == "B5" else "housing"
        if key != "B5":
            scene.ssf_xeno_cover, scene.ssf_xeno_part = key, "P1"
        bpy.ops.scene_forge.xeno_add()
        pair_k = xb.pair_of(arm)
        if key in ("B1", "B2", "B4"):      # out: under a mound the part leaves the opening and bends to the front
            scene.ssf_xeno_state = "out"
            bpy.context.view_layer.update()
            part_k = xb.rigs_of(pair_k)["part"]
            run = (part_k.matrix_world @ part_k.pose.bones["XP1_Chain_02"].head) - (part_k.matrix_world @ part_k.pose.bones["XP1_Chain_01"].head)
            out_of_body = run.normalized().dot((pair_k.matrix_world.to_3x3() @ Vector((0.0, 0.0, 1.0))).normalized())
            if key == "B1":
                check("B1 out: the part runs along the belly out of the sheath", out_of_body < 0.5, round(out_of_body, 3))
            else:
                check(f"{key} out: the part comes down out of the opening before it bends forward", out_of_body > 0.7, round(out_of_body, 3))
                cov_k = xb.rigs_of(pair_k)["cover"]
                opened = {pb.name: pb.matrix_basis.copy() for pb in cov_k.pose.bones}
                scene.ssf_xeno_state = "stowed"
                moved = [pb.name for pb in cov_k.pose.bones if max(abs(a - b) for ra, rb in zip(pb.matrix_basis, opened[pb.name]) for a, b in zip(ra, rb)) > 0.02]
                check(f"{key}: the cover is posed open on Out and shut on Stowed", len(moved) >= 1, moved)
            scene.ssf_xeno_state = "stowed"
        pair_k.matrix_world = y_spot if key == "B5" else proven
        cover_k = xb.rigs_of(pair_k)["cover"]
        cover_k.matrix_basis = Matrix.Identity(4)
        xb.set_fit(top, cover_k, False)      # a saved placement may have turned it on
        meshes_k = xb.meshes_of(cover_k)
        check(f"{key}: every mesh of the cover carries the fit's data",
              all(xb.RIM_GROUP in m.vertex_groups and xb.FIT_ATTR in m.data.attributes for m in meshes_k), [m.name for m in meshes_k])
        for state in ("stowed", "out"):
            scene.ssf_xeno_state = state
            off = shape(cover_k)
            bpy.ops.scene_forge.xeno_fit()
            on = shape(cover_k)
            bpy.ops.scene_forge.xeno_fit()
            worst = max((a - b).length for n in off for a, b in zip(off[n], on[n]))
            tear = max(abs((on[m.name][e.vertices[0]] - on[m.name][e.vertices[1]]).length - (off[m.name][e.vertices[0]] - off[m.name][e.vertices[1]]).length)
                       for m in meshes_k for e in m.data.edges)
            check(f"{key} {state}: where the cover was shaped, the fit moves nothing (no dent, no tear)", worst < 2e-4, round(worst, 6))
        scene.ssf_xeno_state = "stowed"
        bpy.ops.scene_forge.xeno_fit()
        base = shape(cover_k)
        up = (pair_k.matrix_world.to_3x3().normalized() @ Vector((0.0, 0.0, 1.0))).normalized()
        lift = pair_k.matrix_world.to_3x3().normalized() @ Vector((0.004, 0.006, 0.03))
        pair_k.matrix_world = Matrix.Translation(lift) @ pair_k.matrix_world
        on = shape(cover_k)
        stays, free_gap, tear = [], 0.0, 0.0
        for m in meshes_k:
            w = follows(m)
            for i, weight in w.items():
                if weight > 0.999 and m.name.split(".")[0].endswith("_Cover"):      # an edge point of the outer layer: it stays on the skin while the cover is lifted off it
                    stays.append(abs((on[m.name][i] - base[m.name][i]).dot(up)))
                elif weight == 0.0 and m.name.split(".")[0].endswith("_Cover"):     # clear of the body: carried with the cover, shape kept
                    free_gap = max(free_gap, ((on[m.name][i] - base[m.name][i]) - lift).length)
            for e in m.data.edges:      # no edge of the mesh stretched by more than the lift itself
                a, b = e.vertices
                tear = max(tear, abs((on[m.name][a] - on[m.name][b]).length - (base[m.name][a] - base[m.name][b]).length))
        stays.sort()
        check(f"{key}: lifted 3 cm and slid, the edge stays on the skin, the rest keeps its shape, nothing tears",
              len(stays) > 50 and stays[len(stays) * 95 // 100] < 0.012 and stays[-1] < 0.022 and free_gap < 2e-4 and tear < 0.035,
              (len(stays), round(stays[len(stays) // 2], 5), round(stays[len(stays) * 95 // 100], 5), round(stays[-1], 5), round(free_gap, 6), round(tear, 4)))
        if len(meshes_k) > 1:      # the flesh inside stays with the skin round it: his 12-28 report on the Y mound
            from mathutils.kdtree import KDTree
            lead_k = next(m for m in meshes_k if m.name.split(".")[0].endswith("_Cover"))
            gaps = []
            for shape_k in (base, on):
                tree = KDTree(len(shape_k[lead_k.name]))
                for i, co in enumerate(shape_k[lead_k.name]):
                    tree.insert(co, i)
                tree.balance()
                gaps.append([tree.find(co)[2] for m in meshes_k if m is not lead_k for co in shape_k[m.name]])
            # where the two layers touch they must not part; further in, the move is smoothed (2.5.98: no pinch)
            seam = max((abs(a - b) for a, b in zip(*gaps) if a < 0.004), default=0.0)
            parted = max(abs(a - b) for a, b in zip(*gaps))
            check(f"{key}: lifted and slid, the inner layer stays with the outer one", seam < 0.003 and parted < 0.010,
                  (round(seam, 5), round(parted, 5)))
        if key == "B1":
            picture("siren_B1_P1_lifted_fit", pair_k)
            res = bpy.ops.scene_forge.xeno_save()
            fits = os.listdir(os.path.join(WORK, "cfg", "xeno_fits")) if os.path.isdir(os.path.join(WORK, "cfg", "xeno_fits")) else []
            check("saving with the fit on keeps the fitted shape too", res == {'FINISHED'} and fits == ["Sirens__B1.json"], fits)
    scene.ssf_xeno_state = "out"
    scene.ssf_xeno_group = "housing"
    xp.save_placement(rec)      # the save inside the loop was a lifted one: put the first one back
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
    scene.ssf_xeno_cover, scene.ssf_xeno_part = "B2", "P2a"
    bpy.ops.scene_forge.xeno_remove()
    bpy.ops.scene_forge.xeno_add()
    pair = xb.pair_of(arm)
    check("another cover and part start from the species' cover and part place", (pair.matrix_world.translation - placed.translation).length < 1e-4)
    got = drawn(xb, scene)
    check("the Y mound is not among the covers, and the saved choice can be loaded back",
          "B5" not in [i[0] for i in xb._items["cover"]] and ("scene_forge.xeno_add", "Load Saved: Slit Sheath + Bulb") in got["ops"], got["ops"])
    scene.ssf_xeno_group = "opening"
    got = drawn(xb, scene)
    check("the Y mound's side shows no cover or part chooser and an Add Y Mound button",
          got["props"] == ["ssf_xeno_group", "ssf_xeno_tint"] and any(o[0] == "scene_forge.xeno_add" and o[1] in ("Add Y Mound", "Load Suggested Y Mound") for o in got["ops"]), got)
    bpy.ops.scene_forge.xeno_add()
    have = xb.rigs_of(pair)
    check("adding the Y mound takes the cover and part off: one at a time, and never a part with it",
          list(have) == ["cover"] and have["cover"].get(xb.PIECE_KEY) == "B5" and len([o for o in bpy.data.objects if o.get(xb.KEY) in xb.KINDS]) == 1)
    check("with none saved the Y mound starts on the rear, where it was shaped", (pair.matrix_world.translation - y_spot.translation).length < 1e-4
          and (pair.matrix_world.translation - proven.translation).length > 0.3,
          tuple(round(v, 4) for v in pair.matrix_world.translation))
    pair.matrix_world = Matrix.Translation((0.0, -0.06, 0.01)) @ pair.matrix_world
    bpy.context.view_layer.update()
    mound = pair.matrix_world.copy()
    bpy.ops.scene_forge.xeno_save()
    saved = json.load(open(os.environ["SSF_XENO_PLACEMENTS"], encoding="utf-8"))["placements"]
    check("the species now keeps two placements: its cover and part, and its Y mound",
          sorted(saved) == ["Sirens|housing", "Sirens|opening"] and (saved["Sirens|opening"]["cover"], saved["Sirens|opening"]["part"]) == ("B5", "NONE")
          and (saved["Sirens|housing"]["cover"], saved["Sirens|housing"]["part"]) == ("B1", "P1"), sorted(saved))
    scene.ssf_xeno_group = "housing"
    res = bpy.ops.scene_forge.xeno_add(saved=True)
    have = xb.rigs_of(pair)
    check("Load Saved brings back the species' cover and part where they were saved",
          res == {'FINISHED'} and (scene.ssf_xeno_cover, scene.ssf_xeno_part) == ("B1", "P1")
          and have["cover"].get(xb.PIECE_KEY) == "B1" and have["part"].get(xb.PIECE_KEY) == "P1"
          and (pair.matrix_world.translation - placed.translation).length < 1e-4
          and (have["part"].matrix_basis.translation - part_local.translation).length < 1e-5)
    scene.ssf_xeno_group = "opening"
    bpy.ops.scene_forge.xeno_add()
    check("and the Y mound comes back where it was saved", (pair.matrix_world.translation - mound.translation).length < 1e-4
          and list(xb.rigs_of(pair)) == ["cover"])
    picture("siren_Y_mound_place", pair)
    scene.ssf_xeno_group = "housing"
    bpy.ops.scene_forge.xeno_add()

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
          res == {'FINISHED'} and pair2 is not None and abs(pair2.matrix_world.translation.y - hips2.y) < 0.6      # the starting spot leans toward the tail, as he places them (2.5.94)
          and pair2.matrix_world.translation.z < hips2.z, tuple(round(v, 3) for v in pair2.matrix_world.translation))
    # creatures with no hip bone ride another bone (2.5.94, his word): the manta its tail, the Heatleech its body
    for race, model, bone in (("MantaA", "Stingray.gltf", "C_tail4"), ("ParasiteA", "Heatleech.gltf", "C_body4"),
                              ("SwimmerA", "Eel.gltf", "C_spine8"), ("SwimmerA", "Grey Shark.gltf", "C_spine8")):   # swimmers: between spine 8 and 9 (2.5.115, his word)
        beast = bring(scene, model, race)
        arm_b = addon.utils.find_armature_in_hierarchy(beast)
        scene.ssf_xeno_group = "housing"
        res_b = bpy.ops.scene_forge.xeno_add()
        pair_b = xb.pair_of(arm_b)
        check(f"{model[:-5]} carries its pieces on {bone}", res_b == {'FINISHED'} and pair_b is not None and pair_b.parent_bone == bone,
              (res_b, pair_b and pair_b.parent_bone))
        if bone == "C_spine8":
            a8, a9 = (arm_b.matrix_world @ arm_b.pose.bones[n].head for n in ("C_spine8", "C_spine9"))
            at_b = pair_b.matrix_world.translation
            along = (a9 - a8).normalized()
            off = abs((at_b - (a8 + a9) / 2.0).dot(along))
            check(f"{model[:-5]}: the pieces start between spine 8 and 9, on the midline", off < (a9 - a8).length and abs(at_b.x) < 1e-3,
                  (round(off, 3), round((a9 - a8).length, 3), tuple(round(v, 3) for v in at_b)))
            scene.ssf_xeno_group = "opening"
            res_o = bpy.ops.scene_forge.xeno_add()
            check(f"{model[:-5]}: the Y Mound goes on too", res_o == {'FINISHED'} and xb.pair_of(arm_b).parent_bone == bone, res_o)
            scene.ssf_xeno_group = "housing"
    # saving hangs the piece on the bone that carries the skin under it, without moving it (2.5.116, his word)
    eel = bring(scene, "Eel.gltf", "SwimmerA")
    arm_e = addon.utils.find_armature_in_hierarchy(eel)
    scene.ssf_xeno_group = "housing"
    bpy.ops.scene_forge.xeno_add()
    pair_e = xb.pair_of(arm_e)
    head = {n: (arm_e.matrix_world @ arm_e.pose.bones[n].head) for n in ("C_spine5", "C_spine6", "C_spine8", "C_spine9")}

    res_e = bpy.ops.scene_forge.xeno_save()
    check("a piece saved where it started keeps its bone", res_e == {'FINISHED'} and pair_e.parent_bone == "C_spine8", pair_e.parent_bone)
    m_e = pair_e.matrix_world.copy()
    m_e.translation.y += head["C_spine6"].y - head["C_spine8"].y
    pair_e.matrix_world = m_e
    bpy.context.view_layer.update()
    res_e = bpy.ops.scene_forge.xeno_save()
    rec_e = xb.placements().get("Eel|housing") or {}
    moved_e = max(abs(pair_e.matrix_world[r][c] - m_e[r][c]) for r in range(4) for c in range(4))
    check("a piece moved up the body and saved is hung on a bone nearer to it", res_e == {'FINISHED'}
          and pair_e.parent_bone in ("C_spine5", "C_spine6") and rec_e.get("bone") == pair_e.parent_bone, (pair_e.parent_bone, rec_e.get("bone")))
    check("and it stays exactly where he put it", moved_e < 1e-5, moved_e)
    bpy.ops.scene_forge.xeno_remove()
    bpy.ops.scene_forge.xeno_add(saved=True)
    back_e = xb.pair_of(arm_e)
    off_e = (back_e.matrix_world.translation - m_e.translation).length
    check("and loads back there, on that bone", back_e.parent_bone == rec_e.get("bone") and off_e < 1e-5, (back_e.parent_bone, off_e))
    left = arm_e.pose.bones[next(b.name for b in arm_e.pose.bones if b.name.startswith("L_"))].name
    check("a left or right bone never carries a middle piece", not xb._can_carry(left) and xb._can_carry("C_hips"), left)
    # a save names the bone that carries it (2.5.96): the pieces ride that bone, not the hip bone
    scene.ssf_export_target = other.name
    spine = next(b.name for b in arm2.pose.bones if "spine" in b.name.lower())
    seen = dict(xb.placements())
    made = xp.record("Exorunner", "B2", "P4", spine, xb._flat(xb.bone_world(arm2, spine).inverted() @ pair2.matrix_world), xp.IDENTITY, xp.IDENTITY)
    xp.save_placement(made)
    spot = pair2.matrix_world.translation.copy()
    bpy.ops.scene_forge.xeno_remove()
    bpy.ops.scene_forge.xeno_add(saved=True)
    pair3 = xb.pair_of(arm2)
    check("a save that names another bone is carried by that bone, at the same spot",
          pair3 is not None and pair3.parent_bone == spine and (pair3.matrix_world.translation - spot).length < 1e-4,
          (pair3 and pair3.parent_bone, spine))
    # the model lists say what is done and what waits for him (2.5.97, his word)
    scene.ssf_selected_race = "QuadrupedA"
    listed = {i[0]: i[1] for i in addon.utils.get_model_items(None, bpy.context)}
    races = {i[0]: i[1] for i in addon.utils.get_race_items(None, bpy.context)}
    check("the model list marks a creature he has saved as done and one with only suggestions as to approve",
          listed.get("Sirens.gltf") == "Sirens  (done)" and listed.get("Nailtail.gltf") == "Nailtail  (to approve)",
          (listed.get("Sirens.gltf"), listed.get("Nailtail.gltf"), xp.status_of("Sirens"), xp.status_of("Nailtail")))
    check("the race list counts the creatures that are done, and leaves the human alone",
          races.get("QuadrupedA", "").startswith("QuadrupedA  (") and races["QuadrupedA"].endswith(" done)") and races.get("Human") == "Human",
          (races.get("QuadrupedA"), races.get("Human")))
    check("the words for each state", [xp.placed_mark({"housing": a, "opening": b}) for a, b in
                                      (("", ""), ("saved", "saved"), ("suggested", "suggested"), ("saved", "suggested"), ("suggested", "saved"), ("saved", ""))]
          == ["not placed", "done", "to approve", "cover done, Y to approve", "cover to approve, Y done", "cover done, Y not placed"])
    check("creatures that share a name in two families keep their placements apart",
          xp.xeno_species("Glider", "HexapodARace") == "Glider (HexapodA)" and xp.xeno_species("Glider", "FlyerA") == "Glider (FlyerA)"
          and xp.xeno_species("Dodo", "BipedA") == "Dodo")
    # a suggestion: Load Suggested brings its cover and part, the button says Approve until he moves it, and saving makes it his
    nail = bring(scene, "Nailtail.gltf")
    arm_n = addon.utils.find_armature_in_hierarchy(nail)
    scene.ssf_xeno_group = "housing"
    rec_n, how_n = xp.find(xb.placements(), "Nailtail", "housing")
    res_n = bpy.ops.scene_forge.xeno_add(saved=True)
    pair_n = xb.pair_of(arm_n)
    got_n = drawn(xb, scene)
    check("Load Suggested puts the suggested cover and part on, and the button offers to approve it",
          how_n == "proposed" and res_n == {'FINISHED'} and xb.rigs_of(pair_n)["cover"].get(xb.PIECE_KEY) == rec_n["cover"]
          and xb.untouched(arm_n, pair_n, rec_n) and any(o[1].startswith("Approve Cover and Part for Nailtail") for o in got_n["ops"]),
          (how_n, res_n, [o for o in got_n["ops"] if o[0] == "scene_forge.xeno_save"]))
    # a saved colour comes back with its placement (2.5.105, his report: it loaded as Default)
    scene.ssf_xeno_tint = "blue"
    bpy.ops.scene_forge.xeno_save()
    scene.ssf_xeno_tint = "default"
    bpy.ops.scene_forge.xeno_add(saved=True)
    pair_n = xb.pair_of(arm_n)
    hues = [m.node_tree.nodes[xb.TINT_NODE].inputs["Hue"].default_value for r in xb.rigs_of(pair_n).values() for o in xb.meshes_of(r)
            for m in o.data.materials if m and xb.TINT_NODE in m.node_tree.nodes]
    check("loading a saved placement brings its saved colour back onto the pieces",
          scene.ssf_xeno_tint == "blue" and pair_n.get(xb.TINT_KEY) == "blue" and hues and all(abs(h - xp.tint_values(xb.library(), "blue")[0]) < 1e-6 for h in hues),
          (scene.ssf_xeno_tint, pair_n.get(xb.TINT_KEY), hues[:2]))
    # Centre on Body (2.5.103, his word: centring by eye is not accurate): on the midline, squared, the rest kept
    import math as _math
    from mathutils import Matrix as _M
    before_c = pair_n.matrix_world.copy()
    pair_n.matrix_world = _M.Translation((0.03, 0.0, 0.0)) @ before_c @ _M.Rotation(_math.radians(6.0), 4, 'Y') @ _M.Rotation(_math.radians(5.0), 4, 'Z')
    bpy.context.view_layer.update()
    res_c = bpy.ops.scene_forge.xeno_centre()
    bpy.context.view_layer.update()
    side_c, mid_c = xb.midline(arm_n)
    _again, off_c, lean_c = xb.centred(pair_n.matrix_world, side_c, mid_c)
    drift = (pair_n.matrix_world.translation - before_c.translation)
    check("Centre on Body puts it on the midline and squares it, without sliding it along the body or resizing it",
          res_c == {'FINISHED'} and abs(off_c) < 1e-5 and lean_c < 0.01 and (drift - side_c * drift.dot(side_c)).length < 1e-4
          and abs(xb.size_of(pair_n) - sum(abs(v) for v in before_c.to_scale()) / 3.0) < 1e-4
          and any(o[0] == "scene_forge.xeno_centre" for o in drawn(xb, scene)["ops"]),
          (res_c, off_c, lean_c, tuple(drift)))
    pair_n.location.x += 0.01
    bpy.context.view_layer.update()
    got_n = drawn(xb, scene)
    check("once he moves it the button says Save", any(o[1].startswith("Save Cover and Part for Nailtail") for o in got_n["ops"]),
          [o for o in got_n["ops"] if o[0] == "scene_forge.xeno_save"])
    bpy.ops.scene_forge.xeno_save()
    check("saving makes it his and the list says so", xp.status_of("Nailtail") == {"housing": "saved", "opening": "suggested"}
          and xp.placed_mark(xp.status_of("Nailtail")) == "cover done, Y to approve", xp.status_of("Nailtail"))
    scene.ssf_export_target = other.name
    check("the Y mound button says what will load", [xb.y_button_text(h) for h in ("saved", "proposed", "")] == ["Load Saved Y Mound", "Load Suggested Y Mound", "Add Y Mound"])
    check("the first creature keeps its own pair", xb.pair_of(arm) is not None and xb.pair_of(arm) != pair2)
    picture("exorunner_B2_P4_guess", pair2)

    # the permanent sheath's part stays in view when stowed (2.5.110, his ruling): shorter, thinner, hanging
    arm_o = addon.utils.find_armature_in_hierarchy(other)
    scene.ssf_xeno_group = "housing"
    if xb.pair_of(arm_o) is not None:
        bpy.ops.scene_forge.xeno_remove()
    seen = {}
    for key in ("B1p", "B1"):
        scene.ssf_xeno_cover, scene.ssf_xeno_part = key, "P1"
        scene.ssf_xeno_state = "out"
        bpy.ops.scene_forge.xeno_add()
        pair_o = xb.pair_of(arm_o)
        scene.ssf_xeno_state = "stowed"
        xb.pose_pair(pair_o, "stowed")
        rigs_o = xb.rigs_of(pair_o)
        part_o, cover_o = rigs_o["part"], rigs_o["cover"]
        first = part_o.pose.bones["XP1_Chain_01"].matrix_basis.to_scale()
        bent = [round(math.degrees(part_o.pose.bones[n].matrix_basis.to_quaternion().angle)) for n in ("XP1_Chain_03", "XP1_Chain_04", "XP1_Chain_05")]
        bpy.context.view_layer.update()
        tip = (part_o.matrix_world @ part_o.pose.bones["XP1_Chain_05"].tail).z - (part_o.matrix_world @ part_o.pose.bones["XP1_Chain_01"].head).z
        seen[key] = (all(not m.hide_viewport for m in xb.meshes_of(part_o)), [round(v, 2) for v in first], bent,
                     [round(v, 2) for v in cover_o.pose.bones["XP1_Open"].matrix_basis.to_scale()], tip < 0)
        scene.ssf_xeno_state = "out"
        xb.pose_pair(pair_o, "out")
        seen[key + " out"] = (all(not m.hide_viewport for m in xb.meshes_of(part_o)), [round(v, 2) for v in part_o.pose.bones["XP1_Chain_01"].matrix_basis.to_scale()])
        bpy.ops.scene_forge.xeno_remove()
    check("stowed in a permanent sheath the part stays in view at half length and 70% thickness, hangs down, and the mouth closes round it; out it is whole again",
          seen["B1p"] == (True, [0.7, 0.5, 0.7], [18, 22, 22], [0.7, 1.0, 0.7], True) and seen["B1p out"] == (True, [1.0, 1.0, 1.0]), seen)
    check("stowed in a slit sheath the part is still hidden", seen["B1"][0] is False and seen["B1 out"][0] is True, seen)

    # posing handles on the part (2.5.111, his word: the part's bones were hard to position and animate)
    scene.ssf_xeno_group = "housing"
    scene.ssf_xeno_cover, scene.ssf_xeno_part = "B1p", "P3"
    scene.ssf_xeno_state = "out"
    bpy.ops.scene_forge.xeno_add()
    pair_h = xb.pair_of(arm_o)
    part_h = xb.rigs_of(pair_h)["part"]

    def tails():
        bpy.context.view_layer.update()
        return [part_h.pose.bones[n].tail.copy() for n in xb.CHAIN]

    def apart(a, b):
        return max((x - y).length for x, y in zip(a, b))

    scene.ssf_xeno_state = "stowed"
    xb.pose_pair(pair_h, "stowed")
    stowed_plain = tails()
    scene.ssf_xeno_state = "out"
    xb.pose_pair(pair_h, "out")
    out_plain = tails()
    check("a part has no handles until asked, and the panel offers them", not xb.has_handles(part_h)
          and any(o[0] == "scene_forge.xeno_handles" and o[1] == "Add Posing Handles" for o in drawn(xb, scene)["ops"]),
          [o for o in drawn(xb, scene)["ops"] if "handles" in o[0]])
    res_h = bpy.ops.scene_forge.xeno_handles(do="pose")
    if bpy.context.active_object and bpy.context.active_object.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    check("Add Posing Handles gives the part a middle and a tip handle and leaves its pose alone",
          res_h == {'FINISHED'} and xb.has_handles(part_h) and apart(tails(), out_plain) < 0.001
          and not any(part_h.data.bones[n].use_deform for n, _b, _c in xb.HANDLES), (res_h, apart(tails(), out_plain)))
    tip = part_h.pose.bones["Handle_Part_Tip"]
    side = Vector((0.04, -0.03, 0.02))
    want_tip = part_h.pose.bones["XP1_Chain_05"].tail + side
    m_tip = tip.matrix.copy(); m_tip.translation = tip.matrix.translation + side
    tip.matrix = m_tip
    moved = tails()
    check("dragging the tip handle bends the part to it, and the first three bones stay with the middle handle",
          (moved[4] - want_tip).length < 0.003 and (moved[2] - out_plain[2]).length < 0.003 and (moved[4] - out_plain[4]).length > 0.03,
          ((moved[4] - want_tip).length, (moved[2] - out_plain[2]).length))
    check("the handles are drawn as the creature's are, and the part's own bones cannot be grabbed",
          part_h.data.display_type == 'OCTAHEDRAL' and all(part_h.data.bones[n].show_wire and not part_h.data.bones[n].hide for n, _b, _c in xb.HANDLES)
          and all(b.hide for b in part_h.data.bones if not b.name.startswith("Handle_")), part_h.data.display_type)
    # a key on the creature keys its part's handles on that frame
    scene.frame_set(7)
    m_tip = tip.matrix.copy(); m_tip.translation = tip.matrix.translation + Vector((0.0, 0.0, 0.01)); tip.matrix = m_tip
    body_bone = arm_o.pose.bones[min(5, len(arm_o.pose.bones) - 1)]
    body_bone.keyframe_insert("location", frame=7)
    bpy.context.view_layer.update()
    act_auto = part_h.animation_data.action if part_h.animation_data else None
    auto = sorted({(fc.data_path.split('"')[1], int(kp.co.x)) for fc in act_auto.fcurves for kp in fc.keyframe_points}) if act_auto else []
    check("a key on the creature keys the part's two handles on that frame", auto == [("Handle_Part_Middle", 7), ("Handle_Part_Tip", 7)], auto)
    part_h.animation_data_clear()
    arm_o.animation_data_clear()
    scene.frame_set(1)
    res_k = bpy.ops.scene_forge.xeno_handles(do="key")
    act_h = part_h.animation_data.action if part_h.animation_data else None
    keyed = sorted({fc.data_path.split('"')[1] for fc in act_h.fcurves}) if act_h else []
    check("Key Part Pose keys the two handles and none of the part's own bones", res_k == {'FINISHED'} and keyed == ["Handle_Part_Middle", "Handle_Part_Tip"], keyed)
    part_h.animation_data_clear()
    scene.ssf_xeno_state = "stowed"
    xb.pose_pair(pair_h, "stowed")
    check("with handles on, Stowed still gives the stowed look, and the handles wait while it holds",
          apart(tails(), stowed_plain) < 0.002 and xb.handles_held(part_h), apart(tails(), stowed_plain))
    scene.ssf_xeno_state = "out"
    xb.pose_pair(pair_h, "out")
    check("and Out gives the out pose back with the handles working again", apart(tails(), out_plain) < 0.002 and not xb.handles_held(part_h), apart(tails(), out_plain))
    m_tip = tip.matrix.copy(); m_tip.translation = tip.matrix.translation + side
    tip.matrix = m_tip
    held = tails()
    flat = xb.baked_pose(bpy.context, part_h, list(xb.CHAIN))
    res_r = bpy.ops.scene_forge.xeno_handles(do="remove")
    check("Remove Handles takes both off and the part keeps its pose as plain bone turns",
          res_r == {'FINISHED'} and not xb.has_handles(part_h) and apart(tails(), held) < 0.001 and part_h.data.display_type == 'STICK'
          and not any(b.hide for b in part_h.data.bones)
          and not any(c.name == xb.HANDLE_IK for n in xb.CHAIN for c in part_h.pose.bones[n].constraints)
          and all((part_h.pose.bones[n].matrix_basis.translation - flat[n].translation).length < 1e-5 for n in xb.CHAIN),
          (res_r, apart(tails(), held)))
    bpy.ops.scene_forge.xeno_remove()

    # a placement squared on the midline loads back exactly (2.5.112: as three angles it came back turned)
    import math as _m
    from mathutils import Euler
    scene.ssf_xeno_cover, scene.ssf_xeno_part = "B1p", "P3"
    bpy.ops.scene_forge.xeno_add()
    pair_q = xb.pair_of(arm_o)
    hard = xb.bone_world(arm_o, pair_q.parent_bone) @ Matrix.LocRotScale(Vector((0.0, 0.9, 0.1)), Euler((_m.radians(-62.6), _m.radians(90.0), _m.radians(14.1)), 'XYZ'), Vector((1.3, 1.3, 1.3)))
    pair_q.matrix_world = hard
    bpy.context.view_layer.update()
    off_q = max(_m.degrees(hard.to_3x3().col[c].angle(pair_q.matrix_world.to_3x3().col[c])) for c in range(3))
    bpy.ops.scene_forge.xeno_save()
    bpy.ops.scene_forge.xeno_remove()
    bpy.ops.scene_forge.xeno_add(saved=True)
    pair_q = xb.pair_of(arm_o)
    bpy.context.view_layer.update()
    back_q = max(_m.degrees(hard.to_3x3().col[c].angle(pair_q.matrix_world.to_3x3().col[c])) for c in range(3))
    check("a placement squared on the midline sits where it is put and loads back exactly", off_q < 0.01 and back_q < 0.01
          and pair_q.rotation_mode == 'QUATERNION', (off_q, back_q))
    bpy.ops.scene_forge.xeno_remove()

    addon.unregister()
    print(f"\n{sum(results)}/{len(results)} checks passed")
    sys.exit(0 if all(results) else 1)


try:
    main()
except Exception:
    import traceback
    traceback.print_exc()
    sys.exit(1)
