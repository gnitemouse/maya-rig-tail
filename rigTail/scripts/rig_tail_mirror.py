'''
# rig_tail_mirror.py
author: Daisy Jane @gnitemouse

Makes a left and right pair of tails move together the way MIRROR_BEHAVIOR
says.

This header is a guide to the module. It starts with the calls, explains
why signs are needed, and lists what to watch for. For what each behavior
does, see Mirror behavior in rig_tail_documentation.md.

USING IT

    The build calls this module. Code that connects a dial to a joint
    multiplies the value by a sign for each axis:

        import rig_tail_mirror as rt_mirror
        signs = rt_mirror.rotation_signs(rigname)       # {'X': 1.0, ...}
        slide = rt_mirror.translation_signs(rigname)[rt_mirror.aim_axis()]

    Use rotation_signs for a dial that turns a joint, and
    translation_signs for one that slides it. All signs are 1.0 for a
    center tail, a tail with no partner, and the source side of a pair.

WHY SIGNS ARE NEEDED

    1. Compare each axis of a joint with the mirror image of its partner's
       axis. Write + if they point the same way and - if they point
       opposite ways.
    2. A rotation about an axis mirrors when the axis is -. A translation
       along it mirrors when the axis is +.
    3. A mirror image is left-handed, and a joint can't be. So the number
       of - axes is always odd: one or three.
    4. Of the three rotations and three translations, exactly three mirror
       by themselves. The behavior chooses which ones:

           behavior    aim roll up   rotations   translations
           mirror       -   -   -    all         none
           symmetric    +   +   -    up          aim, roll
           parallel     +   -   +    roll        aim, up

    5. The dials that don't agree get a sign of -1 on the way in.

    'mirror' is the default because the rig is posed with rotations: curl,
    wave, noise, twist, roll and the FK controls. Offset is the one dial it
    needs a sign for. It is the same as Maya's mirrorJoint
    -mirrorBehavior.

HOW CONTROLS ARE MIRRORED

    A sign works for a dial but not for a control, because the handles have
    to point where the control moves. Its frame changes instead:

    - control_signs gives an FK control the signs of its joint, and
      mirrored_matrix turns the control with them. 'parallel' would need a
      left-handed frame, so its controls are left as they are.
    - The SplineIK, IK and Float controls are in rows with their own frame.
      spline_up_vector gives them an up direction inside the symmetry
      plane, and flip_control_aim makes the mirrored side aim back up the
      row.

THINGS TO WATCH FOR

    Everything is measured from the joints, never read from
    MIRROR_BEHAVIOR. The setting says what the next Mirror Orient will do,
    and the joints may still be the way an earlier one left them. The rig
    comes out right in both cases, and aim_reversed logs the difference.

    Under 'mirror' the aim of the mirrored side points back up its chain.
    The advanced twist of the spline IK has to be told
    (rig_tail_stretch.build_advanced_twist).

    Don't get translation signs by negating rotation signs. A tail with no
    partner has no signs for either.

    The measurements are kept for one build. rig_tail_cleanup clears them
    with clear_sign_cache.

Functions:
    rotation_signs: a sign for a rotation about each axis
    translation_signs: a sign for a translation along each axis
    control_signs: the signs for a mirrored FK control, or None
    mirrored_matrix: a node's world matrix with its axes signed
    spline_up_vector: the up direction of the IK control rows
    flip_control_aim: whether a tail's IK control rows aim back up the row
    aim_axis: the aim axis, as a key into the signs
    aim_reversed: whether a tail's joints aim back up the chain
    behavior: the behavior in use, checked
    clear_sign_cache: measure the joints again at the next call
'''

import math
import maya.cmds as cmds
from logger_config import logger_setup
import rig_tail_constants as rt_constants
import rig_tail_naming as rt_naming
import rig_tail_restpose as rt_rest

logger = logger_setup(__name__)

# Sign the dials so an L/R pair obeys MIRROR_BEHAVIOR on all three axes.
# Off drives every part's own axes raw, which mirrors on one axis only.
MIRROR_SLIDERS = True

# Stand the mirrored side's controls in a frame that poses the pair as
# mirror images, rather than one facing its own joints. Off for a rig whose
# controls are keyed per side and must not change meaning.
MIRROR_CONTROLS = True

# Below this |cos| a target axis is not a mirror of its partner's at all,
# and no sign would make the two read as one motion, so it is left alone.
MIRROR_TOLERANCE = 0.5

# Every axis raw. Returned whole, so callers may not mutate it.
NO_MIRROR = {'X': 1.0, 'Y': 1.0, 'Z': 1.0}

# rigname -> the cosines _axis_cosines measures, for the current build.
# Safe to hold because _axis_rows reads the captured REST matrix, so the
# answer does not depend on when in the build it is asked. Worth holding
# because every control and every effect asks for it separately, at two
# Maya commands per joint per side.
_COSINE_CACHE = {}

# 'mirror' is the default because it mirrors all three ROTATIONS, and every
# gizmo and dial in this rig but offset is posed by rotation.
BEHAVIORS = ('mirror', 'symmetric', 'parallel')
BEHAVIOR_DEFAULT = 'mirror'


def rotation_signs(rigname):
    '''
    Per-axis sign that makes a ROTATION about each of this part's local
    axes agree with MIRROR_BEHAVIOR against its L/R partner.

    Only the target side of a pair is signed, the side that is NOT
    rt_constants.MIRROR_SOURCE_SIDE. A center part, an unpaired part and
    the source side all come back unsigned.

    Arguments
        rigname (str): Name of rig component

    Return
        dict: {'X': sign, 'Y': sign, 'Z': sign}, each +1.0 or -1.0
    '''
    return _signs(rigname, rotation=True)


def clear_sign_cache():
    """
    Drop every memoized axis measurement, so the next read re-measures the
    skeleton.

    Called at the start of each cleanup, alongside the control cache: the
    cache must never outlive the skeleton it was measured from, and Setup
    can re-orient a chain between two builds of one session.
    """
    _COSINE_CACHE.clear()


def _axis_cosines(rigname):
    """
    Mean cos between each of this part's local axes and the reflection of
    its L/R partner's matching axis, over the whole chain.

    Memoized per rig part for the current build; clear_sign_cache drops it.

    Every answer here is built on this measurement: -1 is a '-' axis in the
    header's table, +1 a '+' one. It is averaged over the chain because one
    joint can be off, such as a hand-tweaked tip or an un-oriented base.

    Arguments
        rigname (str): Name of rig component

    Return
        dict or None: {'X','Y','Z'} mean cosines, or None when this part
            has no partner to be measured against
    """
    if rigname in _COSINE_CACHE:
        cached = _COSINE_CACHE[rigname]
        return dict(cached) if cached else None
    cosines = _measure_axis_cosines(rigname)
    _COSINE_CACHE[rigname] = cosines
    return dict(cosines) if cosines else None


def _measure_axis_cosines(rigname):
    """
    The measurement behind _axis_cosines, run once per part per build.

    Arguments
        rigname (str): Name of rig component

    Return
        dict or None: as _axis_cosines
    """
    partner = rt_naming.mirror_partner(rigname)
    if not partner:
        return None

    src = rt_constants.JOINTS_BN.get(partner) or []
    tgt = rt_constants.JOINTS_BN.get(rigname) or []
    if not src or not tgt:
        # Reachable only for a partner never detected this session. Worth
        # saying out loud: this side builds unsigned while the partner keeps
        # whatever its own build gave it, so the pair stops matching.
        logger.warning(f'{rigname}: Mirror: no BN chain for {partner}, '
                       'leaving the dials unsigned - run Setup so both '
                       'sides of the pair are detected')
        return None

    keep = {'x': 0, 'y': 1, 'z': 2}.get(
        str(rt_constants.MIRROR_AXIS).lower(), 0)
    cosines = {'X': 0.0, 'Y': 0.0, 'Z': 0.0}
    # Only joints both chains have and the scene still holds: a stale
    # JOINTS_BN entry must not take the build down over a sign
    pairs = [(a, b) for a, b in zip(src, tgt)
             if cmds.objExists(a) and cmds.objExists(b)]
    if not pairs:
        logger.warning(f'{rigname}: Mirror: no joints in common with '
                       f'{partner}, leaving the dials unsigned')
        return None
    for src_jnt, tgt_jnt in pairs:
        src_rows = _axis_rows(src_jnt)
        tgt_rows = _axis_rows(tgt_jnt)
        for row, axis in enumerate('XYZ'):
            reflected = [(-v if i == keep else v)
                         for i, v in enumerate(src_rows[row])]
            cosines[axis] += sum(reflected[i] * tgt_rows[row][i]
                                 for i in range(3))
    for axis in cosines:
        cosines[axis] /= len(pairs)
    return cosines


def _signs(rigname, rotation):
    """
    The sign rule behind rotation_signs and translation_signs.

    One body for both, so that they agree on 'nothing to mirror'. An
    unpaired part, a center part and the source side come back UNSIGNED for
    a translation as well as for a rotation. That is why neither may be
    derived by negating the other.

    Arguments
        rigname (str): Name of rig component
        rotation (bool): True for a rotation about each axis, False for a
            translation along it (the opposite mirror rule)

    Return
        dict: {'X': sign, 'Y': sign, 'Z': sign}, each +1.0 or -1.0
    """
    if not MIRROR_SLIDERS:
        return dict(NO_MIRROR)
    cosines = _axis_cosines(rigname)
    if cosines is None:
        return dict(NO_MIRROR)
    partner = rt_naming.mirror_partner(rigname)

    # 'mirror' and 'symmetric' both ask for mirror images and differ only
    # in which axes manage it unaided; 'parallel' asks for the opposite
    want_mirror = behavior() != 'parallel'
    signs = dict(NO_MIRROR)
    for axis, cos in cosines.items():
        if abs(cos) < MIRROR_TOLERANCE:
            logger.warning(f'{rigname}: Mirror: the {axis} axis is not a '
                           f'mirror of {partner} (cos {cos:+.2f}), leaving '
                           'it unsigned - re-run Setup Mirror Orient on the '
                           'pair')
            continue
        # Negate whichever axis does not already do what was asked for
        mirrors_now = (cos < 0) if rotation else (cos > 0)
        signs[axis] = 1.0 if mirrors_now == want_mirror else -1.0

    flipped = ''.join(a for a in 'XYZ' if signs[a] < 0)
    kind = 'rotation' if rotation else 'translation'
    logger.debug(f'{rigname}: Mirror of {partner} ({behavior()}, {kind}): '
                 f'{"negating " + flipped if flipped else "nothing to negate"}')
    return signs


def translation_signs(rigname):
    '''
    Per-axis sign for a TRANSLATION along each of this part's local axes.

    A rotation about a local axis mirrors when that axis points AGAINST
    the reflection of its partner's; a translation along one mirrors when
    it points ALONG it. A dial that slides a joint asks for these and never
    for rotation_signs negated. The two agree on a mirrored part and differ
    on every part that has nothing to mirror.

    Arguments
        rigname (str): Name of rig component

    Return
        dict: {'X': sign, 'Y': sign, 'Z': sign}, each +1.0 or -1.0
    '''
    return _signs(rigname, rotation=False)


def control_signs(rigname):
    '''
    Signs for a behavior-mirrored CONTROL, or None when there is no such
    frame to build.

    A control is posed by dragging a gizmo, so its axes must point where
    its motion goes. The joints turn about sign_k * J_k, and so must the
    control's own axis k. The control frame is therefore the joint frame
    with each axis scaled by its sign. The three signs must multiply to +1
    to keep that frame right-handed:

        'mirror'    -aim -roll -up  none negated: the joints already are it
        'symmetric' +aim +roll -up  two negated (+1)  -> buildable
        'parallel'  +aim -roll +up  one negated (-1)  -> left-handed, None

    'parallel' asks all three axes to move the pair the same way round the
    world, and a right-handed frame can do that on two at most. The dials
    still follow it.

    Arguments
        rigname (str): Name of rig component

    Return
        dict or None: {'X','Y','Z'} signs, or None when the part takes no
            control mirror (unpaired, source side, MIRROR_CONTROLS off, or
            a behavior with no right-handed control frame)
    '''
    if not MIRROR_CONTROLS:
        return None
    signs = rotation_signs(rigname)
    if signs['X'] * signs['Y'] * signs['Z'] < 0:
        logger.debug(f'{rigname}: Mirror: no right-handed control frame '
                     f"under '{behavior()}', leaving the controls as built")
        return None
    if all(sign > 0 for sign in signs.values()):
        return None      # nothing to mirror: source side, or unpaired
    return signs


def mirrored_matrix(node, signs):
    '''
    A node's world matrix with each axis scaled by its sign: the frame of a
    behavior-mirrored control, over the joint it belongs to.

    Position is untouched. Returned as the flat 16 floats cmds.xform takes,
    so the caller writes it ABSOLUTELY. A rebuild then gives the same frame
    instead of flipping it back, and a nested control doesn't add its
    parents' flips to its own.

    Arguments
        node (str): Node whose world frame is the starting point
        signs (dict): Per-axis signs from control_signs

    Return
        list: 16 floats, row-major, ready for cmds.xform(ws=True, m=...)
    '''
    m = list(cmds.xform(node, q=True, ws=True, matrix=True))
    for row, axis in enumerate('XYZ'):
        sign = signs[axis]
        for col in range(3):
            m[row * 4 + col] *= sign
    return m


def spline_up_vector():
    '''
    World up vector the spline control rows roll toward, lying IN the
    symmetry plane.

    It is a world axis and not the basectrl's Z. That one comes from the
    JOINTS, and the control frames would then depend on MIRROR_BEHAVIOR.

    The plane's own normal is refused. With it the up is negated, and with
    the aim reversed as well, all three axes are. No translation would
    mirror then, which is the worst answer for a control posed by dragging.
    flip_control_aim returns False in that case.

    Return
        list or None: unit world vector, or None when no axis is usable
            (the caller then keeps the basectrl-derived reference)
    '''
    axes = {'x': [1.0, 0.0, 0.0], 'y': [0.0, 1.0, 0.0], 'z': [0.0, 0.0, 1.0]}
    up = str(rt_constants.ORIENT_UP_AXIS).strip().lower()
    plane_normal = str(rt_constants.MIRROR_AXIS).strip().lower()
    if up not in axes:
        logger.warning(f"Mirror: unusable ORIENT_UP_AXIS '{up}' for the "
                       'spline control up reference')
        return None
    if up == plane_normal:
        logger.warning(f"Mirror: ORIENT_UP_AXIS '{up}' is the symmetry "
                       f"plane's own normal (MIRROR_AXIS '{plane_normal}'), "
                       'so it cannot be the spline control up reference - '
                       'the two sides would not resolve against the same '
                       'vector. Falling back to the base control.')
        return None
    return axes[up]


def flip_control_aim(rigname):
    '''
    Whether this part's spline controls should aim BACKWARDS up their row.

    With an in-plane up vector, both sides' aim and up mirror, and the
    negation falls on the roll axis. One of the two axes an animator drags
    ACROSS the tail would then not mirror. Reversing the aim moves the
    negation there, so BOTH axes that bend the curve mirror and only the
    slide along the tail doesn't.

    The caller negates the constraint's aim vector. Turning the frame
    afterwards would flip it back at every rebuild.

    False without an in-plane up vector (spline_up_vector), where reversing
    the aim would negate all three axes and mirror nothing.

    Arguments
        rigname (str): Name of rig component

    Return
        bool: True on the mirrored side of a pair, when MIRROR_CONTROLS is on
    '''
    return (MIRROR_CONTROLS
            and spline_up_vector() is not None
            and bool(rt_naming.mirror_partner(rigname)))


def aim_axis():
    '''
    The chain's aim axis as a key into the signs dicts ('X', 'Y' or 'Z').

    ORIENT_AIM_AXIS is stored lower case; the signs are keyed upper. None
    when the setting is not a recognized axis, which is the caller's cue to
    skip signing rather than guess.

    Return
        str or None: 'X' | 'Y' | 'Z', or None when the setting is unusable
    '''
    axis = str(rt_constants.ORIENT_AIM_AXIS).strip().lower()
    return axis.upper() if axis in ('x', 'y', 'z') else None


def behavior():
    '''
    The mirror convention the dials should land on.

    Same validation and fallback as rig_tail_setup's own reader, kept here
    rather than imported: that one is private to the Setup phase, and
    rig_tail_setup.py is an optional install the build cannot depend on.

    Return
        str: 'mirror', 'symmetric' or 'parallel'
    '''
    value = str(rt_constants.MIRROR_BEHAVIOR)
    value = value.strip().lower()
    if value not in BEHAVIORS:
        logger.warning(f"Mirror: unknown MIRROR_BEHAVIOR '{value}', "
                       f"using '{BEHAVIOR_DEFAULT}'")
        return BEHAVIOR_DEFAULT
    return value


def aim_reversed(rigname):
    '''
    Whether this part's joints aim back UP their own chain.

    Measured off the skeleton, not read from MIRROR_BEHAVIOR: the setting
    describes what the next Mirror Orient will do, and a config and a
    skeleton can disagree. Anything that takes the aim to run from parent
    to child has to ask. The spline IK's advanced twist gets a negative
    forward axis, and a slide along the aim reverses.

    Only the mirrored side of a pair can answer True; the source side is
    the authored one and is never reversed.

    Arguments
        rigname (str): Name of rig component

    Return
        bool: True when the aim runs from child to parent on this part
    '''
    cosines = _axis_cosines(rigname)
    axis = aim_axis()
    if cosines is None or axis is None:
        return False
    reversed_aim = cosines[axis] < -MIRROR_TOLERANCE
    # A disagreement means a Mirror Orient re-run would change the
    # convention under the rig, so it is worth saying
    if reversed_aim != (behavior() == 'mirror'):
        logger.info(f'{rigname}: Mirror: the skeleton is'
                    f'{"" if reversed_aim else " not"} aim-reversed, but '
                    f"MIRROR_BEHAVIOR says '{behavior()}'. Building for the "
                    'skeleton; re-run Setup Mirror Orient to move it.')
    return reversed_aim


def _axis_rows(node):
    '''
    A node's three local axes (X/Y/Z) as unit world vectors, from its
    stored REST pose when it has one.

    Rest, not live, because this is called DURING the build.
    rig_tail_matrix zeroes every BN joint partway through and rebuilds the
    network under it, so a live world matrix could be from the middle of
    that. The rest matrix is captured at build start, before anything
    moves.

    Normalized so the cosines are comparable between joints: a joint
    carrying scale (the squash network drives BN scaleY/Z) would otherwise
    weigh more than its neighbours.
    '''
    m = None
    if cmds.attributeQuery(rt_rest.REST_ATTR, node=node, exists=True):
        m = cmds.getAttr(f'{node}.{rt_rest.REST_ATTR}')
        # Some callers read a matrix attribute back as [[16 floats]]
        if m and isinstance(m[0], (list, tuple)):
            m = list(m[0])
    if not m or len(m) != 16:
        m = cmds.xform(node, q=True, ws=True, matrix=True)
    rows = ([m[0], m[1], m[2]],
            [m[4], m[5], m[6]],
            [m[8], m[9], m[10]])
    unit = []
    for row in rows:
        length = math.sqrt(sum(v * v for v in row))
        unit.append([v / length for v in row] if length > 1e-9 else row)
    return unit
