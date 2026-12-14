"""Synthetic recorded takes built from a real PoseCapture pose, for testing Trim to one loop.

No real take exists yet (PoseCapture 0.2.0 recording was too slow in game). These takes start
from the real standing capture (tests/data/real_standing_idle_f.json) and move its main bones:
- loop_take(): a breathing sway of a known period (spine, neck, head, arms, legs; each bone a
  sine of its own phase), plus per-frame noise, with recorded times jittered like a real
  sampler's. The true cycle is known, so the finder's period and join error can be checked.
- drift_take(): the same body turning steadily (head, arm and spine move one way only), plus
  noise. It never comes back round, so the finder must say "no loop".
Frames are written the way the real file is laid out (its rotation layout, format version 2:
"root" = the actor root's world, "world" = each node relative to it).

  python tools/make_loop_take.py <out.json> [period_s cycles fps]
"""
import copy
import json
import math
import os
import random
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)
import gamepose  # noqa: E402

REAL = os.path.join(REPO, "tests", "data", "real_standing_idle_f.json")

# bone: (degrees of sway, axis in the bone's own frame, phase in radians)
SWAY = {
    "C_hips": (2.0, (0.0, 0.0, 1.0), 0.0),
    "C_Spine": (3.0, (1.0, 0.0, 0.0), 0.3),
    "C_Spine1": (4.0, (1.0, 0.0, 0.0), 0.6),
    "C_Spine2": (3.0, (0.0, 1.0, 0.0), 0.9),
    "C_Neck": (3.0, (1.0, 0.0, 0.0), 1.2),
    "C_Head": (5.0, (0.0, 0.0, 1.0), 1.5),
    "L_Clavicle": (3.0, (0.0, 0.0, 1.0), 0.4),
    "R_Clavicle": (3.0, (0.0, 0.0, 1.0), 0.4),
    "L_Biceps": (8.0, (0.0, 1.0, 0.0), 1.0),
    "R_Biceps": (8.0, (0.0, 1.0, 0.0), 2.0),
    "L_Forearm": (6.0, (0.0, 0.0, 1.0), 1.4),
    "R_Forearm": (6.0, (0.0, 0.0, 1.0), 2.4),
    "L_Thigh": (3.0, (1.0, 0.0, 0.0), 0.2),
    "R_Thigh": (3.0, (1.0, 0.0, 0.0), 3.3),
    "L_Calf": (4.0, (0.0, 0.0, 1.0), 0.5),
    "R_Calf": (4.0, (0.0, 0.0, 1.0), 3.6),
}
# bone: (degrees turned over the whole take, axis)
DRIFT = {
    "C_Head": (30.0, (0.0, 0.0, 1.0)),
    "C_Spine1": (12.0, (1.0, 0.0, 0.0)),
    "L_Biceps": (35.0, (0.0, 1.0, 0.0)),
    "R_Forearm": (25.0, (0.0, 0.0, 1.0)),
}


def axis_rot(axis, deg):
    x, y, z = axis
    n = math.sqrt(x * x + y * y + z * z)
    x, y, z = x / n, y / n, z / n
    a = math.radians(deg)
    c, s, t = math.cos(a), math.sin(a), 1 - math.cos(a)
    return [[t * x * x + c, t * x * y - s * z, t * x * z + s * y, 0.0],
            [t * x * y + s * z, t * y * y + c, t * y * z - s * x, 0.0],
            [t * x * z - s * y, t * y * z + s * x, t * z * z + c, 0.0],
            [0.0, 0.0, 0.0, 1.0]]


def _flat(m, transposed):
    """A 4x4 back to the file's [r0..r8, tx, ty, tz, s] in the file's own rotation layout."""
    if transposed:
        r = [m[j][i] for i in range(3) for j in range(3)]
    else:
        r = [m[i][j] for i in range(3) for j in range(3)]
    return [round(v, 7) for v in r] + [round(m[0][3], 7), round(m[1][3], 7), round(m[2][3], 7), 1.0]


def _take(base, name, frames, fps, turn_of, seed, noise_deg, jitter, travel):
    rnd = random.Random(seed)
    cap = copy.deepcopy(base)
    for k in ("_transposed", "_layout_counts", "check"):
        cap.pop(k, None)
    tp = gamepose.layout_of(copy.deepcopy(base))
    bones = cap["bones"]
    by_name = {b["name"].lower(): i for i, b in enumerate(bones)}
    locals_ = [gamepose.xf_matrix(b["local"], tp) for b in bones]
    root0 = gamepose.xf_matrix(bones[0]["world"], tp)
    moving = [by_name[n.lower()] for n in sorted(set(SWAY) | set(DRIFT)) if n.lower() in by_name]
    out = []
    for k in range(frames):
        t_true = k / fps
        t_rec = 0.0 if k == 0 else t_true + rnd.uniform(-jitter, jitter) / fps
        local = list(locals_)
        for i in moving:
            turn = turn_of(bones[i]["name"], t_true)
            if noise_deg:
                turn = gamepose.mul(turn, axis_rot((rnd.gauss(0, 1), rnd.gauss(0, 1), rnd.gauss(0, 1)),
                                                   rnd.gauss(0.0, noise_deg)))
            local[i] = gamepose.mul(locals_[i], turn)
        root = gamepose.mul(root0, [[1, 0, 0, 0], [0, 1, 0, travel * t_true], [0, 0, 1, 0], [0, 0, 0, 1]])
        w = []
        for i, b in enumerate(bones):
            p = b.get("parent", -1)
            w.append(root if p < 0 else gamepose.mul(w[p], local[i]))
        inv_root = gamepose.inverse(root)
        out.append({"t": round(t_rec, 6), "root": _flat(root, tp),
                    "world": [_flat(gamepose.mul(inv_root, m), tp) for m in w]})
    cap.update({"name": name, "kind": "take", "frameCount": frames, "frameTime": 1.0 / fps,
                "stopReason": "synthetic", "frames": out})
    return cap


def loop_take(period_s=1.9, cycles=2.3, fps=15.0, noise_deg=0.15, seed=7, jitter=0.15,
              travel=0.0, base=None, still=False):
    """A sway of period_s seconds, cycles long. travel: metres per second the root walks (+Y).
    still: no sway at all (only the noise)."""
    base = base or gamepose.load_capture(REAL)
    frames = int(round(cycles * period_s * fps)) + 1

    def turn_of(name, t):
        sway = SWAY.get(name)
        if not sway or still:
            return gamepose.identity()
        deg, axis, phase = sway
        return axis_rot(axis, deg * math.sin(2 * math.pi * t / period_s + phase))

    return _take(base, "synthetic_loop", frames, fps, turn_of, seed, noise_deg, jitter, travel)


def drift_take(seconds=4.4, fps=15.0, noise_deg=0.15, seed=11, jitter=0.15, base=None):
    """The body turning one way for the whole take: there is no cycle in it."""
    base = base or gamepose.load_capture(REAL)
    frames = int(round(seconds * fps)) + 1

    def turn_of(name, t):
        d = DRIFT.get(name)
        if not d:
            return gamepose.identity()
        return axis_rot(d[1], d[0] * t / seconds)

    return _take(base, "synthetic_drift", frames, fps, turn_of, seed, noise_deg, jitter, 0.0)


def main():
    out = sys.argv[1]
    args = [float(a) for a in sys.argv[2:5]]
    cap = loop_take(*args) if args else loop_take()
    with open(out, "w", encoding="utf-8") as f:
        json.dump(cap, f)
    print("wrote", out, cap["frameCount"], "frames")


if __name__ == "__main__":
    main()
