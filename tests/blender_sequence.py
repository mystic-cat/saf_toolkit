"""Headless Blender 3.6 test: saved sequences (2.5.69), a set's Start, Loop and End kept for every .blend.

Run on COPIES of his files, with a scratch LOCALAPPDATA:
    blender.exe -b --factory-startup <copy with an animated set> --python tests/blender_sequence.py
        -- <copy to use it in> <Set name there>
Nothing is written but the library, which is put in a new temp folder.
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
    sys.stdout.flush()


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "scene_forge", os.path.join(REPO, "__init__.py"), submodule_search_locations=[REPO])
    module = importlib.util.module_from_spec(spec)
    sys.modules["scene_forge"] = module
    spec.loader.exec_module(module)
    return module


def seen(addon, rig, frames):
    """{frame: {game bone: matrix in the rig}} as the viewport shows it."""
    out = {}
    with addon.ikrig.quiet():
        for f in frames:
            bpy.context.scene.frame_set(f)
            bpy.context.view_layer.update()
            out[f] = {b.name: rig.pose.bones[b.name].matrix.copy() for b in rig.data.bones
                      if not addon.ikrig.is_control(b.name) and not addon.utils.is_game_driven(b)}
    return out


def far(a, b):
    """Largest joint distance in mm over the frames both hold."""
    return max((a[f][n].translation - b[f][n].translation).length * 1000 for f in a for n in a[f] if n in b[f])


def main():
    if "emp" not in os.environ.get("LOCALAPPDATA", ""):
        print("SKIP: LOCALAPPDATA must point at a scratch folder")
        return
    other, key = sys.argv[sys.argv.index("--") + 1:][:2]
    addon = load_addon()
    addon.register()
    addon.ik_bl.upgrade_all(bpy.context)
    sb, sq, gp, cs = addon.sets_bl, addon.sequence_bl, addon.gamepose_bl, addon.clipsets
    lib = tempfile.mkdtemp(prefix="ssf_seq_")
    addon.poselib_bl.library_folder = lambda: lib
    new = bpy.ops.scene_forge.new_animation
    ctx = bpy.context
    try:
        scene = ctx.scene
        skey, snum, _p = sb.current_set(scene)
        plan = sq.to_save(scene)
        print("SOURCE", skey, snum, [(x[2].name, x[3]) for x in plan])
        before_acts = {a.name: gp._print_of(a) for a in bpy.data.actions}
        on = {x[1].name: sb._action(x[1]).name for x in plan if sb._action(x[1])}
        frame = scene.frame_current
        r = bpy.ops.scene_forge.sequence_save(name="Test Feed")
        check("saved", r == {'FINISHED'} and len(sq.listed()) == 1, os.listdir(lib))
        check("saving changes nothing in the file", {a.name: gp._print_of(a) for a in bpy.data.actions} == before_acts
              and {x[1].name: sb._action(x[1]).name for x in plan if sb._action(x[1])} == on and scene.frame_current == frame)
        check("the same name again is refused without Replace", bpy.ops.scene_forge.sequence_save(name="Test Feed") == {'CANCELLED'})
        path, head = sq.listed()[0]
        print("HEAD", sq.words(head), "cues", {p: len(c) for p, c in head["cues"].items()})
        linked = {(who["actor"], part) for who in head["actors"] for part in who["parts"]
                  if any(l.startswith(sq.NAMES[part] + ":") for l in head["links"])}
        print("LINKS", head["links"])
        want = {}
        for top, rig, act, part, actor, _v in plan:
            sb.show_part(ctx, part)
            rig.animation_data.action = act
            frames = addon.ikrig.keyed_frames(act)
            mids = sorted({(a + b) // 2 for a, b in zip(frames, frames[1:])} - set(frames))
            want[(actor, part)] = (seen(addon, rig, frames), seen(addon, rig, mids[:12]) if mids else None)

        def compare(label, tolerance, mid_tol):
            got = {(a, p): (rig, act) for _t, rig, act, p, a, _v in sb.set_actions(bpy.context.scene, *sb.current_set(bpy.context.scene)[:2])[0]}
            for (actor, part), (keys, mids) in want.items():
                if (actor, part) not in got or gp.stub_frames(got[(actor, part)][1]):
                    continue
                rig, act = got[(actor, part)]
                sb.show_part(bpy.context, part)
                tol = 10.0 if (actor, part) in linked else tolerance     # a Bone Track link does not come along
                d = far(keys, seen(addon, rig, list(keys)))
                m = far(mids, seen(addon, rig, list(mids))) if mids else 0.0
                check(f"{label}: {actor} {part or 'whole'} looks the same", d < tol and m < max(mid_tol, tol),
                      f"{d:.3f} mm on keyed frames, {m:.3f} mm between")

        # 1. In the same file, as a new set
        r = new('EXEC_DEFAULT', kind='SAVED', saved=path, set_name="seq_again", number=1)
        check("used in the same file as a new set", r == {'FINISHED'} and sb.current_set(scene)[:2] == ("seq_again", 1),
              [a.name for a in bpy.data.actions if a.name.startswith("seq_again")])
        check("the saved set itself is not changed", all(gp._print_of(bpy.data.actions[n]) == v for n, v in before_acts.items()
                                                         if not gp.stub_frames(bpy.data.actions[n])))
        compare("same file", 0.05, 0.05)
        part = next(p for p in ("loop", "start", "end", "") if p in sq.parts_of(head))
        if head["cues"].get(part):
            sb.show_part(ctx, part)
            shown = [[m.name, m.frame] for m in scene.timeline_markers if addon.cues.cue_id(m.name)]
            check("its cues are on the timeline", sorted(shown) == sorted(head["cues"][part]), shown)
        check("the same set twice is refused", new('EXEC_DEFAULT', kind='SAVED', saved=path, set_name="seq_again", number=1) == {'CANCELLED'})
        act = next(a for a in bpy.data.actions if a.name.startswith("seq_again_1"))
        stamp = os.path.getmtime(sq.blend_of(path))
        act.fcurves[0].keyframe_points[0].co[1] += 0.5
        new('EXEC_DEFAULT', kind='SAVED', saved=path, set_name="seq_again", number=2)
        twin = bpy.data.actions[act.name.replace("seq_again_1", "seq_again_2")]
        check("tweaking a copy does not change what is saved", os.path.getmtime(sq.blend_of(path)) == stamp
              and abs(twin.fcurves[0].keyframe_points[0].co[1] - act.fcurves[0].keyframe_points[0].co[1]) > 0.4)

        # 2. In another file
        bpy.ops.wm.open_mainfile(filepath=other)
        addon.ik_bl.upgrade_all(bpy.context)
        ctx, scene = bpy.context, bpy.context.scene
        n = gp.free_number(scene, key)
        r = new('EXEC_DEFAULT', kind='SAVED', saved=path, set_name=key, number=n)
        stem = f"{key}_{n}_"
        made = sorted(a.name for a in bpy.data.actions if a.name.startswith(stem))
        check("used in another file", r == {'FINISHED'} and made, made)
        check("no leftovers: no temp animation, no library", not [a.name for a in bpy.data.actions if a.name.startswith("SSF_TMP")]
              and not list(bpy.data.libraries))
        actors = sb.scene_actors(scene)
        if any(p for p in sq.parts_of(head)):
            check("every actor has all three parts", len(made) == 3 * len(actors), (len(made), len(actors)))
        compare("other file", 5.0, 15.0)   # exact with the same handles; a grub without Shrink is near

        # 3. Only the Loop, into a set with empty parts
        if "loop" in sq.parts_of(head):
            new('EXEC_DEFAULT', kind='SET', set_name="seq_mix", number=1)
            r = new('EXEC_DEFAULT', kind='SAVED', saved=path, set_name="seq_mix", number=1, use_start=False, use_end=False)
            got = {x[2].name: gp.stub_frames(x[2]) for x in sb.set_actions(scene, "seq_mix", 1)[0]}
            check("a saved Loop fills the empty Loop and leaves Start and End empty", r == {'FINISHED'}
                  and any("_loop" in n and not f for n, f in got.items())
                  and all(f for n, f in got.items() if "_loop" not in n), got)
            sb.show_part(ctx, "end")
            check("the empty End then starts where the saved Loop ends", bool(sb.CARRIED), sb.CARRIED)

        # 4. IK taken off: the body's own keys
        her = next(a for a in sb.scene_actors(scene) if a[2] in ("f", "m"))
        scene.ssf_export_target = her[0].name
        ctx.view_layer.objects.active = her[1]
        if addon.ikrig.has_controls(her[1]) and any(a["actor"] == her[2] for a in head["actors"]):
            addon.ikrig.remove_controls(ctx, her[1])
            r = new('EXEC_DEFAULT', kind='SAVED', saved=path, set_name="seq_noik", number=1, target_only=True)
            check("used on a body without IK", r == {'FINISHED'})
            compare("no IK", 0.5, 15.0)

        # 5. The boxes draw
        sys.path.insert(0, os.path.join(REPO, "tests"))
        from ui_recorder import Recorder
        rec = Recorder()
        sq.draw_library(rec, ctx)
        check("the Poses window lists it", ("operator", "scene_forge.new_animation", "Test Feed") in rec.log, rec.log)
        r = bpy.ops.scene_forge.sequence_delete(path=path)
        check("delete removes both files", r == {'FINISHED'} and not os.listdir(lib), os.listdir(lib))
        check("nothing saved: refused", new('EXEC_DEFAULT', kind='SAVED', set_name="seq_x", number=1) == {'CANCELLED'})
    finally:
        shutil.rmtree(lib, ignore_errors=True)


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)
print(f"SEQUENCE {'PASS' if results and all(results) else 'FAIL'}: {results.count(True)} passed, {results.count(False)} failed")
sys.stdout.flush()
os._exit(0 if results and all(results) else 1)
