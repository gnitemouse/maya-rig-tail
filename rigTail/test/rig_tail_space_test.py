'''
# rig_tail_space_test.py
author: Daisy Jane @gnitemouse

The specification for space switching: what rig_tail_space must build,
follow and hold.

A space switch lets a control follow something other than its rig parent:
the base control can stay with the cog or let go of it, and the tip of a
tail can be planted in the world while the body moves on. The build gives
each space control an enum choosing what its group hangs from, through the
group's offsetParentMatrix (see rig_tail_space). Switching that enum raw makes the
control jump to wherever it would sit in the new space, so the runtime
switch holds it where it is: the control's world matrix is captured, the
space written, and the control put back through its own channels, as one
undo step. That is matchpose's promise for one control, and it reuses
matchpose's writing.

WHICH CONTROLS, WHICH SPACES

    The base control           Cog (default), Root, World
    The SplineIK top control   Spline (default), Base, Cog, Root, World
    The last IK control        IK (default), Base, Cog, Root, World
    The last Float control     Base (default), Cog, Root, World

    Each space is named after what it follows, the default first: what
    the control's group hangs from in the hierarchy. SPACES_EXTRA appends
    nodes outside the rig (a body's hip joint), named by their short name.
    World is the scene's world.

    The manifest lists the space controls (RigPart.space_ctrls). The space
    names live on each control's enum, so a reader never needs the build.

WHAT IS HELD

    The rig at rest stands still whichever space a control is in: the
    space offsets are measured at rest, every space agrees there.
    A control in a space follows exactly what that space follows and not
    what it does not: a Root-space control ignores the cog, a World-space
    one ignores the root too. switch_space keeps the control's world
    matrix, and so every joint, to POS_TOL and ROT_TOL, from any space to
    any other, with the root, cog and base moved and the controls posed.
    A Float control cannot turn, so it is held by position; its joints are
    still held to tolerance.

    A rebuild keeps the switch: its nodes, offsets and the animator's
    choice of space survive a light rebuild, and SPACES_EXTRA added later
    reaches the controls on the next one.

    Pose matching keeps working with a control out of its default space:
    SplineIK to Float and back, with the top control in World and the cog
    moved, stays exact, and so does IK with its last control in World. The
    match leaves the space as it was, and the control still ignores the cog.

TOLERANCES

    POS_TOL    1e-3 scene units   joint and control world positions
    ROT_TOL    0.01 degrees       joint and control world orientations

Usage:
    import rig_tail_space_test as rt_space_test
    rt_space_test.run_all()                 # every test (new scene each)
    rt_space_test.test_spaces_built()
    rt_space_test.test_rest()               # no pop on a raw switch at rest
    rt_space_test.test_follow()             # each space follows what it should
    rt_space_test.test_switch_holds()       # switch_space keeps the pose
    rt_space_test.test_undo_and_keys()
    rt_space_test.test_targets()            # what switch_space acts on
    rt_space_test.test_extra_space()        # SPACES_EXTRA, light rebuild
    rt_space_test.test_rebuild_keeps()
    rt_space_test.test_matchpose_in_space()
    rt_space_test.test_referenced()
    rt_space_test.test_reader_containment()

Headless:
    mayapy -c "import rig_tail_space_test as t; t.run_all()"

Functions:
    run_all: every test, each in a new scene
    test_*: one per behaviour above, as listed under Usage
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
    '''The module under test, or None while it does not exist.'''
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
    '''Root, cog and base each moved and turned, at random.'''
    rng = random.Random(seed)
    for name, node in _movers(rig).items():
        if name in ROW_MOVERS:
            continue
        cmds.xform(node, t=[rng.uniform(-2, 2) for _ in range(3)],
                   ro=[rng.uniform(-30, 30) for _ in range(3)])


def _jitter(rig, seed):
    '''Every IK-family control moved a little, so nothing sits at rest.'''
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
        c.check('an FK-only-era manifest reads no space controls',
                _no_space_attr_reads_empty(rig))
    return c.result()


def _no_space_attr_reads_empty(rig):
    '''A manifest without the spaceCtrls attribute answers [].'''
    cmds.deleteAttr(f'{rig.node}.spaceCtrls')
    try:
        return rig.space_ctrls == []
    finally:
        cmds.addAttr(rig.node, ln='spaceCtrls', at='message', multi=True,
                     indexMatters=True)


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


def test_targets(force=False):
    '''
    switch_space acts on the space controls a target names: a selected
    space control, every space control of a tail named whole, and nothing
    for a control without a switch. A space a control lacks is refused.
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
    A node named in SPACES_EXTRA becomes a space of every space control
    on the next build, a light rebuild included, and the control follows
    it there.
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

        # The multMatrix nodes hold the offsets; the choice is remade with
        # the group, whose offsetParentMatrix every build resets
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
    moved, matching to Float and back stays exact, with the stretch dial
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
        cmds.file(new=True, force=True)
    try:
        os.remove(path)
    except OSError:
        pass
    return c.result()


def test_reader_containment():
    '''
    The runtime half runs in an animator's session: at module level and in
    every function but the build half's, rig_tail_space imports Maya, the
    standard library, rig_tail_meta and rig_tail_matchpose only.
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
        'built': test_spaces_built(True),
        'rest': test_rest(True),
        'follow': test_follow(True),
        'switch holds': test_switch_holds(True),
        'undo and keys': test_undo_and_keys(True),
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
