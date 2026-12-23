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


def young_link(scene, her):
    """(young rig, point object, point bone, nipple bone) for her TF_Nipple link that follows another
    rig (the grub's mouth, the leech's head; through the link's pivot when it has one), else None."""
    from . import track_bl
    if her is None:
        return None
    for rig, pb, con in track_bl.links(scene):
        if rig is not her or not pb.name.startswith("TF_Nipple_"):
            continue
        obj, bone = track_bl.held_point(con, pb)
        young = obj if obj is not None and obj.type == 'ARMATURE' else (
            utils.find_armature_in_hierarchy(obj) if obj is not None else None)
        if young is not None and young is not her:
            return young, obj, bone, pb.name
    return None


def chest_chain(rig, pec):
    """Her bones from under Root down to the pec's parent, in order (COM .. C_Chest on her VCO rig)."""
    out, b = [], rig.data.bones[pec].parent
    while b is not None:
        out.insert(0, b.name)
        b = b.parent
    return [n for n in out if n != "Root"]


def young_bone(pack_path, scene_dict, young_idx):
    """(bone, parents): the young's top bone under Root in its written clip (COM), else "COM", and its
    bones between Root and it (none: it is the top bone)."""
    import json
    for node in scene_dict.get("nodes", []) or []:
        stages = node.get("stages") or []
        cl = (stages[0].get("clips") if stages and isinstance(stages[0], dict) else None) or []
        if young_idx >= len(cl):
            continue
        ref = morphfollow._clip_path(cl[young_idx])
        try:
            with open(scenepack.clip_file(pack_path, ref), encoding="utf-8") as fh:
                g = json.load(fh)
        except (OSError, ValueError):
            continue
        names = [n.get("name", "") for n in g.get("nodes", [])]
        if "Root" in names:
            kids = g["nodes"][names.index("Root")].get("children", [])
            if len(kids) == 1:
                return names[kids[0]], []
    return "COM", []


def unkeyed_young(pack_path, y_clips):
    """The young's clip specs whose written file has no translation keys on its follow bone (2.5.60)."""
    import json
    from . import contact
    out = []
    for spec, c in sorted(y_clips.items()):
        y = c.get("young")
        if not y:
            continue
        try:
            with open(scenepack.clip_file(pack_path, spec), encoding="utf-8") as fh:
                g = json.load(fh)
        except (OSError, ValueError):
            out.append(spec)
            continue
        if not contact.keyed(g, y["bone"]):
            out.append(spec)
    return out


def role_indices(scene_dict, young):
    """(her role index, the young's role index): the young's role is the one whose clips are named for
    the young's animations (actor suffix _x), hers the first other one."""
    from . import clipsets
    ad = young.animation_data
    actor = clipsets.parse(ad.action.name).actor if ad and ad.action else ""
    roles = scene_dict.get("roles", []) or []
    for node in scene_dict.get("nodes", []) or []:
        stages = node.get("stages") or []
        cl = (stages[0].get("clips") if stages and isinstance(stages[0], dict) else None) or []
        for i, c in enumerate(cl):
            stem = os.path.splitext(os.path.basename(morphfollow._clip_path(c)))[0]
            if actor and clipsets.parse(stem).actor == actor:
                her = next((j for j in range(len(roles) or len(cl)) if j != i), 0)
                return her, i
    return 0, (1 if len(roles) > 1 else -1)


def young_curves(context, her, link, clips):
    """({young clip spec: weights}, notes) for the young's Start and End clips: 1 where its linked point
    is on her nipple, 0 at 10 cm or more, smoothstep between (FF, 12-18), measured against the Loop's
    first frame (the seat, where the link holds her nipple on it). The part and frame are put back."""
    from . import sets_bl, track_bl
    scene = context.scene
    young, obj, bone, nip = link
    want = {spec: c for spec, c in clips.items() if "young" in c and c.get("part") in ("in", "out")}
    if not want:
        return {}, []
    notes, curves = [], {}
    shown, frame = sets_bl.shown_part(scene) or "loop", scene.frame_current
    fps = scene.render.fps / scene.render.fps_base

    def nipple():
        return track_bl.target_matrix(context, her, nip).translation

    def point():
        return track_bl.target_matrix(context, obj, bone)

    def show(part):
        sets_bl.show_part(context, part)
        track_bl.sync(scene)
        context.view_layer.update()

    try:
        show("loop")
        loop_act = young.animation_data.action if young.animation_data else None
        if loop_act is None or morphfollow.clipsets_part(loop_act.name) != "loop":
            return {}, ["no Loop animation on the young: its Start and End have no weight curve (1 throughout)"]
        scene.frame_set(int(round(loop_act.frame_range[0])))
        context.view_layer.update()
        seat = point().inverted() @ nipple()
        for spec, c in want.items():
            part = morphfollow.PART_OF_NODE[c["part"]]
            show(part)
            act = young.animation_data.action
            a, b = int(round(act.frame_range[0])), int(round(act.frame_range[1]))
            frames = list(range(a, b + 1, morphfollow.STEP_FRAMES))
            if frames[-1] != b:
                frames.append(b)
            samples, meet = [], 0.0
            for f in frames:
                scene.frame_set(f)
                context.view_layer.update()
                d = (nipple() - point() @ seat).length
                samples.append(((f - a) / fps, morphfollow.weight_of(d)))
                if f == (b if c["part"] == "in" else a):
                    meet = d
            curves[spec] = morphfollow.curve(samples, c["part"])
            if meet > morphfollow.NEAR_M:
                where = "last" if c["part"] == "in" else "first"
                notes.append(f"{part}: the young is {meet * 100:.1f} cm from her nipple on the {where} frame; "
                             "the curve is set to 1 there to meet the Loop")
    finally:
        try:
            show(shown)
        except ValueError:
            pass
        scene.frame_set(frame)
    return curves, notes


def write_for_scene(context, pack_path, scene_dict, chest_parts=(), young_parts=(), game_data="", now=None):
    """Write (or update) the Morph Follow file for this scene. Returns (lines for the report,
    problem or ''). Nothing is written when nothing changes."""
    path = morphfollow.file_for(pack_path)
    if scenepack.is_game_folder(path, game_data):
        return [], "the Morph Follow file would be in the game folder; write the pack in your own work folder instead"
    rig = her_rig(context)
    entry, clips, notes = morphfollow.follows(scene_dict, arms(rig), chest_parts)
    link, y_entry, unkeyed = None, {}, []
    if young_parts:
        link = young_link(context.scene, rig)
        if link is None:
            notes.append("Young follows chest is ticked but her TF_Nipple bones have no Bone Track link to "
                         "another rig; the young does not follow")
        else:
            nip = link[3]
            pec = f"{nip[-1]}_Pecs"
            if pec not in rig.data.bones:
                notes.append(f"{rig.name} has no {pec}; the young does not follow")
                link = None
            else:
                her_i, young_i = role_indices(scene_dict, link[0])
                ybone, yparents = young_bone(pack_path, scene_dict, young_i)
                y_entry, y_clips, y_notes = morphfollow.young_follows(
                    scene_dict, list(young_parts), her_i, young_i, pec, chest_chain(rig, pec), ybone, yparents)
                notes += y_notes
                entry, clips = morphfollow.join(entry, clips, y_entry, y_clips)
                unkeyed = unkeyed_young(pack_path, y_clips)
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
        arm_clips = {k: v for k, v in clips.items() if v.get("arms")}
        curves, cnotes = weight_curves(context, rig, arm_clips) if arm_clips else ({}, [])
        notes += cnotes
        if link is not None and y_entry:
            ycurves, ynotes = young_curves(context, rig, link, clips)
            notes += ynotes
            curves.update(ycurves)
        for spec, w in curves.items():
            clips[spec]["weights"] = w
        new = morphfollow.merged(old, scene_id, entry, clips, bones=bones, body=rig.name, source=source)
        counts = ", ".join(f"{b} {len(t)} morphs" for b, t in bones.items())
        lines = []
        if entry.get("arms"):
            arm_txt = ", ".join(f"{a['chain'][-1]} with {a['with']}" for a in entry["arms"])
            hand_clips = sorted(k for k, v in clips.items() if v.get("arms"))
            lines.append(f"Morph Follow: {', '.join(hand_clips)}: her arms follow her chest ({arm_txt}; {counts}) in {path}")
        if y_entry:
            y = entry["young"]
            lines.append(f"Morph Follow: in {', '.join(y['parts'])} the young ({link[0].name}) follows her {nip} "
                         f"(its {y['bone']} moves with {y['with']}; {counts}) in {path}")
            for spec in unkeyed:
                lines.append(f"WARNING: {spec.rsplit('/', 1)[-1]} does not key {y['bone']}, so the game cannot move "
                             f"the young there: export the set again (Save/Export Set) with Young follows chest "
                             f"ticked, then Write Scene to Pack")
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
