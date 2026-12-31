'''
# rig_tail_matchpose.py
author: Daisy Jane @gnitemouse

Match and switch: changes a tail's mode without moving its joints.

This header is a guide to the module. It starts with switching a tail from
a script, then says how a match runs and how each direction is solved, and
ends with how to add to it. For the directions that work and how close each
one is, see Matching a pose in rig_tail_documentation.md.

USING IT

    Select a control of the tail and name the mode to switch to:

        import rig_tail_matchpose as rt_matchpose
        rt_matchpose.match_selected('IK')

    To switch a tail without selecting it, find it by name:

        import rig_tail_meta as rt_meta
        rig = rt_meta.find_rig('C_tail')
        rt_matchpose.match_and_switch(rig, 'FK')

    A mode is given by name, kind ('spline', 'ik', 'float', 'fk') or index.
    The key argument decides what is keyed: None keys every channel written
    if the mode switch has keys, and otherwise only the channels that already
    have animation. True keys every channel written, and False keys nothing.
    A channel that gets a key is also held on the frame before
    (see WHAT IS KEYED).

HOW A MATCH RUNS

    match_and_switch does this in one undo step:

    1. can_match checks the direction, and an unsupported one raises
       NotImplementedError. A switch that is locked, or driven by anything
       but keys, raises ValueError. Nothing has changed yet in either case.
    2. _capture reads the pose: the BN joints, the cluster pivots and the
       up-vector controls.
    3. For a switch into FK, _fit_lengths sets the stretch attribute so that
       the FK chain is as long as the pose.
    4. The new mode's controls are placed, and write_switch changes the
       mode. Directions that are fitted run after the switch, so that each
       trial moves the BN joints.
    5. key_written sets the keys once, after every channel has its final
       value. Auto Key is off until then, so the trial values of a fit never
       get into a curve.

WHAT IS KEYED

    A key on the current frame alone would also bend the curve before it,
    back to the key before. _key therefore writes two keys for a channel:

    1. On the frame before, a key that is inserted into the old curve, so
       that everything up to it keeps its shape. A key that is already
       there keeps its value, and _freeze fixes the slope into it, which
       Maya would otherwise work out again from the new key. A channel
       without keys gets its old value there.
    2. On the current frame, the new value.

    The first key's out tangent is stepped. Between the two frames, which
    motion blur samples, the old mode or space is still on, and the new
    values belong to the new one.

    A channel that ends up at the value it had only gets keys inserted, and
    its curve doesn't change at all.

    A channel without keys has one value for the whole shot. Once the switch
    has keys, another part of the shot can be using that value: the frames of
    an earlier match, for a control of the same mode or an up-vector control,
    which every mode uses. With a keyed switch, a match therefore keys every
    channel it writes (key_for_switch).

    The channels that every mode uses need more: the up-vector controls and
    the tail's own stretch attribute. The group of an up-vector control follows
    the end control of the active mode, so the same value is another place in
    another mode. If the switch is keyed to another mode later on, a curve
    that ran on to its next key would move the tail while the new mode is
    still on, towards a value that belongs to the other one. So
    _keep_next_mode first keys the old value on the frame of that change, and
    _hold_to_next_mode holds the matched value up to it.

HOW EACH DIRECTION IS SOLVED

    Between SplineIK, IK and Float (_pose_ik_family)

        The three modes drive the same clusters, and only the clusters
        shape the curve. The CVs of a cluster sit at its pivot, so only the
        position of the pivot matters. Each new control goes on the pivot
        of its cluster, base to tip. The up-vector controls are then put
        back, because their groups follow the end controls of the active
        mode. This is exact.

        If there are more clusters than main SplineIK controls, some
        controls drive several clusters. Each one goes to the mean of its
        clusters, and the match is close instead of exact.

    Into FK with Indiv FK (_pose_fk)

        Every joint has its own control, which adds to the rotation of the
        SDK group above it. Each control is given the rotation that turns
        its FK joint like the BN joint, base to tip. This is exact while
        the bones have their FK length and the first joint hasn't moved.

    Out of FK (_fit_from_fk)

        FK can bend each joint on its own, and a curve with fewer points
        can't follow every bend, so this is a fit. A least-squares solver
        (Levenberg-Marquardt) moves the controls and tilts the up-vector
        controls until each BN joint is close to the pose.

        A curled pose has several good answers, and a search that starts at
        the pose can find a different one on each side of a mirrored pair.
        The fit starts at the rest pose instead, where the answer is known:
        every control at zero. It then walks to the FK pose in
        FIT_FROM_FK_STAGES steps, and each step starts from the answer of
        the one before.

        The manifest stores where each control sits at rest, relative to
        its nearest joint (restFit). That gives the controls their
        orientation, and moves them along with the joints between steps.

        This fit has many unknowns, and measuring the Jacobian costs one
        trial for each. Each step measures it once and then corrects it
        after every iteration (update in _levenberg_marquardt). The last
        step ends with FIT_FROM_FK_POLISH iterations that measure it afresh.

    Into FK without Indiv FK (_fit_variable_fk)

        Each variable FK control shares its rotation out over the joints
        under its falloff, so this is a fit too. It runs in two stages:

        a. Shape: how much each joint turns from its parent. This gets
           close even from far away.
        b. Placement: the world orientation and position of each joint, so
           that small errors at the base don't add up at the tip.

        The trials run on a model of the chain in Python (_VariableFk), and
        the answer is written to the rig once. If the model can't reproduce
        the rig, the trials run on the rig, and _VariableFk.refused has the
        reason. The up-vector base control isn't fitted. _turn_root solves
        it after every trial, so the first joint always matches.

        fit_layout=True also moves the controls along the tail and changes
        their falloff. It tries several starting layouts and keeps the
        closest. It is off by default because the layout is the animator's.

    The length of FK (_fit_lengths)

        FK gets longer only through a stretch attribute, and stretches every
        bone alike. The target is the pose rebuilt with those bone lengths
        (_unstretched), so an unevenly stretched pose keeps its shape and
        may end short or long at the tip.

        Tails on Inherit: Cog share the ALL TAILS attribute. It is set only if
        they all need the same value. Otherwise each tail that needs
        another length is switched to Base and gets it on its own attribute.

HOW INHERIT IS SWITCHED

    switch_inherit sets a tail's Inherit flag. While the flag has no keys,
    RigPart.set_inherit does it for the whole shot, and to Base it copies
    the ALL TAILS keys too.

    Once the flag has keys, other frames may be on Base already and use the
    tail's own attributes. So the switch works like a match: the flag gets a
    key on the current frame, and to Base, the tail's own attributes get one at
    the values the tail shows there. All of them are held on the frame before
    (_key).

ADDING TO IT

    A new mode in the IK family: add its kind to IK_FAMILY, and the list of
    its controls to _cluster_targets and _fit_from_fk. The manifest has to
    record the controls and their rest frames (rig_tail_meta).

    A new node type between the variable FK controls and the joints: teach
    it to _VariableFk._compile_math. Without that, the fit still works but
    runs on the rig, which is slow.

    rig_tail_matchpose_test measures every direction on a built rig.

THINGS TO WATCH FOR

    The module runs in an animator's scene, where the rig may be referenced
    and the build modules may not be loaded. It reads the rig through its
    manifest, and never reads rig_tail_constants.

    Score orientation as well as position. A fit on positions alone, or on
    points held at a distance from each joint, trades twist for position.

    Tilt an up-vector control only about the two axes square to its up
    axis. Turning it about the up axis changes nothing, so the solver
    drifts along it until the twist flips.

    Fit the running sums of the variable FK rotations, not the values of
    the controls. A control turns every joint after it, and neighboring
    controls would drift to large opposite rotations.

    Locked channels, and channels driven by anything but keys, are left
    alone and named in a warning. A driven key counts as driven, because
    its driver sets the value again later.

    Up-vector and stretch keys between a match and the next mode change belong
    to the old mode. They are the animator's, so they stay, and the channels
    move towards them. An ALL TAILS stretch attribute isn't held either,
    because it also moves the other tails.

    A curve that repeats outside its keys (Cycle, Cycle with Offset or
    Oscillate) repeats the new keys too, so a switch does change its earlier
    frames.

    The solver is written out here because Maya may not ship numpy.

Functions:
    match_and_switch: match one tail and switch it
    match_selected: match_and_switch for the tails of the selection
    can_match: whether a direction is supported, and whether it is exact
    check_match: raise what a match would raise, and change nothing
    switch_inherit: set a tail's Inherit flag, with keys if it has them
    Used by rig_tail_space too:
        set_world: put a control at a world matrix through its free channels
        write_switch: write an enum switch, keyed if it is animated
        key_for_switch: whether a switch keys everything it writes
        key_written: key the channels that a match wrote, and hold them on
            the frame before
        auto_key_off: turn Auto Key off while it is open
        undo_chunk: make everything inside it one undo step
        cached: look up plugs once while it is open
'''

import math
from contextlib import contextmanager

import maya.cmds as cmds
import maya.api.OpenMaya as om

import rig_tail_meta as rt_meta

IK_FAMILY = ('spline', 'ik', 'float')
TRANSLATE = ('translateX', 'translateY', 'translateZ')
ROTATE = ('rotateX', 'rotateY', 'rotateZ')

# The fits' solver: its default iteration count, and the finite-difference
# step as a fraction of a bone. Each iteration evaluates the rig once per
# unknown plus once per damping trial.
FIT_ITERATIONS = 8
# Out of FK: iterations, most of which the solver's stall test cuts short,
# and how far one may move a control, in bones (turns use FIT_REACH_DEGREES)
FIT_FROM_FK_ITERATIONS = 16
# Steps on the way from the rig's rest pose to the FK pose, and the
# iterations each step before the last gets (see _fit_from_fk)
FIT_FROM_FK_STAGES = 5
FIT_FROM_FK_STAGE_ITERATIONS = 3
# Iterations with the Jacobian measured afresh, after the last step's fit
FIT_FROM_FK_POLISH = 2
FIT_REACH_BONES = 2.0
FIT_STEP = 1e-3
FIT_STEP_DEGREES = 1e-2
# How far one variable FK fit iteration may turn a control or move its
# position or falloff attribute (see _levenberg_marquardt)
FIT_REACH_DEGREES = 30.0
# The shape stage of that fit stops early once it stops improving; the cap
# only matters on a far curl, which it walks to in FIT_REACH_DEGREES steps
FIT_SHAPE_ITERATIONS = 48
FIT_POLISH_ITERATIONS = 8
FIT_REACH_DIAL = 0.5
# fit_layout runs its full fit from this many of the starting layouts
# _layouts offers, the ones a rotation-only fit scores best at
FIT_LAYOUT_STARTS = 2
# A stretch attribute shared by several tails (the Main Controller's ALL TAILS)
# is set only when it gives every one of them its length within this fraction
FIT_LENGTH_AGREE = 2e-3

# Keying (see _key): how far a value may be from the curve and still count as
# the same, and how close in frames two times are one key
KEY_SAME = 1e-6
KEY_NEAR = 1e-3
# Tangent types whose slope a new key doesn't change
KEPT_TANGENTS = ('fixed', 'linear', 'flat', 'step', 'stepnext')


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
    # The fit is onto the IK curve, which has a point for each cluster. Count
    # them on the rig: NUM_CTRL_IK may have changed since it was built, and
    # a referenced rig was built with someone else's settings
    return True, False, (f'FK is fitted: a {len(rig.clusters)}-point curve '
                         'cannot hold every FK pose')


def match_and_switch(rig, mode, key=None, fit_layout=False):
    '''
    Pose the target mode's controls to hold the current pose, then switch.
    One undo step.

    Arguments
        rig (RigPart or str): The tail, or any node of it
        mode: Target mode, as an index, a mode name or a mode kind
        key (bool or None): None keys every channel written if the switch
            has keys, and otherwise those already animated. True keys every
            channel written, False keys nothing
        fit_layout (bool): Into variable FK, let the fit slide the controls
            and change their falloff too; off, only their rotation is fitted
            and the animator's layout stays

    Return
        dict: {rigname: (from mode, to mode)}; empty when the tail was in
            the mode already

    Raises
        NotImplementedError: a direction can_match does not support
        ValueError: no such mode, an FK-only rig with no switch, or a switch
            that is locked or driven by anything but keys. Nothing is
            changed in any of these cases
    '''
    plug, target, source, moving = _plan(rig, mode)
    if not moving:
        return {}
    key = key_for_switch(plug, key)

    # {plug: (its value before the match, its value now)}
    written, skipped = {}, []
    with undo_chunk('rigTail match and switch'), auto_key_off(), cached():
        captured = {r: _capture(r, source[r]) for r in moving}
        _fit_lengths([r for r in moving if r.mode_kinds[target] == 'fk'],
                     captured, written, skipped, key)
        for r in moving:
            dst = r.mode_kinds[target]
            if dst == 'fk':
                if _indiv_fk(r):
                    _pose_fk(r, captured[r], written, skipped)
            elif captured[r]['kind'] in IK_FAMILY:
                _pose_ik_family(r, captured[r], dst, written, skipped)
        write_switch(plug, target, key)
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
                    set_world(ctrl, world, written, skipped)
        change = _next_mode_change(plug, target)
        shared = {}
        if change is not None:
            shared = _shared_channels(moving, written)
            _keep_next_mode(shared, change, key)
        key_written(written, key)
        _hold_to_next_mode(shared, change, key)
    if skipped:
        cmds.warning('rigTail match: left driven channels alone: '
                     + ', '.join(sorted(set(skipped))[:8]))
    return {r.rigname: (r.modes[source[r]], r.modes[target]) for r in moving}


def check_match(rig, mode, source=None):
    '''
    Raise what match_and_switch would raise, without changing anything.

    Arguments
        rig (RigPart or str): The tail, or any node of it
        mode: Target mode, as an index, a mode name or a mode kind
        source: The mode the tail will be in by then; None for the current
    '''
    _plan(rig, mode, source)


def switch_inherit(rig, cog, key=None):
    '''
    Set where a tail's attributes come from: the cog's ALL TAILS (cog=True) or
    its own base control. The header says what is keyed. One undo step.

    Arguments
        rig (RigPart): The tail
        cog (bool): True for Cog, False for Base
        key (bool or None): None sets keys if the flag has any, False sets
            none

    Return
        bool: whether the flag changed

    Raises
        ValueError: as RigPart.set_inherit, except that a keyed flag is
            switched. Nothing is changed then
    '''
    flag = rig.inherit_plug()
    if flag is None or rt_meta.blocked_by(flag) or not rt_meta.animated(flag)[1]:
        with undo_chunk('rigTail inherit'):
            return rig.set_inherit(cog)
    if rig.inherits() == bool(cog):
        return False
    dials = {} if cog else rig.dials_to_take()
    written = {}
    with undo_chunk('rigTail inherit'), auto_key_off():
        for own, shared in dials.items():
            was, value = cmds.getAttr(own), cmds.getAttr(shared)
            # An attribute without keys that has the value already needs none
            if was != value or rt_meta.animated(own)[1]:
                cmds.setAttr(own, value)
                written[own] = (was, value)
        write_switch(flag, 0 if cog else 1, key)
        key_written(written, key is not False)
    return True


def _plan(rig, mode, source=None):
    '''
    Check everything that can refuse a match, before anything is written.
    source is the mode to match from, None for the current one.

    Return
        (str, int, dict, list): the switch, the index of the target mode,
            {tail: its mode now}, and the tails that change mode: the
            tail, or none when it is in the target mode already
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

    rigs = [rig]
    source = {r: r.mode() if source is None else r.mode_index(source) for r in rigs}
    for r in rigs:
        ok, _exact, why = can_match(r, target, source[r])
        if not ok:
            raise NotImplementedError(
                f'{r.rigname}: {r.modes[source[r]]} -> {r.modes[target]}: {why}')
    moving = [r for r in rigs if source[r] != target]
    if moving:
        rt_meta.check_switch(plug)
    return plug, target, source, moving


def match_selected(mode, key=None, fit_layout=False):
    '''
    match_and_switch for every tail a selected node belongs to. If one of
    them is refused, none is switched.

    Return
        dict: as match_and_switch, merged over the tails. When two characters
            have a tail of the same name, the keys include the namespace
            (rig_tail_meta.rig_label)

    Raises
        As match_and_switch
    '''
    rigs = []
    for node in cmds.ls(sl=True) or []:
        rig = rt_meta.rig_from_node(node)
        if rig is not None and rig not in rigs:
            rigs.append(rig)
    if not rigs:
        cmds.warning('rigTail match: select a control of a rig tail')
        return {}
    for rig in rigs:
        _plan(rig, mode)
    done = {}
    for rig in rigs:
        for modes in match_and_switch(rig, mode, key, fit_layout).values():
            done[rt_meta.rig_label(rig)] = modes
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
        set_world(ctrl, world.asMatrix(), written, skipped)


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
        # A control's rotation never moves its own cluster, so it is free
        # in the target: take the one the animator was looking at
        source = cap['drivers'][indices[0]].get(src)
        rotations[ctrl] = _world(source) if source else None
    _place(placements, positions, rotations, written, skipped)


# OUT OF FK ============================================================

def _fit_from_fk(rig, cap, dst, written, skipped):
    '''
    Fit the IK-family target to an FK pose, walking there from rest. Runs
    after the switch, so every trial is the rig's own evaluation.

    With every target control and up-vector at zero, the rig holds its rest
    pose, and those zeros are the exact answer for it. The target then
    moves from rest to the FK pose in FIT_FROM_FK_STAGES steps
    (_chain_path). Each step starts from the last answer, moved along with
    the joints. Mirrored poses stay mirrored all the way. The header says
    why the fit doesn't start at the pose.
    '''
    fit = rig.rest_fit
    frames = [_unscaled(m) for m in cap['bn']]
    scale = rt_meta.rig_scale(rig) / (fit.get('scale') or 1.0)
    placements = _placements(cap['drivers'], dst)
    order = list(placements)
    ctrls = rig.nodes({'spline': 'splineCtrls', 'ik': 'ikCtrls',
                       'float': 'floatCtrls'}[dst])
    # A control's rotation never moves its own cluster (see
    # _pose_ik_family), so each keeps its rest orientation, moved onto
    # the pose, throughout
    rotations = {}
    for c, (j, m) in zip(ctrls, fit[dst]):
        m = list(m)
        for k in (12, 13, 14):
            m[k] *= scale
        rotations[c] = om.MMatrix(m) * frames[j]

    # Start at the rest pose, where zero on every channel is the answer
    moving = order + [c for c in rig.upvec_ctrls if c not in order]
    for ctrl in moving:
        for attr in TRANSLATE + ROTATE:
            _set(f'{ctrl}.{attr}', 0.0, written, skipped, optional=True)
    rest = [_unscaled(_world(j)) for j in rig.bn_joints]
    x = []
    for ctrl in order:
        m = _world(ctrl)
        x += [m[12], m[13], m[14]]
    upvecs = [(c, _world(c)) for c in rig.upvec_ctrls]
    joint_of = [fit['clusters'][placements[c][0]][0] for c in order]
    upvec_joint = [j for j, _m in fit['upvec']]

    # Unknowns: each control's world position, then a tilt of each up-vector
    # control. The spline handle reads its twist off where the up-vectors'
    # up axes point (Object Rotation Up, start and end); turning one about
    # that axis changes nothing, and left free the solver drifts along it,
    # tens of degrees, far enough to flip the twist. So each up-vector turns
    # only about two axes square to its up axis.
    axes = _up_axes(rig)
    per = 2 if axes else 3
    npos = 3 * len(order)

    def tilted(params, k, world, basis):
        p = params[npos + per * k:npos + per * (k + 1)]
        if per == 3:
            return _turned(world, p)
        e1, e2 = basis[k]
        v = e1 * p[0] + e2 * p[1]
        return _turned(world, [v.x, v.y, v.z])

    def bases(upvecs):
        if per == 3:
            return None
        out = []
        for (_ctrl, world), axis in zip(upvecs, axes):
            up = (axis * _rotation_only(world)).normal()
            helper = om.MVector(1, 0, 0) if abs(up.x) < 0.9 else om.MVector(0, 1, 0)
            e1 = (up ^ helper).normal()
            out.append((e1, (up ^ e1).normal()))
        return out

    x += [0.0] * (per * len(upvecs))
    basis = bases(upvecs)
    previous = rest
    path = _chain_path(rest, frames, FIT_FROM_FK_STAGES)
    for stage, target in enumerate(path):
        # Move the last answer along with the tail: each control and
        # up-vector stays where it was relative to its joint
        positions = []
        for i, j in enumerate(joint_of):
            p = om.MPoint(*x[3 * i:3 * i + 3]) * previous[j].inverse() * target[j]
            positions += [p.x, p.y, p.z]
        upvecs = [(c, tilted(x, k, world, basis) * previous[j].inverse() * target[j])
                  for k, ((c, world), j) in enumerate(zip(upvecs, upvec_joint))]
        basis = bases(upvecs)
        x = positions + [0.0] * (per * len(upvecs))
        previous = target

        error = _world_error(rig.bn_joints, target)
        bone = _chain_length(target) / max(len(target) - 1, 1) or 1.0
        steps = [FIT_STEP * bone] * npos + [FIT_STEP] * (per * len(upvecs))
        reach = [FIT_REACH_BONES * bone] * npos \
            + [math.radians(FIT_REACH_DEGREES)] * (per * len(upvecs))

        def residual(params, upvecs=upvecs, basis=basis, error=error):
            at = {c: om.MVector(*params[3 * i:3 * i + 3]) for i, c in enumerate(order)}
            _place(placements, at, rotations, written, skipped)
            for k, (ctrl, world) in enumerate(upvecs):
                set_world(ctrl, tilted(params, k, world, basis), written, skipped)
            return error()

        last = stage == len(path) - 1
        x = _levenberg_marquardt(residual, x, steps, FIT_FROM_FK_ITERATIONS
                                 if last else FIT_FROM_FK_STAGE_ITERATIONS, reach,
                                 update=True)
        if last:
            # A Jacobian measured at the answer finishes what the updated
            # one got close to
            x = _levenberg_marquardt(residual, x, steps, FIT_FROM_FK_POLISH, reach)
    residual(x)


def _chain_path(start, end, stages):
    '''
    Poses from start to end in stages steps, the last end itself: each
    joint's frame relative to the joint before it blended, rotation by
    slerp and offset linearly, then chained down the tail from a blended
    root. Blending relative frames rather than world ones keeps every pose
    on the way a chain of the tail's own bones bending part of the way.
    '''
    out = []
    for s in range(1, stages):
        t = s / stages
        pose = [_blend(start[0], end[0], t)]
        for j in range(1, len(end)):
            local = _blend(start[j] * start[j - 1].inverse(),
                           end[j] * end[j - 1].inverse(), t)
            pose.append(local * pose[-1])
        out.append(pose)
    out.append(list(end))
    return out


def _blend(a, b, t):
    '''Between two unscaled matrices: rotation slerped, offset lerped.'''
    qa = om.MTransformationMatrix(a).rotation(asQuaternion=True)
    qb = om.MTransformationMatrix(b).rotation(asQuaternion=True)
    if qa.x * qb.x + qa.y * qb.y + qa.z * qb.z + qa.w * qb.w < 0:
        qb = om.MQuaternion(-qb.x, -qb.y, -qb.z, -qb.w)
    tm = om.MTransformationMatrix(om.MQuaternion.slerp(qa, qb, t).asMatrix())
    pa = om.MVector(a[12], a[13], a[14])
    pb = om.MVector(b[12], b[13], b[14])
    tm.setTranslation(pa + (pb - pa) * t, om.MSpace.kWorld)
    return tm.asMatrix()


def _up_axes(rig):
    '''
    The up-vector controls' up axes in their own space, start and end, as
    the spline handle reads them, or None without a handle to read.
    '''
    for joint in rig.ik_joints:
        for handle in cmds.listConnections(joint, type='ikHandle') or []:
            return [om.MVector(*cmds.getAttr(f'{handle}.{attr}')[0])
                    for attr in ('dWorldUpVector', 'dWorldUpVectorEnd')][:len(rig.upvec_ctrls)]
    return None


# FK LENGTH ============================================================

def _fit_lengths(rigs, captured, written, skipped, key):
    '''
    Give each tail going into FK the length of its pose, through the stretch
    attribute. FK length follows the attribute linearly up to the stretch
    clamp, so a few steps find it.

    Every tail that inherits ALL TAILS shares the cog's attribute. It is set
    only when those tails agree on a value, since a compromise would move
    tails already holding their pose. Otherwise each tail that needs
    another length is switched to Base and gets it on its own attribute.
    switch_inherit copies the ALL TAILS values first, so nothing moves. A
    tail whose Inherit flag is locked or driven is left, with a warning.
    '''
    groups = {}
    for r in rigs:
        plug = _stretch_plug(r)
        if plug is not None:
            groups.setdefault(plug, []).append(r)
    for plug, moving in groups.items():
        driven, animated = rt_meta.animated(plug)
        if cmds.getAttr(plug, lock=True) or (driven and not animated):
            skipped.append(plug)
            continue
        sharing = [r for r in rt_meta.find_rigs(moving[0].namespace)
                   if _stretch_plug(r) == plug] or moving

        def lengths():
            return {r: _chain_length([_world(j) for j in r.fk_joints]) for r in sharing}

        start = cmds.getAttr(plug)
        have = lengths()
        # A tail already in FK, sharing the attribute, wants the length it has
        want = {r: _chain_length(captured[r]['bn']) if r in moving else have[r]
                for r in sharing}
        if all(abs(have[r] - want[r]) <= 1e-6 * want[r] for r in sharing):
            continue
        value = _solve_dial(plug, start, want, lengths, *_limits(*plug.split('.', 1)))
        miss = max(abs(length - want[r]) / want[r] for r, length in lengths().items())
        cmds.setAttr(plug, start)
        if len(sharing) > 1 and miss > FIT_LENGTH_AGREE:
            needed = [r for r in moving
                      if abs(have[r] - want[r]) > FIT_LENGTH_AGREE * want[r]]
            freed = []
            for r in needed:
                try:
                    if switch_inherit(r, False, key):
                        freed.append(r)
                except ValueError as exc:
                    cmds.warning(
                        f'rigTail match: {r.rigname} cannot match length in FK: '
                        f'{plug} sets the length of {len(sharing)} tails, which '
                        f'need different values, and {exc}')
            if freed:
                om.MGlobal.displayInfo(
                    f"rigTail match: {', '.join(r.rigname for r in freed)} now "
                    f"use their own attributes (Inherit: Base) to match length in FK")
                _fit_lengths(freed, captured, written, skipped, key)
            continue
        _set(plug, value, written, skipped)


def _solve_dial(plug, value, want, lengths, lo, hi):
    '''
    The attribute value whose FK lengths are nearest want, each tail's miss
    counted as a fraction of its length: Newton steps on a slope measured a
    unit either side, clamped to the attribute's limits. Leaves the plug at the
    answer.
    '''
    def clamp(v):
        v = max(v, lo) if lo is not None else v
        return min(v, hi) if hi is not None else v

    have = lengths()
    for _ in range(4):
        step = 1.0 if hi is None or value + 1.0 <= hi else -1.0
        cmds.setAttr(plug, value + step)
        moved = lengths()
        num = den = 0.0
        for r, w in want.items():
            slope = (moved[r] - have[r]) / step / w
            num += slope * (w - have[r]) / w
            den += slope * slope
        if den < 1e-18:
            break
        new = clamp(value + num / den)
        cmds.setAttr(plug, new)
        have, done = lengths(), abs(new - value) < 1e-7
        value = new
        if done:
            break
    cmds.setAttr(plug, value)
    return value


def _stretch_plug(rig):
    '''
    The attribute FK takes this tail's length from: the base control's stretch,
    unless the Main Controller routes it through an override condition to an
    attribute on the cog, in which case whichever branch the condition passes.
    None when the tail has no stretch.
    '''
    base = rig.basectrl
    if not (base and cmds.attributeQuery('stretch', n=base, ex=True)):
        return None
    plug = f'{base}.stretch'
    for dst in cmds.listConnections(plug, s=False, d=True, p=True,
                                    type='condition') or []:
        node, attr = dst.rsplit('.', 1)
        if attr not in ('colorIfTrueR', 'colorIfFalseR'):
            continue
        live = 'colorIfTrueR' if _condition_passes(node) else 'colorIfFalseR'
        src = cmds.listConnections(f'{node}.{live}', s=True, d=False, p=True)
        return src[0] if src else None
    return plug


def _condition_passes(node):
    a = cmds.getAttr(f'{node}.firstTerm')
    b = cmds.getAttr(f'{node}.secondTerm')
    return (a == b, a != b, a > b, a >= b, a < b, a <= b)[cmds.getAttr(f'{node}.operation')]


def _chain_length(frames):
    points = [(m[12], m[13], m[14]) for m in frames]
    return sum(math.dist(a, b) for a, b in zip(points, points[1:]))


# INTO VARIABLE FK =====================================================

def _fit_variable_fk(rig, cap, written, skipped, fit_layout):
    '''
    Fit the variable FK controls to the captured pose, after the switch.
    Each trial is evaluated by _VariableFk if that model reproduces the
    rig, and by the rig itself otherwise.

    The unknowns are the running sums of the controls' rotations, which is
    what each SDK layer receives. The controls' own values are written back
    as the differences between consecutive sums. The header says why the
    values themselves aren't fitted.

    The target is the captured pose at the FK chain's bone lengths (see
    _unstretched). The fit starts from the controls as they are or from
    zero, whichever is closer, with steps capped at FIT_REACH_DEGREES.

    With fit_layout, position and falloff are freed too, inside their
    attribute limits. Joints outside every falloff can't bend at all, so
    the starting layout decides where the fit settles. Rotations are
    fitted at each of _layouts first. The full fit runs from the
    FIT_LAYOUT_STARTS best of them, and the closest result is kept.
    Freeing everything from rest at once converges slower and can settle
    worse.

    The root joint is not among the unknowns. After every trial the
    up-vector base control turns it to the target exactly (_turn_root). The
    IK family can leave a twist on that control, and FK's root follows it.
    '''
    joints = rig.bn_joints
    goal = _unstretched([_unscaled(m) for m in cap['bn']], joints)
    rotations = [f'{c}.{a}' for c in rig.varfk_ctrls for a in ROTATE]
    n_rot = len(rotations)
    turn = _root_turn(rig)
    model = _VariableFk.build(rig, goal[0])
    on_rig = [model is None]
    rig_read = _reader(joints, None)

    def read():
        return rig_read() if on_rig[0] else model.frames()

    local = _local_error(joints, goal, read)
    world = _world_error(joints, goal, read)

    def apply(plugs, limits, params):
        values = _differences(params[:n_rot]) + list(params[n_rot:])
        clamped = []
        for value, (lo, hi) in zip(values, limits):
            if lo is not None:
                value = max(value, lo)
            if hi is not None:
                value = min(value, hi)
            clamped.append(value)
        if not on_rig[0]:
            model.values.update(zip(plugs, clamped))
            return
        for plug, value in zip(plugs, clamped):
            _set(plug, value, written, skipped)
        if turn:
            _turn_root(rig, turn, goal[0], written, skipped)

    def commit(plugs, steps, limits, x, reach):
        '''
        Write the model's answer to the rig, once. Should the rig land
        further off than the model said, polish there.
        '''
        if on_rig[0]:
            return
        r = world()
        predicted = _dot(r, r)
        on_rig[0] = True
        apply(plugs, limits, x)
        r = world()
        if _dot(r, r) > predicted * (1.0 + 1e-3) + 1e-9:
            def residual(params):
                apply(plugs, limits, params)
                return world()
            x = _levenberg_marquardt(residual, x, steps, FIT_POLISH_ITERATIONS, reach)
            apply(plugs, limits, x)

    def fit(plugs, steps, limits, starts, iterations, reach):
        '''Fit from the closest start; return the answer and its world cost.'''
        costs = []
        for s in starts:
            apply(plugs, limits, s)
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
                apply(plugs, limits, params)
                return error()
            x = _levenberg_marquardt(residual, x, steps, count, reach)
        apply(plugs, limits, x)
        r = world()
        return x, _dot(r, r)

    rot_args = ([FIT_STEP_DEGREES] * n_rot, [(None, None)] * n_rot)
    rot_reach = [FIT_REACH_DEGREES] * n_rot
    current = _running([cmds.getAttr(p) for p in rotations])
    starts = [current] if not any(current) else [current, [0.0] * n_rot]
    x, _cost = fit(rotations, *rot_args, starts, FIT_POLISH_ITERATIONS, rot_reach)
    if not fit_layout:
        commit(rotations, rot_args[0], rot_args[1], x, rot_reach)
        return

    layout, steps, limits, reach = [], list(rot_args[0]), list(rot_args[1]), list(rot_reach)
    for ctrl in rig.varfk_ctrls:
        for attr in ('position', 'falloff'):
            if cmds.attributeQuery(attr, n=ctrl, ex=True):
                layout.append(f'{ctrl}.{attr}')
                steps.append(FIT_STEP)
                limits.append(_limits(ctrl, attr))
                reach.append(FIT_REACH_DIAL)
    plugs = rotations + layout
    tried = []
    for values in _layouts(layout, limits[n_rot:]):
        apply(plugs, limits, x + values)
        sums, cost = fit(rotations, *rot_args, [x, [0.0] * n_rot],
                         FIT_POLISH_ITERATIONS, rot_reach)
        tried.append((cost, sums + values))
    tried.sort(key=lambda t: t[0])
    best = None
    for _cost, start in tried[:FIT_LAYOUT_STARTS]:
        answer, cost = fit(plugs, steps, limits, [start],
                           3 * FIT_POLISH_ITERATIONS, reach)
        if best is None or cost < best[0]:
            best = (cost, answer)
    apply(plugs, limits, best[1])
    commit(plugs, steps, limits, best[1], reach)


def _root_turn(rig):
    '''
    (control, C) of the network turning FK's root joint with the up-vector
    base control (rig_tail_fk.connect_root_turn), read off the joint's
    rotate; None on a rig built without one.
    '''
    if not rig.fk_joints:
        return None

    def source(plug, kind):
        found = cmds.listConnections(plug, s=True, d=False, type=kind) or []
        return found[0] if found else None

    turn = source(f'{rig.fk_joints[0]}.rotate', 'decomposeMatrix')
    mult = turn and source(f'{turn}.inputMatrix', 'multMatrix')
    pick = mult and source(f'{mult}.matrixIn[1]', 'pickMatrix')
    ctrl = pick and source(f'{pick}.inputMatrix', 'transform')
    if not ctrl:
        return None
    return ctrl, om.MMatrix(cmds.getAttr(f'{mult}.matrixIn[0]'))


def _turn_root(rig, turn, goal, written, skipped):
    '''
    Rotate the base control so FK's root joint meets goal's orientation.
    The network sets the joint's rotate to C M C^-1 from the control's
    rotation M, so the rotate the joint wants, J, needs M = C^-1 J C. Any
    turn between the BN and FK roots is kept.
    '''
    ctrl, c = turn
    joint = rig.fk_joints[0]
    offset = _rotation_only(_world(joint)) \
        * _rotation_only(_world(rig.bn_joints[0])).inverse()
    orient = om.MEulerRotation(
        [om.MAngle(v, om.MAngle.kDegrees).asRadians()
         for v in cmds.getAttr(f'{joint}.jointOrient')[0]]).asMatrix()
    parent = _rotation_only(om.MMatrix(cmds.getAttr(f'{joint}.parentMatrix[0]')))
    j = offset * _rotation_only(goal) * parent.inverse() * orient.inverse()
    world = c.inverse() * j * c * _parent_space(ctrl)
    rot = _local_euler(ctrl, world, cmds.getAttr(f'{ctrl}.rotate')[0])
    for attr, value in zip(ROTATE, rot):
        _set(f'{ctrl}.{attr}', value, written, skipped, optional=True)


class _Unmodelled(Exception):
    '''The rig holds something _VariableFk does not reproduce.'''


class _VariableFk:
    '''
    The variable FK chain as arithmetic in Python, so the fit's trials never
    touch the rig. On the rig, every setAttr dirties the chain and
    everything under it, and a layout fit takes many hundreds of trials.

    Only the variable FK controls' rotate, position and falloff change
    during the fit. They drive the SDK groups' rotate channels through a
    small network of math nodes: rotation sums, mirror signs and the weight
    ramps. The network is read once, by following connections back from
    each SDK group, and compiled into closures. Every other transform in
    the chain is constant.

    _turn_root places the root joint, which leaves its BN joint at the
    target's orientation exactly. Each BN joint is at a constant offset
    from its FK joint while the switch is on FK.

    build returns None on a rig the model does not fit: a node type it does
    not evaluate, an SDK group with pivots, a chain it cannot walk, or a
    current pose it does not reproduce. The fit then runs on the rig.
    '''

    TOLERANCE = 1e-5
    # multDoubleLinear reports itself as multDL from Maya 2026
    MATH = ('unitConversion', 'multDoubleLinear', 'multDL', 'plusMinusAverage',
            'multiplyDivide', 'remapValue', 'setRange')

    # Why the last build declined, for a test or a curious rigger
    refused = ''

    @classmethod
    def build(cls, rig, goal_root):
        cls.refused = ''
        try:
            model = cls(rig, goal_root)
            if model._agrees():
                return model
            cls.refused = 'does not reproduce the current pose'
        except (_Unmodelled, RuntimeError, ValueError) as e:
            cls.refused = f'{type(e).__name__}: {e}'
        return None

    def __init__(self, rig, goal_root):
        self.fk = list(rig.fk_joints)
        bn = list(rig.bn_joints)
        ctrls = list(rig.varfk_ctrls)
        if len(self.fk) < 2 or len(self.fk) != len(bn) or not ctrls:
            raise _Unmodelled('chain')

        self.values = {}
        self._vars = {}
        for ctrl in ctrls:
            uid = cmds.ls(ctrl, uuid=True)[0]
            for attr in ROTATE + ('position', 'falloff'):
                if cmds.attributeQuery(attr, n=ctrl, ex=True):
                    plug = f'{ctrl}.{attr}'
                    self.values[plug] = cmds.getAttr(plug)
                    self._vars[uid, attr] = plug
            self._vars[uid, 'rotate'] = tuple(f'{ctrl}.{a}' for a in ROTATE)
        self._affected = set(cmds.ls(cmds.listHistory(ctrls, future=True) or [],
                                     long=True))
        self._uuid = {}
        self._kinds = {}
        self._queries = {}
        self._user = {}
        self._compiled = {}
        self._long = {}
        self._pass = 0

        fk_world = [_world(j) for j in self.fk]
        self.offsets = [_world(b) * w.inverse() for b, w in zip(bn, fk_world)]
        self.root = fk_world[0]
        self.goal = None
        self.stacks = [self._stack(i) for i in range(1, len(self.fk))]
        # The root as the root turn leaves it: its BN joint at goal_root's
        # orientation, keeping its own scale and place
        want = om.MTransformationMatrix(_unscaled(goal_root))
        have = om.MTransformationMatrix(_world(bn[0]))
        want.setScale(have.scale(om.MSpace.kWorld), om.MSpace.kWorld)
        want.setTranslation(have.translation(om.MSpace.kWorld), om.MSpace.kWorld)
        self._goal_root = self.offsets[0].inverse() * want.asMatrix()
        self._bn = bn

    # -- the chain ------------------------------------------------------

    def frames(self):
        '''The BN joints' world matrices for the current values.'''
        self._pass += 1
        w = self.goal if self.goal is not None else self.root
        out = [self.offsets[0] * w]
        for pieces, offset in zip(self.stacks, self.offsets[1:]):
            m = None
            for constant, piece in pieces:
                local = piece if constant else piece()
                m = local if m is None else m * local
            w = m * w
            out.append(offset * w)
        return out

    def _agrees(self):
        '''Whether the model reproduces the rig's current pose.'''
        have = self.frames()
        want = [_world(b) for b in self._bn]
        bone = max(_distance(a, b) for a, b in zip(want, want[1:])) or 1.0
        for h, w in zip(have, want):
            if _distance(h, w) > self.TOLERANCE * bone:
                return False
            if max(abs(v) for v in _rotation_vector(
                    _rotation_only(w) * _rotation_only(h).inverse())) > self.TOLERANCE:
                return False
        self.goal = self._goal_root
        return True

    def _stack(self, i):
        '''
        Joint i's local matrix and every group between it and joint i-1,
        innermost first: constants merged, rotations driven by the controls
        as closures returning the group's local matrix.
        '''
        parent = cmds.ls(self.fk[i - 1], long=True)[0]
        nodes = [cmds.ls(self.fk[i], long=True)[0]]
        while True:
            up = cmds.listRelatives(nodes[-1], p=True, fullPath=True)
            if not up:
                raise _Unmodelled('chain')
            if up[0] == parent:
                break
            nodes.append(up[0])
            if len(nodes) > 64:
                raise _Unmodelled('chain')

        pieces = []
        for k, node in enumerate(nodes):
            for attr in ('translate', 'scale', 'shear'):
                if self._compile(f'{node}.{attr}')[1]:
                    raise _Unmodelled('driven translate')
            rotate, driven = self._compile(f'{node}.rotate')
            if not driven:
                local = om.MMatrix(cmds.getAttr(f'{node}.matrix')) \
                    * om.MMatrix(cmds.getAttr(f'{node}.offsetParentMatrix'))
                if pieces and isinstance(pieces[-1], om.MMatrix):
                    pieces[-1] = pieces[-1] * local
                else:
                    pieces.append(local)
                continue
            if k == 0 or cmds.nodeType(node) != 'transform':
                raise _Unmodelled('driven joint')
            for attr, rest in (('rotatePivot', 0), ('scalePivot', 0),
                               ('rotatePivotTranslate', 0),
                               ('scalePivotTranslate', 0), ('rotateAxis', 0),
                               ('shear', 0), ('scale', 1)):
                if any(abs(v - rest) > 1e-9 for v in cmds.getAttr(f'{node}.{attr}')[0]):
                    raise _Unmodelled('pivots')
            t = cmds.getAttr(f'{node}.translate')[0]
            post = om.MTransformationMatrix()
            post.setTranslation(om.MVector(*t), om.MSpace.kTransform)
            post = post.asMatrix() * om.MMatrix(cmds.getAttr(f'{node}.offsetParentMatrix'))
            order = cmds.getAttr(f'{node}.rotateOrder')
            pieces.append(self._turned(rotate, order, post))
        return [(isinstance(p, om.MMatrix), p) for p in pieces]

    @staticmethod
    def _turned(rotate, order, post):
        def local():
            x, y, z = rotate()
            return om.MEulerRotation(x, y, z, order).asMatrix() * post
        return local

    # -- the network ----------------------------------------------------

    def _compile(self, plug):
        '''
        (closure, driven) for a plug's value in internal units (radians for
        angles); driven when it depends on a control channel the fit sets.
        Closures shared by several plugs evaluate once per frames().
        '''
        if plug in self._compiled:
            if self._compiled[plug] is None:
                raise _Unmodelled('cycle')
            return self._compiled[plug]
        self._compiled[plug] = None
        out = self._compile_new(plug)
        fn, driven = out
        if driven:
            fn = self._once(fn)
        self._compiled[plug] = (fn, driven)
        return fn, driven

    def _once(self, fn):
        slot = [-1, None]

        def cached():
            if slot[0] != self._pass:
                slot[0] = self._pass
                slot[1] = fn()
            return slot[1]
        return cached

    def _node_uuid(self, node):
        if node not in self._uuid:
            found = cmds.ls(node, uuid=True)
            self._uuid[node] = found[0] if found else None
        return self._uuid[node]

    def _compile_new(self, plug):
        node, attr = plug.split('.', 1)
        var = self._vars.get((self._node_uuid(node), attr))
        if var is not None:
            values = self.values
            if isinstance(var, tuple):
                return (lambda: tuple(math.radians(values[p]) for p in var)), True
            if attr in ROTATE:
                return (lambda: math.radians(values[var])), True
            return (lambda: values[var]), True

        src = cmds.connectionInfo(plug, sourceFromDestination=True)
        if src:
            return self._compile(src)
        if node not in self._kinds:
            self._kinds[node] = cmds.nodeType(node)
        kind = self._kinds[node]
        if kind in self.MATH and not self._is_input(node, attr):
            return self._compile_math(node, attr, kind)

        base = attr.split('.')[-1].split('[')[0]
        children = self._query(node, kind, base, 'listChildren')
        if children:
            prefix = attr if '[' in attr.split('.')[-1] else None
            parts = [self._compile(f'{node}.{prefix}.{c}' if prefix else f'{node}.{c}')
                     for c in children]
            if not any(d for _f, d in parts):
                value = tuple(f() for f, _d in parts)
                return (lambda: value), False
            fns = [f for f, _d in parts]
            return (lambda: tuple(f() for f in fns)), True

        parent = self._query(node, kind, base, 'listParent')
        if parent:
            psrc = cmds.connectionInfo(f'{node}.{parent[0]}', sourceFromDestination=True)
            if psrc:
                whole, driven = self._compile(psrc)
                siblings = self._query(node, kind, parent[0], 'listChildren')
                k = siblings.index(base)
                return (lambda: whole()[k]), driven

        # An unconnected stored channel (joint_pos, a group's translate) holds
        # still; a computed output of a node the controls reach does not
        if node not in self._long:
            self._long[node] = (cmds.ls(node, long=True) or [node])[0]
        if self._long[node] in self._affected:
            sel = om.MSelectionList()
            sel.add(plug)
            if not om.MFnAttribute(sel.getPlug(0).attribute()).storable:
                raise _Unmodelled(f'unsupported {kind}.{attr}')
        value = cmds.getAttr(plug)
        if self._type(node, kind, attr, plug) == 'doubleAngle':
            value = math.radians(value)
        return (lambda: value), False

    def _type(self, node, kind, attr, plug):
        '''getAttr's type of a plug, cached by node type like _query.'''
        if node not in self._user:
            self._user[node] = set(cmds.listAttr(node, userDefined=True) or [])
        base = attr.split('.')[-1].split('[')[0]
        key = (node if base in self._user[node] else kind, attr, 'type')
        if key not in self._queries:
            self._queries[key] = cmds.getAttr(plug, type=True)
        return self._queries[key]

    def _query(self, node, kind, attr, flag):
        '''attributeQuery's children or parent of attr, cached by node type;
        a dynamic attribute is asked of its own node.'''
        if node not in self._user:
            self._user[node] = set(cmds.listAttr(node, userDefined=True) or [])
        key = (node if attr in self._user[node] else kind, attr, flag)
        if key not in self._queries:
            self._queries[key] = cmds.attributeQuery(attr, n=node, **{flag: True}) or []
        return self._queries[key]

    OUTPUTS = ('output', 'outValue', 'output1D', 'output2D', 'output3D')

    @classmethod
    def _is_input(cls, node, attr):
        base = attr.split('.')[-1].split('[')[0]
        return base not in cls.OUTPUTS and not (
            base[-1:] in 'XYZxyz' and base[:-1] in cls.OUTPUTS)

    def _ramp(self, node):
        points = []
        for i in cmds.getAttr(f'{node}.value', mi=True) or []:
            item = f'{node}.value[{i}]'
            for child in ('value_Position', 'value_FloatValue', 'value_Interp'):
                if cmds.connectionInfo(f'{item}.{child}', isDestination=True):
                    raise _Unmodelled('ramp')
            if cmds.getAttr(f'{item}.value_Interp') != 1:
                raise _Unmodelled('ramp')
            points.append((cmds.getAttr(f'{item}.value_Position'),
                           cmds.getAttr(f'{item}.value_FloatValue')))
        if not points:
            raise _Unmodelled('ramp')
        points.sort()
        xs = [p for p, _v in points]
        ys = [v for _p, v in points]

        def sample(t):
            if t <= xs[0]:
                return ys[0]
            if t >= xs[-1]:
                return ys[-1]
            for k in range(1, len(xs)):
                if t <= xs[k]:
                    span = xs[k] - xs[k - 1]
                    u = (t - xs[k - 1]) / span if span > 0 else 1.0
                    return ys[k - 1] + (ys[k] - ys[k - 1]) * u
            return ys[-1]
        return sample

    def _compile_math(self, node, attr, kind):
        def get(name):
            return self._compile(f'{node}.{name}')

        def result(fns, combine):
            # Unrolled for one and two inputs: these closures run for every
            # SDK group on every trial
            if any(d for _f, d in fns):
                calls = [f for f, _d in fns]
                if len(calls) == 1:
                    f0 = calls[0]
                    return (lambda: combine(f0())), True
                if len(calls) == 2:
                    f0, f1 = calls
                    return (lambda: combine(f0(), f1())), True
                return (lambda: combine(*[f() for f in calls])), True
            value = combine(*[f() for f, _d in fns])
            return (lambda: value), False

        def each(fn, *vectors):
            if all(isinstance(v, tuple) for v in vectors):
                return tuple(fn(*c) for c in zip(*vectors))
            return fn(*vectors)

        def scaled(v, k):
            if type(v) is tuple and len(v) == 3:
                return (v[0] * k, v[1] * k, v[2] * k)
            return each(lambda a: a * k, v)

        def multiplied(a, b):
            if type(a) is tuple and type(b) is tuple and len(a) == len(b) == 3:
                return (a[0] * b[0], a[1] * b[1], a[2] * b[2])
            return each(lambda x, y: x * y, a, b)

        suffix = ''
        for tail in ('X', 'Y', 'Z', 'x', 'y', 'z'):
            if attr.endswith(tail) and attr[:-1] in (
                    'output', 'outValue', 'output3D', 'output2D'):
                suffix, attr = tail, attr[:-1]
        if suffix:
            whole, driven = self._compile_math(node, attr, kind)
            k = 'XYZxyz'.index(suffix) % 3
            return (lambda: whole()[k]), driven

        if kind == 'unitConversion' and attr == 'output':
            factor = cmds.getAttr(f'{node}.conversionFactor')
            return result([get('input')], lambda v: scaled(v, factor))
        if kind in ('multDoubleLinear', 'multDL') and attr == 'output':
            return result([get('input1'), get('input2')], lambda a, b: a * b)
        if kind == 'multiplyDivide' and attr == 'output':
            op = cmds.getAttr(f'{node}.operation')
            ops = {0: lambda a, b: a, 1: lambda a, b: a * b,
                   2: lambda a, b: a / b if b else 0.0, 3: lambda a, b: a ** b}
            if op not in ops:
                raise _Unmodelled('multiplyDivide')
            if op == 1:
                return result([get('input1'), get('input2')], multiplied)
            f = ops[op]
            return result([get('input1'), get('input2')], lambda a, b: each(f, a, b))
        if kind == 'plusMinusAverage' and attr in ('output1D', 'output3D'):
            name = 'input1D' if attr == 'output1D' else 'input3D'
            op = cmds.getAttr(f'{node}.operation')
            if op not in (1, 2, 3):
                raise _Unmodelled('plusMinusAverage')
            # getAttr's multiIndices leaves out elements that are only
            # connected, never set; the plug's existing indices do not
            sel = om.MSelectionList()
            sel.add(node)
            array = om.MFnDependencyNode(sel.getDependNode(0)).findPlug(name, False)
            items = [get(f'{name}[{i}]')
                     for i in array.getExistingArrayAttributeIndices()]

            def combine(*vals):
                if not vals:
                    return 0.0 if name == 'input1D' else (0.0, 0.0, 0.0)
                if op == 2:
                    head = vals[0]
                    for v in vals[1:]:
                        head = each(lambda a, b: a - b, head, v)
                    return head
                total = vals[0]
                for v in vals[1:]:
                    total = each(lambda a, b: a + b, total, v)
                return each(lambda a: a / len(vals), total) if op == 3 else total
            return result(items, combine)
        if kind == 'remapValue' and attr == 'outValue':
            sample = self._ramp(node)

            def remap(value, lo, hi, out_lo, out_hi):
                t = (value - lo) / (hi - lo) if hi != lo else 0.0
                return out_lo + (out_hi - out_lo) * sample(t)
            return result([get('inputValue'), get('inputMin'), get('inputMax'),
                           get('outputMin'), get('outputMax')], remap)
        if kind == 'setRange' and attr == 'outValue':
            def set_range(value, lo, hi, old_lo, old_hi):
                def one(v, a, b, oa, ob):
                    if ob == oa:
                        return a
                    v = min(max(v, min(oa, ob)), max(oa, ob))
                    return a + (v - oa) / (ob - oa) * (b - a)
                return each(one, value, lo, hi, old_lo, old_hi)
            return result([get('value'), get('min'), get('max'), get('oldMin'),
                           get('oldMax')], set_range)
        raise _Unmodelled(f'{kind}.{attr}')


def _distance(a, b):
    return math.dist((a[12], a[13], a[14]), (b[12], b[13], b[14]))


def _layouts(plugs, limits):
    '''
    Layouts to start the layout fit from, as values for plugs (position
    and falloff per control, in order). They are the animator's, an even
    spread whose falloffs overlap and reach both ends, and the animator's
    with the falloff half as wide again.
    '''
    def clamp(v, lo_hi):
        lo, hi = lo_hi
        v = max(v, lo) if lo is not None else v
        return min(v, hi) if hi is not None else v

    current = [cmds.getAttr(p) for p in plugs]
    count = sum(p.endswith('.position') for p in plugs) or 1
    spacing = 10.0 / (count + 1)
    even, wide = [], []
    k = 0
    for plug, value, lo_hi in zip(plugs, current, limits):
        if plug.endswith('.position'):
            k += 1
            even.append(clamp(spacing * k, lo_hi))
            wide.append(value)
        else:
            even.append(clamp(1.25 * spacing, lo_hi))
            wide.append(clamp(1.5 * value, lo_hi))
    out = []
    for values in (current, even, wide):
        if not any(all(abs(a - b) <= 1e-6 for a, b in zip(values, o)) for o in out):
            out.append(values)
    return out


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


def _reader(joints, read):
    '''read, or the joints' world matrices off the rig.'''
    return read or (lambda: [_world(j) for j in joints])


def _local_error(joints, frames, read=None):
    '''
    Each joint's orientation relative to its parent joint, against the
    target's, as rotation vectors in radians; the first joint is taken in
    world space. Zero exactly when the chain has the target's shape,
    wherever its root is. read, when given, returns the joints' world
    matrices in place of the rig.
    '''
    def locals_of(world):
        rot = [_rotation_only(m) for m in world]
        return [rot[0]] + [rot[i] * rot[i - 1].inverse() for i in range(1, len(rot))]
    want = locals_of(frames)
    read = _reader(joints, read)

    def error():
        have = locals_of(read())
        out = []
        for h, w in zip(have, want):
            out += _rotation_vector(w * h.inverse())
        return out
    return error


def _world_error(joints, frames, read=None):
    '''
    Each joint's world orientation against the target's, as a rotation
    vector in radians, and its distance from the target in bone lengths,
    so a radian of turn and a bone of drift cost alike. Every fit polishes
    on it. read as in _local_error.

    Points a bone along each joint's Y and Z axes would mix orientation
    and position. Where the controls cannot spread twist the way the pose
    has it, the fit then trades bend for twist.
    '''
    want = [(_rotation_only(f), om.MVector(f[12], f[13], f[14])) for f in frames]
    bones = [(b[1] - a[1]).length() for a, b in zip(want, want[1:])]
    bone = (sum(bones) / max(len(bones), 1)) or 1.0
    read = _reader(joints, read)

    def error():
        out = []
        for have, (rot, point) in zip(read(), want):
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


def _levenberg_marquardt(residual, x, steps, iterations=FIT_ITERATIONS, reach=None,
                         update=False):
    '''
    Minimize |residual(x)|^2 with a forward-difference Jacobian, one step
    size per unknown. The system is small and dense (a few unknowns for
    each control and up-vector), so it is solved directly here rather than
    pulling in numpy, which an animator's Maya may not ship.

    reach, one per unknown, caps how far a single iteration may move it;
    a longer step is shortened as a whole, keeping its direction. Far from
    the answer the linear model behind each step is wrong, and an uncapped
    first step can throw a rotation hundreds of degrees onto a branch the
    fit never comes back from.

    With update, the Jacobian is measured once and then corrected after
    each step (Broyden's update), and measured again only when a step
    fails. Measuring it costs one residual per unknown, so this saves most
    of the residuals of a fit with many unknowns, such as _fit_from_fk's.
    '''
    r = residual(x)
    cost = _dot(r, r)
    damping = 1e-3
    n = len(x)
    columns = None
    for _ in range(iterations):
        if cost < 1e-16:
            break
        fresh = columns is None
        if fresh:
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
                if update:
                    # J += (dr - J dx) dx^T / dx.dx
                    dd = _dot(dx, dx) or 1e-30
                    jdx = [sum(columns[k][i] * dx[k] for k in range(n)) for i in range(len(r))]
                    u = [(a - b - c) / dd for a, b, c in zip(rt, r, jdx)]
                    for k in range(n):
                        columns[k] = [cv + ui * dx[k] for cv, ui in zip(columns[k], u)]
                else:
                    columns = None
                x, r, cost = trial, rt, trial_cost
                damping = max(damping / 3.0, 1e-9)
                improved = True
                break
            damping *= 4.0
        if not improved and not fresh:
            columns = None  # the updated Jacobian failed: measure it again
            continue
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

        # The BN joint's orientation at the FK joint's position: FK cannot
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

# Within one match: plugs found once and read through the API, channels'
# lock, keyable and driven state, and rotate orders. A fit reads every
# joint and writes every control on each of its hundreds of trials, and
# cmds.getAttr parsing a plug name and a matrix each time cost more than the
# rig's own evaluation. None outside a match, where every helper reads the
# scene directly; nothing a match caches changes while it runs.
_cache = None


@contextmanager
def cached():
    '''The _cache above, for the length of one match or space switch.'''
    global _cache
    outer = _cache
    _cache = {'plugs': {}, 'status': {}, 'order': {}}
    try:
        yield
    finally:
        _cache = outer


def _matrix(node, attr):
    if _cache is None:
        return om.MMatrix(cmds.getAttr(f'{node}.{attr}'))
    key = (node, attr)
    plug = _cache['plugs'].get(key)
    if plug is None:
        sel = om.MSelectionList()
        sel.add(f'{node}.{attr}')
        plug = _cache['plugs'][key] = sel.getPlug(0)
    return om.MFnMatrixData(plug.asMObject()).matrix()


def _rotate_order(node):
    if _cache is None:
        return cmds.getAttr(f'{node}.rotateOrder')
    if node not in _cache['order']:
        _cache['order'][node] = cmds.getAttr(f'{node}.rotateOrder')
    return _cache['order'][node]


def _world(node):
    return _matrix(node, 'worldMatrix[0]')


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
    '''
    What a node's own channels sit in: offsetParentMatrix x the parent's
    world matrix. Not the node's own parentMatrix plug, which reads stale
    once the parent's worldInverseMatrix feeds the offsetParentMatrix, as
    a space switch's does.
    '''
    return _matrix(node, 'offsetParentMatrix') * _parent_world(node)


def _parent_world(node):
    if _cache is not None and ('parent', node) in _cache['plugs']:
        parent = _cache['plugs'][('parent', node)]
    else:
        parent = (cmds.listRelatives(node, p=True, fullPath=True) or [None])[0]
        if _cache is not None:
            _cache['plugs'][('parent', node)] = parent
    return _world(parent) if parent else om.MMatrix()


def _local_euler(node, world, current):
    '''
    The rotate values that put node at world orientation, in its rotate
    order, nearest the values it holds now so a keyed curve does not flip.
    '''
    local = world * _parent_space(node).inverse()
    euler = om.MTransformationMatrix(local).rotation()
    order = _rotate_order(node)
    euler = euler.reorder(order)
    near = om.MEulerRotation([om.MAngle(v, om.MAngle.kDegrees).asRadians()
                              for v in current], order)
    euler = euler.closestSolution(near)
    return [om.MAngle(a).asDegrees() for a in (euler.x, euler.y, euler.z)]


def set_world(ctrl, world, written, skipped):
    '''Put a control at a world matrix through whichever channels are free.'''
    local = world * _parent_space(ctrl).inverse()
    tm = om.MTransformationMatrix(local)
    t = tm.translation(om.MSpace.kTransform)
    plugs = [f'{ctrl}.{a}' for a in ROTATE]
    if all(p in written for p in plugs):
        current = [written[p][1] for p in plugs]
    else:
        current = cmds.getAttr(f'{ctrl}.rotate')[0]
    rot = _local_euler(ctrl, world, current)
    # Translate is what moves the curve, so a channel that cannot take it
    # is reported; rotation is optional, since Float locks it
    for attr, value in zip(TRANSLATE, (t.x, t.y, t.z)):
        _set(f'{ctrl}.{attr}', value, written, skipped)
    for attr, value in zip(ROTATE, rot):
        _set(f'{ctrl}.{attr}', value, written, skipped, optional=True)


def _dependency_order(ctrls):
    '''
    Each control after every other one it follows: its DAG ancestors, and
    the targets its group's constraint is weighted to now (the SplineIK
    mid follows bot and top). A target whose weight is zero doesn't count,
    because the group doesn't follow it. Ties keep parents first. A space
    switch adds nothing here: it drives the group's offsetParentMatrix
    through a choice node, not a constraint.
    '''
    paths = {c: cmds.ls(c, long=True)[0] for c in ctrls}
    uuids = {cmds.ls(c, uuid=True)[0]: c for c in ctrls}
    after = {}
    for ctrl, path in paths.items():
        deps = {o for o, p in paths.items() if path.startswith(p + '|')}
        grp = cmds.listRelatives(ctrl, p=True, fullPath=True) or []
        for con in cmds.listRelatives(grp, type='constraint', fullPath=True) or []:
            kind = cmds.nodeType(con)
            query = getattr(cmds, kind)
            targets = query(con, q=True, targetList=True) or []
            aliases = query(con, q=True, weightAliasList=True) or []
            for target, alias in zip(targets, aliases):
                if cmds.getAttr(f'{con}.{alias}') > 1e-6:
                    other = uuids.get((cmds.ls(target, uuid=True) or [None])[0])
                    if other and other != ctrl:
                        deps.add(other)
        after[ctrl] = deps
    order = []
    pending = sorted(ctrls, key=lambda c: paths[c].count('|'))
    while pending:
        ready = [c for c in pending if after[c] <= set(order)] or pending[:1]
        order.append(ready[0])
        pending.remove(ready[0])
    return order


# WRITING ==============================================================

def _set(plug, value, written, skipped, optional=False):
    '''
    Write one channel and remember its old and new value for _key. Locked or
    non-keyable channels are skipped quietly when optional (a Float
    control's locked rotation); a channel driven by anything but keys is
    reported instead of overwritten.
    '''
    status = _cache['status'].get(plug) if _cache is not None else None
    if status is None:
        if cmds.getAttr(plug, lock=True) or not cmds.getAttr(plug, keyable=True):
            status = 'locked'
        else:
            driven, animated = rt_meta.animated(plug)
            status = 'driven' if driven and not animated else 'free'
        if _cache is not None:
            _cache['status'][plug] = status
    if status == 'locked':
        if not optional:
            skipped.append(plug)
        return
    if status == 'driven':
        skipped.append(plug)
        return
    # The last value written is the channel's value: nothing else sets it
    # while a match runs
    if plug in written:
        was, current = written[plug]
    else:
        was = current = cmds.getAttr(plug)
    if abs(current - value) >= 1e-12:
        cmds.setAttr(plug, value)
    written[plug] = (was, value)


def key_for_switch(plug, key):
    '''
    The key argument for the channels that a switch writes: True instead of
    None once the switch has keys. The header says why (WHAT IS KEYED). Ask
    before write_switch.

    Arguments
        plug (str): The switch
        key (bool or None): as in match_and_switch

    Return
        bool or None: the key argument to use
    '''
    if key is None and rt_meta.animated(plug)[1]:
        return True
    return key


def key_written(written, key):
    '''
    Key the final values: all of them, or those already animated. Each one is
    held on the frame before (_key).

    Arguments
        written (dict): {plug: (value before, value now)}, as set_world fills it
        key (bool or None): None keys those already animated, True all of
            them, False none
    '''
    if key is False:
        return
    for plug, (was, value) in written.items():
        if key or rt_meta.animated(plug)[1]:
            _key(plug, was, value)


def write_switch(plug, index, key):
    '''
    Set a switch, with a key if key is on or the switch is animated. The key
    holds the old setting on the frame before (_key).
    '''
    rt_meta.check_switch(plug)
    was = cmds.getAttr(plug)
    cmds.setAttr(plug, index)
    if key or (key is None and rt_meta.animated(plug)[1]):
        _key(plug, was, index)


def _key(plug, was, value):
    '''
    Key a channel at value on the current frame, and keep every frame before
    it as it was. The header says how (WHAT IS KEYED).

    Arguments
        plug (str): The channel
        was (float): Its value before the switch, for a channel without keys
        value (float): Its value now
    '''
    node, attr = plug.split('.', 1)
    now = cmds.currentTime(q=True)
    before = now - 1
    if rt_meta.animated(plug)[1]:
        # The curve's own value: the channel may hold a value that isn't keyed
        on_curve = cmds.keyframe(node, attribute=attr, q=True, eval=True, time=(now,))[0]
        changed = abs(on_curve - value) > KEY_SAME
        times = cmds.keyframe(node, attribute=attr, q=True, timeChange=True)
        held = any(abs(t - before) < KEY_NEAR for t in times)
        if not held:
            _insert(node, attr, before)
        elif changed:
            _freeze(node, attr, before, 'in')
    else:
        changed = True
        cmds.setKeyframe(node, attribute=attr, time=before, value=was)
    if changed:
        cmds.setKeyframe(node, attribute=attr, value=value)
        cmds.keyTangent(node, attribute=attr, time=(before,), outTangentType='step')
    else:
        _insert(node, attr, now)
    # Inserting a key puts the channel back on its curve, and what follows the
    # channel can miss the new key until the time changes
    cmds.setAttr(plug, value)


def _next_mode_change(plug, index):
    '''The next frame where the switch is keyed to another mode, or None.'''
    node, attr = plug.split('.', 1)
    now = cmds.currentTime(q=True)
    times = cmds.keyframe(node, attribute=attr, q=True, timeChange=True) or []
    values = cmds.keyframe(node, attribute=attr, q=True, valueChange=True) or []
    return next((t for t, v in zip(times, values)
                 if t > now + KEY_NEAR and round(v) != index), None)


def _is_keyed(plug, key):
    '''Whether key_written keys a channel. key is as in match_and_switch.'''
    return key is not False and bool(key or rt_meta.animated(plug)[1])


def _shared_channels(rigs, written):
    '''
    The part of written that every mode uses: the up-vector controls and each
    tail's own stretch attribute. An animated up-vector channel that the match
    didn't write is added to written at its value. Its curve goes on in the
    new mode too, and turns FK's root there.
    '''
    out = {}
    for rig in rigs:
        for plug in [f'{c}.{a}' for c in rig.upvec_ctrls for a in TRANSLATE + ROTATE]:
            if plug not in written and rt_meta.animated(plug)[1] \
                    and not cmds.getAttr(plug, lock=True):
                value = cmds.getAttr(plug)
                written[plug] = (value, value)
            if plug in written:
                out[plug] = written[plug]
        dial = f'{rig.basectrl}.stretch'
        if dial in written:
            out[dial] = written[dial]
    return out


def _keep_next_mode(shared, change, key):
    '''
    Key the shared channels on the frame of the next mode change, at the
    value they have there, so that the frames from there on stay as they were.
    Runs before key_written, while the old curves are still whole.

    Arguments
        shared (dict): What _shared_channels returned
        change (float): The frame of the next mode change
        key (bool or None): as in match_and_switch
    '''
    for plug, (was, _value) in shared.items():
        if not _is_keyed(plug, key):
            continue
        node, attr = plug.split('.', 1)
        times = cmds.keyframe(node, attribute=attr, q=True, timeChange=True) or []
        if not times:
            cmds.setKeyframe(node, attribute=attr, time=change, value=was)
        elif not any(abs(t - change) < KEY_NEAR for t in times):
            _insert(node, attr, change)
        else:
            # The new keys before it would change an automatic slope
            _freeze(node, attr, change, 'out')


def _hold_to_next_mode(shared, change, key):
    '''
    Hold the shared channels at their matched values up to the next mode
    change. If there are keys in between, the curve goes on to them.
    Arguments as in _keep_next_mode.
    '''
    now = cmds.currentTime(q=True)
    for plug in shared:
        if not _is_keyed(plug, key):
            continue
        node, attr = plug.split('.', 1)
        times = cmds.keyframe(node, attribute=attr, q=True, timeChange=True)
        if not any(now + KEY_NEAR < t < change - KEY_NEAR for t in times):
            cmds.keyTangent(node, attribute=attr, time=(now,), outTangentType='step')


def _insert(node, attr, time):
    '''
    Insert a key that leaves the shape of the curve alone. Maya does that
    between two keys. Outside them, the key at that end would get a new
    slope, so it is fixed first: on its inner side as it is, and on its
    outer side to run on the way the curve does past its end. The new key
    then takes over that slope.
    '''
    on_new = {'attribute': attr, 'time': (time,)}
    kept = None
    times = cmds.keyframe(node, attribute=attr, q=True, timeChange=True)
    for end, outside, inner, outer, infinity in (
            (times[0], time < times[0], 'out', 'in', 'preInfinite'),
            (times[-1], time > times[-1], 'in', 'out', 'postInfinite')):
        if outside:
            past = cmds.setInfinity(node, attribute=attr, q=True, **{infinity: True})[0]
            _freeze(node, attr, end, inner)
            _freeze(node, attr, end, outer, 'flat' if past == 'constant' else 'fixed')
            on_end = {'attribute': attr, 'time': (end,)}
            flag = f'{inner}TangentType'
            kept = flag, cmds.keyTangent(node, q=True, **{flag: True}, **on_end)[0]
            slope = cmds.keyTangent(node, q=True, **{f'{outer}Angle': True}, **on_end)[0]
    cmds.setKeyframe(node, attribute=attr, time=time, insert=True)
    if kept:
        cmds.keyTangent(node, inTangentType='fixed', outTangentType='fixed', **on_new)
        cmds.keyTangent(node, inAngle=slope, outAngle=slope, **on_new)
        # Inserting turns a stepped end key into a smooth one
        flag, kind = kept
        cmds.keyTangent(node, **{flag: kind}, **on_end)


def _freeze(node, attr, time, side, to='fixed'):
    '''
    Fix the slope on one side of a key ('in' or 'out'), so that a new key
    beside it can't change it.
    '''
    kind = {'attribute': attr, 'time': (time,)}
    flag = f'{side}TangentType'
    if cmds.keyTangent(node, q=True, **{flag: True}, **kind)[0] not in KEPT_TANGENTS:
        cmds.keyTangent(node, **{flag: to}, **kind)


@contextmanager
def undo_chunk(name):
    '''Put everything done inside the block into one undo step.'''
    cmds.undoInfo(openChunk=True, chunkName=name)
    try:
        yield
    finally:
        cmds.undoInfo(closeChunk=True)


@contextmanager
def auto_key_off():
    '''
    Turn Auto Key off inside the block. It would key each value as it is
    written, before the old curve is held on the frame before.
    '''
    was = cmds.autoKeyframe(q=True, state=True)
    if was:
        cmds.autoKeyframe(state=False)
    try:
        yield
    finally:
        if was:
            cmds.autoKeyframe(state=True)
