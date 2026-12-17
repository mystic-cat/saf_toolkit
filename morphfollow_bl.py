"""Morph Follow, Blender side (2.5.54): measure how far each body morph moves the skin a bone carries,
from VCO's own morph file (her Blender body has no shape keys), and write the file FF reads beside the
pack. See morphfollow.py."""
import glob
import importlib
import os
import shutil

import bpy

from . import ba2, morphfollow, scenepack, utils, vco

# The VCO body morph files: the vertices match the body mesh the VCO import makes from the same install.
MORPH_FILES = ("meshes/morphs/human/female/chargen/body/morph.dat",
               "meshes/morphs/human/male/chargen/body/morph.dat")


class MorphProblem(Exception):
    pass


def _converter():
    from . import vco_import
    try:
        gb = vco_import.geometry_bridge()
    except vco_import.ImportProblem as err:
        raise MorphProblem(str(err))
    return importlib.import_module(gb + ".MeshConverter")


def _prefs_path(context, name):
    prefs = utils.get_prefs(context)
    value = getattr(prefs, name, "") if prefs else ""
    return bpy.path.abspath(value) if value else ""


def morph_files(context):
    """[(archive path, cached file path)] of VCO's body morph files, read into the add-on's cache
    (changes when the install changes). Raises MorphProblem."""
    from . import vco_import
    try:
        folder = vco.find_vco(_prefs_path(context, "vco_folder"))
    except vco.VcoError as err:
        raise MorphProblem(str(err))
    cache_root = _prefs_path(context, "cache_folder") or vco_import.default_cache_root()
    sig = vco.install_signature(folder)
    out_dir = os.path.join(cache_root, "morphs", sig)
    archives = ba2.ArchiveSet(sorted(glob.glob(os.path.join(folder, vco.ARCHIVE_GLOB))))
    out = []
    for name in MORPH_FILES:
        dest = os.path.join(out_dir, name.replace("/", "_"))
        if not os.path.isfile(dest):
            try:
                data = archives.read(name)
            except Exception:
                continue
            os.makedirs(out_dir, exist_ok=True)
            with open(dest, "wb") as fh:
                fh.write(data)
        out.append((name, dest))
    if not out:
        raise MorphProblem("VCO's body morph files were not found in its archives")
    return out, folder


def body_mesh(rig, bones, count):
    """Her body mesh: deformed by the rig, holding a vertex group for every bone, `count` vertices."""
    for o in bpy.data.objects:
        if o.type != 'MESH' or len(o.data.vertices) != count:
            continue
        if not any(m.type == 'ARMATURE' and m.object == rig for m in o.modifiers) and o.parent != rig:
            continue
        if all(b in o.vertex_groups for b in bones):
            return o
    return None


def _group(mesh, bone):
    gi = mesh.vertex_groups[bone].index
    idx, w = [], []
    for v in mesh.data.vertices:
        for g in v.groups:
            if g.group == gi and g.weight > 0.0:
                idx.append(v.index)
                w.append(g.weight)
    return idx, w


def skin_of(point):
    """The skin group measured for a chest point: L_Pecs -> TF_Nipple_L (her nipple on that side)."""
    side = point[0] if point.startswith(("L_", "R_")) else point[-1]
    return f"TF_Nipple_{side}"


def measure(context, rig, points):
    """({chest bone: {morph: [x, y, z]}}, source dict): for each chest bone (L_Pecs, R_Pecs), every
    VCO body morph moving her nipple on that side by more than 2 mm at 1.0, as the weighted average
    shift of the skin her TF_Nipple bone carries, in the chest bone's rest frame, metres.
    Raises MorphProblem."""
    import numpy as np
    points = sorted(set(points))
    if rig is None or rig.type != 'ARMATURE':
        raise MorphProblem("no rig for her arms")
    missing = [b for b in points + [skin_of(p) for p in points] if b not in rig.data.bones]
    if missing:
        raise MorphProblem(f"{rig.name} has no bone {', '.join(missing)}")
    bones = [skin_of(p) for p in points]
    files, folder = morph_files(context)
    conv = _converter()
    for name, path in files:
        data = conv.ImportMorphAsNumpy(path)
        if not data:
            continue
        mesh = body_mesh(rig, bones, int(data["numVertices"]))
        if mesh is None:
            continue
        keys = list(data["shapeKeys"])
        deltas = np.asarray(data["deltaPositions"], dtype=np.float64).reshape(len(keys), -1, 3)
        mesh_rot = mesh.matrix_world.to_3x3().normalized()
        out = {}
        for point in points:
            bone = skin_of(point)
            idx, w = _group(mesh, bone)
            if not idx:
                raise MorphProblem(f"no skin on {mesh.name} is weighted to {bone}")
            w = np.asarray(w)
            shift = (deltas[:, idx, :] * w[None, :, None]).sum(axis=1) / w.sum()
            rest = (rig.matrix_world @ rig.data.bones[point].matrix_local).to_3x3().normalized()
            to_bone = np.asarray(rest.inverted() @ mesh_rot)
            local = shift @ to_bone.T
            table = {}
            for k, vec in zip(keys, local):
                if float(np.linalg.norm(vec)) > morphfollow.THRESHOLD_M:
                    table[k] = [round(float(x), 5) for x in vec]
            out[point] = dict(sorted(table.items(), key=lambda kv: -sum(x * x for x in kv[1])))
        source = {"vco": vco.version_label(folder), "morphs": name, "measure": morphfollow.MEASURE,
                  "point": {p: skin_of(p) for p in points},
                  "threshold_m": morphfollow.THRESHOLD_M, "body_mesh": mesh.name}
        return out, source
    raise MorphProblem("no body mesh on the rig matches VCO's body morph file (import the body with the VCO import)")


def arms(rig):
    """{wrist: {"clavicle", "chain": [upper arm, forearm, wrist], "with": chest bone}} for her
    L_Wrist and R_Wrist (L_Clavicle, L_Biceps, L_Forearm, L_Wrist with L_Pecs on her VCO rig)."""
    out = {}
    if rig is None or rig.type != 'ARMATURE':
        return out
    for side in ("L", "R"):
        w = rig.data.bones.get(f"{side}_Wrist")
        pecs = f"{side}_Pecs"
        if w is None or w.parent is None or w.parent.parent is None or w.parent.parent.parent is None \
                or pecs not in rig.data.bones:
            continue
        out[w.name] = {"clavicle": w.parent.parent.parent.name,
                       "chain": [w.parent.parent.name, w.parent.name, w.name], "with": pecs}
    return out


def her_rig(context):
    """The rig whose arms follow: the one carrying a prop, else the human rig with L_Pecs."""
    from . import props_bl
    for root in props_bl.props_in(context.scene):
        rig, _b = props_bl.carrier(root)
        if rig is None:
            for e in props_bl.parts_of(root).values():
                rig = props_bl.rig_for(root, e)
                if rig is not None:
                    break
        if rig is not None:
            return rig
    return next((o for o in context.scene.objects if o.type == 'ARMATURE' and "L_Pecs" in o.data.bones), None)


def _nipple_world(rig, bone):
    pb = rig.pose.bones[bone]
    return rig.matrix_world @ pb.head


def _held(scene, rig, arms_list):
    """[(prop root, nipple bone)] for the props riding a wrist of `arms_list` now."""
    from . import props_bl
    wrists = {a["chain"][-1]: skin_of(a["with"]) for a in arms_list}
    out = []
    for root in props_bl.props_in(scene):
        r, bone = props_bl.carrier(root)
        if r is rig and bone in wrists:
            out.append((root, wrists[bone]))
    return out


def weight_curves(context, rig, clips):
    """{clip spec: weights curve} for the Start and End clips in `clips` (FF, 12-17: the IK fades in as the
    cups reach her nipples and out as they leave, instead of snapping on when the Loop begins).

    The seat is the Loop's first frame: each cup is on its nipple there. For each prop, where her nipple
    sits in the prop's frame at the seat; then every 2 frames of the Start and End, how far her nipple is
    from that spot (the cup-to-nipple distance at the authored size). The farther cup sets the weight.
    The part and frame he had are put back. Returns (curves, notes)."""
    from . import sets_bl
    scene = context.scene
    want = {spec: c for spec, c in clips.items() if c.get("part") in ("in", "out")}
    if not want:
        return {}, []
    notes, curves = [], {}
    shown, frame = sets_bl.shown_part(scene) or "loop", scene.frame_current
    fps = scene.render.fps / scene.render.fps_base
    try:
        sets_bl.show_part(context, "loop")
        loop_act = rig.animation_data.action if rig.animation_data else None
        if loop_act is None or morphfollow.clipsets_part(loop_act.name) != "loop":
            return {}, ["no Loop animation on her rig: the Start and End have no weight curve (1 throughout)"]
        scene.frame_set(int(round(loop_act.frame_range[0])))
        seats = {}
        for spec, c in want.items():
            for root, nip in _held(scene, rig, c["arms"]):
                seats.setdefault(root.name, (root.matrix_world.inverted() @ _nipple_world(rig, nip), nip))
        for spec, c in want.items():
            part = morphfollow.PART_OF_NODE[c["part"]]
            sets_bl.show_part(context, part)
            act = rig.animation_data.action
            a, b = int(round(act.frame_range[0])), int(round(act.frame_range[1]))
            held = [(r, n) for r, n in _held(scene, rig, c["arms"]) if r.name in seats]
            if not held:
                notes.append(f"{c['part']}: no prop in her hands that sits on her nipple in the Loop; no weight curve")
                continue
            frames = list(range(a, b + 1, morphfollow.STEP_FRAMES))
            if frames[-1] != b:
                frames.append(b)
            samples, worst = [], 0.0
            for f in frames:
                scene.frame_set(f)
                d = max((_nipple_world(rig, n) - (r.matrix_world @ seats[r.name][0])).length for r, n in held)
                samples.append(((f - a) / fps, morphfollow.weight_of(d)))
                if f == (b if c["part"] == "in" else a):
                    worst = d
            curves[spec] = morphfollow.curve(samples, c["part"])
            where = "last" if c["part"] == "in" else "first"
            if worst > morphfollow.NEAR_M:
                notes.append(f"{part}: the cups are {worst * 100:.1f} cm from her nipples on the {where} frame; "
                             "the curve is set to 1 there to meet the Loop")
    finally:
        try:
            sets_bl.show_part(context, shown)
        except ValueError:
            pass
        scene.frame_set(frame)
    return curves, notes


def write_for_scene(context, pack_path, scene_dict, chest_parts=(), game_data="", now=None):
    """Write (or update) the Morph Follow file for this scene. Returns (lines for the report,
    problem or ''). Nothing is written when nothing changes."""
    path = morphfollow.file_for(pack_path)
    if scenepack.is_game_folder(path, game_data):
        return [], "the Morph Follow file would be in the game folder; write the repo's pack instead"
    rig = her_rig(context)
    entry, clips, notes = morphfollow.follows(scene_dict, arms(rig), chest_parts)
    try:
        old = morphfollow.read(path)
    except (ValueError, OSError) as err:
        return [], f"{os.path.basename(path)} does not read ({err}); not changed"
    scene_id = scene_dict.get("id", "")
    if not entry:
        if scene_id not in (old.get("scenes") or {}):
            return [], ""
        new = morphfollow.merged(old, scene_id, {}, {})
        lines = [f"Morph Follow: no part of {scene_id} follows her chest now; taken out of {path}"]
    else:
        try:
            bones, source = measure(context, rig, morphfollow.chest_points(entry))
        except MorphProblem as err:
            return [f"NOTE: {n}" for n in notes], f"Morph Follow not written: {err}"
        curves, cnotes = weight_curves(context, rig, clips)
        notes += cnotes
        for spec, w in curves.items():
            clips[spec]["weights"] = w
        new = morphfollow.merged(old, scene_id, entry, clips, bones=bones, body=rig.name, source=source)
        counts = ", ".join(f"{b} {len(t)} morphs" for b, t in bones.items())
        arm_txt = ", ".join(f"{a['chain'][-1]} with {a['with']}" for a in entry["arms"])
        lines = [f"Morph Follow: {', '.join(sorted(clips))}: her arms follow her chest ({arm_txt}; {counts}) in {path}"]
        for spec in sorted(curves):
            w = curves[spec]
            lines.append(f"Morph Follow: {spec.rsplit('/', 1)[-1]} fades: " + ", ".join(f"{t:g}s {v:g}" for t, v in w))
    text = morphfollow.render(new)
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            if fh.read() == text:
                return [f"Morph Follow: {path} already says this; nothing written"] + [f"NOTE: {n}" for n in notes], ""
        bak = scenepack.backup_path(path, now)
        shutil.copy2(path, bak)
        lines.append(f"Backup of the Morph Follow file before: {bak}")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.replace(tmp, path)
    return lines + [f"NOTE: {n}" for n in notes], ""
