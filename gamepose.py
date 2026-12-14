"""Game pose captures (PoseCapture.dll JSON) turned into pose-bone transforms. Pure Python, no bpy.

A capture holds, per game node, its local and world transform as the engine had them
(see FORMAT below). The toolkit's rig is built from the game skeleton, so a capture bone
maps to the rig bone of the same name.

How a capture lands on the rig:
1. world transforms are taken relative to the capture's top node (the actor's 3D root), so
   where the actor stood in the world drops out;
2. game_to_blender() turns one such matrix into the rig's frame. THIS IS THE ONE PLACE the
   game and Blender conventions meet: axis turn, unit scale and per-bone correction;
3. the result is anchored on the "Root" node (capture) / "Root" object (scene), so the pose
   follows the actor wherever it stands in Blender and at whatever size it is shown;
4. pose_basis() turns the wanted armature-space matrices into each pose bone's matrix_basis,
   top-down, so bones the capture lacks keep their rest relative to their parent.

Proven (headless Blender 3.6, tests/blender_gamepose.py): for the human template imported the
toolkit's way (glTF, bone_heuristic BLENDER), every bone's world matrix equals the game
skeleton's node world matrix in the NIF's own frame (Z up, metres). So AXIS and
BONE_CORRECTION are identity for the REST skeleton.
NOT proven until a real capture: that the running game's node transforms use the same frame,
row/column order and units as the NIF (UNIT_SCALE 'auto' measures units from bone lengths).
"""
import json
import math

FORMAT = "PoseCapture"
FORMAT_VERSIONS = (1, 2)  # 2: take frames carry "root" (travel) and node world relative to it

# --- the conventions; every one is used only inside game_to_blender() ---
# Turn from game space to the rig's space (identity: proven for the rest skeleton).
AXIS = [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]
# Per-bone correction between a game node's frame and the Blender bone's frame (identity: proven).
BONE_CORRECTION = [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]
# How a capture's 9 rotation numbers are laid out. The plugin's "convention" text says rows
# applied to column vectors, but the first real captures (PoseCapture 0.2.0, 12-14) are the
# TRANSPOSE of that: only with each 3x3 transposed does parent.world * local == world hold
# (391 of 391 nodes; 38 of 391 as stated). Read as stated, every bone turns the wrong way and
# the body twists into spirals. So the layout is decided per file from that consistency test
# (rotation_layout); this default is used only when a file cannot tell (no parent pairs).
ROTATION_TRANSPOSED = True
LAYOUT_TOLERANCE = 1e-3
# The toolkit's top "Root" object carries the glTF Z-up to Y-up turn (rigbuild.UP_TURN, -90
# degrees about X; templates the same). The actor's game frame is that object's world matrix
# with this turn taken back out (proven in tests/blender_gamepose.py).
ROOT_OBJECT_TURN = [[1.0, 0.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, -1.0, 0.0, 0.0], [0.0, 0.0, 0.0, 1.0]]


class CaptureError(Exception):
    pass


# ---------------------------------------------------------------- matrices (4x4 nested lists)

def identity():
    return [[1.0 if i == j else 0.0 for j in range(4)] for i in range(4)]


def mul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]


def inverse(m):
    """Inverse of an affine 4x4 (any invertible 3x3 part)."""
    a = [row[:3] for row in m[:3]]
    det = (a[0][0] * (a[1][1] * a[2][2] - a[1][2] * a[2][1])
           - a[0][1] * (a[1][0] * a[2][2] - a[1][2] * a[2][0])
           + a[0][2] * (a[1][0] * a[2][1] - a[1][1] * a[2][0]))
    if abs(det) < 1e-12:
        raise CaptureError("a transform has no inverse (zero scale?)")
    inv = [[0.0] * 3 for _ in range(3)]
    inv[0][0] = (a[1][1] * a[2][2] - a[1][2] * a[2][1]) / det
    inv[0][1] = (a[0][2] * a[2][1] - a[0][1] * a[2][2]) / det
    inv[0][2] = (a[0][1] * a[1][2] - a[0][2] * a[1][1]) / det
    inv[1][0] = (a[1][2] * a[2][0] - a[1][0] * a[2][2]) / det
    inv[1][1] = (a[0][0] * a[2][2] - a[0][2] * a[2][0]) / det
    inv[1][2] = (a[0][2] * a[1][0] - a[0][0] * a[1][2]) / det
    inv[2][0] = (a[1][0] * a[2][1] - a[1][1] * a[2][0]) / det
    inv[2][1] = (a[0][1] * a[2][0] - a[0][0] * a[2][1]) / det
    inv[2][2] = (a[0][0] * a[1][1] - a[0][1] * a[1][0]) / det
    t = [m[0][3], m[1][3], m[2][3]]
    out = [[inv[i][0], inv[i][1], inv[i][2], -sum(inv[i][k] * t[k] for k in range(3))] for i in range(3)]
    out.append([0.0, 0.0, 0.0, 1.0])
    return out


def translation(m):
    return [m[0][3], m[1][3], m[2][3]]


def xf_matrix(xf, transposed=None):
    """A capture transform ({"r":[9],"t":[3],"s":x} or flat [r0..r8,tx,ty,tz,s]) as a 4x4.

    transposed: read the 9 numbers as columns (None = ROTATION_TRANSPOSED)."""
    if isinstance(xf, dict):
        r, t, s = xf["r"], xf["t"], xf.get("s", 1.0)
    else:
        r, t, s = xf[:9], xf[9:12], xf[12]
    if any(v is None for v in list(r) + list(t)) or s is None:
        raise CaptureError("a transform holds an invalid number")
    if ROTATION_TRANSPOSED if transposed is None else transposed:
        r = [r[j * 3 + i] for i in range(3) for j in range(3)]
    return [
        [r[0] * s, r[1] * s, r[2] * s, t[0]],
        [r[3] * s, r[4] * s, r[5] * s, t[1]],
        [r[6] * s, r[7] * s, r[8] * s, t[2]],
        [0.0, 0.0, 0.0, 1.0],
    ]


def decompose(m):
    """(location [3], quaternion [w, x, y, z], scale [3]) of an affine 4x4."""
    cols = [[m[i][j] for i in range(3)] for j in range(3)]
    scale = [math.sqrt(sum(c * c for c in col)) or 1.0 for col in cols]
    det = (m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1])
           - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
           + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]))
    if det < 0:
        scale[0] = -scale[0]
    r = [[m[i][j] / scale[j] for j in range(3)] for i in range(3)]
    trace = r[0][0] + r[1][1] + r[2][2]
    if trace > 0:
        s = math.sqrt(trace + 1.0) * 2
        w, x, y, z = 0.25 * s, (r[2][1] - r[1][2]) / s, (r[0][2] - r[2][0]) / s, (r[1][0] - r[0][1]) / s
    elif r[0][0] > r[1][1] and r[0][0] > r[2][2]:
        s = math.sqrt(1.0 + r[0][0] - r[1][1] - r[2][2]) * 2
        w, x, y, z = (r[2][1] - r[1][2]) / s, 0.25 * s, (r[0][1] + r[1][0]) / s, (r[0][2] + r[2][0]) / s
    elif r[1][1] > r[2][2]:
        s = math.sqrt(1.0 + r[1][1] - r[0][0] - r[2][2]) * 2
        w, x, y, z = (r[0][2] - r[2][0]) / s, (r[0][1] + r[1][0]) / s, 0.25 * s, (r[1][2] + r[2][1]) / s
    else:
        s = math.sqrt(1.0 + r[2][2] - r[0][0] - r[1][1]) * 2
        w, x, y, z = (r[1][0] - r[0][1]) / s, (r[0][2] + r[2][0]) / s, (r[1][2] + r[2][1]) / s, 0.25 * s
    n = math.sqrt(w * w + x * x + y * y + z * z) or 1.0
    q = [w / n, x / n, y / n, z / n]
    if q[0] < 0:
        q = [-c for c in q]
    return translation(m), q, scale


# ---------------------------------------------------------------- the capture file

def load_capture(source):
    """Read and check a capture (path or already-parsed dict). Returns the dict."""
    if isinstance(source, dict):
        cap = source
    else:
        try:
            with open(source, "r", encoding="utf-8") as f:
                cap = json.load(f)
        except (OSError, ValueError) as e:
            raise CaptureError(f"could not read the capture: {e}")
    if cap.get("format") != FORMAT:
        raise CaptureError("not a PoseCapture file (no \"format\": \"PoseCapture\")")
    if cap.get("formatVersion") not in FORMAT_VERSIONS:
        raise CaptureError(f"capture format version {cap.get('formatVersion')} is not one this toolkit reads")
    bones = cap.get("bones")
    if not isinstance(bones, list) or not bones:
        raise CaptureError("the capture has no bones")
    for i, b in enumerate(bones):
        if "name" not in b or "world" not in b or "local" not in b:
            raise CaptureError(f"bone {i} lacks a name, local or world transform")
        p = b.get("parent", -1)
        if not isinstance(p, int) or p >= i or p < -1:
            raise CaptureError(f"bone {b['name']}: parent index {p} is not an earlier bone")
    for n, fr in enumerate(cap.get("frames") or []):
        if len(fr.get("world", [])) != len(bones):
            raise CaptureError(f"frame {n} has {len(fr.get('world', []))} transforms for {len(bones)} bones")
        if cap["formatVersion"] >= 2 and "root" not in fr:
            raise CaptureError(f"frame {n} has no root transform")
    return cap


def rotation_layout(cap):
    """(transposed, counts): which reading of the rotations makes the file agree with itself.

    For every node with a parent, parent.world * local must equal world. counts =
    {"as_stated": n, "transposed": n, "of": n}. The reading with more agreeing nodes wins;
    a tie (no evidence) keeps ROTATION_TRANSPOSED."""
    bones = cap["bones"]
    counts = {"as_stated": 0, "transposed": 0, "of": 0}
    for b in bones:
        p = b.get("parent", -1)
        if p < 0:
            continue
        counts["of"] += 1
        for key, tp in (("as_stated", False), ("transposed", True)):
            want = xf_matrix(b["world"], tp)
            got = mul(xf_matrix(bones[p]["world"], tp), xf_matrix(b["local"], tp))
            if max_error(want, got) < LAYOUT_TOLERANCE:
                counts[key] += 1
    if counts["transposed"] == counts["as_stated"]:
        return ROTATION_TRANSPOSED, counts
    return counts["transposed"] > counts["as_stated"], counts


def layout_of(cap):
    """The capture's rotation reading, worked out once and kept on the dict."""
    if "_transposed" not in cap:
        cap["_transposed"], cap["_layout_counts"] = rotation_layout(cap)
    return cap["_transposed"]


def layout_note(cap):
    tp = layout_of(cap)
    c = cap["_layout_counts"]
    return (f"rotations read {'transposed' if tp else 'as stated'}: "
            f"{c['transposed' if tp else 'as_stated']} of {c['of']} nodes agree with their parent")


def frame_count(cap):
    return len(cap.get("frames") or [])


def frame_times(cap):
    return [float(fr.get("t", 0.0)) for fr in (cap.get("frames") or [])]


def frame_rate(cap):
    """Frames per second the take was recorded at, as a whole number (median step; 0 if unknown)."""
    t = frame_times(cap)
    steps = sorted(b - a for a, b in zip(t, t[1:]) if b > a)
    if not steps:
        return 0
    return max(1, int(round(1.0 / steps[len(steps) // 2])))


def worlds(cap, frame=None):
    """Every bone's world 4x4 (the single pose, or one recorded frame)."""
    tp = layout_of(cap)
    if frame is None:
        return [xf_matrix(b["world"], tp) for b in cap["bones"]]
    return [xf_matrix(x, tp) for x in cap["frames"][frame]["world"]]


def frame_root(cap, frame):
    """The actor root's world 4x4 at a recorded frame (its travel through the world)."""
    fr = cap["frames"][frame]
    tp = layout_of(cap)
    if "root" in fr:
        return xf_matrix(fr["root"], tp)
    return xf_matrix(fr["world"][0], tp)  # version 1: node 0's absolute world


def relative_to_top(world_list):
    """World transforms re-expressed relative to the first (top) node: the actor's 3D root."""
    top_inv = inverse(world_list[0])
    return [mul(top_inv, w) for w in world_list]


# ---------------------------------------------------------------- the conversion

def game_to_blender(m_game, unit_scale=1.0):
    """THE conversion of one game transform (relative to the actor root) into the rig's frame.

    out = AXIS * (m_game with its translation times unit_scale) * BONE_CORRECTION.
    Every game/Blender convention lives here; change it here and nowhere else.
    """
    m = [row[:] for row in m_game]
    for i in range(3):
        m[i][3] *= unit_scale
    return mul(mul(AXIS, m), BONE_CORRECTION)


def actor_frame(root_object_world, has_turn=True):
    """The actor's game frame in Blender from its top Root object's world matrix."""
    if not has_turn:
        return root_object_world
    return mul(root_object_world, inverse(ROOT_OBJECT_TURN))


def game_motion_to_blender(d_game, unit_scale=1.0):
    """The actor root's movement between two frames (a game-space delta) in the rig's frame.

    Part of the same conversion as game_to_blender(): AXIS * d (translation times unit_scale) * AXIS^-1.
    """
    d = [row[:] for row in d_game]
    for i in range(3):
        d[i][3] *= unit_scale
    return mul(mul(AXIS, d), inverse(AXIS))


def take_frame_targets(cap, frame, unit_scale, travel, anchor_name, anchor_matrix, first=0, pose_frame=None):
    """Targets for one recorded frame, anchored like a single pose.

    travel False (in place): every frame is anchored on its own Root node, so the actor stays put.
    travel True: frame `first` is anchored, later frames move by the actor root's travel since it.
    pose_frame: take the body's pose from this frame instead (the travel still runs to `frame`);
    a trimmed loop's last key is its first pose carried on by one cycle's travel.
    """
    here = capture_targets(cap, frame if pose_frame is None else pose_frame, unit_scale)
    if not travel:
        return anchor(here, anchor_name, anchor_matrix)
    start = capture_targets(cap, first, unit_scale)
    base = anchor_matrix
    if anchor_name in start:
        base = mul(anchor_matrix, inverse(start[anchor_name]))
    moved = game_motion_to_blender(mul(inverse(frame_root(cap, first)), frame_root(cap, frame)), unit_scale)
    base = mul(base, moved)
    return {n: mul(base, m) for n, m in here.items()}


def detect_unit_scale(cap_rel, names, rest_heads, parent_of):
    """Rig units per game unit, measured as the median ratio of matched bone lengths.

    cap_rel: list of 4x4 (relative to top), names: capture names in the same order,
    rest_heads: {rig bone: [x, y, z] rest head in armature space}, parent_of: {bone: parent or None}.
    Returns (scale, pairs used). 1.0 when nothing can be measured.
    """
    where = {n: translation(m) for n, m in zip(names, cap_rel)}
    ratios = []
    for bone, parent in parent_of.items():
        if not parent or bone not in where or parent not in where:
            continue
        if bone not in rest_heads or parent not in rest_heads:
            continue
        rest = _dist(rest_heads[bone], rest_heads[parent])
        game = _dist(where[bone], where[parent])
        if rest > 0.01 and game > 1e-6:
            ratios.append(rest / game)
    if not ratios:
        return 1.0, 0
    ratios.sort()
    return ratios[len(ratios) // 2], len(ratios)


def _dist(a, b):
    return math.sqrt(sum((a[i] - b[i]) ** 2 for i in range(3)))


def match_names(capture_names, rig_names):
    """{rig bone: capture name}. Exact names first, then the same name ignoring case."""
    exact = set(capture_names)
    lower = {}
    for n in capture_names:
        lower.setdefault(n.lower(), n)
    out = {}
    for r in rig_names:
        if r in exact:
            out[r] = r
        elif r.lower() in lower:
            out[r] = lower[r.lower()]
    return out


def capture_targets(cap, frame=None, unit_scale=1.0):
    """{capture name: 4x4 in the rig's frame, relative to the actor root}."""
    names = [b["name"] for b in cap["bones"]]
    rel = relative_to_top(worlds(cap, frame))
    return {n: game_to_blender(m, unit_scale) for n, m in zip(names, rel)}


def anchor(targets, anchor_name, anchor_matrix):
    """Re-express targets so the capture's anchor node lands on anchor_matrix.

    anchor_matrix is where that node is in the frame the result should be in (for the
    toolkit: the Root object's world matrix, then into armature space). If the capture lacks
    the anchor node, the targets are placed under anchor_matrix as they are.
    """
    base = anchor_matrix
    if anchor_name in targets:
        base = mul(anchor_matrix, inverse(targets[anchor_name]))
    return {n: mul(base, m) for n, m in targets.items()}


def pose_basis(targets, rest_local, parent_of, order):
    """matrix_basis per pose bone so each bone's armature-space matrix equals its target.

    targets: {bone: wanted 4x4 armature-space matrix} (bones not listed stay at rest relative
    to their parent); rest_local: {bone: bone.matrix_local}; parent_of: {bone: parent or None};
    order: every bone, parents before children. Returns {bone: 4x4} for every bone in order.
    """
    posed = {}
    basis = {}
    for bone in order:
        parent = parent_of.get(bone)
        rest = rest_local[bone]
        if parent:
            rest_rel = mul(inverse(rest_local[parent]), rest)
            parent_posed = posed[parent]
        else:
            rest_rel = rest
            parent_posed = identity()
        if bone in targets:
            # posed = parent_posed * rest_rel * basis  =>  basis = (parent_posed * rest_rel)^-1 * target
            basis[bone] = mul(inverse(mul(parent_posed, rest_rel)), targets[bone])
            posed[bone] = targets[bone]
        else:
            basis[bone] = identity()
            posed[bone] = mul(parent_posed, rest_rel)
    return basis


def max_error(a, b):
    """Largest absolute difference between two 4x4s (tests and the import report)."""
    return max(abs(a[i][j] - b[i][j]) for i in range(4) for j in range(4))
