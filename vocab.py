"""Every tag and cue SIF reads from a scene pack, with the hover text for each (2.5.64).

His words (12-18): "We need all of the tags that SIF or MARS is looking for listed as options in the
Scene builder and for the cues. ... Each cue and tag should be hoverable with text explaining what
it's for and how it's used."

The list is SIF's own file, docs/pack-vocabulary.json, read live from the SIF repo when it is on this
machine, so a tag or cue added there shows up here by itself; else the copy in templates/. Nothing
here needs Blender."""

import glob
import json
import os
import re
import time

from . import clipsets

FILE_NAME = "pack-vocabulary.json"
SHIPPED = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates", FILE_NAME)
LIVE_GLOB = r"D:\Dev\Starfield\mods\sif*\docs" + "\\" + FILE_NAME
LOOK_EVERY = 5.0     # seconds between looks for the file (panels draw often)

OPS = (">=", "<=", "!=", "=", ">", "<")
STATUS_WORDS = {"planned": "NOT LIVE YET: agreed, but no installed mod reads it.",
                "unread": "Nothing reads this; it does no harm."}
KIND_NAMES = {   # friendlier names for the patterns known today; a new pattern shows as written
    "sif.word.<word>": "Scene word",
    "sif.role.<role>.keyword.<plugin>|0x<id>": "Role: is this species",
    "sif.role.<role>.fact.<condition>": "Role: this must be true",
    "sif.role.<role>.not.<condition>": "Role: this must NOT be true",
    "sif.fact.<condition>": "Scene: this must be true",
    "sif.not.<condition>": "Scene: this must NOT be true",
    "sif.role.<role>.expose.<zone>": "Role: body zone bare",
}
PLAIN = "<plain>"

STAGES = ("newborn", "juvenile", "adolescent", "adult")
STAGE_SIZES = {"XENO": (0.60, 0.75, 0.90, 1.00), "HEAT": (0.50, 0.67, 0.83, 1.00),
               "OTHER": (0.20, 0.47, 0.73, 1.00)}
# The highest size of each stage but the last; about halfway to the next one (his pack's numbers).
STAGE_TOPS = {"XENO": (0.67, 0.82, 0.94), "HEAT": (0.58, 0.75, 0.91), "OTHER": (0.33, 0.60, 0.86)}

_state = {"looked": -1e9, "key": None, "vocab": None, "override": None}


class VocabError(ValueError):
    """A tag that cannot be made; the text is for him."""


# ---------------------------------------------------------------------------------------------
# The file
# ---------------------------------------------------------------------------------------------

class Vocab:
    def __init__(self, data, path="", problem=""):
        if not isinstance(data, dict) or not isinstance(data.get("tags"), list) or not isinstance(data.get("cues"), list):
            raise ValueError("no tags or cues list")
        self.path, self.problem = path, problem
        self.tags = [t for t in data["tags"] if isinstance(t, dict) and t.get("pattern")]
        self.words = [w for w in data.get("words") or [] if isinstance(w, dict) and w.get("word")]
        self.actor_facts = [f for f in data.get("actorFacts") or [] if isinstance(f, dict) and f.get("fact")]
        self.scene_facts = [f for f in data.get("sceneFacts") or [] if isinstance(f, dict) and f.get("fact")]
        self.zones = data.get("zones") or {}
        self.cues = [c for c in data["cues"] if isinstance(c, dict) and c.get("id")]
        self.plain = data.get("plainTags") or {}
        self.actions = list((data.get("osfActions") or {}).get("values") or [])

    @property
    def live(self):
        return os.path.normcase(self.path) != os.path.normcase(SHIPPED)

    def cue(self, name):
        """The entry for a cue id without its value, or None."""
        return next((c for c in self.cues if c["id"] == name), None)

    def word(self, name):
        return next((w for w in self.words if w["word"] == name), None)


def candidates():
    """The files to try, best first: SIF's own (the newest when there are several), then the shipped copy."""
    if _state["override"] is not None:
        return [_state["override"], SHIPPED]
    live = []
    for p in glob.glob(LIVE_GLOB):
        try:
            live.append((os.path.getmtime(p), p))
        except OSError:
            pass
    return [p for _t, p in sorted(live, reverse=True)] + [SHIPPED]


def use_file(path):
    """Read this file instead (None = find it); for tests."""
    _state.update(override=path, looked=-1e9, key=None, vocab=None)


def get():
    """The Vocab, read again when the file changes. Never raises."""
    now = time.monotonic()
    if _state["vocab"] is not None and now - _state["looked"] < LOOK_EVERY:
        return _state["vocab"]
    _state["looked"] = now
    problem = ""
    for path in candidates():
        try:
            key = (path, os.path.getmtime(path))
            if key == _state["key"] and not problem:
                return _state["vocab"]
            with open(path, encoding="utf-8-sig") as fh:
                _state["vocab"] = Vocab(json.load(fh), path, problem)
            _state["key"] = key if not problem else None
            return _state["vocab"]
        except (OSError, ValueError) as err:
            if os.path.isfile(path):
                problem = f"{path} does not read ({err}); using the add-on's own copy"
    _state["vocab"] = Vocab({"tags": [], "cues": []}, "", problem or "the tag and cue list is missing")
    return _state["vocab"]


def hover(entry, extra=""):
    """The hover text of an entry: what it is for, an example, and whether it is live."""
    lines = [entry.get("use", "").strip()]
    if entry.get("value") and entry["value"] != "none":
        lines.append(f"Value: {entry['value']}.")
    if entry.get("example"):
        lines.append(f"Example: {entry['example']}")
    if entry.get("status") in STATUS_WORDS:
        lines.append(STATUS_WORDS[entry["status"]])
    if extra:
        lines.append(extra)
    return "\n".join(x for x in lines if x)


def label(text, entry):
    mark = {"planned": "  (not live yet)", "unread": "  (nothing reads it)"}.get(entry.get("status"), "")
    return text + mark


# ---------------------------------------------------------------------------------------------
# Tags
# ---------------------------------------------------------------------------------------------

def slots(pattern):
    return re.findall(r"<(\w+)>", pattern)


def facts_for(vocab, pattern):
    return vocab.actor_facts if "<role>" in pattern else vocab.scene_facts


def fact_parts(fact):
    """("size", True) for "size=<n>"; ("drain=hold", False) for a fact with nothing to type."""
    return (fact.split("=", 1)[0], True) if "<" in fact else (fact, False)


def condition(fact, op="", value=""):
    """A fact entry's text with the comparison typed for it: size=<n>, >, 0.58 -> size>0.58."""
    name, open_ = fact_parts(fact)
    if not open_:
        return name
    value = (value or "").strip()
    try:
        float(value)
    except ValueError:
        raise VocabError(f"type a number for {name}")
    if op not in OPS:
        raise VocabError(f"pick a comparison for {name}")
    return f"{name}{op}{value}"


def fill(pattern, values):
    """The tag for a pattern with every slot filled; raises VocabError naming the one still empty."""
    out = pattern
    for slot in slots(pattern):
        text = str(values.get(slot, "") or "").strip()
        if slot == "id" and text.lower().startswith("0x"):
            text = text[2:]
        if not text:
            raise VocabError({"role": "the scene has no role yet; add one first",
                              "plugin": "type the plugin, e.g. starfield.esm",
                              "id": "type the keyword's form id, e.g. 0x0009eb73"}.get(slot, f"fill in the {slot}"))
        if any(c in text for c in ", \t"):
            raise VocabError(f"the {slot} may not hold a space or a comma")
        out = out.replace(f"<{slot}>", text)
    return out.lower()


def _regex(pattern):
    out = ""
    for piece in re.split(r"(<\w+>)", pattern):
        name = piece[1:-1] if piece.startswith("<") and piece.endswith(">") else None
        out += re.escape(piece) if name is None else (
            r"(?P<%s>%s)" % (name, {"role": r"[^.]+", "id": r"[0-9a-f]+"}.get(name, r".+")))
    return re.compile(out + r"\Z")


def match(vocab, tag):
    """(tag entry, {slot: text}) of a sif. tag, or (None, {})."""
    for entry in vocab.tags:
        m = _regex(entry["pattern"]).match(tag)
        if m:
            return entry, m.groupdict()
    return None, {}


def split_condition(text):
    """("size", ">", "0.58"); ("young", "", "")."""
    m = re.match(r"([^<>=!]+)(>=|<=|!=|=|>|<)(.*)\Z", text)
    return (m.group(1), m.group(2), m.group(3)) if m else (text, "", "")


def find_fact(facts, cond):
    """The fact entry a condition is about: the exact one first, else one with the same name."""
    name, op, value = split_condition(cond)
    same = [f for f in facts if split_condition(f["fact"])[0] == name]
    for f in same:
        if not fact_parts(f["fact"])[1] and op in ("=", "!=") and split_condition(f["fact"])[2] == value:
            return f, True
        if fact_parts(f["fact"])[1] or not op:
            return f, True
    return (same[0], False) if same else (None, False)


def tag_hover(vocab, tag):
    """The hover text of one tag, whatever it is."""
    if not tag.startswith("sif."):
        if tag in (vocab.plain.get("values") or []):
            return f"{tag}\n" + hover(vocab.plain)
        return f"{tag}\nA free tag for finding the scene in the OSF browser. SIF does not read it."
    entry, got = match(vocab, tag)
    if entry is None:
        return f"{tag}\nNot a tag SIF knows; it is ignored. Check the spelling, or pick it from Add a tag."
    lines = [tag, hover({**entry, "example": ""})]
    part = None
    if "word" in got:
        part = vocab.word(got["word"])
    elif "condition" in got:
        part = find_fact(facts_for(vocab, entry["pattern"]), got["condition"])[0]
    if part is not None:
        lines.append(f"{got.get('word') or got.get('condition')}: " + hover({**part, "example": ""}))
    return "\n".join(lines)


def check_tags(vocab, tags, role_names):
    """What SIF would ignore, miss or never match in a scene's tags ([] = fine)."""
    out = []
    sif = [t for t in tags if t.lower().startswith("sif.")]
    if not vocab.tags:
        return out
    names = [n.strip().lower() for n in role_names]
    if sif and not any(t.lower().startswith("sif.word.") for t in sif):
        out.append("no sif.word tag: SIF never finds this scene")
    if sif:
        for n in role_names:
            if re.match(r"role\d+\Z", n.strip().lower()):
                out.append(f"a role is named {n.strip()}; FF's scenes name them human and xeno")
    for t in sif:
        if t != t.lower():
            out.append(f"{t}: tags are lower case")
            t = t.lower()
        entry, got = match(vocab, t)
        if entry is None:
            out.append(f"{t}: not a tag SIF knows, so it is ignored")
            continue
        if "role" in got and got["role"] not in names \
                and not (got["role"].isdigit() and 1 <= int(got["role"]) <= len(names)):
            out.append(f"{t}: this scene has no role named {got['role']} (it has {', '.join(names) or 'none'})")
        planned = entry.get("status") == "planned"
        if "word" in got:
            part = vocab.word(got["word"])
            if part is None:
                out.append(f"{t}: {got['word']} is not a word SIF knows")
            else:
                planned = planned or part.get("status") == "planned"
        elif "condition" in got:
            part, exact = find_fact(facts_for(vocab, entry["pattern"]), got["condition"])
            if part is None or not exact:
                out.append(f"{t}: no mod passes {got['condition']}, as far as the list knows")
            else:
                planned = planned or part.get("status") == "planned"
        elif "zone" in got and got["zone"] not in (vocab.zones.get("values") or []):
            out.append(f"{t}: {got['zone']} is not a body zone in the list")
        if planned:
            out.append(f"{t}: not live yet; no installed mod reads it")
    return out


# ---------------------------------------------------------------------------------------------
# Size bands
# ---------------------------------------------------------------------------------------------

def size_group(race):
    """XENO, HEAT or OTHER for a role's race name ("" for a race typed as a form); None for a human."""
    return None if race == "Human" else {"Xenogrub": "XENO", "Heatleech": "HEAT"}.get(race, "OTHER")


def stage_size(group, stage):
    return STAGE_SIZES[group][STAGES.index(stage)]


def size_tags(role, group, stage):
    """The tags that keep a scene to one growth stage of the creature in this role."""
    i, tops = STAGES.index(stage), STAGE_TOPS[group]
    out = []
    if i > 0:
        out.append(f"sif.role.{role.lower()}.not.size<{tops[i - 1] + 0.01:.2f}")
    if i < len(tops):
        out.append(f"sif.role.{role.lower()}.not.size>{tops[i]:.2f}")
    return out


def is_size_tag(tag, role, number=0):
    return any(re.match(r"sif\.role\.%s\.(fact|not)\.size(?=[<>=!])" % re.escape(str(r).lower()), tag.lower())
               for r in (role, number) if r)


def _holds(size, op, value):
    return {">": size > value, "<": size < value, ">=": size >= value, "<=": size <= value,
            "=": size == value, "!=": size != value}[op]


def size_fits(tags, role, number, size):
    """Whether an actor this size passes the scene's size tags for a role."""
    for t in tags:
        if not is_size_tag(t, role, number):
            continue
        kind, cond = t.lower().split(".", 4)[3], t.lower().split(".", 4)[4]
        _n, op, value = split_condition(cond)
        try:
            held = _holds(size, op, float(value))
        except (ValueError, KeyError):
            continue
        if held == (kind == "not"):
            return False
    return True


def check_sizes(tags, roles, stages):
    """roles: [(name, race name)]; stages: [[clip ref per role]]. A clip named for one growth stage in a
    scene whose size tags shut that size out (the Xenogrub newborn release of 12-18)."""
    out = []
    for i, (name, race) in enumerate(roles):
        group = size_group(race)
        if group is None:
            continue
        seen = set()
        for clips in stages:
            if i < len(clips):
                base = clips[i].replace("\\", "/").rsplit("/", 1)[-1].rsplit(".", 1)[0]
                seen.add(clipsets.split_stage(clipsets.parse(base).set)[1])
        for stage in sorted(s for s in seen if s in STAGES):
            size = stage_size(group, stage)
            if not any(is_size_tag(t, name, i + 1) for t in tags):
                out.append(f"{name}: its clips are the {stage}'s but the scene has no size tags, so it plays at every size")
            elif not size_fits(tags, name, i + 1, size):
                out.append(f"{name}: its clips are the {stage}'s ({size:.2f}) but the size tags shut that size out")
    return out


def check_id(scene_id, scene_name, stages):
    """A scene whose Id or Name is for one growth stage and whose clips are another's: writing it would
    put it over the other scene (the Xenogrub release of 12-18). stages: [[clip ref per role]]."""
    clip = set()
    for ref in (c for clips in stages for c in clips if c):
        base = ref.replace("\\", "/").rsplit("/", 1)[-1].rsplit(".", 1)[0]
        clip.add(clipsets.split_stage(clipsets.parse(base).set)[1])
    clip.discard("")
    out = []
    if len(clip) > 1:
        out.append(f"the clips are of different sizes: {', '.join(sorted(clip))}")
    if len(clip) != 1:
        return out
    want = next(iter(clip))
    for label, text in (("Id", scene_id), ("Name", scene_name)):
        have = [w for w in re.split(r"[^a-z]+", text.lower()) if w in STAGES]
        if have and want not in have:
            out.append(f"the {label} says {have[0]} but the clips are the {want}'s")
        elif not have and text.strip():
            out.append(f"the clips are the {want}'s but the {label} does not say {want}")
    return out


# ---------------------------------------------------------------------------------------------
# Cues
# ---------------------------------------------------------------------------------------------

def cue_split(cid):
    """("sif.seed", "0.5"); ("sif.seed", None) with no value."""
    name, sep, value = cid.partition("=")
    return name, (value if sep else None)


def takes_value(entry):
    return (entry.get("value") or "none") != "none"


def fixed_value(entry):
    """"1" for an entry whose value is always =1, else ""."""
    m = re.match(r"=([\d.]+)\Z", (entry.get("value") or "").strip())
    return m.group(1) if m else ""


def grouped(entry):
    """Whether the cue works in pairs: a share, then =0."""
    return "group" in (entry.get("value") or "")


def cue_hover(vocab, cid):
    name, _value = cue_split(cid)
    entry = vocab.cue(name)
    if entry is not None:
        return f"{cid}\n" + hover(entry)
    if name in vocab.actions:
        return f"{cid}\nRead by OSF itself."
    if name.startswith("sif."):
        return f"{cid}\nNot a cue SIF knows; it is ignored."
    return f"{cid}\nNot a SIF cue (those start with sif.); only a mod that looks for this id reads it."


def _number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def shares(vocab, cids):
    """{cue name: total} of the cues that work in pairs and have values."""
    out = {}
    for cid in cids:
        name, value = cue_split(cid)
        entry, n = vocab.cue(name), _number(value)
        if entry is not None and grouped(entry) and n is not None:
            out[name] = out.get(name, 0.0) + n
    return out


def check_cues(vocab, cids, whole=True):
    """What SIF would ignore or play wrong in a scene's cues, in the order they fire. whole: these are
    all of the scene's cues, so the shares must add up to 1."""
    out, seen = [], set()
    if not vocab.cues:
        return out

    def say(text):
        if text not in seen:
            seen.add(text)
            out.append(text)
    kinds, running = {}, {}
    for cid in cids:
        name, value = cue_split(cid)
        entry = vocab.cue(name)
        if entry is None:
            if name in vocab.actions:
                continue
            if name.lower().startswith("sif."):
                say(f"cue {cid}: not a cue SIF knows, so it is ignored")
            elif vocab.cue("sif." + name) or any(c["id"].startswith(f"sif.{name}_") for c in vocab.cues):
                say(f"cue {cid}: SIF ignores it without the sif. in front; pick it from the list")
            else:
                say(f"cue {cid}: not a SIF cue; only a mod that looks for this id reads it")
            continue
        if entry.get("status") == "planned":
            say(f"cue {name}: not live yet; no installed mod reads it")
        if value is not None and not takes_value(entry):
            say(f"cue {cid}: {name} takes no value")
        if value is not None and _number(value) is None:
            say(f"cue {cid}: the value is not a number")
            continue
        if takes_value(entry):
            kinds.setdefault(name, set()).add(value is not None)
        if grouped(entry) and value is not None:
            n = _number(value)
            if n == 0:
                if not running.get(name):
                    say(f"cue {name}=0 is a stop with no start before it; put a start such as {name}=.5 first")
                running[name] = False
            else:
                if running.get(name):
                    say(f"two {name} starts in a row; put {name}=0 between them, where the first should stop")
                running[name] = True
    for name, both in kinds.items():
        if len(both) > 1:
            say(f"cue {name}: some have a value and some do not; give every one a value or none")
    if whole:
        for name, on in running.items():
            if on:
                say(f"the last {name} start has no {name}=0 after it to stop it")
        for name, total in shares(vocab, cids).items():
            if total > 0 and abs(total - 1.0) > 0.011:
                say(f"the {name} shares add up to {total:g}, not 1")
    return out
