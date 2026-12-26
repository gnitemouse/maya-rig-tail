'''
# rig_tail_removal_test.py
author: Daisy Jane @gnitemouse

Tests that a removal takes all of what it is asked to, and that a build
leaves alone what it isn't building.

USING IT

        import rig_tail_removal_test as t
        t.run_all()

    Every test opens a new scene and builds its own rig, with the chains
    under a skeleton group as Tail Setup leaves them.

Functions:
    run_all: every test, with a summary
    test_build_leaves_standing: a build changes nothing of a built part that
        is excluded or not in RIGPARTS
    test_build_leaves_driven_keys: a build keeps the driven keys it didn't
        make, and leaves none of its own behind
    test_build_leaves_driven_channels: a build leaves a locked or driven
        visibility and switch alone, and finishes
    test_cog_leaves_foreign_attributes: a build and a removal delete the
        cog's Rig Tail attributes by name, and none that look like them
    test_foreign_conditions: a build deletes its own unused condition nodes
        by name, and none that look like them
    test_light_rebuild_same_nodes: light rebuilds leave the nodes that the
        first build made, clear what older builds left, and keep the
        constraints that aren't Rig Tail's
    test_build_moves_its_own: a build moves its chains and their meshes, and
        nothing else at the top level of the scene
    test_remove_part: remove named parts, with others left and as the last
    test_remove_rig_scope: Remove Rig takes parts that aren't in RIGPARTS,
        leaves excluded ones, and doesn't count parts that were never built
    test_no_leftovers: no rig node is left after a full removal
    test_fresh_session: a removal in a new session keeps the pose
    test_overlapping_names: 'tail' beside 'C_tail'
    test_rescue: your joints and groups under the root are kept
    test_other_rigging: other rigging that uses the root, cog and groups is
        left in place and connected
    Checks: collects the results
    Log: collects the log messages
'''

import logging
import os
import re
import tempfile

import maya.cmds as cmds

import rig_tail as rt
import rig_tail_cache as rt_cache
import rig_tail_cleanup as rt_cleanup
import rig_tail_constants as rt_constants
import rig_tail_matchpose_test as rt_matchpose_test
import rig_tail_maya as rt_maya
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
    '''Collects a module's messages while it is attached.'''

    def __init__(self, module=rt_cleanup):
        super().__init__()
        self.module = module

    def __enter__(self):
        self.lines = []
        self.module.logger.addHandler(self)
        return self

    def __exit__(self, *exc):
        self.module.logger.removeHandler(self)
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
    Every node with a part's name, by UUID, with the plugs driving it:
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
    '''Nodes gone and inputs changed between two _state results.'''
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
    '''
    A build changes nothing of a built part that is excluded or not in
    RIGPARTS.
    '''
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


def _drive(plug):
    '''A driven key on plug, its value the driver's. Returns (driver, curve).'''
    name = plug.replace('.', '_')
    cmds.createNode('transform', n=f'{name}_driver')
    driver = f'{name}_driver.translateX'
    for value in (0, 1):
        cmds.setDrivenKeyframe(plug, cd=driver, dv=value, v=value)
    curve = cmds.listConnections(plug, s=True, d=False, scn=True)[0]
    return driver, cmds.ls(curve, uuid=True)[0]


def _follows(plug, driver):
    '''Whether a driven key still moves its channel.'''
    got = []
    for value in (1, 0):
        cmds.setAttr(driver, value)
        got.append(round(cmds.getAttr(plug), 3))
    return got == [1, 0]


def _sdk_curves():
    return set(cmds.ls(type=('animCurveUU', 'animCurveUL', 'animCurveUA',
                             'animCurveTT')) or [])


def test_build_leaves_driven_keys(force=False):
    '''
    A build keeps the driven keys it didn't make, on other rigging and on
    dials, and leaves none of its own behind.
    '''
    c = Checks("A BUILD LEAVES OTHER DRIVEN KEYS ALONE")
    rt_fixture.guard_unsaved(force)
    with rt_fixture.isolated_constants():
        _scene(('A_tail', 'B_tail'))
        fresh = _sdk_curves()

        # Other rigging, one node of it named after a tail. One channel of
        # each type, since each type has its own curve node
        for node in ('wing_jnt', 'A_tail_fur_jnt'):
            cmds.createNode('joint', n=node, p='skeleton')
        other = ['wing_jnt.rotateZ', 'wing_jnt.translateY', 'wing_jnt.scaleX',
                 'A_tail_fur_jnt.rotateZ']
        # The mode switch and the dials, on the cog and on a kept control
        dials = [f'{COG}.A_tail_ikfk', f'{COG}.A_tail_override',
                 f'{COG}.all_stretch', 'A_tail_base_ctrl.curlX']
        driven = {plug: _drive(plug) for plug in other + dials}
        cmds.createNode('animCurveTT', n='wing_timewarp')
        cmds.setKeyframe('wing_timewarp', t=1, v=1)
        theirs = _sdk_curves() - fresh
        c('the driven keys work to begin with',
          all(_follows(p, d) for p, (d, _) in driven.items()))

        def check(name, plugs):
            broken = [p for p in plugs if not _follows(p, driven[p][0])]
            c(f'{name}: every driven key still works', not broken, str(broken))
            c(f'{name}: the time warp curve is there',
              cmds.objExists('wing_timewarp'))
            left = _sdk_curves() - theirs
            c(f'{name}: as many curves of its own as a new rig',
              len(left) == len(fresh), f'{len(left)} not {len(fresh)}')

        for name in ('light rebuild', 'second light rebuild'):
            _build()
            check(name, driven)
        rt_constants.FORCE_REBUILD = True
        _build()
        check('full teardown', driven)
        # Keep Keys off deletes them from the dials of a tail, but the ALL
        # TAILS dials and the Inherit flags belong to the cog
        rt_constants.KEEP_KEYS = False
        _build()
        check('Keep Keys off', other + dials[1:3])
        c('Keep Keys off: the driven keys of the mode and the base dial go',
          not cmds.ls([driven[p][1] for p in (dials[0], dials[3])]))
    return c.ok()


def test_build_leaves_driven_channels(force=False):
    '''
    A build that keeps the controls leaves a visibility or a switch alone
    when it is locked, or driven by anything but keys. It says so, and
    finishes. The toggles on the root it never writes.
    '''
    c = Checks('A BUILD LEAVES DRIVEN CHANNELS ALONE')
    rt_fixture.guard_unsaved(force)
    plugs = ('A_tail_02_ctrl.visibility', 'IK_A_tail_ik_01_ctrl.visibility',
             'root_ctrl.controls', f'{COG}.A_tail_ikfk')
    for name, drive in rt_matchpose_test.STUCK.items():
        with rt_fixture.isolated_constants():
            _scene(('A_tail', 'B_tail'))
            for plug in plugs:
                # Off what the build writes, so that a write would show
                cmds.setAttr(plug, 2 if plug.endswith('_ikfk') else 0)
                drive(plug)
            rt_fixture.evaluate()
            values = {p: cmds.getAttr(p) for p in plugs}
            kept = cmds.ls('A_tail_02_ctrl', uuid=True)
            rt_constants.EFFECTS['noise'] = False
            with Log(rt_maya) as log:
                _build()
            rt_fixture.evaluate()
            c(f'{name}: the controls were kept',
              cmds.ls('A_tail_02_ctrl', uuid=True) == kept)
            got = {p: cmds.getAttr(p) for p in plugs}
            c(f'{name}: every channel holds its value', got == values,
              f'{values} {got}')
            silent = [p for p in plugs if p != 'root_ctrl.controls' and not any(
                p in line and 'leaving it unchanged' in line for line in log.lines)]
            c(f'{name}: a warning names each one', not silent, str(silent))
            c(f'{name}: the rig is whole', all(
                cmds.listConnections(f'{j}.offsetParentMatrix', s=True, d=False)
                for j in _joints('A_tail')))

    with rt_fixture.isolated_constants():
        _scene(('A_tail',))
        for plug in plugs[:3]:
            cmds.setAttr(plug, 0)
        _build()
        c('hidden controls and toggles stay hidden',
          not any(cmds.getAttr(p) for p in plugs[:3]))
        rt_constants.KEEP_KEYS = False
        _build()
        c('with Keep Keys off the controls are shown, and the toggle stays',
          [cmds.getAttr(p) for p in plugs[:3]] == [1, 1, 0])
        cmds.setAttr('BN_A_tail_03_jnt.visibility', 0, lock=True)
        rt_cleanup.remove_rig()
        c('Remove Rig still shows a joint whose visibility was locked',
          cmds.getAttr('BN_A_tail_03_jnt.visibility'))
    return c.ok()


def test_cog_leaves_foreign_attributes(force=False):
    '''
    Attributes of other rigging on the cog, named like Rig Tail's, stay with
    their keys and connections through every build and a removal. Rig Tail's
    own still go when nothing needs them: dials whose effect is off, those
    of older builds, and those of a part deleted by hand.
    '''
    c = Checks("THE COG'S FOREIGN ATTRIBUTES")
    rt_fixture.guard_unsaved(force)
    foreign = ('all_fingers', 'hand_override', 'hand_ikfk_resolved', 'all_waves')

    def held():
        return {a: (cmds.getAttr(f'{COG}.{a}', time=1), cmds.getAttr(f'{COG}.{a}', time=10),
                    cmds.listConnections(f'{COG}.{a}', s=False, d=True, p=True))
                if cmds.attributeQuery(a, n=COG, ex=True) else None for a in foreign}

    def has(attr):
        return cmds.attributeQuery(attr, n=COG, ex=True)

    with rt_fixture.isolated_constants():
        _scene(('A_tail', 'B_tail', 'C_tail'), main_controller=True, effects=ALL_EFFECTS)
        for attr in foreign:
            if attr == 'hand_override':
                # What an autorigger's own switch would look like
                cmds.addAttr(COG, ln=attr, at='enum', en='Off:On', k=True)
            else:
                cmds.addAttr(COG, ln=attr, at='double', k=True)
            cmds.setKeyframe(COG, attribute=attr, t=1, v=0)
            cmds.setKeyframe(COG, attribute=attr, t=10, v=1)
            loc = cmds.spaceLocator(n=f'{attr}_reader')[0]
            cmds.connectAttr(f'{COG}.{attr}', f'{loc}.translateX')
        want = held()
        cmds.addAttr(COG, ln='all_ikfk', at='long', k=True)
        cmds.addAttr(COG, ln='B_tail_ikfk_resolved', at='long')

        rt_constants.EFFECTS['wave'] = False
        _build()
        c('an option off: the foreign ones are untouched', held() == want, str(held()))
        c('its dials go', not has('all_waveX') and not has('all_wave_speed'))
        c('the other dials stay', has('all_noise') and has('all_twist'))
        c("and an older build's go", not has('all_ikfk') and not has('B_tail_ikfk_resolved'))

        cmds.delete(cmds.ls('*C_tail*'))
        rt_constants.RIGPARTS = ['A_tail', 'B_tail']
        c('a part deleted by hand leaves its flag', has('C_tail_override')
          and 'C_tail' not in rt_cache.built_parts())
        _build()
        c('the next build takes it', not has('C_tail_override'))
        c('and leaves the foreign ones', held() == want, str(held()))

        rt_constants.MAIN_CONTROLLER = False
        _build()
        left = [a for a in cmds.listAttr(COG, ud=True) if a not in foreign
                and (a.startswith('all_') or a.endswith('_override'))]
        c('Main Controller off: every dial and flag goes', not left, str(left))
        c('and the foreign ones stay', held() == want, str(held()))

        rt_constants.MAIN_CONTROLLER = True
        _build()
        c('back on: the foreign ones stay', held() == want, str(held()))
        # Something else under the cog, so that a removal keeps the cog
        cmds.parent(cmds.spaceLocator(n='hand_ctrl')[0], COG)
        rt_cleanup.remove_rig()
        c('Remove Rig keeps a cog that other rigging uses', cmds.objExists(COG))
        left = [a for a in cmds.listAttr(COG, ud=True) or [] if a not in foreign]
        c("and takes all of Rig Tail's off it", not left, str(left))
        c('and leaves the foreign ones', held() == want, str(held()))
    return c.ok()


def test_foreign_conditions(force=False):
    '''
    Condition nodes of other rigging, named like the Main Controller's, stay
    connected through every build and a removal. Rig Tail's own still go when
    nothing needs them: those of an effect that is off, of an older build, of
    a part deleted by hand, and all of them without the Main Controller.
    '''
    c = Checks('FOREIGN CONDITION NODES')
    rt_fixture.guard_unsaved(force)
    with rt_fixture.isolated_constants():
        _scene(('A_tail', 'B_tail', 'C_tail'))
        # The second starts with a part's name, but is none of its dials
        foreign = ['hand_override_condition', 'A_tail_lid_override_condition',
                   'hand_ikfk_override_condition']
        cmds.addAttr(COG, ln='hand_ikfk', at='enum', en='FK:IK', k=True)
        for node in foreign:
            cmds.createNode('condition', n=node)
            loc = cmds.spaceLocator(n=f'{node}_reader')[0]
            cmds.connectAttr(f'{COG}.hand_ikfk', f'{node}.firstTerm')
            cmds.connectAttr(f'{node}.outColorR', f'{loc}.translateX')

        def held(nodes=foreign):
            return [n for n in nodes if cmds.objExists(n)
                    and cmds.isConnected(f'{n}.outColorR', f'{n}_reader.translateX')
                    and cmds.isConnected(f'{COG}.hand_ikfk', f'{n}.firstTerm')] == list(nodes)

        def own():
            return [n for n in cmds.ls('*_override_condition') if n not in foreign]

        parts = {n[:6] for n in own()}
        c('every part has its own', parts == {'A_tail', 'B_tail', 'C_tail'}, str(parts))
        cmds.createNode('condition', n='B_tail_ikfk_override_condition')
        rt_constants.EFFECTS['wave'] = False
        _build()
        c('an option off: the foreign ones stay', held())
        c('its own nodes go', own() and not [n for n in own() if '_wave' in n])
        c("and an older build's go", 'B_tail_ikfk_override_condition' not in own())

        kept = 'C_tail_stretch_override_condition'
        cmds.delete([n for n in cmds.ls('*C_tail*') if n != kept and cmds.objExists(n)])
        if not cmds.objExists(kept):
            cmds.createNode('condition', n=kept)
        rt_constants.RIGPARTS = ['A_tail', 'B_tail']
        _build()
        c('those of a part deleted by hand go', kept not in own(), str(own()[:4]))
        c('and the foreign ones stay', held())

        rt_constants.MAIN_CONTROLLER = False
        _build()
        c('Main Controller off: all of its own go', not own(), str(own()[:4]))
        c('and the foreign ones stay', held())
        cmds.parent(cmds.spaceLocator(n='hand_ctrl')[0], COG)
        rt_cleanup.remove_rig()
        c('and through Remove Rig', held(('hand_override_condition',
                                          'hand_ikfk_override_condition')))
    return c.ok()


def test_light_rebuild_same_nodes(force=False):
    '''
    Any number of light rebuilds ends with the nodes that the first build
    made. The extra constraints that older builds left on the control groups
    go, and a constraint that isn't Rig Tail's stays, on a control or beside
    the build's own on a group.
    '''
    c = Checks('LIGHT REBUILDS')
    rt_fixture.guard_unsaved(force)

    def nodes():
        # Maya numbers its conversion nodes through the whole session
        return sorted(re.sub(r'(Conversion)\d+$', r'\1', n) for n in cmds.ls(long=True))

    def differ(a, b):
        return str(sorted(set(a) ^ set(b))[:6] or (len(a), len(b)))

    with rt_fixture.isolated_constants():
        _scene(('A_tail', 'B_tail'))
        ctrl = rt_meta.find_rig('A_tail', '').float_ctrls[1]
        kept = cmds.ls(ctrl, uuid=True)
        want = nodes()
        for _ in range(3):
            _build()
        c('the rebuilds were light', cmds.ls(ctrl, uuid=True) == kept)
        c('no node more or less', nodes() == want, differ(nodes(), want))

        group = 'A_tail_upvec_base_ctrl_grp'
        targets = [cmds.ls(n)[0] for n in cmds.parentConstraint(
            f'{group}_parentConstraint1', q=True, targetList=True)]
        loc = cmds.spaceLocator(n='prop_loc')[0]
        for _ in range(2):
            for plug in [f'{group}.{a}{x}' for a in ('translate', 'rotate') for x in 'XYZ']:
                rt_maya.break_connection(plug)
            cmds.parentConstraint(targets, group, mo=True)
        extra = cmds.listRelatives(group, type='parentConstraint')
        c('extra constraints are there to clear', len(extra) == 3, str(extra))
        # Named as Maya would name it here, but with another target
        spare = cmds.group(em=True, n='spare')
        mine = cmds.parentConstraint(loc, spare)[0]
        cmds.parent(mine, group, shape=False, relative=True)
        mine = cmds.rename(cmds.listRelatives(group, type='parentConstraint')[-1],
                           f'{group}_parentConstraint9')
        on_ctrl = cmds.pointConstraint(loc, 'A_tail_upvec_end_ctrl')[0]
        _build()
        left = cmds.listRelatives(group, type='parentConstraint')
        c('a build clears them', len(left) == 2, str(left))
        c('and keeps the ones that are not its own', mine in left and cmds.objExists(on_ctrl),
          str(left))
        cmds.delete(mine, on_ctrl, loc, spare)
        # The build's own was numbered after the one that is gone now
        _build()
        c('without those, the nodes are the first ones', nodes() == want,
          differ(nodes(), want))
    return c.ok()


def test_build_moves_its_own(force=False):
    '''
    A build moves the chains it builds, the meshes that are skinned to them
    and the ones it is about to bind. Everything else at the top level stays:
    other joints, curves and meshes, the chain of a tail that isn't built,
    and referenced nodes. A second build moves nothing.
    '''
    c = Checks('WHAT A BUILD MOVES')
    rt_fixture.guard_unsaved(force)
    folder = tempfile.mkdtemp()
    path = os.path.join(folder, 'rig_tail_moves_fixture.ma').replace('\\', '/')
    cmds.file(new=True, force=True)
    cmds.polyCube(n='A_tail_02_geo')
    cmds.polyCube(n='hat')
    cmds.createNode('joint', n='hat_jnt')
    cmds.circle(n='hat_ctrl')
    cmds.file(rename=path)
    cmds.file(save=True, type='mayaAscii', force=True)

    def parent(node):
        return (cmds.listRelatives(node, p=True) or [None])[0]

    def cube(name, *joints):
        cmds.polyCube(n=name)
        if joints:
            cmds.skinCluster(joints, name, toSelectedBones=True)

    for bind in (True, False):
        how = f'Bind Geometry {"on" if bind else "off"}'
        with rt_fixture.isolated_constants():
            cmds.file(new=True, force=True)
            for part in ('A_tail', 'B_tail', 'C_tail'):
                rt_fixture._make_chain(part, 12)
            cmds.select(cl=True)
            for name in ('spine_01_jnt', 'spine_02_jnt'):
                cmds.joint(n=name)
            # A tail under another joint: neither of them moves
            cmds.select(cl=True)
            cmds.joint(n='hip_jnt')
            cmds.parent('BN_C_tail_00_jnt', 'hip_jnt')
            cmds.circle(n='arm_ctrl')
            cmds.group(cmds.polyCube(n='A_tail_03_geo')[0], n='props')
            cube('prop')
            cube('body', 'spine_01_jnt', 'spine_02_jnt')
            # Named like a part, but skinned to other joints
            cube('A_tail_04_geo', 'spine_01_jnt', 'spine_02_jnt')
            cube('B_tail_geo', 'BN_B_tail_00_jnt', 'BN_B_tail_01_jnt')
            cube('A_tail_geo')
            cube('skin', 'BN_A_tail_00_jnt', 'BN_A_tail_01_jnt')
            cube('coat', 'spine_02_jnt', 'BN_A_tail_00_jnt')
            cmds.file(path, reference=True, mergeNamespacesOnClash=True, namespace=':')
            want = {n: parent(n) for n in cmds.ls(type=('joint', 'transform'))}
            want.update(BN_A_tail_00_jnt='skeleton', skin='geometry', coat='geometry')
            if bind:
                want['A_tail_geo'] = 'geometry'

            def moved():
                return {n: (p, parent(n)) for n, p in want.items() if parent(n) != p}

            rt_fixture.build_fixture(('A_tail', 'C_tail'), new_scene=False,
                                     bind_geometry=bind)
            c(f'{how}: only its own nodes move', not moved(), str(moved()))
            for mesh in ('A_tail_geo', 'A_tail_02_geo'):
                c(f'{how}: {mesh} is {"" if bind else "not "}bound',
                  bool(rt_maya.find_skincluster(mesh)) == bind)
            # An object that was put in a group stays there
            for node, group in (('prop', 'geometry'), ('spine_01_jnt', 'skeleton'),
                                ('arm_ctrl', 'controls')):
                want[node] = cmds.parent(node, group) and group
            _build()
            c(f'{how}: a second build moves nothing', not moved(), str(moved()))
            # One of its own controls that was moved out goes back in
            ctrl = rt_meta.find_rig('A_tail', '').float_ctrls[0]
            cmds.parent(ctrl, world=True)
            _build()
            ctrl = rt_meta.find_rig('A_tail', '').float_ctrls[0]
            c(f'{how}: a control of its own does not stay outside', parent(ctrl) is not None)
            c(f'{how}: and nothing else moves', not moved(), str(moved()))
            rt_cleanup.remove_rig()
            left = [n for n in want if not cmds.objExists(n)]
            c(f'{how}: a removal deletes none of them', not left, str(left))
    cmds.file(new=True, force=True)
    os.remove(path)
    os.rmdir(folder)
    return c.ok()


def test_remove_part(force=False):
    '''Remove named parts, with others left and as the last.'''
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
    '''
    Remove Rig takes parts that aren't in RIGPARTS, leaves excluded ones, and
    doesn't count parts that were never built.
    '''
    c = Checks('WHAT REMOVE RIG TAKES')
    rt_fixture.guard_unsaved(force)
    with rt_fixture.isolated_constants():
        before = _scene(('A_tail', 'B_tail'))
        rest = REST['B_tail']
        rt_constants.RIGPARTS = ['A_tail']
        # A build must keep the joint list of a built part that isn't listed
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
    '''No rig node is left after a full removal.'''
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
    '''A removal in a new session keeps the pose.'''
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
    '''A tail named 'tail' is kept apart from one named 'C_tail'.'''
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
    '''Your joints and groups under the root are kept.'''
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


def test_other_rigging(force=False):
    '''
    Other rigging that uses the root, cog and groups is left in place and
    connected.
    '''
    c = Checks('OTHER RIGGING IN THE HIERARCHY')
    rt_fixture.guard_unsaved(force)
    parts = ('A_tail', 'B_tail')
    for named in (False, True):
        how = 'one part at a time' if named else 'all at once'
        print(f'  {how}')
        with rt_fixture.isolated_constants():
            before = _scene(parts)
            rest = dict(REST)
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
            before |= set(cmds.ls(others + ('body_ctrl_grp', 'wing_grp'),
                                  dag=True))
            if named:
                for part in parts:
                    rt_cleanup.remove_rig([part])
            else:
                rt_cleanup.remove_rig()
            c('every other node stays where it was',
                    cmds.ls(others, l=True) == paths, str(cmds.ls(others, l=True)))
            c('and stays connected',
                    bool(cmds.listConnections('body_ctrl.translateX', s=True, d=False))
                    and cmds.isConnected(f'{cog}.wing_ikfk', 'FK_wing_jnt.translateX'))
            was = cmds.xform('BN_wing_jnt', q=True, ws=True, t=True)
            cmds.move(0, 5, 0, cog, r=True)
            now = cmds.xform('BN_wing_jnt', q=True, ws=True, t=True)
            c('the cog still carries it', abs(now[1] - was[1] - 5) < 1e-3,
                    f'{was} {now}')
            cmds.move(0, -5, 0, cog, r=True)
            attrs = cmds.listAttr(cog, ud=True)
            c('the cog keeps only the other attribute',
                    attrs == ['wing_ikfk'], str(attrs))
            c('the tails are at rest', all(_near(p, _world(part))
                                           for part, p in rest.items()))
            shared = {root, 'geometry', 'controls', 'rig_systems'}
            left = [n for n in _new_nodes(before) if n not in shared
                    and not cmds.ls(n, type=('nurbsCurve', 'animCurve',
                                             'makeNurbCircle', 'constraint'))]
            c('no part of the tails is left', not left, str(left[:8]))
            curves = [n for n in cmds.ls(type='animCurve') if 'tail' in n]
            c('nor its keys', not curves, str(curves))
            left = {k: v for k, v in rt_cleanup.rig_leftovers(parts).items() if v}
            c('rig_leftovers reports none', not left, str(left))
            rt_constants.RIGPARTS = list(parts)
            _build()
            c('the tails build again', rt_cache.built_parts() == list(parts))
            c('and answer their dials', all(_responds('A_tail').values()),
              str(_responds('A_tail')))
            rt_cleanup.remove_rig()
            c('and come off again', not rt_cache.built_parts()
              and cmds.ls(others, l=True) == paths)

    with rt_fixture.isolated_constants():
        _scene(parts)
        cmds.createNode('transform', n='follower')
        cmds.parentConstraint(COG, 'follower')
        rt_cleanup.remove_rig()
        c('a cog that something else follows stays', cmds.objExists(COG))

    with rt_fixture.isolated_constants():
        _scene(parts)
        cmds.createNode('transform', n='FK_arm_grp', p=rt_fixture.FIXTURE_ROOT)
        rt_cleanup.remove_rig()
        c('a group directly under the root moves out',
          cmds.objExists('FK_arm_grp')
          and not cmds.objExists(rt_fixture.FIXTURE_ROOT))
    return c.ok()


def run_all(force=False):
    '''
    Every test; True when all passed.

    Arguments
        force (bool): Discard unsaved changes in the open scene
    '''
    rt_fixture.guard_unsaved(force)
    results = {t.__name__: t(force=True) for t in (
        test_build_leaves_standing, test_build_leaves_driven_keys,
        test_build_leaves_driven_channels,
        test_cog_leaves_foreign_attributes, test_foreign_conditions,
        test_light_rebuild_same_nodes, test_build_moves_its_own,
        test_remove_part,
        test_remove_rig_scope, test_no_leftovers, test_fresh_session,
        test_overlapping_names, test_rescue, test_other_rigging)}
    print('\n=== REMOVAL TEST SUMMARY ===')
    for name, ok in results.items():
        print(f'  {"PASS" if ok else "FAIL"}  {name}')
    return all(results.values())
