"""Move the starting spots nobody has looked at toward where he puts things (2.5.94). Plain Python, no Blender.

His saved placements (%LOCALAPPDATA%/StellarSceneForge/xeno_placements.json) are compared with the starting
spots they came from. For each skeleton family (the model folder: BipedA, QuadrupedC ...) the middle value of
his changes is taken: how far toward the tail, how far out of the body, how much tilt, what size. A family with
fewer than two of his placements gets the middle value over all of them. The Y mound's starting spot is set against the cover
and part's the way he sets it (beside it, turned round), not the way it sat on the Siren.

His own saves are never written to. A starting spot keeps its first guess as "guess_pair", so running this
again after he saves more starts from the guess, not from the last run.

Species listed in COPIES take another species' saved placements whole (same skeleton, his word 12-29).

  python tools/xeno_learn_starts.py [--dry]
"""
import json
import math
import os
import statistics
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(REPO))
SHIPPED = os.path.join(REPO, "xenoparts", "placements.json")
HIS = os.path.join(os.environ.get("LOCALAPPDATA", ""), "StellarSceneForge", "xeno_placements.json")
COPIES = {"Terrormorph Anomaly": "Terrormorph", "Terrormorph Plated": "Terrormorph"}
SKIP_LEARNING_FROM = ("Sirens",)      # the Siren's are the proven ones the pieces were shaped on, not a change to a guess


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


def family_of(rec):
    note = rec.get("readable", {}).get("note", "")
    mark = "xeno_batch_place.py from "
    return note.split(mark)[1].split("/")[0] if mark in note else ""


def middle(rows):
    return tuple(statistics.median(r[i] for r in rows) for i in range(4))


MIN_SAMPLES = 2      # one placement is one creature's shape, not its family's habit


def pick(table, fam, everyone):
    """A family's own middle values when he has placed two or more of it; otherwise everyone's, with the
    family's size if he gave one in a sane range."""
    rows = table.get(fam, [])
    if len(rows) >= MIN_SAMPLES:
        return middle(rows)
    size = middle(rows)[3] if rows else 1.0
    return everyone[:3] + (size if 0.5 <= size <= 2.0 else 1.0,)


def main():
    dry = "--dry" in sys.argv
    with open(SHIPPED, encoding="utf-8") as fh:
        doc = json.load(fh)
    placed = doc["placements"]
    his = {}
    if os.path.exists(HIS):
        with open(HIS, encoding="utf-8") as fh:
            his = json.load(fh)["placements"]
    family = {rec["species"]: family_of(rec) for key, rec in placed.items() if key.endswith("|housing")}
    for key, rec in placed.items():       # the first guess is kept beside every starting spot
        if rec.get("proposed") and "guess_pair" not in rec and key.endswith("|housing"):
            rec["guess_pair"] = list(rec["pair"])

    housing, opening = {}, {}
    for key, rec in his.items():
        species = rec["species"]
        if species in SKIP_LEARNING_FROM:
            continue
        start = placed.get(species + "|housing")
        if rec["group"] == "housing" and start is not None and start.get("guess_pair") and start["bone"] == rec["bone"]:
            d = mul(inv(mat(start["guess_pair"])), mat(rec["pair"]))
            housing.setdefault(family.get(species, ""), []).append((d[1][3], d[2][3], tilt_of(d), size_of(d)))
        mine = his.get(species + "|housing")
        if rec["group"] == "opening" and mine is not None and mine["bone"] == rec["bone"]:
            d = mul(inv(mat(mine["pair"])), mat(rec["pair"]))
            flipped = [[-d[r][0], -d[r][1], d[r][2], d[r][3]] for r in range(3)] + [d[3]]     # take the half turn out
            opening.setdefault(family.get(species, ""), []).append((d[1][3], d[2][3], tilt_of(flipped), size_of(d)))
    if not housing:
        print("nothing saved to learn from")
        return
    all_h = middle([r for rows in housing.values() for r in rows])
    all_y = middle([r for rows in opening.values() for r in rows]) if opening else (-0.07, -0.015, 5.0, 1.0)
    all_h = all_h[:3] + (1.0,)      # size is a thing of the family, not of all creatures
    all_y = all_y[:3] + (1.0,)
    print("learned from %d cover and part placements and %d Y mound placements" % (
        sum(map(len, housing.values())), sum(map(len, opening.values()))))
    print("  all families: cover and part  toward the head %+.3f m, out of the body %+.3f m, tilt %+.1f deg" % all_h[:3])
    print("  all families: Y mound against the cover  %+.3f m, %+.3f m, tilt %+.1f deg" % all_y[:3])
    for fam in sorted(housing):
        print("  %-12s (%d): %+.3f m, %+.3f m, tilt %+.1f deg, size x%.2f" % ((fam, len(housing[fam])) + middle(housing[fam])))

    moved = copied = 0
    for key, rec in placed.items():
        if not key.endswith("|housing") or not rec.get("proposed"):
            continue
        species = rec["species"]
        if species + "|housing" in his or species in COPIES:
            continue
        fam = family.get(species, "")
        h, y = pick(housing, fam, all_h), pick(opening, fam, all_y)
        new = mul(mat(rec["guess_pair"]), change(*h))
        rec["pair"] = flat(new)
        rec["learned"] = {"from": fam if len(housing.get(fam, [])) >= MIN_SAMPLES else "all families", "toward_head_m": round(h[0], 4),
                          "out_of_body_m": round(h[1], 4), "tilt_deg": round(h[2], 2), "size_times": round(h[3], 3)}
        other = placed.get(species + "|opening")
        if other is not None and other.get("proposed") and species + "|opening" not in his:
            other["pair"] = flat(mul(new, change(*y, turned=True)))
            other["bone"] = rec["bone"]
            other["readable"] = {"note": "starting spot for the Y mound: beside the species' cover and part, turned round, the way he places it; nobody has looked at it"}
        moved += 1
    for species, source in COPIES.items():
        for group in ("housing", "opening"):
            src = his.get(source + "|" + group)
            key = species + "|" + group
            if src is None or key in his or key not in placed or not placed[key].get("proposed"):
                continue
            guess = placed[key].get("guess_pair")
            rec = json.loads(json.dumps(src))
            rec.update(species=species, proposed=True, fit_file="")
            rec["readable"] = {"note": "starting spot copied from his saved %s placement (same skeleton); nobody has looked at it on this one" % source,
                               "pair_in_hip_bone": src.get("readable", {}).get("pair_in_hip_bone")}
            if guess:
                rec["guess_pair"] = guess
            placed[key] = rec
            copied += 1
    print("%d species' starting spots moved, %d placements copied" % (moved, copied))
    if dry:
        return
    with open(SHIPPED, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(doc, indent=1) + "\n")


main()
