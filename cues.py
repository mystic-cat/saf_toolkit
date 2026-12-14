"""Body-event cues from Blender timeline markers (pure Python, no bpy).

A timeline marker whose name starts with "sif." is a cue, and its name is the cue id
written to the scene, e.g. "sif.seed=0.5" or "sif.seed". A marker named "cue:<id>"
is a cue with any other id ("cue:sif.born=1" writes "sif.born=1"). Every other marker
is left alone.

A cue marker whose name ends in " @loop" fires on every pass of a looping stage or node
(written "repeat": "loop"); without it OSF fires the cue on the first pass only
(Animation/Scene.cpp: marks without everyLoop fire while stageLoops == 0).

Where a cue lands (checked in OSF Animation 1.4.0's source, tag v1.4.0):
  * A stage cue is { "at": <number>, "id": <string> }; a numeric "at" must be in [0, 1)
    (SceneRegistry.cpp ParseTrackTiming; "end" is the anchor for 1.0).
  * It fires when the stage clock passes at * duration (Animation/Scene.cpp).
  * The clock starts at 0 and the duration is the clip's last key time; the clip's times
    are not shifted to start at 0 (GLTFImport.cpp: duration = largest key time).
  * The stage duration is the FIRST role's clip (GraphManager.cpp), so a cue is timed
    on that clip.
Blender writes a key at frame f at time f / fps, so a clip keyed from frame 1 starts
at 1/24 s; the maths below takes the first and last key times from the written clip.
"""

import json

# SIF's beat names (SIF_Core BeatNames); seed_gut and born arrive with SIF 2.3.4.
BEATS = ("seed", "implant", "contact", "latch", "deliver", "bite",
         "struggle_start", "escaped", "failed", "suckle", "seed_gut", "born")
PREFIX = "sif."
OTHER_PREFIX = "cue:"
DECIMALS = 4
LAST_AT = 0.9999   # OSF refuses at >= 1.0
LOOP_SUFFIX = " @loop"   # marker name ending: the cue fires on every loop pass


class CueError(ValueError):
    """A marker that cannot become a cue."""


def _strip_loop(marker_name):
    name = (marker_name or "").strip()
    if name.endswith(LOOP_SUFFIX.strip()) and name[:-len(LOOP_SUFFIX.strip())].endswith(" "):
        return name[:-len(LOOP_SUFFIX.strip())].strip(), True
    return name, False


def cue_repeat(marker_name):
    """"loop" when the marker's cue fires on every loop pass, else "none"."""
    return "loop" if _strip_loop(marker_name)[1] else "none"


def with_loop(marker_name, every_loop):
    """The marker name with the every-loop ending set or taken off."""
    name, _ = _strip_loop(marker_name)
    return name + LOOP_SUFFIX if every_loop else name


def cue_id(marker_name):
    """The cue id a marker name stands for, or None if the marker is not a cue."""
    name, _ = _strip_loop(marker_name)
    if name.startswith(PREFIX) and len(name) > len(PREFIX):
        return name
    if name.startswith(OTHER_PREFIX):
        rest = name[len(OTHER_PREFIX):].strip()
        return rest or None
    return None


def make_marker_name(beat, value=""):
    """Marker name for a picked beat and an optional value: "sif.seed=0.5" or "sif.seed".

    A blank value means an equal share (needs the SIF.dll with cue counts)."""
    beat = (beat or "").strip()
    if not beat:
        raise CueError("pick a beat")
    value = (value or "").strip()
    if value:
        try:
            float(value)
        except ValueError:
            raise CueError(f"value '{value}' is not a number")
    return PREFIX + beat + (("=" + value) if value else "")


def make_other_name(text):
    """Marker name for a typed cue id that is not a SIF beat."""
    text = (text or "").strip()
    if not text:
        raise CueError("type a cue id")
    return text if text.startswith(PREFIX) else OTHER_PREFIX + text


def split_id(cid):
    """("sif.seed=0.5") -> ("seed", "0.5"); ("sif.seed") -> ("seed", ""); other ids -> (None, "")."""
    if not cid.startswith(PREFIX):
        return None, ""
    body = cid[len(PREFIX):]
    if "=" in body:
        name, value = body.split("=", 1)
        return name, value
    return body, ""


def cue_at(frame, start_frame, end_frame, fps, first_time, last_time, lead=0.0):
    """The "at" for a marker on `frame`, and a note ("" when nothing was moved).

    start_frame/end_frame: the clip's frame range (the action that was written).
    first_time/last_time: the first and last key time in the written clip (seconds).
    lead: seconds to fire earlier; clamped so the cue never lands before the clip's first key.
    Raises CueError if the marker is outside the clip's frame range.
    """
    if fps <= 0:
        raise CueError("the scene's frame rate is not positive")
    if last_time <= 0:
        raise CueError("the clip has no length")
    if frame < start_frame or frame > end_frame:
        raise CueError(f"frame {frame} is outside the clip (frames {start_frame:g} to {end_frame:g})")
    if lead < 0:
        raise CueError("the lead cannot be negative")
    t = first_time + (frame - start_frame) / fps
    note = ""
    if lead > 0:
        t -= lead
        if t < first_time:
            t = first_time
            note = "lead clamped at the clip start"
    at = round(t / last_time, DECIMALS)
    if at >= 1.0:
        at = LAST_AT
        note = (note + "; " if note else "") + "moved to just before the end (OSF needs at < 1)"
    return at, note


def preview_times(start_frame, end_frame, fps):
    """First and last key times Blender will write for a clip over this frame range."""
    return start_frame / fps, end_frame / fps


def cues_from_markers(markers, start_frame, end_frame, fps, first_time, last_time, lead=0.0):
    """markers: iterable of (name, frame). Returns (cues, skipped).

    cues: [{"at", "id", "frame", "note"}] sorted by at, then frame.
    skipped: [(name, frame, reason)] for cue markers that could not be written.
    Markers that are not cues are ignored silently.
    """
    cues, skipped = [], []
    for name, frame in markers:
        cid = cue_id(name)
        if cid is None:
            continue
        try:
            at, note = cue_at(frame, start_frame, end_frame, fps, first_time, last_time, lead)
        except CueError as err:
            skipped.append((name, frame, str(err)))
            continue
        cues.append({"at": at, "id": cid, "frame": frame, "note": note, "repeat": cue_repeat(name)})
    cues.sort(key=lambda c: (c["at"], c["frame"]))
    return cues, skipped


def lane_entry(c):
    """One cue as the pack writes it: {"at", "id"} plus "repeat": "loop" only when it repeats."""
    out = {"at": c["at"], "id": c["id"]}
    if c.get("repeat") == "loop":
        out["repeat"] = "loop"
    return out


def lane(cues):
    """The scene's "cue" list: [{"at", "id"[, "repeat"]}] in the pack's key order."""
    return [lane_entry(c) for c in cues]


def lane_text(cues):
    """One line in the pack's own style: "cue": [ { "at": 0.5, "id": "sif.seed=0.5" }, ... ]"""
    parts = ["{ " + ", ".join(json.dumps(k) + ": " + json.dumps(v) for k, v in lane_entry(c).items()) + " }"
             for c in cues]
    return '"cue": [ ' + ", ".join(parts) + " ]" if parts else '"cue": [ ]'


def report_lines(clip_name, cues, skipped, lead, fps, first_role_note=True):
    """What was written, for the text block and the export message."""
    lines = [f"{clip_name}: {len(cues)} cue(s), lead {lead:g} s, {fps:g} fps."]
    for c in cues:
        line = f"  frame {c['frame']:g} -> at {c['at']}  {c['id']}"
        if c.get("repeat") == "loop":
            line += "  (every loop)"
        if c["note"]:
            line += f"  ({c['note']})"
        lines.append(line)
    for name, frame, reason in skipped:
        lines.append(f"  NOT WRITTEN: marker '{name}' on frame {frame:g}: {reason}")
    if cues:
        lines.append("Scene line: " + lane_text(cues))
        if first_role_note:
            lines.append("OSF times cues on the first role's clip; if this clip is another role's, both clips need the same length.")
    return lines
