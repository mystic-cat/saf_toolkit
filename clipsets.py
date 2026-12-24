"""Clip sets: the file name rule, grouping clips into sets, sources and the sidecar.

Rule (his ruling, 2026-12-15): Export writes <set>_<n>_<part>_<actor>.gltf, e.g.
seed_drain_1_start_f.gltf, seed_drain_1_loop_x.gltf, seed_drain_1_end_f_vco.gltf. A clip
that is a whole scene has no part. Actor tokens: f, m (a human body), x (a creature), a
digit for a second actor of the same kind (f2, x2), and vco after a VCO body's token.

The parser is order-free, so the FFA clips group without renaming: heatleech_birth_f_1 and
heatleech_birth_x_1 are set "Heatleech Birth 1" (whole, actors f and x); xenogrub_birth_f_1_vco
is the same set's VCO body; xeno_tame_small_f is "Xeno Tame Small 1".

Sources: one .blend per set, <source folder>/<set>_<n>.blend. Names come from the rule; a
sidecar <pack>.sceneforge.json beside the pack holds what the rule cannot give (a hand-set
name, the source of an old clip). OSF reads only *.osf.json and *.sounds.json, so it never
reads the sidecar. Pure Python (no bpy), unit tested.
"""
import json
import os
import re

PARTS = ("start", "loop", "end")
STAGES = ("newborn", "juvenile", "adolescent", "adult")   # a size set's last set word (2.5.61)
_ACTOR = re.compile(r"^([fmx])(\d?)$")
_SPLIT = re.compile(r"[_\-. ]+")
SIDECAR_SUFFIX = ".sceneforge.json"
SOURCES_INDEX = "sceneforge-sources.json"


class Parsed:
    __slots__ = ("set", "number", "part", "actor", "vco")

    def __init__(self, set_key, number, part, actor, vco):
        self.set, self.number, self.part, self.actor, self.vco = set_key, number, part, actor, vco

    @property
    def key(self):
        return (self.set, self.number)

    def __repr__(self):
        return f"Parsed({self.set!r}, {self.number}, {self.part!r}, {self.actor!r}, vco={self.vco})"


def _tokens(name):
    stem = os.path.basename(name)
    if stem.lower().endswith((".gltf", ".glb", ".blend")):
        stem = os.path.splitext(stem)[0]
    return [t for t in _SPLIT.split(stem) if t]


def parse(name):
    """Parsed for a clip or action name; set '' when the name has no set words."""
    words, number, part, actor, vco = [], None, "", "", False
    for t in _tokens(name):
        low = t.lower()
        m = _ACTOR.match(low)
        if low == "vco":
            vco = True
        elif m and not actor:
            actor = low
        elif low in PARTS and not part:
            part = low
        elif low.isdigit() and number is None:
            number = int(low)
        else:
            words.append(low)
    return Parsed("_".join(words), number if number is not None else 1, part, actor, vco)


def clean_set(text):
    """A set name as the file name has it: lower case, words joined by _."""
    return "_".join(w.lower() for w in _SPLIT.split(text.strip()) if w)


def rule_words(text):
    """[(word, what the rule reads it as)] for the words of a typed set name that the file name rule
    takes for itself (2.5.84, review 18: "week_end" read back as the End of set "week")."""
    out = []
    for w in (t.lower() for t in _SPLIT.split(text.strip()) if t):
        if w in PARTS:
            out.append((w, "a part"))
        elif w == "vco" or _ACTOR.match(w):
            out.append((w, "an actor"))
        elif w.isdigit():
            out.append((w, "the set's number"))
    return out


def name_problem(text):
    """Why a typed set name cannot be used, "" when it can."""
    words = rule_words(text)
    if not words:
        return ""
    w, what = words[0]
    fix = "the number has its own field" if w.isdigit() else "join it to the word beside it or use another word"
    return f"'{text.strip()}' cannot be a set name: the naming rule reads '{w}' as {what}; {fix}"


def compose(set_key, number, part="", actor="", vco=False):
    """The file stem: seed_drain_1_start_f_vco."""
    bits = [clean_set(set_key), str(int(number))]
    if part:
        bits.append(part.lower())
    if actor:
        bits.append(actor.lower())
    if vco:
        bits.append("vco")
    return "_".join(b for b in bits if b)


def split_stage(set_key):
    """(base, stage): heatleech_carry_newborn -> (heatleech_carry, newborn); stage '' without one."""
    base, _sep, last = set_key.rpartition("_")
    return (base, last) if base and last in STAGES else (set_key, "")


def join_stage(base, stage):
    return f"{base}_{stage}" if stage else base


def action_stem(set_key, number, part=""):
    """What New Animation names an animation of the set: seed_drain_1_start."""
    return compose(set_key, number, part)


def title(set_key, number):
    """"Seed Drain 1"."""
    return " ".join(w.capitalize() for w in clean_set(set_key).split("_") if w) + f" {number}"


def actor_token(race_stamp, body_label=""):
    """(actor, vco) for a rig: a human body is f or m (m when its body says male), a creature x."""
    race = (race_stamp or "").lower()
    body = (body_label or "").lower()
    if race.startswith("human"):
        male = re.search(r"(^|[^e])male", body) is not None
        return ("m" if male else "f"), ("vco" in body)
    return "x", False


def number_actors(tokens):
    """Second and later actors of the same kind get a digit: [f, x, f] -> [f, x, f2]."""
    seen, out = {}, []
    for t in tokens:
        seen[t] = seen.get(t, 0) + 1
        out.append(t if seen[t] == 1 else f"{t}{seen[t]}")
    return out


def next_number(names, set_key):
    """The next free number for a set among clip or action names."""
    key = clean_set(set_key)
    used = [p.number for p in (parse(n) for n in names) if p.set == key]
    return max(used) + 1 if used else 1


def near_misses(names, set_key, number):
    """[(name, plain text)]: animation names that nearly follow the set rule for this set but not
    quite, so Save/Export Set would leave them out or write them as something else (2.5.32):
    - the set and number read right, but the name is not the rule's spelling (a space, a double
      _, a .001 ending): it is written, but rename it;
    - no part while the set's other animations have parts: it is written as a whole-scene clip;
    - a set name one slip away from this one (xenogrub_relase, xenogrub_release1, a .001 copy):
      it is left out."""
    import difflib
    key = clean_set(set_key)
    parts = {parse(n).part for n in names if parse(n).set == key and parse(n).number == number}
    out = []
    for n in names:
        p = parse(n)
        if p.set == key and p.number == number:
            right = compose(key, number, p.part, p.actor, p.vco)
            notes = []
            if n != right:
                notes.append(f"is not spelled by the rule (written as {right})")
            if not p.part and parts - {""}:
                notes.append("has no part (start, loop or end) while the set's others do, so it is written as a "
                             "whole-scene clip")
            if notes:
                out.append((n, f"'{n}' " + " and ".join(notes)))
            continue
        if not p.set or (p.set == key and p.number != number):
            continue
        base = re.sub(r"_?\d+$", "", p.set)
        close = base == key or difflib.SequenceMatcher(None, p.set, key).ratio() >= 0.88
        if close and (p.number == number or base == key):
            out.append((n, f"'{n}' looks like {title(key, number)} but reads as set '{p.set}' {p.number}: "
                           f"it is left out (rename it like {compose(key, number, p.part or 'start', p.actor)})"))
    return out


def sets_of(names):
    """{(set, number): [(name, Parsed)]} for names that have set words."""
    out = {}
    for n in names:
        p = parse(n)
        if p.set:
            out.setdefault(p.key, []).append((n, p))
    return out


def _body_ok(p, body):
    """A clip's body against a role's choice: "" any, Female, Male, VCO."""
    if not body:
        return True
    if body == "VCO":
        return p.vco
    if body == "Male":
        return p.actor.startswith("m") and not p.vco
    return p.actor.startswith("f") and not p.vco


def fill_set(clips, set_key, number, roles, parts):
    """Assign one clip of the set to every (part, role).

    clips: objects with .ref, .name and .race; roles: [(race, body)], race '' = any;
    parts: list of 'start'/'loop'/'end', or [''] for a whole-scene clip.
    Roles of the same race take the set's actors of that race in order (f, then f2).
    Returns ({(part_index, role_index): ref}, [problems in plain words]).
    """
    found = [(c, parse(c.name)) for c in clips]
    found = [(c, p) for c, p in found if p.set == clean_set(set_key) and p.number == number]
    got, problems = {}, []
    for pi, part in enumerate(parts):
        here = [(c, p) for c, p in found if p.part == part]
        taken = set()
        for ri, (race, body) in enumerate(roles):
            fits = [(c, p) for c, p in here if (not race or not c.race or c.race == race) and p.actor not in taken]
            fits.sort(key=lambda cp: (cp[1].actor, cp[1].vco))
            pick = next(((c, p) for c, p in fits if _body_ok(p, body)), None) if body else (fits[0] if fits else None)
            if pick is None:
                what = part.capitalize() if part else "whole-scene"
                problems.append(f"{title(set_key, number)} has no {what} clip for role {ri + 1}"
                                + (f" ({race}{', ' + body if body else ''})" if race else ""))
                continue
            got[(pi, ri)] = pick[0].ref
            taken.add(pick[1].actor)
    return got, problems


def sets_for(clips, roles, parts):
    """[(set, number, title, assignment)] for every set that fills all parts and roles, by title."""
    out = []
    for (key, number) in sorted(sets_of([c.name for c in clips])):
        got, problems = fill_set(clips, key, number, roles, parts)
        if not problems:
            out.append((key, number, title(key, number), got))
    return out


# --- sources -----------------------------------------------------------------------------

def source_blend(folder, set_key, number):
    return os.path.join(folder, compose(set_key, number) + ".blend")


def guess_source(clip_name, blend_paths):
    """A likely source .blend for an old clip: every set word and the number in its name
    (Heatleech_Female_Birth_1.blend for heatleech_birth_f_1); a VCO clip prefers a VCO file.
    None when nothing or more than one file fits equally."""
    p = parse(clip_name)
    if not p.set:
        return None
    want = set(p.set.split("_"))
    scored = []
    for path in blend_paths:
        toks = {t.lower() for t in _tokens(path)}
        if not want <= toks or str(p.number) not in toks:
            continue
        score = (("vco" in toks) == p.vco, -len(toks - want))
        scored.append((score, path))
    if not scored:
        return None
    scored.sort(key=lambda s: s[0], reverse=True)
    if len(scored) > 1 and scored[0][0] == scored[1][0]:
        return None
    return scored[0][1]


def sidecar_path(pack_path):
    """<pack>.sceneforge.json beside the pack: ffa.osf.json -> ffa.sceneforge.json."""
    folder, name = os.path.split(pack_path)
    stem = name[:-len(".osf.json")] if name.lower().endswith(".osf.json") else os.path.splitext(name)[0]
    return os.path.join(folder, stem + SIDECAR_SUFFIX)


def load_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def unreadable(path):
    """True for a file that is there, not empty, and not the JSON object it should be."""
    try:
        if os.path.getsize(path) == 0:
            return False
        with open(path, "r", encoding="utf-8") as f:
            return not isinstance(json.load(f), dict)
    except OSError:
        return False
    except ValueError:
        return True


def save_json(path, data):
    # 2.5.85 (review 24): a notes file that could not be read counted as empty and was written over.
    # It is kept beside the new one as <name>.bad.
    if unreadable(path):
        try:
            os.replace(path, path + ".bad")
        except OSError:
            pass
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, sort_keys=True)
        f.write("\n")
    os.replace(tmp, path)


def load_sidecar(pack_path):
    data = load_json(sidecar_path(pack_path))
    data.setdefault("names", {})
    data.setdefault("sources", {})
    return data


def record_sources(pack_path, refs, blend):
    """Note in the sidecar that these clips (as the pack lists them) come from blend."""
    data = load_sidecar(pack_path)
    for ref in refs:
        data["sources"][ref] = blend
    data["note"] = "Stellar Scene Forge: clip names and source .blend files. OSF does not read this file."
    save_json(sidecar_path(pack_path), data)
    return data


def source_of(sidecar, ref, folder=""):
    """(blend path, how): from the sidecar, else the set's source recorded in folder's
    sceneforge-sources.json, else by the rule in folder if that file exists, else ("", "")."""
    hit = sidecar.get("sources", {}).get(ref)
    if hit:
        return hit, "recorded"
    if folder:
        p = parse(ref)
        if p.set:
            own = set_source(folder, p.set, p.number)
            if own and os.path.isfile(own):
                return own, "recorded"
            path = source_blend(folder, p.set, p.number)
            if os.path.isfile(path):
                return path, "by name"
    return "", ""


def set_source(folder, key, number):
    """The file recorded as the set's source by Save/Export Set (the one-file way), '' if none."""
    name = os.path.basename(source_blend(folder, key, number))
    entry = load_json(os.path.join(folder, SOURCES_INDEX)).get(name, {})
    return entry.get("source", "") if isinstance(entry, dict) else ""


def note_source(folder, key, number, blend):
    """Record blend (his own working file) as the set's source in sceneforge-sources.json."""
    path = os.path.join(folder, SOURCES_INDEX)
    data = load_json(path)
    name = os.path.basename(source_blend(folder, key, number))
    old = data.get(name)
    entry = dict(old) if isinstance(old, dict) else {}
    entry["source"] = blend
    data[name] = entry
    save_json(path, data)


def previous_source(folder, key, number):
    """The file that was the set's source before (a recorded one, else the copy by the rule), '' if none."""
    own = set_source(folder, key, number)
    if own and os.path.isfile(own):
        return own
    path = source_blend(folder, key, number)
    return path if os.path.isfile(path) else ""


def copied_from(folder, blend):
    """The file a source .blend was saved from as a copy (sceneforge-sources.json in its folder)."""
    entry = load_json(os.path.join(folder, SOURCES_INDEX)).get(os.path.basename(blend), {})
    return entry.get("copied_from", "") if isinstance(entry, dict) else ""


def note_copy(folder, blend, from_file):
    path = os.path.join(folder, SOURCES_INDEX)
    data = load_json(path)
    data[os.path.basename(blend)] = {"copied_from": from_file}
    save_json(path, data)


def same_file(a, b):
    return bool(a and b) and os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def save_plan_this(open_file, source):
    """The one-file way (2.5.32): ('SAVE'|'SAVE_AS'|'REFUSE', reason). The open file is saved and
    is the set's source; a file never saved is saved as the rule's file (source) unless that
    file already exists."""
    if open_file:
        return "SAVE", "this file is saved and is the set's source (no copy)"
    if os.path.exists(source):
        return "REFUSE", (f"this file was never saved and {os.path.basename(source)} already exists; "
                          "save this file first (File > Save As, any name), then Save/Export Set")
    return "SAVE_AS", (f"this file was never saved; it is saved as {os.path.basename(source)} in the source "
                       "folder and stays open")


def save_plan(open_file, source, copied_from_file):
    """How to save the set's source: ('SAVE'|'SAVE_AS'|'COPY'|'REFUSE', reason).

    SAVE: the open file is the source. SAVE_AS: the open file was never saved; it becomes the
    source. COPY: another file is open; a copy is saved as the source, the open file is left
    as it is (allowed again later only from the same file). REFUSE: the source exists and was
    not made from the open file: it may hold other work."""
    if same_file(open_file, source):
        return "SAVE", "the open file is this set's source"
    if not open_file:
        return "SAVE_AS", "the open file was never saved; it is saved as the set's source and stays open"
    if os.path.exists(source) and not same_file(copied_from_file, open_file):
        return "REFUSE", (f"{os.path.basename(source)} already exists and was not saved from this file; "
                          "open it (Open Source) and Save/Export there, or pick another set number")
    return "COPY", f"a copy of this file is saved as {os.path.basename(source)}; the open file is not changed"
