'''
# rig_tail_ui_sync_test.py
author: Daisy Jane @gnitemouse

Tests that the Tail Builder and Tail Setup windows stay in step when both
are open (rig_tail_build_ui.settings_windows and the helpers beside it).

Each window holds part of the shared settings in its own fields and writes
them back on build, run and close, so the cases are:

  - a config loaded in either window reaches the other window's fields
  - Save Config in either window writes both windows' unsaved fields
  - a RIGPARTS edit in either window redraws the other's summary, and the
    Builder's Main Controller box follows the part count
  - the Rig Parts editor keeps the roster order, excludes in place, adds
    a part beside its neighbours and asks before removing a built one
  - an IK-only config loads over an FK-only Builder intact
  - launching a window again after the shelf button's module purge leaves
    one window open, and the closed one's fields carry over
  - a window the user closed earlier does not write its old fields back
    when the next launch closes it again (Qt 5 sends that a close event)
  - one undo takes back a Build Joints click on several chains

Run headless:

    import rig_tail_ui_sync_test as t; t.main()

main() makes the QApplication before Maya standalone starts, as
rig_tail_picker_test.main() does. Inside Maya, run_all() is enough. Every
test restores the settings it changed and closes its windows.
'''

import os
import sys
import json
import tempfile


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


# Every setting a window holds in a field, so a test can snapshot and
# restore them around its changes
FIELDS = ('ROOT', 'BUILD_FK', 'BUILD_IK', 'INDIV_FK', 'BIND_GEOMETRY',
          'KEEP_WEIGHTS', 'MAIN_CONTROLLER', 'EFFECTS', 'ORIENT_JOINTS',
          'MIRROR_ORIENT', 'MIRROR_JOINTS', 'MIRROR_DRYRUN', 'MIRROR_AXIS',
          'MIRROR_SOURCE_SIDE', 'MIRROR_BEHAVIOR', 'ORIENT_AIM_AXIS',
          'ORIENT_UP_AXIS', 'ORIENT_UP_MODE', 'RIGPARTS', 'RIGPARTS_EXCLUDE',
          'IKFK_MODES', 'LOADED_CONFIG')


class _Session(object):
    '''
    Context for one test: silences the message boxes, answers the save
    dialog with a temp file, and on exit closes every window and restores
    the settings and patched functions.
    '''

    def __init__(self):
        from rig_tail_qt import QtWidgets
        import rig_tail_constants as rt_constants
        self.qt = QtWidgets
        self.c = rt_constants
        fd, self.path = tempfile.mkstemp(suffix='.json', prefix='rt_sync_')
        os.close(fd)

    def __enter__(self):
        import copy
        box, dialog = self.qt.QMessageBox, self.qt.QFileDialog
        self.saved = {name: copy.deepcopy(getattr(self.c, name))
                      for name in FIELDS}
        self.patched = [(box, name, getattr(box, name))
                        for name in ('information', 'warning', 'critical')]
        self.patched.append((dialog, 'getSaveFileName',
                             dialog.getSaveFileName))
        for owner, name, _ in self.patched[:3]:
            setattr(owner, name, staticmethod(lambda *a, **k: None))
        dialog.getSaveFileName = staticmethod(lambda *a, **k: (self.path, ''))
        return self

    def __exit__(self, *exc):
        import rig_tail_build_ui as rt_build_ui
        from rig_tail_qt import QtCore
        for window in rt_build_ui.settings_windows(visible=False):
            window.close()
            window.deleteLater()
        self.qt.QApplication.processEvents()
        # processEvents leaves deferred deletes alone, and headless no event
        # loop runs them, so windows would pile up across the tests
        self.qt.QApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
        for owner, name, value in self.patched:
            setattr(owner, name, value)
        for name, value in self.saved.items():
            setattr(self.c, name, value)
        try:
            os.remove(self.path)
        except OSError:
            pass
        return False

    def write_config(self, **values):
        '''Save the current settings with these changed to the temp file,
        then put the settings back, so only loading the file applies them.'''
        import copy
        before = {name: copy.deepcopy(getattr(self.c, name))
                  for name in values}
        before['LOADED_CONFIG'] = self.c.LOADED_CONFIG
        for name, value in values.items():
            setattr(self.c, name, value)
        self.c.save_config(self.path)
        for name, value in before.items():
            setattr(self.c, name, value)
        return self.path

    def read_config(self):
        with open(self.path) as f:
            return json.load(f)


def _windows():
    '''A Builder and a Setup window, both shown.'''
    import rig_tail_build_ui as rt_build_ui
    import rig_tail_setup_ui as rt_setup_ui
    builder = rt_build_ui.RigTailUI()
    setup = rt_setup_ui.RigTailSetupUI()
    builder.show()
    setup.show()
    return builder, setup


def test_load_reaches_other(verbose=True):
    '''A config loaded in one window reaches the other window's fields.'''
    t = _Checks('LOAD REACHES THE OTHER WINDOW')
    with _Session() as s:
        builder, setup = _windows()
        effects = dict(s.c.EFFECTS, wave=not s.c.EFFECTS.get('wave'))
        path = s.write_config(
            KEEP_WEIGHTS=not s.c.KEEP_WEIGHTS,
            MAIN_CONTROLLER=not s.c.MAIN_CONTROLLER, EFFECTS=effects,
            ROOT='syncRoot', ORIENT_AIM_AXIS='y', ORIENT_UP_AXIS='z',
            MIRROR_JOINTS=not s.c.MIRROR_JOINTS)

        setup.load_config_path(path)
        t.check('Setup load: Setup aim axis',
                setup.cmb_aim.currentText() == 'y')
        t.check('Setup load: Builder Keep Weights',
                builder.chk_keep.isChecked() == (not s.saved['KEEP_WEIGHTS']))
        t.check('Setup load: Builder Main Controller',
                builder.chk_main.isChecked()
                == (not s.saved['MAIN_CONTROLLER']))
        t.check('Setup load: Builder Wave',
                builder.chk_wave.isChecked() == effects['wave'])
        t.check('Setup load: Builder Root Name',
                builder.txt_root.text() == 'syncRoot',
                builder.txt_root.text())
        t.check('Setup load: Builder shows the loaded file',
                builder.txt_config.text() == path)

        # Closing the Builder writes its fields back: they must now be the
        # loaded ones, not the ones it opened with
        builder.close()
        t.check('Builder close keeps the loaded Keep Weights',
                s.c.KEEP_WEIGHTS == (not s.saved['KEEP_WEIGHTS']))
        t.check('Builder close keeps the loaded Wave',
                s.c.EFFECTS.get('wave') == effects['wave'])

        # The other way: restore the defaults into a file, load it in the
        # Builder, and Setup's fields follow
        builder.show()
        s.write_config(**{n: s.saved[n] for n in (
            'ORIENT_AIM_AXIS', 'ORIENT_UP_AXIS', 'MIRROR_JOINTS',
            'KEEP_WEIGHTS')})
        builder.load_config_path(path)
        t.check('Builder load: Setup aim axis',
                setup.cmb_aim.currentText() == s.saved['ORIENT_AIM_AXIS'],
                setup.cmb_aim.currentText())
        t.check('Builder load: Setup Mirror Joints',
                setup.chk_mirror_joints.isChecked()
                == bool(s.saved['MIRROR_JOINTS']))
        setup.close()
        t.check('Setup close keeps the loaded aim axis',
                s.c.ORIENT_AIM_AXIS == s.saved['ORIENT_AIM_AXIS'])
    return t.result()


def test_save_collects_both(verbose=True):
    '''Save Config in either window writes both windows' unsaved fields.'''
    t = _Checks('SAVE COLLECTS BOTH WINDOWS')
    with _Session() as s:
        builder, setup = _windows()
        keep = not builder.chk_keep.isChecked()
        builder.chk_keep.setChecked(keep)
        builder.txt_root.setText('savedRoot')
        aim = 'z' if setup.cmb_aim.currentText() != 'z' else 'y'
        setup.cmb_aim.setCurrentText(aim)

        builder.save_config()
        saved = s.read_config()
        t.check("Builder save: Builder's unsaved Keep Weights",
                saved['KEEP_WEIGHTS'] == keep)
        t.check("Builder save: Builder's Root Name",
                saved['ROOT'] == 'savedRoot', saved['ROOT'])
        t.check("Builder save: Setup's unsaved aim axis",
                saved['ORIENT_AIM_AXIS'] == aim, saved['ORIENT_AIM_AXIS'])
        t.check('Builder save: Setup shows the saved file',
                setup.txt_config.text() == s.path)

        wave = not builder.chk_wave.isChecked()
        builder.chk_wave.setChecked(wave)
        setup.save_config()
        saved = s.read_config()
        t.check("Setup save: Builder's unsaved Wave",
                saved['EFFECTS'].get('wave') == wave)
    return t.result()


def test_rigparts_refresh(verbose=True):
    '''A RIGPARTS edit in either window redraws the other's summary.'''
    t = _Checks('RIGPARTS EDIT REDRAWS THE OTHER WINDOW')
    from rig_tail_qt import QtWidgets
    import rig_tail_build_ui as rt_build_ui
    original = rt_build_ui.RigPartsEditor

    def editor(parts):
        class Editor(object):
            '''Stands in for the modal editor: OK with these parts.'''
            def __init__(self, *a, **k):
                pass

            def exec(self):
                rt_build_ui.rt_constants.RIGPARTS = list(parts)
                rt_build_ui.rt_constants.RIGPARTS_EXCLUDE = []
                return QtWidgets.QDialog.Accepted
        return Editor

    with _Session():
        builder, setup = _windows()
        try:
            rt_build_ui.RigPartsEditor = editor(['solo_tail'])
            setup.open_rigparts_editor()
            t.check('Setup edit: Builder summary lists the part',
                    "['solo_tail']" in builder.txt_display.toPlainText())
            t.check('Setup edit: one part greys Main Controller out',
                    not builder.chk_main.isEnabled())

            rt_build_ui.RigPartsEditor = editor(['L_sync', 'R_sync'])
            builder.open_rigparts_editor()
            t.check('Builder edit: Setup summary lists the parts',
                    "['L_sync', 'R_sync']" in setup.txt_display.toPlainText())
            t.check('Builder edit: two parts enable Main Controller',
                    builder.chk_main.isEnabled())
        finally:
            rt_build_ui.RigPartsEditor = original
    return t.result()


def test_rigparts_editor(verbose=True):
    '''
    The Rig Parts editor: one list in roster order, unticked parts excluded
    in place, Add beside its neighbours, Remove of a built part asks.
    '''
    t = _Checks('RIG PARTS EDITOR')
    import maya.cmds as cmds
    from rig_tail_qt import QtWidgets, QtCore
    import rig_tail_build_ui as rt_build_ui
    box, dialog = QtWidgets.QMessageBox, QtWidgets.QInputDialog
    run = 'exec' if hasattr(box, 'exec') else 'exec_'  # PySide2: exec_
    patched = [(box, run, getattr(box, run)), (dialog, 'getText', dialog.getText)]

    def names(ed):
        return [ed.parts_list.item(i).text() for i in range(ed.parts_list.count())]

    def ticked(ed):
        return [ed.parts_list.item(i).text() for i in range(ed.parts_list.count())
                if ed.parts_list.item(i).checkState() == QtCore.Qt.Checked]

    def answer(label):
        '''The next question box clicks the button with this text.'''
        def exec_(self):
            next(b for b in self.buttons() if b.text() == label).click()
            return 0
        setattr(box, run, exec_)

    def add(ed, name, after=None):
        dialog.getText = staticmethod(lambda *a, **k: (name, True))
        ed.parts_list.clearSelection()
        if after:
            item = ed.parts_list.findItems(after, QtCore.Qt.MatchExactly)[0]
            ed.parts_list.setCurrentItem(item)
            item.setSelected(True)
        ed.add_item()

    with _Session() as s:
        cmds.file(new=True, force=True)
        builder, _setup = _windows()
        try:
            s.c.RIGPARTS = ['A_t', 'B_t', 'C_t']
            s.c.RIGPARTS_EXCLUDE = ['B_t']
            ed = rt_build_ui.RigPartsEditor(builder, phase='Build')
            t.check('lists the roster in order', names(ed) == ['A_t', 'B_t', 'C_t'])
            t.check('an excluded part is unticked in place',
                    ticked(ed) == ['A_t', 'C_t'], str(ticked(ed)))

            ed.set_included(['B_t'])
            ed.set_included(['A_t'], False)
            # A drag, as InternalMove does it
            ed.parts_list.insertItem(0, ed.parts_list.takeItem(2))
            ed.accept()
            t.check('OK keeps the list order',
                    s.c.RIGPARTS == ['C_t', 'A_t', 'B_t'], str(s.c.RIGPARTS))
            t.check('OK excludes the unticked parts',
                    s.c.RIGPARTS_EXCLUDE == ['A_t'], str(s.c.RIGPARTS_EXCLUDE))

            s.c.RIGPARTS, s.c.RIGPARTS_EXCLUDE = ['A_t', 'B_t'], []
            ed = rt_build_ui.RigPartsEditor(builder, phase='Build')
            add(ed, 'N_t', after='A_t')
            t.check('Add puts a new part after the selected one',
                    names(ed) == ['A_t', 'N_t', 'B_t'], str(names(ed)))
            cog = cmds.createNode('transform', n='cog_ctrl')
            for part in ('A_t', 'X_t', 'B_t'):
                cmds.addAttr(cog, ln=f'{part}_ikfk', at='enum', en='a:b', k=True)
            add(ed, 'X_t')
            # Right after A_t, its neighbour above on the cog
            t.check("Add puts a part back in its slot on the cog",
                    names(ed) == ['A_t', 'X_t', 'N_t', 'B_t'], str(names(ed)))

            cmds.createNode('transform', n='B_t_base_ctrl')
            answer('Exclude')
            ed.parts_list.clearSelection()
            ed.parts_list.findItems('B_t', QtCore.Qt.MatchExactly)[0].setSelected(True)
            ed.remove_item()
            t.check('Remove of a built part offers Exclude, which keeps it',
                    'B_t' in names(ed) and 'B_t' not in ticked(ed), str(ticked(ed)))
            answer('Remove')
            ed.remove_item()
            t.check('and Remove takes it off the list', 'B_t' not in names(ed))
            t.check('and removes its rig then, not on OK',
                    not cmds.objExists('B_t_base_ctrl')
                    and s.c.RIGPARTS == ['A_t'], str(s.c.RIGPARTS))
            ed.parts_list.clearSelection()
            ed.parts_list.findItems('N_t', QtCore.Qt.MatchExactly)[0].setSelected(True)
            setattr(box, run, lambda self: (_ for _ in ()).throw(AssertionError('asked')))
            ed.remove_item()
            t.check('Remove of an unbuilt part asks nothing',
                    'N_t' not in names(ed), str(names(ed)))
        finally:
            for owner, name, value in patched:
                setattr(owner, name, value)
            cmds.file(new=True, force=True)
    return t.result()


def test_ik_only_load(verbose=True):
    '''An IK-only config loads over an FK-only Builder intact.'''
    t = _Checks('IK-ONLY CONFIG OVER AN FK-ONLY BUILDER')
    with _Session() as s:
        builder, setup = _windows()
        builder.chk_fk.setChecked(True)
        builder.chk_ik.setChecked(False)
        path = s.write_config(BUILD_FK=False, BUILD_IK=True)
        setup.load_config_path(path)
        t.check('FK cleared', not builder.chk_fk.isChecked())
        t.check('IK ticked', builder.chk_ik.isChecked())
        t.check('Individual FK off and greyed out',
                not builder.chk_indiv_fk.isChecked()
                and not builder.chk_indiv_fk.isEnabled())
        t.check('IKFK_MODES drops FK', 'FK' not in s.c.IKFK_MODES,
                str(s.c.IKFK_MODES))
    return t.result()


def test_relaunch(verbose=True):
    '''A relaunch after the shelf button's purge leaves one window open.'''
    t = _Checks('RELAUNCH AFTER THE MODULE PURGE')

    def purge():
        for mod in list(sys.modules):
            if mod in ('rig_tail_build_ui', 'rig_tail_setup_ui'):
                del sys.modules[mod]

    def launch(name):
        module = __import__(name)
        module.get_maya_window = lambda: None
        return module.show_ui()

    with _Session() as s:
        import rig_tail_build_ui as rt_build_ui
        old = launch('rig_tail_build_ui')
        keep = not old.chk_keep.isChecked()
        old.chk_keep.setChecked(keep)
        old_setup = launch('rig_tail_setup_ui')
        purge()
        new = launch('rig_tail_build_ui')
        new_setup = launch('rig_tail_setup_ui')
        builders = rt_build_ui.settings_windows((rt_build_ui.BUILDER_NAME,))
        setups = rt_build_ui.settings_windows((rt_build_ui.SETUP_NAME,))
        t.check('one Builder open', builders == [new], str(len(builders)))
        t.check('one Setup open', setups == [new_setup], str(len(setups)))
        t.check('the old windows are closed',
                not old.isVisible() and not old_setup.isVisible())
        t.check("the old Builder's unsaved tick carried over",
                new.chk_keep.isChecked() == keep)
        purge()
    return t.result()


def test_hidden_relaunch(verbose=True):
    '''
    A window the user closed stays hidden, not deleted, until the next
    launch closes it again. Qt 5 (Maya 2024) sends that second close a
    close event too; the hidden window must not write its old fields back
    over a config loaded since.
    '''
    t = _Checks('RELAUNCH OVER A HIDDEN WINDOW')

    def purge():
        for mod in ('rig_tail_build_ui', 'rig_tail_setup_ui'):
            sys.modules.pop(mod, None)

    def launch(name):
        module = __import__(name)
        module.get_maya_window = lambda: None
        return module.show_ui()

    with _Session() as s:
        keep, aim = s.c.KEEP_WEIGHTS, s.c.ORIENT_AIM_AXIS
        loaded_aim = 'z' if aim != 'z' else 'y'
        path = s.write_config(KEEP_WEIGHTS=not keep, ORIENT_AIM_AXIS=loaded_aim)
        builder = launch('rig_tail_build_ui')
        setup = launch('rig_tail_setup_ui')
        builder.close()
        setup.close()
        # The settings change while both windows are hidden, as a load from
        # another session or tool would
        s.c.load_config(path)
        purge()
        new = launch('rig_tail_build_ui')
        t.check('the Builder keeps the loaded Keep Weights',
                s.c.KEEP_WEIGHTS == (not keep) and new.chk_keep.isChecked() == (not keep))
        new_setup = launch('rig_tail_setup_ui')
        t.check('Setup keeps the loaded aim axis',
                s.c.ORIENT_AIM_AXIS == loaded_aim, s.c.ORIENT_AIM_AXIS)
        t.check('the relaunched Setup shows it',
                new_setup.cmb_aim.currentText() == loaded_aim)
        purge()
    return t.result()


def test_build_joints_undo(verbose=True):
    '''
    One undo takes back a whole Build Joints click, however many chains the
    Joint Chain Builder lists, and a click that builds nothing adds no undo.
    '''
    t = _Checks('ONE UNDO PER BUILD JOINTS CLICK')
    import maya.cmds as cmds
    import rig_tail_chain_build_ui as rt_chain_build_ui
    import rig_tail_test_fixture as rt_fixture
    parts = ('L_tail', 'R_tail', 'C_tail')

    def chains():
        return {j: cmds.xform(j, q=True, ws=True, t=True)
                for j in cmds.ls(type='joint', long=True)}

    with _Session():
        cmds.file(new=True, force=True)
        for part in parts:
            rt_fixture._make_chain(part, 12)
        window = rt_chain_build_ui.JointChainBuilderUI()
        try:
            window.show()
            cmds.undoInfo(state=True)
            before = chains()
            for label, names, count in (('grow', parts, 16), ('shrink', parts, 8),
                                        ('one unknown name', parts[:1] + ('nope',) + parts[1:], 9)):
                window.txt_chain.setText(', '.join(names))
                window.spn_count.setValue(count)
                window.btn_build.click()
                # The joints of each chain, its end joint included
                t.check(f'{label}: the click re-spaced every chain',
                        len(chains()) == len(parts) * (count + 1), str(len(chains())))
                cmds.undo()
                after = chains()
                moved = max((abs(a - b) for j in before if j in after
                             for a, b in zip(before[j], after[j])), default=0.0)
                t.check(f'{label}: one undo restores every chain',
                        set(after) == set(before) and moved < 1e-6,
                        f'{len(after)} joints, moved {moved:.2e}')

            cmds.createNode('transform', n='last_step')
            window.txt_chain.setText('nope')
            window.btn_build.click()
            cmds.undo()
            t.check('a click that builds nothing adds no undo',
                    not cmds.objExists('last_step'))
        finally:
            window.close()
            window.deleteLater()
            cmds.file(new=True, force=True)
    return t.result()


def run_all(verbose=True):
    '''Run every test; True when all pass.'''
    results = [test(verbose) for test in (
        test_load_reaches_other, test_save_collects_both,
        test_rigparts_refresh, test_rigparts_editor, test_ik_only_load,
        test_relaunch,
        test_hidden_relaunch, test_build_joints_undo)]
    print('\nUI SYNC:', 'ALL PASS' if all(results) else 'FAILURES')
    return all(results)


def main():
    '''Headless entry point: make an offscreen QApplication, start Maya
    standalone and run every test.'''
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    fonts = os.path.join(os.environ.get('WINDIR', ''), 'Fonts')
    if os.path.isdir(fonts):
        os.environ.setdefault('QT_QPA_FONTDIR', fonts)
    from rig_tail_qt import QtWidgets
    if QtWidgets.QApplication.instance() is None:
        QtWidgets.QApplication(sys.argv[:1] or ['mayapy'])
    import maya.standalone
    maya.standalone.initialize()
    return run_all()
