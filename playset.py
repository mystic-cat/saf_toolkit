"""Play Set: the set's Start, then its Loop a chosen number of times, then its End, back to back
in the viewport at the scene's frame rate, for every actor in the file that has those
animations (IK on or off). Stop, or the end of End, puts every rig, its animation, its pose,
the frame range and the current frame back exactly as they were. Nothing is keyed, no NLA
strip or action is made, and no animation is put on a rig: each part's keys are read at the
playing frame and set as the pose (as an unkeyed pose shows), so the animations, their users
and the timeline are never touched.

The clock: a timer works out the frame from the time since Play (frames are dropped when the
viewport is slow, so the set keeps its real length)."""
import math
import time

import bpy

from . import clipsets
from . import ikrig
from . import look
from . import sets_bl
from . import track_bl

PART_NAMES = {"start": "Start", "loop": "Loop", "end": "End"}
TIMER_S = 1.0 / 120.0

_state = None        # the running playback (dict), or None
_last = []           # the lines of the last Play Set, shown under the button


class PlayProblem(Exception):
    """Play Set cannot start; the text is for him."""


def playing():
    return _state is not None


def last_lines():
    return list(_last)


# ---- what to play ----

def plan(scene, loops):
    """(title, [segment], lines). A segment: part, pass, of, f0, f1, cast {rig: action}."""
    key, number, _part = sets_bl.current_set(scene)
    if not key:
        raise PlayProblem("Type a Set name on SF Export (or put an animation of the set, e.g. "
                          "seed_drain_1_start, on the Target), then Play Set.")
    found, problems = sets_bl.set_actions(scene, key, number)
    lines = list(problems)
    parts = {}
    tops = {}
    for top, rig, act, part, _actor, _vco in found:
        if part in PART_NAMES:
            parts.setdefault(part, {})[rig] = act
            tops[rig] = top
    title = f"{key}_{number}"
    segs = []
    for part in clipsets.PARTS:
        cast = parts.get(part)
        if not cast:
            lines.append(f"No {PART_NAMES[part]} animation of {title} in this file: skipped.")
            continue
        f0 = min(int(math.floor(a.frame_range[0])) for a in cast.values())
        f1 = max(int(math.ceil(a.frame_range[1])) for a in cast.values())
        reps = max(1, loops) if part == "loop" else 1
        for i in range(reps):
            segs.append({"part": part, "pass": i + 1, "of": reps, "f0": f0, "f1": max(f1, f0), "cast": cast})
    if not segs:
        raise PlayProblem(f"No Start, Loop or End animation of {title} in this file (named like "
                          f"{title}_start, {title}_loop, {title}_end).")
    for part, cast in parts.items():
        for rig, act in cast.items():
            if ikrig.has_controls(rig) and not ikrig.has_handle_keys(act):
                lines.append(f"'{act.name}' has no IK handle keys yet: it plays with its own keys "
                             f"(Save/Export Set keys the handles from them).")
        for rig, top in tops.items():
            if rig not in cast:
                lines.append(f"{top.name} has no {PART_NAMES[part]} animation: it shows its own animation then (or holds still if it has none).")
    return title, segs, lines


# ---- what to put back ----

_POSE_PROPS = ("location", "rotation_quaternion", "rotation_euler", "rotation_axis_angle", "scale")


def _capture(scene, rigs):
    snap = {"scene": scene, "frame": (scene.frame_current, scene.frame_subframe),
            "range": (scene.frame_start, scene.frame_end),
            "preview": (scene.use_preview_range, scene.frame_preview_start, scene.frame_preview_end),
            "rigs": {}}
    for rig in rigs:
        ad = rig.animation_data
        snap["rigs"][rig] = {
            "had_ad": ad is not None,
            "action": ad.action if ad is not None else None,
            "object": (tuple(rig.location), tuple(rig.rotation_quaternion), tuple(rig.rotation_euler),
                       tuple(rig.rotation_axis_angle), tuple(rig.scale)),
            "pose": {p.name: tuple(tuple(getattr(p, k)) for k in _POSE_PROPS) for p in rig.pose.bones},
            "mutes": [(c, c.mute) for p in rig.pose.bones for c in p.constraints
                      if c.name in ikrig.CONSTRAINT_NAMES],
        }
    return snap


def _restore(snap):
    scene = snap["scene"]
    track_bl.play_done(scene)
    for rig, r in snap["rigs"].items():
        ad = rig.animation_data
        if r["had_ad"]:
            if ad is None:
                ad = rig.animation_data_create()
            if ad.action != r["action"]:
                ad.action = r["action"]
        elif ad is not None:
            rig.animation_data_clear()
    scene.frame_start, scene.frame_end = snap["range"]
    scene.use_preview_range, scene.frame_preview_start, scene.frame_preview_end = snap["preview"]
    frame, sub = snap["frame"]
    scene.frame_set(frame, subframe=sub)
    # the pose as it was, unkeyed edits included (frame_set alone would read the keys)
    for rig, r in snap["rigs"].items():
        for c, muted in r["mutes"]:
            if c.mute != muted:
                c.mute = muted
        loc, q, e, aa, sc = r["object"]
        rig.location, rig.rotation_quaternion, rig.rotation_euler = loc, q, e
        rig.rotation_axis_angle, rig.scale = aa, sc
        for name, values in r["pose"].items():
            p = rig.pose.bones.get(name)
            if p is None:
                continue
            for k, v in zip(_POSE_PROPS, values):
                setattr(p, k, v)
    bpy.context.view_layer.update()


# ---- playing ----

def _headers(text):
    wm = bpy.context.window_manager
    for window in wm.windows:
        for area in window.screen.areas:
            if area.type == 'VIEW_3D':
                area.header_text_set(text)
                area.tag_redraw()
            elif text is None and area.type == 'NODE_EDITOR':      # an interaction's graph shows what plays
                area.tag_redraw()


def now_text(st=None):
    st = st or _state
    if st is None:
        return ""
    if "now" in st:            # an interaction (interact_bl) says its own
        return st["now"](st)
    seg = st["segs"][st["seg"]]
    part = PART_NAMES[seg["part"]]
    passes = f" {seg['pass']} of {seg['of']}" if seg["of"] > 1 else ""
    return f"Playing {st['title']}: {part}{passes}, frame {st['frame']}"


def _channels(rig, action, cache):
    """[(fcurve, owner, attribute, index or None)] of the action's curves this rig has."""
    key = (rig.name, action.name)
    if key in cache:
        return cache[key]
    out = []
    for fc in action.fcurves:
        left, _dot, attr = fc.data_path.rpartition(".")
        try:
            owner = rig.path_resolve(left) if left else rig
            value = getattr(owner, attr)
        except (ValueError, AttributeError, TypeError):
            continue
        out.append((fc, owner, attr, fc.array_index if hasattr(value, "__len__") else None))
    cache[key] = out
    return out


def _pose(st, index, frame):
    """Each rig shows its animation of the segment at frame (a rig without one, its own)."""
    seg = st["segs"][index]
    # 2.5.51: each Bone Track link on only in the part shown (made in the Loop: off in Start, End)
    track_bl.play_as(st["scene"], {rig.name: seg["cast"].get(rig, r["action"]).name
                                   for rig, r in st["snap"]["rigs"].items()
                                   if seg["cast"].get(rig, r["action"]) is not None})
    for rig, r in st["snap"]["rigs"].items():
        action = seg["cast"].get(rig, r["action"])
        if action is None:
            continue
        home = st["cache"].get((rig.name, action.name, "home"), False)
        if home is False:       # 2.5.124: a clip that does not move the rig's own bone, after one that does
            from . import packimport_bl
            home = st["cache"][(rig.name, action.name, "home")] = packimport_bl.home_basis(rig, action)
        if home is not None:
            rig.matrix_basis = home
        if r["mutes"]:
            # IK on: an animation without handle keys shows its own keys, not the handles
            # where another animation left them.
            plain = not ikrig.has_handle_keys(action)
            for c, _m in r["mutes"]:
                if c.mute != plain:
                    c.mute = plain
        for fc, owner, attr, i in _channels(rig, action, st["cache"]):
            v = fc.evaluate(frame)
            if i is None:
                setattr(owner, attr, type(getattr(owner, attr))(v))
            else:
                getattr(owner, attr)[i] = v
        from . import xenoparts_bl
        xpart = xenoparts_bl.rigs_of(xenoparts_bl.pair_of(rig)).get("part")
        xact = xenoparts_bl.part_action_for(xpart, action, create=False) if xpart is not None else None
        if xact is not None:
            for fc, owner, attr, i in _channels(xpart, xact, st["cache"]):
                v = fc.evaluate(frame)
                if i is None:
                    setattr(owner, attr, type(getattr(owner, attr))(v))
                else:
                    getattr(owner, attr)[i] = v
    if st.get("mix") is not None:      # an interaction: eased over from the pose shown before (OSF's blend)
        st["mix"](st)
    bpy.context.view_layer.update()


def show(st, position):
    """Show the set `position` frames after Play (float). False once End is over."""
    start = 0
    for i, seg in enumerate(st["segs"]):
        n = seg["f1"] - seg["f0"] + 1
        if position < start + n:
            frame = seg["f0"] + int(position - start)
            if i != st["seg"] or frame != st["frame"] or not st["shown"]:
                st["seg"], st["frame"], st["shown"] = i, frame, True
                _pose(st, i, frame)
                _headers(now_text(st) + "   (Stop: SF Export or SF Scene)")
            return True
        start += n
    return False


def length_frames(st):
    return sum(seg["f1"] - seg["f0"] + 1 for seg in st["segs"])


def _tick():
    st = _state
    if st is None:
        return None
    try:
        now = time.perf_counter() - st["t0"]
        if not (st["step"](st, now) if "step" in st else show(st, now * st["fps"])):
            stop(bpy.context, finished=True)
            return None
    except ReferenceError:  # the file changed under it
        _drop()
        return None
    return TIMER_S


def start(context, loops, timer=True):
    """Start playing; returns the state. Raises PlayProblem."""
    global _state, _last
    stop(context)
    scene = context.scene
    title, segs, lines = plan(scene, loops)
    rigs = [rig for _t, rig, _a, _v in sets_bl.scene_actors(scene)]
    snap = _capture(scene, rigs)
    render = scene.render
    _state = {"scene": scene, "title": title, "segs": segs, "lines": lines, "snap": snap,
              "fps": render.fps / (render.fps_base or 1.0), "t0": time.perf_counter(),
              "seg": 0, "frame": segs[0]["f0"], "shown": False, "cache": {}}
    _last = lines
    show(_state, 0.0)
    if timer:
        bpy.app.timers.register(_tick, first_interval=TIMER_S)
    return _state


def _drop():
    global _state
    _state = None
    track_bl.play_done()
    if bpy.app.timers.is_registered(_tick):
        bpy.app.timers.unregister(_tick)
    try:
        _headers(None)
    except Exception:
        pass


def stop(context, finished=False):
    """Stop and put everything back. Returns True if it was playing."""
    st = _state
    if st is None:
        return False
    _drop()
    _restore(st["snap"])
    return True


@bpy.app.handlers.persistent
def _before_save(_dummy):
    stop(bpy.context)  # the file is saved as it was before Play


@bpy.app.handlers.persistent
def _before_load(_dummy):
    _drop()            # the file goes away; nothing to put back


# ---- buttons ----

class SSF_OT_PlaySet(bpy.types.Operator):
    """Play the set's Start, then its Loop the chosen number of times, then its End, back to back in the viewport for every actor that has them. Stop puts every rig, animation and frame back as it was"""
    bl_idname = "scene_forge.play_set"
    bl_label = "Play Set"
    bl_options = {'REGISTER'}

    def execute(self, context):
        try:
            st = start(context, context.scene.ssf_play_loops)
        except PlayProblem as err:
            self.report({'WARNING'}, str(err))
            return {'CANCELLED'}
        order = []
        for seg in st["segs"]:
            name = PART_NAMES[seg["part"]]
            if seg["pass"] == 1:
                order.append(name + (f" x{seg['of']}" if seg["of"] > 1 else ""))
        secs = length_frames(st) / st["fps"]
        msg = f"Playing {st['title']}: {', '.join(order)} ({secs:.1f} s)."
        if st["lines"]:
            msg += " " + " ".join(st["lines"])
        self.report({'INFO'}, msg)
        return {'FINISHED'}


class SSF_OT_PlayStop(bpy.types.Operator):
    """Stop playing the set and put every rig, its animation, the frame range and the current frame back as they were"""
    bl_idname = "scene_forge.play_stop"
    bl_label = "Stop"
    bl_options = {'REGISTER'}

    def execute(self, context):
        if not stop(context):
            self.report({'INFO'}, "Nothing is playing.")
            return {'CANCELLED'}
        self.report({'INFO'}, "Stopped: every rig, animation and frame is as it was.")
        return {'FINISHED'}


def draw_play(layout, context):
    body = look.section(layout, "Watch the Set", 'PLAY')
    if playing():
        body.label(text=now_text(), icon='PLAY')
        look.button(body, "scene_forge.play_stop", icon='SNAP_FACE', main=True)
        for line in _state["lines"]:
            look.note(body, context, line, 'INFO')
        return
    row = look.buttons(body)
    row.operator("scene_forge.play_set", icon='PLAY')
    row.prop(context.scene, "ssf_play_loops", text="Loops")
    for line in _last:
        look.note(body, context, line, 'INFO')


classes = (SSF_OT_PlaySet, SSF_OT_PlayStop)


def register_props():
    bpy.types.Scene.ssf_play_loops = bpy.props.IntProperty(
        name="Loops", default=3, min=1, max=99,
        description="How many times Play Set plays the Loop between Start and End")
    if _before_save not in bpy.app.handlers.save_pre:
        bpy.app.handlers.save_pre.append(_before_save)
    if _before_load not in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.append(_before_load)


def unregister_props():
    _drop()
    del bpy.types.Scene.ssf_play_loops
    for handlers, fn in ((bpy.app.handlers.save_pre, _before_save), (bpy.app.handlers.load_pre, _before_load)):
        if fn in handlers:
            handlers.remove(fn)
