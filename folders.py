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

KINDS = {
    "pack": ("Pack files (.osf.json)", "pack_folder"),
    "clips": ("Clip export", "clips_folder"),
    "poses": ("Game poses (PoseCapture)", "poses_folder"),
    "blend": ("Saved .blend files", "blend_folder"),
}
FFA = r"D:\Dev\Starfield\mods\fertility-framework-animations\OSF\FFA"


def first_run(env=None):
    """{kind: folder} for this machine's first run, only folders that exist."""
    env = os.environ if env is None else env
    home = env.get("USERPROFILE", "")
    wanted = {
        "pack": FFA,
        "clips": os.path.join(FFA, "clips"),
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
    return {k: v for k, v in data.items() if k in KINDS and isinstance(v, str)} if isinstance(data, dict) else {}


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
            remember(kind, bpy.path.abspath(value))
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
