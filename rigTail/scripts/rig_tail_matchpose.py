'''
# rig_tail_matchpose.py
author: Daisy Jane @gnitemouse

Match and switch: change a tail's mode without the joints moving.

The mode switch is a hard enum. Set-driven keys snap the cluster
constraints and the BN blend at whole values, so switching a posed tail
drops it onto wherever the new mode's controls happen to be. This module
first poses the new mode's controls to hold the current pose, then flips
the switch, as one undoable step.

Runs on the animator's side: everything it needs comes from the rig
manifest (rig_tail_meta), so it works on a referenced rig under any
namespace and never reads rig_tail_constants.

HOW EACH DIRECTION IS SOLVED

    Within the IK family (SplineIK, IK, Float).
        The three modes drive the same five clusters, each through its own
        weight of one parentConstraint, and the clusters are all that shape
        the curve. Every cluster's own CVs sit at its pivot, so only the
        pivot's POSITION reaches the curve: a control's rotation moves the
        controls nested under it, never its own cluster's CVs. Matching is
        therefore placing each target control on its cluster's current
        pivot, base to tip, then putting the two up-vector controls back
        where they were, since their groups follow the first and last
        control of whichever mode is active. Exact.

        Into SplineIK at a NUM_CTRL_IK other than 5 some spline controls
        drive several clusters; each is put at the mean of its clusters,
        which is a fit, not a solve.

    Into FK, with Indiv FK built.
        Every FK joint has an individual control that adds onto the
        rotation of the SDK layer directly above it. Base to tip, the
        layer's rotation is solved so the FK joint's world orientation
        equals the BN joint's, and the difference is written to the
        control. Positions then follow from the orientations and the bone
        lengths: exact while the tail is at rest length and its first
        joint is where FK's is, close otherwise.

    Out of FK into the IK family. A fit.
        Ten joints bent freely cannot all lie on a curve shaped by five
        points, so the target holds the pose as closely as it can. The
        manifest records where every IK-family control, up-vector control
        and cluster sits relative to its nearest joint at rest
        (rig_tail_meta restFit). Carried onto the FK pose's joints, those
        give a first placement and the controls' orientations. The control
        positions are then refined by damped least squares
        (Levenberg-Marquardt) on the distance from each joint to where the
        FK pose had it, with the switch already flipped so the rig itself
        evaluates every trial. A rig whose manifest predates restFit is
        refused: rebuild it.

    Into FK without Indiv FK. A fit.
        Only the variable FK controls can hold the pose: a few bends, each
        shared out over the joints under its falloff as Euler rotations.
        There is no closed-form inverse, so the same solver fits them after
        the switch, in two stages: the chain's shape first, each joint's
        turn from its parent, which converges from far off even on a long
        tail; then the joints' world orientations and positions. With
        fit_layout a second pass also slides the controls and changes their
        falloff; off by default, since those are the animator's layout.

        No FK mode stretches or moves the root joint. A stretched or
        squashed pose is matched in shape at FK's own bone lengths, so the
        tip lands short or long by the stretch; a pose whose base was moved
        lands only as close as that allows.

    Refused with NotImplementedError: out of FK on a manifest without rest
    frames, and into FK on a rig with no FK controls.

SWITCHES SHARED BY SEVERAL TAILS

    With the Main Controller, a tail following the cog's ALL switch is
    switched by writing ALL, which switches every tail following it. All
    of them are matched together, so none pops.

KEYS

    key=None (default) keys only channels that already carry animation,
    and the switch if it does, so a matched frame in an animated shot
    survives a time change. key=True keys every channel written; key=False
    keys nothing. Keys are set once, after every channel holds its final
    value, so a fit's trial values never reach a curve. Channels driven by
    anything but an animCurve are left alone and reported.

Usage:
    import rig_tail_matchpose as rt_matchpose
    import rig_tail_meta as rt_meta
    rig = rt_meta.find_rig('C_tail')
    rt_matchpose.match_and_switch(rig, 'FK')      # by name, kind or index
    rt_matchpose.match_and_switch(rig, 'float')
    rt_matchpose.match_selected('IK')             # rigs of the selected controls

Functions:
    match_and_switch: match one tail (and any sharing its switch), switch
    match_selected: match_and_switch for the rigs of the selection
    can_match: whether a direction is supported, and whether it is exact
'''

import math
from contextlib import contextmanager

import maya.cmds as cmds
import maya.api.OpenMaya as om

import rig_tail_meta as rt_meta

IK_FAMILY = ('spline', 'ik', 'float')
TRANSLATE = ('translateX', 'translateY', 'translateZ')
ROTATE = ('rotateX', 'rotateY', 'rotateZ')

# The FK fit: iterations of the solver, and the finite-difference step as
# a fraction of a bone. Each iteration evaluates the rig once per control
# coordinate (15 for five controls) plus once per damping trial.
FIT_ITERATIONS = 8
FIT_STEP = 1e-3
FIT_STEP_DEGREES = 1e-2
# How far one variable FK fit iteration may turn a control or move its
# position or falloff dial (see _levenberg_marquardt)
FIT_REACH_DEGREES = 30.0
# The shape stage of that fit stops early once it stops improving; the cap
# only matters on a far curl, which it walks to in FIT_REACH_DEGREES steps
FIT_SHAPE_ITERATIONS = 48
FIT_POLISH_ITERATIONS = 8
FIT_REACH_DIAL = 0.5


# ENTRY POINTS =========================================================

def can_match(rig, mode, source=None):
    '''
    Whether match_and_switch supports a direction, and whether it is exact.

    Arguments
        rig (RigPart): The tail
        mode: Target mode, as an index, name or kind
        source: Source mode; the current mode when None

    Return
        (bool, bool, str): supported, exact, and why when either is False
    '''
    src = rig.mode_kinds[rig.mode() if source is None else rig.mode_index(source)]
    dst = rig.mode_kinds[rig.mode_index(mode)]
    if src == dst:
        return True, True, ''
    if dst in IK_FAMILY and src in IK_FAMILY:
        if dst == 'spline' and _shared_spline_controls(rig):
            return True, False, ('SplineIK has fewer main controls than the '
                                 'curve has clusters, so it is fitted')
        return True, True, ''
    if dst == 'fk':
        if rig.indiv_fk and rig.indivfk_ctrls:
            return True, True, ''
        if not rig.varfk_ctrls:
            return False, False, 'the rig has no FK controls to pose'
        return True, False, ('variable FK is fitted: a few sliding bends '
                             'cannot hold every pose')
    if rig.rest_fit is None:
        return False, False, ('the manifest has no rest frames to fit FK '
                              'with; rebuild the rig')
    return True, False, 'FK is fitted: a five-point curve cannot hold every FK pose'


def match_and_switch(rig, mode, key=None, fit_layout=False):
    '''
    Pose the target mode's controls to hold the current pose, then switch.
    One undo step.

    Arguments
        rig (RigPart or str): The tail, or any node of it
        mode: Target mode, as an index, a mode name or a mode kind
        key (bool or None): None keys channels already animated, True keys
            every channel written, False keys nothing
        fit_layout (bool): Into variable FK, let the fit slide the controls
            and change their falloff too; off, only their rotation is fitted
            and the animator's layout stays

    Return
        dict: {rigname: (from mode, to mode)} for every tail switched

    Raises
        NotImplementedError: a direction can_match does not support
        ValueError: no such mode, or an FK-only rig with no switch
    '''
    if isinstance(rig, str):
        found = rt_meta.rig_from_node(rig)
        if found is None:
            raise ValueError(f'{rig} belongs to no rig tail')
        rig = found
    target = rig.mode_index(mode)
    plug = rig.mode_plug()
    if plug is None:
        raise ValueError(f'{rig.rigname}: FK-only rig has no mode switch')

    rigs = _rigs_on_plug(rig, plug)
    source = {r: r.mode() for r in rigs}
    for r in rigs:
        ok, _exact, why = can_match(r, target, source[r])
        if not ok:
            raise NotImplementedError(
                f'{r.rigname}: {r.modes[source[r]]} -> {r.modes[target]}: {why}')
    moving = [r for r in rigs if source[r] != target]
    if not moving:
        return {}

    written, skipped = {}, []
    with _undo_chunk('rigTail match and switch'):
        captured = {r: _capture(r, source[r]) for r in moving}
        for r in moving:
            dst = r.mode_kinds[target]
            if dst == 'fk':
                if _indiv_fk(r):
                    _pose_fk(r, captured[r], written, skipped)
            elif captured[r]['kind'] in IK_FAMILY:
                _pose_ik_family(r, captured[r], dst, written, skipped)
        _write_switch(plug, target, key)
        for r in moving:
            dst = r.mode_kinds[target]
            if dst == 'fk':
                if not _indiv_fk(r):
                    _fit_variable_fk(r, captured[r], written, skipped, fit_layout)
                continue
            if captured[r]['kind'] == 'fk':
                _fit_from_fk(r, captured[r], dst, written, skipped)
            else:
                for ctrl, world in captured[r]['upvec']:
                    _set_world(ctrl, world, written, skipped)
        _key(written, key)
    if skipped:
        cmds.warning('rigTail match: left driven channels alone: '
                     + ', '.join(sorted(set(skipped))[:8]))
    return {r.rigname: (r.modes[source[r]], r.modes[target]) for r in moving}


def match_selected(mode, key=None, fit_layout=False):
    '''
    match_and_switch for every tail a selected node belongs to.

    Return
        dict: as match_and_switch, merged over the tails
    '''
    rigs = []
    for node in cmds.ls(sl=True) or []:
        rig = rt_meta.rig_from_node(node)
        if rig is not None and rig not in rigs:
            rigs.append(rig)
    if not rigs:
        cmds.warning('rigTail match: select a control of a rig tail')
        return {}
    done = {}
    for rig in rigs:
        if rig.rigname not in done:
            done.update(match_and_switch(rig, mode, key, fit_layout))
    return done


# CAPTURE ==============================================================

def _capture(rig, source):
    '''Everything the target needs, read before anything is written.'''
    return {
        'kind': rig.mode_kinds[source],
        'bn': [_world(j) for j in rig.bn_joints],
        'pivots': [om.MPoint(cmds.xform(c, q=True, ws=True, rp=True))
                   for c in rig.clusters],
        'drivers': [_cluster_targets(rig, c) for c in rig.clusters],
        'upvec': [(c, _world(c)) for c in rig.upvec_ctrls],
    }


def _cluster_targets(rig, cluster):
    '''{kind: control} driving one cluster, read off its parentConstraint.'''
    con = cmds.listRelatives(cluster, type='parentConstraint') or []
    targets = cmds.parentConstraint(con[0], q=True, targetList=True) if con else []
    out = {}
    for kind, ctrls in (('spline', rig.spline_ctrls), ('ik', rig.ik_ctrls),
                        ('float', rig.float_ctrls)):
        for t in targets or []:
            if t in ctrls:
                out[kind] = t
    return out


def _shared_spline_controls(rig):
    drivers = [_cluster_targets(rig, c).get('spline') for c in rig.clusters]
    drivers = [d for d in drivers if d]
    return len(set(drivers)) != len(drivers)


# WITHIN THE IK FAMILY =================================================

def _placements(drivers, dst):
    '''{target control: [cluster index]}, in dependency order.'''
    out = {}
    for i, d in enumerate(drivers):
        if d.get(dst):
            out.setdefault(d[dst], []).append(i)
    return {c: out[c] for c in _dependency_order(list(out))}


def _place(placements, positions, rotations, written, skipped):
    '''
    Put each control at a world position with a world orientation, in
    dependency order, so a nested control is placed after the one it
    follows has moved.
    '''
    for ctrl in placements:
        rot = rotations.get(ctrl)
        world = om.MTransformationMatrix(rot if rot is not None else _world(ctrl))
        world.setTranslation(positions[ctrl], om.MSpace.kWorld)
        _set_world(ctrl, world.asMatrix(), written, skipped)


def _pose_ik_family(rig, cap, dst, written, skipped):
    '''Each target control on its cluster's pivot, base to tip.'''
    src = cap['kind']
    placements = _placements(cap['drivers'], dst)
    positions, rotations = {}, {}
    for ctrl, indices in placements.items():
        mean = om.MVector()
        for i in indices:
            mean += om.MVector(cap['pivots'][i])
        positions[ctrl] = mean / len(indices)
        # A control's rotation never reaches its own cluster, so it is
        # free in the target: take the one the animator was looking at
        source = cap['drivers'][indices[0]].get(src)
        rotations[ctrl] = _world(source) if source else None
    _place(placements, positions, rotations, written, skipped)


# OUT OF FK ============================================================

def _fit_from_fk(rig, cap, dst, written, skipped):
    '''
    Fit the IK-family target to an FK pose: a first placement carried from
    the rest frames, then damped least squares on the joint positions.
    Runs after the switch, so every trial is the rig's own evaluation.
    '''
    fit = rig.rest_fit
    frames = [_unscaled(m) for m in cap['bn']]
    scale = rt_meta.rig_scale(rig) / (fit.get('scale') or 1.0)

    def carried(joint, values):
        '''A rest-relative matrix carried onto the joint's current frame.'''
        m = list(values)
        for k in (12, 13, 14):
            m[k] *= scale
        return om.MMatrix(m) * frames[joint]

    placements = _placements(cap['drivers'], dst)
    ctrls = rig.nodes({'spline': 'splineCtrls', 'ik': 'ikCtrls',
                       'float': 'floatCtrls'}[dst])
    rotations = {c: carried(*row) for c, row in zip(ctrls, fit[dst])}
    upvecs = [(c, carried(*row)) for c, row in zip(rig.upvec_ctrls, fit['upvec'])]
    pivots = [om.MPoint(*[v * scale for v in local]) * frames[j]
              for j, local in fit['clusters']]

    # Unknowns: each control's world position, then a rotation vector per
    # up-vector control turning it from its carried orientation. The spline
    # handle reads its twist off the up-vectors' rotation (Object Rotation
    # Up, start and end), so those set how the twist runs down the tail.
    order = list(placements)
    x = []
    for ctrl in order:
        mean = om.MVector()
        for i in placements[ctrl]:
            mean += om.MVector(pivots[i])
        mean /= len(placements[ctrl])
        x += [mean.x, mean.y, mean.z]
    x += [0.0] * (3 * len(upvecs))

    error, bone = _joint_error(rig.bn_joints, frames)
    steps = [FIT_STEP * bone] * (3 * len(order)) + [FIT_STEP] * (3 * len(upvecs))

    def residual(params):
        positions = {c: om.MVector(*params[3 * i:3 * i + 3])
                     for i, c in enumerate(order)}
        _place(placements, positions, rotations, written, skipped)
        base = 3 * len(order)
        for k, (ctrl, world) in enumerate(upvecs):
            turn = params[base + 3 * k:base + 3 * k + 3]
            _set_world(ctrl, _turned(world, turn), written, skipped)
        return error()

    x = _levenberg_marquardt(residual, x, steps)
    residual(x)


def _joint_error(joints, frames):
    '''
    The error every fit minimises, and the mean bone length it is scaled
    by: each joint's distance from its target frame, and that of points a
    bone's length along its Y and Z axes. A degree off then costs about
    what a bone-length-wide degree of position does, so neither swamps the
    other.

    Return
        (callable, float): error() -> flat list of residuals; bone length
    '''
    origins = [_joint_points(f, 1.0)[0] for f in frames]
    bones = [(b - a).length() for a, b in zip(origins, origins[1:])]
    bone = (sum(bones) / max(len(bones), 1)) or 1.0
    targets = [_joint_points(f, bone) for f in frames]

    def error():
        out = []
        for joint, want in zip(joints, targets):
            have = _joint_points(_unscaled(_world(joint)), bone)
            for h, w in zip(have, want):
                out += [h.x - w.x, h.y - w.y, h.z - w.z]
        return out
    return error, bone


# INTO VARIABLE FK =====================================================

def _fit_variable_fk(rig, cap, written, skipped, fit_layout):
    '''
    Fit the variable FK controls to the captured pose, after the switch.
    Each control's rotation, summed with the controls before it, is shared
    out over the joints under its falloff as Euler rotations on its own SDK
    layer; there is no closed-form inverse, so the rig evaluates each trial.

    The unknowns are what each layer receives, the running sum of the
    controls' rotations up to it, not the controls' own values: a layer's
    sum turns only that layer, whereas a control's value turns every layer
    after it, so the controls trade large opposite rotations at almost no
    cost and the fit runs off to thousands of degrees. Values are written
    back as differences of consecutive sums.

    The target is the captured pose at the FK chain's bone lengths (see
    _unstretched), and the fit starts from whichever is closer, the
    controls as they are or zeroed, with steps capped at FIT_REACH_DEGREES.
    With fit_layout a second fit then frees position and falloff too, kept
    inside their attribute limits, starting from the first fit's answer:
    fitted together from the start they converge slower and can settle
    worse than rotation alone.
    '''
    joints = rig.bn_joints
    goal = _unstretched([_unscaled(m) for m in cap['bn']], joints)
    rotations = [f'{c}.{a}' for c in rig.varfk_ctrls for a in ROTATE]
    n_rot = len(rotations)

    def fit(plugs, steps, limits, starts, iterations, reach):
        def apply(params):
            values = _differences(params[:n_rot]) + list(params[n_rot:])
            for plug, value, (lo, hi) in zip(plugs, values, limits):
                if lo is not None:
                    value = max(value, lo)
                if hi is not None:
                    value = min(value, hi)
                _set(plug, value, written, skipped)

        local = _local_error(joints, goal)
        world = _world_error(joints, goal)
        costs = []
        for s in starts:
            apply(s)
            r = local()
            costs.append(_dot(r, r))
        x = starts[costs.index(min(costs))]
        # Shape first, in joint-local rotations: a layer turns only the
        # joints under its falloff, almost linearly, so this converges from
        # far away. Scored in world space from the start, a turn near the
        # base swings a long tail's tip so far that the fit settles on a
        # wrong branch, controls at hundreds of degrees and the tip flipped.
        # Then polish in world space, where small turns left near the base
        # would otherwise add up to a drifting tip.
        for error, count in ((local, FIT_SHAPE_ITERATIONS), (world, iterations)):
            def residual(params, error=error):
                apply(params)
                return error()
            x = _levenberg_marquardt(residual, x, steps, count, reach)
        apply(x)

    current = _running([cmds.getAttr(p) for p in rotations])
    starts = [current] if not any(current) else [current, [0.0] * n_rot]
    fit(rotations, [FIT_STEP_DEGREES] * n_rot, [(None, None)] * n_rot,
        starts, FIT_POLISH_ITERATIONS, [FIT_REACH_DEGREES] * n_rot)
    if not fit_layout:
        return

    plugs, steps = list(rotations), [FIT_STEP_DEGREES] * n_rot
    limits, reach = [(None, None)] * n_rot, [FIT_REACH_DEGREES] * n_rot
    for ctrl in rig.varfk_ctrls:
        for attr in ('position', 'falloff'):
            if cmds.attributeQuery(attr, n=ctrl, ex=True):
                plugs.append(f'{ctrl}.{attr}')
                steps.append(FIT_STEP)
                limits.append(_limits(ctrl, attr))
                reach.append(FIT_REACH_DIAL)
    start = _running([cmds.getAttr(p) for p in rotations]) \
        + [cmds.getAttr(p) for p in plugs[n_rot:]]
    fit(plugs, steps, limits, [start], 3 * FIT_POLISH_ITERATIONS, reach)


def _running(values):
    '''Control rotations (x, y, z per control) -> each layer's running sum.'''
    out = []
    for i, v in enumerate(values):
        out.append(v + (out[i - 3] if i >= 3 else 0.0))
    return out


def _differences(sums):
    '''Running sums -> the control rotations that produce them.'''
    return [s - (sums[i - 3] if i >= 3 else 0.0) for i, s in enumerate(sums)]


def _unstretched(frames, joints):
    '''
    The target chain rebuilt from the root with its orientations but the
    FK chain's own bones: each joint placed off its parent where the FK
    chain places it. No FK mode stretches, so a stretched or squashed Float
    or IK pose has joint positions FK cannot reach; fitted to them, the
    chain coils to put its joints near targets its bones are too long or
    short for. An unstretched pose comes back unchanged.
    '''
    have = [_world(j) for j in joints]
    out = [om.MMatrix(frames[0])]
    tip = om.MVector(frames[0][12], frames[0][13], frames[0][14])
    for i in range(1, len(frames)):
        bone = om.MVector(have[i][12] - have[i - 1][12], have[i][13] - have[i - 1][13],
                          have[i][14] - have[i - 1][14])
        bone *= _rotation_only(have[i - 1]).inverse()
        tip = tip + bone * _rotation_only(frames[i - 1])
        m = om.MTransformationMatrix(frames[i])
        m.setTranslation(tip, om.MSpace.kWorld)
        out.append(m.asMatrix())
    return out


def _local_error(joints, frames):
    '''
    Each joint's orientation relative to its parent joint, against the
    target's, as rotation vectors in radians; the first joint is taken in
    world space. Zero exactly when the chain has the target's shape,
    wherever its root stands.
    '''
    def locals_of(world):
        rot = [_rotation_only(m) for m in world]
        return [rot[0]] + [rot[i] * rot[i - 1].inverse() for i in range(1, len(rot))]
    want = locals_of(frames)

    def error():
        have = locals_of([_world(j) for j in joints])
        out = []
        for h, w in zip(have, want):
            out += _rotation_vector(w * h.inverse())
        return out
    return error


def _world_error(joints, frames):
    '''
    Each joint's world orientation against the target's, as a rotation
    vector in radians, and its distance from the target in bone lengths,
    so a radian of turn and a bone of drift cost alike.

    _joint_error scores orientation through points off each joint's Y and
    Z axes instead; on a long chain whose twist the controls cannot spread
    as the pose has it, that lets the fit buy twist with bend, tens of
    degrees of it.
    '''
    want = [(_rotation_only(f), om.MVector(f[12], f[13], f[14])) for f in frames]
    bones = [(b[1] - a[1]).length() for a, b in zip(want, want[1:])]
    bone = (sum(bones) / max(len(bones), 1)) or 1.0

    def error():
        out = []
        for joint, (rot, point) in zip(joints, want):
            have = _world(joint)
            out += _rotation_vector(rot * _rotation_only(have).inverse())
            out += [(have[12] - point.x) / bone, (have[13] - point.y) / bone,
                    (have[14] - point.z) / bone]
        return out
    return error


def _rotation_only(matrix):
    tm = om.MTransformationMatrix(_unscaled(matrix))
    tm.setTranslation(om.MVector(), om.MSpace.kWorld)
    return tm.asMatrix()


def _rotation_vector(matrix):
    '''A rotation matrix as axis times angle, radians.'''
    q = om.MTransformationMatrix(matrix).rotation(asQuaternion=True)
    if q.w < 0:
        q = om.MQuaternion(-q.x, -q.y, -q.z, -q.w)
    s = (q.x * q.x + q.y * q.y + q.z * q.z) ** 0.5
    if s < 1e-12:
        return [2 * q.x, 2 * q.y, 2 * q.z]
    angle = 2 * math.atan2(s, q.w)
    return [q.x / s * angle, q.y / s * angle, q.z / s * angle]


def _limits(node, attr):
    '''An attribute's hard minimum and maximum, None where it has none.'''
    lo = cmds.attributeQuery(attr, n=node, minimum=True) \
        if cmds.attributeQuery(attr, n=node, minExists=True) else [None]
    hi = cmds.attributeQuery(attr, n=node, maximum=True) \
        if cmds.attributeQuery(attr, n=node, maxExists=True) else [None]
    return lo[0], hi[0]


def _joint_points(frame, reach):
    '''A joint's position and the points reach along its Y and Z axes.'''
    origin = om.MPoint(frame[12], frame[13], frame[14])
    y = om.MVector(frame[4], frame[5], frame[6]).normal() * reach
    z = om.MVector(frame[8], frame[9], frame[10]).normal() * reach
    return [origin, origin + y, origin + z]


def _turned(world, vector):
    '''world turned in place by a rotation vector (axis times radians).'''
    v = om.MVector(*vector)
    angle = v.length()
    if angle < 1e-12:
        return world
    q = om.MQuaternion(angle, v / angle)
    tm = om.MTransformationMatrix(world)
    t = tm.translation(om.MSpace.kWorld)
    rot = om.MTransformationMatrix(_unscaled(world))
    rot.setTranslation(om.MVector(), om.MSpace.kWorld)
    out = om.MTransformationMatrix(rot.asMatrix() * q.asMatrix())
    out.setTranslation(t, om.MSpace.kWorld)
    return out.asMatrix()


def _levenberg_marquardt(residual, x, steps, iterations=FIT_ITERATIONS, reach=None):
    '''
    Minimise |residual(x)|^2 with a forward-difference Jacobian, one step
    size per unknown. Small and dense (21 unknowns for five controls and
    two up-vectors), so it is solved directly here rather than pulling in
    numpy, which an animator's Maya may not ship.

    reach, one per unknown, caps how far a single iteration may move it;
    a longer step is shortened as a whole, keeping its direction. Far from
    the answer the linear model behind each step is wrong, and an uncapped
    first step can throw a rotation hundreds of degrees onto a branch the
    fit never comes back from.
    '''
    r = residual(x)
    cost = _dot(r, r)
    damping = 1e-3
    n = len(x)
    for _ in range(iterations):
        if cost < 1e-16:
            break
        columns = []
        for k in range(n):
            trial = list(x)
            trial[k] += steps[k]
            rk = residual(trial)
            columns.append([(a - b) / steps[k] for a, b in zip(rk, r)])
        jtj = [[_dot(columns[i], columns[j]) for j in range(n)] for i in range(n)]
        jtr = [_dot(columns[i], r) for i in range(n)]
        improved = False
        for _ in range(8):
            a = [[jtj[i][j] + (damping * (jtj[i][i] + 1e-12) if i == j else 0.0)
                  for j in range(n)] for i in range(n)]
            dx = _solve(a, [-v for v in jtr])
            if dx is None:
                damping *= 10.0
                continue
            if reach:
                over = max(abs(d) / r for d, r in zip(dx, reach))
                if over > 1.0:
                    dx = [d / over for d in dx]
            trial = [a_ + d for a_, d in zip(x, dx)]
            rt = residual(trial)
            trial_cost = _dot(rt, rt)
            if trial_cost < cost:
                gain = cost - trial_cost
                x, r, cost = trial, rt, trial_cost
                damping = max(damping / 3.0, 1e-9)
                improved = True
                break
            damping *= 4.0
        if not improved or gain < 1e-9 * cost:
            break
    return x


def _dot(a, b):
    return sum(p * q for p, q in zip(a, b))


def _solve(a, b):
    '''Gaussian elimination with partial pivoting; None when singular.'''
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(m[r][col]))
        if abs(m[pivot][col]) < 1e-14:
            return None
        m[col], m[pivot] = m[pivot], m[col]
        for r in range(col + 1, n):
            f = m[r][col] / m[col][col]
            if f:
                for c in range(col, n + 1):
                    m[r][c] -= f * m[col][c]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        x[r] = (m[r][n] - sum(m[r][c] * x[c] for c in range(r + 1, n))) / m[r][r]
    return x


# INTO FK ==============================================================

def _pose_fk(rig, cap, written, skipped):
    '''
    Each FK joint turned to its BN joint's world orientation, through the
    individual control on the SDK layer above it, base to tip.
    '''
    for jnt, ctrl, bn in zip(rig.fk_joints, rig.indivfk_ctrls, cap['bn']):
        sdk = (cmds.listRelatives(jnt, p=True, fullPath=True) or [None])[0]
        if sdk is None:
            continue
        joint_world = _world(jnt)
        sdk_world = _world(sdk)
        rel = joint_world * sdk_world.inverse()

        # The BN joint's orientation where the FK joint stands: FK cannot
        # move a joint, only turn the chain above it
        want = om.MTransformationMatrix(_unscaled(bn))
        want.setTranslation(om.MTransformationMatrix(joint_world)
                            .translation(om.MSpace.kWorld), om.MSpace.kWorld)
        sdk_new = rel.inverse() * _rescaled(want.asMatrix(), joint_world)

        current = cmds.getAttr(f'{sdk}.rotate')[0]
        euler = _local_euler(sdk, sdk_new, current)
        delta = [euler[i] - current[i] for i in range(3)]
        signs = _rotation_signs(ctrl)
        values = [cmds.getAttr(f'{ctrl}.{a}') for a in ROTATE]
        for attr, value, d, sign in zip(ROTATE, values, delta, signs):
            _set(f'{ctrl}.{attr}', value + d / sign, written, skipped)


def _indiv_fk(rig):
    return bool(rig.indiv_fk and rig.indivfk_ctrls)


def _rotation_signs(ctrl):
    '''The mirror multiply between a control's rotate and the sum, if any.'''
    out = cmds.listConnections(f'{ctrl}.rotate', d=True, s=False,
                               type='multiplyDivide', scn=True) or []
    if out:
        signs = cmds.getAttr(f'{out[0]}.input2')[0]
        return [s if abs(s) > 1e-9 else 1.0 for s in signs]
    return [1.0, 1.0, 1.0]


# MATRIX HELPERS =======================================================

def _world(node):
    return om.MMatrix(cmds.getAttr(f'{node}.worldMatrix[0]'))


def _unscaled(matrix):
    tm = om.MTransformationMatrix(matrix)
    tm.setScale((1.0, 1.0, 1.0), om.MSpace.kWorld)
    tm.setShear((0.0, 0.0, 0.0), om.MSpace.kWorld)
    return tm.asMatrix()


def _rescaled(matrix, like):
    '''matrix with the scale of like, so a squashed joint stays squashed.'''
    tm = om.MTransformationMatrix(matrix)
    tm.setScale(om.MTransformationMatrix(like).scale(om.MSpace.kWorld),
                om.MSpace.kWorld)
    return tm.asMatrix()


def _parent_space(node):
    '''What a node's own channels sit in: offsetParentMatrix x parentMatrix.'''
    opm = om.MMatrix(cmds.getAttr(f'{node}.offsetParentMatrix'))
    parent = om.MMatrix(cmds.getAttr(f'{node}.parentMatrix[0]'))
    return opm * parent


def _local_euler(node, world, current):
    '''
    The rotate values that put node at world orientation, in its rotate
    order, nearest the values it holds now so a keyed curve does not flip.
    '''
    local = world * _parent_space(node).inverse()
    euler = om.MTransformationMatrix(local).rotation()
    order = cmds.getAttr(f'{node}.rotateOrder')
    euler = euler.reorder(order)
    near = om.MEulerRotation([om.MAngle(v, om.MAngle.kDegrees).asRadians()
                              for v in current], order)
    euler = euler.closestSolution(near)
    return [om.MAngle(a).asDegrees() for a in (euler.x, euler.y, euler.z)]


def _set_world(ctrl, world, written, skipped):
    '''Put a control at a world matrix through whichever channels are free.'''
    local = world * _parent_space(ctrl).inverse()
    tm = om.MTransformationMatrix(local)
    t = tm.translation(om.MSpace.kTransform)
    current = cmds.getAttr(f'{ctrl}.rotate')[0]
    rot = _local_euler(ctrl, world, current)
    # Translate is what reaches the curve, so a channel that cannot take it
    # is reported; rotation is optional, since Float locks it
    for attr, value in zip(TRANSLATE, (t.x, t.y, t.z)):
        _set(f'{ctrl}.{attr}', value, written, skipped)
    for attr, value in zip(ROTATE, rot):
        _set(f'{ctrl}.{attr}', value, written, skipped, optional=True)


def _dependency_order(ctrls):
    '''
    Parents before children, and controls whose group is constrained (the
    SplineIK mid, which follows bot and top) after everything else.
    '''
    def rank(ctrl):
        path = cmds.ls(ctrl, long=True)[0]
        grp = cmds.listRelatives(ctrl, p=True, fullPath=True) or []
        constrained = bool(grp and cmds.listRelatives(grp[0], type='constraint'))
        return (constrained, path.count('|'))
    return sorted(ctrls, key=rank)


# WRITING ==============================================================

def _animated(plug):
    '''(driven, by an animCurve) for a plug's incoming connection.'''
    src = cmds.listConnections(plug, s=True, d=False, scn=True) or []
    return bool(src), bool(src) and cmds.nodeType(src[0]).startswith('animCurve')


def _set(plug, value, written, skipped, optional=False):
    '''
    Write one channel and remember its final value for _key. Locked or
    non-keyable channels are skipped quietly when optional (a Float
    control's locked rotation); a channel driven by anything but an
    animCurve is reported instead of overwritten.
    '''
    if cmds.getAttr(plug, lock=True) or not cmds.getAttr(plug, keyable=True):
        if not optional:
            skipped.append(plug)
        return
    if plug not in written:
        driven, animated = _animated(plug)
        if driven and not animated:
            skipped.append(plug)
            return
    if abs(cmds.getAttr(plug) - value) >= 1e-12:
        cmds.setAttr(plug, value)
    written[plug] = value


def _key(written, key):
    '''Key the final values: all of them, or those already animated.'''
    if key is False:
        return
    for plug, value in written.items():
        if key or _animated(plug)[1]:
            node, attr = plug.split('.', 1)
            cmds.setKeyframe(node, attribute=attr, value=value)


def _write_switch(plug, index, key):
    driven, animated = _animated(plug)
    if driven and not animated:
        src = cmds.listConnections(plug, s=True, d=False, scn=True)[0]
        raise ValueError(f'{plug} is driven by {src}; cannot switch it')
    cmds.setAttr(plug, index)
    if key or (key is None and animated):
        node, attr = plug.split('.', 1)
        cmds.setKeyframe(node, attribute=attr, value=index)


def _rigs_on_plug(rig, plug):
    '''Every tail in the rig's namespace that one switch plug decides.'''
    rigs = [r for r in rt_meta.find_rigs(rig.namespace) if r.mode_plug() == plug]
    return rigs or [rig]


@contextmanager
def _undo_chunk(name):
    cmds.undoInfo(openChunk=True, chunkName=name)
    try:
        yield
    finally:
        cmds.undoInfo(closeChunk=True)
