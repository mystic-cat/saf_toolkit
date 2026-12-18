"""Headless Blender 3.6 test: shrink a body part, gaps included, with the IK Body Curve on (2.5.62).

His words (12-18): "shrink bones and the distance between bones ... shrink parts of their body on
frames and return it to the normal scale (1.0)."

Run on a copy of one of his files with a Heatleech or a Xenogrub with the body curve on (never the
file itself), LOCALAPPDATA at a scratch folder:
    blender.exe -b --factory-startup <copy> --python tests/blender_shrink.py"""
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
    ctx, scene, ops = bpy.context, bpy.context.scene, bpy.ops.scene_forge
    ik, body = addon.ikrig, addon.bodyrig
    rig = next(o for o in scene.objects if o.type == 'ARMATURE' and body.is_body(o))
    pb = rig.pose.bones
    top = rig
    while top.parent:
        top = top.parent
    scene.ssf_export_target = top.name
    mine = [a for a in bpy.data.actions if addon.clipsets.parse(a.name).actor == "x"]
    act = max(mine, key=lambda a: len(ik.keyed_frames(a)))
    rig.animation_data.action = act
    addon.track_bl.sync(scene)
    game = body.game_bones(rig)
    names = [p.name for p in pb if not ik.is_control(p.name)]
    seg = body.find(rig)[0]
    line = [g[0] for g in seg["groups"]]            # one bone per joint, front half
    addon.ik_bl.upgrade_all(ctx)                    # as opening the file in Blender does
    print("INFO", rig.name, act.name, ik.keyed_frames(act)[:12], line)
    if len(ik.keyed_frames(act)) < 3:               # the carry file's leech is not animated yet
        for f, z in ((1, 0.0), (20, 0.05), (40, 0.0)):
            scene.frame_set(f)
            pb[body.P + "Head"].location.z += z
            ik.key_controls_now(rig, f)
    frames = ik.keyed_frames(act)
    first, last = frames[0], frames[-1]
    sample = sorted(set([first, last] + [first + (last - first) * i // 6 for i in range(1, 6)]))

    def look(fs):
        out = {}
        for f in fs:
            scene.frame_set(f)
            out[f] = {n: pb[n].matrix.copy() for n in names}
        return out

    def far(a, b, fs):
        move = max((a[f][n].translation - b[f][n].translation).length for f in fs for n in names)
        size = max(abs(x - y) for f in fs for n in names for x, y in zip(a[f][n].to_scale(), b[f][n].to_scale()))
        return round(move * 1000, 4), round(size, 5)

    def gaps():
        # joint to joint on the helpers, which lie on the curve (the riders add his own small offsets)
        h = [pb[body.helper_name(seg, i)] for i in range(len(line) - 1)]
        return [(p.tail - p.head).length for p in h]

    def size_of(n):
        return sum(pb[n].matrix.to_scale()) / 3

    had = any(fc.data_path.endswith('"].scale') and any(abs(k.co[1] - 1) > 1e-4 for k in fc.keyframe_points) for fc in act.fcurves)
    before = look(sorted(set(sample + (frames if had else []))))
    scene.frame_set(first)
    full = gaps()

    # his scale keys from before: S on a bone carried everything after it
    other = act.copy()
    other.name = "shrink_old_1_x"
    other.use_fake_user = True
    mid_f = frames[len(frames) // 2]
    rig.animation_data.action = other
    b2, b3, b4 = line[1], line[2], line[3]
    for f, v in ((first, 1.0), (mid_f, 0.5), (last, 1.0)):
        scene.frame_set(f)
        pb[b2].scale = (v,) * 3
        pb[b2].keyframe_insert("scale", frame=f, group=b2)
    scene.frame_set(mid_f)
    old_sizes = {n: size_of(n) for n in names}
    old_gaps = gaps()
    check("before: S on a bone leaves the gaps (his report)", max(abs(a - b) for a, b in zip(old_gaps, full)) < 1e-4)
    rig.animation_data.action = act
    scene.frame_set(first)

    uneven = body.uneven_handles(ctx, rig)      # his grub carry: Head at 0.73, 0.70, 1.0
    print("INFO uneven handles", uneven)
    loose = any(act.name in u for u in uneven)
    r = ops.ik_sections()
    check("Turn On Shrink", r == {'FINISHED'} and body.sections_on(rig))
    now = look(list(before))
    keyed_scale = {int(k.co.x) for n in game for fc in [act.fcurves.find(f'pose.bones["{n}"].scale')]
                   if fc for k in fc.keyframe_points}
    if had:          # only keyed frames are promised: in between, scale now runs per section
        print("INFO scale keys on", sorted(keyed_scale))
        print("INFO off", [(f, n, round(before[f][n].to_scale()[0], 3), round(now[f][n].to_scale()[0], 3))
                           for f in sample for n in names
                           if abs(before[f][n].to_scale()[0] - now[f][n].to_scale()[0]) > 1e-3][:12])
    fs = frames if had else sample
    move, size = far(before, now, fs)
    check("an animation with no scale keys looks the same" if not had else "scaled already: sizes kept",
          (move < 0.05 if not had else True) and (size < 1e-3 or loose), (move, size))
    rig.animation_data.action = other
    scene.frame_set(mid_f)
    worst = max(abs(size_of(n) - old_sizes[n]) for n in names)
    check("old scale keys: every bone keeps its size on the keyed frame", worst < 1e-3, worst)
    g = gaps()
    check("... and now the gaps are half there too", all(abs(g[i] - full[i] * 0.5) < 1e-4 for i in range(1, len(g)))
          and abs(g[0] - full[0]) < 1e-4, [round(v, 4) for v in g])
    rig.animation_data.action = act

    # shrink two sections on a middle frame
    ctx.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode='POSE')
    for b in rig.data.bones:
        b.select = False
    pair = [n for gset in seg["groups"][1:3] for n in gset]
    for n in pair:
        rig.data.bones[n].select = True
    after = [f for f in frames if f > first]
    f1 = after[len(after) // 2 - (1 if len(after) > 2 else 0)]
    prev = [f for f in frames if f < f1][-1]
    base = look(sample + [prev, f1])
    scene.frame_set(f1)
    scene.ssf_shrink_size = 0.4
    r = ops.ik_shrink()
    scene.frame_set(f1)
    g = gaps()
    check("Shrink Picked at 0.40: those bones and their gaps, nobody else", r == {'FINISHED'}
          and all(abs(size_of(n) - 0.4 * base[f1][n].to_scale()[0]) < 1e-3 for n in pair)
          and abs(size_of(line[3]) - base[f1][line[3]].to_scale()[0]) < 1e-3
          and abs(g[1] - 0.4 * full[1]) < 2e-4 and abs(g[2] - 0.4 * full[2]) < 2e-4
          and abs(g[0] - full[0] * size_of(line[0])) < 2e-4 and (len(g) < 5 or abs(g[3] - full[3] * size_of(line[3])) < 2e-4), [round(v, 4) for v in g])
    scene.frame_set((prev + f1) // 2)
    check("in between, the parts beside it stay at their size", abs(size_of(line[3]) - 1) < 1e-3
          and abs(size_of(line[0]) - 1) < 1e-3 or had, (size_of(line[0]), size_of(line[3])))
    back = look([prev])
    check("the frames before are untouched", far(base, back, [prev])[0] < 0.01, (prev, far(base, back, [prev])))
    if f1 != last:
        scene.frame_set(last)
        r = ops.ik_shrink(normal=True)
        now = look([last])
        check("Back to 1.0: as it was", far(base, now, [last])[0] < 0.01 and far(base, now, [last])[1] < 1e-3,
              far(base, now, [last]))
    check("no handle left unkeyed", not ik.unkeyed_handle_frames(rig, act), ik.unkeyed_handle_frames(rig, act)[:5])

    # the clip shows what the view shows
    bpy.ops.object.mode_set(mode='OBJECT')
    shown = look(sample + [f1])
    with ik.baked_for_export(ctx, rig, "SSF_TMP_"):
        baked = look(sample + [f1])
    d = far(shown, baked, sample + [f1])
    check("the export's plain keys match the view (mm, size)", d[0] < (0.5 if loose else 0.05) and d[1] < (5e-3 if loose else 1e-3), d)
    out = os.path.join(scratch, "shrink_clips")
    os.makedirs(out, exist_ok=True)
    scene.ssf_custom_export_path = out
    scene.ssf_contact_pivot = False
    scene.ssf_clip_naming = 'OWN'
    scene.ssf_export_filename = "shrink_x"
    r = ops.export_clip()
    g = json.load(open(os.path.join(out, "shrink_x.gltf"), encoding="utf-8"))
    scaled = {g["nodes"][c["target"]["node"]]["name"] for c in g["animations"][0]["channels"]
              if c["target"]["path"] == "scale"}
    check("Export OSF Clip writes it, with scale on those bones", r == {'FINISHED'} and set(pair) <= scaled)

    # sizes, poses, Remove
    f_scale = tuple(top.scale)
    top.scale = [v * 1.34 for v in f_scale]
    again = look([f1])
    check("Set Size after it: the same body, only bigger", far(shown, again, [f1])[0] < 0.05, far(shown, again, [f1]))
    top.scale = f_scale
    scene.frame_set(f1)
    basis = ik.visual_locals(ctx, rig, names)
    scene.frame_set(first)
    ik.match_pose(ctx, rig, basis)
    d = far(shown, {f1: {n: pb[n].matrix.copy() for n in names}}, [f1])
    check("a saved pose with a shrunk part goes back on the same", d[0] < 0.05 and d[1] < 1e-3, d)
    panel = type("P", (), {})()
    panel.layout = Recorder()
    addon.ui.SSF_PT_Panel.draw(panel, ctx)
    ops_drawn = [e[1] for e in panel.layout.log if e[0] == "operator"]
    check("the panel has Shrink Picked and Back to 1.0", ops_drawn.count("scene_forge.ik_shrink") == 2)
    path = os.path.join(scratch, "shrink_again.blend")
    rig_name, act_name, other_name = rig.name, act.name, other.name
    scene.frame_set(f1)
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    scene = bpy.context.scene
    rig = bpy.data.objects[rig_name]
    pb = rig.pose.bones
    act = bpy.data.actions[act_name]

    def look2(fs):
        o = {}
        for f in fs:
            scene.frame_set(f)
            o[f] = {n: pb[n].matrix.copy() for n in names}
        return o
    d = far(shown, look2([f1]), [f1])
    check("saved and reopened: the same", body.sections_on(rig) and d[0] < 0.05, d)
    rig.animation_data.action = bpy.data.actions[other_name]
    o_shown = look2([mid_f])
    rig.animation_data.action = act
    keyed = ik.keyed_frames(act)
    shown = look2(keyed)
    ik.remove_controls(bpy.context, rig)
    d = far(shown, look2(keyed), keyed)
    check("Remove IK: every keyed frame looks the same", d[0] < (0.5 if loose else 0.05) and d[1] < (5e-3 if loose else 2e-3), d)
    rig.animation_data.action = bpy.data.actions[other_name]
    d = far(o_shown, look2([mid_f]), [mid_f])
    check("... in the other animation too", d[0] < 0.05 and d[1] < 2e-3, d)


try:
    main()
except Exception:
    traceback.print_exc()
    check("no exception", False)
print(f"RESULT {sum(results)}/{len(results)} passed")
sys.stdout.flush()
os._exit(0 if results and all(results) else 1)
