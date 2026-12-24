"""Headless Blender 3.6 test of the newcomer parts (2.5.78): New Pack, a scene in it with a sex and a
creature race per role, Zip Pack, Check Setup, and scenes saved in a .blend before 2.5.78.
Run with throwaway user folders, as tests/blender_folders.py. Prints PASS/FAIL lines, exits 1 on a failure.
"""
import glob
import json
import os
import shutil
import sys
import tempfile
import traceback
import zipfile

import addon_utils
import bpy

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tests"))
from test_clipcat import template_nodes, write_clip  # noqa: E402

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


def refused(op, **kw):
    try:
        return op(**kw) == {'CANCELLED'}
    except RuntimeError:
        return True


def main():
    if not install_copy():
        print("STARTER SKIP: set BLENDER_USER_SCRIPTS to a throwaway folder")
        sys.exit(1)
    bpy.ops.preferences.addon_enable(module="scene_forge")
    import scene_forge as sf
    ops, scene = bpy.ops.scene_forge, bpy.context.scene
    sd = scene.ssf_scene
    home = tempfile.mkdtemp()

    ids = {i.identifier: i.value for i in sf.scene_bl.SSF_RoleItem.bl_rna.properties["race_pick"].enum_items}
    check("the old races and Other keep their numbers",
          [ids[k] for k in ("HUMAN", "XENOGRUB", "HEATLEECH", "CUSTOM")] == [0, 1, 2, 3], ids)
    check("17 races and Other, each its own number", len(ids) == 18 and len(set(ids.values())) == 18)

    check("no name, no pack", refused(ops.pack_new))
    sd.new_pack_name, sd.new_pack_in = "Hug Pack", home
    sd.scene_id = ""
    check("New Pack", ops.pack_new() == {'FINISHED'} and os.path.isfile(sd.pack_path), sd.pack_path)
    check("clips export into it", os.path.samefile(scene.ssf_custom_export_path, os.path.join(home, "HugPack/OSF/HugPack/clips")))
    check("a scene is started with the pack's id", sd.scene_id == "hugpack." and len(sd.roles) == 1 and len(sd.stages) == 1)
    check("no zip without a scene", refused(ops.pack_zip))

    # two real clips: the add-on's own export of a human and a flyer
    clips = scene.ssf_custom_export_path
    flyer = sorted(glob.glob(os.path.join(REPO, "templates", "FlyerA", "**", "*.gltf"), recursive=True))[0]
    with open(flyer, encoding="utf-8") as fh:
        flyer_nodes = [n["name"] for n in json.load(fh)["nodes"] if n.get("name")]
    write_clip(os.path.join(clips, "hug_1_f.gltf"), json.load(open(os.path.join(REPO, "templates", "Human", "bone-names.json"), encoding="utf-8")), 2.0)
    write_clip(os.path.join(clips, "hug_1_bird.gltf"), flyer_nodes, 2.0)
    sd.scene_id, sd.scene_name = "hugpack.hug", "Hug"
    ops.role_add()
    sd.roles[0].name, sd.roles[0].sex = "her", 'FEMALE'
    sd.roles[1].name, sd.roles[1].race_pick = "bird", 'FLYERA'
    offered = [[c.name for c, _t, _tip in sf.scene_bl.role_clip_list(sd, i)] for i in (0, 1)]
    check("each role is offered its own clip only", offered == [["hug_1_f.gltf"], ["hug_1_bird.gltf"]], offered)
    for i, name in enumerate(("hug_1_f.gltf", "hug_1_bird.gltf")):
        sd.stages[0].clips[i].path = "OSF/HugPack/clips/" + name
    check("write", ops.scene_write() == {'FINISHED'})
    with open(sd.pack_path, encoding="utf-8") as fh:
        roles = json.load(fh)["scenes"][0]["roles"]
    check("roles in the pack", roles == [
        {"name": "her", "gender": "female", "filters": {"race": "Starfield.esm|0x0000347D"}},
        {"name": "bird", "filters": {"race": "Starfield.esm|0x00243E11"}}], roles)
    ops.scene_new()
    sd.scene_pick = "hugpack.hug"
    ops.scene_load()
    check("load gives them back", [(r.race_pick, r.sex) for r in sd.roles] == [('HUMAN', 'FEMALE'), ('FLYERA', 'ANY')])

    done = ops.pack_zip()
    out = os.path.join(home, "HugPack", "Hug Pack.zip")
    names = zipfile.ZipFile(out).namelist() if os.path.isfile(out) else []
    check("Zip Pack", done == {'FINISHED'} and "OSF/HugPack/hugpack.osf.json" in names and
          "OSF/HugPack/clips/hug_1_bird.gltf" in names and not any(".bak" in n for n in names), names)

    # a role loaded by an older version: no Sex stored, the pack's own word in raw
    sd.roles[0].property_unset("sex")
    out_scene = sf.scene_bl.gather(bpy.context)[0]
    check("an older role keeps the pack's sex when written", out_scene["roles"][0].get("gender") == "female")
    sf._on_load(None)
    check("and shows it after the file loads", sd.roles[0].sex == 'FEMALE')

    check("Check Setup", ops.check_setup() == {'FINISHED'})
    rows = sf.starter_bl._setup["rows"]
    print("SETUP", [(r[0], r[1]) for r in rows])
    check("every row says what it is", len(rows) >= 4 and all(r[1] and r[2] for r in rows))

    # every panel draws
    scene[sf.look.FOLD_KEY + "setup"] = 0
    scene[sf.look.FOLD_KEY + "newpack"] = 0

    class Panel:
        def __init__(self):
            self.layout = MockLayout()
    for cls in (sf.ui.SSF_PT_Panel, sf.scene_bl.SSF_PT_SceneData, sf.scene_bl.SSF_PT_SceneSummary, sf.browse_bl.SSF_PT_PackBrowser):
        p = Panel()
        cls.draw(p, bpy.context)
        log = p.layout.log
        if cls is sf.ui.SSF_PT_Panel:
            check("Setup on SF Model", "scene_forge.check_setup" in log["ops"])
        if cls is sf.scene_bl.SSF_PT_SceneData:
            check("New Pack, Sex and Zip Pack in the Scene Builder", "new_pack_name" in log["props"] and
                  log["props"].count("sex") == 2 and "scene_forge.pack_zip" in log["ops"], log["props"])


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        results.append(False)
        print("FAIL no exception")
    print(f"STARTER {'PASS' if all(results) else 'FAIL'}: {sum(results)} passed, {len(results) - sum(results)} failed")
    sys.exit(0 if results and all(results) else 1)
