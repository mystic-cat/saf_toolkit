"""Headless Blender 3.6 test: Write Scene to Pack fills the offset of a pivoted role (2.5.58).

His xenogrub nurse game run (12-18): the grub's clips were exported with Pivot at Contact Point (its
mouth at the clip's origin, the body about 0.7 m from it), but the scene's xeno role had no offset,
so the grub sat under the floor. Now a role left without an offset whose clips were pivoted gets
the offset worked out at that export, or the write is refused with a line saying why.

Run on a copy of his xenogrub_nurse_1.blend:
    blender.exe -b --factory-startup <copy> --python tests/blender_pivotoffset.py
LOCALAPPDATA pointed at a scratch folder. The pack and its clips are copied into scratch.
"""
import hashlib
import importlib.util
import json
import os
import shutil
import sys
import traceback

import bpy

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FFA = r"D:\Dev\Starfield\mods\fertility-framework-animations\OSF\FFA"
SCENE = "ffa.xenogrub.nurse.01"
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + ((": " + str(detail)) if detail != "" else ""))
    sys.stdout.flush()


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def main():
    scratch = os.environ.get("LOCALAPPDATA", "")
    if "temp" not in scratch.lower():
        print("SKIP: LOCALAPPDATA must point at a scratch folder\nRESULT 0/0 passed"); sys.stdout.flush()
        os._exit(0)
    if not bpy.data.filepath or "xenogrub_nurse_1_loop_x" not in bpy.data.actions:
        print("SKIP: run on a copy of his xenogrub_nurse_1.blend\nRESULT 0/0 passed"); sys.stdout.flush()
        os._exit(0)
    pack_hash = sha(os.path.join(FFA, "ffa.osf.json"))
    spec = importlib.util.spec_from_file_location(
        "scene_forge", os.path.join(REPO, "__init__.py"), submodule_search_locations=[REPO])
    addon = importlib.util.module_from_spec(spec)
    sys.modules["scene_forge"] = addon
    spec.loader.exec_module(addon)
    addon.register()
    sb = addon.scene_bl
    scene = bpy.context.scene
    addon.track_bl._on_load()
    root = os.path.join(scratch, "pivotoffset", "OSF", "FFA")
    shutil.rmtree(os.path.join(scratch, "pivotoffset"), ignore_errors=True)
    os.makedirs(os.path.join(root, "clips"))
    pack = os.path.join(root, "ffa.osf.json")
    shutil.copy2(os.path.join(FFA, "ffa.osf.json"), pack)
    for f in os.listdir(os.path.join(FFA, "clips")):
        if f.startswith("xenogrub_nurse_1_"):
            shutil.copy2(os.path.join(FFA, "clips", f), os.path.join(root, "clips", f))
            # As exported before 2.5.58 (his game run): no pivot mark; the grub is found by its mouth.
            dst = os.path.join(root, "clips", f)
            if f.endswith(".gltf"):
                g = json.load(open(dst, encoding="utf-8"))
                if g.get("asset", {}).get("extras", {}).pop("ssf_pivot", None) is not None:
                    json.dump(g, open(dst, "w", encoding="utf-8"))
    # His game run's state: the xeno role without an offset (he has since set one in the real pack).
    data = json.load(open(pack, encoding="utf-8"))
    for x in data["scenes"]:
        if x["id"] == SCENE:
            for ro in x["roles"]:
                ro.pop("offset", None)
    json.dump(data, open(pack, "w", encoding="utf-8"), indent=2)
    sd = scene.ssf_scene
    sd.pack_path = pack
    sd.scene_pick = SCENE
    r = bpy.ops.scene_forge.scene_load()
    check("his xenogrub nurse scene loads from the scratch pack", r == {'FINISHED'} and sd.scene_id == SCENE)
    xeno = next((i for i, ro in enumerate(sd.roles) if ro.name == "xeno"), None)
    check("its xeno role has no offset (as in his game run)", xeno is not None and not sd.roles[xeno].use_offset)
    if scene.get(sb.OFFSETS_KEY):
        del scene[sb.OFFSETS_KEY]

    def write():
        before = sha(pack)
        try:
            r = bpy.ops.scene_forge.scene_write('EXEC_DEFAULT')
        except RuntimeError:          # the operator's ERROR report
            r = {'CANCELLED'}
        text = bpy.data.texts.get(sb.PREVIEW_TEXT)
        return r, before != sha(pack), "\n".join(l.body for l in text.lines) if text else ""

    def xeno_offset():
        data = json.load(open(pack, encoding="utf-8"))
        s = next(x for x in data["scenes"] if x["id"] == SCENE)
        return next(ro for ro in s["roles"] if ro["name"] == "xeno").get("offset")

    # 1. His clips are pivoted (the grub's mouth at the origin) and nothing says the offset: refused.
    r, changed, text = write()
    print(text[:600])
    check("pivoted grub clips, no offset known: not written", r == {'CANCELLED'} and not changed)
    check("the refusal names the role and the clips, and what to do",
          "role 'xeno'" in text and "xenogrub_nurse_1_start_x.gltf" in text and "Partner" in text)
    check("the role is still without an offset", not sd.roles[xeno].use_offset)

    # 2. The offset recorded in this file at export (scene property): filled in, written, named.
    want = {"x": 0.1234, "y": -0.5678, "z": 0.9, "heading": 12.5}
    scene[sb.OFFSETS_KEY] = json.dumps({"xenogrub_nurse_1_start_x.gltf": want})
    r, changed, text = write()
    print("\n".join(l for l in text.splitlines() if "Role" in l))
    check("with the offset recorded at export: written", r == {'FINISHED'} and changed)
    check("the role's offset is the export's", xeno_offset() == want, xeno_offset())
    check("the report names it", "Role 'xeno': offset filled in from the export of xenogrub_nurse_1_start_x.gltf" in text)
    check("the panel shows it ticked with the values", sd.roles[xeno].use_offset
          and abs(sd.roles[xeno].oz - 0.9) < 1e-6)

    # 3. A role that has its own offset is left as it is.
    sd.roles[xeno].oz = 0.5
    r, changed, text = write()
    check("his own offset wins: kept, no fill line", xeno_offset()["z"] == 0.5 and "offset filled in" not in text)

    # 4. A clip's own mark (2.5.58 exports) fills it with nothing recorded in the file.
    sd.roles[xeno].use_offset = False
    del scene[sb.OFFSETS_KEY]
    clip = os.path.join(root, "clips", "xenogrub_nurse_1_start_x.gltf")
    g = json.load(open(clip, encoding="utf-8"))
    marked = {"x": 0.2, "y": 0.3, "z": 0.4, "heading": -90.0}
    g.setdefault("asset", {}).setdefault("extras", {})["ssf_pivot"] = {"bone": "L_Mouth1 and R_Mouth1", "offset": marked}
    json.dump(g, open(clip, "w", encoding="utf-8"))
    r, changed, text = write()
    check("from the clip's own mark: written with its offset", r == {'FINISHED'} and xeno_offset() == marked, xeno_offset())

    # 5. Her role (clips not pivoted) never gets an offset.
    data = json.load(open(pack, encoding="utf-8"))
    s = next(x for x in data["scenes"] if x["id"] == SCENE)
    check("the human role is left without an offset", "offset" not in next(ro for ro in s["roles"] if ro["name"] == "human"))
    check("his pack file was not touched", sha(os.path.join(FFA, "ffa.osf.json")) == pack_hash)


try:
    main()
except Exception:
    traceback.print_exc()
    check("no exception", False)
print(f"RESULT {sum(results)}/{len(results)} passed")
sys.stdout.flush()
os._exit(0 if results and all(results) else 1)
