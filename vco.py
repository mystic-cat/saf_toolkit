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
    from . import ba2
except ImportError:  # loaded on its own by the unit tests
    import ba2

ESM = "VitruvianCharacterOverhaul.esm"
ARCHIVE_GLOB = "VitruvianCharacterOverhaul - Main*.ba2"
SKEL_DIR = "meshes/actors/human/characterassets"
BODY_DIR = "meshes/actors/human/mesh/naked_body"
HANDS_DIR = "meshes/actors/human/mesh/nakedhands"

# key: (label, skeleton, [nifs])
BODIES = {
    "VCO_F": ("VCO Female", f"{SKEL_DIR}/female/skeleton.nif",
              [f"{BODY_DIR}/naked_f.nif", f"{HANDS_DIR}/hands_3rd_f.nif"]),
    "VCO_M": ("VCO Male", f"{SKEL_DIR}/skeleton.nif",
              [f"{BODY_DIR}/naked_m.nif", f"{HANDS_DIR}/hands_3rd_m.nif"]),
    "VCO_M_ERECT": ("VCO Male (erect)", f"{SKEL_DIR}/skeleton.nif",
                    [f"{BODY_DIR}/naked_m_erected.nif", f"{HANDS_DIR}/hands_3rd_m.nif"]),
}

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
    for steam in (r"C:\Program Files (x86)\Steam\steamapps\common\Starfield\Data",
                  r"C:\Program Files\Steam\steamapps\common\Starfield\Data"):
        out.append(steam)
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


def version_label(folder):
    """A short label for the install, e.g. '3.1.3' from a Vortex folder name, else ''."""
    m = re.search(r"\b(\d+\.\d+\.\d+)\b(?!.*\b\d+\.\d+\.\d+\b)", os.path.basename(folder))
    return m.group(1) if m else ""


def install_signature(folder):
    """Changes when the archives change, so a VCO update refreshes the cache."""
    h = hashlib.sha1()
    for path in sorted(glob.glob(os.path.join(folder, ARCHIVE_GLOB))):
        st = os.stat(path)
        h.update(f"{os.path.basename(path)}|{st.st_size}|{int(st.st_mtime)}".encode())
    return h.hexdigest()[:12]


def mesh_refs(nif_bytes):
    """The geometry files a .nif points at, as 'geometries/<a>/<b>.mesh' paths."""
    refs = sorted(set(MESH_REF.findall(nif_bytes)))
    return ["geometries/" + r.decode().replace("\\", "/") + ".mesh" for r in refs]


def unpack(folder, body_key, cache_root):
    """Copy the skeleton, body and hands (and their meshes) unchanged into the cache.

    Returns (cache_dir, skeleton_path, [nif paths]). Files already cached are reused.
    """
    if body_key not in BODIES:
        raise VcoError(f"unknown body {body_key}")
    _label, skel, nifs = BODIES[body_key]
    cache_dir = os.path.join(cache_root, f"vco-{install_signature(folder)}")
    archives = ba2.ArchiveSet(sorted(glob.glob(os.path.join(folder, ARCHIVE_GLOB))))

    def get(name):
        out = os.path.join(cache_dir, *ba2.norm(name).split("/"))
        if os.path.isfile(out):
            return out
        loose = os.path.join(folder, *ba2.norm(name).split("/"))
        if os.path.isfile(loose):
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with open(loose, "rb") as src, open(out, "wb") as dst:
                dst.write(src.read())
            return out
        if archives.find(name) is None:
            raise VcoError(f"{name} is not in this VCO install")
        return archives.extract(name, cache_dir)

    skel_path = get(skel)
    nif_paths = []
    for nif in nifs:
        path = get(nif)
        with open(path, "rb") as fh:
            refs = mesh_refs(fh.read())
        if not refs:
            raise VcoError(f"{nif} names no geometry")
        for ref in refs:
            get(ref)
        nif_paths.append(path)
    return cache_dir, skel_path, nif_paths


def revert_side_name(name):
    """Undo Geometry Bridge's Blender-style renaming (Forearm.L -> L_Forearm)."""
    for suffix, prefix in ((".L", "L_"), (".R", "R_")):
        if name.endswith(suffix):
            base = name[:-2]
            return base if base.startswith(prefix) else prefix + base
    return name
