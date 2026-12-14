"""Headless Blender test for the Scene panel (scene data, and writing it into a pack).

Run:
  blender -b --factory-startup --python tests/blender_scene.py -- <out dir>

Works on a copy of tests/data/ffa.osf.json in <out dir>/pack/OSF/FFA/, never the real pack.
"""
import importlib.util
import json
import os
import shutil
import sys
import traceback

import bpy

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT = os.path.abspath(argv[0]) if argv else os.path.join(REPO, "tests", "_out")
PACK_DIR = os.path.join(OUT, "pack", "OSF", "FFA")
PACK = os.path.join(PACK_DIR, "ffa.osf.json")
MATE = "ffa.xenogrub.mate.01"
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + ((": " + str(detail)) if detail != "" else ""))


def load_addon():
    spec = importlib.util.spec_from_file_location("scene_forge", os.path.join(REPO, "__init__.py"),
                                                  submodule_search_locations=[REPO])
    mod = importlib.util.module_from_spec(spec)
    sys.modules["scene_forge"] = mod
    spec.loader.exec_module(mod)
    return mod


def draw_panel(panel_cls):
    seen = []

    class Layout:
        def __getattr__(self, name):
            def call(*args, **kw):
                if name == "prop":
                    assert hasattr(args[0], args[1]), args[1]
                if name == "operator":
                    group, op = args[0].split(".")
                    assert hasattr(getattr(bpy.ops, group), op), args[0]
                seen.append((name, args[1] if name == "prop" else args[0] if args else kw.get("text")))
                return Layout()
            return call

    class Panel:
        layout = Layout()
    panel_cls.draw(Panel(), bpy.context)
    return seen


def fresh_pack():
    if os.path.isdir(os.path.join(OUT, "pack")):
        shutil.rmtree(os.path.join(OUT, "pack"))
    os.makedirs(os.path.join(PACK_DIR, "clips"))
    shutil.copyfile(os.path.join(REPO, "tests", "data", "ffa.osf.json"), PACK)


def main():
    addon = load_addon()
    addon.register()
    scene = bpy.context.scene
    sd = scene.ssf_scene
    fresh_pack()
    sd.pack_path = PACK

    ids = [i[0] for i in addon.scene_bl.scene_items(sd, bpy.context)]
    check("scene picker lists the pack's scenes", MATE in ids and len(ids) == 9, ids)
    sd.scene_pick = MATE
    check("load", 'FINISHED' in bpy.ops.scene_forge.scene_load())
    check("id and name", (sd.scene_id, sd.scene_name) == (MATE, "Xenogrub mate"))
    on = [t.name for t in sd.tags if t.on]
    check("tags ticked in the pack's order", on == ["ff", "social", "intimate", "sif.word.mate"], on)
    check("known tags offered unticked", any(t.name == "sif.word.nurse" and not t.on for t in sd.tags))
    check("roles and races", [(r.name, r.race_pick) for r in sd.roles] == [("human", "HUMAN"), ("xeno", "XENOGRUB")])
    check("stage clips", [c.path for c in sd.stages[0].clips] ==
          ["OSF/FFA/clips/xenogrub_mate_f_1.gltf", "OSF/FFA/clips/xenogrub_mate_x_1.gltf"])
    check("stage keeps the pack's cues", sd.stages[0].cue_source == 'KEEP')

    _text, data = addon.scenepack.load_pack(PACK)
    out, notes, problems = addon.scene_bl.gather(bpy.context)
    check("unchanged panel gives back the same scene", out == addon.scenepack.get_scene(data, MATE) and not problems,
          (problems, notes))

    seen = draw_panel(addon.scene_bl.SSF_PT_SceneData)
    check("panel draws", any(a == "scene_forge.scene_load" for n, a in seen if n == "operator"))

    # Edit: a tag, a race, an offset, cues from the last export.
    sd.extra_tag = "test, sif.word.mate"
    bpy.ops.scene_forge.tag_add()
    on = [t.name for t in sd.tags if t.on]
    check("typed tags added once", on.count("sif.word.mate") == 1 and "test" in on, on)
    sd.roles[1].race_pick = 'CUSTOM'
    sd.roles[1].race = "Starfield.esm|0x0029A905, Starfield.esm|0x002AAD58"
    scene[addon.scene_bl.OFFSETS_KEY] = json.dumps({"xenogrub_mate_x_1.gltf": {"x": -0.1, "y": 0.08, "z": 1.3, "heading": 0.0}})
    check("offset from export", 'FINISHED' in bpy.ops.scene_forge.offset_from_export(index=1)
          and sd.roles[1].use_offset and abs(sd.roles[1].oz - 1.3) < 1e-6)
    sd.stages[0].cue_source = 'EXPORT'
    out, notes, problems = addon.scene_bl.gather(bpy.context)
    check("cues from export need a recorded list", any("no cue list recorded" in p for p in problems), problems)
    scene["ssf_last_cues"] = json.dumps({"xenogrub_mate_f_1.gltf": [{"at": 0.25, "id": "sif.seed"}]})
    out, notes, problems = addon.scene_bl.gather(bpy.context)
    check("edited scene", not problems and out["stages"][0]["cue"] == [{"at": 0.25, "id": "sif.seed"}]
          and out["roles"][1]["filters"]["race"] == ["Starfield.esm|0x0029A905", "Starfield.esm|0x002AAD58"]
          and out["roles"][1]["offset"]["z"] == 1.3 and "test" in out["tags"], (problems, out))

    # Roles and stages: add and remove keep the clip slots lined up.
    bpy.ops.scene_forge.role_add()
    bpy.ops.scene_forge.stage_add()
    check("a role adds a clip slot on every stage", [len(s.clips) for s in sd.stages] == [3, 3])
    bpy.ops.scene_forge.role_remove(index=2)
    bpy.ops.scene_forge.stage_remove(index=1)
    check("removing puts it back", len(sd.roles) == 2 and [len(s.clips) for s in sd.stages] == [2])

    # Clip from the last export: only inside the pack's folder.
    scene[addon.scene_bl.LAST_EXPORT_KEY] = os.path.join(PACK_DIR, "clips", "new_f.gltf")
    bpy.ops.scene_forge.clip_from_export(stage=0, role=0)
    check("clip from export as the pack lists it", sd.stages[0].clips[0].path == "OSF/FFA/clips/new_f.gltf",
          sd.stages[0].clips[0].path)
    scene[addon.scene_bl.LAST_EXPORT_KEY] = os.path.join(OUT, "elsewhere.gltf")
    check("clip outside the pack refused", 'CANCELLED' in bpy.ops.scene_forge.clip_from_export(stage=0, role=0))

    bpy.ops.scene_forge.scene_preview()
    text = bpy.data.texts[addon.scene_bl.PREVIEW_TEXT].as_string()
    check("preview shows the scene", '"id": "ffa.xenogrub.mate.01"' in text and "could not read the length" in text, text[:400])

    # New scene.
    bpy.ops.scene_forge.scene_new()
    check("new scene: one human role, one stage", len(sd.roles) == 1 and len(sd.stages) == 1 and sd.scene_id == ""
          and not any(t.on for t in sd.tags))
    run_writer_tests(addon, scene, sd)

    addon.unregister()
    check("unregistered", not hasattr(bpy.types.Scene, "ssf_scene"))


def run_writer_tests(addon, scene, sd):
    """Step 3 (writing the pack); filled in with the writer."""


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)
failed = results.count(False)
print(("SCENE PASS" if failed == 0 else "SCENE FAIL") + f": {results.count(True)} passed, {failed} failed")
sys.stdout.flush()
os._exit(0 if failed == 0 else 1)
