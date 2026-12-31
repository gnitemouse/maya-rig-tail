'''
# rig_tail_undo_test.py
author: Daisy Jane @gnitemouse

Tests that one undo takes back a whole click in Joint Chain Builder, Tail
Setup and Tail Builder.

USING IT

        import rig_tail_undo_test as rt_undo_test
        rt_undo_test.run_all()     # in Maya
        rt_undo_test.main()        # with mayapy, without the Maya window

    Every test opens a new scene, presses the window's own button, undoes
    once, and compares the scene with an export from before the click.
    Counting undo steps isn't enough. A build can be one step and its undo
    can still stop partway.

    If the open scene in Maya has unsaved changes, a test stops, unless you
    pass force=True.

Functions:
    run_all: every test, with a summary
    main: start Maya without its window, and run every test
    test_chain: Build Joints on several chains, and Rename Chain
    test_setup: Run Setup and Roll Chain on tails with skinned meshes
    test_build: a first build, a rebuild, Force Rebuild and Remove Rig
'''

import os
import re
import tempfile

import rig_tail_ui_sync_test as rt_ui_sync_test

PARTS = ('L_tail', 'R_tail')

# What a constraint or blend last evaluated, saved with it. The plug is
# driven, so the stored value is replaced on the next evaluation
EVALUATED = re.compile(r'"\.(tg\[\d+\]\.tw|tgt\[\d+\]\.wgt|lr)"')
NUMBER = re.compile(r'-?\d+\.?\d*(?:[eE][-+]?\d+)?')


def _state():
    '''
    The scene as {node: statements} from an ASCII export: nodes with their
    UUIDs, attributes, values, flags and connections.
    '''
    import maya.cmds as cmds
    fd, path = tempfile.mkstemp(suffix='.ma', prefix='rt_undo_')
    os.close(fd)
    try:
        cmds.file(path, exportAll=True, type='mayaAscii', force=True)
        with open(path, encoding='utf-8', errors='replace') as f:
            text = f.read()
    finally:
        os.remove(path)

    state, node = {'connections': set()}, None
    for line in re.split(r';\r?\n', text):
        line = ' '.join(line.split())
        if line.startswith('createNode'):
            node = line
            state[node] = set()
        elif line.startswith('select'):
            # Maya's own nodes, such as the IK system a first build adds to
            node = None
        elif line.startswith('connectAttr'):
            state['connections'].add(line)
        elif node and line.startswith(('setAttr', 'addAttr', 'rename')):
            line = _comparable(line)
            if line:
                state[node].add(line)
    return state


def _comparable(line):
    '''A statement with its float noise rounded off, or None for one that
    says nothing: an evaluated value, or a channel at zero.'''
    if line.startswith('rename'):
        return line
    if EVALUATED.search(line):
        return None
    head, quote, values = line.rpartition('" ')
    if not quote:
        return line
    values = NUMBER.sub(lambda m: f'{round(float(m.group()), 5) + 0.0:g}', values)
    flagged = re.search(r' -(k|l|cb) ', head)
    if line.startswith('setAttr') and not flagged and set(values.split()) == {'0'}:
        return None
    return head + quote + values


def _difference(before, after):
    '''The first few nodes and statements that differ, or an empty string.'''
    found = [f'missing {n}' for n in before if n not in after]
    found += [f'left behind {n}' for n in after if n not in before]
    for node in before:
        changed = before[node] ^ after.get(node, before[node])
        if changed:
            found.append(f'{node}: {sorted(changed)[0]}')
    return f'{len(found)} differences: ' + '; '.join(found[:4]) if found else ''


def _undo_click(t, label, click):
    '''Press a button and check that one undo brings the scene back.'''
    import maya.cmds as cmds
    cmds.undoInfo(state=True, infinity=True)
    before = _state()
    click()
    t.check(f'{label}: the click changed the scene',
            bool(_difference(before, _state())))
    cmds.undo()
    difference = _difference(before, _state())
    t.check(f'{label}: one undo restores the scene', not difference, difference)


def _scene(s, parts=PARTS, skinned=False):
    '''New scene with a chain and a mesh per part, listed in the roster.'''
    import maya.cmds as cmds
    import rig_tail_test_fixture as rt_fixture
    cmds.file(new=True, force=True)
    for part in parts:
        rt_fixture._make_chain(part, 12)
        joints = cmds.ls(f'BN_{part}_*_jnt')
        mesh = cmds.polyCylinder(n=f'{part}_geo', h=20, sy=20, ch=False)[0]
        cmds.matchTransform(mesh, joints[5])
        if skinned:
            cmds.skinCluster(joints, mesh, toSelectedBones=True)
    cmds.group([f'BN_{p}_00_jnt' for p in parts], n=rt_fixture.FIXTURE_ROOT)
    cmds.group([f'{p}_geo' for p in parts], n='geometry')
    s.c.RIGPARTS, s.c.RIGPARTS_EXCLUDE = list(parts), []
    s.c.ROOT = rt_fixture.FIXTURE_ROOT


def _session(force=False):
    '''
    A window session whose question boxes click Yes.

    Arguments
        force (bool): Discard unsaved changes in the open scene, which the
            test is about to replace
    '''
    s = rt_ui_sync_test._Session()

    class Session(object):
        def __enter__(self):
            import rig_tail_test_fixture as rt_fixture
            rt_fixture.guard_unsaved(force)
            s.__enter__()
            import rig_tail_build_ui as rt_build_ui
            self.ask, rt_build_ui.ask = rt_build_ui.ask, lambda *a, **k: 'Yes'
            return s

        def __exit__(self, *exc):
            import maya.cmds as cmds
            import rig_tail_build_ui as rt_build_ui
            rt_build_ui.ask = self.ask
            cmds.file(new=True, force=True)
            return s.__exit__(*exc)
    return Session()


def test_chain(force=False):
    '''
    Build Joints on several chains, one of them unknown. A click that
    builds nothing adds no undo. Then Rename Chain (_rename_clicks).
    '''
    t = rt_ui_sync_test._Checks('ONE UNDO: JOINT CHAIN BUILDER')
    import maya.cmds as cmds
    import rig_tail_chain_build_ui as rt_chain_build_ui
    with _session(force) as s:
        _scene(s)
        window = rt_chain_build_ui.JointChainBuilderUI()
        window.show()
        try:
            for label, names, count in (('grow', PARTS, 16), ('shrink', PARTS, 8),
                                        ('one unknown name', ('L_tail', 'nope', 'R_tail'), 9)):
                window.txt_chain.setText(', '.join(names))
                window.spn_count.setValue(count)
                _undo_click(t, label, window.btn_build.click)

            cmds.createNode('transform', n='last_step')
            window.txt_chain.setText('nope')
            window.btn_build.click()
            cmds.undo()
            t.check('a click that builds nothing adds no undo',
                    not cmds.objExists('last_step'))

            _rename_clicks(t, window)
        finally:
            window.close()
            window.deleteLater()
    return t.result()


def _rename_clicks(t, window):
    '''
    Rename Chain on a chain that follows the template, and on one with
    names of its own: Rename is one undo, Cancel changes nothing, and the
    template chain is renamed without a question.
    '''
    import maya.cmds as cmds
    from rig_tail_qt import QtWidgets
    dialog = QtWidgets.QInputDialog
    get_text = dialog.getText
    asked = []

    def answer(reply):
        def confirm(root, rigname):
            asked.append(rigname)
            return reply
        window._confirm_template_rename = confirm

    def rename(chain, rigname):
        dialog.getText = staticmethod(lambda *a, **k: (rigname, True))
        window.txt_chain.setText(chain)
        window._roots.clear()
        window.btn_rename.click()

    cmds.select(clear=True)
    bones = [cmds.joint(n=f'tentacle_bone_{i + 1:02}', p=(8, i * 2, 0))
             for i in range(5)]
    cmds.select(clear=True)
    try:
        answer(False)
        before = _state()
        rename(bones[0], 'tentacleOld')
        t.check('Cancel on names of their own changes nothing',
                not _difference(before, _state()),
                _difference(before, _state()))
        t.check('and the window asked', asked == ['tentacleOld'], str(asked))

        answer(True)
        _undo_click(t, 'Rename on names of their own',
                    lambda: rename(bones[0], 'tentacleOld'))

        del asked[:]
        _undo_click(t, 'Rename on a template chain',
                    lambda: rename('L_tail', 'L_tailOld'))
        t.check('a template chain is renamed without a question', not asked,
                str(asked))
    finally:
        dialog.getText = get_text
        del window._confirm_template_rename

def test_setup(force=False):
    '''Run Setup with the skin kept and unbound, and Roll Chain on two chains.'''
    t = rt_ui_sync_test._Checks('ONE UNDO: TAIL SETUP')
    import rig_tail_setup_ui as rt_setup_ui
    with _session(force) as s:
        s.c.ORIENT_JOINTS = s.c.MIRROR_ORIENT = s.c.MIRROR_JOINTS = True
        s.c.MIRROR_DRYRUN, s.c.BIND_GEOMETRY = False, True
        for label, keep in (('weights kept', True), ('unbound', False)):
            s.c.KEEP_WEIGHTS = keep
            _scene(s, skinned=True)
            window = rt_setup_ui.RigTailSetupUI()
            window.show()
            _undo_click(t, label, window.btn_run.click)

        s.c.KEEP_WEIGHTS = True
        _scene(s, skinned=True)
        window = rt_setup_ui.RigTailSetupUI()
        window.show()
        window.txt_roll_chain.setText(', '.join(PARTS))
        window.spn_roll.setValue(30)
        _undo_click(t, 'Roll Chain on two chains', window.btn_roll_plus.click)
    return t.result()


def test_build(force=False):
    '''
    Build from the skeleton, then rebuild, Force Rebuild and Remove Rig on a
    keyed rig. The rebuild reuses the controls, so their attributes' defaults
    have to survive its undo too.
    '''
    t = rt_ui_sync_test._Checks('ONE UNDO: TAIL BUILDER')
    import maya.cmds as cmds
    import rig_tail_build_ui as rt_build_ui
    with _session(force) as s:
        s.c.BUILD_FK = s.c.BUILD_IK = s.c.INDIV_FK = s.c.MAIN_CONTROLLER = True
        s.c.BIND_GEOMETRY = s.c.KEEP_WEIGHTS = True
        s.c.EFFECTS = dict.fromkeys(s.c.EFFECTS, True)
        _scene(s)

        def press(button):
            window = rt_build_ui.RigTailUI()
            window.show()
            getattr(window, button).click()

        _undo_click(t, 'first build', lambda: press('btn_build'))
        press('btn_build')
        cmds.setKeyframe('FK_L_tail_00_ctrl', at='rotateZ', t=1, v=0)
        cmds.setKeyframe('FK_L_tail_00_ctrl', at='rotateZ', t=10, v=35)
        for label, button in (('rebuild', 'btn_build'),
                              ('Force Rebuild', 'btn_force'),
                              ('Remove Rig', 'btn_remove')):
            _undo_click(t, label, lambda: press(button))
    return t.result()


def run_all(force=False):
    '''
    Run every test; True when all pass.

    Arguments
        force (bool): Discard unsaved changes in the open scene. Off, a
            Maya session with unsaved changes stops before any test runs
    '''
    import rig_tail_test_fixture as rt_fixture
    # Checked once here, before any test, so the run doesn't stop halfway
    rt_fixture.guard_unsaved(force)
    results = [test(force=True) for test in (test_chain, test_setup,
                                             test_build)]
    print('\nUNDO:', 'ALL PASS' if all(results) else 'FAILURES')
    return all(results)


def main():
    '''Headless entry point, as rig_tail_ui_sync_test.main().'''
    import rig_tail_test_harness as rt_harness
    rt_harness.start(qt=True)
    return run_all()
