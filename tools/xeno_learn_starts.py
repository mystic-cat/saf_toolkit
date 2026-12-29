"""Suggest both placements for every creature he has not placed, from the ones he has (2.5.97). Plain Python.

His saved placements (%LOCALAPPDATA%/StellarSceneForge/xeno_placements.json) are compared with the first guess
each started from (under the anchor bone, on the underside). Per skeleton family (the model folder: BipedA,
QuadrupedA ...) the middle value of his changes is taken:
  - the cover and part: how far toward the tail, how far out of the body, how much tilt, what size against the guess;
  - the Y mound: where it sits against the cover and part, its tilt, and its size against the cover's.
A family with fewer than two of his placements uses the middle value over all of them.
Which cover and part a creature is given follows his own mix: the pairs he chose in that family, dealt out
in turn by the creature's name (so a run gives the same answer each time); a family he has not touched is
dealt from all his pairs. Fit Edge to Body is set the way he mostly leaves it for that kind of cover.

Each suggestion is marked "proposed": the panel offers it as "Load Suggested", and Approve or Save turns it
into his own. His own saves are never written to. Every suggestion keeps the first guess as "guess_pair", so
running this again after he saves more starts from the guess, not from the last run.

  python tools/xeno_learn_starts.py [--dry]
"""
import collections
import json
import math
import os
import statistics
import sys
import zlib

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHIPPED = os.path.join(REPO, "xenoparts", "placements.json")
TEMPLATES = os.path.join(REPO, "templates")
HIS = os.path.join(os.environ.get("LOCALAPPDATA", ""), "StellarSceneForge", "xeno_placements.json")
SKIP_LEARNING_FROM = ("Sirens",)      # the Siren's are the proven ones the pieces were shaped on, not a change to a guess
ALIASES = {"Maggot": "Xenogrub"}      # as utils.SPECIES_ALIASES
SHARED_NAMES = ("Blob", "Glider")     # as xenoparts.SHARED_NAMES
MIN_SAMPLES = 2      # one placement is one creature's shape, not its family's habit
IDENTITY = [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0]


def mat(values):
    return [list(values[r * 4:r * 4 + 4]) for r in range(4)]


def flat(m):
    return [round(float(v), 6) for row in m for v in row]


def mul(a, b):
    return [[sum(a[r][k] * b[k][c] for k in range(4)) for c in range(4)] for r in range(4)]


def inv(m):
    """Inverse of a move, turn and one size."""
    s2 = sum(m[r][0] ** 2 for r in range(3))
    out = [[m[c][r] / s2 for c in range(3)] + [0.0] for r in range(3)] + [[0.0, 0.0, 0.0, 1.0]]
    for r in range(3):
        out[r][3] = -sum(out[r][c] * m[c][3] for c in range(3))
    return out


def size_of(m):
    return math.sqrt(sum(m[r][0] ** 2 for r in range(3)))


def tilt_of(m):
    """Turn about the pair's own side axis, degrees."""
    s = size_of(m)
    return math.degrees(math.atan2(m[2][1] / s, m[2][2] / s))


def change(y, z, tilt, size, turned=False):
    """A change in a pair's own frame: toward the head (y), out of the body (z), tilt about the side axis, size."""
    t = math.radians(tilt)
    c, s = math.cos(t), math.sin(t)
    flip = -1.0 if turned else 1.0      # turned round: half a turn about the pair's out axis
    rot = [[flip, 0.0, 0.0], [0.0, flip * c, -s], [0.0, flip * s, c]]
    return [[rot[r][c2] * size for c2 in range(3)] + [(0.0, y, z)[r]] for r in range(3)] + [[0.0, 0.0, 0.0, 1.0]]


def families():
    """{species name as the placements keep it: family} from the add-on's model folders."""
    out = {}
    for family in sorted(os.listdir(TEMPLATES)):
        if family == "Human" or not os.path.isdir(os.path.join(TEMPLATES, family)):
            continue
        for _dp, _dirs, files in os.walk(os.path.join(TEMPLATES, family)):
            for f in files:
                if not f.lower().endswith((".gltf", ".glb")):
                    continue
                stem = os.path.splitext(f)[0]
                name = ("Terrormorph" if stem == "Base" else "Terrormorph " + stem) if family == "Terrormorph" else ALIASES.get(stem, stem)
                out[f"{name} ({family})" if name in SHARED_NAMES else name] = family
    return out


def middle(rows):
    return tuple(statistics.median(r[i] for r in rows) for i in range(len(rows[0])))


def pick(table, fam, everyone):
    """A family's own middle values when he has placed two or more of it; otherwise everyone's."""
    rows = table.get(fam, [])
    return (middle(rows), fam) if len(rows) >= MIN_SAMPLES else (everyone, "all families")


def deal(options, name):
    """One of the options, the same one every run for the same name."""
    return options[zlib.crc32(name.encode("utf-8")) % len(options)]


def main():
    dry = "--dry" in sys.argv
    with open(SHIPPED, encoding="utf-8") as fh:
        doc = json.load(fh)
    placed = doc["placements"]
    his = {}
    if os.path.exists(HIS):
        with open(HIS, encoding="utf-8") as fh:
            his = json.load(fh)["placements"]
    family = families()
    for key, rec in placed.items():       # the first guess is kept beside every starting spot
        if rec.get("proposed") and "guess_pair" not in rec and key.endswith("|housing"):
            rec["guess_pair"] = list(rec["pair"])

    housing, opening, pairs, fits = {}, {}, {}, {"housing": {}, "opening": []}
    for key, rec in his.items():
        species = rec["species"]
        fam = family.get(species, "")
        if rec["group"] == "housing":
            pairs.setdefault(fam, []).append((rec["cover"], rec["part"]))
            fits["housing"].setdefault(rec["cover"], []).append(bool(rec.get("fit_edge")))
        else:
            fits["opening"].append(bool(rec.get("fit_edge")))
        if species in SKIP_LEARNING_FROM:
            continue
        start = placed.get(species + "|housing")
        if rec["group"] == "housing" and start is not None and start.get("guess_pair") and start.get("guess_bone", start["bone"]) == rec["bone"]:
            d = mul(inv(mat(start["guess_pair"])), mat(rec["pair"]))
            housing.setdefault(fam, []).append((d[1][3], d[2][3], tilt_of(d), size_of(d)))
        mine = his.get(species + "|housing")
        if rec["group"] == "opening" and mine is not None and mine["bone"] == rec["bone"]:
            d = mul(inv(mat(mine["pair"])), mat(rec["pair"]))
            flipped = [[-d[r][0], -d[r][1], d[r][2], d[r][3]] for r in range(3)] + [d[3]]     # take the half turn out
            opening.setdefault(fam, []).append((d[1][3], d[2][3], tilt_of(flipped), size_of(d)))
    if not housing:
        print("nothing saved to learn from")
        return
    all_h = middle([r for rows in housing.values() for r in rows])
    all_y = middle([r for rows in opening.values() for r in rows]) if opening else (-0.07, -0.015, 5.0, 1.0)
    all_pairs = [p for rows in pairs.values() for p in rows]
    fit_cover = {cover: sum(v) * 2 >= len(v) for cover, v in fits["housing"].items()}
    fit_y = sum(fits["opening"]) * 2 >= len(fits["opening"]) if fits["opening"] else True
    print("learned from %d cover and part placements and %d Y mound placements" % (
        sum(map(len, housing.values())), sum(map(len, opening.values()))))
    line = "  %-13s %-3s cover: toward the head %+.3f m, out %+.3f m, tilt %+5.1f deg, size x%.2f"
    print(line % (("all families", len(all_pairs)) + all_h))
    print("  %-13s %-3s Y against the cover: %+.3f m, %+.3f m, tilt %+5.1f deg, size x%.2f" % (("all families", "") + all_y))
    for fam in sorted(housing):
        print(line % ((fam, len(housing[fam])) + middle(housing[fam])) + ("" if len(housing[fam]) >= MIN_SAMPLES else "   (one only: not used alone)"))
    print("  he chose:", dict(collections.Counter("%s+%s" % p for p in all_pairs).most_common()))
    print("  fit on by cover:", fit_cover, "Y mound:", fit_y)

    made = 0
    counts = collections.Counter()
    for key in sorted(k for k in placed if k.endswith("|housing")):
        rec = placed[key]
        species = rec["species"]
        if not rec.get("proposed") or not rec.get("guess_pair"):
            continue
        fam = family.get(species, "")
        h, h_from = pick(housing, fam, all_h)
        y, y_from = pick(opening, fam, all_y)
        mine = his.get(species + "|housing")
        if "guess_bone" in rec:       # the check moved it to a better bone: the guess is in the first one
            rec["bone"] = rec.pop("guess_bone")
        rec.pop("checked", None)
        if mine is None:
            cover, part = deal(sorted(set(pairs.get(fam) or all_pairs)), species)
            new = mul(mat(rec["guess_pair"]), change(*h))
            rec.update(pair=flat(new), cover=cover, part=part, fit_edge=fit_cover.get(cover, True),
                       cover_local=list(IDENTITY), part_local=list(IDENTITY), suggested=True)
            rec["learned"] = {"from": h_from, "toward_head_m": round(h[0], 4), "out_of_body_m": round(h[1], 4),
                              "tilt_deg": round(h[2], 2), "size_times": round(h[3], 3),
                              "cover_and_part_from": fam if pairs.get(fam) else "all families"}
            rec["readable"] = {"note": "suggested from his placements (%s); waiting for him to approve or change" % h_from}
            counts[cover + "+" + part] += 1
            made += 1
            base, bone = new, rec["bone"]
        else:
            base, bone = mat(mine["pair"]), mine["bone"]
        other = placed.get(species + "|opening")
        if species + "|opening" not in his:
            if other is None:
                other = placed[species + "|opening"] = {"species": species, "group": "opening", "proposed": True}
            other.pop("guess_bone", None)
            other.pop("checked", None)
            other.update(species=species, group="opening", cover="B5", part="NONE", bone=bone, proposed=True, suggested=True,
                         pair=flat(mul(base, change(*y, turned=True))), cover_local=list(IDENTITY), part_local=list(IDENTITY),
                         fit_edge=fit_y, fit_file="", tint=other.get("tint", "default"), sources=other.get("sources", {}),
                         saved=other.get("saved", ""))
            other["readable"] = {"note": "suggested Y mound: beside the cover and part, turned round, the way he places it (%s); waiting for him to approve or change" % y_from}
    print("%d creatures given a suggested cover with part and a suggested Y mound" % made)
    print("  suggested mix:", dict(counts.most_common()))
    if dry:
        return
    with open(SHIPPED, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(doc, indent=1) + "\n")


main()
