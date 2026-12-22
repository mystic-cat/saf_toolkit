"""Headless Blender 3.6 test: remembered folders (every file picker opens where that kind was last used).
Run with throwaway user folders, so nothing of the real Blender setup is read or written:
  $env:LOCALAPPDATA = '<scratch>\\lad'            (folders.json lands in <scratch>\\lad\\StellarSceneForge)
  $env:BLENDER_USER_SCRIPTS = '<scratch>\\scripts' (the add-on is copied there and enabled)
  $env:BLENDER_USER_CONFIG = '<scratch>\\config'   (preferences, never the real ones)
  "C:\\Program Files\\Blender Foundation\\Blender 3.6\\blender.exe" -b --factory-startup
      --python tests/blender_folders.py
Without BLENDER_USER_SCRIPTS the add-on preferences part is skipped with a note.
Prints one PASS/FAIL line per check and exits 1 on any failure.
"""
import os
import shutil
import sys
import tempfile
import traceback

import addon_utils
import bpy

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(REPO, "tests", "data")
NAME = "scene_forge"
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + ((": " + str(detail)) if detail else ""))


class MockLayout:
    def __init__(self, log=None):
        self.log = log if log is not None else {"props": [], "ops": [], "labels": []}
        self.enabled = True

    def box(self, **_kw):
        return MockLayout(self.log)

    row = column = box

    def separator(self, **_kw):
        pass

    def __getattr__(self, name):          # grid_flow, split, ...: another layout
        return lambda *a, **k: MockLayout(self.log)

    def label(self, text="", icon='NONE'):
        self.log["labels"].append(text)

    def prop(self, data, name, **_kw):
        self.log["props"].append(name)

    def operator(self, idname, **_kw):
        self.log["ops"].append(idname)

        class Op:
            pass
        return Op()


def install_copy():
    """The add-on's own files into the throwaway user scripts folder (no tests, no tools)."""
    scripts = os.environ.get("BLENDER_USER_SCRIPTS")
    if not scripts or "Blender Foundation" in scripts:
        return False
    dest = os.path.join(scripts, "addons", NAME)
    shutil.rmtree(dest, ignore_errors=True)
    shutil.copytree(REPO, dest, ignore=shutil.ignore_patterns(".git", "tests", "tools", "__pycache__", "*.md"))
    bpy.utils.refresh_script_paths()
    addon_utils.modules_refresh()
    return True


def main():
    scratch = os.environ.get("LOCALAPPDATA", "")
    if "Temp" not in scratch and "tmp" not in scratch.lower():
        print("SKIP: LOCALAPPDATA must point at a scratch folder (folders.json is written there)")
        return
    if not install_copy():
        print("SKIP: BLENDER_USER_SCRIPTS must point at a throwaway folder")
        return
    addon_utils.enable(NAME, default_set=True)
    mod = sys.modules[NAME]
    folders = mod.folders
    prefs = bpy.context.preferences.addons[NAME].preferences
    check("add-on enabled from the throwaway folder", prefs is not None)
    store = folders.store_path()
    check("folders file goes to the scratch LOCALAPPDATA", store.startswith(scratch), store)
    if os.path.exists(store):
        os.remove(store)

    # first run on this machine: blank preferences filled from the folders that exist
    for _k, (_label, attr) in folders.KINDS.items():
        setattr(prefs, attr, "")
    mod._fill_folder_prefs()
    first = folders.first_run()
    check("first run: preferences filled from this machine's folders",
          all(getattr(prefs, folders.KINDS[k][1]) == v for k, v in first.items()), first)
    check("first run: FFA pack folder, its clips and PoseCapture used when present",
          set(first) <= {"pack", "clips", "poses", "packs"} and
          all(os.path.isdir(v) for v in first.values()), sorted(first))

    # Load Game Pose: remembers the folder of the file it loaded
    tmp = tempfile.mkdtemp(prefix="ssf_folders_bl_")
    takes = os.path.join(tmp, "takes")
    os.makedirs(takes)
    shutil.copy(os.path.join(DATA, "sample_pose.json"), takes)
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    scene = bpy.context.scene
    scene.ssf_selected_race = "Human"
    scene.ssf_selected_subfolder = "Female"
    before = set(bpy.data.objects)
    bpy.ops.scene_forge.import_model()
    top = [o for o in bpy.data.objects if o not in before and o.parent is None][0]
    scene.ssf_export_target = top.name
    res = bpy.ops.scene_forge.load_game_pose(filepath=os.path.join(takes, "sample_pose.json"))
    check("Load Game Pose remembers its folder (preferences and file)",
          'FINISHED' in res and prefs.poses_folder == os.path.normpath(takes) and
          folders.load_saved().get("poses") == os.path.normpath(takes), prefs.poses_folder)
    check("Load Game Pose opens there next time", folders.start_path("poses") == os.path.normpath(takes) + os.sep)

    # Pick buttons: pack file and export folder
    packs = os.path.join(tmp, "packs")
    os.makedirs(packs)
    pack = os.path.join(packs, "mine.osf.json")
    shutil.copy(os.path.join(DATA, "ffa.osf.json"), pack)
    res = bpy.ops.scene_forge.pick_path(kind='pack', filepath=pack)
    check("pick pack file: field set and folder remembered",
          'FINISHED' in res and scene.ssf_scene.pack_path == pack and prefs.pack_folder == os.path.normpath(packs))
    clips = os.path.join(tmp, "clips")
    os.makedirs(clips)
    res = bpy.ops.scene_forge.pick_path(kind='clips', directory=clips + os.sep)
    check("pick export folder: field set and folder remembered",
          'FINISHED' in res and os.path.normpath(scene.ssf_custom_export_path) == os.path.normpath(clips) and
          prefs.clips_folder == os.path.normpath(clips), scene.ssf_custom_export_path)
    res = bpy.ops.scene_forge.pick_path(kind='pack', filepath=os.path.join(packs, "missing.json"))
    check("pick refuses a missing pack file", 'CANCELLED' in res and scene.ssf_scene.pack_path == pack)

    # typed by hand: the field's own update remembers too
    typed = os.path.join(tmp, "typed")
    os.makedirs(typed)
    scene.ssf_custom_export_path = typed
    check("export folder typed by hand is remembered", prefs.clips_folder == os.path.normpath(typed))

    # edited in the preferences: kept in the file too
    edited = os.path.join(tmp, "edited")
    os.makedirs(edited)
    prefs.blend_folder = edited
    check("folder edited in the preferences is mirrored to the file",
          folders.load_saved().get("blend") == os.path.normpath(edited))
    check("Switch Rig to VCO (unsaved file) would open in the remembered .blend folder",
          folders.start_path("blend", "untitled_VCO.blend") == os.path.join(os.path.normpath(edited), "untitled_VCO.blend"))

    # a new .blend file (and a restart): the folders stay
    bpy.ops.wm.read_homefile(use_empty=True)
    prefs = bpy.context.preferences.addons[NAME].preferences
    check("new .blend: remembered folders still there", prefs.poses_folder == os.path.normpath(takes) and
          folders.folder_for("pack") == os.path.normpath(packs))
    for _k, (_label, attr) in folders.KINDS.items():
        setattr(prefs, attr, "")          # as if Auto-Save Preferences were off and Blender restarted
    folders.edited_in_prefs("poses", os.path.normpath(takes))   # the blanking above forgot; put one back
    mod._fill_folder_prefs()
    check("restart without saved preferences: refilled from the file", prefs.poses_folder == os.path.normpath(takes))

    # the panels and the preferences draw the new parts
    log = MockLayout()
    mod.ui.SSF_PT_Export.draw(type("P", (), {"layout": log})(), bpy.context)
    check("SF Export panel: export folder pick button", "scene_forge.pick_path" in log.log["ops"])
    log = MockLayout()
    mod.scene_bl.SSF_PT_SceneData.draw(type("P", (), {"layout": log})(), bpy.context)
    check("scene panel: pack file pick button", "scene_forge.pick_path" in log.log["ops"])
    log = MockLayout()
    mod.SSF_AddonPreferences.draw(type("P", (), {"layout": log})(), bpy.context)
    check("preferences show the four remembered folders",
          {"pack_folder", "clips_folder", "poses_folder", "blend_folder"} <= set(log.log["props"]), log.log["props"])

    addon_utils.disable(NAME, default_set=True)
    shutil.rmtree(tmp, ignore_errors=True)


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)

failed = results.count(False)
print(f"FOLDERS {'PASS' if failed == 0 else 'FAIL'}: {len(results) - failed} passed, {failed} failed")
sys.stdout.flush()
os._exit(1 if failed else 0)
