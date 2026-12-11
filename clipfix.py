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


class ClipError(Exception):
    """The clip cannot be fixed safely."""


def fix_gltf_data(gltf, prefer=None, drop_prefix=None):
    """Fix a loaded glTF dict in place. Returns a report dict.

    prefer: the actor's own action name; it is put first when present.
    drop_prefix: animations whose name starts with this are removed (Blender's
    "actions" export mode also writes other actors' actions that fit the rig).
    """
    anims = gltf.get("animations") or []
    if not anims:
        raise ClipError("the file has no animation")
    dropped_anims = []
    if drop_prefix:
        kept = [a for a in anims if not a.get("name", "").startswith(drop_prefix)]
        if not kept:
            raise ClipError("the actor has no action of its own")
        dropped_anims = [a.get("name", "") for a in anims if a not in kept]
        anims[:] = kept
    roots = _root_node_indices(gltf)
    stripped = []
    for index in roots:
        node = gltf["nodes"][index]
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


def fix_gltf_file(path, keyed_names=None, prefer=None, drop_prefix=None):
    """Fix a .gltf file on disk in place. Returns the report dict.

    keyed_names: bone names the author keyed; when given, unkeyed physics bones lose
    their channels (drop_unkeyed_physics).
    """
    if not path.lower().endswith(".gltf"):
        raise ClipError("only .gltf files are fixed: %s" % path)
    with open(path, "r", encoding="utf-8") as fh:
        gltf = json.load(fh)
    report = fix_gltf_data(gltf, prefer=prefer, drop_prefix=drop_prefix)
    report["physics_channels_dropped"] = drop_unkeyed_physics(gltf, keyed_names) if keyed_names is not None else 0
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(gltf, fh, separators=(",", ":"))
    return report


def _root_node_indices(gltf):
    """Nodes named like an export root (the exporter names the top node "Root")."""
    nodes = gltf.get("nodes") or []
    return [i for i, node in enumerate(nodes) if node.get("name", "").lower() in ROOT_NAMES]
