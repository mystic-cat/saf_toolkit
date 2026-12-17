"""Headless Blender 3.6 test: the export folder and the pack carry over between .blend files (2.5.57).

His ask (12-17): the export path is remembered between .blend files. xenogrub_nurse_1.blend had an
empty Export Path and exported beside the .blend, outside the pack. Now a blank Export Path (and a
blank pack in the Scene panel) takes the last used; a path saved in the file wins.

    blender.exe -b --factory-startup --python tests/blender_exportpath.py
LOCALAPPDATA (and SSF_FOLDERS_FILE, if set) pointed at a scratch folder (nothing of his settings is read).
"""
import importlib.util
import json
import os
import shutil
import sys
import traceback

import bpy

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACK = r"D:\Dev\Starfield\mods\fertility-framework-animations\OSF\FFA\ffa.osf.json"
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + ((": " + str(detail)) if detail != "" else ""))
    sys.stdout.flush()


def main():
    scratch = os.environ.get("LOCALAPPDATA", "")
    store = os.environ.get("SSF_FOLDERS_FILE", "") or os.path.join(scratch, "StellarSceneForge", "folders.json")
    if "temp" not in scratch.lower() or "temp" not in store.lower():
        print("SKIP: LOCALAPPDATA (and SSF_FOLDERS_FILE, if set) must point at a scratch folder\nRESULT 0/0 passed")
        sys.stdout.flush()
        os._exit(0)
    if os.path.isfile(store):
        os.remove(store)
    spec = importlib.util.spec_from_file_location(
        "scene_forge", os.path.join(REPO, "__init__.py"), submodule_search_locations=[REPO])
    addon = importlib.util.module_from_spec(spec)
    sys.modules["scene_forge"] = addon
    spec.loader.exec_module(addon)
    addon.register()
    utils, folders = addon.utils, addon.folders
    if os.path.normcase(folders.store_path()) != os.path.normcase(store):
        print("SKIP: the settings file is not the scratch one\nRESULT 0/0 passed"); sys.stdout.flush()
        os._exit(0)
    root = os.path.join(scratch, "exportpath")
    shutil.rmtree(root, ignore_errors=True)
    clips_a, clips_b = os.path.join(root, "packA", "clips"), os.path.join(root, "own", "clips")
    os.makedirs(clips_a)
    os.makedirs(clips_b)
    pack_a = os.path.join(root, "packA", "a.osf.json")
    shutil.copy2(PACK, pack_a)

    def save(name):
        path = os.path.join(root, name)
        bpy.ops.wm.save_as_mainfile(filepath=path)
        return path

    def open_(path):
        bpy.ops.wm.open_mainfile(filepath=path)
        return bpy.context.scene

    # Nothing used yet: a blank file stays blank (never the first-run FFA folder), and exports beside the .blend.
    scene = bpy.context.scene
    scene.ssf_custom_export_path = ""
    blank = save("blank.blend")
    scene = open_(blank)
    check("nothing used yet: Export Path stays blank", scene.ssf_custom_export_path == "")
    folder, _p = utils.resolve_export_dir(scene)
    check("nothing used yet: exports beside the .blend", os.path.normcase(folder) == os.path.normcase(root), folder)

    # File A: he picks the pack's clips folder and the pack.
    scene.ssf_custom_export_path = clips_a
    scene.ssf_scene.pack_path = pack_a
    a = save("a.blend")
    check("the folder he set is remembered", folders.last_used("clips") == os.path.normpath(clips_a))
    check("the pack he set is remembered", os.path.normcase(folders.last_pack()) == os.path.normcase(pack_a))

    # A file saved blank before (like xenogrub_nurse_1): opened, it shows the last folder and pack.
    scene = open_(blank)
    check("a blank file opened: Export Path is the last used", os.path.normpath(scene.ssf_custom_export_path)
          == os.path.normpath(clips_a), scene.ssf_custom_export_path)
    check("a blank file opened: the pack is the last used",
          os.path.normcase(bpy.path.abspath(scene.ssf_scene.pack_path)) == os.path.normcase(pack_a), scene.ssf_scene.pack_path)
    folder, _p = utils.resolve_export_dir(scene)
    check("and it exports there", os.path.normpath(folder) == os.path.normpath(clips_a), folder)

    # A blank path met at export time (no reload): it takes the last used too, and shows it.
    scene.ssf_custom_export_path = ""
    folder, _p = utils.resolve_export_dir(scene)
    check("blank at export: the last used, shown in the field",
          os.path.normpath(folder) == os.path.normpath(clips_a)
          and os.path.normpath(scene.ssf_custom_export_path) == os.path.normpath(clips_a), folder)

    # File B has its own folder: it wins, and becomes the last used.
    scene.ssf_custom_export_path = clips_b
    b = save("b.blend")
    scene = open_(a)
    check("a file with its own folder keeps it (A)", os.path.normpath(scene.ssf_custom_export_path) == os.path.normpath(clips_a))
    utils.resolve_export_dir(scene)        # A exports: its folder is the last used again
    scene = open_(b)
    check("a file with its own folder keeps it (B)", os.path.normpath(scene.ssf_custom_export_path) == os.path.normpath(clips_b))
    utils.resolve_export_dir(scene)
    check("the last folder exported to is the one remembered", folders.last_used("clips") == os.path.normpath(clips_b))

    # A remembered folder that is gone: blank stays blank.
    data = json.load(open(store, encoding="utf-8"))
    data["clips"] = os.path.join(root, "gone")
    json.dump(data, open(store, "w", encoding="utf-8"))
    scene = bpy.context.scene
    scene.ssf_custom_export_path = ""
    bl2 = save("blank2.blend")
    scene = open_(bl2)
    check("a remembered folder that no longer exists is not used", scene.ssf_custom_export_path == "")


try:
    main()
except Exception:
    traceback.print_exc()
    check("no exception", False)
print(f"RESULT {sum(results)}/{len(results)} passed")
sys.stdout.flush()
os._exit(0 if results and all(results) else 1)
