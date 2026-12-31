'''
# rig_tail_ui_sync_test.py
author: Daisy Jane @gnitemouse

Tests that Tail Builder and Tail Setup show the same settings while both are
open (settings_windows and the functions beside it in rig_tail_build_ui).

USING IT

    In Maya:

        import rig_tail_ui_sync_test as t
        t.run_all()

    Without the Maya window, run them with the suite script, from the repo
    folder. It calls main, which makes a Qt application and then starts
    Maya, so a script of your own calls main too and doesn't start
    maya.standalone first:

        rigTail/test/run_suite.ps1 -Version 2024 -Tests ui_sync -Out <folder>

    Every test puts the settings back and closes its windows.
    test_rigparts_editor opens a new scene. If the open scene in Maya has
    unsaved changes, it stops, unless you pass force=True.

Functions:
    run_all: every test, with a summary
    main: start Maya without its window, and run every test
    test_load_reaches_other: a config loaded in one window shows in the other
    test_save_collects_both: Save Config writes the fields of both windows
    test_rigparts_refresh: a change to the rig parts shows in the other window
    test_rigparts_editor: Edit Rig Parts keeps the order, and asks before it
        removes a built part
    test_ik_only_load: an IK-only config loads into a window set to FK only
    test_relaunch: opening a window again closes the open one
    test_hidden_relaunch: a window closed earlier doesn't write old fields
    test_tail_reload: Tail Reload opens the open windows again, and no others
    test_keep_row: the Keep boxes fill, save and gray out as they should
    test_confirm_losses: a build asks before it deletes work, and Cancel
        leaves the scene alone
    test_question_order: Cancel is left of the other buttons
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
          'KEEP_WEIGHTS', 'KEEP_KEYS', 'KEEP_CONSTRAINTS', 'KEEP_SHAPES',
          'MAIN_CONTROLLER', 'EFFECTS', 'ORIENT_JOINTS',
          'MIRROR_ORIENT', 'MIRROR_JOINTS', 'MIRROR_DRYRUN', 'MIRROR_AXIS',
          'MIRROR_SOURCE_SIDE', 'MIRROR_BEHAVIOR', 'ORIENT_AIM_AXIS',
          'ORIENT_UP_AXIS', 'ORIENT_UP_MODE', 'RIGPARTS', 'RIGPARTS_EXCLUDE',
          'IKFK_MODES', 'LOADED_CONFIG')


class _Session(object):
    '''
    Context for one test: silences the message boxes, fills in the save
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
    '''A config loaded in one window shows in the other window's fields.'''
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
            '''Takes the place of the modal editor: OK with these parts.'''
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


def test_rigparts_editor(verbose=True, force=False):
    '''
    The Rig Parts editor: one list in roster order, unticked parts excluded
    in place, Add beside its neighbors, Remove of a built part asks.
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

    # Stop before the new scene below would throw away unsaved work
    import rig_tail_test_fixture as rt_fixture
    rt_fixture.guard_unsaved(force)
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
            # Right after A_t, its neighbor above on the cog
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


def test_tail_reload(verbose=True):
    '''
    Runs the command that install.py puts on the TailReload button. Every
    open window is replaced by one from the new modules, in the same place,
    and a window that isn't open stays closed.
    '''
    t = _Checks('TAIL RELOAD')
    import importlib
    import maya.OpenMayaUI as omui
    from rig_tail_qt import QtWidgets, QtCore, QT_BINDING
    shiboken = importlib.import_module(
        'shiboken6' if QT_BINDING == 'PySide6' else 'shiboken2')
    import rig_tail as rt

    test_dir = os.path.dirname(os.path.abspath(__file__))
    repo = os.path.dirname(os.path.dirname(test_dir))
    tool_dir = os.path.join(repo, 'rigTail', 'scripts')

    def ours():
        return {name: mod for name, mod in sys.modules.items()
                if name.startswith(('rig_tail', 'logger_config'))}

    def shown():
        return [w for w in QtWidgets.QApplication.topLevelWidgets()
                if w.objectName() in rt.WINDOWS and w.isVisible()]

    # The command drops this module and the settings too, so the modules and
    # the path are put back after it
    modules, path = ours(), list(sys.path)
    main_window = QtWidgets.QWidget()
    real = omui.MQtUtil.mainWindow
    omui.MQtUtil.mainWindow = staticmethod(
        lambda: shiboken.getCppPointer(main_window)[0])
    sys.path.insert(0, repo)
    try:
        install = importlib.import_module('install')
        command = install._shelf_command(
            install._reload_command(dict.fromkeys(install.COMPONENTS, True),
                                    tests=True), tool_dir, test_dir)
        for names in (list(rt.WINDOWS), ['rigTailBuilder'], []):
            label = ', '.join(names) or 'no window'
            old = {}
            for i, name in enumerate(names):
                old[name] = importlib.import_module(rt.WINDOWS[name]).show_ui()
                old[name].move(40 + 30 * i, 50 + 20 * i)
            places = {name: w.pos() for name, w in old.items()}
            exec(command, {})
            new = {w.objectName(): w for w in shown()}
            t.check(f'{label}: the same windows are open',
                    sorted(w.objectName() for w in shown()) == sorted(names),
                    str(sorted(new)))
            t.check(f'{label}: the old ones are closed',
                    not any(w.isVisible() for w in old.values()))
            t.check(f'{label}: they run the new code', all(
                type(w) is getattr(sys.modules[rt.WINDOWS[name]],
                                   type(w).__name__)
                and type(w) is not type(old[name]) for name, w in new.items()))
            t.check(f'{label}: they are where they were',
                    all(w.pos() == places[name] for name, w in new.items()))
            for w in new.values():
                w.close()
                w.deleteLater()
            QtWidgets.QApplication.sendPostedEvents(
                None, QtCore.QEvent.DeferredDelete)
    finally:
        omui.MQtUtil.mainWindow = real
        for name in ours():
            del sys.modules[name]
        sys.modules.update(modules)
        sys.modules.pop('install', None)
        sys.path[:] = path
        main_window.deleteLater()
    return t.result()


def test_keep_row(verbose=True):
    '''The Keep boxes show the settings, and save and load them.'''
    t = _Checks('KEEP ROW')
    names = {'chk_keep_keys': 'KEEP_KEYS', 'chk_keep_shapes': 'KEEP_SHAPES',
             'chk_keep_constraints': 'KEEP_CONSTRAINTS'}
    with _Session() as s:
        import rig_tail_build_ui as rt_build_ui
        for name in names.values():
            t.check(f'{name} is on by default', getattr(s.c, name) is True)
        builder, _setup = _windows()
        for box, name in names.items():
            getattr(builder, box).setChecked(False)
        builder.save_config()
        saved = s.read_config()
        for box, name in names.items():
            t.check(f'{name} is saved', saved[name] is False)
            setattr(s.c, name, True)
        builder.load_config_path(s.path)
        for box, name in names.items():
            t.check(f'{name} is loaded', not getattr(builder, box).isChecked()
                    and getattr(s.c, name) is False)
        builder.chk_bind.setChecked(False)
        t.check('only Keep Weights is gray without Bind Geometry',
                not builder.chk_keep.isEnabled() and all(
                    getattr(builder, box).isEnabled() for box in names))

        for on in (True, False):
            editor = rt_build_ui.ConstantsEditor('size', builder, keep_shapes=on)
            label = editor.findChildren(s.qt.QLabel)[0].text()
            t.check(f'Control Size says so with Keep Shapes {on}',
                    ('no effect on existing' in label) == on, label)
            t.check(f'Preserve is gray with Keep Shapes {on}', all(
                box.isEnabled() != on for box in editor.preserve_fields.values()))
            editor.deleteLater()
    return t.result()


def test_confirm_losses(verbose=True):
    '''Build Rig and Force Rebuild ask only when work would be lost.'''
    t = _Checks('QUESTION BEFORE A BUILD')
    import maya.cmds as cmds
    import rig_tail_test_fixture as rt_fixture
    with rt_fixture.isolated_constants(), _Session() as s:
        import rig_tail_build_ui as rt_build_ui
        rt_fixture.build_fixture(('C_tail',), force=True)
        s.c.ROOT = rt_fixture.FIXTURE_ROOT
        ctrl = 'IK_C_tail_ik_02_ctrl'
        asked = []
        reply = ['Cancel']

        def ask(parent, title, text, *args):
            asked.append((title, text))
            return reply[0]

        real, rt_build_ui.ask = rt_build_ui.ask, ask

        def press(button, **boxes):
            del asked[:]
            window = rt_build_ui.RigTailUI()
            window.show()
            for box, on in boxes.items():
                getattr(window, box).setChecked(on)
            getattr(window, button).click()
            shown = window.isVisible()
            window.close()
            return shown

        cmds.setAttr(f'{ctrl}.rotateX', 20)
        for button in ('btn_build', 'btn_force'):
            press(button)
            t.check(f'{button}: no question with the boxes on', not asked, str(asked))
            t.check(f'{button}: the pose is there', cmds.getAttr(f'{ctrl}.rotateX') == 20)
        for button in ('btn_build', 'btn_force'):
            open_still = press(button, chk_keep_keys=False)
            t.check(f'{button}: asks with Keep Keys off, and names the control',
                    len(asked) == 1 and ctrl in asked[0][1], str(asked))
            t.check(f'{button}: Cancel builds nothing and leaves the window open',
                    open_still and cmds.getAttr(f'{ctrl}.rotateX') == 20)
        reply[0] = 'Yes'
        press('btn_build', chk_keep_keys=False)
        t.check('Yes builds, with the control at rest', cmds.getAttr(f'{ctrl}.rotateX') == 0)
        press('btn_build', chk_keep_keys=False)
        t.check('no question when nothing is left to lose', not asked, str(asked))
        rt_build_ui.ask = real
    return t.result()


def test_question_order(verbose=True):
    '''
    A question has Cancel on the left and its actions right of it, in the
    order they are given. Enter presses the default, and closing cancels.
    '''
    t = _Checks('BUTTONS OF A QUESTION')
    from rig_tail_qt import QtWidgets, ask
    box = QtWidgets.QMessageBox
    run = 'exec' if hasattr(box, 'exec') else 'exec_'  # PySide2: exec_
    real = getattr(box, run)
    seen, press = {}, ['']

    def exec_(self):
        # Laid out but not shown: a shown message box crashes a Maya 2024
        # without its window
        self.ensurePolished()
        for owner in (self, self.findChild(QtWidgets.QDialogButtonBox)):
            owner.layout().activate()
        self.adjustSize()
        buttons = sorted(self.buttons(), key=lambda b: b.x())
        seen['order'] = [b.text().replace('&', '') for b in buttons]
        seen['x'] = [b.x() for b in buttons]
        seen['default'] = self.defaultButton().text().replace('&', '')
        if press[0]:
            buttons[seen['order'].index(press[0])].click()
        return 0

    setattr(box, run, exec_)
    try:
        for actions, default in ((('Yes',), 'Cancel'), (('Rename',), 'Rename'),
                                 (('Exclude', 'Remove'), 'Exclude')):
            order = ['Cancel'] + list(actions)
            for press[0] in order + ['']:
                answer = ask(None, 'Title', 'Question?', actions, default)
                t.check(f"{press[0] or 'closed'}: the answer",
                        answer == (press[0] or 'Cancel'), answer)
            t.check(f"{', '.join(order)} from left to right",
                    seen['order'] == order, f"{seen['order']} at x {seen['x']}")
            t.check(f'Enter presses {default}', seen['default'] == default,
                    seen['default'])
    finally:
        setattr(box, run, real)
    return t.result()


def run_all(verbose=True, force=False):
    '''
    Run every test; True when all pass.

    Arguments
        verbose (bool): Passed to each test, which ignores it
        force (bool): Discard unsaved changes in the open scene. Off, a
            Maya session with unsaved changes stops before any test runs
    '''
    import rig_tail_test_fixture as rt_fixture
    # Checked once here, before any test, so the run doesn't stop halfway
    rt_fixture.guard_unsaved(force)
    results = [test(verbose) for test in (
        test_load_reaches_other, test_save_collects_both,
        test_rigparts_refresh,
        lambda v: test_rigparts_editor(v, force=True),
        test_ik_only_load,
        test_relaunch,
        test_hidden_relaunch,
        test_tail_reload,
        test_keep_row,
        test_confirm_losses,
        test_question_order)]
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
