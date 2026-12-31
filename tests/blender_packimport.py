"""Headless Blender test (2.5.80): a pack's clip brought into Blender.
Run: blender -b --factory-startup --python tests/blender_packimport.py
SSF_OWN_CLIPS: a folder of our own clips (default: the game's Data/OSF/FFA/clips when it is there);
each is also put on the bundled body and compared with what Blender's own importer makes of it.
Nothing outside the temp folder is written."""
import importlib.util
import json
import math
import os
import shutil
import sys
import tempfile
import traceback

import bpy

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tests"))
WORK = tempfile.mkdtemp(prefix="ssf_packimport_")
os.environ["LOCALAPPDATA"] = WORK
os.environ["SSF_FOLDERS_FILE"] = os.path.join(WORK, "folders.json")
os.environ["SSF_PATCHES_FOLDER"] = os.path.join(WORK, "patches")
import clip_maker  # noqa: E402

OWN = os.environ.get("SSF_OWN_CLIPS") or r"C:\Program Files (x86)\Steam\steamapps\common\Starfield\Data\OSF\FFA\clips"
OWN_NAMES = [n for n in os.environ.get("SSF_OWN_NAMES", "female_rollover_1_f_vco.gltf,female_rollback_1_f_vco.gltf").split(",") if n]
TEMPLATE = os.path.join(os.environ.get("SSF_USER_TEMPLATES", ""), "Human", "Female", "SFF Body.gltf")   # your own copy (2.5.86: not in the repo)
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


def synthetic_tracks(skeleton):
    """Six bones turned and one slid, on the template's own rest places."""
    rest = {n.get("name"): n for n in skeleton["nodes"]}
    tracks = {}
    for i, bone in enumerate(("COM", "C_Spine", "L_Thigh", "L_Calf", "R_Biceps", "C_Head")):
        node = rest[bone]
        base = tuple(node.get("rotation", (0.0, 0.0, 0.0, 1.0)))
        place = tuple(node.get("translation", (0.0, 0.0, 0.0)))
        times = [k / 24.0 for k in range(25)]
        axis = ((1, 0, 0), (0, 1, 0), (0, 0, 1))[i % 3]
        turns = [clip_maker.qmul(base, clip_maker.quat(axis, 1.2 * math.sin(t * 3.0 + i))) for t in times]
        slide = [(place[0], place[1], place[2] + (0.2 * t if bone == "COM" else 0.0)) for t in times]
        tracks[bone] = {"rotation": (times, turns),
                        "translation": (times, slide) if bone == "COM" else ((0.0, 1.0), (place, place))}
    return tracks


def oracle(sf, skeleton, tracks, label):
    """The same animation read by Blender's own importer on the same skeleton: (top, rig, action)."""
    folder = os.path.join(WORK, "oracle_" + label)
    os.makedirs(folder, exist_ok=True)
    for b in skeleton.get("buffers", []):
        uri = b.get("uri", "")
        if uri and not uri.startswith("data:"):
            shutil.copy(os.path.join(os.path.dirname(TEMPLATE), uri), os.path.join(folder, uri))
    path = os.path.join(folder, "oracle.gltf")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(clip_maker.on_skeleton(skeleton, tracks), fh)
    before, acts = set(bpy.data.objects), set(bpy.data.actions)
    bpy.ops.import_scene.gltf(filepath=path, guess_original_bind_pose=False, bone_heuristic='BLENDER')
    new = [o for o in bpy.data.objects if o not in before]
    rig = next(o for o in new if o.type == 'ARMATURE')
    top = next(o for o in new if o.parent is None)
    made = [a for a in bpy.data.actions if a not in acts]
    return top, rig, made


def worst(rig_a, rig_b, frames):
    """Largest difference between the two rigs' bones, in armature space, over the frames."""
    scene, out, where = bpy.context.scene, 0.0, ""
    for f in frames:
        scene.frame_set(int(math.floor(f)), subframe=f - math.floor(f))
        bpy.context.view_layer.update()
        for pb in rig_a.pose.bones:
            other = rig_b.pose.bones.get(pb.name)
            if other is None:
                continue
            a, b = rig_a.matrix_world @ pb.matrix, rig_b.matrix_world @ other.matrix
            d = max(abs(a[i][j] - b[i][j]) for i in range(4) for j in range(4))
            if d > out:
                out, where = d, f"{pb.name} at frame {f:g}"
    return out, where


def compare(sf, label, tracks, clip):
    """Put the clip on a fresh bundled body our way and Blender's way; they must agree."""
    pi, ops = sf.packimport_bl, sf.operators
    skeleton, _buffers = sf.packclip.load(TEMPLATE)
    top = ops.import_template(bpy.context, "Human", "Female", "SFF Body.gltf")[0]
    rig = sf.utils.find_armature_in_hierarchy(top)
    action, info = pi.put_clip(bpy.context, top, rig, clip, "mine_" + label)
    pi.show_action(bpy.context, rig, action)
    o_top, o_rig, made = oracle(sf, skeleton, tracks, label)
    check(f"{label}: Blender's importer made its animation", len(made) >= 1, [a.name for a in made])
    fps = bpy.context.scene.render.fps
    # Blender's importer keys from frame 0 at time 0; ours starts on frame 1
    for a in made:
        for fc in a.fcurves:
            for kp in fc.keyframe_points:
                kp.co.x += 1.0 - clip.start * fps
                kp.handle_left.x += 1.0 - clip.start * fps
                kp.handle_right.x += 1.0 - clip.start * fps
            fc.update()
    last = info["end"]
    frames = [1.0, 1.0 + (last - 1.0) * 0.25, round(1.0 + (last - 1.0) * 0.5), 1.0 + (last - 1.0) * 0.8, last]
    err, where = worst(rig, o_rig, frames)
    check(f"{label}: every bone where Blender's own import puts it (worst {err:.6f})", err < 2e-4, where)
    check(f"{label}: length {info['seconds']:.3f} s is the clip's", abs(info["seconds"] - (clip.seconds - clip.start)) < 1e-6)
    check(f"{label}: {info['bones']} bones put on, {info['moving']} moving", info["moving"] > 0)
    for obj in (top, o_top):
        for o in [obj] + list(obj.children_recursive):
            bpy.data.objects.remove(o, do_unlink=True)
    return err


def pack_folder(clips):
    """A pack in a temp Data folder: Data/OSF/Demo/demo.osf.json and its clips under Data/SAF."""
    data = os.path.join(WORK, "Data")
    os.makedirs(os.path.join(data, "OSF", "Demo"), exist_ok=True)
    os.makedirs(os.path.join(data, "SAF", "Animations", "Demo"), exist_ok=True)
    for name, raw in clips.items():
        with open(os.path.join(data, "SAF", "Animations", "Demo", name), "wb") as fh:
            fh.write(raw)
    pack = {"schema": 1, "pack": "Demo Pack", "roles": {"f": {"gender": "female", "equip": {"female": ["Demo.esm|0x801"]}, "preserveBones": ["L_Nipple"]}},
            "scenes": [{"id": "demo.one", "name": "One", "roles": ["f"],
                        "stages": [{"clips": ["SAF/Animations/Demo/a.glb"], "loops": 0},
                                   {"clips": [{"file": "SAF/Animations/Demo/b.glb", "offset": {"y": 0.5, "heading": 90.0}}]},
                                   {"clips": ["SAF/Animations/Demo/gone.glb"]}]}]}
    path = os.path.join(data, "OSF", "Demo", "demo.osf.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(pack, fh)
    return data, path


def flow(sf):
    """The buttons: a stage brought in, brought in again, the export refused, the Scene Builder's list."""
    pi, pb = sf.packimport_bl, sf.packbrowse
    skeleton, _b = sf.packclip.load(TEMPLATE)
    tracks = synthetic_tracks(skeleton)
    for a in list(bpy.data.actions):
        bpy.data.actions.remove(a)
    data, _path = pack_folder({"a.glb": clip_maker.flat_glb(tracks), "b.glb": clip_maker.flat_glb(tracks, zipped=False)})
    files = pb.scan(os.path.join(data, "OSF"))
    scene = files[0].scenes[0]
    finder = pb.ClipFinder(os.path.join(WORK, "nowhere"))
    rows = pi.stage_rows(scene, scene.parts[0], finder)
    check("the stage's clip is found beside the pack", rows[0]["file"].endswith("a.glb") and not rows[0]["problem"], rows)
    clip = pi.read_clip(rows[0]["file"])
    offered = pi.choices(bpy.context, clip, scene.id, 0, rows[0]["sex"])
    check("an empty file offers a new body first, the bundled one without VCO",
          offered[0][0] == "NEW:T|Human|Female|SFF Body.gltf", offered[:3])
    check("leaving the role out is offered last", offered[-1][0] == "SKIP")

    lines, touched = pi.bring(bpy.context, scene, scene.parts[0], finder)
    check("stage 1 brought in on one new actor", len(touched) == 1, lines)
    top = touched[0]
    rig = sf.utils.find_armature_in_hierarchy(top)
    meshes = [o for o in top.children_recursive if o.type == 'MESH']
    check("the actor has a rig and a body mesh", rig is not None and len(meshes) >= 1, [o.name for o in top.children_recursive][:6])
    action = rig.animation_data.action
    check("its animation is the clip, marked with the pack's own path",
          action.get(pi.PACK_CLIP) == "SAF/Animations/Demo/a.glb" and action.get(pi.PACK_NAME) == "Demo Pack", dict(action.items()))
    check("the animation is named after the clip file", action.name == "a", action.name)
    check("an empty file takes the clip's frame rate", bpy.context.scene.render.fps == 24 and "24 a second" in lines[0], lines)
    check("the scene shows the clip's frames", (bpy.context.scene.frame_start, bpy.context.scene.frame_end) == (1, 25),
          (bpy.context.scene.frame_start, bpy.context.scene.frame_end))
    check("the actor remembers its role", top.get(pi.PACK_ROLE) == "demo.one|0")

    # Stage 2 of the same scene goes onto the same actor; its clip carries where the actor stands.
    offered = pi.choices(bpy.context, pi.read_clip(pi.stage_rows(scene, scene.parts[1], finder)[0]["file"]), scene.id, 0, "FEMALE")
    check("the actor brought in for the role is offered first", offered[0][0] == f"OBJ:{top.name}", offered[:2])
    count = len([o for o in bpy.context.scene.objects if o.parent is None])
    lines, touched = pi.bring(bpy.context, scene, scene.parts[1], finder)
    check("stage 2 uses the same actor", touched == [top] and len([o for o in bpy.context.scene.objects if o.parent is None]) == count, lines)
    check("both animations are kept", {"a", "b"} <= {a.name for a in bpy.data.actions})
    before = len(bpy.data.actions)
    lines, touched = pi.bring(bpy.context, scene, scene.parts[0], finder)
    check("bringing a stage in again makes no second animation", len(bpy.data.actions) == before and "already in this file" in lines[-1], lines)

    # A new body takes the offset its clip names.
    lines, touched = pi.bring(bpy.context, scene, scene.parts[1], finder, {0: "NEW:T|Human|Female|SFF Body.gltf"})
    second = touched[0]
    loc = second.matrix_world.translation
    yaw = math.degrees(sf.operators.actor_yaw(second))
    check("a new actor stands at the clip's offset", abs(loc.y - 0.5) < 1e-5 and abs(yaw - 90.0) < 1e-3, (tuple(loc), yaw))
    for o in [second] + list(second.children_recursive):
        bpy.data.objects.remove(o, do_unlink=True)

    lines, touched = pi.bring(bpy.context, scene, scene.parts[2], finder)
    check("a clip that is not installed is said, nothing made", not touched and "not installed" in lines[-1], lines)

    # Export: never a second copy of the pack's clip.
    out = os.path.join(WORK, "out")
    os.makedirs(out, exist_ok=True)
    try:
        sf.operators.write_clip(bpy.context, top, out, "copy")
        refused = ""
    except sf.operators.ClipNotReady as err:
        refused = str(err)
    check("Export refuses the pack's own clip and says why", "pack's own clip" in refused and not os.listdir(out), refused)

    # The Scene Builder's clip list offers it by the pack's path.
    here = pi.pack_clips_here()
    check("the file knows its two pack clips", [h[0] for h in here] == ["SAF/Animations/Demo/a.glb", "SAF/Animations/Demo/b.glb"], here)
    check("their files are known for the length check", pi.file_of("saf/animations/demo/A.glb").endswith("a.glb"))
    other = os.path.join(WORK, "Mine", "OSF", "Mine", "mine.osf.json")
    secs = sf.scene_bl.other_pack_seconds(other, "SAF/Animations/Demo/a.glb")
    check("the Scene Builder reads its length though it is in another pack", secs is not None and abs(secs - 1.0) < 1e-6, secs)
    op = type("Op", (), {"role": 0})()
    items = sf.scene_bl.clip_enum_items(op, bpy.context)
    check("the clip dropdown lists the pack's clip", any(i[0] == "SAF/Animations/Demo/a.glb" and "Demo Pack" in i[1] for i in items), items[:4])

    # 2.5.81: a role that plays the pack's clip takes the pack role's settings; his own values stay.
    got, note = pi.with_pack_settings({}, ["", "SAF/Animations/Demo/a.glb"])
    check("a scene role takes the pack role's settings", got == {"equip": {"female": ["Demo.esm|0x801"]}, "preserveBones": ["L_Nipple"]}
          and "equip, preserveBones" in note, (got, note))
    got, note = pi.with_pack_settings({"name": "her", "preserveBones": ["Mine"]}, ["SAF/Animations/Demo/a.glb"])
    check("what the role already has is kept", got["preserveBones"] == ["Mine"] and "equip" in got and note.startswith("took equip from"), (got, note))
    check("a role without a pack clip is left as it is", pi.with_pack_settings({"name": "x"}, ["OSF/Mine/clips/own.gltf"]) == ({"name": "x"}, ""))
    built = sf.scenepack.build_role(pi.with_pack_settings({}, ["SAF/Animations/Demo/a.glb"])[0], "her", "", None, "FEMALE")
    check("the written role has its name, sex and the pack's settings",
          built.get("name") == "her" and built.get("gender") == "female" and "equip" in built and "preserveBones" in built, built)

    # Make It My Own: the mark goes, the export works.
    bpy.context.scene.ssf_export_target = top.name
    rig.animation_data.action = bpy.data.actions["a"]
    check("Make It My Own Animation runs", bpy.ops.scene_forge.pack_clip_release() == {'FINISHED'})
    check("the animation has lost its mark", not pi.is_pack_clip(bpy.data.actions["a"]) and pi.is_pack_clip(bpy.data.actions["b"]))
    try:
        path, _note = sf.operators.write_clip(bpy.context, top, out, "mine_1_f")
        wrote = os.path.isfile(path)
    except sf.operators.ClipNotReady as err:
        wrote = str(err)
    check("his own copy exports", wrote is True, wrote)
    if wrote is True:
        back = sf.packclip.read(os.path.join(out, "mine_1_f.gltf"))
        check("the exported copy is as long as the original", abs((back.seconds - back.start) - 1.0) < 0.05, (back.start, back.seconds))


def main():
    sf = load_addon()
    check("version 2.5.124 or later", sf.bl_info["version"] >= (2, 5, 124), sf.bl_info["version"])
    bpy.context.scene.render.fps = 30
    skeleton, _buffers = sf.packclip.load(TEMPLATE)
    tracks = synthetic_tracks(skeleton)
    path = os.path.join(WORK, "synthetic.glb")
    with open(path, "wb") as fh:
        fh.write(clip_maker.flat_glb(tracks))
    compare(sf, "a clip without a node tree (24 keys a second)", tracks, sf.packclip.read(path))

    seen = 0
    for name in OWN_NAMES:
        file = os.path.join(OWN, name)
        if not os.path.isfile(file):
            print(f"SKIP {name}: not on this machine ({OWN})")
            continue
        seen += 1
        clip = sf.packclip.read(file)
        own = {b: tr.keys for b, tr in clip.tracks.items() if b not in ("Root",)}
        print(f"INFO {name}: {len(clip.bones())} bones, {clip.seconds:.3f} s, {clip.rate():g} keys a second, root: {clip.root_note() or 'still'}")
        compare(sf, name, own, clip)
    print(f"INFO own clips compared: {seen}")
    flow(sf)


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)
print(f"RESULT {sum(results)} of {len(results)} passed")
shutil.rmtree(WORK, ignore_errors=True)
sys.exit(0 if all(results) else 1)
