"""Find one loop in a recorded PoseCapture take and say where to cut it. Pure Python, no bpy.

He records a take "just long enough for it to loop": a little over one cycle, sometimes two.
find_loop() looks for the cycle and picks a start frame s and an end frame e so that the pose
at e is the pose at s again, moving the same way. The trimmed action is frames s .. e-1 with
frame s's pose keyed again at e's time, so the last key flows into the first.

What "the pose" means here: the rotation of each main body bone relative to its parent
(MAIN_BONES; cloth, face, twist, helper and camera nodes are left out). Two frames differ by
the per-bone angle between them, in degrees. Root travel never enters the comparison, so the
same cycle is found whether the take is loaded in place or with travel.

How the cycle is found:
1. D[i][j] = RMS over main bones of the angle between frames i and j; W[i][j] = the worst bone.
2. For every lag L (at least MIN_CYCLE_S seconds and MIN_CYCLE_FRAMES frames), S(L) = mean of
   D[i][i+L]. A cycle of period P makes S dip at L = P (and again at 2P, 3P).
3. The period is the shortest lag whose dip is real: S(L) is at most DIP_RATIO of the highest
   S at any shorter lag (a take that only drifts never dips), it is a local minimum, and it is
   no more than HARMONIC_SHARE of the largest S above the deepest dip. When the period is not
   a whole number of frames, 2P can land closer to a frame than P does and dip deeper; P still
   wins.
4. Start and end: every pair (s, e) with e - s within a frame or two of the period is scored by
   D[s][e] plus the mismatch of the neighbours (D[s-1][e-1], D[s+1][e+1]), which is what makes
   "moving the same way" count: a pose passed going up does not match the same pose going down.
5. The join error is W[s][e]: the worst bone's angle between the pose at e and the pose at s
   that replaces it. Above the join limit, no loop is reported and nothing is trimmed.
"""
import math

try:
    from . import gamepose          # inside the add-on
except ImportError:
    import gamepose                 # tests, run from the repo folder

MAIN_BONES = (
    "C_hips", "C_Spine", "C_Spine1", "C_Spine2", "C_Chest", "C_Neck", "C_Neck1", "C_Head",
    "L_Clavicle", "R_Clavicle", "L_Biceps", "R_Biceps", "L_Forearm", "R_Forearm",
    "L_Wrist", "R_Wrist", "L_Thigh", "R_Thigh", "L_Calf", "R_Calf", "L_Foot", "R_Foot",
    "L_Toe", "R_Toe",
)
MIN_CYCLE_S = 0.4
MIN_CYCLE_FRAMES = 4
DIP_RATIO = 0.5
HARMONIC_SHARE = 0.15     # a shorter dip within this share of the largest S beats a deeper later one
END_SEARCH = 2            # frames either side of the period tried for the end
JOIN_LIMIT_DEG = 10.0     # default: worst bone at the join, above which no loop is reported
STILL_DEG = 0.25          # a take whose frames differ by less than this barely moves


class LoopResult:
    """What find_loop() or measure() decided. found False: reason says why; nothing to trim."""

    def __init__(self, found, reason="", start=0, end=0, seconds=0.0, join_deg=0.0,
                 join_rms_deg=0.0, period_frames=0, motion_deg=0.0):
        self.found = found
        self.reason = reason
        self.start = start
        self.end = end
        self.seconds = seconds
        self.join_deg = join_deg
        self.join_rms_deg = join_rms_deg
        self.period_frames = period_frames
        self.motion_deg = motion_deg

    def text(self):
        if not self.found:
            return f"no loop: {self.reason}"
        return (f"loop frames {self.start}-{self.end} ({self.seconds:.3f} s), "
                f"worst bone at the join {self.join_deg:.1f} deg")


# ---------------------------------------------------------------- per-frame pose features

def _quat(m):
    return gamepose.decompose(m)[1]


def _angle_deg(q1, q2):
    d = abs(sum(a * b for a, b in zip(q1, q2)))
    return math.degrees(2.0 * math.acos(min(1.0, d)))


def main_bone_indices(cap):
    """[(bone index, parent index)] of the main body bones this take has (names matched case-blind)."""
    want = {n.lower() for n in MAIN_BONES}
    out = []
    for i, b in enumerate(cap["bones"]):
        if b["name"].lower() in want and b.get("parent", -1) >= 0:
            out.append((i, b["parent"]))
    return out


def frame_features(cap):
    """Per recorded frame, the quaternion of each main bone relative to its parent."""
    pairs = main_bone_indices(cap)
    if not pairs:
        raise gamepose.CaptureError("the take has none of the main body bones to compare")
    feats = []
    for k in range(gamepose.frame_count(cap)):
        w = gamepose.worlds(cap, k)
        feats.append([_quat(gamepose.mul(gamepose.inverse(w[p]), w[i])) for i, p in pairs])
    return feats


def distances(feats):
    """(D, W): RMS and worst per-bone angle in degrees between every two frames."""
    n = len(feats)
    D = [[0.0] * n for _ in range(n)]
    W = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            angles = [_angle_deg(a, b) for a, b in zip(feats[i], feats[j])]
            rms = math.sqrt(sum(a * a for a in angles) / len(angles))
            D[i][j] = D[j][i] = rms
            W[i][j] = W[j][i] = max(angles)
    return D, W


# ---------------------------------------------------------------- the search

def _min_lag(times):
    n = len(times)
    if n < 2:
        return n
    step = (times[-1] - times[0]) / (n - 1) or 1.0
    return max(MIN_CYCLE_FRAMES, int(math.ceil(MIN_CYCLE_S / step)))


def lag_scores(D):
    n = len(D)
    return {L: sum(D[i][i + L] for i in range(n - L)) / (n - L) for L in range(1, n - 1)}


def find_period(D, times):
    """(period in frames, None) or (None, reason)."""
    n = len(D)
    lmin = _min_lag(times)
    if n < lmin + 2:
        return None, f"only {n} frames; a loop needs at least {lmin + 2}"
    S = lag_scores(D)
    lags = sorted(S)
    candidates = []
    for L in lags:
        if L < lmin:
            continue
        before = max(S[x] for x in lags if x < L)
        left = S.get(L - 1, float("inf"))
        right = S.get(L + 1, float("inf"))
        if S[L] <= DIP_RATIO * before and S[L] <= left and S[L] <= right:
            candidates.append(L)
    if not candidates:
        return None, "the pose never comes back round (no repeat found in the take)"
    deepest = min(S[L] for L in candidates)
    allowance = HARMONIC_SHARE * max(S.values())
    for L in candidates:
        if S[L] <= deepest + allowance:
            return L, None
    return candidates[0], None


def _join_cost(D, s, e):
    n = len(D)
    cost, parts = D[s][e], 1
    if s > 0 and e > 0:
        cost += D[s - 1][e - 1]
        parts += 1
    if s + 1 < n and e + 1 < n:
        cost += D[s + 1][e + 1]
        parts += 1
    return cost / parts + (0.0 if parts == 3 else 0.5)  # prefer joins with both neighbours known


def measure(D, W, times, start, end, motion=0.0, period=0):
    """The loop result for a given start and end (his override, or the search's pick)."""
    n = len(D)
    if not (0 <= start < end < n):
        return LoopResult(False, f"start {start} and end {end} must satisfy 0 <= start < end <= {n - 1}")
    return LoopResult(True, start=start, end=end, seconds=times[end] - times[start],
                      join_deg=W[start][end], join_rms_deg=D[start][end],
                      period_frames=period or end - start, motion_deg=motion)


def find_loop(cap, join_limit=JOIN_LIMIT_DEG, feats=None):
    """Search the take for one cycle. Returns a LoopResult."""
    times = gamepose.frame_times(cap)
    if feats is None:
        feats = frame_features(cap)
    D, W = distances(feats)
    n = len(D)
    pairs = [D[i][j] for i in range(n) for j in range(i + 1, n)]
    motion = sum(pairs) / len(pairs) if pairs else 0.0
    if motion < STILL_DEG:
        return LoopResult(False, f"the take barely moves (frames differ by {motion:.2f} deg on average)",
                          motion_deg=motion)
    period, why = find_period(D, times)
    if period is None:
        return LoopResult(False, why, motion_deg=motion)
    lmin = _min_lag(times)
    best = None
    for s in range(n):
        for e in range(s + max(lmin, period - END_SEARCH), min(n, s + period + END_SEARCH + 1)):
            c = _join_cost(D, s, e)
            if best is None or c < best[0]:
                best = (c, s, e)
    if best is None:
        return LoopResult(False, "the take is too short for its own cycle", motion_deg=motion)
    res = measure(D, W, times, best[1], best[2], motion, period)
    if res.join_deg > join_limit:
        return LoopResult(False, f"the best join still has a bone {res.join_deg:.1f} deg off "
                                 f"(limit {join_limit:.1f}); frames {res.start}-{res.end}",
                          start=res.start, end=res.end, seconds=res.seconds, join_deg=res.join_deg,
                          period_frames=period, motion_deg=motion)
    return res


def check_loop(cap, start, end, feats=None):
    """His start and end, measured the same way (no limit: he decides)."""
    times = gamepose.frame_times(cap)
    if feats is None:
        feats = frame_features(cap)
    D, W = distances(feats)
    return measure(D, W, times, start, end)


# ---------------------------------------------------------------- the cut and the travel

def trim_plan(cap, start, end):
    """[(recorded frame whose pose is keyed, recorded frame whose time and travel it takes)].

    Frames start .. end-1 as they are, then frame start's pose again at frame end's time.
    """
    return [(k, k) for k in range(start, end)] + [(start, end)]


def travel_per_cycle(cap, start, end):
    """(metres moved, degrees turned about up) by the actor root from start to end, in game units."""
    d = gamepose.mul(gamepose.inverse(gamepose.frame_root(cap, start)), gamepose.frame_root(cap, end))
    dist = math.sqrt(sum(d[i][3] ** 2 for i in range(3)))
    yaw = math.degrees(math.atan2(d[1][0], d[0][0]))
    return dist, yaw


def largest_move(cap):
    """(metres, bone): the furthest any main body bone gets from where it is in the first frame,
    with the actor kept in place. Tells a small idle from a take that did not load."""
    names = {n.lower() for n in MAIN_BONES}
    first = None
    best = (0.0, "")
    for k in range(gamepose.frame_count(cap)):
        t = gamepose.anchor(gamepose.capture_targets(cap, k), "Root", gamepose.identity())
        here = {n: gamepose.translation(m) for n, m in t.items() if n.lower() in names}
        if first is None:
            first = here
            continue
        for n, p in here.items():
            d = math.sqrt(sum((a - b) ** 2 for a, b in zip(p, first[n])))
            if d > best[0]:
                best = (d, n)
    return best
