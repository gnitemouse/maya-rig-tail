'''
# rig_tail_pose_test.py
author: Daisy Jane @gnitemouse

Tests for posing (rig_tail_pose): select, reset, mirror, key, and copying
poses and keys change the controls they are given and no others, in one undo
step.

USING IT

        import rig_tail_pose_test as rt_pose_test
        rt_pose_test.run_all()

    Every test opens a new scene and builds its own rig. The settings are
    put back afterwards. Without the Maya window, run them with the suite
    script, from the repo folder:

        rigTail/test/run_suite.ps1 -Version 2024 -Tests pose -Out <folder>

    A mirrored pose is checked on the joints, not on the control values. The
    target's BN joints have to be the mirror image of the source's, in every
    mode and with the cog posed. Joint axes can point either way, since the
    axes of a mirrored pair may be opposite. The test first checks that the
    target is far from the mirror image, so a mirror that does nothing can't
    pass.

Functions:
    run_all: every test, with a summary
    test_controls: the controls that a target means
    test_select: selecting them
    test_reset: defaults, proxies and undo
    test_reset_keys: reset keys what was animated
    test_key: keying
    test_key_switch: the mode switch with the Key calls
    test_paste_pose: a pose goes onto other tails and other frames
    test_paste_several: several copied tails find theirs again
    test_paste_keys: the pasted curves are those copied, with their tangents
    test_delete_keys: a frame or a range, and nothing outside it
    test_offset_keys: the keys move later from base to tip, in one undo
    test_keyed_inherit: Key, Copy, Paste, Delete and Reset with keys on Inherit
    test_paste_inherited: copies of attributes that a tail takes from the cog
    test_mirror: the joints are mirrored in every mode
    test_flip: both sides are swapped
    test_mirror_mode: the mode is copied with a whole tail
    test_inherited_dials: writing to an inherited attribute switches to Base
    test_driven: a driven channel is left alone and the rest is done
    test_driven_dials: the same for an attribute the tail inherits
    test_mirror_posed_base: a turned base control that can't be put at rest
    test_mirror_refused: a center tail, or both sides at once
    test_mirror_undo: one undo, and no keys left behind
    test_referenced: a pair in a referenced rig
    test_reader_containment: posing needs no build module
    pose_tail: a random pose for a tail
    frames: the world matrices of a tail's joints
    mirror_error: how far a tail is from another's mirror image
    plug_is_channel: whether a plug can be keyed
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

import rig_tail_matchpose as rt_matchpose
import rig_tail_matchpose_test as rt_matchpose_test
import rig_tail_meta as rt_meta
import rig_tail_pose as rt_pose
import rig_tail_test_fixture as rt_fixture

POS_TOL = 1e-3      # scene units, joint world positions
ROT_TOL = 0.01      # degrees, joint world axes
CTRL_TOL = 1e-6     # control channel values

# How far a pose leaves the other tail from its mirror image, at least,
# before mirroring: well over POS_TOL, so a no-op cannot pass
UNMIRRORED_MIN = 0.5

# Attributes the poses turn, and by how much either way of their default
DIAL_SPANS = {'stretch': 0.3, 'squash': 0.3, 'twist': 40.0, 'roll': 40.0,
              'offset': 0.5, 'position': 0.1, 'falloff': 0.1}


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


# POSES ================================================================

def _free(plug):
    if cmds.getAttr(plug, lock=True):
        return False
    src = cmds.listConnections(plug, s=True, d=False, scn=True) or []
    return not src or cmds.nodeType(src[0]).startswith('animCurve')


def pose_tail(rig, seed, move=1.0, turn=25.0):
    '''
    Move every control of a tail and turn its attributes, at random: every
    mode's controls, so whichever mode the tail is in shows it.
    '''
    rng = random.Random(seed)
    for ctrl in rig.controls():
        for attr in cmds.listAttr(ctrl, k=True) or []:
            plug = f'{ctrl}.{attr}'
            if not _free(plug) or attr == 'visibility':
                continue
            if attr.startswith('translate'):
                cmds.setAttr(plug, rng.uniform(-move, move))
            elif attr.startswith('rotate'):
                cmds.setAttr(plug, rng.uniform(-turn, turn))
            elif attr in DIAL_SPANS and not rt_pose._is_proxy(plug):
                default = cmds.attributeQuery(attr, n=ctrl, listDefault=True)[0]
                lo, hi = default - DIAL_SPANS[attr], default + DIAL_SPANS[attr]
                if cmds.attributeQuery(attr, n=ctrl, minExists=True):
                    lo = max(lo, cmds.attributeQuery(attr, n=ctrl, min=True)[0])
                if cmds.attributeQuery(attr, n=ctrl, maxExists=True):
                    hi = min(hi, cmds.attributeQuery(attr, n=ctrl, max=True)[0])
                cmds.setAttr(plug, rng.uniform(lo, hi))


def _snapshot(ctrls):
    return {f'{c}.{a}': cmds.getAttr(f'{c}.{a}')
            for c in ctrls for a in (cmds.listAttr(c, k=True) or [])
            if not isinstance(cmds.getAttr(f'{c}.{a}'), (list, tuple))}


def _changed(a, b):
    '''The plugs whose values differ between two snapshots.'''
    return sorted(p for p in a if abs(a[p] - b.get(p, a[p])) > CTRL_TOL)


def frames(rig):
    '''The tail's BN joint world matrices, evaluated.'''
    rt_fixture.evaluate()
    return [om.MMatrix(cmds.getAttr(f'{j}.worldMatrix[0]')) for j in rig.bn_joints]


def mirror_error(src, dst, space=None):
    '''
    How far a tail's BN joints are from another's, reflected through the
    cog's YZ plane: worst position distance, and worst angle between a
    joint axis and its partner's reflected axis, either way round.

    Arguments
        src, dst: RigParts, or lists of joint world matrices (frames())
        space (MMatrix): The cog's frame; read off src when it is a RigPart

    Return
        dict: {'pos': units, 'rot': degrees}
    '''
    if isinstance(src, rt_meta.RigPart):
        space = rt_pose._mirror_space(src)
        src = frames(src)
    if isinstance(dst, rt_meta.RigPart):
        dst = frames(dst)
    inv = (space or om.MMatrix()).inverse()
    worst = {'pos': 0.0, 'rot': 0.0}
    for wa, wb in zip(src, dst):
        ma, mb = wa * inv, wb * inv
        pa = om.MVector(-ma.getElement(3, 0), ma.getElement(3, 1), ma.getElement(3, 2))
        pb = om.MVector(mb.getElement(3, 0), mb.getElement(3, 1), mb.getElement(3, 2))
        worst['pos'] = max(worst['pos'], (pa - pb).length())
        for r in range(3):
            va = om.MVector(-ma.getElement(r, 0), ma.getElement(r, 1),
                            ma.getElement(r, 2)).normal()
            vb = om.MVector(mb.getElement(r, 0), mb.getElement(r, 1),
                            mb.getElement(r, 2)).normal()
            cos = min(1.0, abs(va * vb))
            worst['rot'] = max(worst['rot'], math.degrees(math.acos(cos)))
    return worst


def _mirrored(err):
    return err['pos'] <= POS_TOL and err['rot'] <= ROT_TOL


def _fmt(err):
    return f"pos {err['pos']:.2e} rot {err['rot']:.2e}"


def _pair(force, **kwargs):
    rigs = rt_fixture.build_fixture(('L_tail', 'R_tail'), force=force, **kwargs)
    return rigs['L_tail'], rigs['R_tail']


# TARGETS ==============================================================

def test_controls(force=False):
    '''
    What a target refers to: a control itself, a tail (or a joint of one)
    every control, a mode the controls of that mode, and the cog nothing.
    '''
    c = _Checks('CONTROLS')
    with rt_fixture.isolated_constants():
        rig = rt_fixture.build_fixture(('C_tail',), force=force)['C_tail']
        every = rig.controls()
        c.check('a tail names every control', rt_pose.controls(rig) == every)
        c.check('a joint names its tail', rt_pose.controls(rig.bn_joints[3]) == every)
        ctrl = rig.ik_ctrls[2]
        c.check('a control names itself', rt_pose.controls(ctrl) == [ctrl])
        picked = rt_pose.controls([rig.indivfk_ctrls[4], rig.ik_ctrls[0]])
        c.check('controls come in tail order',
                picked == [rig.ik_ctrls[0], rig.indivfk_ctrls[4]], str(picked))
        c.check("mode='fk' widens a control to its tail's FK controls",
                rt_pose.controls(ctrl, mode='fk') == rig.mode_controls('fk'))
        c.check("mode='all' widens a control to its tail",
                rt_pose.controls(ctrl, mode='all') == every)
        rig.set_mode('Float')
        c.check("mode='active' follows the switch",
                rt_pose.controls(ctrl, mode='active')
                == rig.float_ctrls + rig.upvec_ctrls)
        c.check('the cog names nothing', rt_pose.controls(rig.cog) == [])
        c.check('a node of no tail names nothing',
                rt_pose.controls(rt_fixture.FIXTURE_ROOT) == [])
        cmds.select(ctrl, rig.ik_ctrls[0])
        c.check('None reads the selection',
                rt_pose.controls() == [rig.ik_ctrls[0], ctrl])
        long_name = cmds.ls(ctrl, long=True)[0]
        c.check('a long name is the same control',
                rt_pose.controls(long_name) == [ctrl])
    return c.result()


def test_select(force=False):
    '''A selected control selects its tail; add keeps the selection.'''
    c = _Checks('SELECT')
    with rt_fixture.isolated_constants():
        rig = rt_fixture.build_fixture(('C_tail',), force=force)['C_tail']
        cmds.select(rig.float_ctrls[1])
        got = rt_pose.select()
        c.check('the selection widens to its tail',
                sorted(cmds.ls(sl=True)) == sorted(rig.controls()), f'{len(got)}')
        cmds.select(rig.bn_joints[0])
        rt_pose.select(rig, mode='spline')
        c.check("mode='spline' selects the SplineIK controls and up-vectors",
                sorted(cmds.ls(sl=True))
                == sorted(rig.spline_ctrls + rig.upvec_ctrls))
        rt_pose.select(rig.ik_ctrls[0], mode=None, add=True)
        c.check('add keeps what was selected',
                rig.ik_ctrls[0] in cmds.ls(sl=True)
                and rig.spline_ctrls[0] in cmds.ls(sl=True))
        cmds.select(rig.cog)
        c.check('nothing named: empty, selection kept',
                rt_pose.select() == [] and cmds.ls(sl=True) == [rig.cog])
    return c.result()


# RESET ================================================================

def test_reset(force=False):
    '''
    Reset puts every control and attribute at its default, so the joints are at
    rest again, and leaves the mode switch and the cog alone. A control
    given alone is the only one reset. One undo brings the pose back.
    '''
    c = _Checks('RESET')
    with rt_fixture.isolated_constants():
        rig = rt_fixture.build_fixture(('C_tail',), force=force)['C_tail']
        cmds.undoInfo(state=True)
        rest = {}
        for mode in rig.modes:
            rig.set_mode(mode)
            rt_fixture.evaluate()
            rest[mode] = rt_fixture.bn_matrices(rig)
        rig.set_mode('Float')
        cmds.setAttr(f'{rig.cog}.translateX', 2.0)
        pose_tail(rig, 1)
        posed = _snapshot(rig.controls())

        one = rig.ik_ctrls[1]
        rt_pose.reset(one)
        after = _snapshot(rig.controls())
        c.check('a control named alone: only it is reset',
                all(p.startswith(one + '.') for p in _changed(posed, after)),
                str(_changed(posed, after)[:3]))
        rt_pose.reset(rig)
        cmds.undo()
        back = _snapshot(rig.controls())
        c.check('one undo brings the pose back', not _changed(after, back),
                str(_changed(after, back)[:3]))
        cmds.redo()
        at_rest = _snapshot(rig.controls())
        off = [p for p, v in at_rest.items()
               if abs(v - rt_pose._default(p)) > CTRL_TOL
               and plug_is_channel(p)]
        c.check('every channel at its default', not off, str(off[:3]))
        c.check('the mode is kept', rig.mode() == rig.mode_index('Float'),
                str(rig.mode()))
        c.check('the cog is kept',
                cmds.getAttr(f'{rig.cog}.translateX') == 2.0)
        cmds.setAttr(f'{rig.cog}.translateX', 0.0)
        for mode in rig.modes:
            rig.set_mode(mode)
            rt_fixture.evaluate()
            err = rt_fixture.compare_matrices(rest[mode], rt_fixture.bn_matrices(rig))
            c.check(f'{mode}: joints at rest', err['pos'] <= POS_TOL
                    and err['rot'] <= ROT_TOL, _fmt(err))
    return c.result()


def plug_is_channel(plug):
    '''Whether a plug can be keyed.'''
    ctrl = plug.split('.', 1)[0]
    return plug in rt_pose._channels(ctrl)


def test_reset_keys(force=False):
    '''
    In an animated shot, key=None keys the reset of an animated channel so
    it survives a time change, and leaves channels without animation
    unkeyed. key=False keys nothing.
    '''
    c = _Checks('RESET KEYS')
    with rt_fixture.isolated_constants():
        rig = rt_fixture.build_fixture(('C_tail',), force=force)['C_tail']
        animated, still = rig.ik_ctrls[2], rig.ik_ctrls[3]
        cmds.currentTime(1)
        cmds.setKeyframe(animated)
        cmds.currentTime(10)
        cmds.setAttr(f'{animated}.translateY', 3.0)
        cmds.setKeyframe(animated)
        cmds.setAttr(f'{still}.translateY', 2.0)
        rt_pose.reset([animated, still])
        cmds.currentTime(5)
        cmds.currentTime(10)
        c.check('the animated channel holds the reset',
                abs(cmds.getAttr(f'{animated}.translateY')) < CTRL_TOL,
                str(cmds.getAttr(f'{animated}.translateY')))
        # Asked per channel: keying a control keys its proxies' masters too,
        # and those curves list on every control that shows the proxy
        c.check('a channel without animation gets no key',
                not any(cmds.keyframe(p, q=True, keyframeCount=True)
                        for p in rt_pose._channels(still)))

        cmds.setAttr(f'{animated}.translateY', 3.0)
        cmds.setKeyframe(animated, attribute='translateY')
        rt_pose.reset(animated, key=False)
        cmds.currentTime(5)
        cmds.currentTime(10)
        c.check('key=False leaves the curve as it was',
                abs(cmds.getAttr(f'{animated}.translateY') - 3.0) < CTRL_TOL)
    return c.result()


# KEY ==================================================================

def test_key(force=False):
    '''key keys every channel of the controls given, and only those.'''
    c = _Checks('KEY')
    with rt_fixture.isolated_constants():
        rig = rt_fixture.build_fixture(('C_tail',), force=force)['C_tail']
        cmds.currentTime(4)
        keyed = rt_pose.key(rig.ik_ctrls[0], mode='float')
        want = [p for ctrl in rig.float_ctrls + rig.upvec_ctrls
                for p in rt_pose._channels(ctrl)]
        c.check('keys every float and up-vector channel',
                sorted(keyed) == sorted(want), f'{len(keyed)} for {len(want)}')
        unkeyed = [p for p in want
                   if not cmds.keyframe(p, q=True, keyframeCount=True)]
        c.check('each one carries a key', not unkeyed, str(unkeyed[:3]))
        others = [ctrl for ctrl in rig.controls()
                  if ctrl not in rig.float_ctrls + rig.upvec_ctrls
                  and cmds.keyframe(ctrl, q=True, keyframeCount=True)]
        c.check('no other control is keyed', not others, str(others[:3]))
        base = rig.basectrl
        dials = [a for a in cmds.listAttr(base, userDefined=True, k=True) or []
                 if cmds.keyframe(f'{base}.{a}', q=True, keyframeCount=True)]
        c.check("no attribute is keyed through a float control's proxies",
                not dials, str(dials))
        c.check('nor the switch',
                not cmds.keyframe(rig.mode_plug(), q=True, keyframeCount=True))
    return c.result()


def test_key_switch(force=False):
    '''switch adds the tail's own mode switch, and it is keyed stepped.'''
    c = _Checks('KEY WITH THE SWITCH')
    with rt_fixture.isolated_constants():
        rigs = rt_fixture.build_fixture(('L_tail', 'R_tail'), force=force)
        left, right = rigs['L_tail'], rigs['R_tail']
        for frame, mode in ((1, 'SplineIK'), (20, 'FK')):
            cmds.currentTime(frame)
            left.set_mode(mode)
            keyed = rt_pose.key(left.ik_ctrls[0], switch=True)
        plug = left.mode_plug()
        c.check('the switch is keyed with one control', plug in keyed)
        c.check('at both frames', _times(plug) == [1, 20], str(_times(plug)))
        c.check('the other tail is not', not _times(right.mode_plug()))
        seen = {round(cmds.getAttr(plug, time=t)) for t in range(1, 21)}
        c.check('no other mode shows on the way', seen == {
            left.mode_index('SplineIK'), left.mode_index('FK')}, str(seen))
    return c.result()


# COPY AND PASTE =======================================================

def _times(plug):
    node, attr = plug.split('.', 1)
    return cmds.keyframe(node, attribute=attr, q=True, timeChange=True) or []


def _curve(plug, frames):
    '''A channel's curve at some frames, also between them.'''
    return [cmds.getAttr(plug, time=f) for f in frames]


def _pose_values(rig, ctrls):
    '''{(place, attr): value} for some controls, to compare two tails.'''
    places = rt_pose._places(rig)
    return {(places[ctrl], attr): value for ctrl in ctrls
            for attr, value in rt_pose._read(ctrl).items()}


def _apart(a, b):
    return [k for k in a if abs(a[k] - b[k]) > CTRL_TOL]


def test_paste_pose(force=False):
    '''
    A copied tail gives another one the same values and mode, and itself its
    pose back at another frame, in one undo. A copied control changes that
    control only.
    '''
    c = _Checks('PASTE POSE')
    with rt_fixture.isolated_constants():
        rigs = rt_fixture.build_fixture(('C_tail', 'L_tail', 'R_tail'), force=force)
        center, left, right = rigs['C_tail'], rigs['L_tail'], rigs['R_tail']
        cmds.undoInfo(state=True)
        left.set_mode('Float')
        for rig in (center, right):
            rig.set_mode('IK')
        for i, rig in enumerate((center, left, right)):
            pose_tail(rig, 100 + i)
        want = _pose_values(left, left.controls())
        ctrls = center.controls() + right.controls()
        before = _snapshot(ctrls)
        c.check('the tails start apart',
                len(_apart(want, _pose_values(right, right.controls()))) > 50)

        pose = rt_pose.copy_pose(left)
        c.check('a copy changes nothing', not _changed(before, _snapshot(ctrls)))
        rt_pose.paste_pose(pose, [center, right])
        for rig in (center, right):
            off = _apart(want, _pose_values(rig, rig.controls()))
            c.check(f'{rig.rigname} has the copied values', not off, str(off[:3]))
            c.check(f'{rig.rigname} has the copied mode',
                    rig.mode() == rig.mode_index('Float'))
        cmds.undo()
        c.check('one undo takes both back', not _changed(before, _snapshot(ctrls))
                and right.mode() == center.mode() == right.mode_index('IK'))

        # One control: its place on the other tail, and no mode
        rt_pose.paste_pose(rt_pose.copy_pose(left.ik_ctrls[2]), right)
        moved = {p.split('.')[0] for p in _changed(before, _snapshot(ctrls))}
        c.check('one copied control changes one control',
                moved == {right.ik_ctrls[2]}, str(moved))
        c.check('and not the mode', right.mode() == right.mode_index('IK'))
        # The whole tail copied, one control pasted on
        before = _snapshot(ctrls)
        rt_pose.paste_pose(pose, right.float_ctrls[1])
        moved = {p.split('.')[0] for p in _changed(before, _snapshot(ctrls))}
        c.check('a paste on one control changes one control',
                moved == {right.float_ctrls[1]}, str(moved))
        c.check('and not the mode either', right.mode() == right.mode_index('IK'))
        before = _snapshot(ctrls)
        out, _err, warnings = _warned(
            rt_pose.paste_pose, rt_pose.copy_pose(left.ik_ctrls[2]), right.ik_ctrls[3])
        c.check('a control that was not copied: nothing, with a warning',
                out == {} and warnings and not _changed(before, _snapshot(ctrls)),
                str(warnings))

        # On another frame, over keys
        cmds.currentTime(1)
        cmds.setKeyframe(left.ik_ctrls)
        cmds.currentTime(10)
        rt_pose.reset(left.ik_ctrls, key=True)
        rt_pose.paste_pose(pose, left)
        cmds.currentTime(5)
        cmds.currentTime(10)
        off = _apart(want, _pose_values(left, left.controls()))
        c.check('an animated tail holds the paste through a time change', not off,
                str(off[:3]))
        c.check('and nothing else got keys',
                not any(_times(p) for p in rt_pose._channels(left.float_ctrls[0])))
    return c.result()


def test_paste_several(force=False):
    '''
    Several copied tails go back onto themselves, or onto the tails of the
    same names in another reference. One that wasn't copied gets nothing.
    '''
    c = _Checks('PASTE SEVERAL TAILS')
    path = os.path.join(tempfile.mkdtemp(), 'rig_tail_pose_fixture.ma').replace('\\', '/')
    with rt_fixture.isolated_constants():
        rt_fixture.build_fixture(('C_tail', 'L_tail', 'R_tail'), force=force)
        cmds.file(rename=path)
        cmds.file(save=True, type='mayaAscii', force=True)
        cmds.file(new=True, force=True)
        for ns in ('hero', 'crowd'):
            cmds.file(path, reference=True, namespace=ns)
        hero, crowd = ({name: rt_meta.find_rig(name, ns) for name in ('C_tail', 'L_tail', 'R_tail')}
                       for ns in ('hero', 'crowd'))
        for i, name in enumerate(('L_tail', 'R_tail')):
            pose_tail(hero[name], 110 + i)
        pair = [hero['L_tail'], hero['R_tail']]
        want = [_pose_values(rig, rig.controls()) for rig in pair]
        pose = rt_pose.copy_pose(pair)
        rt_pose.reset(pair)
        for label, tails in (('itself', hero), ('its namesake', crowd)):
            rt_pose.paste_pose(pose, [tails['R_tail'], tails['L_tail']])
            off = [k for name, values in zip(('L_tail', 'R_tail'), want)
                   for k in _apart(values, _pose_values(tails[name], tails[name].controls()))]
            c.check(f'each goes onto {label}', not off, str(off[:3]))
        out, _err, warnings = _warned(rt_pose.paste_pose, pose, hero['C_tail'])
        c.check('a tail that was not copied gets nothing, with a warning',
                out == {} and 'C_tail' in ' '.join(warnings), str(warnings))
        cmds.file(new=True, force=True)
    os.remove(path)
    os.rmdir(os.path.dirname(path))
    return c.result()


def _key_curves(ctrl):
    '''
    Keys with every kind of tangent on a control: automatic, linear, stepped,
    broken with angles of their own, and with weights. One is between frames.
    '''
    for attr, times in (('translateX', (1, 5, 9.5, 14, 20)), ('translateY', (3, 8, 12, 30)),
                        ('rotateZ', (1, 10, 20))):
        for i, t in enumerate(times):
            cmds.setKeyframe(ctrl, attribute=attr, time=t, value=(-1) ** i * (i + 1.5))
    cmds.keyTangent(ctrl, attribute='translateX', time=(5,), itt='linear', ott='step')
    cmds.keyTangent(ctrl, attribute='translateX', time=(9.5,), lock=False)
    cmds.keyTangent(ctrl, attribute='translateX', time=(9.5,), ia=20, oa=-35)
    cmds.keyTangent(ctrl, attribute='translateX', time=(14,), ia=-15, oa=-15)
    cmds.keyTangent(ctrl, attribute='rotateZ', edit=True, weightedTangents=True)
    cmds.keyTangent(ctrl, attribute='rotateZ', time=(10,), lock=False)
    cmds.keyTangent(ctrl, attribute='rotateZ', time=(10,), ia=10, iw=2.5, oa=40, ow=1.5)


def test_paste_keys(force=False):
    '''
    Keys copied from one tail give another one the same curves from the
    current frame on, also between the keys, in place of its keys in that
    range. Its keys outside the range and on other channels stay. The mode
    switch goes along when both calls ask for it.
    '''
    c = _Checks('PASTE KEYS')
    with rt_fixture.isolated_constants():
        left, right = _pair(force)
        cmds.undoInfo(state=True)
        src, dst = left.ik_ctrls[2], right.ik_ctrls[2]
        attrs = ('translateX', 'translateY', 'rotateZ')
        _key_curves(src)
        for t, mode in ((1, 'IK'), (12, 'FK')):
            cmds.setKeyframe(left.mode_plug(), time=t, value=left.mode_index(mode))
        keys = rt_pose.copy_keys(left, frames=(1, 20), switch=True)

        # The keys at 95 and 125 are outside the range that is pasted over
        for t in (95, 101, 107, 125):
            cmds.setKeyframe(dst, attribute=('translateX', 'translateZ'), time=t, value=t)
        both = [dst, right.cog]
        before = rt_fixture.key_state(both)
        cmds.currentTime(101)
        _set_autokey(True)
        try:
            out = rt_pose.paste_keys(keys, right, switch=True)
        finally:
            _set_autokey(False)
        c.check('it returns the channels that got keys', sorted(out) == sorted(
            [f'{dst}.{a}' for a in attrs] + [right.mode_plug()]), str(out))
        # Straight after the paste, before a time change
        c.check('the channel shows its key at once',
                abs(cmds.getAttr(f'{dst}.translateX') - 1.5) < CTRL_TOL,
                str(cmds.getAttr(f'{dst}.translateX')))
        after = rt_fixture.key_state(both)
        cmds.undo()
        c.check('one undo takes it back', rt_fixture.key_state(both) == before)
        cmds.redo()
        c.check('and redo pastes again', rt_fixture.key_state(both) == after)

        c.check('keys in the range are replaced, the others stay',
                _times(f'{dst}.translateX') == [95, 101, 105, 109.5, 114, 120, 125],
                str(_times(f'{dst}.translateX')))
        c.check('a key past the range is not copied',
                _times(f'{dst}.translateY') == [103, 108, 112],
                str(_times(f'{dst}.translateY')))
        c.check('a channel without copied keys keeps its own',
                _times(f'{dst}.translateZ') == [95, 101, 107, 125])
        c.check('the switch goes along', _times(right.mode_plug()) == [101, 112]
                and round(cmds.getAttr(right.mode_plug(), time=111)) == right.mode_index('IK')
                and round(cmds.getAttr(right.mode_plug(), time=112)) == right.mode_index('FK'))

        # translateX and Y have automatic tangents at an end, which see other
        # keys there. In between, and on rotateZ, the curves are the same
        for attr, first, last in (('translateX', 5, 14), ('rotateZ', 1, 20)):
            frames_ = [first + i * 0.25 for i in range(int((last - first) * 4) + 1)]
            a = _curve(f'{src}.{attr}', frames_)
            b = _curve(f'{dst}.{attr}', [f + 100 for f in frames_])
            worst = max(abs(x - y) for x, y in zip(a, b))
            c.check(f'{attr} is the same between the keys', worst < 1e-4, f'{worst:.2e}')
            c.check(f'and {attr} moves', max(a) - min(a) > 1)
        src_t, dst_t = (cmds.keyTangent(n, attribute='translateX', q=True, time=span,
                                        itt=True, ott=True, lock=True)
                        for n, span in ((src, (1, 20)), (dst, (101, 120))))
        c.check('the kinds of tangent are kept', src_t == dst_t, f'{src_t} {dst_t}')

        rt_pose.delete_keys(right, frames=(0, 200), switch=True)
        rt_pose.paste_keys(keys, right)
        c.check('without switch, the mode keys stay out', not _times(right.mode_plug())
                and _times(f'{dst}.rotateZ') == [101, 110, 120])

        cmds.currentTime(5)
        one = rt_pose.copy_keys(src)
        c.check('without a range, the keys of the current frame', one['length'] == 1
                and list(one['tails'].values())[0]['controls'][('ikCtrls', 2)].keys()
                == {'translateX'})
        cmds.currentTime(7)
        out, _err, warnings = _warned(rt_pose.copy_keys, src)
        c.check('a frame without keys: nothing, with a warning', out == {} and
                'frame 7' in ' '.join(warnings), str(warnings))
    return c.result()


def test_delete_keys(force=False):
    '''
    Delete takes the keys of the current frame, or of a range, and leaves
    the pose where the curve is. A locked channel keeps its keys.
    '''
    c = _Checks('DELETE KEYS')
    with rt_fixture.isolated_constants():
        rig = rt_fixture.build_fixture(('C_tail',), force=force)['C_tail']
        cmds.undoInfo(state=True)
        ctrl, other = rig.ik_ctrls[1], rig.ik_ctrls[2]
        for node in (ctrl, other):
            for t in (1, 10, 10.5, 11, 20):
                cmds.setKeyframe(node, attribute='translateY', time=t, value=t)
        cmds.setKeyframe(rig.mode_plug(), time=(1, 10, 20))
        plug = f'{ctrl}.translateY'
        cmds.currentTime(10)
        before = rt_fixture.key_state([ctrl, other, rig.cog])
        rt_pose.delete_keys(ctrl)
        cmds.undo()
        c.check('one undo puts them back',
                rt_fixture.key_state([ctrl, other, rig.cog]) == before)
        cmds.redo()
        c.check('the keys of the current frame go', _times(plug) == [1, 11, 20],
                str(_times(plug)))
        c.check('another control keeps them', len(_times(f'{other}.translateY')) == 5)
        c.check('and so does the switch', _times(rig.mode_plug()) == [1, 10, 20])
        shown = cmds.getAttr(plug)
        c.check('the channel is on its curve', abs(shown - cmds.getAttr(plug, time=10))
                < CTRL_TOL and abs(shown - 10) > 1e-4, str(shown))

        rt_pose.delete_keys(ctrl, frames=(10, 19), switch=True)
        c.check('a range takes the keys in it', _times(plug) == [1, 20], str(_times(plug)))
        c.check('and those of the switch', _times(rig.mode_plug()) == [1, 20])
        rt_pose.delete_keys(rig, frames=(1, 20))
        c.check('a whole tail loses all of them',
                not _times(plug) and not _times(f'{other}.translateY'))
        c.check('the channel keeps its value', abs(cmds.getAttr(plug) - shown) < 1.0)

        cmds.createNode('transform', n='last_step')
        out, _err, warnings = _warned(rt_pose.delete_keys, rig)
        cmds.undo()
        c.check('with no keys: a warning and no undo step', out == [] and warnings
                and not cmds.objExists('last_step'), str(warnings))

        cmds.setKeyframe(ctrl, attribute=('translateY', 'translateX'), time=10, value=2)
        cmds.setAttr(plug, lock=True)
        out, _err, warnings = _warned(rt_pose.delete_keys, ctrl)
        # keyframe finds no keys on a locked channel, so ask the curve
        curve = cmds.listConnections(plug, s=True, d=False)
        c.check('a locked channel keeps its key, with a warning',
                out == [f'{ctrl}.translateX']
                and cmds.keyframe(curve, q=True, timeChange=True) == [10]
                and plug in ' '.join(warnings), f'{out} {warnings}')
        cmds.setAttr(plug, lock=False)
        copied = rt_pose.copy_keys(ctrl)
        cmds.setAttr(plug, lock=True)
        c.check('and can be copied', rt_pose.copy_keys(ctrl) == copied != {})
    return c.result()


def test_offset_keys(force=False):
    '''
    Every control's keys move by its place along the tail times the step, with
    the curves unchanged. The base control, the mode switch and the first
    control of each list stay. Half a tail at a time gives the same as all of
    it, and the opposite step takes it back.
    '''
    c = _Checks('OFFSET KEYS')
    with rt_fixture.isolated_constants():
        rig = rt_fixture.build_fixture(('C_tail',), force=force)['C_tail']
        cmds.undoInfo(state=True)
        rig.set_mode('IK')
        ctrls = rig.controls()
        # Float controls only translate
        plugs = {n: f'{n}.translateX' if n in rig.float_ctrls else f'{n}.rotateZ'
                 for n in ctrls}
        for t in (1, 10):
            for plug in plugs.values():
                cmds.setKeyframe(plug, time=t, value=t * 2)
            cmds.setKeyframe(rig.mode_plug(), time=t)
        nodes = ctrls + [rig.cog]
        before = rt_fixture.key_state(nodes)
        cmds.currentTime(5)
        _set_autokey(True)
        try:
            rt_pose.offset_keys(rig, step=3)
        finally:
            _set_autokey(False)
        want = {rig.basectrl: 0, rig.upvec_ctrls[0]: 0,
                rig.upvec_ctrls[1]: len(rig.ik_ctrls) - 1, rig.spline_ctrls[5]: 2}
        for nodes_ in (rig.spline_ctrls[:5], rig.ik_ctrls, rig.float_ctrls,
                       rig.varfk_ctrls, rig.indivfk_ctrls):
            want.update({n: i for i, n in enumerate(nodes_)})
        wrong = [(n, _times(plugs[n])) for n, i in want.items()
                 if _times(plugs[n]) != [1 + 3 * i, 10 + 3 * i]]
        c.check('each control 3 frames after the one before', not wrong
                and set(want) == set(ctrls), str(wrong[:4]))
        c.check('the mode switch stays', _times(rig.mode_plug()) == [1, 10])
        third = f'{rig.ik_ctrls[2]}.rotateZ'
        c.check('the channel shows its curve at once',
                abs(cmds.getAttr(third) - cmds.getAttr(third, time=5)) < CTRL_TOL)
        after = rt_fixture.key_state(nodes)
        c.check('values and tangents stay', all(
            after[p][1:] == before[p][1:] for p in before) and set(after) == set(before))
        cmds.undo()
        c.check('one undo takes it back', rt_fixture.key_state(nodes) == before)

        rt_pose.offset_keys(rig.ik_ctrls[:3], step=3)
        rt_pose.offset_keys([n for n in ctrls if n not in rig.ik_ctrls[:3]], step=3)
        c.check('in two halves: the same', rt_fixture.key_state(nodes) == after)
        rt_pose.offset_keys(rig, step=-3)
        c.check('the opposite step takes it back', rt_fixture.key_state(nodes) == before)

        cmds.createNode('transform', n='last_step')
        out, _err, warnings = _warned(rt_pose.offset_keys, rig.ik_ctrls[0], step=3)
        cmds.undo()
        c.check('the first control alone: a warning and no undo step', out == []
                and warnings and not cmds.objExists('last_step'), str(warnings))
    return c.result()


def test_keyed_inherit(force=False):
    '''
    With inherit, the calls for keys include the Inherit flag. A tail that is
    on Base for part of the shot keeps the keys of its own attributes there:
    Copy and Delete take them whichever frame is current, and a paste brings
    the flag along. A Reset switches such a tail with a key.
    '''
    c = _Checks('KEYED INHERIT')
    with rt_fixture.isolated_constants():
        rigs = rt_fixture.build_fixture(('L_tail', 'R_tail'), main_controller=True,
                                        on_cog=True, force=force)
        left, right = rigs['L_tail'], rigs['R_tail']
        cmds.undoInfo(state=True)
        flag, own = left.inherit_plug(), f'{left.basectrl}.twist'
        cmds.setAttr(f'{left.cog}.all_twist', 30)

        # Cog from 1, and Base from 10 with the tail's own twist
        cmds.currentTime(1)
        c.check('Key with inherit keys the flag',
                flag in rt_pose.key(left, inherit=True) and _times(flag) == [1])
        cmds.currentTime(10)
        rt_matchpose.switch_inherit(left, False)
        for t, v in ((10, 30), (20, 50)):
            cmds.setKeyframe(own, time=t, value=v)

        def shown(*times):
            out = []
            for t in times:
                cmds.currentTime(t)
                out.append(frames(left))
            return out

        before = shown(5, 10, 15, 20)

        copies = []
        for now in (1, 15):
            cmds.currentTime(now)
            copies.append(rt_pose.copy_keys(left, frames=(1, 20), inherit=True))
        c.check('a copy is the same from a Cog frame and a Base frame',
                copies[0] == copies[1])
        cmds.currentTime(1)
        out = rt_pose.paste_keys(copies[0], right, inherit=True)
        c.check('the flag is pasted', right.inherit_plug() in out
                and _times(right.inherit_plug()) == _times(flag), str(_times(flag)))
        c.check('with the attributes of the Base frames',
                _times(f'{right.basectrl}.twist') == _times(own), str(_times(own)))
        c.check('Cog and Base at the same frames', all(
            round(cmds.getAttr(right.inherit_plug(), time=t)) == round(cmds.getAttr(flag, time=t))
            for t in range(1, 21)))

        cmds.currentTime(1)
        c.check('without inherit, the flag gets no pasted keys',
                right.inherit_plug() not in rt_pose.paste_keys(copies[0], right))

        cmds.currentTime(1)
        rt_pose.delete_keys(left, frames=(15, 20), inherit=True)
        c.check('Delete from a Cog frame takes the keys of a Base frame',
                20 not in _times(own) and 10 in _times(own), str(_times(own)))
        cmds.undo()
        c.check('and one undo puts them back',
                all(_same_frames(a, b) for a, b in zip(before, shown(5, 10, 15, 20))))

        held = shown(1, 2, 3, 4)
        cmds.currentTime(5)
        rt_pose.reset(left, mode='base')
        c.check('a Reset that changes an attribute switches the tail with a key',
                not left.inherits() and 5 in _times(flag), str(_times(flag)))
        c.check('and resets its own', cmds.getAttr(own) == 0)
        c.check('the frames before stay as they were', all(
            _same_frames(a, b) for a, b in zip(held, shown(1, 2, 3, 4))))
    return c.result()


def test_paste_inherited(force=False):
    '''
    A tail on Cog is copied with the ALL TAILS values and keys it shows. A
    paste that would change an attribute of such a tail switches it to Base
    first, and leaves the cog and the other tails alone.
    '''
    c = _Checks('PASTE INHERITED DIALS')
    with rt_fixture.isolated_constants():
        rigs = rt_fixture.build_fixture(('C_tail', 'L_tail', 'R_tail'),
                                        main_controller=True, on_cog=True, force=force)
        center, left, right = rigs['C_tail'], rigs['L_tail'], rigs['R_tail']
        shared = f'{left.cog}.all_twist'
        cmds.setAttr(shared, 30)
        pose = rt_pose.copy_pose(left)
        rt_pose.paste_pose(pose, right)
        c.check('the same attributes: the tail stays on Cog', right.inherits())
        cmds.setAttr(shared, 10)
        rt_pose.paste_pose(pose, right)
        c.check('other attributes: it goes to Base with the copied ones', not right.inherits()
                and cmds.getAttr(f'{right.basectrl}.twist') == 30)
        c.check('the cog and the others are left alone', cmds.getAttr(shared) == 10
                and left.inherits() and center.inherits())

        for t, v in ((1, 0), (10, 50)):
            cmds.setKeyframe(shared, time=t, value=v)
        cmds.currentTime(1)
        keys = rt_pose.copy_keys(left, frames=(1, 10))
        rt_pose.paste_keys(keys, center)
        c.check('the same keys: the tail stays on Cog', center.inherits()
                and not _times(f'{center.basectrl}.twist'))
        cmds.currentTime(4)
        rt_pose.paste_keys(keys, center)
        c.check('at another frame: Base, with the pasted keys', not center.inherits()
                and _times(f'{center.basectrl}.twist') == [1, 4, 13],
                str(_times(f'{center.basectrl}.twist')))
        c.check('and the cog keeps its own', _times(shared) == [1, 10])
        rt_pose.delete_keys(left, frames=(1, 10))
        c.check('Delete leaves the keys on the cog', _times(shared) == [1, 10])
    return c.result()


# MIRROR ===============================================================

def test_mirror(force=False):
    '''
    In every mode, with the cog moved and turned: mirroring the L tail
    puts the R tail's joints in the L tail's mirror image, and leaves the
    L tail as it was.
    '''
    c = _Checks('MIRROR')
    with rt_fixture.isolated_constants():
        left, right = _pair(force)
        for i, mode in enumerate(left.modes):
            rt_fixture.reset_pose(left)
            rt_fixture.reset_pose(right)
            cmds.xform(left.cog, t=(1.5, 0.5, -2.0), ro=(10.0, 35.0, -5.0))
            left.set_mode(mode)
            right.set_mode(mode)
            pose_tail(left, 10 + i)
            pose_tail(right, 20 + i)
            before = mirror_error(left, right)
            c.check(f'{mode}: the tails start unmirrored',
                    before['pos'] > UNMIRRORED_MIN, _fmt(before))
            source = _snapshot(left.controls())
            rt_pose.mirror(left)
            err = mirror_error(left, right)
            c.check(f'{mode}: R joints mirror L', _mirrored(err), _fmt(err))
            moved = _changed(source, _snapshot(left.controls()))
            c.check(f'{mode}: L is untouched', not moved, str(moved[:3]))
            # And back the other way, from the side posed by the mirror
            pose_tail(left, 30 + i)
            rt_pose.mirror(right)
            err = mirror_error(right, left)
            c.check(f'{mode}: R -> L mirrors too', _mirrored(err), _fmt(err))
        cmds.xform(left.cog, t=(0, 0, 0), ro=(0, 0, 0))
    return c.result()


def test_flip(force=False):
    '''flip swaps two posed tails: each ends as the other's mirror image.'''
    c = _Checks('FLIP')
    with rt_fixture.isolated_constants():
        left, right = _pair(force)
        space = rt_pose._mirror_space(left)
        for i, mode in enumerate(('IK', 'FK')):
            left.set_mode(mode)
            right.set_mode(mode)
            pose_tail(left, 41 + i)
            pose_tail(right, 43 + i)
            was_left, was_right = frames(left), frames(right)
            before = mirror_error(was_left, was_right, space)
            c.check(f'{mode}: the tails start unmirrored',
                    before['pos'] > UNMIRRORED_MIN, _fmt(before))
            cmds.select(left.controls()[3])
            rt_pose.mirror(mode='all', flip=True)
            err = mirror_error(was_left, frames(right), space)
            c.check(f'{mode}: R takes L', _mirrored(err), _fmt(err))
            err = mirror_error(was_right, frames(left), space)
            c.check(f'{mode}: L takes R', _mirrored(err), _fmt(err))
            rt_fixture.reset_pose(left)
            rt_fixture.reset_pose(right)
    return c.result()


def test_mirror_mode(force=False):
    '''
    Mirroring a whole tail puts its partner in the same mode; mirroring
    some of its controls leaves the partner's mode alone.
    '''
    c = _Checks('MIRROR MODE')
    with rt_fixture.isolated_constants():
        left, right = _pair(force)
        left.set_mode('Float')
        right.set_mode('IK')
        rt_pose.mirror(left.float_ctrls[2])
        c.check('a control named: the partner keeps its mode',
                right.mode() == right.mode_index('IK'), str(right.mode()))
        rt_pose.mirror(left.float_ctrls[2], mode='active')
        c.check('a mode named: the partner follows',
                right.mode() == right.mode_index('Float'), str(right.mode()))
        right.set_mode('FK')
        rt_pose.mirror(left, flip=True)
        c.check('a flip swaps the modes',
                (left.mode(), right.mode())
                == (left.mode_index('FK'), right.mode_index('Float')),
                f'{left.mode()}, {right.mode()}')

        # Under the Main Controller every tail still switches alone,
        # whatever it inherits
        rigs = rt_fixture.build_fixture(('C_tail', 'L_tail', 'R_tail'),
                                        main_controller=True, force=True)
        center, left, right = rigs['C_tail'], rigs['L_tail'], rigs['R_tail']
        center.set_mode('IK')
        left.set_mode('Float')
        right.set_mode('IK')
        rt_pose.mirror(left)
        rt_fixture.evaluate()
        c.check('Main Controller: the partner follows, a third tail does not',
                (right.mode(), center.mode())
                == (right.mode_index('Float'), center.mode_index('IK')),
                f'{right.mode()}, {center.mode()}')
    return c.result()


def test_inherited_dials(force=False):
    '''
    Under the Main Controller, a tail on Cog takes its attributes from the
    cog's ALL TAILS. A reset or mirror that changes one switches that tail
    alone to Base first, nothing else moving; one that changes none leaves it
    on Cog. Mirror reads an inheriting source's attributes from ALL TAILS. Key
    leaves the base control's unread copies alone.
    '''
    c = _Checks('INHERITED DIALS')
    with rt_fixture.isolated_constants():
        rigs = rt_fixture.build_fixture(('C_tail', 'L_tail', 'R_tail'),
                                        main_controller=True, on_cog=True, force=force)
        center, left, right = rigs['C_tail'], rigs['L_tail'], rigs['R_tail']
        cog = left.cog
        for rig in (center, left, right):
            rig.set_mode('Float')

        # Reset with ALL TAILS at its defaults: nothing to change, no switch
        rt_pose.reset(left, mode='base')
        c.check('a reset that changes no inherited attribute leaves Cog', left.inherits())

        cmds.setAttr(f'{cog}.all_twist', 30)
        cmds.setAttr(f'{left.basectrl}.twist', 5)
        before = {r: frames(r) for r in (center, right)}
        held = frames(left)
        keyed = rt_pose.key(left, switch=True)
        c.check('key keys the space of every control that has one',
                all(f'{ctrl}.space' in keyed for ctrl in left.space_ctrls))
        c.check('and not Inherit without inherit=True',
                not cmds.keyframe(left.inherit_plug(), q=True, keyframeCount=True))
        c.check('key leaves the unread copy',
                not cmds.keyframe(f'{left.basectrl}.twist', q=True, keyframeCount=True))
        c.check('and does not key the cog',
                not cmds.keyframe(f'{cog}.all_twist', q=True, keyframeCount=True))

        # Undo straight after: a time change in between is an undo step
        rt_pose.reset(left, mode='base')
        cmds.undo()
        c.check('one undo puts the tail back on Cog', left.inherits())
        c.check('with its old own value', cmds.getAttr(f'{left.basectrl}.twist') == 5)
        cmds.redo()
        c.check('a reset that changes an inherited attribute switches the tail to Base',
                not left.inherits())
        c.check('which resets its own attribute', cmds.getAttr(f'{left.basectrl}.twist') == 0)
        c.check('the other tails stay on Cog', center.inherits() and right.inherits())
        c.check('and do not move',
                all(_same_frames(before[r], frames(r)) for r in before))
        c.check('the shared value is untouched', cmds.getAttr(f'{cog}.all_twist') == 30)
        c.check('the reset tail moved', not _same_frames(held, frames(left)))

        # Mirror from a Cog tail: the values it shows are ALL TAILS'
        cmds.setAttr(f'{cog}.L_tail_override', 1)
        cmds.setAttr(f'{left.basectrl}.twist', -12)
        rt_pose.mirror(right, mode='base')
        c.check('mirror reads an inheriting source from ALL TAILS',
                cmds.getAttr(f'{left.basectrl}.twist') == 30,
                str(cmds.getAttr(f'{left.basectrl}.twist')))
        c.check('the source stays on Cog', right.inherits())
        rt_pose.mirror(left, mode='base', flip=True)
        c.check('flip with the same values switches nothing',
                right.inherits() and cmds.getAttr(f'{left.basectrl}.twist') == 30)
        cmds.setAttr(f'{left.basectrl}.twist', 7)
        rt_pose.mirror(left, mode='base')
        c.check('mirror onto a Cog tail that would change switches it to Base',
                not right.inherits() and cmds.getAttr(f'{right.basectrl}.twist') == 7,
                str(cmds.getAttr(f'{right.basectrl}.twist')))
        c.check('and leaves the third tail on Cog', center.inherits())
    return c.result()


# {what drives a rotation: how to set it up on a control}
DRIVEN = {
    'a connected rotate': lambda c: rt_matchpose_test._connect(c, 'rotate'),
    'a connected rotateZ': lambda c: rt_matchpose_test._drive_connection(f'{c}.rotateZ'),
    'a driven key': lambda c: rt_matchpose_test._drive_key(f'{c}.rotateZ'),
    'a layer': lambda c: rt_matchpose_test._drive_layer(f'{c}.rotateZ'),
}


def _warned(call, *args, **kwargs):
    '''(what a call returns, the error it raises as text, the warnings it gives).'''
    warnings, warning = [], cmds.warning
    cmds.warning = lambda msg, *a, **k: warnings.append(msg)
    try:
        return call(*args, **kwargs), None, warnings
    except Exception as err:
        return None, f'{type(err).__name__}: {err}', warnings
    finally:
        cmds.warning = warning


def _drivers(ctrl):
    return [cmds.listConnections(f'{ctrl}.{a}', s=True, d=False, p=True)
            for a in ('rotate', 'rotateZ')]


def _posed_pair(drive=None, side=1, pick=None):
    '''A pair posed the same way every time, with one control driven.'''
    pair = _pair(True)
    for i, rig in enumerate(pair):
        rig.set_mode('IK')
        pose_tail(rig, 80 + i)
    ctrl = pick(pair[side]) if pick else None
    if drive:
        drive(ctrl)
        rt_fixture.evaluate()
    return pair, ctrl


def test_driven(force=False):
    '''
    A rotation driven by anything but keys doesn't stop reset, mirror or
    key: it keeps its value and its driver, a warning names it, and every
    other channel gets what it gets on a pair with nothing driven. On the
    side a mirror reads, all of the pair is mirrored.
    '''
    c = _Checks('DRIVEN')
    picks = {'an IK control': lambda r: r.ik_ctrls[2],
             'the last IK control': lambda r: r.ik_ctrls[-1],
             'an Indiv FK control': lambda r: r.indivfk_ctrls[3]}
    calls = {'reset': lambda l, r: rt_pose.reset(r),
             'mirror': lambda l, r: rt_pose.mirror(l),
             'flip': lambda l, r: rt_pose.mirror(l, flip=True),
             'key': lambda l, r: rt_pose.key(r)}
    with rt_fixture.isolated_constants():
        want = {}
        for call, fn in calls.items():
            (left, right), _ = _posed_pair()
            fn(left, right)
            want[call] = _snapshot(left.controls() + right.controls())
        for name, drive in DRIVEN.items():
            for at, pick in picks.items():
                for call, fn in calls.items():
                    label = f'{call}, {name} on {at}'
                    (left, right), ctrl = _posed_pair(drive, 1, pick)
                    ctrls = left.controls() + right.controls()
                    before, drivers = _snapshot(ctrls), _drivers(ctrl)
                    _out, err, warnings = _warned(fn, left, right)
                    after = _snapshot(ctrls)
                    c.check(f'{label}: no error', err is None, str(err))
                    c.check(f'{label}: it keeps its value and driver',
                            before[f'{ctrl}.rotateZ'] == after[f'{ctrl}.rotateZ']
                            and _drivers(ctrl) == drivers)
                    said = ' '.join(warnings)
                    c.check(f'{label}: a warning names it',
                            f'{ctrl}.rotateZ' in said, said)
                    # The end up-vector control's group is constrained to
                    # the last IK control, which sits under the others, so
                    # it may be left alone too
                    off = [p for p in _changed(want[call], after)
                           if not p.startswith(f'{ctrl}.rotate')
                           and p.split('.')[0] not in said]
                    c.check(f'{label}: the rest is done', not off, str(off[:3]))
                    alone = [r for r in ctrls if f'tell how {r} ' in said]
                    c.check(f'{label}: and only an up-vector may be left',
                            set(alone) <= set(left.upvec_ctrls + right.upvec_ctrls)
                            and (not alone or at != 'an Indiv FK control'), str(alone))
            (left, right), ctrl = _posed_pair(drive, 0, picks['an Indiv FK control'])
            _out, err, warnings = _warned(rt_pose.mirror, left)
            off = _changed(want['mirror'], _snapshot(left.controls() + right.controls()))
            c.check(f'mirror from {name}: all of it', err is None and not off
                    and not warnings, f'{err} {off[:3]} {warnings}')

        (left, right), _ = _posed_pair()
        left.set_mode('Float')
        rt_matchpose_test._drive_key(right.mode_plug())
        _out, err, warnings = _warned(rt_pose.mirror, left)
        c.check('a driven mode switch is left alone', err is None
                and right.mode() == right.mode_index('IK')
                and right.mode_plug() in ' '.join(warnings), f'{err} {warnings}')
    return c.result()


def test_driven_dials(force=False):
    '''
    A reset of a tail on Cog: where an attribute of its own is driven, the tail
    stays on Cog with a warning, and its other channels are reset. Where
    the ALL TAILS attribute is driven, the tail isn't switched for it.
    '''
    c = _Checks('DRIVEN DIALS')
    with rt_fixture.isolated_constants():
        for where in ('its own attribute', 'the ALL TAILS attribute'):
            left = rt_fixture.build_fixture(('L_tail', 'R_tail'), main_controller=True,
                                            on_cog=True, force=True)['L_tail']
            own, shared = f'{left.basectrl}.twist', f'{left.cog}.all_twist'
            cmds.setAttr(shared, 30)
            driven = own if where == 'its own attribute' else shared
            rt_matchpose_test._drive_key(driven)
            moved = f'{left.ik_ctrls[2]}.translateY'
            cmds.setAttr(moved, 1)
            source = cmds.listConnections(driven, s=True, d=False)
            _out, err, warnings = _warned(rt_pose.reset, left)
            c.check(f'{where} driven: no error', err is None, str(err))
            c.check(f'{where} driven: a warning names it', driven in ' '.join(warnings),
                    str(warnings))
            c.check(f'{where} driven: the tail stays on Cog', left.inherits())
            c.check(f'{where} driven: and keeps its driver', cmds.getAttr(shared) == 30
                    and cmds.listConnections(driven, s=True, d=False) == source)
            c.check(f'{where} driven: the rest is reset', cmds.getAttr(moved) == 0)
    return c.result()


def _lock_rotate(ctrl):
    for axis in 'XYZ':
        cmds.setAttr(f'{ctrl}.rotate{axis}', lock=True)


def _constrain_rotate(ctrl):
    loc = rt_matchpose_test._locator()
    cmds.delete(cmds.parentConstraint(ctrl, loc))
    cmds.orientConstraint(loc, ctrl)


def test_mirror_posed_base(force=False):
    '''
    The base control turned, and its rotation locked, connected,
    constrained, on a layer or on a driven key, so it can't be put at rest
    to measure. Mirror does what it does with the rotation free, and puts
    every channel back. A pair that isn't symmetrical is still refused, and
    nothing on it changes.
    '''
    c = _Checks('MIRROR WITH A POSED BASE')
    kinds = dict(DRIVEN, **{'a lock': _lock_rotate, 'a constraint': _constrain_rotate})

    def posed(drive=None, askew=False):
        left, right = _pair(True)
        for i, rig in enumerate((left, right)):
            rig.set_mode('SplineIK')
            pose_tail(rig, 90 + i)
        if askew:
            grp = cmds.listRelatives(right.spline_ctrls[4], p=True)[0]
            cmds.setAttr(f'{grp}.rotateY', lock=False)
            cmds.setAttr(f'{grp}.rotateY', 15)
        if drive:
            drive(left.basectrl)
        rt_fixture.evaluate()
        return left, right

    calls = {'one control': lambda l: rt_pose.mirror([l.spline_ctrls[4]]),
             'the whole tail': rt_pose.mirror}
    with rt_fixture.isolated_constants():
        for call, fn in calls.items():
            left, right = posed()
            fn(left)
            want = _snapshot(left.controls() + right.controls())
            for name, drive in kinds.items():
                label = f'{call}, {name}'
                left, right = posed(drive)
                ctrls = left.controls() + right.controls()
                drivers = _drivers(left.basectrl)
                _out, err, warnings = _warned(fn, left)
                rt_fixture.evaluate()
                off = _changed(want, _snapshot(ctrls))
                c.check(f'{label}: the same as with it free',
                        err is None and not off and not warnings,
                        f'{err} {off[:3]} {warnings}')
                c.check(f'{label}: it keeps its driver',
                        _drivers(left.basectrl) == drivers)
        for name, drive in dict(kinds, free=None).items():
            left, right = posed(drive, askew=True)
            before = _snapshot(left.controls() + right.controls())
            _out, err, _warnings = _warned(rt_pose.mirror, left)
            rt_fixture.evaluate()
            c.check(f'not symmetrical, {name}: refused',
                    'is not a mirror image' in str(err), str(err))
            moved = _changed(before, _snapshot(left.controls() + right.controls()))
            c.check(f'not symmetrical, {name}: nothing changes', not moved,
                    str(moved[:3]))
    return c.result()


def _same_frames(a, b):
    return all(ma.isEquivalent(mb, POS_TOL) for ma, mb in zip(a, b))


def test_mirror_refused(force=False):
    '''
    A center tail has no partner: nothing is written. Giving both sides
    without flip leaves no side to copy from: refused, nothing written.
    '''
    c = _Checks('MIRROR REFUSED')
    with rt_fixture.isolated_constants():
        rigs = rt_fixture.build_fixture(('C_tail', 'L_tail', 'R_tail'),
                                        force=force)
        center, left, right = rigs['C_tail'], rigs['L_tail'], rigs['R_tail']
        pose_tail(center, 51)
        before = _snapshot(center.controls())
        c.check('a center tail: nothing written', rt_pose.mirror(center) == {})
        c.check('and nothing moved',
                not _changed(before, _snapshot(center.controls())))
        pose_tail(left, 52)
        before = _snapshot(left.controls() + right.controls())
        try:
            rt_pose.mirror([left.ik_ctrls[0], right.ik_ctrls[0]])
            c.check('both sides named: refused', False)
        except ValueError as err:
            c.check('both sides named: refused', True, str(err))
        c.check('and nothing moved', not _changed(
            before, _snapshot(left.controls() + right.controls())))
    return c.result()


def test_mirror_undo(force=False):
    '''
    One undo takes a mirror back, the measuring included; with Auto Key on
    and both tails animated, measuring leaves no key behind, and key=None
    keys the mirrored values.
    '''
    c = _Checks('MIRROR UNDO')
    with rt_fixture.isolated_constants():
        left, right = _pair(force)
        cmds.undoInfo(state=True)
        left.set_mode('IK')
        right.set_mode('IK')
        cmds.currentTime(1)
        cmds.setKeyframe(left.controls() + right.controls())
        cmds.currentTime(10)
        pose_tail(left, 61)
        pose_tail(right, 62)
        cmds.setKeyframe(left.controls() + right.controls())
        keys = cmds.keyframe(left.controls(), q=True, keyframeCount=True)
        both = left.controls() + right.controls()
        before = _snapshot(both)
        autokey = cmds.autoKeyframe(q=True, state=True)
        _set_autokey(True)
        try:
            rt_pose.mirror(left)
        finally:
            _set_autokey(autokey)
        c.check('no key added to the source',
                cmds.keyframe(left.controls(), q=True, keyframeCount=True) == keys)
        # Before any time change, which is an undo step of its own in mayapy
        mirrored = _snapshot(both)
        cmds.undo()
        back = _snapshot(both)
        c.check('one undo restores both tails', not _changed(before, back),
                str(_changed(before, back)[:3]))
        cmds.redo()
        c.check('and redo mirrors again', not _changed(mirrored, _snapshot(both)))
        cmds.currentTime(5)
        cmds.currentTime(10)
        err = mirror_error(left, right)
        c.check('the mirror survives a time change', _mirrored(err), _fmt(err))
    return c.result()


def _set_autokey(state):
    '''Switch Auto Key without an undo step, which the next undo would take.'''
    cmds.undoInfo(stateWithoutFlush=False)
    try:
        cmds.autoKeyframe(state=state)
    finally:
        cmds.undoInfo(stateWithoutFlush=True)


def test_referenced(force=False):
    '''
    The animator's case: the pair referenced under a namespace. Select,
    reset and mirror find the partner tail in the same reference.
    '''
    c = _Checks('REFERENCED')
    path = os.path.join(tempfile.gettempdir(), 'rig_tail_pose_fixture.ma')
    with rt_fixture.isolated_constants():
        _pair(force)
        cmds.file(rename=path)
        cmds.file(save=True, type='mayaAscii', force=True)
        cmds.file(new=True, force=True)
        for ns in ('hero', 'crowd'):
            cmds.file(path, reference=True, namespace=ns)
        left = rt_meta.find_rig('L_tail', 'hero')
        right = rt_meta.find_rig('R_tail', 'hero')
        crowd = rt_meta.find_rig('R_tail', 'crowd')
        c.check('select stays in the reference',
                all(n.startswith('hero:') for n in rt_pose.select(left.basectrl)))
        left.set_mode('IK')
        right.set_mode('IK')
        crowd.set_mode('IK')
        pose_tail(left, 71)
        held = _snapshot(crowd.controls())
        rt_pose.mirror(left)
        err = mirror_error(left, right)
        c.check('mirror finds the partner in the same namespace',
                _mirrored(err), _fmt(err))
        c.check('the other reference is untouched',
                not _changed(held, _snapshot(crowd.controls())))
        rt_pose.reset(right)
        c.check('reset', all(abs(cmds.getAttr(f'{ctrl}.translateX')) < CTRL_TOL
                             for ctrl in right.ik_ctrls))
        cmds.file(new=True, force=True)
    try:
        os.remove(path)
    except OSError:
        pass
    return c.result()


def test_reader_containment():
    '''
    rig_tail_pose runs in an animator's session: it imports Maya, the
    standard library, the manifest reader and the match, nothing from the
    build.
    '''
    c = _Checks('READER CONTAINMENT')
    allowed = {'maya', 'rig_tail_meta', 'rig_tail_matchpose'}
    for node in ast.walk(ast.parse(inspect.getsource(rt_pose))):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) \
                else [node.module or '']
            c.check(f'import {names}',
                    all(n.split('.')[0] in allowed
                        or n.split('.')[0] in sys.stdlib_module_names
                        for n in names))
    return c.result()


def run_all(force=False):
    '''
    Run every test. Each opens a new scene.

    Arguments
        force (bool): Discard unsaved changes in the open scene. Off, a
            GUI session with unsaved changes is refused before anything
            runs; a headless mayapy session always proceeds.

    Return
        bool: True when every test passed
    '''
    rt_fixture.guard_unsaved(force)
    results = {
        'controls': test_controls(True),
        'select': test_select(True),
        'reset': test_reset(True),
        'reset keys': test_reset_keys(True),
        'key': test_key(True),
        'key switch': test_key_switch(True),
        'paste pose': test_paste_pose(True),
        'paste several': test_paste_several(True),
        'paste keys': test_paste_keys(True),
        'delete keys': test_delete_keys(True),
        'offset keys': test_offset_keys(True),
        'keyed inherit': test_keyed_inherit(True),
        'paste inherited': test_paste_inherited(True),
        'mirror': test_mirror(True),
        'flip': test_flip(True),
        'mirror mode': test_mirror_mode(True),
        'inherited dials': test_inherited_dials(True),
        'driven': test_driven(True),
        'driven dials': test_driven_dials(True),
        'mirror with a posed base': test_mirror_posed_base(True),
        'mirror refused': test_mirror_refused(True),
        'mirror undo': test_mirror_undo(True),
        'referenced': test_referenced(True),
        'containment': test_reader_containment(),
    }
    print('\n=== rig_tail_pose_test ===')
    for name, ok in results.items():
        print(f'  {"PASS" if ok else "FAIL"}  {name}')
    return all(results.values())
