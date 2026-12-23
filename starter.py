"""Starting a pack and packing it up: the folder and file a new pack needs, and the zip a mod manager
installs (2.5.78). Pure Python, no bpy. Up to 2.5.77 a new user typed the first pack file in Notepad and
zipped the OSF folder by hand.
"""
import json
import os
import re
import zipfile

from . import clipfix
from . import packbrowse
from . import scenepack

FILE_END = ".osf.json"


class StartError(ValueError):
    """The pack cannot be made or zipped; the text is for the user."""


def ident(name):
    """The pack's folder and file name from its plain name: "Hug Pack" -> "HugPack"."""
    return "".join(w[:1].upper() + w[1:] for w in re.findall(r"[A-Za-z0-9]+", name or ""))


def pack_paths(parent, name):
    """(pack file, clips folder) New Pack makes for this name under `parent`."""
    key = ident(name)
    folder = os.path.join(parent, key, "OSF", key)
    return os.path.join(folder, key.lower() + FILE_END), os.path.join(folder, "clips")


def new_pack(parent, name, undress=False, game_data=""):
    """Make the folders and an empty pack file. Returns (pack file, clips folder). Never touches a pack
    that is there already."""
    name = " ".join((name or "").split())
    if not ident(name):
        raise StartError("type a name for the pack, with letters or numbers in it")
    if not parent or not os.path.isdir(parent):
        raise StartError("pick a folder that exists to keep the pack in")
    path, clips = pack_paths(parent, name)
    if scenepack.is_game_folder(path, game_data) or "/vortex/" in path.replace("\\", "/").lower():
        raise StartError("keep the pack outside the game and mod manager folders, e.g. in Documents; "
                         "you install its zip later")
    if os.path.exists(path):
        raise StartError(f"there is a pack here already: {path}")
    os.makedirs(clips, exist_ok=True)
    data = {"schema": 1, "name": name, "pack": ident(name), "stripActors": bool(undress), "scenes": []}
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    with open(path, "x", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    scenepack.load_pack(path)   # it reads back
    return path, clips


def leave_out(name):
    """Files in the pack's folder that are only for its author: backups, .blend files, half-written files."""
    low = name.lower()
    # 2.5.82 (review): the tool's own note file names the author's folders; the kept last export is not the pack's
    return ".bak-" in low or low.endswith((".blend", ".tmp", ".bak", ".zip", ".sceneforge.json", ".ssf_prev")) or re.search(r"\.blend\d+$", low) is not None


def _problems(path):
    """What is wrong with a .gltf clip on disk ([] when nothing is, or it is a kind not checked)."""
    if not path.lower().endswith(".gltf"):
        return []
    try:
        with open(path, "rb") as fh:
            if fh.read(2) == b"\x1f\x8b":     # gzipped, as some packs ship them: not from this tool
                return []
        return clipfix.check_file(path)[0]
    except (OSError, ValueError) as err:
        return [f"does not read: {err}"]


def zip_pack(pack_path, out="", game_data=""):
    """Zip the OSF folder this pack file is in, for a mod manager. Returns {"zip", "scenes", "clips",
    "unused", "beside"}. Refuses, writing nothing, when a scene's clip is missing or broken.
    unused: clips in the folder that no scene plays (they are zipped too). beside: plugins, archives and
    script folders next to OSF, which are not in the zip."""
    if not pack_path or not os.path.isfile(pack_path):
        raise StartError("pick a pack file first")
    root = os.path.normpath(scenepack.data_root(pack_path))
    top = os.path.relpath(os.path.abspath(pack_path), root).split(os.sep)[0]
    if top.lower() != "osf":
        raise StartError("the pack file is not inside a folder named OSF, where the game looks for it")
    if scenepack.is_game_folder(pack_path, game_data) or "/vortex/" in pack_path.replace("\\", "/").lower():
        raise StartError("that pack is installed already; zip the one you work on")
    base = os.path.join(root, top)
    files = []
    for folder, _dirs, names in os.walk(base):
        files += [os.path.join(folder, n) for n in sorted(names) if not leave_out(n)]
    packs = [packbrowse.PackFile(f, base) for f in files if f.lower().endswith(FILE_END)]
    bad = [p for p in packs if p.problem]
    if bad:
        raise StartError(f"{bad[0].rel} {bad[0].problem}")
    scenes = [s for p in packs for s in p.scenes]
    if not scenes:
        raise StartError("the pack has no scenes yet: build one and click Write Scene to Pack first")
    played, missing = set(), []
    for scene in scenes:
        for ref in scene.clips():
            if not ref or ref.lower().endswith(".af"):     # the game's own clips are in its archives
                continue
            path = os.path.normpath(scenepack.clip_file(scene.file.path, ref))
            if os.path.isfile(path):
                played.add(os.path.normcase(path))
            elif ref not in missing:
                missing.append(ref)
    if missing:
        raise StartError(f"{len(missing)} clip(s) are not in the pack's folder: {', '.join(missing[:3])}"
                         f"{', ...' if len(missing) > 3 else ''}. Export them there, or fix the scene")
    for path in sorted(played):
        problems = _problems(path)
        if problems:
            raise StartError(f"{os.path.basename(path)}: {'; '.join(problems)}. Export it again")
    mine = next((p for p in packs if os.path.normcase(p.path) == os.path.normcase(os.path.abspath(pack_path))), None)
    if mine is None:    # 2.5.82 (review): a file picked that is not a pack
        raise StartError(f"{os.path.basename(pack_path)} is not a pack file (its name must end in {FILE_END})")
    title = re.sub(r"[^\w .-]+", " ", str(mine.data.get("name") or mine.pack)).strip(" .") or "Pack"
    out = out or os.path.join(root, title + ".zip")
    note = (f"{title}\n\nScenes for OSF Animation: {len(scenes)} scene(s), {len(played)} clip(s).\n"
            "Install it with a mod manager like any other mod. It needs OSF Animation.\n\n"
            "(This file also tells mod managers that OSF belongs in the Data folder. The game does not read it.)\n")
    with zipfile.ZipFile(out + ".tmp", "w", zipfile.ZIP_DEFLATED) as zf:
        for f in files:
            zf.write(f, "OSF/" + os.path.relpath(f, base).replace("\\", "/"))
        zf.writestr(f"SFSE/{title}.txt", note)
    os.replace(out + ".tmp", out)
    unused = [os.path.basename(f) for f in files
              if f.lower().endswith((".gltf", ".glb")) and os.path.normcase(os.path.normpath(f)) not in played]
    beside = [n for n in sorted(os.listdir(root)) if n.lower() in ("scripts", "sound", "sfse", "textures", "meshes")
              or n.lower().endswith((".esm", ".esp", ".esl", ".ba2"))]
    return {"zip": out, "scenes": len(scenes), "clips": len(played), "unused": unused, "beside": beside}


# ---------------------------------------------------------------------------------------------
# Is everything there?
# ---------------------------------------------------------------------------------------------

def game_checks(data_folder):
    """[(ok, name, what it is for or what to do)] for the mods a scene needs in the game."""
    out = []
    plugins = os.path.join(data_folder, "SFSE", "Plugins")
    game = os.path.dirname(os.path.normpath(data_folder))
    for name, path, why in (
            ("SFSE", os.path.join(game, "sfse_loader.exe"), "the script extender OSF Animation runs on"),
            ("OSF Animation", os.path.join(plugins, "OSF Animation.dll"), "plays the scenes in the game"),
            ("SIF", os.path.join(plugins, "SIF.dll"),
             "lets mods such as Fertility Framework ask for a scene by its tags; not needed to try scenes yourself")):
        there = os.path.isfile(path)
        out.append((there, name, why if there else f"not found. It {why}" if name != "SFSE" else f"not found. It is {why}"))
    return out
