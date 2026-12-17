"""Headless Blender 3.6 test: props (2.5.49).

His words (12-17): "be sure that the scene forge session is making it so we can import props and
so that props can also attach to the bones like the grubs mouth."

Run on a copy of his file (never his file itself), with the Geometry Bridge installed:
    blender.exe -b --factory-startup <copy of xenogrub_nurse_1.blend> --python tests/blender_props.py
- Two pumps (the oxygen rescue mask model, read from the game's archives) and a wooden chair import.
- A pump on her nipple bone rides it through her animation; one on the grub's mouth midpoint
  starts on the midpoint and rides L_Mouth1.
- The chair is a reference: never carried, never a Target, never exported.
- Her clip and the grub's clip carry no prop object, and the clip of a rig carrying a prop is
  otherwise the same as before; the OSF entry names the bone and the offset.
LOCALAPPDATA pointed at a scratch folder.
"""
import importlib.util
import json
import os
import sys
import tempfile
import traceback

import addon_utils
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


def top_of(o):
    while o.parent:
        o = o.parent
    return o


def nodes_of(path):
    g = json.load(open(path, encoding="utf-8"))
    return sorted(n.get("name", "") for n in g["nodes"]), len(g.get("meshes", []))


def main():
    scratch = os.environ.get("LOCALAPPDATA", "")
    if "temp" not in scratch.lower() and "scratch" not in scratch.lower():
        print("SKIP: LOCALAPPDATA must point at a scratch folder"); sys.stdout.flush()
        os._exit(0)
    addon = load_addon()
    addon.register()
    gb = [m for m in addon_utils.modules() if getattr(m, "bl_info", {}).get("name") == addon.vco_import.GB_NAME]
    if not gb:
        print("SKIP: the Geometry Bridge is not installed\nRESULT 0/0 passed"); sys.stdout.flush()
        os._exit(0)
    addon_utils.enable(gb[0].__name__, default_set=True)
    if "HumanFemale VCO" not in bpy.data.objects or "Xenogrub Rig" not in bpy.data.objects:
        print("SKIP: run on a copy of his nurse file\nRESULT 0/0 passed"); sys.stdout.flush()
        os._exit(0)
    pb, ops = addon.props_bl, addon.operators
    ctx, scene = bpy.context, bpy.context.scene
    her, grub = bpy.data.objects["HumanFemale VCO"], bpy.data.objects["Xenogrub Rig"]
    out = tempfile.mkdtemp(prefix="ssf_props_", dir=scratch)

    # Clips before any prop, to compare.
    def clip(rig, label):
        scene.ssf_export_target = top_of(rig).name
        path, _n = ops.write_clip(ctx, top_of(rig), out, label)
        return nodes_of(path)

    scene.frame_set(1)
    her_before, grub_before = clip(her, "her_before"), clip(grub, "grub_before")

    scene.ssf_prop_preset = 'PUMP'
    r1 = bpy.ops.scene_forge.import_prop()
    r2 = bpy.ops.scene_forge.import_prop()
    pumps = [o for o in pb.props_in(scene) if o.get(pb.PROP_KEY, "").endswith("oxygenrescuemask01.nif")]
    check("two pumps import from the game's archives", r1 == r2 == {'FINISHED'} and len(pumps) == 2,
          [p.name for p in pumps])
    check("each pump has its own OSF id", sorted(p[pb.ID_KEY] for p in pumps) == ["pump", "pump2"])
    meshes = [o for o in pumps[0].children_recursive if o.type == 'MESH']
    dims = max(max(o.dimensions) for o in meshes)
    check("the pump is life-size (its biggest piece 5 to 30 cm)", 0.05 < dims < 0.30, f"{dims:.3f} m")
    check("its pieces cannot be clicked; the root can", all(o.hide_select for o in meshes) and not pumps[0].hide_select)
    scene.ssf_prop_preset = 'CHAIR_WOOD'
    check("a wooden chair imports", bpy.ops.scene_forge.import_prop() == {'FINISHED'})
    chair = next(o for o in pb.props_in(scene) if o.get(pb.ROLE_KEY) == 'REFERENCE')
    check("the chair stands at the scene origin", chair.matrix_world.translation.length < 1e-6)
    names = [i[0] for i in addon.utils.get_scene_root_objects(None, ctx)]
    check("props are not in the Target list", not any(n.startswith("Prop ") for n in names), names)
    scene.ssf_prop_pick, scene.ssf_prop_rig, scene.ssf_prop_bone = chair, her, "C_Head"
    check("the chair refuses a bone", bpy.ops.scene_forge.attach_prop() == {'CANCELLED'} and chair.parent is None)

    # Pump 1 on her nipple bone, onto the bone.
    p1, p2 = sorted(pumps, key=lambda o: o[pb.ID_KEY])
    scene.ssf_prop_pick, scene.ssf_prop_rig, scene.ssf_prop_bone, scene.ssf_prop_bone2 = p1, her, "L_Breast", ""
    if "L_Breast" not in her.pose.bones:
        scene.ssf_prop_bone = "L_Pecs"
    scene.ssf_prop_snap = True
    check("pump on her breast bone", bpy.ops.scene_forge.attach_prop() == {'FINISHED'} and p1.parent is her)
    bone = scene.ssf_prop_bone
    d = (p1.matrix_world.translation - pb.bone_world(her, bone).translation).length * 1000
    check("On the bone: the pump sits on the bone's head", d < 0.01, f"{d:.4f} mm")
    # It rides the bone through her animation.
    worst = 0.0
    rel0 = pb.bone_world(her, bone).inverted() @ p1.matrix_world
    for f in (1, 20, 40, 60, 79):
        scene.frame_set(f)
        rel = pb.bone_world(her, bone).inverted() @ p1.matrix_world
        worst = max(worst, (rel.translation - rel0.translation).length * 1000)
    check("it rides the bone at every frame", worst < 0.01, f"{worst:.4f} mm")
    # He moves it: the offset is his.
    scene.frame_set(1)
    p1.location.x += 0.02
    ctx.view_layer.update()
    pos, rot, scale = pb.offset_of(p1)
    check("moved 2 cm along the bone's X: the offset says so", abs(pos[0] - 0.02) < 1e-3 and abs(pos[1]) < 1e-3, pos)
    pid, entry = pb.osf_entry(p1)
    check("its OSF entry names the bone and the offset",
          pid == "pump" and entry["attachmentNode"] == bone and entry["position"] == pos and "rotation" in entry, entry)

    # Pump 2 on the grub's mouth midpoint (keeps its rotation, lands on the midpoint).
    scene.ssf_prop_pick, scene.ssf_prop_rig, scene.ssf_prop_bone, scene.ssf_prop_bone2 = p2, grub, "L_Mouth1", "R_Mouth1"
    scene.ssf_prop_snap = False
    rot_before = p2.matrix_world.to_quaternion()
    check("pump on the grub's mouth (halfway)", bpy.ops.scene_forge.attach_prop() == {'FINISHED'}
          and p2.parent is grub and p2.parent_bone == "L_Mouth1")
    mid = (pb.bone_world(grub, "L_Mouth1").translation + pb.bone_world(grub, "R_Mouth1").translation) * 0.5
    d = (p2.matrix_world.translation - mid).length * 1000
    check("halfway: it starts on the midpoint, rotation kept",
          d < 0.01 and rot_before.rotation_difference(p2.matrix_world.to_quaternion()).angle < 1e-5, f"{d:.4f} mm")
    check("the OSF entry rides L_Mouth1 with the midpoint as offset",
          pb.osf_entry(p2)[1]["attachmentNode"] == "L_Mouth1" and max(abs(v) for v in pb.osf_entry(p2)[1]["position"]) > 0.001)

    # The Scene Builder writes both pumps, each on its actor's role.
    sd = scene.ssf_scene
    addon.scene_bl.new_scene(sd)
    sd.roles[0].race_pick = 'HUMAN'
    bpy.ops.scene_forge.role_add()
    sd.scene_id = "ff/nurse_props_test"
    for st in sd.stages:
        for c in st.clips:
            c.path = "OSF/Anims/x.gltf"
    out_scene, notes, problems = addon.scene_bl.gather(ctx)
    acts = out_scene.get("action", [])
    att = {a["prop"]: a for a in acts if a["type"] == "osf.prop.attach"}
    check("Scene Builder: both pumps attach, each on its actor's role",
          att.get("pump", {}).get("role") == "human" and att.get("pump2", {}).get("role") == "xeno"
          and att["pump"]["attachmentNode"] == bone and att["pump2"]["attachmentNode"] == "L_Mouth1",
          {k: (v.get("role"), v["attachmentNode"]) for k, v in att.items()})
    check("Scene Builder: the pump's form is the vanilla mask item, written inline",
          att["pump"]["source"] == {"form": "Starfield.esm|0x0000A4D3"})
    check("Scene Builder: each is destroyed on exit",
          sorted(a["prop"] for a in acts if a["type"] == "osf.prop.destroy" and a.get("at") == "exit") == ["pump", "pump2"])
    check("Scene Builder: the chair is never written", not any("chair" in a["prop"] for a in acts))
    check("Scene Builder: no problems from the props", not [p for p in problems if "prop" in p.lower()], problems)
    # 2.5.50 (review): a prop without a form is a problem, so the scene is not written.
    p2[pb.FORM_KEY] = ""
    _o, _n, problems2 = addon.scene_bl.gather(ctx)
    check("a prop with no Form: the Scene Builder refuses (a problem naming it)",
          any("pump2" in p and "Form" in p for p in problems2), problems2)
    p2[pb.FORM_KEY] = "not a form"
    check("a Form that is not Plugin.esm|0xHEX: refused", any("pump2" in p for p in addon.scene_bl.gather(ctx)[2]))
    p2[pb.FORM_KEY] = "FertilityFramework.esm|0x0000097C"
    _o, _n, problems3 = addon.scene_bl.gather(ctx)
    check("FF's own pump form is taken", not [p for p in problems3 if "prop" in p.lower()]
          and next(a for a in _o["action"] if a.get("prop") == "pump2" and a["type"] == "osf.prop.attach")["source"]
          == {"form": "FertilityFramework.esm|0x0000097C"}, problems3)
    scene.ssf_scene_write_props = False
    check("Write props off: no prop action", not addon.scene_bl.gather(ctx)[0].get("action"))
    scene.ssf_scene_write_props = True

    # Clips: no prop in them; the same nodes as before plus the carrying bone's channels.
    her_after, grub_after = clip(her, "her_after"), clip(grub, "grub_after")
    check("her clip has no prop object and no new mesh",
          not any("prop" in n.lower() or "mask" in n.lower() or "tank" in n.lower() for n in her_after[0])
          and her_after[1] == her_before[1], [n for n in her_after[0] if n not in her_before[0]])
    check("the grub's clip has no prop object and no new mesh",
          not any("prop" in n.lower() or "mask" in n.lower() or "tank" in n.lower() for n in grub_after[0])
          and grub_after[1] == grub_before[1], [n for n in grub_after[0] if n not in grub_before[0]])
    extra = sorted(set(grub_after[0]) - set(grub_before[0]))
    check("the grub's clip adds at most the carrying bone", extra in ([], ["L_Mouth1"]), extra)
    check("the props still ride their bones after the exports", p1.parent is her and p2.parent_bone == "L_Mouth1")
    check("names unchanged after the exports", {o.name for o in pb.props_in(scene)} == {"Prop pump", "Prop pump2", "Prop chair"},
          [o.name for o in pb.props_in(scene)])

    # Detach keeps where it is; Copy OSF Entry fills the clipboard.
    w = p2.matrix_world.copy()
    bpy.ops.scene_forge.detach_prop(prop_name=p2.name)
    check("detach: off the bone, where it was", p2.parent is None and (p2.matrix_world.translation - w.translation).length < 1e-6)
    check("copy OSF entry", bpy.ops.scene_forge.copy_prop_osf(prop_name=p1.name) == {'FINISHED'})
    # 2.5.51: no form, no entry (the game rejects an empty source.form)
    keep_form = p1.get(pb.FORM_KEY, "")
    bpy.context.window_manager.clipboard = "untouched"
    cb_works = bpy.context.window_manager.clipboard == "untouched"   # headless may have none
    p1[pb.FORM_KEY] = ""
    r_empty = bpy.ops.scene_forge.copy_prop_osf(prop_name=p1.name)
    p1[pb.FORM_KEY] = "not a form"
    r_bad = bpy.ops.scene_forge.copy_prop_osf(prop_name=p1.name)
    p1[pb.FORM_KEY] = keep_form
    check("copy OSF entry with no form, or a bad one: refused, clipboard untouched",
          r_empty == {'CANCELLED'} and r_bad == {'CANCELLED'} and (not cb_works or bpy.context.window_manager.clipboard == "untouched"),
          (r_empty, r_bad))

    # Saved and reopened.
    path = os.path.join(out, "again.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
    bpy.ops.wm.open_mainfile(filepath=path)
    again = bpy.data.objects["Prop pump"]
    check("saved and reopened: the pump still rides her bone", again.parent_bone == bone and again.get(pb.ID_KEY) == "pump")


try:
    main()
except Exception:
    traceback.print_exc()
    check("no exception", False)
print(f"RESULT {sum(results)}/{len(results)} passed")
sys.stdout.flush()
os._exit(0 if results and all(results) else 1)
