"""Headless Blender 3.6 test of the Size list (2.5.38).
- every stage FF uses is in the list with FF's size (StageScale: Xenogrub 0.60/0.75/0.90,
  Heatleech 0.50/0.67/0.83, Terrormorph and every other species 0.20/0.47/0.73, Adult 1.00);
- every row has its own fixed number, and the rows 2.5.37 had keep theirs (Xenogrub 0-2,
  Adult 3, Custom 4), so a .blend saved with 2.5.37 opens with the same choice;
- Set Size shows the Target at the row's size, the IK box and panel draw with every row.
Run: blender -b --factory-startup --python tests/blender_sizes.py
"""
import importlib.util
import os
import sys
import tempfile
import traceback

import bpy

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tests"))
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
    return mod


# The Size list as 2.5.37 registered it: no numbers given, so Blender numbered the rows by place.
OLD_ITEMS = [
    ("XENO_NEWBORN", "Xenogrub Newborn (0.60)", "Scale 0.60"),
    ("XENO_JUVENILE", "Xenogrub Juvenile (0.75)", "Scale 0.75"),
    ("XENO_ADOLESCENT", "Xenogrub Adolescent (0.90)", "Scale 0.90"),
    ("ADULT", "Adult / full size (1.00)", "Scale 1.00"),
    ("CUSTOM", "Custom", "Type any size"),
]

FF = {  # FF_MasterCycleScript.StageScale at FF 36513df
    "XENO": (0.60, 0.75, 0.90), "HEAT": (0.50, 0.67, 0.83),
    "TERROR": (0.20, 0.47, 0.73), "OTHER": (0.20, 0.47, 0.73),
}
NAMES = {"XENO": "Xenogrub", "HEAT": "Heatleech", "TERROR": "Terrormorph", "OTHER": "Other creatures"}


def main():
    addon = load_addon()
    addon.register()
    utils = addon.utils
    items = utils.size_stage_items()
    keys = [i[0] for i in items]
    numbers = [i[3] for i in items]
    check("every row has its own number", len(set(numbers)) == len(numbers) and len(set(keys)) == len(keys), numbers)
    check("the 2.5.37 rows keep their numbers (Xenogrub 0-2, Adult 3, Custom 4)",
          all(dict(zip(keys, numbers))[k] == n for n, (k, _l, _d) in enumerate(OLD_ITEMS)), dict(zip(keys, numbers)))
    sizes = {k: s for k, _l, s, _n in utils.SIZE_STAGES}
    labels = {k: l for k, l, _s, _n in utils.SIZE_STAGES}
    for sp, want in FF.items():
        rows = [f"{sp}_{st}" for st in ("NEWBORN", "JUVENILE", "ADOLESCENT")]
        check(f"{NAMES[sp]}: Newborn, Juvenile, Adolescent at FF's {want}",
              all(r in sizes for r in rows) and tuple(sizes.get(r) for r in rows) == want
              and all(labels[r] == f"{NAMES[sp]} {st.title()} ({s:.2f})"
                      for r, st, s in zip(rows, ("NEWBORN", "JUVENILE", "ADOLESCENT"), want)),
              [labels.get(r) for r in rows])
    check("Adult 1.00 and Custom are in the list once, shared by all", sizes.get("ADULT") == 1.0
          and keys.count("ADULT") == 1 and keys.count("CUSTOM") == 1 and keys[-2:] == ["ADULT", "CUSTOM"])

    # A file saved with 2.5.37's list opens with the same choice.
    new_prop = bpy.types.Scene.ssf_size_stage
    bpy.types.Scene.ssf_size_stage = bpy.props.EnumProperty(name="Stage", items=OLD_ITEMS, default="ADULT")
    scene = bpy.context.scene
    picks = ["XENO_NEWBORN", "XENO_JUVENILE", "XENO_ADOLESCENT", "ADULT", "CUSTOM"]
    scenes = [scene] + [bpy.data.scenes.new(f"S{i}") for i in range(1, len(picks))]
    for sc, pick in zip(scenes, picks):
        sc.ssf_size_stage = pick
    scenes[-1].ssf_actor_size = 0.33
    scene_names = [sc.name for sc in scenes]
    path = os.path.join(tempfile.mkdtemp(prefix="ssf_sizes_"), "old.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
    bpy.types.Scene.ssf_size_stage = new_prop
    addon.unregister()
    addon.register()
    bpy.ops.wm.open_mainfile(filepath=path)
    got = [bpy.data.scenes[n].ssf_size_stage for n in scene_names]
    check("a .blend saved with 2.5.37's Size list opens with the same choice in every scene", got == picks, got)
    check("... and the Custom size it held", abs(bpy.data.scenes[f"S{len(picks) - 1}"].ssf_actor_size - 0.33) < 1e-6)

    # Set Size on every row, the panel drawn with every row.
    from ui_recorder import Recorder
    scene = bpy.context.scene
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    top = bpy.data.objects.new("Actor", None)
    scene.collection.objects.link(top)
    # 2.5.84: the Target list holds only actors, so this one gets a rig under it
    rig = bpy.data.objects.new("Actor Rig", bpy.data.armatures.new("Actor Rig"))
    scene.collection.objects.link(rig)
    rig.parent = top
    scene.ssf_export_target = top.name
    bad, drawn = [], True
    for k in keys:
        scene.ssf_size_stage = k
        if k == "CUSTOM":
            scene.ssf_actor_size = 0.41
        r = bpy.ops.scene_forge.set_actor_size()
        want = sizes.get(k, 0.41)
        if r != {'FINISHED'} or any(abs(v - want) > 1e-6 for v in top.scale) or abs(top.get("ssf_size", 0) - want) > 1e-6:
            bad.append((k, tuple(top.scale)))
        holder = type("P", (), {})()
        holder.layout = Recorder()
        try:
            addon.ui.SSF_PT_Panel.draw(holder, bpy.context)
        except Exception as err:
            drawn = False
            bad.append((k, str(err)))
    check(f"Set Size shows the Target at the row's size on all {len(keys)} rows", not bad, bad)
    check("the panel draws with every row", drawn)


try:
    main()
except Exception:
    traceback.print_exc()
    results.append(False)
passed = sum(results)
print(f"SIZES {'PASS' if results and all(results) else 'FAIL'}: {passed} passed, {len(results) - passed} failed")
sys.stdout.flush()
os._exit(0 if results and all(results) else 1)
