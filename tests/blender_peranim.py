"""Headless Blender 3.6 test: a Bone Track link acts only in the animation it was made in (2.5.47).

His words (12-17), with his links made on the Loop: "If I switch back to the start or to the new
end, will this break?" Then: "build the per-animation links".

Run on a copy of his file saved with his links on the Loop (never his file itself):
    blender.exe -b --factory-startup <copy of xenogrub_nurse_1.blend> --python tests/blender_peranim.py
- Reopened with the add-on on, links from 2.5.46 (no animation stored) take the animation each
  rig plays (his Loop).
- On the Loop the links act; on Start they are off: both rigs show exactly their own Start.
- Start's clips carry nothing of the links (her clip holds no TF_ bone); the Loop's clips do.
- His tick still turns a link off in its own animation; a link made on Start acts on Start.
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


def heads(rig):
    return {p.name: (rig.matrix_world @ p.head).copy() for p in rig.pose.bones}


def worst(a, b):
    return max((a[n] - b[n]).length for n in a) * 1000.0


def main():
    scratch = os.environ.get("LOCALAPPDATA", "")
    if "temp" not in scratch.lower() and "scratch" not in scratch.lower():
        print("SKIP: LOCALAPPDATA must point at a scratch folder"); sys.stdout.flush()
        os._exit(0)
    if not bpy.data.filepath:
        print("SKIP: run on a copy of his file\nRESULT 0/0 passed"); sys.stdout.flush()
        os._exit(0)
    addon = load_addon()
    addon.register()
    gb = [m for m in addon_utils.modules() if getattr(m, "bl_info", {}).get("name") == addon.vco_import.GB_NAME]
    if gb:
        addon_utils.enable(gb[0].__name__, default_set=True)
    tr, ops = addon.track_bl, addon.operators
    out = tempfile.mkdtemp(prefix="ssf_peranim_", dir=scratch)
    # Reopen with the add-on on, as when he opens his file.
    bpy.ops.wm.open_mainfile(filepath=bpy.data.filepath)
    ctx, scene = bpy.context, bpy.context.scene
    her, grub = bpy.data.objects["HumanFemale VCO"], bpy.data.objects["Xenogrub Rig"]
    links = {(r.name, pb.name): pb for r, pb, _c in tr.links(scene)}
    if not links:
        print("SKIP: this copy has no Bone Track links\nRESULT 0/0 passed"); sys.stdout.flush()
        os._exit(0)
    stamped = {k: pb.get(tr.ACTION_PROP, "") for k, pb in links.items()}
    check("opened: each link from before takes the animation its rig plays",
          all(v == (her if k[0] == her.name else grub).animation_data.action.name for k, v in stamped.items()), stamped)
    loop_her, loop_grub = her.animation_data.action, grub.animation_data.action
    start_her, start_grub = bpy.data.actions["xenogrub_nurse_1_start"], bpy.data.actions["xenogrub_nurse_1_start_x"]
    cons = [c for _r, _pb, c in tr.links(scene)]

    def own_vs_linked(frames):
        """Worst difference between the view and the view with every link muted (mm)."""
        gap = 0.0
        for f in frames:
            scene.frame_set(f)
            a = {r.name: heads(r) for r in (her, grub)}
            for c in cons:
                c.mute = True
            ctx.view_layer.update()
            b = {r.name: heads(r) for r in (her, grub)}
            for c in cons:
                c.mute = False
            ctx.view_layer.update()
            gap = max(gap, max(worst(a[n], b[n]) for n in a))
        return gap

    g = own_vs_linked((1, 40, 79))
    check("on the Loop the links act (the view differs from the view without them)", g > 1.0, f"{g:.1f} mm")
    # His switch: Start on both rigs, as in the Action Editor (the update handler turns links off).
    her.animation_data.action, grub.animation_data.action = start_her, start_grub
    tr._on_update(scene)
    ctx.view_layer.update()
    check("on Start every link is off (influence 0), his ticks untouched",
          all(c.influence == 0.0 and not c.mute for c in cons), [(c.influence, c.mute) for c in cons])
    g = own_vs_linked((1, 60, 120, 180))
    check("on Start both rigs show exactly their own Start", g < 0.001, f"{g:.4f} mm")

    def tf_nodes(rig, label):
        scene.ssf_export_target = top_of(rig).name
        path, _n = ops.write_clip(ctx, top_of(rig), out, label)
        g_ = json.load(open(path, encoding="utf-8"))
        return sorted(n.get("name", "") for n in g_["nodes"] if n.get("name", "").startswith("TF_"))

    check("her Start clip holds no physics bone (the nipple link is off there)", tf_nodes(her, "her_start") == [])
    tf_nodes(grub, "grub_start")
    check("after Start's exports the links are still off on Start", all(c.influence == 0.0 for c in cons))
    # Back to the Loop: on again, and the Loop's clip carries the nipple.
    her.animation_data.action, grub.animation_data.action = loop_her, loop_grub
    tr._on_update(scene)
    ctx.view_layer.update()
    check("back on the Loop every link is on again", all(c.influence == 1.0 for c in cons))
    check("her Loop clip holds the linked nipple and its physics parent",
          tf_nodes(her, "her_loop") == ["TF_Breast_Lower_L", "TF_Nipple_L"])
    # A clip written while another animation was last shown still syncs (no handler run between).
    her.animation_data.action, grub.animation_data.action = start_her, start_grub
    check("written straight after switching to Start (no update in between): no physics bone",
          tf_nodes(her, "her_start2") == [])
    her.animation_data.action, grub.animation_data.action = loop_her, loop_grub
    tr._on_update(scene)
    # His tick still works inside its own animation.
    nip = next(c for r, pb, c in tr.links(scene) if pb.name == "TF_Nipple_L")
    nip.mute = True
    check("ticked off on the Loop: her Loop clip holds no physics bone", tf_nodes(her, "her_loop_off") == [])
    nip.mute = False
    # A link made on Start acts on Start, not on the Loop.
    her.animation_data.action = start_her
    tr._on_update(scene)
    scene.frame_set(90)
    pre = heads(her)
    con = tr.link(ctx, her, "C_Head", grub, "C_Head", 'MOVE')
    check("a link made on Start remembers Start", her.pose.bones["C_Head"].get(tr.ACTION_PROP) == start_her.name)
    check("made on Start: nothing moves", worst(pre, heads(her)) < 0.01, f"{worst(pre, heads(her)):.4f} mm")
    check("made on Start: on there", con.influence == 1.0)
    her.animation_data.action = loop_her
    tr._on_update(scene)
    check("made on Start: off on the Loop", con.influence == 0.0)
    tr.unlink(her, "C_Head")
    # Saved and reopened: the remembered animations stay.
    path = os.path.join(out, "again.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
    bpy.ops.wm.open_mainfile(filepath=path)
    again = {(r.name, pb.name): pb.get(tr.ACTION_PROP, "") for r, pb, _c in tr.links(bpy.context.scene)}
    check("saved and reopened: each link still remembers its animation", again == stamped, again)

    # 2.5.49 (review): a renamed animation keeps its links; a link whose animation is gone says so.
    scene = bpy.context.scene
    her = bpy.data.objects["HumanFemale VCO"]
    loop = her.animation_data.action
    nip = her.pose.bones["TF_Nipple_L"]
    con = nip.constraints[tr.TRACK]
    loop.name = "nurse_loop_renamed"
    tr._on_update(scene)
    check("renamed: the link follows its animation and stays on",
          nip.get(tr.ACTION_PROP) == "nurse_loop_renamed" and con.influence == 1.0, (nip.get(tr.ACTION_PROP), con.influence))
    check("renamed: no warning", tr.missing_action(nip) == "")
    # Review question: does the pointer count as a user of the animation? (Reported, not judged.)
    users_with = loop.users
    ref = nip[tr.ACTION_REF]
    del nip[tr.ACTION_REF]
    users_without = loop.users
    print(f"INFO action users with the link's pointer {users_with}, without {users_without}")
    sys.stdout.flush()
    nip[tr.ACTION_PROP] = "an_animation_deleted"
    tr._on_update(scene)
    check("an animation no longer in the file: the link warns and is off",
          tr.missing_action(nip) == "an_animation_deleted" and con.influence == 0.0)


try:
    main()
except Exception:
    traceback.print_exc()
    check("no exception", False)
print(f"RESULT {sum(results)}/{len(results)} passed")
sys.stdout.flush()
os._exit(0 if results and all(results) else 1)
