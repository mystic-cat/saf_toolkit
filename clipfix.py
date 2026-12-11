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


def fix_gltf_data(gltf):
    """Fix a loaded glTF dict in place. Returns a report dict."""
    anims = gltf.get("animations") or []
    if not anims:
        raise ClipError("the file has no animation")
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
    body = max(range(len(anims)), key=lambda i: len(anims[i].get("channels", [])))
    moved = body != 0
    if moved:
        anims.insert(0, anims.pop(body))
    return {
        "roots_fixed": stripped,
        "first_animation": anims[0].get("name", ""),
        "channels": len(anims[0].get("channels", [])),
        "moved_to_first": moved,
        "other_animations": [a.get("name", "") for a in anims[1:]],
    }


def fix_gltf_file(path):
    """Fix a .gltf file on disk in place. Returns the report dict."""
    if not path.lower().endswith(".gltf"):
        raise ClipError("only .gltf files are fixed: %s" % path)
    with open(path, "r", encoding="utf-8") as fh:
        gltf = json.load(fh)
    report = fix_gltf_data(gltf)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(gltf, fh, separators=(",", ":"))
    return report


def _root_node_indices(gltf):
    """Nodes named like an export root (the exporter names the top node "Root")."""
    nodes = gltf.get("nodes") or []
    return [i for i, node in enumerate(nodes) if node.get("name", "").lower() in ROOT_NAMES]
