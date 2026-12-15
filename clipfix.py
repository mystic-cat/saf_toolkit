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
                    raise ClipError("an animation rotates the root node '%s'; key the rig "
                                    "under it instead" % node.get("name", index))
        del node["rotation"]
        stripped.append(node.get("name", str(index)))
    named = [i for i, a in enumerate(anims) if prefer and a.get("name") == prefer]
    body = named[0] if named else max(range(len(anims)), key=lambda i: len(anims[i].get("channels", [])))
    moved = body != 0
    if moved:
        anims.insert(0, anims.pop(body))
    return {
        "roots_fixed": stripped,
        "root_scale": scales[0] if scales else 1.0,
        "first_animation": anims[0].get("name", ""),
        "channels": len(anims[0].get("channels", [])),
        "moved_to_first": moved,
        "other_animations": [a.get("name", "") for a in anims[1:]],
        "dropped_animations": dropped_anims,
    }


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


def drop_nodes(gltf, prefixes):
    """Remove the nodes whose name starts with one of prefixes, with everything under them
    and every channel that drives them (IK Legs and Arms' control bones live only in the
    .blend). Node indices are renumbered everywhere; returns the names removed."""
    nodes = gltf.get("nodes") or []
    gone = set()
    stack = [i for i, n in enumerate(nodes) if n.get("name", "").startswith(tuple(prefixes))]
    while stack:
        i = stack.pop()
        if i in gone:
            continue
        gone.add(i)
        stack.extend(nodes[i].get("children") or [])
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


def fix_gltf_file(path, keyed_names=None, prefer=None, drop_prefix=None, strip_scale=False, drop_node_prefixes=()):
    """Fix a .gltf file on disk in place. Returns the report dict.

    keyed_names: bone names the author keyed; when given, unkeyed physics bones lose
    their channels (drop_unkeyed_physics).
    drop_node_prefixes: nodes named so are removed first (drop_nodes).
    """
    if not path.lower().endswith(".gltf"):
        raise ClipError("only .gltf files are fixed: %s" % path)
    with open(path, "r", encoding="utf-8") as fh:
        gltf = json.load(fh)
    dropped_nodes = drop_nodes(gltf, drop_node_prefixes) if drop_node_prefixes else []
    report = fix_gltf_data(gltf, prefer=prefer, drop_prefix=drop_prefix, strip_scale=strip_scale)
    report["dropped_nodes"] = dropped_nodes
    report["physics_channels_dropped"] = drop_unkeyed_physics(gltf, keyed_names) if keyed_names is not None else 0
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(gltf, fh, separators=(",", ":"))
    return report


def check_gltf(gltf, temp_prefixes=TMP_PREFIXES):
    """Check a clip the way OSF will play it. Returns (problems, warnings), lists of text.

    Problems stop the clip playing right: the export root turned or scaled (the actor
    pitches or resizes), or the body animation not first (OSF plays only the first).
    Warnings do not: a leftover temp animation (OSF ignores it; it doubles the file).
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
    controls = [n.get("name", "") for n in nodes if n.get("name", "").startswith(CONTROL_PREFIXES)]
    if controls:
        problems.append("IK control bones are in the clip (%s)" % ", ".join(controls[:4]))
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


def check_file(path):
    """check_gltf on a .gltf file on disk."""
    if not path.lower().endswith(".gltf"):
        return ["only .gltf clips are checked"], []
    with open(path, "r", encoding="utf-8") as fh:
        return check_gltf(json.load(fh))


def _root_node_indices(gltf):
    """Nodes named like an export root (the exporter names the top node "Root")."""
    nodes = gltf.get("nodes") or []
    return [i for i, node in enumerate(nodes) if node.get("name", "").lower() in ROOT_NAMES]
