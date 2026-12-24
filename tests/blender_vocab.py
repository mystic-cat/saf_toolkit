"""Headless Blender test (2.5.64): the tag and cue pickers, their hover texts, the size buttons, and
the checks before writing. Run: blender -b --factory-startup --python tests/blender_vocab.py"""
import importlib.util
import json
import os
import sys
import tempfile
import traceback

import bpy

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tests"))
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


def main():
    addon = load_addon()
    sb, cb, vocab = addon.scene_bl, addon.cues_bl, addon.vocab
    vocab.use_file(vocab.SHIPPED)
    v = vocab.get()
    scene, ops = bpy.context.scene, bpy.ops.scene_forge
    sd = scene.ssf_scene
    on = lambda: [t.name for t in sd.tags if t.on]  # noqa: E731

    ops.scene_new()
    ops.role_add()
    ops.role_add()
    # 2.5.84: a new role is Human; picking a creature race gives it FF's name for one
    sd.roles[1].race_pick = 'XENOGRUB'
    sd.roles[2].race_pick = 'XENOGRUB'
    check("roles are named human, xeno, xeno2", [r.name for r in sd.roles] == ["human", "xeno", "xeno2"],
          [r.name for r in sd.roles])
    ops.role_remove(index=2)

    # every kind of tag, from lists
    kinds = [i[0] for i in sb.tag_kind_items(sd, bpy.context)]
    check("every tag pattern is offered", kinds[:-1] == [e["pattern"] for e in v.tags] and kinds[-1] == vocab.PLAIN, kinds)
    for kind in kinds:
        sd.tag_kind = kind
        log = draw(sb.SSF_PT_SceneData)
        check(f"the panel draws for {kind}", ("operator", "scene_forge.tag_pick", None) in log)
    check("every choice has hover text", all(i[2] for f in (sb.tag_kind_items, sb.tag_word_items, sb.tag_zone_items,
          sb.tag_plain_items, sb.tag_role_items, cb.beat_items) for i in f(sd, bpy.context)))
    sd.tag_kind = "sif.word.<word>"
    sd.tag_word = "womb_carry"
    ops.tag_pick()
    sd.tag_kind = "sif.role.<role>.fact.<condition>"
    sd.tag_role, sd.tag_fact, sd.tag_op, sd.tag_value = "1", "bond=<n>", ">=", ""
    check("no number: refused", 'CANCELLED' in ops.tag_pick())
    sd.tag_value = "2"
    ops.tag_pick()
    sd.tag_kind = "sif.fact.<condition>"
    sd.tag_fact = "drain=hold"
    ops.tag_pick()
    check("tags made from the lists", on() == ["sif.word.womb_carry", "sif.role.xeno.fact.bond>=2", "sif.fact.drain=hold"], on())
    ops.tag_toggle(tag="sif.fact.drain=hold")
    check("a click takes a tag off", "sif.fact.drain=hold" not in on())
    tip = sb.SSF_OT_TagToggle.description(bpy.context, Q(tag="sif.word.womb_carry"))
    check("a tag's hover text", v.word("womb_carry")["use"] in tip, tip)

    # sizes
    ops.size_tags(role=1, stage="juvenile")
    ops.size_tags(role=1, stage="newborn")
    sizes = [t for t in on() if ".size" in t]
    check("Newborn replaces Juvenile", sizes == ["sif.role.xeno.not.size>0.67"] and sb.size_stage(sd, 1) == "newborn", sizes)
    sd.roles[1].race_pick = 'HEATLEECH'
    ops.size_tags(role=1, stage="juvenile")
    check("the Heatleech's own numbers", [t for t in on() if ".size" in t] ==
          ["sif.role.xeno.not.size<0.59", "sif.role.xeno.not.size>0.75"], on())
    tip = sb.SSF_OT_SizeTags.description(bpy.context, Q(role=1, stage="juvenile"))
    check("the size button's hover names its tags", "size<0.59\n" in tip, tip)
    ops.size_tags(role=1, stage="")
    check("Any takes them off", not any(".size" in t for t in on()))

    # cues
    items = cb.beat_items(None, bpy.context)
    check("every cue is offered", {cb.beat_key(e["id"]) for e in v.cues} <= {i[0] for i in items})
    check("old files keep their picked cue", [next(i[0] for i in items if i[3] == n) for n in range(12)]
          == [b.upper() for b in addon.cues.BEATS])
    scene.ssf_cue_beat, scene.ssf_cue_value = 'IMPLANT', ".4"
    scene.frame_set(10)
    ops.cue_add()
    scene.frame_set(20)
    ops.cue_add(stop=True)
    scene.ssf_cue_beat = 'SUCKLE'
    scene.frame_set(30)
    ops.cue_add()
    scene.ssf_cue_beat, scene.ssf_cue_value = 'BORN', ""
    scene.frame_set(40)
    ops.cue_add()
    ids = [c for _i, _m, c in cb.cue_markers(scene)]
    check("cues from the list: start, stop, no value, its fixed value",
          ids == ["sif.implant=.4", "sif.implant=0", "sif.suckle", "sif.born=1"], ids)
    log = draw(cb.SSF_PT_Cues)
    check("the panel shows the shares' total", any("add up to 0.4 (should be 1)" in str(e[1]) for e in log if e[0] == "label"))
    tip = cb.SSF_OT_CueJump.description(bpy.context, Q(index=0))
    check("a placed cue's hover text", v.cue("sif.implant")["use"] in tip, tip)

    # the checks, in the panel and in a written scene
    sd.scene_id, sd.scene_name = "ffa.test.newborn.01", "Test newborn"
    sd.stages[0].clips[0].path = "OSF/FFA/clips/xenogrub_release_newborn_1_f_vco.gltf"
    sd.stages[0].clips[1].path = "OSF/FFA/clips/xenogrub_release_newborn_1_x.gltf"
    sd.stages[0].cue_source = 'KEEP'
    sd.stages[0].cue_json = json.dumps([{"at": 0.1 * n, "id": "sif.implant=0"} for n in range(1, 5)])
    sd.roles[1].race_pick = 'XENOGRUB'
    ops.size_tags(role=1, stage="juvenile")
    text = "\n".join(str(e[1]) for e in draw(sb.SSF_PT_SceneData) if e[0] == "label")
    check("the panel warns: only stops, and the wrong size", "Check Before Writing (2)" in text and "no start before it" in text, text[-400:])
    pack = os.path.join(tempfile.mkdtemp(), "OSF", "T", "t.osf.json")
    os.makedirs(os.path.dirname(pack))
    with open(pack, "w", encoding="utf-8") as fh:
        fh.write('{\n  "schema": 1,\n  "scenes": [\n    { "id": "a.b", "stages": [ { "clips": ["OSF/T/a.gltf"] } ] }\n  ]\n}\n')
    sd.pack_path = pack
    check("a new Id: it says the scene is added", sb.replaces(sd) == ("Adds a new scene: ffa.test.newborn.01", False))
    sd.scene_id = "a.b"
    line, surprise = sb.replaces(sd)
    check("another scene's Id: it says REPLACES, loudly", surprise and line.startswith("REPLACES a.b"), line)
    sd.scene_id = "ffa.test.newborn.01"
    check("it is still written", 'FINISHED' in ops.scene_write())
    os.utime(pack, (1, 1))
    check("written again, it updates that scene", sb.replaces(sd) == ("Updates ffa.test.newborn.01", False), sb.replaces(sd))
    sd.scene_id = "ffa.test.juvenile.01"
    log = draw(sb.SSF_PT_SceneData)
    check("the panel says the Id and the clips are of different sizes",
          any("The Id says juvenile but the clips are the newborn's" in " ".join(str(e[1]) for e in log if e[0] == "label")
              for _ in (0,)))
    note = bpy.data.texts[sb.PREVIEW_TEXT].as_string()
    check("and the report names both", "WARNING: cue sif.implant=0 is a stop" in note and "shut that size out" in note, note[:600])

    addon.unregister()
    addon.register()
    check("registers again", hasattr(bpy.types.Scene, "ssf_scene"))


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)
print(f"RESULT {results.count(True)}/{len(results)} passed")
sys.stdout.flush()
os._exit(0 if all(results) else 1)
