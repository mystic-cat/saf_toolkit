"""Headless Blender 3.6 test: the Scene panel's pickers (clip dropdown and browse per role, recent
packs, the game pose dropdown) and the drain / pump tags.
Run with throwaway user folders, as tests/blender_folders.py:
  $env:LOCALAPPDATA = '<scratch>\\lad'; $env:BLENDER_USER_SCRIPTS = '<scratch>\\scripts'
  $env:BLENDER_USER_CONFIG = '<scratch>\\config'
  "C:\\Program Files\\Blender Foundation\\Blender 3.6\\blender.exe" -b --factory-startup
      --python tests/blender_pickers.py
Works on a copy of tests/data/ffa.osf.json in a temp OSF/FFA folder with made-up clips, never the real pack.
Prints one PASS/FAIL line per check and exits 1 on any failure.
"""
import json
import os
import shutil
import sys
import tempfile
import traceback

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
    sb, folders, scenepack = mod.scene_bl, mod.folders, mod.scenepack

    tmp = tempfile.mkdtemp(prefix="ssf_pickers_")
    ffa = os.path.join(tmp, "mod", "OSF", "FFA")
    pack = os.path.join(ffa, "ffa.osf.json")
    os.makedirs(os.path.join(ffa, "clips"))
    shutil.copyfile(os.path.join(REPO, "tests", "data", "ffa.osf.json"), pack)
    human = json.load(open(os.path.join(REPO, "templates", "Human", "bone-names.json"), encoding="utf-8"))
    grub = template_nodes("LarvaA", "Grub.gltf")
    write_clip(os.path.join(ffa, "clips", "xenogrub_drain_in_f.gltf"), human, 6.0)
    write_clip(os.path.join(ffa, "clips", "xenogrub_drain_in_x.gltf"), grub, 6.0)
    write_clip(os.path.join(ffa, "clips", "xenogrub_drain_loop_f.gltf"), human, 4.0)
    write_clip(os.path.join(ffa, "clips", "xenogrub_drain_loop_x.gltf"), grub, 4.0)
    outside = os.path.join(tmp, "elsewhere", "stray_f.gltf")
    write_clip(outside, human, 1.0)

    sd = bpy.context.scene.ssf_scene
    sd.pack_path = pack
    sd.scene_pick = "ffa.xenogrub.mate.01"
    check("scene loads", bpy.ops.scene_forge.scene_load() == {'FINISHED'})
    check("loading a scene puts its pack first in the recent packs",
          folders.recent_packs()[:1] == [os.path.normpath(pack)], folders.recent_packs())
    sd.shape = 'THREE'
    check("Start, Loop, End: three parts, two roles", len(sd.stages) == 3 and len(sd.roles) == 2,
          (len(sd.stages), [r.race_pick for r in sd.roles]))

    # the clip dropdown: this role's race first, stored as the pack lists it
    op_items = sb.clip_enum_items(type("O", (), {"role": 1})(), bpy.context)
    refs = [i[0] for i in op_items]
    check("dropdown lists the pack's clips folder", "OSF/FFA/clips/xenogrub_drain_in_x.gltf" in refs, refs)
    check("dropdown for the xeno role: only Xenogrub clips",
          refs == ["OSF/FFA/clips/xenogrub_drain_in_x.gltf", "OSF/FFA/clips/xenogrub_drain_loop_x.gltf"], refs)
    check("dropdown shows a friendly name and the length", op_items[0][1] == "Xenogrub Drain In  \u00b7 6.00 s", op_items[0][1])
    check("the file name is the tooltip", op_items[0][2] == "xenogrub_drain_in_x.gltf  (Xenogrub)", op_items[0][2])
    op_items = sb.clip_enum_items(type("O", (), {"role": 0})(), bpy.context)
    check("dropdown for the human role: only Human clips",
          [i[0] for i in op_items] == ["OSF/FFA/clips/xenogrub_drain_in_f.gltf",
                                       "OSF/FFA/clips/xenogrub_drain_loop_f.gltf"], [i[0] for i in op_items])
    sd.show_all_clips = True
    op_items = sb.clip_enum_items(type("O", (), {"role": 0})(), bpy.context)
    check("Show All Clips adds the other races, marked",
          len(op_items) == 4 and op_items[2][1] == "Xenogrub Drain In  (Xenogrub)  \u00b7 6.00 s", [i[1] for i in op_items])
    sd.show_all_clips = False
    write_clip(os.path.join(ffa, "clips", "xenogrub_drain_in_f_vco.gltf"), human, 6.0)
    write_clip(os.path.join(ffa, "clips", "xenogrub_drain_in_m.gltf"), human, 6.0)
    sd.roles[0].clip_body = 'VCO'
    op_items = sb.clip_enum_items(type("O", (), {"role": 0})(), bpy.context)
    check("Clips For VCO lists only the VCO clip of the human clips",
          [i[1] for i in op_items] == ["Xenogrub Drain In (VCO)  \u00b7 6.00 s"], [i[1] for i in op_items])
    sd.roles[0].clip_body = 'ANY'
    op_items = sb.clip_enum_items(type("O", (), {"role": 0})(), bpy.context)
    check("any body: female, male and VCO told apart",
          sorted(i[1].split("  ")[0] for i in op_items) ==
          ["Xenogrub Drain In", "Xenogrub Drain In (Male)", "Xenogrub Drain In (VCO)", "Xenogrub Drain Loop"],
          [i[1] for i in op_items])
    os.remove(os.path.join(ffa, "clips", "xenogrub_drain_in_f_vco.gltf"))
    os.remove(os.path.join(ffa, "clips", "xenogrub_drain_in_m.gltf"))
    r = bpy.ops.scene_forge.clip_pick(stage=1, role=1, clip="OSF/FFA/clips/xenogrub_drain_loop_x.gltf")
    check("picking from the dropdown fills the Loop part's xeno clip",
          r == {'FINISHED'} and sd.stages[1].clips[1].path == "OSF/FFA/clips/xenogrub_drain_loop_x.gltf",
          sd.stages[1].clips[1].path)

    # browse: a file under the pack's OSF folder is stored relative; one outside is refused
    r = bpy.ops.scene_forge.clip_browse(stage=0, role=0, filepath=os.path.join(ffa, "clips", "xenogrub_drain_in_f.gltf"))
    check("browse stores the clip the way the pack lists it",
          r == {'FINISHED'} and sd.stages[0].clips[0].path == "OSF/FFA/clips/xenogrub_drain_in_f.gltf",
          sd.stages[0].clips[0].path)
    check("browse remembers the clips folder", folders.load_saved().get("clips") == os.path.normpath(os.path.join(ffa, "clips")))
    before = sd.stages[2].clips[0].path
    r = bpy.ops.scene_forge.clip_browse(stage=2, role=0, filepath=outside)
    check("browse refuses a clip outside the pack's OSF folder", r == {'CANCELLED'} and sd.stages[2].clips[0].path == before)
    sd.stages[2].clips[0].path = "OSF/FFA/clips/typed_by_hand.gltf"
    check("the clip field is still editable by hand", sd.stages[2].clips[0].path.endswith("typed_by_hand.gltf"))

    # the panel draws: shape at the top, pickers on every clip row, race and length under a picked clip
    log = MockLayout()
    sb.SSF_PT_SceneData.draw(type("P", (), {"layout": log})(), bpy.context)
    props, ops, labels = log.log["props"], log.log["ops"], log.log["labels"]
    check("Shape sits with Id and Name, above the roles",
          props.index("shape") == props.index("scene_name") + 1 and props.index("shape") < props.index("race_pick"))
    check("every clip row has a dropdown and a browse button",
          ops.count("scene_forge.clip_pick") == 6 and ops.count("scene_forge.clip_browse") == 6,
          (ops.count("scene_forge.clip_pick"), ops.count("scene_forge.clip_browse")))
    check("last-export button kept on every clip row", ops.count("scene_forge.clip_from_export") == 6)
    check("pack file: recent packs dropdown and browse",
          "scene_forge.pack_recent" in ops and "scene_forge.pick_path" in ops)
    check("parts read as a sequence",
          "Parts, Played in Order: Start, Loop, End" in labels and "1. Start: plays once, then Loop starts" in labels
          and "3. End: plays once, then the scene ends" in labels, [x for x in labels if "Start" in x][:4])
    check("a picked clip shows its name, race and length", "Xenogrub Drain Loop: Xenogrub, 4.00 s" in labels,
          [x for x in labels if " s" in x])
    check("Show All Clips and the human role's Clips For are on the panel",
          "show_all_clips" in props and props.count("clip_body") == 1, props)
    sd.stages[1].clips[0].path = "OSF/FFA/clips/xenogrub_drain_loop_x.gltf"   # a xeno clip on the human role
    log = MockLayout()
    sb.SSF_PT_SceneData.draw(type("P", (), {"layout": log})(), bpy.context)
    check("a clip of another race says so", "Xenogrub Drain Loop: Xenogrub, 4.00 s: this role is Human" in log.log["labels"],
          [x for x in log.log["labels"] if " s" in x])

    # recent packs dropdown
    other = os.path.join(tmp, "other", "OSF", "OTH", "oth.osf.json")
    os.makedirs(os.path.dirname(other))
    shutil.copyfile(pack, other)
    sd.pack_path = other
    items = [i[0] for i in sb.pack_enum_items(None, bpy.context)]
    check("a typed pack path joins the recent packs, newest first",
          items[:2] == [os.path.normpath(other), os.path.normpath(pack)], items)
    r = bpy.ops.scene_forge.pack_recent(pack=os.path.normpath(pack))
    check("picking a recent pack sets the Pack File", r == {'FINISHED'} and os.path.normpath(sd.pack_path) == os.path.normpath(pack))

    # tags
    names = [t.name for t in sd.tags]
    check("tag checklist has drain, pump, sif.word.drain, sif.word.pump",
          {"drain", "pump", "sif.word.drain", "sif.word.pump"} <= set(names), names)

    # the game pose dropdown: newest first, takes and poses told apart, loads with the usual loader
    poses = os.path.join(tmp, "PoseCapture")
    os.makedirs(poses)
    data = os.path.join(REPO, "tests", "data")
    shutil.copyfile(os.path.join(data, "real_standing_idle_f.json"), os.path.join(poses, "standing_idle_f.json"))
    shutil.copyfile(os.path.join(data, "real_idle_take_f.json"), os.path.join(poses, "idle_loop_f.json"))
    os.utime(os.path.join(poses, "standing_idle_f.json"), (1000, 1000))
    folders.remember("poses", poses)
    items = mod.gamepose_bl.pose_enum_items(None, bpy.context)
    check("game pose dropdown: newest first, take and pose marked",
          [os.path.basename(i[0]) for i in items] == ["idle_loop_f.json", "standing_idle_f.json"]
          and "(take," in items[0][1] and "(pose," in items[1][1], [i[1] for i in items])
    log = MockLayout()
    mod.ui.SSF_PT_Poses.draw(type("P", (), {"layout": log})(), bpy.context)
    check("SF Poses panel: game pose dropdown beside Load Game Pose", "scene_forge.game_pose_pick" in log.log["ops"])

    addon_utils.disable(NAME, default_set=True)
    shutil.rmtree(tmp, ignore_errors=True)


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)

failed = results.count(False)
print(f"PICKERS {'PASS' if failed == 0 else 'FAIL'}: {len(results) - failed} passed, {failed} failed")
sys.stdout.flush()
os._exit(1 if failed else 0)
