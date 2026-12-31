'''
# rig_tail_space_test.py
author: Daisy Jane @gnitemouse

Tests for space switching (rig_tail_space): what is built, what a control
follows, and that a switch keeps the pose.

USING IT

        import rig_tail_space_test as rt_space_test
        rt_space_test.run_all()

    Every test but test_reader_containment opens a new scene and builds
    its own rig. Without the Maya window, run the space tests with the
    suite script, from the repo folder:

        rigTail/test/run_suite.ps1 -Version 2024 -Tests space -Out <folder>

    Each test_* function runs alone too, and returns True when every check
    passed. The tests hold positions to POS_TOL and orientations to
    ROT_TOL. A Float control's rotation is locked, so only its position is
    checked.

ADDING TO IT

    A new space control needs its spaces in a list at the top, and an
    entry in _ctrls and _mode_for. A new space needs a FOLLOWS entry. If
    it follows a node that _movers doesn't have, add the node there, and
    to ROW_MOVERS if only one space control follows it.

Functions:
    run_all: every test, with a summary
    test_spaces_built: the controls that have a switch, and their spaces
    test_rest: at rest, every space puts a control in the same place
    test_follow: a control follows its space and nothing else
    test_switch_holds: switch_space keeps the control and the joints
    test_undo_and_keys: one undo step, and the keys it sets
    test_motion_before: a switch with keys leaves the frames before it alone
    test_later_switch: and so does a later one, on channels without keys
    test_driven: controls that are locked or driven by something but keys
    test_targets: the controls that switch_space acts on
    test_extra_space: a node in SPACES_EXTRA, added by a rebuild
    test_rebuild_keeps: a rebuild keeps the space a control is in
    test_matchpose_in_space: matching a pose with a control in World
    test_referenced: a referenced rig
    test_reader_containment: switching needs no build module
'''

import ast
import inspect
import math
import os
import random
import sys
import tempfile

import maya.cmds as cmds
import maya.api.OpenMaya as om

import rig_tail_meta as rt_meta
import rig_tail_test_fixture as rt_fixture

POS_TOL = 1e-3
ROT_TOL = 0.01

BASE_SPACES = ['Cog', 'Root', 'World']
TOP_SPACES = ['Spline', 'Base', 'Cog', 'Root', 'World']
IK_TIP_SPACES = ['IK', 'Base', 'Cog', 'Root', 'World']
TIP_SPACES = ['Base', 'Cog', 'Root', 'World']

# Which of the rig's movers a space follows; the rest it must ignore
FOLLOWS = {
    'Spline': {'root', 'cog', 'base', 'mid_rot'},
    'IK': {'root', 'cog', 'base', 'ik_before'},
    'Base': {'root', 'cog', 'base'},
    'Cog': {'root', 'cog'},
    'Root': {'root'},
    'World': set(),
}

# Movers that shape one row, tested on that row's space control alone
ROW_MOVERS = {'mid_rot': 'top', 'ik_before': 'ik_tip'}


class _Checks(object):
    '''Collects named pass/fail lines and prints them as they come.'''

    def __init__(self, title):
        self.fails = []
        print(f'\n=== {title} ===')

    def check(self, label, ok, detail=''):
        print(f'  {"ok" if ok else "x "} {label}{"  - " + detail if detail else ""}')
        if not ok:
            self.fails.append(label)
        return ok

    def result(self):
        print('RESULT:', 'PASS' if not self.fails else f'FAIL ({len(self.fails)})')
        return not self.fails


def _space():
    '''The module under test, or None if it doesn't import.'''
    try:
        import rig_tail_space
        return rig_tail_space
    except ImportError:
        return None


# HELPERS ==============================================================

def _ctrls(rig):
    '''{name: control} for the space controls, in the manifest's order.'''
    return {'base': rig.basectrl, 'top': rig.spline_ctrls[4],
            'ik_tip': rig.ik_ctrls[-1], 'tip': rig.float_ctrls[-1]}


def _mode_for(name):
    '''The mode a space control shapes the tail in.'''
    return {'base': 'Float', 'top': 'SplineIK', 'ik_tip': 'IK',
            'tip': 'Float'}[name]


def _movers(rig):
    '''
    {name: node} for what a space can follow. The root is the cog's parent.
    '''
    return {'root': cmds.ls(rig.cog, long=True)[0].split('|')[-2],
            'cog': rig.cog, 'base': rig.basectrl,
            'mid_rot': rig.spline_ctrls[5], 'ik_before': rig.ik_ctrls[-2]}


def _world(node):
    return om.MMatrix(cmds.getAttr(f'{node}.worldMatrix[0]'))


def _error(a, b):
    '''Position distance and rotation angle between two world matrices.'''
    ta, tb = om.MTransformationMatrix(a), om.MTransformationMatrix(b)
    pos = (ta.translation(om.MSpace.kWorld) - tb.translation(om.MSpace.kWorld)).length()
    qa = ta.rotation(asQuaternion=True)
    qb = tb.rotation(asQuaternion=True)
    dot = min(1.0, abs(qa.x * qb.x + qa.y * qb.y + qa.z * qb.z + qa.w * qb.w))
    return {'pos': pos, 'rot': math.degrees(2.0 * math.acos(dot))}


def _held(err, turns=True):
    '''Within tolerance; on position alone for a control that cannot turn.'''
    return err['pos'] <= POS_TOL and (err['rot'] <= ROT_TOL or not turns)


def _turns(ctrl):
    return not cmds.getAttr(f'{ctrl}.rotateX', lock=True)


def _fmt(err):
    return f"pos {err['pos']:.2e} rot {err['rot']:.2e}"


def _joints_err(rig, before):
    rt_fixture.evaluate()
    return rt_fixture.compare_matrices(before, rt_fixture.bn_matrices(rig))


def _move_movers(rig, seed):
    '''Move and turn the root, cog and base by random amounts.'''
    rng = random.Random(seed)
    for name, node in _movers(rig).items():
        if name in ROW_MOVERS:
            continue
        cmds.xform(node, t=[rng.uniform(-2, 2) for _ in range(3)],
                   ro=[rng.uniform(-30, 30) for _ in range(3)])


def _jitter(rig, seed):
    '''Nudge every free channel of the IK-family controls, so none rests.'''
    rng = random.Random(seed)
    for ctrl in rig.spline_ctrls + rig.ik_ctrls + rig.float_ctrls:
        for attr in ('translateX', 'translateY', 'translateZ'):
            plug = f'{ctrl}.{attr}'
            if not cmds.getAttr(plug, lock=True) and cmds.getAttr(plug, keyable=True):
                cmds.setAttr(plug, rng.uniform(-0.8, 0.8))
        for attr in ('rotateX', 'rotateY', 'rotateZ'):
            plug = f'{ctrl}.{attr}'
            if not cmds.getAttr(plug, lock=True) and cmds.getAttr(plug, keyable=True):
                cmds.setAttr(plug, rng.uniform(-20, 20))


def _set_space_raw(ctrl, name, rt_space):
    cmds.setAttr(f'{ctrl}.{rt_space.SPACE_ATTR}', rt_space.spaces(ctrl).index(name))


def _single(force):
    return rt_fixture.build_fixture(('C_tail',), force=force)['C_tail']


def _missing(c):
    return c.check('rig_tail_space exists', _space() is not None,
                   'NOT IMPLEMENTED')


# TESTS ================================================================

def test_spaces_built(force=False):
    '''The manifest lists the space controls with their spaces.'''
    c = _Checks('SPACES BUILT')
    rt_space = _space()
    if not _missing(c):
        return c.result()
    with rt_fixture.isolated_constants():
        rig = _single(force)
        ctrls = _ctrls(rig)
        c.check('the manifest lists the space controls',
                rig.space_ctrls == list(ctrls.values()),
                str(rig.space_ctrls))
        for name, want in (('base', BASE_SPACES), ('top', TOP_SPACES),
                           ('ik_tip', IK_TIP_SPACES), ('tip', TIP_SPACES)):
            got = rt_space.spaces(ctrls[name])
            c.check(f'{name}: spaces', got == want, str(got))
            c.check(f'{name}: starts in its default',
                    rt_space.current_space(ctrls[name]) == want[0])
            plug = f'{ctrls[name]}.{rt_space.SPACE_ATTR}'
            c.check(f'{name}: the switch is keyable',
                    cmds.getAttr(plug, keyable=True))
        c.check('manifest version 3 or later', rig.version >= 3, str(rig.version))
    return c.result()


def test_rest(force=False):
    '''At rest a raw switch into any space moves nothing.'''
    c = _Checks('REST')
    rt_space = _space()
    if not _missing(c):
        return c.result()
    with rt_fixture.isolated_constants():
        rig = _single(force)
        for name, ctrl in _ctrls(rig).items():
            rig.set_mode(_mode_for(name))
            rt_fixture.evaluate()
            before = rt_fixture.bn_matrices(rig)
            world = _world(ctrl)
            for space in rt_space.spaces(ctrl):
                _set_space_raw(ctrl, space, rt_space)
                err = _error(world, _world(ctrl))
                c.check(f'{name} -> {space}: the control stays', _held(err), _fmt(err))
                err = _joints_err(rig, before)
                c.check(f'{name} -> {space}: the joints stay', _held(err), _fmt(err))
            _set_space_raw(ctrl, rt_space.spaces(ctrl)[0], rt_space)
    return c.result()


def test_follow(force=False):
    '''A control in a space follows what that space follows, and only that.'''
    c = _Checks('FOLLOW')
    rt_space = _space()
    if not _missing(c):
        return c.result()
    with rt_fixture.isolated_constants():
        rig = _single(force)
        movers = _movers(rig)
        for name, ctrl in _ctrls(rig).items():
            for space in rt_space.spaces(ctrl):
                _set_space_raw(ctrl, space, rt_space)
                for mover, node in movers.items():
                    if node == ctrl or ROW_MOVERS.get(mover, name) != name:
                        continue
                    before = _world(ctrl)
                    cmds.xform(node, t=(0.7, -0.4, 1.1), ro=(12, -25, 8), r=True)
                    moved = _error(before, _world(ctrl))
                    cmds.xform(node, t=(0, 0, 0), ro=(0, 0, 0))
                    follows = mover in FOLLOWS[space]
                    c.check(f'{name} in {space} {"follows" if follows else "ignores"} '
                            f'{mover}', (moved['pos'] > 0.1) == follows, _fmt(moved))
            _set_space_raw(ctrl, rt_space.spaces(ctrl)[0], rt_space)
    return c.result()


def test_switch_holds(force=False, seed=1):
    '''
    With the root, cog and base moved and the controls posed, switching
    each control through every space keeps it, and the joints, in place.
    '''
    c = _Checks('SWITCH HOLDS')
    rt_space = _space()
    if not _missing(c):
        return c.result()
    with rt_fixture.isolated_constants():
        rig = _single(force)
        for name, ctrl in _ctrls(rig).items():
            rig.set_mode(_mode_for(name))
            _move_movers(rig, seed)
            _jitter(rig, seed)
            rt_fixture.evaluate()
            before = rt_fixture.bn_matrices(rig)
            world = _world(ctrl)
            order = rt_space.spaces(ctrl)[1:] + rt_space.spaces(ctrl)[:1]
            for space in order + order[::-1]:
                rt_space.switch_space(space, ctrl)
                c.check(f'{name} -> {space}: reports it',
                        rt_space.current_space(ctrl) == space,
                        rt_space.current_space(ctrl))
                err = _error(world, _world(ctrl))
                c.check(f'{name} -> {space}: the control stays',
                        _held(err, _turns(ctrl)), _fmt(err))
                err = _joints_err(rig, before)
                c.check(f'{name} -> {space}: the joints stay', _held(err), _fmt(err))
            rt_fixture.reset_pose(rig)
            for node in _movers(rig).values():
                cmds.xform(node, t=(0, 0, 0), ro=(0, 0, 0))
    return c.result()


def test_undo_and_keys(force=False, seed=2):
    '''
    One undo takes a switch back. In an animated shot the switch keys the
    space and the channels it wrote where they were animated, so the
    frame holds after a time change, and the frame before keeps the old
    space.
    '''
    c = _Checks('UNDO AND KEYS')
    rt_space = _space()
    if not _missing(c):
        return c.result()
    with rt_fixture.isolated_constants():
        rig = _single(force)
        cmds.undoInfo(state=True)
        tip = rig.float_ctrls[-1]
        rig.set_mode('Float')
        _move_movers(rig, seed)
        _jitter(rig, seed)
        before = {a: cmds.getAttr(f'{tip}.{a}') for a in ('translateX', 'translateY',
                                                         'translateZ', rt_space.SPACE_ATTR)}
        rt_space.switch_space('World', tip)
        cmds.undo()
        after = {a: cmds.getAttr(f'{tip}.{a}') for a in before}
        c.check('one undo restores the space and the channels',
                all(abs(before[a] - after[a]) < 1e-9 for a in before), str(after))

        cmds.currentTime(1)
        cmds.setKeyframe(tip)
        cmds.currentTime(10)
        cmds.setAttr(f'{tip}.translateY', 1.5)
        cmds.setKeyframe(tip)
        rt_fixture.evaluate()
        joints = rt_fixture.bn_matrices(rig)
        rt_space.switch_space('Root', tip)
        cmds.currentTime(5)
        cmds.currentTime(10)
        err = _joints_err(rig, joints)
        c.check('the switched frame holds after a time change', _held(err), _fmt(err))
        c.check('in the new space', rt_space.current_space(tip) == 'Root',
                rt_space.current_space(tip))
        cmds.currentTime(1)
        c.check('the frame before keeps the old space',
                rt_space.current_space(tip) == 'Base', rt_space.current_space(tip))
    return c.result()


def test_motion_before(force=False, seed=6):
    '''
    A switch with keys changes no frame before it, part-frames included, with
    the cog moving under the tail: between two keys, on the next frame, on the
    first key and before it, and with key=True on controls without keys. One
    undo puts every key back.
    '''
    c = _Checks('MOTION BEFORE')
    rt_space = _space()
    if not _missing(c):
        return c.result()
    with rt_fixture.isolated_constants():
        rig = _single(force)
        nodes = rig.controls() + [rig.mode_plug().split('.')[0]]

        def fresh(mode='Float'):
            cmds.cutKey(nodes, clear=True)
            cmds.currentTime(1)
            rt_fixture.reset_pose(rig)
            if mode:
                rt_fixture.animate(rig, mode, seed)
            for frame, spot in ((-10, (0, 0, 0)), (30, (6, 3, -4))):
                for attr, value in zip(('tx', 'ty', 'tz'), spot):
                    cmds.setKeyframe(rig.cog, at=attr, t=frame, v=value)

        def check(label, space, target, now, key=None):
            earlier = [f for f in (-8, 1, 2.5, 5) if f < now - 1]
            earlier += [now - 2, now - 1.5, now - 1.1, now - 1]
            was = rt_fixture.motion(rig, earlier + [now - 0.5, now])
            rt_space.switch_space(space, target, key)
            err = _joints_err(rig, was[now])
            c.check(f'{label}: the switch holds', _held(err), _fmt(err))
            off, frame = rt_fixture.motion_drift(was, rt_fixture.motion(rig, earlier))
            c.check(f'{label}: the frames before', off <= POS_TOL,
                    f'off {off:.4f} at frame {frame}')
            step = rt_fixture.compare_matrices(was[now - 1], was[now])['pos']
            half = rt_fixture.motion_drift(was, rt_fixture.motion(rig, [now - 0.5]))[0]
            c.check(f'{label}: halfway to the switch', half <= step + POS_TOL,
                    f'off {half:.4f}, and the tail moves {step:.4f}')

        for mode, ctrl in (('Float', rig.float_ctrls[-1]), ('IK', rig.ik_ctrls[-1]),
                           ('SplineIK', rig.spline_ctrls[4]), ('FK', rig.basectrl)):
            fresh(mode)
            check(f'{mode} between keys', 'World', ctrl, 10)
            check(f'{mode} again on the next frame', 'Root', ctrl, 11)
        for where, now in (('on the first key', 1), ('before it', -4)):
            fresh()
            check(where, 'World', rig.float_ctrls[-1], now)
        fresh(None)
        rig.set_mode('Float')
        _jitter(rig, seed)
        check('key=True without keys', 'World', rig.float_ctrls[-1], 10, True)

        fresh()
        cmds.currentTime(10)
        keys = rt_fixture.key_state(nodes)
        rt_space.switch_space('World', rig.float_ctrls[-1])
        changed = rt_fixture.key_state(nodes) != keys
        cmds.undo()
        c.check('one undo puts every key back',
                changed and rt_fixture.key_state(nodes) == keys)
    return c.result()


def test_later_switch(force=False, seed=6):
    '''
    Switches one after another along a shot in which only the Space has
    keys. Each one leaves the frames before it as they were. Without keys on
    the Space, only the channels that have keys get one.
    '''
    c = _Checks('LATER SWITCH')
    rt_space = _space()
    if not _missing(c):
        return c.result()
    with rt_fixture.isolated_constants():
        rig = _single(force)
        nodes = rig.controls() + [rig.mode_plug().split('.')[0]]
        for mode, tip in (('Float', rig.float_ctrls[-1]), ('IK', rig.ik_ctrls[-1]),
                          ('SplineIK', rig.spline_ctrls[4])):
            cmds.cutKey(nodes, clear=True)
            cmds.currentTime(1)
            rt_fixture.reset_pose(rig)
            rig.set_mode(mode)
            _jitter(rig, seed)
            for frame, spot in ((1, (0, 0, 0)), (40, (6, 3, -4))):
                for attr, value in zip(('tx', 'ty', 'rz'), spot):
                    cmds.setKeyframe(rig.cog, at=attr, t=frame, v=value * 3)
            cmds.setKeyframe(tip, at=rt_space.SPACE_ATTR, t=1)
            home = rt_space.current_space(tip)
            for now, space in ((10, 'World'), (20, 'Root'), (30, 'World'), (35, home)):
                earlier = [f for f in (1, 5, 9, 10, 15, 19, 20, 25, 29, 30, 34) if f < now]
                was = rt_fixture.motion(rig, earlier + [now])
                rt_space.switch_space(space, tip)
                err = _joints_err(rig, was[now])
                c.check(f'{mode}, {space} at {now}: it holds', _held(err), _fmt(err))
                off, frame = rt_fixture.motion_drift(was, rt_fixture.motion(rig, earlier))
                c.check(f'{mode}, {space} at {now}: the frames before', off <= POS_TOL,
                        f'off {off:.4f} at frame {frame}')
        cmds.cutKey(nodes, clear=True)
        cmds.setKeyframe(tip, at='translateX', t=1)
        cmds.setKeyframe(rig.cog, at='tx', t=1)
        cmds.currentTime(10)
        keyed = set(rt_fixture.key_state(nodes))
        rt_space.switch_space('World', tip)
        c.check('a Space without keys: no other channel is keyed',
                set(rt_fixture.key_state(nodes)) == keyed)
    return c.result()


def _locator(value=0.0):
    '''A locator with a drv attribute, for driving a control.'''
    loc = cmds.spaceLocator()[0]
    cmds.addAttr(loc, ln='drv', at='double', k=True, dv=value)
    return loc


def _connect(ctrl, attr):
    '''A direct connection to the compound, at the value it already has.'''
    loc = _locator()
    cmds.setAttr(f'{loc}.{attr}', *cmds.getAttr(f'{ctrl}.{attr}')[0])
    cmds.connectAttr(f'{loc}.{attr}', f'{ctrl}.{attr}')


def _drive_key(ctrl):
    loc = _locator()
    for driver, index in ((0, 0), (1, 1)):
        cmds.setDrivenKeyframe(f'{ctrl}.space', cd=f'{loc}.drv', dv=driver, v=index)
    return f'{loc}.drv'


def _drive_layer(ctrl, attrs):
    cmds.setKeyframe(ctrl, t=1)
    cmds.animLayer('driven_layer', attribute=[f'{ctrl}.{a}' for a in attrs])
    cmds.setKeyframe(ctrl, at=attrs, t=1, animLayer='driven_layer')


CHANNELS = [t + a for t in ('translate', 'rotate') for a in 'XYZ']

# {what is in the way: how to set it up}. The Float tip, or the IK tip where
# the rotation is needed, since a Float control's is locked
DRIVES = {
    'a connection': lambda c: cmds.connectAttr(f'{_locator()}.drv', f'{c}.space'),
    'an expression': lambda c: cmds.expression(s=f'{c}.space = {_locator()}.drv;'),
    'a driven key': _drive_key,
    'a layer': lambda c: _drive_layer(c, ['space'] + CHANNELS),
    'a layer on translate': lambda c: _drive_layer(c, CHANNELS[:3]),
    'a lock': lambda c: cmds.setAttr(f'{c}.space', lock=True),
    'a point constraint': lambda c: cmds.pointConstraint(_locator(), c, mo=True),
    'a connected translate': lambda c: _connect(c, 'translate'),
    'a connected rotateX': lambda c: cmds.connectAttr(f'{_locator()}.drv', f'{c}.rotateX'),
}
ON_IK_TIP = ('a layer', 'a connected rotateX')


def _state(rig):
    '''Every space and channel a switch can write.'''
    nodes = rig.space_ctrls + rig.upvec_ctrls
    return [cmds.getAttr(f'{n}.{a}') for n in nodes for a in CHANNELS] \
        + [cmds.getAttr(f'{n}.space') for n in rig.space_ctrls]


def _same(a, b):
    return all(abs(x - y) < 1e-9 for x, y in zip(a, b))


def _switch(rt_space, *args):
    '''(result, error, warnings) of a switch_space call.'''
    warnings = []

    def output(text, kind, _data):
        if kind == om.MCommandMessage.kWarning:
            warnings.append(text)

    callback = om.MCommandMessage.addCommandOutputCallback(output)
    try:
        return rt_space.switch_space(*args), None, warnings
    except (ValueError, RuntimeError) as err:
        return None, err, warnings
    finally:
        om.MMessage.removeCallback(callback)


def _driven_rig():
    '''A tail in Float mode with the cog posed, so that a space matters.'''
    rig = _single(True)
    cmds.undoInfo(state=True)
    rig.set_mode('Float')
    cmds.currentTime(1)
    cmds.xform(rig.cog, t=(1, 2, -1), ro=(20, 10, 5))
    return rig


def test_driven(force=False):
    '''
    A control that is locked, or driven by something but keys, keeps its
    space and its place. The rest of the tail switches, and a warning names
    the control. If no control can switch, nothing is changed.
    '''
    c = _Checks('DRIVEN')
    rt_space = _space()
    if not _missing(c):
        return c.result()
    rt_fixture.guard_unsaved(force)
    with rt_fixture.isolated_constants():
        for name, drive in DRIVES.items():
            rig = _driven_rig()
            tip = _ctrls(rig)['ik_tip' if name in ON_IK_TIP else 'tip']
            default = rt_space.spaces(tip)[0]
            others = [x for x in rig.space_ctrls if x != tip]
            driver = drive(tip)
            rt_fixture.evaluate()
            worlds = {x: _world(x) for x in rig.space_ctrls}
            state = _state(rig)

            def kept(when):
                c.check(f'{name}, {when}: the control keeps its space',
                        rt_space.current_space(tip) == default, rt_space.current_space(tip))
                c.check(f'{name}, {when}: the others are in World',
                        all(rt_space.current_space(x) == 'World' for x in others))
                for x in rig.space_ctrls:
                    err = _error(worlds[x], _world(x))
                    c.check(f'{name}, {when}: {x} stays', _held(err, _turns(x)), _fmt(err))

            out, err, warnings = _switch(rt_space, 'World', rig)
            c.check(f'{name}: no error', err is None, str(err))
            c.check(f'{name}: the others are returned', sorted(out or {}) == sorted(others))
            c.check(f'{name}: a warning names the control',
                    len(warnings) == 1 and tip in warnings[0], str(warnings))
            kept('switched')
            cmds.undo()
            c.check(f'{name}: one undo restores everything', _same(state, _state(rig)))

            _switch(rt_space, 'World', rig)
            rt_fixture.evaluate()
            kept('after a time change')
            if name == 'a driven key':
                cmds.setAttr(driver, 1)
                c.check(f'{name}: still follows its driver',
                        rt_space.current_space(tip) == 'Cog', rt_space.current_space(tip))
                cmds.setAttr(driver, 0)
                kept('after the driver moved')
            now = {x: _world(x) for x in others}
            cmds.xform(rig.cog, t=(5, 2, -1))
            rt_fixture.evaluate()
            c.check(f'{name}: the cog moves no control in World',
                    all(_held(_error(now[x], _world(x))) for x in others))

            # On its own the control is refused, with nothing written
            state = _state(rig)
            out, err, _warnings = _switch(rt_space, 'World', tip, True)
            c.check(f'{name}: refused alone', isinstance(err, ValueError) and tip in str(err),
                    str(err))
            c.check(f'{name}: and nothing is written', _same(state, _state(rig)))

        # An up-vector control follows the end controls and isn't a space control
        for attr, posed in (('translate', False), ('translate', True), ('rotate', False)):
            name = f'up-vector controls{" posed and" if posed else ""} connected on {attr}'
            rig = _driven_rig()
            for upvec in rig.upvec_ctrls:
                if posed:
                    cmds.setAttr(f'{upvec}.translate', 0.5, 0.7, -0.4)
                _connect(upvec, attr)
            rt_fixture.evaluate()
            worlds = {x: _world(x) for x in rig.space_ctrls}
            joints = rt_fixture.bn_matrices(rig)
            out, err, warnings = _switch(rt_space, 'World', rig)
            c.check(f'{name}: no error', err is None, str(err))
            c.check(f'{name}: every control switches',
                    all(rt_space.current_space(x) == 'World' for x in rig.space_ctrls))
            c.check(f'{name}: and stays',
                    all(_held(_error(worlds[x], _world(x)), _turns(x)) for x in worlds))
            if attr == 'translate' and not posed:
                err = _joints_err(rig, joints)
                c.check(f'{name}: the joints stay', _held(err), _fmt(err))
                c.check(f'{name}: no warning', not warnings, str(warnings))
            else:
                c.check(f'{name}: one warning names the control',
                        len(warnings) == 1 and rig.upvec_ctrls[-1] in warnings[0],
                        str(warnings))

        # Keys don't block a switch, and key=True leaves a blocked control unkeyed
        rig = _driven_rig()
        tip, base = rig.float_ctrls[-1], rig.basectrl
        cmds.setKeyframe(tip, at='space', t=(1, 10))
        cmds.setAttr(f'{base}.space', lock=True)
        out, err, warnings = _switch(rt_space, 'World', rig, True)
        c.check('a keyed Space switches', rt_space.current_space(tip) == 'World', str(err))
        c.check('and is keyed on this frame, and held on the one before',
                cmds.keyframe(tip, at='space', q=True, vc=True)
                == [0, rt_space.spaces(tip).index('World'), 0],
                str(cmds.keyframe(tip, at='space', q=True, vc=True)))
        c.check('key=True keys the controls that switched',
                all(cmds.keyframe(x, at=a, q=True, kc=True)
                    for x in rig.space_ctrls if x != base for a in ('space', 'translateX')))
        c.check('and not the locked one', not cmds.keyframe(base, q=True, kc=True))
    return c.result()


def test_targets(force=False):
    '''
    switch_space acts on the space controls in a target: a selected space
    control, every space control of a tail given whole, and nothing for a
    control without a switch. A space a control lacks raises ValueError.
    A space given by index works too.
    '''
    c = _Checks('TARGETS')
    rt_space = _space()
    if not _missing(c):
        return c.result()
    with rt_fixture.isolated_constants():
        rig = _single(force)
        ctrls = _ctrls(rig)
        cmds.select(ctrls['tip'], rig.ik_ctrls[1])
        rt_space.switch_space('Cog')
        c.check('a selected space control switches',
                rt_space.current_space(ctrls['tip']) == 'Cog')
        c.check('the others are left',
                rt_space.current_space(ctrls['top']) == 'Spline')
        rt_space.switch_space('Root', rig)
        c.check('a tail named whole: every space control switches',
                all(rt_space.current_space(x) == 'Root' for x in ctrls.values()))
        c.check('space_controls of a tail', rt_space.space_controls(rig)
                == list(ctrls.values()))
        try:
            rt_space.switch_space('Spline', ctrls['base'])
            c.check('a space the control lacks is refused', False)
        except ValueError as err:
            c.check('a space the control lacks is refused', True, str(err))
        c.check('by index too',
                rt_space.switch_space(0, ctrls['base']) is not None
                and rt_space.current_space(ctrls['base']) == 'Cog')
    return c.result()


def test_extra_space(force=False):
    '''
    A node in SPACES_EXTRA becomes a space at the next build, a light
    rebuild included, and a node that isn't in the scene is left out. A
    control in that space follows the node and ignores the cog.
    '''
    c = _Checks('EXTRA SPACE')
    rt_space = _space()
    if not _missing(c):
        return c.result()
    with rt_fixture.isolated_constants():
        rig = _single(force)
        hips = cmds.spaceLocator(n='hips')[0]
        cmds.xform(hips, t=(0, 9, 1))
        rig = rt_fixture.build_fixture(('C_tail',), spaces_extra=('hips', 'nowhere'),
                                       new_scene=False)['C_tail']
        tip = rig.float_ctrls[-1]
        c.check('hips is a space, a missing node is not',
                rt_space.spaces(tip) == TIP_SPACES + ['hips'], str(rt_space.spaces(tip)))
        rig.set_mode('Float')
        rt_fixture.evaluate()
        before = rt_fixture.bn_matrices(rig)
        _set_space_raw(tip, 'hips', rt_space)
        err = _joints_err(rig, before)
        c.check('no pop at rest', _held(err), _fmt(err))
        world = _world(tip)
        cmds.xform(hips, t=(1, 9, 1))
        moved = _error(world, _world(tip))
        c.check('the control follows hips', abs(moved['pos'] - 1.0) < POS_TOL, _fmt(moved))
        world = _world(tip)
        cmds.xform(rig.cog, t=(0, 3, 0))
        moved = _error(world, _world(tip))
        c.check('and ignores the cog', moved['pos'] < POS_TOL, _fmt(moved))
    return c.result()


def test_rebuild_keeps(force=False):
    '''A light rebuild keeps the switch's offsets and the chosen space.'''
    import rig_tail as rt
    c = _Checks('REBUILD KEEPS')
    rt_space = _space()
    if not _missing(c):
        return c.result()
    with rt_fixture.isolated_constants():
        rig = _single(force)
        base = rig.basectrl

        # Compare the multMatrix nodes, which hold the offsets. A light
        # rebuild deletes the choice node with the other utility nodes and
        # makes it again, so its node changes
        def switch_nodes():
            return sorted(cmds.ls(cmds.ls(f'{base}_space_*_multMatrix'), uuid=True))

        before = switch_nodes()
        offset = cmds.getAttr(f'{base}_space_Root_multMatrix.matrixIn[1]')
        cmds.setAttr(f'{base}.{rt_space.SPACE_ATTR}', 2)
        rt.rig_tail_multiple(root=rt_fixture.FIXTURE_ROOT, fk=True, ik=True)
        rig = rt_meta.find_rig('C_tail', '')
        c.check('the space matrices are the same nodes', switch_nodes() == before,
                f'{switch_nodes()} vs {before}')
        c.check('with the same offsets',
                cmds.getAttr(f'{base}_space_Root_multMatrix.matrixIn[1]') == offset)
        c.check('the space is kept', rt_space.current_space(rig.basectrl) == 'World',
                rt_space.current_space(rig.basectrl))
    return c.result()


def test_matchpose_in_space(force=False, seed=3):
    '''
    With the SplineIK top or the last IK control in World and the cog
    moved, matching to Float and back stays exact, with the stretch attribute
    turned as well, and leaves the control planted.
    '''
    import rig_tail_matchpose as rt_matchpose
    c = _Checks('MATCHPOSE IN SPACE')
    rt_space = _space()
    if not _missing(c):
        return c.result()
    with rt_fixture.isolated_constants():
        rig = _single(force)
        for name in ('top', 'ik_tip'):
            ctrl, mode = _ctrls(rig)[name], _mode_for(name)
            for stretch in (0, 3):
                label = f'{mode}, {name} in World, stretch {stretch}'
                rig.set_mode(mode)
                _move_movers(rig, seed)
                cmds.setAttr(f'{rig.basectrl}.stretch', stretch)
                rt_space.switch_space('World', ctrl)
                _jitter(rig, seed)
                rt_fixture.evaluate()
                before = rt_fixture.bn_matrices(rig)
                rt_matchpose.match_and_switch(rig, 'Float')
                err = _joints_err(rig, before)
                c.check(f'{label}: to Float', _held(err), _fmt(err))
                rt_matchpose.match_and_switch(rig, mode)
                err = _joints_err(rig, before)
                c.check(f'{label}: and back', _held(err), _fmt(err))
                c.check(f'{label}: still in World',
                        rt_space.current_space(ctrl) == 'World')
                world, base = _world(ctrl), _world(rig.basectrl)
                cmds.xform(rig.cog, t=(1, 2, -1), r=True)
                c.check(f'{label}: the cog moves the base',
                        _error(base, _world(rig.basectrl))['pos'] > 0.1)
                err = _error(world, _world(ctrl))
                c.check(f'{label}: and not the control', _held(err), _fmt(err))
                rt_space.switch_space(0, ctrl)
                cmds.setAttr(f'{rig.basectrl}.stretch', 0)
                rt_fixture.reset_pose(rig)
                for node in _movers(rig).values():
                    cmds.xform(node, t=(0, 0, 0), ro=(0, 0, 0))
    return c.result()


def test_referenced(force=False):
    '''A switch on a referenced rig stays inside its namespace.'''
    c = _Checks('REFERENCED')
    rt_space = _space()
    if not _missing(c):
        return c.result()
    path = os.path.join(tempfile.gettempdir(), 'rig_tail_space_fixture.ma')
    with rt_fixture.isolated_constants():
        _single(force)
        cmds.file(rename=path)
        cmds.file(save=True, type='mayaAscii', force=True)
        cmds.file(new=True, force=True)
        for ns in ('hero', 'crowd'):
            cmds.file(path, reference=True, namespace=ns)
        hero = rt_meta.find_rig('C_tail', 'hero')
        crowd = rt_meta.find_rig('C_tail', 'crowd')
        c.check('space controls carry the namespace',
                all(n.startswith('hero:') for n in hero.space_ctrls))
        cmds.xform(hero.cog, t=(1, 2, 3))
        world = _world(hero.basectrl)
        rt_space.switch_space('World', hero.basectrl)
        err = _error(world, _world(hero.basectrl))
        c.check('a referenced control holds', _held(err), _fmt(err))
        cmds.xform(hero.cog, t=(0, 0, 0))
        c.check('and ignores its cog now',
                _error(world, _world(hero.basectrl))['pos'] < POS_TOL)
        c.check('the other reference is untouched',
                rt_space.current_space(crowd.basectrl) == 'Cog')
        rt_space.switch_space('Root', hero)
        c.check('every control of a referenced tail switches',
                all(rt_space.current_space(x) == 'Root' for x in hero.space_ctrls))
        cmds.file(new=True, force=True)
    try:
        os.remove(path)
    except OSError:
        pass
    return c.result()


def test_reader_containment():
    '''
    The runtime half runs in an animator's session: at module level and in
    every function not listed in BUILD_FUNCTIONS, rig_tail_space imports
    only Maya, the standard library, rig_tail_meta and rig_tail_matchpose.
    '''
    c = _Checks('READER CONTAINMENT')
    rt_space = _space()
    if not _missing(c):
        return c.result()
    allowed = {'maya', 'rig_tail_meta', 'rig_tail_matchpose'}
    tree = ast.parse(inspect.getsource(rt_space))
    builders = set(getattr(rt_space, 'BUILD_FUNCTIONS', ()))
    c.check('the build half is named', bool(builders), str(builders))

    def ok(node):
        names = [a.name for a in node.names] if isinstance(node, ast.Import) \
            else [node.module or '']
        return all(n.split('.')[0] in allowed or n.split('.')[0] in sys.stdlib_module_names
                   for n in names)

    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            c.check(f'module import {ast.unparse(node)}', ok(node))
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name not in builders:
            bad = [ast.unparse(n) for n in ast.walk(node)
                   if isinstance(n, (ast.Import, ast.ImportFrom)) and not ok(n)]
            if bad:
                c.check(f'{node.name} imports only the reader side', False, str(bad))
    return c.result()


def run_all(force=False):
    '''
    Run every test and print a summary. Every test but
    test_reader_containment opens a new scene.

    Arguments
        force (bool): Discard unsaved changes in the open scene. Off, a
            GUI session with unsaved changes raises RuntimeError before
            anything runs. A headless mayapy session always goes on.

    Return
        bool: True when every test passed
    '''
    rt_fixture.guard_unsaved(force)
    results = {
        'built': test_spaces_built(True),
        'rest': test_rest(True),
        'follow': test_follow(True),
        'switch holds': test_switch_holds(True),
        'undo and keys': test_undo_and_keys(True),
        'motion before': test_motion_before(True),
        'later switch': test_later_switch(True),
        'driven': test_driven(True),
        'targets': test_targets(True),
        'extra space': test_extra_space(True),
        'rebuild keeps': test_rebuild_keeps(True),
        'matchpose in space': test_matchpose_in_space(True),
        'referenced': test_referenced(True),
        'containment': test_reader_containment(),
    }
    print('\n=== rig_tail_space_test ===')
    for name, ok in results.items():
        print(f'  {"PASS" if ok else "FAIL"}  {name}')
    return all(results.values())
