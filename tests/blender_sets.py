"""Headless Blender 3.6 test of clip sets: Export by the set rule, Save/Export Set, the source
.blend, Open Source, Pick Set and Link Source. Uses the add-on's own templates (SFF Body and
a LarvaA grub); every file goes to a temp folder.
Run (factory settings; LOCALAPPDATA pointed at a scratch folder: folders.json is written there):
  "C:\\Program Files\\Blender Foundation\\Blender 3.6\\blender.exe" -b --factory-startup
      --python tests/blender_sets.py
Checks:
- New Animation fills Set, Number and Part.
- Export writes <set>_<n>_<part>_<actor>.gltf.
- Save/Export Set writes every animation of the set (three parts, two actors) from one file
  without switching by hand. Each clip holds its own animation and cues, and the rig keeps its
  animation and the timeline its markers.
- The source is saved by plan:
  - an unsaved file becomes the source;
  - a base file saves a copy and stays as it is (again allowed from the same file);
  - another file is refused with nothing written;
  - in the source itself, a plain save.
- The sidecar records each clip's source.
- Open Source opens the file with the clip's animation on its actor.
- Pick Set fills every part for every role.
- Link Source records an old clip's .blend.
Prints one PASS/FAIL line per check and exits 1 on any failure.
"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import traceback

import bpy
from mathutils import Quaternion

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(REPO, "tests", "data")
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + ((": " + str(detail)) if detail else ""))


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "scene_forge", os.path.join(REPO, "__init__.py"), submodule_search_locations=[REPO])
    module = importlib.util.module_from_spec(spec)
    sys.modules["scene_forge"] = module
    spec.loader.exec_module(module)
    return module


def import_template(scene, race, variant, model):
    scene.ssf_selected_race = race
    if variant:
        scene.ssf_selected_subfolder = variant
    scene.ssf_selected_model = model
    before = set(bpy.data.objects)
    bpy.ops.scene_forge.import_model()
    new = [o for o in bpy.data.objects if o not in before]
    top = [o for o in new if o.parent is None][0]
    return top


def rig_of(addon, top):
    return addon.utils.find_armature_in_hierarchy(top)


def animate(addon, scene, top, name, angle):
    """New Animation on top, then a second key on frame 10 with one bone turned by angle."""
    scene.ssf_export_target = top.name
    r = bpy.ops.scene_forge.new_animation('EXEC_DEFAULT', name=name, start='REST', frames=10)
    rig = rig_of(addon, top)
    pb = rig.pose.bones[0]
    pb.rotation_mode = 'QUATERNION'
    pb.rotation_quaternion = Quaternion((0, 0, 1), angle)
    pb.keyframe_insert("rotation_quaternion", frame=10, group=pb.name)
    pb.rotation_quaternion = (1, 0, 0, 0)
    return r == {'FINISHED'}


def anim_names(path):
    with open(path, encoding="utf-8") as fh:
        return [a.get("name") for a in json.load(fh).get("animations", [])]


def first_bone_turn(addon, path, bone):
    """The last rotation key of bone in the clip (to tell the animations apart)."""
    with open(path, encoding="utf-8") as fh:
        g = json.load(fh)
    idx = [i for i, n in enumerate(g["nodes"]) if n.get("name") == bone][0]
    anim = g["animations"][0]
    for ch in anim["channels"]:
        if ch["target"]["node"] == idx and ch["target"]["path"] == "rotation":
            vals = addon.contact.read_accessor(g, anim["samplers"][ch["sampler"]]["output"], {})
            return [round(v, 3) for v in vals[-1]]
    return None


def main():
    scratch = os.environ.get("LOCALAPPDATA", "")
    if "Temp" not in scratch and "tmp" not in scratch.lower():
        print("SKIP: LOCALAPPDATA must point at a scratch folder (folders.json is written there)")
        return
    addon = load_addon()
    addon.register()
    cs = addon.clipsets
    tmp = tempfile.mkdtemp(prefix="ssf_sets_")
    try:
        osf = os.path.join(tmp, "data", "OSF", "FFA")
        clips = os.path.join(osf, "clips")
        os.makedirs(clips)
        pack = os.path.join(osf, "ffa.osf.json")
        shutil.copy(os.path.join(DATA, "ffa.osf.json"), pack)
        work = os.path.join(tmp, "work")
        sources = os.path.join(work, "FFA")
        os.makedirs(work)
        for obj in list(bpy.data.objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        scene = bpy.context.scene
        scene.ssf_scene.pack_path = pack
        scene.ssf_custom_export_path = clips
        scene.ssf_source_folder = sources
        scene.ssf_contact_pivot = False
        her = import_template(scene, "Human", "Female", "SFF Body.gltf")
        grub = import_template(scene, "LarvaA", None, "Grub.gltf")
        her_rig, grub_rig = rig_of(addon, her), rig_of(addon, grub)
        check("actor tokens from the rigs: f for her, x for the grub",
              (addon.sets_bl.rig_token(her), addon.sets_bl.rig_token(grub)) == (("f", False), ("x", False)))

        # 1. An unsaved file: a one-part set; Save/Export saves it as the set's source.
        ok = animate(addon, scene, her, "solo_1", 0.3)
        check("New Animation fills the Set fields", ok and (scene.ssf_set_name, scene.ssf_set_number, scene.ssf_set_part)
              == ("solo", 1, 'WHOLE'), (scene.ssf_set_name, scene.ssf_set_number, scene.ssf_set_part))
        check("the Export box shows the file it writes", addon.sets_bl.export_stem(bpy.context, her) == ("solo_1_f", ""))
        r = bpy.ops.scene_forge.save_export_set()
        solo = os.path.join(sources, "solo_1.blend")
        check("unsaved file: Save/Export writes the clip and the file becomes the set's source",
              r == {'FINISHED'} and os.path.isfile(os.path.join(clips, "solo_1_f.gltf"))
              and cs.same_file(bpy.data.filepath, solo), bpy.data.filepath)

        # 2. Three parts for both actors in one file; a cue marker on the Start animation.
        scene.ssf_set_name = ""
        animate(addon, scene, her, "seed_drain_1_start", 0.2)
        scene.timeline_markers.new("sif.seed=0.5", frame=5)
        animate(addon, scene, her, "seed_drain_1_loop", 0.4)   # moves the cue onto the Start animation
        animate(addon, scene, her, "seed_drain_1_end", 0.6)
        animate(addon, scene, grub, "seed_drain_1_start_x", 0.25)
        animate(addon, scene, grub, "seed_drain_1_loop_x", 0.45)
        animate(addon, scene, grub, "seed_drain_1_end_x", 0.65)
        scene.timeline_markers.new("plain note", frame=3)
        scene.ssf_export_target = her.name
        scene.ssf_set_name = ""
        check("Part follows the animation's name", scene.ssf_set_part == 'END')
        r = bpy.ops.scene_forge.export_clip()
        one = os.path.join(clips, "seed_drain_1_end_f.gltf")
        check("Export OSF Clip writes seed_drain_1_end_f.gltf", r == {'FINISHED'} and os.path.isfile(one))
        base = os.path.join(work, "human_seed_drain_1.blend")
        bpy.ops.wm.save_as_mainfile(filepath=base)
        her, grub = bpy.data.objects[her.name], bpy.data.objects[grub.name]
        her_rig, grub_rig = rig_of(addon, her), rig_of(addon, grub)
        scene = bpy.context.scene
        scene.ssf_set_save_mode = 'COPY'    # the way before 2.5.32, still a choice
        markers_before = sorted((m.name, m.frame) for m in scene.timeline_markers)
        on_rig = her_rig.animation_data.action.name
        r = bpy.ops.scene_forge.save_export_set()
        want = [f"seed_drain_1_{p}_{a}.gltf" for p in ("start", "loop", "end") for a in ("f", "x")]
        have = sorted(f for f in os.listdir(clips) if f.startswith("seed_drain"))
        check("Save/Export Set writes all three parts for both actors from one file", r == {'FINISHED'}
              and have == sorted(want), have)
        named = {f: anim_names(os.path.join(clips, f))[0] for f in want}
        check("each clip holds its own animation", all(named[f] == f[:-5].rsplit("_", 1)[0]
                                                        + ("_x" if f.endswith("_x.gltf") else "") for f in want), named)
        turns = {f: first_bone_turn(addon, os.path.join(clips, f), her_rig.pose.bones[0].name) for f in want
                 if f.endswith("_f.gltf")}
        check("her three clips differ (each its own keys)", len({str(v) for v in turns.values()}) == 3, turns)
        last = json.loads(scene.get(addon.cues_bl.LAST_KEY, "{}"))
        check("the Start clip got the cue kept on its animation; the Loop clip none",
              [c.get("id") for c in last.get("seed_drain_1_start_f.gltf", [])] == ["sif.seed=0.5"]
              and not last.get("seed_drain_1_loop_f.gltf"), {k: v for k, v in last.items() if "seed" in k})
        check("the rig keeps its animation and the timeline its markers",
              her_rig.animation_data.action.name == on_rig
              and sorted((m.name, m.frame) for m in scene.timeline_markers) == markers_before)
        src = os.path.join(sources, "seed_drain_1.blend")
        check("base file: a copy saved as FFA/seed_drain_1.blend, the open file unchanged",
              os.path.isfile(src) and cs.same_file(bpy.data.filepath, base), bpy.data.filepath)
        side = cs.load_sidecar(pack)
        check("the sidecar beside the pack records each clip's source",
              all(cs.same_file(side["sources"].get(f"OSF/FFA/clips/{f}"), src) for f in want)
              and os.path.basename(cs.sidecar_path(pack)) == "ffa.sceneforge.json")
        r = bpy.ops.scene_forge.save_export_set()
        check("Save/Export again from the same base file is allowed", r == {'FINISHED'})

        # 3. Another file must not overwrite the source.
        other = os.path.join(work, "other.blend")
        bpy.ops.wm.save_as_mainfile(filepath=other)
        stamp = os.path.getmtime(os.path.join(clips, "seed_drain_1_start_f.gltf"))
        r = bpy.ops.scene_forge.save_export_set()
        check("another file: refused, nothing written", r == {'CANCELLED'}
              and os.path.getmtime(os.path.join(clips, "seed_drain_1_start_f.gltf")) == stamp)

        # 4. Open Source from a clip: the source opens with the clip's animation on its actor.
        bpy.ops.wm.save_mainfile()
        r = bpy.ops.scene_forge.open_source(ref="OSF/FFA/clips/seed_drain_1_loop_x.gltf")
        scene = bpy.context.scene
        target = scene.objects.get(scene.ssf_export_target)
        act = rig_of(addon, target).animation_data.action if target else None
        check("Open Source opens the set's .blend with the grub on seed_drain_1_loop_x",
              r == {'FINISHED'} and cs.same_file(bpy.data.filepath, src) and act is not None
              and act.name == "seed_drain_1_loop_x" and scene.ssf_set_part == 'LOOP',
              (bpy.data.filepath, act.name if act else None))
        r = bpy.ops.scene_forge.save_export_set()
        check("in the source itself: a plain save", r == {'FINISHED'} and cs.same_file(bpy.data.filepath, src))

        # 5. Pick Set fills every part for every role.
        sd = scene.ssf_scene
        sd.pack_path = pack
        sd.roles.clear()
        for name, race in (("human", 'HUMAN'), ("xeno", 'XENOGRUB')):
            role = sd.roles.add()
            role.name, role.race_pick = name, race
        sd.stages.clear()
        sd.shape = 'STAGES'
        sd.shape = 'THREE'
        for st in sd.stages:
            while len(st.clips) < 2:
                st.clips.add()
        items = [i[0] for i in addon.sets_bl.set_items(None, bpy.context)]
        check("Pick Set lists the complete set", "seed_drain|1" in items, items)
        r = bpy.ops.scene_forge.pick_set(set="seed_drain|1")
        got = [[c.path for c in st.clips] for st in sd.stages]
        check("Pick Set fills Start, Loop and End for both roles", r == {'FINISHED'} and got == [
            [f"OSF/FFA/clips/seed_drain_1_{p}_f.gltf", f"OSF/FFA/clips/seed_drain_1_{p}_x.gltf"]
            for p in ("start", "loop", "end")], got)

        # 6. Link Source for an old clip.
        old = "OSF/FFA/clips/heatleech_birth_f_1.gltf"
        check("an old clip has no source", addon.sets_bl.source_for(bpy.context, old) == ("", ""))
        r = bpy.ops.scene_forge.link_source('EXEC_DEFAULT', ref=old, filepath=base)
        check("Link Source records it", r == {'FINISHED'}
              and cs.same_file(addon.sets_bl.source_for(bpy.context, old)[0], base))

        # 7. One file (2.5.32, the default): his working file is saved and is the set's source.
        bpy.ops.wm.open_mainfile(filepath=base)
        scene = bpy.context.scene
        check("the one-file way is the default", scene.bl_rna.properties["ssf_set_save_mode"].default == 'THIS')
        scene.ssf_set_save_mode = 'THIS'
        copy_stamp = os.path.getmtime(src)
        r = bpy.ops.scene_forge.save_export_set()
        side = cs.load_sidecar(pack)
        log = bpy.data.texts["Scene Forge sets"].as_string()
        check("Save/Export Set saves the open file itself, no copy", r == {'FINISHED'}
              and cs.same_file(bpy.data.filepath, base) and os.path.getmtime(src) == copy_stamp
              and sorted(f for f in os.listdir(sources) if f.endswith(".blend")) == ["seed_drain_1.blend", "solo_1.blend"],
              sorted(os.listdir(sources)))
        check("the sidecar and sceneforge-sources.json record his file as the set's source",
              all(cs.same_file(side["sources"].get(f"OSF/FFA/clips/{f}"), base) for f in want)
              and cs.same_file(cs.set_source(sources, "seed_drain", 1), base))
        check("the message says the set's source was the copy and is now his file",
              "it is now human_seed_drain_1.blend" in log and "seed_drain_1.blend is not changed" in log, log[-400:])
        check("an old entry pointing at the copy still opens (Open Source by the sidecar)",
              cs.source_of({"sources": {"OSF/FFA/clips/x.gltf": src}}, "OSF/FFA/clips/x.gltf", sources)[0] == src)
        r = bpy.ops.scene_forge.save_export_set()
        check("again from his file: a plain save, nothing refused", r == {'FINISHED'} and cs.same_file(bpy.data.filepath, base))
        bpy.ops.wm.save_mainfile()
        r = bpy.ops.scene_forge.open_source(ref="OSF/FFA/clips/seed_drain_1_end_f.gltf")
        check("Open Source now opens his working file", r == {'FINISHED'} and cs.same_file(bpy.data.filepath, base),
              bpy.data.filepath)
        # 8. Warnings: one animation on two rigs; a name that nearly follows the rule.
        scene = bpy.context.scene
        scene.ssf_set_name = ""
        actors = {a: (t, r) for t, r, a, _v in addon.sets_bl.scene_actors(scene)}
        (her, her_rig), (grub, grub_rig) = actors["f"], actors["x"]
        her_act = bpy.data.actions["seed_drain_1_start"]
        her_rig.animation_data.action = her_act
        keep_grub = grub_rig.animation_data.action
        grub_rig.animation_data.action = her_act
        warn = addon.sets_bl.rig_warnings(scene)
        check("one animation on two rigs is named, and that it does not fit the grub",
              any("is on 2 rigs" in w for w in warn) and any("does not have" in w for w in warn), warn)
        grub_rig.animation_data.action = keep_grub
        bad = bpy.data.actions["seed_drain_1_end_x"].copy()
        bad.name = "seed_drain_ 1_x"
        scene.ssf_export_target = her.name
        holder = type("P", (), {})()
        sys.path.insert(0, os.path.join(REPO, "tests"))
        from ui_recorder import Recorder
        holder = Recorder()
        addon.sets_bl.draw_naming(holder, bpy.context)
        shown = [e[1] for e in holder.log if e[0] == "label"]
        check("the Export box warns about 'seed_drain_ 1_x' (a space, and no part in a three-part set)",
              "seed_drain_ 1_x" in " ".join(shown) and "whole-scene" in " ".join(shown), shown)
        check("... as a name note, not an error (2.5.39)",
              any(t.startswith("Name note: 'seed_drain_ 1_x'") for t in shown), shown)
        r = bpy.ops.scene_forge.save_export_set()
        log = bpy.data.texts["Scene Forge sets"].as_string().rsplit("\n\n", 2)[-2]
        check("... and Save/Export Set lists it", "seed_drain_ 1_x" in log, log[-300:])
        print("NOTE the unsaved-changes refusal of Open Source needs a screen: headless Blender keeps "
              "is_dirty on even right after a save (proved in 3.6.23), so it is skipped there")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)

failed = results.count(False)
print(f"SETS {'PASS' if failed == 0 else 'FAIL'}: {len(results) - failed} passed, {failed} failed")
sys.stdout.flush()
os._exit(1 if failed else 0)
