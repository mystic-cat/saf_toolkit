"""Scene data in Blender: load one scene from an OSF pack file, edit its id, name, tags, roles
(race filter, offset) and stages (clips per role, cues), preview it, and write it back
(see scenepack.py for the file rules)."""

import json
import os
import re

import bpy

from . import clipcat
from . import folders
from . import look
from . import scenepack
from . import utils
from . import vocab

DEFAULT_PACK = r"D:\Dev\Starfield\mods\fertility-framework-animations\OSF\FFA\ffa.osf.json"
PREVIEW_TEXT = "Scene Forge scene"
LAST_EXPORT_KEY = "ssf_last_export"     # scene property: full path of the last exported clip
OFFSETS_KEY = "ssf_last_offsets"        # scene property: JSON {clip file name: offset}
CUES_KEY = "ssf_last_cues"              # written by cues_bl on export

# A .blend file keeps the item's number, so CUSTOM stays 3, as it was with three races (2.5.78).
RACE_ITEMS = [(n.upper(), n, ref + ("" if i < 3 else ". Every species on this skeleton"), 'NONE', i if i < 3 else i + 1)
              for i, (n, ref) in enumerate(scenepack.KNOWN_RACES)] + [('CUSTOM', "Other...", "Type a race form", 'NONE', 3)]
SEX_ITEMS = [('ANY', "Any", "Anyone can be put in this role"), ('FEMALE', "Female", "Only a female actor"),
             ('MALE', "Male", "Only a male actor")]
RACE_REFS = {n.upper(): ref for n, ref in scenepack.KNOWN_RACES}

_scene_items_cache = {"key": None, "items": [('NONE', "(load a pack)", "")]}


def pack_path(sd):
    """The pack file picked, "" when none is. 2.5.84 (his ruling): a blank field no longer means the
    author's own pack; that pack is still offered in the recent list where it exists."""
    return bpy.path.abspath(sd.pack_path).strip() if sd.pack_path.strip() else ""


def scene_items(self, _context):
    path = pack_path(self)
    try:
        key = (path, os.path.getmtime(path))
    except OSError:
        return [('NONE', "(no pack file)", "")]
    if _scene_items_cache["key"] != key:
        try:
            _text, data = scenepack.load_pack(path)
            items = [(sid, sid, sid) for sid in scenepack.scene_ids(data)]
        except scenepack.PackError as err:
            items = [('NONE', "(pack does not read)", str(err))]
        _scene_items_cache["key"] = key
        _scene_items_cache["items"] = items or [('NONE', "(no scenes)", "")]
    return _scene_items_cache["items"]


class SSF_TagItem(bpy.types.PropertyGroup):
    name: bpy.props.StringProperty()
    on: bpy.props.BoolProperty(default=False)


AUTO_ROLE = re.compile(r"^(human|xeno)\d*$")
_filling = [False]     # True while a scene is read from a pack: role names are the pack's then


def race_picked(self, context):
    """2.5.84: a role still carrying the name Add Role gave it follows its race (human, xeno), the
    names FF's scenes use. A name typed by hand, or read from a pack, is never touched."""
    if _filling[0] or not AUTO_ROLE.match(self.name.strip().lower()):
        return
    sd = getattr(getattr(context, "scene", None), "ssf_scene", None)
    if sd is None:
        return
    base = "human" if self.race_pick == 'HUMAN' else "xeno"
    if self.name.strip().lower().rstrip("0123456789") == base:
        return
    used = {r.name.strip().lower() for r in sd.roles if r != self}
    self.name = next(n for n in [base] + [f"{base}{i}" for i in range(2, 99)] if n not in used)


class SSF_RoleItem(bpy.types.PropertyGroup):
    name: bpy.props.StringProperty(name="Role", default="")
    race_pick: bpy.props.EnumProperty(name="Race", items=RACE_ITEMS, default='HUMAN', update=race_picked)
    race: bpy.props.StringProperty(name="Race Form", description="Plugin.esm|0x00000000; several separated by commas",
                                   default="")
    sex: bpy.props.EnumProperty(name="Sex", description="Who can be put in this role", items=SEX_ITEMS, default='ANY')
    use_offset: bpy.props.BoolProperty(name="Offset", default=False,
                                       description="Place this role at an offset from the scene anchor")
    ox: bpy.props.FloatProperty(name="X", precision=4)
    oy: bpy.props.FloatProperty(name="Y", precision=4)
    oz: bpy.props.FloatProperty(name="Z", precision=4)
    heading: bpy.props.FloatProperty(name="Heading", precision=2, description="Degrees")
    clip_body: bpy.props.EnumProperty(
        name="Clips For",
        description="Which body's clips this role's clip lists offer (read from the clip file names); "
                    "only the lists use it, nothing is written to the pack",
        items=[('ANY', "Any body", "Female, male and VCO clips"),
               ('FEMALE', "Female", "Clips named _f (not VCO)"),
               ('MALE', "Male", "Clips named _m"),
               ('VCO', "VCO", "Clips named _vco")],
        default='ANY')
    actor: bpy.props.StringProperty(default="")   # which actor of the file plays it, by its name token (interactions)
    raw: bpy.props.StringProperty(default="")


TIMING_ITEMS = [
    ('ONCE', "Once", "Play the clip once, then move on (no loops or timer key)"),
    ('COUNT', "Times", "Play the clip a number of times, then move on (\"loops\": N)"),
    ('HOLD', "Hold", "Loop until advanced or stopped (\"loops\": 0)"),
    ('TIMER', "Timer", "Loop for a number of seconds, then move on (\"timer\")"),
]


def draw_timing(layout, item):
    col = look.fields(layout)
    col.prop(item, "timing", text="Plays")
    if item.timing == 'COUNT':
        col.prop(item, "loops")
    if item.timing in ('COUNT', 'HOLD', 'TIMER'):
        col.prop(item, "timer", text="Seconds" if item.timing == 'TIMER' else "Or Stop After (s)")


def fill_timing(item, stage):
    mode, loops, timer = scenepack.timing_of(stage)
    item.timing, item.loops, item.timer = mode, max(1, loops), timer


def item_timing(item):
    return item.timing, item.loops, item.timer


class SSF_ClipItem(bpy.types.PropertyGroup):
    path: bpy.props.StringProperty(name="Clip", description="As the pack lists it, e.g. OSF/FFA/clips/x.gltf",
                                   default="")


class SSF_EdgeItem(bpy.types.PropertyGroup):
    """A link of an interaction's piece: a choice of an idle, or where a move goes on (interact.py)."""
    edge_id: bpy.props.StringProperty()
    label: bpy.props.StringProperty(name="Label", description="What the player reads, e.g. Pet")
    to: bpy.props.StringProperty()
    when: bpy.props.StringProperty(default="advance")
    default: bpy.props.BoolProperty(name="On Space")
    finish: bpy.props.BoolProperty(name="Finish the loop first")
    needs: bpy.props.StringProperty(name="Needs")
    raw: bpy.props.StringProperty(default="")


class SSF_StageItem(bpy.types.PropertyGroup):
    # An interaction's piece (2.5.122): its node id, IDLE or MOVE, its links, and the set its animations are in
    node_id: bpy.props.StringProperty(default="")
    piece_kind: bpy.props.StringProperty(default="")
    edges: bpy.props.CollectionProperty(type=SSF_EdgeItem)
    set_name: bpy.props.StringProperty(default="")
    set_number: bpy.props.IntProperty(default=1)
    set_part: bpy.props.StringProperty(default="")
    status: bpy.props.StringProperty(default="")      # what the last check said (interact_bl), "" = fine
    clips: bpy.props.CollectionProperty(type=SSF_ClipItem)
    cue_source: bpy.props.EnumProperty(
        name="Cues",
        items=[('KEEP', "Keep the pack's", "Keep the cues this stage already has in the pack"),
               ('EXPORT', "From export", "The cue list worked out when this stage's clip was last exported"),
               ('NONE', "None", "No cues on this stage")],
        default='EXPORT')
    cue_json: bpy.props.StringProperty(default="[]")
    timing: bpy.props.EnumProperty(
        name="Plays",
        items=TIMING_ITEMS,
        default='ONCE')
    loops: bpy.props.IntProperty(name="Times", default=2, min=1, max=999,
                                 description="How many times the clip plays before the scene moves on")
    timer: bpy.props.FloatProperty(name="Seconds", default=0.0, min=0.0, precision=2, step=50,
                                   description="Seconds; with Times or Hold, 0 = no time limit")
    raw: bpy.props.StringProperty(default="")
    follow_chest: bpy.props.BoolProperty(
        name="Hands follow chest", default=False,
        description="In this part her hands follow her chest when her body morphs (a bigger chest moves them out): "
                    "Write Scene to Pack lists the part's clip in ffa.morphfollow.json, and Fertility Framework bends her arms in game")
    follow_young: bpy.props.BoolProperty(
        name="Young follows chest", default=False,
        description="In this part the young nursing on her (the rig her nipple's Bone Track link follows) moves "
                    "with her nipple when her body morphs: Write Scene to Pack lists her clip and the young's in "
                    "ffa.morphfollow.json, and MARS moves the young in game (2.5.59)")


NODE_IDS = ("in", "loop", "out")   # a Start, Loop, End scene's node ids, in part order


def chest_parts(sd):
    """The node ids of the parts ticked Hands follow chest (Start, Loop, End scenes only)."""
    if sd.shape != 'THREE':
        return []
    return [NODE_IDS[i] for i, st in enumerate(sd.stages) if i < 3 and st.follow_chest]


def young_parts(sd):
    """The node ids of the parts ticked Young follows chest (Start, Loop, End scenes only; 2.5.59)."""
    if sd.shape != 'THREE':
        return []
    return [NODE_IDS[i] for i, st in enumerate(sd.stages) if i < 3 and st.follow_young]


SHAPE_ITEMS = [
    ('STAGES', "Stage list", "Stages play one after another and the last one ends the scene"),
    ('THREE', "Start, Loop, End", "Three parts: Start plays once, Loop holds until a mod ends it "
              "(SIF.Step \"out\") or the player advances, End plays once and ends the scene"),
    ('TREE', "Interaction", "Idles that wait for the player, with choices that lead through moves to other idles. "
             "Make one with New Animation > Interaction"),
]
PART_LABELS = ("1. Start: plays once, then Loop starts", "2. Loop: repeats until a mod sends \"out\"",
               "3. End: plays once, then the scene ends")
# What the tool calls the three parts; the pack keeps OSF node ids in, loop, out (scenepack.PART_IDS),
# and the loop's branch keeps the id "out" that mods send with SIF.Step.
PART_NAMES = ("Start", "Loop", "End")


def part_words(text):
    """A message about the pack's part ids in the tool's words: part 'in' -> the Start part."""
    for pid, name in zip(scenepack.PART_IDS, PART_NAMES):
        text = text.replace(f"part '{pid}'", f"the {name} part")
    return text
PART_ICONS = ('PLAY', 'FILE_REFRESH', 'FORWARD')


def on_shape(self, _context):
    if self.shape == 'TREE':
        from . import interact_bl
        interact_bl.adopt(self)
    if self.shape == 'THREE':
        while len(self.stages) < 3:
            st = self.stages.add()
            for _ in self.roles:
                st.clips.add()


# ---------------------------------------------------------------------------------------------
# The tag picker's lists (2.5.64; vocab.py holds the list and the hover text)
# ---------------------------------------------------------------------------------------------

_tag_keep = {}   # Blender needs the enum item strings kept alive while a dropdown is open


def _kept_items(name, items):
    if _tag_keep.get(name) != items:
        _tag_keep[name] = items
    return _tag_keep[name]


def tag_kinds(v):
    """[(pattern, label, hover)]: every tag pattern SIF reads, then the free browse tags."""
    out = [(e["pattern"], vocab.label(vocab.KIND_NAMES.get(e["pattern"], e["pattern"]), e), vocab.hover(e))
           for e in v.tags]
    if v.plain.get("values"):
        out.append((vocab.PLAIN, "Browse tag", vocab.hover(v.plain)))
    return out


def tag_kind_items(_self, _context):
    items = [(p, text, tip, i) for i, (p, text, tip) in enumerate(tag_kinds(vocab.get()))]
    return _kept_items("kind", items or [('NONE', "(no list)", "", 0)])


def tag_word_items(_self, _context):
    items = [(w["word"], vocab.label(w["word"], w), vocab.hover(w), i) for i, w in enumerate(vocab.get().words)]
    return _kept_items("word", items or [('NONE', "(no words)", "", 0)])


def tag_fact_items(self, _context):
    v = vocab.get()
    items = [(f["fact"], vocab.label(vocab.fact_parts(f["fact"])[0], f), vocab.hover(f), i)
             for i, f in enumerate(vocab.facts_for(v, self.tag_kind))]
    return _kept_items("fact" if "<role>" in self.tag_kind else "scene_fact", items or [('NONE', "(no facts)", "", 0)])


def tag_zone_items(_self, _context):
    z = vocab.get().zones
    items = [(n, n, vocab.hover(z), i) for i, n in enumerate(z.get("values") or [])]
    return _kept_items("zone", items or [('NONE', "(no zones)", "", 0)])


def tag_plain_items(_self, _context):
    p = vocab.get().plain
    items = [(n, n, vocab.tag_hover(vocab.get(), n), i) for i, n in enumerate(p.get("values") or [])]
    return _kept_items("plain", items or [('NONE', "(none)", "", 0)])


def tag_role_items(self, _context):
    items = [(str(i), r.name or f"role {i + 1}", "This scene's role the tag is about", i)
             for i, r in enumerate(self.roles)]
    return _kept_items("role", items or [('NONE', "(no role yet)", "", 0)])


OP_ITEMS = [('>=', "at least", ">="), ('<=', "at most", "<="), ('=', "exactly", "="), ('>', "above", ">"),
            ('<', "below", "<"), ('!=', "not", "!=")]


def picked_role(sd):
    i = int(sd.tag_role) if sd.tag_role.isdigit() else -1
    return sd.roles[i].name.strip() if 0 <= i < len(sd.roles) else ""


def picked_tag(sd):
    """The tag the picker stands for; raises vocab.VocabError while something is missing."""
    if sd.tag_kind in ("", 'NONE'):
        raise vocab.VocabError("the tag list is missing")
    if sd.tag_kind == vocab.PLAIN:
        return sd.tag_plain
    slots = vocab.slots(sd.tag_kind)
    values = {"role": picked_role(sd), "word": sd.tag_word, "zone": sd.tag_zone, "plugin": sd.tag_plugin,
              "id": sd.tag_form}
    if "condition" in slots:
        values["condition"] = vocab.condition(sd.tag_fact, sd.tag_op, sd.tag_value)
    for s in slots:
        if s not in values:       # a slot a newer list brought: typed
            values[s] = sd.tag_value
    return vocab.fill(sd.tag_kind, values)


class SSF_SceneData(bpy.types.PropertyGroup):
    tag_kind: bpy.props.EnumProperty(name="Kind", description="What the tag says", items=tag_kind_items)
    tag_word: bpy.props.EnumProperty(name="Word", description="The interaction this scene plays", items=tag_word_items)
    tag_role: bpy.props.EnumProperty(name="Role", description="Which of this scene's roles the tag is about",
                                     items=tag_role_items)
    tag_fact: bpy.props.EnumProperty(name="Fact", description="What the calling mod tells SIF", items=tag_fact_items)
    tag_op: bpy.props.EnumProperty(name="Is", description="How the fact compares with the number", items=OP_ITEMS)
    tag_value: bpy.props.StringProperty(name="Number", description="The number to compare with, e.g. 2 or 0.58")
    tag_zone: bpy.props.EnumProperty(name="Zone", description="The body zone", items=tag_zone_items)
    tag_plain: bpy.props.EnumProperty(name="Tag", description="A free tag for the OSF browser", items=tag_plain_items)
    tag_plugin: bpy.props.StringProperty(name="Plugin", description="The plugin the keyword is in, e.g. starfield.esm",
                                         default="starfield.esm")
    tag_form: bpy.props.StringProperty(name="Keyword Id", description="The keyword's form id, e.g. 0x0009eb73")
    pack_path: bpy.props.StringProperty(
        name="Pack File", default="",
        update=folders.path_updater("pack", "pack_path"),
        description="The pack's .osf.json in your work folder (never the game folder). New Pack makes one")
    scene_pick: bpy.props.EnumProperty(name="Scene", items=scene_items)
    scene_id: bpy.props.StringProperty(name="Id", default="")
    scene_name: bpy.props.StringProperty(name="Name", default="")
    tags: bpy.props.CollectionProperty(type=SSF_TagItem)
    extra_tag: bpy.props.StringProperty(name="More Tags", description="Tags to add, separated by commas", default="")
    roles: bpy.props.CollectionProperty(type=SSF_RoleItem)
    stages: bpy.props.CollectionProperty(type=SSF_StageItem)
    entry: bpy.props.StringProperty(default="")       # an interaction's first piece
    tree_name: bpy.props.StringProperty(default="")   # the word its sets begin with (siren)
    shape: bpy.props.EnumProperty(name="Shape", items=SHAPE_ITEMS, default='STAGES', update=on_shape)
    show_all_clips: bpy.props.BoolProperty(
        name="Show All Clips", default=False,
        description="List every race's clips in the clip lists, not only the role's race")
    raw: bpy.props.StringProperty(default="")
    loaded_from: bpy.props.StringProperty(default="")
    clean_sig: bpy.props.StringProperty(default="")     # 2.5.84: panel_sig when last loaded, made new or written
    # New Pack (starter_bl.py)
    new_pack_name: bpy.props.StringProperty(name="Name", description="What people see, e.g. Hug Pack", default="")
    new_pack_in: bpy.props.StringProperty(name="Keep In", description="The folder you work in (blank: Documents). "
                                          "Not the game's folder: the zip is what you install", subtype='DIR_PATH', default="")
    new_pack_undress: bpy.props.BoolProperty(name="Undress Actors", default=False,
                                             description="OSF takes the actors' clothes off for this pack's scenes")


# ---------------------------------------------------------------------------------------------
# Fill and gather
# ---------------------------------------------------------------------------------------------

def set_tags(sd, tags):
    sd.tags.clear()
    for t in tags:
        item = sd.tags.add()
        item.name, item.on = t, True
    for t in scenepack.KNOWN_TAGS:
        if t not in tags:
            item = sd.tags.add()
            item.name, item.on = t, False


def fill_role(item, role):
    item.raw = json.dumps(role)
    item.name = role.get("name", "")
    race = (role.get("filters") or {}).get("race")
    text = scenepack.race_text(race)
    pick = next((k for k, ref in RACE_REFS.items() if ref.lower() == text.lower()), None)
    _filling[0] = True
    try:
        item.race_pick = pick or 'CUSTOM'
    finally:
        _filling[0] = False
    item.race = text if pick is None else ""
    item.sex = scenepack.role_sex(role)
    off = role.get("offset")
    item.use_offset = isinstance(off, dict)
    off = off if isinstance(off, dict) else {}
    item.ox, item.oy, item.oz, item.heading = (float(off.get(k, 0.0)) for k in scenepack.OFFSET_KEYS)


def fill_sexes(sd):
    """Roles loaded before 2.5.78 have no Sex: take it from the role as the pack had it."""
    for item in sd.roles:
        if item.raw and not item.is_property_set("sex"):
            try:
                item.sex = scenepack.role_sex(json.loads(item.raw))
            except (ValueError, AttributeError):
                pass


def clip_text(clip):
    return scenepack.clip_path(clip)


def fill_stage(item, stage, n_roles):
    item.raw = json.dumps(stage)
    item.clips.clear()
    clips = stage.get("clips") or []
    for i in range(max(n_roles, len(clips))):
        c = item.clips.add()
        c.path = clip_text(clips[i]) if i < len(clips) else ""
    item.cue_json = json.dumps(stage.get("cue") or [])
    item.cue_source = 'KEEP'
    fill_timing(item, stage)


def fill_scene(sd, scene, source=""):
    sd.raw = json.dumps(scene)
    sd.loaded_from = source
    sd.scene_id = scene.get("id", "")
    sd.scene_name = scene.get("name", "")
    set_tags(sd, scene.get("tags") or [])
    sd.roles.clear()
    for role in scene.get("roles") or []:
        fill_role(sd.roles.add(), role if isinstance(role, dict) else {"name": str(role)})
    sd.stages.clear()
    sd.entry, sd.tree_name = "", ""
    if "nodes" in scene:
        parts = scenepack.three_part_nodes(scene)
        if parts is None:
            from . import interact_bl
            interact_bl.fill(sd, scene)
            return
        for node in parts:
            item = sd.stages.add()
            fill_stage(item, {"clips": scenepack.part_clips(node), "cue": node.get("cue") or []}, len(sd.roles))
            item.raw = json.dumps(node)
        sd.shape = 'THREE'   # after the parts are in: its update only adds parts when fewer than three
        return
    sd.shape = 'STAGES'
    for stage in scene.get("stages") or []:
        fill_stage(sd.stages.add(), stage if isinstance(stage, dict) else {"clips": stage}, len(sd.roles))


def new_scene(sd):
    sd.shape = 'STAGES'
    fill_scene(sd, {})
    sd.raw = ""
    role = sd.roles.add()
    role.name = "human"
    stage = sd.stages.add()
    stage.clips.add()
    mark_clean(sd)


# What the panel holds that is not the scene itself: pickers, the pack, New Pack's fields.
SIG_SKIP = {"rna_type", "status", "name", "pack_path", "scene_pick", "extra_tag", "show_all_clips", "loaded_from", "clean_sig",
            "clip_body"}


TREE_KEYS = {"node_id", "piece_kind", "edges", "set_name", "set_number", "set_part", "actor", "entry", "tree_name"}


def _sig_of(group, top=False):
    out = {}
    for p in group.bl_rna.properties:
        k = p.identifier
        if k in TREE_KEYS and p.type != 'COLLECTION' and getattr(group, k) == p.default:
            continue      # 2.5.122: fields only an interaction fills; a file from before has the same fingerprint
        if (k in SIG_SKIP and not (k == "name" and not top)) or (top and k.startswith(("tag_", "new_pack"))):
            continue
        if p.type == 'POINTER':
            continue
        v = getattr(group, k)
        if p.type == 'COLLECTION':
            if k in TREE_KEYS and not len(v):
                continue
            out[k] = [_sig_of(i) for i in v]
        elif isinstance(v, float):
            out[k] = round(v, 5)
        elif isinstance(v, (str, int, bool)):
            out[k] = v
    return out


def panel_sig(sd):
    """A fingerprint of the scene in the panel (2.5.84, review 39)."""
    import hashlib
    return hashlib.md5(json.dumps(_sig_of(sd, True), sort_keys=True).encode("utf-8")).hexdigest()


def mark_clean(sd):
    sd.clean_sig = panel_sig(sd)


def unwritten(sd):
    """True when the panel's scene was changed since it was loaded, made new or written. A file from
    before 2.5.84 has no fingerprint yet: not asked about."""
    return bool(sd.clean_sig) and sd.clean_sig != panel_sig(sd)


class UnwrittenAsk:
    """Load Scene and New Scene replaced unwritten edits without a word (review 39): clicked in the
    panel they ask first; run from a script they do as before."""

    def invoke(self, context, _event):
        if not unwritten(context.scene.ssf_scene):
            return self.execute(context)
        return context.window_manager.invoke_props_dialog(self, width=460)

    def draw(self, context):
        sd = context.scene.ssf_scene
        look.note(self.layout, context, f"{sd.scene_id.strip() or 'The scene in the panel'} has changes that are not "
                                        "written to the pack.", 'ERROR')
        look.note(self.layout, context, "OK drops them. To keep them, cancel and use Write Scene to Pack first.")


def role_race(item):
    return item.race if item.race_pick == 'CUSTOM' else RACE_REFS[item.race_pick]


def stored_cues(stage):
    try:
        cues = json.loads(stage.cue_json or "[]")
    except ValueError:
        return []
    return cues if isinstance(cues, list) else []


NO_EXPORT_NONE = "No cues: these clips were not exported from this file"
NO_EXPORT_KEEP = "Keeping the pack's cues: these clips were not exported from this file"


def cue_choice(scene, stage, notes):
    """(cue list, fallback line or "") for a stage, from the panel's choice.

    From export with no list recorded for the stage's clips falls back by itself: to the cues the
    pack already has when the scene was loaded with some, else to none. The fallback line says so.
    """
    if stage.cue_source == 'NONE':
        return [], ""
    if stage.cue_source == 'KEEP':
        return stored_cues(stage), ""
    try:
        recorded = json.loads(scene.get(CUES_KEY, "{}"))
    except ValueError:
        recorded = {}
    for n, c in enumerate(stage.clips):
        base = c.path.replace("\\", "/").rsplit("/", 1)[-1]
        if base in recorded:
            if n > 0:
                notes.append(f"cues taken from {base}, the role {n + 1} clip; OSF times them on the first role's clip")
            return recorded[base], ""
    kept = stored_cues(stage)
    return (kept, NO_EXPORT_KEEP) if kept else ([], NO_EXPORT_NONE)


def stage_cues(scene, stage, notes):
    """The cue list for a stage, from the panel's choice (with its fallback)."""
    return cue_choice(scene, stage, notes)[0]


def gather(context):
    """(scene dict, notes, problems) from the panel."""
    scene = context.scene
    sd = scene.ssf_scene
    notes, problems = [], []
    try:
        raw = json.loads(sd.raw) if sd.raw else {}
    except ValueError:
        raw = {}
    roles = []
    from . import packimport_bl
    for n, item in enumerate(sd.roles):
        try:
            rraw = json.loads(item.raw) if item.raw else {}
        except ValueError:
            rraw = {}
        # 2.5.81: a role playing a clip brought in from another pack takes that pack's role settings
        rraw, took = packimport_bl.with_pack_settings(
            rraw, [st.clips[n].path.strip() for st in sd.stages if n < len(st.clips)])
        if took:
            notes.append(f"role {item.name.strip() or n + 1} {took}")
        offset = scenepack.offset_value(item.ox, item.oy, item.oz, item.heading) if item.use_offset else None
        roles.append(scenepack.build_role(rraw, item.name.strip(), role_race(item), offset,
                                          # a role loaded before 2.5.78 has no Sex yet: keep what the pack says
                                          item.sex if item.is_property_set("sex") else None))
    three = sd.shape == 'THREE'
    tree = sd.shape == 'TREE'
    if three and len(sd.stages) != 3:
        problems.append(f"a Start, Loop, End scene has exactly three parts; this one has {len(sd.stages)}")
    stages, parts = [], []
    for i, st in enumerate([] if tree else sd.stages):
        try:
            sraw = json.loads(st.raw) if st.raw else {}
        except ValueError:
            sraw = {}
        where = f"{PART_NAMES[i]} part" if three and i < 3 else f"stage {i + 1}"
        clips = [c.path.strip().replace("\\", "/") for c in st.clips][:len(sd.roles)]
        # A clip given as an object in the pack keeps its other keys.
        old_clips = (scenepack.part_clips(sraw) if three and "stages" in sraw else sraw.get("clips")) or []
        for n, c in enumerate(clips):
            if n < len(old_clips) and isinstance(old_clips[n], dict):
                kept = {k: v for k, v in old_clips[n].items() if k != "path"}
                kept = {"file": c, **{k: v for k, v in kept.items() if k != "file"}}   # 2.5.82: OSF's key
                clips[n] = kept
        cues, fallback = cue_choice(scene, st, notes)
        if fallback:
            notes.append(f"{where}: {fallback}")
        if three:
            # A part loaded from a stage list (shape switched) starts without the stage's keys.
            parts.append(((sraw if "edges" in sraw else None), clips, cues))
        else:
            if "edges" in sraw:
                sraw = {}
            stages.append(scenepack.build_stage(sraw, clips, cues, item_timing(st)))
    tags = [t.name for t in sd.tags if t.on]
    if sd.scene_id.strip().endswith("."):    # 2.5.82 (review): New Pack starts the Id as "<pack>."
        problems.append(f"the Id ends in a dot: finish it after the dot (for example {sd.scene_id.strip()}hug)")
    if tree:
        from . import interact_bl
        out = interact_bl.build(scene, raw, tags, roles, notes, problems)
    elif three:
        if len(parts) != 3:
            return {"id": sd.scene_id.strip(), "nodes": []}, notes, problems
        out = scenepack.build_three_part(raw, sd.scene_id.strip(), sd.scene_name.strip(), tags, roles, parts)
    else:
        out = scenepack.build_scene(raw, sd.scene_id.strip(), sd.scene_name.strip(), tags, roles, stages)
    if scene.ssf_scene_write_props and tree:
        from . import props_bl
        if any(props_bl.carrier(p)[0] is not None for p in props_bl.props_in(scene)):
            notes.append("props are not written into an interaction yet; what the pack already has stays")
    elif scene.ssf_scene_write_props:
        from . import props_bl
        role_races = [(item.name.strip(), race_name(item)) for item in sd.roles]
        props, prop_notes, prop_problems = props_bl.scene_props(scene, role_races)
        problems.extend(prop_problems)
        if props:
            scenepack.apply_props(out, props)
            def where(p):
                by_part = p[3] if len(p) > 3 else {}
                if three and by_part:
                    return "; ".join(f"{part} {e['attachmentNode']}" for part, (_r, e) in by_part.items())
                return p[2]["attachmentNode"] + (f" ({p[1]})" if p[1] else "")
            notes.append("props: " + ", ".join(f"{p[0]} on {where(p)}" for p in props))
        notes.extend(prop_notes)
    problems.extend(part_words(p) for p in scenepack.check_scene(out))
    return out, notes, problems


def scene_clip_lists(out):
    """[[clip ref per role]] per stage or part, for the length check."""
    if "nodes" in out:
        return [[clip_text(c) for c in scenepack.part_clips(n)] for n in out.get("nodes") or []]
    return [[clip_text(c) for c in (st.get("clips") or [] if isinstance(st, dict) else [st])] for st in out.get("stages") or []]


def scene_warnings(out):
    if "nodes" in out and scenepack.three_part_nodes(out) is None:
        return scenepack.graph_warnings(out)      # an interaction: its part ids are his own names
    return [part_words(w) for w in scenepack.graph_warnings(out)] if "nodes" in out else scenepack.timing_warnings(out)


def sif_warnings(sd, out):
    """What SIF would ignore or play wrong in the scene as it would be written (2.5.64)."""
    v = vocab.get()
    tags = out.get("tags") or []
    parts = out.get("nodes") or out.get("stages") or []
    cids = [str(c.get("id", "")) for p in parts if isinstance(p, dict) for c in p.get("cue") or [] if isinstance(c, dict)]
    roles = [(r.name.strip(), race_name(r)) for r in sd.roles]
    more = []
    if sd.shape == 'TREE':
        from . import interact, interact_bl
        tags = [t for t in tags if not str(t).lower().startswith(interact.TAG)]
        more = interact.warnings(interact_bl.pieces(sd), sd.entry) + interact_bl.status_lines(sd)
    return (more + vocab.check_id(sd.scene_id, sd.scene_name, scene_clip_lists(out))
            + vocab.check_tags(v, tags, [n for n, _race in roles])
            + vocab.check_sizes(tags, roles, scene_clip_lists(out)) + vocab.check_cues(v, cids))


def panel_warnings(scene):
    """The same checks from the panel's fields, for drawing (writes nothing, reads no clip)."""
    sd = scene.ssf_scene
    out = {"tags": [t.name for t in sd.tags if t.on],
           "stages": [{"clips": [c.path.strip() for c in st.clips][:len(sd.roles)], "cue": cue_choice(scene, st, [])[0]}
                      for st in sd.stages]}
    return sif_warnings(sd, out)


def replaces(sd):
    """(line, whether it is a surprise) saying what Write Scene would do to the pack file."""
    sid, path = sd.scene_id.strip(), pack_path(sd)
    try:
        key = (path, os.path.getmtime(path))
        if _pack_cache["key"] != key:
            _pack_cache.update(key=key, data=scenepack.load_pack(path)[1])
        old = scenepack.get_scene(_pack_cache["data"], sid)
    except (OSError, scenepack.PackError):
        return "", False
    if not sid:
        return "", False
    if old is None:
        return f"Adds a new scene: {sid}", False
    had = {c.rsplit("/", 1)[-1] for clips in scene_clip_lists(old) for c in clips if c}
    now = {c.path.strip().replace("\\", "/").rsplit("/", 1)[-1] for st in sd.stages for c in st.clips if c.path.strip()}
    if had and now and not had & now:
        return f"REPLACES {sid}, which now plays other clips ({', '.join(sorted(had)[:2])})", True
    return f"Updates {sid}", False


_pack_cache = {"key": None, "data": None}


def clip_lengths(path, clip_lists):
    """{clip ref: seconds or None} for the clips, read from the pack's data folder."""
    from . import contact
    out = {}
    for clips in clip_lists:
        for ref in clips:
            if ref in out:
                continue
            try:
                with open(scenepack.clip_file(path, ref), encoding="utf-8") as fh:
                    out[ref] = contact.time_range(json.load(fh))[1]
            except (OSError, ValueError):
                out[ref] = other_pack_seconds(path, ref)
    return out


def other_pack_file(path, ref):
    """A clip of another pack (2.5.80): the file it was brought in from, else the one in the game's
    Data folder; "" when it is not on this machine. Such clips may be .glb and gzipped."""
    from . import packbrowse, packimport_bl
    return packimport_bl.file_of(ref) or packbrowse.ClipFinder(game_data_folder(bpy.context)).find(path, ref)


def other_pack_seconds(path, ref):
    from . import packbrowse
    file = other_pack_file(path, ref)
    return packbrowse.clip_seconds(file) if file else None


def problem_summary(problems):
    """One short status line; the full list is in the popup and the preview text."""
    if len(problems) == 1 and len(problems[0]) <= 110:
        return f"Not written: {problems[0]}"
    return f"Not written: {len(problems)} problem(s), one per line in the '{PREVIEW_TEXT}' text"


def problem_lines(problems, width=90):
    """The problems for a popup: one entry each, long ones wrapped."""
    import textwrap
    out = []
    for p in problems:
        wrapped = textwrap.wrap(p, width) or [""]
        out.append((wrapped[0], 'ERROR'))
        out += [(w, 'BLANK1') for w in wrapped[1:]]
    return out


def show_problems(context, problems):
    """A popup with one line per problem, where there is a window to show it in."""
    wm = getattr(context, "window_manager", None)
    if bpy.app.background or wm is None or getattr(context, "window", None) is None:
        return False   # no screen to show it on (it crashes Blender 3.6 in the background)
    lines = problem_lines(problems)

    def draw(menu, _context):
        for text, icon in lines:
            menu.layout.label(text=text, icon=icon)
    wm.popup_menu(draw, title="Not written to the pack", icon='ERROR')
    return True


def show_text(lines):
    block = bpy.data.texts.get(PREVIEW_TEXT) or bpy.data.texts.new(PREVIEW_TEXT)
    block.clear()
    block.write("\n".join(lines) + "\n")
    return block


# ---------------------------------------------------------------------------------------------
# Operators
# ---------------------------------------------------------------------------------------------

class SSF_OT_SceneLoad(UnwrittenAsk, bpy.types.Operator):
    """Read the picked scene from the pack file into the panel"""
    bl_idname = "scene_forge.scene_load"
    bl_label = "Load Scene"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        sd = context.scene.ssf_scene
        path = pack_path(sd)
        try:
            _text, data = scenepack.load_pack(path)
        except scenepack.PackError as err:
            self.report({'ERROR'}, str(err))
            return {'CANCELLED'}
        found = scenepack.get_scene(data, sd.scene_pick)
        if found is None:
            self.report({'WARNING'}, "Pick a scene from the pack")
            return {'CANCELLED'}
        if "nodes" in found and scenepack.three_part_nodes(found) is None:
            from . import interact
            why = interact.refusal(found)
            if why:
                self.report({'ERROR'}, f"{found['id']} cannot be opened as an interaction: {why}. Nothing loaded")
                return {'CANCELLED'}
        if not editable(found):
            self.report({'ERROR'}, f"{found['id']} uses role templates or clip settings this panel would lose; "
                                   "open it in the Pack Browser instead. Nothing loaded")
            return {'CANCELLED'}
        fill_scene(sd, found, path)
        load_chest_ticks(sd, path, found.get("id", ""))
        folders.add_recent_pack(path)
        pack_clips(sd)   # reads each clip's race and length once, so the panel can show them
        mark_clean(sd)
        self.report({'INFO'}, f"Loaded {found['id']} from {os.path.basename(path)}")
        return {'FINISHED'}


def editable(scene):
    """False for a scene the panel would lose something of when writing it back (2.5.73): roles taken from
    the file's templates or cast, or clips given with settings but no file."""
    roles = scene.get("roles") or []
    if any(not isinstance(r, dict) or "id" in r for r in roles):
        return False
    stages = list(scene.get("stages") or []) + [s for n in scene.get("nodes") or [] for s in n.get("stages") or []]
    lists = [(s.get("clips") or []) if isinstance(s, dict) else s for s in stages]
    return all(len(clips) <= len(roles) and all(isinstance(c, str) or bool(scenepack.clip_path(c)) for c in clips) for clips in lists)


def load_chest_ticks(sd, pack, scene_id):
    """Tick Hands follow chest on the parts the Morph Follow file lists for this scene (2.5.54)."""
    from . import morphfollow
    try:
        entry = (morphfollow.read(morphfollow.file_for(pack)).get("scenes") or {}).get(scene_id) or {}
    except (ValueError, OSError):
        entry = {}
    parts = entry.get("parts", [])
    young = (entry.get("young") or {}).get("parts", [])
    for i, st in enumerate(sd.stages):
        st.follow_chest = sd.shape == 'THREE' and i < 3 and NODE_IDS[i] in parts
        st.follow_young = sd.shape == 'THREE' and i < 3 and NODE_IDS[i] in young


class SSF_OT_SceneNew(UnwrittenAsk, bpy.types.Operator):
    """Start a new scene in the panel (one human role, one stage)"""
    bl_idname = "scene_forge.scene_new"
    bl_label = "New Scene"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        new_scene(context.scene.ssf_scene)
        return {'FINISHED'}


class SSF_OT_TagAdd(bpy.types.Operator):
    """Add the typed tags (separated by commas), ticked"""
    bl_idname = "scene_forge.tag_add"
    bl_label = "Add Tags"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        sd = context.scene.ssf_scene
        put_tags(sd, [p.strip() for p in sd.extra_tag.split(",") if p.strip()])
        sd.extra_tag = ""
        return {'FINISHED'}


def put_tags(sd, tags):
    """Tick these tags, adding the ones not in the list yet."""
    for t in tags:
        item = next((x for x in sd.tags if x.name == t), None)
        if item is None:
            item = sd.tags.add()
            item.name = t
        item.on = True


class SSF_OT_TagPick(bpy.types.Operator):
    """Add the tag made above, ticked"""
    bl_idname = "scene_forge.tag_pick"
    bl_label = "Add This Tag"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        sd = context.scene.ssf_scene
        try:
            tag = picked_tag(sd)
        except vocab.VocabError as err:
            self.report({'WARNING'}, f"No tag added: {err}")
            return {'CANCELLED'}
        put_tags(sd, [tag])
        self.report({'INFO'}, f"Added {tag}")
        return {'FINISHED'}


class SSF_OT_TagToggle(bpy.types.Operator):
    bl_idname = "scene_forge.tag_toggle"
    bl_label = "Tag"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}
    tag: bpy.props.StringProperty(options={'HIDDEN'})

    @classmethod
    def description(cls, _context, properties):
        return vocab.tag_hover(vocab.get(), properties.tag)

    def execute(self, context):
        item = next((x for x in context.scene.ssf_scene.tags if x.name == self.tag), None)
        if item is None:
            return {'CANCELLED'}
        item.on = not item.on
        return {'FINISHED'}


class SSF_OT_SizeTags(bpy.types.Operator):
    bl_idname = "scene_forge.size_tags"
    bl_label = "Size Tags"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}
    role: bpy.props.IntProperty(options={'HIDDEN'})
    stage: bpy.props.StringProperty(options={'HIDDEN'})

    @classmethod
    def description(cls, context, properties):
        roles = context.scene.ssf_scene.roles
        if not 0 <= properties.role < len(roles):
            return ""
        role = roles[properties.role]
        group = vocab.size_group(race_name(role))
        if not properties.stage or group is None:
            return "Take this role's size tags off: the scene plays at every size"
        return (f"Play this scene only for a {properties.stage} ({vocab.stage_size(group, properties.stage):.2f}). "
                "Replaces this role's size tags with:\n"
                + "\n".join(vocab.size_tags(role.name.strip(), group, properties.stage)))

    def execute(self, context):
        sd = context.scene.ssf_scene
        if not 0 <= self.role < len(sd.roles):
            return {'CANCELLED'}
        name, group = sd.roles[self.role].name.strip(), vocab.size_group(race_name(sd.roles[self.role]))
        if not name or group is None or self.stage not in ("",) + vocab.STAGES:
            self.report({'WARNING'}, "Size tags need a named creature role")
            return {'CANCELLED'}
        for i in reversed(range(len(sd.tags))):
            if vocab.is_size_tag(sd.tags[i].name, name, self.role + 1):
                sd.tags.remove(i)
        if self.stage:
            put_tags(sd, vocab.size_tags(name, group, self.stage))
        self.report({'INFO'}, f"{name}: {self.stage or 'every size'}")
        return {'FINISHED'}


def size_stage(sd, index):
    """The stage whose size tags this role has now, "" for none, or None for other size tags."""
    name, group = sd.roles[index].name.strip(), vocab.size_group(race_name(sd.roles[index]))
    have = {t.name for t in sd.tags if t.on and vocab.is_size_tag(t.name, name, index + 1)}
    if not have:
        return ""
    return next((s for s in vocab.STAGES if set(vocab.size_tags(name, group, s)) == have), None)


def draw_tag_picker(body, context, sd, add="scene_forge.tag_pick"):
    v = vocab.get()
    if v.problem:
        look.note(body, context, v.problem, 'ERROR')
    col = look.fields(body)
    col.prop(sd, "tag_kind")
    if sd.tag_kind == vocab.PLAIN:
        col.prop(sd, "tag_plain")
    else:
        attrs = {"role": ("tag_role",), "word": ("tag_word",), "zone": ("tag_zone",), "plugin": ("tag_plugin",),
                 "id": ("tag_form",), "condition": ("tag_fact",)}
        for slot in vocab.slots(sd.tag_kind):
            for attr in attrs.get(slot, ("tag_value",)):
                col.prop(sd, attr)
            if slot == "condition" and vocab.fact_parts(sd.tag_fact)[1]:
                col.prop(sd, "tag_op")
                col.prop(sd, "tag_value")
    try:
        text, icon = picked_tag(sd), 'CHECKMARK'
    except vocab.VocabError as err:
        text, icon = str(err), 'INFO'
    row = look.buttons(body)
    row.operator(add, icon='ADD')
    row.label(text=text, icon=icon)


def draw_tags(layout, context, sd):
    """The scene's tags, the size buttons, the picker, and the known tags not used."""
    on = [t for t in sd.tags if t.on]
    body = look.section(layout, f"Tags on This Scene ({len(on)})", 'BOOKMARKS')

    def chip(row, text, t):
        row.operator("scene_forge.tag_toggle", text=text, icon='CHECKBOX_HLT' if t.on else 'CHECKBOX_DEHLT',
                     depress=t.on).tag = t.name
    look.flow(body, context, [(t.name, t) for t in on], chip)
    if on:
        look.tip(body, context, "Click a tag to take it off; hover over it for what it does.")
    else:
        look.note(body, context, "None yet")
    for i, r in enumerate(sd.roles):
        if r.name.strip() and vocab.size_group(race_name(r)) is not None:
            now = size_stage(sd, i)
            sub = look.group(body, f"Plays for {r.name} of Size" + (" (its own size tags now)" if now is None else ""))
            row = sub.row(align=True)
            row.alignment = 'LEFT'
            for stage, text in [("", "Any")] + [(s, s.capitalize()) for s in vocab.STAGES]:
                op = row.operator("scene_forge.size_tags", text=text, depress=now == stage)
                op.role, op.stage = i, stage
    body = look.section(layout, "Add a Tag", 'ADD', fold="addtag")
    if body is not None:
        draw_tag_picker(body, context, sd)
        sub = look.group(body, "Or Type Tags")
        row = sub.row(align=True)
        row.prop(sd, "extra_tag", text="")
        row.operator("scene_forge.tag_add", text="", icon='ADD')
    off = [t for t in sd.tags if not t.on]
    body = look.section(layout, f"Other Tags ({len(off)})", 'BOOKMARKS', fold="othertags", closed=True)
    if body is not None:
        look.tip(body, context, "Click one to put it on.")
        look.flow(body, context, [(t.name, t) for t in off], chip)


def new_role_name(sd, human=True):
    """human, human2 ...: a new role is Human (2.5.84); picking another race renames it xeno, xeno2 ...
    (race_picked), the names FF's scenes use (role1 was one SIF tags never matched)."""
    base, used = "human" if human else "xeno", {r.name.strip().lower() for r in sd.roles}
    return next(n for n in [base] + [f"{base}{i}" for i in range(2, 99)] if n not in used)


class SSF_OT_RoleAdd(bpy.types.Operator):
    """Add a role (and a clip slot for it on every stage)"""
    bl_idname = "scene_forge.role_add"
    bl_label = "Add Role"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        sd = context.scene.ssf_scene
        name = new_role_name(sd)
        role = sd.roles.add()
        role.name = name
        role.race_pick = 'HUMAN'     # 2.5.84 (his ruling): a new role is Human; pick the race after
        for st in sd.stages:
            while len(st.clips) < len(sd.roles):
                st.clips.add()
        return {'FINISHED'}


class SSF_OT_RoleRemove(bpy.types.Operator):
    """Remove this role and its clip on every stage"""
    bl_idname = "scene_forge.role_remove"
    bl_label = "Remove Role"
    bl_options = {'REGISTER', 'UNDO'}
    index: bpy.props.IntProperty()

    def execute(self, context):
        sd = context.scene.ssf_scene
        if not 0 <= self.index < len(sd.roles):
            return {'CANCELLED'}
        sd.roles.remove(self.index)
        for st in sd.stages:
            if self.index < len(st.clips):
                st.clips.remove(self.index)
        return {'FINISHED'}


class SSF_OT_StageAdd(bpy.types.Operator):
    """Add a stage with a clip slot per role"""
    bl_idname = "scene_forge.stage_add"
    bl_label = "Add Stage"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        sd = context.scene.ssf_scene
        st = sd.stages.add()
        for _ in sd.roles:
            st.clips.add()
        return {'FINISHED'}


class SSF_OT_StageRemove(bpy.types.Operator):
    """Remove this stage"""
    bl_idname = "scene_forge.stage_remove"
    bl_label = "Remove Stage"
    bl_options = {'REGISTER', 'UNDO'}
    index: bpy.props.IntProperty()

    def execute(self, context):
        sd = context.scene.ssf_scene
        if not 0 <= self.index < len(sd.stages):
            return {'CANCELLED'}
        sd.stages.remove(self.index)
        return {'FINISHED'}


class SSF_OT_ClipFromExport(bpy.types.Operator):
    """Use the clip you exported last, as the pack lists it"""
    bl_idname = "scene_forge.clip_from_export"
    bl_label = "Use Last Export"
    bl_options = {'REGISTER', 'UNDO'}
    stage: bpy.props.IntProperty()
    role: bpy.props.IntProperty()

    def execute(self, context):
        scene = context.scene
        sd = scene.ssf_scene
        last = scene.get(LAST_EXPORT_KEY, "")
        if not last:
            self.report({'WARNING'}, "No clip exported yet in this file")
            return {'CANCELLED'}
        ref = scenepack.clip_ref(pack_path(sd), last)
        if ref is None:
            self.report({'WARNING'}, f"{last} is not inside the pack's folder; export it under the pack's OSF folder")
            return {'CANCELLED'}
        try:
            sd.stages[self.stage].clips[self.role].path = ref
        except IndexError:
            return {'CANCELLED'}
        return {'FINISHED'}


# ---------------------------------------------------------------------------------------------
# Pickers: clips (dropdown and browse), recent packs
# ---------------------------------------------------------------------------------------------

_enum_keep = {}   # Blender needs the enum item strings kept alive while a dropdown is open


def race_name(role):
    """The KNOWN_RACES name for a role ("" for a custom race form)."""
    if role.race_pick == 'CUSTOM':
        return ""
    return next((n for n, _ref in scenepack.KNOWN_RACES if n.upper() == role.race_pick), "")


def pack_clips(sd):
    """[clipcat.ClipInfo] for the panel's pack ([] when the pack does not read)."""
    path = pack_path(sd)
    try:
        _text, data = scenepack.load_pack(path)
    except scenepack.PackError:
        return []
    return clipcat.list_clips(path, data, utils.get_templates_dir())


def role_body(role):
    """"" (any), "Female", "Male" or "VCO": the role's Clips For choice; Human roles only."""
    if role.race_pick != 'HUMAN' or role.clip_body == 'ANY':
        return ""
    return {'FEMALE': "Female", 'MALE': "Male", 'VCO': "VCO"}[role.clip_body]


def role_clip_list(sd, role_index):
    """[(ClipInfo, label, tooltip)] the clip dropdown offers this role."""
    role = sd.roles[role_index] if 0 <= role_index < len(sd.roles) else None
    race = race_name(role) if role else ""
    body = role_body(role) if role else ""
    return clipcat.role_list(pack_clips(sd), race, body, sd.show_all_clips)


def clip_enum_items(self, context):
    sd = context.scene.ssf_scene
    items = [(c.ref, text, tip) for c, text, tip in role_clip_list(sd, self.role)]
    from . import packimport_bl
    have = {i[0] for i in items}
    for ref, pack, secs, _file in packimport_bl.pack_clips_here():   # 2.5.80
        if ref not in have:
            name = ref.rsplit("/", 1)[-1]
            items.append((ref, f"{name}  \u00b7 {secs:.2f} s  \u00b7 from {pack or 'another pack'}",
                          f"{ref}: the pack's own clip, brought into this file; the scene lists the original"))
    if not items:
        role = sd.roles[self.role] if 0 <= self.role < len(sd.roles) else None
        what = f"no {race_name(role)} clips" if role and race_name(role) else "no clips"
        items = [('NONE', f"({what} found next to the pack; tick Show All Clips for every race)", "")]
    _enum_keep["clips"] = items
    return items


def set_clip(sd, stage, role, ref):
    try:
        sd.stages[stage].clips[role].path = ref
    except IndexError:
        return False
    return True


class SSF_OT_ClipPick(bpy.types.Operator):
    """Pick this role's clip from the clips found next to the pack (only this role's race, unless Show All Clips)"""
    bl_idname = "scene_forge.clip_pick"
    bl_label = "Pick Clip"
    bl_options = {'REGISTER', 'UNDO'}
    bl_property = "clip"
    stage: bpy.props.IntProperty(options={'HIDDEN'})
    role: bpy.props.IntProperty(options={'HIDDEN'})
    clip: bpy.props.EnumProperty(name="Clip", items=clip_enum_items)

    def invoke(self, context, _event):
        context.window_manager.invoke_search_popup(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        if self.clip == 'NONE':
            return {'CANCELLED'}
        if not set_clip(context.scene.ssf_scene, self.stage, self.role, self.clip):
            return {'CANCELLED'}
        self.report({'INFO'}, f"Clip: {clipcat.display_name(self.clip)} ({self.clip})")
        return {'FINISHED'}


class SSF_OT_ClipBrowse(bpy.types.Operator):
    """Pick this role's clip file in the file browser; it is stored the way the pack lists it"""
    bl_idname = "scene_forge.clip_browse"
    bl_label = "Browse Clip"
    bl_options = {'REGISTER', 'UNDO'}
    stage: bpy.props.IntProperty(options={'HIDDEN'})
    role: bpy.props.IntProperty(options={'HIDDEN'})
    filepath: bpy.props.StringProperty(subtype='FILE_PATH', options={'SKIP_SAVE'})
    filter_glob: bpy.props.StringProperty(default="*.gltf;*.glb", options={'HIDDEN'})

    def invoke(self, context, _event):
        sd = context.scene.ssf_scene
        current = ""
        try:
            current = sd.stages[self.stage].clips[self.role].path.strip()
        except IndexError:
            pass
        here = scenepack.clip_file(pack_path(sd), current) if current else ""
        self.filepath = here if here and os.path.isfile(here) else folders.start_path("clips")
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        sd = context.scene.ssf_scene
        path = bpy.path.abspath(self.filepath)
        if not os.path.isfile(path):
            self.report({'WARNING'}, "Pick a clip file (.gltf).")
            return {'CANCELLED'}
        ref = scenepack.clip_ref(pack_path(sd), path)
        if ref is None:
            self.report({'WARNING'}, f"{path} is not inside the pack's folder ({scenepack.data_root(pack_path(sd))}); "
                                     "the pack can only list clips under its own OSF folder")
            return {'CANCELLED'}
        if not set_clip(sd, self.stage, self.role, ref):
            return {'CANCELLED'}
        folders.remember("clips", path)
        clipcat.read_clip(path, utils.get_templates_dir())
        self.report({'INFO'}, f"Clip: {ref}")
        return {'FINISHED'}


def pack_enum_items(_self, _context):
    items = [(p, os.path.basename(p), p) for p in folders.recent_packs(extra=[DEFAULT_PACK])]
    _enum_keep["packs"] = items or [('NONE', "(no packs used yet)", "")]
    return _enum_keep["packs"]


class SSF_OT_PackRecent(bpy.types.Operator):
    """Pick one of the pack files used lately"""
    bl_idname = "scene_forge.pack_recent"
    bl_label = "Recent Packs"
    bl_options = {'REGISTER', 'UNDO'}
    bl_property = "pack"
    pack: bpy.props.EnumProperty(name="Pack", items=pack_enum_items)

    def invoke(self, context, _event):
        context.window_manager.invoke_search_popup(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        if self.pack == 'NONE' or not os.path.isfile(self.pack):
            return {'CANCELLED'}
        context.scene.ssf_scene.pack_path = self.pack
        return {'FINISHED'}


def draw_clip_row(layout, sd, s, n, c):
    """One clip field: the stored path (still editable), a dropdown, browse, use last export;
    under it, the clip's race and length once read."""
    col = layout.column()
    col.label(text=sd.roles[n].name or f"role {n + 1}", icon='USER')
    row = col.row(align=True)
    row.prop(c, "path", text="")
    op = row.operator("scene_forge.clip_pick", text="", icon='DOWNARROW_HLT')
    op.stage, op.role = s, n
    op = row.operator("scene_forge.clip_browse", text="", icon='FILEBROWSER')
    op.stage, op.role = s, n
    op = row.operator("scene_forge.clip_from_export", text="", icon='EXPORT')
    op.stage, op.role = s, n
    ref = c.path.strip()
    if ref:
        info = clipcat.cached_info(pack_path(sd), ref)
        if info is not None:
            race, secs, _how = info
            want = race_name(sd.roles[n])
            text = clipcat.describe(ref, race, secs)
            warn = bool(want and race and race != want)
            col.label(text=text + (f": this role is {want}" if warn else ""), icon='ERROR' if warn else 'NONE')
        from . import sets_bl
        sets_bl.draw_source(col, bpy.context, ref, s, n)
    layout.separator(factor=0.6)


def fill_pivot_offsets(context, path):
    """(report lines, problems): each role left without an offset whose clips were exported with Pivot
    at Contact Point gets the offset worked out at that export; with none known, it is a problem.

    2.5.58 (his xenogrub nurse game run, 12-18): the grub's clips were pivoted at its mouth (the body
    about 0.7 m from the clip's origin) but the xeno role had no offset, so the grub sat under the
    floor. The offset comes from the clip's own mark, else the one recorded in this file at export."""
    from . import contact
    scene = context.scene
    sd = scene.ssf_scene
    try:
        recorded = json.loads(scene.get(OFFSETS_KEY, "{}"))
    except ValueError:
        recorded = {}
    lines, problems = [], []
    for i, role in enumerate(sd.roles):
        if role.use_offset:
            continue
        pivoted, offset, source = [], None, ""
        for st in sd.stages:
            if i >= len(st.clips) or not st.clips[i].path.strip():
                continue
            ref = st.clips[i].path.strip()
            base = ref.replace("\\", "/").rsplit("/", 1)[-1]
            try:
                with open(scenepack.clip_file(path, ref), encoding="utf-8") as fh:
                    info = contact.pivot_info(json.load(fh))
            except (OSError, ValueError):
                info = None
            if info is None:
                continue
            pivoted.append(base)
            if offset is None:
                off = info.get("offset") or recorded.get(base)
                if isinstance(off, dict) and all(k in off for k in scenepack.OFFSET_KEYS):
                    offset, source = off, base
        if not pivoted:
            continue
        name = role.name.strip() or f"role {i + 1}"
        if offset is None:
            problems.append(f"role '{name}': its clips ({', '.join(pivoted)}) were exported with Pivot at Contact Point "
                            "but the role has no offset, so it would sit under the floor. Export them again with "
                            "Partner set (the offset is then filled in here), or tick Offset on the role")
            continue
        role.use_offset = True
        role.ox, role.oy, role.oz, role.heading = (float(offset[k]) for k in scenepack.OFFSET_KEYS)
        lines.append(f"Role '{name}': offset filled in from the export of {source} (Pivot at Contact Point): "
                     + ", ".join(f"{k} {offset[k]}" for k in scenepack.OFFSET_KEYS))
    return lines, problems


class SSF_OT_OffsetFromExport(bpy.types.Operator):
    """Use the role offset worked out when this role's clip was exported with Pivot at Contact Point"""
    bl_idname = "scene_forge.offset_from_export"
    bl_label = "Offset from Export"
    bl_options = {'REGISTER', 'UNDO'}
    index: bpy.props.IntProperty()

    def execute(self, context):
        scene = context.scene
        sd = scene.ssf_scene
        try:
            offsets = json.loads(scene.get(OFFSETS_KEY, "{}"))
        except ValueError:
            offsets = {}
        role = sd.roles[self.index] if 0 <= self.index < len(sd.roles) else None
        if role is None:
            return {'CANCELLED'}
        for st in sd.stages:
            if self.index < len(st.clips):
                base = st.clips[self.index].path.replace("\\", "/").rsplit("/", 1)[-1]
                off = offsets.get(base)
                if off:
                    role.use_offset = True
                    role.ox, role.oy, role.oz, role.heading = (off[k] for k in scenepack.OFFSET_KEYS)
                    self.report({'INFO'}, f"Offset from {base}")
                    return {'FINISHED'}
        self.report({'WARNING'}, "No offset recorded for this role's clip; export it with Pivot at Contact Point and a Partner")
        return {'CANCELLED'}


class SSF_OT_ScenePreview(bpy.types.Operator):
    """Show the scene as it would be written, in the text 'Scene Forge scene'"""
    bl_idname = "scene_forge.scene_preview"
    bl_label = "Preview Scene"

    def execute(self, context):
        out, notes, problems = gather(context)
        lines = [scenepack.render_scene(out)]
        lists = scene_clip_lists(out)
        warnings = scenepack.length_warnings(lists, clip_lengths(pack_path(context.scene.ssf_scene), lists))
        warnings += scene_warnings(out) + sif_warnings(context.scene.ssf_scene, out)
        lines += [""] + [f"PROBLEM: {p}" for p in problems] + [f"WARNING: {w}" for w in warnings] + [f"NOTE: {n}" for n in notes]
        show_text(lines)
        if problems:
            self.report({'WARNING'}, f"{len(problems)} problem(s); see the '{PREVIEW_TEXT}' text")
        else:
            self.report({'INFO'}, f"Preview in the '{PREVIEW_TEXT}' text" + (f" ({len(warnings)} warning(s))" if warnings else ""))
        return {'FINISHED'}


class SSF_OT_SceneWrite(bpy.types.Operator):
    """Write this scene into the pack file: a backup copy is made beside it first, and every other scene stays exactly as it is"""
    bl_idname = "scene_forge.scene_write"
    bl_label = "Write Scene to Pack"
    bl_options = {'REGISTER'}

    def invoke(self, context, _event):
        return context.window_manager.invoke_props_dialog(self, width=460)

    def draw(self, context):
        sd = context.scene.ssf_scene
        line, surprise = replaces(sd)
        col = self.layout.column()
        for text, icon in problem_lines([line] if line else [], 62):
            row = col.row()
            row.alert = surprise
            row.label(text=text, icon=('ERROR' if surprise else 'FILE_TICK') if icon == 'ERROR' else icon)
        warned = panel_warnings(context.scene)
        if warned:
            col.separator()
            col.label(text="To check:")
            for text, icon in problem_lines(warned, 62):
                col.label(text=text, icon=icon)
        col.separator()
        col.label(text="A backup of the pack is made first. OK writes the scene.")

    def execute(self, context):
        sd = context.scene.ssf_scene
        path = pack_path(sd)
        # 2.5.85 (review 23): the offsets worked out for the write stayed in the role fields when the
        # write was then refused.
        offsets = [(r.use_offset, r.ox, r.oy, r.oz, r.heading) for r in sd.roles]

        def put_back():
            for r, (use, x, y, z, h) in zip(sd.roles, offsets):
                r.use_offset, r.ox, r.oy, r.oz, r.heading = use, x, y, z, h

        pivot_lines, pivot_problems = fill_pivot_offsets(context, path)
        out, notes, problems = gather(context)
        problems = pivot_problems + problems
        if problems:
            put_back()
            show_text(["NOT WRITTEN, because:"] + [f"  {p}" for p in problems])
            show_problems(context, problems)
            self.report({'ERROR'}, problem_summary(problems))
            return {'CANCELLED'}
        lists = scene_clip_lists(out)
        warnings = scenepack.length_warnings(lists, clip_lengths(path, lists))
        warnings += scene_warnings(out) + sif_warnings(context.scene.ssf_scene, out)
        try:
            report = scenepack.write_scene(path, out, game_data=game_data_folder(context))
        except scenepack.PackError as err:
            put_back()
            show_text([f"NOT WRITTEN: {err}"])
            self.report({'ERROR'}, f"Not written: {err}")
            return {'CANCELLED'}
        except OSError as err:   # 2.5.82 (review): a locked or read-only pack file or folder
            why = f"{path} could not be written ({err.strerror or err}). Close whatever has it open, and check the file and its folder are not read-only"
            put_back()
            show_text([f"NOT WRITTEN: {why}"])
            self.report({'ERROR'}, f"Not written: {why}")
            return {'CANCELLED'}
        sd.raw = json.dumps(out)
        sd.loaded_from = path
        mark_clean(sd)
        head = {"replaced": f"Replaced {out['id']} in {path}",
                "added": f"Added {out['id']} at the end of {path}",
                "unchanged": f"{out['id']} is already exactly this in {path}; nothing written"}[report["action"]]
        lines = [head] + pivot_lines
        if report["backup"]:
            lines.append(f"Backup of the file before: {report['backup']}")
        # 2.5.54: the clips whose props ride her nipple bones, and the morph table, for FF.
        from . import morphfollow_bl
        try:
            mf_lines, mf_problem = morphfollow_bl.write_for_scene(context, path, out, chest_parts(sd), young_parts(sd),
                                                                  game_data_folder(context))
        except Exception as err:   # the pack is written; Morph Follow never undoes that
            mf_lines, mf_problem = [], f"Morph Follow not written: {err}"
        lines += mf_lines
        if mf_problem:
            warnings.append(mf_problem)
        lines += [f"WARNING: {w}" for w in warnings] + [f"NOTE: {n}" for n in notes]
        lines += ["", "Written scene:", report["scene_text"]]
        show_text(lines)
        msg = head + (f" (backup {os.path.basename(report['backup'])})" if report["backup"] else "")
        if warnings:
            self.report({'WARNING'}, msg + f"; {len(warnings)} warning(s), see the '{PREVIEW_TEXT}' text")
        else:
            self.report({'INFO'}, msg)
        return {'FINISHED'}


def game_data_folder(context):
    for key in (__package__, "scene_forge"):
        addon = context.preferences.addons.get(key) if key else None
        if addon is not None and getattr(addon, "preferences", None) is not None:
            return bpy.path.abspath(getattr(addon.preferences, "game_data_folder", "") or "")
    return ""


# ---------------------------------------------------------------------------------------------
# Panel
# ---------------------------------------------------------------------------------------------

BUILDER_WIDE_PX = 1100   # from this window width the three parts sit side by side


def builder_windows(wm, main=None):
    """Open windows that are a Scene Builder: a window holding one Properties editor (he may
    have clicked another of its tabs; it is still the builder window)."""
    return look.page_windows(wm, "BUILDER", main)


class SSF_OT_OpenSceneBuilder(bpy.types.Operator):
    """Open the Scene Builder in its own window (drag it to a second screen): the whole scene editor at full width, Start, Loop and End side by side when the window is wide"""
    bl_idname = "scene_forge.open_scene_builder"
    bl_label = "Open Scene Builder"

    def execute(self, context):
        return look.open_page(self, context, "BUILDER")


class SSF_PT_SceneSummary(bpy.types.Panel):
    """SF Scene: which scene is being built, how full its parts are, Write, and the Scene Builder."""
    bl_label = "Scene"
    bl_idname = "SSF_PT_SceneSummary"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "SF Scene"

    def draw(self, context):
        layout = self.layout
        sd = context.scene.ssf_scene
        look.button(layout, "scene_forge.open_scene_builder", icon='WINDOW', main=True)
        look.button(layout, "scene_forge.open_pack_browser", icon='FILE_FOLDER')
        layout.separator()
        box = look.section(layout, "Scene Being Built", 'SCENE_DATA')
        path = pack_path(sd)
        box.label(text=f"Pack: {os.path.basename(path) if path else '(none)'}", icon='FILE')
        look.note(box, context, f"Scene: {sd.scene_id or '(none loaded)'}" + (f"  ({sd.scene_name})" if sd.scene_name else ""),
                  'SCENE_DATA')
        shape = dict((k, n) for k, n, _d in SHAPE_ITEMS).get(sd.shape, sd.shape)
        box.label(text=f"{shape}, {len(sd.roles)} role(s)", icon='USER')
        three = sd.shape == 'THREE'
        for s, st in enumerate(sd.stages):
            filled = sum(1 for n, c in enumerate(st.clips) if n < len(sd.roles) and c.path.strip())
            name = PART_NAMES[s] if three and s < 3 else f"Stage {s + 1}"
            if sd.shape == 'TREE':
                from . import interact
                name = interact.title(st.node_id)
            box.label(text=f"{name}: {filled} of {len(sd.roles)} clip(s)",
                      icon='CHECKMARK' if sd.roles and filled == len(sd.roles) else 'DOT')
        from . import props_bl
        n_props = sum(1 for p in props_bl.props_in(context.scene) if props_bl.carrier(p)[0] is not None)
        if n_props:
            box.prop(context.scene, "ssf_scene_write_props", text=f"Write props ({n_props} on bones)")
        draw_write(layout, context, sd, full=False)
        from . import interact_bl, playset
        if sd.shape == 'TREE':
            interact_bl.draw_play(layout, context)
        else:
            playset.draw_play(layout, context)


def draw_write(layout, context, sd, full=True):
    """What Write would do, what to check first, and the two buttons."""
    body = look.section(layout, "Write to the Pack", 'FILE_TICK')
    line, surprise = replaces(sd)
    if line:
        look.note(body, context, line, 'ERROR' if surprise else 'FILE_TICK').alert = surprise
    warned = panel_warnings(context.scene) if sd.scene_id else []
    if warned and full:
        sub = look.group(body, f"Check Before Writing ({len(warned)})")
        for w in warned:
            look.note(sub, context, w, 'ERROR')
        look.note(sub, context, "The scene can still be written.")
        body.separator()
    elif warned:
        look.note(body, context, f"{len(warned)} thing(s) to check: see the Scene Builder", 'ERROR')
    row = look.buttons(body, main=True)
    row.operator("scene_forge.scene_preview", icon='TEXT')
    row.operator("scene_forge.scene_write", icon='FILE_TICK')
    look.button(body, "scene_forge.pack_zip", icon='PACKAGE')


class SSF_PT_SceneData(bpy.types.Panel):
    """The Scene Builder: a Properties editor page (Scene tab), opened in its own window from SF Scene."""
    bl_label = "Scene Builder (Stellar Scene Forge)"
    bl_idname = "SSF_PT_SceneData"
    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_context = "scene"

    @classmethod
    def poll(cls, context):
        return look.page_of(getattr(context, "screen", None)) in ("", "BUILDER")

    def draw(self, context):
        scene = context.scene
        sd = scene.ssf_scene
        three = sd.shape == 'THREE'
        left, right = look.columns(self.layout, context)

        from . import starter_bl
        starter_bl.draw_new_pack(left, context, sd)
        box = look.section(left, "Pack and Scene to Load", 'FILE_FOLDER')
        row = look.fields(box).row(align=True)
        row.prop(sd, "pack_path")
        row.operator("scene_forge.pack_recent", text="", icon='DOWNARROW_HLT')
        row.operator("scene_forge.pick_path", text="", icon='FILEBROWSER').kind = 'pack'
        if not sd.pack_path.strip():
            look.note(box, context, "No pack yet: make one with New Pack, or pick a .osf.json file", 'INFO')
        look.fields(box).prop(sd, "scene_pick", text="Scene")
        row = look.buttons(box)
        row.operator("scene_forge.scene_load", text="Load Scene", icon='IMPORT')
        row.operator("scene_forge.scene_new", text="New Scene", icon='ADD')

        box = look.section(left, "This Scene", 'SCENE_DATA')
        col = look.fields(box)
        col.prop(sd, "scene_id")
        col.prop(sd, "scene_name")
        col.prop(sd, "shape")
        for w in vocab.check_id(sd.scene_id, sd.scene_name, [[c.path for c in st.clips][:len(sd.roles)] for st in sd.stages]):
            look.note(box, context, w[0].upper() + w[1:], 'ERROR')
        draw_tags(left, context, sd)

        box = look.section(right, f"Roles ({len(sd.roles)})", 'USER')
        for i, r in enumerate(sd.roles):
            draw_role(box, i, r)
        look.button(box, "scene_forge.role_add", icon='ADD')

        # The three parts need the whole width to sit side by side; a stage list fits the column.
        w = getattr(getattr(context, "region", None), "width", 0)
        wide = three and w >= BUILDER_WIDE_PX
        draw_stages(look.capped(self.layout, context, look.MAX_WIDTH * 2 + 40) if wide else right, context, wide)
        draw_write(look.capped(self.layout, context) if wide else right, context, sd)


def draw_stages(layout, context, wide):
    scene = context.scene
    sd = scene.ssf_scene
    if sd.shape == 'TREE':
        from . import interact_bl
        interact_bl.draw_builder(layout, context)
        return
    three = sd.shape == 'THREE'
    box = look.section(layout, "Parts, Played in Order: Start, Loop, End" if three
                       else f"Stages ({len(sd.stages)}), Played in Order", 'SEQUENCE')
    if three:
        look.tip(box, context, "A mod ends the loop with SIF.Step(interaction, \"out\")")
    row = look.buttons(box)
    row.operator("scene_forge.pick_set", text="Pick Set...", icon='PRESET')
    row.prop(sd, "show_all_clips")
    side = box.row() if wide else None
    for s, st in enumerate(sd.stages):
        sb = side.column().box() if wide else box.box()
        row = sb.row()
        if three:
            row.label(text=PART_LABELS[s] if s < 3 else f"Extra stage {s + 1}: remove it",
                      icon=PART_ICONS[s] if s < 3 else 'ERROR')
        else:
            row.label(text=f"Stage {s + 1}", icon='PLAY')
        if not three or s >= 3:
            row.operator("scene_forge.stage_remove", text="", icon='X', emboss=False).index = s
        sb = look.margins(sb)
        for n, c in enumerate(st.clips):
            if n >= len(sd.roles):
                break
            draw_clip_row(sb, sd, s, n, c)
        if not three:
            draw_timing(sb, st)
        else:
            # 2.5.84 (his ruling): only Fertility Framework reads these, so they fold away; a part that
            # has one ticked says so on the closed line.
            on = [w for w, t in (("hands", st.follow_chest), ("young", st.follow_young)) if t]
            fx = look.extras(sb, "Fertility Framework extras" + (f" ({', '.join(on)} follow chest)" if on else ""),
                             "ffextras")
            if fx is not None:
                fx.prop(st, "follow_chest")
                fx.prop(st, "follow_young")
        look.fields(sb).prop(st, "cue_source")
        notes = []
        lane, fallback = cue_choice(scene, st, notes)
        if fallback:
            look.note(sb, context, fallback, 'INFO')
        if not lane:
            if not fallback:
                look.note(sb, context, "No cues")
        else:
            col = look.margins(sb).column(align=True)
            for c in lane:
                col.label(text=f"{c.get('id')}  at {c.get('at')}" + ("  every loop" if c.get("repeat") == "loop" else ""),
                          icon='MARKER')
        sb.separator(factor=0.5)
    if not three:
        look.button(box, "scene_forge.stage_add", icon='ADD')


def draw_role(box, i, r):
    rb = box.box()
    row = rb.row()
    row.label(text=r.name or f"role {i + 1}", icon='USER')
    row.operator("scene_forge.role_remove", text="", icon='X', emboss=False).index = i
    rb = look.margins(rb)
    col = look.fields(rb)
    col.prop(r, "name", text="Name")
    col.prop(r, "race_pick", text="Race")
    if r.race_pick == 'CUSTOM':
        col.prop(r, "race")
    col.prop(r, "sex")
    if r.race_pick == 'HUMAN':
        col.prop(r, "clip_body")
    col.prop(r, "use_offset")
    if r.use_offset:
        for attr in ("ox", "oy", "oz", "heading"):
            col.prop(r, attr)
    look.button(rb, "scene_forge.offset_from_export", "Offset From Export", 'PIVOT_CURSOR').index = i
    rb.separator(factor=0.5)


classes = (SSF_TagItem, SSF_RoleItem, SSF_ClipItem, SSF_EdgeItem, SSF_StageItem, SSF_SceneData,
           SSF_OT_SceneLoad, SSF_OT_SceneNew, SSF_OT_TagAdd, SSF_OT_TagPick, SSF_OT_TagToggle,
           SSF_OT_SizeTags, SSF_OT_RoleAdd, SSF_OT_RoleRemove,
           SSF_OT_StageAdd, SSF_OT_StageRemove, SSF_OT_ClipFromExport, SSF_OT_ClipPick, SSF_OT_ClipBrowse,
           SSF_OT_PackRecent, SSF_OT_OffsetFromExport,
           SSF_OT_ScenePreview, SSF_OT_SceneWrite, SSF_OT_OpenSceneBuilder, SSF_PT_SceneSummary,
           SSF_PT_SceneData)


def register_props():
    bpy.types.Scene.ssf_scene = bpy.props.PointerProperty(type=SSF_SceneData)


def unregister_props():
    if hasattr(bpy.types.Scene, "ssf_scene"):
        del bpy.types.Scene.ssf_scene
