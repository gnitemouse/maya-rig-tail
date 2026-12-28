'''
# rig_tail_meta_test.py
author: Daisy Jane @gnitemouse

Tests for the rig manifest (rig_tail_meta): that a build records the rig
it made, that the record survives a rebuild, a removal and a reference
under a namespace, and that the reader half stays free of the build
session.

Every test builds its own rig through rig_tail_test_fixture, which OPENS A
NEW SCENE, and restores rig_tail_constants afterwards.

Usage:
    import rig_tail_meta_test as rt_meta_test
    rt_meta_test.run_all()                        # every test, PASS/FAIL summary
    rt_meta_test.test_manifest_contents()         # counts, modes, switch plug
    rt_meta_test.test_rebuild_refresh()           # light rebuild reuses, count change re-lists
    rt_meta_test.test_remove_rig()                # Remove Rig takes the manifest too
    rt_meta_test.test_remove_keeps_skeleton()     # nor moves or deletes the BN joints
    rt_meta_test.test_remove_keeps_other_rigging() # nor takes rigging that shares its groups
    rt_meta_test.test_dashboard_routing()         # mode plug follows the override flag
    rt_meta_test.test_single_tail()               # one tail of a rig, the others left alone
    rt_meta_test.test_single_settings()           # rig parts and names after it
    rt_meta_test.test_referenced_namespaces()     # two references, found apart
    rt_meta_test.test_reference_isolation()       # no rig node escapes its namespace
    rt_meta_test.test_shared_node_migration()     # an older rig's shared nodes go on rebuild
    rt_meta_test.test_reader_containment()        # reader imports nothing from the build

Headless:
    mayapy -c "import rig_tail_meta_test as t; t.run_all()"
'''

import ast
import inspect
import os
import tempfile

import maya.cmds as cmds

import rig_tail_constants as rt_constants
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
    return c.result()


def test_rebuild_refresh(force=False):
    '''
    A rebuild over an unchanged rig keeps the manifest node (and whatever
    another tool hung on it), while a control count change lists exactly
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


def test_remove_keeps_skeleton(force=False):
    '''
    Remove Rig leaves the BN joints at rest: in a session that never built
    the rig, with or without a manifest, and with the chains directly under
    the root or under a skeleton group.
    '''
    import rig_tail_cleanup as rt_cleanup
    c = _Checks('REMOVE RIG KEEPS THE SKELETON')
    parts = ('A_tail', 'B_tail')
    joints = [f'BN_{p}_{i:02d}_jnt' for p in parts for i in range(11)]
    caches = ('JOINTS_BN', 'JOINTS_FK', 'JOINTS_IK', 'JOINTS_FX')

    def positions():
        return [cmds.xform(j, q=True, ws=True, t=True) for j in joints]

    rt_fixture.guard_unsaved(force)
    for grouped in (True, False):
        for fresh in (False, True):
            for manifest in (True, False):
                label = (f'{"skeleton group" if grouped else "root"}, '
                         f'{"new" if fresh else "same"} session, '
                         f'{"with" if manifest else "no"} manifest')
                with rt_fixture.isolated_constants():
                    cmds.file(new=True, force=True)
                    roots = [rt_fixture._make_chain(p, 12) for p in parts]
                    if grouped:
                        roots = cmds.group(roots, n='skeleton')
                    cmds.group(roots, n=rt_fixture.FIXTURE_ROOT)
                    rest = positions()
                    rt_fixture.build_fixture(parts, new_scene=False)
                    if fresh:
                        for name in caches:
                            getattr(rt_constants, name).clear()
                    if not manifest:
                        for part in parts:
                            rt_meta.remove_manifest(part)
                    rt_cleanup.remove_rig()
                    lost = [j for j in joints if not cmds.objExists(j)]
                    if not c.check(f'joints kept: {label}', not lost,
                                   f'{len(lost)} deleted' if lost else ''):
                        continue
                    moved = max(abs(a - b) for p, q in zip(rest, positions())
                                for a, b in zip(p, q))
                    c.check(f'at rest: {label}', moved < 1e-3, f'{moved:.4f}')
                    extra = cmds.ls('FK_*', 'IK_*', type='joint')
                    c.check(f'FK and IK joints gone: {label}', not extra,
                            str(extra[:4]) if extra else '')
    return c.result()


def test_remove_keeps_other_rigging(force=False):
    '''
    Rigging the build did not make stays in place and connected when Remove
    Rig takes the tails it shares the root, cog and groups with.
    '''
    import rig_tail as rt
    import rig_tail_cleanup as rt_cleanup
    c = _Checks('REMOVE RIG KEEPS OTHER RIGGING')
    parts = ('A_tail', 'B_tail')
    joints = [f'BN_{p}_{i:02d}_jnt' for p in parts for i in range(11)]

    def positions():
        return [cmds.xform(j, q=True, ws=True, t=True) for j in joints]

    def scene():
        cmds.file(new=True, force=True)
        chains = [rt_fixture._make_chain(p, 12) for p in parts]
        cmds.group(cmds.group(chains, n='skeleton'), n=rt_fixture.FIXTURE_ROOT)
        rest = positions()
        rt_fixture.build_fixture(parts, new_scene=False, main_controller=True)
        return rest

    rt_fixture.guard_unsaved(force)
    with rt_fixture.isolated_constants():
        rest = scene()
        cog, root = 'cog_ctrl', rt_fixture.FIXTURE_ROOT
        cmds.createNode('transform', n='body_ctrl_grp', p=cog)
        cmds.circle(n='body_ctrl')
        cmds.parent('body_ctrl', 'body_ctrl_grp', r=True)
        cmds.setKeyframe('body_ctrl', attribute='translateX', t=1, v=0)
        cmds.createNode('transform', n='wing_grp', p='rig_systems')
        cmds.createNode('joint', n='FK_wing_jnt', p='wing_grp')
        cmds.createNode('joint', n='BN_wing_jnt', p='skeleton')
        cmds.parentConstraint('body_ctrl', 'BN_wing_jnt', mo=True)
        cmds.addAttr(cog, ln='wing_ikfk', at='double', k=True)
        cmds.connectAttr(f'{cog}.wing_ikfk', 'FK_wing_jnt.translateX')
        others = ('body_ctrl', 'FK_wing_jnt', 'BN_wing_jnt', cog, 'root_ctrl',
                  'BN_A_tail_00_jnt', 'BN_B_tail_10_jnt')
        paths = cmds.ls(others, l=True)
        cmds.setKeyframe(cog, attribute='A_tail_ikfk', t=1, v=0)
        c.check('a removal is reported', rt_cleanup.remove_rig())
        c.check('every other node stays where it was',
                cmds.ls(others, l=True) == paths, str(cmds.ls(others, l=True)))
        c.check('and stays connected',
                bool(cmds.listConnections('body_ctrl.translateX', s=True, d=False))
                and cmds.isConnected(f'{cog}.wing_ikfk', 'FK_wing_jnt.translateX'))
        was = cmds.xform('BN_wing_jnt', q=True, ws=True, t=True)
        cmds.move(0, 5, 0, cog, r=True)
        now = cmds.xform('BN_wing_jnt', q=True, ws=True, t=True)
        c.check('the cog still carries it', abs(now[1] - was[1] - 5) < 1e-3,
                f'{was} {now}')
        cmds.move(0, -5, 0, cog, r=True)
        attrs = cmds.listAttr(cog, ud=True)
        c.check('the cog keeps only the other attribute',
                attrs == ['wing_ikfk'], str(attrs))
        moved = max(abs(a - b) for p, q in zip(rest, positions())
                    for a, b in zip(p, q))
        c.check('the tails are at rest', moved < 1e-3, f'{moved:.4f}')
        left = cmds.ls('*A_tail*ctrl*', 'FK_*_tail*', 'IK_*_tail*',
                       'FK_skeleton', 'IK_skeleton', 'clusters')
        c.check('no part of the tails is left', not left, str(left[:6]))
        left = {k: v for k, v in rt_cleanup.rig_leftovers(parts).items() if v}
        c.check('rig_leftovers reports none', not left, str(left))
        rt.rig_tail_multiple(root=root, fk=True, ik=True)
        c.check('the tails build again', len(rt_meta.find_rigs()) == 2)
        rt_cleanup.remove_rig()
        c.check('and come off again', not rt_meta.find_rigs()
                and cmds.ls(others, l=True) == paths)

    with rt_fixture.isolated_constants():
        scene()
        cmds.createNode('transform', n='follower')
        cmds.parentConstraint('cog_ctrl', 'follower')
        rt_cleanup.remove_rig()
        c.check('a cog that something else follows stays',
                cmds.objExists('cog_ctrl'))

    with rt_fixture.isolated_constants():
        scene()
        cmds.createNode('transform', n='FK_arm_grp', p=rt_fixture.FIXTURE_ROOT)
        rt_cleanup.remove_rig()
        c.check('a group directly under the root moves out',
                cmds.objExists('FK_arm_grp')
                and not cmds.objExists(rt_fixture.FIXTURE_ROOT))
    return c.result()


def test_dashboard_routing(force=False):
    '''
    With the Main Controller on, a tail follows the ALL switch until its
    override flag reads Basectrl, and mode_plug names whichever plug is
    deciding. The L/R pair also records each other as mirror partners.
    '''
    c = _Checks('DASHBOARD ROUTING')
    with rt_fixture.isolated_constants():
        rigs = rt_fixture.build_fixture(('L_tail', 'R_tail'),
                                        main_controller=True, force=force)
        left, right = rigs['L_tail'], rigs['R_tail']
        override = f'{left.cog}.L_tail_override'
        cmds.setAttr(override, 0)
        c.check('Cog: ALL decides', left.mode_plug() == 'cog_ctrl.all_ikfk',
                str(left.mode_plug()))
        left.set_mode('Float')
        right_follows = rig_mode_after(right)
        c.check('writing ALL moves a following tail too',
                right_follows == right.mode_index('Float'), str(right_follows))
        cmds.setAttr(override, 1)
        c.check('Basectrl: the tail switch decides',
                left.mode_plug() == 'cog_ctrl.L_tail_ikfk', str(left.mode_plug()))
        left.set_mode('IK')
        c.check('effective mode follows the tail switch',
                rig_mode_after(left) == left.mode_index('IK'))
        c.check('mirror partners', (left.mirror_partner, right.mirror_partner)
                == (right, left))
        c.check('sides', (left.side, right.side) == ('L', 'R'))
    return c.result()


def rig_mode_after(rig):
    rt_fixture.evaluate()
    return rig.mode()


PAIR = ('L_tail', 'R_tail')
COG = 'cog_ctrl'


def _build_pair(meshes=False):
    '''
    A new rig with two tails in IK. With meshes, each tail also has a bound
    mesh with the tail's own name.
    '''
    # The first build of a session, so that no test reads another's caches
    _forget_builds()
    rt_fixture.build_fixture(
        PAIR, main_controller=True, force=True,
        effects=('stretchy', 'wave', 'curl', 'noise', 'loop'))
    _set_ik()
    for part in PAIR if meshes else ():
        mesh = cmds.polyCylinder(n=part, sy=8, h=20, ax=(0, 0, 1))[0]
        cmds.xform(mesh, ws=True, t=cmds.xform(
            f'BN_{part}_05_jnt', q=True, ws=True, t=True))
        cmds.skinCluster(rt_constants.JOINTS_BN[part], mesh, tsb=True)
        cmds.parent(mesh, 'geometry')


def _forget_builds():
    for name in ('JOINTS_BN', 'JOINTS_FK', 'JOINTS_IK', 'JOINTS_FX'):
        getattr(rt_constants, name).clear()
    rt_constants.LAST_BUILD = dict(
        rigparts=[], root='', joints_pos={}, num_ctrl_fk=None, num_ctrl_ik=None,
        indiv_fk=None, build_mode=None)


def _set_ik():
    '''
    Every tail to IK, through ALL IKFK. A build puts this switch back to its
    default, whichever tails it builds.
    '''
    modes = cmds.attributeQuery('all_ikfk', n=COG, listEnum=True)[0].split(':')
    cmds.setAttr(f'{COG}.all_ikfk', modes.index('IK'))


def _bend(part, angle):
    cmds.setAttr(f'IK_{part}_ik_03_ctrl.rotateX', angle)


def _places(part):
    '''World matrices of a tail's joints and controls, by name.'''
    rt_fixture.evaluate()
    nodes = cmds.ls(f'BN_{part}_*_jnt', f'*{part}*_ctrl', type='transform')
    return {n: cmds.xform(n, q=True, ws=True, m=True) for n in nodes}


def _farthest(before, after):
    '''(largest matrix difference, node) between two _places results.'''
    return max((max(abs(x - y) for x, y in zip(m, after[n])), n)
               for n, m in before.items())


def _settings():
    '''The settings a build of one tail must not change, and the cog.'''
    from rig_tail_cleanup import find_existing_root_grp
    return dict(parts=list(rt_constants.RIGPARTS),
                excluded=list(rt_constants.RIGPARTS_EXCLUDE),
                root=rt_constants.ROOT, top=find_existing_root_grp(),
                cog=sorted(cmds.listAttr(COG, ud=True)))


def test_single_tail(force=False):
    '''
    rig_tail_single on either tail of a pair changes nothing of the rig. The
    L_tail controls are mirrored, which depends on finding R_tail in RIGPARTS.

    A build resets the pose of the tail it builds and the ALL IKFK switch, so
    the test sets both again before it compares.
    '''
    import rig_tail as rt
    c = _Checks('ONE TAIL OF A PAIR')
    with rt_fixture.isolated_constants():
        for part in PAIR:
            for full in (False, True):
                for angle in (0, 25):
                    _build_pair(meshes=True)
                    name = (f"{part}, {'full' if full else 'light'}, "
                            f"{'posed' if angle else 'at rest'}")
                    for p in PAIR:
                        _bend(p, angle)
                    before = {p: _places(p) for p in PAIR}
                    points = {p: cmds.xform(f'{p}.vtx[*]', q=True, ws=True, t=True)
                              for p in PAIR}
                    rig = _settings()
                    rt_constants.FORCE_REBUILD = full
                    try:
                        rt.rig_tail_single(root=part)
                    except RuntimeError as err:
                        c.check(f'{name}: builds', False, str(err).strip())
                        continue
                    c.check(f'{name}: settings, top group and cog', _settings() == rig,
                            str([k for k, v in _settings().items() if v != rig[k]]))
                    if not cmds.objExists(f'{COG}.all_ikfk'):
                        continue
                    _set_ik()
                    _bend(part, angle)
                    for p in PAIR:
                        off, node = _farthest(before[p], _places(p))
                        c.check(f'{name}: {p} stays where it is', off < 0.001,
                                f'{off:.2e} at {node}')
                        now = cmds.xform(f'{p}.vtx[*]', q=True, ws=True, t=True)
                        off = max(abs(x - y) for x, y in zip(points[p], now))
                        c.check(f'{name}: the mesh of {p} too', off < 0.001, f'{off:.2e}')
                    # The Main Controller still drives both tails
                    before = {p: _places(p) for p in PAIR}
                    if c.check(f'{name}: ALL TAILS is there',
                               cmds.objExists(f'{COG}.all_curlZ')):
                        cmds.setAttr(f'{COG}.all_curlZ', 5)
                        for p in PAIR:
                            c.check(f'{name}: ALL TAILS moves {p}',
                                    _farthest(before[p], _places(p))[0] > 0.01)
        cmds.file(new=True, force=True)
    return c.result()


def test_single_settings(force=False):
    '''Which rig parts and names a build of one tail leaves behind.'''
    import rig_tail as rt
    c = _Checks('SETTINGS AFTER A BUILD OF ONE TAIL')

    def left(label, parts, root, excluded=()):
        found = _settings()
        c.check(label, (found['parts'], found['root'], found['top'], found['excluded'])
                == (list(parts), root, root, list(excluded)),
                str({k: v for k, v in found.items() if k != 'cog'}))

    with rt_fixture.isolated_constants():
        rt_fixture.build_fixture(('C_tail',), force=True)
        before = _places('C_tail')
        rt.rig_tail_single(root='C_tail')
        left('one tail: the rig is named after it', ['C_tail'], 'C_tail')
        off, node = _farthest(before, _places('C_tail'))
        c.check('one tail: it stays where it is', off < 0.001, f'{off:.2e} at {node}')

        cmds.file(new=True, force=True)
        _forget_builds()
        rt_constants.RIGPARTS = list(PAIR)
        rt_constants.MAIN_CONTROLLER = True
        for part in PAIR:
            rt_fixture._make_chain(part, 12)
        rt.rig_tail_single(root='L_tail')
        left('no rig yet: the rig is named after the tail', ['L_tail'], 'L_tail')
        c.check('no rig yet: only that tail is built',
                [r.rigname for r in rt_meta.find_rigs('')] == ['L_tail'])
        rt.rig_tail_single(root='R_tail')
        left('a second tail joins the rig', PAIR, 'L_tail')
        c.check('and both are built',
                [r.rigname for r in rt_meta.find_rigs('')] == list(PAIR))

        _build_pair()
        name = rt_fixture.FIXTURE_ROOT
        rt_constants.RIGPARTS_EXCLUDE = ['R_tail']
        rt.rig_tail_single(root='L_tail')
        left('an excluded tail stays excluded', PAIR, name, ['R_tail'])
        rt.rig_tail_single(root='R_tail')
        left('the tail itself is included again', PAIR, name)
        real = rt.rt_connect.connect_rig_tail

        def stop(fk, ik):
            raise RuntimeError('stopped by the test')

        rt.rt_connect.connect_rig_tail = stop
        try:
            rt.rig_tail_single(root='L_tail')
        except RuntimeError as err:
            c.check('the build stopped', str(err) == 'stopped by the test', str(err))
        finally:
            rt.rt_connect.connect_rig_tail = real
        left('a build that stops excludes nothing', PAIR, name)

        # A new session, with the settings of another scene
        _build_pair()
        before = {p: _places(p) for p in PAIR}
        _forget_builds()
        rt_constants.RIGPARTS, rt_constants.ROOT = ['tail_a', 'tail_b'], 'other'
        rt.rig_tail_single(root='L_tail')
        left('a new session takes the parts and name of the rig', PAIR, name)
        _set_ik()
        for p in PAIR:
            off, node = _farthest(before[p], _places(p))
            c.check(f'and {p} stays where it is', off < 0.001, f'{off:.2e} at {node}')
        # A rig from before manifests
        for part in PAIR:
            rt_meta.remove_manifest(part)
        rt_constants.RIGPARTS = list(PAIR)
        rt.rig_tail_single(root='L_tail')
        left('a rig without manifests keeps its parts and name', PAIR, name)
        cmds.file(new=True, force=True)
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
    as shared, and Maya loads shared nodes into the ROOT namespace whatever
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
        # Driven is not enough: with shared nodes the second character's
        # joints ARE driven - by the first character's network, so its tail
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
    next rebuild. The flag cannot be cleared, and a light rebuild reuses
    nodes by name, so without the cleanup's check an old rig would carry
    them through every rebuild and stay unreferenceable twice.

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
    scene. So rig_tail_meta imports only Maya at module level, and only the
    writer functions import anything from rig_tail.
    '''
    c = _Checks('READER CONTAINMENT')
    tree = ast.parse(inspect.getsource(rt_meta))
    writers = {'write_manifest'}
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) \
                else [node.module or '']
            c.check(f'module import {names}',
                    all(n.split('.')[0] == 'maya' for n in names))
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
        'skeleton': test_remove_keeps_skeleton(True),
        'other rigging': test_remove_keeps_other_rigging(True),
        'dashboard': test_dashboard_routing(True),
        'single tail': test_single_tail(True),
        'single settings': test_single_settings(True),
        'references': test_referenced_namespaces(True),
        'isolation': test_reference_isolation(True),
        'migration': test_shared_node_migration(True),
        'containment': test_reader_containment(),
    }
    print('\n=== rig_tail_meta_test ===')
    for name, ok in results.items():
        print(f'  {"PASS" if ok else "FAIL"}  {name}')
    return all(results.values())
