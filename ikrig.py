"""IK Legs and Arms: pulling controls for a human game rig (VCO or SFF Body).

The game skeleton has no connected bones and its bone tails do not point down the limb
(R_Thigh is 3.4 cm long and points sideways). Blender's IK (Auto IK too) treats a chain
as bones laid head to tail, so on these bones it puts the foot on the calf's sideways
tail. The controls therefore bend a hidden helper chain instead: per limb two connected
bones, hip to knee to ankle (shoulder to elbow to wrist), with an IK constraint aimed at
a target bone at the ankle (wrist) and a pole bone in front of the knee (behind the
elbow). Each game bone copies the pose of a hidden bone that sits on it at rest and rides
on the helper chain, so the game bones keep their own shape; the foot (hand) sits on the
chain's end and copies the target's turn.

Every control bone's name starts with CONTROL_PREFIX and none of them deforms. They live
only in the .blend: Export OSF Clip bakes the pose the viewport shows into plain keys on a
copy of the action, mutes the constraints, and drops the control bones from the written
clip (clipfix.drop_nodes).
"""
import math
import re

import bpy
from mathutils import Matrix, Vector

CONTROL_PREFIX = "SSF_IK_"
CONSTRAINT = "SSF IK"
CONSTRAINT_TURN = "SSF IK turn"
# On a knee or elbow handle: it follows its foot or hand handle's moves, not its turns, so
# turning a hand or foot handle turns only the hand or foot (2.5.22; in 2.5.21 the knee and
# elbow handles were children of the foot and hand handles and swung round them).
CONSTRAINT_FOLLOW = "SSF IK follow"
# On a forearm twist bone: it takes its share of the hand's twist about the forearm (2.5.24).
CONSTRAINT_TWIST = "SSF IK twist"
# On a body curve's end bone: its scale from its rider (driven), 2.5.31.
CONSTRAINT_SCALE = "SSF IK scale"
# On COM (2.5.36): it follows the Body handle (Child Of), so G and R on Body move and turn the
# whole actor. Not muted with the IK's copies (the plain pose is the pose with Body applied);
# muted for the export bake and taken off by Remove, which bake the move into COM's own keys.
CONSTRAINT_BODY = "SSF IK body"
CONSTRAINT_NAMES = (CONSTRAINT, CONSTRAINT_TURN, CONSTRAINT_FOLLOW, CONSTRAINT_TWIST, CONSTRAINT_SCALE,
                    CONSTRAINT_BODY)
# The whole-body handle of a legged rig: the same bone name as the body curve's Body.
BODY = CONTROL_PREFIX + "Body"
BODY_MARK = "ssf_limb_body"   # on the legged rig's Body bone: it is not a body curve
# The share of the hand's twist (about the forearm's long axis) each forearm twist bone takes,
# elbow to wrist. Measured from the game's own PoseCapture poses on the VCO rig: the game turns
# Wrist_Twist, Wrist_Twist1 and Wrist_Twist2 by about 0.28, 0.46 and 0.84 of the hand's twist
# (3 captures, 31 frames, both arms). Another count of twist bones gets its place along the arm.
TWIST_SHARES = (0.28, 0.46, 0.84)
# The thigh twist bones (2.5.40), hip to knee: the game turns L_/R_Thigh_Twist and _Twist1 back by
# 0.90 and 0.50 of the thigh's own turn about its long axis (the X angle of the thigh's local
# turn read as Euler XYZ). Measured on his five PoseCapture files (141 frames, both legs): within
# 0.02 deg on every frame. Without it the hip end of the thigh turned with the whole thigh, so a
# cross-legged sit wrung the skin at the hip.
THIGH_TWIST_SHARES = (-0.90, -0.50)
# The upper arm's twist bones (2.5.66), shoulder to elbow: they turn back as the arm turns about its
# length, and carry the deltoid, so most of the shoulder's skin hangs on them. The game turns them by
# exactly -0.80 and -0.50 of the arm's Euler XYZ X angle (his captures, 144 arm poses). That angle jumps
# by up to 150 deg when the arm goes up or across the chest, which the captures never do, so here
# they take shares of the arm's true twist (swing and twist), which has no jump: within 2.4 deg of
# the game on all 144. Without it a forward reach caved the shoulder in.
ARM_TWIST_SHARES = (-0.73, -0.46)
GROUP = "Scene Forge IK"

# side, tip (sits on the chain's end), the two bones the IK bends, the bend default
# (+1 knee forward, -1 elbow back), plain names for messages and control names.
LIMBS = (
    ("L", "L_Foot", ("L_Thigh", "L_Calf"), +1, "left leg", "Foot", "Knee"),
    ("R", "R_Foot", ("R_Thigh", "R_Calf"), +1, "right leg", "Foot", "Knee"),
    ("L", "L_Wrist", ("L_Biceps", "L_Forearm"), -1, "left arm", "Hand", "Elbow"),
    ("R", "R_Wrist", ("R_Biceps", "R_Forearm"), -1, "right arm", "Hand", "Elbow"),
)
HIPS = "COM"
# Creatures with legs (2.5.32). The same handles as on VCO: a foot (hand) handle at the end
# of each leg and a knee (elbow) handle; every handle stays where it is when the body moves
# (all four or six feet stay planted). A bend of 0 takes the bend side from the rig's rest
# shape. A leg may bend three bones (the Terrormorph's spider legs): the helper chain then
# has three bones and the knee handle sits on the middle joint.
TERRORMORPH = (
    ("L", "L_Foot", ("L_Thigh", "L_Calf"), 0, "left hind leg", "Foot", "Knee"),
    ("R", "R_Foot", ("R_Thigh", "R_Calf"), 0, "right hind leg", "Foot", "Knee"),
    ("L", "L_Wrist", ("L_Bicep", "L_Elbow"), 0, "left arm", "Hand", "Elbow"),
    ("R", "R_Wrist", ("R_Bicep", "R_Elbow"), 0, "right arm", "Hand", "Elbow"),
    ("L", "L_SpiderToeBase", ("L_SpiderLegFont", "L_SpiderLeg2", "L_SpiderLeg3"), 0, "left spider leg",
     "SpiderFoot", "SpiderKnee"),
    ("R", "R_SpiderToeBase", ("R_SpiderLegFont", "R_SpiderLeg2", "R_SpiderLeg3"), 0, "right spider leg",
     "SpiderFoot", "SpiderKnee"),
)
# Quadruped A (every model) and Quadruped C use the same leg bones.
QUADRUPED = (
    ("L", "L_Ankle", ("L_Thigh", "L_Calf"), 0, "left front leg", "FrontFoot", "FrontKnee"),
    ("R", "R_Ankle", ("R_Thigh", "R_Calf"), 0, "right front leg", "FrontFoot", "FrontKnee"),
    ("L", "L_BackAnkle", ("L_BackFemur", "L_BackTibia"), 0, "left back leg", "BackFoot", "BackKnee"),
    ("R", "R_BackAnkle", ("R_BackFemur", "R_BackTibia"), 0, "right back leg", "BackFoot", "BackKnee"),
)
# Every other creature with legs (2.5.77). A limb whose end bone is also its last bending bone has no
# foot bone: the game's last leg bone runs from the last joint to the ground, so its handle sits on
# the real foot tip, measured from the skin (foot_tip). A leg of one bone only turns towards its handle.
def _pair(words, *limb):
    """One limb on both sides: end bone, bending bones, plain name, handle word, bend handle word."""
    tip, bones, plain, end, bend = limb
    return tuple((s, f"{s}_{tip}", tuple(f"{s}_{b}" for b in bones), 0, plain.format(words[s]), end, bend)
                 for s in ("L", "R"))


_LR = {"L": "left", "R": "right"}
BIPED = _pair(_LR, "Ankle", ("Thigh", "Calf"), "{} leg", "Foot", "Knee")
BIPED_MORE = (
    _pair(_LR, "WristFront", ("BicepsFront", "ForearmFront"), "{} arm", "Hand", "Elbow")
    + _pair(_LR, "WristRear", ("BicepsRear", "ForearmRear"), "{} rear arm", "RearHand", "RearElbow"))
QUADRUPED_B = (
    _pair(_LR, "Wrist", ("Bicep", "Elbow"), "{} front leg", "FrontFoot", "FrontKnee")
    + _pair(_LR, "Ankle", ("Thigh", "Calf"), "{} back leg", "BackFoot", "BackKnee"))
FLYER = _pair(_LR, "Wrist", ("Biceps", "Forearm"), "{} wing", "Wing", "WingElbow")
FLYER_MORE = _pair(_LR, "Foot", ("Thigh", "Calf"), "{} leg", "Foot", "Knee")
HEXAPOD = tuple(l for part, plain in (("Front", "front"), ("Mid", "middle"), ("Back", "back"))
                for l in _pair(_LR, f"Leg{part}3", (f"Leg{part}Font", f"Leg{part}2", f"Leg{part}3"),
                               "{} " + plain + " leg", f"{part}Foot", f"{part}Knee"))
HEXAPOD_MORE = _pair(_LR, "Arm3", ("ArmBase", "Arm1", "Arm2", "ArmElbow"), "{} arm", "Hand", "Elbow")
HOPPER = tuple(l for part, plain in (("Front", "front"), ("Mid", "middle"), ("Back", "back"))
               for l in _pair(_LR, f"{part}Leg4", (f"{part}Leg2", f"{part}Leg3", f"{part}Leg4"),
                              "{} " + plain + " leg", f"{part}Foot", f"{part}Knee"))
MANTID = (
    _pair(_LR, "FrontLeg4", ("FrontLeg1", "FrontLeg2", "FrontLeg3", "FrontLeg4"), "{} front leg", "FrontFoot", "FrontKnee")
    + _pair(_LR, "BackLeg4", ("BackLeg", "BackLeg2", "BackLeg3", "BackLeg4"), "{} back leg", "BackFoot", "BackKnee"))
MANTID_MORE = (
    _pair(_LR, "Wrist", ("Biceps", "Forarm"), "{} arm", "Hand", "Elbow")
    + _pair(_LR, "FrontVentralWrist", ("FrontVentralBicep", "FrontVentralForeArm"), "{} front belly arm",
            "BellyHand", "BellyElbow")
    + _pair(_LR, "BackVentralWrist", ("BackVentralBicep", "BackVentralForeArm"), "{} back belly arm",
            "BackBellyHand", "BackBellyElbow"))
OCTOPEDE = tuple(l for i, k in enumerate("ABCD")
                 for l in _pair(_LR, f"Leg{k}_3", (f"Leg{k}_1", f"Leg{k}_2", f"Leg{k}_3"), "{} leg " + str(i + 1),
                                f"Foot{i + 1}", f"Knee{i + 1}"))
OCTOPEDE_MORE = _pair(_LR, "Wrist", ("Biceps", "Forearm"), "{} arm", "Hand", "Elbow")
CRITTER = tuple(l for bone, plain, word in (("FrontLegB1", "front leg", "FrontFoot"), ("MiddleLegA1", "middle leg", "MidFoot"),
                                            ("MiddleLegB1", "second middle leg", "MidFoot2"), ("BackLegA1", "back leg", "BackFoot"))
                for l in _pair(_LR, bone, (bone,), "{} " + plain, word, word + "Bend"))
CRITTER_MORE = (
    _pair(_LR, "FrontLegA2", ("FrontLegA1", "FrontLegA2"), "{} foremost leg", "FrontFoot2", "FrontFoot2Bend")
    + _pair(_LR, "BackLegB1", ("BackLegB1",), "{} second back leg", "BackFoot2", "BackFoot2Bend")
    + _pair(_LR, "BackLegC2", ("BackLegC1", "BackLegC2"), "{} hindmost leg", "BackFoot3", "BackFoot3Bend"))
# Limbs only some models of the family have (a rig is known without them), by kind.
MORE_LIMBS = {"biped": BIPED_MORE, "flyer": FLYER_MORE, "hexapod": HEXAPOD_MORE, "mantid": MANTID_MORE,
              "octopede": OCTOPEDE_MORE, "critter": CRITTER_MORE}
# A bone that tells the family from another with the same limb names (the flyer's feathers).
RIG_MARKS = {"flyer": "L_Feather2"}
# Head and neck (2.5.33): the neck bends like a leg towards a Head handle (on the head) with a
# neck-bend handle (in front of the neck), both riding on the chest, so bending the spine carries
# the head; R on the Head handle turns only the head. Side "C" marks it.
NECKS = {
    "human": (("C", "C_Head", ("C_Neck", "C_Neck1"), 0, "neck and head", "Head", "Neck"),),
    "terrormorph": (("C", "C_Head", ("C_Neck1", "C_Neck2", "C_Neck3"), 0, "neck and head", "Head", "Neck"),),
    "quadruped": (("C", "C_Head1", ("C_Neck1", "C_Neck2"), 0, "neck and head", "Head", "Neck"),),
    "biped": (("C", "C_Head", ("C_Neck1", "C_Neck2", "C_Neck3", "C_Neck4"), 0, "neck and head", "Head", "Neck"),),
    "quadruped_b": (("C", "C_Head", ("C_Neck", "C_Neck2", "C_Neck3", "C_Neck4", "C_Neck5", "C_Neck6"), 0,
                     "neck and head", "Head", "Neck"),),
    "flyer": (("C", "C_Head", ("C_spine4", "C_spine5", "C_spine6"), 0, "neck and head", "Head", "Neck"),),
    "mantid": (("C", "C_Head1", ("C_Neck1", "C_Neck2", "C_Neck3"), 0, "neck and head", "Head", "Neck"),),
}
# The Terrormorph's face fingers (2.5.37): seven fingers on the head (A, B, C right; A, B left on
# C_Head; D left and right on the jaw, each on its DBase bone), four bones each. Each finger's first
# three bones bend towards a handle on its tip, like a leg (its bend handle is hidden: the face
# would be full of handles); R on a tip handle turns the tip. Every tip handle hangs on one Face
# Fingers handle in front of the face: G and R on it move and turn all seven, S spreads or closes
# them. The jaw fingers' handles hang on a hidden twin of it that rides the jaw, so they open with
# the mouth. Side L or R; the target word starts "FaceFinger".
FACE_PREFIX = "FaceFinger"
FINGERS = CONTROL_PREFIX + "FaceFingers"
FINGERS_JAW = CONTROL_PREFIX + "jaw_FaceFingers"
CONSTRAINT_FINGERS = "SSF IK fingers"
FACE_FINGERS = {
    "terrormorph": ("C_Head", "C_Jaw", tuple(
        (side, f"{side}_faceFinger{f}4", tuple(f"{side}_faceFinger{f}{i}" for i in (1, 2, 3)), 0,
         f"{'left' if side == 'L' else 'right'} face finger {f}", f"{FACE_PREFIX}{f}", f"{FACE_PREFIX}{f}Bend")
        for side in ("R", "L") for f in "ABCD")),
}
# Tails, small wings, fins, antennae, tentacles and loose strands (2.5.79). Not in the tables: which of
# them a model has, and how many bones, differs from model to model, so they are found by the game's own
# bone names. (bones of one line, first bone's name to (side, handle word, plain name)).
_SIDES = {"l": "L", "r": "R"}
EXTRA_PARTS = (
    (re.compile(r"c_(tail|tailbase|abdomen)\d*$"), lambda m, n: ("C", "Tail", "tail")),
    (re.compile(r"c_(top|bot)tail\d*$"), lambda m, n: ("C", m[1].capitalize() + "TailFin",
                                                      {"top": "upper", "bot": "lower"}[m[1]] + " tail fin")),
    (re.compile(r"c_backfin([a-z])\d*$"), lambda m, n: ("C", "BackFin" + m[1].upper(), "back fin " + m[1].upper())),
    (re.compile(r"([lr])_tail\d*$"), lambda m, n: (_SIDES[m[1]], "SideTail", "{} tail tip")),
    (re.compile(r"([lr])_wing([a-z]?)\d*$"), lambda m, n: (_SIDES[m[1]], "Wing" + m[2].upper(), "{} wing")),
    (re.compile(r"([lr])_antennae?\d*$"), lambda m, n: (_SIDES[m[1]], "Antenna", "{} antenna")),
    (re.compile(r"lookat_antenna([lr])_\d+$"), lambda m, n: (_SIDES[m[1]], "Antenna", "{} antenna")),
    (re.compile(r"([lr])_chintacle\d*$"), lambda m, n: (_SIDES[m[1]], "ChinTentacle", "{} chin tentacle")),
    (re.compile(r"([lr])_ear\d*$"), lambda m, n: (_SIDES[m[1]], "Ear", "{} ear")),
    (re.compile(r"c_jaw\d*$"), lambda m, n: ("C", "Jaw", "jaw")),
    # the side jaws of the Hoppers and the Terrormorph (2.5.120)
    (re.compile(r"([lr])_jaw\d*$"), lambda m, n: (_SIDES[m[1]], "Jaw", "{} jaw")),
    (re.compile(r"c_tongue\d*$"), lambda m, n: ("C", "Tongue", "tongue")),
    (re.compile(r"cloth_bone_(\w*\d)$"), lambda m, n: ("C", "Strand" + n[len("cloth_bone_"):].replace("_", ""),
                                                      "strand " + n[len("cloth_bone_"):].replace("_", " "))),
)
# kind, plain name, limbs, the hips bone (G on it moves the body over the planted feet), the
# handles that ride on the body (VCO's hands on the hips; a creature's arms and wings on the bone
# they hang from), the other body bone to pick with the hips.
RIG_SETS = (
    # first: a flyer with legs has every limb name of a human (its feathers tell it, RIG_MARKS)
    ("flyer", "Flyer", FLYER, "C_hips", ("Wing",), ("C_spine",)),
    ("human", "VCO body", LIMBS, HIPS, ("Hand",), ()),
    ("terrormorph", "Terrormorph", TERRORMORPH, "C_hips", (), ("C_spine",)),
    ("quadruped", "Quadruped", QUADRUPED, "C_hips", (), ("C_spine",)),
    ("quadruped_b", "Quadruped B", QUADRUPED_B, "C_hips", (), ("C_spine",)),
    ("biped", "Biped", BIPED, "C_hips", ("Hand", "RearHand"), ("C_Spine",)),
    ("hexapod", "Hexapod", HEXAPOD, "C_Hips", ("Hand",), ("C_Spine",)),
    ("hopper", "Hopper", HOPPER, "C_hips1", (), ("C_spine1",)),
    ("mantid", "Mantid", MANTID, "C_hips", ("Hand", "BellyHand", "BackBellyHand"), ("C_Spine",)),
    ("octopede", "Octopede", OCTOPEDE, "C_hips", ("Hand",), ("C_Spine1",)),
    ("critter", "Critter", CRITTER, "C_hips1", (), ("C_spine1",)),
)
# A knee or elbow bent less than this counts as straight: its bend side comes from the body.
STRAIGHT_M = 0.015


class IkProblem(Exception):
    """The controls cannot be added or taken off; the text is for him."""


def target_name(limb):
    return f"{CONTROL_PREFIX}{limb[0]}_{limb[5]}"


def pole_name(limb):
    return f"{CONTROL_PREFIX}{limb[0]}_{limb[6]}"


def chain_name(limb, i):
    """The hidden helper chain: 0 upper (hip to knee), 1 lower (knee to ankle)."""
    return f"{CONTROL_PREFIX}chain_{limb[2][i]}"


def rider_name(limb, i):
    """The hidden bone on the helper chain that the game bone limb[2][i] copies."""
    return f"{CONTROL_PREFIX}on_{limb[2][i]}"


def is_control(name):
    return name.startswith(CONTROL_PREFIX)


HELPER_PARTS = ("chain_", "on_", "at_", "curve_", "hook_")


def is_helper(name):
    """A hidden helper the IK keys for itself (chain, rider, anchor, ...), never a handle he moves."""
    return is_control(name) and name[len(CONTROL_PREFIX):].startswith(HELPER_PARTS)


def _curve_bone(fc):
    path = fc.data_path
    return path.split('"')[1] if path.startswith('pose.bones["') else ""


def seen_range(action):
    """(first, last) of the keys he can see: every curve but the hidden helpers' (2.5.72). His
    belly_hold_crouch Start (12-21) ended at 30, but helper keys at 60 made the part 60 long; the
    Dope Sheet hides them. A range he set by hand (Manual Frame Range) is his. None: no such keys."""
    if action is None:
        return None
    if action.use_frame_range:
        return action.frame_start, action.frame_end
    xs = [k.co.x for fc in action.fcurves if not is_helper(_curve_bone(fc)) for k in fc.keyframe_points]
    return (min(xs), max(xs)) if xs else None


def trim_helpers(action):
    """Take the hidden helpers' keys outside the seen range out of the animation, the frames inside
    kept exactly: where a removed key shaped the curve, every frame from the last kept key to the
    edge is keyed with what it showed. Returns how many keys were removed."""
    seen = seen_range(action)
    if seen is None or action.use_frame_range:
        return 0
    a, b = int(round(seen[0])), int(round(seen[1]))
    removed = 0
    for fc in action.fcurves:
        if not is_helper(_curve_bone(fc)):
            continue
        outside = [k for k in fc.keyframe_points if k.co.x < a - 1e-3 or k.co.x > b + 1e-3]
        if not outside:
            continue
        inside = [k.co.x for k in fc.keyframe_points if a - 1e-3 <= k.co.x <= b + 1e-3]
        fill = []
        if any(k.co.x > b for k in outside):
            last = int(math.floor(max(inside))) if inside else a - 1
            fill += [(f, fc.evaluate(f)) for f in range(last + 1, b + 1)]
        if any(k.co.x < a for k in outside):
            first = int(math.ceil(min(inside))) if inside else b + 1
            fill += [(f, fc.evaluate(f)) for f in range(a, first)]
        fill = sorted(dict(fill).items())
        for k in sorted(outside, key=lambda k: -k.co.x):
            fc.keyframe_points.remove(k, fast=True)
            removed += 1
        for f, v in fill:
            k = fc.keyframe_points.insert(f, v, options={'FAST'})
            k.interpolation = 'LINEAR'
        fc.update()
    return removed


def has_controls(armature):
    return armature is not None and armature.type == 'ARMATURE' and any(
        is_control(b.name) for b in armature.data.bones)


def _stem(name):
    return name.rstrip("0123456789").lower()


def extra_lines(armature):
    """[(side, handle word, plain name, [bone names, first to last])] of every tail, small wing, fin,
    antenna, tentacle, tongue and strand of two bones or more, and every jaw (one bone will do), a part
    that hangs on another after it."""
    out = []
    for first in armature.data.bones:
        if is_control(first.name):
            continue
        found = next(((rx, make) for rx, make in EXTRA_PARTS if rx.match(first.name.lower())), None)
        if found is None:
            continue
        rx, make = found
        one_line = "tailbase" in rx.pattern      # C_TailBase, C_Tail, C_Tail2; C_Tail, C_Abdomen, ...

        def goes_on(a, b):
            return bool(rx.match(a.name.lower()) and rx.match(b.name.lower())) and (
                one_line or _stem(a.name) == _stem(b.name))
        def after(b):   # not a bone on the same joint: no length to bend
            return next((c for c in b.children if not is_control(c.name) and goes_on(b, c)
                         and (c.head_local - b.head_local).length >= 1e-4), None)
        if first.parent is not None and after(first.parent) == first:
            continue    # inside a line; a strand's side branch starts its own
        line = [first]
        while after(line[-1]) is not None:
            line.append(after(line[-1]))
        side, word, plain = make(rx.match(first.name.lower()), first.name)
        if len(line) < (1 if word == "Jaw" else 2):
            continue
        out.append((len(first.parent_recursive), side, word, plain.format(_LR.get(side, "")), [b.name for b in line]))
    out.sort(key=lambda x: (x[0], x[2], x[1]))
    named, seen = [], {}
    for _depth, side, word, plain, line in out:   # a second pair of antennae: Antenna2
        n = seen[side, word] = seen.get((side, word), 0) + 1
        named.append((side, word, plain, line) if n == 1 else (side, f"{word}{n}", f"{plain} {n}", line))
    return named


def extra_limbs(armature):
    """The tail, small wings, antennae, ... of a creature with legs or wings as limbs. Four bones or
    more: the last one sits on the end and turns with the handle; fewer: all of them bend and the handle
    sits on the skin's tip. The eighth item marks them."""
    entry = rig_set(armature)
    if entry is None or entry[0] == "human":
        return ()
    taken = {b for l in (*entry[2], *MORE_LIMBS.get(entry[0], ()), *NECKS.get(entry[0], ())) for b in (*l[2], l[1])}
    return tuple((side, names[-1], tuple(names if len(names) < 4 else names[:-1]), 0, plain, word, word + "Bend", "extra")
                 for side, word, plain, names in extra_lines(armature) if not taken & set(names))


def is_extra(limb):
    """A tail, small wing, fin, antenna, tentacle or strand (2.5.79)."""
    return len(limb) > 7


def is_neck(limb):
    return limb[0] == "C" and not is_extra(limb)


def _has(names, limb):
    return limb[1] in names and all(b in names for b in limb[2])


def rig_set(armature):
    """The RIG_SETS entry whose every leg (and arm) this rig has, else None (the body curve's)."""
    if armature is None or armature.type != 'ARMATURE':
        return None
    names = armature.data.bones
    for entry in RIG_SETS:
        if all(_has(names, l) for l in entry[2]) and RIG_MARKS.get(entry[0], entry[2][0][1]) in names:
            return entry
    return None


def is_legged_creature(armature):
    entry = rig_set(armature)
    return entry is not None and entry[0] != "human"


def hips_of(armature):
    entry = rig_set(armature)
    return entry[3] if entry else HIPS


def is_face(limb):
    """A face finger (2.5.37), not a leg, arm or the neck."""
    return limb[5].startswith(FACE_PREFIX)


def is_leg(limb):
    """A leg or arm (not the neck and head, not a face finger, not a tail or the like)."""
    return limb[0] != "C" and not is_face(limb) and not is_extra(limb)


def face_fingers(armature):
    """(head bone, jaw bone, the face fingers this rig has) or None."""
    entry = rig_set(armature)
    spec = FACE_FINGERS.get(entry[0]) if entry else None
    if spec is None:
        return None
    names = armature.data.bones
    fingers = tuple(l for l in spec[2] if _has(names, l))
    return (spec[0], spec[1], fingers) if fingers and spec[0] in names else None


def has_fingers(armature):
    return armature is not None and armature.type == 'ARMATURE' and FINGERS in armature.data.bones


def wanted_limbs(armature):
    """Every limb (the neck, the face fingers) IK puts handles on for this rig."""
    entry = rig_set(armature)
    names = armature.data.bones
    if entry is None:
        return [l for l in LIMBS if _has(names, l)]
    face = face_fingers(armature)
    more = MORE_LIMBS.get(entry[0], ())
    necks = NECKS.get(entry[0], ())
    return _parents_first(armature, list(entry[2]) + [l for l in (*more, *necks) if _has(names, l)]
                          + (list(face[2]) if face else []) + list(extra_limbs(armature)))


def _parents_first(armature, limbs):
    """The limbs in order, one that hangs on another's bones after it (a mantid's back belly arms
    hang on its tail), so each is fitted on a parent already in place."""
    owner = {b: l for l in limbs for b in (*l[2], l[1])}
    over = {l: {owner[p.name] for p in armature.data.bones[l[2][0]].parent_recursive if p.name in owner} - {l}
            for l in limbs}
    out = []
    while len(out) < len(limbs):
        ready = [l for l in limbs if l not in out and over[l] <= set(out)]
        out += ready or [l for l in limbs if l not in out]
    return out


def limbs_of(armature):
    """The limbs the IK works on: with the IK on, those that have their handles (IK added before
    2.5.33 has no head and neck handles); without it, every one it would add."""
    wanted = wanted_limbs(armature)
    if not has_controls(armature):
        return wanted
    bones = armature.data.bones
    return [l for l in wanted if target_name(l) in bones]


def has_limb_body(armature):
    """The legged rig's whole-body handle is on (2.5.36)."""
    bones = armature.data.bones if armature is not None and armature.type == 'ARMATURE' else ()
    return BODY in bones and bool(bones[BODY].get(BODY_MARK))


def body_followers(armature):
    """The game bones that follow the Body handle: COM on a human (every body bone hangs under
    it; its parent Root is the export root and must not move), else every root bone (the
    Terrormorph's and Quadruped A's C_spine and C_hips)."""
    bones = armature.data.bones
    if "COM" in bones:
        return ["COM"]
    return [b.name for b in bones if b.parent is None and not is_control(b.name)]


def missing_body(armature):
    """With IK Legs on (made before 2.5.36): no Body handle yet."""
    return has_controls(armature) and rig_set(armature) is not None and not has_limb_body(armature)


def missing_limbs(armature):
    """With the IK on: the limbs (the neck, on IK from before 2.5.33) that have no handles yet."""
    if not has_controls(armature):
        return []
    bones = armature.data.bones
    return [l for l in wanted_limbs(armature) if target_name(l) not in bones]


def knee_of(limb):
    """The game bone whose head is the knee (elbow); a three-bone leg's middle joint."""
    return limb[2][len(limb[2]) // 2]


def check_rig(armature):
    if armature is None or armature.type != 'ARMATURE':
        raise IkProblem("Pick an actor with a rig as the Target first.")
    entry = rig_set(armature)
    if entry is not None and entry[0] != "human":
        if entry[3] not in armature.data.bones:
            raise IkProblem(f"{armature.name} has no {entry[3]} bone to pull the hips by.")
        return
    if len(limbs_of(armature)) < len(LIMBS):  # a creature: the body curve, if it is one (else its message)
        from . import bodyrig
        bodyrig.find(armature)
        return
    if len(limbs_of(armature)) < 4:
        raise IkProblem(f"{armature.name} is not a human game rig (no thighs, calves, feet and arms under "
                        "the game's names); IK Legs and Arms works on a VCO body.")
    if HIPS not in armature.data.bones:
        raise IkProblem(f"{armature.name} has no COM bone to pull the hips by (an SFF Body template rig). "
                        "Use Switch Rig to VCO first, then add IK Legs and Arms on the VCO body.")


def keyed_frames(action):
    """Whole frames that hold a key on any bone."""
    if action is None:
        return []
    frames = set()
    for fc in action.fcurves:
        if fc.data_path.startswith('pose.bones["'):
            frames.update(int(round(kp.co.x)) for kp in fc.keyframe_points)
    return sorted(frames)


def _action(armature):
    return armature.animation_data.action if armature.animation_data else None


def _update(context):
    context.view_layer.update()


def _local(armature, name, visual):
    """matrix_basis that puts bone `name` at visual[name] (pose space), its parent at visual[parent]."""
    bone = armature.data.bones[name]
    if bone.parent is None:
        return bone.matrix_local.inverted() @ visual[name]
    rest_rel = bone.parent.matrix_local.inverted() @ bone.matrix_local
    return rest_rel.inverted() @ visual[bone.parent.name].inverted() @ visual[name]


def no_foot(limb):
    """The limb has no foot bone (2.5.77): its last bending bone is also its end bone."""
    return limb[1] == limb[2][-1]


def one_bone(limb):
    return len(limb[2]) == 1


def foot_tip(armature, bone):
    """The far end of a bone's skin at rest (armature space): the middle of the outermost tenth of
    the points it holds. The bone's own tail when it has no skin in the file."""
    head = armature.data.bones[bone].head_local
    inv = armature.matrix_world.inverted()
    pts = []
    for o in bpy.data.objects:
        if o.type != 'MESH' or not any(m.type == 'ARMATURE' and m.object == armature for m in o.modifiers):
            continue
        group = o.vertex_groups.get(bone)
        if group is None:
            continue
        to_rig = inv @ o.matrix_world
        pts += [to_rig @ v.co for v in o.data.vertices
                if any(g.group == group.index and g.weight > 0.5 for g in v.groups)]
    far = max(((p - head).length for p in pts), default=0.0)
    if far < 1e-4:
        return armature.data.bones[bone].tail_local.copy()
    out = [p for p in pts if (p - head).length >= far * 0.9]
    return sum(out, Vector()) / len(out)


def end_rest(armature, limb):
    """Where the limb ends at rest (armature space): its foot (hand) bone, or its foot tip. With the
    IK on the tip is the helper chain's end, so it never changes with the skin."""
    bones = armature.data.bones
    if not no_foot(limb):
        return bones[limb[1]].head_local.copy()
    chain = bones.get(chain_name(limb, len(limb[2]) - 1))
    return chain.tail_local.copy() if chain is not None else foot_tip(armature, limb[1])


def end_now(armature, limb, at_rest=None):
    """Where the limb ends in the pose as it shows (pose space)."""
    pbone = armature.pose.bones[limb[1]]
    if not no_foot(limb):
        return pbone.head.copy()
    return pbone.matrix @ pbone.bone.matrix_local.inverted() @ (at_rest or end_rest(armature, limb))


def rest_directions(armature):
    """The rig's forward and up in pose space at rest (from the toes and COM)."""
    b = armature.data.bones
    if is_legged_creature(armature):
        entry = rig_set(armature)
        tips = [end_rest(armature, l) for l in limbs_of(armature) if is_leg(l) and l[5] not in entry[4]]
        if tips:
            up = b[hips_of(armature)].head_local - sum(tips, Vector()) / len(tips)
        else:   # a flyer without legs
            up = armature.matrix_world.to_3x3().inverted() @ Vector((0.0, 0.0, 1.0))
        up.normalize()
        front = next((x for x in ("C_Neck1", "C_spine5", "C_spine2", "C_Neck", "C_Spine3", "C_Spine2") if x in b), None)
        forward = (b[front].head_local - b[hips_of(armature)].head_local) if front else up.orthogonal()
        forward = forward - up * forward.dot(up)
        if forward.length < 1e-6:
            forward = up.orthogonal()
        return {"forward": forward.normalized(), "up": up}
    up = b[HIPS].head_local - (b["L_Foot"].head_local + b["R_Foot"].head_local) / 2
    up.normalize()
    forward = Vector((0.0, 0.0, 0.0))
    for side in ("L", "R"):
        if f"{side}_Toe" in b:
            forward += b[f"{side}_Toe"].head_local - b[f"{side}_Foot"].head_local
    forward = forward - up * forward.dot(up)
    if forward.length < 1e-6:
        forward = up.orthogonal()
    return {"forward": forward.normalized(), "up": up}


def _limb_length(armature, limb):
    b = armature.data.bones
    joints = [b[n].head_local for n in limb[2]] + [end_rest(armature, limb)]
    return sum((joints[i + 1] - joints[i]).length for i in range(len(joints) - 1))


def _inner(heads):
    """The mean of a leg's inner joints (the knee; a three-bone leg's two middle joints)."""
    inner = heads[1:] or heads   # a leg of one bone has no knee
    return sum(inner, Vector()) / len(inner)


def _perp(v, line):
    n = line.normalized()
    return v - n * v.dot(n)


def _bend_side(armature, limb, rest_dirs):
    """Unit vector (pose space) the knee or elbow bends towards in the pose as it is, and
    whether the body's default was used (limb straight, or bent the wrong way a little)."""
    pb = armature.pose.bones
    root = limb[2][0]
    a, m, c = pb[root].head, _inner([pb[n].head for n in limb[2]]), end_now(armature, limb)
    line = c - a
    off = _perp(m - a, line)
    parent = pb[root].parent
    turn = (parent.matrix @ parent.bone.matrix_local.inverted()).to_3x3() if parent else Matrix.Identity(3)
    if limb[3] == 0:  # the bend the leg has at rest
        b = armature.data.bones
        ra, rc = b[root].head_local, end_rest(armature, limb)
        rest_off = _perp(_inner([b[n].head_local for n in limb[2]]) - ra, rc - ra)
        default = _perp(turn @ rest_off, line)
        if is_extra(limb) and default.length < 1e-4:   # a dead straight tail: it bends up or down
            default = _perp(turn @ rest_dirs["up"], line)
    else:
        default = _perp(turn @ rest_dirs["forward"] * limb[3], line)
    if default.length < 1e-6:
        default = turn @ rest_dirs["forward"]
    default.normalize()
    if off.length >= STRAIGHT_M or (off.length > 1e-5 and off.dot(default) > 0):
        return off.normalized(), False
    return default, True


# How far (of its length) the helper chain of a straight tail or antenna bows out at rest: Blender's IK
# cannot start to bend a dead straight chain. The game bones keep their own places (the riders).
BOW = 0.05


def _joints(armature, limb, end):
    """The helper chain's joints at rest: the game bones' heads and the limb's end, a straight extra's
    inner ones moved a little to one side."""
    pts = [armature.data.bones[n].head_local.copy() for n in limb[2]] + [end]
    line = end - pts[0]
    if not is_extra(limb) or len(pts) < 3 or line.length < 1e-6:
        return pts
    offs = [_perp(p - pts[0], line) for p in pts[1:-1]]
    most = max(offs, key=lambda v: v.length)
    if most.length >= BOW * line.length:
        return pts
    side = most
    if side.length < 0.002 * line.length:
        side = _perp(armature.matrix_world.to_3x3().inverted() @ Vector((0.0, 0.0, 1.0)), line)
        if side.length < 0.1:
            side = line.orthogonal()
    side = side.normalized()
    for i, p in enumerate(pts[1:-1], 1):
        t = min(1.0, max(0.0, (p - pts[0]).dot(line) / line.length_squared))
        pts[i] = p + side * BOW * line.length * math.sin(math.pi * t)
    return pts


def _make_bones(context, armature, limbs):
    """Edit mode: per limb a target on the tip's rest, a pole, the helper chain and its riders."""
    ends = {l: end_rest(armature, l) for l in limbs}
    sizes = {l: _limb_length(armature, l) for l in limbs}
    joints = {l: _joints(armature, l, ends[l]) for l in limbs}
    view = context.view_layer
    keep_active = view.objects.active
    keep_mode = armature.mode
    view.objects.active = armature
    bpy.ops.object.mode_set(mode='EDIT')
    try:
        eb = armature.data.edit_bones
        layer = [i for i, on in enumerate(armature.data.layers) if on][:1] or [0]
        layers = [i == layer[0] for i in range(32)]
        entry = rig_set(armature)
        ride = entry[4] if entry else ("Hand",)
        hips = hips_of(armature)
        face = face_fingers(armature)
        on_jaw = set()
        if face and any(is_face(l) for l in limbs):
            head_bone, jaw_bone, fingers = face
            for l in fingers:
                if jaw_bone in eb and any(a.name == jaw_bone for a in eb[l[2][0]].parent_recursive):
                    on_jaw.add(l)
            if FINGERS not in eb:
                tips = [eb[l[1]].head for l in fingers]
                centre = sum(tips, Vector()) / len(tips)
                out = centre - eb[head_bone].head
                if out.length < 1e-6:
                    out = Vector((0.0, 0.0, 1.0))
                size = max(0.05, 0.5 * sum(_limb_length(armature, l) for l in fingers) / len(fingers))
                for name, parent in ((FINGERS, head_bone), (FINGERS_JAW, jaw_bone if jaw_bone in eb else head_bone)):
                    g = eb.new(name)
                    g.head, g.tail = centre.copy(), centre + out.normalized() * size
                    g.parent = eb[parent]
                    g.use_deform = False
                    g.layers = layers
        for limb in limbs:
            games = [eb[n] for n in limb[2]]
            tip = eb[limb[1]]
            size = sizes[limb]
            t = eb.new(target_name(limb))
            t.head, t.tail, t.roll = tip.head.copy(), tip.tail.copy(), tip.roll
            if no_foot(limb):
                turn = tip.tail - tip.head
                t.head, t.tail = ends[limb], ends[limb] + turn
                t.roll = tip.roll
            t.length = max(0.12, size * 0.18) if size > 0.4 else max(0.02, size * 0.3)
            if is_face(limb):
                t.length = max(0.03, size * 0.2)
                t.parent = eb[FINGERS_JAW if limb in on_jaw else FINGERS]  # all seven move with Face Fingers
            elif limb[0] == "C" or is_extra(limb):
                t.parent = games[0].parent  # the head rides with the chest, a tail with the hips
            elif limb[5] in ride:
                # the hands ride with the body; the feet stay on the floor
                t.parent = eb[hips] if entry is None or entry[0] == "human" else games[0].parent
            p = eb.new(pole_name(limb))
            _pole_rest(p, t, eb[knee_of(limb)])
            chain = []
            for i, game in enumerate(games):
                c = eb.new(chain_name(limb, i))
                c.head, c.tail = joints[limb][i], joints[limb][i + 1]
                c.parent = chain[-1] if chain else games[0].parent
                c.use_connect = bool(chain)
                chain.append(c)
            riders = []
            for i, (game, carrier) in enumerate(zip(games, chain)):
                r = eb.new(rider_name(limb, i))
                r.head, r.tail, r.roll = game.head.copy(), game.tail.copy(), game.roll
                r.parent = carrier
                riders.append(r)
            for bone in (t, p, *chain, *riders):
                bone.use_deform = False
                bone.layers = layers
    finally:
        bpy.ops.object.mode_set(mode='POSE' if keep_mode == 'POSE' else 'OBJECT')
        view.objects.active = keep_active
    for limb in limbs:
        for i in range(len(limb[2])):
            for name in (chain_name(limb, i), rider_name(limb, i)):
                armature.data.bones[name].hide = True
                armature.pose.bones[name].rotation_mode = 'QUATERNION'
    for limb in limbs:
        _follow(armature, limb)
    group = armature.pose.bone_groups.get(GROUP) or armature.pose.bone_groups.new(name=GROUP)
    group.color_set = 'THEME02'  # orange
    for limb in limbs:
        for name in (target_name(limb), pole_name(limb)):
            pbone = armature.pose.bones[name]
            pbone.bone_group = group
            pbone.rotation_mode = 'QUATERNION'
            pbone.bone.show_wire = True
        # the bend handles stay out of the face; one bone has no knee; a short antenna or strand has little to shape
        if is_face(limb) or one_bone(limb) or (is_extra(limb) and len(limb[2]) < 3 and "Wing" not in limb[5]):
            armature.data.bones[pole_name(limb)].hide = True
    if any(is_face(l) for l in limbs):
        pb = armature.pose.bones
        for name in (FINGERS, FINGERS_JAW):
            pb[name].rotation_mode = 'QUATERNION'
        pb[FINGERS].bone_group = group
        pb[FINGERS].bone.show_wire = True
        jaw = pb[FINGERS_JAW]
        jaw.bone.hide = True
        if not any(c.name == CONSTRAINT_FINGERS for c in jaw.constraints):
            c = jaw.constraints.new('COPY_TRANSFORMS')   # the jaw twin does what Face Fingers does
            c.name = CONSTRAINT_FINGERS
            c.target, c.subtarget = armature, FINGERS
            c.target_space = c.owner_space = 'LOCAL'



def _pole_rest(pole, target, mid):
    """The knee or elbow handle at rest: on the knee (elbow), with the foot (hand) handle's
    parent and turned like it, so the follow constraint moves it exactly as far as the foot
    (hand) handle moves, in the same directions."""
    pole.head = mid.head.copy()
    pole.tail = pole.head + (target.tail - target.head).normalized() * 0.06
    pole.roll = target.roll
    pole.parent = target.parent
    pole.use_connect = False


def _follow(armature, limb):
    """The knee (elbow) handle adds the foot (hand) handle's own move to its own: a move of
    the foot or hand handle carries it along, a turn does not."""
    pbone = armature.pose.bones[pole_name(limb)]
    for c in list(pbone.constraints):
        if c.name == CONSTRAINT_FOLLOW:
            pbone.constraints.remove(c)
    c = pbone.constraints.new('COPY_LOCATION')
    c.name = CONSTRAINT_FOLLOW
    c.target, c.subtarget = armature, target_name(limb)
    c.target_space = c.owner_space = 'LOCAL'
    c.use_offset = True
    return c


def _put_pole(context, armature, limb, where):
    """Put the knee (elbow) handle's head at `where` (pose space), its follow constraint
    included (that adds a fixed amount, so one correction is exact)."""
    pbone = armature.pose.bones[pole_name(limb)]
    m = pbone.matrix.copy()
    m.translation = where
    pbone.matrix = m
    _update(context)
    m.translation = where - (pbone.head - where)
    pbone.matrix = m
    _update(context)


def _chain_loc(armature, limb):
    """The helper chain's location that puts its start on the game bone's head (the
    game bone may carry a location of its own)."""
    pb = armature.pose.bones
    upper = pb[chain_name(limb, 0)]
    rest = upper.bone.matrix_local
    head = pb[limb[2][0]].head
    parent = upper.parent
    if parent is None:
        local = head
    else:
        local = parent.bone.matrix_local @ parent.matrix.inverted() @ head
    return rest.to_3x3().inverted() @ (local - rest.translation)


def _place(context, armature, limbs, side_local, rest_dirs, key_frame=None):
    """Put the controls on the game bones' pose as it is now (no constraints on yet); key
    them on key_frame if given. side_local: per limb the bend side in the upper bone's frame."""
    pb = armature.pose.bones
    tips, poles, locs = {}, {}, {}
    for limb in limbs:
        root = pb[limb[2][0]]
        tips[limb] = pb[limb[1]].matrix.copy()
        end = end_now(armature, limb)
        if no_foot(limb):   # the handle sits on the foot tip and is turned as the last leg bone
            tips[limb].translation = end
        line = end - root.head
        bend = _perp(_inner([pb[n].head for n in limb[2]]) - root.head, line)
        if bend.length >= STRAIGHT_M:
            side = bend  # bent: the pole goes in the limb's own plane
        else:
            side = _perp(root.matrix.to_3x3() @ side_local[limb], line)
            if side.length < 1e-6:
                side = root.matrix.to_3x3() @ side_local[limb]
        poles[limb] = pb[knee_of(limb)].head + side.normalized() * _limb_length(armature, limb)
        locs[limb] = _chain_loc(armature, limb)
    for limb in limbs:
        pb[target_name(limb)].matrix = tips[limb]
        pb[chain_name(limb, 0)].location = locs[limb]
    _update(context)
    for limb in limbs:
        _put_pole(context, armature, limb, poles[limb])
    if key_frame is not None:
        for limb in limbs:
            for name in (target_name(limb), pole_name(limb)):
                pb[name].keyframe_insert("location", frame=key_frame, group=name)
                pb[name].keyframe_insert("rotation_quaternion", frame=key_frame, group=name)
            pb[chain_name(limb, 0)].keyframe_insert("location", frame=key_frame, group=chain_name(limb, 0))
        key_body(armature, key_frame)
        key_fingers(armature, key_frame)


def key_body(armature, frame):
    """Key the Body handle where it stands (it is not placed from the pose: it is his)."""
    if has_limb_body(armature):
        p = armature.pose.bones[BODY]
        p.keyframe_insert("location", frame=frame, group=BODY)
        p.keyframe_insert("rotation_quaternion", frame=frame, group=BODY)


def key_fingers(armature, frame):
    """Key the Face Fingers handle where it stands (it is his, like Body)."""
    if has_fingers(armature):
        p = armature.pose.bones[FINGERS]
        for prop in ("location", "rotation_quaternion", "scale"):
            p.keyframe_insert(prop, frame=frame, group=FINGERS)


def _body_rest(armature):
    """Where the Body handle goes (armature space): on the ground under the hips, standing up."""
    mw = armature.matrix_world
    inv = mw.inverted()
    bones = armature.data.bones
    hips = mw @ bones[hips_of(armature)].head_local
    feet = [mw @ end_rest(armature, l) for l in limbs_of(armature)
            if is_leg(l) and l[5] not in (rig_set(armature) or (0, 0, 0, 0, ("Hand",)))[4]]
    top = armature
    while top.parent is not None:
        top = top.parent
    ground = min((f.z for f in feet), default=top.matrix_world.translation.z if is_legged_creature(armature) else hips.z - 0.9)
    base = Vector((hips.x, hips.y, ground))
    size = max((hips.z - ground) * 0.35, 0.1)
    return inv @ base, inv @ (base + Vector((0, 0, size)))


def _ensure_body(context, armature):
    """Add the Body handle (edit mode) and hang every control bone that has no parent (the foot
    handles and their knee handles) on it. With Body at rest nothing moves: a child's pose is
    its parent's pose times its own rest and keys. Returns True when it was added."""
    if rig_set(armature) is None or has_limb_body(armature):
        return False
    head, tail = _body_rest(armature)
    view = context.view_layer
    keep_active = view.objects.active
    keep_mode = armature.mode
    pb = armature.pose.bones
    basis = {p.name: p.matrix_basis.copy() for p in pb}
    view.objects.active = armature
    bpy.ops.object.mode_set(mode='EDIT')
    try:
        eb = armature.data.edit_bones
        layer = [i for i, on in enumerate(armature.data.layers) if on][:1] or [0]
        body = eb.new(BODY)
        body.head, body.tail = head, tail
        body.use_deform = False
        body.layers = [i == layer[0] for i in range(32)]
        for b in eb:
            if b is not body and is_control(b.name) and b.parent is None:
                b.parent = body
                b.use_connect = False
    finally:
        bpy.ops.object.mode_set(mode='POSE' if keep_mode == 'POSE' else 'OBJECT')
        view.objects.active = keep_active
    for n, m in basis.items():
        pb[n].matrix_basis = m
    armature.data.bones[BODY][BODY_MARK] = True
    p = pb[BODY]
    p.rotation_mode = 'QUATERNION'
    p.lock_scale = (True, True, True)
    group = armature.pose.bone_groups.get(GROUP) or armature.pose.bone_groups.new(name=GROUP)
    group.color_set = 'THEME02'
    p.bone_group = group
    p.matrix_basis = Matrix()
    for name in body_followers(armature):
        c = pb[name].constraints.new('CHILD_OF')
        c.name = CONSTRAINT_BODY
        c.target = armature
        c.subtarget = BODY
        # Scale on (2.5.39): Child Of works on world matrices, so with scale off it dropped the
        # actor's own size (Set Size, or S on its top object) and put the root bones back at full
        # size. Body itself cannot be scaled (lock_scale), so its scale is always the actor's.
        c.use_scale_x = c.use_scale_y = c.use_scale_z = True
        # A bone's Child Of works in the armature's space (Blender folds the object matrix in), so
        # the inverse that leaves COM in place with Body at rest is Body's rest matrix inverted.
        # Set here, not left to set_inverse_pending (which Blender resolves at a later evaluation).
        c.set_inverse_pending = False
        c.inverse_matrix = armature.data.bones[BODY].matrix_local.inverted()
    _update(context)
    return True


def _constrain(armature, limb):
    """The IK on the helper chain; the game bones copy their riders; the tip sits on the
    chain's end and turns with the target. Returns the IK constraint."""
    pb = armature.pose.bones
    n = len(limb[2])
    ik = pb[chain_name(limb, n - 1)].constraints.new('IK')
    ik.name = CONSTRAINT
    ik.target, ik.subtarget = armature, target_name(limb)
    if not one_bone(limb):
        ik.pole_target, ik.pole_subtarget = armature, pole_name(limb)
    ik.chain_count = n
    ik.use_stretch = False
    for i in range(n):
        c = pb[limb[2][i]].constraints.new('COPY_TRANSFORMS')
        c.name = CONSTRAINT
        c.target, c.subtarget = armature, rider_name(limb, i)
        c.target_space = c.owner_space = 'POSE'
    if no_foot(limb):   # the last leg bone rides the chain: its foot tip is the chain's end
        return ik
    tip = pb[limb[1]]
    c = tip.constraints.new('COPY_LOCATION')
    c.name = CONSTRAINT
    c.target, c.subtarget = armature, chain_name(limb, n - 1)
    c.head_tail = 1.0
    c.target_space = c.owner_space = 'POSE'
    c = tip.constraints.new('COPY_ROTATION')
    c.name = CONSTRAINT_TURN
    c.target, c.subtarget = armature, target_name(limb)
    c.target_space = c.owner_space = 'POSE'
    return ik


def _angle(a, b):
    d = a.to_quaternion().rotation_difference(b.to_quaternion()).angle
    return min(d, 2 * math.pi - d)


def _fit_pole_angle(context, armature, limb, ik, want):
    """The pole angle that keeps the limb as it was (want: pose matrices before the controls)."""
    if one_bone(limb):
        return 0.0
    pb = armature.pose.bones

    def err(angle):
        ik.pole_angle = angle
        _update(context)
        return sum(_angle(pb[n].matrix, want[n]) for n in limb[2])

    best = min((err(math.radians(a)), math.radians(a)) for a in range(-180, 180, 10))[1]
    step = math.radians(5)
    while step > math.radians(0.0005):
        best = min((best - step, best, best + step), key=err)
        step /= 2
    err(best)
    return best


def _deviation(armature, before, names):
    """Largest head move (m) and turn (degrees) of the named bones against `before`."""
    pb = armature.pose.bones
    move = max((pb[n].matrix.translation - before[n].translation).length for n in names)
    turn = max(math.degrees(_angle(pb[n].matrix, before[n])) for n in names)
    return move, turn


def unkeyed_edits(armature, action, frame):
    """True when a keyed bone channel differs from its key value at frame (he posed without keying)."""
    if action is None:
        return False
    pb = armature.pose.bones
    for fc in action.fcurves:
        path = fc.data_path
        if not path.startswith('pose.bones["'):
            continue
        name = path.split('"')[1]
        prop = path.rsplit(".", 1)[-1]
        if name not in pb or not hasattr(pb[name], prop):
            continue
        try:
            value = getattr(pb[name], prop)[fc.array_index]
        except (TypeError, IndexError):
            continue
        if abs(value - fc.evaluate(frame)) > 1e-5:
            return True
    return False


def _fit_riders(context, armature, limbs, want, key_frame=None):
    """Turn and shift the riders so every game bone sits exactly where `want` has it (the
    IK bends the helper chain in a plane; a hand-keyed or captured limb need not bend so).
    Keyed on key_frame if given."""
    pb = armature.pose.bones
    moved = set()
    for limb in limbs:
        if any(p.name in moved for p in pb[limb[2][0]].parent_recursive):
            _update(context)    # it hangs on a limb fitted just now (a tail tip on the tail)
            moved.clear()
        moved.update((*limb[2], limb[1]))
        for i in range(len(limb[2])):
            rider = pb[rider_name(limb, i)]
            chain = pb[chain_name(limb, i)]
            m = rider.bone.matrix_local.inverted() @ chain.bone.matrix_local @ chain.matrix.inverted() @ want[limb[2][i]]
            loc, rot, _scale = m.decompose()
            rider.location = loc
            rider.rotation_quaternion = rot
            if key_frame is not None:
                rider.keyframe_insert("location", frame=key_frame, group=rider.name)
                rider.keyframe_insert("rotation_quaternion", frame=key_frame, group=rider.name)
    _update(context)


def _most(a, b):
    return (max(a[0], b[0]), max(a[1], b[1]))


def _plain(context, armature, names):
    """The game bones' pose from their own keys (the controls' copies muted)."""
    mute(armature, True)
    _update(context)
    out = {n: armature.pose.bones[n].matrix.copy() for n in names}
    mute(armature, False)
    _update(context)
    return out


def _held_meshes():
    """Objects some constraint looks at, with everything they hang from: a marker on her skin that a
    hand or a mouth follows needs its skin deformed, so that mesh keeps working."""
    out = set()

    def take(obj):
        while obj is not None and obj not in out:
            out.add(obj)
            obj = obj.parent
    for obj in bpy.data.objects:
        owners = [obj.constraints] + ([p.constraints for p in obj.pose.bones] if obj.type == 'ARMATURE' and obj.pose else [])
        for cons in owners:
            for c in cons:
                take(getattr(c, "target", None))
                for t in getattr(c, "targets", None) or []:
                    take(getattr(t, "target", None))
    return out


class skins_off:
    """2.5.81: while a pass walks every keyed frame, the rig's skin is not deformed. Each view update
    deformed the whole body (about 11 ms on a VCO body, some 60 times a frame), so IK on a clip keyed
    on every frame looked frozen: his words 12-23, "It seems to have froze". Nothing a pass reads
    comes from the skin, save a marker something follows (_held_meshes), which stays on."""

    def __init__(self, armature):
        self.armature, self.off = armature, []

    def __enter__(self):
        try:
            held = _held_meshes()
            for obj in bpy.data.objects:
                if obj.type != 'MESH' or obj in held:
                    continue
                for mod in obj.modifiers:
                    if mod.type == 'ARMATURE' and mod.object is self.armature and mod.show_viewport:
                        mod.show_viewport = False
                        self.off.append(mod)
        except Exception:   # noqa: BLE001  (a pass must run even when this cannot)
            pass
        return self

    def __exit__(self, *_exc):
        for mod in self.off:
            try:
                mod.show_viewport = True
            except ReferenceError:
                pass
        return False


class Busy:
    """The pointer counts up while a pass walks many keyed frames (2.5.81), so a long one is seen to
    be working. Short passes show nothing."""

    def __init__(self, context, total):
        self.wm = context.window_manager if total >= 40 and not bpy.app.background else None
        self.n, self.total = 0, max(1, total)
        if self.wm is not None:
            self.wm.progress_begin(0, 100)

    def step(self):
        self.n += 1
        if self.wm is not None:
            self.wm.progress_update(min(99, int(100 * self.n / self.total)))

    def done(self):
        if self.wm is not None:
            self.wm.progress_end()
            self.wm = None


ONLY_THIS = "ssf_ik_only_this"    # on the rig: its handles are keyed only in animations he chose
_only_this = [False]


def add_controls(context, armature, only_this=False):
    """only_this (2.5.84, review 41): key the handles in the animation shown and in those that have
    handle keys already, not in every animation of the rig in the file. The others get theirs with
    Key the Handles in This Animation, when he goes to them."""
    _only_this[0] = bool(only_this)
    try:
        with quiet(), skins_off(armature):
            report = _add_controls(context, armature)
    finally:
        _only_this[0] = False
    if only_this:
        armature[ONLY_THIS] = 1
    elif ONLY_THIS in armature:
        del armature[ONLY_THIS]
    return report


def _add_controls(context, armature):
    """Add the controls on the pose as it is, keyed on every frame that holds a key (and on
    the current frame when it was posed without a key), so nothing moves on those frames.
    Between keys the limbs then follow the handles, which can differ from the old
    in-betweens; the report gives the largest difference. Returns a report dict."""
    check_rig(armature)
    if rig_set(armature) is None:
        from . import bodyrig
        report = bodyrig.add_controls(context, armature)
        report["others"] = key_missing(context, armature)
        return report
    if has_controls(armature):
        if missing_limbs(armature) or missing_body(armature):
            report = _add_missing(context, armature) if missing_limbs(armature) else None
            if missing_body(armature):
                body = _add_body(context, armature)
                if report is None:
                    report = body
                else:
                    report["added"] = report["added"] + body["added"]
                    report["others"] = report["others"] or body["others"]
            return report
        raise IkProblem(f"{armature.name} already has IK Legs and Arms.")
    scene = context.scene
    limbs = limbs_of(armature)
    rest_dirs = rest_directions(armature)
    cur = scene.frame_current
    action = _action(armature)
    frames = keyed_frames(action)
    edited = bool(frames) and unkeyed_edits(armature, action, cur)
    key_frames = sorted(set(frames) | ({cur} if edited else set()))
    pb = armature.pose.bones
    _update(context)
    names = [p.name for p in pb]
    side_local, defaulted = {}, []
    for limb in limbs:
        side, used_default = _bend_side(armature, limb, rest_dirs)
        side_local[limb] = pb[limb[2][0]].matrix.to_3x3().inverted() @ side
        if used_default:
            defaulted.append(limb[4])
    want = {cur: {n: pb[n].matrix.copy() for n in names}}
    basis = {n: pb[n].matrix_basis.copy() for n in names}
    # The in-betweens as they were before the controls (2.5.40: measured against these, not against
    # the IK's copies muted, which showed the twist bones without their share and their TF_ bones off).
    old_between = {}
    if key_frames:
        start, end = action.frame_range
        for f in range(int(math.floor(start)), int(math.ceil(end)) + 1):
            if f not in key_frames:
                scene.frame_set(f)
                old_between[f] = {n: pb[n].matrix.copy() for n in names}
        scene.frame_set(cur)
        for n, m in basis.items():
            pb[n].matrix_basis = m
        _update(context)
    # Edit mode re-reads the action on the way back: put the pose he sees back on the bones.
    _make_bones(context, armature, limbs)
    for n, m in basis.items():
        pb[n].matrix_basis = m
    _ensure_body(context, armature)
    _update(context)
    if key_frames and cur not in key_frames:
        del want[cur]
    if not key_frames or cur in key_frames:
        _place(context, armature, limbs, side_local, rest_dirs, key_frame=cur if key_frames else None)
    busy = Busy(context, 2 * len(key_frames))
    for f in key_frames:
        busy.step()
        if f == cur:
            continue
        scene.frame_set(f)
        want[f] = {n: pb[n].matrix.copy() for n in names}
        _place(context, armature, limbs, side_local, rest_dirs, key_frame=f)
    fit_frame = cur if cur in want else min(key_frames, key=lambda f: abs(f - cur))
    if key_frames:
        scene.frame_set(fit_frame)
    angles = {}
    for limb in limbs:
        ik = _constrain(armature, limb)
        angles[limb[4]] = math.degrees(_fit_pole_angle(context, armature, limb, ik, want[fit_frame]))
    for limb in limbs:
        for n, _s in twist_bones(armature, limb):
            pb[n].rotation_mode = 'QUATERNION'
        _twist(armature, limb)
    add_scale_drivers(armature)
    for f in (key_frames or [cur]):
        busy.step()
        if key_frames:
            scene.frame_set(f)
        _fit_riders(context, armature, limbs, want[f], key_frame=f if key_frames else None)
        _fit_twists(context, armature, limbs, want[f], key_frame=f if key_frames else None)
    busy.done()
    keyed_worst = (0.0, 0.0)
    for f in (key_frames or [cur]):
        if key_frames:
            scene.frame_set(f)
        _update(context)
        keyed_worst = _most(keyed_worst, _deviation(armature, want[f], names))
    between = None
    if key_frames:
        for f, old in old_between.items():
            scene.frame_set(f)
            between = _most(between or (0.0, 0.0), _deviation(armature, old, names))
        scene.frame_set(cur)
    others_keyed = key_missing(context, armature)
    return {"others": others_keyed,
            "limbs": [l[4] for l in limbs], "keyed": len(key_frames), "keyed_current": edited,
            "move_m": keyed_worst[0], "turn_deg": keyed_worst[1], "between": between,
            "defaulted": defaulted, "pole_angles": angles}


def _add_missing(context, armature):
    """IK made before 2.5.33 gets its head and neck handles: placed and keyed on every keyed frame
    of every animation of the rig that keys the handles, from that frame's own neck and head
    (the limbs' handles are not touched), so nothing moves on any keyed frame."""
    scene = context.scene
    limbs = missing_limbs(armature)
    cur = scene.frame_current
    action = _action(armature)
    pb = armature.pose.bones
    names = [n for l in limbs for n in (*l[2], l[1])]
    rest_dirs = rest_directions(armature)
    _update(context)
    edited = action is not None and bool(keyed_frames(action)) and unkeyed_edits(armature, action, cur)
    want_now = {n: pb[n].matrix.copy() for n in names}
    basis = {p.name: p.matrix_basis.copy() for p in pb}
    _make_bones(context, armature, limbs)
    for n, m in basis.items():
        pb[n].matrix_basis = m
    _update(context)
    side_local = {}
    for limb in limbs:
        side, _d = _bend_side(armature, limb, rest_dirs)
        side_local[limb] = pb[limb[2][0]].matrix.to_3x3().inverted() @ side
    _place(context, armature, limbs, side_local, rest_dirs)
    for limb in limbs:
        ik = _constrain(armature, limb)
        _fit_pole_angle(context, armature, limb, ik, want_now)
    add_scale_drivers(armature)
    _fit_riders(context, armature, limbs, want_now)
    actions = ([action] if action is not None else []) + [
        a for a in own_actions(context, armature) if a is not action and has_handle_keys(a)]
    keep_frame = (scene.frame_current, scene.frame_subframe)
    worst, others = (0.0, 0.0), []
    for act in actions:
        armature.animation_data.action = act
        frames = keyed_frames(act)
        for f in frames:
            scene.frame_set(f)
            mute(armature, True)
            _update(context)
            plain = {p.name: p.matrix_basis.copy() for p in pb if not is_control(p.name)}
            mute(armature, False)
            worst = _most(worst, match_pose(context, armature, plain, key_frame=f, only=limbs))
        if act is not action:
            others.append((act.name, len(frames), worst))
    if action is not None:
        armature.animation_data.action = action
    scene.frame_set(keep_frame[0], subframe=keep_frame[1])
    for n, m in basis.items():   # the pose as he left it, unkeyed moves of the limb handles too
        pb[n].matrix_basis = m
    _update(context)
    if edited:  # posed, not keyed: the neck and head as he sees them, every handle keyed there
        match_pose(context, armature, {n: m for n, m in basis.items() if not is_control(n)}, only=limbs)
        key_controls_now(armature, cur)
    _update(context)
    now = _deviation(armature, want_now, names)
    return {"added": [l[4] for l in limbs], "limbs": [l[4] for l in limbs], "keyed": len(keyed_frames(action)) if action else 0,
            "keyed_current": edited, "move_m": max(worst[0], now[0]), "turn_deg": max(worst[1], now[1]),
            "between": None, "defaulted": [], "pole_angles": {}, "others": others}


def _add_body(context, armature):
    """IK Legs made before 2.5.36 gets its Body handle: at rest (nothing moves), keyed at rest on
    every keyed frame of every animation of the rig that keys the handles."""
    scene = context.scene
    action = _action(armature)
    pb = armature.pose.bones
    names = [p.name for p in pb if not is_control(p.name)]
    _update(context)
    before = {n: pb[n].matrix.copy() for n in names}
    _ensure_body(context, armature)
    pb[BODY].matrix_basis = Matrix()
    _update(context)
    actions = ([action] if action is not None else []) + [
        a for a in own_actions(context, armature) if a is not action and has_handle_keys(a)]
    others = []
    with quiet():
        for act in actions:
            armature.animation_data.action = act
            frames = keyed_frames(act)
            for f in frames:
                key_body(armature, f)
            if act is not action:
                others.append((act.name, len(frames), (0.0, 0.0)))
        if action is not None:
            armature.animation_data.action = action
    _update(context)
    move, turn = _deviation(armature, before, names)
    return {"added": ["whole body"], "limbs": [], "keyed": len(keyed_frames(action)) if action else 0,
            "keyed_current": False, "move_m": move, "turn_deg": turn, "between": None, "defaulted": [],
            "pole_angles": {}, "others": others}


def match_pose(context, armature, basis, key_frame=None, only=None):
    """With the controls on: show `basis` ({game bone: matrix_basis}, the plain local pose) by
    placing the handles, helper chain and riders so every game bone sits where that plain
    pose puts it. Keyed on key_frame if given (only that frame is touched). Returns the
    largest (move m, turn deg) left over the game bones."""
    from . import bodyrig
    if bodyrig.is_body(armature):
        return bodyrig.match_pose(context, armature, basis, key_frame=key_frame)
    pb = armature.pose.bones
    limbs = list(only) if only else limbs_of(armature)
    names = [p.name for p in pb if not is_control(p.name)]
    if only:
        names = [n for l in limbs for n in (*l[2], l[1])]
    rest_dirs = rest_directions(armature)
    mute(armature, True)
    for n, m in basis.items():
        if n in pb and not is_control(n):
            pb[n].matrix_basis = m
    _update(context)
    want = {n: pb[n].matrix.copy() for n in names}
    side_local = {}
    for limb in limbs:
        side, _default = _bend_side(armature, limb, rest_dirs)
        side_local[limb] = pb[limb[2][0]].matrix.to_3x3().inverted() @ side
    _place(context, armature, limbs, side_local, rest_dirs, key_frame=key_frame)
    mute(armature, False)
    _update(context)
    _fit_riders(context, armature, limbs, want, key_frame=key_frame)
    _fit_twists(context, armature, limbs, want, key_frame=key_frame)
    return _deviation(armature, want, names)


# --------------------------------------------------------------------------------------------
# Scale with the IK on (2.5.31): a game bone copies its rider's whole transform, so its own
# scale (S, keyed) showed nothing. Each rider's scale is driven: the game bone's own scale,
# times its parent's shown scale, over the rider's parent's shown scale; the bone then shows
# the scale it would show with the IK off (children inherit), and the IK still places it.
# --------------------------------------------------------------------------------------------

def scale_pairs(armature):
    """[(game bone, its rider, extra expression, {var: handle})] for the scale drivers."""
    from . import bodyrig
    if bodyrig.is_body(armature):
        return bodyrig.scale_pairs(armature)
    return [(limb[2][i], rider_name(limb, i), "", {}) for limb in limbs_of(armature) for i in range(len(limb[2]))]


def _transform_var(drv, name, armature, bone):
    v = drv.variables.new()
    v.name, v.type = name, 'TRANSFORMS'
    t = v.targets[0]
    t.id = armature
    t.bone_target = bone or ""
    t.transform_type = 'SCALE_AVG'
    t.transform_space = 'WORLD_SPACE'


def _prop_var(drv, name, armature, path):
    v = drv.variables.new()
    v.name, v.type = name, 'SINGLE_PROP'
    t = v.targets[0]
    t.id_type, t.id, t.data_path = 'OBJECT', armature, path


def add_scale_drivers(armature):
    """Drive every rider's scale from its game bone's own scale (and the handles' scale on a
    body curve). Simple expressions only: no Python scripts need to run."""
    from . import bodyrig
    if bodyrig.sections_on(armature):      # 2.5.62: shrink by section has its own
        bodyrig.section_drivers(armature)
        return True
    bones = armature.data.bones
    pb = armature.pose.bones
    for game, rider, extra, handles in scale_pairs(armature):
        if game not in pb or rider not in pb:
            continue
        pb[rider].driver_remove("scale")
        parent = bones[game].parent
        rparent = bones[rider].parent
        for i in range(3):
            fc = pb[rider].driver_add("scale", i)
            for mod in list(fc.modifiers):
                fc.modifiers.remove(mod)
            d = fc.driver
            d.type = 'SCRIPTED'
            _prop_var(d, "o", armature, f'pose.bones["{game}"].scale[{i}]')
            _transform_var(d, "p", armature, parent.name if parent else "")
            _transform_var(d, "h", armature, rparent.name if rparent else "")
            for var, handle in handles.items():
                _prop_var(d, var, armature, f'pose.bones["{handle}"].scale[{i}]')
            d.expression = "o*p/h" + extra
    return True


def has_scale_drivers(armature):
    ad = armature.animation_data
    if ad is None:
        return False
    driven = {fc.data_path.split('"')[1] for fc in ad.drivers
              if fc.data_path.startswith('pose.bones["') and fc.data_path.endswith(".scale")}
    return all(r in driven for _g, r, _e, _h in scale_pairs(armature) if r in armature.pose.bones)


def drop_scale_drivers(armature):
    ad = armature.animation_data
    if ad is None:
        return
    for fc in list(ad.drivers):
        if fc.data_path.startswith('pose.bones["') and is_control(fc.data_path.split('"')[1]):
            ad.drivers.remove(fc)


def size_unready(armature):
    """IK made before 2.5.39 that breaks when the actor is sized: the Body handle's hold on COM
    (the creatures' root bones) drops the actor's size, or the body curve stays at the size it
    was made at."""
    from . import bodyrig
    if not has_controls(armature):
        return False
    held = any(c.name == CONSTRAINT_BODY and not (c.use_scale_x and c.use_scale_y and c.use_scale_z)
               for p in armature.pose.bones for c in p.constraints)
    return held or bool(bodyrig.curves_not_following(armature))


def upgrade_size(context, armature):
    """Make IK from before 2.5.39 follow the actor's size. Nothing is keyed or moved at the size
    the actor has; a pose that showed broken at another size shows right. Returns True when it
    changed anything."""
    from . import bodyrig
    if not size_unready(armature):
        return False
    for p in armature.pose.bones:
        for c in p.constraints:
            if c.name == CONSTRAINT_BODY:
                c.use_scale_x = c.use_scale_y = c.use_scale_z = True
    for obj in bodyrig.curves_not_following(armature):
        bodyrig.follow_rig(obj, armature)
    _update(context)
    return True


def upgrade_scale(context, armature):
    """A rig whose IK was added before 2.5.31: give it the scale drivers (and the body curve's
    end bones their scale copy). Returns True when it changed anything."""
    from . import bodyrig
    if not has_controls(armature) or has_scale_drivers(armature):
        return False
    if bodyrig.is_body(armature):
        bodyrig.add_end_scale(armature)
    add_scale_drivers(armature)
    _update(context)
    return True


def _scaled_bones(action, names, baked, own):
    """The bones whose scale the bake must key on every baked frame: the scale the IK showed
    differs from the bone's own on some frame, or the bone's scale is keyed already."""
    keyed = {fc.data_path.split('"')[1] for fc in action.fcurves
             if fc.data_path.startswith('pose.bones["') and fc.data_path.endswith('"].scale')}
    out = {n for n in names if n in keyed}
    for f, locals_ in baked.items():
        for n in names:
            if n not in out and any(abs(a - b) > 1e-5 for a, b in zip(locals_[n].to_scale(), own[f][n])):
                out.add(n)
    return out


def mute(armature, muted, body=False):
    """Mute (or unmute) the game bones' copies; muted, the rig shows its plain keys. The Body
    handle's hold on COM stays on (it is part of the plain pose) unless body (the export bake)."""
    for p in armature.pose.bones:
        if is_control(p.name):
            continue
        for c in p.constraints:
            if c.name in CONSTRAINT_NAMES and (body or c.name != CONSTRAINT_BODY):
                c.mute = muted


def twist_bones(armature, limb):
    """[(twist bone, share)] of a limb: the forearm's twist bones (they take a share of the
    hand's twist), then the thigh's (2.5.40) or upper arm's (2.5.66), which take a share of
    that bone's own turn."""
    return hand_twists(armature, limb) + own_twists(armature, limb)


def own_twists(armature, limb):
    """[(twist bone, share)] of the limb's upper bone: the thigh's or the upper arm's."""
    return thigh_twists(armature, limb) + arm_twists(armature, limb)


def arm_twists(armature, limb):
    """[(twist bone, share)] of an arm: the two children of its upper arm named after it +
    '_Twist' (VCO: R_Biceps_Twist, _Twist1). Below zero: they turn back. Only the human arm, with
    its two bones, was measured; any other arm gets none."""
    upper = limb[2][0]
    up = armature.data.bones.get(upper)
    if up is None or not upper.endswith("_Biceps"):
        return []
    names = sorted(c.name for c in up.children if c.name.startswith(upper + "_Twist") and not is_control(c.name))
    return list(zip(names, ARM_TWIST_SHARES)) if len(names) == len(ARM_TWIST_SHARES) else []


def thigh_twists(armature, limb):
    """[(twist bone, share)] of a leg: the children of its thigh named after it + '_Twist' (VCO:
    R_Thigh_Twist, _Twist1). Their share is of the thigh's own turn about its long axis, as the
    game reads it (the X angle of the thigh's local turn, Euler XYZ): below zero, they turn back."""
    upper = limb[2][0]
    if not upper.endswith("_Thigh"):
        return []
    bones = armature.data.bones
    up = bones.get(upper)
    if up is None or bones.get(limb[2][1]) is None:
        return []
    names = sorted(c.name for c in up.children if c.name.startswith(upper + "_Twist") and not is_control(c.name))
    if len(names) == len(THIGH_TWIST_SHARES):
        return list(zip(names, THIGH_TWIST_SHARES))
    a, b = up.head_local, bones[limb[2][1]].head_local
    line = b - a
    out = []
    for n in names:   # another count: by place along the thigh (hip end -1, knee end 0)
        t = (bones[n].head_local - a).dot(line) / max(line.length_squared, 1e-12)
        out.append((n, -1.0 + min(1.0, max(0.0, t))))
    return out


def is_own_twist(armature, limb, name):
    return any(n == name for n, _s in own_twists(armature, limb))


def hand_twists(armature, limb):
    """[(twist bone, share)] of a limb: the children of its middle bone (forearm, calf) named
    after its end bone + '_Twist' (VCO: R_Wrist_Twist, _Twist1, _Twist2; the calf has none)."""
    bones = armature.data.bones
    mid = None if no_foot(limb) else bones.get(limb[2][1])
    if mid is None:
        return []
    names = sorted(c.name for c in mid.children if c.name.startswith(limb[1] + "_Twist") and not is_control(c.name))
    if not names:
        return []
    if len(names) == len(TWIST_SHARES):
        return list(zip(names, TWIST_SHARES))
    a, b = mid.head_local, bones[limb[1]].head_local
    line = b - a
    out = []
    for n in names:
        t = (bones[n].head_local - a).dot(line) / max(line.length_squared, 1e-12)
        out.append((n, min(1.0, max(0.0, t))))
    return out


def chain_bones(armature):
    """The bones the controls move, parents first (twist bones after their limb)."""
    from . import bodyrig
    if bodyrig.is_body(armature):
        return bodyrig.game_bones(armature)
    out = list(body_followers(armature)) if has_limb_body(armature) else []
    for limb in limbs_of(armature):
        out.extend(limb[2])
        out.append(limb[1])
        out.extend(n for n, _s in twist_bones(armature, limb))
    return list(dict.fromkeys(out))   # a leg without a foot bone names its last bone twice


def _twist(armature, limb):
    """Each twist bone of the limb turns by its share of the end bone's (forearm) or the upper
    bone's (thigh, upper arm) twist about the limb's long axis, on top of its own keys."""
    pb = armature.pose.bones
    made = []
    for name, share in twist_bones(armature, limb):
        _twist_one(pb[name], armature, limb, share, is_own_twist(armature, limb, name))
        made.append(name)
    return made


def _twist_one(pbone, armature, limb, share, own):
    """own: a thigh or upper arm twist bone, which takes its share of its parent bone's own local
    turn (the thigh: Euler XYZ, X, as the game does; the arm: its true twist, which does not jump
    when the arm is raised); else a forearm one, which takes its share of the hand's twist."""
    for c in [c for c in pbone.constraints if c.name == CONSTRAINT_TWIST]:
        pbone.constraints.remove(c)
    c = pbone.constraints.new('TRANSFORM')
    c.name = CONSTRAINT_TWIST
    c.owner_space = 'LOCAL'
    c.map_from = 'ROTATION'
    if own:
        # the upper bone's own turn under its parent (IK included), on its rest axes; the twist
        # bone's rest axes are the same (X down the limb)
        c.target, c.subtarget = armature, limb[2][0]
        c.target_space = 'LOCAL'
        c.from_rotation_mode = 'SWING_TWIST_X' if limb[2][0].endswith("_Biceps") else 'XYZ'
    else:
        c.target, c.subtarget = armature, limb[1]
        # the end bone's own turn, seen along the twist bone's axes (its X is the forearm's axis)
        c.target_space = 'LOCAL_OWNER_ORIENT'
        c.from_rotation_mode = 'SWING_TWIST_X'
    c.from_min_x_rot, c.from_max_x_rot = -math.pi, math.pi
    c.map_to = 'ROTATION'
    c.map_to_x_from, c.map_to_y_from, c.map_to_z_from = 'X', 'Y', 'Z'
    c.to_min_x_rot, c.to_max_x_rot = -math.pi * share, math.pi * share
    c.to_euler_order = 'XYZ'
    c.mix_mode_rot = 'AFTER'


def _local_now(armature, name):
    pbone = armature.pose.bones[name]
    rest = pbone.bone.matrix_local
    if pbone.parent is None:
        return rest.inverted() @ pbone.matrix
    rest_rel = pbone.parent.bone.matrix_local.inverted() @ rest
    return rest_rel.inverted() @ pbone.parent.matrix.inverted() @ pbone.matrix


def _fit_twists(context, armature, limbs, want, key_frame=None):
    """Set the twist bones' own values so that, with their share of the hand's twist added,
    each sits exactly where `want` (pose matrices) has it. Keyed on key_frame if given."""
    pb = armature.pose.bones
    names = [n for limb in limbs for n, _s in twist_bones(armature, limb)]
    if not names:
        return
    _update(context)
    for n in names:
        pbone = pb[n]
        rest_rel = (pbone.parent.bone.matrix_local.inverted() @ pbone.bone.matrix_local)
        desired = rest_rel.inverted() @ pbone.parent.matrix.inverted() @ want[n]
        for _round in range(2):
            got = _local_now(armature, n)
            # mix 'AFTER': shown = own @ added, so own = desired @ added^-1 = desired @ got^-1 @ own
            _set_basis(pbone, desired @ got.inverted() @ pbone.matrix_basis, pbone.rotation_quaternion.copy())
            _update(context)
        if key_frame is not None:
            pbone.keyframe_insert("location", frame=key_frame, group=n)
            pbone.keyframe_insert("rotation_quaternion", frame=key_frame, group=n)


def visual_locals(context, armature, names, keep_body=False):
    """matrix_basis per name that gives the pose the viewport shows now, constraints included.
    keep_body: the bone the Body handle carries (COM) gets the basis it has under Body (its own
    keys), for writing back with Body still on; else the basis that shows it without Body (a
    bake)."""
    pb = armature.pose.bones
    visual = {}
    for n in names:
        visual[n] = pb[n].matrix.copy()
        parent = pb[n].parent
        if parent is not None and parent.name not in visual:
            visual[parent.name] = parent.matrix.copy()
    out = {n: _local(armature, n, visual) for n in names}
    if has_limb_body(armature):
        body = pb[BODY].matrix_basis
        at_rest = all(abs(body[i][j] - (1.0 if i == j else 0.0)) < 1e-9 for i in range(4) for j in range(4))
        if keep_body or at_rest:   # Body at rest: COM's own keys exactly (no float noise from Child Of)
            for f in body_followers(armature):
                if f in out:
                    out[f] = pb[f].matrix_basis.copy()
    return out


def _set_basis(pbone, m, prev=None):
    loc, rot, scale = m.decompose()
    if prev is not None and rot.dot(prev) < 0:
        rot.negate()
    pbone.location = loc
    pbone.rotation_quaternion = rot
    return rot


def remove_controls(context, armature, every_frame=False):
    with quiet(), skins_off(armature):
        return _remove_controls(context, armature, every_frame)


def _remove_controls(context, armature, every_frame=False):
    """Take the controls off; in every animation of the rig that keys the handles the limbs
    keep the pose they show, on each of its keyed frames (every_frame: on every frame of it,
    so the in-betweens keep the IK look too). Returns a report."""
    if not has_controls(armature):
        raise IkProblem(f"{armature.name} has no IK Legs and Arms to take off.")
    scene = context.scene
    cur = scene.frame_current
    names = chain_bones(armature)
    pb = armature.pose.bones
    action = _action(armature)
    _update(context)
    now = visual_locals(context, armature, names)
    basis = {p.name: p.matrix_basis.copy() for p in pb if not is_control(p.name)}
    game = list(basis)
    actions = ([action] if action is not None else []) + [
        a for a in own_actions(context, armature) if a is not action and has_handle_keys(a)]
    plans = []
    action_scaled = set()
    for act in actions:
        armature.animation_data.action = act
        frames = keyed_frames(act)
        if every_frame and frames:
            start, end = act.frame_range
            frames = list(range(int(math.floor(start)), int(math.ceil(end)) + 1))
        baked = {}
        for f in frames:
            if act is action and f == cur:
                continue
            scene.frame_set(f)
            baked[f] = visual_locals(context, armature, names)
            baked[f]["\0own"] = {n: pb[n].scale.copy() for n in names}
        plans.append((act, frames, baked))
    if armature.animation_data is not None:
        armature.animation_data.action = action
    frames = plans[0][1] if plans and plans[0][0] is action else []
    others = []
    looks = {}
    if frames and not every_frame:
        start, end = action.frame_range
        others = [f for f in range(int(math.floor(start)), int(math.ceil(end)) + 1) if f not in frames]
        for f in others:
            scene.frame_set(f)
            looks[f] = {n: pb[n].matrix.copy() for n in game}
    scene.frame_set(cur)
    for p in pb:
        for c in list(p.constraints):
            if c.name in CONSTRAINT_NAMES:
                p.constraints.remove(c)
    for n in names:
        pb[n].rotation_mode = 'QUATERNION'
    for act, _frames, baked in plans:
        armature.animation_data.action = act
        own = {f: locals_.pop("\0own") for f, locals_ in baked.items()}
        scaled = _scaled_bones(act, names, baked, own)
        if act is action and cur in _frames:
            scaled |= {n for n in names if any(abs(a - b) > 1e-5 for a, b in zip(now[n].to_scale(), pb[n].scale))}
        for f, locals_ in sorted(baked.items()):
            for n in names:
                _set_basis(pb[n], locals_[n], pb[n].rotation_quaternion.copy())
                pb[n].keyframe_insert("location", frame=f, group=n)
                pb[n].keyframe_insert("rotation_quaternion", frame=f, group=n)
                if n in scaled:
                    pb[n].scale = locals_[n].to_scale()
                    pb[n].keyframe_insert("scale", frame=f, group=n)
        if act is action:
            action_scaled = scaled
    if armature.animation_data is not None:
        armature.animation_data.action = action
    for name, m in basis.items():
        pb[name].matrix_basis = m
    for n in names:
        _set_basis(pb[n], now[n])
        if cur in frames:
            pb[n].keyframe_insert("location", frame=cur, group=n)
            pb[n].keyframe_insert("rotation_quaternion", frame=cur, group=n)
        pb[n].scale = now[n].to_scale()
        if n in action_scaled and cur in frames:
            pb[n].keyframe_insert("scale", frame=cur, group=n)
    dropped = drop_control_keys(armature, [a for a, _f, _b in plans] + [
        a for a in own_actions(context, armature) if a not in [p[0] for p in plans]])
    _delete_bones(context, armature)
    _update(context)
    between = None
    if others:
        for f in others:
            scene.frame_set(f)
            between = _most(between or (0.0, 0.0), _deviation(armature, looks[f], game))
        scene.frame_set(cur)
        for name, m in basis.items():
            pb[name].matrix_basis = m
        for n in names:
            _set_basis(pb[n], now[n])
            pb[n].scale = now[n].to_scale()
        _update(context)
    return {"keyed": len(frames), "curves_dropped": dropped, "between": between,
            "every_frame": every_frame,
            "animations": [(a.name, len(fr)) for a, fr, _b in plans]}


def drop_control_keys(armature, actions):
    """Remove this rig's control bones' curves from `actions` (this rig's animations).
    2.5.27 and before removed every SSF_IK_ curve of every action in the file, so Remove on
    one rig (the grub) wiped another rig's handle keys (her crouch, 12-15)."""
    names = {b.name for b in armature.data.bones if is_control(b.name)}
    dropped = 0
    for action in actions:
        for fc in list(action.fcurves):
            if fc.data_path.startswith('pose.bones["') and fc.data_path.split('"')[1] in names:
                action.fcurves.remove(fc)
                dropped += 1
        for group in list(action.groups):
            if is_control(group.name) and not group.channels:
                action.groups.remove(group)
    return dropped


def _delete_bones(context, armature):
    from . import bodyrig
    bodyrig.remove_curves(armature)
    drop_scale_drivers(armature)
    view = context.view_layer
    keep_active = view.objects.active
    keep_mode = armature.mode
    view.objects.active = armature
    bpy.ops.object.mode_set(mode='EDIT')
    try:
        eb = armature.data.edit_bones
        for bone in [b for b in eb if is_control(b.name)]:
            eb.remove(bone)
    finally:
        bpy.ops.object.mode_set(mode='POSE' if keep_mode == 'POSE' else 'OBJECT')
        view.objects.active = keep_active
    group = armature.pose.bone_groups.get(GROUP)
    if group is not None:
        armature.pose.bone_groups.remove(group)


def old_poles(armature):
    """The limbs whose knee or elbow handle is still a child of its foot or hand handle
    (made by 2.5.21), so it swings round when that handle is turned."""
    if not has_controls(armature):
        return []
    bones = armature.data.bones
    out = []
    for limb in limbs_of(armature):
        pole = bones.get(pole_name(limb))
        if pole is not None and pole.parent is not None and pole.parent.name == target_name(limb):
            out.append(limb)
    return out


def upgrade_poles(context, armature):
    """Rebuild 2.5.21's knee and elbow handles the 2.5.22 way, keeping them where they are on
    every keyed frame of every action that keys them (so the keyed poses stay as they were).
    Returns a report dict, or None when nothing needed it."""
    limbs = old_poles(armature)
    if not limbs:
        return None
    scene = context.scene
    cur = scene.frame_current
    if armature.animation_data is None:
        armature.animation_data_create()
    ad = armature.animation_data
    keep_action = ad.action
    pb = armature.pose.bones
    names = [p.name for p in pb if not is_control(p.name)]
    curves = {f'pose.bones["{pole_name(l)}"]' for l in limbs}
    # An action another rig plays now is that rig's to upgrade (with its own rest).
    others = {o.animation_data.action for o in bpy.data.objects
              if o != armature and o.animation_data is not None and o.animation_data.action is not None}
    actions = [a for a in bpy.data.actions if a not in others
               and any(fc.data_path.rsplit(".", 1)[0] in curves for fc in a.fcurves)]
    # Where the handles and the game bones are now (unkeyed edits included), and on every keyed frame.
    _update(context)
    now = {l: pb[pole_name(l)].head.copy() for l in limbs}
    now_pose = {n: pb[n].matrix.copy() for n in names}
    basis = {p.name: p.matrix_basis.copy() for p in pb}
    plan = []
    for action in actions:
        ad.action = action
        frames = keyed_frames(action)
        heads = {}
        for f in frames:
            scene.frame_set(f)
            heads[f] = ({l: pb[pole_name(l)].head.copy() for l in limbs}, {n: pb[n].matrix.copy() for n in names})
        plan.append((action, heads))
    ad.action = keep_action
    scene.frame_set(cur)
    view = context.view_layer
    keep_active = view.objects.active
    keep_mode = armature.mode
    view.objects.active = armature
    bpy.ops.object.mode_set(mode='EDIT')
    try:
        eb = armature.data.edit_bones
        for limb in limbs:
            _pole_rest(eb[pole_name(limb)], eb[target_name(limb)], eb[knee_of(limb)])
    finally:
        bpy.ops.object.mode_set(mode='POSE' if keep_mode == 'POSE' else 'OBJECT')
        view.objects.active = keep_active
    for limb in limbs:
        _follow(armature, limb)
    worst = (0.0, 0.0)
    for action, heads in plan:
        ad.action = action
        for path in curves:
            for fc in [fc for fc in action.fcurves if fc.data_path.rsplit(".", 1)[0] == path]:
                action.fcurves.remove(fc)
        for f, (poles, _pose) in sorted(heads.items()):
            scene.frame_set(f)
            for limb in limbs:
                _put_pole(context, armature, limb, poles[limb])
                name = pole_name(limb)
                pb[name].keyframe_insert("location", frame=f, group=name)
                pb[name].keyframe_insert("rotation_quaternion", frame=f, group=name)
        for f, (_poles, pose) in sorted(heads.items()):
            scene.frame_set(f)
            worst = _most(worst, _deviation(armature, pose, names))
    ad.action = keep_action
    scene.frame_set(cur)
    for n, m in basis.items():
        if not any(n == pole_name(l) for l in limbs):
            pb[n].matrix_basis = m
    _update(context)
    for limb in limbs:
        _put_pole(context, armature, limb, now[limb])
    now_worst = _deviation(armature, now_pose, names)
    return {"limbs": [l[4] for l in limbs], "actions": [a.name for a in actions],
            "keyed_move_m": worst[0], "keyed_turn_deg": worst[1],
            "now_move_m": now_worst[0], "now_turn_deg": now_worst[1]}


def missing_twists(armature):
    """The limbs whose forearm twist bones have no twist constraint yet (IK added before 2.5.24)."""
    if not has_controls(armature):
        return []
    pb = armature.pose.bones
    out = []
    for limb in limbs_of(armature):
        tw = hand_twists(armature, limb)
        if tw and not all(any(c.name == CONSTRAINT_TWIST for c in pb[n].constraints) for n, _s in tw):
            out.append(limb)
    return out


def missing_own_twists(armature):
    """The limbs whose thigh (IK added before 2.5.40) or upper arm (before 2.5.66) twist bones have
    no twist constraint yet."""
    if not has_controls(armature):
        return []
    pb = armature.pose.bones
    return [limb for limb in limbs_of(armature) if any(
        not any(c.name == CONSTRAINT_TWIST for c in pb[n].constraints) for n, _s in own_twists(armature, limb))]


def upgrade_own_twists(context, armature):
    """Give IK made before 2.5.40 its thigh twist bones, and before 2.5.66 its upper arm ones. This
    is the fix itself, so it changes how they look: on every keyed frame of every animation of the
    rig that keys the handles, each one takes its share of the thigh's or arm's turn and nothing of
    its own (its old turn was the whole turn plus what a game pose left on it, which wrung the hip
    or caved the shoulder in). Their moves keep their own keys. Nothing else moves. Report dict, or None."""
    limbs = missing_own_twists(armature)
    if not limbs:
        return None
    scene = context.scene
    cur = (scene.frame_current, scene.frame_subframe)
    if armature.animation_data is None:
        armature.animation_data_create()
    ad = armature.animation_data
    keep_action = ad.action
    pb = armature.pose.bones
    tw = [n for limb in limbs for n, _s in own_twists(armature, limb)]
    others = {o.animation_data.action for o in bpy.data.objects
              if o != armature and o.animation_data is not None and o.animation_data.action is not None}
    handles = {f'pose.bones["{target_name(l)}"]' for l in limbs_of(armature)}
    actions = [a for a in bpy.data.actions if a not in others
               and any(fc.data_path.rsplit(".", 1)[0] in handles for fc in a.fcurves)]
    rest_turn = {"rotation_quaternion": (1.0, 0.0, 0.0, 0.0), "rotation_euler": (0.0, 0.0, 0.0),
                 "rotation_axis_angle": (0.0, 0.0, 1.0, 0.0)}
    keys = 0
    for action in actions:
        for fc in action.fcurves:
            path = fc.data_path
            if not path.startswith('pose.bones["') or path.split('"')[1] not in tw:
                continue
            prop = path.rsplit(".", 1)[-1]
            if prop not in rest_turn:
                continue
            value = rest_turn[prop][fc.array_index]
            for kp in fc.keyframe_points:
                kp.co[1] = value
                kp.handle_left[1] = kp.handle_right[1] = value
                keys += 1
            fc.update()
    for n in tw:
        pbone = pb[n]
        loc = pbone.location.copy()
        pbone.rotation_mode = 'QUATERNION'
        pbone.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
        pbone.location = loc
    for limb in limbs:
        for n, share in own_twists(armature, limb):
            _twist_one(pb[n], armature, limb, share, True)
    ad.action = keep_action
    scene.frame_set(cur[0], subframe=cur[1])
    _update(context)
    return {"limbs": [l[4] for l in limbs], "thighs": any(thigh_twists(armature, l) for l in limbs),
            "arms": any(arm_twists(armature, l) for l in limbs), "bones": tw, "actions": [a.name for a in actions], "keys": keys,
            "keyed_move_m": 0.0, "keyed_turn_deg": 0.0, "now_move_m": 0.0, "now_turn_deg": 0.0}


def upgrade_twists(context, armature):
    """Give IK made before 2.5.24 its twist bones, keeping every keyed pose of every action that
    keys the handles (the twist bones get matching keys there). Report dict, or None."""
    limbs = missing_twists(armature)
    if not limbs:
        return None
    scene = context.scene
    cur = scene.frame_current
    if armature.animation_data is None:
        armature.animation_data_create()
    ad = armature.animation_data
    keep_action = ad.action
    pb = armature.pose.bones
    tw = [n for limb in limbs for n, _s in twist_bones(armature, limb)]
    names = [p.name for p in pb if not is_control(p.name)]
    handles = {f'pose.bones["{target_name(l)}"]' for l in limbs_of(armature)}
    others = {o.animation_data.action for o in bpy.data.objects
              if o != armature and o.animation_data is not None and o.animation_data.action is not None}
    actions = [a for a in bpy.data.actions if a not in others
               and any(fc.data_path.rsplit(".", 1)[0] in handles for fc in a.fcurves)]
    _update(context)
    now = {n: pb[n].matrix.copy() for n in names}
    basis = {p.name: p.matrix_basis.copy() for p in pb}
    plan = []
    for action in actions:
        ad.action = action
        looks = {}
        for f in keyed_frames(action):
            scene.frame_set(f)
            looks[f] = {n: pb[n].matrix.copy() for n in names}
        plan.append((action, looks))
    ad.action = keep_action
    scene.frame_set(cur)
    for n in tw:
        pb[n].rotation_mode = 'QUATERNION'
    for limb in limbs:
        _twist(armature, limb)
    worst = (0.0, 0.0)
    for action, looks in plan:
        ad.action = action
        for f, want in sorted(looks.items()):
            scene.frame_set(f)
            _fit_twists(context, armature, limbs, want, key_frame=f)
        for f, want in sorted(looks.items()):
            scene.frame_set(f)
            worst = _most(worst, _deviation(armature, want, names))
    ad.action = keep_action
    scene.frame_set(cur)
    for n, m in basis.items():
        pb[n].matrix_basis = m
    _update(context)
    _fit_twists(context, armature, limbs, now)
    now_worst = _deviation(armature, now, names)
    return {"limbs": [l[4] for l in limbs], "bones": tw, "actions": [a.name for a in actions],
            "keyed_move_m": worst[0], "keyed_turn_deg": worst[1],
            "now_move_m": now_worst[0], "now_turn_deg": now_worst[1]}


# --------------------------------------------------------------------------------------------
# Every animation of the rig (2.5.28): the handles are keyed in each, from its own poses
# --------------------------------------------------------------------------------------------

TEMP_PREFIXES = ("SSF_TMP_", "SAF_TMP_")


def has_handle_keys(action):
    """True when the action keys any control bone."""
    return action is not None and any(
        fc.data_path.startswith(f'pose.bones["{CONTROL_PREFIX}') for fc in action.fcurves)


def _moved_by_controls(armature):
    """The game bones the controls move, and every bone above them (keying COM moves the feet)."""
    bones = armature.data.bones
    out = set()
    for n in chain_bones(armature):
        b = bones.get(n)
        while b is not None and b.name not in out:
            out.add(b.name)
            b = b.parent
    return out


def own_actions(context, armature):
    """The animations of the file that belong to this rig and key what the controls move:
    every keyed bone is on the rig, at least one is a limb (or body) bone or above one, it
    is not on another rig, and a name naming an actor (..._f, ..._x2) names this rig's."""
    from . import clipsets
    rig_bones = set(armature.data.bones.keys())
    moved = _moved_by_controls(armature)
    others = {o.animation_data.action for o in bpy.data.objects
              if o.type == 'ARMATURE' and o is not armature and o.animation_data and o.animation_data.action}
    token = None
    top = armature
    while top.parent is not None:
        top = top.parent
    try:
        from . import sets_bl
        token = sets_bl.actor_of(context.scene, top)[0]
    except Exception:
        token = None
    out = []
    for act in bpy.data.actions:
        if act.name.startswith(TEMP_PREFIXES) or act in others:
            continue
        keyed = {fc.data_path.split('"')[1] for fc in act.fcurves if fc.data_path.startswith('pose.bones["')}
        game = {n for n in keyed if not is_control(n)}
        if not keyed or not keyed <= rig_bones:
            continue
        if not (game & moved) and not (keyed - game):
            continue
        actor = clipsets.parse(act.name).actor
        if actor and token and actor != token and act is not _action(armature):
            continue
        out.append(act)
    return out


def key_action(context, armature, action):
    with quiet(), skins_off(armature):
        return _key_action(context, armature, action)


def _key_action(context, armature, action):
    """Key the controls in `action` on each of its keyed frames, from that frame's own plain
    pose, so every keyed frame looks as its keys say. The rig's animation, frame and pose are
    put back. Returns (frames keyed, worst (move m, turn deg))."""
    scene = context.scene
    keep_action = _action(armature)
    keep_frame = (scene.frame_current, scene.frame_subframe)
    pb = armature.pose.bones
    basis_now = {p.name: p.matrix_basis.copy() for p in pb}
    frames = keyed_frames(action)
    worst = (0.0, 0.0)
    made = armature.animation_data is None
    if made:
        armature.animation_data_create()
    armature.animation_data.action = action
    if has_limb_body(armature) and not any(fc.data_path.startswith(f'pose.bones["{BODY}"]') for fc in action.fcurves):
        pb[BODY].matrix_basis = Matrix()   # an animation that never keyed Body: Body at rest
    if has_fingers(armature) and not any(fc.data_path.startswith(f'pose.bones["{FINGERS}"]') for fc in action.fcurves):
        pb[FINGERS].matrix_basis = Matrix()
    try:
        # Every frame's own pose first: match_pose rewrites scale keys when sections are on (2.5.62)
        plain = {}
        for f in frames:
            scene.frame_set(f)
            plain[f] = {p.name: p.matrix_basis.copy() for p in pb if not is_control(p.name)}
        busy = Busy(context, len(frames))
        for f in frames:
            busy.step()
            scene.frame_set(f)
            worst = _most(worst, match_pose(context, armature, plain[f], key_frame=f))
            _stage("key_partial")
        busy.done()
    finally:
        mute(armature, False)
        if made:
            armature.animation_data_clear()
        else:
            armature.animation_data.action = keep_action
        scene.frame_set(keep_frame[0], subframe=keep_frame[1])
        for n, m in basis_now.items():
            pb[n].matrix_basis = m
        _update(context)
    return len(frames), worst


def key_missing(context, armature, skip=()):
    """key_action on every animation of the rig that has no handle keys yet.
    Returns [(action name, frames, (move m, turn deg))]."""
    done = []
    if not has_controls(armature) or _only_this[0]:
        return done
    for act in own_actions(context, armature):
        if act in skip or has_handle_keys(act) or not keyed_frames(act):
            continue
        n, worst = key_action(context, armature, act)
        done.append((act.name, n, worst))
    return done


# --------------------------------------------------------------------------------------------
# Handles keyed with the body (2.5.30): a pose keyed with the IK on is a pose of the handles
# --------------------------------------------------------------------------------------------

_quiet = [0]


class quiet:
    """The tool's own keying: the handler below stays out of it."""

    def __enter__(self):
        _quiet[0] += 1
        return self

    def __exit__(self, *_exc):
        _quiet[0] -= 1
        return False


def handle_names(armature):
    """The control bones he moves (shown): feet, hands, knees, elbows; Body, Head, Tail..."""
    return [b.name for b in armature.data.bones if is_control(b.name) and not b.hide]


def _key_frames_of(action, names):
    out = {}
    for fc in action.fcurves:
        if fc.data_path.startswith('pose.bones["'):
            n = fc.data_path.split('"')[1]
            if n in names:
                out.setdefault(n, set()).update(int(round(k.co.x)) for k in fc.keyframe_points)
    return out


def unkeyed_handle_frames(armature, action=None):
    """Keyed frames of the body the controls move on which some handle has no key: there the
    pose he sees lives only in the handles' unkeyed values. [] when all is keyed."""
    action = action if action is not None else _action(armature)
    if action is None or not has_controls(armature):
        return []
    moved = _moved_by_controls(armature)
    body = _key_frames_of(action, moved)
    frames = set().union(*body.values()) if body else set()
    handles = handle_names(armature)
    keyed = _key_frames_of(action, set(handles))
    return sorted(f for f in frames if any(f not in keyed.get(h, ()) for h in handles))


def key_controls_now(armature, frame):
    """Key every control bone on `frame` with the values it has now (what the view shows)."""
    pb = armature.pose.bones
    with quiet():
        for b in armature.data.bones:
            if is_control(b.name):
                p = pb[b.name]
                p.keyframe_insert("location", frame=frame, group=b.name)
                if p.rotation_mode == 'QUATERNION':
                    p.keyframe_insert("rotation_quaternion", frame=frame, group=b.name)
                if not b.hide:
                    p.keyframe_insert("scale", frame=frame, group=b.name)


def key_handles_as_shown(context, armature):
    """Key the controls on every keyed frame of the animation on the rig, each with what the
    view shows on that frame now. Returns the frames keyed."""
    scene = context.scene
    action = _action(armature)
    if action is None:
        return []
    keep = (scene.frame_current, scene.frame_subframe)
    frames = sorted(set(keyed_frames(action)))
    for f in frames:
        scene.frame_set(f)
        key_controls_now(armature, f)
    scene.frame_set(keep[0], subframe=keep[1])
    return frames


_body_keys = {}      # action pointer -> {frame: keys on the body there}, as last seen


def _body_counts(armature, action):
    moved = _moved_by_controls(armature)
    out = {}
    for fc in action.fcurves:
        if fc.data_path.startswith('pose.bones["') and fc.data_path.split('"')[1] in moved:
            for k in fc.keyframe_points:
                f = int(round(k.co.x))
                out[f] = out.get(f, 0) + 1
    return out


@bpy.app.handlers.persistent
def autokey_handles(scene, depsgraph):
    """When the body of a rig with the IK on gains a key on the current frame (I, auto-keying)
    and a handle has none there, key the handles there too, as they stand. Only a new body key
    on this frame does it: removing curves, the tool's own keying or opening a file do not."""
    try:
        changed = {u.id.original for u in depsgraph.updates if isinstance(u.id, bpy.types.Action)}
    except ReferenceError:
        return
    frame = scene.frame_current
    for obj in scene.objects:
        if obj.type != 'ARMATURE' or obj.animation_data is None:
            continue
        action = obj.animation_data.action
        if action is None or action.name.startswith(TEMP_PREFIXES) or not has_controls(obj):
            continue
        ptr = action.as_pointer()
        if ptr in _body_keys and action not in changed:
            continue
        if _quiet[0]:
            # 2.5.81: the tool's own keying is not counted key by key (every key of a clip keyed on
            # every frame was counted again after each one); the count starts afresh afterwards.
            _body_keys.pop(ptr, None)
            continue
        counts = _body_counts(obj, action)
        before = _body_keys.get(ptr)
        _body_keys[ptr] = counts
        if before is None:
            continue
        if counts.get(frame, 0) > before.get(frame, 0) and frame in unkeyed_handle_frames(obj, action):
            key_controls_now(obj, frame)


@bpy.app.handlers.persistent
def forget_body_keys(*_args):
    _body_keys.clear()


def _linked_bones(armature):
    """Game bones with a Bone Track link (not the IK handles: the IK bake carries those), and
    the physics (TF_) bones above a linked physics bone: a clip that keeps TF_Nipple_L must keep
    TF_Breast_Lower_L, its parent, as posed (2.5.46). Parents first."""
    from . import track_bl
    linked = [pb for pb in armature.pose.bones
              if not is_control(pb.name) and any(c.name == track_bl.TRACK and track_bl.is_active(armature, pb, c)
                                                 for c in pb.constraints)]
    out = []
    for pb in linked:
        chain = [pb.name]
        if pb.name.startswith("TF_"):
            p = pb.parent
            while p is not None and p.name.startswith("TF_"):
                chain.insert(0, p.name)
                p = p.parent
        for n in chain:
            if n not in out:
                out.append(n)
    return out


def linked_physics(armature):
    """The TF_ bones a clip of this rig keeps on purpose: the linked ones and their TF_ parents."""
    return [n for n in _linked_bones(armature) if n.startswith("TF_")] if armature is not None else []


# Tests only (2.5.45): the name of a bake stage to fail at ("key_partial", "key", "sample", "copy", "curves",
# "modes", "mute", "swap"), to prove every way out puts the scene back.
FAIL_AT = [None]


def _stage(name):
    if FAIL_AT[0] == name:
        raise RuntimeError(f"forced bake failure at '{name}' (test)")


class baked_for_export:
    """With IK Legs and Arms on: during the export the rig plays a copy of its action with
    the pose the viewport shows baked into plain keys on every frame, the constraints muted
    and the control bones' curves left out. Everything is put back on exit."""

    def __init__(self, context, armature, tmp_prefix):
        self.context, self.armature, self.tmp = context, armature, tmp_prefix
        from . import track_bl
        track_bl.sync(context.scene)     # 2.5.47: links on only in their own animation
        context.view_layer.update()
        self.ik = has_controls(armature)
        # 2.5.46: a rig with Bone Track links is baked too: a bone moved only by its link (her
        # TF_Nipple_L pulled by the grub's mouth) has no keys, and the glTF export writes only
        # keyed bones.
        self.linked = _linked_bones(armature)
        self.active = (self.ik or bool(self.linked)) and _action(armature) is not None
        self.note = ""
        self.modes = {}

    def __enter__(self):
        _quiet[0] += 1
        try:
            return self._enter()
        except BaseException:
            _quiet[0] -= 1
            raise

    def _enter(self):
        if not self.active:
            return self
        context, armature = self.context, self.armature
        scene = context.scene
        self.cur = (scene.frame_current, scene.frame_subframe)
        self.action = _action(armature)
        self.name = self.action.name
        # 2.5.45: everything the bake may touch is noted first, so any failure on the way in (or
        # any exit) puts the scene back as it was: action and its name, no copy left, rotation
        # modes, the IK and link mutes, the pose and the frame.
        self.copy = self.backup = self.tracks = None
        self.mutes = {(p.name, i): c.mute for p in armature.pose.bones for i, c in enumerate(p.constraints)}
        self.basis = {p.name: p.matrix_basis.copy() for p in armature.pose.bones}
        try:
            self._bake()
        except BaseException:
            self._put_back(failed=True)
            raise
        return self

    def _bake(self):
        context, armature = self.context, self.armature
        scene = context.scene
        if self.ik and not has_handle_keys(self.action) and keyed_frames(self.action):
            # An animation that never had the handles keyed (made before IK was on, or brought
            # in from another file): key them from its own poses so it shows its keys, not the
            # handles where another animation left them. Kept after the export; a copy of the
            # animation as it was is held until the bake is done, for a failure on the way.
            self.backup = self.action.copy()
            self.backup.name = self.tmp + "IK_was_" + self.name
            n, worst = key_action(context, armature, self.action)
            self.note += (f" (IK handles keyed in '{self.name}' from its own keys on its {n} keyed "
                          f"frame(s), {worst[0] * 1000:.2f} mm)")
        _stage("key")
        start, end = self.action.frame_range
        frames = list(range(int(math.floor(start)), int(math.ceil(end)) + 1))
        names = list(dict.fromkeys((list(chain_bones(armature)) if self.ik else []) + self.linked))
        baked = {}
        for f in frames:
            scene.frame_set(f)
            baked[f] = visual_locals(context, armature, names)
            _stage("sample")
        copy = self.copy = self.action.copy()
        self.action.name = self.tmp + "IK_" + self.name
        copy.name = self.name
        _stage("copy")
        for fc in list(copy.fcurves):
            path = fc.data_path
            if path.startswith(f'pose.bones["{CONTROL_PREFIX}'):
                copy.fcurves.remove(fc)
            elif path.startswith('pose.bones["') and path.split('"')[1] in names and \
                    path.rsplit(".", 1)[-1] in ("location", "rotation_quaternion", "rotation_euler",
                                                "rotation_axis_angle", "scale"):
                copy.fcurves.remove(fc)
        for n in names:
            curves = {("location", i): copy.fcurves.new(f'pose.bones["{n}"].location', index=i, action_group=n)
                      for i in range(3)}
            curves.update({("rotation_quaternion", i): copy.fcurves.new(
                f'pose.bones["{n}"].rotation_quaternion', index=i, action_group=n) for i in range(4)})
            curves.update({("scale", i): copy.fcurves.new(
                f'pose.bones["{n}"].scale', index=i, action_group=n) for i in range(3)})
            for c in curves.values():
                c.keyframe_points.add(len(frames))
            prev = None
            for k, f in enumerate(frames):
                loc, rot, scale = baked[f][n].decompose()
                if prev is not None and rot.dot(prev) < 0:
                    rot.negate()
                prev = rot
                for i in range(3):
                    curves[("scale", i)].keyframe_points[k].co = (f, scale[i])
                for i in range(3):
                    curves[("location", i)].keyframe_points[k].co = (f, loc[i])
                for i in range(4):
                    curves[("rotation_quaternion", i)].keyframe_points[k].co = (f, rot[i])
            for c in curves.values():
                for kp in c.keyframe_points:
                    kp.interpolation = 'LINEAR'
                c.update()
            _stage("curves")
            pbone = armature.pose.bones[n]
            self.modes.setdefault(n, pbone.rotation_mode)
            pbone.rotation_mode = 'QUATERNION'
            _stage("modes")
        mute(armature, True, body=True)
        from . import track_bl
        self.tracks = track_bl.muted_for_bake(armature, names).__enter__()   # 2.5.43: baked in already
        _stage("mute")
        armature.animation_data.action = copy
        scene.frame_set(self.cur[0], subframe=self.cur[1])
        _stage("swap")
        from . import bodyrig
        what = []
        if self.ik:
            what.append('IK Body Curve' if bodyrig.is_body(armature) else 'IK Legs and Arms')
        if self.linked:
            what.append(f"Bone Track on {', '.join(self.linked[:3])}{'...' if len(self.linked) > 3 else ''}")
        self.note += f" ({' and '.join(what)} baked into plain keys on {len(frames)} frames for the clip; the .blend keeps the controls)"

    def _put_back(self, failed):
        """Undo the bake, whatever stage it reached. failed: the bake itself failed, so the
        handle keys it added are taken back too. Otherwise the copy of the animation as it was
        is held until settle() says whether the clip was written (2.5.50).
        2.5.50: every step runs even when one fails; the first error is raised at the end."""
        armature, scene = self.armature, self.context.scene
        errors = []

        def step(fn):
            try:
                _stage("put_" + fn.__name__)
                fn()
            except BaseException as err:   # noqa: BLE001 - collected, raised after the rest ran
                errors.append(err)

        def action():
            if armature.animation_data is not None:
                armature.animation_data.action = self.action

        def copy():
            if self.copy is not None:
                bpy.data.actions.remove(self.copy)
                self.copy = None

        def name():
            self.action.name = self.name

        def backup():
            if failed:
                self.settle(False)

        def modes():
            for n, mode in self.modes.items():
                armature.pose.bones[n].rotation_mode = mode

        def tracks():
            if self.tracks is not None:
                t, self.tracks = self.tracks, None
                t.__exit__()

        def mutes():
            for p in armature.pose.bones:
                for i, c in enumerate(p.constraints):
                    was = self.mutes.get((p.name, i))
                    if was is not None and c.mute != was:
                        c.mute = was

        def pose():
            for n, m in self.basis.items():
                pb = armature.pose.bones.get(n)
                if pb is not None:
                    pb.matrix_basis = m

        def frame():
            scene.frame_set(self.cur[0], subframe=self.cur[1])

        for fn in (action, copy, name, backup, modes, tracks, mutes, pose, frame):
            step(fn)
        if errors:
            raise errors[0]

    def settle(self, written):
        """After the clip: written, the handle keys the bake added stay and the held copy goes;
        not written (export or clip check failed), the animation is put back as it was."""
        if not self.active or getattr(self, "backup", None) is None:
            return
        armature = self.armature
        if written:
            bpy.data.actions.remove(self.backup)
        else:
            # 2.5.51: the restored animation keeps its shield (a copy does not carry it for sure)
            shield = self.action.use_fake_user
            self.action.user_remap(self.backup)
            bpy.data.actions.remove(self.action)
            if self.backup.use_fake_user != shield:
                self.backup.use_fake_user = shield
            self.action = self.backup
            self.action.name = self.name
            if armature.animation_data is not None and armature.animation_data.action is not self.action:
                armature.animation_data.action = self.action
            # The pose shown was evaluated from the keyed copy: back to the pose from before
            # the bake, then the frame from his own animation.
            for n, m in self.basis.items():
                pb = armature.pose.bones.get(n)
                if pb is not None:
                    pb.matrix_basis = m
            self.context.scene.frame_set(self.cur[0], subframe=self.cur[1])
        self.backup = None

    def __exit__(self, exc_type, *_exc):
        _quiet[0] -= 1
        if not self.active:
            return False
        self._put_back(failed=exc_type is not None)
        return False
