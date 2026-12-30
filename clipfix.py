"""Make an exported glTF clip ready for OSF Animation.

Pure Python (no bpy), so it is tested outside Blender.

Two fixes, the same ones the FF pack needed for its SAF-era clips
(fertility-framework-animations, tools/build_osf_clips.py):
1. The export root node loses its static rotation. Blender's glTF exporter
   puts the up-axis turn there, and OSF keeps an export root's rotation,
   which pitches the actor 90 degrees.
2. The body animation (the one with the most channels) is moved to index 0,
   because OSF plays only the first animation in a file.
"""
import json

ROOT_NAMES = ("root", "humanexportroot")

# Animations the export writes for other actors' actions while it renames them out of the
# way. SAF_TMP_ is the name used before the rename to Stellar Scene Forge.
TMP_PREFIXES = ("SSF_TMP_", "SAF_TMP_")

# IK Legs and Arms' control bones (ikrig.CONTROL_PREFIX): never in a clip.
CONTROL_PREFIXES = ("SSF_IK_",)
# Scene Forge's contact markers on her skin (markers.NAMES, 2.5.42): never in a clip. The export
# leaves them unselected; the clip check refuses a clip that still carries one (2.5.43 backstop).
MARKER_NODES = ("L_Nipple_Marker", "R_Nipple_Marker", "Front_Opening_Marker", "Back_Opening_Marker")


class ClipError(Exception):
    """The clip cannot be fixed safely."""


def fix_gltf_data(gltf, prefer=None, drop_prefix=None, strip_scale=False):
    """Fix a loaded glTF dict in place. Returns a report dict.

    prefer: the actor's own action name; it is put first when present.
    drop_prefix: animations whose name starts with this are removed (Blender's
    "actions" export mode also writes other actors' actions that fit the rig).
    strip_scale: the actor was posed at a size (its top object scaled evenly). The root's
    scale is removed: the game applies the actor's own scale to the whole clip, travel
    included, so the clip plays as posed when the game shows the actor at that size.
    """
    anims = gltf.get("animations") or []
    if not anims:
        raise ClipError("the file has no animation")
    dropped_anims = []
    if drop_prefix:
        # The actor's own action is kept even if an old export left it with a temp name.
        kept = [a for a in anims if not a.get("name", "").startswith(drop_prefix)
                or (prefer and a.get("name") == prefer)]
        if not kept:
            raise ClipError("the actor has no action of its own")
        dropped_anims = [a.get("name", "") for a in anims if a not in kept]
        anims[:] = kept
    roots = _root_node_indices(gltf)
    static_dropped = _drop_static_root_channels(gltf, anims, roots)
    stripped = []
    scales = []
    for index in roots:
        node = gltf["nodes"][index]
        if strip_scale and "scale" in node:
            sx, sy, sz = node["scale"]
            if max(abs(sx - sy), abs(sx - sz)) > 1e-4:
                raise ClipError("the root '%s' is not evenly scaled" % node.get("name", index))
            for anim in anims:
                for channel in anim.get("channels", []):
                    target = channel.get("target", {})
                    if target.get("node") == index and target.get("path") == "scale":
                        raise ClipError("an animation scales the root node '%s'" % node.get("name", index))
            scales.append(round(sx, 4))
            del node["scale"]
        if "rotation" not in node:
            continue
        for anim in anims:
            for channel in anim.get("channels", []):
                target = channel.get("target", {})
                if target.get("node") == index and target.get("path") == "rotation":
                    raise ClipError("the rig object itself is keyed to turn (the export root '%s'); "
                                    "key the bones under it instead, or delete the rig object's own keys "
                                    "(group 'Object Transforms' in the Graph Editor)" % node.get("name", index))
        del node["rotation"]
        stripped.append(node.get("name", str(index)))
    named = [i for i, a in enumerate(anims) if prefer and a.get("name") == prefer]
    body = named[0] if named else max(range(len(anims)), key=lambda i: len(anims[i].get("channels", [])))
    moved = body != 0
    if moved:
        anims.insert(0, anims.pop(body))
    if dropped_anims or static_dropped:
        _compact(gltf)
    return {
        "static_root_channels_dropped": static_dropped,
        "roots_fixed": stripped,
        "root_scale": scales[0] if scales else 1.0,
        "first_animation": anims[0].get("name", ""),
        "channels": len(anims[0].get("channels", [])),
        "moved_to_first": moved,
        "other_animations": [a.get("name", "") for a in anims[1:]],
        "dropped_animations": dropped_anims,
    }


_REST = {"rotation": (0.0, 0.0, 0.0, 1.0), "translation": (0.0, 0.0, 0.0), "scale": (1.0, 1.0, 1.0)}


def _contact():
    try:
        from . import contact
    except ImportError:
        import contact
    return contact


def _embedded(gltf):
    buffers = gltf.get("buffers") or []
    return len(buffers) == 1 and buffers[0].get("uri", "").startswith("data:")


def _same(path, value, rest, tol=1e-5):
    if path == "rotation" and sum(a * b for a, b in zip(value, rest)) < 0:
        value = tuple(-v for v in value)   # q and -q are the same turn
    return all(abs(a - b) <= tol for a, b in zip(value, rest))


def _drop_static_root_channels(gltf, anims, roots):
    """Remove root channels that only hold the root's own rest value on every key.

    Keys on the rig object itself (Blender's 'Object Transforms', e.g. Insert Keyframe in
    Object Mode) make the exporter write the root's static up-axis turn as a channel; it
    then cannot be stripped like a static rotation. A channel that never moves the root
    off its rest says nothing, so it goes. Returns ['<animation>: <path>', ...]."""
    if not roots or not _embedded(gltf):
        return []
    contact = _contact()
    cache, dropped = {}, []
    for anim in anims:
        keep = []
        for channel in anim.get("channels", []):
            target = channel.get("target", {})
            path = target.get("path")
            if target.get("node") in roots and path in _REST:
                node = gltf["nodes"][target["node"]]
                rest = tuple(node.get(path, _REST[path]))
                sampler = anim["samplers"][channel["sampler"]]
                try:
                    values = contact.read_accessor(gltf, sampler["output"], cache)
                except (contact.ContactError, KeyError, IndexError):
                    values = None
                if values and all(_same(path, v, rest) for v in values):
                    dropped.append("%s: %s" % (anim.get("name", ""), path))
                    continue
            keep.append(channel)
        if len(keep) != len(anim.get("channels", [])):
            anim["channels"] = keep
            contact._drop_unused_samplers(anim)
    return dropped


def _compact(gltf):
    """Rebuild the buffer with only the data the kept animations use (dropped animations'
    keys otherwise stay in the file: 6.8 MB clips in 2.5.26)."""
    if not _embedded(gltf):
        return
    contact = _contact()
    cache = {}
    contact.compact(gltf, cache)
    contact._flush(gltf, cache)


# Bones a clip leaves alone unless the author keyed them: VCO's TFPhysics springs, and
# the face bones (the game drives expressions; the FF pack's clips carry no face channels).
UNDRIVEN_PREFIXES = ("TF_", "faceBone_")


def drop_unkeyed_physics(gltf, keyed_names):
    """Remove channels driving physics (TF_*) and face (faceBone_*) bones the author did not key.

    Blender's forced sampling writes a channel for every bone, which would hold the
    physics springs and the face at rest for the whole scene. Returns the number of
    channels removed. Unused samplers are dropped and the rest renumbered.
    """
    nodes = gltf.get("nodes") or []
    removed = 0
    for anim in gltf.get("animations") or []:
        keep = []
        for channel in anim.get("channels", []):
            index = channel.get("target", {}).get("node")
            name = nodes[index].get("name", "") if index is not None and index < len(nodes) else ""
            if name.startswith(UNDRIVEN_PREFIXES) and name not in keyed_names:
                removed += 1
                continue
            keep.append(channel)
        used = sorted({c["sampler"] for c in keep})
        remap = {old: new for new, old in enumerate(used)}
        anim["samplers"] = [anim["samplers"][i] for i in used]
        for channel in keep:
            channel["sampler"] = remap[channel["sampler"]]
        anim["channels"] = keep
    return removed


PHYSICS_PREFIX = "TF_"
# OSF builds a clip's skeleton from every node in the file, keyed or not, and writes an unkeyed
# joint's rest transform onto the actor's bone of that name every frame (OSF 1.4.0
# GLTFImport.cpp 274-316, 470-483; Graph.cpp 204-238). So a clip must not even contain a node for
# a bone the game moves. The FF pack's working VCO clips (xenogrub_birth_f_1_vco, mate, nurse) have
# no TF_ node and none of these four VCO twist helpers; every other node of ours they have too.
GAME_DRIVEN_NODES = ("L_HipHalf", "R_HipHalf", "L_ShoulderHalf", "R_ShoulderHalf")


def drop_channels(gltf, names):
    """Remove every channel driving a node named in `names` (the nodes stay: the skeleton is
    whole, only those bones go unanimated). Returns the number of channels removed."""
    names = set(names)
    if not names:
        return 0
    nodes = gltf.get("nodes") or []
    removed = 0
    for anim in gltf.get("animations") or []:
        keep = []
        for channel in anim.get("channels", []):
            index = channel.get("target", {}).get("node")
            name = nodes[index].get("name", "") if index is not None and index < len(nodes) else ""
            if name in names:
                removed += 1
                continue
            keep.append(channel)
        used = sorted({c["sampler"] for c in keep})
        remap = {old: new for new, old in enumerate(used)}
        anim["samplers"] = [anim["samplers"][i] for i in used]
        for channel in keep:
            channel["sampler"] = remap[channel["sampler"]]
        anim["channels"] = keep
    return removed


def physics_nodes(gltf):
    """Names of the TF_ physics bones in the file, keyed or not: OSF holds every one at its
    clip pose or rest pose, so the game's physics cannot move it."""
    return sorted(n.get("name", "") for n in gltf.get("nodes") or [] if n.get("name", "").startswith(PHYSICS_PREFIX))


def drop_nodes(gltf, prefixes, keep=()):
    """Remove the nodes whose name starts with one of prefixes, with everything under them
    and every channel that drives them (IK Legs and Arms' control bones live only in the
    .blend). Node indices are renumbered everywhere; returns the names removed."""
    nodes = gltf.get("nodes") or []
    gone = set()
    keep = set(keep)
    stack = [i for i, n in enumerate(nodes) if n.get("name", "").startswith(tuple(prefixes)) and n.get("name", "") not in keep]
    while stack:
        i = stack.pop()
        if i in gone:
            continue
        gone.add(i)
        stack.extend(c for c in (nodes[i].get("children") or []) if nodes[c].get("name", "") not in keep)
    if not gone:
        return []
    remap, kept = {}, []
    for i, node in enumerate(nodes):
        if i not in gone:
            remap[i] = len(kept)
            kept.append(node)
    for node in kept:
        if "children" in node:
            node["children"] = [remap[c] for c in node["children"] if c in remap]
            if not node["children"]:
                del node["children"]
    for scene in gltf.get("scenes") or []:
        if "nodes" in scene:
            scene["nodes"] = [remap[c] for c in scene["nodes"] if c in remap]
    for skin in gltf.get("skins") or []:
        if any(j in gone for j in skin.get("joints", [])):
            raise ClipError("a skin uses a control bone; export without skins")
        skin["joints"] = [remap[j] for j in skin.get("joints", [])]
        if "skeleton" in skin:
            skin["skeleton"] = remap[skin["skeleton"]]
    for anim in gltf.get("animations") or []:
        keep = [c for c in anim.get("channels", []) if c.get("target", {}).get("node") not in gone]
        for c in keep:
            if "node" in c.get("target", {}):
                c["target"]["node"] = remap[c["target"]["node"]]
        used = sorted({c["sampler"] for c in keep})
        renum = {old: new for new, old in enumerate(used)}
        anim["samplers"] = [anim["samplers"][i] for i in used]
        for c in keep:
            c["sampler"] = renum[c["sampler"]]
        anim["channels"] = keep
    names = [nodes[i].get("name", str(i)) for i in sorted(gone)]
    gltf["nodes"] = kept
    return names


def fix_gltf_file(path, keyed_names=None, prefer=None, drop_prefix=None, strip_scale=False, drop_node_prefixes=(),
                  leave_out=(), keep_nodes=()):
    """Fix a .gltf file on disk in place. Returns the report dict.

    keyed_names: bone names the author keyed; when given, unkeyed physics bones lose
    their channels (drop_unkeyed_physics).
    drop_node_prefixes: nodes named so are removed first (drop_nodes).
    leave_out: bone names whose channels are removed (physics, helper and still face bones).
    keep_nodes: names drop_node_prefixes spares (a physics bone held by a Bone Track link, 2.5.46).
    """
    if not path.lower().endswith(".gltf"):
        raise ClipError("only .gltf files are fixed: %s" % path)
    with open(path, "r", encoding="utf-8") as fh:
        gltf = json.load(fh)
    dropped_nodes = drop_nodes(gltf, drop_node_prefixes, keep_nodes) if drop_node_prefixes else []
    report = fix_gltf_data(gltf, prefer=prefer, drop_prefix=drop_prefix, strip_scale=strip_scale)
    if dropped_nodes and not (report["dropped_animations"] or report["static_root_channels_dropped"]):
        _compact(gltf)      # 2.5.122: the removed bones' keys go too when nothing else was dropped
    report["dropped_nodes"] = dropped_nodes
    report["physics_channels_dropped"] = drop_unkeyed_physics(gltf, keyed_names) if keyed_names is not None else 0
    report["left_out_channels"] = drop_channels(gltf, leave_out)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(gltf, fh, separators=(",", ":"))
    return report


def check_gltf(gltf, temp_prefixes=TMP_PREFIXES, allow_physics=False, linked_physics=()):
    """Check a clip the way OSF will play it. Returns (problems, warnings), lists of text.

    Problems stop the clip playing right: the export root turned or scaled (the actor
    pitches or resizes), or the body animation not first (OSF plays only the first).
    Warnings do not: a leftover temp animation (OSF ignores it; it doubles the file).
    Animated TF_ physics bones are a problem (the game's physics cannot move them: the body
    goes stiff), a warning only with allow_physics (kept on purpose).
    """
    problems, warnings = [], []
    anims = gltf.get("animations") or []
    if not anims:
        return ["the file has no animation"], warnings
    nodes = gltf.get("nodes") or []
    roots = set(_root_node_indices(gltf))
    for scene in gltf.get("scenes") or []:
        roots.update(scene.get("nodes") or [])
    for index in sorted(roots):
        node = nodes[index]
        name = node.get("name", str(index))
        rot = node.get("rotation")
        if rot and (abs(abs(rot[3]) - 1.0) > 1e-6 or any(abs(v) > 1e-6 for v in rot[:3])):
            problems.append("the export root '%s' has a rotation" % name)
        if any(abs(v - 1.0) > 1e-6 for v in node.get("scale", (1.0, 1.0, 1.0))):
            problems.append("the export root '%s' has a scale" % name)
        if "matrix" in node:
            problems.append("the export root '%s' has a matrix" % name)
    marks = [n.get("name", "") for n in nodes if n.get("name", "") in MARKER_NODES]
    if marks:
        problems.append("contact markers are in the clip (%s); they are posing aids only" % ", ".join(marks))
    controls = [n.get("name", "") for n in nodes if n.get("name", "").startswith(CONTROL_PREFIXES)]
    if controls:
        problems.append("IK control bones are in the clip (%s)" % ", ".join(controls[:4]))
    physics = physics_nodes(gltf)
    held = [n for n in physics if n in set(linked_physics)]
    physics = [n for n in physics if n not in set(linked_physics)]
    if held:
        warnings.append("physics bone(s) %s held by the clip on purpose (Bone Track links): the game's physics "
                        "does not move them in this animation" % ", ".join(held))
    if physics:
        text = ("%d TF_ physics bones are in the clip (%s...): OSF holds every bone the clip names, keyed or "
                "not, so the game's physics cannot move them and the body goes stiff; re-export with Scene Forge "
                "2.5.35 or later" % (len(physics), ", ".join(physics[:3])))
        (warnings if allow_physics else problems).append(text)
    temps = [a.get("name", "") for a in anims if a.get("name", "").startswith(temp_prefixes)]
    # A temp-named first animation passes only when no other animation could be the body
    # (an actor whose own action kept an old temp name).
    first = anims[0]
    most = max(len(a.get("channels", [])) for a in anims)
    own = [len(a.get("channels", [])) for a in anims if not a.get("name", "").startswith(temp_prefixes)]
    if first.get("name", "").startswith(temp_prefixes) and own and max(own) >= len(first.get("channels", [])):
        problems.append("the first animation is the temp copy '%s'" % first.get("name", ""))
    elif len(first.get("channels", [])) < most:
        problems.append("the body animation is not first ('%s' has %d channels, another has %d)"
                        % (first.get("name", ""), len(first.get("channels", [])), most))
    if temps:
        warnings.append("leftover temp animation(s) %s (OSF ignores them; they double the file)"
                        % ", ".join(temps))
    return problems, warnings


def check_file(path, allow_physics=False, linked_physics=()):
    """check_gltf on a .gltf file on disk."""
    if not path.lower().endswith(".gltf"):
        return ["only .gltf clips are checked"], []
    with open(path, "r", encoding="utf-8") as fh:
        return check_gltf(json.load(fh), allow_physics=allow_physics, linked_physics=linked_physics)


def _root_node_indices(gltf):
    """Nodes named like an export root (the exporter names the top node "Root")."""
    nodes = gltf.get("nodes") or []
    return [i for i, node in enumerate(nodes) if node.get("name", "").lower() in ROOT_NAMES]
