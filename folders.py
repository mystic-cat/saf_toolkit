"""Remembered folders: every file picker in the add-on opens where that kind of file was last used.

Kinds (KINDS): the pack file (.osf.json), the clip export folder, game poses (PoseCapture
.json), and .blend files the add-on saves (Switch Rig to VCO, when the open file is unsaved).
A folder is kept in two places:
- the add-on preferences (Edit > Preferences > Add-ons > Stellar Scene Forge), where he can see
  and edit it;
- a small file, %LOCALAPPDATA%\\StellarSceneForge\\folders.json, so it survives a restart and a new
  .blend even when Blender's "Auto-Save Preferences" is off. Nothing else is written there.
First run: the folders in FIRST_RUN are used when they exist on this machine.
Pure Python apart from _prefs() (bpy imported only there), so it is unit tested without Blender.
"""
import json
import os

try:
    from . import places
except ImportError:      # loaded on its own (tests)
    import places

KINDS = {
    "pack": ("Pack files (.osf.json)", "pack_folder"),
    "clips": ("Clip export", "clips_folder"),
    "poses": ("Game poses (PoseCapture)", "poses_folder"),
    "blend": ("Saved .blend files", "blend_folder"),
    "sources": ("Set sources (one .blend per set)", "sources_folder"),
    "library": ("Pose library (saved poses)", "library_folder"),
    "packs": ("Pack Browser (installed packs)", "browse_folder"),
    "patches": ("FF patches (Pack Browser)", "patches_folder"),
}
GAME_OSF = r"C:\Program Files (x86)\Steam\steamapps\common\Starfield\Data\OSF"
RECENT_KEY = "recent_packs"
RECENT_MAX = 8
FFA = r"D:\Dev\Starfield\mods\fertility-framework-animations\OSF\FFA"
SOURCES = r"D:\Dev\Starfield\work\animation\Animations\FFA"   # the author's; used only where it exists


def game_osf():
    """2.5.83 (review): the game's OSF folder on whatever drive the game is (Steam library, Game Pass)."""
    for g in places.game_data_folders():
        if os.path.isdir(os.path.join(g, "OSF")):
            return os.path.join(g, "OSF")
    return ""


def first_run(env=None):
    """{kind: folder} for this machine's first run, only folders that exist."""
    env = os.environ if env is None else env
    home = env.get("USERPROFILE", "")
    wanted = {
        "pack": FFA,
        "clips": os.path.join(FFA, "clips"),
        "packs": GAME_OSF if os.path.isdir(GAME_OSF) or env is not os.environ else game_osf(),
        "sources": SOURCES,
        "poses": os.path.join(home, "Documents", "My Games", "Starfield", "PoseCapture") if home else "",
    }
    return {k: v for k, v in wanted.items() if v and os.path.isdir(v)}


def store_path(env=None):
    """Where the remembered folders are mirrored (SSF_FOLDERS_FILE overrides, for tests)."""
    env = os.environ if env is None else env
    if env.get("SSF_FOLDERS_FILE"):
        return env["SSF_FOLDERS_FILE"]
    base = env.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "StellarSceneForge", "folders.json")


def load_saved():
    try:
        with open(store_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    out = {k: v for k, v in data.items() if k in KINDS and isinstance(v, str)}
    recent = data.get(RECENT_KEY)
    if isinstance(recent, list):
        out[RECENT_KEY] = [p for p in recent if isinstance(p, str)][:RECENT_MAX]
    return out


def _write_saved(data):
    path = store_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1, sort_keys=True)
        os.replace(tmp, path)
        return True
    except OSError:
        return False


def _prefs():
    """The add-on preferences, or None (not enabled as an add-on, e.g. in tests)."""
    try:
        import bpy
        addon = bpy.context.preferences.addons.get(__package__ or "")
        return addon.preferences if addon else None
    except Exception:  # noqa: BLE001  (no bpy, or no context yet)
        return None


def folder_for(kind):
    """The folder a picker of this kind opens in: preferences, then the mirror file, then the
    first-run folder; "" when none exists (Blender then opens where it would anyway)."""
    prefs = _prefs()
    tried = []
    if prefs is not None:
        tried.append(getattr(prefs, KINDS[kind][1], ""))
    tried.append(load_saved().get(kind, ""))
    tried.append(first_run().get(kind, ""))
    for folder in tried:
        if folder and os.path.isdir(folder):
            return os.path.normpath(folder)
    return ""


def last_used(kind):
    """The folder he last used for this kind (preferences, then the mirror file), if it exists; never
    the first-run folder. 2.5.57: an empty Export Path takes this, so a file never set up exports
    where the last one did, not beside the .blend."""
    prefs = _prefs()
    tried = [getattr(prefs, KINDS[kind][1], "") if prefs is not None else "", load_saved().get(kind, "")]
    for folder in tried:
        if folder and os.path.isdir(folder):
            return os.path.normpath(folder)
    return ""


def last_pack():
    """The pack file he last loaded or wrote (the recent list's first), or ""."""
    packs = recent_packs()
    return packs[0] if packs else ""


def remember(kind, path):
    """Keep the folder of path (a file or a folder) for this kind. Returns the folder or ""."""
    if not path:
        return ""
    folder = path if os.path.isdir(path) else os.path.dirname(path)
    if not folder or not os.path.isdir(folder):
        return ""
    folder = os.path.normpath(folder)
    data = load_saved()
    if data.get(kind) != folder:
        data[kind] = folder
        _write_saved(data)
    prefs = _prefs()
    if prefs is not None and getattr(prefs, KINDS[kind][1], "") != folder:
        setattr(prefs, KINDS[kind][1], folder)
    return folder


def edited_in_prefs(kind, value):
    """The preferences field was edited by hand: mirror it (blank forgets the kind)."""
    data = load_saved()
    value = (value or "").strip()
    if value:
        data[kind] = os.path.normpath(value)
    else:
        data.pop(kind, None)
    _write_saved(data)


def path_updater(kind, attr):
    """A property update callback: a path typed or picked into attr is remembered for kind."""
    def update(self, _context):
        value = (getattr(self, attr, "") or "").strip()
        if value:
            import bpy
            path = bpy.path.abspath(value)
            remember(kind, path)
            if kind == "pack":
                add_recent_pack(path)
    return update


def prefs_updater(kind, attr):
    """A preferences field's update callback: mirror it to the file."""
    def update(self, _context):
        edited_in_prefs(kind, getattr(self, attr, ""))
    return update


def start_path(kind, filename=""):
    """A file browser start path: the remembered folder (with a file name, if given)."""
    folder = folder_for(kind)
    if not folder:
        return filename
    return os.path.join(folder, filename) if filename else folder + os.sep


def fill_prefs(prefs):
    """Blank preference fields take the mirror file's folder, else the first-run folder."""
    saved, first = load_saved(), first_run()
    for kind, (_label, attr) in KINDS.items():
        if not getattr(prefs, attr, ""):
            value = saved.get(kind) or first.get(kind) or ""
            if value:
                setattr(prefs, attr, value)


# ---------------------------------------------------------------------------------------------
# Recent packs, and the captures in the game pose folder (for the panel's dropdowns)
# ---------------------------------------------------------------------------------------------

def add_recent_pack(path):
    """Put an existing pack file first in the recent list (kept in the mirror file)."""
    if not path or not os.path.isfile(path):
        return False
    path = os.path.normpath(os.path.abspath(path))
    data = load_saved()
    recent = [p for p in data.get(RECENT_KEY, []) if os.path.normcase(p) != os.path.normcase(path)]
    recent = ([path] + recent)[:RECENT_MAX]
    if data.get(RECENT_KEY) != recent:
        data[RECENT_KEY] = recent
        _write_saved(data)
    return True


def recent_packs(extra=()):
    """Recent pack files that still exist, most recent first; extra (e.g. the FFA pack) after."""
    out = []
    for p in list(load_saved().get(RECENT_KEY, [])) + list(extra):
        if p and os.path.isfile(p) and os.path.normcase(os.path.normpath(p)) not in \
                {os.path.normcase(x) for x in out}:
            out.append(os.path.normpath(p))
    return out


def capture_kind(path, peek=2048):
    """"take", "pose" or "" for a PoseCapture file, from its header (the "kind" field)."""
    import re
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            head = f.read(peek)
    except OSError:
        return ""
    m = re.search(r'"kind"\s*:\s*"(\w+)"', head)
    if m and m.group(1) in ("take", "pose"):
        return m.group(1)
    return ""


def list_captures(folder):
    """[(path, kind, mtime)] for the .json files in folder, newest first."""
    out = []
    try:
        names = os.listdir(folder)
    except OSError:
        return out
    for fn in names:
        path = os.path.join(folder, fn)
        if fn.lower().endswith(".json") and os.path.isfile(path):
            out.append((path, capture_kind(path), os.path.getmtime(path)))
    out.sort(key=lambda x: x[2], reverse=True)
    return out
