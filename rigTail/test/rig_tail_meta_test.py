'''
# rig_tail_meta_test.py
author: Daisy Jane @gnitemouse

Tests for the manifest (rig_tail_meta): a build records the rig it made, and
the record is right after a rebuild, a removal, and in a referenced rig.

USING IT

        import rig_tail_meta_test as rt_meta_test
        rt_meta_test.run_all()

    Every test opens a new scene and builds its own rig. The settings are
    put back afterwards. Without the Maya window, run them with the suite
    script, from the repo folder:

        rigTail/test/run_suite.ps1 -Version 2024 -Tests meta -Out <folder>

Functions:
    run_all: every test, with a summary
    test_manifest_contents: the controls, modes and switch of a tail
    test_rebuild_refresh: the manifest after a rebuild
    test_remove_rig: Remove Rig deletes the manifest
    test_dashboard_routing: each tail's own switch, and its Inherit flag
    test_retired_all_ikfk: an older rig's ALL IKFK goes onto each tail's own
        switch, unless something drives that switch
    test_stuck_switch: a mode switch that can't be set is refused
    test_stuck_dials: so is Base, when a dial of the tail's own can't be set
    test_driven_dials: on Base a tail keeps following what drives ALL TAILS
    test_driven_dials_referenced: the same for a referenced rig
    test_referenced_namespaces: two references of one rig
    test_reference_isolation: every node of a reference is in its namespace
    test_shared_node_migration: a rebuild replaces an older rig's shared nodes
    test_reader_containment: reading a manifest needs no build module
    rig_mode_after: a tail's mode, once the scene has evaluated
'''

import ast
import inspect
import logging
import os
import sys
import tempfile

import maya.cmds as cmds

import rig_tail_constants as rt_constants
import rig_tail_ctrlall as rt_ctrlall
import rig_tail_matchpose_test as rt_matchpose_test
import rig_tail_meta as rt_meta
import rig_tail_test_fixture as rt_fixture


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


def test_manifest_contents(force=False):
    '''
    A fresh build records every node list at the length the build made it,
    in order, with the mode list and the switch plug a reader needs.
    '''
    c = _Checks('MANIFEST CONTENTS')
    with rt_fixture.isolated_constants():
        rig = rt_fixture.build_fixture(('C_tail',), joints=12, indiv_fk=True,
                                       force=force)['C_tail']
        if not c.check('manifest found by rig name', rig is not None):
            return c.result()
        n_joints = 11  # 12 including _ee_, which the build does not rig
        expected = {
            'bnJoints': n_joints, 'fkJoints': n_joints, 'ikJoints': n_joints,
            'ikCtrls': 5, 'floatCtrls': 5, 'splineCtrls': 6, 'upvecCtrls': 2,
            'clusters': 5, 'upvecClusters': 2, 'varFkCtrls': 3,
            'indivFkCtrls': n_joints,
        }
        for attr, count in expected.items():
            nodes = rig.nodes(attr)
            c.check(f'{attr}: {count}', len(nodes) == count, f'got {len(nodes)}')
        bn = rig.bn_joints
        c.check('joints base to tip',
                bn[:2] == ['BN_C_tail_00_jnt', 'BN_C_tail_01_jnt'], str(bn[:2]))
        c.check('modes', rig.modes == ['SplineIK', 'IK', 'Float', 'FK'],
                str(rig.modes))
        c.check('mode kinds', rig.mode_kinds == list(rt_meta.MODE_KINDS),
                str(rig.mode_kinds))
        c.check('cog and base control', (rig.cog, rig.basectrl)
                == ('cog_ctrl', 'C_tail_base_ctrl'), f'{rig.cog}, {rig.basectrl}')
        c.check('root control', rig.root == 'root_ctrl', str(rig.root))
        c.check('mode plug is the tail switch',
                rig.mode_plug() == 'cog_ctrl.C_tail_ikfk', str(rig.mode_plug()))
        for name in ('Float', 'spline', 3):
            rig.set_mode(name)
            c.check(f'set_mode({name!r}) reads back',
                    rig.mode() == rig.mode_index(name), str(rig.mode()))
        c.check('rig_from_node on a control',
                rt_meta.rig_from_node('IK_C_tail_float_03_ctrl') == rig)
        c.check('rig_from_node on a joint',
                rt_meta.rig_from_node('BN_C_tail_04_jnt') == rig)
        c.check('version', rig.version == rt_meta.MANIFEST_VERSION)
        c.check('flags', (rig.build_fk, rig.build_ik, rig.indiv_fk)
                == (True, True, True))
        fit = rig.rest_fit or {}
        for key, attr in rt_meta.REST_FIT_LISTS + (('clusters', 'clusters'),):
            rows = fit.get(key, [])
            c.check(f'rest fit {key}: one row per node',
                    len(rows) == len(rig.nodes(attr)) > 0,
                    f'{len(rows)} for {len(rig.nodes(attr))}')
            c.check(f'rest fit {key}: valid joints',
                    all(0 <= r[0] < len(bn) for r in rows))
    return c.result()


def test_rebuild_refresh(force=False):
    '''
    A rebuild over an unchanged rig keeps the manifest node (and whatever
    another tool connected to it), while a control count change lists exactly
    the new controls, with none of the old count's left over.
    '''
    import rig_tail as rt
    c = _Checks('REBUILD REFRESH')
    with rt_fixture.isolated_constants():
        rig = rt_fixture.build_fixture(('C_tail',), force=force)['C_tail']
        uuid = cmds.ls(rig.node, uuid=True)[0]
        rt.rig_tail_multiple(root=rt_fixture.FIXTURE_ROOT, fk=True, ik=True)
        again = rt_meta.find_rig('C_tail', '')
        c.check('light rebuild keeps the node',
                again is not None and cmds.ls(again.node, uuid=True)[0] == uuid)
        c.check('still one manifest', len(rt_meta.find_rigs()) == 1,
                str(rt_meta.find_rigs()))

        rt_constants.NUM_CTRL_IK = 4
        rt.rig_tail_multiple(root=rt_fixture.FIXTURE_ROOT, fk=True, ik=True)
        rig = rt_meta.find_rig('C_tail', '')
        c.check('4 IK controls after the count change',
                rig is not None and len(rig.ik_ctrls) == 4,
                str(rig.ik_ctrls if rig else None))
        c.check('4 clusters', rig is not None and len(rig.clusters) == 4)
        c.check('count recorded', rig is not None and rig.num_ctrl_ik == 4)
        c.check('every recorded node exists',
                rig is not None and all(cmds.objExists(n) for n in rig.controls()))
    return c.result()


def test_remove_rig(force=False):
    '''Remove Rig takes the manifest with the rest of the rig.'''
    import rig_tail_cleanup as rt_cleanup
    c = _Checks('REMOVE RIG')
    with rt_fixture.isolated_constants():
        rt_fixture.build_fixture(('C_tail',), force=force)
        rt_cleanup.remove_rig()
        c.check('no manifest left', not rt_meta.find_rigs(),
                str(rt_meta.find_rigs()))
        left = rt_cleanup.rig_leftovers(['C_tail'])
        c.check('rig_leftovers reports none', not left['manifest'],
                str(left['manifest']))
    return c.result()


def test_dashboard_routing(force=False):
    '''
    With the Main Controller on, each tail's own switch decides its mode
    whatever its Inherit flag reads, so switching one never switches
    another. The flag routes the dials: set_inherit to Base copies the ALL
    TAILS values and keys onto the tail's own dials, so nothing moves; back
    to Cog the tail takes the shared values again. The L/R pair also
    records each other as mirror partners.
    '''
    c = _Checks('DASHBOARD ROUTING')
    with rt_fixture.isolated_constants():
        rigs = rt_fixture.build_fixture(('L_tail', 'R_tail'),
                                        main_controller=True, force=force)
        left, right = rigs['L_tail'], rigs['R_tail']
        flag = f'{left.cog}.L_tail_override'
        c.check('the Inherit flag', left.inherit_plug() == flag, str(left.inherit_plug()))
        c.check('Cog by default', left.inherits() and right.inherits())
        c.check('no ALL IKFK', not cmds.attributeQuery('all_ikfk', n=left.cog, ex=True))
        c.check('Cog: the tail switch decides',
                left.mode_plug() == 'cog_ctrl.L_tail_ikfk', str(left.mode_plug()))
        right.set_mode('IK')
        left.set_mode('Float')
        c.check('switching one tail leaves the other',
                rig_mode_after(right) == right.mode_index('IK'), str(right.mode()))
        c.check('and switches the one',
                rig_mode_after(left) == left.mode_index('Float'), str(left.mode()))

        dials = left.inherited_dials()
        stretch = f'{left.basectrl}.stretch'
        c.check('inherited dials pair the base control with ALL TAILS',
                dials.get(stretch) == 'cog_ctrl.all_stretch', str(dials.get(stretch)))
        c.check('the mode is not among them',
                not any(p.startswith('cog_ctrl.') for p in dials), str(list(dials)))
        cmds.setKeyframe(left.cog, attribute='all_stretch', t=1, v=0)
        cmds.setKeyframe(left.cog, attribute='all_stretch', t=10, v=4)
        cmds.setAttr(stretch, -2)
        before = {t: rt_fixture.bn_matrices_at(left, t) for t in (1, 5, 10)}
        c.check('to Base', left.set_inherit(False) is True)
        after = {t: rt_fixture.bn_matrices_at(left, t) for t in (1, 5, 10)}
        c.check('nothing moves at any frame', all(
            rt_fixture.compare_matrices(before[t], after[t])['pos'] < 1e-4
            for t in before))
        c.check('the keys came across',
                cmds.getAttr(stretch, time=10) == 4, str(cmds.getAttr(stretch, time=10)))
        c.check('and the flag reads Base', not left.inherits())
        c.check('to Base again changes nothing', left.set_inherit(False) is False)
        cmds.setKeyframe(left.cog, attribute='all_stretch', t=10, v=1)
        c.check('the cog no longer moves it',
                cmds.getAttr(stretch, time=10) == 4)
        c.check('back to Cog', left.set_inherit(True) and left.inherits())
        cmds.setKeyframe(left.cog, attribute='L_tail_override', t=1, v=0)
        try:
            left.set_inherit(False)
            c.check('a keyed flag is refused', False)
        except ValueError as err:
            c.check('a keyed flag is refused', left.inherits(), str(err))
        c.check('mirror partners', (left.mirror_partner, right.mirror_partner)
                == (right, left))
        c.check('sides', (left.side, right.side) == ('L', 'R'))
    return c.result()


def rig_mode_after(rig):
    '''A tail's mode, once the scene has evaluated.'''
    rt_fixture.evaluate()
    return rig.mode()


def _drive_two(plug):
    '''Two driven keys on one channel, which Maya adds up in a blendWeighted.'''
    rt_matchpose_test._drive_key(plug)
    loc = rt_matchpose_test._locator()
    for driver in (0, 1):
        cmds.setDrivenKeyframe(plug, cd=f'{loc}.drv', dv=driver, v=3 * driver)


def _drive_angle(plug):
    '''A driven key read off a rotation, which goes through a unitConversion.'''
    loc = rt_matchpose_test._locator()
    for driver in (0, 1):
        cmds.setDrivenKeyframe(plug, cd=f'{loc}.rotateX', dv=driver, v=5 * driver)
    cmds.connectAttr(f'{loc}.drv', f'{loc}.rotateX')


# {what drives an ALL TAILS dial: how to set it up}
DRIVEN = {
    'a driven key': rt_matchpose_test._drive_key,
    'two driven keys': _drive_two,
    'a driven key off an angle': _drive_angle,
    'a connection': rt_matchpose_test._drive_connection,
    'an expression': lambda p: cmds.expression(s=f'{p} = frame;'),
    'a layer': rt_matchpose_test._drive_layer,
}


def _drive_all(value):
    '''Move every driver.'''
    for loc in cmds.ls('locator*', type='transform'):
        cmds.setAttr(f'{loc}.drv', value)
    rt_fixture.evaluate()


def _source(plug):
    return cmds.listConnections(plug, s=True, d=False, p=True)


class _Log(logging.Handler):
    '''Collects a module's messages while it is attached to its logger.'''

    def __init__(self, module):
        super().__init__()
        self.module = module
        self.lines = []

    def __enter__(self):
        self.module.logger.addHandler(self)
        return self

    def __exit__(self, *exc):
        self.module.logger.removeHandler(self)
        return False

    def emit(self, record):
        self.lines.append(record.getMessage())


def test_retired_all_ikfk(force=False):
    '''
    A rebuild of a rig from before v1.1 takes its ALL IKFK out. A tail that
    followed it gets its keys, but a switch of the tail's own that is locked,
    or driven by anything but keys, stays as it is, with a warning.
    '''
    c = _Checks('RETIRED ALL IKFK')
    keep = dict(rt_matchpose_test.STUCK)
    cases = [(name, drive, keyed) for name, drive in keep.items()
             for keyed in (False, True)] + [('keys', cmds.setKeyframe, False)]
    with rt_fixture.isolated_constants():
        for name, drive, keyed in cases:
            label = f'{name}, Inherit {"keyed" if keyed else "on Cog"}'
            left = rt_fixture.build_fixture(('L_tail', 'R_tail'), force=True,
                                            main_controller=True)['L_tail']
            own, flag = left.mode_plug(), left.inherit_plug()
            # The routing as those builds made it
            shared = f'{left.cog}.all_ikfk'
            cmds.addAttr(left.cog, ln='all_ikfk', at='enum', k=True,
                         en=':'.join(left.modes))
            cond = cmds.createNode('condition', n='L_tail_ikfk_override_condition')
            cmds.setAttr(f'{cond}.secondTerm', 1)
            cmds.connectAttr(flag, f'{cond}.firstTerm')
            cmds.connectAttr(own, f'{cond}.colorIfTrueR')
            cmds.connectAttr(shared, f'{cond}.colorIfFalseR')
            for t, mode in ((1, 1), (10, 2)):
                cmds.setKeyframe(shared, t=t, v=mode)
            if keyed:
                cmds.setKeyframe(flag, t=5, v=0)
            drive(own)
            locked, source = cmds.getAttr(own, lock=True), _source(own)

            with _Log(rt_ctrlall) as log:
                rt_fixture.build_fixture(('L_tail', 'R_tail'), new_scene=False,
                                         main_controller=True)
            c.check(f'{label}: ALL IKFK is gone', not cmds.objExists(shared))
            warned = any(own in line and "can't be put on it" in line
                         for line in log.lines)
            if name == 'keys':
                c.check(f'{label}: replaced by those of ALL IKFK',
                        cmds.keyframe(own, q=True, vc=True) == [1, 2] and not warned,
                        str(cmds.keyframe(own, q=True, vc=True)))
                continue
            c.check(f'{label}: the switch and its driver stay',
                    _source(own) == source
                    and cmds.getAttr(own, lock=True) == locked, str(_source(own)))
            c.check(f'{label}: with a warning', warned, str(log.lines[-3:]))
    return c.result()


def test_stuck_switch(force=False):
    '''
    set_mode on a switch that is locked, or driven by anything but keys,
    raises ValueError naming it. The mode, its driver and the undo queue
    stay as they were. A keyed switch still switches.
    '''
    c = _Checks('STUCK SWITCH')
    with rt_fixture.isolated_constants():
        for name, drive in rt_matchpose_test.STUCK.items():
            rig = rt_fixture.build_fixture(('C_tail',), force=True)['C_tail']
            cmds.undoInfo(state=True)
            rig.set_mode('Float')
            plug = rig.mode_plug()
            drive(plug)
            rt_fixture.evaluate()
            source, step = _source(plug), cmds.undoInfo(q=True, undoName=True)
            said = rt_matchpose_test._refusal(rig.set_mode, 'IK')
            c.check(f'{name}: refused, naming the switch', plug in str(said), str(said))
            c.check(f'{name}: no undo step', cmds.undoInfo(q=True, undoName=True) == step)
            c.check(f'{name}: the mode and its driver stay',
                    rig.mode() == rig.mode_index('Float') and _source(plug) == source)
        rig = rt_fixture.build_fixture(('C_tail',), force=True)['C_tail']
        cmds.setKeyframe(rig.mode_plug())
        rig.set_mode('IK')
        c.check('a keyed switch still switches', rig.mode() == rig.mode_index('IK'))
    return c.result()


def test_stuck_dials(force=False):
    '''
    To Base, a dial of the tail's own that is locked, or driven by anything
    but keys, is refused by name before any dial or the flag changes. Keys
    on it are replaced.
    '''
    c = _Checks('STUCK DIALS')
    with rt_fixture.isolated_constants():
        for name, drive in rt_matchpose_test.STUCK.items():
            left = rt_fixture.build_fixture(('L_tail', 'R_tail'), main_controller=True,
                                            force=True)['L_tail']
            cmds.undoInfo(state=True)
            dials = left.inherited_dials()
            for shared in dials.values():
                value = cmds.getAttr(shared)
                cmds.setAttr(shared, value + (0.25 if value < 1 else -0.25))
            own = list(dials)[-1]
            drive(own)
            rt_fixture.evaluate()
            values = [cmds.getAttr(p) for p in dials]
            source, step = _source(own), cmds.undoInfo(q=True, undoName=True)
            driver = cmds.listConnections(own, s=True, d=False, scn=True)
            said = rt_matchpose_test._refusal(left.set_inherit, False)
            c.check(f'{name}: refused, naming the dial', own in str(said), str(said))
            if driver:
                c.check(f'{name}: and what drives it', driver[0] in str(said), str(said))
            c.check(f'{name}: no undo step', cmds.undoInfo(q=True, undoName=True) == step)
            c.check(f'{name}: still on Cog, every dial as it was', left.inherits()
                    and values == [cmds.getAttr(p) for p in dials]
                    and _source(own) == source)
        left = rt_fixture.build_fixture(('L_tail', 'R_tail'), main_controller=True,
                                        force=True)['L_tail']
        own = f'{left.basectrl}.twist'
        cmds.setKeyframe(own, v=5)
        cmds.setAttr(left.inherited_dials()[own], 9)
        c.check('a keyed dial is taken over',
                left.set_inherit(False) and cmds.getAttr(own) == 9)
    return c.result()


def _follows(c, name, left, own, shared):
    '''Check that own matches shared wherever the drivers and the time are.'''
    pairs = []
    for value in (0, 0.5, 1):
        _drive_all(value)
        pairs.append((cmds.getAttr(shared), cmds.getAttr(own)))
    pairs += [(cmds.getAttr(shared, time=t), cmds.getAttr(own, time=t)) for t in (1, 5, 10)]
    c.check(f'{name}: the ALL TAILS dial moves', len({s for s, _ in pairs}) > 1, str(pairs))
    c.check(f'{name}: and the tail follows', all(abs(s - o) < 1e-6 for s, o in pairs),
            str(pairs))


def test_driven_dials(force=False):
    '''
    An ALL TAILS dial driven by something other than keys: a tail switched
    to Base keeps following the same driver and doesn't move, and can go to
    Cog and back. The copy of a driven key can be edited on its own, and is
    then refused instead of overwritten.
    '''
    c = _Checks('DRIVEN DIALS')
    with rt_fixture.isolated_constants():
        for name, drive in DRIVEN.items():
            left = rt_fixture.build_fixture(('L_tail', 'R_tail'), main_controller=True,
                                            force=True)['L_tail']
            own = f'{left.basectrl}.twist'
            shared = left.inherited_dials()[own]
            drive(shared)
            if name == 'a layer':
                cmds.setKeyframe(shared, t=10, v=7, animLayer='driven_layer')
            _drive_all(1)
            before = rt_fixture.bn_matrices(left)
            c.check(f'{name}: to Base', left.set_inherit(False) is True)
            rt_fixture.evaluate()
            err = rt_fixture.compare_matrices(before, rt_fixture.bn_matrices(left))
            c.check(f'{name}: nothing moves', err['pos'] < 1e-4, str(err))
            _follows(c, name, left, own, shared)
            left.set_inherit(True)
            said = rt_matchpose_test._refusal(left.set_inherit, False)
            c.check(f'{name}: to Cog and to Base again', said is None, str(said))
            if name == 'a driven key':
                curve = _source(own)[0].split('.')[0]
                cmds.keyframe(curve, e=True, index=(1, 1), valueChange=40)
                rt_fixture.evaluate()
                c.check('editing the copy leaves the original',
                        abs(cmds.getAttr(shared) - 1) < 1e-6, str(cmds.getAttr(shared)))
                left.set_inherit(True)
                said = rt_matchpose_test._refusal(left.set_inherit, False)
                c.check('an edited copy is not overwritten', own in str(said), str(said))
    return c.result()


def test_driven_dials_referenced(force=False):
    '''
    The same for a referenced rig, with the driven key inside the
    reference, and with it added in the animator's scene.
    '''
    c = _Checks('DRIVEN DIALS REFERENCED')
    path = os.path.join(tempfile.gettempdir(), 'rig_tail_driven_fixture.ma')
    for where in ('in the rig file', 'in the scene'):
        with rt_fixture.isolated_constants():
            rigs = rt_fixture.build_fixture(('L_tail', 'R_tail'), main_controller=True,
                                            force=True)
            if where == 'in the rig file':
                rt_matchpose_test._drive_key(f"{rigs['L_tail'].cog}.all_twist")
            cmds.file(rename=path)
            cmds.file(save=True, type='mayaAscii', force=True)
            cmds.file(new=True, force=True)
            cmds.file(path, reference=True, namespace='hero')
            left = rt_meta.find_rig('L_tail', 'hero')
            own = f'{left.basectrl}.twist'
            shared = left.inherited_dials()[own]
            if where == 'in the scene':
                rt_matchpose_test._drive_key(shared)
            c.check(f'{where}: to Base', left.set_inherit(False) is True)
            values = []
            for loc in cmds.ls('locator*', 'hero:locator*', type='transform'):
                for value in (0, 1):
                    cmds.setAttr(f'{loc}.drv', value)
                    rt_fixture.evaluate()
                    values.append((cmds.getAttr(shared), cmds.getAttr(own)))
            c.check(f'{where}: the tail follows', values == [(0, 0), (1, 1)], str(values))
            cmds.file(new=True, force=True)
    try:
        os.remove(path)
    except OSError:
        pass
    return c.result()


def test_referenced_namespaces(force=False):
    '''
    The animator's case: the rig file referenced twice. Each reference's
    manifest is found under its own namespace, a bare rig name is refused
    as ambiguous, and the recorded nodes resolve to that reference's nodes.
    '''
    c = _Checks('REFERENCED NAMESPACES')
    path = os.path.join(tempfile.gettempdir(), 'rig_tail_meta_fixture.ma')
    with rt_fixture.isolated_constants():
        rt_fixture.build_fixture(('C_tail',), force=force)
        cmds.file(rename=path)
        cmds.file(save=True, type='mayaAscii', force=True)
        cmds.file(new=True, force=True)
        for ns in ('hero', 'crowd'):
            cmds.file(path, reference=True, namespace=ns)

        rigs = rt_meta.find_rigs()
        c.check('two manifests', len(rigs) == 2, str(rigs))
        c.check('namespaces', sorted(r.namespace for r in rigs)
                == ['crowd', 'hero'])
        try:
            rt_meta.find_rig('C_tail')
            c.check('bare name refused as ambiguous', False)
        except ValueError:
            c.check('bare name refused as ambiguous', True)
        hero = rt_meta.find_rig('C_tail', 'hero')
        c.check('found by namespace', hero is not None)
        if hero:
            c.check('controls carry the namespace',
                    all(n.startswith('hero:') for n in hero.controls()))
            c.check('and so do the cog and root', (hero.cog, hero.root)
                    == ('hero:cog_ctrl', 'hero:root_ctrl'), f'{hero.cog}, {hero.root}')
            c.check('rig_from_node resolves the right reference',
                    rt_meta.rig_from_node('hero:IK_C_tail_ik_02_ctrl') == hero)
            c.check('mode plug carries the namespace',
                    hero.mode_plug() == 'hero:cog_ctrl.C_tail_ikfk',
                    str(hero.mode_plug()))
            hero.set_mode('IK')
            c.check('switching a referenced rig',
                    rig_mode_after(hero) == hero.mode_index('IK'))
            crowd = rt_meta.find_rig('C_tail', 'crowd')
            c.check('the other reference is untouched',
                    rig_mode_after(crowd) != hero.mode_index('IK'))
        cmds.file(new=True, force=True)
    try:
        os.remove(path)
    except OSError:
        pass
    return c.result()


def test_reference_isolation(force=False):
    '''
    Every node a referenced rig brings in stays inside its namespace, so
    two characters referencing the same rig file get two working rigs.

    A node created with cmds.createNode(shared=True) is written to the file
    as shared, and Maya loads shared nodes into the root namespace whatever
    namespace the reference was given. The first reference then owns them
    and the second wires its joints into the first one's network.
    '''
    c = _Checks('REFERENCE ISOLATION')
    path = os.path.join(tempfile.gettempdir(), 'rig_tail_isolation_fixture.ma')
    with rt_fixture.isolated_constants():
        rt_fixture.build_fixture(('C_tail',), force=force)
        cmds.file(rename=path)
        cmds.file(save=True, type='mayaAscii', force=True)
        cmds.file(new=True, force=True)
        before = set(cmds.ls())
        cmds.file(path, reference=True, namespace='hero')
        # The reference node itself (heroRN) is Maya's and lives in the root
        leaked = sorted(n for n in set(cmds.ls()) - before
                        if ':' not in n.split('|')[-1]
                        and cmds.nodeType(n) != 'reference')
        c.check('no referenced node outside its namespace', not leaked,
                f'{len(leaked)} leaked, e.g. {leaked[:3]}')
        before = set(cmds.ls())
        cmds.file(path, reference=True, namespace='crowd')
        # Driven isn't enough: with shared nodes the second character's
        # joints are driven, by the first character's network, so its tail
        # copies the other one's pose
        crowd = rt_meta.find_rig('C_tail', 'crowd')
        foreign = []
        if crowd:
            for jnt in crowd.bn_joints:
                src = cmds.listConnections(f'{jnt}.offsetParentMatrix',
                                           s=True, d=False) or []
                if not src or not src[0].startswith('crowd:'):
                    foreign.append(f'{jnt} <- {src[0] if src else None}')
        c.check("second reference's joints are driven by its own network",
                crowd is not None and not foreign,
                f'{len(foreign)} not, e.g. {foreign[:1]}')
        cmds.file(new=True, force=True)
    try:
        os.remove(path)
    except OSError:
        pass
    return c.result()


def test_shared_node_migration(force=False):
    '''
    A rig built while the build still made shared nodes loses them on its
    next rebuild. The flag can't be cleared, and a light rebuild uses the
    nodes by name, so without the cleanup's check an old rig would keep
    them through every rebuild and could never be referenced twice.

    The old build is reproduced by putting the shared flag back into
    rt_maya.create_node for the first build only.
    '''
    import rig_tail as rt
    import rig_tail_maya as rt_maya
    c = _Checks('SHARED NODE MIGRATION')

    def legacy_create_node(node_type, name, **kwargs):
        return cmds.createNode(rt_maya.current_node_type(node_type), n=name,
                               s=True, ss=True, **kwargs)

    def rig_shared():
        return [n for n in rt_maya.shared_node_names() if 'C_tail' in n]

    with rt_fixture.isolated_constants():
        current = rt_maya.create_node
        rt_maya.create_node = legacy_create_node
        try:
            rt_fixture.build_fixture(('C_tail',), force=force)
        finally:
            rt_maya.create_node = current
        before = rig_shared()
        c.check('the old build made shared nodes', len(before) > 100,
                f'{len(before)} shared')
        rig = rt_meta.find_rig('C_tail', '')
        rt_fixture.evaluate()
        pose = rt_fixture.bn_matrices(rig)
        rt.rig_tail_multiple(root=rt_fixture.FIXTURE_ROOT, fk=True, ik=True)
        after = rig_shared()
        c.check('none left after a rebuild', not after,
                f'{len(after)} left, e.g. {after[:3]}')
        rig = rt_meta.find_rig('C_tail', '')
        c.check('rig still built', rig is not None and len(rig.bn_joints) == 11)
        if rig is not None:
            missing = [j for j in rig.bn_joints if not cmds.listConnections(
                f'{j}.offsetParentMatrix', s=True, d=False)]
            c.check('every joint driven again', not missing, str(missing[:3]))
            rt_fixture.evaluate()
            err = rt_fixture.compare_matrices(pose, rt_fixture.bn_matrices(rig))
            c.check('joints rebuilt where they were', err['pos'] < 1e-3
                    and err['rot'] < 0.01, f"pos {err['pos']:.2e} rot {err['rot']:.2e}")
        rt.rig_tail_multiple(root=rt_fixture.FIXTURE_ROOT, fk=True, ik=True)
        c.check('the next rebuild stays clean', not rig_shared())
        cmds.file(new=True, force=True)
    return c.result()


def test_reader_containment():
    '''
    The reader must run in an animator's session, where rig_tail_constants
    describes whatever config was last loaded rather than the rig in the
    scene. So rig_tail_meta imports only Maya and the standard library at
    module level, and only the writer functions import anything from
    rig_tail.
    '''
    c = _Checks('READER CONTAINMENT')
    tree = ast.parse(inspect.getsource(rt_meta))
    writers = {'write_manifest'}
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) \
                else [node.module or '']
            c.check(f'module import {names}',
                    all(n.split('.')[0] == 'maya'
                        or n.split('.')[0] in sys.stdlib_module_names
                        for n in names))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)) \
                and node.name not in writers:
            imports = [n for n in ast.walk(node)
                       if isinstance(n, (ast.Import, ast.ImportFrom))]
            if imports:
                c.check(f'{node.name} imports nothing', False)
    c.check('writer is the only importer', True)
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
    # Asked once: after the first test the open scene is the fixture's,
    # which is modified and is ours to discard
    rt_fixture.guard_unsaved(force)
    results = {
        'contents': test_manifest_contents(True),
        'rebuild': test_rebuild_refresh(True),
        'remove': test_remove_rig(True),
        'dashboard': test_dashboard_routing(True),
        'retired all ikfk': test_retired_all_ikfk(True),
        'stuck switch': test_stuck_switch(True),
        'stuck dials': test_stuck_dials(True),
        'driven dials': test_driven_dials(True),
        'driven dials referenced': test_driven_dials_referenced(True),
        'references': test_referenced_namespaces(True),
        'isolation': test_reference_isolation(True),
        'migration': test_shared_node_migration(True),
        'containment': test_reader_containment(),
    }
    print('\n=== rig_tail_meta_test ===')
    for name, ok in results.items():
        print(f'  {"PASS" if ok else "FAIL"}  {name}')
    return all(results.values())
