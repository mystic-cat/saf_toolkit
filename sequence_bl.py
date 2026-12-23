"""Saved sequences (2.5.69): a set's Start, Loop and End kept in the pose library, for every .blend.

His words (12-19): "building in the ability with poses to also store/reference start, loop and end
sequences. That way I can easily re-use these and just tweak them per animation set/scene."

A sequence is two files beside the saved poses: <name>.sfseq.json says what is in it (actors by rig
kind, parts, frames, cues) and <name>.sfseq.blend holds the animations themselves, so every key,
handle and curve comes back as it was. For a rig with IK each part is kept twice: as keyed, and as a
plain "look" of the body at every keyed frame, for a file whose rig has other handles or none.
Using one always makes copies: tweaking them never changes what is saved."""
import json
import os
import time

import bpy

from . import bodyrig
from . import clipsets
from . import cues
from . import cues_bl
from . import folders
from . import gamepose_bl
from . import ikrig
from . import look
from . import poselib
from . import poselib_bl
from . import sets_bl
from . import sizesets_bl
from . import utils

SCHEMA = 1
SUFFIX = ".sfseq.json"
BLEND = ".sfseq.blend"
NAMES = {"start": "Start", "loop": "Loop", "end": "End", "": "Whole"}
TMP = "SSF_TMP_seq"
DEFAULT_LENGTH = 60
LOOK_STEP = 3       # frames: a look is keyed at least this often (without handles, limbs swing between keys)


class SequenceProblem(Exception):
    """Nothing was changed; the text is for him."""


# ---------------------------------------------------------------------------------------------
# The files
# ---------------------------------------------------------------------------------------------

def path_of(name):
    return os.path.join(poselib_bl.library_folder(), poselib.slug(name) + SUFFIX)


def blend_of(path):
    return path[:-len(SUFFIX)] + BLEND


_cache = {}     # path -> (mtime, head or None)


def load(path):
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return None
    got = _cache.get(path)
    if got and got[0] == mtime:
        return got[1]
    try:
        with open(path, encoding="utf-8") as fh:
            head = json.load(fh)
        if head.get("schema") != SCHEMA or not head.get("actors"):
            head = None
    except (OSError, ValueError, AttributeError):
        head = None
    _cache[path] = (mtime, head)
    return head


def listed():
    """[(path, head)] of every saved sequence, by name."""
    folder = poselib_bl.library_folder()
    try:
        names = os.listdir(folder)
    except OSError:
        return []
    out = [(p, load(p)) for p in (os.path.join(folder, n) for n in names if n.lower().endswith(SUFFIX))]
    return sorted([(p, h) for p, h in out if h], key=lambda x: x[1]["name"].lower())


def parts_of(head):
    have = {p for a in head["actors"] for p in a["parts"]}
    return [p for p in (*clipsets.PARTS, "") if p in have]


def words(head):
    """"Xenogrub, VCO Female: Start, Loop, End"."""
    return (", ".join(a["who"] for a in head["actors"]) + ": "
            + ", ".join(NAMES[p] for p in parts_of(head)))


# ---------------------------------------------------------------------------------------------
# Save
# ---------------------------------------------------------------------------------------------

def to_save(scene, target_only=False):
    """[(top, rig, action, part, actor, vco)] of the set being worked on, parts not animated yet left out."""
    key, number, _part = sets_bl.current_set(scene)
    if not key:
        return []
    plan = sets_bl.set_actions(scene, key, number)[0]
    return [x for x in plan if not gamepose_bl.stub_frames(x[2])
            and (not target_only or x[0].name == scene.ssf_export_target)]


def _controls(rig):
    """The rig's handles, and whether its body curve shrinks by section (2.5.62): the same scale
    keys mean something else without that."""
    out = sorted(b.name for b in rig.data.bones if ikrig.is_control(b.name))
    return out + (["(shrinks by section)"] if out and bodyrig.sections_on(rig) else [])


def _stands(rig):
    loc, rot, _scale = rig.matrix_world.decompose()
    return [round(v, 5) for v in (*loc, *rot)]


def _keys_object(action):
    return any(not fc.data_path.startswith("pose.") for fc in action.fcurves)


def _tidy(action):
    for key in (gamepose_bl.STUB_KEY, gamepose_bl.STAGES_KEY, cues_bl.KEPT_KEY):
        if key in action:
            del action[key]


def _same_side(action):
    """A quaternion and its negative are the same turn; keep each bone's on one side from key to key."""
    by_path = {}
    for fc in action.fcurves:
        if fc.data_path.endswith("rotation_quaternion"):
            by_path.setdefault(fc.data_path, {})[fc.array_index] = fc
    for four in by_path.values():
        if len(four) < 4:
            continue
        pts = [four[i].keyframe_points for i in range(4)]
        for k in range(1, len(pts[0])):
            if sum(p[k].co[1] * p[k - 1].co[1] for p in pts) < 0:
                for p in pts:
                    p[k].co[1] = -p[k].co[1]


def _look_of(context, plan, item, name):
    """The part as plain keys on the body's own bones: what each keyed frame looks like."""
    top, rig, act, part, _a, _v = item
    scene = context.scene
    bones = [n for n in poselib_bl.game_bones(rig) if not utils.is_game_driven(rig.data.bones[n])]
    before = sets_bl._action(rig)
    swapped = sets_bl.same_part_on(plan, top, part)
    try:
        rig.animation_data.action = act
        keyed = []
        frames = ikrig.keyed_frames(act)
        for f in sorted(set(frames) | set(range(frames[0], frames[-1], LOOK_STEP))) if frames else []:
            scene.frame_set(f)
            context.view_layer.update()
            keyed.append((f, ikrig.visual_locals(context, rig, bones)))
    finally:
        rig.animation_data.action = before
        sets_bl.put_back(swapped)
    out = bpy.data.actions.new(name)
    gamepose_bl.write_action(out, rig, keyed)
    _same_side(out)
    done = {f'pose.bones["{n}"]' for n in bones}
    for fc in out.fcurves:
        for kp in fc.keyframe_points:
            kp.interpolation = 'BEZIER'
            kp.handle_left_type = kp.handle_right_type = 'AUTO_CLAMPED'
        fc.update()
    for fc in act.fcurves:      # the rig's own movement and the physics bones, as they are
        head = fc.data_path.split('"].')[0] + '"]' if fc.data_path.startswith("pose.") else ""
        if head in done or f'["{ikrig.CONTROL_PREFIX}' in fc.data_path:
            continue
        new = out.fcurves.new(fc.data_path, index=fc.array_index, action_group=fc.group.name if fc.group else "")
        new.keyframe_points.add(len(fc.keyframe_points))
        for a, b in zip(new.keyframe_points, fc.keyframe_points):
            a.co, a.interpolation = b.co, b.interpolation
            a.handle_left_type, a.handle_right_type = b.handle_left_type, b.handle_right_type
            a.handle_left, a.handle_right = b.handle_left, b.handle_right
        new.update()
    for key in act.keys():
        if not key.startswith("ssf_pack_"):   # 2.5.82 (review): a copy is his own, not the pack's clip
            out[key] = act[key]
    return out


def save(context, name, parts, target_only=False, replace=False):
    """Write the set being worked on to the library. Returns (path, head, notes)."""
    scene = context.scene
    name = name.strip()
    if not name:
        raise SequenceProblem("Type a name for the sequence.")
    plan = [x for x in to_save(scene, target_only) if x[3] in parts]
    if not plan:
        raise SequenceProblem("Nothing to save: no ticked part of this set is animated yet.")
    path = path_of(name)
    if os.path.exists(path) and not replace:
        raise SequenceProblem(f"A sequence named '{name}' is already saved; tick Replace or pick another name.")
    from . import track_bl
    sizesets_bl._keep_cues(scene)
    whole = sets_bl.set_actions(scene, *sets_bl.current_set(scene)[:2])[0]
    cue_of = {}
    for item in plan:
        if item[3] not in cue_of:
            cue_of[item[3]] = [[n, int(f)] for n, f in sets_bl.cues_of_part(scene, whole, item[2], item[3])]
    frame = scene.frame_current
    actors, made, notes = {}, [], []
    tmp = blend_of(path) + ".tmp.blend"
    try:
        with ikrig.quiet():
            for item in plan:
                top, rig, act, part, actor, vco = item
                who = actors.setdefault(top.name, {
                    "actor": actor, "vco": vco, "who": utils.actor_label(top), "controls": _controls(rig),
                    "stands": _stands(rig), "parts": {}})
                who["kind"], who["rig"] = poselib_bl.rig_kind(top, rig)
                stem = f"{TMP}_{actor}_{part or 'whole'}"
                copy = act.copy()
                copy.name = stem
                made.append(copy)
                entry = {"action": copy.name, "look": copy.name, "moves": _keys_object(act),
                         "frames": [int(round(act.frame_range[0])), int(round(act.frame_range[1]))]}
                if who["controls"]:
                    seen = _look_of(context, whole, item, stem + "_look")
                    made.append(seen)
                    entry["look"] = seen.name
                who["parts"][part] = entry
        for a in made:
            _tidy(a)
        names = {a.name for a in made}
        part_of = {x[2].name: x[3] for x in plan}
        links = [f"{NAMES[part_of[pb[track_bl.ACTION_PROP]]]}: {rig.name}'s {pb.name} follows {track_bl.describe(c, pb)}"
                 for rig, pb, c in track_bl.links(scene) if pb.get(track_bl.ACTION_PROP) in part_of]
        if links:
            notes.append("Bone Track links are not part of it (" + "; ".join(links) + ")")
        head = {"schema": SCHEMA, "name": name, "saved": time.strftime("%Y-%m-%d %H:%M:%S"),
                "source": f"{os.path.basename(bpy.data.filepath) or 'unsaved file'}, "
                          f"{clipsets.title(*sets_bl.current_set(scene)[:2])}",
                "actors": list(actors.values()), "cues": cue_of, "links": links}
        os.makedirs(os.path.dirname(path), exist_ok=True)
        bpy.data.libraries.write(tmp, {bpy.data.actions[n] for n in names}, fake_user=True, compress=True)
        os.replace(tmp, blend_of(path))
        with open(path + ".tmp", "w", encoding="utf-8") as fh:
            json.dump(head, fh, indent=1)
        os.replace(path + ".tmp", path)
    finally:
        for a in made:
            bpy.data.actions.remove(a)
        scene.frame_set(frame)
        if os.path.exists(tmp):
            os.remove(tmp)
    folders.remember("library", os.path.dirname(path))
    return path, head, notes


# ---------------------------------------------------------------------------------------------
# Use
# ---------------------------------------------------------------------------------------------

def plan_use(scene, head, key, number, parts, target_only=False):
    """What using it makes: ([(top, rig, part, name, saved part or None, old action or None)], notes).
    A saved actor goes to an actor of this file with the same rig. The set's other animations (a part
    not ticked, an actor the sequence has nothing for) are made empty when the set is new."""
    if not key:
        raise SequenceProblem("Type a Set name: what the animation is, like xenogrub_mate.")
    stored = parts_of(head)
    wanted = [p for p in stored if p in parts or p == ""]
    if not wanted:
        raise SequenceProblem("Tick at least one part to use.")
    actors = sets_bl.scene_actors(scene)
    kinds = {t.name: poselib_bl.rig_kind(t, rig)[0] for t, rig, _a, _v in actors}
    pool = [a for a in actors if not target_only or a[0].name == scene.ssf_export_target]
    match, unused = {}, []
    for who in head["actors"]:
        same = [a for a in pool if kinds[a[0].name] == who["kind"] and a[0].name not in match]
        pick = next((a for a in same if a[2] == who["actor"]), same[0] if same else None)
        if pick is None:
            unused.append(who["who"])
        else:
            match[pick[0].name] = who
    if not match:
        raise SequenceProblem(f"'{head['name']}' is for {' and '.join(a['who'] for a in head['actors'])}; "
                              + ("the Target is not one of them." if target_only else "none of them is in this file."))
    there = {(x[0].name, x[3]): x[2] for x in sets_bl.set_actions(scene, key, number)[0]}
    new = not there
    all_parts = list(clipsets.PARTS) if any(p in clipsets.PARTS for p in wanted) and new else wanted
    rows, taken = [], []
    for top, rig, actor, vco in pool:
        for part in all_parts:
            saved = match.get(top.name, {}).get("parts", {}).get(part) if part in wanted else None
            old = there.get((top.name, part))
            if saved is None and (old is not None or not new):
                continue
            if old is not None and not gamepose_bl.untouched(old):
                taken.append(old.name)
                continue
            name = old.name if old is not None else clipsets.action_stem(key, number, part)
            if old is None and top.name != scene.ssf_export_target:
                name = clipsets.compose(key, number, part, actor, vco)
            if old is None and name in bpy.data.actions:
                taken.append(name)
                continue
            rows.append((top, rig, part, name, saved, old))
    if taken:
        raise SequenceProblem(f"Already animated in this file: {', '.join(taken)}. Change the Number, or untick that part.")
    if not any(r[4] for r in rows):
        raise SequenceProblem("The actors here have nothing saved for the ticked parts.")
    notes = [f"not in this file, so not used: {', '.join(unused)}"] if unused and not target_only else []
    for top, rig, _a, _v in pool:
        was, now_ = match.get(top.name, {}).get("controls"), _controls(rig)
        if was and was != now_:
            shrink = set(was) ^ set(now_) == {"(shrinks by section)"}
            first = ("Turn On Shrink" if len(was) > len(now_) else "a file without Shrink") if shrink else \
                ("Add IK" if len(was) > len(now_) else "a file with the same IK")
            notes.append(f"{utils.actor_label(top)} is set up differently here. For your own keys back: {first} first. "
                         f"As it is, you get a key every {LOOK_STEP} frames, harder to tweak")
    return rows, match, notes


def use(context, path, key, number, parts, target_only=False, with_cues=True):
    """Put a saved sequence in the file as copies. Returns notes."""
    from . import track_bl
    scene = context.scene
    head = load(path)
    if head is None or not os.path.isfile(blend_of(path)):
        raise SequenceProblem(f"Cannot read {os.path.basename(path)}.")
    rows, match, notes = plan_use(scene, head, key, number, parts, target_only)
    held = {r[1].name: gamepose_bl._held_pose(r[1]) for r in rows}
    sizesets_bl._keep_cues(scene)

    source = {}     # (top name, part) -> (name in the library, whether its handles fit)
    for top, rig, part, _name, saved, _old in rows:
        if saved:
            same = _controls(rig) == match[top.name]["controls"]
            source[(top.name, part)] = (saved["action"] if same else saved["look"], same)
    want = sorted({n for n, _s in source.values()})
    libs, before = set(bpy.data.libraries), set(bpy.data.actions)
    with bpy.data.libraries.load(blend_of(path), link=False) as (src, dst):
        missing = [n for n in want if n not in src.actions]
        dst.actions = [] if missing else list(want)
    came = dict(zip(want, dst.actions)) if not missing else {}
    for lib in [x for x in bpy.data.libraries if x not in libs]:
        bpy.data.libraries.remove(lib)
    if missing:
        raise SequenceProblem(f"{os.path.basename(blend_of(path))} does not hold {', '.join(missing)}; save it again.")

    mode = context.mode
    active = context.view_layer.objects.active
    if active is not None and active.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    lengths = {}
    for _t, _r, part, _n, saved, _o in rows:
        if saved:
            lengths[part] = max(lengths.get(part, 0), saved["frames"][1])
    notes = [n for n in notes if "is set up differently here" not in n]      # said below, once it is done
    rebuilt, spots, worst = set(), [], 0.0
    track_bl.adopt_actions(scene)
    for top, rig, part, name, saved, old in rows:
        if old is not None:
            bpy.data.actions.remove(old)
        if rig.animation_data is None:
            rig.animation_data_create()
        now = rig.animation_data.action
        if now is not None:
            now.use_fake_user = True
        if saved is None:
            act = bpy.data.actions.new(name)
            rig.animation_data.action = act
            gamepose_bl._key_held(rig, held[rig.name], 1)
            gamepose_bl.stamp_stub(act, lengths.get(part, DEFAULT_LENGTH))
        else:
            lib_name, same = source[(top.name, part)]
            act = came[lib_name]
            act.name = name
            act.use_fake_user = True
            if not same:
                rebuilt.add(utils.actor_label(top))
                if ikrig.has_controls(rig):
                    _n, off = ikrig.key_action(context, rig, act)
                    worst = max(worst, off[0])
            stands, now_at = match[top.name]["stands"], _stands(rig)
            if not saved["moves"] and max(abs(a - b) for a, b in zip(stands[:3], now_at[:3])) > 0.001:
                spots.append(utils.actor_label(top))
        act.use_fake_user = True
    for a in came.values():      # nothing half used stays behind
        if a.name.startswith(TMP):
            bpy.data.actions.remove(a)

    target = scene.ssf_export_target
    placed = {}
    for top, _rig, part, name, saved, _old in rows:
        if saved and (part not in placed or top.name == target):
            placed[part] = name
    if with_cues:
        for part, name in placed.items():
            found = head.get("cues", {}).get(part) or []
            if found:
                bpy.data.actions[name][cues_bl.KEPT_KEY] = json.dumps(found)
                notes.append(f"{NAMES[part]}: {len(found)} cue(s)")
    scene[cues_bl.OWNER_KEY] = ""      # the timeline shows the new animation's cues, not the last one's
    scene.ssf_set_name, scene.ssf_set_number = key, number
    scene.ssf_clip_naming = 'SET'
    first = next(p for p in (*clipsets.PARTS, "") if p in {r[2] for r in rows})
    scene.ssf_export_filename = clipsets.action_stem(key, number, first)
    sets_bl.show_part(context, first)
    if mode == 'POSE' and active is not None and active.type == 'ARMATURE':
        context.view_layer.objects.active = active
        bpy.ops.object.mode_set(mode='POSE')
    if rebuilt:
        notes.append(f"{', '.join(sorted(rebuilt))}: set up differently here than when saved, so it has a key every "
                     f"{LOOK_STEP} frames instead of the keys you made (off by {worst * 1000:.2f} mm at most on them)")
    links = [x for x in head.get("links", []) if any(x.startswith(NAMES[p] + ":") for p in placed)]
    if links:
        notes.append("link again in Attach if you want it (it was linked when saved): " + "; ".join(links))
    if spots:
        notes.append(f"{', '.join(sorted(set(spots)))} stands in another spot in this file than when saved: "
                     "check how the actors line up")
    return notes


# ---------------------------------------------------------------------------------------------
# Buttons
# ---------------------------------------------------------------------------------------------

class SSF_OT_SequenceSave(bpy.types.Operator):
    """Save this set's Start, Loop and End to the pose library, to reuse in any .blend (New Animation, kind Saved)"""
    bl_idname = "scene_forge.sequence_save"
    bl_label = "Save Sequence"
    bl_options = {'REGISTER'}

    name: bpy.props.StringProperty(name="Name", default="")
    use_start: bpy.props.BoolProperty(name="Start", default=True)
    use_loop: bpy.props.BoolProperty(name="Loop", default=True)
    use_end: bpy.props.BoolProperty(name="End", default=True)
    target_only: bpy.props.BoolProperty(name="Target only", default=False,
                                        description="Save the Target's animations, not the other actors'")
    replace: bpy.props.BoolProperty(name="Replace a sequence of the same name", default=False)

    def invoke(self, context, _event):
        key, number, _part = sets_bl.current_set(context.scene)
        if not key:
            self.report({'WARNING'}, "Type a Set name, or put an animation of a set on the Target.")
            return {'CANCELLED'}
        self.name = clipsets.title(key, number)
        self.replace = False
        return context.window_manager.invoke_props_dialog(self, width=420)

    def _parts(self):
        return [p for p, on in (("start", self.use_start), ("loop", self.use_loop), ("end", self.use_end), ("", True)) if on]

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        plan = to_save(scene, self.target_only)
        have = {x[3] for x in plan}
        col = look.fields(layout)
        col.prop(self, "name")
        row = layout.row(align=True)
        for p in clipsets.PARTS:
            sub = row.row(align=True)
            sub.enabled = p in have
            sub.prop(self, f"use_{p}", toggle=True)
        col = look.fields(layout)
        col.prop(self, "target_only")
        if os.path.exists(path_of(self.name)):
            col.prop(self, "replace")
        box = look.section(layout, "It Will Save", 'ACTION')
        shown = [x for x in plan if x[3] in self._parts()]
        for top in dict.fromkeys(x[0] for x in shown):
            box.label(text=utils.actor_label(top) + ": " + ", ".join(NAMES[x[3]] for x in shown if x[0] == top),
                      icon='ARMATURE_DATA')
        if not shown:
            box.label(text="Nothing yet: no ticked part of this set is animated", icon='ERROR')

    def execute(self, context):
        try:
            path, head, notes = save(context, self.name, self._parts(), self.target_only, self.replace)
        except (SequenceProblem, OSError) as err:
            self.report({'WARNING'}, str(err))
            return {'CANCELLED'}
        self.report({'INFO'}, f"Sequence '{head['name']}' saved ({words(head)})" + "".join(f"; {n}" for n in notes)
                    + f": {path}")
        return {'FINISHED'}


class SSF_OT_SequenceDelete(bpy.types.Operator):
    """Delete this saved sequence from the library (its two files are removed). Sets already made from it stay"""
    bl_idname = "scene_forge.sequence_delete"
    bl_label = "Delete Saved Sequence"
    bl_options = {'REGISTER'}

    path: bpy.props.StringProperty(options={'HIDDEN'})

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, _context):
        if not self.path.endswith(SUFFIX) or not os.path.isfile(self.path):
            return {'CANCELLED'}
        try:
            for p in (self.path, blend_of(self.path)):
                if os.path.isfile(p):
                    os.remove(p)
        except OSError as err:   # 2.5.82 (review)
            self.report({'ERROR'}, f"Not deleted: {os.path.basename(self.path)} is in use or read-only ({err.strerror or err})")
            return {'CANCELLED'}
        self.report({'INFO'}, f"Deleted {os.path.basename(self.path)}")
        return {'FINISHED'}


_items = []


def items(_self, _context):
    """The saved sequences, for New Animation's list (kept alive here: Blender does not hold the text)."""
    _items[:] = [(p, h["name"], f"{words(h)}. From {h.get('source', '')}") for p, h in listed()] \
        or [('NONE', "(none saved yet)", "Save one with Save Sequence")]
    return _items


def draw_library(layout, context):
    """The saved sequences, for the Poses window."""
    box = look.section(layout, "Saved Sequences (Start, Loop, End)", 'ACTION')
    look.button(box, "scene_forge.sequence_save", "Save Sequence...", 'ADD', main=True)
    saved = listed()
    for path, head in saved:
        row = look.buttons(box)
        op = row.operator("scene_forge.new_animation", text=head["name"], icon='ACTION')
        op.kind, op.saved = 'SAVED', path
        row.operator("scene_forge.sequence_delete", text="", icon='X', emboss=False).path = path
        row.label(text=words(head))
    if not saved:
        look.note(box, context, "None yet: animate a set, then Save Sequence", 'INFO')
    else:
        look.tip(box, context, "Click one to make a new set from it: copies, so what is saved never changes.")


classes = (SSF_OT_SequenceSave, SSF_OT_SequenceDelete)
