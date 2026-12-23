"""Where things are on this machine (2.5.83, from the review before release): the game's Data
folder on any Steam library drive or a Game Pass install, and the real Documents folder (which
OneDrive may have moved). No Blender here. Nothing is written.

Mod Organizer 2 shows the game a made-up Data folder that only exists while the game runs from
it: nothing here can see into that; its users point the tool at their mod's own folder."""
import os
import re

STEAM_DEFAULTS = (r"C:\Program Files (x86)\Steam", r"C:\Program Files\Steam")
GAME_IN_LIBRARY = os.path.join("steamapps", "common", "Starfield", "Data")
GAME_PASS = os.path.join("XboxGames", "Starfield", "Content", "Data")
_found = {}


def steam_roots():
    """Steam's own folder(s): from the registry, then the usual places."""
    out = []
    try:
        import winreg
        for hive, key, value in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
                                 (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
                                 (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath")):
            try:
                with winreg.OpenKey(hive, key) as k:
                    out.append(os.path.normpath(str(winreg.QueryValueEx(k, value)[0])))
            except OSError:
                pass
    except ImportError:
        pass
    out.extend(STEAM_DEFAULTS)
    return _unique(out)


def library_paths(vdf_text):
    """The library folders named in Steam's libraryfolders.vdf."""
    return [m.replace("\\\\", "\\") for m in re.findall(r'"path"\s+"([^"]+)"', vdf_text or "")]


def steam_libraries(roots=None):
    out = []
    for root in (steam_roots() if roots is None else roots):
        out.append(root)
        try:
            with open(os.path.join(root, "steamapps", "libraryfolders.vdf"), encoding="utf-8", errors="replace") as fh:
                out.extend(library_paths(fh.read()))
        except OSError:
            pass
    return _unique(out)


def _unique(paths):
    seen, out = set(), []
    for p in paths:
        key = os.path.normcase(os.path.normpath(p))
        if p and key not in seen:
            seen.add(key)
            out.append(os.path.normpath(p))
    return out


def _drives():
    try:
        import ctypes
        bits = ctypes.windll.kernel32.GetLogicalDrives()
        return [f"{chr(65 + i)}:\\" for i in range(26) if bits >> i & 1]
    except (ImportError, AttributeError, OSError):
        return []


def game_data_folders(first=()):
    """Folders that may be the game's Data folder, most likely first: `first` (the tool's old fixed
    places, kept in front so nothing changes where they were right), every Steam library, then a
    Game Pass install on any drive. Only folders that exist, save those in `first`."""
    if "game" not in _found:
        found = [os.path.join(lib, GAME_IN_LIBRARY) for lib in steam_libraries()]
        found += [os.path.join(d, GAME_PASS) for d in _drives()]
        _found["game"] = [f for f in _unique(found) if os.path.isdir(f)]
    return _unique(list(first) + _found["game"])


def documents():
    """The user's Documents folder as Windows has it (OneDrive may have moved it), else ~/Documents.
    When the home folder is not the real one (a test, a script), the plain one under it."""
    plain = os.path.join(os.path.expanduser("~"), "Documents")
    if os.environ.get("SSF_DOCUMENTS"):
        return os.environ["SSF_DOCUMENTS"]
    if "docs" not in _found:
        _found["docs"] = (_known("{FDD39AD0-238F-46AF-ADB4-6C85480369C7}"),      # Documents
                          _known("{5E6C858F-0E22-4760-9AFE-EA3317B67173}"))      # the profile
    docs, profile = _found["docs"]
    if docs and profile and os.path.normcase(os.path.normpath(profile)) == os.path.normcase(
            os.path.normpath(os.path.expanduser("~"))) and os.path.isdir(docs):
        return docs
    return plain


def _known(guid):
    try:
        import ctypes
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]

        g = GUID()
        ctypes.windll.ole32.CLSIDFromString(ctypes.c_wchar_p(guid), ctypes.byref(g))
        out = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(out)) != 0:
            return ""
        path = out.value or ""
        ctypes.windll.ole32.CoTaskMemFree(out)
        return path
    except (ImportError, AttributeError, OSError, ValueError):
        return ""
