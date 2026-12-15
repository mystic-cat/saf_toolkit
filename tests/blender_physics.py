"""Headless Blender 3.6 test: clips leave the physics bones to the game (2.5.34).
Needs VCO and Starfield Geometry Bridge; skips with a note if either is missing.
- New Animation and applying a pose key no TF_ physics and no helper bones;
- a file whose every bone is keyed (as 2.5.33 made them) exports only the body: no TF_, no helper
  channel, no face channel when the face is held, the face bone he moved kept; body keys unchanged;
- Animate Physics Bones on: TF_ channels written, the check only warns;
- check_clips fails a clip with TF_ channels.
"""
import importlib.util
import json
import math
import os
import sys
import tempfile
import traceback

import addon_utils
import bpy
from mathutils import Quaternion, Vector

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



def chans(path):
    with open(path, "r", encoding="utf-8") as fh:
        g = json.load(fh)
    return g, {g["nodes"][c["target"]["node"]]["name"] for c in g["animations"][0]["channels"]}


def main():
    scratch = os.environ.get("LOCALAPPDATA", "")
    if "Temp" not in scratch and "tmp" not in scratch.lower():
        print("SKIP: LOCALAPPDATA must point at a scratch folder")
        return
    sys.path.append(os.path.join(os.environ["APPDATA"], "Blender Foundation", "Blender", "3.6", "scripts", "addons"))
    sys.path.insert(0, REPO)
    addon = load_addon()
    addon.register()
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
    scene.render.fps = 30
    out_dir = tempfile.mkdtemp(prefix="ssf_physics_")
    scene.ssf_selected_race = "Human"
    scene.ssf_selected_subfolder = "Female"
    scene.ssf_selected_model = "vco:VCO_F"
    bpy.ops.scene_forge.import_model()
    top = next(o for o in bpy.data.objects if o.parent is None and addon.utils.find_armature_in_hierarchy(o))
    rig = addon.utils.find_armature_in_hierarchy(top)
    bones = rig.data.bones
    tf = {b.name for b in bones if b.name.startswith("TF_")}
    helpers = {b.name for b in bones if addon.utils.is_helper_bone(b)}
    face = {b.name for b in bones if b.name.startswith("faceBone_")}
    check("her rig has physics, helper and face bones", len(tf) == 80 and len(helpers) >= 68 and len(face) == 46,
          (len(tf), len(helpers), len(face)))

    def target():
        if ctx.object is not None and ctx.object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        scene.ssf_export_target = top.name
        ctx.view_layer.objects.active = rig

    def keyed(frame):
        return {fc.data_path.split('"')[1] for fc in rig.animation_data.action.fcurves
                if any(int(k.co.x) == frame for k in fc.keyframe_points)}
    target()
    scene.frame_set(1)
    bpy.ops.scene_forge.new_animation('EXEC_DEFAULT', name="drain_test", start='CURRENT', frames=30)
    k1 = keyed(1)
    check("New Animation keys no physics and no helper bone", not (k1 & tf) and not (k1 & helpers) and "COM" in k1,
          (len(k1 & tf), len(k1 & helpers)))
    scene.frame_set(15)
    basis = {p.name: p.matrix_basis.copy() for p in rig.pose.bones}
    addon.poselib_bl.apply_basis(ctx, rig, basis, key=True)
    k15 = keyed(15)
    check("applying a pose keys no physics and no helper bone", not (k15 & tf) and not (k15 & helpers) and "COM" in k15)

    # A file as 2.5.33 made it: every bone keyed, the physics held still; one face bone moved.
    pb = rig.pose.bones
    moved_face = "faceBone_C_Chin" if "faceBone_C_Chin" in pb else sorted(face)[0]
    for f, a in ((1, 0.0), (30, 1.0)):
        scene.frame_set(f)
        pb["C_Spine2"].rotation_quaternion = Quaternion((1, 0, 0), 0.3 * a)
        pb[moved_face].rotation_quaternion = Quaternion((1, 0, 0), 0.2 * a)
        for p in pb:
            if not p.name.startswith("SSF_"):
                p.keyframe_insert("location", frame=f)
                p.keyframe_insert("rotation_quaternion", frame=f)
    ctx.view_layer.update()
    k30 = keyed(30)
    check("(the test file keys every bone, as 2.5.33 files have them)", tf <= k30 and helpers <= k30)
    for keep in (False, True):
        target()
        scene.ssf_custom_export_path = os.path.join(out_dir, "keep" if keep else "plain")
        os.makedirs(scene.ssf_custom_export_path, exist_ok=True)
        scene.ssf_clip_naming = 'OWN'
        scene.ssf_export_filename = "drain_test_f_vco"
        scene.ssf_clip_keep_physics = keep
        r = bpy.ops.scene_forge.export_clip()
        path = os.path.join(scene.ssf_custom_export_path, "drain_test_f_vco.gltf")
        g, names = chans(path) if os.path.exists(path) else ({}, set())
        if not keep:
            check("Export OSF Clip leaves out every physics and helper bone though all are keyed",
                  r == {'FINISHED'} and not (names & tf) and not (names & helpers), (len(names & tf), len(names & helpers)))
            nn = {n.get("name") for n in g.get("nodes", [])}
            check("... and the file has no node at all for a TF_ bone or the four twist helpers (OSF would hold them)",
                  not (nn & tf) and not (nn & set(addon.clipfix.GAME_DRIVEN_NODES)), len(nn & tf))
            check("... leaves out the face held still, keeps the face bone he moved",
                  moved_face in names and not ((names & face) - {moved_face}), sorted(names & face)[:4])
            check("... keeps the body (COM, C_Spine2, the feet) and the other nodes of the skeleton",
                  {"COM", "C_Spine2", "L_Foot"} <= names and len(g["nodes"]) >= len(bones) - len(tf) - 4)
            plain = g
        else:
            check("Animate Physics Bones on: the physics bones are written, the export goes through (a warning only)",
                  r == {'FINISHED'} and tf <= names, len(names & tf))
            problems, warnings = addon.clipfix.check_gltf(g)
            check("... and check_clips fails such a clip", any("TF_ physics" in p for p in problems), problems)
    sys.path.insert(0, os.path.join(REPO, "tools"))
    import check_clips

    class Out:
        text = ""

        def write(self, t):
            Out.text += t
    checked, failed = check_clips.check([os.path.join(out_dir, "plain")], out=Out())
    check("the plain clip passes check_clips", checked == 1 and failed == 0, Out.text.strip()[-200:])
    scene.ssf_clip_keep_physics = False


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)
passed = sum(results)
print(f"PHYSICS {'PASS' if results and all(results) else 'FAIL'}: {passed} passed, {len(results) - passed} failed")
sys.stdout.flush()
os._exit(0 if results and all(results) else 1)
