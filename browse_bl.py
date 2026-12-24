"""The Pack Browser window (2.5.73): look through installed OSF packs, whoever made them, and make a
patch that lets FF and SIF use their scenes. The rules and the files are in packbrowse.py.

The original packs are only read. Every change to a patch is saved at once: the patch's folder, which
this window reopens, and the zip he installs beside the original."""

import copy
import os

import bpy

from . import cues_bl
from . import folders
from . import look
from . import packbrowse as pb
from . import scene_bl
from . import scenepack
from . import vocab

STATE_LOOK = {pb.READY: ("Ready", 'CHECKMARK'), pb.NEEDS: ("Needs a patch", 'TOOL_SETTINGS'),
              pb.BLOCKED: ("FF can't play yet", 'CANCEL'), "PATCHED": ("Patched", 'PACKAGE'),
              "STALE": ("Original changed", 'ERROR')}
SEX_ITEMS = [('ANY', "Any", "Either sex"), ('FEMALE', "Female", "Only a woman or a female creature"),
             ('MALE', "Male", "Only a man or a male creature")]
PLACE_ITEMS = [('SECONDS', "Seconds", "Seconds from the start of the clip; written as its part of the clip"),
               ('FRACTION', "Part of the clip", "0 is the start, 0.5 halfway, 0.99 the end"),
               ('FRAME', "Frame", "A frame of the clip, counted from 0 at 30 frames a second"),
               ('ENTER', "Start of the stage", "When the stage begins"),
               ('END', "End of the clip", "The first time the clip reaches its end"),
               ('EXIT', "Leaving the stage", "When the scene moves on")]
MANY = 8       # stages drawn before the rest are folded away

# What was read from disk. Nothing here is saved in the .blend.
_read = {"folder": "", "files": [], "scenes": {}, "packs": [], "finder": None, "missing": {}, "set": None, "seconds": {}, "draft": None}
_keep = {}


def data(context):
    return context.window_manager.ssf_browse


def _kept(name, items):
    if _keep.get(name) != items:
        _keep[name] = items
    return _keep[name]


def home(br):
    return bpy.path.abspath(br.patch_home).strip() or folders.last_used("patches") or pb.default_home()


def patch_set(br, context):
    """The patch of the picked pack, read from its folder once. Raises PatchError."""
    where, ps = os.path.abspath(home(br)), _read["set"]
    if ps is None or (ps.home, ps.pack) != (where, br.pack):
        _read["set"] = None
        _read["set"] = pb.PatchSet(where, br.pack, scene_bl.game_data_folder(context))
    return _read["set"]


def known_set(br):
    """The same for drawing: never reads the disk."""
    ps = _read["set"]
    return ps if ps is not None and ps.pack == br.pack else None


def scenes_of(pack):
    return [s for f in _read["files"] for s in f.scenes if s.pack == pack]


def active(br):
    """(row, Scene) picked in the list, or (None, None)."""
    if 0 <= br.index < len(br.rows):
        row = br.rows[br.index]
        return row, _read["scenes"].get(row.key)
    return None, None


def missing(scene):
    key = (scene.file.path, scene.id)
    if key not in _read["missing"]:
        _read["missing"][key] = _read["finder"].missing(scene) if _read["finder"] else []
    return _read["missing"][key]


def seconds(scene, clip):
    """The clip's length for drawing, read once; None when it is not here."""
    ref = pb.clip_ref(clip, scene.clip_root)
    key = (scene.file.path, ref)
    if key not in _read["seconds"]:
        path = _read["finder"].find(scene.file.path, ref) if _read["finder"] else ""
        _read["seconds"][key] = pb.clip_seconds(path) if path and not path.lower().endswith(".af") else None
    return _read["seconds"][key]


# ---------------------------------------------------------------------------------------------
# The list
# ---------------------------------------------------------------------------------------------

def pack_items(_self, _context):
    items = [(p, f"{p} ({n})", f"{n} scene(s)", i) for i, (p, n) in enumerate(_read["packs"])]
    return _kept("packs", items or [('NONE', "(read a folder first)", "", 0)])


def fill_rows(br, context, keep=""):
    """List the picked pack's scenes with what each needs."""
    ticked = {r.key for r in br.rows if r.tick}
    br.rows.clear()
    br.problem = ""
    try:
        ps = patch_set(br, context) if br.pack not in ("", 'NONE') else None
    except pb.PatchError as err:
        ps, br.problem = None, str(err)
    v = vocab.get()
    seen = set()
    mine = []
    for recipe in ps.made.values() if ps is not None else []:
        try:
            mine.append(pb.compose(recipe, _read["scenes"]))
            _read["scenes"][recipe["id"].lower()] = mine[-1]
        except pb.PatchError as err:
            br.problem = str(err)
    for s in mine + scenes_of(br.pack):
        if s.id.lower() in seen:        # OSF keeps the first of two scenes with one id
            continue
        seen.add(s.id.lower())
        row = br.rows.add()
        row.key, row.name, row.label = s.id.lower(), s.id, s.name
        state, why = pb.state_of(s, v, missing(s))
        row.own, row.why = state, "\n".join(why)
        if ps is not None and ps.get(s.id) is not None:
            state = "STALE" if ps.stale(s) else "PATCHED"
        row.state = state
        row.tick = row.key in ticked
        row.done = ps is not None and row.key in ps.reviewed
    br.index = next((i for i, r in enumerate(br.rows) if r.key == keep), 0 if len(br.rows) else -1)
    sync(br)


def sync(br):
    """The role names of the patch on screen, for the tag picker."""
    br.roles.clear()
    p = work_patch(br)
    for i, r in enumerate(p.view().roles if p is not None else []):
        br.roles.add().name = r["name"] or str(i + 1)


def on_pack(self, context):
    self.basket.clear()
    fill_rows(self, context)


def on_index(self, _context):
    sync(self)


def on_home(self, context):
    path = bpy.path.abspath(self.patch_home).strip()
    if path:
        folders.remember("patches", path)
    fill_rows(self, context)


def shown_patch(br):
    row, _scene = active(br)
    ps = known_set(br)
    return ps.get(row.key) if row is not None and ps is not None else None


def make(br, scene):
    """(patch, notes): the scene's FF version from the word, race and stage settings above."""
    race = scene_bl.RACE_REFS.get(br.race)
    word = "" if br.word == 'NONE' else br.word
    return pb.make_patch(scene, word, [None if pb.race_of(r) else race for r in scene.roles], None,
                         br.times if br.plays == 'COUNT' else None)


def work_patch(br):
    """The picked scene's patch, else the one its first change would start from (not saved)."""
    p = shown_patch(br)
    row, scene = active(br)
    if p is not None or scene is None:
        return p
    key = (br.pack, row.key, br.word, br.race, br.plays, br.times)
    if _read["draft"] is None or _read["draft"][0] != key:
        try:
            _read["draft"] = (key, make(br, scene)[0])
        except pb.PatchError:
            _read["draft"] = (key, None)
    return _read["draft"][1]


def read_folder(br, context):
    folder = bpy.path.abspath(br.folder).strip()
    files = pb.scan(folder)
    scenes, counts = {}, {}
    for f in files:
        for s in f.scenes:
            if s.id.lower() not in scenes:
                scenes[s.id.lower()] = s
                counts[s.pack] = counts.get(s.pack, 0) + 1
    _read.update(folder=folder, files=files, scenes=scenes, packs=sorted(counts.items(), key=lambda e: e[0].lower()),
                 finder=pb.ClipFinder(scene_bl.game_data_folder(context)), missing={}, set=None, seconds={}, draft=None)
    names = [p for p, _n in _read["packs"]]
    br.basket.clear()
    br.pack = br.pack if br.pack in names else names[0] if names else 'NONE'
    fill_rows(br, context)
    return files, scenes


class SSF_BrowseRole(bpy.types.PropertyGroup):
    name: bpy.props.StringProperty()


class SSF_BrowseStage(bpy.types.PropertyGroup):
    """A stage picked for a new scene."""
    scene_id: bpy.props.StringProperty()
    stage: bpy.props.IntProperty()
    label: bpy.props.StringProperty()


class SSF_BrowseRow(bpy.types.PropertyGroup):
    key: bpy.props.StringProperty()
    label: bpy.props.StringProperty()
    state: bpy.props.StringProperty()
    own: bpy.props.StringProperty()
    why: bpy.props.StringProperty()
    done: bpy.props.BoolProperty()
    tick: bpy.props.BoolProperty(name="Pick", description="Take this scene along when you make FF versions")


_PICKER = {k: scene_bl.SSF_SceneData.__annotations__[k] for k in
           ("tag_kind", "tag_word", "tag_role", "tag_fact", "tag_op", "tag_value", "tag_zone", "tag_plain",
            "tag_plugin", "tag_form")}


class SSF_BrowseData(bpy.types.PropertyGroup):
    __annotations__ = dict(_PICKER)
    folder: bpy.props.StringProperty(
        name="Folder",
        description="A folder of installed packs: the game's Data\\OSF, one mod, or the mod manager's mods folder")
    pack: bpy.props.EnumProperty(name="Pack", description="The packs found in the folder", items=pack_items, update=on_pack)
    search: bpy.props.StringProperty(name="Find", options={'TEXTEDIT_UPDATE'},
                                     description="Words in a scene's id, name, tags or furniture; all must be there")
    show: bpy.props.EnumProperty(name="Show", items=[
        ('ALL', "All", "Every scene"), ('READY', "Ready", "Fertility Framework (FF) and SIF can use these as they are"),
        ('NEEDS', "Needs a patch", "These work once they have an FF version"),
        ('BLOCKED', "FF can't play yet", "Something a patch cannot fix is in the way; pick a scene to see what"),
        ('TODO', "Not reviewed", "Scenes you have not marked Done or skipped"),
        ('PATCHED', "Patched", "Scenes in your patch")])
    rows: bpy.props.CollectionProperty(type=SSF_BrowseRow)
    index: bpy.props.IntProperty(name="Scene", description="Click a scene to see what it needs", default=-1, update=on_index)
    roles: bpy.props.CollectionProperty(type=SSF_BrowseRole)
    problem: bpy.props.StringProperty()
    patch_home: bpy.props.StringProperty(
        name="Patches In", subtype='DIR_PATH', update=on_home,
        description="Where patches are kept (blank: Documents\\Scene Forge Patches). Not the game or mod manager folder")
    word: bpy.props.EnumProperty(name="Used For", description="What Fertility Framework (FF) uses the scenes for: the word SIF finds them by", items=scene_bl.tag_word_items)
    race: bpy.props.EnumProperty(name="Race if Unset", description="For every role the pack gives no race; one role can be changed afterwards",
                                 items=[i for i in scene_bl.RACE_ITEMS if i[0] != 'CUSTOM']
                                 + [('KEEP', "As the pack has it", "Set no race", 'NONE', 3)], default='HUMAN')
    plays: bpy.props.EnumProperty(name="Each Stage", items=[
        ('KEEP', "As the pack has it", "A stage that holds waits for the player's Advance key"),
        ('COUNT', "Plays a number of times", "Then the scene moves on by itself")])
    times: bpy.props.IntProperty(name="Times", default=5, min=1, max=999)
    basket: bpy.props.CollectionProperty(type=SSF_BrowseStage)
    new_name: bpy.props.StringProperty(name="Name", description="The new scene's name; its id is made from it")
    usual_beat: bpy.props.EnumProperty(name="Cue", description="The cue you put on most scenes", items=cues_bl.beat_items)
    usual_other: bpy.props.StringProperty(name="Cue Id", description="Any id, e.g. mymod.flash")
    usual_value: bpy.props.StringProperty(name="Value", description="For cues that take one; blank for none")
    usual_at: bpy.props.FloatProperty(name="Part of the Clip", default=0.8, min=0.0, max=0.9999, precision=4, step=1)


class SSF_UL_BrowseScenes(bpy.types.UIList):
    bl_idname = "SSF_UL_BrowseScenes"

    def draw_item(self, _context, layout, _data, item, _icon, _active, _prop, _index=0, _flt=0):
        row = layout.row(align=True)
        row.prop(item, "tick", text="")
        row.label(text=item.name, icon=STATE_LOOK.get(item.state, ("", 'DOT'))[1])
        if item.done:
            row.label(text="", icon='CHECKMARK')

    def draw_filter(self, _context, _layout):
        pass

    def filter_items(self, _context, br, _prop):
        return [self.bitflag_filter_item if shown(br, r) else 0 for r in br.rows], []


def shown(br, row):
    """Whether the list shows this row."""
    if br.show == 'PATCHED':
        if row.state not in ("PATCHED", "STALE"):
            return False
    elif br.show == 'TODO':
        if row.done:
            return False
    elif br.show != 'ALL' and row.own != br.show:
        return False
    words = br.search.lower().split()
    if not words:
        return True
    s = _read["scenes"].get(row.key)
    text = " ".join([row.name, row.label] + (s.tags + s.furniture() if s else [])).lower()
    return all(w in text for w in words)


# ---------------------------------------------------------------------------------------------
# Operators
# ---------------------------------------------------------------------------------------------

def refresh(context):
    br = data(context)
    row, _s = active(br)
    fill_rows(br, context, row.key if row is not None else "")
    for area in (a for w in context.window_manager.windows for a in w.screen.areas if a.type == 'PROPERTIES'):
        area.tag_redraw()


def put_back(ps, scene, old):
    if old is None:
        ps.remove(scene.id)
    else:
        ps.patches[scene.id.lower()] = old


def change(op, context, what, said=""):
    """Run what(patch) on the picked scene's patch and save it; on any problem nothing has changed.
    A scene without one gets it here, from the settings above (2.5.75)."""
    br = data(context)
    _row, scene = active(br)
    ps, old = None, None
    try:
        ps = patch_set(br, context)
        old = ps.get(scene.id) if scene is not None else None
        start = old or work_patch(br)
        if start is None:
            raise pb.PatchError("pick a scene first")
        if ps.stale(scene):
            raise pb.PatchError("the original changed since this was made; use Start Over")
        new = copy.deepcopy(start)
        what(new)
        ps.put(scene, new)
        ps.save()
    except (pb.PatchError, vocab.VocabError, OSError) as err:
        if ps is not None and scene is not None:
            put_back(ps, scene, old)
        op.report({'WARNING'}, str(err)[:1].upper() + str(err)[1:])
        return {'CANCELLED'}
    refresh(context)
    if said:
        op.report({'INFO'}, said)
    return {'FINISHED'}


class SSF_OT_OpenPackBrowser(bpy.types.Operator):
    """Open the Pack Browser in its own window: look through installed OSF packs and make FF versions of their scenes"""
    bl_idname = "scene_forge.open_pack_browser"
    bl_label = "Open Pack Browser"

    def execute(self, context):
        br = data(context)
        if not br.folder:
            br.folder = folders.folder_for("packs")
        return look.open_page(self, context, "BROWSER")


class SSF_OT_BrowseFolder(bpy.types.Operator):
    """Pick a folder of packs and read it"""
    bl_idname = "scene_forge.browse_folder"
    bl_label = "Pick Folder"
    directory: bpy.props.StringProperty(subtype='DIR_PATH', options={'SKIP_SAVE'})
    filter_folder: bpy.props.BoolProperty(default=True, options={'HIDDEN'})

    def invoke(self, context, _event):
        now = bpy.path.abspath(data(context).folder)
        self.directory = now if os.path.isdir(now) else folders.start_path("packs")
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        data(context).folder = self.directory
        return bpy.ops.scene_forge.browse_read()


class SSF_OT_BrowseRead(bpy.types.Operator):
    """Read every pack in the folder again (nothing in it is changed)"""
    bl_idname = "scene_forge.browse_read"
    bl_label = "Read Packs"

    def execute(self, context):
        br = data(context)
        folder = bpy.path.abspath(br.folder).strip()
        if not os.path.isdir(folder):
            self.report({'WARNING'}, "Pick a folder of packs first")
            return {'CANCELLED'}
        files, scenes = read_folder(br, context)
        if not scenes:
            self.report({'WARNING'}, f"No scenes in {folder}")
            return {'CANCELLED'}
        folders.remember("packs", folder)
        bad = sum(1 for f in files if f.problem)
        self.report({'WARNING'} if bad else {'INFO'}, f"{len(_read['packs'])} pack(s), {len(scenes)} scenes"
                    + (f"; {bad} file(s) do not read" if bad else ""))
        return {'FINISHED'}


class SSF_OT_BrowseTick(bpy.types.Operator):
    """Pick every scene the list shows now, or none"""
    bl_idname = "scene_forge.browse_tick"
    bl_label = "Pick Shown"
    on: bpy.props.BoolProperty(default=True, options={'HIDDEN'})

    def execute(self, context):
        br = data(context)
        for r in br.rows:
            r.tick = self.on and shown(br, r)
        return {'FINISHED'}


class SSF_OT_PatchMake(bpy.types.Operator):
    bl_idname = "scene_forge.patch_make"
    bl_label = "Make FF Version"
    again: bpy.props.BoolProperty(default=False, options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def description(cls, _context, properties):
        if properties.again:
            return "Make this scene's FF version again from the original; its tags and cues here are lost"
        return ("Add the picked scenes to the patch with the word, race and stages set above. "
                "Scenes already in it are left alone; the original pack is never changed")

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event) if self.again else self.execute(context)

    def execute(self, context):
        br = data(context)
        row, scene = active(br)
        rows = [r for r in br.rows if r.tick] if not self.again else []
        rows = rows or ([row] if row is not None else [])
        if not rows or br.word in ("", 'NONE'):
            self.report({'WARNING'}, "Pick a scene first")
            return {'CANCELLED'}
        made, had, notes = 0, 0, []
        ps, before = None, {}
        try:
            ps = patch_set(br, context)
            before = dict(ps.patches)
            for r in rows:
                s = _read["scenes"][r.key]
                if ps.get(s.id) is not None and not self.again:
                    had += 1
                    continue
                p, said = make(br, s)
                ps.put(s, p)
                notes += said
                made += 1
            if made:
                ps.save()
        except (pb.PatchError, OSError) as err:
            if ps is not None:
                ps.patches = before
            self.report({'ERROR'}, f"Nothing made: {err}")
            return {'CANCELLED'}
        for r in rows:
            r.tick = False
        refresh(context)
        text = f"{made} scene(s) added to {ps.title}" if made else "Nothing new"
        if had:
            text += f"; {had} already in it"
        if notes:
            text += f"; {notes[0]}" + (f" (and {len(notes) - 1} more, see the info log)" if len(notes) > 1 else "")
            for n in notes:
                print("Pack Browser:", n)
        self.report({'INFO'}, text)
        return {'FINISHED'}


def ticked_or_picked(br):
    row, _scene = active(br)
    return [r for r in br.rows if r.tick] or ([row] if row is not None else [])


class SSF_OT_PatchUsual(bpy.types.Operator):
    """Put the usual cue on the last stage of every ticked scene (none ticked: the picked one), making FF versions where there are none. Scenes that have this cue already are left alone"""
    bl_idname = "scene_forge.patch_usual"
    bl_label = "Add Usual Cue"

    def execute(self, context):
        br = data(context)
        rows = ticked_or_picked(br)
        cid = cue_id_of(br.usual_beat, br.usual_other, br.usual_value)
        if not rows or not cid:
            self.report({'WARNING'}, "Pick a scene and a cue first")
            return {'CANCELLED'}
        added, had, old_ones, ps, before = 0, 0, 0, None, {}
        try:
            ps = patch_set(br, context)
            before = dict(ps.patches)
            for r in rows:
                s = _read["scenes"][r.key]
                if ps.stale(s):
                    old_ones += 1
                    continue
                p = copy.deepcopy(ps.get(s.id)) or make(br, s)[0]
                if pb.add_usual(p, cid, br.usual_at):
                    ps.put(s, p)
                    added += 1
                else:
                    had += 1
            if added:
                ps.save()
        except (pb.PatchError, vocab.VocabError, OSError) as err:
            if ps is not None:
                ps.patches = before
            self.report({'ERROR'}, f"Nothing changed: {err}")
            return {'CANCELLED'}
        refresh(context)
        self.report({'INFO'}, f"{cid} put on {added} scene(s)" + (f"; {had} already have it" if had else "")
                    + (f"; {old_ones} left alone, their original changed" if old_ones else ""))
        return {'FINISHED'}


class SSF_OT_BrowseNext(bpy.types.Operator):
    bl_idname = "scene_forge.browse_next"
    bl_label = "Done, Next Scene"
    skip: bpy.props.BoolProperty(default=False, options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def description(cls, _context, properties):
        return ("Mark this scene reviewed without adding it to the patch, and go to the next one" if properties.skip else
                "Mark this scene reviewed, put it in the patch if it is not there yet, and go to the next one the list shows")

    def execute(self, context):
        br = data(context)
        row, scene = active(br)
        if scene is None:
            self.report({'WARNING'}, "Pick a scene first")
            return {'CANCELLED'}
        ps, old, was = None, None, None
        try:
            ps = patch_set(br, context)
            old, was = ps.get(scene.id), set(ps.reviewed)
            if not self.skip:
                if ps.stale(scene):
                    raise pb.PatchError("the original changed since this was made; use Start Over")
                if old is None:
                    ps.put(scene, make(br, scene)[0])
            ps.reviewed.add(row.key)
            ps.save()
        except (pb.PatchError, OSError) as err:
            if was is not None:
                ps.reviewed = was
                put_back(ps, scene, old)
            self.report({'WARNING'}, str(err)[:1].upper() + str(err)[1:])
            return {'CANCELLED'}
        at, key = br.index, row.key
        refresh(context)
        order = list(range(at + 1, len(br.rows))) + list(range(at))
        left = [i for i in order if not br.rows[i].done and shown(br, br.rows[i])]
        what = "skipped" if self.skip else "done"
        if left:
            br.index = left[0]
            self.report({'INFO'}, f"{key} {what}; {len(left)} shown to go")
        else:
            self.report({'INFO'}, f"{key} {what}; every scene shown here is reviewed")
        return {'FINISHED'}


class SSF_OT_PatchPackAll(bpy.types.Operator):
    """Write the patches of every pack in Patches In into one zip for your mod manager. Install it in place of the single patches"""
    bl_idname = "scene_forge.patch_pack_all"
    bl_label = "Pack All Patches"

    def execute(self, context):
        try:
            path, packs = pb.pack_all(home(data(context)), scene_bl.game_data_folder(context))
        except (pb.PatchError, OSError) as err:
            self.report({'WARNING'}, str(err)[:1].upper() + str(err)[1:])
            return {'CANCELLED'}
        self.report({'INFO'}, f"{sum(n for _p, n in packs)} scene(s) of {len(packs)} pack(s) in {path}")
        show_file(path)
        return {'FINISHED'}


def show_file(path):
    if not bpy.app.background:
        import subprocess
        subprocess.Popen(["explorer.exe", "/select,", os.path.normpath(path)])


def basket_recipe(br, name=""):
    return {"id": pb.new_id(br.pack, name), "name": name, "stages": [[b.scene_id, b.stage] for b in br.basket]}


class SSF_OT_BasketAdd(bpy.types.Operator):
    """Add this stage to the new scene you are putting together (the same stage may be used twice)"""
    bl_idname = "scene_forge.basket_add"
    bl_label = "Add to New Scene"
    part: bpy.props.IntProperty(options={'HIDDEN'})

    def execute(self, context):
        br = data(context)
        _row, scene = active(br)
        p = work_patch(br)
        parts = p.view().parts if p is not None else scene.parts if scene is not None else []
        origin = pb.stage_origin(scene, parts[self.part]) if self.part < len(parts) else None
        if origin is None:
            self.report({'WARNING'}, "This stage cannot be used on its own")
            return {'CANCELLED'}
        recipe = basket_recipe(br, "New scene")
        recipe["stages"].append(origin)
        try:
            pb.compose(recipe, _read["scenes"])
        except pb.PatchError as err:
            self.report({'WARNING'}, f"Not added: {err}")
            return {'CANCELLED'}
        b = br.basket.add()
        b.scene_id, b.stage = origin
        source = _read["scenes"][origin[0].lower()]
        b.label = f"{source.name}, {source.parts[origin[1]].label}"
        self.report({'INFO'}, f"{len(br.basket)} stage(s) in the new scene")
        return {'FINISHED'}


class SSF_OT_BasketEdit(bpy.types.Operator):
    bl_idname = "scene_forge.basket_edit"
    bl_label = "Change Stages"
    index: bpy.props.IntProperty(options={'HIDDEN'})
    do: bpy.props.StringProperty(options={'HIDDEN'})

    @classmethod
    def description(cls, _context, properties):
        return {"UP": "Play this stage earlier", "DOWN": "Play this stage later", "REMOVE": "Take this stage out",
                "CLEAR": "Take every stage out"}.get(properties.do, "")

    def execute(self, context):
        basket, i = data(context).basket, self.index
        if self.do == "CLEAR":
            basket.clear()
        elif not 0 <= i < len(basket):
            return {'CANCELLED'}
        elif self.do == "REMOVE":
            basket.remove(i)
        else:
            to = i + (1 if self.do == "DOWN" else -1)
            if not 0 <= to < len(basket):
                return {'CANCELLED'}
            basket.move(i, to)
        return {'FINISHED'}


class SSF_OT_BasketMake(bpy.types.Operator):
    """Make a new scene of these stages, in this order, in the patch: with the word, race and stages set in Make FF Versions. The original pack is not changed"""
    bl_idname = "scene_forge.basket_make"
    bl_label = "Make New Scene"

    def execute(self, context):
        br = data(context)
        name = br.new_name.strip()
        recipe = basket_recipe(br, name)
        key = recipe["id"].lower()
        ps = None
        try:
            if not name:
                raise pb.PatchError("give the new scene a name first")
            ps = patch_set(br, context)
            if key in ps.made or ps.get(key) is not None:
                raise pb.PatchError(f"there is a new scene called {name} already")
            scene = pb.compose(recipe, _read["scenes"])
            patch, _notes = make(br, scene)
            ps.made[key] = recipe
            ps.put(scene, patch)
            ps.save()
        except (pb.PatchError, OSError) as err:
            if ps is not None and ps.made.get(key) is recipe:
                ps.made.pop(key)
                ps.remove(key)
            self.report({'WARNING'}, str(err)[:1].upper() + str(err)[1:])
            return {'CANCELLED'}
        br.basket.clear()
        br.new_name, br.search = "", ""
        if br.show not in ('ALL', 'PATCHED'):
            br.show = 'ALL'
        fill_rows(br, context, key)
        self.report({'INFO'}, f"{name} is in the patch; its tags and cues are beside the list")
        return {'FINISHED'}


class SSF_OT_PatchRemove(bpy.types.Operator):
    """Take this scene out of the patch (the original pack is not touched). A new scene made here is gone for good"""
    bl_idname = "scene_forge.patch_remove"
    bl_label = "Take Out of Patch"

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        br = data(context)
        _row, scene = active(br)
        old = shown_patch(br)
        if old is None:
            return {'CANCELLED'}
        ps = known_set(br)
        ps.remove(scene.id)
        recipe = ps.made.pop(scene.id.lower(), None)
        try:
            ps.save()
        except (pb.PatchError, OSError) as err:
            if recipe is not None:
                ps.made[scene.id.lower()] = recipe
            ps.patches[scene.id.lower()] = old
            self.report({'ERROR'}, str(err))
            return {'CANCELLED'}
        refresh(context)
        self.report({'INFO'}, f"{scene.id} is out of the patch")
        return {'FINISHED'}


class SSF_OT_PatchRole(bpy.types.Operator):
    """Set who can be put in this role"""
    bl_idname = "scene_forge.patch_role"
    bl_label = "Role"
    role: bpy.props.IntProperty(options={'HIDDEN'})
    race_pick: bpy.props.EnumProperty(name="Race", items=scene_bl.RACE_ITEMS + [('NONE', "Any race", "No race filter", 'NONE', 99)])
    race: bpy.props.StringProperty(name="Race Form", description="Plugin.esm|0x00000000; several separated by commas")
    sex: bpy.props.EnumProperty(name="Sex", items=SEX_ITEMS)

    def invoke(self, context, _event):
        p = work_patch(data(context))
        if p is None:
            return {'CANCELLED'}
        r = p.view().roles[self.role]
        text = pb.race_of(r)
        self.race_pick = next((k for k, ref in scene_bl.RACE_REFS.items() if ref.lower() == text.lower()),
                              'CUSTOM' if text else 'NONE')
        self.race, self.sex = text, pb.sex_of(r)
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, _context):
        col = look.fields(self.layout)
        col.prop(self, "race_pick")
        if self.race_pick == 'CUSTOM':
            col.prop(self, "race")
        col.prop(self, "sex")

    def execute(self, context):
        race = "" if self.race_pick == 'NONE' else scene_bl.RACE_REFS.get(self.race_pick, self.race.strip())
        return change(self, context, lambda p: pb.set_role(p, self.role, race, self.sex))


class SSF_OT_PatchTag(bpy.types.Operator):
    bl_idname = "scene_forge.patch_tag"
    bl_label = "Tag"
    tag: bpy.props.StringProperty(options={'HIDDEN'})

    @classmethod
    def description(cls, _context, properties):
        return vocab.tag_hover(vocab.get(), properties.tag) + "\nClick to take it off"

    def execute(self, context):
        return change(self, context, lambda p: pb.set_tag(p, self.tag, False))


class SSF_OT_PatchTagAdd(bpy.types.Operator):
    """Add the tag made above to this scene's FF version"""
    bl_idname = "scene_forge.patch_tag_add"
    bl_label = "Add This Tag"

    def execute(self, context):
        br = data(context)
        return change(self, context, lambda p: pb.set_tag(p, scene_bl.picked_tag(br)))


def cue_entry(beat):
    return next((e for e in vocab.get().cues if cues_bl.beat_key(e["id"]) == beat), None)


def cue_id_of(beat, other, value):
    e = cue_entry(beat)
    if e is None:
        return other.strip()
    value = (value.strip() or vocab.fixed_value(e)) if vocab.takes_value(e) else ""
    return e["id"] + (f"={value}" if value else "")


class SSF_OT_PatchCue(bpy.types.Operator):
    """Add a cue to this stage, or change it"""
    bl_idname = "scene_forge.patch_cue"
    bl_label = "Cue"
    part: bpy.props.IntProperty(options={'HIDDEN'})
    cue: bpy.props.IntProperty(default=-1, options={'HIDDEN', 'SKIP_SAVE'})
    beat: bpy.props.EnumProperty(name="Cue", description="What happens in FF", items=cues_bl.beat_items)
    other: bpy.props.StringProperty(name="Cue Id", description="Any id, e.g. mymod.flash. SIF reads only the cues in the list")
    value: bpy.props.StringProperty(name="Value", description="For cues that take one, e.g. 0.5 for half; blank for none")
    place: bpy.props.EnumProperty(name="When", items=PLACE_ITEMS)
    fraction: bpy.props.FloatProperty(name="Part of the Clip", default=0.5, min=0.0, max=0.9999, precision=4, step=1)
    frame: bpy.props.IntProperty(name="Frame", default=0, min=0)
    seconds: bpy.props.FloatProperty(name="Seconds", default=0.0, min=0.0, precision=2, step=10)
    every_loop: bpy.props.BoolProperty(name="Every Loop", description="Fire each time the clip repeats, not only the first")

    def length(self, context):
        """The seconds of the stage's first clip, which OSF times its cues on; None when not known."""
        br = data(context)
        _row, scene = active(br)
        p = work_patch(br)
        parts = p.view().parts if p is not None else []
        clips = parts[self.part].clips if self.part < len(parts) else []
        return seconds(scene, clips[0]) if clips else None

    def fill(self, cue):
        """Show an existing cue in the fields."""
        name, value = vocab.cue_split(str(cue.get("id", "")))
        known = vocab.get().cue(name)
        self.beat = cues_bl.beat_key(name) if known else 'OTHER'
        self.other, self.value = ("" if known else str(cue.get("id", ""))), (value or "") if known else ""
        self.every_loop = cue.get("repeat") == "loop"
        at = cue.get("at")
        if "atFrame" in cue:
            self.place, self.frame = 'FRAME', int(cue["atFrame"])
        elif isinstance(at, str):
            self.place = at.upper() if at.lower() in ("enter", "end", "exit") else 'ENTER'
        else:
            self.place, self.fraction = 'FRACTION', float(at or 0.0)

    def invoke(self, context, _event):
        p = work_patch(data(context))
        if p is None:
            return {'CANCELLED'}
        if self.cue >= 0:
            found = dict(p.view().parts[self.part].cues()).get(self.cue)
            if found is None or "request" in found:
                self.report({'WARNING'}, "That is a request to another mod, not a cue; it stays as it is")
                return {'CANCELLED'}
            self.fill(found)
        return context.window_manager.invoke_props_dialog(self, width=380)

    def draw(self, context):
        col = look.fields(self.layout)
        col.prop(self, "beat")
        e = cue_entry(self.beat)
        if self.beat == 'OTHER':
            col.prop(self, "other")
        elif e is not None and vocab.takes_value(e):
            col.prop(self, "value")
        col.prop(self, "place")
        if self.place in ('FRACTION', 'FRAME', 'SECONDS'):
            col.prop(self, self.place.lower())
            col.prop(self, "every_loop")
            length = self.length(context)
            look.note(self.layout, context, f"The clip runs {length:.2f} s" if length else "The clip's length is not known here",
                      'TIME', inset=20)
        if e is not None:
            look.note(self.layout, context, e.get("use", ""), 'INFO', inset=20)

    def execute(self, context):
        cid = cue_id_of(self.beat, self.other, self.value)
        place, spot = self.place, self.frame if self.place == 'FRAME' else self.fraction
        if place == 'SECONDS':
            try:
                place, spot = 'FRACTION', pb.fraction_of(self.seconds, self.length(context))
            except pb.PatchError as err:
                self.report({'WARNING'}, str(err)[:1].upper() + str(err)[1:])
                return {'CANCELLED'}
        loop = self.every_loop and place in ('FRACTION', 'FRAME')
        if self.cue >= 0:
            return change(self, context, lambda p: pb.edit_cue(p, self.part, self.cue, cid, place, spot, loop))
        return change(self, context, lambda p: pb.add_cue(p, self.part, cid, place, spot, loop))


class SSF_OT_PatchCueRemove(bpy.types.Operator):
    """Take this cue off the FF version"""
    bl_idname = "scene_forge.patch_cue_remove"
    bl_label = "Remove Cue"
    part: bpy.props.IntProperty(options={'HIDDEN'})
    cue: bpy.props.IntProperty(options={'HIDDEN'})

    def execute(self, context):
        return change(self, context, lambda p: pb.remove_cue(p, self.part, self.cue))


class SSF_OT_PatchLoops(bpy.types.Operator):
    """How long this stage plays"""
    bl_idname = "scene_forge.patch_loops"
    bl_label = "Stage Plays"
    part: bpy.props.IntProperty(options={'HIDDEN'})
    hold: bpy.props.BoolProperty(name="Hold", description="Repeat until the player presses Advance")
    times: bpy.props.IntProperty(name="Times", default=5, min=1, max=999)
    every: bpy.props.BoolProperty(name="Every Stage", description="Set all of this scene's stages the same")

    def invoke(self, context, _event):
        p = work_patch(data(context))
        if p is None:
            return {'CANCELLED'}
        now = p.view().parts[self.part].stage.get("loops", 1)
        self.hold = now == 0
        self.times = now if isinstance(now, int) and now > 0 else 5
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, _context):
        col = look.fields(self.layout)
        col.prop(self, "hold")
        if not self.hold:
            col.prop(self, "times")
        col.prop(self, "every")

    def execute(self, context):
        def do(p):
            which = range(len(p.view().parts)) if self.every else [self.part]
            for i in which:
                pb.set_loops(p, i, 0 if self.hold else self.times)
        return change(self, context, do)


class SSF_OT_PatchStageDrop(bpy.types.Operator):
    """Leave this stage out of the FF version (Start Over brings it back)"""
    bl_idname = "scene_forge.patch_stage_drop"
    bl_label = "Leave Stage Out"
    part: bpy.props.IntProperty(options={'HIDDEN'})

    def execute(self, context):
        return change(self, context, lambda p: pb.drop_stage(p, self.part))


class SSF_OT_PatchShow(bpy.types.Operator):
    """Open the folder with the patch zip in Explorer"""
    bl_idname = "scene_forge.patch_show"
    bl_label = "Show the Zip"

    def execute(self, context):
        ps = known_set(data(context))
        if ps is None or not os.path.isfile(ps.zip):
            self.report({'WARNING'}, "This pack has no patch yet")
            return {'CANCELLED'}
        show_file(ps.zip)
        return {'FINISHED'}


# ---------------------------------------------------------------------------------------------
# The window
# ---------------------------------------------------------------------------------------------

def plays_text(part):
    mode, loops, timer = scenepack.timing_of(part.stage)
    if not part.timing:
        return "set by its routes"
    return {"ONCE": "once", "COUNT": f"{loops} times", "HOLD": "until Advance", "TIMER": f"{timer:g} s"}[mode]


def cue_text(cue, length=None):
    at = f"frame {cue['atFrame']}" if "atFrame" in cue else \
        f"at {cue['at']:g}" + (f" ({cue['at'] * length:.1f} s)" if length else "") if isinstance(cue.get("at"), (int, float)) else str(cue.get("at", ""))
    return f"{cue.get('id') or cue.get('request')}  {at}" + ("  every loop" if cue.get("repeat") == "loop" else "")


def draw_stages(layout, context, scene, patched, original):
    parts = scene.parts
    for i, p in enumerate(parts):
        if i == MANY and not look.is_open(context.scene, "browsestages", True):
            row = look.buttons(layout)
            op = row.operator("scene_forge.fold", text=f"Show the other {len(parts) - MANY}", icon='DISCLOSURE_TRI_RIGHT')
            op.key, op.closed = "browsestages", True
            break
        box = layout.box().column(align=True)
        row = box.row()
        length = seconds(original, p.clips[0]) if p.clips else None
        row.label(text=p.label + (f"  ({length:.1f} s)" if length else ""), icon='PLAY')
        if patched and p.timing:
            row.operator("scene_forge.patch_loops", text=f"Plays {plays_text(p)}").part = i
            row.operator("scene_forge.patch_stage_drop", text="", icon='X', emboss=False).part = i
        else:
            row.label(text=f"Plays {plays_text(p)}")
        for n, c in enumerate(p.clips):
            ref = pb.clip_ref(c, scene.clip_root)
            who = scene.roles[n]["name"] if n < len(scene.roles) else ""
            box.label(text=f"{who or n + 1}: {ref.rsplit('/', 1)[-1]}")
        for k, c in p.cues():
            row = box.row(align=True)
            row.label(text=cue_text(c, length), icon='MARKER')
            if patched:
                op = row.operator("scene_forge.patch_cue", text="", icon='GREASEPENCIL', emboss=False)
                op.part, op.cue = i, k
                op = row.operator("scene_forge.patch_cue_remove", text="", icon='X', emboss=False)
                op.part, op.cue = i, k
        if patched:
            op = look.button(box, "scene_forge.patch_cue", "Add Cue...", 'ADD')
            op.part, op.cue = i, -1
        line = look.buttons(box)
        if p.clips:
            line.operator("scene_forge.pack_import", icon='IMPORT').part = i
        if p.timing:
            line.operator("scene_forge.basket_add", icon='FORWARD').part = i


def draw_original(layout, context, row, scene):
    body = look.section(layout, scene.id, 'SCENE_DATA')
    word, icon = STATE_LOOK[row.own]
    look.note(body, context, f"{word} as the pack has it" if row.own != pb.READY else "Ready: FF and SIF can use it as it is", icon)
    for why in row.why.split("\n") if row.why else []:
        look.note(body, context, why[:1].upper() + why[1:], 'DOT')
    look.note(body, context, f"{scene.name}, in {scene.file.rel}")
    made = getattr(scene, "made", None)
    if made:
        look.note(body, context, "Made here from: " + ", ".join(f"{s} stage {i + 1}" for s, i in made["stages"]))
    look.note(body, context, "Actors: " + ", ".join(
        (r["name"] or str(i + 1)) + {"ANY": "", "FEMALE": " (female)", "MALE": " (male)"}[pb.sex_of(r)]
        for i, r in enumerate(scene.roles)))
    want = scene.furniture()
    look.note(body, context, f"Furniture: {len(want)} kind(s), e.g. {want[0]}" if want else "Furniture: none")
    look.note(body, context, "Tags: " + (", ".join(scene.tags) or "none"))
    clips = next((p.clips for p in scene.parts if p.clips), [])
    length = seconds(scene, clips[0]) if clips else None
    if length:
        look.note(body, context, f"First clip: {length:.2f} s, {round(length * 30)} frames")


def draw_patch(layout, context, br, row, scene, patch):
    saved = shown_patch(br) is not None
    body = look.section(layout, "FF Version" if saved else "FF Version (not made yet)", 'PACKAGE')
    if not saved:
        look.note(body, context, "Any change here makes it, with the word, race and stages set in Make FF Versions.", 'INFO')
    if row.state == "STALE":
        look.note(body, context, "The original changed since this was made. Start Over makes it again.", 'ERROR')
    view = patch.view()
    look.note(body, context, f"Its own id: {patch.id}")
    sub = look.group(body, "Roles (click to change)")
    line = look.buttons(sub)
    for i, r in enumerate(view.roles):
        text = pb.race_of(r)
        race = next((n for n, ref in scenepack.KNOWN_RACES if ref.lower() == text.lower()), "other race" if text else "any race")
        line.operator("scene_forge.patch_role", icon='USER',
                      text=f"{r['name'] or i + 1}: {race}, {dict((k, n) for k, n, _d in SEX_ITEMS)[pb.sex_of(r)].lower()}").role = i
    own = set(scene.tags)
    mine = [t for t in view.tags if t not in own]
    sub = look.group(body, "Tags Added (click to take off)")

    def chip(where, text, tag):
        where.operator("scene_forge.patch_tag", text=text, icon='CHECKBOX_HLT', depress=True).tag = tag
    look.flow(sub, context, [(t, t) for t in mine], chip)
    inner = look.folded(body, context, "Add a Tag", "browsetag")
    if inner is not None:
        scene_bl.draw_tag_picker(inner, context, br, "scene_forge.patch_tag_add")
    warned = pb.check_patch(patch, vocab.get(), missing(scene))
    if warned:
        sub = look.group(body, f"To Check ({len(warned)})")
        for w in warned:
            look.note(sub, context, w[:1].upper() + w[1:], 'ERROR')
    if saved:
        line = look.buttons(body)
        line.operator("scene_forge.patch_make", text="Start Over", icon='LOOP_BACK').again = True
        line.operator("scene_forge.patch_remove", icon='X')
    body = look.section(layout, f"Stages and Cues ({len(view.parts)})", 'SEQUENCE')
    draw_stages(body, context, view, row.state != "STALE", scene)
    look.button(body, "scene_forge.patch_usual", "Add Usual Cue", 'ADD')
    line = look.buttons(layout, main=True)
    line.operator("scene_forge.browse_next", icon='CHECKMARK').skip = False
    line.operator("scene_forge.browse_next", text="Skip", icon='FORWARD').skip = True


class SSF_PT_PackBrowser(bpy.types.Panel):
    """The Pack Browser: a Properties editor page in its own window, opened from SF Scene."""
    bl_label = "Pack Browser (Stellar Scene Forge)"
    bl_idname = "SSF_PT_PackBrowser"
    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_context = "scene"

    @classmethod
    def poll(cls, context):
        return look.page_of(getattr(context, "screen", None)) == "BROWSER"

    def draw(self, context):
        br = data(context)
        left, right = look.columns(self.layout, context)
        look.note(left, context, "For scenes used by the mod Fertility Framework (FF): see which scenes of an installed "
                                 "pack FF and its scene finder SIF can use, and make an FF version (a patch) of the "
                                 "ones they cannot. A pack played through OSF alone needs none of this.")
        body = look.section(left, "Installed Packs", 'FILE_FOLDER')
        line = look.fields(body).row(align=True)
        line.prop(br, "folder")
        line.operator("scene_forge.browse_folder", text="", icon='FILEBROWSER')
        look.button(body, "scene_forge.browse_read", icon='FILE_REFRESH')
        if not _read["files"]:
            look.note(body, context, "Pick the game's Data\\OSF folder, one mod's folder, or your mod manager's mods "
                                     "folder, then Read Packs. Packs are only read, never changed.", 'INFO')
            return
        bad = [f for f in _read["files"] if f.problem]
        for f in bad[:3]:
            look.note(body, context, f"{f.rel} {f.problem}", 'ERROR')
        look.fields(body).prop(br, "pack")
        if br.problem:
            look.note(body, context, br.problem, 'ERROR')

        body = look.section(left, f"Scenes ({len(br.rows)})", 'OUTLINER')
        look.fields(body).prop(br, "search", icon='VIEWZOOM')
        look.fields(body).prop(br, "show")
        body.template_list("SSF_UL_BrowseScenes", "", br, "rows", br, "index", rows=10)
        count = {k: sum(1 for r in br.rows if r.own == k) for k in (pb.READY, pb.NEEDS, pb.BLOCKED)}
        in_patch = sum(1 for r in br.rows if r.state in ("PATCHED", "STALE"))
        look.note(body, context, f"Ready {count[pb.READY]}, needs a patch {count[pb.NEEDS]}, FF can't play yet "
                                 f"{count[pb.BLOCKED]}; {in_patch} in your patch, "
                                 f"{sum(1 for r in br.rows if r.done)} reviewed")
        line = look.buttons(body)
        line.operator("scene_forge.browse_tick", text="Pick All Shown", icon='CHECKBOX_HLT').on = True
        line.operator("scene_forge.browse_tick", text="Pick None", icon='CHECKBOX_DEHLT').on = False

        ticked = sum(1 for r in br.rows if r.tick)
        body = look.section(left, "Make FF Versions", 'TOOL_SETTINGS')
        col = look.fields(body)
        col.prop(br, "word")
        col.prop(br, "race")
        col.prop(br, "plays")
        if br.plays == 'COUNT':
            col.prop(br, "times")
        look.button(body, "scene_forge.patch_make", f"Make FF Version of {ticked} Scenes" if ticked > 1 else
                    "Make FF Version", 'ADD', main=True)

        if len(br.basket):
            body = look.section(left, f"New Scene ({len(br.basket)} stages)", 'SEQUENCE')
            for i, b in enumerate(br.basket):
                line = body.row(align=True)
                line.label(text=f"{i + 1}. {b.label}")
                for do, icon in (("UP", 'TRIA_UP'), ("DOWN", 'TRIA_DOWN'), ("REMOVE", 'X')):
                    op = line.operator("scene_forge.basket_edit", text="", icon=icon, emboss=False)
                    op.index, op.do = i, do
            look.fields(body).prop(br, "new_name")
            line = look.buttons(body, main=True)
            line.operator("scene_forge.basket_make", icon='ADD')
            line.operator("scene_forge.basket_edit", text="Clear", icon='X').do = "CLEAR"

        body = look.section(left, "Usual Cue", 'MARKER')
        col = look.fields(body)
        col.prop(br, "usual_beat")
        e = cue_entry(br.usual_beat)
        if br.usual_beat == 'OTHER':
            col.prop(br, "usual_other")
        elif e is not None and vocab.takes_value(e):
            col.prop(br, "usual_value")
        col.prop(br, "usual_at")
        look.button(body, "scene_forge.patch_usual", f"Add to Last Stage of {ticked} Scenes" if ticked > 1 else
                    "Add to Last Stage", 'ADD')

        row, scene = active(br)
        if scene is not None:
            SSF_PT_PackBrowser.draw_scene(right, context, br, row, scene)

        body = look.section(left, "Your Patch", 'PACKAGE')
        look.fields(body).prop(br, "patch_home")
        ps = known_set(br)
        if ps is not None and ps.patches:
            look.note(body, context, f"{ps.title}: {len(ps.patches)} scene(s), saved after every change", 'CHECKMARK')
            look.note(body, context, ps.zip)
            look.note(body, context, "Install the zip in your mod manager, beside the original pack. "
                                     "Check the original's permissions before you share it.")
            look.button(body, "scene_forge.patch_show", icon='FILE_FOLDER')
        else:
            look.note(body, context, "No scene of this pack is in a patch yet")
        look.button(body, "scene_forge.patch_pack_all", icon='FILE_ARCHIVE')

    @staticmethod
    def draw_scene(layout, context, br, row, scene):
        draw_original(layout, context, row, scene)
        patch = work_patch(br)
        if patch is not None:
            draw_patch(layout, context, br, row, scene, patch)
        else:
            body = look.section(layout, f"Stages and Cues ({len(scene.parts)})", 'SEQUENCE')
            draw_stages(body, context, scene, False, scene)


classes = (SSF_BrowseRole, SSF_BrowseStage, SSF_BrowseRow, SSF_BrowseData, SSF_UL_BrowseScenes, SSF_OT_OpenPackBrowser,
           SSF_OT_BrowseFolder, SSF_OT_BrowseRead, SSF_OT_BrowseTick, SSF_OT_PatchMake, SSF_OT_PatchRemove,
           SSF_OT_PatchRole, SSF_OT_PatchTag, SSF_OT_PatchTagAdd, SSF_OT_PatchCue, SSF_OT_PatchCueRemove,
           SSF_OT_PatchLoops, SSF_OT_PatchStageDrop, SSF_OT_PatchShow, SSF_OT_PatchUsual,
           SSF_OT_BrowseNext, SSF_OT_PatchPackAll, SSF_OT_BasketAdd, SSF_OT_BasketEdit, SSF_OT_BasketMake,
           SSF_PT_PackBrowser)


def register_props():
    bpy.types.WindowManager.ssf_browse = bpy.props.PointerProperty(type=SSF_BrowseData)


def unregister_props():
    if hasattr(bpy.types.WindowManager, "ssf_browse"):
        del bpy.types.WindowManager.ssf_browse
