"""Headless Blender test (2.5.124): a pack's clips put over animations he has, on actors he has.
Every bone must stand where the same stage stands when it is brought in on new bodies. Needs VCO, the
Geometry Bridge (switched on by the caller) and our pack (only ever read).
Run with LOCALAPPDATA pointing at a scratch folder. SSF_IK=1: the actors have IK handles."""
import importlib.util
import json
import math
import os
import shutil
import sys
import tempfile
import traceback

import bpy
from mathutils import Matrix

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACK = os.environ.get("SSF_OWN_PACK") or r"D:\Dev\Starfield\mods\fertility-framework-animations\OSF\FFA"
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


def seen(cast, clips, frames, frame0):
    """{(role, frame): {bone: matrix}} of the clip's own bones, in the first actor's standing place."""
    out = {}
    for f in frames:
        bpy.context.scene.frame_set(int(frame0 + f))
        bpy.context.view_layer.update()
        base = PI.standing(cast[0][0]).inverted()
        for n, ((_top, rig), clip) in enumerate(zip(cast, clips)):
            names = {b.lower() for b in clip.bones()}
            out[n, f] = {pb.name: base @ rig.matrix_world @ pb.matrix for pb in rig.pose.bones if pb.name.lower() in names}
    return out


def worst(a, b):
    far, turn, where = 0.0, 0.0, ""
    for key in a:
        for bone, m in a[key].items():
            n = b[key][bone]
            d = (m.translation - n.translation).length
            r = math.degrees(m.to_quaternion().rotation_difference(n.to_quaternion()).angle)
            r = min(r, 360 - r)
            if d > far:
                far, where = d, f"{bone} role {key[0]} frame {key[1]}"
            turn = max(turn, r)
    return far, turn, where


def main():
    global PI
    sf = load_addon()
    PI, pb, ib, ops = sf.packimport_bl, sf.packbrowse, sf.interact_bl, bpy.ops.scene_forge
    A, scene = bpy.data.actions, bpy.context.scene
    tmp = tempfile.mkdtemp(prefix="ssf_packover_")
    os.environ["SSF_FOLDERS_FILE"] = os.path.join(tmp, "folders.json")
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    scene.render.fps = 30
    scenes = {s.id: s for f in pb.scan(PACK) for s in f.scenes}
    nurse, mate, bed = (scenes[f"ffa.xenogrub.{n}.01"] for n in ("nurse", "mate", "mate.bed"))
    finder = pb.ClipFinder()

    def clips_of(sc, i):
        return [PI.read_clip(r["file"]) for r in PI.stage_rows(sc, sc.parts[i], finder)]

    # What it must look like: the stages on new bodies, as before.
    want, jobs = {}, [(nurse, 0), (nurse, 1), (nurse, 2), (mate, 1), (bed, 0)]
    first = {0: "NEW:V|VCO_F", 1: next(k for k, _t in PI.new_choices(clips_of(nurse, 0)[1], "ANY") if "Maggot" in k)}
    for sc, i in jobs:
        have = [o.name for o in scene.objects if o.parent is None]
        picks = {n: f"OBJ:{t}" for n, t in enumerate(have)} or first
        if (sc, i) != jobs[0]:      # the actors stand where this scene has them
            for o in [bpy.data.objects[n] for n in have]:
                for x in [o] + list(o.children_recursive):
                    bpy.data.objects.remove(x, do_unlink=True)
            picks = first
        lines, touched = PI.bring(bpy.context, sc, sc.parts[i], finder, picks)
        cast = [(t, sf.utils.find_armature_in_hierarchy(t)) for t in touched]
        clips = clips_of(sc, i)
        n = int((clips[0].seconds - clips[0].start) * scene.render.fps)
        frames = [0, n // 3, n - 1]
        want[sc.id, i] = (seen(cast, clips, frames, scene.frame_start), frames)
        if (sc, i) == jobs[0]:
            check("two new bodies come in as before", len(cast) == 2 and all(PI.is_pack_clip(r.animation_data.action) for _t, r in cast), lines)
    for a in list(A):
        if a.get(PI.PACK_CLIP):
            A.remove(a)

    # His actors: moved off the origin together, the grub standing somewhere else again.
    her, grub = touched
    here = Matrix.Translation((1.5, -0.7, 0.0)) @ Matrix.Rotation(math.radians(35), 4, 'Z')
    for t in touched:
        t.matrix_world = here @ PI.standing(t).inverted() @ t.matrix_world
        for k in (PI.PACK_ROLE,):
            del t[k]
    grub.matrix_world = Matrix.Translation((0.2, 0.4, 0.0)) @ grub.matrix_world
    bpy.context.view_layer.update()
    rigs = [sf.utils.find_armature_in_hierarchy(t) for t in touched]
    for r in rigs:
        r.animation_data_clear()
        for p in r.pose.bones:
            p.matrix_basis = Matrix.Identity(4)
    if os.environ.get("SSF_IK"):
        for t in touched:
            scene.ssf_export_target = t.name
            print("IK", t.name, ops.ik_add('EXEC_DEFAULT'))
        check("both have IK handles", all(sf.ikrig.has_controls(r) for r in rigs))
    scene.ssf_export_target = her.name
    sd = scene.ssf_scene
    osf = os.path.join(tmp, "OSF")
    os.makedirs(os.path.join(osf, "T", "clips"))
    pack = os.path.join(osf, "T", "t.osf.json")
    with open(pack, "w", encoding="utf-8") as fh:
        json.dump({"schema": 1, "scenes": []}, fh)
    sd.pack_path = pack
    scene.ssf_custom_export_path = os.path.join(osf, "T", "clips")
    scene.ssf_source_folder = os.path.join(tmp, "sources")
    ops.new_animation('EXEC_DEFAULT', kind='TREE', set_name="grub", idle_name="stand", frames=20)
    idx = lambda name: next(i for i, s in enumerate(sd.stages) if s.node_id == name)
    ops.choice_add('EXEC_DEFAULT', index=idx("stand"), label="Nurse", way='SET', frames=20, loop_frames=20, end_frames=20)
    pieces = {t: (i, cast) for i, t, cast in PI.pieces_here(scene)}
    check("the pieces he can put a clip on", list(pieces) == ["Stand", "Nurse Start", "Nurse", "Nurse End"], list(pieces))

    counts = lambda: (len(bpy.data.objects), len(A), len(bpy.data.meshes), len(bpy.data.armatures))
    before, stood = counts(), [t.matrix_world.copy() for t in touched]
    names = sorted(a.name for a in A)
    for (sc, i), title in (((nurse, 0), "Nurse Start"), ((nurse, 1), "Nurse"), ((nurse, 2), "Nurse End"), ((mate, 1), "Stand"), ((bed, 0), "Stand")):
        ib.show(bpy.context, pieces[title][0])
        clips = clips_of(sc, i)
        offered = [PI.choices(bpy.context, c, sc.id, n, r["sex"]) for n, (c, r) in enumerate(zip(clips, PI.stage_rows(sc, sc.parts[i], finder)))]
        check(f"{title}: the actors he has are offered first", [o[0][0] for o in offered] == [f"OBJ:{her.name}", f"OBJ:{grub.name}"], [o[:2] for o in offered])
        casts = [pieces[title][1][t.name].name for t in touched]
        check(f"{title}: its animations are offered, the shown one first",
              [PI.own_animations(scene, t)[0].name for t in touched] == casts, casts)
        lines, got = PI.bring(bpy.context, sc, sc.parts[i], finder, {n: f"OBJ:{t.name}" for n, t in enumerate(touched)}, dict(enumerate(casts)))
        for ln in lines:
            print("INFO", ln)
        check(f"{title}: no new model, mesh or animation, the same names", counts() == before and sorted(a.name for a in A) == names, (before, counts()))
        check(f"{title}: the actors were not moved", all(max(abs(x - y) for r, s in zip(a, t.matrix_world) for x, y in zip(r, s)) < 1e-6
                                                        for a, t in zip(stood, touched)))
        poses, frames = want[sc.id, i]
        far, turn, where = worst(poses, seen(list(zip(touched, rigs)), clips, frames, scene.frame_start))
        check(f"{title} from {sc.id}: every bone as on new bodies ({far * 1000:.3f} mm, {turn:.3f} degrees)", far < 0.002 and turn < 0.25, where)
        acts = [A[n] for n in casts]
        check(f"{title}: his own animation, not the pack's clip", not any(PI.is_pack_clip(a) or ib.is_fresh(a) for a in acts)
              and all(a.get(PI.FROM_KEY) for a in acts))
        check(f"{title}: the timeline shows it", abs(scene.frame_end - scene.frame_start - (clips[0].seconds - clips[0].start) * scene.render.fps) < 1, (scene.frame_start, scene.frame_end))
        check(f"{title}: its box is no longer 'not animated yet'", sd.stages[pieces[title][0]].status != ib.FRESH, sd.stages[pieces[title][0]].status)
    check("the nursing pieces meet each other in the graph's check", all("does not end" not in sd.stages[idx(p)].status for p in ("nurse_start",)),
          [(s.node_id, s.status) for s in sd.stages])

    # Going back and forth, and Play, show the same: a clip that keys no COM after one that does.
    for (sc, i), title in (((nurse, 0), "Nurse Start"), ((bed, 0), "Stand")):
        ib.show(bpy.context, pieces["Nurse"][0])
        ib.show(bpy.context, pieces[title][0])
        poses, frames = want[sc.id, i]
        far, turn, where = worst(poses, seen(list(zip(touched, rigs)), clips_of(sc, i), frames, scene.frame_start))
        check(f"{title} again after Nurse is still right ({far * 1000:.3f} mm)", far < 0.002, where)

    # An animation of his that does not key the grub's COM is at rest after one that moves it.
    g_rig = rigs[1]
    rest = PI.rest_basis(g_rig)
    plain = pieces["Stand"][1][grub.name]
    kept = [(fc.data_path, fc.array_index, [tuple(k.co) for k in fc.keyframe_points]) for fc in plain.fcurves if fc.data_path in PI.PLACE_PATHS]
    for fc in [f for f in plain.fcurves if f.data_path in PI.PLACE_PATHS]:
        plain.fcurves.remove(fc)
    ib.show(bpy.context, pieces["Nurse"][0])
    moved = max(abs(a - b) for r, s in zip(g_rig.matrix_basis, rest) for a, b in zip(r, s))
    ib.show(bpy.context, pieces["Stand"][0])
    off = max(abs(a - b) for r, s in zip(g_rig.matrix_basis, rest) for a, b in zip(r, s))
    check("a piece without COM keys goes back to rest", moved > 0.01 and off < 1e-5, (moved, off))
    for path, n, keys in kept:
        fc = plain.fcurves.new(path, index=n)
        for f, v in keys:
            fc.keyframe_points.insert(f, v)

    # What cannot be done is said and nothing is touched.
    prints = {a.name: sf.gamepose_bl._print_of(a) for a in A}
    lines, got = PI.bring(bpy.context, nurse, nurse.parts[0], finder, {0: f"OBJ:{her.name}", 1: "SKIP"}, {0: pieces["Nurse"][1][grub.name].name})
    check("her clip does not go over the grub's animation", not got and "is not an animation of" in lines[0], lines)
    lines, got = PI.bring(bpy.context, nurse, nurse.parts[0], finder, {0: f"OBJ:{her.name}", 1: f"OBJ:{her.name}"}, {0: pieces["Nurse Start"][1][her.name].name})
    check("one actor is not used for two roles", len(got) == 1 and "another role" in lines[1], lines)
    check("nothing else changed", all(sf.gamepose_bl._print_of(a) == prints[a.name] for a in A if a.name != pieces["Nurse Start"][1][her.name].name))

    # Cues and Undo
    act = pieces["Nurse"][1][her.name]
    ib.show(bpy.context, pieces["Nurse"][0])
    m = scene.timeline_markers.new("cue:sif.test", frame=5)
    sf.track_bl.sync(scene)
    late = scene.timeline_markers.new("cue:sif.late", frame=9000)
    cue_names = [x.name for x in scene.timeline_markers]
    if not sf.cues.cue_id("cue:sif.test"):
        print("INFO cue marker rule differs", cue_names)
    lines, got = PI.bring(bpy.context, nurse, nurse.parts[1], finder, {n: f"OBJ:{t.name}" for n, t in enumerate(touched)},
                          {n: pieces["Nurse"][1][t.name].name for n, t in enumerate(touched)})
    check("its cues stay, and one after the end is said", [x.name for x in scene.timeline_markers] == cue_names
          and "come after its last frame" in lines[0], (lines[0], cue_names))
    scene.timeline_markers.remove(late)

    # The interaction can be written: his own clips under his own names.
    r = ops.export_interaction('EXEC_DEFAULT')
    wrote = sorted(os.listdir(scene.ssf_custom_export_path))
    check("the interaction exports, every clip his own", r == {'FINISHED'} and len(wrote) == 8, wrote)
    got = json.load(open(pack, encoding="utf-8"))["scenes"]
    check("and is in the pack", len(got) == 1 and got[0]["id"].endswith("grub"), [s["id"] for s in got])
    a, b = (PI.read_clip(os.path.join(scene.ssf_custom_export_path, n)) for n in wrote if n.startswith("grub_nurse_1_loop") or n.startswith("nurse_1_loop"))
    src = clips_of(nurse, 1)[0]
    check("as long as the pack's clip", abs(a.seconds - src.seconds) < 0.05 and abs(b.seconds - src.seconds) < 0.05, (a.seconds, b.seconds, src.seconds))
    shutil.rmtree(tmp, ignore_errors=True)


try:
    if "emp" not in os.environ.get("LOCALAPPDATA", ""):
        print("SKIP: LOCALAPPDATA must point at a scratch folder")
    else:
        main()
except Exception:
    traceback.print_exc()
    results.append(False)
print(f"RESULT {sum(results)} of {len(results)} passed")
sys.stdout.flush()
os._exit(0 if all(results) else 1)
