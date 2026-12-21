'''
# rig_tail_removal_test.py
author: Daisy Jane @gnitemouse

Tests that a removal takes the whole of what it is asked to and that a
build leaves alone what it is not building. Each opens a NEW SCENE and
builds the fixture (rig_tail_test_fixture), with the chains under a
skeleton group as Setup leaves them:

    import rig_tail_removal_test as t
    t.run_all()                    # everything, headless or in the GUI

Functions:
    run_all: every test below
    test_build_leaves_standing: a build changes nothing of a built part that
        is excluded or no longer listed
    test_remove_part: Remove on named parts, beside others and as the last
    test_remove_rig_scope: Remove Rig takes unlisted parts, leaves excluded
        ones, and does not count a part that was never built
    test_no_leftovers: partial then full removal leaves no rig node
    test_fresh_session: a removal with empty joint caches keeps the pose
    test_overlapping_names: 'tail' beside 'C_tail'
    test_rescue: joints and groups directly under the root outlive it
'''

import logging

import maya.cmds as cmds

import rig_tail as rt
import rig_tail_cache as rt_cache
import rig_tail_cleanup as rt_cleanup
import rig_tail_constants as rt_constants
import rig_tail_meta as rt_meta
import rig_tail_restpose as rt_restpose
import rig_tail_test_fixture as rt_fixture

COG = 'cog_ctrl'
ALL_EFFECTS = ('stretchy', 'wave', 'curl', 'noise', 'loop')
# Each part's joints as _scene made them. Not measured on the built rig,
# which sits slightly off the rest pose it was built from
REST = {}
# Maya makes these once per scene, on the first IK handle
SOLVERS = {'ikSCsolver', 'ikRPsolver', 'ikSplineSolver', 'hikSolver'}


class Checks(object):
    '''Prints each check as it comes and remembers the failures.'''

    def __init__(self, title):
        self.failed = []
        print(f'\n=== {title} ===\n')

    def __call__(self, label, ok, detail=''):
        if not ok:
            self.failed.append(label)
        print(f'  {"PASS" if ok else "FAIL"}  {label}'
              + (f'  ({detail})' if detail and not ok else ''))
        return ok

    def ok(self):
        print(f'\n  {"all passed" if not self.failed else self.failed}')
        return not self.failed


class Log(logging.Handler):
    '''Collects the cleanup module's messages while it is attached.'''

    def __enter__(self):
        self.lines = []
        rt_cleanup.logger.addHandler(self)
        return self

    def __exit__(self, *exc):
        rt_cleanup.logger.removeHandler(self)
        return False

    def emit(self, record):
        self.lines.append(record.getMessage())


# HELPERS ==============================================================

def _scene(parts, chains=None, grouped=True, **kwargs):
    '''
    New scene, chains under root|skeleton, build.

    Arguments
        parts (tuple): Rig parts to list and build
        chains (tuple): Parts to make chains for, defaulting to parts
        grouped (bool): False to leave the chains directly under the root

    Return
        set: the nodes before the build
    '''
    cmds.file(new=True, force=True)
    roots = [rt_fixture._make_chain(p, 12) for p in chains or parts]
    if grouped:
        roots = cmds.group(roots, n='skeleton')
    cmds.group(roots, n=rt_fixture.FIXTURE_ROOT)
    before = set(cmds.ls())
    REST.clear()
    REST.update({p: _world(p) for p in chains or parts})
    kwargs.setdefault('main_controller', True)
    kwargs.setdefault('effects', ALL_EFFECTS)
    rt_fixture.build_fixture(tuple(parts), new_scene=False, **kwargs)
    return before


def _build():
    rt.rig_tail_multiple(root=rt_fixture.FIXTURE_ROOT, fk=True, ik=True)


def _joints(part):
    return [f'BN_{part}_{i:02d}_jnt' for i in range(11)]


def _world(part):
    rt_fixture.evaluate()
    return [cmds.xform(j, q=True, ws=True, m=True) for j in _joints(part)]


def _stored_rest(part):
    '''The rest pose a built part records on its joints.'''
    return [cmds.getAttr(f'{j}.{rt_restpose.REST_ATTR}') for j in _joints(part)]


def _apart(a, b):
    worst = rt_fixture.compare_matrices(a, b)
    return max(worst['pos'], worst['rot'])


def _near(a, b, tol=1e-3):
    return len(a) == len(b) and _apart(a, b) < tol


def _new_nodes(before):
    return sorted(set(cmds.ls()) - before - SOLVERS)


def _state(part):
    '''
    Every node carrying a part's name by UUID, with the plugs driving it:
    what a build that leaves the part alone must not change.
    '''
    state = {}
    for node in cmds.ls(f'*{part}*'):
        # The BN joints' own parent and the manifest's lists are the part's
        conns = cmds.listConnections(node, s=True, d=False, p=True, c=True) or []
        state[cmds.ls(node, uuid=True)[0]] = (
            node, sorted(zip(conns[::2], conns[1::2])))
    return state


def _lost(before, after):
    '''Nodes gone and inputs changed between two _state answers.'''
    gone = [node for uid, (node, _) in before.items() if uid not in after]
    cut = [(node, set(conns) - set(after[uid][1]))
           for uid, (node, conns) in before.items()
           if uid in after and set(conns) - set(after[uid][1])]
    return gone, cut


def _plain(part):
    '''Whether a part's joints are driven by nothing.'''
    return not any(cmds.listConnections(f'{j}.{a}', s=True, d=False)
                   for j in _joints(part)
                   for a in ('offsetParentMatrix', 't', 'r', 's'))


def _responds(part):
    '''
    The dials that still move a part: its FK falloff, each mode, and the
    ALL TAILS and own-dial sides of its Inherit flag.
    '''
    switch, flag = f'{COG}.{part}_ikfk', f'{COG}.{part}_override'
    fk = rt_constants.IKFK_MODES.index('FK')
    was = cmds.getAttr(switch), cmds.getAttr(flag)
    out = {}

    def moves(plug, value):
        rest, before = _world(part), cmds.getAttr(plug)
        cmds.setAttr(plug, value)
        apart = _apart(rest, _world(part))
        cmds.setAttr(plug, before)
        return apart > 0.01

    cmds.setAttr(switch, fk)
    out['fk falloff'] = moves(f'{part}_02_ctrl.rotateZ', 30)
    cmds.setAttr(f'{part}_02_ctrl.rotateZ', 30)
    out['mode switch'] = moves(switch, 0)
    cmds.setAttr(f'{part}_02_ctrl.rotateZ', 0)
    cmds.setAttr(flag, 0)
    out['inherits from the cog'] = moves(f'{COG}.all_curlZ', 5)
    cmds.setAttr(flag, 1)
    out['its own dial'] = moves(f'{part}_base_ctrl.curlZ', 5)
    cmds.setAttr(switch, was[0])
    cmds.setAttr(flag, was[1])
    return out


# TESTS ================================================================

def test_build_leaves_standing(force=False):
    c = Checks('A BUILD LEAVES STANDING PARTS ALONE')
    rt_fixture.guard_unsaved(force)

    def unlist():
        rt_constants.RIGPARTS = ['A_tail', 'C_tail']

    def exclude():
        rt_constants.RIGPARTS_EXCLUDE = ['B_tail']

    def unlist_to_one():
        rt_constants.RIGPARTS = ['A_tail']
        rt_constants.RIGPARTS_EXCLUDE = []

    def dashboard_off():
        unlist()
        rt_constants.MAIN_CONTROLLER = False

    def effects_off():
        unlist()
        for key in rt_constants.EFFECTS:
            rt_constants.EFFECTS[key] = key == 'stretchy'

    def forced():
        unlist()
        rt_constants.FORCE_REBUILD = True

    for change in (unlist, exclude, unlist_to_one, dashboard_off, effects_off,
                   forced):
        name = change.__name__
        with rt_fixture.isolated_constants():
            _scene(('A_tail', 'B_tail', 'C_tail'))
            cmds.setAttr(f'{COG}.B_tail_override', 1)
            cmds.setAttr('B_tail_base_ctrl.stretch', 2)
            cmds.setAttr('B_tail_base_ctrl.curlX', 3)
            responds = _responds('B_tail')
            c(f'{name}: every dial moves the part to begin with',
              all(responds.values()), str(responds))
            state, pose = _state('B_tail'), _world('B_tail')
            change()
            _build()
            _build()
            gone, cut = _lost(state, _state('B_tail'))
            c(f'{name}: no node of the part goes', not gone, str(gone[:6]))
            c(f'{name}: no input of the part is cut', not cut, str(cut[:3]))
            c(f'{name}: the pose holds', _near(pose, _world('B_tail'), 1e-4),
              str(_apart(pose, _world('B_tail'))))
            c(f'{name}: its Inherit setting holds',
              cmds.getAttr(f'{COG}.B_tail_override') == 1)
            responds = _responds('B_tail')
            c(f'{name}: every dial still moves it', all(responds.values()),
              str(responds))

    with rt_fixture.isolated_constants():
        _scene(('A_tail', 'B_tail', 'C_tail'))
        rest = REST['B_tail']
        rt_constants.RIGPARTS = ['A_tail', 'C_tail']
        _build()
        rt_constants.NUM_CTRL_IK = 6
        _build()
        rt_cache.add_part('B_tail')
        _build()
        c('listed again, the part is rebuilt with the settings of now',
          len(rt_meta.find_rig('B_tail', '').spline_ctrls)
          == len(rt_meta.find_rig('A_tail', '').spline_ctrls))
        c('from the same rest pose', _near(rest, _stored_rest('B_tail')),
          str(_apart(rest, _stored_rest('B_tail'))))
        responds = _responds('B_tail')
        c('and every dial moves it', all(responds.values()), str(responds))
    return c.ok()


def test_remove_part(force=False):
    c = Checks('REMOVE NAMED PARTS')
    rt_fixture.guard_unsaved(force)
    with rt_fixture.isolated_constants():
        before = _scene(('A_tail', 'B_tail', 'C_tail'))
        rest = REST['B_tail']
        others = {p: _state(p) for p in ('A_tail', 'C_tail')}
        fk = rt_constants.IKFK_MODES.index('FK')
        cmds.setAttr(f'{COG}.B_tail_ikfk', fk)
        cmds.setAttr('B_tail_02_ctrl.rotateZ', 30)
        cmds.setKeyframe(COG, attribute='B_tail_ikfk', t=1, v=fk)
        cmds.setKeyframe('B_tail_02_ctrl', attribute='rotateZ', t=1, v=30)
        c('posed before the removal', _apart(rest, _world('B_tail')) > 1)

        c('reports a removal', rt_cleanup.remove_rig(['B_tail']))
        c('the skeleton is back at rest', _near(rest, _world('B_tail')),
          str(_apart(rest, _world('B_tail'))))
        c('as plain joints', _plain('B_tail'))
        left = [n for n in _new_nodes(before) if 'B_tail' in n]
        c('no node of the part is left', not left, str(left[:8]))
        attrs = [a for a in cmds.listAttr(COG, ud=True) if 'B_tail' in a]
        c('nor any cog attribute', not attrs, str(attrs))
        c('it is off the roster', rt_constants.RIGPARTS == ['A_tail', 'C_tail'],
          str(rt_constants.RIGPARTS))
        for part, state in others.items():
            gone, cut = _lost(state, _state(part))
            c(f'{part} is untouched', not gone and not cut,
              f'{gone[:4]} {cut[:3]}')
        _build()
        c('a build does not bring it back', rt_cache.built_parts()
          == ['A_tail', 'C_tail'], str(rt_cache.built_parts()))

        rt_cache.add_part('B_tail')
        _build()
        c('added again, it builds from the same rest pose',
          'B_tail' in rt_cache.built_parts()
          and _near(rest, _stored_rest('B_tail')))

        rt_constants.RIGPARTS_EXCLUDE = ['B_tail']
        rt_cleanup.remove_rig(['A_tail', 'B_tail', 'C_tail'])
        c('removing every part takes the hierarchy',
          not cmds.objExists(rt_fixture.FIXTURE_ROOT) and not cmds.objExists(COG))
        c('and empties the roster', rt_constants.RIGPARTS == []
          and rt_constants.RIGPARTS_EXCLUDE == [])
        c('leaving no rig node', not _new_nodes(before),
          str(_new_nodes(before)[:8]))
        c('and the skeletons', _near(rest, _world('B_tail')))
    return c.ok()


def test_remove_rig_scope(force=False):
    c = Checks('WHAT REMOVE RIG TAKES')
    rt_fixture.guard_unsaved(force)
    with rt_fixture.isolated_constants():
        before = _scene(('A_tail', 'B_tail'))
        rest = REST['B_tail']
        rt_constants.RIGPARTS = ['A_tail']
        # The build is what used to drop the unlisted part's joint list
        _build()
        c('an unlisted built part is in scope',
          rt_cleanup.removal_scope() == (['A_tail', 'B_tail'], []),
          str(rt_cleanup.removal_scope()))
        rt_cleanup.remove_rig()
        c('Remove Rig takes it', not _new_nodes(before),
          str(_new_nodes(before)[:8]))
        c('and restores its skeleton', _near(rest, _world('B_tail'))
          and _plain('B_tail'), str(_apart(rest, _world('B_tail'))))
        c('the listed part stays listed', rt_constants.RIGPARTS == ['A_tail'])

    with rt_fixture.isolated_constants():
        before = _scene(('A_tail',), chains=('A_tail', 'B_tail'))
        rest = REST['B_tail']
        rt_constants.RIGPARTS = ['A_tail', 'B_tail']
        rt_constants.RIGPARTS_EXCLUDE = ['B_tail']
        _build()
        c('an excluded part never built does not count as built',
          rt_cleanup.removal_scope() == (['A_tail'], []),
          str(rt_cleanup.removal_scope()))
        with Log() as log:
            rt_cleanup.remove_rig()
        c('so the hierarchy goes', not _new_nodes(before),
          str(_new_nodes(before)[:8]))
        c("and the unbuilt part's skeleton stays", _near(rest, _world('B_tail')))
        c('the log counts the joints kept',
          any('(11 skeleton joints kept)' in line for line in log.lines),
          str(log.lines[-2:]))

    with rt_fixture.isolated_constants():
        _scene(('A_tail', 'B_tail'))
        rt_constants.RIGPARTS_EXCLUDE = ['B_tail']
        state = _state('B_tail')
        rt_cleanup.remove_rig()
        gone, cut = _lost(state, _state('B_tail'))
        c('an excluded built part keeps its rig', not gone and not cut
          and cmds.objExists(COG), f'{gone[:4]} {cut[:3]}')
        c("an autorigger's base control is not a built part",
          cmds.createNode('transform', n='arm_base_ctrl')
          and rt_cache.built_parts() == ['B_tail'], str(rt_cache.built_parts()))
    return c.ok()


def test_no_leftovers(force=False):
    c = Checks('PARTIAL THEN FULL REMOVAL')
    rt_fixture.guard_unsaved(force)
    with rt_fixture.isolated_constants():
        before = _scene(('A_tail', 'B_tail', 'C_tail'))
        rt_constants.RIGPARTS_EXCLUDE = ['B_tail']
        rt_cleanup.remove_rig()
        left = [n for n in _new_nodes(before) if 'A_tail' in n or 'C_tail' in n]
        c('the partial removal leaves no node of its parts', not left,
          str(left[:8]))
        rt_constants.RIGPARTS_EXCLUDE = []
        rt_cleanup.remove_rig()
        c('the full one leaves no rig node', not _new_nodes(before),
          str(_new_nodes(before)[:8]))
    return c.ok()


def test_fresh_session(force=False):
    c = Checks('REMOVAL IN A SESSION THAT NEVER BUILT')
    rt_fixture.guard_unsaved(force)
    for manifest in (True, False):
        how = 'with a manifest' if manifest else 'without a manifest'
        with rt_fixture.isolated_constants():
            before = _scene(('A_tail', 'B_tail'))
            rest = dict(REST)
            for cache in (rt_constants.JOINTS_BN, rt_constants.JOINTS_FK,
                          rt_constants.JOINTS_IK, rt_constants.JOINTS_FX):
                cache.clear()
            rt_constants.RIGPARTS = ['A_tail']
            if not manifest:
                for part in rest:
                    rt_meta.remove_manifest(part)
            rt_cleanup.remove_rig()
            for part, pose in rest.items():
                c(f'{part} keeps its shape {how}', _near(pose, _world(part)),
                  str(_apart(pose, _world(part))))
            c(f'nothing is left {how}', not _new_nodes(before),
              str(_new_nodes(before)[:8]))
    return c.ok()


def test_overlapping_names(force=False):
    c = Checks("'tail' BESIDE 'C_tail'")
    rt_fixture.guard_unsaved(force)
    with rt_fixture.isolated_constants():
        _scene(('tail', 'C_tail'))
        rt_constants.RIGPARTS = ['tail']
        state = _state('C_tail')
        _build()
        gone, cut = _lost(state, _state('C_tail'))
        c("building 'tail' leaves an unlisted 'C_tail' alone",
          not gone and not cut, f'{gone[:4]} {cut[:3]}')
        state = _state('C_tail')
        rt_cleanup.remove_rig(['tail'])
        gone, cut = _lost(state, _state('C_tail'))
        c("so does removing 'tail'", not gone and not cut,
          f'{gone[:4]} {cut[:3]}')
    return c.ok()


def test_rescue(force=False):
    c = Checks('WHAT OUTLIVES THE ROOT GROUP')
    rt_fixture.guard_unsaved(force)
    with rt_fixture.isolated_constants():
        _scene(('A_tail', 'B_tail'), grouped=False)
        cmds.parent(cmds.polyCube(n='prop')[0], rt_fixture.FIXTURE_ROOT)
        cmds.parent('BN_B_tail_00_jnt', COG)
        with Log() as log:
            rt_cleanup.remove_rig()
        c('the root group is gone', not cmds.objExists(rt_fixture.FIXTURE_ROOT))
        c('a chain directly under it is kept', cmds.objExists('BN_A_tail_10_jnt'))
        c('so is one under a control', cmds.objExists('BN_B_tail_10_jnt'))
        c('and a mesh the build never placed', cmds.objExists('prop'))
        c('the log counts every joint',
          any('(22 skeleton joints kept)' in line for line in log.lines),
          str(log.lines[-2:]))
    return c.ok()


def run_all(force=False):
    '''
    Every test; True when all passed.

    Arguments
        force (bool): Discard unsaved changes in the open scene
    '''
    rt_fixture.guard_unsaved(force)
    results = {t.__name__: t(force=True) for t in (
        test_build_leaves_standing, test_remove_part, test_remove_rig_scope,
        test_no_leftovers, test_fresh_session, test_overlapping_names,
        test_rescue)}
    print('\n=== REMOVAL TEST SUMMARY ===')
    for name, ok in results.items():
        print(f'  {"PASS" if ok else "FAIL"}  {name}')
    return all(results.values())
