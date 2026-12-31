'''
# rig_tail_matchpose_test.py
author: Daisy Jane @gnitemouse

Tests for pose matching (rig_tail_matchpose): the joints have to stay where
they are when a tail is matched and switched to another mode.

USING IT

        import rig_tail_matchpose_test as rt_matchpose_test
        rt_matchpose_test.run_all()              # builds its own rigs
        rt_matchpose_test.test_undo(rig)         # one test, on a RigPart

    run_all opens a new scene. Without the Maya window, run the tests with
    the suite script, from the repo folder:

        rigTail/test/run_suite.ps1 -Version 2024 -Tests matchpose -Out <folder>

WHAT IS EXACT

    These have to keep the joints within POS_TOL, ROT_TOL and SCALE_TOL:

    Between SplineIK, IK and Float
        All three move the same clusters, so the matcher only has to put
        those back. Into SplineIK this needs one main control for each
        cluster. With another NUM_CTRL_IK these cases are skipped.
    From Float into FK, with Indiv FK
        A control for each joint can hold any bend. FK can't move the root
        joint, so the first Float control stays at rest. test_fk_length
        repeats it with the tail stretched and squashed.

    Each pair is matched there and back. Control values are compared only
    when the way back is into Float. The other modes can hold one pose with
    different values.

WHAT IS A FIT

    These have to stay within a budget, which is set beside each test:

    From FK into the IK modes (test_fit_directions)
    Into FK without Indiv FK (test_variable_fk), and the same on a long tail
    (test_long_tail)

WHAT ELSE IS TESTED

    Tails that share a stretch attribute. The matcher sets it only if every
    tail that uses it needs the same value (test_shared_length). Switching one
    tail never switches another (test_shared_switch). Two characters can each
    have a tail of the same name (test_repeated_names).

    The reason can_match gives for a fitted match counts the curve points on
    the rig itself (test_fit_reason).

    A mode switch that can't be set refuses the match before anything
    changes (test_stuck_switch). Any other channel that can't be set is left
    out, and the rest of the match goes on (test_driven_channels). So does
    a tail that can't be switched to Base for its length
    (test_stuck_length).

    A match that sets keys leaves every frame before it as it was
    (test_motion_before), and so does one on a referenced rig
    (test_motion_before_reference). If the switch is keyed to another mode
    later on, the tail holds the match up to there and is as it was from
    there on (test_next_mode). A match also leaves the frames of an earlier
    match alone (test_later_match). Switching Inherit, once it has keys,
    leaves the frames before it alone in the same way (test_switch_inherit).

    The modes don't agree exactly at rest. test_rest_agreement checks that
    the difference stays small (REST_POS, REST_ROT).

    test_pose_sensitivity checks that the test poses move the joints far
    more than POS_TOL when a tail is switched without a match. A matcher
    that does nothing can't pass.

Functions:
    run_all: every test, with a summary
    check_direction: one match from a mode to another, there and back
    pose_ik_family: a test pose for an IK mode
    pose_float_unstretched: a Float pose at the tail's rest length
    pose_float_stretched: a Float pose at another length
    pose_fk: a test pose for FK
    test_*: one test each. The docstring says what it checks.
'''

import itertools
import math
import os
import random
import tempfile
import time

import maya.cmds as cmds
import maya.api.OpenMaya as om

import rig_tail_build_test as rt_build_test
import rig_tail_meta as rt_meta
import rig_tail_test_fixture as rt_fixture

POS_TOL = 1e-3
ROT_TOL = 0.01
SCALE_TOL = 1e-4
CTRL_TOL = 1e-4

# How far the modes may disagree at rest on a raw switch and still show no
# pop: a tenth of a millimeter and half a degree, in a centimeter scene
REST_POS = 1e-2
REST_ROT = 0.5

# A pose that a raw switch moves by less than this much is too small to
# tell a working matcher from a missing one
SENSITIVITY = 10 * POS_TOL

SEEDS = (1, 2, 3)

# Budget for the fitted directions, per kind of FK pose: worst joint's
# position as a fraction of the tail's length, bend and twist in degrees.
# About 1.5 times what the fixture measures (smooth 0.24%, 2.9, 1.9;
# noisy 1.6%, 13.6, 10.8), so a regression in the solver shows while the
# noise floor of a kinked pose does not
FIT_BUDGET = {'smooth': (0.004, 4.5, 3.0),
              'noisy': (0.025, 20.0, 16.0),
              'stretched': (0.004, 4.5, 3.0)}

# Into variable FK, on a rig without Indiv FK (test_variable_fk), by case
# and fit_layout; again about 1.5 times what the fixture measures
# (float 3.5%, 13.1, 10.6 rotating only, 1.2%, 7.5, 5.2 with the layout;
# round trip 0.14%, 1.1, 0.9 and 0.18%, 2.1, 1.6)
VAR_FK_BUDGET = {('float', False): (0.055, 20.0, 16.0),
                 ('float', True): (0.02, 11.0, 8.0),
                 ('stretched', False): (0.055, 20.0, 16.0),
                 ('stretched', True): (0.03, 11.0, 8.0),
                 ('round trip', False): (0.0025, 2.0, 1.5),
                 ('round trip', True): (0.003, 3.0, 2.5),
                 ('narrow', False): (0.08, 20.0, 21.0),
                 ('narrow', True): (0.02, 11.0, 8.0)}
# The stretched Float poses, the narrowed falloff, and how far the FK
# chain's length may end from the pose's, as a fraction of it
VAR_FK_STRETCH = 1.08
VAR_FK_NARROW = 1.0
VAR_FK_LENGTH = 1e-3

# test_fk_length and test_shared_length: Float poses this many times their
# rest length, inside the stretch clamp
LENGTH_STRETCHES = (1.08, 0.94)

# test_long_tail: a tail as long as the squid's, the variable FK poses it
# must find again (each control's rotation; the running sums add up to
# 360 degrees) and the Float arcs it must hold the shape of, in half turns.
# Budgets as above; the large poses are found exactly. A stretched arc
# keeps its bend (0.01 degrees) but not all its twist (7 to 17 degrees):
# the spline twists a curled tail in a way three falloffs cannot share
# out, more iterations change nothing. Its tip lands short or long by the
# stretch (6 to 11%), which is not held to a budget
LONG_TAIL_JOINTS = 49
LONG_TAIL_POSES = (((0, 0, 60), (0, 0, 60), (0, 0, 60)),
                   ((20, 30, 90), (-10, 40, 120), (30, -20, 150)),
                   ((0, 0, 120), (0, 0, 120), (0, 0, 120)),
                   ((-40, 20, 60), (60, -30, 80), (-20, 50, -90)))
LONG_TAIL_CURLS = (0.5, 1.0, 1.5)
LONG_TAIL_BUDGET = {'large': (1e-4, ROT_TOL, ROT_TOL),
                    'stretched': (0.05, 1.0, 25.0)}

IK_FAMILY = ('spline', 'ik', 'float')


def _matcher():
    try:
        import rig_tail_matchpose
        return rig_tail_matchpose
    except ImportError:
        return None


def _within(err):
    return (err['pos'] <= POS_TOL and err['rot'] <= ROT_TOL
            and err['scale'] <= SCALE_TOL)


def _fmt(err):
    return f"pos {err['pos']:.2e}  rot {err['rot']:.2e}  scale {err['scale']:.2e}"


# POSES ================================================================

def _segment(rig):
    pts = [cmds.xform(j, q=True, ws=True, t=True) for j in rig.bn_joints]
    total = sum(sum((b[i] - a[i]) ** 2 for i in range(3)) ** 0.5
                for a, b in zip(pts, pts[1:]))
    return total / max(len(pts) - 1, 1)


def _jitter(ctrl, rng, move, turn):
    '''Random values on a control's own keyable translate and rotate.'''
    for attr in cmds.listAttr(ctrl, k=True) or []:
        plug = f'{ctrl}.{attr}'
        if cmds.getAttr(plug, lock=True):
            continue
        if attr.startswith('translate') and move:
            cmds.setAttr(plug, rng.uniform(-move, move))
        elif attr.startswith('rotate') and turn:
            cmds.setAttr(plug, rng.uniform(-turn, turn))


def _set_dial(rig, attr, value):
    plug = f'{rig.basectrl}.{attr}'
    if cmds.attributeQuery(attr, n=rig.basectrl, ex=True) \
            and not cmds.listConnections(plug, s=True, d=False):
        cmds.setAttr(plug, value)


def pose_ik_family(rig, kind, seed):
    '''
    A random pose in one IK-family mode, with the shared parts randomized
    too: the base control, the twist, roll and stretch attributes, and the
    up-vector pair. Shared parts are the same in every IK mode, so they
    test that the matcher leaves them alone rather than that it moves them.
    '''
    rng = random.Random(seed)
    seg = _segment(rig)
    _jitter(rig.basectrl, rng, seg, 20)
    for attr, span in (('twist', 40), ('roll', 25), ('stretch', 2)):
        _set_dial(rig, attr, rng.uniform(-span, span))
    controls = {'spline': rig.spline_ctrls, 'ik': rig.ik_ctrls,
                'float': rig.float_ctrls}[kind]
    for ctrl in controls:
        _jitter(ctrl, rng, 0.6 * seg, 25)
    for ctrl in rig.upvec_ctrls:
        _jitter(ctrl, rng, 0.2 * seg, 20)


def _ik_length(rig):
    pts = [cmds.xform(j, q=True, ws=True, t=True) for j in rig.ik_joints]
    return sum(sum((b[i] - a[i]) ** 2 for i in range(3)) ** 0.5
               for a, b in zip(pts, pts[1:]))


def pose_float_unstretched(rig, seed, passes=8):
    '''
    A Float pose FK can reproduce exactly: the first control at rest, every
    other one moved, then the whole row scaled about the first until the
    IK chain is back at its rest length. Bone lengths in IK follow the
    curve's length, so a chain at rest length is a chain with rest bones.
    '''
    return pose_float_stretched(rig, seed, 1.0, passes)


def pose_float_stretched(rig, seed, stretch, passes=8):
    '''
    As pose_float_unstretched, but with the row scaled until the IK chain
    is stretch times its rest length. The spline spreads a stretch evenly
    over the bones, so FK holds the pose exactly once its stretch attribute
    gives it the same length.
    '''
    rng = random.Random(seed)
    seg = _segment(rig)
    rt_fixture.evaluate()
    rest = _ik_length(rig)
    floats = rig.float_ctrls
    for ctrl in floats[1:]:
        _jitter(ctrl, rng, 0.6 * seg, 0)
    for ctrl in rig.upvec_ctrls:
        _jitter(ctrl, rng, 0, 15)
    anchor = cmds.xform(floats[0], q=True, ws=True, t=True)
    for _ in range(passes):
        rt_fixture.evaluate()
        ratio = _ik_length(rig) / rest / stretch
        if abs(ratio - 1.0) < 1e-9:
            break
        for ctrl in floats[1:]:
            p = cmds.xform(ctrl, q=True, ws=True, t=True)
            q = [anchor[i] + (p[i] - anchor[i]) / ratio for i in range(3)]
            cmds.xform(ctrl, ws=True, t=q)
    rt_fixture.evaluate()
    return _ik_length(rig) / rest


def _snapshot(controls):
    values = {}
    for ctrl in controls:
        for attr in cmds.listAttr(ctrl, k=True) or []:
            if attr.startswith(('translate', 'rotate', 'scale')):
                values[f'{ctrl}.{attr}'] = cmds.getAttr(f'{ctrl}.{attr}')
    return values


def _snapshot_error(a, b):
    return max((abs(a[k] - b.get(k, a[k])) for k in a), default=0.0)


# CHECKS ===============================================================

def test_rest_agreement(rig):
    '''
    With nothing posed, a raw switch between any two modes does not pop:
    the joints stay within REST_POS and REST_ROT. Not a floor for matching
    (see the module docstring), but the same rig property seen from the
    other side, and the check that catches a mode which ignores part of
    the hierarchy, such as a global scale only one chain follows.
    '''
    print(f'\n=== REST AGREEMENT: {rig.rigname} ===')
    rt_fixture.reset_pose(rig)
    fails = 0
    for src, dst in itertools.permutations(range(len(rig.modes)), 2):
        rig.set_mode(src)
        rt_fixture.evaluate()
        before = rt_fixture.bn_matrices(rig)
        rig.set_mode(dst)
        rt_fixture.evaluate()
        err = rt_fixture.compare_matrices(before, rt_fixture.bn_matrices(rig))
        ok = err['pos'] <= REST_POS and err['rot'] <= REST_ROT \
            and err['scale'] <= REST_POS
        fails += not ok
        print(f'  {"ok" if ok else "x "} {rig.modes[src]:>8} -> '
              f'{rig.modes[dst]:<8} {_fmt(err)}')
    print('RESULT:', 'PASS' if not fails else f'FAIL ({fails})')
    return not fails


def _cases(rig):
    '''(src kind, dst kind, exact?, reason) for every direction this rig has.'''
    kinds = rig.mode_kinds
    cases = []
    for src, dst in itertools.permutations([k for k in kinds if k in IK_FAMILY], 2):
        if dst == 'spline' and rig.num_ctrl_ik != 5:
            cases.append((src, dst, False,
                          f'NUM_CTRL_IK is {rig.num_ctrl_ik}, so SplineIK is a fit'))
        else:
            cases.append((src, dst, True, ''))
    if 'fk' in kinds and 'float' in kinds:
        if rig.indiv_fk:
            cases.append(('float', 'fk', True, ''))
        else:
            cases.append(('float', 'fk', False,
                          'no Indiv FK, so variable FK is a fit'))
    return cases


def _pose(rig, src, dst, seed):
    rt_fixture.reset_pose(rig)
    rig.set_mode(src)
    rt_fixture.evaluate()
    if dst == 'fk':
        return pose_float_unstretched(rig, seed)
    pose_ik_family(rig, src, seed)
    rt_fixture.evaluate()
    return None


def test_pose_sensitivity(rig, seeds=SEEDS):
    '''
    Every pose the exact tests use moves the joints well past tolerance
    when switched without matching. Without this a missing matcher could
    pass on poses too small to show a pop.
    '''
    print(f'\n=== POSE SENSITIVITY: {rig.rigname} ===')
    fails = 0
    for src, dst, exact, _ in _cases(rig):
        if not exact:
            continue
        for seed in seeds:
            ratio = _pose(rig, src, dst, seed)
            before = rt_fixture.bn_matrices(rig)
            rig.set_mode(dst)
            rt_fixture.evaluate()
            err = rt_fixture.compare_matrices(before, rt_fixture.bn_matrices(rig))
            ok = err['pos'] > SENSITIVITY
            if ratio is not None and abs(ratio - 1.0) > 1e-6:
                ok = False
            fails += not ok
            extra = f'  length ratio {ratio:.9f}' if ratio is not None else ''
            print(f'  {"ok" if ok else "x "} {src:>6} -> {dst:<6} seed {seed}  '
                  f'raw switch moves {err["pos"]:.3f}{extra}')
    print('RESULT:', 'PASS' if not fails else f'FAIL ({fails})')
    return not fails


def check_direction(rig, src, dst, seed, matcher):
    '''
    One case: pose src, match into dst, then (IK family) match back.

    Return
        (bool, str): passed, and the line to print
    '''
    _pose(rig, src, dst, seed)
    before = rt_fixture.bn_matrices(rig)
    snap = _snapshot(rig.mode_controls(src))

    matcher.match_and_switch(rig, dst)
    rt_fixture.evaluate()
    if rig.mode() != rig.mode_index(dst):
        return False, f'mode is {rig.mode()} after matching into {dst}'
    there = rt_fixture.compare_matrices(before, rt_fixture.bn_matrices(rig))
    ok = _within(there)
    line = f'there {_fmt(there)}'
    if dst == 'fk':
        return ok, line

    matcher.match_and_switch(rig, src)
    rt_fixture.evaluate()
    back = rt_fixture.compare_matrices(before, rt_fixture.bn_matrices(rig))
    ok = ok and _within(back)
    line += f' | back {_fmt(back)}'
    if src == 'float':
        drift = _snapshot_error(snap, _snapshot(rig.mode_controls(src)))
        ok = ok and drift <= CTRL_TOL
        line += f' | controls {drift:.2e}'
    return ok, line


def test_exact_directions(rig, seeds=SEEDS):
    '''
    Every exact direction, every seed, within tolerance there and back.
    Fails per case with NOT IMPLEMENTED while rig_tail_matchpose is absent.
    '''
    print(f'\n=== EXACT DIRECTIONS: {rig.rigname} ===')
    matcher = _matcher()
    if matcher is None:
        print('  rig_tail_matchpose not found: every case below is waiting on it')
    fails = 0
    for src, dst, exact, reason in _cases(rig):
        if not exact:
            print(f'  -  {src:>6} -> {dst:<6} skipped: {reason}')
            continue
        for seed in seeds:
            label = f'{src:>6} -> {dst:<6} seed {seed}'
            if matcher is None:
                print(f'  x  {label}  NOT IMPLEMENTED')
                fails += 1
                continue
            try:
                ok, line = check_direction(rig, src, dst, seed, matcher)
            except Exception as exc:
                ok, line = False, f'raised {exc!r}'
            fails += not ok
            print(f'  {"ok" if ok else "x "} {label}  {line}')
    print('RESULT:', 'PASS' if not fails else f'FAIL ({fails})')
    return not fails


# FITTED DIRECTIONS ====================================================
# FK into the IK family. Ten freely bent joints can't all lie on a curve
# shaped by the fixture's five IK controls, so these are held to a budget
# (FIT_BUDGET), not to tolerance, and must always land closer than a raw
# switch. Rotation is
# split into bend and twist: the curve's tangent bounds the one, and the
# two up-vectors, which twist the spline linearly, bound the other.

FIT_SEEDS = (1, 2, 3)
FIT_TURN_VAR = 30
FIT_TURN_INDIV = 15
# The stretch attribute on the 'stretched' FK poses: FK a sixth longer
FIT_STRETCH_DIAL = 3.0


def _frames(rig):
    return [om.MMatrix(cmds.getAttr(f'{j}.worldMatrix[0]')) for j in rig.bn_joints]


def _bend_twist(before, after):
    '''
    Worst joint's bend (angle between aim axes, X) and twist (rotation
    left about the aim axis once the bend is taken out), in degrees.
    '''
    bend = twist = 0.0
    for a, b in zip(before, after):
        qa = om.MTransformationMatrix(a).rotation(asQuaternion=True)
        qb = om.MTransformationMatrix(b).rotation(asQuaternion=True)
        delta = qa.inverse() * qb                 # b in a's frame
        xa = om.MVector(1, 0, 0)
        xb = xa.rotateBy(delta)
        bend = max(bend, math.degrees(xa.angle(xb)))
        swing = om.MQuaternion(xa, xb)
        rest = delta * swing.inverse()
        rest = rest if rest.w >= 0 else om.MQuaternion(-rest.x, -rest.y, -rest.z, -rest.w)
        twist = max(twist, math.degrees(2 * math.atan2(
            math.sqrt(rest.x ** 2 + rest.y ** 2 + rest.z ** 2), rest.w)))
    return bend, twist


def pose_fk(rig, seed, smooth=True):
    '''
    A random FK pose. Smooth: the base control and the variable FK
    controls, whose falloff bends the tail as a curve, the way a tail is
    posed. Noisy: every Indiv FK joint turned on its own as well, a kink
    per joint that no curve through the IK controls can follow.
    '''
    rng = random.Random(seed)
    seg = _segment(rig)
    _jitter(rig.basectrl, rng, seg, 20)
    for ctrl in rig.varfk_ctrls:
        _jitter(ctrl, rng, 0, FIT_TURN_VAR)
    if not smooth:
        for ctrl in rig.indivfk_ctrls:
            _jitter(ctrl, rng, 0, FIT_TURN_INDIV)


def test_fit_directions(rig):
    '''
    FK into each IK-family mode, from rest (which must not pop: the fit
    starts from the rest frames, so it lands within REST_POS) and from
    random FK poses (within the budget).
    '''
    matcher = _matcher()
    print(f'\n=== FITTED DIRECTIONS: {rig.rigname} ===')
    if matcher is None:
        print('  NOT IMPLEMENTED')
        return False
    rt_fixture.reset_pose(rig)
    rt_fixture.evaluate()
    length = _segment(rig) * (len(rig.bn_joints) - 1)
    fails = 0
    poses = [('rest', 0, None)]
    poses += [('smooth', s, True) for s in FIT_SEEDS]
    poses += [('noisy', s, False) for s in FIT_SEEDS]
    poses += [('stretched', s, True) for s in FIT_SEEDS]
    for dst in [k for k in rig.mode_kinds if k in IK_FAMILY]:
        for label, seed, smooth in poses:
            rt_fixture.reset_pose(rig)
            rig.set_mode('fk')
            if seed:
                pose_fk(rig, seed, smooth)
            if label == 'stretched':
                # FK lengthened by its attribute, which spreads the IK controls
                # too: the fit must place them for the longer tail
                _set_dial(rig, 'stretch', FIT_STRETCH_DIAL)
            rt_fixture.evaluate()
            before = rt_fixture.bn_matrices(rig)
            frames = _frames(rig)
            rig.set_mode(dst)
            rt_fixture.evaluate()
            raw = rt_fixture.compare_matrices(before, rt_fixture.bn_matrices(rig))
            rig.set_mode('fk')
            rt_fixture.evaluate()
            start = time.perf_counter()
            matcher.match_and_switch(rig, dst)
            took = time.perf_counter() - start
            rt_fixture.evaluate()
            err = rt_fixture.compare_matrices(before, rt_fixture.bn_matrices(rig))
            bend, twist = _bend_twist(frames, _frames(rig))
            if seed:
                pos, bend_max, twist_max = FIT_BUDGET[label]
                ok = (err['pos'] <= pos * length and bend <= bend_max
                      and twist <= twist_max and err['pos'] < raw['pos'])
            else:
                ok = err['pos'] <= REST_POS and err['rot'] <= REST_ROT
            ok = ok and rig.mode() == rig.mode_index(dst)
            fails += not ok
            print(f'  {"ok" if ok else "x "}     fk -> {dst:<6} {label:<6} {seed}  '
                  f'pos {err["pos"] / length:6.2%} of length  bend {bend:5.2f}  '
                  f'twist {twist:5.2f}  (raw {raw["pos"] / length:6.2%}, '
                  f'{raw["rot"]:5.1f})  {took:.2f}s')
    rt_fixture.reset_pose(rig)
    print('RESULT:', 'PASS' if not fails else f'FAIL ({fails})')
    return not fails


def test_variable_fk(seeds=FIT_SEEDS):
    '''
    Into FK on a rig built without Indiv FK, where only the variable FK
    controls can hold the pose: a fit, on its own fixture.

        rest        IK -> FK from rest must not pop.
        float       an unstretched Float pose with the root unmoved, the
                    IK poses FK can come near: FK never moves the root
                    joint.
        stretched   the same Float poses stretched by VAR_FK_STRETCH: the
                    matcher sets FK's stretch attribute for the length, so they
                    land as close as the unstretched ones.
        round trip  a variable FK pose -> Float -> FK. Variable FK can
                    hold its own poses, so the trip back is held to the
                    tighter budget.
        narrow      Float poses, with every control's falloff narrowed to
                    VAR_FK_NARROW first, so the joints between controls
                    cannot bend. Only fit_layout can help, and only from a
                    starting layout other than the animator's.

    Each is run with the layout kept (rotation only, the default) and
    with fit_layout, which may slide the controls and change their falloff.
    Every case must also leave the FK chain the length of the pose, and fit
    on the Python model of the chain rather than falling back to the rig.
    '''
    matcher = _matcher()
    print('\n=== VARIABLE FK ===')
    if matcher is None:
        print('  NOT IMPLEMENTED')
        return False
    rig = rt_fixture.build_fixture(('C_tail',), indiv_fk=False, num_ctrl_ik=5,
                                   force=True)['C_tail']
    rt_fixture.reset_pose(rig)
    rt_fixture.evaluate()
    length = _segment(rig) * (len(rig.bn_joints) - 1)
    fails = 0

    def run(label, seed, layout, setup, budget):
        nonlocal fails
        rt_fixture.reset_pose(rig)
        before = setup(seed)
        rt_fixture.evaluate()
        if before is None:
            before = _frames(rig)
        rig.set_mode('fk')
        rt_fixture.evaluate()
        raw = _bend_twist(before, _frames(rig))
        raw_pos = _max_distance(before, _frames(rig))
        rig.set_mode(src_of[label])
        rt_fixture.evaluate()
        start = time.perf_counter()
        matcher.match_and_switch(rig, 'fk', fit_layout=layout)
        took = time.perf_counter() - start
        # The fit runs on the Python model of the chain; falling back to the
        # rig still lands, but many times slower, so it is a failure here
        refused = getattr(getattr(matcher, '_VariableFk', None), 'refused', '')
        rt_fixture.evaluate()
        after = _frames(rig)
        pos = _max_distance(before, after)
        bend, twist = _bend_twist(before, after)
        stretch = _chain_length(after) / _chain_length(before) - 1.0
        pos_max, bend_max, twist_max = budget
        ok = (pos <= pos_max * length and bend <= bend_max and twist <= twist_max
              and abs(stretch) <= VAR_FK_LENGTH
              and rig.mode() == rig.mode_index('fk')
              and (pos < raw_pos or raw_pos <= REST_POS)
              and not refused)
        fails += not ok
        print(f'  {"ok" if ok else "x "} {label:<10} {seed}  '
              f'{"layout" if layout else "rotate":<6}  pos {pos / length:6.2%}  '
              f'bend {bend:5.2f}  twist {twist:5.2f}  length {stretch:+.1e}  '
              f'(raw {raw_pos / length:6.2%}, {raw[0]:5.1f})  {took:.2f}s'
              + (f'  MODEL REFUSED: {refused}' if refused else ''))

    def rest(_seed):
        rig.set_mode('ik')
        return None

    def float_pose(seed):
        rig.set_mode('float')
        rt_fixture.evaluate()
        pose_float_unstretched(rig, seed)
        return None

    def stretched(seed):
        rig.set_mode('float')
        rt_fixture.evaluate()
        pose_float_stretched(rig, seed, VAR_FK_STRETCH)
        return None

    def narrow(seed):
        for ctrl in rig.varfk_ctrls:
            cmds.setAttr(f'{ctrl}.falloff', VAR_FK_NARROW)
        return float_pose(seed)

    def round_trip(seed):
        rig.set_mode('fk')
        pose_fk(rig, seed, smooth=True)
        rt_fixture.evaluate()
        frames = _frames(rig)
        matcher.match_and_switch(rig, 'float')
        # The FK controls as an animator would leave them while working in
        # IK: not where the trip started, so the fit cannot start there
        for ctrl in rig.varfk_ctrls:
            cmds.setAttr(f'{ctrl}.rotate', 0, 0, 0)
        rt_fixture.evaluate()
        return frames

    src_of = {'rest': 'ik', 'float': 'float', 'stretched': 'float',
              'round trip': 'float', 'narrow': 'float'}
    cases = (('float', float_pose), ('stretched', stretched),
             ('round trip', round_trip), ('narrow', narrow))
    for layout in (False, True):
        run('rest', 0, layout, rest, (REST_POS / length, REST_ROT, REST_ROT))
        for label, setup in cases:
            for seed in seeds:
                run(label, seed, layout, setup, VAR_FK_BUDGET[label, layout])
    print('RESULT:', 'PASS' if not fails else f'FAIL ({fails})')
    return not fails


def _chain_length(frames):
    return sum(math.dist((a[12], a[13], a[14]), (b[12], b[13], b[14]))
               for a, b in zip(frames, frames[1:]))


def test_long_tail(joints=LONG_TAIL_JOINTS):
    '''
    Into variable FK on a long tail, where a turn near the base swings the
    tip furthest and a fit scored on joint positions alone settles on a
    wrong branch: controls at hundreds of degrees and the tip flipped.

        large      FK poses whose running sums add up to 360 degrees, which
                   variable FK can hold, so the fit must find them again.
                   No other mode reproduces an FK pose exactly, so the
                   captured pose is handed to the fit itself.
        stretched  a Float pose curled into an arc, its bones stretched
                   and squashed. The matcher gives FK the arc's length,
                   but FK stretches every bone alike, so no FK pose puts
                   the joints exactly there: the position budget is looser
                   than the shape's.
    '''
    matcher = _matcher()
    print(f'\n=== LONG TAIL ({joints} joints) ===')
    if matcher is None:
        print('  NOT IMPLEMENTED')
        return False
    rig = rt_fixture.build_fixture(('C_tail',), joints=joints + 1, indiv_fk=False,
                                   num_ctrl_ik=5, force=True)['C_tail']
    rt_fixture.reset_pose(rig)
    rt_fixture.evaluate()
    length = _segment(rig) * (len(rig.bn_joints) - 1)
    fails = 0

    def report(label, before, took, budget):
        nonlocal fails
        after = _frames(rig)
        pos = _max_distance(before, after)
        bend, twist = _bend_twist(before, after)
        pos_max, bend_max, twist_max = budget
        ok = ((pos_max is None or pos <= pos_max * length)
              and bend <= bend_max and twist <= twist_max)
        fails += not ok
        print(f'  {"ok" if ok else "x "} {label:<46}  pos {pos / length:6.2%}  '
              f'bend {bend:6.2f}  twist {twist:6.2f}  {took:.2f}s')

    rig.set_mode('fk')
    for rotations in LONG_TAIL_POSES:
        for ctrl, value in zip(rig.varfk_ctrls, rotations):
            cmds.setAttr(f'{ctrl}.rotate', *value)
        rt_fixture.evaluate()
        before = _frames(rig)
        for ctrl in rig.varfk_ctrls:
            cmds.setAttr(f'{ctrl}.rotate', 0, 0, 0)
        start = time.perf_counter()
        matcher._fit_variable_fk(rig, {'bn': [om.MMatrix(m) for m in before]},
                                 {}, [], False)
        report(f'large {rotations}', before, time.perf_counter() - start,
               LONG_TAIL_BUDGET['large'])

    for turns in LONG_TAIL_CURLS:
        rt_fixture.reset_pose(rig)
        rig.set_mode('float')
        rt_fixture.evaluate()
        _curl(rig, turns)
        rt_fixture.evaluate()
        before = _frames(rig)
        start = time.perf_counter()
        matcher.match_and_switch(rig, 'fk')
        report(f'stretched, curled {turns} x 180 degrees', before,
               time.perf_counter() - start, LONG_TAIL_BUDGET['stretched'])
    print('RESULT:', 'PASS' if not fails else f'FAIL ({fails})')
    return not fails


def _curl(rig, turns):
    '''
    Put the Float controls on an arc through turns x 180 degrees, the first
    left at rest, each as far along the arc as it was along the straight
    tail. The spline through them is longer in places and shorter in
    others than the tail at rest, so its bones stretch and squash.
    '''
    points = [om.MVector(cmds.xform(c, q=True, ws=True, t=True)) for c in rig.float_ctrls]
    base = points[0]
    axis = (points[-1] - base).normal()
    side = om.MVector(0, 1, 0) if abs(axis.y) < 0.9 else om.MVector(1, 0, 0)
    side = (side - axis * (side * axis)).normal()
    radius = (points[-1] - base).length() / (turns * math.pi)
    for ctrl, point in list(zip(rig.float_ctrls, points))[1:]:
        angle = ((point - base) * axis) / radius
        target = base + axis * (radius * math.sin(angle)) \
            + side * (radius * (1 - math.cos(angle)))
        cmds.xform(ctrl, ws=True, t=(target.x, target.y, target.z))


def _max_distance(a, b):
    return max(math.dist((m[12], m[13], m[14]), (n[12], n[13], n[14]))
               for m, n in zip(a, b))


# WORKFLOW =============================================================
# How the matcher behaves in a shot rather than how exact it is: one undo,
# keys where the animation needs them, refusals that change nothing, and
# tails that share a switch matched together.

def _report(title, checks):
    print(f'\n=== {title} ===')
    for label, ok, detail in checks:
        print(f'  {"ok" if ok else "x "} {label}{"  - " + detail if detail else ""}')
    fails = sum(not ok for _, ok, _ in checks)
    print('RESULT:', 'PASS' if not fails else f'FAIL ({fails})')
    return not fails


def test_undo(rig, seed=1):
    '''One undo puts every control and the switch back.'''
    matcher = _matcher()
    cmds.undoInfo(state=True)
    _pose(rig, 'float', 'ik', seed)
    before = _snapshot(rig.controls())
    mode = rig.mode()
    matcher.match_and_switch(rig, 'ik')
    moved = _snapshot_error(before, _snapshot(rig.controls()))
    cmds.undo()
    rt_fixture.evaluate()
    drift = _snapshot_error(before, _snapshot(rig.controls()))
    checks = [
        ('the match changed controls', moved > CTRL_TOL, f'{moved:.3f}'),
        ('one undo restores them', drift <= CTRL_TOL, f'{drift:.2e}'),
        ('and the mode', rig.mode() == mode, f'{rig.mode()} vs {mode}'),
    ]
    # The FK fit writes every trial of its solver inside the same chunk
    rt_fixture.reset_pose(rig)
    rig.set_mode('fk')
    pose_fk(rig, seed)
    before = _snapshot(rig.controls())
    matcher.match_and_switch(rig, 'float')
    cmds.undo()
    rt_fixture.evaluate()
    drift = _snapshot_error(before, _snapshot(rig.controls()))
    checks += [
        ('one undo restores an FK fit', drift <= CTRL_TOL, f'{drift:.2e}'),
        ('and its mode', rig.mode() == rig.mode_index('fk'), str(rig.mode())),
    ]
    rt_fixture.reset_pose(rig)
    return _report('UNDO', checks)


def test_keys(rig, seed=2):
    '''
    In an animated shot, a match keys what it wrote: stepping off the frame
    and back shows the matched pose, and the frame before still holds the
    old mode.
    '''
    matcher = _matcher()
    rt_fixture.reset_pose(rig)
    cmds.currentTime(1)
    rig.set_mode('float')
    cmds.setKeyframe(rig.controls())
    cmds.setKeyframe(rig.mode_plug())
    cmds.currentTime(10)
    pose_ik_family(rig, 'float', seed)
    cmds.setKeyframe(rig.float_ctrls + rig.upvec_ctrls)
    rt_fixture.evaluate()
    before = rt_fixture.bn_matrices(rig)
    matcher.match_and_switch(rig, 'ik')
    cmds.currentTime(9)
    cmds.currentTime(10)
    rt_fixture.evaluate()
    err = rt_fixture.compare_matrices(before, rt_fixture.bn_matrices(rig))
    mode_10 = rig.mode()
    cmds.currentTime(1)
    mode_1 = rig.mode()
    cmds.cutKey(rig.controls() + [rig.mode_plug().split('.')[0]])
    cmds.currentTime(1)
    return _report('KEYS', [
        ('matched pose survives a time change', _within(err), _fmt(err)),
        ('switch keyed at the match', mode_10 == rig.mode_index('ik'), str(mode_10)),
        ('earlier frames keep the old mode', mode_1 == rig.mode_index('float'),
         str(mode_1)),
    ])


def _before_match(rig, mode, now, key=None):
    '''
    Match at a frame and measure the frames before it.

    Return
        dict: 'before', the drift up to the frame before, 'between', how much
            further the joints are off halfway to the match than they moved
            in that frame, and 'at', the drift on the frame itself
    '''
    matcher = _matcher()
    earlier = [f for f in (-8, 1, 2.5, 5, 8.25) if f < now - 1]
    earlier += [now - 2, now - 1.5, now - 1.1, now - 1]
    was = rt_fixture.motion(rig, earlier + [now - 0.5, now])
    matcher.match_and_switch(rig, mode, key)
    at = rt_fixture.compare_matrices(was[now], rt_fixture.bn_matrices(rig))['pos']
    step = rt_fixture.compare_matrices(was[now - 1], was[now])['pos']
    half = rt_fixture.motion_drift(was, rt_fixture.motion(rig, [now - 0.5]))[0]
    return {'before': rt_fixture.motion_drift(was, rt_fixture.motion(rig, earlier)),
            'between': half - step, 'at': at}


def test_motion_before(seed=4):
    '''
    A match with keys changes no frame before it, part-frames included:
    between two keys, on the next frame again, on the first key, before it and
    past the last one, with Auto Key on, and with key=True on a tail without
    keys. One undo puts every key back.
    '''
    rig = rt_fixture.build_fixture(('C_tail',), force=True)['C_tail']
    nodes = rig.controls() + [rig.mode_plug().split('.')[0]]
    checks = []

    def check(label, got):
        checks.append((f'{label}: the frames before', got['before'][0] <= POS_TOL,
                       'off {:.4f} at frame {}'.format(*got['before'])))
        checks.append((f'{label}: halfway to the match', got['between'] <= POS_TOL,
                       f"{got['between']:.4f} further than the tail moves"))

    def fresh(mode):
        cmds.autoKeyframe(state=False)
        cmds.cutKey(nodes, clear=True)
        cmds.currentTime(1)
        rt_fixture.reset_pose(rig)
        if mode:
            rt_fixture.animate(rig, mode, seed)

    for source, mode in (('float', 'ik'), ('ik', 'spline'), ('ik', 'fk'), ('fk', 'float')):
        fresh(source)
        check(f'{source} to {mode} between keys', _before_match(rig, mode, 10))
        if source != 'fk':
            check('and back a frame later', _before_match(rig, source, 11))
    for where, now in (('on the first key', 1), ('before it', -4), ('a frame after the '
                       'last key', 21), ('on the last key', 20), ('past the last key', 30)):
        fresh('float')
        got = _before_match(rig, 'ik', now)
        check(where, got)
        checks.append((f'{where}: the match holds', got['at'] <= POS_TOL, f"{got['at']:.4f}"))
    for tangent in ('spline', 'linear'):
        fresh('float')
        cmds.keyTangent(rig.controls(), itt=tangent, ott=tangent)
        cmds.setKeyframe(rig.controls(), time=(9,), insert=True)
        check(f'a {tangent} key on the frame before', _before_match(rig, 'ik', 10))

    fresh('float')
    cmds.autoKeyframe(state=True)
    check('with Auto Key on', _before_match(rig, 'ik', 10))
    checks.append(('Auto Key is still on', cmds.autoKeyframe(q=True, state=True), ''))

    fresh(None)
    rig.set_mode('float')
    pose_ik_family(rig, 'float', seed)
    check('key=True without keys', _before_match(rig, 'ik', 10, True))

    # With Auto Key on, since turning it off and on is recorded for undo too
    fresh('float')
    cmds.autoKeyframe(state=True)
    cmds.currentTime(10)
    keys = rt_fixture.key_state(nodes)
    _matcher().match_and_switch(rig, 'ik')
    changed = rt_fixture.key_state(nodes) != keys
    cmds.undo()
    checks.append(('one undo puts every key back',
                   changed and rt_fixture.key_state(nodes) == keys
                   and cmds.autoKeyframe(q=True, state=True), ''))
    _matcher().match_and_switch(rig, 'ik', False)
    checks.append(('key=False sets no key', rt_fixture.key_state(nodes) == keys, ''))
    fresh(None)
    return _report('MOTION BEFORE', checks)


def _between_modes(rig, source, mode, seed=4, change=40, last=40, key=None,
                   keyed=(0, 1)):
    '''
    Animate a tail in one mode, match it to another at frame 20, and measure
    the frames around that. The switch is keyed back to the first mode at
    change. The new mode's own controls have no keys, so the tail has to hold
    still from the match up to there. keyed is which of the up-vector controls
    keep their keys, base and end.

    Return
        dict: the drift 'before' the match, 'held' from the match up to the
            change, and 'after' from the change on, each with its frame. Then
            the same for the keyed up-vector controls: 'curves', how far their
            channels are off before the match and from the change on, and
            'controls', how far they move in between
    '''
    cmds.cutKey(rig.controls() + [rig.mode_plug().split('.')[0]], clear=True)
    cmds.currentTime(1)
    rt_fixture.reset_pose(rig)
    rt_fixture.animate(rig, source, seed, frames=(1, last))
    own = [c for c in rig.controls()
           if c not in rig.mode_controls(source) and c not in rig.upvec_ctrls]
    own += [c for i, c in enumerate(rig.upvec_ctrls) if i not in keyed]
    cmds.cutKey(own, attribute=('translate', 'rotate'), clear=True)
    upvec = [rig.upvec_ctrls[i] for i in keyed]

    def channels(frames):
        out = {}
        for f in frames:
            cmds.currentTime(f)
            out[f] = [v for c in upvec for a in ('translate', 'rotate')
                      for v in cmds.getAttr(f'{c}.{a}')[0]]
        return out

    def places(frames):
        out = {}
        for f in frames:
            cmds.currentTime(f)
            out[f] = [cmds.xform(c, q=True, ws=True, m=True) for c in upvec]
        return out
    cmds.setKeyframe(rig.mode_plug(), time=(change,))
    earlier = [1, 10, 18.5, 19]
    later = [change, change + 0.5, change + 5, 50, 70]
    was = rt_fixture.motion(rig, earlier + later)
    curves = channels(earlier + later)
    cmds.currentTime(20)
    _matcher().match_and_switch(rig, mode, key)
    at = rt_fixture.bn_matrices(rig)
    stands = places([20])[20]
    held = [20 + (change - 20) * f for f in (0.01, 0.25, 0.5, 0.75, 0.99)]
    return {'before': rt_fixture.motion_drift(was, rt_fixture.motion(rig, earlier)),
            'held': rt_fixture.motion_drift({f: at for f in held},
                                            rt_fixture.motion(rig, held)),
            'after': rt_fixture.motion_drift(was, rt_fixture.motion(rig, later)),
            'curves': max((max(abs(a - b) for a, b in zip(curves[f], now)), f)
                          for f, now in channels(earlier + later).items()),
            'controls': rt_fixture.motion_drift({f: stands for f in held}, places(held))}


def test_next_mode(seed=4):
    '''
    With the switch keyed back to the old mode later on, a match changes
    nothing from there on, and nothing moves the tail in between: in every direction, with the change on the next frame, and with
    up-vector keys only past the change. Up-vector keys in between stay, and
    without a later mode the curve goes on to its next key.

    The base and the end up-vector control get other values, and both follow
    the same rule: with both keyed, and with only one of them.
    '''
    rig = rt_fixture.build_fixture(('C_tail',), force=True)['C_tail']
    nodes = rig.controls() + [rig.mode_plug().split('.')[0]]
    checks = []

    def check(label, got):
        for part in ('before', 'held', 'after', 'curves', 'controls'):
            checks.append((f'{label}: {part}', got[part][0] <= POS_TOL,
                           'off {:.4f} at frame {}'.format(*got[part])))

    def tangent():
        return cmds.keyTangent(rig.upvec_ctrls[0], attribute='translateY', time=(20,),
                               q=True, outTangentType=True)[0]

    for source in rig.mode_kinds:
        for mode in rig.mode_kinds:
            if mode != source:
                check(f'{source} to {mode}', _between_modes(rig, source, mode, seed))
    check('back on the next frame', _between_modes(rig, 'float', 'ik', seed, change=21))
    check('up-vector keys past the change',
          _between_modes(rig, 'float', 'ik', seed, change=40, last=60))
    for name, keyed in (('base', (0,)), ('end', (1,))):
        for source, mode in (('fk', 'ik'), ('float', 'ik'), ('ik', 'spline'), ('float', 'fk')):
            check(f'only the {name} keyed, {source} to {mode}',
                  _between_modes(rig, source, mode, seed, keyed=keyed))
    check('key=True', _between_modes(rig, 'float', 'ik', seed, key=True))

    # The animator's own up-vector keys between the match and the change
    _between_modes(rig, 'float', 'ik', seed)
    cmds.cutKey(nodes, time=(19, 20), clear=True)
    between = {'attribute': ('translate', 'rotate'), 'time': (30,)}
    cmds.setKeyframe(rig.upvec_ctrls, insert=True, **between)
    cmds.currentTime(20)
    values = cmds.keyframe(rig.upvec_ctrls, q=True, valueChange=True, **between)
    _matcher().match_and_switch(rig, 'ik')
    checks.append(('up-vector keys in between stay', values
                   == cmds.keyframe(rig.upvec_ctrls, q=True, valueChange=True, **between), ''))
    checks.append(('and the curve goes on to them', tangent() != 'step', tangent()))

    _between_modes(rig, 'float', 'ik', seed)
    cmds.cutKey(nodes, time=(19, 20), clear=True)
    cmds.cutKey(rig.mode_plug().split('.')[0], time=(40,), clear=True)
    cmds.currentTime(20)
    _matcher().match_and_switch(rig, 'ik')
    checks.append(('without a later mode the curve goes on', tangent() != 'step', tangent()))

    _between_modes(rig, 'float', 'ik', seed)
    cmds.cutKey(nodes, time=(19, 20), clear=True)
    cmds.currentTime(20)
    keys = rt_fixture.key_state(nodes)
    _matcher().match_and_switch(rig, 'ik')
    changed = rt_fixture.key_state(nodes) != keys
    cmds.undo()
    checks.append(('one undo puts every key back',
                   changed and rt_fixture.key_state(nodes) == keys, ''))
    _matcher().match_and_switch(rig, 'ik', False)
    checks.append(('key=False sets no key', rt_fixture.key_state(nodes) == keys, ''))
    cmds.cutKey(nodes, clear=True)
    return _report('NEXT MODE', checks)


def test_later_match(seed=4):
    '''
    Matches one after another along a shot. The controls of the later modes
    and the end up-vector control have no keys at first, and every match
    leaves the frames before it as they were: also a match into a mode the
    tail was in before, which writes the same controls again. With a switch
    that has no keys, only the channels that have keys get one.
    '''
    rig = rt_fixture.build_fixture(('C_tail',), force=True)['C_tail']
    nodes = rig.controls() + [rig.mode_plug().split('.')[0]]
    checks = []

    def fk_shot():
        cmds.cutKey(nodes, clear=True)
        rt_fixture.reset_pose(rig)
        rig.set_mode('fk')
        for frame, turn in ((1, 4), (60, 12)):
            for ctrl in rig.varfk_ctrls + rig.upvec_ctrls[:1]:
                for i, attr in enumerate(('rotateX', 'rotateY', 'rotateZ')):
                    cmds.setKeyframe(ctrl, at=attr, t=frame, v=turn * (i + 1) / 2)

    fk_shot()
    cmds.setKeyframe(rig.mode_plug(), time=(1, 60))
    # Tilted by hand and never keyed
    cmds.setAttr(f'{rig.upvec_ctrls[1]}.rotateX', 20)
    for now, mode in ((20, 'ik'), (30, 'float'), (35, 'ik'), (40, 'spline'),
                      (45, 'float'), (50, 'fk'), (55, 'ik')):
        earlier = [1, 10, 19] + [f + d for f in range(20, now, 5) for d in (0, 0.5, 4)
                                 if f + d < now]
        was = rt_fixture.motion(rig, earlier + [now])
        source = rig.modes[rig.mode()]
        _matcher().match_and_switch(rig, mode)
        # Into and out of FK the match is a fit
        if 'fk' not in (rig.mode_kinds[rig.mode_index(source)], mode):
            at = rt_fixture.compare_matrices(was[now], rt_fixture.bn_matrices(rig))['pos']
            checks.append((f'{source} to {mode} at {now}: it holds', at <= POS_TOL, f'{at:.4f}'))
        off, frame = rt_fixture.motion_drift(was, rt_fixture.motion(rig, earlier))
        checks.append((f'{source} to {mode} at {now}: the frames before', off <= POS_TOL,
                       f'off {off:.4f} at frame {frame}'))

    fk_shot()
    cmds.currentTime(20)
    keyed = set(rt_fixture.key_state(nodes))
    _matcher().match_and_switch(rig, 'ik')
    checks.append(('a switch without keys: no other channel is keyed',
                   set(rt_fixture.key_state(nodes)) == keyed, ''))
    cmds.cutKey(nodes, clear=True)
    return _report('LATER MATCH', checks)


def test_motion_before_reference(seed=5):
    '''The same on a referenced rig, animated in the scene that uses it.'''
    folder = tempfile.mkdtemp()
    path = os.path.join(folder, 'rig_tail_motion_fixture.ma').replace('\\', '/')
    rt_fixture.build_fixture(('C_tail',), force=True)
    cmds.file(rename=path)
    cmds.file(save=True, type='mayaAscii', force=True)
    cmds.file(new=True, force=True)
    cmds.file(path, reference=True, namespace='hero')
    rig = rt_meta.find_rig('C_tail', 'hero')
    rt_fixture.animate(rig, 'float', seed)
    got = _before_match(rig, 'ik', 10)
    until = _between_modes(rig, 'fk', 'ik', seed)
    cmds.file(new=True, force=True)
    os.remove(path)
    os.rmdir(folder)
    return _report('MOTION BEFORE, REFERENCED', [
        ('the frames before', got['before'][0] <= POS_TOL, str(got)),
        ('the match holds', got['at'] <= POS_TOL, str(got)),
        ('up to the next mode and after it',
         max(d for d, _f in until.values()) <= POS_TOL, str(until))])


def test_refused(rig):
    '''
    A direction the matcher cannot solve raises and changes nothing: FK
    into IK on a manifest written before the rest frames were recorded.
    '''
    matcher = _matcher()
    rt_fixture.reset_pose(rig)
    rig.set_mode('fk')
    for ctrl in rig.indivfk_ctrls[1:4]:
        cmds.setAttr(f'{ctrl}.rotateX', 15)
    before = _snapshot(rig.controls())
    fit = cmds.getAttr(f'{rig.node}.restFit')
    cmds.setAttr(f'{rig.node}.restFit', '', type='string')
    try:
        matcher.match_and_switch(rig, 'ik')
        raised = False
    except NotImplementedError:
        raised = True
    finally:
        cmds.setAttr(f'{rig.node}.restFit', fit, type='string')
    drift = _snapshot_error(before, _snapshot(rig.controls()))
    rt_fixture.reset_pose(rig)
    return _report('REFUSED', [
        ('FK -> IK without rest frames raises', raised, ''),
        ('controls untouched', drift == 0.0, f'{drift:.2e}'),
        ('mode untouched', rig.mode() == rig.mode_index('fk'), str(rig.mode())),
    ])


def test_fit_reason(counts=(5, 7)):
    '''
    The reason can_match gives for a fitted match out of FK has the rig's
    own number of curve points. NUM_CTRL_IK sets it at the build, and the
    reason still has it after the setting changes.
    '''
    import rig_tail_constants as rt_constants
    matcher = _matcher()
    checks = []
    for n in counts:
        rig = rt_fixture.build_fixture(('C_tail',), indiv_fk=False,
                                       num_ctrl_ik=n, force=True)['C_tail']
        # A setting changed after the build mustn't change what the rig has
        rt_constants.NUM_CTRL_IK = n + 2
        reason = matcher.can_match(rig, 'ik', source='fk')[2]
        checks.append((f'built with {n} IK controls: {n}-point curve',
                       f'{n}-point curve' in reason, reason))
    return _report('FIT REASON', checks)

def test_shared_switch(seed=3):
    '''
    Under the Main Controller, two tails inheriting from the cog still
    switch alone: matching one into IK switches it and holds its pose,
    and leaves the other in its mode, unmoved.
    '''
    matcher = _matcher()
    rigs = rt_fixture.build_fixture(('L_tail', 'R_tail'), main_controller=True, on_cog=True,
                                    force=True)
    left, right = rigs['L_tail'], rigs['R_tail']
    own = left.mode_plug() != right.mode_plug()
    for i, rig in enumerate((left, right)):
        rig.set_mode('float')
        pose_ik_family(rig, 'float', seed + i)
    rt_fixture.evaluate()
    before = {r: rt_fixture.bn_matrices(r) for r in (left, right)}
    done = matcher.match_and_switch(left, 'ik')
    rt_fixture.evaluate()
    err = {r: rt_fixture.compare_matrices(before[r], rt_fixture.bn_matrices(r))
           for r in (left, right)}
    checks = [
        ('each tail has its own switch', own and left.inherits() and right.inherits(),
         f'{left.mode_plug()}, {right.mode_plug()}'),
        ('only L_tail reported', list(done) == ['L_tail'], str(done)),
        ('L_tail switched', left.mode() == left.mode_index('ik'), str(left.mode())),
        ('L_tail held its pose', _within(err[left]), _fmt(err[left])),
        ('R_tail left in Float', right.mode() == right.mode_index('float'),
         str(right.mode())),
        ('R_tail did not move', _within(err[right]), _fmt(err[right])),
    ]
    return _report('OWN SWITCHES', checks)


def test_repeated_names(seed=3):
    '''
    Two characters that each have a C_tail: match_selected switches both,
    each holding its pose, and the result tells them apart.
    '''
    matcher = _matcher()
    folder = tempfile.mkdtemp()
    path = os.path.join(folder, 'rig_tail_match_fixture.ma').replace('\\', '/')
    rt_fixture.build_fixture(('C_tail',), force=True)
    cmds.file(rename=path)
    cmds.file(save=True, type='mayaAscii', force=True)
    cmds.file(new=True, force=True)
    for ns in ('hero', 'crowd'):
        cmds.file(path, reference=True, namespace=ns)
    rigs = [rt_meta.find_rig('C_tail', ns) for ns in ('hero', 'crowd')]
    for i, rig in enumerate(rigs):
        rig.set_mode('float')
        pose_ik_family(rig, 'float', seed + i)
    rt_fixture.evaluate()
    before = [rt_fixture.bn_matrices(r) for r in rigs]
    cmds.select([r.float_ctrls[1] for r in rigs])
    done = matcher.match_selected('ik')
    rt_fixture.evaluate()
    checks = [('both are in the result', sorted(done) == ['crowd:C_tail', 'hero:C_tail'],
               str(done))]
    for rig, pose in zip(rigs, before):
        err = rt_fixture.compare_matrices(pose, rt_fixture.bn_matrices(rig))
        checks += [
            (f'{rig.namespace} switched', rig.mode() == rig.mode_index('ik'), str(rig.mode())),
            (f'{rig.namespace} held its pose', _within(err), _fmt(err))]
    one = matcher.match_and_switch(rigs[0], 'spline')
    checks.append(('match_and_switch still answers by rig name',
                   list(one) == ['C_tail'], str(one)))
    cmds.file(new=True, force=True)
    os.remove(path)
    os.rmdir(folder)
    return _report('REPEATED NAMES', checks)


def _locator():
    '''A locator with a drv attribute, for driving a channel.'''
    loc = cmds.spaceLocator()[0]
    cmds.addAttr(loc, ln='drv', at='double', k=True)
    return loc


def _connect(ctrl, attr):
    '''A direct connection to translate or rotate, at the value it has.'''
    loc = _locator()
    cmds.setAttr(f'{loc}.{attr}', *cmds.getAttr(f'{ctrl}.{attr}')[0])
    cmds.connectAttr(f'{loc}.{attr}', f'{ctrl}.{attr}')


def _drive_key(plug):
    '''A driven key that holds the value plug has while the driver is at 0.'''
    loc, value = _locator(), cmds.getAttr(plug)
    for driver in (0, 1):
        cmds.setDrivenKeyframe(plug, cd=f'{loc}.drv', dv=driver, v=value + driver)


def _drive_layer(plug):
    node, attr = plug.split('.')
    cmds.setKeyframe(node, at=attr)
    cmds.animLayer('driven_layer', attribute=[plug])
    cmds.setKeyframe(node, at=attr, animLayer='driven_layer')


def _drive_connection(plug):
    loc = _locator()
    cmds.setAttr(f'{loc}.drv', cmds.getAttr(plug))
    cmds.connectAttr(f'{loc}.drv', plug)


# {what is in the way of a switch: how to set it up}
STUCK = {
    'a layer': _drive_layer,
    'a connection': _drive_connection,
    'an expression': lambda p: cmds.expression(s=f'{p} = {float(cmds.getAttr(p))};'),
    'a driven key': _drive_key,
    'a lock': lambda p: cmds.setAttr(p, lock=True),
}


def _pose_rows(rig, mode):
    '''The controls of one mode bent, enough for any other mode to have to move.'''
    rig.set_mode(mode)
    if mode == 'fk':
        for ctrl in rig.varfk_ctrls:
            cmds.setAttr(f'{ctrl}.rotateZ', 12)
        return
    for i, ctrl in enumerate({'float': rig.float_ctrls,
                              'spline': rig.spline_ctrls[:5]}[mode]):
        cmds.setAttr(f'{ctrl}.translateY', 0.4 * i)


def _everything(rigs):
    '''
    Every channel, attribute, mode and key a match could change, and the
    joints.
    '''
    values = {}
    for rig in rigs:
        for node in rig.controls() + [rig.cog]:
            for attr in cmds.listAttr(node, k=True) or []:
                values[f'{node}.{attr}'] = cmds.getAttr(f'{node}.{attr}')
            values[f'{node} keys'] = cmds.keyframe(node, q=True, kc=True)
        values[f'{rig.rigname} mode'] = rig.mode()
        for i, m in enumerate(rt_fixture.bn_matrices(rig)):
            values.update({f'{rig.rigname} joint {i} {k}': v for k, v in enumerate(m)})
    return values


def _changed(before, after):
    return [k for k in before if abs(before[k] - after[k]) > 1e-9]


def _refusal(call, *args):
    '''The ValueError call raises as text, another error's type, or None.'''
    try:
        call(*args)
    except ValueError as err:
        return str(err)
    except Exception as err:
        return type(err).__name__
    return None


def test_stuck_switch():
    '''
    A mode switch that is locked, or driven by anything but keys, refuses
    the match: ValueError names it, no channel, mode, key or joint changes,
    and no undo step is left. It is the same for a selection where only
    one tail is stuck.
    '''
    matcher = _matcher()
    cmds.undoInfo(state=True)
    checks = []

    def refused(label, rigs, plug, call, *args):
        rt_fixture.evaluate()
        before, step = _everything(rigs), cmds.undoInfo(q=True, undoName=True)
        said = _refusal(call, *args)
        same_step = cmds.undoInfo(q=True, undoName=True) == step
        changed = _changed(before, _everything(rigs))
        rt_fixture.evaluate()
        changed += _changed(before, _everything(rigs))
        checks.extend([
            (f'{label}: refused, naming the switch', plug in str(said), str(said)),
            (f'{label}: nothing changes', not changed, ', '.join(changed[:4])),
            (f'{label}: no undo step', same_step, ''),
        ])

    for src, dst in (('float', 'spline'), ('fk', 'spline'), ('spline', 'fk')):
        for name, drive in STUCK.items():
            rig = rt_fixture.build_fixture(('C_tail',), force=True)['C_tail']
            _pose_rows(rig, src)
            drive(rig.mode_plug())
            for key in (None, True):
                refused(f'{src} -> {dst}, {name}, key={key}', [rig], rig.mode_plug(),
                        matcher.match_and_switch, rig, dst, key)
            checks.append((f'{src} -> {src}, {name}: nothing to do, not refused',
                           matcher.match_and_switch(rig, src) == {}, ''))

    rigs = rt_fixture.build_fixture(('L_tail', 'R_tail'), force=True)
    left, right = rigs['L_tail'], rigs['R_tail']
    for rig in (left, right):
        _pose_rows(rig, 'float')
    cmds.setAttr(right.mode_plug(), lock=True)
    cmds.select(left.basectrl, right.basectrl)
    refused('selection, the second tail locked', [left, right], right.mode_plug(),
            matcher.match_selected, 'ik')
    return _report('STUCK SWITCH', checks)


def test_driven_channels():
    '''
    A control channel or attribute that can't be set doesn't stop a match: it
    keeps its value, a warning names it, and the tail still switches and
    stays where the match left it.
    '''
    matcher = _matcher()
    checks = []
    # (from, to, Indiv FK, what is in the way, the control, attribute, setup)
    cases = (
        ('float', 'spline', True, 'a connected translate',
         lambda r: r.spline_ctrls[4], 'translate', _connect),
        ('float', 'spline', True, 'a connected rotate',
         lambda r: r.spline_ctrls[4], 'rotate', _connect),
        ('float', 'spline', True, 'a driven key',
         lambda r: r.spline_ctrls[4], 'translateY', lambda c, a: _drive_key(f'{c}.{a}')),
        ('fk', 'float', True, 'a connected translate',
         lambda r: r.float_ctrls[-1], 'translate', _connect),
        ('float', 'fk', True, 'a connected rotate',
         lambda r: r.indivfk_ctrls[3], 'rotate', _connect),
        ('float', 'fk', True, 'a driven key',
         lambda r: r.indivfk_ctrls[3], 'rotateZ', lambda c, a: _drive_key(f'{c}.{a}')),
        ('float', 'fk', False, 'a connected rotate',
         lambda r: r.varfk_ctrls[1], 'rotate', _connect),
        ('float', 'fk', True, 'a driven key on the stretch attribute',
         lambda r: r.basectrl, 'stretch', lambda c, a: _drive_key(f'{c}.{a}')),
    )
    warnings = []
    warning = matcher.cmds.warning
    matcher.cmds.warning = lambda msg, *a, **k: warnings.append(msg)
    try:
        for src, dst, indiv, name, pick, attr, drive in cases:
            rig = rt_fixture.build_fixture(('C_tail',), indiv_fk=indiv, force=True)['C_tail']
            _pose_rows(rig, src)
            ctrl = pick(rig)
            drive(ctrl, attr)
            rt_fixture.evaluate()
            value = cmds.getAttr(f'{ctrl}.{attr}')
            del warnings[:]
            label = f'{src} -> {dst}, {name} on {ctrl}'
            said = _refusal(matcher.match_and_switch, rig, dst)
            rt_fixture.evaluate()
            landed = rt_fixture.bn_matrices(rig)
            # A driver that moves and comes back sets its channel again
            for loc in cmds.ls('locator*', type='transform'):
                cmds.setAttr(f'{loc}.drv', 1)
                rt_fixture.evaluate()
                cmds.setAttr(f'{loc}.drv', 0)
            rt_fixture.evaluate()
            err = rt_fixture.compare_matrices(landed, rt_fixture.bn_matrices(rig))
            checks += [
                (f'{label}: no error', said is None, str(said)),
                (f'{label}: the tail switches', rig.mode() == rig.mode_index(dst), ''),
                (f'{label}: the channel keeps its value',
                 cmds.getAttr(f'{ctrl}.{attr}') == value, ''),
                (f'{label}: one warning names it',
                 len(warnings) == 1 and f'{ctrl}.{attr}' in warnings[0], str(warnings)),
                (f'{label}: the tail stays when the driver has moved', _within(err),
                 _fmt(err)),
            ]
    finally:
        matcher.cmds.warning = warning
    return _report('DRIVEN CHANNELS', checks)


def test_fk_length(rig, seed=4):
    '''
    Float into Indiv FK from a stretched and a squashed pose. FK lengthens
    only through its stretch attribute, and the spline spreads a stretch evenly
    over the bones, so once the matcher sets the attribute the match is exact
    again, scale included.
    '''
    matcher = _matcher()
    checks = []
    for stretch in LENGTH_STRETCHES:
        rt_fixture.reset_pose(rig)
        rig.set_mode('float')
        rt_fixture.evaluate()
        pose_float_stretched(rig, seed, stretch)
        before = rt_fixture.bn_matrices(rig)
        matcher.match_and_switch(rig, 'fk')
        rt_fixture.evaluate()
        err = rt_fixture.compare_matrices(before, rt_fixture.bn_matrices(rig))
        dial = cmds.getAttr(f'{rig.basectrl}.stretch')
        checks.append((f'stretched x{stretch} lands exactly', _within(err), _fmt(err)))
        checks.append((f'  by the stretch attribute', abs(dial) > 0.1, f'{dial:+.3f}'))
    rt_fixture.reset_pose(rig)
    return _report('FK LENGTH', checks)


def test_shared_length(seed=5):
    '''
    Two tails inheriting ALL TAILS take their FK length from one attribute on
    the cog. Unstretched, the attribute already serves both: matching switches
    nothing to Base. With one tail stretched, the other still wants the
    length it has, so the attribute is left alone and the stretched tail is
    switched to Base and given its length on its own attribute. Both hold their
    poses either way.
    '''
    matcher = _matcher()
    rigs = rt_fixture.build_fixture(('L_tail', 'R_tail'), main_controller=True, on_cog=True,
                                    force=True)
    left, right = rigs['L_tail'], rigs['R_tail']
    plug = matcher._stretch_plug(left)
    checks = [('both read the cog\'s attribute', plug == matcher._stretch_plug(right)
               and plug.split('.')[0] == left.cog, str(plug))]
    # A mirrored Indiv FK control that turns its joint short makes any FK
    # match on that side miss, so the pair's wiring is checked first
    checks += [(f'{r.rigname} Indiv FK turns its joints fully',
                rt_build_test.test_indiv_fk_gain(r.rigname) is True, '')
               for r in (left, right)]
    warnings = []
    warning = matcher.cmds.warning
    matcher.cmds.warning = lambda msg, *a, **k: warnings.append(msg)
    try:
        for label, stretches in (('unstretched', (1.0, 1.0)),
                                 ('one stretched', (LENGTH_STRETCHES[0], 1.0))):
            for rig in (left, right):
                rt_fixture.reset_pose(rig)
                rig.set_inherit(True)
            cmds.setAttr(plug, 0)
            for rig in (left, right):
                rig.set_mode('float')
            for i, (rig, stretch) in enumerate(zip((left, right), stretches)):
                pose_float_stretched(rig, seed + i, stretch)
            before = {r: rt_fixture.bn_matrices(r) for r in (left, right)}
            del warnings[:]
            for rig in (left, right):
                matcher.match_and_switch(rig, 'fk')
            rt_fixture.evaluate()
            err = {r: rt_fixture.compare_matrices(before[r], rt_fixture.bn_matrices(r))
                   for r in (left, right)}
            dial = cmds.getAttr(plug)
            own = cmds.getAttr(f'{left.basectrl}.stretch')
            if label == 'one stretched':
                checks += [
                    # R_tail, alone on it once L_tail leaves, may trim it
                    (f'{label}: shared attribute barely moved', abs(dial) < 0.05,
                     f'{dial:+.2e}'),
                    (f'{label}: L_tail switched to Base', not left.inherits(), ''),
                    (f'{label}:   and its own attribute set', abs(own) > 0.1, f'{own:+.3f}'),
                    (f'{label}: R_tail left on Cog', right.inherits(), ''),
                ]
            else:
                checks += [
                    (f'{label}: shared attribute barely moved', abs(dial) < 0.05, f'{dial:+.3f}'),
                    (f'{label}: both left on Cog',
                     left.inherits() and right.inherits(), ''),
                ]
            checks.append((f'{label}: no warning', not warnings,
                           ' | '.join(warnings)[:120]))
            checks += [(f'{label}: {r.rigname} held its pose', _within(err[r]),
                        _fmt(err[r])) for r in (left, right)]
    finally:
        matcher.cmds.warning = warning
    return _report('SHARED LENGTH', checks)


def test_stuck_length(seed=5):
    '''
    A tail that needs its own FK length, with a driven key on its own
    stretch attribute: the match warns that it can't set the length, and still
    switches the tail. The attribute, its driver and Inherit stay as they were.
    '''
    matcher = _matcher()
    rigs = rt_fixture.build_fixture(('L_tail', 'R_tail'), main_controller=True, on_cog=True,
                                    force=True)
    left, right = rigs['L_tail'], rigs['R_tail']
    for rig in (left, right):
        rig.set_mode('float')
    pose_float_stretched(left, seed, LENGTH_STRETCHES[0])
    pose_float_stretched(right, seed + 1, 1.0)
    own = f'{left.basectrl}.stretch'
    _drive_key(own)
    source = cmds.listConnections(own, s=True, d=False)
    warnings = []
    warning = matcher.cmds.warning
    matcher.cmds.warning = lambda msg, *a, **k: warnings.append(msg)
    try:
        said = _refusal(matcher.match_and_switch, left, 'fk')
    finally:
        matcher.cmds.warning = warning
    rt_fixture.evaluate()
    return _report('STUCK LENGTH', [
        ('no error', said is None, str(said)),
        ('the tail switches', left.mode() == left.mode_index('fk'), ''),
        ('a warning names the attribute', own in ' '.join(warnings), str(warnings)),
        ('the attribute keeps its driver',
         cmds.listConnections(own, s=True, d=False) == source, ''),
        ('the tail stays on Cog', left.inherits(), ''),
    ])


def test_switch_inherit():
    '''
    Switching Inherit once the flag has keys: Base from 1, Cog from 10, then
    to Base at 20. The pose at 20 and every earlier frame stay, with Auto Key
    off and on, and one undo takes it back. A flag without keys still
    switches for the whole shot and sets none.
    '''
    matcher = _matcher()
    checks = []
    for auto in (False, True):
        left = rt_fixture.build_fixture(('L_tail', 'R_tail'), main_controller=True,
                                        on_cog=True, force=True)['L_tail']
        label = f"Auto Key {'on' if auto else 'off'}"
        flag, own = left.inherit_plug(), f'{left.basectrl}.twist'
        shared = f'{left.cog}.all_twist'
        cmds.undoInfo(state=True)
        cmds.setAttr(shared, 30)
        matcher.switch_inherit(left, False)
        checks.append((f'{label}: no keys on the flag, none set', not left.inherits()
                       and not cmds.keyframe(flag, q=True)
                       and not cmds.keyframe(own, q=True), ''))
        cmds.setAttr(own, 5)
        for t, v in ((1, 1), (10, 0)):
            cmds.setKeyframe(flag, time=t, value=v, outTangentType='step')
        frames = (1, 5, 9, 10, 15, 19, 20)
        before = {t: rt_fixture.bn_matrices_at(left, t) for t in frames}
        moves = rt_fixture.compare_matrices(before[5], before[15])
        checks.append((f'{label}: Cog and Base are different poses',
                       moves['rot'] > 1, _fmt(moves)))
        nodes = [left.cog, left.basectrl]
        cmds.currentTime(20)
        keys = rt_fixture.key_state(nodes)
        cmds.autoKeyframe(state=auto)
        try:
            changed = matcher.switch_inherit(left, False)
            again = matcher.switch_inherit(left, False)
            state = left.inherits(), rt_fixture.key_state(nodes)
            cmds.undo()
            undone = rt_fixture.key_state(nodes) == keys and left.inherits()
            cmds.redo()
        finally:
            cmds.autoKeyframe(state=False)
        checks += [
            (f'{label}: to Base', changed and not state[0], ''),
            (f'{label}: to Base again changes nothing', again is False, ''),
            (f'{label}: one undo takes it back', undone, ''),
            (f'{label}: the flag is keyed at 20 and held at 19',
             state[1][flag][0] == [1, 10, 19, 20], str(state[1][flag][0])),
            # The base control's proxy of the flag shows its keys too
            (f'{label}: only the attribute that changes gets keys',
             [p for p in state[1] if p.startswith(left.basectrl)
              and not p.endswith('_override')] == [own], str(list(state[1]))),
        ]
        for t in frames:
            err = rt_fixture.compare_matrices(before[t], rt_fixture.bn_matrices_at(left, t))
            checks.append((f'{label}: frame {t} stays', _within(err), _fmt(err)))
        cmds.currentTime(30)
        cmds.setAttr(shared, 45)
        matcher.switch_inherit(left, True)
        checks.append((f'{label}: to Cog from 30 on, Base before it', left.inherits()
                       and cmds.getAttr(flag, time=29) == 1
                       and cmds.getAttr(own, time=29) == 30, ''))

    cmds.currentTime(40)
    cmds.setAttr(own, lock=True)
    keys = rt_fixture.key_state([left.cog])
    said = _refusal(matcher.switch_inherit, left, False)
    checks.append(('a locked attribute of its own is refused, with no keys set',
                   own in str(said) and rt_fixture.key_state([left.cog]) == keys, str(said)))
    cmds.setAttr(own, lock=False)
    matcher.switch_inherit(left, False, key=False)
    checks.append(('key=False sets no keys', not left.inherits()
                   and rt_fixture.key_state([left.cog]) == keys, ''))
    return _report('SWITCH INHERIT', checks)


def run_all(force=False, global_scales=(1.0, 2.0)):
    '''
    Build the fixture and run every check, at each global scale: a matcher
    that mixes world and local units passes at scale 1 and fails at 2.
    Opens a new scene.

    Arguments
        force (bool): Discard unsaved changes in the open scene
        global_scales (tuple): Uniform scales to put on the root control

    Return
        bool: True when every check passed
    '''
    rt_fixture.guard_unsaved(force)
    results = {}
    with rt_fixture.isolated_constants():
        rig = rt_fixture.build_fixture(('C_tail',), indiv_fk=True,
                                       num_ctrl_ik=5, force=True)['C_tail']
        root = cmds.listRelatives(rig.cog, p=True)[0]
        # A mode that misses global scale pops at scale 2 before any
        # matching, so the scaled passes below need it to hold first
        results['global scale'] = rt_build_test.test_global_scale(rig.rigname)
        for scale in global_scales:
            cmds.setAttr(f'{root}.scale', scale, scale, scale)
            print(f'\n##### global scale {scale} ({root}) #####')
            results[f'rest agreement x{scale}'] = test_rest_agreement(rig)
            results[f'sensitivity x{scale}'] = test_pose_sensitivity(rig)
            results[f'exact x{scale}'] = test_exact_directions(rig)
            results[f'fitted x{scale}'] = test_fit_directions(rig)
        cmds.setAttr(f'{root}.scale', 1, 1, 1)
        if _matcher() is not None:
            results['undo'] = test_undo(rig)
            results['keys'] = test_keys(rig)
            results['refused'] = test_refused(rig)
            results['fk length'] = test_fk_length(rig)
            # Builds its own rigs, so it comes after the tests that use rig
            results['fit reason'] = test_fit_reason()
            results['motion before'] = test_motion_before()
            results['next mode'] = test_next_mode()
            results['later match'] = test_later_match()
            results['motion before, referenced'] = test_motion_before_reference()
            results['shared switch'] = test_shared_switch()
            results['repeated names'] = test_repeated_names()
            results['stuck switch'] = test_stuck_switch()
            results['driven channels'] = test_driven_channels()
            results['shared length'] = test_shared_length()
            results['stuck length'] = test_stuck_length()
            results['switch inherit'] = test_switch_inherit()
            results['variable fk'] = test_variable_fk()
            results['long tail'] = test_long_tail()
    print('\n=== rig_tail_matchpose_test ===')
    for name, ok in results.items():
        print(f'  {"PASS" if ok else "FAIL"}  {name}')
    return all(results.values())
