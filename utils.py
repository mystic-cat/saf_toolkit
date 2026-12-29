import os

import bpy

from . import folders

# Custom property stamped on an imported template's top node: the race it came from.
RACE_KEY = "ssf_race"
# Written by SAF Toolkit before the rename; still read so old .blend files keep working.
OLD_RACE_KEY = "saf_race"


def get_prefs(context):
    addon = context.preferences.addons.get(__package__)
    return addon.preferences if addon else None


_VCO_BODY_ITEMS = []


def get_vco_body_items(self, context):
    # Kept at module level: Blender needs enum item strings to outlive the callback.
    if not _VCO_BODY_ITEMS:
        from . import vco
        _VCO_BODY_ITEMS.extend((key, label, f"Import {label} from your VCO install")
                               for key, (label, *_rest) in vco.BODIES.items())
    return _VCO_BODY_ITEMS


def get_templates_dir():
    return os.path.join(os.path.dirname(__file__), "templates")


USER_TEMPLATES_ENV = "SSF_USER_TEMPLATES"


def get_user_templates_dir(env=None):
    """Your own models (2.5.86): laid out like the add-on's templates folder (Race/Variant/file),
    on your machine only, outside the add-on so an update keeps them."""
    env = os.environ if env is None else env
    if env.get(USER_TEMPLATES_ENV):
        return env[USER_TEMPLATES_ENV]
    base = env.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "StellarSceneForge", "templates")


def template_roots():
    """The add-on's templates folder, then your own models folder."""
    return [get_templates_dir(), get_user_templates_dir()]


def template_dirs(race, subfolder=""):
    """The folders, existing ones only, that hold a race's (and variant's) models."""
    out = []
    for root in template_roots():
        d = os.path.join(root, race)
        if subfolder and subfolder != "NONE" and os.path.isdir(os.path.join(d, subfolder)):
            d = os.path.join(d, subfolder)
        if os.path.isdir(d):
            out.append(d)
    return out


def find_template(race, subfolder, filename):
    """The model file's path, the add-on's own first; where it would be in the add-on when nowhere."""
    for d in template_dirs(race, subfolder):
        path = os.path.join(d, filename)
        if os.path.exists(path):
            return path
    target = os.path.join(get_templates_dir(), race)
    if subfolder and subfolder != "NONE" and os.path.isdir(os.path.join(target, subfolder)):
        target = os.path.join(target, subfolder)
    return os.path.join(target, filename)


def get_race_stamp(obj):
    """The race stamped on a top node, from either add-on name, or ''."""
    if obj is None:
        return ""
    if RACE_KEY in obj:
        return str(obj[RACE_KEY])
    if OLD_RACE_KEY in obj:
        return str(obj[OLD_RACE_KEY])
    return ""


def draw_target(layout, context, offer_name=False, buttons=None):
    """The Target field (scene.ssf_export_target, the one on SF Export): the actor New
    Animation, the IK, the pose tools, the cues and the export work on. offer_name: show
    Name from Race when the Target still has an import's generic name (Root, COM, VCOFemale),
    in `buttons` when given (the fields' column gives a button no room)."""
    layout.prop(context.scene, "ssf_export_target", text="Target", icon='OUTLINER_OB_ARMATURE')
    if offer_name:
        scene = context.scene
        top = scene.objects.get(getattr(scene, "ssf_export_target", "") or "")
        if top is not None and unnamed(top):
            row = (layout if buttons is None else buttons).row()
            row.alignment = 'LEFT'
            row.operator("scene_forge.name_from_race", text=f"Name from Race: {species_name(top)}",
                         icon='SORTALPHA')


# ---- actor names (2.5.35) ----
# An import names its actor from the race or species: the top object "Xenogrub", its armature
# "Xenogrub Rig"; a second one "Xenogrub 2". The names the import gave before (Root, COM,
# VCOFemale) are kept on each renamed object under EXPORT_NAME_KEY, and the clip export writes
# those, so a clip is the same whatever the actor is called in Blender.
EXPORT_NAME_KEY = "ssf_export_name"
# Template file names that are not what the game and the FF pack call the creature. The FF's
# Xenogrub is the LarvaA "Maggot" model (FF_MasterCycleScript: "a Xenogrub (Maggot, Starfield
# 1A338F)"; his grub's mesh is LarvaA_Maggot:0).
SPECIES_ALIASES = {"Maggot": "Xenogrub"}
GENERIC_TOP_NAMES = ("Root", "VCOFemale", "VCOMale", "VCOMale_erect")


def _clean(name):
    import re
    return re.sub(r"\.\d+", "", name)


def species_name(top):
    """The name an actor gets from what it is: Xenogrub, Heatleech, Terrormorph, Terrormorph
    Plated, Sirens, HumanFemale (the SFF Body), HumanFemale VCO, HumanMale VCO, HumanMale VCO
    Erect. '' when the import left no stamp."""
    if top is None:
        return ""
    body = str(top.get("ssf_body", "") or "")
    if body.startswith("VCO"):
        low = body.lower()
        sex = "Male" if "male" in low.replace("female", "") else "Female"
        return f"Human{sex} VCO" + (" Erect" if "erect" in low else "")
    race = get_race_stamp(top)
    race = race[:-4] if race.endswith("Race") else race
    model = str(top.get(MODEL_KEY, "") or "") or _model_from_meshes(top, race)
    if race == "Human":
        return "HumanFemale" if model in ("", "SFF Body") else "Human" + model.replace(" ", "")
    if not model:
        return race
    if race == "Terrormorph":
        return "Terrormorph" if model == "Base" else f"Terrormorph {model}"
    return SPECIES_ALIASES.get(model, model)


def _model_from_meshes(top, race):
    """The template a model came from, for imports older than the model stamp: its meshes are
    named '<Race>_<Model>[_part]:N' (LarvaA_Grub:0, ParasiteA_HeatLeech_body:0). '' if unsure."""
    folders_ = [os.path.join(root, race) for root in template_roots()] if race else []
    folders_ = [f for f in folders_ if os.path.isdir(f)]
    if not folders_:
        return ""
    models = {}
    for folder in folders_:
        for _dirpath, _dirs, files in os.walk(folder):
            for f in files:
                if f.lower().endswith(".gltf"):
                    stem = os.path.splitext(f)[0]
                    models.setdefault(stem.replace(" ", "").lower(), stem)
    stack = list(top.children)
    while stack:
        obj = stack.pop()
        stack.extend(obj.children)
        if obj.type != 'MESH' or not obj.name.startswith(race + "_"):
            continue
        parts = obj.name[len(race) + 1:].split(":")[0].split("_")
        for n in range(len(parts), 0, -1):
            found = models.get("".join(parts[:n]).lower())
            if found:
                return found
    return ""


def unique_name(base, mine=()):
    """base if no other object has it, else 'base 2', 'base 3' ..."""
    taken = {o.name for o in bpy.data.objects if o not in mine}
    if base not in taken:
        return base
    n = 2
    while f"{base} {n}" in taken:
        n += 1
    return f"{base} {n}"


def unnamed(top):
    """Whether the actor still has an import's generic name and a species name is known."""
    return bool(species_name(top)) and _clean(top.name) in GENERIC_TOP_NAMES


def name_actor(top):
    """Name the actor's top object (and its armature, when that is another object) from its
    species. Each renamed object keeps the name the clip export used before. Returns the new
    top name, or '' when no species is known."""
    base = species_name(top)
    if not base:
        return ""
    rig = find_armature_in_hierarchy(top)
    objs = [top] + ([rig] if rig is not None and rig is not top else [])
    for obj in objs:
        if EXPORT_NAME_KEY not in obj:
            obj[EXPORT_NAME_KEY] = _clean(obj.name)
    top.name = unique_name(base, mine=objs)
    if len(objs) > 1:
        rig.name = unique_name(top.name + " Rig", mine=objs)
    return top.name


MODEL_KEY = "ssf_model"


def actor_kind(obj):
    """What an actor is, for the eye: the VCO body, the imported model, else the race."""
    if obj is None:
        return ""
    for key in ("ssf_body", MODEL_KEY):
        if obj.get(key):
            return str(obj[key])
    race = get_race_stamp(obj)
    return race[:-4] if race.endswith("Race") else race


def actor_label(obj):
    """'Root.001 (Heatleech)': the name with what it is, when the import left a stamp."""
    kind = actor_kind(obj)
    return f"{obj.name} ({kind})" if kind and kind != obj.name else obj.name


_target_items = []   # Blender needs the enum strings kept alive
_race_items = []


def get_scene_root_objects(self, context):
    items = []
    for obj in context.scene.objects:
        # 2.5.84 (his ruling): only actors, an object that is a rig or has one under it; a Cube, the
        # Light and the Camera were in the list.
        if obj.parent is None and not obj.get("ssf_track_pivot") and "ssf_prop" not in obj \
                and find_armature_in_hierarchy(obj) is not None:
            items.append((obj.name, actor_label(obj), f"Work on {obj.name}: New Animation, IK, poses, cues, export"))
    if not items:
        items.append(("NONE", "No actor yet", "No object with a rig in the scene: import a model first"))
    _target_items[:] = items
    return items


def target_picked(self, context):
    """The Target as he picked it, kept by object."""
    obj = self.objects.get(self.ssf_export_target)
    if obj is not self.ssf_target_ref:
        self.ssf_target_ref = obj


@bpy.app.handlers.persistent
def hold_target(scene, _depsgraph=None):
    """2.5.82 (review): Blender keeps a list choice by its place in the list, so deleting, adding or
    renaming another object silently made a different actor the Target (export, IK and Set Size then
    worked on that one). The Target is put back on the object he picked while it is in the scene."""
    try:
        ref = scene.ssf_target_ref
        if ref is None:
            target_picked(scene, None)       # a file from before 2.5.82: the Target shown now is the one meant
            return
        if scene.objects.get(ref.name) is not ref or ref.parent is not None:
            scene.ssf_target_ref = None      # gone, or parented: whatever the list shows now is the Target
            target_picked(scene, None)
            return
        if scene.ssf_export_target != ref.name:
            scene.ssf_export_target = ref.name
    except (AttributeError, TypeError, ReferenceError):
        pass


def species_of_model(race, stem):
    """The species name a model file will get when it is brought in (as species_name gives it afterwards)."""
    if race == "Terrormorph":
        return "Terrormorph" if stem == "Base" else f"Terrormorph {stem}"
    return SPECIES_ALIASES.get(stem, stem)


def xeno_mark(race, stem):
    """What the model list says about a creature's xeno placements (2.5.95, his word); '' for a human."""
    if race == "Human":
        return ""
    from . import xenoparts
    return xenoparts.placed_mark(xenoparts.status_of(xenoparts.xeno_species(species_of_model(race, stem), race)))


_COUNTS = {"gen": None, "at": 0.0, "by_race": {}}


def _race_count(race):
    """(creatures with both placements saved, creatures) over every model file of a race. Kept until the
    placements change, and the folders are walked again at most every few seconds: the list is rebuilt on
    every redraw, and walking every race's folder each time made the panel lag (2.5.99, his report)."""
    import time
    from . import xenoparts
    gen, now = xenoparts.placements_gen(), time.monotonic()
    if _COUNTS["gen"] != gen or now - _COUNTS["at"] > 5.0:
        _COUNTS.update(gen=gen, at=now, by_race={})
    if race in _COUNTS["by_race"]:
        return _COUNTS["by_race"][race]
    stems = set()
    for root in template_roots():
        for dirpath, _dirs, files in os.walk(os.path.join(root, race)):
            stems |= {os.path.splitext(f)[0] for f in files if f.lower().endswith((".gltf", ".glb"))}
    done = sum(1 for stem in stems if set(xenoparts.status_of(xenoparts.xeno_species(species_of_model(race, stem), race)).values()) == {"saved"})
    _COUNTS["by_race"][race] = (done, len(stems))
    return done, len(stems)


def get_race_items(self, context):
    names = {"Human"}       # 2.5.86: always there; the VCO bodies are listed under it
    for templates_dir in template_roots():
        if os.path.isdir(templates_dir):
            names |= {d for d in os.listdir(templates_dir) if os.path.isdir(os.path.join(templates_dir, d))}
    items = []
    for d in sorted(names):
        label = d
        if d != "Human":
            done, total = _race_count(d)
            if total:
                label = f"{d}  ({done} of {total} done)"
        items.append((d, label, f"Select {d} Race"))
    if not items:
        items.append(("NONE", "No Races Found", "Add folders to the templates directory"))
    _race_items[:] = items      # 2.5.82 (review): Blender needs the strings kept alive
    return items


# Human variants always offered: the VCO bodies are listed under them even when the template
# folder is missing. Human/Male holds no template, and Git keeps no empty folder, so the released
# zip had no Male folder and VCO Male could not be picked (found 12-14; tests/blender_smoke.py, tests/blender_vco.py).
HUMAN_VARIANTS = ("Female", "Male")


def subfolder_names(race):
    names = []
    if race and race != "NONE":
        for root in template_roots():
            race_dir = os.path.join(root, race)
            if os.path.isdir(race_dir):
                names += [d for d in os.listdir(race_dir)
                          if os.path.isdir(os.path.join(race_dir, d)) and d not in names]
        if race == "Human":
            names += [v for v in HUMAN_VARIANTS if v not in names]
    return sorted(names)


def get_subfolder_items(self, context):
    items = [(d, d, f"Select {d} variant") for d in subfolder_names(context.scene.ssf_selected_race)]
    if not items:
        items.append(("NONE", "None", "No subfolders found"))
    # Keep a reference: Blender shows garbage for dynamic enum strings Python has freed.
    global _SUBFOLDER_ITEMS
    _SUBFOLDER_ITEMS = items
    return items


_SUBFOLDER_ITEMS = []


def get_model_items(self, context):
    items = []
    race = context.scene.ssf_selected_race
    subfolder = context.scene.ssf_selected_subfolder

    if race and race != "NONE":
        seen = set()
        for n, target_dir in enumerate(template_dirs(race, subfolder)):
            mine = os.path.normcase(target_dir).startswith(os.path.normcase(get_user_templates_dir()))
            for f in sorted(os.listdir(target_dir)):
                if f.lower().endswith((".gltf", ".glb")) and f.lower() not in seen:
                    seen.add(f.lower())
                    display_name = os.path.splitext(f)[0]
                    mark = xeno_mark(race, display_name)
                    items.append((f, f"{display_name}  ({mark})" if mark else display_name,
                                  f"Import {display_name}" + (" (your own model)" if mine else "")
                                  + (f". Xeno parts {mark}" if mark else "")))

    if race == "Human":
        from . import vco
        for key in vco_bodies_for_variant(subfolder):
            label = vco.BODIES[key][0]
            items.append((VCO_MODEL_PREFIX + key, label,
                          f"{label}, read from your own VCO install (needs Starfield Geometry Bridge)"))

    if not items:
        items.append(("NONE", "No Models Found", "Add .gltf files to this folder"))
    # Keep a reference: Blender shows garbage for dynamic enum strings Python has freed.
    global _MODEL_ITEMS
    _MODEL_ITEMS = items
    return items


_MODEL_ITEMS = []
VCO_MODEL_PREFIX = "vco:"


def vco_bodies_for_variant(variant):
    """VCO body keys listed under the Human template variant (Female / Male)."""
    v = (variant or "").lower()
    if v == "female":
        return ["VCO_F"]
    if v == "male":
        return ["VCO_M", "VCO_M_ERECT"]
    return []


def race_has_subfolders(race):
    return bool(subfolder_names(race))


HELPER_LAYER = 3   # vco_import puts the bones nothing deforms under here (hidden bone layer 4)


def is_helper_bone(bone):
    """A VCO helper bone (camera, weapon point, tail stub, ...): on the hidden helper layer."""
    return (bone.layers[HELPER_LAYER] and not bone.layers[0]
            and not bone.name.startswith(("TF_", "faceBone_", "SSF_")))


def is_game_driven(bone):
    """Bones the game moves itself, which the add-on never keys: TF_ physics and helpers."""
    return bone.name.startswith("TF_") or is_helper_bone(bone)


def find_armature_in_hierarchy(obj):
    if obj.type == 'ARMATURE':
        return obj
    for child in obj.children:
        result = find_armature_in_hierarchy(child)
        if result:
            return result
    return None


def prepare_and_select_hierarchy(obj):
    """Select the hierarchy under obj, skipping geometry (MESH)."""
    try:
        obj.select_set(obj.type != 'MESH')
    except RuntimeError:      # 2.5.85: a child in a collection left out of the view layer
        pass
    for child in obj.children:
        prepare_and_select_hierarchy(child)


def resolve_export_dir(scene):
    """(folder, problem). Folder is the custom path, else the .blend's folder."""
    custom_path = scene.ssf_custom_export_path.strip()
    if custom_path:
        folder = bpy.path.abspath(custom_path)
        folders.remember("clips", folder)       # 2.5.57: the next file starts here
        return folder, ""
    last = folders.last_used("clips")
    if last:
        # 2.5.57, his ask: the export folder is remembered between .blend files. A file with no
        # Export Path of its own uses (and shows) the last one used, not the .blend's folder.
        try:
            scene.ssf_custom_export_path = last
        except (AttributeError, RuntimeError):   # not writable here (a panel drawing)
            pass
        return last, ""
    if not bpy.data.filepath:
        return "", "Save your .blend file first, or set an Export Path."
    return os.path.dirname(bpy.data.filepath), ""


EXPORTED_KEY = "ssf_exported_to"     # on an animation: JSON list of the clip files written from it
EXPORTED_MOST = 8


def note_written(action, path):
    """Remember on the animation that this clip file was written from it (2.5.84)."""
    if action is None:
        return
    import json
    try:
        had = [p for p in json.loads(action.get(EXPORTED_KEY, "[]")) if isinstance(p, str)]
    except ValueError:
        had = []
    same = os.path.normcase(os.path.abspath(path))
    had = [p for p in had if os.path.normcase(os.path.abspath(p)) != same]
    action[EXPORTED_KEY] = json.dumps(([path] + had)[:EXPORTED_MOST])


def made_here(path):
    """True when an animation of this file wrote that clip file before."""
    import json
    same = os.path.normcase(os.path.abspath(path))
    for a in bpy.data.actions:
        try:
            had = json.loads(a.get(EXPORTED_KEY, "[]"))
        except (ValueError, TypeError):
            continue
        if any(isinstance(p, str) and os.path.normcase(os.path.abspath(p)) == same for p in had):
            return True
    return False


def not_ours(paths):
    """The clip files among these that exist and were not written from this file (2.5.84, review 37:
    a blank Export Path used the last project's folder and overwrote a clip there without asking)."""
    return [p for p in paths if os.path.isfile(p) and not made_here(p)]


class OverwriteAsk:
    """For an operator that writes clips: clicked in a panel, it asks before replacing a clip that this
    file did not write. Run from a script (execute) it writes as before. The operator gives
    planned_paths(context)."""

    def invoke(self, context, _event):
        if not not_ours(self.planned_paths(context)):
            return self.execute(context)
        return context.window_manager.invoke_props_dialog(self, width=520)

    def draw(self, context):
        from . import look
        paths = not_ours(self.planned_paths(context))
        if not paths:
            return
        names = ", ".join(os.path.basename(p) for p in paths[:4]) + (f" and {len(paths) - 4} more" if len(paths) > 4 else "")
        look.note(self.layout, context, f"Already in {os.path.dirname(paths[0])}, and not written from this file: "
                                        f"{names}.", 'ERROR')
        look.note(self.layout, context, "OK replaces " + ("it" if len(paths) == 1 else "them") + ". To keep "
                  + ("it" if len(paths) == 1 else "them") + ", cancel and change the Export Path, the Set or the Number.")


REPORT_TEXT = "Scene Forge report"
REPORT_MOST = 400       # Blender's status line shows about this much


def long_report(lines, title=""):
    """The message for self.report, whole when it fits (2.5.84, review 44: the rest was cut and only
    printed to the system console). A longer one is written to the text block REPORT_TEXT, one line
    per point, and the message ends by naming it."""
    lines = [l for l in lines if l]
    text = "; ".join(lines)
    for line in lines:
        print("Scene Forge:", line)
    if len(text) <= REPORT_MOST:
        return text
    block = bpy.data.texts.get(REPORT_TEXT) or bpy.data.texts.new(REPORT_TEXT)
    block.clear()
    block.write("\n".join(([title, ""] if title else []) + lines) + "\n")
    tail = f" ... the whole report is in the text '{REPORT_TEXT}' (Text Editor)"
    return text[:REPORT_MOST - len(tail)].rstrip(" ;") + tail


def export_dir_shown(scene):
    """The folder an export would write to, for a panel (changes nothing)."""
    custom = scene.ssf_custom_export_path.strip()
    if custom:
        return bpy.path.abspath(custom)
    return folders.last_used("clips") or (os.path.dirname(bpy.data.filepath) if bpy.data.filepath else "")


def actor_size(top):
    """The actor's uniform scale (its top object's), or None when the axes differ."""
    sx, sy, sz = top.matrix_world.to_scale()
    if max(abs(sx - sy), abs(sx - sz)) > 1e-4:
        return None
    return sx


# Stage sizes FF jumps young creatures between: FF_MasterCycleScript.StageScale (Newborn 0,
# Juvenile 1, Adolescent 2, adult 3 and up at 1.0). The Xenogrub and the Heatleech have their own
# rows; every other species (the Terrormorph among them) takes FF's default 0.20 / 0.47 / 0.73.
# (key, label, size, number). Blender saves the choice as its number, so a row keeps its number
# for good: 2.5.37 and before had Xenogrub 0-2, Adult 3, Custom 4; rows added later take new
# numbers whatever their place in the list.
SIZE_STAGES = (
    ("XENO_NEWBORN", "Xenogrub Newborn (0.60)", 0.60, 0),
    ("XENO_JUVENILE", "Xenogrub Juvenile (0.75)", 0.75, 1),
    ("XENO_ADOLESCENT", "Xenogrub Adolescent (0.90)", 0.90, 2),
    ("HEAT_NEWBORN", "Heatleech Newborn (0.50)", 0.50, 5),
    ("HEAT_JUVENILE", "Heatleech Juvenile (0.67)", 0.67, 6),
    ("HEAT_ADOLESCENT", "Heatleech Adolescent (0.83)", 0.83, 7),
    ("TERROR_NEWBORN", "Terrormorph Newborn (0.20)", 0.20, 8),
    ("TERROR_JUVENILE", "Terrormorph Juvenile (0.47)", 0.47, 9),
    ("TERROR_ADOLESCENT", "Terrormorph Adolescent (0.73)", 0.73, 10),
    ("OTHER_NEWBORN", "Other creatures Newborn (0.20)", 0.20, 11),
    ("OTHER_JUVENILE", "Other creatures Juvenile (0.47)", 0.47, 12),
    ("OTHER_ADOLESCENT", "Other creatures Adolescent (0.73)", 0.73, 13),
    ("ADULT", "Adult / full size (1.00)", 1.00, 3),
)
CUSTOM_NUMBER = 4


# The race stamp's rows in SIZE_STAGES; any other race takes OTHER (FF's StageScale goes by race).
STAGE_RACES = {"LarvaA": "XENO", "ParasiteA": "HEAT", "Terrormorph": "TERROR"}


def stage_row(top, stage):
    """(SIZE_STAGES key, size) of a growth stage (newborn, juvenile, adolescent, adult) for this creature."""
    race = get_race_stamp(top)
    race = race[:-4] if race.endswith("Race") else race
    key = "ADULT" if stage == "adult" else f"{STAGE_RACES.get(race, 'OTHER')}_{stage.upper()}"
    return key, next(size for k, _label, size, _n in SIZE_STAGES if k == key)


def set_actor_size(top, size):
    """Scale the actor's top object evenly, and remember the size on it."""
    top.scale = (size, size, size)
    top["ssf_size"] = size


def size_stage_items(_self=None, _context=None):
    items = [(key, label, f"Scale {size:.2f}", number) for key, label, size, number in SIZE_STAGES]
    items.append(("CUSTOM", "Custom", "Type any size", CUSTOM_NUMBER))
    return items


def stage_size(scene):
    """The size the picker resolves to: the stage's size, or the typed one for Custom."""
    for key, _label, size, _number in SIZE_STAGES:
        if scene.ssf_size_stage == key:
            return size
    return scene.ssf_actor_size
