"""Headless Blender 3.6 test: one .blend, a set of animations per size of the young (2.5.61).

His words (12-18): "I would have a button for working on the 'newborn' set, that would load the
right action, set the scale, etc."

Run on a copy of one of his files (never the file itself), LOCALAPPDATA at a scratch folder:
    blender.exe -b --factory-startup <copy> --python tests/blender_sizesets.py
Made for heatleech_womb_carry.blend (whole scene, her animation also on the leech's rig) and
heatleech_nurse_1.blend (Start, Loop, End, cues on the Loop, Bone Track links)."""
import hashlib
import importlib.util
import json
import os
import sys
import traceback

import bpy

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tests"))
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


def keys(act):
    return [(fc.data_path, fc.array_index, tuple(tuple(k.co) for k in fc.keyframe_points)) for fc in act.fcurves]


def digest(folder, word):
    return {f: hashlib.md5(open(os.path.join(folder, f), "rb").read()).hexdigest()
            for f in sorted(os.listdir(folder)) if f.endswith(".gltf") and word in f}


def main():
    scratch = os.environ.get("LOCALAPPDATA", "")
    if ("temp" not in scratch.lower() and "scratch" not in scratch.lower()) or not bpy.data.filepath \
            or "animation" in os.path.dirname(bpy.data.filepath).lower():
        print("SKIP: a copy of his file, LOCALAPPDATA at a scratch folder\nRESULT 0/0 passed")
        sys.stdout.flush()
        os._exit(0)
    addon = load_addon()
    addon.register()
    from ui_recorder import Recorder
    ctx, scene = bpy.context, bpy.context.scene
    ops, sz, cs = bpy.ops.scene_forge, addon.sizesets_bl, addon.clipsets
    top = bpy.data.objects["Heatleech"]
    rig, her = bpy.data.objects["Heatleech Rig"], bpy.data.objects["HumanFemale VCO"]
    addon.track_bl.sync(scene)
    work = os.path.join(scratch, "sizesets_" + os.path.basename(bpy.data.filepath)[:-6])
    out = os.path.join(work, "clips")
    os.makedirs(out, exist_ok=True)
    for f in os.listdir(out):
        os.remove(os.path.join(out, f))
    scene.ssf_custom_export_path = out
    scene.ssf_source_folder = work
    base, stage, number = sz.current(scene)
    check("his set has no size yet", stage == "" and base.startswith("heatleech"), (base, number))
    parts = {cs.parse(a.name).part for a in bpy.data.actions if cs.parse(a.name).set == base}
    before = {a.name: keys(a) for a in bpy.data.actions}

    def on():
        return {o.name: o.animation_data.action.name for o in (rig, her)}

    def state_ok(st, size):
        names = on()
        want = cs.join_stage(base, st)
        return (all(cs.parse(n).set == want for n in names.values()) and cs.parse(names[rig.name]).actor == "x"
                and cs.parse(names[her.name]).actor != "x" and all(abs(v - size) < 1e-6 for v in top.scale)
                and scene.ssf_set_name == want and scene.ssf_set_number == number)

    r = ops.size_set('EXEC_DEFAULT', stage='newborn', how='USE')
    check("Newborn, Use these: both actors on it, size 0.50, the Set fields follow", r == {'FINISHED'}
          and state_ok("newborn", 0.5), (on(), tuple(top.scale)))
    renamed = {a.name: keys(a) for a in bpy.data.actions if cs.split_stage(cs.parse(a.name).set)[1] == "newborn"}
    check("renamed, not copied, no key changed", sorted(map(str, renamed.values())) == sorted(
        str(v) for n, v in before.items() if cs.parse(n).set == base)
        and not any(cs.parse(a.name).set == base for a in bpy.data.actions))
    newborn = dict(renamed)
    links_on = [c.influence for _r, _p, c in addon.track_bl.links(scene)]
    r = ops.save_export_set()
    first = digest(out, "newborn")
    check("the Newborn set exports", r == {'FINISHED'} and len(first) == len(newborn), sorted(first))
    cues_before = {}
    for p in ("loop",):
        if p in parts:
            ops.show_part(part=p)
            cues_before[p] = sorted((m.name, m.frame) for m in scene.timeline_markers)

    ops.ik_grab_hips()     # he is posing when he clicks: Pose mode
    r = ops.size_set('EXEC_DEFAULT', stage='juvenile', how='COPY')
    check("Juvenile, made as a copy: both actors on it, size 0.67", r == {'FINISHED'} and state_ok("juvenile", 0.67),
          (on(), tuple(top.scale)))
    juv = {a.name: a for a in bpy.data.actions if cs.parse(a.name).set == base + "_juvenile"}
    check("every animation copied, same keys, shield on", len(juv) == len(newborn) and all(
        a.use_fake_user and keys(a) == newborn[n.replace("juvenile", "newborn")] for n, a in juv.items()), sorted(juv))
    if "loop" in parts:
        check("the part shown is kept (Loop)", addon.sets_bl.shown_part(scene) == "loop")
        check("the copy has the cue markers", sorted((m.name, m.frame) for m in scene.timeline_markers)
              == cues_before["loop"] and cues_before["loop"], cues_before)
        if links_on:
            check("the Newborn's links are off here", not any(c.influence for _r, _p, c in addon.track_bl.links(scene)))
    ctx.view_layer.update()
    head = rig.matrix_world @ rig.pose.bones["C_innerBeakTop"].head
    check("the IK follows the size (no broken pose)", all(abs(v) < 10 for v in head), tuple(head))

    # a change on the Juvenile stays off the Newborn
    act = rig.animation_data.action
    pb = rig.pose.bones["C_innerBeakTop"]
    pb.scale = (1.1, 1.1, 1.1)
    pb.keyframe_insert("scale", frame=1)
    check("keying the Juvenile leaves the Newborn's keys", all(keys(bpy.data.actions[n]) == k for n, k in newborn.items()),
          act.name)

    # export the Newborn set while the view is at the Juvenile's size, names typed by hand
    scene.ssf_set_name = base + "_newborn"
    r = ops.save_export_set()
    check("Newborn exported with the Juvenile shown: the same clips as before", r == {'FINISHED'}
          and digest(out, "newborn") == first)
    check("... and the view's size is back", abs(top.scale[0] - 0.67) < 1e-6 and abs(top["ssf_size"] - 0.67) < 1e-6)

    panel = type("P", (), {})()

    def drawn():
        panel.layout = Recorder()
        addon.ui.SSF_PT_Panel.draw(panel, ctx)
        return panel.layout.log

    check("the panel says the rigs are not on the named size", any(
        e[0] == "label" and "click Newborn" in e[1] for e in drawn()))
    r = ops.size_set('EXEC_DEFAULT', stage='newborn')
    check("Newborn button: back on it, 0.50, nothing made", state_ok("newborn", 0.5)
          and len(bpy.data.actions) == len(before) + len(juv), on())
    log = drawn()
    check("the four buttons draw, no warning", [e[2] for e in log if e[0] == "operator" and e[1].endswith("size_set")]
          == ["Newborn 0.50", "Juvenile 0.67", "Adolescent 0.83", "Adult 1.00"]
          and not any(e[0] == "label" and ": click " in e[1] for e in log))
    if links_on:
        check("the Newborn's links are as they were", [c.influence for _r, _p, c in addon.track_bl.links(scene)]
              == links_on or "loop" in parts)
    r = ops.size_set('EXEC_DEFAULT', stage='juvenile')
    r = ops.save_export_set()
    check("the Juvenile set exports under its own names", r == {'FINISHED'}
          and len(digest(out, "juvenile")) == len(newborn), sorted(digest(out, "juvenile")))

    path = bpy.data.filepath
    bpy.ops.wm.open_mainfile(filepath=path)
    check("saved and reopened: both sets are there", sz.stages_made(bpy.context.scene, base, number)
          == {"newborn", "juvenile"})

    scene = bpy.context.scene
    n_actions = len(bpy.data.actions)
    scene.ssf_set_name = "no_such_set"
    r = ops.size_set('EXEC_DEFAULT', stage='adult', how='COPY')
    check("a set with no animations: refused, nothing made", r == {'CANCELLED'} and len(bpy.data.actions) == n_actions)


try:
    main()
except Exception:
    traceback.print_exc()
    check("no exception", False)
print(f"RESULT {sum(results)}/{len(results)} passed")
sys.stdout.flush()
os._exit(0 if results and all(results) else 1)
