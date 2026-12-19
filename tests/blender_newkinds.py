"""Headless Blender 3.6 test for New Animation's kinds (2.5.67): Start Loop End, Stages, One clip,
Emote, Add a part; every actor's animations made and named at once, and a part nobody has touched
starting where the part before it ends.

Run with LOCALAPPDATA pointing at a scratch folder. An optional .blend after -- is opened first (a
COPY of a real file with two actors); without one a human and a Maggot are imported.
"""
import importlib.util
import os
import shutil
import sys
import tempfile
import traceback

import bpy

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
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


def bring(scene, race, sub, pick=None):
    scene.ssf_selected_race = race
    if sub:
        scene.ssf_selected_subfolder = sub
    if pick:
        scene.ssf_selected_model = pick
    before = set(bpy.data.objects)
    bpy.ops.scene_forge.import_model()
    return [o for o in bpy.data.objects if o not in before and o.parent is None][0]


def bone_of(rig):
    """A bone the game does not drive and no control drives, so a key on it shows."""
    return next(pb for pb in rig.pose.bones if pb.name in ("C_Head", "C_Hips", "C_Spine")) if any(
        pb.name in ("C_Head", "C_Hips", "C_Spine") for pb in rig.pose.bones) else rig.pose.bones[1]


def move(rig, frame, x):
    pb = bone_of(rig)
    pb.location = (x, 0, 0)
    pb.keyframe_insert("location", frame=frame, group=pb.name)


def where(rig):
    return round(bone_of(rig).location[0], 4)


def main():
    if "emp" not in os.environ.get("LOCALAPPDATA", "") and "scratch" not in os.environ.get("LOCALAPPDATA", ""):
        print("SKIP: LOCALAPPDATA must point at a scratch folder")
        return
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    addon = load_addon()
    addon.register()
    sys.path.insert(0, os.path.join(REPO, "tests"))
    from ui_recorder import Recorder
    sb, gp, cs = addon.sets_bl, addon.gamepose_bl, addon.clipsets
    new, show = bpy.ops.scene_forge.new_animation, bpy.ops.scene_forge.show_part
    tmp = tempfile.mkdtemp(prefix="ssf_kinds_")
    try:
        if args:
            bpy.ops.wm.open_mainfile(filepath=args[0])
            scene = bpy.context.scene
            actors = sb.scene_actors(scene)
            her = next(a[0] for a in actors if a[2] == "f")
        else:
            for obj in list(bpy.data.objects):
                bpy.data.objects.remove(obj, do_unlink=True)
            scene = bpy.context.scene
            her = bring(scene, "Human", "Female", "SFF Body.gltf")
            bring(scene, "LarvaA", None, "Maggot.gltf")
        clips = os.path.join(tmp, "clips")
        os.makedirs(clips)
        scene.ssf_export_target = her.name
        # A copy of a real file still points at the real pack and clip folder: never write there.
        scene.ssf_custom_export_path = clips
        scene.ssf_source_folder = tmp
        sb.pack_of = lambda _scene: ""
        where_to = addon.utils.resolve_export_dir(scene)[0]
        if os.path.normcase(os.path.normpath(where_to)) != os.path.normcase(os.path.normpath(clips)):
            raise RuntimeError(f"clips would go to {where_to}; stopped")
        actors = sb.scene_actors(scene)
        rigs = [a[1] for a in actors]
        hers, grub = rigs[0], rigs[1]
        x = actors[1][2]
        print("actors", [(a[0].name, a[2], a[3]) for a in actors])

        # 1. Start, Loop, End
        r = new('EXEC_DEFAULT', kind='SET', set_name="kind_mate", number=2, start_frames=20, loop_frames=30, end_frames=40)
        want = [f"kind_mate_2_{p}{a}" for p in ("start", "loop", "end") for a in ("", "_" + x)]
        check("six animations, named", r == {'FINISHED'} and all(n in bpy.data.actions for n in want),
              [n for n in want if n not in bpy.data.actions])
        check("both actors on Start, its length on the timeline",
              [g.animation_data.action.name for g in rigs] == want[:2] and scene.frame_end == 20, scene.frame_end)
        check("Set, Number and Part filled", (scene.ssf_set_name, scene.ssf_set_number, scene.ssf_set_part)
              == ("kind_mate", 2, 'START'))
        check("the plan has no problem", not sb.set_actions(scene, "kind_mate", 2)[1], sb.set_actions(scene, "kind_mate", 2)[1])
        check("export with nothing animated is refused", bpy.ops.scene_forge.save_export_set() == {'CANCELLED'})

        # 2. a part starts where the one before ended, until it is touched
        show(part='loop')
        check("Loop before Start is animated: nothing carried, its own length", not sb.CARRIED and scene.frame_end == 30,
              (list(sb.CARRIED), scene.frame_end))
        show(part='start')
        move(hers, 20, 0.11)
        move(grub, 20, 0.07)
        show(part='loop')
        check("Loop starts where Start ended, both actors", (where(hers), where(grub)) == (0.11, 0.07)
              and scene.frame_current == 1, (where(hers), where(grub), list(sb.CARRIED)))
        show(part='start')
        move(hers, 20, 0.22)
        show(part='loop')
        check("Start changed, Loop not touched yet: it follows", where(hers) == 0.22, where(hers))
        move(hers, 1, 0.5)
        move(hers, 30, 0.6)
        show(part='start')
        show(part='loop')
        check("a Loop he has animated is never changed", where(hers) == 0.5 and not sb.CARRIED, where(hers))
        show(part='end')
        check("End starts where Loop ended", where(hers) == 0.6, where(hers))
        n_end = sorted({k.co[0] for fc in hers.animation_data.action.fcurves for k in fc.keyframe_points})
        check("End still has one keyed frame", n_end == [1.0], n_end)
        r = bpy.ops.scene_forge.save_export_set()
        made = sorted(os.listdir(clips))
        check("export writes Start and Loop for both and leaves End out", r == {'FINISHED'} and len(made) == 4
              and not any("_end" in f for f in made), made)

        # 3. the box
        box = Recorder()
        op = type("Op", (), {})()
        for k, v in dict(kind='SET', set_name="kind_mate", number=3, part='LOOP', stages=3, start_frames=2, loop_frames=2,
                         end_frames=2, frames=2, name="", start='CURRENT', capture='NONE', target_only=False).items():
            setattr(op, k, v)
        op.layout = box
        cls = gp.SSF_OT_NewAnimation
        for m in ("plan", "_rows", "_name_for", "_others"):
            setattr(op, m, getattr(cls, m).__get__(op))
        cls.draw(op, bpy.context)
        labels = [e[1] for e in box.log if e[0] == "label"]
        check("the box lists all six names before he clicks OK",
              all(f"kind_mate_3_{p}{a}" in labels for p in ("start", "loop", "end") for a in ("", "_" + x)), labels)

        rec = Recorder()
        sb.draw_buttons(rec, bpy.context)
        check("export buttons draw", any(e[0] == "operator" and e[1] == "scene_forge.save_export_set" for e in rec.log))
        both = grub.animation_data.action
        grub.animation_data.action = hers.animation_data.action
        box.log.clear()
        cls.draw(op, bpy.context)
        check("the box warns when an actor wears the other's animation", any("another actor's animation" in str(e)
              for e in box.log), box.log[-4:])
        grub.animation_data.action = both

        # 4. the next free number
        check("the next number counts animations and clips", gp.free_number(scene, "kind_mate") == 3)
        check("a typed number or part is stripped from the Set name", gp._set_key("kind_mate_2_start") == "kind_mate")
        check("the same set twice is refused", new('EXEC_DEFAULT', kind='SET', set_name="kind_mate", number=2) == {'CANCELLED'})
        check("no set name is refused", new('EXEC_DEFAULT', kind='SET', set_name="  ") == {'CANCELLED'})

        # 5. stages
        r = new('EXEC_DEFAULT', kind='STAGES', set_name="kind_undress", number=1, stages=3, frames=15)
        check("three stages for both actors", r == {'FINISHED'} and all(
            f"kind_undress_{n}{a}" in bpy.data.actions for n in (1, 2, 3) for a in ("", "_" + x)))
        check("the stage buttons know them", sb.shown_stages(scene) == (1, 3, 1), sb.shown_stages(scene))
        rec = Recorder()
        sb.draw_parts(rec, bpy.context)
        check("stage buttons drawn", sum(1 for e in rec.log if e[0] == "operator" and e[1] == "scene_forge.show_part") == 3)
        move(hers, 15, 0.31)
        show(stage=2)
        check("stage 2 starts where stage 1 ended", where(hers) == 0.31 and sb.shown_stages(scene)[2] == 2, where(hers))
        move(hers, 15, 0.41)
        r = new('EXEC_DEFAULT', kind='PART', set_name="kind_undress", part='STAGE', frames=12)
        check("Add a part, next stage: stage 4", r == {'FINISHED'} and sb.shown_stages(scene) == (1, 4, 4), sb.shown_stages(scene))
        rec = Recorder()
        sb.draw_buttons(rec, bpy.context)
        check("the all-stages export button shows on a stage", any(e[1] == "scene_forge.export_stages" for e in rec.log if e[0] == "operator"))
        r = bpy.ops.scene_forge.export_stages()
        made = sorted(f for f in os.listdir(clips) if "undress" in f)
        check("export all stages: the two animated ones", len(made) == 4, made)

        # 6. add a part, one clip, emote
        new('EXEC_DEFAULT', kind='OWN', name="kind_solo_1_start", frames=10)
        move(hers, 10, 0.15)
        r = new('EXEC_DEFAULT', kind='PART', set_name="kind_solo", number=1, part='LOOP', frames=25)
        check("Add a Loop: made for both, from where Start ended", r == {'FINISHED'} and where(hers) == 0.15
              and hers.animation_data.action.name == "kind_solo_1_loop" and scene.frame_end == 25,
              (where(hers), hers.animation_data.action.name, scene.frame_end))
        check("a part for a set that is not there is refused",
              new('EXEC_DEFAULT', kind='PART', set_name="nothing_here", number=1, part='LOOP') == {'CANCELLED'})
        r = new('EXEC_DEFAULT', kind='ONE', set_name="kind_one", number=1, frames=33)
        check("one clip: one animation each", r == {'FINISHED'} and "kind_one_1" in bpy.data.actions
              and f"kind_one_1_{x}" in bpy.data.actions and scene.ssf_set_part == 'WHOLE' and scene.frame_end == 33)
        was = grub.animation_data.action
        r = new('EXEC_DEFAULT', kind='EMOTE', set_name="kind_invite", number=1, frames=50)
        check("an emote is the Target's alone", r == {'FINISHED'} and hers.animation_data.action.name == "kind_invite_1"
              and grub.animation_data.action is was)

        # 7. save and reopen
        path = os.path.join(tmp, "k.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        acts = bpy.data.actions
        check("after reopening every part is there, and an untouched one still counts as untouched",
              all(n in acts for n in want) and gp.untouched(acts["kind_undress_3"]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)
failed = results.count(False)
print(f"NEWKINDS {'PASS' if failed == 0 and results else 'FAIL'}: {len(results) - failed} passed, {failed} failed")
sys.stdout.flush()
os._exit(1 if failed else 0)
