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
    check("from export with nothing recorded keeps the pack's cues and says so, no problem",
          not problems and out["stages"][0]["cue"] == json.loads(sd.stages[0].cue_json)
          and any("Keeping the pack's cues: these clips were not exported from this file" in n for n in notes),
          (problems, notes))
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


CLIPS = r"D:\Dev\Starfield\mods\fertility-framework-animations\OSF\FFA\clips"


def scene_texts(addon, path):
    with open(path, "rb") as fh:
        text = fh.read().decode("utf-8")
    spans, _ = addon.scenepack.scene_spans(text)
    data = json.loads(text)
    return {s["id"]: text[a:b] for (a, b), s in zip(spans, data["scenes"])}


def refused(op):
    """An operator that reports an ERROR raises in background mode; both count as refused."""
    try:
        return 'CANCELLED' in op()
    except RuntimeError:
        return True


def run_writer_tests(addon, scene, sd):
    """Step 3: writing the pack (on the copy)."""
    fresh_pack()
    with open(PACK, "rb") as fh:
        before = fh.read()
    old = scene_texts(addon, PACK)
    sd.scene_pick = MATE
    bpy.ops.scene_forge.scene_load()
    check("write unchanged: nothing written", 'FINISHED' in bpy.ops.scene_forge.scene_write()
          and open(PACK, "rb").read() == before and len(os.listdir(PACK_DIR)) == 2)

    # His clips if they are there: the mate pair is the same length, a mismatched pair warns.
    have_clips = os.path.isdir(CLIPS)
    if have_clips:
        shutil.copyfile(os.path.join(CLIPS, "xenogrub_mate_f_1.gltf"), os.path.join(PACK_DIR, "clips", "xenogrub_mate_f_1.gltf"))
        shutil.copyfile(os.path.join(CLIPS, "heatleech_birth_x_1.gltf"), os.path.join(PACK_DIR, "clips", "xenogrub_mate_x_1.gltf"))

    scene["ssf_last_cues"] = json.dumps({"xenogrub_mate_f_1.gltf": [{"at": 0.3, "id": "sif.seed"}, {"at": 0.8, "id": "sif.seed"}]})
    sd.stages[0].cue_source = 'EXPORT'
    check("write", 'FINISHED' in bpy.ops.scene_forge.scene_write())
    new = scene_texts(addon, PACK)
    check("other scenes byte-identical", all(new[k] == old[k] for k in old if k != MATE))
    check("cues written", '"cue": [ { "at": 0.3, "id": "sif.seed" }, { "at": 0.8, "id": "sif.seed" } ]' in new[MATE], new[MATE])
    backups = [f for f in os.listdir(PACK_DIR) if ".bak-" in f]
    check("backup beside it holds the old file", len(backups) == 1
          and open(os.path.join(PACK_DIR, backups[0]), "rb").read() == before, backups)
    text = bpy.data.texts[addon.scene_bl.PREVIEW_TEXT].as_string()
    check("text says what was written", text.startswith("Replaced ffa.xenogrub.mate.01 in") and "Backup of the file before" in text
          and "Written scene:" in text, text[:300])
    if have_clips:
        check("length warning for mismatched clips", "WARNING: stage 1: OSF/FFA/clips/xenogrub_mate_x_1.gltf is 31.667 s"
              " but the first role's clip is 16.250 s" in text, text)
        shutil.copyfile(os.path.join(CLIPS, "xenogrub_mate_x_1.gltf"), os.path.join(PACK_DIR, "clips", "xenogrub_mate_x_1.gltf"))
        bpy.ops.scene_forge.scene_preview()
        check("his mate pair: no length warning", "WARNING" not in bpy.data.texts[addon.scene_bl.PREVIEW_TEXT].as_string())
    else:
        print("SKIP length checks: his clips folder is not on this machine")

    # A problem refuses and writes nothing.
    after = open(PACK, "rb").read()
    sd.scene_id = ""
    check("problem refused", refused(bpy.ops.scene_forge.scene_write) and open(PACK, "rb").read() == after)
    sd.scene_id = MATE

    # A broken pack file is refused, untouched.
    with open(PACK, "wb") as fh:
        fh.write(after.replace(b'"schema": 1,', b'"schema": 1,,'))
    broken = open(PACK, "rb").read()
    check("broken pack refused", refused(bpy.ops.scene_forge.scene_write) and open(PACK, "rb").read() == broken)
    check("refusal says why", "does not parse" in bpy.data.texts[addon.scene_bl.PREVIEW_TEXT].as_string())

    # Back to the original: the whole file comes back byte for byte.
    with open(PACK, "wb") as fh:
        fh.write(after)
    sd.stages[0].cue_source = 'KEEP'
    sd.stages[0].cue_json = json.dumps([{"at": 0.5, "id": "sif.seed=0.5"}, {"at": 0.9, "id": "sif.seed=0.5"}])
    bpy.ops.scene_forge.scene_write()
    check("writing the original back restores the file exactly", open(PACK, "rb").read() == before)
    run_timing_tests(addon, scene, sd)


def run_timing_tests(addon, scene, sd):
    """2.5.6: stage timing and every-loop cues, written and read back (on the copy)."""
    fresh_pack()
    sd.scene_pick = MATE
    bpy.ops.scene_forge.scene_load()
    check("loaded stage plays once", sd.stages[0].timing == 'ONCE')
    seen = draw_panel(addon.scene_bl.SSF_PT_SceneData)
    check("panel draws the timing", ("prop", "timing") in seen, [x for x in seen if x[0] == "prop"][:12])
    sd.stages[0].timing = 'HOLD'
    seen = draw_panel(addon.scene_bl.SSF_PT_SceneData)
    check("hold offers a time limit", ("prop", "timer") in seen)
    sd.stages[0].cue_source = 'KEEP'
    sd.stages[0].cue_json = json.dumps([{"at": 0.25, "id": "sif.suckle", "repeat": "loop"}, {"at": 0.5, "id": "sif.seed=0.5"}])
    bpy.ops.scene_forge.scene_preview()
    text = bpy.data.texts[addon.scene_bl.PREVIEW_TEXT].as_string()
    check("preview: hold and every-loop written", '"loops": 0' in text and '"repeat": "loop"' in text, text[:600])
    check("preview: first-pass and Step warnings", "cue sif.seed=0.5 fires on the first pass only" in text
          and "SIF.Step cannot move a stage list" in text, text)
    check("write a hold stage", 'FINISHED' in bpy.ops.scene_forge.scene_write())
    _t, data = addon.scenepack.load_pack(PACK)
    st = addon.scenepack.get_scene(data, MATE)["stages"][0]
    check("pack holds loops 0 and the repeat", st.get("loops") == 0 and "timer" not in st
          and st["cue"][0] == {"at": 0.25, "id": "sif.suckle", "repeat": "loop"}, st)
    sd.stages[0].timing = 'ONCE'
    bpy.ops.scene_forge.scene_load()
    check("loads back as hold", sd.stages[0].timing == 'HOLD')
    sd.stages[0].timing = 'COUNT'
    sd.stages[0].loops = 3
    sd.stages[0].timer = 20.0
    bpy.ops.scene_forge.scene_write()
    _t, data = addon.scenepack.load_pack(PACK)
    st = addon.scenepack.get_scene(data, MATE)["stages"][0]
    check("three times or 20 s", st.get("loops") == 3 and st.get("timer") == 20.0, st)
    sd.stages[0].timing = 'TIMER'
    sd.stages[0].timer = 8.0
    bpy.ops.scene_forge.scene_write()
    _t, data = addon.scenepack.load_pack(PACK)
    st = addon.scenepack.get_scene(data, MATE)["stages"][0]
    check("timer alone", st.get("timer") == 8.0 and "loops" not in st, st)
    bpy.ops.scene_forge.scene_load()
    check("timer loads back", (sd.stages[0].timing, sd.stages[0].timer) == ('TIMER', 8.0))
    run_three_part_tests(addon, scene, sd)


DRAIN = "ffa.human.seeddrain.01"


def run_three_part_tests(addon, scene, sd):
    """2.5.7: Start, Loop, End scenes (OSF graph form), written and read back (on the copy)."""
    fresh_pack()
    old = scene_texts(addon, PACK)
    bpy.ops.scene_forge.scene_new()
    sd.scene_id, sd.scene_name = DRAIN, "Seed drain"
    sd.extra_tag = "ff, sif.word.seed_drain"
    bpy.ops.scene_forge.tag_add()
    sd.shape = 'THREE'
    check("three parts", len(sd.stages) == 3 and all(len(st.clips) == 1 for st in sd.stages))
    for st, name in zip(sd.stages, ("in", "loop", "out")):
        st.clips[0].path = f"OSF/FFA/clips/drain_{name}_f_1.gltf"
        st.cue_source = 'NONE'
    sd.stages[1].cue_source = 'KEEP'
    sd.stages[1].cue_json = json.dumps([{"at": 0.5, "id": "sif.seed_gut=0.1", "repeat": "loop"}])
    seen = draw_panel(addon.scene_bl.SSF_PT_SceneData)
    ops = [a for n, a in seen if n == "operator"]
    check("three-part panel: shape shown, no timing, no Add Stage",
          ("prop", "shape") in seen and ("prop", "timing") not in seen and "scene_forge.stage_add" not in ops)
    bpy.ops.scene_forge.scene_preview()
    text = bpy.data.texts[addon.scene_bl.PREVIEW_TEXT].as_string()
    check("preview: entry and the out branch", '"entry": "in"' in text and '"id": "out", "label": "Out"' in text
          and "PROBLEM" not in text, text[:900])
    check("write the three-part scene", 'FINISHED' in bpy.ops.scene_forge.scene_write())
    new = scene_texts(addon, PACK)
    check("added; every other scene byte-identical", DRAIN in new and all(new[k] == old[k] for k in old))
    _t, data = addon.scenepack.load_pack(PACK)
    written = addon.scenepack.get_scene(data, DRAIN)
    check("the Shape reads Start, Loop, End", "Start, Loop, End" in [i.name for i in
          sd.bl_rna.properties["shape"].enum_items])
    check("the pack still holds OSF's ids in, loop, out and the loop's branch id out (what FF sends)",
          written["entry"] == "in" and written["nodes"][1]["edges"][0]["id"] == "out")
    check("pack holds in, loop, out", [n["id"] for n in written["nodes"]] == ["in", "loop", "out"]
          and written["nodes"][1]["loops"] == 0 and "stages" not in written, written)

    bpy.ops.scene_forge.scene_new()
    sd.scene_pick = DRAIN
    check("load it back", 'FINISHED' in bpy.ops.scene_forge.scene_load())
    check("loads as three parts", sd.shape == 'THREE' and len(sd.stages) == 3
          and [st.clips[0].path for st in sd.stages] == [f"OSF/FFA/clips/drain_{n}_f_1.gltf" for n in ("in", "loop", "out")])
    out, _notes, problems = addon.scene_bl.gather(bpy.context)
    check("unchanged panel gives back the same scene", out == written and not problems, problems)
    before = open(PACK, "rb").read()
    bpy.ops.scene_forge.scene_write()
    check("writing it unchanged writes nothing", open(PACK, "rb").read() == before)

    # A stage-list scene switched to three parts, and back.
    sd.scene_pick = MATE
    bpy.ops.scene_forge.scene_load()
    sd.shape = 'THREE'
    out, _notes, problems = addon.scene_bl.gather(bpy.context)
    check("switched scene needs clips in the new parts", any("the Loop part has no clips" in p or "empty clip" in p
                                                              for p in problems), problems)
    sd.shape = 'STAGES'
    for _ in range(2):
        bpy.ops.scene_forge.stage_remove(index=1)
    out, _notes, problems = addon.scene_bl.gather(bpy.context)
    check("switched back: the mate scene as it was", out == addon.scenepack.get_scene(data, MATE) and not problems, problems)

    # A graph scene of another shape opens as an interaction (2.5.122); one that borrows clips is refused.
    _t, data = addon.scenepack.load_pack(PACK)
    other = json.loads(json.dumps(written))
    other["id"] = "ffa.other.graph"
    other["nodes"][1]["edges"][0]["id"] = "finish"
    addon.scenepack.write_scene(PACK, other)
    borrows = json.loads(json.dumps(other))
    borrows["id"] = "ffa.borrows.graph"
    borrows["nodes"][2].pop("stages")
    borrows["nodes"][2]["use"] = "in"
    with open(PACK, encoding="utf-8") as fh:
        raw = json.load(fh)
    raw["scenes"].append(borrows)
    with open(PACK, "w", encoding="utf-8") as fh:
        json.dump(raw, fh, indent=2)
    sd.scene_pick = "ffa.borrows.graph"
    check("a graph that borrows clips is refused, panel untouched", refused(bpy.ops.scene_forge.scene_load) and sd.scene_id == MATE)
    sd.scene_pick = "ffa.other.graph"
    bpy.ops.scene_forge.scene_load()
    out, _notes, problems = addon.scene_bl.gather(bpy.context)
    check("another graph opens as an interaction, written back the same", sd.shape == 'TREE' and out == other and not problems, problems)
    sd.scene_pick = MATE
    bpy.ops.scene_forge.scene_load()
    run_picked_clips_tests(addon, scene, sd)


def run_picked_clips_tests(addon, scene, sd):
    """2.5.15: his ffa.human.drain.01 case: picked clips, Cues left at From export, nothing recorded."""
    fresh_pack()
    scene["ssf_last_cues"] = json.dumps({})
    bpy.ops.scene_forge.scene_new()
    sd.scene_id, sd.scene_name = "ffa.human.drain.01", "Human drain"
    sd.shape = 'THREE'
    for st, name in zip(sd.stages, ("in", "loop", "out")):
        st.clips[0].path = f"OSF/FFA/clips/drain_{name}_f_1.gltf"
    check("new parts default to From export", all(st.cue_source == 'EXPORT' for st in sd.stages))
    out, notes, problems = addon.scene_bl.gather(bpy.context)
    check("picked clips with no recorded cues: no problem", not problems, problems)
    check("each part falls back to no cues", all(n.get("cue", []) == [] for n in out["nodes"]), out["nodes"])
    check("one plain line per part says so",
          [n for n in notes if addon.scene_bl.NO_EXPORT_NONE in n] ==
          [f"{p} part: {addon.scene_bl.NO_EXPORT_NONE}" for p in ("Start", "Loop", "End")], notes)
    seen = draw_panel(addon.scene_bl.SSF_PT_SceneData)
    labels = [a for n, a in seen if n == "label"]
    check("panel shows the line under each part", labels.count(addon.scene_bl.NO_EXPORT_NONE) == 3,
          [l for l in labels if "cue" in l.lower()])
    check("write succeeds", 'FINISHED' in bpy.ops.scene_forge.scene_write())
    _t, data = addon.scenepack.load_pack(PACK)
    check("written to the pack", addon.scenepack.get_scene(data, "ffa.human.drain.01") is not None)

    # Loaded scene with cues: From export with nothing recorded keeps them.
    sd.scene_pick = MATE
    bpy.ops.scene_forge.scene_load()
    sd.stages[0].cue_source = 'EXPORT'
    kept = json.loads(sd.stages[0].cue_json)
    out, notes, problems = addon.scene_bl.gather(bpy.context)
    check("editing a scene with cues keeps the pack's", kept and not problems and out["stages"][0]["cue"] == kept
          and any(addon.scene_bl.NO_EXPORT_KEEP in n for n in notes), (problems, notes))

    # Several problems: one per line, a short status line.
    probs = ["Start part: " + "a long reason " * 12, "Loop part: another", "End part: a third"]
    msg = addon.scene_bl.problem_summary(probs)
    check("status line is short", len(msg) < 100 and "3 problem(s)" in msg, msg)
    lines = addon.scene_bl.problem_lines(probs)
    check("popup: one entry per problem, long ones wrapped", [t for t, i in lines if i == 'ERROR'][1:] ==
          ["Loop part: another", "End part: a third"] and all(len(t) <= 90 for t, _i in lines), lines)
    sd.scene_id = ""
    sd.stages[0].clips[0].path = ""
    refused(bpy.ops.scene_forge.scene_write)
    text = bpy.data.texts[addon.scene_bl.PREVIEW_TEXT].as_string().splitlines()
    check("refusal text: one problem per line", text[0] == "NOT WRITTEN, because:" and len(text) >= 3
          and all(t.startswith("  ") for t in text[1:] if t), text)


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)
failed = results.count(False)
print(("SCENE PASS" if failed == 0 else "SCENE FAIL") + f": {results.count(True)} passed, {failed} failed")
sys.stdout.flush()
os._exit(0 if failed == 0 else 1)
