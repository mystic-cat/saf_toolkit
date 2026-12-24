"""Bring a pack's stage into Blender (2.5.80): a body and rig per role, with the role's clip on it.

His words (12-23): "import an animation from the pack that way the skeleton, mesh and animation data
are in blender. Then I could add a new actor and create a new animation export. That I could create a
scene using that imported one and the newly created animation without duplicating animations."

The clip is shown on one of the toolkit's own bodies (the pack holds no mesh and, for some authors, no
skeleton). Its animation is marked with the path the pack lists it by, so the Scene Builder can list
the original file and Export never writes a second copy of it.
"""
import json
import math
import os

import bpy
from mathutils import Matrix, Quaternion, Vector

from . import clipcat
from . import gamepose_bl
from . import packbrowse as pb
from . import packclip
from . import rigswitch
from . import utils

PACK_CLIP = "ssf_pack_clip"        # animation: the clip's path as a pack lists it (under Data)
PACK_FILE = "ssf_pack_file"        # animation: the file it was read from, on this machine
PACK_NAME = "ssf_pack_name"        # animation: the pack's name
PACK_SECONDS = "ssf_pack_seconds"  # animation: the clip's length
PACK_RIG = "ssf_pack_rig"          # animation: the armature data it was worked out for
PACK_ROLE = "ssf_pack_role"        # actor top: "<scene id>|<role index>" it was brought in for
PACK_SETTINGS = "ssf_pack_settings"  # animation: JSON of the pack role's own settings (equip, preserveBones, ...)
# What a scene he builds sets for itself; every other key of the pack's role is carried over (2.5.81).
OWN_ROLE_KEYS = ("name", "id", "gender", "filters", "offset", "missing")
MIN_FIT = 0.6                      # share of a clip's moving bones a body must have to show it
HUMAN_TEMPLATE = ("Human", "Female", "SFF Body.gltf")
_LINEAR = 1                        # keyframe interpolation, as Blender numbers it
UP = Matrix.Rotation(math.radians(90.0), 4, 'X')   # glTF's axes to Blender's: (x, y, z) -> (x, -z, y)

_clips = {}       # file -> (mtime, packclip.Clip)
_models = {}      # race -> [(subfolder, file name, set of node names)]
_keep = {}        # enum items kept alive


class ImportStop(Exception):
    """Why a role's clip could not be brought in; the text is for him."""


# ---------------------------------------------------------------------------------------------
# A clip onto a rig
# ---------------------------------------------------------------------------------------------

def read_clip(path):
    key = os.path.normcase(os.path.abspath(path))
    mtime = os.path.getmtime(path)
    hit = _clips.get(key)
    if hit is None or hit[0] != mtime:
        _clips[key] = hit = (mtime, packclip.read(path))
    return hit[1]


def scene_fps(scene):
    return scene.render.fps / scene.render.fps_base


def _curve(action, path, index, group, frames, values):
    fc = action.fcurves.new(path, index=index, action_group=group)
    n = len(frames)
    fc.keyframe_points.add(n)
    co = [0.0] * (2 * n)
    co[0::2], co[1::2] = frames, values
    fc.keyframe_points.foreach_set("co", co)
    try:
        fc.keyframe_points.foreach_set("interpolation", [_LINEAR] * n)
    except (TypeError, RuntimeError):
        for kp in fc.keyframe_points:
            kp.interpolation = 'LINEAR'
    fc.update()


def _keys(rows, pre, rest, mode, start, t0, fps, post=None):
    """(frames, locations, rotations in the rotation mode, scales) for one bone or object:
    pre * (the clip's value, the rest filling what the clip does not key) * post."""
    r_loc, r_rot, r_scale = rest.decompose()
    frames, locs, rots, scales = [], [], [], []
    last_q, last_e = None, None
    for t, tr, ro, sc in rows:
        local = Matrix.LocRotScale(
            Vector(tr) if tr is not None else r_loc,
            Quaternion((ro[3], ro[0], ro[1], ro[2])) if ro is not None else r_rot,
            Vector(sc) if sc is not None else r_scale)
        loc, quat, scale = (pre @ local @ post if post is not None else pre @ local).decompose()
        frames.append(start + (t - t0) * fps)
        locs.append(loc)
        scales.append(scale)
        if mode == 'QUATERNION':
            if last_q is not None and quat.dot(last_q) < 0.0:
                quat.negate()
            last_q = quat
            rots.append(tuple(quat))
        elif mode == 'AXIS_ANGLE':
            axis, angle = quat.to_axis_angle()
            rots.append((angle, axis[0], axis[1], axis[2]))
        else:
            last_e = quat.to_euler(mode, last_e) if last_e is not None else quat.to_euler(mode)
            rots.append(tuple(last_e))
    return frames, locs, rots, scales


def _write(action, base, group, mode, keys, with_scale):
    frames, locs, rots, scales = keys
    for i in range(3):
        _curve(action, base + "location", i, group, frames, [v[i] for v in locs])
    rot_path = {"QUATERNION": "rotation_quaternion", "AXIS_ANGLE": "rotation_axis_angle"}.get(mode, "rotation_euler")
    for i in range(len(rots[0])):
        _curve(action, base + rot_path, i, group, frames, [v[i] for v in rots])
    if with_scale:
        for i in range(3):
            _curve(action, base + "scale", i, group, frames, [v[i] for v in scales])


def rig_node(rig):
    """The game bone the armature object itself stands for. Blender's glTF import turns the node
    above a skin's bones into the armature: COM on the bundled templates, Root on a VCO body."""
    return str(rig.get(utils.EXPORT_NAME_KEY) or rig.name.split(".")[0])


def put_clip(context, top, rig, clip, name, start=1.0):
    """A new animation holding the clip, worked out for this rig. Returns (action, info).

    A channel is the bone's transform in its game parent's frame, and a rig bone's frame is the game
    bone's, so for a bone with a parent:  rest_rel * basis = clip value.
    A bone at the top of the rig hangs from the game bone the armature object stands for (rig_node).
    Blender's glTF import turns objects, and so armature space, from glTF's axes to its own (UP), but
    not the bones' own frames: such a bone's armature-space matrix is UP * its clip value, and the
    armature object's own channel is UP * value * UP^-1, as object keys. (Checked against Blender's
    importer reading the same animation, tests/blender_packimport.py.)
    """
    fps = scene_fps(context.scene)
    have, lack = packclip.fit(clip, set(rig.data.bones.keys()))
    if not have:
        raise ImportStop(f"{top.name} has none of the clip's bones")
    action = bpy.data.actions.new(name)
    t0 = clip.start
    moving = 0

    def rows_of(track):
        rows = packclip.samples(track)
        return rows if track.moves() else rows[:1]

    for clip_name, bone_name in have.items():
        track = clip.tracks[clip_name]
        bone, pbone = rig.data.bones[bone_name], rig.pose.bones[bone_name]
        rest_rel = bone.parent.matrix_local.inverted() @ bone.matrix_local if bone.parent is not None \
            else UP.inverted() @ bone.matrix_local
        moving += 1 if track.moves() else 0
        keys = _keys(rows_of(track), rest_rel.inverted(), rest_rel, pbone.rotation_mode, start, t0, fps)
        _write(action, f'pose.bones["{bone_name}"].', bone_name, pbone.rotation_mode, keys,
               "scale" in track.keys and track.moves())
    node = rig_node(rig)
    own = next((n for n in lack if n.lower() == node.lower()), None)
    if own is not None and rig is not top and node != packclip.ROOT:
        track = clip.tracks[own]
        moving += 1 if track.moves() else 0
        pre = rig.matrix_parent_inverse.inverted() @ UP
        now = UP.inverted() @ rig.matrix_parent_inverse @ rig.matrix_basis @ UP
        keys = _keys(rows_of(track), pre, now, rig.rotation_mode, start, t0, fps, post=UP.inverted())
        _write(action, "", node, rig.rotation_mode, keys, "scale" in track.keys and track.moves())
        lack = [n for n in lack if n != own]
        have = dict(have, **{own: node})
    action.use_fake_user = True
    end = start + (clip.seconds - t0) * fps
    info = {"bones": len(have), "moving": moving, "lack": sorted(lack), "start": start, "end": end,
            "seconds": clip.seconds - t0, "rate": clip.rate(), "fps": fps, "root": clip.root_note()}
    return action, info


def show_action(context, rig, action):
    """Put the animation on the rig, at rest first so bones it does not key do not keep an old pose."""
    for pbone in rig.pose.bones:
        pbone.matrix_basis = Matrix.Identity(4)
    if rig.animation_data is None:
        rig.animation_data_create()
    old = rig.animation_data.action
    if old is not None and old != action:
        old.use_fake_user = True     # 2.5.82 (review): the animation it replaces is not lost on save
    rig.animation_data.action = action


def is_pack_clip(action):
    return action is not None and bool(action.get(PACK_CLIP))


def pack_clip_of(top):
    """The marked animation on the actor's rig now, or None."""
    rig = utils.find_armature_in_hierarchy(top) if top is not None else None
    action = rig.animation_data.action if rig is not None and rig.animation_data else None
    return action if is_pack_clip(action) else None


def pack_clips_here():
    """[(ref, pack name, seconds, file)] of the pack clips brought into this file, each once."""
    out, seen = [], set()
    for a in bpy.data.actions:
        ref = a.get(PACK_CLIP)
        if ref and ref not in seen:
            seen.add(ref)
            out.append((str(ref), str(a.get(PACK_NAME, "")), float(a.get(PACK_SECONDS, 0.0)), str(a.get(PACK_FILE, ""))))
    return sorted(out)


def settings_of(role):
    """The pack role's settings a scene built elsewhere must carry to play the clip as the pack does:
    the body parts it equips, the bones it keeps, anything else the author set on the role."""
    return {k: v for k, v in (role or {}).items() if k not in OWN_ROLE_KEYS}


def role_settings(refs):
    """(settings, the clip they came with) for the first of a role's clips that was brought in from a
    pack whose role has settings; ({}, "") when none has."""
    wanted = [r.replace("\\", "/").lower() for r in refs if r]
    for a in bpy.data.actions:
        ref = str(a.get(PACK_CLIP, "")).replace("\\", "/").lower()
        if ref and ref in wanted and a.get(PACK_SETTINGS):
            try:
                found = json.loads(a[PACK_SETTINGS])
            except ValueError:
                continue
            if isinstance(found, dict) and found:
                return found, str(a[PACK_CLIP])
    return {}, ""


def with_pack_settings(raw, refs):
    """(role as the pack file will hold it, note): the pack's settings under what the role has already;
    a key the role has keeps its own value."""
    found, ref = role_settings(refs)
    new = [k for k in found if k not in (raw or {})]
    if not new:
        return raw, ""
    out = dict(raw or {})
    for k in new:
        out[k] = found[k]
    return out, f"took {', '.join(new)} from the pack's role for {ref.rsplit('/', 1)[-1]}"


def file_of(ref):
    """Where a brought-in clip was read from, "" when this file does not know it."""
    low = ref.replace("\\", "/").lower()
    for r, _pack, _secs, file in pack_clips_here():
        if r.replace("\\", "/").lower() == low and file and os.path.isfile(file):
            return file
    return ""


def _action_name(ref):
    stem = os.path.splitext(ref.replace("\\", "/").rsplit("/", 1)[-1])[0]
    return stem or "pack clip"


def existing_action(ref, rig):
    for a in bpy.data.actions:
        if a.get(PACK_CLIP) == ref and a.get(PACK_RIG) == rig.data.name:
            return a
    return None


# ---------------------------------------------------------------------------------------------
# A body for a role
# ---------------------------------------------------------------------------------------------

def is_human(clip):
    names = {n.lower() for n in clip.bones()}
    return all(b.lower() in names for b in rigswitch.HUMAN_BONES)


def race_models(race):
    """[(subfolder, file name, node names)] of a race's templates."""
    if race not in _models:
        found, seen = [], set()
        for root in utils.template_roots():
            base = os.path.join(root, race)
            if not os.path.isdir(base):
                continue
            for sub in [""] + sorted(d for d in os.listdir(base) if os.path.isdir(os.path.join(base, d))):
                folder = os.path.join(base, sub) if sub else base
                for fn in sorted(os.listdir(folder)):
                    if fn.lower().endswith(".gltf") and (sub, fn.lower()) not in seen:
                        try:
                            found.append((sub, fn, _names_only(os.path.join(folder, fn))))
                            seen.add((sub, fn.lower()))
                        except (OSError, ValueError):
                            continue
        _models[race] = found
    return _models[race]


def _names_only(path):
    with open(path, encoding="utf-8") as fh:
        return {n.get("name", "") for n in json.load(fh).get("nodes", [])} - {""}


def clip_race(clip):
    """The race whose templates hold most of the clip's bones, "" when none does."""
    names = set(clip.bones())
    best, share = "", 0.0
    for race, have in clipcat.template_names(utils.get_templates_dir()).items():
        if have and names:
            s = len(names & have) / len(names)
            if s > share:
                best, share = race, s
    return best if share >= MIN_FIT else ""


def vco_ready():
    from . import vco, vco_import
    try:
        vco_import.geometry_bridge()
        prefs = utils.get_prefs(bpy.context)
        vco.find_vco(bpy.path.abspath(prefs.vco_folder) if prefs and prefs.vco_folder else "")
        return True
    except Exception:   # noqa: BLE001  (any reason VCO cannot be read: offer the template)
        return False


def new_choices(clip, sex):
    """[(key, label)] of bodies that can be imported for the clip, the best first."""
    from . import vco
    out = []
    if is_human(clip):
        keys = {"FEMALE": ["VCO_F"], "MALE": ["VCO_M_ERECT", "VCO_M"]}.get(sex, ["VCO_F", "VCO_M", "VCO_M_ERECT"])
        keys += [k for k in ("VCO_F", "VCO_M", "VCO_M_ERECT") if k not in keys]
        template = ("NEW:T|" + "|".join(HUMAN_TEMPLATE), "New SFF Body (your own copy)")
        own = [template] if os.path.isfile(utils.find_template(*HUMAN_TEMPLATE)) else []   # 2.5.86: only when you added it
        body = [(f"NEW:V|{k}", f"New {vco.BODIES[k][0]}") for k in keys]
        if vco_ready():
            out = body[:1] + (own if sex != "MALE" else []) + body[1:] + (own if sex == "MALE" else [])
        else:
            out = own + body
        return out
    race = clip_race(clip)
    if not race:
        return out
    names = set(clip.bones())
    folder = clipcat.RACE_TEMPLATES.get(race, (race,))[0]      # "Xenogrub" lives in templates/LarvaA
    scored = sorted(race_models(folder), key=lambda m: (-len(names & m[2]), m[0], m[1]))
    for sub, fn, have in scored[:40]:
        if len(names & have) < MIN_FIT * len(names):
            continue
        label = os.path.splitext(fn)[0] + (f" ({sub})" if sub else "")
        out.append((f"NEW:T|{folder}|{sub}|{fn}", f"New {race}: {label}"))
    return out


def actors(scene):
    """[(top, rig)] of every actor with a rig in the scene."""
    out = []
    for obj in scene.objects:
        if obj.parent is None:
            rig = utils.find_armature_in_hierarchy(obj)
            if rig is not None:
                out.append((obj, rig))
    return out


def fitting_actors(scene, clip):
    """[(top, rig, share)] of the actors that can show the clip, the best first."""
    out = []
    for top, rig in actors(scene):
        share = packclip.fit_share(clip, rig.data.bones.keys())
        if share >= MIN_FIT:
            out.append((top, rig, share))
    return sorted(out, key=lambda e: (-e[2], e[0].name))


def role_key(scene_id, index):
    return f"{scene_id}|{index}"


def choices(context, clip, scene_id, index, sex, taken=()):
    """[(key, label)] for one role: the actor brought in for it before, other bodies that fit, new
    bodies, and leaving the role out. The first is what Bring In does when he changes nothing."""
    mine, others = [], []
    for top, _rig, _share in fitting_actors(context.scene, clip):
        entry = (f"OBJ:{top.name}", f"On {top.name}")
        if top.get(PACK_ROLE) == role_key(scene_id, index):
            mine.append(entry)
        elif top.name not in taken and not top.get(PACK_ROLE):
            others.append(entry)
    return mine + new_choices(clip, sex) + others + [("SKIP", "Leave this role out")]


def make_body(context, key):
    """(top, rig) of a newly imported body. key: "NEW:V|<vco body>" or "NEW:T|race|subfolder|file"."""
    from . import operators, vco_import
    kind, _, rest = key[4:].partition("|")
    if kind == "V":
        prefs = utils.get_prefs(context)
        try:
            top, rig, _meshes, _info = vco_import.import_vco_body(
                context, rest,
                vco_folder=bpy.path.abspath(prefs.vco_folder) if prefs and prefs.vco_folder else "",
                cache_root=bpy.path.abspath(prefs.cache_folder) if prefs and prefs.cache_folder else "",
                game_data=bpy.path.abspath(prefs.game_data_folder) if prefs and prefs.game_data_folder else "")
        except vco_import.ImportProblem as err:
            raise ImportStop(str(err))
        return top, rig
    race, sub, fn = rest.split("|", 2)
    tops = operators.import_template(context, race, sub, fn)
    if not tops:
        raise ImportStop(f"the model {fn} is not in the toolkit's templates")
    rig = utils.find_armature_in_hierarchy(tops[0])
    if rig is None:
        raise ImportStop(f"{fn} came in without a rig")
    return tops[0], rig


def place(top, offset):
    """Stand a new actor where the pack's role offset puts it (metres, heading in degrees about up)."""
    if not isinstance(offset, dict):
        return ""
    x, y, z = (float(offset.get(k, 0.0) or 0.0) for k in ("x", "y", "z"))
    heading = float(offset.get("heading", 0.0) or 0.0)
    if not any(abs(v) > 1e-6 for v in (x, y, z, heading)):
        return ""
    top.matrix_world = Matrix.Translation((x, y, z)) @ Matrix.Rotation(math.radians(heading), 4, 'Z') @ top.matrix_world
    return f"stood at the role's offset ({x:g}, {y:g}, {z:g}, turned {heading:g})"


# ---------------------------------------------------------------------------------------------
# A stage
# ---------------------------------------------------------------------------------------------

def stage_rows(scene, part, finder):
    """[{index, name, sex, ref, file, problem}] for the roles of one stage."""
    sexes = pb.guess_sexes(scene)
    rows = []
    for n, c in enumerate(part.clips):
        ref = pb.clip_ref(c, scene.clip_root)
        role = scene.roles[n] if n < len(scene.roles) else {"name": ""}
        row = {"index": n, "name": role.get("name") or str(n + 1), "sex": sexes[n] if n < len(sexes) else "ANY",
               "ref": ref, "file": "", "problem": "",
               # our own pack sets where the actor stands on the clip itself (the bed scenes)
               "offset": c.get("offset") if isinstance(c, dict) and isinstance(c.get("offset"), dict) else role.get("offset")}
        if ref.lower().endswith(".af") or pb.clip_name(c).lower().startswith("naf:"):
            row["problem"] = "a game animation (.af), which sits in the game's archives"
        else:
            row["file"] = finder.find(scene.file.path, ref) if finder else ""
            if not row["file"]:
                row["problem"] = f"{ref} is not installed as a loose file"
        row["settings"] = settings_of(role)
        rows.append(row)
    return rows


def match_rate(context, files):
    """A file with no animation yet takes the clip's keys a second as its frame rate, so its keys sit
    on whole frames and what he adds beside it is as long. Returns the line for him, or ""."""
    if len(bpy.data.actions):
        return ""
    for file in files:
        try:
            rate = read_clip(file).rate()
        except (packclip.ClipReadError, OSError):
            continue
        whole = round(rate)
        if whole >= 10 and abs(rate - whole) < 0.01 and abs(scene_fps(context.scene) - whole) > 0.01:
            context.scene.render.fps, context.scene.render.fps_base = int(whole), 1.0
            return f"This file's frame rate is now {whole} a second, the clip's own"
        return ""
    return ""


def bring(context, scene, part, finder, picks=None):
    """Bring one stage in. picks: {role index: choice key}; a role not named takes its first choice.
    Returns (lines for him, actors touched)."""
    lines, touched, taken = [], [], set()
    span = None
    rows = stage_rows(scene, part, finder)
    rate = match_rate(context, [r["file"] for r in rows if r["file"]])
    if rate:
        lines.append(rate)
    for row in rows:
        who = f"{row['name']}"
        if row["problem"]:
            lines.append(f"{who}: left out, {row['problem']}")
            continue
        try:
            clip = read_clip(row["file"])
        except (packclip.ClipReadError, OSError) as err:
            lines.append(f"{who}: left out, {err}")
            continue
        offered = choices(context, clip, scene.id, row["index"], row["sex"], taken)
        key = (picks or {}).get(row["index"]) or offered[0][0]
        if key == "SKIP":
            lines.append(f"{who}: left out")
            continue
        try:
            new = key.startswith("NEW:")
            if new:
                top, rig = make_body(context, key)
                top[PACK_ROLE] = role_key(scene.id, row["index"])
            else:
                top = context.scene.objects.get(key[4:])
                rig = utils.find_armature_in_hierarchy(top) if top is not None else None
                if rig is None:
                    raise ImportStop(f"{key[4:]} is not in the scene any more")
                if not top.get(PACK_ROLE):
                    top[PACK_ROLE] = role_key(scene.id, row["index"])
            taken.add(top.name)
            action = existing_action(row["ref"], rig)
            fresh = action is None
            if fresh:
                action, info = put_clip(context, top, rig, clip, _action_name(row["ref"]))
                action[PACK_CLIP], action[PACK_FILE] = row["ref"], row["file"]
                action[PACK_NAME], action[PACK_SECONDS] = scene.pack, float(info["seconds"])
                action[PACK_RIG] = rig.data.name
            else:
                info = {"bones": 0, "lack": [], "root": "", "rate": 0.0, "fps": scene_fps(context.scene),
                        "start": action.frame_range[0], "end": action.frame_range[1],
                        "seconds": float(action.get(PACK_SECONDS, 0.0))}
            if row["settings"]:
                action[PACK_SETTINGS] = json.dumps(row["settings"])
            show_action(context, rig, action)
            from . import ikrig
            if ikrig.has_controls(rig) and not ikrig.has_handle_keys(action):
                ikrig.key_action(context, rig, action)   # 2.5.82 (review): the handles show the clip, not rest
        except ImportStop as err:
            lines.append(f"{who}: not brought in, {err}")
            continue
        text = f"{who}: {os.path.basename(row['file'])} on {top.name}, {info['seconds']:.2f} s"
        if not fresh:
            text += " (already in this file)"
        else:
            text += f", {info['bones']} bones"
        note = place(top, row["offset"]) if new else ""
        for extra in (note, info["root"]):
            if extra:
                text += f"; {extra}"
        if info["lack"]:
            text += f"; {len(info['lack'])} of its bones are not on this body ({', '.join(info['lack'][:4])})"
        if info["rate"] and abs(info["rate"] - info["fps"]) > 0.5:
            text += f"; keyed at {info['rate']:g} a second, shown between frames at {info['fps']:g}"
        lines.append(text)
        touched.append(top)
        span = (min(span[0], info["start"]), max(span[1], info["end"])) if span else (info["start"], info["end"])
    if span:
        sc = context.scene
        sc.frame_start = int(math.floor(span[0]))
        sc.frame_end = max(sc.frame_start + 1, int(math.ceil(span[1] - 1e-6)))
        sc.frame_set(sc.frame_start)
    return lines, touched


# ---------------------------------------------------------------------------------------------
# The buttons
# ---------------------------------------------------------------------------------------------

def _choice_items(self, context):
    items = _keep.get(("choices", self.index)) or [("SKIP", "Leave this role out", "")]
    return items


class SSF_PackImportRole(bpy.types.PropertyGroup):
    index: bpy.props.IntProperty()
    label: bpy.props.StringProperty()
    problem: bpy.props.StringProperty()
    choice: bpy.props.EnumProperty(name="Body", items=_choice_items,
                                   description="The body this role's animation is shown on")


class SSF_OT_PackImport(bpy.types.Operator):
    """Bring this stage into Blender: a body with its rig for every role, each with the role's animation from the pack. The pack is only read. Scenes you build list the original clip; it is never exported again"""
    bl_idname = "scene_forge.pack_import"
    bl_label = "Bring into Blender"
    bl_options = {'REGISTER', 'UNDO'}

    part: bpy.props.IntProperty(options={'HIDDEN'})
    roles: bpy.props.CollectionProperty(type=SSF_PackImportRole, options={'SKIP_SAVE'})

    def _stage(self, context):
        from . import browse_bl
        br = browse_bl.data(context)
        _row, scene = browse_bl.active(br)
        if scene is None:
            return None, None, None
        p = browse_bl.work_patch(br)
        parts = p.view().parts if p is not None else scene.parts
        if not 0 <= self.part < len(parts):
            return None, None, None
        return scene, parts[self.part], browse_bl._read["finder"]

    def invoke(self, context, _event):
        scene, part, finder = self._stage(context)
        if scene is None:
            self.report({'WARNING'}, "Pick a scene and one of its stages first.")
            return {'CANCELLED'}
        self.roles.clear()
        taken = set()
        for row in stage_rows(scene, part, finder):
            item = self.roles.add()
            item.index, item.label, item.problem = row["index"], f"{row['name']}: {row['ref'].rsplit('/', 1)[-1]}", row["problem"]
            if row["problem"]:
                continue
            try:
                clip = read_clip(row["file"])
            except (packclip.ClipReadError, OSError) as err:
                item.problem = str(err)
                continue
            offered = choices(context, clip, scene.id, row["index"], row["sex"], taken)
            _keep[("choices", row["index"])] = [(k, text, text) for k, text in offered]
            item.choice = offered[0][0]
            if offered[0][0].startswith("OBJ:"):
                taken.add(offered[0][0][4:])
        return context.window_manager.invoke_props_dialog(self, width=520)

    def draw(self, _context):
        layout = self.layout
        layout.label(text="Each role's animation is shown on a body with its rig:")
        for item in self.roles:
            col = layout.column(align=True)
            col.label(text=item.label, icon='USER')
            if item.problem:
                col.label(text="Left out: " + item.problem, icon='ERROR')
            else:
                col.prop(item, "choice", text="")
        layout.label(text="The pack is only read. A scene you build lists the pack's own clip.", icon='INFO')

    def execute(self, context):
        scene, part, finder = self._stage(context)
        if scene is None:
            self.report({'WARNING'}, "Pick a scene and one of its stages first.")
            return {'CANCELLED'}
        picks = {item.index: item.choice for item in self.roles if not item.problem}
        lines, touched = bring(context, scene, part, finder, picks)
        msg = utils.long_report(lines, "Bring Into Blender")
        if not touched:
            self.report({'WARNING'}, msg or "Nothing to bring in")
            return {'CANCELLED'}
        self.report({'INFO'}, msg)
        return {'FINISHED'}


class SSF_OT_PackClipRelease(bpy.types.Operator):
    """Make the Target's pack animation your own: it loses its mark, so it can be changed and exported as a new clip under your Set name. The pack's own clip is not touched"""
    bl_idname = "scene_forge.pack_clip_release"
    bl_label = "Make It My Own Animation"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        top, _rig = gamepose_bl.target_actor(context)
        action = pack_clip_of(top)
        if action is None:
            self.report({'WARNING'}, "The Target's animation is not one brought in from a pack.")
            return {'CANCELLED'}
        ref = action[PACK_CLIP]
        for key in (PACK_CLIP, PACK_FILE, PACK_NAME, PACK_SECONDS, PACK_RIG, PACK_SETTINGS):
            if key in action:
                del action[key]
        self.report({'INFO'}, f"'{action.name}' is your own animation now; it no longer stands for {ref}.")
        return {'FINISHED'}


classes = (SSF_PackImportRole, SSF_OT_PackImport, SSF_OT_PackClipRelease)
