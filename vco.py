"""Find the user's own VCO (Vitruvian Character Overhaul) install and unpack the few
files the posing bodies need into a local cache.

Pure Python (no bpy). VCO's licence forbids redistributing or modifying its assets,
so nothing here is bundled with the add-on or written into a pack: the files are read
from the user's install, copied unchanged into a cache folder on the user's machine,
and only displayed in Blender for posing.
"""
import glob
import hashlib
import os
import re

try:
    from . import places
except ImportError:      # loaded on its own (tests)
    import places

try:
    from . import ba2
except ImportError:  # loaded on its own by the unit tests
    import ba2

ESM = "VitruvianCharacterOverhaul.esm"
ARCHIVE_GLOB = "VitruvianCharacterOverhaul - Main*.ba2"
SKEL_DIR = "meshes/actors/human/characterassets"
BODY_DIR = "meshes/actors/human/mesh/naked_body"
HANDS_DIR = "meshes/actors/human/mesh/nakedhands"

HEAD_DIR = "meshes/actors/human/characterassets"

# key: (label, skeleton, face skeleton, [VCO nifs], [game nifs])
# The head is the game's own (VCO ships none; its FaceGen pack shapes it per character).
# The rig is skeleton.nif (what actors use) plus the face bones of skeleton_facebones.nif.
BODIES = {
    "VCO_F": ("VCO Female", f"{SKEL_DIR}/female/skeleton.nif", f"{SKEL_DIR}/female/skeleton_facebones.nif",
              [f"{BODY_DIR}/naked_f.nif", f"{HANDS_DIR}/hands_3rd_f.nif"],
              [f"{HEAD_DIR}/female/femalehead_facebones.nif"]),
    "VCO_M": ("VCO Male", f"{SKEL_DIR}/skeleton.nif", f"{SKEL_DIR}/skeleton_facebones.nif",
              [f"{BODY_DIR}/naked_m.nif", f"{HANDS_DIR}/hands_3rd_m.nif"],
              [f"{HEAD_DIR}/male/malehead_facebones.nif"]),
    "VCO_M_ERECT": ("VCO Male (erect)", f"{SKEL_DIR}/skeleton.nif", f"{SKEL_DIR}/skeleton_facebones.nif",
                    [f"{BODY_DIR}/naked_m_erected.nif", f"{HANDS_DIR}/hands_3rd_m.nif"],
                    [f"{HEAD_DIR}/male/malehead_facebones.nif"]),
}

GAME_ARCHIVE_GLOB = "Starfield - Meshes*.ba2"
GAME_DATA_CANDIDATES = (r"C:\Program Files (x86)\Steam\steamapps\common\Starfield\Data",
                        r"C:\Program Files\Steam\steamapps\common\Starfield\Data")

MESH_REF = re.compile(rb"[0-9a-f]{20}\\[0-9a-f]{20}")


class VcoError(Exception):
    pass


def candidate_folders():
    """Places VCO may be installed, most likely first."""
    out = []
    appdata = os.environ.get("APPDATA", "")
    if appdata:
        staging = os.path.join(appdata, "Vortex", "starfield", "mods")
        out += sorted(glob.glob(os.path.join(staging, "Vitruvian Character Overhaul*")), reverse=True)
    out.extend(places.game_data_folders(GAME_DATA_CANDIDATES))   # 2.5.83: any Steam drive, Game Pass
    return out


def is_vco_folder(folder):
    return bool(folder) and os.path.isfile(os.path.join(folder, ESM)) and bool(
        glob.glob(os.path.join(folder, ARCHIVE_GLOB)))


def find_vco(preferred=""):
    """The VCO folder to read: the preferred one if it holds VCO, else the first found."""
    if preferred:
        if is_vco_folder(preferred):
            return preferred
        raise VcoError(f"No {ESM} with its archives in {preferred}")
    for folder in candidate_folders():
        if is_vco_folder(folder):
            return folder
    raise VcoError("VCO was not found (looked in Vortex staging and the game's Data folder). "
                   "Set the VCO folder in the add-on preferences.")


def is_game_data(folder):
    return bool(folder) and bool(glob.glob(os.path.join(folder, GAME_ARCHIVE_GLOB)))


def find_game_data(preferred=""):
    """The game's Data folder (for the head, which is the game's own mesh)."""
    if preferred:
        if is_game_data(preferred):
            return preferred
        raise VcoError(f"No '{GAME_ARCHIVE_GLOB}' archives in {preferred}")
    for folder in places.game_data_folders(GAME_DATA_CANDIDATES):
        if is_game_data(folder):
            return folder
    raise VcoError("The game's Data folder was not found in any Steam library or Game Pass install. Set Game Data "
                   "Folder in the add-on preferences (Edit > Preferences > Add-ons > Stellar Scene Forge). With Mod "
                   "Organizer 2, point it at the real game folder's Data, not MO2's own.")


def game_archives(data_folder):
    """The game's mesh archives in load order (the patch archive last, so it wins). LOD meshes skipped."""
    paths = [p for p in glob.glob(os.path.join(data_folder, GAME_ARCHIVE_GLOB)) if "lod" not in os.path.basename(p).lower()]
    return sorted(paths, key=lambda p: ("patch" in os.path.basename(p).lower(), os.path.basename(p).lower()))


def version_label(folder):
    """A short label for the install, e.g. '3.1.3' from a Vortex folder name, else ''."""
    m = re.search(r"\b(\d+\.\d+\.\d+)\b(?!.*\b\d+\.\d+\.\d+\b)", os.path.basename(folder))
    return m.group(1) if m else ""


def install_signature(folder, extra_archives=()):
    """Changes when the archives change, so a VCO or game update refreshes the cache."""
    h = hashlib.sha1()
    for path in sorted(glob.glob(os.path.join(folder, ARCHIVE_GLOB))) + sorted(extra_archives):
        st = os.stat(path)
        h.update(f"{os.path.basename(path)}|{st.st_size}|{int(st.st_mtime)}".encode())
    return h.hexdigest()[:12]


def mesh_refs(nif_bytes):
    """The geometry files a .nif points at, as 'geometries/<a>/<b>.mesh' paths."""
    refs = sorted(set(MESH_REF.findall(nif_bytes)))
    return ["geometries/" + r.decode().replace("\\", "/") + ".mesh" for r in refs]


def unpack(folder, body_key, cache_root, game_data=""):
    """Copy the skeletons, body, hands and head (and their meshes) unchanged into the cache.

    VCO files come from the VCO install, the head from the game's own archives.
    Returns (cache_dir, skeleton_path, face_skeleton_path, [nif paths]). Cached files are reused.
    """
    if body_key not in BODIES:
        raise VcoError(f"unknown body {body_key}")
    _label, skel, face_skel, vco_nifs, game_nifs = BODIES[body_key]
    game_paths = game_archives(game_data) if game_nifs else []
    if game_nifs and not game_paths:
        raise VcoError(f"no game mesh archives in {game_data}")
    cache_dir = os.path.join(cache_root, f"vco-{install_signature(folder, game_paths)}")
    vco_archives = ba2.ArchiveSet(sorted(glob.glob(os.path.join(folder, ARCHIVE_GLOB))))
    game = ba2.ArchiveSet(game_paths) if game_paths else None

    def get(name, sources):
        out = os.path.join(cache_dir, *ba2.norm(name).split("/"))
        if os.path.isfile(out):
            return out
        for source in sources:
            if source == "loose":
                loose = os.path.join(folder, *ba2.norm(name).split("/"))
                if os.path.isfile(loose):
                    os.makedirs(os.path.dirname(out), exist_ok=True)
                    with open(loose, "rb") as src, open(out, "wb") as dst:
                        dst.write(src.read())
                    return out
            elif source is not None and source.find(name) is not None:
                return source.extract(name, cache_dir)
        raise VcoError(f"{name} was not found in VCO or the game's archives")

    vco_sources = ("loose", vco_archives)
    skel_path = get(skel, vco_sources)
    face_path = get(face_skel, vco_sources)
    nif_paths = []
    for nif, sources in [(n, vco_sources) for n in vco_nifs] + [(n, (game,)) for n in game_nifs]:
        path = get(nif, sources)
        with open(path, "rb") as fh:
            refs = mesh_refs(fh.read())
        if not refs:
            raise VcoError(f"{nif} names no geometry")
        for ref in refs:
            get(ref, sources + ((game,) if sources is vco_sources and game else ()))
        nif_paths.append(path)
    return cache_dir, skel_path, face_path, nif_paths


def revert_side_name(name):
    """Undo Geometry Bridge's Blender-style renaming (Forearm.L -> L_Forearm)."""
    for suffix, prefix in ((".L", "L_"), (".R", "R_")):
        if name.endswith(suffix):
            base = name[:-2]
            return base if base.startswith(prefix) else prefix + base
    return name
