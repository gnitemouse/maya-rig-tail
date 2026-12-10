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

    Not yet: out of FK into the IK family, and into FK without Indiv FK.
        Both are fits (the target cannot hold every pose the source can)
        and raise NotImplementedError rather than guessing.

SWITCHES SHARED BY SEVERAL TAILS

    With the Main Controller, a tail following the cog's ALL switch is
    switched by writing ALL, which switches every tail following it. All
    of them are matched together, so none pops.

KEYS

    key=None (default) keys only channels that already carry animation,
    and the switch if it does, so a matched frame in an animated shot
    survives a time change. key=True keys every channel written; key=False
    keys nothing. Channels driven by anything but an animCurve are left
    alone and reported.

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

from contextlib import contextmanager

import maya.cmds as cmds
import maya.api.OpenMaya as om

import rig_tail_meta as rt_meta

IK_FAMILY = ('spline', 'ik', 'float')
TRANSLATE = ('translateX', 'translateY', 'translateZ')
ROTATE = ('rotateX', 'rotateY', 'rotateZ')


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
        if not rig.indiv_fk or not rig.indivfk_ctrls:
            return False, False, 'FK without Indiv FK cannot hold every pose'
        return True, True, ''
    return False, False, 'matching out of FK into the IK family is not built yet'


def match_and_switch(rig, mode, key=None):
    '''
    Pose the target mode's controls to hold the current pose, then switch.
    One undo step.

    Arguments
        rig (RigPart or str): The tail, or any node of it
        mode: Target mode, as an index, a mode name or a mode kind
        key (bool or None): None keys channels already animated, True keys
            every channel written, False keys nothing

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

    skipped = []
    with _undo_chunk('rigTail match and switch'):
        captured = {r: _capture(r, source[r]) for r in moving}
        for r in moving:
            _pose_target(r, captured[r], target, key, skipped)
        _write(plug, target, key, skipped)
        for r in moving:
            if r.mode_kinds[target] in IK_FAMILY:
                for ctrl, world in captured[r]['upvec']:
                    _set_world(ctrl, world, key, skipped)
    if skipped:
        cmds.warning('rigTail match: left driven channels alone: '
                     + ', '.join(sorted(set(skipped))[:8]))
    return {r.rigname: (r.modes[source[r]], r.modes[target]) for r in moving}


def match_selected(mode, key=None):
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
            done.update(match_and_switch(rig, mode, key))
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


# POSE THE TARGET ======================================================

def _pose_target(rig, cap, target, key, skipped):
    dst = rig.mode_kinds[target]
    if dst == 'fk':
        _pose_fk(rig, cap, key, skipped)
    else:
        _pose_ik_family(rig, cap, dst, key, skipped)


def _pose_ik_family(rig, cap, dst, key, skipped):
    '''Each target control on its cluster's pivot, base to tip.'''
    src = cap['kind']
    placements = {}
    for pivot, drivers in zip(cap['pivots'], cap['drivers']):
        ctrl = drivers.get(dst)
        if ctrl is None:
            continue
        # The source control's orientation: free in the target (a control's
        # rotation never reaches its own cluster), so take the one the
        # animator was looking at
        rot = _world(drivers[src]) if src in drivers else None
        placements.setdefault(ctrl, []).append((pivot, rot))

    for ctrl in _dependency_order(list(placements)):
        points = placements[ctrl]
        mean = om.MVector()
        for p, _ in points:
            mean += om.MVector(p)
        mean /= len(points)
        rot = points[0][1]
        world = om.MTransformationMatrix(rot if rot is not None else _world(ctrl))
        world.setTranslation(mean, om.MSpace.kWorld)
        _set_world(ctrl, world.asMatrix(), key, skipped)


def _pose_fk(rig, cap, key, skipped):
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
            _set(f'{ctrl}.{attr}', value + d / sign, key, skipped)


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


def _set_world(ctrl, world, key, skipped):
    '''Put a control at a world matrix through whichever channels are free.'''
    local = world * _parent_space(ctrl).inverse()
    tm = om.MTransformationMatrix(local)
    t = tm.translation(om.MSpace.kTransform)
    current = cmds.getAttr(f'{ctrl}.rotate')[0]
    rot = _local_euler(ctrl, world, current)
    # Translate is what reaches the curve, so a channel that cannot take it
    # is reported; rotation is optional, since Float locks it
    for attr, value in zip(TRANSLATE, (t.x, t.y, t.z)):
        _set(f'{ctrl}.{attr}', value, key, skipped)
    for attr, value in zip(ROTATE, rot):
        _set(f'{ctrl}.{attr}', value, key, skipped, optional=True)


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

def _set(plug, value, key, skipped, optional=False):
    '''
    Write one channel. Locked or non-keyable channels are skipped quietly
    when optional (a Float control's locked rotation); a channel driven by
    anything but an animCurve is reported instead of overwritten.
    '''
    node, attr = plug.split('.', 1)
    if cmds.getAttr(plug, lock=True) or not cmds.getAttr(plug, keyable=True):
        if not optional:
            skipped.append(plug)
        return
    if abs(cmds.getAttr(plug) - value) < 1e-9 and key is not True:
        return
    src = cmds.listConnections(plug, s=True, d=False, scn=True) or []
    animated = bool(src) and cmds.nodeType(src[0]).startswith('animCurve')
    if src and not animated:
        skipped.append(plug)
        return
    cmds.setAttr(plug, value)
    if key or (key is None and animated):
        cmds.setKeyframe(node, attribute=attr)


def _write(plug, index, key, skipped):
    src = cmds.listConnections(plug, s=True, d=False, scn=True) or []
    animated = bool(src) and cmds.nodeType(src[0]).startswith('animCurve')
    if src and not animated:
        raise ValueError(f'{plug} is driven by {src[0]}; cannot switch it')
    cmds.setAttr(plug, index)
    if key or (key is None and animated):
        node, attr = plug.split('.', 1)
        cmds.setKeyframe(node, attribute=attr)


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
