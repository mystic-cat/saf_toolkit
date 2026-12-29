"""Check every suggested placement on its own model and mend what can be measured (2.5.97). Run in Blender:

  blender -b --factory-startup --python tools/xeno_check_suggested.py [-- family ...]

Run after tools/xeno_learn_starts.py. For each creature with suggestions in xenoparts/placements.json:
  - the skin: how far the placement's centre sits from the body's skin, against its size. His own saved
    placements are measured the same way first; a suggestion further out or deeper than any of his is moved
    straight along the skin's own direction to his middle value;
  - the middle: every suggestion is put exactly on the body's midline and squared to it, and stays there
    through the step onto the skin (2.5.102, his word: an off-centre Y mound is not for him to fix by eye);
  - the bone: which bones carry the skin under the placement. When the anchor bone carries under a quarter of
    it and one spine, hip, tail or body bone carries over half, the suggestion is moved onto that bone, staying
    where it is. The bone it was first worked out on is kept as "guess_bone" so the learning can run again.
His own saved placements are only read.
"""
import importlib.util
import json
import os
import math
import statistics
import sys

import bpy
from mathutils import Matrix, Vector

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("scene_forge", os.path.join(REPO, "__init__.py"), submodule_search_locations=[REPO])
addon = importlib.util.module_from_spec(spec)
sys.modules["scene_forge"] = addon
spec.loader.exec_module(addon)
addon.register()
xp, xb, utils = addon.xenoparts, addon.xenoparts_bl, addon.utils
scene = bpy.context.scene
ONLY = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def models():
    out = {}
    root = utils.get_templates_dir()
    for race in sorted(os.listdir(root)):
        if race == "Human" or not os.path.isdir(os.path.join(root, race)):
            continue
        for dp, _d, files in os.walk(os.path.join(root, race)):
            for f in files:
                if f.lower().endswith(".gltf"):
                    species = xp.xeno_species(utils.species_of_model(race, os.path.splitext(f)[0]), race)
                    out[species] = (race, os.path.relpath(dp, os.path.join(root, race)), f)
    return out


def bring(race, sub, model):
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    for block in (bpy.data.meshes, bpy.data.armatures, bpy.data.materials, bpy.data.images):
        for item in list(block):
            if item.users == 0:
                block.remove(item)
    scene.ssf_selected_race = race
    if sub != ".":
        scene.ssf_selected_subfolder = sub.replace(os.sep, "/")
    scene.ssf_selected_model = model
    bpy.ops.scene_forge.import_model()
    top = next(o for o in bpy.data.objects if o.parent is None)
    bpy.context.view_layer.update()
    return top, utils.find_armature_in_hierarchy(top)


def size_of(m):
    return sum(abs(v) for v in m.to_scale()) / 3.0


def skin(top, world):
    """(signed distance from the skin, out is positive; the skin's outward direction; the point on the skin)."""
    at = world.translation
    best = None
    for body in xb.body_meshes(top):
        inv = body.matrix_world.inverted()
        ok, near, normal, _f = body.closest_point_on_mesh(inv @ at)
        if not ok:
            continue
        nw = body.matrix_world @ near
        out = (body.matrix_world.to_3x3() @ normal).normalized()
        d = (at - nw).length
        if best is None or d < abs(best[0]):
            best = (d if (at - nw).dot(out) >= 0 else -d, out, nw)
    return best


def shares(top, world):
    share = {}
    at = world.translation
    reach = 0.10 * max(size_of(world), 0.5)
    for body in xb.body_meshes(top):
        names = {g.index: g.name for g in body.vertex_groups}
        local = body.matrix_world.inverted() @ at
        r2 = (reach / max(size_of(body.matrix_world), 1e-6)) ** 2
        for v in body.data.vertices:
            if (v.co - local).length_squared < r2:
                for g in v.groups:
                    share[names[g.group]] = share.get(names[g.group], 0.0) + g.weight
    total = sum(share.values()) or 1.0
    return {n: w / total for n, w in share.items()}


def midline(arm):
    """(the body's sideways direction, where its middle is along it): from the centre bones."""
    side = (arm.matrix_world.to_3x3() @ Vector((1.0, 0.0, 0.0))).normalized()
    mids = sorted((arm.matrix_world @ b.head).dot(side) for b in arm.pose.bones if b.name.startswith("C_"))
    return side, (mids[len(mids) // 2] if mids else (arm.matrix_world.translation).dot(side))


def centred(world, side, mid):
    """The placement put exactly on the body's midline and squared to it: no sideways shift, no lean.
    Returns (the new placement, how far sideways it was in metres, how much it leaned in degrees)."""
    loc, rot, scale = world.decompose()
    off = loc.dot(side) - mid
    basis = rot.to_matrix()
    x, z = basis.col[0].normalized(), basis.col[2].normalized()
    lean = math.degrees(math.acos(min(1.0, abs(x.dot(side)))))
    new_x = side if x.dot(side) >= 0 else -side
    new_z = z - side * z.dot(side)
    if new_z.length < 1e-6:          # it pointed straight sideways: nothing sensible to square it to
        return world, off, lean
    new_z.normalize()
    new_y = new_z.cross(new_x).normalized()
    turn = Matrix((new_x, new_y, new_z)).transposed().to_4x4()
    out = Matrix.Translation(loc - side * off) @ turn @ Matrix.Diagonal(scale).to_4x4()
    return out, off, lean


def carries(name):
    low = name.lower()
    return low.startswith("c_") and any(w in low for w in ("hip", "spine", "tail", "body", "belly", "abdomen", "thorax", "pelvis"))


MODELS = models()
his = {}
if os.path.isfile(xp.placements_path()):
    with open(xp.placements_path(), encoding="utf-8") as fh:
        his = json.load(fh)["placements"]
with open(xp.shipped_path(), encoding="utf-8") as fh:
    doc = json.load(fh)
placed = doc["placements"]

# his own, as the measure of what is right
depth = {"housing": [], "opening": []}
for species in sorted({r["species"] for r in his.values()}):
    if species not in MODELS:
        continue
    try:
        top, arm = bring(*MODELS[species])
        for group in xp.GROUPS:
            rec = his.get(xp.key_of(species, group))
            if rec is None or rec["bone"] not in arm.pose.bones:
                continue
            world = xb.bone_world(arm, rec["bone"]) @ xb._matrix(rec["pair"])
            found = skin(top, world)
            if found:
                depth[group].append(found[0] / size_of(world))
    except Exception as err:      # one odd model must not stop the run
        print("CHECK his", species, "failed:", type(err).__name__, err)
want = {}
for group, values in depth.items():
    values.sort()
    want[group] = (values[0], statistics.median(values), values[-1])
    print("CHECK his %s placements sit %.3f to %.3f of their size from the skin, middle %.3f (%d measured)" % (
        group, values[0], values[-1], want[group][1], len(values)))

moved = anchored = seen = centred_n = 0
report = []
for species in sorted({r["species"] for r in placed.values() if r.get("suggested")}):
    if species not in MODELS or (ONLY and MODELS[species][0] not in ONLY):
        continue
    try:
        top, arm = bring(*MODELS[species])
        for group in xp.GROUPS:
            rec = placed.get(xp.key_of(species, group))
            if rec is None or not rec.get("suggested") or xp.key_of(species, group) in his or rec["bone"] not in arm.pose.bones:
                continue
            seen += 1
            world = xb.bone_world(arm, rec["bone"]) @ xb._matrix(rec["pair"])
            size = size_of(world)
            note = []
            side, middle = midline(arm)
            world, off, lean = centred(world, side, middle)     # his word 12-29: off centre is not for him to eyeball
            if abs(off) > 0.0005 or lean > 0.1:
                note.append("centred on the body (was %.1f mm to one side, leaning %.1f deg)" % (1000 * abs(off), lean))
                centred_n += 1
            found = skin(top, world)
            lo, mid, hi = want[group]
            if found and not (lo <= found[0] / size <= hi):
                again = found
                for _try in range(8):         # the skin curves: step to it until it holds, never leaving the midline
                    world = world.copy()
                    goal = again[2] + again[1] * (mid * size)
                    world.translation = goal - side * (goal.dot(side) - middle)
                    again = skin(top, world)
                    if again is None or lo <= again[0] / size <= hi:
                        break
                note.append("moved onto the skin (was %.2f of its size off, now %.2f)" % (found[0] / size, (again[0] / size) if again else 0.0))
                moved += 1
            share = shares(top, world)
            bone = rec["bone"]
            best = max((n for n in share if carries(n) and n in arm.pose.bones), key=lambda n: share[n], default="")
            if best and best != bone and share.get(bone, 0.0) < 0.25 and share[best] > 0.5:
                rec.setdefault("guess_bone", bone)
                note.append("anchor %s (%.0f%% of the skin) changed to %s (%.0f%%)" % (bone, 100 * share.get(bone, 0.0), best, 100 * share[best]))
                bone = best
                anchored += 1
            if note:
                rec["bone"] = bone
                rec["pair"] = xb._flat(xb.bone_world(arm, bone).inverted() @ world)
                rec["checked"] = "; ".join(filter(None, [rec.get("checked", "")] + note))
                report.append((species, group, rec["checked"]))
                print("CHECK", species, group, rec["checked"])
        sys.stdout.flush()
    except Exception as err:
        print("CHECK", species, "failed:", type(err).__name__, err)
with open(xp.shipped_path(), "w", encoding="utf-8", newline="\n") as fh:
    fh.write(json.dumps(doc, indent=1) + "\n")
print("CHECK DONE: %d suggestions looked at, %d centred, %d moved onto the skin, %d given a better anchor bone" % (seen, centred_n, moved, anchored))
