"""Blender 3.6 test of the layout: four sidebar tabs, and the Scene Builder, Poses and Attach windows.

Two ways to run it (LOCALAPPDATA pointed at a scratch folder; folders.json is written there):
  headless: blender.exe -b --factory-startup --python tests/blender_layout.py
  window:   blender.exe --factory-startup --python tests/blender_layout.py -- <shots folder>
The window run opens a real Blender window, presses Open Scene Builder from SF Scene, saves
screenshots of both windows into <shots folder>, saves and reopens the .blend, then quits.

Checks:
- headless:
  - every panel sits on its tab: SF Model, SF Cues, SF Scene, SF Export;
  - the Scene Builder, Poses and Attach are Properties editor pages on the Scene tab;
  - SF Model keeps New Animation and the IK button;
  - Start, Loop and End are drawn side by side in a wide window and stacked in a narrow one;
  - Open Scene Builder refuses without a window.
- window:
  - the button opens a second window holding one Properties editor on the Scene tab;
  - pressing it again opens no third;
  - Poses and Attach each open their own window, showing only their page;
  - the builder window survives save and reopen.
Prints one PASS/FAIL line per check and exits 1 on any failure.
"""
import importlib.util
import os
import sys
import tempfile
import traceback
from types import SimpleNamespace

import bpy

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
results = []
TABS = ("SF Model", "SF Cues", "SF Scene", "SF Export")


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + ((": " + str(detail)) if detail else ""))
    sys.stdout.flush()


def finish():
    failed = results.count(False)
    print(f"LAYOUT {'PASS' if failed == 0 else 'FAIL'}: {len(results) - failed} passed, {failed} failed")
    sys.stdout.flush()
    os._exit(1 if failed else 0)


def load_addon():
    spec = importlib.util.spec_from_file_location(
        "scene_forge", os.path.join(REPO, "__init__.py"), submodule_search_locations=[REPO])
    module = importlib.util.module_from_spec(spec)
    sys.modules["scene_forge"] = module
    spec.loader.exec_module(module)
    return module


class Log:
    """Stands in for a layout: records what is drawn and how deep the side-by-side columns go."""

    def __init__(self, log=None):
        self.log = log if log is not None else {"labels": [], "ops": [], "props": [], "columns": 0}
        self.active = self.enabled = True
        self.alert = False

    def box(self, **_kw):
        return Log(self.log)

    def column(self, **_kw):
        self.log["columns"] += 1
        return Log(self.log)

    row = split = grid_flow = box

    def separator(self, **_kw):
        pass

    def label(self, text="", **_kw):
        self.log["labels"].append(text)

    def prop(self, _data, name, **_kw):
        self.log["props"].append(name)

    def prop_enum(self, _data, name, *_a, **_kw):
        self.log["props"].append(name)

    def prop_search(self, _data, name, *_a, **_kw):
        self.log["props"].append(name)

    def operator(self, idname, **_kw):
        self.log["ops"].append(idname)
        return SimpleNamespace()

    def menu(self, *_a, **_kw):
        pass


def draw(panel, context):
    log = Log()
    panel.draw(SimpleNamespace(layout=log), context)
    return log.log


def headless(addon):
    by_tab = {}
    for cls in addon.classes:
        if issubclass(cls, bpy.types.Panel) and cls.bl_space_type == 'VIEW_3D':
            if not getattr(cls, "bl_parent_id", ""):
                by_tab.setdefault(cls.bl_category, []).append(cls.__name__)
    order = list(dict.fromkeys(c.bl_category for c in addon.classes
                               if issubclass(c, bpy.types.Panel) and c.bl_space_type == 'VIEW_3D'))
    check("four sidebar tabs, registered in order", tuple(order) == TABS, order)
    check("every sidebar panel is on one of the four tabs",
          set(by_tab) == set(TABS), by_tab)
    pages = {"POSES": addon.ui.SSF_PT_Poses, "ATTACH": addon.ui.SSF_PT_Attach, "BUILDER": addon.scene_bl.SSF_PT_SceneData,
             "BROWSER": addon.browse_bl.SSF_PT_PackBrowser}

    class Screen(dict):
        areas = [SimpleNamespace(type='PROPERTIES')]
    seen = {page: [k for k, c in pages.items() if c.poll(SimpleNamespace(screen=Screen(ssf_page=page)))]
            for page in pages}
    check("each window shows only its own page", all(v == [k] for k, v in seen.items()), seen)
    check("an ordinary Properties editor shows the Scene Builder page only",
          [k for k, c in pages.items() if c.poll(SimpleNamespace(screen=Screen()))] == ["BUILDER"])
    ours = SimpleNamespace(screen=Screen(ssf_page="POSES"), scene=bpy.context.scene, engine='BLENDER_EEVEE')
    plain = SimpleNamespace(screen=Screen(), scene=bpy.context.scene, engine='BLENDER_EEVEE')
    units = bpy.types.SCENE_PT_unit
    check("Blender's own Scene panels are hidden in those windows and nowhere else",
          not units.poll(ours) and units.poll(plain))
    sd = addon.scene_bl.SSF_PT_SceneData
    check("the three pages are Properties editor pages on the Scene tab",
          all((c.bl_space_type, c.bl_region_type, c.bl_context) == ('PROPERTIES', 'WINDOW', 'scene')
              for c in pages.values()))
    for cls in (addon.ui.SSF_PT_Panel, addon.cues_bl.SSF_PT_Cues, addon.scene_bl.SSF_PT_SceneSummary,
                addon.ui.SSF_PT_Poses, addon.ui.SSF_PT_Export, sd):
        check(f"{cls.__name__} is registered", hasattr(bpy.types, cls.__name__))

    ctx = bpy.context
    model = draw(addon.ui.SSF_PT_Panel, ctx)
    check("SF Model: import, Switch Rig, New Animation and the IK button",
          {"scene_forge.import_model", "scene_forge.switch_rig_to_vco", "scene_forge.new_animation",
           "scene_forge.ik_add"} <= set(model["ops"]), model["ops"])
    check("SF Model: Set Size, and the Poses and Attach buttons",
          "scene_forge.set_actor_size" in model["ops"] and model["ops"].count("scene_forge.open_page") == 2)
    poses = draw(addon.ui.SSF_PT_Poses, ctx)
    check("SF Poses: Load Game Pose and its dropdown",
          {"scene_forge.load_game_pose", "scene_forge.game_pose_pick"} <= set(poses["ops"]), poses["ops"])
    export = draw(addon.ui.SSF_PT_Export, ctx)
    check("SF Export: Target, Export and Save/Export Set",
          "ssf_export_target" in export["props"] and
          {"scene_forge.export_clip", "scene_forge.save_export_set"} <= set(export["ops"])
          and "scene_forge.set_actor_size" not in export["ops"], export["ops"])
    attach = draw(addon.ui.SSF_PT_Attach, ctx)
    wanted = ["scene_forge.add_markers", "scene_forge.track_link"]
    check("SF Attach: Add Markers, the Pivot switch and Target, Bone Track's fields and Link, Hands On's rigs",
          set(wanted) <= set(attach["ops"]) and {"ssf_contact_pivot", "ssf_export_target", "ssf_partner",
          "ssf_track_rig", "ssf_track_target", "ssf_track_mode", "ssf_track_hand_rig", "ssf_track_hold_rig"}
          <= set(attach["props"]), (attach["ops"], attach["props"]))
    labels = [t for t in attach["labels"] if t[:2] in ("1.", "2.", "3.", "4.")]
    check("SF Attach in workflow order: markers, contact, tracking, hands",
          labels == ["1. Markers", "2. Pivot at Contact Point", "3. Bone Track", "4. Hands On"], labels)
    check("SF Export no longer draws the attach controls, only a line saying where Pivot is set",
          not {"scene_forge.add_markers", "scene_forge.track_link"} & set(export["ops"])
          and "ssf_contact_bone" not in export["props"]
          and any("set in Attach" in t for t in export["labels"]), export["labels"])
    summary = draw(addon.scene_bl.SSF_PT_SceneSummary, ctx)
    check("SF Scene: Open Scene Builder, Preview and Write",
          {"scene_forge.open_scene_builder", "scene_forge.scene_preview", "scene_forge.scene_write"}
          <= set(summary["ops"]), summary["ops"])

    scene = ctx.scene
    sd_data = scene.ssf_scene
    sd_data.shape = 'THREE'
    summary = draw(addon.scene_bl.SSF_PT_SceneSummary, ctx)
    check("SF Scene summary lists Start, Loop and End",
          all(any(t.startswith(p + ":") for t in summary["labels"]) for p in ("Start", "Loop", "End")),
          summary["labels"])
    wide = draw(sd, SimpleNamespace(scene=scene, region=SimpleNamespace(width=1500)))
    narrow = draw(sd, SimpleNamespace(scene=scene, region=SimpleNamespace(width=600)))
    check("builder: Start, Loop and End side by side when wide, stacked when narrow",
          wide["columns"] - narrow["columns"] >= 3, (wide["columns"], narrow["columns"]))
    check("builder keeps the Start/Loop/End labels and Pick Set",
          any(t.startswith("1. Start") for t in wide["labels"]) and "scene_forge.pick_set" in wide["ops"])
    r = bpy.ops.scene_forge.open_scene_builder()
    check("Open Scene Builder refuses without a window", r == {'CANCELLED'})
    addon.look.show_scene_panels()
    check("turned off, Blender's own panels are back as they were",
          "poll" not in units.__dict__ and units.is_registered and not addon.look._hidden)
    addon.look.hide_scene_panels()


def windowed(addon, shots):
    os.makedirs(shots, exist_ok=True)
    state = {"step": 0}
    blend = os.path.join(tempfile.mkdtemp(prefix="ssf_layout_"), "layout.blend")

    def shot(window, name):
        area = window.screen.areas[0]
        with bpy.context.temp_override(window=window, screen=window.screen, area=area):
            bpy.ops.screen.screenshot(filepath=os.path.join(shots, name))

    def step():
        try:
            wm = bpy.context.window_manager
            s = state["step"]
            state["step"] += 1
            if s == 0:
                main = wm.windows[0]
                view = next(a for a in main.screen.areas if a.type == 'VIEW_3D')
                for sp in view.spaces:
                    if sp.type == 'VIEW_3D':
                        sp.show_region_ui = True
                region = next(r for r in view.regions if r.type == 'WINDOW')
                bpy.context.scene.ssf_scene.shape = 'THREE'
                with bpy.context.temp_override(window=main, screen=main.screen, area=view, region=region):
                    r = bpy.ops.scene_forge.open_scene_builder()
                check("Open Scene Builder (pressed in the main window) finishes", r == {'FINISHED'}, r)
                return 1.0
            if s == 1:
                builders = addon.scene_bl.builder_windows(wm, wm.windows[0])
                check("a second window holds one Properties editor on the Scene tab",
                      len(wm.windows) == 2 and len(builders) == 1
                      and builders[0].screen.areas[0].spaces.active.context == 'SCENE', len(wm.windows))
                main = wm.windows[0]
                view = next(a for a in main.screen.areas if a.type == 'VIEW_3D')
                region = next(r for r in view.regions if r.type == 'WINDOW')
                with bpy.context.temp_override(window=main, screen=main.screen, area=view, region=region):
                    r = bpy.ops.scene_forge.open_scene_builder()
                check("pressing it again opens no third window", r == {'FINISHED'} and len(wm.windows) == 2)
                if builders:
                    b = builders[0]
                    print(f"NOTE builder window {b.width}x{b.height} px")
                    shot(b, "scene_builder_window.png")
                shot(main, "main_window.png")
                for page in ("POSES", "ATTACH", "BROWSER"):
                    with bpy.context.temp_override(window=main, screen=main.screen, area=view, region=region):
                        r = bpy.ops.scene_forge.open_page(page=page)
                    check(f"{page} opens in its own window", r == {'FINISHED'}
                          and len(addon.look.page_windows(wm, page, main)) == 1)
                return 1.5
            if s == 2:
                main = wm.windows[0]
                for page in ("POSES", "ATTACH", "BROWSER"):
                    w = addon.look.page_windows(wm, page, main)[0]
                    check(f"{page}: on the Scene tab", w.screen.areas[0].spaces.active.context == 'SCENE')
                    shot(w, page.lower() + "_window.png")
                check("the Scene Builder is still the one builder window",
                      len(addon.scene_bl.builder_windows(wm, main)) == 1 and len(wm.windows) == 5, len(wm.windows))
                bpy.ops.wm.save_as_mainfile(filepath=blend)
                bpy.ops.wm.open_mainfile(filepath=blend)
                return None      # load_post carries on
        except Exception:
            traceback.print_exc()
            results.append(False)
            finish()
        return None

    @bpy.app.handlers.persistent
    def reopened(_dummy):
        def after():
            try:
                wm = bpy.context.window_manager
                check("the builder window comes back with the .blend",
                      len(addon.scene_bl.builder_windows(wm, wm.windows[0])) == 1, len(wm.windows))
                check("so do Poses, Attach and the Pack Browser, each still its own page",
                      all(len(addon.look.page_windows(wm, p, wm.windows[0])) == 1 for p in ("POSES", "ATTACH", "BROWSER")))
            except Exception:
                traceback.print_exc()
                results.append(False)
            finish()
        bpy.app.timers.register(after, first_interval=1.0)

    bpy.app.handlers.load_post.append(reopened)
    bpy.app.timers.register(step, first_interval=2.0)


if __name__ == "__main__":   # blender_setfield.py imports the helpers
    try:
        addon = load_addon()
        addon.register()
        argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
        if bpy.app.background:
            scratch = os.environ.get("LOCALAPPDATA", "")
            if "Temp" not in scratch and "tmp" not in scratch.lower():
                print("SKIP: LOCALAPPDATA must point at a scratch folder (folders.json is written there)")
                finish()
            headless(addon)
            finish()
        else:
            windowed(addon, argv[0] if argv else os.path.join(tempfile.gettempdir(), "ssf_layout_shots"))
    except Exception:
        traceback.print_exc()
        results.append(False)
        finish()
