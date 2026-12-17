"""Headless Blender 3.6 test: a prop rides a bone per part (2.5.52).

His words (12-17): "the 'start' scene can have them in her hands and she moves them to her chest.
Then when the loop starts, they'll attach to the TF_Nipple_L and TF_Nipple_R."

Run on a copy of his file (never his file itself):
    blender.exe -b --factory-startup <copy of xenogrub_nurse_1.blend> --python tests/blender_propparts.py
His set xenogrub_nurse_1 has Start, Loop and End for both actors. The pumps are stand-ins (an
empty stamped as a prop with a cube under it): the model itself does not matter here.
LOCALAPPDATA pointed at a scratch folder.
"""
import importlib.util
import os
import sys
import traceback

import bpy
from mathutils import Matrix, Vector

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


def main():
    scratch = os.environ.get("LOCALAPPDATA", "")
    if "temp" not in scratch.lower() and "scratch" not in scratch.lower():
        print("SKIP: LOCALAPPDATA must point at a scratch folder"); sys.stdout.flush()
        os._exit(0)
    if not bpy.data.filepath or "xenogrub_nurse_1_end" not in bpy.data.actions:
        print("SKIP: run on a copy of his file with an End\nRESULT 0/0 passed"); sys.stdout.flush()
        os._exit(0)
    addon = load_addon()
    addon.register()
    pb, tb, ps, sp = addon.props_bl, addon.track_bl, addon.playset, addon.scenepack
    ctx, scene = bpy.context, bpy.context.scene
    her = bpy.data.objects["HumanFemale VCO"]
    scene.ssf_set_name = "xenogrub_nurse"
    scene.ssf_set_number = 1
    tb._on_load()
    out = os.path.join(scratch, "propparts")
    os.makedirs(out, exist_ok=True)

    def stand_in(pid):
        root = bpy.data.objects.new("Prop " + pid, None)
        scene.collection.objects.link(root)
        root[pb.PROP_KEY] = "meshes/setdressing/oxygenrescuemask/oxygenrescuemask01.nif"
        root[pb.ROLE_KEY] = 'ATTACH'
        root[pb.ID_KEY] = pid
        root[pb.FORM_KEY] = "Starfield.esm|0x0000A4D3"
        me = bpy.data.meshes.new(pid + "_mesh")
        me.from_pydata([(-.03, -.03, 0), (.03, -.03, 0), (0, .03, 0), (0, 0, .06)], [], [(0, 1, 2), (0, 1, 3), (1, 2, 3), (2, 0, 3)])
        body = bpy.data.objects.new(pid + "_body", me)
        scene.collection.objects.link(body)
        body.parent = root
        return root

    def bw(bone):
        return pb.bone_world(her, bone)

    def part(name):
        r = bpy.ops.scene_forge.show_part(part=name)
        ctx.view_layer.update()
        return r == {'FINISHED'}

    def attach(root, bone, snap=False):
        scene.ssf_prop_pick, scene.ssf_prop_rig, scene.ssf_prop_bone, scene.ssf_prop_bone2 = root, her, bone, ""
        scene.ssf_prop_snap = snap
        return bpy.ops.scene_forge.attach_prop() == {'FINISHED'}

    # An old-style prop (attached the 2.5.49 way, no parts) is left alone by the part switch.
    check("Start", part("start"))
    old = stand_in("oldpump")
    ctx.view_layer.update()
    old.matrix_world = bw("Head").copy() if "Head" in her.pose.bones else bw("C_Head")
    old.parent, old.parent_type, old.parent_bone = her, 'BONE', "R_Wrist"

    # Start: both pumps in her hands, a little off each wrist, turned.
    pumps = {}
    for side in "LR":
        root = stand_in(f"pump{'' if side == 'L' else '2'}")
        scene.frame_set(180)
        ctx.view_layer.update()
        root.matrix_world = bw(f"{side}_Wrist") @ Matrix.Translation((0.02, 0.05, 0.01)) @ Matrix.Rotation(0.4, 4, 'X')
        ctx.view_layer.update()
        check(f"Start: {root.name} attached to {side}_Wrist", attach(root, f"{side}_Wrist"))
        d = pb.parts_of(root)
        check(f"Start: {root.name} remembers {side}_Wrist for the Start", d.get("start", {}).get("bone") == f"{side}_Wrist", d)
        pumps[side] = root
    start_local = {s: pb.local_now(r).copy() for s, r in pumps.items()}

    # Loop: before its own bone, it keeps the Start's.
    check("Loop", part("loop"))
    check("Loop before its own bone: still on the wrists, same offset",
          all(r.parent_bone == f"{s}_Wrist" and all(abs(a - b) < 1e-5 for ra, rb in zip(pb.local_now(r), start_local[s])
                                                    for a, b in zip(ra, rb)) for s, r in pumps.items()))
    # Loop: on the nipples.
    for side, root in pumps.items():
        scene.frame_set(1)
        ctx.view_layer.update()
        root.matrix_world = bw(f"TF_Nipple_{side}") @ Matrix.Rotation(1.2, 4, 'Z')
        ctx.view_layer.update()
        check(f"Loop: {root.name} attached to TF_Nipple_{side}", attach(root, f"TF_Nipple_{side}", snap=True))
    for side, root in pumps.items():
        d = pb.parts_of(root)
        check(f"{root.name}: Start keeps {side}_Wrist, Loop has TF_Nipple_{side}",
              d["start"]["bone"] == f"{side}_Wrist" and d["loop"]["bone"] == f"TF_Nipple_{side}", d)
        e = pb.bone_world(her, f"TF_Nipple_{side}").translation
        check(f"Loop: {root.name} sits on TF_Nipple_{side}", (root.matrix_world.translation - e).length < 1e-4,
              f"{(root.matrix_world.translation - e).length * 1000:.3f} mm")
    loop_local = {s: pb.local_now(r).copy() for s, r in pumps.items()}

    def near(a, b):
        return all(abs(x - y) < 1e-5 for ra, rb in zip(a, b) for x, y in zip(ra, rb))

    # Back to Start: on the wrists with the Start's offsets; in his hand on every frame.
    check("Start again", part("start"))
    for side, root in pumps.items():
        check(f"Start again: {root.name} on {side}_Wrist with its Start offset",
              root.parent_bone == f"{side}_Wrist" and near(pb.local_now(root), start_local[side]))
    worst = 0.0
    for f in (1, 60, 120, 180):
        scene.frame_set(f)
        ctx.view_layer.update()
        for side, root in pumps.items():
            want = (bw(f"{side}_Wrist") @ start_local[side]).translation
            worst = max(worst, (root.matrix_world.translation - want).length)
    check("Start: the pumps go with her hands on frames 1, 60, 120, 180", worst < 1e-5, f"{worst * 1000:.4f} mm")
    # He moves a pump in the Start: kept for the Start when he switches away and back.
    pumps["L"].matrix_world = Matrix.Translation((0.0, 0.0, 0.03)) @ pumps["L"].matrix_world
    ctx.view_layer.update()
    moved = pb.local_now(pumps["L"]).copy()
    part("loop")
    check("Loop after moving the Start pump: the Loop's nipple offset unchanged",
          pumps["L"].parent_bone == "TF_Nipple_L" and near(pb.local_now(pumps["L"]), loop_local["L"]))
    part("start")
    check("Start: his move is kept", near(pb.local_now(pumps["L"]), moved))
    start_local["L"] = moved

    # End takes the Loop's bones (none of its own).
    check("End", part("end"))
    check("End: on the nipples, as the Loop", all(r.parent_bone == f"TF_Nipple_{s}" and near(pb.local_now(r), loop_local[s])
                                                  for s, r in pumps.items()))
    check("the 2.5.49-style prop is left on its bone", old.parent_bone == "R_Wrist" and pb.PARTS_KEY not in old)

    # Play Set from the Loop: Start on the wrists, Loop and End on the nipples; Stop puts it back.
    part("loop")
    st = ps.start(ctx, 1, timer=False)
    seen, pos = {}, 0.0
    for seg in st["segs"]:
        ps.show(st, pos + 0.5)
        seen[seg["part"]] = pumps["L"].parent_bone
        pos += seg["f1"] - seg["f0"] + 1
    ps.stop(ctx)
    check("Play Set: Start on the wrist, Loop and End on the nipple",
          seen == {"start": "L_Wrist", "loop": "TF_Nipple_L", "end": "TF_Nipple_L"}, seen)
    check("Stop: back on the Loop's nipple, offsets as they were",
          pumps["L"].parent_bone == "TF_Nipple_L" and near(pb.local_now(pumps["L"]), loop_local["L"])
          and near(pb.local_now(pumps["R"]), loop_local["R"]))
    check("Play Set kept the Start's own offsets", all(
        near(pb._matrix(pb.parts_of(r)["start"]["local"]), start_local[s]) for s, r in pumps.items()))

    # The scene: each node attaches the pump to its part's bone.
    props, notes, problems = pb.scene_props(scene, [("human", "Human"), ("xeno", "Xenogrub")])
    check("scene props: no problems", not problems, problems)
    built = sp.apply_props({"id": "t", "entry": "in", "nodes": [{"id": "in"}, {"id": "loop"}, {"id": "out"}]}, props)
    nodes = {n["id"]: n["action"] for n in built["nodes"]}

    def att(node, pid):
        return next(a for a in nodes[node] if a.get("type") == "osf.prop.attach" and a.get("prop") == pid)

    check("Start node: pump on L_Wrist, pump2 on R_Wrist",
          att("in", "pump")["attachmentNode"] == "L_Wrist" and att("in", "pump2")["attachmentNode"] == "R_Wrist")
    check("Loop node: pump on TF_Nipple_L, pump2 on TF_Nipple_R",
          att("loop", "pump")["attachmentNode"] == "TF_Nipple_L" and att("loop", "pump2")["attachmentNode"] == "TF_Nipple_R")
    check("End node: on the nipples, then destroyed on exit",
          att("out", "pump")["attachmentNode"] == "TF_Nipple_L"
          and any(a.get("type") == "osf.prop.destroy" and a.get("at") == "exit" and a.get("prop") == "pump" for a in nodes["out"]))
    check("every attach carries the pump's form and the human role",
          all(a["source"] == {"form": "Starfield.esm|0x0000A4D3"} and a.get("role") == "human"
              for n in nodes.values() for a in n if a.get("type") == "osf.prop.attach" and a.get("prop") in ("pump", "pump2")))
    part("start")
    want = pb.offset_of(pumps["L"])
    got = att("in", "pump")
    check("Start node's offset is the pump's offset on her wrist in the Start",
          got["position"] == want[0] and got["rotation"] == want[1], (got["position"], got["rotation"], want))
    part("loop")
    want = pb.offset_of(pumps["L"])
    got = att("loop", "pump")
    check("Loop node's offset is the pump's offset on her nipple in the Loop",
          got["position"] == want[0] and got["rotation"] == want[1], (got["position"], got["rotation"], want))
    ridden = pb.ridden_bones(her)
    check("bones that carry a pump in any part are known (wrists and nipples)",
          {"L_Wrist", "R_Wrist", "TF_Nipple_L", "TF_Nipple_R"} <= set(ridden), ridden)
    keyed = addon.operators.keyed_bone_names(her)
    check("a clip keeps the wrists' channels but never a physics bone's for a pump",
          "L_Wrist" in keyed and not any(n.startswith("TF_Nipple") for n in keyed if n not in
                                         {addon.operators.clean_name(b) for b in addon.ikrig._linked_bones(her)}))

    # Detach in the Loop: the Loop forgets its own bone and takes the Start's.
    r = bpy.ops.scene_forge.detach_prop(prop_name=pumps["R"].name)
    check("Detach in the Loop: pump2 takes the Start's R_Wrist again",
          r == {'FINISHED'} and pumps["R"].parent_bone == "R_Wrist" and "loop" not in pb.parts_of(pumps["R"]))
    r = bpy.ops.scene_forge.select_prop(prop_name=pumps["L"].name)
    check("Select Prop: the pump's root is selected and active",
          r == {'FINISHED'} and ctx.view_layer.objects.active == pumps["L"] and pumps["L"].select_get()
          and not her.select_get())

    # Saved and reopened on the Loop: the pump comes back on the nipple, its Start bone kept.
    path = os.path.join(out, "again.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
    bpy.ops.wm.open_mainfile(filepath=path)
    p = bpy.data.objects["Prop pump"]
    check("saved and reopened: on TF_Nipple_L in the Loop, Start's L_Wrist kept",
          p.parent_bone == "TF_Nipple_L" and addon.props_bl.parts_of(p)["start"]["bone"] == "L_Wrist")
    bpy.ops.scene_forge.show_part(part='start')
    check("reopened, Start: on L_Wrist", p.parent_bone == "L_Wrist")


try:
    main()
except Exception:
    traceback.print_exc()
    check("no exception", False)
print(f"RESULT {sum(results)}/{len(results)} passed")
sys.stdout.flush()
os._exit(0 if results and all(results) else 1)
