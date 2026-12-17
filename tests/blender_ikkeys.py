"""Headless Blender 3.6 test: a pose keyed with the IK on is never lost (2.5.30, his crouch of 12-15).
Needs VCO and Starfield Geometry Bridge on this machine; skips with a note if either is missing.
Run with LOCALAPPDATA pointed at a scratch folder:
  "C:\\Program Files\\Blender Foundation\\Blender 3.6\\blender.exe" -b --factory-startup
      --python tests/blender_ikkeys.py
A VCO Female (IK Legs and Arms, a crouch keyed on 1 and 40) and a Xenogrub (IK Body Curve).
Checks:
- Remove IK Body Curve on the grub leaves her handle keys alone (2.5.27 wiped every SSF_IK_
  curve of the file) and the reverse;
- keying only her body on a frame (as I with the body bones picked) keys her handles there
  too, as they stand;
- an animation whose handles are not keyed on its keyed frames: the IK box says
  "IK handles are not keyed: your pose is not saved"; one click keys them on every keyed
  frame as the view shows them, the pose then survives a handle moved on another frame,
  and the line goes.
Prints one PASS/FAIL line per check and exits 1 on any failure.
"""
import importlib.util
import os
import sys
import traceback

import addon_utils
import bpy
from mathutils import Vector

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


def handle_curves(action, prefix_names):
    return sorted({fc.data_path.split('"')[1] for fc in action.fcurves
                   if fc.data_path.startswith('pose.bones["') and fc.data_path.split('"')[1] in prefix_names})


def main():
    scratch = os.environ.get("LOCALAPPDATA", "")
    if "Temp" not in scratch and "tmp" not in scratch.lower():
        print("SKIP: LOCALAPPDATA must point at a scratch folder (folders.json is written there)")
        return
    sys.path.append(os.path.join(os.environ["APPDATA"], "Blender Foundation", "Blender", "3.6", "scripts", "addons"))
    sys.path.insert(0, REPO)
    addon = load_addon()
    addon.register()
    ik, ikb, ui = addon.ikrig, addon.ik_bl, addon.ui
    from ui_recorder import Recorder
    gb = [m for m in addon_utils.modules() if getattr(m, "bl_info", {}).get("name") == addon.vco_import.GB_NAME]
    try:
        addon.vco.find_vco()
    except addon.vco.VcoError as err:
        print("SKIP no VCO:", err)
        return
    if not gb:
        print("SKIP no Geometry Bridge")
        return
    addon_utils.enable(gb[0].__name__, default_set=True)
    ctx = bpy.context
    scene = ctx.scene
    scene.render.fps = 24

    def imp(race, model, sub=None):
        scene.ssf_selected_race = race
        if sub:
            scene.ssf_selected_subfolder = sub
        scene.ssf_selected_model = model
        before = set(bpy.data.objects)
        bpy.ops.scene_forge.import_model()
        return next(o for o in bpy.data.objects if o not in before and o.parent is None)

    def mode_object():
        if ctx.object is not None and ctx.object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

    her = imp("Human", "vco:VCO_F", "Female")
    arm = addon.utils.find_armature_in_hierarchy(her)
    scene.ssf_export_target = her.name
    ctx.view_layer.objects.active = arm
    bpy.ops.scene_forge.new_animation('EXEC_DEFAULT', name="xenogrub_carry_1", start='CURRENT', frames=140)
    mode_object()
    bpy.ops.scene_forge.ik_add()
    mode_object()
    pb = arm.pose.bones
    act = arm.animation_data.action
    lf, rf = ik.target_name(ik.LIMBS[0]), ik.target_name(ik.LIMBS[1])
    # The crouch, keyed the way he does: the handles moved, every shown bone keyed.
    for f, (drop, spread) in ((1, (0.0, 0.0)), (40, (0.35, 0.15))):
        scene.frame_set(f)
        pb["COM"].location = Vector((0, 0, -drop))
        pb[lf].location = Vector((spread, 0, 0))
        pb[rf].location = Vector((-spread, 0, 0))
        for p in pb:
            if not p.bone.hide:
                p.keyframe_insert("location", frame=f)
                p.keyframe_insert("rotation_quaternion", frame=f)
    ctx.view_layer.update()
    her_controls = {b.name for b in arm.data.bones if ik.is_control(b.name)}
    before = handle_curves(act, her_controls)

    def feet(frame):
        scene.frame_set(frame)
        return [(arm.matrix_world @ pb[n].head).copy() for n in ("L_Foot", "R_Foot", "COM")]
    crouch = feet(40)

    grub = imp("LarvaA", "Grub.gltf")
    g = addon.utils.find_armature_in_hierarchy(grub)

    # His clicks of 12-15, from the same start each time: Remove then Add with a second rig in
    # the file and the Target on either rig. 2.5.27, sequence "grub": her IK stays on, her 20
    # handle curves go, the crouch is 200 mm off, her bone keys alone 538 mm off.
    snap0 = os.path.join(os.environ["LOCALAPPDATA"], "ikkeys_snap0.blend")
    names0 = (her.name, arm.name, grub.name, g.name, act.name)
    bpy.ops.wm.save_as_mainfile(filepath=snap0, copy=True)
    want = {f: feet(f) for f in (1, 40)}

    def sequence(label, steps):
        nonlocal ctx, scene, her, arm, grub, g, pb, act
        bpy.ops.wm.open_mainfile(filepath=snap0)
        ctx = bpy.context
        scene = ctx.scene
        her, arm, grub, g = (bpy.data.objects[n] for n in names0[:4])
        pb = arm.pose.bones
        act = bpy.data.actions[names0[4]]
        # a second animation of hers (New Animation with IK on), then back to the crouch
        scene.ssf_export_target = her.name
        ctx.view_layer.objects.active = arm
        scene.frame_set(1)
        bpy.ops.scene_forge.new_animation('EXEC_DEFAULT', name="carry_2", start='CURRENT', frames=30,
                                          target_only=True)   # this actor only (2.5.41: the default is every actor)
        mode_object()
        second = arm.animation_data.action
        arm.animation_data.action = act
        for who, what in steps:
            rig = arm if who == "her" else g
            scene.ssf_export_target = (her if who == "her" else grub).name
            ctx.view_layer.objects.active = rig
            r = (bpy.ops.scene_forge.ik_add if what == "add" else bpy.ops.scene_forge.ik_remove)()
            mode_object()
            if r != {'FINISHED'}:
                check(f"{label}: {what} on {who} runs", False, r)
        arm.animation_data.action = act
        gap = max((a - b).length for f in want for a, b in zip(feet(f), want[f]))
        unkeyed = {a.name: ik.unkeyed_handle_frames(arm, a) for a in (act, second)}
        check(f"{label}: her IK on, every handle keyed on every keyed frame of both her animations, "
              f"crouch within 0.5 mm (the Add/Remove bound)", ik.has_controls(arm) and not any(unkeyed.values()) and gap < 0.0005,
              (round(gap * 1000, 4), unkeyed))

    sequence("Target grub: Add, Remove, Add (his clicks)", [("grub", "add"), ("grub", "remove"), ("grub", "add")])
    sequence("Target her: Remove, Add; then the grub's Add", [("her", "remove"), ("grub", "add"), ("her", "add")])
    sequence("grub Add; Target her: Remove, Add", [("grub", "add"), ("her", "remove"), ("her", "add")])
    sequence("Target her: Remove, Add, with the grub's IK on: then the grub's Remove",
             [("grub", "add"), ("her", "remove"), ("her", "add"), ("grub", "remove")])
    bpy.ops.wm.open_mainfile(filepath=snap0)
    ctx = bpy.context
    scene = ctx.scene
    her, arm, grub, g = (bpy.data.objects[n] for n in names0[:4])
    pb = arm.pose.bones
    act = bpy.data.actions[names0[4]]

    scene.ssf_export_target = grub.name
    ctx.view_layer.objects.active = g
    bpy.ops.scene_forge.new_animation('EXEC_DEFAULT', name="COMAction", start='CURRENT', frames=60,
                                          target_only=True)   # this actor only (2.5.41: the default is every actor)
    mode_object()
    bpy.ops.scene_forge.ik_add()
    mode_object()
    gact = g.animation_data.action
    grub_controls = {b.name for b in g.data.bones if ik.is_control(b.name)}
    g_before = handle_curves(gact, grub_controls)
    r = bpy.ops.scene_forge.ik_remove()
    mode_object()
    check("Remove IK Body Curve on the grub leaves her handle keys (2.5.27 wiped them: 20 -> 0)",
          r == {'FINISHED'} and handle_curves(act, her_controls) == before and len(before) >= 8,
          (len(before), len(handle_curves(act, her_controls))))
    check("... and her crouch on frame 40 is still there", max((a - b).length for a, b in zip(feet(40), crouch)) < 1e-5)
    bpy.ops.scene_forge.ik_add()
    mode_object()
    g_before = handle_curves(gact, grub_controls)
    scene.ssf_export_target = her.name
    ctx.view_layer.objects.active = arm
    keep_action = act
    # Removing hers (on a copy of the state) leaves the grub's.
    snap = os.path.join(os.environ["LOCALAPPDATA"], "ikkeys_snap.blend")
    bpy.ops.wm.save_as_mainfile(filepath=snap, copy=True)
    r = bpy.ops.scene_forge.ik_remove()
    mode_object()
    check("Remove IK Legs and Arms on her leaves the grub's handle keys",
          r == {'FINISHED'} and handle_curves(gact, grub_controls) == g_before and g_before, len(g_before))
    arm_name, act_name, her_name = arm.name, keep_action.name, her.name
    bpy.ops.wm.open_mainfile(filepath=snap)
    ctx = bpy.context
    scene = ctx.scene
    arm = bpy.data.objects[arm_name]
    pb = arm.pose.bones
    act = bpy.data.actions[act_name]
    ctx.view_layer.objects.active = arm

    # Keying only her body on frame 20 keys the handles there, as they stand.
    scene.frame_set(20)
    pb[rf].location = pb[rf].location + Vector((0.0, 0.1, 0.0))
    ctx.view_layer.update()
    want = pb[rf].location.copy()
    pb["COM"].keyframe_insert("location", frame=20)
    ctx.view_layer.update()
    keyed = ik._key_frames_of(act, set(ik.handle_names(arm)))
    check("keying only her body on frame 20 keys every handle there too",
          all(20 in keyed.get(h, ()) for h in ik.handle_names(arm)),
          {h: sorted(v) for h, v in keyed.items()})
    fc = act.fcurves.find(f'pose.bones["{rf}"].location', index=1)
    check("... with the value the handle had (her pose is saved)", fc and abs(fc.evaluate(20) - want.y) < 1e-6,
          (fc.evaluate(20) if fc else None, want.y))

    # An animation whose handles were never keyed (as his autosave): the box says so.
    with ik.quiet():
        for c in [c for c in act.fcurves if c.data_path.startswith('pose.bones["SSF_IK')]:
            act.fcurves.remove(c)
    scene.frame_set(1)
    shown = {f: feet(f) for f in (1, 20, 40)}
    scene.ssf_export_target = her_name
    holder = type("P", (), {})()
    holder.layout = Recorder()
    ui.SSF_PT_Panel.draw(holder, ctx)
    log = holder.layout.log
    check("the IK box says: IK handles are not keyed: your pose is not saved, with the fix",
          ("label", "IK handles are not keyed: your pose is not saved") in log
          and any(e[0] == "operator" and e[1] == "scene_forge.ik_key_as_shown" for e in log),
          [e for e in log if e[0] == "label" and "IK" in e[1]])
    r = bpy.ops.scene_forge.ik_key_as_shown()
    after = {f: feet(f) for f in (1, 20, 40)}
    check("one click keys them on every keyed frame as the view showed (nothing moves)",
          r == {'FINISHED'} and not ik.unkeyed_handle_frames(arm)
          and max((a - b).length for f in shown for a, b in zip(shown[f], after[f])) < 1e-6,
          ik.unkeyed_handle_frames(arm))
    scene.frame_set(40)
    pb[lf].location = pb[lf].location + Vector((0.3, 0.0, 0.0))     # moved, not keyed
    ctx.view_layer.update()
    scene.frame_set(1)
    check("the saved pose survives a handle moved (unkeyed) on another frame",
          max((a - b).length for a, b in zip(feet(1), shown[1])) < 1e-6)
    holder.layout = Recorder()
    ui.SSF_PT_Panel.draw(holder, ctx)
    check("the line is gone", ("label", "IK handles are not keyed: your pose is not saved") not in holder.layout.log)


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)
passed = sum(results)
print(f"IKKEYS {'PASS' if results and all(results) else 'FAIL'}: {passed} passed, {len(results) - passed} failed")
sys.stdout.flush()
os._exit(0 if results and all(results) else 1)
