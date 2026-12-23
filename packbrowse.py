"""Browse OSF packs made by anyone, and make a patch that lets FF and SIF use their scenes (2.5.73).
Pure Python, no bpy.

His words (12-22): "We want the toolkit to be able to browse existing animation packs, and then add
cues and be able to modify the exports to make them compatible with FF", and "a friendly way to have
it create a new file that can be installed beside animation packs so FF and SIF can handle both.
Animation packs that are already compatible, or animation packs that can have a compatibility patch."

The original pack is only ever read. A patch is new files holding new scenes (new ids) that name the
original's clips, so it plays nothing without the original installed.

Why the files look the way they do (read in OSF Animation 2.1.0 and SIF.dll 2.4.16, not run in game):
  * OSF keeps the first definition of a scene id and refuses a second one, so a patch scene needs its
    own id ("ffp." + the original's). ContentRegistry.cpp LoadOsfNodes.
  * SIF.dll reads a file with a "scenes" list, or a file that is one scene ("id" at the top); it does
    not read a schema 2 "nodes" list (Library.cpp ReadFile). So a schema 1 pack file becomes one patch
    file with the same file-level settings, and each scene of any other file becomes a file of its own.
  * A role template is changed for one scene with {"id": template, ...}: OSF and SIF both merge that
    over the template (MergeRole), so the pack's equip, masks and bones stay in force.
  * "unlisted" keeps OSF's own matchmaking from offering the scene twice; SIF starts scenes by id.
"""

import copy
import gzip
import hashlib
import json
import os
import re
import struct
import zipfile
import zlib

from . import places
from . import scenepack
from . import vocab

PREFIX = "ffp."
SIDECAR = "patch.sceneforge.json"      # not *.osf.json, so OSF never loads it
PATCH_ROOT = "OSF/SceneForgePatches"
FILE_END = ".osf.json"
CLIP_ENDS = (".gltf", ".glb", ".af")
SEXES = ("ANY", "FEMALE", "MALE")
# Words FF starts with a piece of furniture (its bed); every other word gets none, and SIF then never
# picks a scene that needs furniture. FF 5050d45, FF_Anim.Start's callers, 2026-12-22.
FURNITURE_WORDS = ("lie_down", "bed_wake", "hollow_ambush")
FF_MOST_ACTORS = 2                     # FF_Anim.StartFacing builds a cast of one or two
SCENE_ONLY = ("nodes", "clipLibrary", "scenes")
GAME_DATA = (r"C:\Program Files (x86)\Steam\steamapps\common\Starfield\Data",
             r"C:\Program Files\Steam\steamapps\common\Starfield\Data")


class PatchError(ValueError):
    """Something that cannot be read or written safely; the text is for him."""


# ---------------------------------------------------------------------------------------------
# Reading pack files
# ---------------------------------------------------------------------------------------------

def strip_comments(text):
    """The text with // and /* */ comments blanked (OSF allows them in a pack)."""
    if "//" not in text and "/*" not in text:
        return text
    keep = r'"(?:\\.|[^"\\])*"|//[^\r\n]*|/\*.*?\*/'
    return re.sub(keep, lambda m: m.group(0) if m.group(0)[0] == '"' else " ", text, flags=re.S)


class PackFile:
    """One *.osf.json. problem: why it cannot be used, "" when it reads."""

    def __init__(self, path, root=""):
        self.path = os.path.normpath(path)
        self.rel = os.path.relpath(self.path, root).replace("\\", "/") if root else os.path.basename(path)
        self.data, self.problem, self.scenes = {}, "", []
        self.odd = []        # scenes left out because they do not read: "<id>: why"
        try:
            with open(self.path, encoding="utf-8-sig") as fh:
                data = json.loads(strip_comments(fh.read()))
            if not isinstance(data, dict):
                raise ValueError("it is not an object")
        except (OSError, ValueError) as err:
            self.problem = f"does not read: {err}"
            return
        self.data = data
        self.schema = data.get("schema")
        # "envelope": a schema 1 scenes list. "bare": the file is one scene. "nodes": a schema 2 list.
        self.kind = "envelope" if isinstance(data.get("scenes"), list) else "nodes" if isinstance(data.get("nodes"), list) \
            and "id" not in data else "bare"
        raws = data["scenes"] if self.kind == "envelope" else data["nodes"] if self.kind == "nodes" \
            else [data] if "id" in data else []
        for raw in raws:
            if isinstance(raw, dict) and isinstance(raw.get("id"), str) and raw["id"]:
                try:
                    self.scenes.append(Scene(self, raw))
                except (KeyError, TypeError, ValueError, AttributeError, IndexError) as err:
                    # 2.5.82 (review): one oddly shaped scene does not stop the whole folder being read
                    self.odd.append(f"{raw['id']}: {type(err).__name__} {err}")

    @property
    def pack(self):
        name = self.data.get("pack")
        return name if isinstance(name, str) and name else os.path.basename(self.path)[:-len(FILE_END)]


def merge_role(base, over):
    """A role template with a scene's changes laid over it, the way OSF and SIF.dll do it."""
    out = copy.deepcopy(base)
    for key, value in over.items():
        if key == "id":
            continue
        if value is None:
            out.pop(key, None)
        elif key in ("filters", "offset", "equip") and isinstance(value, dict) and isinstance(out.get(key), dict):
            for k, v in value.items():
                if v is None:
                    out[key].pop(k, None)
                else:
                    out[key][k] = copy.deepcopy(v)
        else:
            out[key] = copy.deepcopy(value)
        if key == "gender" and isinstance(out.get("filters"), dict):
            out["filters"].pop("gender", None)
        if key == "filters" and isinstance(value, dict) and "gender" in value:
            out.pop("gender", None)
    return out


def role_entries(raw, data):
    """The scene's cast as written: its own list, else the file's, else None (worked out from the clips)."""
    if isinstance(raw.get("roles"), list):
        return raw["roles"]
    return data["roles"] if isinstance(data.get("roles"), list) else None


def resolve_roles(raw, data):
    """[role dict with a "name"], templates filled in. An unnamed template takes its id, then id2, id3."""
    entries = role_entries(raw, data)
    if entries is None:
        parts = parts_of(raw)
        return [{"name": ""} for _ in (parts[0].clips if parts else [])]
    templates = data["roles"] if isinstance(data.get("roles"), dict) else {}
    out, auto = [], []
    for e in entries:
        tid = e if isinstance(e, str) else e.get("id") if isinstance(e, dict) else None
        if isinstance(tid, str) and tid in templates:
            role = merge_role(templates[tid], e if isinstance(e, dict) else {})
            named = isinstance(e, dict) and isinstance(e.get("name"), str)
            auto.append(None if named else templates[tid].get("name") or tid)
        else:
            role = copy.deepcopy(e) if isinstance(e, dict) else {"name": str(e), "missing": True}
            auto.append(None)
        out.append(role)
    used = {str(r.get("name", "")).lower() for r, a in zip(out, auto) if a is None}
    for role, base in zip(out, auto):
        if base is not None:
            name, n = base, 2
            while name.lower() in used:
                name, n = f"{base}{n}", n + 1
            used.add(name.lower())
            role["name"] = name
        role.setdefault("name", "")
    return out


def sex_of(role):
    g = role.get("gender") or (role.get("filters") or {}).get("gender") or ""
    return {"f": "FEMALE", "female": "FEMALE", "m": "MALE", "male": "MALE"}.get(str(g).lower(), "ANY")


def race_of(role):
    return scenepack.race_text((role.get("filters") or {}).get("race"))


class Part:
    """One stage as he sees it. where: (node index or None, stage index)."""

    def __init__(self, where, label, stage, holder, lane, timing=True, last=True):
        self.where, self.label = where, label
        self.stage = stage if isinstance(stage, dict) else {"clips": stage}
        clips = self.stage.get("clips")
        self.clips = list(clips) if isinstance(clips, list) else []
        self.tags = [t for t in self.stage.get("tags") or [] if isinstance(t, str)]
        self.holder, self.lane = holder, lane      # the dict with the "cue" list; "stage" or "node"
        self.timing, self.last = timing, last

    def cues(self):
        """[(index in the holder's list, cue)] of this stage."""
        out = []
        for i, c in enumerate(self.holder.get("cue") or []):
            if isinstance(c, dict) and (self.lane == "stage" or c.get("stage") == self.where[1]
                                        or ("stage" not in c and self.last)):
                out.append((i, c))
        return out


def parts_of(raw):
    """The stages of a scene in any of its forms, in the order they are written."""
    out = []
    if isinstance(raw.get("nodes"), list):
        for n, node in enumerate(raw["nodes"]):
            stages = node.get("stages") if isinstance(node, dict) else None
            if not isinstance(stages, list):
                continue
            for i, st in enumerate(stages):
                label = str(node.get("id", n + 1)) + (f", stage {i + 1}" if len(stages) > 1 else "")
                out.append(Part((n, i), label, st, node, "node", False, i == len(stages) - 1))
        return out
    routed = any(k in raw for k in ("edges", "loops", "timer"))
    stages = raw.get("stages") if isinstance(raw.get("stages"), list) else \
        [[raw["clip"]]] if "clip" in raw else []
    own = raw.get("schema") == 1 or "schema" not in raw      # schema 1: a stage carries its own cues
    for i, st in enumerate(stages):
        name = st.get("name") if isinstance(st, dict) else ""
        label = f"Stage {i + 1}" + (f": {name}" if name else "")
        own_lane = own and "stages" in raw
        part = Part((None, i), label, st, raw, "stage" if own_lane else "node", own_lane and not routed,
                    i == len(stages) - 1)
        if own_lane:
            part.holder = part.stage
        out.append(part)
    return out


def clip_name(clip):
    return clip if isinstance(clip, str) else str(clip.get("file") or clip.get("path") or "") if isinstance(clip, dict) else ""


def clip_ref(clip, clip_root=""):
    """The clip's path under the Data folder, without its animation name."""
    ref = clip_name(clip).replace("\\", "/")
    if ref.lower().startswith("naf:"):
        return "NAF/" + ref[4:].split(":")[0]
    ref = ref.split(":")[0]
    root = (clip_root or "").replace("\\", "/").strip("/")
    return f"{root}/{ref}" if root and ref else ref


class Scene:
    """One scene of someone's pack, as read (raw is never changed)."""

    def __init__(self, file, raw):
        self.file, self.raw = file, raw
        self.id = raw["id"]
        self.name = raw.get("name") if isinstance(raw.get("name"), str) else self.id
        tags = [] if file.kind == "envelope" and file.schema == 1 else \
            [t for t in file.data.get("tags") or [] if isinstance(t, str)]
        for t in raw.get("tags") or []:
            if isinstance(t, str) and t not in tags:
                tags.append(t)
        self.tags = tags
        self.roles = resolve_roles(raw, file.data)
        self.anchor = raw.get("anchor", file.data.get("anchor"))
        self.view = raw if file.kind == "envelope" else {**raw, "schema": file.schema}
        self.parts = parts_of(self.view)
        self.clip_root = raw.get("clipRoot", file.data.get("clipRoot", ""))

    @property
    def pack(self):
        return self.raw["pack"] if isinstance(self.raw.get("pack"), str) else self.file.pack

    @property
    def words(self):
        return [t.lower()[9:] for t in self.tags if t.lower().startswith("sif.word.")]

    def clips(self):
        """Every clip once, as paths under Data."""
        return list(dict.fromkeys(clip_ref(c, self.clip_root) for p in self.parts for c in p.clips))

    def cue_ids(self):
        return [str(c.get("id") or c.get("request") or "") for p in self.parts for _i, c in p.cues()]

    def furniture(self):
        """[what the scene must be started on], [] for none."""
        if not isinstance(self.anchor, dict):
            return []
        out = []
        for key in ("base", "keyword"):
            v = self.anchor.get(key)
            for e in v if isinstance(v, list) else [v] if v else []:
                out.append(e if isinstance(e, str) else str(e.get("form", "")) if isinstance(e, dict) else "")
        return out


def scan(folder):
    """[PackFile] for every *.osf.json under a folder (or the one file), by path."""
    if os.path.isfile(folder):
        return [PackFile(folder)] if folder.lower().endswith(FILE_END) else []
    out = []
    for base, dirs, names in os.walk(folder):
        dirs.sort()
        out += [PackFile(os.path.join(base, n), folder) for n in sorted(names) if n.lower().endswith(FILE_END)]
    return out


# ---------------------------------------------------------------------------------------------
# Clips on disk
# ---------------------------------------------------------------------------------------------

def data_root(path):
    """The folder a pack file's clip paths start from: the parent of its OSF folder."""
    parts = os.path.normpath(path).split(os.sep)
    for i in range(len(parts) - 2, 0, -1):
        if parts[i].lower() == "osf":
            return os.sep.join(parts[:i])
    return os.path.dirname(path)


class ClipFinder:
    """Whether a clip is on this machine: beside its pack, or in the game's Data folder. Loose files only."""

    def __init__(self, game_data=""):
        self.game = [g for g in ((game_data,) if game_data else places.game_data_folders(GAME_DATA)) if os.path.isdir(g)]
        self._dirs = {}

    def _names(self, folder):
        key = os.path.normcase(folder)
        if key not in self._dirs:
            try:
                self._dirs[key] = {n.lower() for n in os.listdir(folder)}
            except OSError:
                self._dirs[key] = set()
        return self._dirs[key]

    def find(self, pack_path, ref):
        """The clip's file, or "" when it is not there."""
        for root in [data_root(pack_path)] + self.game:
            full = os.path.normpath(os.path.join(root, ref))
            if os.path.basename(full).lower() in self._names(os.path.dirname(full)):
                return full
        return ""

    def missing(self, scene):
        """The scene's clips that are not there. Game clips (.af) sit in the game's archives: not counted."""
        return [r for r in scene.clips() if r and not r.lower().endswith(".af") and not self.find(scene.file.path, r)]


def clip_seconds(path):
    """The length of a .gltf or .glb clip (its last key time), None when it does not say.
    2.5.74: either may be gzipped under the same name, as OSF reads them (all of Gergel Ebanex is)."""
    try:
        with open(path, "rb") as fh:
            packed = fh.read(2) == b"\x1f\x8b"
        with (gzip.open if packed else open)(path, "rb") as fh:
            head = fh.read(20)
            if head[:4] == b"glTF":
                size, kind = struct.unpack("<I4s", head[12:20])
                if kind != b"JSON":
                    return None
                gltf = json.loads(fh.read(size))
            else:
                gltf = json.loads((head + fh.read()).decode("utf-8-sig"))
        acc = gltf["accessors"]
        ends = [acc[s["input"]]["max"][0] for s in gltf["animations"][0]["samplers"]]
        return float(max(ends)) if ends else None
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, EOFError, struct.error, zlib.error):
        return None


# ---------------------------------------------------------------------------------------------
# Can FF and SIF use it?
# ---------------------------------------------------------------------------------------------

READY, NEEDS, BLOCKED = "READY", "NEEDS", "BLOCKED"


def blocks(scene, missing=(), words=None):
    """Why FF cannot play the scene even with the right tags ([] = nothing in the way)."""
    out = []
    words = scene.words if words is None else words
    if missing:
        n = len(scene.clips())
        out.append(f"{len(missing)} of {n} clips are not installed as loose files, e.g. {missing[0]}")
    if len(scene.roles) > FF_MOST_ACTORS:
        out.append(f"it has {len(scene.roles)} actors; FF starts scenes with one or two")
    if isinstance(scene.anchor, dict) and not (words and all(w in FURNITURE_WORDS for w in words)):
        out.append("it needs furniture, and FF does not pass any for this kind of scene yet")
    if any(r.get("missing") for r in scene.roles):
        out.append("a role names a template its file does not have")
    if not scene.parts:
        out.append("it has no stages this window can read")
    return out


def state_of(scene, vocab_, missing=()):
    """(READY, NEEDS or BLOCKED, [reasons]) of an original scene."""
    stop = blocks(scene, missing)
    if stop:
        return BLOCKED, stop
    if not scene.words:
        return NEEDS, ["it has no sif.word tag, so SIF never finds it"]
    if scene.file.kind == "nodes":
        return NEEDS, ["SIF does not read this kind of file (a schema 2 nodes list)"]
    # Remarks that do not stop SIF: how the roles are named, conditions and FF bed words newer than the list.
    fine = ["FF's scenes name them", "as far as the list knows"] + [f": {w} is not a word" for w in FURNITURE_WORDS]
    wrong = [w for w in vocab.check_tags(vocab_, scene.tags, [r["name"] for r in scene.roles])
             if not any(f in w for f in fine)]
    return (NEEDS, wrong) if wrong else (READY, [])


def guess_sexes(scene):
    """A sex for each role, from what the pack says: its filter, else an m or f role name, else the
    one that is left in a pair with a female and male stage."""
    out = []
    for r in scene.roles:
        sex = sex_of(r)
        if sex == "ANY":
            name = re.sub(r"\d+\Z", "", r["name"].strip().lower())
            sex = {"m": "MALE", "male": "MALE", "man": "MALE",
                   "f": "FEMALE", "female": "FEMALE", "woman": "FEMALE"}.get(name, "ANY")
        out.append(sex)
    tags = {t.lower() for p in scene.parts for t in p.tags} | {t.lower() for t in scene.tags}
    if len(out) == 2 and sorted(out) in (["ANY", "MALE"], ["ANY", "FEMALE"]) and tags & {"mf", "fm"}:
        i = out.index("ANY")
        out[i] = "FEMALE" if out[1 - i] == "MALE" else "MALE"
    return out


CAST_TAGS = {"mf": "fm", "fm": "fm", "mm": "mm", "ff": "ff", "mmf": "fmm", "mff": "ffm", "ffm": "ffm", "fmm": "fmm"}


def stage_fits(part, sexes):
    """False when a stage's own tags say it is for another cast (an "mm" stage with a woman in it)."""
    casts = {CAST_TAGS[t.lower()] for t in part.tags if t.lower() in CAST_TAGS}
    if not casts or "ANY" in sexes:
        return True
    return "".join(sorted("f" if s == "FEMALE" else "m" for s in sexes)) in casts


# ---------------------------------------------------------------------------------------------
# A patch scene
# ---------------------------------------------------------------------------------------------

class Patch:
    """One patched scene while he works on it. top: the file's own settings; raw: the scene."""

    def __init__(self, source_id, rel, kind, top, raw, print_):
        self.source_id, self.rel, self.kind, self.top, self.raw, self.print = source_id, rel, kind, top, raw, print_

    @property
    def id(self):
        return self.raw["id"]

    def view(self):
        """The patch read back as a Scene, the way the game would see it."""
        f = PackFile.__new__(PackFile)
        f.path, f.rel, f.problem, f.scenes = "", self.rel, "", []
        f.data = {**self.top, "scenes": [self.raw]} if self.kind == "envelope" else self.raw
        f.schema, f.kind = f.data.get("schema"), self.kind
        return Scene(f, self.raw)

    def words(self):
        return self.view().words


def _bare(file, raw):
    """A scene of a schema 2 nodes list as a file of its own: the file's settings under the scene's."""
    data = file.data
    out = {k: copy.deepcopy(v) for k, v in data.items() if k not in SCENE_ONLY}
    if file.kind == "nodes":
        own = copy.deepcopy(raw)
        tags = [t for t in out.get("tags") or []]
        tags += [t for t in own.get("tags") or [] if t not in tags]
        controls, mine = out.get("sceneControls"), own.get("sceneControls")
        out.pop("roles", None)
        if role_entries(raw, data) is not None:
            templates = data["roles"] if isinstance(data.get("roles"), dict) else {}
            out["roles"] = resolve_roles(raw, data) if templates else copy.deepcopy(role_entries(raw, data))
            own.pop("roles", None)
        out.update(own)
        if tags:
            out["tags"] = tags
        if isinstance(controls, dict) and isinstance(mine, dict):      # OSF adds the two disable lists up
            both = {**controls, **mine}
            off = list(dict.fromkeys((controls.get("disable") or []) + (mine.get("disable") or [])))
            if off:
                both["disable"] = off
            out["sceneControls"] = both
    return out


def baseline(scene):
    """(kind, top, raw) of a patch with nothing changed yet."""
    if scene.file.kind == "envelope":
        top = {k: copy.deepcopy(v) for k, v in scene.file.data.items() if k != "scenes"}
        return "envelope", top, copy.deepcopy(scene.raw)
    return "bare", {}, _bare(scene.file, scene.raw)


def fingerprint(scene):
    kind, top, raw = baseline(scene)
    return hashlib.sha1(json.dumps([kind, top, raw], sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def set_role(patch, index, race=None, sex=None):
    """Set a role's race form and sex in this scene only. None leaves one as it is; "" or ANY clears it."""
    raw = patch.raw
    entries = role_entries(raw, patch.top)
    if entries is None:
        entries = [{} for _ in patch.view().roles]
    entries = copy.deepcopy(entries)
    e = entries[index]
    template = isinstance(e, str) or "id" in e
    e = {"id": e} if isinstance(e, str) else e
    now = patch.view().roles[index]
    if race is not None and race != race_of(now):
        if race:
            for ref in race.split(","):
                problem = scenepack.check_race_ref(ref.strip())
                if problem:
                    raise PatchError(problem)
            e.setdefault("filters", {})["race"] = scenepack.race_value(race)
        elif template:
            e.setdefault("filters", {})["race"] = None
        else:
            e["filters"].pop("race", None)
    if sex is not None and sex != sex_of(now):
        if isinstance(e.get("filters"), dict):
            e["filters"].pop("gender", None)
        if sex != "ANY":
            e["gender"] = sex.lower()
        elif template:
            e["gender"] = "any"
        else:
            e.pop("gender", None)
    if e.get("filters") == {}:
        e.pop("filters")
    entries[index] = e["id"] if set(e) == {"id"} else e
    raw["roles"] = entries


def set_word(patch, word):
    """Give the scene this interaction word, in place of the ones it has."""
    tags = [t for t in patch.raw.get("tags") or [] if not str(t).lower().startswith("sif.word.")]
    patch.raw["tags"] = tags + [f"sif.word.{word}"] if word else tags


def set_tag(patch, tag, on=True):
    tags = [t for t in patch.raw.get("tags") or [] if t != tag]
    patch.raw["tags"] = tags + [tag] if on else tags


def _part(patch, index):
    parts = patch.view().parts
    if not 0 <= index < len(parts):
        raise PatchError("that stage is not there any more")
    return parts[index]


def _lane_holder(patch, part):
    """The dict in patch.raw that carries this part's cue list."""
    node, stage = part.where
    if node is not None:
        return patch.raw["nodes"][node]
    return _stage(patch, stage) if part.lane == "stage" else patch.raw


def _stage(patch, index):
    """A stage of patch.raw as a dict (a bare clip list means the same as {"clips": list})."""
    if isinstance(patch.raw["stages"][index], list):
        patch.raw["stages"][index] = {"clips": patch.raw["stages"][index]}
    return patch.raw["stages"][index]


def position(mode, value):
    """{"at"} or {"atFrame"} for FRACTION, FRAME, ENTER, EXIT or END."""
    if mode == "FRAME":
        if int(value) != value or value < 0:
            raise PatchError("the frame must be 0 or more")
        return {"atFrame": int(value)}
    if mode == "FRACTION":
        if not 0 <= value < 1:
            raise PatchError("the place in the clip runs from 0 up to just under 1")
        return {"at": round(float(value), 4)}
    return {"at": mode.lower()}


def fraction_of(seconds, length):
    """A time in the clip as the 0 to 1 place a cue is written at."""
    if not length:
        raise PatchError("the clip's length is not known here; give the place as part of the clip")
    if not 0 <= seconds <= length:
        raise PatchError(f"the clip runs from 0 to {length:.2f} s")
    return min(round(seconds / length, 4), 0.9999)


def add_usual(patch, cue_id, at):
    """Put a cue on the last stage, unless the scene has that cue already. True when added."""
    view = patch.view()
    name = vocab.cue_split(cue_id)[0]
    if not view.parts or any(vocab.cue_split(c)[0] == name for c in view.cue_ids()):
        return False
    add_cue(patch, len(view.parts) - 1, cue_id, "FRACTION", at)
    return True


def add_cue(patch, part_index, cue_id, mode="FRACTION", value=0.5, every_loop=False):
    part = _part(patch, part_index)
    if not cue_id.strip():
        raise PatchError("the cue has no name")
    cue = {**position(mode, value), "id": cue_id.strip()}
    if every_loop:
        if mode not in ("FRACTION", "FRAME"):
            raise PatchError("a cue on every loop needs a place in the clip, not enter, exit or end")
        cue["repeat"] = "loop"
    if mode in ("ENTER", "EXIT") and part.lane == "node" and not part.last:
        raise PatchError("enter and exit belong to the whole node; put them on its last stage")
    holder = _lane_holder(patch, part)
    if part.lane == "node" and not part.last:
        cue["stage"] = part.where[1]
    lane = holder.setdefault("cue", [])
    lane.append(cue)
    _sort(lane)


def _sort(lane):
    """Timed cues written the same way go in play order; anything else keeps its place."""
    for key in ("at", "atFrame"):
        if all(isinstance(c, dict) and set(c) & {"at", "atFrame"} == {key} and not isinstance(c[key], str)
               and "stage" not in c for c in lane):
            lane.sort(key=lambda c: c[key])


def edit_cue(patch, part_index, cue_index, cue_id, mode, value, every_loop):
    """Change one cue; keys this window does not show (role, delivery) stay."""
    part = _part(patch, part_index)
    old = dict(part.cues()).get(cue_index)
    if old is None:
        raise PatchError("that cue is not there any more")
    if "request" in old:
        raise PatchError("that is a request to another mod, not a cue; take it off or leave it")
    if every_loop and mode not in ("FRACTION", "FRAME"):
        raise PatchError("a cue on every loop needs a place in the clip, not enter, exit or end")
    if not cue_id.strip():
        raise PatchError("the cue has no name")
    new = {**position(mode, value), "id": cue_id.strip(),
           **{k: v for k, v in old.items() if k not in ("at", "atFrame", "id", "repeat")}}
    if every_loop:
        new["repeat"] = "loop"
    lane = _lane_holder(patch, part)["cue"]
    lane[cue_index] = new
    _sort(lane)


def remove_cue(patch, part_index, cue_index):
    part = _part(patch, part_index)
    if cue_index not in dict(part.cues()):
        raise PatchError("that cue is not there any more")
    holder = _lane_holder(patch, part)
    del holder["cue"][cue_index]
    if not holder["cue"]:
        del holder["cue"]


def set_loops(patch, part_index, loops):
    """How many times a stage plays: 0 holds until the player advances."""
    part = _part(patch, part_index)
    if not part.timing:
        raise PatchError("this scene sets its timing by its routes; it is left as the pack has it")
    _stage(patch, part.where[1])["loops"] = int(loops)


def drop_stage(patch, part_index):
    part = _part(patch, part_index)
    if not part.timing:
        raise PatchError("the stages of this scene are tied together by its routes; they all stay")
    if len(patch.raw["stages"]) < 2:
        raise PatchError("a scene needs at least one stage")
    del patch.raw["stages"][part.where[1]]


def make_patch(scene, word="", races=None, sexes=None, loops=None):
    """(Patch, [notes]) for a scene: new id, the word, race and sex per role, stages for that cast.
    loops: None keeps the pack's; a number is set on every stage that can take one."""
    kind, top, raw = baseline(scene)
    old = raw["id"]
    raw["id"] = PREFIX + old
    raw["name"] = f"{scene.name} (FF)"
    raw["unlisted"] = True
    if isinstance(raw.get("edges"), list):
        for e in raw["edges"]:
            if isinstance(e, dict) and str(e.get("to", "")).lower() == old.lower():
                e["to"] = raw["id"]
    patch = Patch(old, scene.file.rel, kind, top, raw, fingerprint(scene))
    if word:
        set_word(patch, word)
    n = len(scene.roles)
    sexes = list(sexes) if sexes else guess_sexes(scene)
    for i in range(n):
        set_role(patch, i, races[i] if races and i < len(races) else None, sexes[i] if i < len(sexes) else None)
    notes = []
    parts = patch.view().parts
    wrong = [i for i, p in enumerate(parts) if p.timing and not stage_fits(p, sexes)]
    if wrong and len(wrong) < len(parts):
        for i in reversed(wrong):
            drop_stage(patch, i)
        notes.append(f"{old}: left out {len(wrong)} of {len(parts)} stages, tagged for another cast")
    if loops is not None:
        for i, p in enumerate(patch.view().parts):
            if p.timing:
                set_loops(patch, i, loops)
    return patch, notes


def check_patch(patch, vocab_, missing=()):
    """What to look at before he installs it ([] = fine)."""
    view = patch.view()
    out = blocks(view, missing) + vocab.check_tags(vocab_, view.tags, [r["name"] for r in view.roles])
    if not view.words and not any("sif.word" in w for w in out):
        out.append("no sif.word tag: SIF never finds this scene")
    for i, r in enumerate(view.roles):
        if not race_of(r):
            out.append(f"{r['name'] or f'role {i + 1}'} has no race, so any creature can be put in it")
    out += vocab.check_cues(vocab_, view.cue_ids())
    node_lane = patch.raw.get("schema") == 2
    for p in view.parts:
        for _i, c in p.cues():
            cid = str(c.get("id", ""))
            if node_lane and cid.startswith("sif.") and "=" not in cid \
                    and vocab_.cue(cid) and vocab.takes_value(vocab_.cue(cid)):
                out.append(f"cue {cid}: give it a value; SIF does not count plain cues in this kind of file")
        if p.timing and p.stage.get("loops") != 0 and p.stage.get("loops", 1) == 1 \
                and any(c.get("repeat") == "loop" for _i, c in p.cues()):
            out.append(f"{p.label}: a cue is set to every loop but the stage plays once")
    routes = [str(e.get("to")) for e in patch.raw.get("edges") or [] if isinstance(e, dict)
              and e.get("to") not in ("$end", patch.id)]
    if routes and "nodes" not in patch.raw:
        out.append(f"it goes on to {routes[0]} of the original pack, which has none of this patch's cues")
    return list(dict.fromkeys(out))


# ---------------------------------------------------------------------------------------------
# A new scene out of a pack's stages (2.5.76)
# ---------------------------------------------------------------------------------------------

def new_id(pack, name):
    return f"new.{slug(pack)}.{slug(name)}"


def stage_origin(scene, part):
    """[scene id, stage number from 0] in the pack for a stage on screen, None when it cannot be reused.
    A patch may have left stages out, so it is found by what it holds."""
    if not part.timing or scene.file.kind != "envelope":
        return None
    want = _plain_stage(part.stage, True)
    for i, st in enumerate(scene.raw["stages"]):
        if _plain_stage(st, True) == want:
            made = getattr(scene, "made", None)
            return list(made["stages"][i]) if made else [scene.id, i]
    return None


def compose(recipe, scenes):
    """A Scene put together from stages of other scenes. It stands in for the original of its patch, so
    checking, marking as changed and Start Over work as for any scene.
    recipe: {"id", "name", "stages": [[scene id, stage number]]}; scenes: {id, lower case: Scene}."""
    picked = []
    for sid, i in recipe["stages"]:
        s = scenes.get(sid.lower())
        if s is None or i >= len(s.parts):
            raise PatchError(f"{recipe['name']}: stage {i + 1} of {sid} is not in the pack any more")
        if s.file.kind != "envelope" or not s.parts[i].timing:
            raise PatchError(f"{sid} sets its stages by routes; they cannot be used on their own")
        picked.append((s, i))
    if not picked:
        raise PatchError("add a stage first")
    base = picked[0][0]
    sexes = guess_sexes(base)

    def rest(s):
        return {k: v for k, v in s.raw.items() if k not in ("id", "name", "tags", "roles", "stages", "unlisted")}
    for s, i in picked:
        if s.file.path != base.file.path:
            raise PatchError(f"{s.id} is in another file than {base.id}, made for other furniture or settings")
        if len(s.roles) != len(sexes):
            raise PatchError(f"{s.id} has {len(s.roles)} actors, {base.id} has {len(sexes)}")
        if any(a != b and "ANY" not in (a, b) for a, b in zip(guess_sexes(s), sexes)) \
                or not stage_fits(s.parts[i], sexes):
            raise PatchError(f"stage {i + 1} of {s.id} is for another cast than {base.id}")
        if rest(s) != rest(base):
            raise PatchError(f"{s.id} has other scene settings than {base.id}")
    raw = {"id": recipe["id"], "name": recipe["name"]}
    raw.update({k: copy.deepcopy(v) for k, v in base.raw.items() if k not in ("id", "name", "unlisted")})
    raw["tags"] = [t for t in base.raw.get("tags") or [] if all(t in (s.raw.get("tags") or []) for s, _i in picked)]
    raw["stages"] = [copy.deepcopy(s.raw["stages"][i]) for s, i in picked]
    out = Scene(base.file, raw)
    out.made = recipe
    return out


# ---------------------------------------------------------------------------------------------
# Nothing lost: compare a patch with its original
# ---------------------------------------------------------------------------------------------

def _plain_role(e):
    e = {"id": e} if isinstance(e, str) else copy.deepcopy(e) if isinstance(e, dict) else e
    if isinstance(e, dict):
        e.pop("gender", None)
        if isinstance(e.get("filters"), dict):
            e["filters"] = {k: v for k, v in e["filters"].items() if k not in ("race", "gender")}
            if not e["filters"]:
                e.pop("filters")
    return e


def _plain_stage(st, own_lane):
    st = {"clips": st} if isinstance(st, list) else dict(st)
    if own_lane:
        for k in ("cue", "loops", "timer"):
            st.pop(k, None)
    return st


def lost(scene, patch):
    """What differs from the original beyond what this window may change ([] = nothing lost):
    id, name, unlisted, tags added, sif tags, race and sex, cues, loop counts, whole stages left out."""
    kind, top, was = baseline(scene)
    now, out = patch.raw, []
    if kind != patch.kind or top != patch.top:
        out.append("the file's own settings")
    was, now = copy.deepcopy(was), copy.deepcopy(now)
    if not {t for t in was.get("tags") or [] if not t.lower().startswith("sif.")} <= set(now.get("tags") or []):
        out.append("tags")
    entries = role_entries(was, top)
    if entries is None and "roles" in now:
        entries = [{} for _ in now["roles"]]
    mine = role_entries(now, patch.top)
    if [_plain_role(e) for e in entries or []] != [_plain_role(e) for e in mine or []]:
        out.append("roles")
    own = kind == "envelope" or was.get("schema") == 1
    if isinstance(was.get("stages"), list):
        left = iter([_plain_stage(s, own) for s in was["stages"]])
        if not now.get("stages") or not all(any(s == o for o in left)
                                            for s in (_plain_stage(s, own) for s in now["stages"])):
            out.append("stages")
        if not own and len(was["stages"]) != len(now.get("stages") or []):
            out.append("stages")
    for d in (was, now):
        for n in d.get("nodes") or []:
            if isinstance(n, dict):
                n.pop("cue", None)
        for e in d.get("edges") or []:
            if isinstance(e, dict) and str(e.get("to", "")).lower() == scene.id.lower():
                e["to"] = PREFIX + scene.id
        for k in ("id", "name", "unlisted", "tags", "roles", "stages", "cue"):
            d.pop(k, None)
    out += [k for k in sorted(set(was) | set(now)) if was.get(k) != now.get(k) or (k in was) != (k in now)]
    return out


# ---------------------------------------------------------------------------------------------
# The patch on disk: a folder he can reopen, and the zip he installs
# ---------------------------------------------------------------------------------------------

def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "pack"


def default_home():
    base = os.environ.get("SSF_PATCHES_FOLDER")
    return base or os.path.join(places.documents(), "Scene Forge Patches")


def _stem(rel):
    return re.sub(r"[^\w.-]+", "_", rel[:-len(FILE_END)].replace("/", "__"))


class PatchSet:
    """The patch for one pack: <home>/<pack> FF patch/ and <pack> FF patch.zip beside it."""

    def __init__(self, home, pack, game_data=""):
        self.home, self.pack, self.game_data = os.path.abspath(home), pack, game_data
        self.title = re.sub(r'[<>:"/\\|?*]+', " ", pack).strip(" .") + " FF patch"
        self.folder = os.path.join(self.home, self.title)
        self.zip = self.folder + ".zip"
        self.patches = {}        # original scene id, lower case -> Patch
        self.reviewed = set()    # original scene ids, lower case, he has gone through
        self.made = {}           # id, lower case -> recipe of a scene put together here (compose)
        self._files = []         # relative paths this patch wrote last time
        self._load()

    def _load(self):
        side = os.path.join(self.folder, SIDECAR)
        if not os.path.isfile(side):
            return
        try:
            with open(side, encoding="utf-8") as fh:
                data = json.load(fh)
            self._files = [f for f in data["files"] if self._mine(f)]
            self.reviewed = {str(s).lower() for s in data.get("reviewed", [])}
            for r in data.get("made", []):
                self.made[r["id"].lower()] = {"id": r["id"], "name": r["name"],
                                              "stages": [[str(s), int(i)] for s, i in r["stages"]]}
            for new_id, e in data["scenes"].items():
                with open(os.path.join(self.folder, e["file"]), encoding="utf-8") as fh:
                    doc = json.load(fh)
                if e["kind"] == "envelope":
                    top = {k: v for k, v in doc.items() if k != "scenes"}
                    top["pack"] = e["pack"]
                    if e["pack"] is None:
                        del top["pack"]
                    raw = next(s for s in doc["scenes"] if s["id"] == new_id)
                else:
                    top, raw = {}, doc
                    if e["pack"] is None:
                        raw.pop("pack", None)
                    else:
                        raw["pack"] = e["pack"]
                self.patches[e["source"].lower()] = Patch(e["source"], e["rel"], e["kind"], top, raw, e["print"])
        except (OSError, ValueError, KeyError, TypeError, StopIteration) as err:
            raise PatchError(f"the patch in {self.folder} does not read ({err}); move it away to start a new one")

    def _mine(self, rel):
        return rel.startswith(PATCH_ROOT + "/") and rel.endswith(FILE_END) and ".." not in rel.split("/")

    def get(self, scene_id):
        return self.patches.get(scene_id.lower())

    def stale(self, scene):
        """Whether the original changed since its patch was made."""
        p = self.get(scene.id)
        return p is not None and p.print != fingerprint(scene)

    def files(self):
        """{relative path: text} and the sidecar's scene list."""
        base, out, listed = f"{PATCH_ROOT}/{slug(self.pack)}", {}, {}
        groups = {}
        for p in self.patches.values():
            key = f"{base}/{_stem(p.rel)}{FILE_END}" if p.kind == "envelope" else f"{base}/{slug(p.id)}{FILE_END}"
            groups.setdefault(key, []).append(p)
        for key, group in sorted(groups.items()):
            first = group[0]
            if first.kind == "envelope":
                if any(p.top != first.top for p in group):
                    raise PatchError(f"{first.rel} changed since some of its scenes were patched; start those "
                                     "over first: " + ", ".join(p.source_id for p in group if p.print != group[-1].print))
                doc = {**first.top, "pack": self.title, "scenes": [p.raw for p in group]}
            else:
                if len(group) > 1:
                    raise PatchError(f"two scenes would share the file {key}")
                doc = {**first.raw, "pack": self.title}
            out[key] = json.dumps(doc, indent=2, ensure_ascii=False) + "\n"
            for p in group:
                own = p.top if p.kind == "envelope" else p.raw
                listed[p.id] = {"source": p.source_id, "rel": p.rel, "kind": p.kind, "file": key,
                                "pack": own.get("pack"), "print": p.print}
        return out, listed

    def note_text(self):
        return (f"{self.title}\n\nLets Fertility Framework and SIF use scenes of the pack \"{self.pack}\".\n"
                f"INSTALL THE ORIGINAL PACK TOO: this patch holds no animations, only scene lists that name its clips.\n"
                "Install it with a mod manager like any other mod, or copy the OSF folder into Data.\n\n"
                "(This file also tells mod managers that OSF belongs in the Data folder. The game does not read it.)\n")

    def save(self):
        """Write the folder and the zip. Returns the zip's path, or "" when no scene is left."""
        for target in (self.folder, self.zip):
            low = target.replace("\\", "/").lower()
            if scenepack.is_game_folder(target, self.game_data) or "/vortex/" in low:
                raise PatchError("patches are kept outside the game and mod manager folders; install the zip instead")
        side = os.path.join(self.folder, SIDECAR)
        if os.path.isdir(self.folder) and os.listdir(self.folder) and not os.path.isfile(side):
            raise PatchError(f"{self.folder} holds something else; pick another folder")
        texts, listed = self.files()
        needs = re.sub(r"[^\w .-]+", " ", self.pack).strip()
        extra = f"SFSE/{self.title} - needs {needs}.txt"
        for rel, text in list(texts.items()) + [(extra, self.note_text())]:
            _write(os.path.join(self.folder, rel), text)
        _write(side, json.dumps({"sceneForgePatch": 1, "pack": self.pack, "files": sorted(texts),
                                 "reviewed": sorted(self.reviewed), "made": list(self.made.values()),
                                 "scenes": listed},
                                indent=1, ensure_ascii=False))
        for rel in self._files:
            if rel not in texts and os.path.isfile(os.path.join(self.folder, rel)):
                os.remove(os.path.join(self.folder, rel))
        self._files = sorted(texts)
        if not texts:
            if os.path.isfile(self.zip):
                os.remove(self.zip)
            return ""
        tmp = self.zip + ".tmp"
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
            for rel, text in sorted(texts.items()) + [(extra, self.note_text())]:
                zf.writestr(rel, text)
        os.replace(tmp, self.zip)
        return self.zip

    def put(self, scene, patch):
        """Take a patch in, once it is proven to have lost nothing of the original."""
        gone = lost(scene, patch)
        if gone:
            raise PatchError(f"{scene.id}: this would change the original's {', '.join(gone)}; not saved")
        self.patches[scene.id.lower()] = patch

    def remove(self, scene_id):
        return self.patches.pop(scene_id.lower(), None) is not None


ALL_ZIP = "All FF patches.zip"


def pack_all(home, game_data=""):
    """Write every patch in this folder into one zip. Returns (zip path, [(pack, scenes)])."""
    home = os.path.abspath(home)
    texts, packs = {}, []
    for name in sorted(os.listdir(home)) if os.path.isdir(home) else []:
        side = os.path.join(home, name, SIDECAR)
        if not os.path.isfile(side):
            continue
        try:
            with open(side, encoding="utf-8") as fh:
                pack = json.load(fh)["pack"]
        except (OSError, ValueError, KeyError, TypeError) as err:
            raise PatchError(f"the patch in {name} does not read ({err})")
        ps = PatchSet(home, pack, game_data)
        if not ps.patches:
            continue
        for rel, text in ps.files()[0].items():
            if rel in texts:
                raise PatchError(f"two patches would write {rel}")
            texts[rel] = text
        packs.append((pack, len(ps.patches)))
    if not packs:
        raise PatchError("no pack has a patched scene yet")
    note = ("All FF patches\n\nLets Fertility Framework and SIF use scenes of these packs. INSTALL EACH ORIGINAL PACK TOO:\n"
            "this holds no animations, only scene lists that name their clips.\n\n"
            + "".join(f"  {p}: {n} scene(s)\n" for p, n in packs)
            + "\nInstall this in place of the single patches, not beside them.\n"
              "(This file also tells mod managers that OSF belongs in the Data folder. The game does not read it.)\n")
    out = os.path.join(home, ALL_ZIP)
    with zipfile.ZipFile(out + ".tmp", "w", zipfile.ZIP_DEFLATED) as zf:
        for rel, text in sorted(texts.items()) + [("SFSE/All FF patches - needs the original packs.txt", note)]:
            zf.writestr(rel, text)
    os.replace(out + ".tmp", out)
    return out, packs


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.replace(tmp, path)
