"""Headless Blender 3.6 test for interactions (2.5.122, interact_bl): the Sirens example built from the
buttons, poses that follow and are only marked once animated, Play with choices, export, and reopening.

Run with LOCALAPPDATA pointing at a scratch folder. Uses the Sirens and the Maggot from the templates.
Optional: SSF_FFA_PACK, the real pack (only ever read; a copy is written to).
"""
import ast
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import time
import traceback

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ui_recorder import Recorder  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def borrow(*names):
    """Functions of blender_playset.py, without running that test."""
    text = open(os.path.join(REPO, "tests", "blender_playset.py"), encoding="utf-8").read()
    tree = ast.parse(text)
    tree.body = [n for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom, ast.FunctionDef))]
    space = {"__file__": os.path.join(REPO, "tests", "blender_playset.py")}
    exec(compile(tree, "blender_playset.py", "exec"), space)
    return [space[n] for n in names]


close, fingerprint, worst_gap = borrow("close", "fingerprint", "worst_gap")
FFA = os.environ.get("SSF_FFA_PACK", r"D:\Dev\Starfield\mods\fertility-framework-animations\OSF\FFA\ffa.osf.json")
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + ((": " + str(detail)) if detail != "" else ""))


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "scene_forge", os.path.join(REPO, "__init__.py"), submodule_search_locations=[REPO])
    module = importlib.util.module_from_spec(spec)
    sys.modules["scene_forge"] = module
    spec.loader.exec_module(module)
    return module


def bring(scene, race, model):
    scene.ssf_selected_race = race
    scene.ssf_selected_model = model
    before = set(bpy.data.objects)
    bpy.ops.scene_forge.import_model()
    return [o for o in bpy.data.objects if o not in before and o.parent is None][0]


def keyed_bone(rig, skip=2):
    names = [n for n in ("C_Spine", "C_Spine1", "C_Spine2", "C_Chest") if n in rig.pose.bones and "C_Hips" in rig.pose.bones]
    if "R_Vag" in rig.pose.bones:       # the VCO body: a spine bone, its first C_ bones are not keyed
        return rig.pose.bones[names[skip - 2]]
    return [pb for pb in rig.pose.bones if pb.name.startswith("C_")][skip]


def move(rig, frame, x):
    pb = keyed_bone(rig)
    pb.location = (x, 0, 0)
    pb.keyframe_insert("location", frame=frame, group=pb.name)


def value(action, rig, frame):
    fc = action.fcurves.find(f'pose.bones["{keyed_bone(rig).name}"].location', index=0)
    return None if fc is None else round(fc.evaluate(frame), 4)


def main():
    if "emp" not in os.environ.get("LOCALAPPDATA", "") and "scratch" not in os.environ.get("LOCALAPPDATA", ""):
        print("SKIP: LOCALAPPDATA must point at a scratch folder")
        return
    addon = load_addon()
    addon.register()
    ib, ia, sb, ps, sp = addon.interact_bl, addon.interact, addon.sets_bl, addon.playset, addon.scenepack
    ops = bpy.ops.scene_forge
    A = bpy.data.actions
    tmp = tempfile.mkdtemp(prefix="ssf_interact_")
    try:
        for obj in list(bpy.data.objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        scene = bpy.context.scene
        siren = bring(scene, "QuadrupedA", "Sirens.gltf")
        if os.environ.get("SSF_HUMAN"):       # needs VCO and the Geometry Bridge switched on
            scene.ssf_selected_race = "Human"
            scene.ssf_selected_subfolder = "Female"
            grub = bring(scene, "Human", "vco:VCO_F")
        else:
            grub = bring(scene, "LarvaA", "Maggot.gltf")
        osf = os.path.join(tmp, "OSF")
        clips = os.path.join(osf, "T", "clips")
        os.makedirs(clips)
        pack = os.path.join(osf, "T", "t.osf.json")
        with open(pack, "w", encoding="utf-8") as fh:
            json.dump({"schema": 1, "scenes": []}, fh)
        scene.ssf_export_target = siren.name
        scene.ssf_custom_export_path = clips
        scene.ssf_source_folder = os.path.join(tmp, "sources")
        sd = scene.ssf_scene
        sd.pack_path = pack
        actors = sb.scene_actors(scene)
        rigs = [a[1] for a in actors]
        s_rig = next(a[1] for a in actors if a[0] == siren)
        g_rig = next(a[1] for a in actors if a[0] == grub)
        print("actors", [(a[0].name, a[2]) for a in actors])
        for r, x in zip(rigs, (0.05, 0.02)):
            keyed_bone(r).location = (x, 0, 0)

        # 1. New Animation > Interaction
        r = ops.new_animation('EXEC_DEFAULT', kind='TREE', set_name="Siren", idle_name="stand", frames=20, arrive=True)
        check("New Animation > Interaction", r == {'FINISHED'} and sd.shape == 'TREE'
              and [s.node_id for s in sd.stages] == ["arrive", "stand"], [s.node_id for s in sd.stages])
        names = sorted(a.name for a in A if a.name.startswith("siren_"))
        check("an idle and an arrival for every actor", len(names) == 4 and all(
            any(n.startswith(p) for n in names) for p in ("siren_stand_1_loop", "siren_arrive_1")), names)
        check("roles from the actors", len(sd.roles) == 2 and all(ro.actor for ro in sd.roles), [(ro.name, ro.race_pick) for ro in sd.roles])
        check("the pose shown is the idle's first and last frame",
              all(value(r_.animation_data.action, r_, f) == x for r_, x in zip(rigs, (0.05, 0.02)) for f in (1, 20)),
              [(keyed_bone(r_).name, value(r_.animation_data.action, r_, 1)) for r_ in rigs])
        r = ops.new_animation('EXEC_DEFAULT', kind='TREE', set_name="other", idle_name="sit")
        check("a second interaction in one file is refused", r == {'CANCELLED'} and len(sd.stages) == 2)

        # 2. Choices
        idx = lambda name: next(i for i, s in enumerate(sd.stages) if s.node_id == name)
        r = ops.choice_add('EXEC_DEFAULT', index=idx("stand"), label="Pet", way='SET', frames=12, loop_frames=16, end_frames=10)
        check("Pet: start, loop, end", r == {'FINISHED'} and [s.node_id for s in sd.stages][2:] == ["pet_start", "pet", "pet_end"],
              [s.node_id for s in sd.stages])
        ops.choice_add('EXEC_DEFAULT', index=idx("pet"), label="Give Treat", way='ONCE', frames=15, needs="treat")
        ops.choice_add('EXEC_DEFAULT', index=idx("pet"), label="Pet Harder", way='SET', frames=8, loop_frames=10, end_frames=8,
                       stop_label="Ease Off", finish=True)
        ops.choice_add('EXEC_DEFAULT', index=idx("stand"), label="Leave", way='LEAVE', move=False)
        tree = ib.pieces(sd)
        check("the tree has no problems", ia.problems(tree, sd.entry) == [], ia.problems(tree, sd.entry))
        check("the name rule holds", all(addon.clipsets.parse(a.name).set for a in A if a.name.startswith("siren_"))
              and any(a.name.startswith("siren_give_treat_1_") for a in A))
        n = len(sd.stages)
        bad = [ops.choice_add('EXEC_DEFAULT', index=idx("stand"), label="", way='ONCE'),
               ops.choice_add('EXEC_DEFAULT', index=idx("stand"), label="X", way='GOTO'),
               ops.choice_add('EXEC_DEFAULT', index=idx("pet_start"), label="X", way='ONCE'),
               ops.choice_add('EXEC_DEFAULT', index=idx("stand"), label="Y", way='ONCE', needs="two words")]
        check("choices that cannot work are refused, nothing added", all(b == {'CANCELLED'} for b in bad) and len(sd.stages) == n, bad)

        class Box:                      # the box's fields; setting one runs its update, as in Blender
            index, number, way, typed_set = 0, 1, 'SET', False
            label = set_name = ""

            def __setattr__(self, k, v):
                object.__setattr__(self, k, v)
                {"label": ib._suggest, "way": ib._way, "set_name": ib._set_typed}.get(k, lambda *_a: None)(self, bpy.context)
        for free in ("wave_1_start_x", "wave_1_loop_x"):
            A.new(free)
        box = Box()
        box.label = "Wave"
        first = (box.set_name, box.number, box.typed_set)
        box.way = 'ONCE'
        second = (box.set_name, box.number)
        box.set_name = "my_wave"
        box.label = "Wave Back"
        check("the box offers a set he has, else a new one; what he types stays",
              (first, second, box.set_name) == (("wave", 1, False), ("siren_wave", 1), "my_wave"), (first, second, box.set_name))
        for free in ("wave_1_start_x", "wave_1_loop_x"):
            A.remove(A[free])

        # 3. Poses follow until animated, then are only marked
        ops.piece_show(index=idx("pet"))
        on = [g.animation_data.action.name for g in rigs]
        check("clicking a piece puts every actor on it", all(a.startswith("siren_pet_1_loop") for a in on)
              and scene.frame_end == 16, (on, scene.frame_end))
        for f in (1, 16):
            move(s_rig, f, 0.30)
        ops.piece_show(index=idx("pet_start"))
        act = s_rig.animation_data.action
        check("an untouched move takes the new idle's pose at its end, the old idle's at its start",
              (value(act, s_rig, 1), value(act, s_rig, 12)) == (0.05, 0.30), (value(act, s_rig, 1), value(act, s_rig, 12)))
        move(s_rig, 6, 0.5)       # he animates it
        ops.piece_show(index=idx("pet"))
        for f in (1, 16):
            move(s_rig, f, 0.40)
        ops.piece_show(index=idx("stand"))
        act = next(a for a in A if a.name.startswith("siren_pet_1_start") and value(a, s_rig, 6) == 0.5)
        ib.check(scene)
        st = sd.stages[idx("pet_start")]
        check("a move he animated is marked, not changed", value(act, s_rig, 12) == 0.30 and "does not end" in st.status, st.status)
        ops.piece_match(index=idx("pet_start"))
        check("Match keys the end and leaves the middle", value(act, s_rig, 12) == 0.40 and value(act, s_rig, 6) == 0.5
              and st.status == "", (value(act, s_rig, 12), st.status))

        # 4. Play
        ops.piece_show(index=idx("stand"))
        keyed_bone(g_rig, 3).location = (0.123, 0, 0)     # posed, not keyed
        bpy.context.view_layer.update()
        before = fingerprint(scene)
        play = ib.start_play(bpy.context, idx("arrive"), timer=False)
        fps = play["fps"]
        w = play["walk"]
        ib._step(play, 0.1)
        try:
            ib.press(scene, 0, 0.1)
            check("no choices during a move", False)
        except ib.Trouble:
            check("no choices during a move", True)
        ib._step(play, 5.0)
        check("the arrival goes on to the idle, which loops", w["path"] == ["arrive", "stand"] and w["passes"] > 1, w["path"])
        shown_x = keyed_bone(s_rig).location[0]
        ib.press(scene, 0, 5.0)
        ib._step(play, 5.0 + 0.001)
        check("a choice moves on at once, eased from the pose on screen", w["path"][-1] == "pet_start"
              and abs(keyed_bone(s_rig).location[0] - shown_x) < 0.01, keyed_bone(s_rig).location[0])
        t = 5.0 + 11 / fps + 1.0
        ib._step(play, t)
        check("then the petting loop", w["path"][-1] == "pet" and abs(keyed_bone(s_rig).location[0] - 0.40) < 1e-3,
              (w["path"], round(keyed_bone(s_rig).location[0], 4)))
        edges = {e["label"]: k for k, e in enumerate(tree[idx("pet")]["edges"])}
        scene.ssf_play_needs = False
        try:
            ib.press(scene, edges["Give Treat"], t)
            check("a need that is not met cannot be clicked", False)
        except ib.Trouble as err:
            check("a need that is not met cannot be clicked", "treat" in str(err), err)
        rec = Recorder()
        ib.draw_play(rec, bpy.context)
        check("Play's box lists the choices, the greyed one with its reason",
              ("operator", "scene_forge.play_choice", "Give Treat (needs treat)") in rec.log
              and ("operator", "scene_forge.play_choice", "Stop") in rec.log, rec.log[-8:])
        scene.ssf_play_needs = True
        ib.press(scene, edges["Pet Harder"], t)
        check("Finish the loop first waits", w["path"][-1] == "pet" and w["pending"] == edges["Pet Harder"])
        ib._step(play, w["t0"] + 15 / fps + 0.01)
        check("and goes when the loop ends", w["path"][-1] == "pet_harder_start", w["path"][-1])
        after = None
        ps.stop(bpy.context)
        scene.ssf_play_needs = True
        after = fingerprint(scene)
        gap = worst_gap(before, after)
        check("Stop leaves the file as it was", close(before, after, 1e-5), gap)
        play = ib.start_play(bpy.context, idx("stand"), timer=False)
        leave = next(k for k, e in enumerate(tree[idx("stand")]["edges"]) if e["to"] == "$end")
        ib.press(scene, leave, 0.2)
        check("Leave ends it", ib._step(play, 0.3) is False)
        ps.stop(bpy.context)

        # 5. Panels draw
        for f in (ib.draw_model, ib.draw_builder):
            rec = Recorder()
            f(rec, bpy.context)
            check(f"{f.__name__} offers the graph", any("scene_forge.graph_open" in str(x) for x in rec.log))

        # 5b. The graph window's boxes
        gb = sys.modules["scene_forge.graph_bl"]
        tree_ = gb.ensure(scene)
        box = lambda: {getattr(n, "piece", n.bl_idname): n for n in tree_.nodes}
        want = {s.node_id for s in sd.stages} | {gb.BEGIN_ID, gb.END_ID}
        check("a box for every piece, the beginning and the end", set(box()) == want and gb.in_step(scene), sorted(box()))
        check("a dot for every choice", len(box()["pet"].outputs) == len(sd.stages[idx("pet")].edges))
        texts = []
        for n in tree_.nodes:
            rec = Recorder()
            if hasattr(n, "draw_buttons") and n.bl_idname == gb.PIECE_ID:
                n.draw_buttons(bpy.context, rec)
            for s in n.outputs:
                s.draw(bpy.context, rec, n, "")
            texts += [str(x) for x in rec.log]
        check("choices say Space, needs and after the loop in words", all(any(w in t for t in texts) for w in (
            "Pet  (Space)", "Give Treat  (needs treat)", "Pet Harder  (after the loop)")), texts[:12])
        check("arrows for every way", len(gb.arrows(scene)) == 1 + sum(len(s.edges) for s in sd.stages))
        box()["pet"].location = (5000, 5000)
        gb.refresh(scene)
        moved = tuple(box()["pet"].location)
        gb.refresh(scene, tidy=True)
        check("a box he moved stays until Tidy Up", moved == (5000, 5000) and tuple(box()["pet"].location) != moved, moved)
        kept = [(e.label, e.to) for e in sd.stages[idx("stand")].edges]
        n_leave = next(k for k, e in enumerate(sd.stages[idx("stand")].edges) if e.label == "Leave")
        tree_.links.new(box()["stand"].outputs[n_leave], box()["pet"].inputs[0])
        said = gb.consume(scene)
        check("pulling a choice's arrow changes where it leads", sd.stages[idx("stand")].edges[n_leave].to == "pet"
              and not len(tree_.links) and gb.in_step(scene), said)
        tree_.links.new(box()["stand"].outputs[n_leave], box()[gb.END_ID].inputs[0])
        gb.consume(scene)
        check("and back to the end", [(e.label, e.to) for e in sd.stages[idx("stand")].edges] == kept)
        tree_.links.new(box()[gb.BEGIN_ID].outputs[0], box()["stand"].inputs[0])
        gb.consume(scene)
        check("Scene Begins can lead elsewhere", sd.entry == "stand")
        tree_.links.new(box()[gb.BEGIN_ID].outputs[0], box()["arrive"].inputs[0])
        gb.consume(scene)
        extra = tree_.nodes.new(gb.PIECE_ID)
        extra.piece = "pet"
        check("a copied box is seen", not gb.in_step(scene))
        gb.refresh(scene)
        check("and taken away", len(tree_.nodes) == len(want) and gb.in_step(scene))
        from types import SimpleNamespace
        op = SimpleNamespace(report=lambda _k, t: said.append(t))
        said = []
        ops.choice_add('EXEC_DEFAULT', index=idx("stand"), label="Sniff", way='ONCE')
        check("a new choice gets its box", "siren_sniff" in box() or "sniff" in box(), sorted(box()))
        for n in tree_.nodes:
            n.select = getattr(n, "piece", "") == "arrive"
        check("the first box cannot be taken out", gb.remove(op, scene) == {'CANCELLED'}, said)
        for n in tree_.nodes:
            n.select = getattr(n, "piece", "") == "sniff"
        acts = len(bpy.data.actions)
        r = gb.remove(op, scene)
        check("taking a box out takes its choice, not its animations", r == {'FINISHED'} and "sniff" not in box()
              and [(e.label, e.to) for e in sd.stages[idx("stand")].edges] == kept and len(bpy.data.actions) == acts, said[-1:])
        for a_ in [a_ for a_ in bpy.data.actions if a_.name.startswith("siren_sniff")]:
            bpy.data.actions.remove(a_)
        ib.check(scene)
        for cls in bpy.types.Panel.__subclasses__():
            if cls.__module__.startswith("scene_forge") and hasattr(cls, "draw"):
                try:
                    if not hasattr(cls, "poll") or cls.poll(bpy.context):
                        me = type("P", (), {"layout": Recorder(), "bl_label": ""})()
                        cls.draw(me, bpy.context)
                except Exception as err:       # noqa: BLE001
                    check(f"panel {cls.__name__} draws", False, repr(err))

        # 6. Export
        sb.scene_actors(scene)
        from scene_forge import scene_bl  # noqa: F401  (registered under this name by load_addon)
        scene_bl.set_tags(sd, ["sif.word.social"])
        check("each role has its actor's race, so SIF casts the right creature",
              next(ro.race_pick for ro in sd.roles if ro.actor == next(a[2] for a in actors if a[0] == siren)) == 'QUADRUPEDA')
        scene["ssf_contact_pivot"] = True
        began = time.time()
        r = ops.export_interaction('EXEC_DEFAULT')
        print(f"NOTE export took {time.time() - began:.1f} s")
        check("written without the contact pivot, the setting back after", scene.ssf_contact_pivot
              and not any("pivot_info" in open(os.path.join(clips, f), encoding="utf-8").read() for f in os.listdir(clips))
              and not any(ro.use_offset for ro in sd.roles))
        scene["ssf_contact_pivot"] = False
        files = sorted(f for f in os.listdir(clips) if f.endswith(".gltf"))
        log = bpy.data.texts["Scene Forge sets"].as_string() if "Scene Forge sets" in bpy.data.texts else ""
        check("every piece written for every actor", r == {'FINISHED'} and len(files) == 2 * len(sd.stages), (len(files), log[-900:]))
        data = json.load(open(pack, encoding="utf-8"))
        out = data["scenes"][0] if data["scenes"] else {}
        check("one scene in the pack, OSF would take it", len(data["scenes"]) == 1 and sp.check_scene(out) == []
              and len(out["nodes"]) == len(sd.stages), out.get("id"))
        if out:
            by = {x["id"]: x for x in out["nodes"]}
            refs = [sp.clip_path(c) for x in out["nodes"] for c in sp.part_clips(x)]
            check("every clip it lists is on disk", all(os.path.isfile(sp.clip_file(pack, c)) for c in refs), refs[:2])
            check("needs and finish kept", {"sif.choice.pet.give_treat.needs.treat", "sif.choice.pet.pet_harder.finish_loop"}
                  <= set(out["tags"]), out["tags"])
            check("idles wait, moves do not", by["stand"]["loops"] == 0 and "loops" not in by["pet_start"])
            joints = {}
            for x in out["nodes"]:
                for k, c in enumerate(sp.part_clips(x)):
                    g = json.load(open(sp.clip_file(pack, sp.clip_path(c)), encoding="utf-8"))
                    joints.setdefault(k, set()).add(tuple(nd.get("name") for nd in g["nodes"]))
            check("an actor has the same joints in every clip, so the game can blend", all(len(v) == 1 for v in joints.values()),
                  {k: len(v) for k, v in joints.items()})

        # 7. Save, reopen, load back from the pack: the same scene
        blend = os.path.join(tmp, "again.blend")
        bpy.ops.wm.save_as_mainfile(filepath=blend)
        bpy.ops.wm.open_mainfile(filepath=blend)
        scene = bpy.context.scene
        sd = scene.ssf_scene
        check("the tree is in the .blend", sd.shape == 'TREE' and len(sd.stages) == len(out.get("nodes", [])))
        text = open(pack, encoding="utf-8").read()
        got, _notes, problems = scene_bl.gather(bpy.context)
        check("written again it is unchanged", not problems and sp.replace_scene_text(text, got)[1] == "unchanged", problems)
        scene_bl.fill_scene(sd, out)
        got, _notes, problems = scene_bl.gather(bpy.context)
        check("loaded from the pack and written, unchanged", not problems and got == out, problems)
        check("loaded pieces still find their animations", all(ib.cast_of(scene, s) for s in sd.stages))
        k = next(i for i, s in enumerate(sd.stages) if s.node_id == "stand")
        pet = next(i for i, e in enumerate(sd.stages[k].edges) if e.label == "Pet")
        acts = len(bpy.data.actions)
        bpy.ops.scene_forge.choice_edit('EXEC_DEFAULT', index=k, edge=pet, label="Pet", remove=True)
        check("taking Pet out takes what only it led to; animations stay", [s.node_id for s in sd.stages] == ["arrive", "stand"]
              and len(bpy.data.actions) == acts, [s.node_id for s in sd.stages])

        # 8. The hand-made pack: every node scene, his lay down included
        if os.path.isfile(FFA):
            copy_dir = os.path.join(tmp, "ffa", "OSF", "FFA")
            os.makedirs(copy_dir)
            copy = os.path.join(copy_dir, "ffa.osf.json")
            shutil.copy(FFA, copy)
            text, data = sp.load_pack(copy)
            wrong = []
            sd.pack_path = copy
            count = 0
            for s in data["scenes"]:
                if "nodes" not in s:
                    continue
                count += 1
                scene_bl.fill_scene(sd, s)
                got, _notes, problems = scene_bl.gather(bpy.context)
                if problems or sp.replace_scene_text(text, got)[1] != "unchanged":
                    wrong.append((s["id"], sd.shape, problems[:2]))
            check(f"{count} node scenes of the real pack opened and written back unchanged", count and not wrong, wrong[:6])
    except Exception:
        traceback.print_exc()
        results.append(False)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"RESULT {sum(results)}/{len(results)}")


if __name__ == "__main__":
    main()
