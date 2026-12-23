"""Headless Blender test (2.5.73): the Pack Browser window, from reading a folder to the zip.
Run: blender -b --factory-startup --python tests/blender_browse.py
SSF_EXAMPLE_FOLDER: also read that folder of real packs (nothing in it is written)."""
import glob
import importlib.util
import json
import os
import re
import sys
import tempfile
import time
import traceback
import zipfile

import bpy

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tests"))
WORK = tempfile.mkdtemp(prefix="ssf_browse_")
os.environ["LOCALAPPDATA"] = WORK
os.environ["SSF_FOLDERS_FILE"] = os.path.join(WORK, "folders.json")
os.environ["SSF_PATCHES_FOLDER"] = os.path.join(WORK, "patches")
from ui_recorder import Recorder  # noqa: E402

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
    mod.register()
    return mod


class Q:
    """Stands in for an operator's properties in its description()."""
    def __init__(self, **kw):
        self.__dict__.update(kw)


def draw(panel):
    holder = type("P", (), {})()
    holder.layout = Recorder()
    panel.draw(holder, bpy.context)
    return holder.layout.log


PACK = {"schema": 1, "pack": "Test Pack", "clipRoot": "NAF",
        "roles": {"m": {"gender": "male", "equip": {"a": 1}}, "f": {"gender": "female"}, "x": {"filters": {"race": "Starfield.esm|0x0029A905"}}},
        "scenes": [
            {"id": "t.floor", "name": "Floor", "tags": ["cosy"], "roles": ["m", "f"], "custom": {"keep": [1]},
             "stages": [{"clips": ["a_m.glb", {"file": "a_f.glb", "preserveBones": ["x"]}], "loops": 0},
                        {"clips": ["a_m.glb", "a_f.glb"], "loops": 0}]},
            {"id": "t.gone", "roles": ["m", "f"], "stages": [{"clips": ["no.glb", "a_f.glb"]}]},
            {"id": "t.ready", "tags": ["sif.word.mate"], "roles": ["m", "f"], "stages": [{"clips": ["a_m.glb", "a_f.glb"]}]},
            {"id": "t.trio", "roles": ["m", "f", "x"], "stages": [{"clips": ["a_m.glb", "a_f.glb", "a_m.glb"]}]}]}


def refused(run):
    """An operator that reports an ERROR raises when called from Python."""
    try:
        return 'CANCELLED' in run()
    except RuntimeError as err:
        return str(err) or True


def slurp(path):
    with open(path, "rb") as fh:
        return fh.read()


def main():
    addon = load_addon()
    bb, pb, vocab = addon.browse_bl, addon.packbrowse, addon.vocab
    vocab.use_file(vocab.SHIPPED)
    ops, scene = bpy.ops.scene_forge, bpy.context.scene
    br = bpy.context.window_manager.ssf_browse
    osf, naf = os.path.join(WORK, "Data", "OSF"), os.path.join(WORK, "Data", "NAF")
    os.makedirs(osf)
    os.makedirs(naf)
    src = os.path.join(osf, "test.osf.json")
    with open(src, "w", encoding="utf-8") as fh:
        json.dump(PACK, fh)
    for n in ("a_m.glb", "a_f.glb"):
        open(os.path.join(naf, n), "wb").close()
    before = slurp(src)

    log = draw(bb.SSF_PT_PackBrowser)
    check("an empty window draws and offers Read Packs", ("operator", "scene_forge.browse_read", None) in log)
    check("no folder: refused", refused(ops.browse_read))
    ops.browse_folder(directory=osf)
    check("states", {r.name: r.state for r in br.rows} ==
          {"t.floor": "NEEDS", "t.gone": "BLOCKED", "t.ready": "READY", "t.trio": "BLOCKED"}, [(r.name, r.state) for r in br.rows])
    check("the folder is remembered", os.path.normpath(addon.folders.last_used("packs")) == osf)
    for i in range(len(br.rows)):
        br.index = i
        log = draw(bb.SSF_PT_PackBrowser)
        check(f"{br.rows[i].name} draws", any(br.rows[i].name in str(e) for e in log))
    br.search = "cosy flo"
    check("search in tags and name", [r.name for r in br.rows if bb.shown(br, r)] == ["t.floor"])
    ops.browse_tick(on=True)
    check("only shown scenes are picked", [r.name for r in br.rows if r.tick] == ["t.floor"])
    br.search = ""
    br.show = 'READY'
    check("show Ready", [r.name for r in br.rows if bb.shown(br, r)] == ["t.ready"])
    br.show = 'ALL'

    # make, tag, role, cue, stage
    br.word, br.plays, br.times = "mate", 'COUNT', 4
    br.index = 0
    ops.patch_make()
    patch = lambda: bb.shown_patch(br)  # noqa: E731
    check("patched", br.rows[0].state == "PATCHED" and patch().id == "ffp.t.floor" and "sif.word.mate" in patch().raw["tags"])
    check("race on both roles, stages play 4 times", all(pb.race_of(r) for r in patch().view().roles)
          and [s["loops"] for s in patch().raw["stages"]] == [4, 4], patch().raw["stages"])
    check("the picker's roles follow the patch", [r.name for r in br.roles] == ["m", "f"])
    br.tag_kind = "sif.role.<role>.fact.<condition>"
    br.tag_role, br.tag_fact, br.tag_op, br.tag_value = "1", "bond=<n>", ">=", "2"
    ops.patch_tag_add()
    check("a tag from the lists", "sif.role.f.fact.bond>=2" in patch().raw["tags"], patch().raw["tags"])
    tip = bb.SSF_OT_PatchTag.description(bpy.context, Q(tag="sif.word.mate"))
    check("a tag's hover text", "Click to take it off" in tip)
    ops.patch_role(role=1, race_pick='XENOGRUB', sex='FEMALE')
    check("a role's race", pb.race_of(patch().view().roles[1]) == "Starfield.esm|0x0029A905")
    e = next(c for c in vocab.get().cues if vocab.takes_value(c))
    ops.patch_cue(part=0, beat=addon.cues_bl.beat_key(e["id"]), value="0.5", place='FRACTION', fraction=0.8)
    ops.patch_cue(part=0, beat='OTHER', other="my.flash", place='FRAME', frame=12, every_loop=True)
    check("cues", patch().raw["stages"][0]["cue"] == [{"at": 0.8, "id": e["id"] + "=0.5"},
          {"atFrame": 12, "id": "my.flash", "repeat": "loop"}], patch().raw["stages"][0].get("cue"))
    ops.patch_cue(part=0, cue=1, beat='OTHER', other="my.flash", place='END', every_loop=True)
    check("a cue changed", patch().raw["stages"][0]["cue"][1] == {"at": "end", "id": "my.flash"})
    check("a cue with no name: refused", refused(lambda: ops.patch_cue(part=0, beat='OTHER', other="")))
    log = draw(bb.SSF_PT_PackBrowser)
    check("the patch draws with its cues", any("my.flash" in str(x) for x in log)
          and ("operator", "scene_forge.patch_tag_add", None) not in log)
    scene["ssf_fold_browsetag"] = 0
    check("the tag picker draws in it", ("operator", "scene_forge.patch_tag_add", None) in draw(bb.SSF_PT_PackBrowser))
    for cue in (0, 1):
        op = type("Op", (), {"fill": bb.SSF_OT_PatchCue.fill})()
        op.fill(dict(patch().view().parts[0].cues())[cue])
        check(f"cue {cue} fills its dialog", op.place == ('FRACTION', 'END')[cue] and (op.value, op.other)[cue] == ("0.5", "my.flash")[cue])
    ops.patch_cue_remove(part=0, cue=1)
    ops.patch_loops(part=0, hold=True, every=True)
    ops.patch_stage_drop(part=1)
    check("held, one stage left", [s["loops"] for s in patch().raw["stages"]] == [0])
    check("the last stage stays", refused(lambda: ops.patch_stage_drop(part=0)))

    # the files, reopened
    ps = bb.known_set(br)
    with zipfile.ZipFile(ps.zip) as zf:
        docs = [json.loads(zf.read(n)) for n in zf.namelist() if n.endswith(".osf.json")]
    raw = docs[0]["scenes"][0]
    check("the zip holds the patch and keeps the pack's fields", len(docs) == 1 and raw["id"] == "ffp.t.floor"
          and raw["custom"] == {"keep": [1]} and raw["stages"][0]["clips"][1]["preserveBones"] == ["x"]
          and docs[0]["roles"] == PACK["roles"] and docs[0]["clipRoot"] == "NAF")
    check("the original was not touched", slurp(src) == before and os.listdir(osf) == ["test.osf.json"])
    was = json.dumps(patch().raw)
    ops.browse_read()
    check("reopened the same", br.rows[0].state == "PATCHED" and json.dumps(patch().raw) == was)

    # the author updates the pack
    new = json.loads(before)
    new["scenes"][0]["tags"].append("v2")
    with open(src, "w", encoding="utf-8") as fh:
        json.dump(new, fh)
    ops.browse_read()
    check("marked as changed", br.rows[0].state == "STALE")
    draw(bb.SSF_PT_PackBrowser)
    check("no edits on an old one", refused(lambda: ops.patch_loops(part=0, hold=True)))
    ops.patch_make(again=True)
    check("Start Over", br.rows[0].state == "PATCHED" and "v2" in patch().raw["tags"])
    br.index = 3
    ops.patch_make()
    check("a race the pack gives stays", pb.race_of(patch().view().roles[2]) == "Starfield.esm|0x0029A905")
    ops.patch_remove()
    br.index = 2
    ops.patch_make()
    check("two scenes in the patch", len(bb.known_set(br).patches) == 2)
    ops.patch_remove()
    check("one taken out", len(bb.known_set(br).patches) == 1 and br.rows[2].state == "READY")
    br.index = 0
    ops.patch_remove()
    check("the last one out takes the zip along", not os.path.exists(ps.zip))
    br.patch_home = osf.replace("Data", os.path.join("steamapps", "common", "Starfield", "Data"))
    check("patches never go in the game folder", refused(ops.patch_make) and not bb.known_set(br).patches)
    br.patch_home = ""

    icons = {i.identifier for i in bpy.types.UILayout.bl_rna.functions["label"].parameters["icon"].enum_items}
    with open(bb.__file__, encoding="utf-8") as fh:
        code = fh.read()
    names = set(re.findall(r"icon='(\w+)'", code)) | {i for _t, i in bb.STATE_LOOK.values()}
    check("every icon exists in this Blender", names <= icons, names - icons)

    # reviewing one after the other (2.5.75)
    clip = json.dumps({"accessors": [{"max": [10.0]}], "animations": [{"samplers": [{"input": 0}]}]}).encode()
    for n in ("a_m.glb", "a_f.glb"):
        with open(os.path.join(naf, n), "wb") as fh:
            fh.write(clip)
    ops.browse_read()
    br.show, br.index = 'TODO', 0
    check("nothing patched or reviewed yet", not bb.known_set(br).patches and not any(r.done for r in br.rows))
    log = draw(bb.SSF_PT_PackBrowser)
    check("an unpatched scene can be edited at once", ("operator", "scene_forge.patch_cue", "Add Cue...") in log
          and ("label", "FF Version (not made yet)") in log and not any("Start Over" in str(e) for e in log))
    ops.patch_cue(part=1, beat='OTHER', other="my.flash", place='SECONDS', seconds=2.5)
    check("a cue in seconds makes the FF version", br.rows[0].state == "PATCHED"
          and patch().raw["stages"][1]["cue"] == [{"at": 0.25, "id": "my.flash"}], patch() and patch().raw["stages"])
    check("lengths and times are shown", "(10.0 s)" in str(draw(bb.SSF_PT_PackBrowser)) and "(2.5 s)" in str(draw(bb.SSF_PT_PackBrowser)))
    check("past the end: refused", refused(lambda: ops.patch_cue(part=1, beat='OTHER', other="x", place='SECONDS', seconds=11)))
    ops.browse_next()
    check("Done goes to the next scene", br.rows[0].done and br.rows[br.index].name == "t.gone")
    ops.browse_next(skip=True)
    check("Skip leaves it out of the patch", br.rows[1].done and br.rows[1].state == "BLOCKED" and br.rows[br.index].name == "t.ready")
    ops.browse_next()
    check("Done makes the FF version", br.rows[2].state == "PATCHED" and br.rows[br.index].name == "t.trio")
    ops.browse_read()
    check("reviewed marks are kept", [r.done for r in br.rows] == [True, True, True, False])
    br.index = 3
    ops.browse_next(skip=True)
    check("all reviewed", all(r.done for r in br.rows))
    br.show = 'ALL'
    br.usual_beat, br.usual_other, br.usual_at = 'OTHER', "my.usual", 0.8
    ops.browse_tick(on=True)
    ops.patch_usual()
    check("the usual cue on every ticked scene", all(p.raw["stages"][-1]["cue"][-1] == {"at": 0.8, "id": "my.usual"}
          for p in bb.known_set(br).patches.values()) and len(bb.known_set(br).patches) == 4)
    ops.patch_usual()
    check("never twice", all(p.view().cue_ids().count("my.usual") == 1 for p in bb.known_set(br).patches.values()))
    # a new scene from picked stages (2.5.76)
    br.index = 0
    ops.basket_add(part=1)
    ops.basket_add(part=0)
    br.index = [r.name for r in br.rows].index("t.ready")
    check("a scene without its settings: refused", refused(lambda: ops.basket_add(part=0)) and len(br.basket) == 2)
    ops.basket_edit(index=1, do="UP")
    br.index = [r.name for r in br.rows].index("t.trio")
    check("a stage with another cast: refused", refused(lambda: ops.basket_add(part=0)) and len(br.basket) == 2)
    check("the new scene's stages draw", "New Scene (2 stages)" in str(draw(bb.SSF_PT_PackBrowser)))
    check("no name: refused", refused(ops.basket_make))
    br.new_name = "My Mix"
    ops.basket_make()
    row = br.rows[br.index]
    check("the new scene is in the list and the patch", row.name == "new.test-pack.my-mix" and row.state == "PATCHED"
          and not br.basket and len(patch().raw["stages"]) == 2, row.name)
    ops.patch_cue(part=1, beat='OTHER', other="my.flash", place='SECONDS', seconds=5)
    ops.browse_read()
    br.index = [r.name for r in br.rows].index("new.test-pack.my-mix")
    check("kept, with its cue", patch().raw["stages"][1]["cue"] == [{"at": 0.5, "id": "my.flash"}]
          and "Made here from: t.floor stage 1, t.floor stage 2" in str(draw(bb.SSF_PT_PackBrowser)))
    ops.patch_make(again=True)
    check("Start Over works on it", len(patch().raw["stages"]) == 2 and not patch().view().cue_ids())
    with zipfile.ZipFile(bb.known_set(br).zip) as zf:
        check("it is in the zip", "ffp.new.test-pack.my-mix" in "".join(zf.read(n).decode() for n in zf.namelist()))
    ops.patch_remove()
    check("taken out, it is gone", not bb.known_set(br).made and "new.test-pack.my-mix" not in [r.name for r in br.rows])
    ops.patch_pack_all()
    with zipfile.ZipFile(os.path.join(bb.home(br), pb.ALL_ZIP)) as zf:
        got = [json.loads(zf.read(n)) for n in zf.namelist() if n.endswith(".osf.json")]
    check("one zip of every patch", sum(len(d["scenes"]) for d in got) == 4)
    check("the original is still as the author left it", json.loads(slurp(src)) == new)

    # the Scene Builder keeps its hands off
    sb = addon.scene_bl
    check("the Scene Builder refuses such scenes", not any(sb.editable(s) for s in PACK["scenes"][:3]))
    check("and still takes its own", sb.editable({"roles": [{"name": "a"}], "stages": [{"clips": ["x.glb"]}, ["y.glb"]]}))

    real = os.environ.get("SSF_EXAMPLE_FOLDER", "")
    if real:
        sums = {p: slurp(p) for p in glob.glob(os.path.join(real, "**", "*.osf.json"), recursive=True)}
        t = time.time()
        ops.browse_folder(directory=real)
        t_read = time.time() - t
        br.pack = max(bb._read["packs"], key=lambda e: e[1])[0]
        t = time.time()
        draw(bb.SSF_PT_PackBrowser)
        [bb.shown(br, r) for r in br.rows]
        t_draw = time.time() - t
        print(f"INFO {br.pack}: {len(br.rows)} rows; read {t_read:.2f} s, draw {t_draw * 1000:.0f} ms",
              {k: sum(1 for r in br.rows if r.own == k) for k in (pb.READY, pb.NEEDS, pb.BLOCKED)})
        n = len(br.rows)
        ops.browse_tick(on=True)
        t = time.time()
        ops.patch_make()
        check(f"all {n} scenes patched in one go", sum(r.state == "PATCHED" for r in br.rows) == n, f"{time.time() - t:.2f} s")
        t = time.time()
        ops.patch_cue(part=0, beat='OTHER', other="my.flash", place='FRACTION', fraction=0.5)
        print(f"INFO one edit {time.time() - t:.2f} s")
        floor = [r.name for r in br.rows]
        for sid in ("ge.floor.bottomup", "ge.floor.standing", "ge.floor.grandma"):
            br.index = floor.index(sid)
            ops.basket_add(part=0)
        br.new_name = "Floor mix"
        ops.basket_make()
        check("a new scene from three real ones", len(bb.shown_patch(br).raw["stages"]) == 3, bb.shown_patch(br).id)
        for i in range(0, n, 40):
            br.index = i
            draw(bb.SSF_PT_PackBrowser)
        check("the real packs were not touched", all(slurp(p) == b for p, b in sums.items()))
    addon.unregister()
    check("unregisters", not hasattr(bpy.types.WindowManager, "ssf_browse"))


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)
bad = results.count(False)
print(f"BROWSE {'PASS' if not bad and results else 'FAIL'}: {len(results) - bad} passed, {bad} failed")
sys.stdout.flush()
os._exit(1 if bad else 0)
