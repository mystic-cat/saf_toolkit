"""Morph Follow (2.5.54): which clips need her nipple bones moved with her body morphs, and the file
FF reads for it. Pure Python (no bpy): the measuring is in morphfollow_bl.

The FF session's words (12-17), for pump_milk_1: her breast morphs move only the skin; TF_Nipple_L/R
stay where the clip puts them, so the pumps on them do not follow a larger chest. FF's DLL shifts the
nipple bones by the measured amount per morph and bends her arm so each wrist moves with its nipple.
2.5.54 design (FF, his "Yes, hands and IK"): the pumps ride her hands; MARS bends each arm so the
wrist moves with the morph shift of her nipple, measured in the rest frame of the chest bone that
carries it (L_Pecs, R_Pecs). Scene Forge writes the measured table ("bones", keyed by the chest bone)
and, per scene and per clip, which arms follow which chest bone. The file sits beside the pack (ffa.osf.json -> ffa.morphfollow.json),
never inside it: OSF checks the pack's keys.
"""
import json
import os

SCHEMA = 1
THRESHOLD_M = 0.002          # a morph moving the skin less than this is left out
MEASURE = "weighted_skin"    # the weighted average shift of the skin the bone carries


def file_for(pack_path):
    """The Morph Follow file beside a pack: ffa.osf.json -> ffa.morphfollow.json."""
    folder, name = os.path.split(pack_path)
    stem = name[:-len(".osf.json")] if name.lower().endswith(".osf.json") else os.path.splitext(name)[0]
    return os.path.join(folder, stem + ".morphfollow.json")


def _clip_path(clip):
    return str(clip.get("file") or clip.get("path") or "") if isinstance(clip, dict) else (clip or "")


def _attaches(node):
    return [a for a in node.get("action", []) or []
            if isinstance(a, dict) and a.get("type") == "osf.prop.attach" and a.get("attachmentNode")]


def _side(bone):
    """'L' or 'R' from a bone name (L_Wrist, TF_Nipple_R), else ''."""
    if bone.startswith(("L_", "R_")):
        return bone[0]
    if bone.endswith(("_L", "_R")):
        return bone[-1]
    return ""


def follows(scene, arm_of, chest_parts=(), prefix="TF_"):
    """(scene entry, {clip spec: clip entry}, notes) for a scene dict as written to the pack.

    FF's design (12-17, his "Yes, hands and IK"): the props ride her hands; in a part that follows her
    chest, MARS bends each arm so the wrist moves with the morph shift of the chest point it goes with.
    A part follows when its node id is in `chest_parts` (his "Hands follow chest" tick), or when a prop
    rides a TF_ bone there (the 2.5.53 way). `arm_of` maps a wrist to {"clavicle", "chain", "with"}
    from her rig. The arms of a ticked part: the wrists holding a prop there, else both. The clip is
    the stage-1 clip of the role holding the props. ({}, {}, notes) when no part follows."""
    notes = []
    roles = [r.get("name", "") for r in scene.get("roles", []) or [] if isinstance(r, dict)]
    nodes = [n for n in scene.get("nodes", []) or [] if isinstance(n, dict)]
    by_id = {n.get("id"): n for n in nodes}
    entry = by_id.get(scene.get("entry")) or (nodes[0] if nodes else None)
    start_bone = {a.get("prop"): a["attachmentNode"] for a in (_attaches(entry) if entry else [])}
    parts, all_arms, clips = [], [], {}

    def arm(wrist, with_side=""):
        a = arm_of.get(wrist)
        if a is None:
            return None
        a = {"clavicle": a["clavicle"], "chain": list(a["chain"]), "with": a["with"]}
        if with_side and with_side != _side(wrist):
            twin = next((v for k, v in arm_of.items() if _side(k) == with_side), None)
            if twin is not None:
                a["with"] = twin["with"]
        return a

    for node in nodes:
        nid = node.get("id", "")
        acts = _attaches(node)
        on_tf = [a for a in acts if a["attachmentNode"].startswith(prefix)]
        ticked = nid in chest_parts
        if not ticked and not on_tf:
            continue
        arms, holders = [], []
        if ticked:
            in_hand = [a for a in acts if a["attachmentNode"] in arm_of]
            holders += in_hand
            wrists = sorted({a["attachmentNode"] for a in in_hand}) or sorted(arm_of)
            if not in_hand:
                notes.append(f"{nid}: no prop in her hands; both arms follow her chest")
            arms += [arm(w) for w in wrists]
        for a in on_tf:
            holders.append(a)
            wrist = start_bone.get(a.get("prop"), "")
            got = arm(wrist, _side(a["attachmentNode"])) if wrist else None
            if got is None:
                notes.append(f"{a.get('prop')} on {a['attachmentNode']}: no arm follows (it is not on a wrist "
                             "in the first part" + (f"; it is on {wrist}" if wrist else "") + ")")
            else:
                arms.append(got)
        arms = sorted({json.dumps(x, sort_keys=True): x for x in arms if x}.values(), key=lambda x: x["chain"])
        if not arms:
            continue
        role = holders[0].get("role", "") if holders else ""
        idx = roles.index(role) if role in roles else 0
        stages = node.get("stages") or []
        stage_clips = (stages[0].get("clips") if stages and isinstance(stages[0], dict) else None) or []
        spec = _clip_path(stage_clips[idx]) if idx < len(stage_clips) else ""
        if not spec:
            notes.append(f"{nid}: no clip for her role; nothing follows there")
            continue
        clips[spec] = {"scene": scene.get("id", ""), "part": nid, "arms": arms}
        parts.append(nid)
        for x in arms:
            if x not in all_arms:
                all_arms.append(x)
    if not clips:
        return {}, {}, notes
    return {"parts": parts, "arms": sorted(all_arms, key=lambda x: x["chain"])}, clips, notes


NEAR_M, FAR_M = 0.01, 0.10   # FF (12-17): weight 1 at 1 cm or less from the nipple, 0 at 10 cm or more
STEP_FRAMES = 2              # a sample every 2 frames, and the first and last frame
PART_OF_NODE = {"in": "start", "loop": "loop", "out": "end"}


def clipsets_part(name):
    """'start', 'loop', 'end' or '' from an animation name (seed_drain_1_loop)."""
    words = name.lower().replace("-", "_").split("_")
    return next((w for w in ("start", "loop", "end") if w in words), "")


def weight_of(distance, near=NEAR_M, far=FAR_M):
    """1 at `near` metres or closer, 0 at `far` or more, smoothstep between."""
    if distance <= near:
        return 1.0
    if distance >= far:
        return 0.0
    t = (far - distance) / (far - near)
    return t * t * (3.0 - 2.0 * t)


def curve(samples, node, tol=0.01):
    """The "weights" curve [[seconds, weight], ...] for a part from [(seconds, weight)] in time order.

    FF's MARS reads it linear between points, held past the ends. The Start ends at 1 and the End
    starts at 1, so the arms meet the Loop (which has no curve, 1 throughout). Points that a straight
    line through their neighbours gives within `tol` are left out."""
    pts = [[round(float(t), 4), round(float(w), 3)] for t, w in samples]
    if not pts:
        return []
    if node == "in":
        pts[-1][1] = 1.0
    elif node == "out":
        pts[0][1] = 1.0
    out = [pts[0]]
    for i in range(1, len(pts) - 1):
        a, b, c = out[-1], pts[i], pts[i + 1]
        span = c[0] - a[0]
        guess = a[1] + (c[1] - a[1]) * ((b[0] - a[0]) / span) if span > 0 else a[1]
        if abs(guess - b[1]) > tol:
            out.append(b)
    if len(pts) > 1:
        out.append(pts[-1])
    return out


def young_follows(scene, parts, her_idx, young_idx, with_, chain, bone, parents=()):
    """(scene entry part, {clip spec: clip entry}, notes) for the parts where the young nursing on her
    follows her chest (2.5.59, FF for MARS 0.4.7; his words: "the dynamic offset of the young during
    nursing with IK like the pumps").

    Her clip of each part gets "chest": [{"with": the pec on the linked nipple's side, "chain": her
    bones from under Root down to the pec's parent}]; MARS composes them for the nipple's morph shift
    in her model space. The young's clip gets "young": {"with", "bone"}: MARS adds the shift to that
    bone's local translation; "parents" are the young's bones from under Root down to that bone's parent
    (MARS 0.4.7 composes them; [] for COM). ({}, {}, notes) when no part is ticked."""
    notes, clips, done = [], {}, []
    if not parts:
        return {}, {}, notes
    for node in scene.get("nodes", []) or []:
        if not isinstance(node, dict) or node.get("id") not in parts:
            continue
        nid = node["id"]
        stages = node.get("stages") or []
        stage_clips = (stages[0].get("clips") if stages and isinstance(stages[0], dict) else None) or []
        her = _clip_path(stage_clips[her_idx]) if her_idx < len(stage_clips) else ""
        young = _clip_path(stage_clips[young_idx]) if 0 <= young_idx < len(stage_clips) else ""
        if not her or not young:
            notes.append(f"{nid}: no clip for {'her' if not her else 'the young'}; the young does not follow there")
            continue
        clips[her] = {"scene": scene.get("id", ""), "part": nid, "chest": [{"with": with_, "chain": list(chain)}]}
        clips[young] = {"scene": scene.get("id", ""), "part": nid,
                        "young": {"with": with_, "bone": bone, "parents": list(parents)}}
        done.append(nid)
    if not done:
        return {}, {}, notes
    return {"parts": done, "with": with_, "bone": bone}, clips, notes


def join(entry, clips, y_entry, y_clips):
    """The hands' (follows) and the young's (young_follows) entries in one: a clip in both keeps both."""
    out_entry = dict(entry or {})
    if y_entry:
        out_entry["young"] = y_entry
    out = {k: dict(v) for k, v in (clips or {}).items()}
    for spec, c in (y_clips or {}).items():
        if spec in out:
            out[spec].update({k: v for k, v in c.items() if k not in ("scene", "part")})
        else:
            out[spec] = dict(c)
    return out_entry, out


def chest_points(scene_entry):
    """The chest bones the table is measured for: every arm's "with", and the young's."""
    e = scene_entry or {}
    pts = {a["with"] for a in e.get("arms", [])}
    if (e.get("young") or {}).get("with"):
        pts.add(e["young"]["with"])
    return sorted(pts)


def merged(old, scene_id, scene_entry, clips, bones=None, body="", source=None):
    """The file's new content: this scene's entries (and its clips) replaced, every other scene and
    clip kept; measured bones replaced bone by bone. With no scene entry this scene is taken out."""
    out = dict(old) if isinstance(old, dict) else {}
    out["schema"] = SCHEMA
    if body:
        out["body"] = body
    if source:
        out["source"] = source
    # 2.5.54: the table is in her chest bones' frame (L_Pecs, R_Pecs); nipple bones are not moved
    all_bones = {k: v for k, v in (out.get("bones") or {}).items() if not k.startswith("TF_Nipple")}
    for name, table in (bones or {}).items():
        all_bones[name] = table
    out["bones"] = all_bones
    scenes = {k: v for k, v in (out.get("scenes") or {}).items() if k != scene_id}
    old_clips = {k: v for k, v in (out.get("clips") or {}).items()
                 if not (isinstance(v, dict) and v.get("scene") == scene_id)}
    if scene_entry:
        scenes[scene_id] = scene_entry
        old_clips.update(clips)
    out["scenes"] = dict(sorted(scenes.items()))
    out["clips"] = dict(sorted(old_clips.items()))
    order = ["schema", "body", "source", "bones", "scenes", "clips"]
    return {k: out[k] for k in order if k in out} | {k: v for k, v in out.items() if k not in order}


def render(data):
    """The file's text: one morph per line, so a diff shows what changed."""
    lines = ["{"]
    keys = list(data.keys())
    for i, k in enumerate(keys):
        comma = "," if i < len(keys) - 1 else ""
        v = data[k]
        if k == "bones" and isinstance(v, dict) and v:
            lines.append(f'  "bones": {{')
            bnames = list(v.keys())
            for j, b in enumerate(bnames):
                lines.append(f'    {json.dumps(b)}: {{')
                items = list((v[b] or {}).items())
                for m, (name, vec) in enumerate(items):
                    tail = "," if m < len(items) - 1 else ""
                    lines.append(f"      {json.dumps(name)}: {json.dumps(vec)}{tail}")
                lines.append("    }" + ("," if j < len(bnames) - 1 else ""))
            lines.append("  }" + comma)
        elif k in ("scenes", "clips") and isinstance(v, dict) and v:
            lines.append(f"  {json.dumps(k)}: {{")
            names = list(v.keys())
            for j, n in enumerate(names):
                lines.append(f"    {json.dumps(n)}: {json.dumps(v[n])}" + ("," if j < len(names) - 1 else ""))
            lines.append("  }" + comma)
        else:
            lines.append(f"  {json.dumps(k)}: {json.dumps(v)}{comma}")
    lines.append("}")
    return "\n".join(lines) + "\n"


def read(path):
    """The file's content, {} when missing. Raises ValueError when it does not parse."""
    if not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"{os.path.basename(path)} is not a JSON object")
    return data
