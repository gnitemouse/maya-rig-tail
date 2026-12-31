'''
# rig_tail_picker_test.py
author: Daisy Jane @gnitemouse

Tests for the Tail Picker window: each button calls the right function on
the right controls, and the window shows the scene as it is.

USING IT

    In Maya:

        import rig_tail_picker_test as rt_picker_test
        rt_picker_test.run_all()
        rt_picker_test.snapshot('C:/temp/picker.png')   # a picture of it

    Without the Maya window, run them with the suite script, from the repo
    folder. It calls main, which makes a Qt application that can hold
    windows and then starts Maya, so a script of your own calls main too
    and doesn't start maya.standalone first:

        rigTail/test/run_suite.ps1 -Version 2024 -Tests picker -Out <folder>

    Every test opens a new scene and builds its own rig. What the functions
    behind the buttons do is tested in their own test modules.

Functions:
    run_all: every test, with a summary
    main: start Maya without its window, and run every test
    snapshot: save a picture of the window
    test_tails: the list of tails and what the panels show
    test_picking_tails: Select All, None and Get from Selected
    test_pick: the control buttons, and the selection they show
    test_toggles: Base Control and Active Mode on together
    test_rig_row: the Root and Cog buttons, also with one of them missing
    test_rig_row_references: each character's own root and cog
    test_modes: Match Pose to, Switch Mode to, and the marked mode
    test_modes_references: two characters with a tail of the same name
    test_modes_animated: Match Pose to and Switch Mode to on a tail with keys
    test_stuck: what can't be set is refused, with no undo step
    test_pose: Reset, Mirror, Flip and Key, and warnings in the status line
    test_copy_paste: the Pose row's Copy and Paste, and the Key row
    test_inherit: the Inherit row
    test_spaces: the space menus
    test_jobs: the window's script jobs end with it
    test_relaunch: opening it again closes the open one
    test_containment: the picker needs no build module
'''

import ast
import inspect
import os
import sys
import tempfile

import maya.cmds as cmds
import maya.api.OpenMaya as om

import rig_tail_meta as rt_meta
import rig_tail_test_fixture as rt_fixture

PARTS = ('C_tail', 'L_tail', 'R_tail')
POS_TOL = 1e-3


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


def _app():
    '''
    The QApplication. Maya standalone starts a QGuiApplication, which cannot
    hold widgets, so headless the QApplication has to exist before Maya
    does: main() makes it.
    '''
    from rig_tail_qt import QtWidgets
    app = QtWidgets.QApplication.instance()
    if isinstance(app, QtWidgets.QApplication):
        return app
    raise RuntimeError('rig_tail_picker_test needs a QApplication made before '
                       'Maya standalone starts: run rig_tail_picker_test.main()')


def _maya_look(app):
    '''Fusion in Maya's dark grays, so a headless snapshot looks like Maya.'''
    from rig_tail_qt import QtGui
    app.setStyle('Fusion')
    palette = QtGui.QPalette()
    for role, color in (('Window', '#444444'), ('WindowText', '#c8c8c8'),
                        ('Base', '#2b2b2b'), ('AlternateBase', '#373737'),
                        ('Text', '#c8c8c8'), ('Button', '#5d5d5d'),
                        ('ButtonText', '#c8c8c8'), ('Highlight', '#5285a6'),
                        ('HighlightedText', '#ffffff')):
        palette.setColor(getattr(QtGui.QPalette, role), QtGui.QColor(color))
    app.setPalette(palette)


def main(png=None):
    '''
    Headless entry point: make an offscreen QApplication, start Maya
    standalone, run every test, and optionally render the window to png.
    '''
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    # The offscreen platform finds no fonts by itself
    fonts = os.path.join(os.environ.get('WINDIR', ''), 'Fonts')
    if os.path.isdir(fonts):
        os.environ.setdefault('QT_QPA_FONTDIR', fonts)
    from rig_tail_qt import QtWidgets
    if QtWidgets.QApplication.instance() is None:
        app = QtWidgets.QApplication(sys.argv[:1] or ['mayapy'])
        _maya_look(app)
    import maya.standalone
    maya.standalone.initialize()
    ok = run_all()
    if png:
        print('snapshot', png, snapshot(png))
    return ok


def _picker(force, **kwargs):
    '''A fresh fixture and a picker over it: (picker, {name: RigPart}).'''
    rigs = rt_fixture.build_fixture(PARTS, force=force, **kwargs)
    _app()
    import rig_tail_picker as rt_picker
    return rt_picker.TailPicker(), rigs


def _show(picker, *rigs):
    '''Pick these tails in the list, the first shown.'''
    from rig_tail_qt import QtCore
    nodes = [r.node for r in rigs]
    lst = picker.tail_list
    lst.clearSelection()
    for i in range(lst.count()):
        if lst.item(i).data(QtCore.Qt.UserRole) == nodes[0]:
            lst.item(i).setSelected(True)
    for i in range(lst.count()):
        if lst.item(i).data(QtCore.Qt.UserRole) in nodes[1:]:
            lst.item(i).setSelected(True)


def _world(node):
    return om.MMatrix(cmds.getAttr(f'{node}.worldMatrix[0]'))


def _moved(a, b):
    return max(abs(x - y) for x, y in zip(a, b))


def _joints_moved(rig, before):
    '''The most any matrix element of the tail's joints moved since before.'''
    rt_fixture.evaluate()
    return max(_moved(a, b) for a, b in zip(before, rt_fixture.bn_matrices(rig)))


def _same(a, b):
    return set(cmds.ls(a, uuid=True) or []) == set(cmds.ls(b, uuid=True) or [])


def _uuid_set(nodes):
    return set(cmds.ls(nodes, uuid=True) or [])


def _channels(ctrls):
    '''Every control's translate and rotate, rounded against float noise.'''
    return [tuple(round(v, 6) for v in cmds.getAttr(f'{c}.translate')[0]
                  + cmds.getAttr(f'{c}.rotate')[0]) for c in ctrls]


# TESTS ================================================================

def test_tails(force=False):
    '''Every tail is listed, the first is shown, with a button per control.'''
    import rig_tail_picker as rt_picker
    c = _Checks('TAILS')
    with rt_fixture.isolated_constants():
        picker, rigs = _picker(force)
        names = [picker.tail_list.item(i).text() for i in range(picker.tail_list.count())]
        c.check('every tail is listed',
                names == [r.rigname for r in rt_meta.find_rigs()], str(names))
        shown = picker.rig
        c.check('the first is shown', shown == rt_meta.find_rigs()[0], str(shown))
        c.check('a button per control',
                sorted(picker._buttons) == sorted(shown.controls()),
                f'{len(picker._buttons)} vs {len(shown.controls())}')
        c.check('a mode button per mode', list(picker._modes) == shown.modes)
        c.check('and a match button per mode', list(picker._match_modes) == shown.modes)
        lst = picker.tail_list
        row = lst.sizeHintForRow(0)
        c.check('the list shows every tail without scrolling',
                lst.height() >= lst.count() * row, f'{lst.height()}px for {lst.count()} rows')
        c.check('and is no taller than its most rows',
                lst.height() <= (rt_picker.TAIL_ROWS_MAX + 1) * row, f'{lst.height()}px')
        c.check('a space combo per space control',
                list(picker._combos) == shown.space_ctrls)
        _show(picker, rigs['L_tail'])
        c.check('picking another tail shows it', picker.rig == rigs['L_tail'])
        picker.close()
    return c.result()


def test_picking_tails(force=False):
    '''Select All and None pick the tails; Get from Selected reads the selection.'''
    c = _Checks('PICKING TAILS')
    with rt_fixture.isolated_constants():
        picker, rigs = _picker(force)
        picker.tail_list.selectAll()
        c.check('Select All picks every tail', len(picker.tails()) == len(rigs))
        picker.tail_list.clearSelection()
        c.check('Select None picks none', not picker.tails() and picker.rig is None)
        c.check('and hides every panel but Tails and Controls',
                all(box.isHidden() for box in (picker.pose_box, picker.modes_box,
                                               picker.spaces_box))
                and not picker.controls_box.isHidden())
        c.check('Controls keeps only the Rig row',
                not picker._buttons
                and all(b.isHidden() for b in picker._toggles.values())
                and not any(b.isHidden() for b in picker._rig_buttons.values()))
        picker.reset()
        c.check('and an action then asks for a tail',
                'pick a tail' in picker.status.text(), picker.status.text())

        left, right = rigs['L_tail'], rigs['R_tail']
        cmds.select(right.ik_ctrls[0], left.float_ctrls[1], left.cog)
        picker.get_from_selected()
        c.check('Get from Selected picks the tails of the selected controls',
                set(picker.tails()) == {left, right}, str(picker.tails()))
        c.check('and shows the first selected', picker.rig == right, str(picker.rig))
        c.check('with its panels', not picker.pose_box.isHidden()
                and not any(b.isHidden() for b in picker._toggles.values()))
        cmds.select(left.cog)
        picker.get_from_selected()
        c.check('the cog names no tail', set(picker.tails()) == {left, right})
        picker.close()
    return c.result()


def test_pick(force=False):
    '''Buttons select; Shift toggles, Ctrl deselects; buttons show the selection.'''
    c = _Checks('PICK')
    with rt_fixture.isolated_constants():
        picker, rigs = _picker(force)
        rig = picker.rig
        a, b = rig.ik_ctrls[1], rig.float_ctrls[2]
        picker.pick([a])
        c.check('a click selects the control', _same(cmds.ls(sl=True), [a]))
        picker.pick([b], 'toggle')
        c.check('Shift adds', _same(cmds.ls(sl=True), [a, b]))
        picker.pick([a], 'remove')
        c.check('Ctrl deselects', _same(cmds.ls(sl=True), [b]))
        picker.pick(rig.spline_ctrls)
        c.check('a row picks the row', _same(cmds.ls(sl=True), rig.spline_ctrls))

        cmds.select(rig.upvec_ctrls[1])
        picker.sync_selection()
        lit = [ctrl for ctrl, button in picker._buttons.items() if button.isChecked()]
        c.check('a viewport selection lights its button',
                _same(lit, [rig.upvec_ctrls[1]]), str(lit))
        cmds.select(cl=True)
        picker.sync_selection()
        c.check('and an empty one none',
                not any(b.isChecked() for b in picker._buttons.values()))

        toggles = picker._toggles
        toggles['active'].click()
        c.check('Active Mode selects the mode controls',
                _same(cmds.ls(sl=True), rig.mode_controls(rig.mode())))
        toggles['all'].click()
        c.check('Select All selects the tail', _same(cmds.ls(sl=True), rig.controls()))
        c.check('and turns Active Mode off',
                toggles['all'].isChecked() and not toggles['active'].isChecked())
        toggles['base'].click()
        c.check('Select Base selects the base control',
                _same(cmds.ls(sl=True), [rig.basectrl]))
        toggles['base'].click()
        c.check('clicking it again deselects it and turns it off',
                not cmds.ls(sl=True) and not any(b.isChecked() for b in toggles.values()))

        _show(picker, rig, rigs['L_tail'])
        toggles['active'].click()
        both = rig.mode_controls(rig.mode()) + rigs['L_tail'].mode_controls(
            rigs['L_tail'].mode())
        c.check('a toggle selects across the picked tails', _same(cmds.ls(sl=True), both))
        picker.switch_mode('Float', match=False)
        c.check('Active Mode follows a mode switch',
                _same(cmds.ls(sl=True), rig.float_ctrls + rig.upvec_ctrls
                      + rigs['L_tail'].float_ctrls + rigs['L_tail'].upvec_ctrls))
        c.check('and stays on', toggles['active'].isChecked())
        picker.pick([rig.ik_ctrls[0]])
        c.check('selecting anything else turns it off',
                not toggles['active'].isChecked())

        picker.switch_mode('FK', match=False)
        c.check("FK's controls include the up-vector base that turns its root",
                rig.upvec_ctrls[0] in rig.mode_controls('fk')
                and rig.upvec_ctrls[1] not in rig.mode_controls('fk'))
        picker.close()
    return c.result()


def test_toggles(force=False):
    '''
    Base Control and Active Mode on together: what each click leaves on and
    selected, and that the pair stays through a switch, a match and another
    tail.
    '''
    c = _Checks('BASE CONTROL AND ACTIVE MODE')
    with rt_fixture.isolated_constants():
        picker, rigs = _picker(force)
        rig, left = picker.rig, rigs['L_tail']
        toggles = picker._toggles

        def shows(label, *on, **kwargs):
            tails = kwargs.get('tails', [rig])
            want = [ctrl for r in tails for ctrl in
                    (r.controls() if 'all' in on else
                     ([r.basectrl] if 'base' in on else [])
                     + (r.mode_controls(r.mode()) if 'active' in on else []))]
            got = [name for name, button in toggles.items() if button.isChecked()]
            c.check(label, set(got) == set(on) and _same(cmds.ls(sl=True), want),
                    f'{got} on, {len(cmds.ls(sl=True))} selected of {len(want)}')

        for first, second in (('base', 'active'), ('active', 'base')):
            cmds.select(cl=True)
            picker.sync_selection()
            toggles[first].click()
            shows(f'{first} on its own', first)
            toggles[second].click()
            shows(f'{second} joins it', 'base', 'active')
            toggles[first].click()
            shows(f'{first} goes off, and only its controls', second)
            toggles[second].click()
            shows(f'{second} goes off too')
        toggles['base'].click()
        toggles['active'].click()
        toggles['all'].click()
        shows('All turns both off', 'all')
        toggles['active'].click()
        shows('Active turns All off', 'active')
        toggles['all'].click()
        toggles['base'].click()
        shows('and so does Base', 'base')

        toggles['active'].click()
        for mode in ('Float', 'FK', 'IK'):
            picker.switch_mode(mode, match=mode != 'FK')
            c.check(f'the mode is {mode}', rig.modes[rig.mode()] == mode)
            shows(f'both stay through a switch to {mode}', 'base', 'active')
        cmds.setAttr(f'{rig.float_ctrls[1]}.translateX', 2)
        picker.match_pose('Float')
        shows('and through Match Pose', 'base', 'active')
        # As a click does it, in one change. _show clears the list first,
        # and with no tail picked the toggles go off
        items = {i.text(): i for i in map(picker.tail_list.item,
                                          range(picker.tail_list.count()))}
        picker.tail_list.setCurrentItem(items['L_tail'])
        shows('and on another tail', 'base', 'active', tails=[left])
        items[rig.rigname].setSelected(True)
        shows('and on two', 'base', 'active', tails=[rig, left])
        picker.pick([rig.basectrl])
        c.check('selecting something else turns both off',
                not any(b.isChecked() for b in toggles.values())
                and cmds.ls(sl=True) == [rig.basectrl])
        picker.close()
    return c.result()


def test_rig_row(force=False):
    '''
    Root and Cog select like the other buttons, with and without a tail
    picked, and stay out of the toggles and the Pose buttons. A missing one
    is grayed out, and one deleted since the last check gives a message.
    '''
    c = _Checks('RIG ROW')
    with rt_fixture.isolated_constants():
        picker, rigs = _picker(force)
        rig = picker.rig
        root, cog = rig.root, rig.cog
        buttons = picker._rig_buttons
        c.check('the root and cog are found', (root, cog) == ('root_ctrl', 'cog_ctrl'),
                f'{root}, {cog}')
        c.check('both buttons are on', all(b.isEnabled() for b in buttons.values()))
        buttons['root'].click()
        c.check('Root selects the root', _same(cmds.ls(sl=True), [root]))
        c.check('and lights its button',
                buttons['root'].isChecked() and not buttons['cog'].isChecked())
        buttons['cog'].click()
        c.check('Cog replaces it', _same(cmds.ls(sl=True), [cog])
                and buttons['cog'].isChecked() and not buttons['root'].isChecked())
        picker.rig_label.click()
        c.check('the name of the row picks both', _same(cmds.ls(sl=True), [root, cog]))

        # _clicked reads the keyboard, so give it the modifier keys
        import rig_tail_picker as rt_picker
        from rig_tail_qt import QtCore
        held = rt_picker.QtWidgets.QApplication.keyboardModifiers
        ctrl = rig.ik_ctrls[0]
        try:
            picker.pick([ctrl])
            rt_picker.QtWidgets.QApplication.keyboardModifiers = staticmethod(
                lambda: QtCore.Qt.ShiftModifier)
            buttons['cog'].click()
            c.check('Shift adds the cog', _same(cmds.ls(sl=True), [ctrl, cog]))
            rt_picker.QtWidgets.QApplication.keyboardModifiers = staticmethod(
                lambda: QtCore.Qt.ControlModifier)
            buttons['cog'].click()
            c.check('Ctrl deselects it', _same(cmds.ls(sl=True), [ctrl])
                    and not buttons['cog'].isChecked())
        finally:
            rt_picker.QtWidgets.QApplication.keyboardModifiers = held

        cmds.select(root)
        picker.sync_selection()
        c.check('a viewport selection lights Root', buttons['root'].isChecked())
        picker._toggles['all'].click()
        c.check('All Controls leaves both out',
                not _uuid_set(cmds.ls(sl=True)) & _uuid_set([root, cog]))
        picker.pick([rig.ik_ctrls[0]], 'toggle')

        for node in (root, cog):
            cmds.setAttr(f'{node}.translateX', 2.0)
        # A side tail, because Mirror and Flip refuse one without a partner
        _show(picker, rigs['L_tail'])
        cmds.select(root, cog)
        # Key Mode keys the mode switch on the cog, and not its channels
        for name, press in (('Reset', picker.reset), ('Mirror', picker.mirror),
                            ('Flip', picker.flip), ('Key', picker.key),
                            ('Copy Pose', picker.copy_pose),
                            ('Paste Pose', picker.paste_pose),
                            ('Copy Keys', picker.copy_keys),
                            ('Paste Keys', picker.paste_keys),
                            ('Offset Keys', picker.offset_keys),
                            ('Delete Keys', picker.delete_keys)):
            press()
            c.check(f'{name} leaves both alone',
                    all(cmds.getAttr(f'{n}.translateX') == 2.0
                        and not cmds.keyframe(f'{n}.translateX', q=True)
                        for n in (root, cog)), picker.status.text())

        picker.tail_list.clearSelection()
        cmds.select(cl=True)
        buttons['cog'].click()
        c.check('Cog works with no tail picked',
                picker.rig is None and _same(cmds.ls(sl=True), [cog]))

        # An offset group between the two, as riggers add them
        group = cmds.group(cog, n='cog_offset_grp')
        c.check('a group above the cog is passed over', rig.root == root, str(rig.root))

        # The cog taken out from under the root, so it has none above it
        cmds.parent(cog, world=True)
        cmds.delete(group)
        cmds.select(cl=True)
        buttons['root'].click()
        c.check('a click on a root that is gone selects nothing and says so',
                not cmds.ls(sl=True) and 'No root control' in picker.status.text(),
                picker.status.text())
        c.check('and greys the button out', not buttons['root'].isEnabled()
                and not buttons['root'].isChecked()
                and 'No root control' in buttons['root'].toolTip())
        c.check('Cog still works', buttons['cog'].isEnabled())
        cmds.parent(cog, root)
        picker.refresh()
        c.check('Refresh turns it on again', buttons['root'].isEnabled())

        cmds.delete(cog)
        picker.rig_label.click()
        c.check('a deleted cog gives a message',
                'cog control is missing' in picker.status.text(), picker.status.text())
        c.check('and greys out both',
                not any(b.isEnabled() for b in buttons.values()))
        picker.refresh()
        c.check('and Refresh still lists the tails',
                picker.tail_list.count() == len(PARTS), str(picker.tail_list.count()))

        cmds.file(new=True, force=True)
        picker.refresh(pick_first=True)
        c.check('a scene without tails greys out both',
                not any(b.isEnabled() for b in buttons.values())
                and buttons['cog'].toolTip() == 'No tail in the scene',
                buttons['cog'].toolTip())
        picker.close()
    return c.result()


def test_rig_row_references(force=False):
    '''
    With one rig referenced twice, Root and Cog are those of the shown
    tail's character. When that character is gone, a click doesn't select
    the other one's.
    '''
    c = _Checks('RIG ROW REFERENCES')
    folder = tempfile.mkdtemp()
    path = os.path.join(folder, 'rig_tail_picker_fixture.ma').replace('\\', '/')
    with rt_fixture.isolated_constants():
        rt_fixture.build_fixture(('C_tail',), force=force)
        cmds.file(rename=path)
        cmds.file(save=True, type='mayaAscii', force=True)
        cmds.file(new=True, force=True)
        for ns in ('hero', 'crowd'):
            cmds.file(path, reference=True, namespace=ns)
        _app()
        import rig_tail_picker as rt_picker
        picker = rt_picker.TailPicker()
        buttons = picker._rig_buttons
        for ns in ('hero', 'crowd'):
            _show(picker, rt_meta.find_rig('C_tail', ns))
            for key in ('root', 'cog'):
                buttons[key].click()
                c.check(f'{ns}: {key}', cmds.ls(sl=True) == [f'{ns}:{key}_ctrl'],
                        str(cmds.ls(sl=True)))
                c.check('named in the tooltip',
                        buttons[key].toolTip() == f'{ns}:{key}_ctrl',
                        buttons[key].toolTip())
        picker.tail_list.clearSelection()
        buttons['cog'].click()
        c.check('with no tail picked, the last shown character',
                cmds.ls(sl=True) == ['crowd:cog_ctrl'], str(cmds.ls(sl=True)))
        cmds.select(cl=True)
        cmds.file(removeReference=True, referenceNode='crowdRN')
        buttons['cog'].click()
        c.check('a click after its reference is removed selects nothing',
                not cmds.ls(sl=True) and 'is gone' in picker.status.text(),
                f'{cmds.ls(sl=True)}, {picker.status.text()}')
        buttons['cog'].click()
        c.check('then the row is on the one left',
                cmds.ls(sl=True) == ['hero:cog_ctrl'], str(cmds.ls(sl=True)))
        picker.close()
        cmds.file(new=True, force=True)
    os.remove(path)
    os.rmdir(folder)
    return c.result()


def test_modes(force=False):
    '''Mode buttons switch, matched or raw, and show the current mode.'''
    import rig_tail_picker as rt_picker
    import rig_tail_pose_test as rt_pose_test
    c = _Checks('MODES')
    with rt_fixture.isolated_constants():
        picker, rigs = _picker(force)
        rig = rigs['C_tail']
        _show(picker, rig)
        rig.set_mode('Float')
        rt_pose_test.pose_tail(rig, 4)
        rt_fixture.evaluate()
        picker.sync()
        c.check('the current mode is marked',
                picker._modes['Float'].styleSheet() == rt_picker.MODE_ACTIVE_STYLE)
        rows = {label.text(): label.styleSheet() == rt_picker.ROW_ACTIVE_STYLE
                for label, _kind in picker._rows}
        c.check('and its rows', rows.get('Float') and rows.get('Up vec')
                and not rows.get('Spline'), str(rows))
        c.check("the current mode's Match Pose to is off",
                not picker._match_modes['Float'].isEnabled()
                and picker._match_modes['IK'].isEnabled())

        # Where IK's controls would put the joints
        rig.set_mode('IK')
        rt_fixture.evaluate()
        want = rt_fixture.bn_matrices(rig)
        rig.set_mode('Float')
        rt_fixture.evaluate()
        ik_before = _channels(rig.ik_ctrls)
        float_before = _channels(rig.float_ctrls)
        picker._match_modes['IK'].click()
        c.check('Match Pose to stays in the mode', rig.mode() == rig.mode_index('Float'))
        c.check("and poses the current mode's controls",
                _channels(rig.float_ctrls) != float_before)
        c.check("leaving the other mode's alone", _channels(rig.ik_ctrls) == ik_before)
        # Before anything changes the time, which is an undo step of its own
        cmds.undo()
        c.check('one undo puts the controls back',
                _channels(rig.float_ctrls) == float_before
                and rig.mode() == rig.mode_index('Float'))
        cmds.redo()
        moved = _joints_moved(rig, want)
        c.check("the joints take the other mode's pose", moved < POS_TOL, f'{moved:.2e}')

        c.check('Match pose when switching is off by default',
                not picker.chk_match.isChecked())
        picker.chk_match.setChecked(True)
        before = rt_fixture.bn_matrices(rig)
        picker._modes['SplineIK'].click()
        c.check('Switch Mode to matches with the box on',
                rig.mode() == rig.mode_index('SplineIK')
                and _joints_moved(rig, before) < POS_TOL)
        c.check('the marks follow',
                picker._modes['SplineIK'].styleSheet() == rt_picker.MODE_ACTIVE_STYLE
                and not picker._match_modes['SplineIK'].isEnabled())

        picker.chk_match.setChecked(False)
        rt_pose_test.pose_tail(rig, 5)
        rt_fixture.evaluate()
        before = rt_fixture.bn_matrices(rig)
        picker._modes['IK'].click()
        c.check('and switches raw with it off', rig.mode() == rig.mode_index('IK'))
        # Before anything changes the time, which is an undo step of its own
        cmds.undo()
        c.check('one undo puts the switch back',
                rig.mode() == rig.mode_index('SplineIK'), str(rig.mode()))
        cmds.redo()
        moved = _joints_moved(rig, before)
        c.check('so the joints jump', moved > POS_TOL, f'{moved:.2e}')

        _show(picker, rigs['L_tail'], rigs['R_tail'])
        picker.switch_mode('IK', match=True)
        c.check('every picked tail switches',
                all(r.mode() == r.mode_index('IK') for r in (rigs['L_tail'], rigs['R_tail'])))
        picker.close()
    return c.result()


def test_modes_references(force=False):
    '''
    Two characters with a tail of the same name, both picked: Match Pose to
    and Switch Mode to change both, and the status line tells them apart.
    '''
    import rig_tail_pose_test as rt_pose_test
    c = _Checks('MODES, REFERENCES')
    folder = tempfile.mkdtemp()
    path = os.path.join(folder, 'rig_tail_picker_fixture.ma').replace('\\', '/')
    with rt_fixture.isolated_constants():
        rt_fixture.build_fixture(('C_tail',), force=force)
        cmds.file(rename=path)
        cmds.file(save=True, type='mayaAscii', force=True)
        cmds.file(new=True, force=True)
        for ns in ('hero', 'crowd'):
            cmds.file(path, reference=True, namespace=ns)
        _app()
        import rig_tail_picker as rt_picker
        picker = rt_picker.TailPicker()
        rigs = [rt_meta.find_rig('C_tail', ns) for ns in ('hero', 'crowd')]
        for i, rig in enumerate(rigs):
            rig.set_mode('Float')
            rt_pose_test.pose_tail(rig, 4 + i)
        _show(picker, *rigs)
        rt_fixture.evaluate()
        before = [_channels(r.float_ctrls) for r in rigs]
        picker.match_pose('IK')
        c.check('Match Pose to poses both',
                all(_channels(r.float_ctrls) != b for r, b in zip(rigs, before)))
        c.check('and names both', all(f'{r.namespace}:C_tail' in picker.status.text()
                                      for r in rigs), picker.status.text())
        for match in (True, False):
            mode = 'SplineIK' if match else 'IK'
            picker.switch_mode(mode, match=match)
            how = 'matched' if match else 'raw'
            c.check(f'Switch Mode to, {how}, switches both',
                    all(r.mode() == r.mode_index(mode) for r in rigs),
                    str([r.mode() for r in rigs]))
            c.check(f'Switch Mode to, {how}, names both',
                    all(f'{r.namespace}:C_tail' in picker.status.text()
                        for r in rigs), picker.status.text())
        picker.close()
        cmds.file(new=True, force=True)
    os.remove(path)
    os.rmdir(folder)
    return c.result()


def test_modes_animated(force=False):
    '''
    On a tail with keys, Match Pose to and Switch Mode to leave the frames
    before alone, also with Auto Key on. Match Pose to leaves the mode as it
    was at every frame.
    '''
    c = _Checks('MODES, ANIMATED')
    with rt_fixture.isolated_constants():
        picker, rigs = _picker(force)
        rig = rigs['C_tail']
        _show(picker, rig)
        picker.chk_match.setChecked(True)
        frames = [-3, 1, 4.5, 8, 8.5, 8.9, 9]
        for auto in (False, True):
            how = f'Auto Key {"on" if auto else "off"}'
            for label, button, mode in (
                    ('Match Pose to', picker._match_modes['IK'], 'Float'),
                    ('Switch Mode to', picker._modes['IK'], 'IK')):
                cmds.autoKeyframe(state=False)
                cmds.cutKey(rig.controls() + [rig.cog], clear=True)
                rt_fixture.animate(rig, 'Float', 7)
                # So that the pose to take over is another one than Float's
                for ctrl in rig.ik_ctrls[1:]:
                    for frame, value in ((1, 0.8), (20, -0.6)):
                        cmds.setKeyframe(ctrl, at='translateY', t=frame, v=value)
                cmds.autoKeyframe(state=auto)
                was = rt_fixture.motion(rig, frames)
                cmds.currentTime(10)
                rt_fixture.evaluate()
                pose = rt_fixture.bn_matrices(rig)
                # No script job runs in mayapy, and the button of the mode the
                # window shows is off
                picker.sync()
                button.click()
                c.check(f'{label}, {how}: the mode', rig.mode() == rig.mode_index(mode))
                moved = _joints_moved(rig, pose)
                c.check(f'{label}, {how}: the pose', (moved < POS_TOL) == (mode == 'IK'),
                        f'{moved:.2e}')
                off, frame = rt_fixture.motion_drift(was, rt_fixture.motion(rig, frames))
                c.check(f'{label}, {how}: the frames before', off <= POS_TOL,
                        f'off {off:.4f} at frame {frame}')
                if mode == 'Float':
                    node, attr = rig.mode_plug().split('.')
                    values = set(cmds.keyframe(node, at=attr, q=True, vc=True))
                    c.check(f'{label}, {how}: the switch keeps its values',
                            values == {rig.mode_index('Float')}, str(values))
        cmds.autoKeyframe(state=False)
        picker.close()
    return c.result()


def test_stuck(force=False):
    '''
    With a mode switch or an attribute that can't be set, Match Pose to, Switch
    Mode to and Inherit change nothing, say why in the status line and
    leave no undo step. A tail picked with it is still matched, and one
    undo takes that back.
    '''
    import rig_tail_matchpose_test as rt_matchpose_test
    import rig_tail_pose_test as rt_pose_test
    c = _Checks('STUCK')
    with rt_fixture.isolated_constants():
        for name, drive in rt_matchpose_test.STUCK.items():
            picker, rigs = _picker(True, main_controller=True, on_cog=True)
            cmds.undoInfo(state=True)
            left, right = rigs['L_tail'], rigs['R_tail']
            for i, rig in enumerate((left, right)):
                rig.set_mode('Float')
                rt_pose_test.pose_tail(rig, 4 + i)
            dial = f'{left.basectrl}.twist'
            drive(left.mode_plug())
            drive(dial)
            _show(picker, left)
            rt_fixture.evaluate()
            ctrls = left.controls() + right.controls()
            before = _channels(ctrls)
            for label, click, plug in (
                    ('Match Pose to', lambda: picker.match_pose('IK'), left.mode_plug()),
                    ('Switch Mode to', lambda: picker.switch_mode('IK', match=False),
                     left.mode_plug()),
                    ('Switch Mode to, matched',
                     lambda: picker.switch_mode('IK', match=True), left.mode_plug()),
                    ('Inherit Base', lambda: picker.set_inherit(False), dial)):
                step = cmds.undoInfo(q=True, undoName=True)
                click()
                c.check(f'{label}, {name}: no undo step',
                        cmds.undoInfo(q=True, undoName=True) == step,
                        cmds.undoInfo(q=True, undoName=True))
                c.check(f'{label}, {name}: the status says why',
                        plug in picker.status.text(), picker.status.text())
                c.check(f'{label}, {name}: nothing changes', left.inherits()
                        and left.mode() == left.mode_index('Float')
                        and _channels(ctrls) == before)
            _show(picker, left, right)
            picker.match_pose('IK')
            c.check(f'Match Pose to, {name}: the other picked tail is matched',
                    _channels(right.controls()) != before[len(left.controls()):]
                    and _channels(left.controls()) == before[:len(left.controls())])
            cmds.undo()
            c.check(f'Match Pose to, {name}: one undo takes it back',
                    _channels(ctrls) == before)
            picker.close()
    return c.result()


def test_pose(force=False):
    '''Reset, Mirror, Flip and Key: on the selected controls, else the tails.'''
    import rig_tail_pose_test as rt_pose_test
    c = _Checks('POSE')
    with rt_fixture.isolated_constants():
        picker, rigs = _picker(force)
        left, right = rigs['L_tail'], rigs['R_tail']
        _show(picker, left)
        a, b = left.ik_ctrls[2], left.ik_ctrls[3]
        for ctrl in (a, b):
            cmds.setAttr(f'{ctrl}.translateX', 1.0)
        cmds.select(a)
        picker.reset()
        c.check('Reset resets the selected control',
                cmds.getAttr(f'{a}.translateX') == 0.0)
        c.check('and leaves the others', cmds.getAttr(f'{b}.translateX') == 1.0)
        cmds.select(cl=True)
        picker.reset()
        c.check('with nothing selected it resets the tail',
                cmds.getAttr(f'{b}.translateX') == 0.0)

        other = rigs['C_tail'].ik_ctrls[1]
        for ctrl in (b, other):
            cmds.setAttr(f'{ctrl}.translateX', 1.0)
        cmds.select(other)
        picker.reset()
        c.check("a control of a tail not picked is ignored",
                cmds.getAttr(f'{other}.translateX') == 1.0
                and cmds.getAttr(f'{b}.translateX') == 0.0)
        cmds.setAttr(f'{other}.translateX', 0.0)

        cmds.select(a)
        cmds.setAttr(f'{a}.translateY', 0.5)
        picker.key()
        c.check('Key keys the selected control',
                bool(cmds.keyframe(f'{a}.translateY', q=True)))
        c.check('and nothing else', not cmds.keyframe(f'{b}.translateY', q=True))
        cmds.cutKey(a)

        cmds.select(cl=True)
        rt_pose_test.pose_tail(left, 5)
        rt_pose_test.pose_tail(right, 6)
        picker.mirror()
        err = rt_pose_test.mirror_error(left, right)
        c.check('Mirror mirrors the picked tail', err['pos'] < POS_TOL, str(err))
        rt_pose_test.pose_tail(right, 7)
        rt_fixture.evaluate()
        before = {r: rt_fixture.bn_matrices(r) for r in (left, right)}
        picker.flip()
        c.check('Flip changes both sides',
                all(_joints_moved(r, before[r]) > POS_TOL for r in before))
        picker.flip()
        moved = max(_joints_moved(r, before[r]) for r in before)
        c.check('and flipping again puts them back', moved < POS_TOL, f'{moved:.2e}')

        _show(picker, rigs['C_tail'])
        cmds.select(cl=True)
        picker.mirror()
        c.check('a refusal shows in the status line',
                'Mirror:' in picker.status.text(), picker.status.text())
        picker.close()
    return c.result()


def test_copy_paste(force=False):
    '''
    The buttons of the Pose and Key rows in their order. Copy and Paste put
    one tail's pose or keys on another, for the selected controls or the
    whole tail. Key Mode adds the mode switch. The keys are those of the
    highlighted frames, else of the current one. Each click is one undo.
    '''
    import rig_tail_pose_test as rt_pose_test
    c = _Checks('COPY AND PASTE')
    with rt_fixture.isolated_constants():
        picker, rigs = _picker(force)
        cmds.undoInfo(state=True)
        left, right = rigs['L_tail'], rigs['R_tail']
        pose, key = picker._pose_buttons, picker._key_buttons
        c.check('the Pose row', list(pose) == ['Copy', 'Paste', 'Flip', 'Mirror', 'Reset'])
        c.check('the Key row', list(key) == ['Copy', 'Paste', 'Delete', 'Key', 'Offset'])
        c.check('Key Mode is on, in the Modes panel', picker.chk_key_mode.isChecked()
                and picker.modes_box.isAncestorOf(picker.chk_key_mode))
        c.check('Key Inherit is off, in the Inherit panel',
                not picker.chk_key_inherit.isChecked()
                and picker.inherit_box.isAncestorOf(picker.chk_key_inherit))
        boxes = [picker.layout().indexOf(box) for box in (
            picker.modes_box, picker.pose_box, picker.inherit_box, picker.spaces_box)]
        c.check('the panels are Modes, Pose and Key, Inherit, Spaces',
                boxes == sorted(boxes), str(boxes))
        from rig_tail_qt import QtWidgets
        bare = [w.text() for kind in (QtWidgets.QAbstractButton, QtWidgets.QLabel)
                for box in (picker.modes_box, picker.pose_box, picker.inherit_box)
                for w in box.findChildren(kind) if not w.toolTip()]
        c.check('everything in the three panels has a tooltip', not bare
                and picker.offset_frames.toolTip(), str(bare))
        cmds.select(cl=True)
        _show(picker, right)
        for name, button, word in (('Pose', pose['Paste'], 'pose'),
                                   ('Key', key['Paste'], 'keys')):
            button.click()
            c.check(f'{name} Paste before a Copy asks for one',
                    f'copy {"a " if name == "Pose" else ""}{word} first'
                    in picker.status.text(), picker.status.text())

        left.set_mode('Float')
        right.set_mode('IK')
        rt_pose_test.pose_tail(left, 120)
        _show(picker, left)
        pose['Copy'].click()
        c.check('Copy names the tail', picker.status.text()
                == 'Copied the pose of L_tail', picker.status.text())
        _show(picker, right)
        before = _channels(right.controls())
        pose['Paste'].click()
        c.check('Paste puts the pose on the other tail',
                _channels(right.controls()) == _channels(left.controls()) != before)
        c.check('and the mode', right.mode() == right.mode_index('Float'))
        cmds.undo()
        c.check('in one undo', _channels(right.controls()) == before
                and right.mode() == right.mode_index('IK'))
        a, b = right.ik_ctrls[1], right.ik_ctrls[2]
        cmds.select(a)
        pose['Paste'].click()
        c.check('a selected control is the only one pasted on',
                _channels([a]) == _channels([left.ik_ctrls[1]])
                and _channels([b]) == [before[right.controls().index(b)]])

        # The keys of the current frame, with and without the switch
        cmds.select(cl=True)
        _show(picker, left)
        switch = [left.mode_plug(), right.mode_plug()]
        for frame in (1, 10):
            cmds.currentTime(frame)
            picker.chk_key_mode.setChecked(frame == 10)
            key['Key'].click()
        c.check('Key keys the switch with Key Mode on, not off',
                _key_times(switch[0]) == [10], str(_key_times(switch[0])))
        key['Copy'].click()
        c.check('Key Copy names the frame', 'L_tail, frame 10' in picker.status.text(),
                picker.status.text())
        moving, copy = (f'{r.ik_ctrls[2]}.translateY' for r in (left, right))
        _show(picker, right)
        cmds.currentTime(30)
        key['Paste'].click()
        c.check('Key Paste puts them at the current frame', _key_times(copy) == [30]
                and _key_times(switch[1]) == [30], str(_key_times(copy)))
        cmds.undo()
        c.check('in one undo', not _key_times(copy) and not _key_times(switch[1]))

        # mayapy has no time slider to highlight frames on
        picker._highlighted = lambda: (1, 10)
        _show(picker, left)
        key['Copy'].click()
        c.check('and the highlighted frames', 'frames 1 to 10' in picker.status.text(),
                picker.status.text())
        _show(picker, right)
        picker.chk_key_mode.setChecked(False)
        key['Paste'].click()
        c.check('they start at the current frame', _key_times(copy) == [30, 39],
                str(_key_times(copy)))
        c.check('without the switch when Key Mode is off', not _key_times(switch[1]))

        _show(picker, left)
        cmds.select(left.ik_ctrls[2])
        key['Delete'].click()
        c.check('Delete takes the highlighted keys of the selected control',
                not _key_times(moving) and _key_times(f'{left.ik_ctrls[1]}.translateY')
                == [1, 10])
        c.check('and leaves the switch when Key Mode is off',
                _key_times(switch[0]) == [10])
        cmds.undo()
        c.check('in one undo', _key_times(moving) == [1, 10])
        picker.offset_frames.setValue(3)
        key['Offset'].click()
        c.check('Offset moves the third control by twice the frames in the box',
                _key_times(moving) == [7, 16], str(_key_times(moving)))
        c.check('and says so', '+3 frames' in picker.status.text(), picker.status.text())
        cmds.undo()
        c.check('in one undo', _key_times(moving) == [1, 10])
        picker._highlighted = lambda: None
        cmds.select(cl=True)
        cmds.currentTime(10)
        picker.chk_key_mode.setChecked(True)
        key['Delete'].click()
        c.check('and those of the current frame without a highlight',
                _key_times(moving) == [1] and not _key_times(switch[0]))
        key['Delete'].click()
        c.check('with none there, it says so', 'nothing changed' in picker.status.text(),
                picker.status.text())
        copied = picker._copied_keys
        key['Copy'].click()
        c.check('and a Copy without keys keeps the last one',
                copied and picker._copied_keys == copied)
        picker.close()
    return c.result()


def _key_times(plug):
    return cmds.keyframe(plug, q=True, timeChange=True) or []


def test_inherit(force=False):
    '''
    The Inherit row shows under the Main Controller only, marks the shown
    tail's choice and sets it for the picked tails. A Reset that changes an
    attribute a tail inherits switches that tail to Base, and says so. A mode
    switch moves the picked tail alone.
    '''
    import rig_tail_picker as rt_picker
    c = _Checks('INHERIT')
    with rt_fixture.isolated_constants():
        picker, rigs = _picker(force)
        _show(picker, rigs['C_tail'])
        c.check('hidden without the Main Controller', picker.inherit_box.isHidden())
        picker.close()

        picker, rigs = _picker(True, main_controller=True, on_cog=True)
        center, left, right = rigs['C_tail'], rigs['L_tail'], rigs['R_tail']
        _show(picker, left, right)
        cog, base = picker._inherit[True], picker._inherit[False]
        c.check('shown under the Main Controller', not picker.inherit_box.isHidden())
        c.check('Cog marked', cog.styleSheet() == rt_picker.INHERIT_ACTIVE_STYLE)
        base.click()
        c.check('Base sets every picked tail', not left.inherits() and not right.inherits())
        c.check('and only them', center.inherits())
        c.check('Base marked', base.styleSheet() == rt_picker.INHERIT_ACTIVE_STYLE
                and cog.styleSheet() != rt_picker.INHERIT_ACTIVE_STYLE)
        c.check('the status names them', 'Inherit Base: L_tail, R_tail'
                in picker.status.text(), picker.status.text())
        cog.click()
        c.check('Cog sets them back', left.inherits() and right.inherits())

        cmds.setAttr(f'{left.cog}.all_twist', 20)
        _show(picker, left)
        cmds.select(cl=True)
        picker.reset()
        c.check('a Reset changing an inherited attribute switches the tail to Base',
                not left.inherits() and right.inherits() and center.inherits())
        c.check('and the status says so', 'L_tail now Inherit: Base'
                in picker.status.text(), picker.status.text())

        # Key Inherit, and Cog and Base once the flag has keys
        flag = right.inherit_plug()
        _show(picker, right)
        cmds.currentTime(1)
        picker._key_buttons['Key'].click()
        c.check('Key leaves Inherit out', not _key_times(flag))
        picker.chk_key_inherit.setChecked(True)
        picker._key_buttons['Key'].click()
        c.check('and keys it with Key Inherit on', _key_times(flag) == [1])
        picker.chk_key_inherit.setChecked(False)
        cmds.currentTime(10)
        base.click()
        c.check('Base sets a key at the current frame then',
                not right.inherits() and _key_times(flag) == [1, 9, 10]
                and cmds.getAttr(flag, time=9) == 0, str(_key_times(flag)))
        c.check('and marks Base', base.styleSheet() == rt_picker.INHERIT_ACTIVE_STYLE)
        cmds.undo()
        c.check('in one undo', _key_times(flag) == [1] and right.inherits())

        for rig in (center, left, right):
            rig.set_mode('Float')
        _show(picker, center)
        picker.switch_mode('IK', match=False)
        c.check('a mode switch moves the picked tail alone',
                center.mode() == center.mode_index('IK')
                and left.mode() == right.mode() == left.mode_index('Float'),
                f'{center.mode()}, {left.mode()}, {right.mode()}')
        picker.close()
    return c.result()


def test_spaces(force=False):
    '''A space combo switches its control, holding it, and shows its space.'''
    import rig_tail_space as rt_space
    c = _Checks('SPACES')
    with rt_fixture.isolated_constants():
        picker, rigs = _picker(force)
        rig = rigs['C_tail']
        _show(picker, rig)
        rig.set_mode('SplineIK')
        top = rig.spline_ctrls[4]
        cmds.xform(rig.cog, t=(1, 2, 3), ro=(10, 20, 30))
        world = _world(top)
        combo = picker._combos[top]
        combo.setCurrentIndex(rt_space.spaces(top).index('World'))
        combo.activated.emit(combo.currentIndex())
        c.check('the combo switches the control',
                rt_space.current_space(top) == 'World', rt_space.current_space(top))
        moved = _moved(world, _world(top))
        c.check('and holds it', moved < POS_TOL, f'{moved:.2e}')

        # Only the base control's menu and the current mode's
        from rig_tail_qt import QtWidgets
        panel = picker.spaces_box
        tips = {'SplineIK': ([top], ['Spline top']),
                'IK': ([rig.ik_ctrls[-1]], ['IK tip']),
                'Float': ([rig.float_ctrls[-1]], ['Float tip']), 'FK': ([], [])}
        heights = {}
        for mode, (tip, name) in tips.items():
            picker.switch_mode(mode, match=False)
            shown = [ctrl for ctrl, box in picker._combos.items()
                     if box.isVisibleTo(panel)]
            labels = [label.text() for label in panel.findChildren(QtWidgets.QLabel)
                      if label.isVisibleTo(panel)]
            c.check(f'{mode} shows the base menu and its own',
                    shown == [rig.basectrl] + tip and labels == ['Base'] + name,
                    f'{shown}, {labels}')
            heights[mode] = panel.sizeHint().height()
        # One more row is one menu and one spacing, however many are hidden
        row = combo.sizeHint().height() + picker.spaces_layout.spacing()
        c.check('hidden menus leave no gaps',
                all(heights[mode] - heights['FK'] == row
                    for mode in ('SplineIK', 'IK', 'Float')), f'{heights}, row {row}')
        rig.set_mode('IK')
        picker.sync()
        c.check('a mode switched outside the window changes them too',
                picker._combos[rig.ik_ctrls[-1]].isVisibleTo(panel)
                and not combo.isVisibleTo(panel))
        picker.switch_mode('SplineIK', match=False)
        c.check('a hidden menu keeps its space',
                combo.currentText() == rt_space.current_space(top) == 'World',
                combo.currentText())

        rt_space.switch_space('Spline', top)
        picker.sync()
        c.check('the combo follows the scene',
                combo.currentText() == rt_space.current_space(top),
                f'{combo.currentText()} vs {rt_space.current_space(top)}')
        picker.close()
    return c.result()


def test_jobs(force=False):
    '''The window's script jobs die with it.'''
    c = _Checks('JOBS')
    with rt_fixture.isolated_constants():
        picker, rigs = _picker(force)
        jobs = list(picker._jobs)
        picker.close()
        c.check('closing kills its jobs',
                not any(cmds.scriptJob(exists=j) for j in jobs), str(jobs))
    return c.result()


def test_relaunch(force=False):
    '''
    Launching again closes the open picker, also after the shelf button has
    purged the module that made it.
    '''
    c = _Checks('RELAUNCH')
    with rt_fixture.isolated_constants():
        rt_fixture.build_fixture(PARTS, force=force)
        app = _app()
        import rig_tail_picker as rt_picker
        rt_picker.show_ui()
        second = rt_picker.show_ui()
        app.processEvents()
        c.check('a second launch replaces the first',
                rt_picker.open_pickers() == [second])

        # What the shelf button does before it launches
        del sys.modules['rig_tail_picker']
        import rig_tail_picker as rt_picker
        third = rt_picker.show_ui()
        app.processEvents()
        c.check('a launch after a purge replaces it',
                rt_picker.open_pickers() == [third],
                str(len(rt_picker.open_pickers())))
        third.close()
        app.processEvents()
        c.check('none left open', not rt_picker.open_pickers())
    return c.result()


def test_containment():
    '''The picker imports Maya, Qt, the standard library and the runtime APIs only.'''
    import rig_tail_picker as rt_picker
    c = _Checks('CONTAINMENT')
    allowed = {'maya', 'rig_tail_qt', 'rig_tail_meta', 'rig_tail_pose',
               'rig_tail_matchpose', 'rig_tail_space'}
    for node in ast.walk(ast.parse(inspect.getsource(rt_picker))):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) \
                else [node.module or '']
            ok = all(n.split('.')[0] in allowed
                     or n.split('.')[0] in sys.stdlib_module_names for n in names)
            c.check(f'import {ast.unparse(node)}', ok)
    return c.result()


def snapshot(path, force=True):
    '''Render the picker over a fresh fixture to a PNG at path.'''
    picker, rigs = _picker(force)
    rig = rigs['C_tail']
    _show(picker, rig)
    cmds.select(rig.ik_ctrls[1], rig.spline_ctrls[4])
    picker.sync()
    picker.resize(picker.sizeHint())
    picker.show()
    _app().processEvents()
    ok = picker.grab().save(path)
    picker.close()
    return ok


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
        'tails': test_tails(True),
        'picking tails': test_picking_tails(True),
        'pick': test_pick(True),
        'toggles': test_toggles(True),
        'rig row': test_rig_row(True),
        'rig row references': test_rig_row_references(True),
        'modes': test_modes(True),
        'modes, references': test_modes_references(True),
        'modes, animated': test_modes_animated(True),
        'stuck': test_stuck(True),
        'pose': test_pose(True),
        'copy and paste': test_copy_paste(True),
        'inherit': test_inherit(True),
        'spaces': test_spaces(True),
        'jobs': test_jobs(True),
        'relaunch': test_relaunch(True),
        'containment': test_containment(),
    }
    print('\n=== SUMMARY ===')
    for name, ok in results.items():
        print(f'  {"PASS" if ok else "FAIL"}  {name}')
    return all(results.values())
