'''
# rig_tail_picker.py
author: Daisy Jane @gnitemouse

Tail Picker: the animator's window. A thin layer over the runtime APIs,
which do all the work and keep all the rules:

    Selecting, resetting, mirroring, keying      rig_tail_pose
    Switching modes, matched or raw              rig_tail_matchpose
    Switching spaces                             rig_tail_space

It reads tails through their manifests (rig_tail_meta) only, so it works on
referenced rigs under any namespace, and like the modules it drives it
imports nothing from the build (rig_tail_picker_test.test_containment).

THE WINDOW, TOP TO BOTTOM

    Tails: every tail in the scene. The first one picked fills the panels
    below; picking several makes Modes and Pose act on all of them.

    Controls: a button per control, a row per kind. A click selects, Shift
    toggles, Ctrl deselects, as in the viewport; a row's label picks the
    whole row. Buttons light up with the scene's selection, and the rows
    the current mode poses are marked. Select All and Active Mode pick the
    tail's controls, every one or the current mode's.

    Modes: two rows of a button per mode. Switch Mode is the raw switch
    the channel box makes; Match Pose to holds the pose (match_and_switch),
    and its tooltips say when a direction is fitted rather than exact.

    Pose: Reset, Mirror, Flip, Key, on the selected controls; with no
    control of a tail selected, on the picked tails whole.

    Spaces: what each space control follows. Picking a space switches it
    holding the control where it stands.

Every action is one undo step, and keys what is already animated (key=None
in the APIs). An action the API refuses shows its reason as a warning.
The window follows the scene through script jobs (selection, time, undo,
scene changes) that it kills when it closes.

Usage:
    import rig_tail_picker
    rig_tail_picker.show_ui()
'''

import maya.cmds as cmds
from rig_tail_qt import QtWidgets, QtCore, wrapInstance

import rig_tail_matchpose as rt_matchpose
import rig_tail_meta as rt_meta
import rig_tail_pose as rt_pose
import rig_tail_space as rt_space

SPLINE_LABELS = ['Bot', 'Bot s', 'Mid', 'Top s', 'Top', 'Mid rot']
UPVEC_LABELS = ['Base', 'End']
ROW_COLUMNS = 8
IK_FAMILY = ('spline', 'ik', 'float')
# The tail list grows with the scene's tails between these, then scrolls:
# a rig with a dozen tails (a squid's arms) fits without scrolling
TAIL_ROWS_MIN = 4
TAIL_ROWS_MAX = 12
ROW_LABEL_WIDTH = 90

ACCENT = '#4A90E2'
ACTIVE = '#6B7A45'

GROUP_STYLE = '''
    QGroupBox {
        font-weight: bold;
        border: 2px solid #555555;
        border-radius: 6px;
        margin-top: 10px;
        padding-top: 10px;
    }
    QGroupBox::title {
        subcontrol-origin: margin;
        left: 10px;
        padding: 0 5px 0 5px;
    }
'''

BUTTON_STYLE = '''
    QPushButton {
        background-color: #3a3a3a;
        color: #cccccc;
        border: 1px solid #555555;
        border-radius: 4px;
        padding: 4px 8px;
    }
    QPushButton:hover { background-color: #4a4a4a; border-color: #666666; }
    QPushButton:pressed { background-color: #2a2a2a; }
'''

PICK_STYLE = f'''
    QPushButton {{
        background-color: #3a3a3a;
        color: #cccccc;
        border: 1px solid #555555;
        border-radius: 3px;
        padding: 2px 4px;
        min-width: 34px;
    }}
    QPushButton:hover {{ border-color: #888888; }}
    QPushButton:checked {{
        background-color: {ACCENT};
        color: white;
        border-color: {ACCENT};
    }}
'''

ROW_STYLE = '''
    QPushButton {
        background: transparent;
        color: #999999;
        border: none;
        text-align: left;
        padding: 2px 4px;
    }
    QPushButton:hover { color: #ffffff; }
'''

ROW_ACTIVE_STYLE = f'''
    QPushButton {{
        background: transparent;
        color: {ACTIVE};
        border: none;
        border-left: 3px solid {ACTIVE};
        text-align: left;
        padding: 2px 4px;
        font-weight: bold;
    }}
    QPushButton:hover {{ color: #ffffff; }}
'''

MODE_ACTIVE_STYLE = f'''
    QPushButton {{
        background-color: {ACTIVE};
        color: white;
        border: none;
        border-radius: 4px;
        padding: 4px 8px;
        font-weight: bold;
    }}
'''

LIST_STYLE = f'''
    QListWidget {{
        background-color: #2b2b2b;
        color: #cccccc;
        border: 1px solid #555555;
        border-radius: 4px;
        padding: 2px;
    }}
    QListWidget::item {{ padding: 2px 4px; }}
    QListWidget::item:selected {{ background-color: {ACCENT}; }}
'''


def _group_box(title):
    group = QtWidgets.QGroupBox(title)
    group.setStyleSheet(GROUP_STYLE)
    return group


def _button(text, tip='', style=BUTTON_STYLE):
    button = QtWidgets.QPushButton(text)
    button.setStyleSheet(style)
    if tip:
        button.setToolTip(tip)
    return button


def _clear(layout):
    '''Empty a layout, deleting its widgets and nested layouts.'''
    while layout.count():
        item = layout.takeAt(0)
        widget, inner = item.widget(), item.layout()
        if widget is not None:
            # Off the window now: deleteLater waits for the event loop
            widget.setParent(None)
            widget.deleteLater()
        elif inner is not None:
            _clear(inner)
            inner.deleteLater()


def _short(node):
    return node.split('|')[-1].split(':')[-1]


def _uuids(nodes):
    return set(cmds.ls(nodes, uuid=True) or []) if nodes else set()


class TailPicker(QtWidgets.QDialog):
    '''The Tail Picker window.'''

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Tail Picker')
        self.setObjectName('rigTailPicker')
        self.setMinimumWidth(440)
        self.rig = None
        self._buttons = {}      # control -> pick button
        self._rows = []         # (label button, kind)
        self._modes = {}        # mode name -> button
        self._combos = {}       # space control -> combo
        self._shown_mode = None # (tail, mode index) the marks show
        self._jobs = []
        self._build()
        self.refresh()
        self._start_jobs()

    # LAYOUT -----------------------------------------------------------

    def _build(self):
        layout = QtWidgets.QVBoxLayout(self)
        layout.setSpacing(8)
        layout.setContentsMargins(12, 10, 12, 10)

        title = QtWidgets.QLabel('TAIL PICKER')
        title.setStyleSheet('font-size: 18px; font-weight: bold; color: #FFFFFF;')
        title.setAlignment(QtCore.Qt.AlignCenter)
        layout.addWidget(title)

        tails = _group_box('Tails')
        row = QtWidgets.QHBoxLayout(tails)
        self.tail_list = QtWidgets.QListWidget()
        self.tail_list.setStyleSheet(LIST_STYLE)
        self.tail_list.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.tail_list.itemSelectionChanged.connect(self._tail_picked)
        row.addWidget(self.tail_list)
        refresh = _button('Refresh', 'Find the tails in the scene again')
        refresh.clicked.connect(self.refresh)
        row.addWidget(refresh, 0, QtCore.Qt.AlignTop)
        layout.addWidget(tails)

        controls = _group_box('Controls')
        box = QtWidgets.QVBoxLayout(controls)
        self.rows_layout = QtWidgets.QVBoxLayout()
        self.rows_layout.setSpacing(3)
        box.addLayout(self.rows_layout)
        row = QtWidgets.QHBoxLayout()
        for text, mode, tip in (
                ('Select All', 'all', "Select every control of the tail"),
                ('Active Mode', 'active', "Select the controls the current mode poses")):
            button = _button(text, tip)
            button.clicked.connect(lambda _=False, m=mode: self.select_mode(m))
            row.addWidget(button)
        box.addLayout(row)
        layout.addWidget(controls)

        modes = _group_box('Modes')
        box = QtWidgets.QVBoxLayout(modes)
        box.setSpacing(4)
        self.modes_layout = QtWidgets.QHBoxLayout()
        self.match_layout = QtWidgets.QHBoxLayout()
        for text, tip, lay in (
                ('Switch Mode', 'Switch without matching, as the channel box '
                 "does: the tail jumps to the new mode's controls", self.modes_layout),
                ('Match Pose to', "Pose the new mode's controls to hold the "
                 'current pose, then switch', self.match_layout)):
            row = QtWidgets.QHBoxLayout()
            label = QtWidgets.QLabel(text)
            label.setStyleSheet('color: #999999;')
            label.setToolTip(tip)
            label.setFixedWidth(ROW_LABEL_WIDTH)
            row.addWidget(label)
            row.addLayout(lay)
            box.addLayout(row)
        self.modes_box = modes
        layout.addWidget(modes)

        pose = _group_box('Pose')
        row = QtWidgets.QHBoxLayout(pose)
        for text, fn, tip in (
                ('Reset', self.reset, 'Every channel back to its default'),
                ('Mirror', self.mirror, "Pose the other side as this side's mirror image"),
                ('Flip', self.flip, "Swap the two sides' poses"),
                ('Key', self.key, 'Key every channel at the current frame')):
            button = _button(text, tip + '; the selected controls, or the '
                             'picked tails when none is selected')
            button.clicked.connect(lambda _=False, f=fn: f())
            row.addWidget(button)
        layout.addWidget(pose)

        spaces = _group_box('Spaces')
        self.spaces_layout = QtWidgets.QFormLayout(spaces)
        self.spaces_box = spaces
        layout.addWidget(spaces)

        self.status = QtWidgets.QLabel('')
        self.status.setStyleSheet('color: #999999; font-size: 10px;')
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        layout.addStretch(1)

    def _fill(self):
        '''Rebuild the control, mode and space panels for self.rig.'''
        for lay in (self.rows_layout, self.modes_layout, self.match_layout,
                    self.spaces_layout):
            _clear(lay)
        self._buttons, self._rows, self._combos = {}, [], {}
        self._modes, self._match_modes = {}, {}
        self._shown_mode = None
        rig = self.rig
        self.modes_box.setVisible(bool(rig and rig.modes))
        self.spaces_box.setVisible(bool(rig and rig.space_ctrls))
        if rig is None:
            self.rows_layout.addWidget(QtWidgets.QLabel('No tail in the scene'))
            return

        for name, kind, ctrls, labels in self._control_rows(rig):
            row = QtWidgets.QHBoxLayout()
            label = _button(name, f'Pick every {name} control', ROW_STYLE)
            label.setFixedWidth(ROW_LABEL_WIDTH)
            label.clicked.connect(lambda _=False, c=list(ctrls): self._clicked(c))
            row.addWidget(label, 0, QtCore.Qt.AlignTop)
            grid = QtWidgets.QGridLayout()
            grid.setSpacing(3)
            for i, ctrl in enumerate(ctrls):
                text = labels[i] if labels and i < len(labels) else str(i + 1)
                button = _button(text, _short(ctrl), PICK_STYLE)
                button.setCheckable(True)
                button.clicked.connect(lambda _=False, c=ctrl: self._clicked([c]))
                grid.addWidget(button, i // ROW_COLUMNS, i % ROW_COLUMNS)
                self._buttons[ctrl] = button
            row.addLayout(grid)
            row.addStretch(1)
            self.rows_layout.addLayout(row)
            self._rows.append((label, kind))

        for match, lay, buttons in ((False, self.modes_layout, self._modes),
                                    (True, self.match_layout, self._match_modes)):
            for mode in rig.modes:
                button = _button(mode)
                button.clicked.connect(
                    lambda _=False, m=mode, x=match: self.switch_mode(m, match=x))
                lay.addWidget(button)
                buttons[mode] = button

        for ctrl in rig.space_ctrls:
            combo = QtWidgets.QComboBox()
            combo.addItems(rt_space.spaces(ctrl))
            combo.setToolTip(f'What {_short(ctrl)} follows')
            combo.activated.connect(lambda i, c=ctrl: self.switch_space(c, i))
            self.spaces_layout.addRow(self._space_label(rig, ctrl), combo)
            self._combos[ctrl] = combo

    @staticmethod
    def _control_rows(rig):
        '''(label, mode kind, controls, button labels) per row with controls.'''
        rows = [('Base', None, [rig.basectrl] if rig.basectrl else [], ['Base']),
                ('Spline', 'spline', rig.spline_ctrls, SPLINE_LABELS),
                ('IK', 'ik', rig.ik_ctrls, None),
                ('Float', 'float', rig.float_ctrls, None),
                ('Up vec', 'upvec', rig.upvec_ctrls, UPVEC_LABELS),
                ('Var FK', 'fk', rig.varfk_ctrls, None),
                ('Indiv FK', 'fk', rig.indivfk_ctrls, None)]
        return [row for row in rows if row[2]]

    @staticmethod
    def _space_label(rig, ctrl):
        if ctrl == rig.basectrl:
            return 'Base'
        if ctrl in rig.spline_ctrls:
            return 'Spline top'
        if ctrl in rig.float_ctrls:
            return 'Float tip'
        return _short(ctrl)

    # STATE ------------------------------------------------------------

    def refresh(self):
        '''Find the tails again, keeping the ones picked where they remain.'''
        picked = {i.data(QtCore.Qt.UserRole) for i in self.tail_list.selectedItems()}
        self.tail_list.blockSignals(True)
        self.tail_list.clear()
        for rig in rt_meta.find_rigs():
            label = f'{rig.namespace}:{rig.rigname}' if rig.namespace else rig.rigname
            item = QtWidgets.QListWidgetItem(label)
            item.setData(QtCore.Qt.UserRole, rig.node)
            self.tail_list.addItem(item)
            item.setSelected(rig.node in picked)
        if not self.tail_list.selectedItems() and self.tail_list.count():
            self.tail_list.item(0).setSelected(True)
        self.tail_list.blockSignals(False)
        self._fit_tail_list()
        self._tail_picked()

    def _fit_tail_list(self):
        '''Show every tail, between TAIL_ROWS_MIN and TAIL_ROWS_MAX rows.'''
        lst = self.tail_list
        # An empty list has no row to measure, so measure a font line
        row = lst.sizeHintForRow(0) if lst.count() else -1
        if row <= 0:
            row = lst.fontMetrics().height() + 4
        rows = max(TAIL_ROWS_MIN, min(TAIL_ROWS_MAX, lst.count()))
        # The style sheet's padding and border, and the frame, around the rows
        lst.setFixedHeight(rows * row + 2 * lst.frameWidth() + 8)

    def _tail_picked(self):
        items = self.tail_list.selectedItems()
        node = items[0].data(QtCore.Qt.UserRole) if items else None
        self.rig = rt_meta.RigPart(node) if node and cmds.objExists(node) else None
        self._fill()
        self.sync()

    def tails(self):
        '''The tails picked in the list, the shown one first.'''
        out = [rt_meta.RigPart(i.data(QtCore.Qt.UserRole))
               for i in self.tail_list.selectedItems()
               if cmds.objExists(i.data(QtCore.Qt.UserRole))]
        if self.rig in out:
            out.remove(self.rig)
            out.insert(0, self.rig)
        return out

    def sync(self):
        '''Show the scene's selection, mode and spaces.'''
        if self.rig is not None and not cmds.objExists(self.rig.node):
            self.refresh()
            return
        self.sync_selection()
        if self.rig is None:
            return
        index = self.rig.mode()
        # timeChanged runs this every frame of playback: restyle only on a change
        if (self.rig, index) != self._shown_mode:
            self._shown_mode = (self.rig, index)
            self._show_mode(index)
        for ctrl, combo in self._combos.items():
            if cmds.objExists(ctrl):
                combo.blockSignals(True)
                combo.setCurrentIndex(int(cmds.getAttr(f'{ctrl}.{rt_space.SPACE_ATTR}')))
                combo.blockSignals(False)

    def _show_mode(self, index):
        '''Mark the current mode's button and rows; say how the others match.'''
        kind = self.rig.mode_kinds[index] if index is not None else 'fk'
        for label, row_kind in self._rows:
            on = row_kind == kind or (row_kind == 'upvec' and kind in IK_FAMILY)
            label.setStyleSheet(ROW_ACTIVE_STYLE if on else ROW_STYLE)
        for i, mode in enumerate(self._modes):
            current = i == index
            for button in (self._modes[mode], self._match_modes[mode]):
                button.setStyleSheet(MODE_ACTIVE_STYLE if current else BUTTON_STYLE)
            if current:
                self._modes[mode].setToolTip(f'{mode} is the current mode')
                self._match_modes[mode].setToolTip(f'{mode} is the current mode')
                continue
            self._modes[mode].setToolTip(
                f'Switch to {mode} without matching: the tail jumps to '
                f"{mode}'s controls where they are")
            ok, exact, why = rt_matchpose.can_match(self.rig, mode)
            self._match_modes[mode].setToolTip(
                f'Switch to {mode}, holding the pose' + (
                    '' if ok and exact else f' ({"fitted" if ok else "no match"}: {why})'))

    def sync_selection(self):
        selected = _uuids(cmds.ls(sl=True))
        for ctrl, button in self._buttons.items():
            button.setChecked(bool(selected) and bool(_uuids([ctrl]) & selected))

    # ACTIONS ----------------------------------------------------------

    def _clicked(self, ctrls):
        mods = QtWidgets.QApplication.keyboardModifiers()
        if mods & QtCore.Qt.ShiftModifier:
            self.pick(ctrls, 'toggle')
        elif mods & QtCore.Qt.ControlModifier:
            self.pick(ctrls, 'remove')
        else:
            self.pick(ctrls)

    def pick(self, ctrls, how='replace'):
        '''Select controls: 'replace', 'toggle' or 'remove'.'''
        ctrls = [c for c in ctrls if cmds.objExists(c)]
        if how == 'toggle':
            cmds.select(ctrls, tgl=True)
        elif how == 'remove':
            cmds.select(ctrls, d=True)
        else:
            cmds.select(ctrls, r=True)
        self.sync_selection()

    def select_mode(self, mode):
        self._run('Select', rt_pose.select, self.tails(), mode=mode)

    def switch_mode(self, mode, match=True):
        '''Switch every picked tail: matched (match_and_switch) or raw.'''
        done = []
        for rig in self.tails():
            if not rig.modes:
                continue
            if not match:
                ok = self._run(f'{rig.rigname}: {mode}', rig.set_mode, mode)
            else:
                try:
                    supported, _exact, why = rt_matchpose.can_match(rig, mode)
                except ValueError as exc:
                    self._report(str(exc), warn=True)
                    continue
                if not supported:
                    self._report(f'{rig.rigname}: cannot match to {mode}: {why}', warn=True)
                    continue
                ok = self._run(f'{rig.rigname}: {mode}',
                               rt_matchpose.match_and_switch, rig, mode)
            if ok is not None:
                done.append(rig.rigname)
        if done:
            self._report(f"{mode}{' matched' if match else ''}: {', '.join(done)}")

    def _pose_target(self):
        '''The selection when it holds a control of a tail, else the picked tails.'''
        for node in cmds.ls(sl=True) or []:
            rig = rt_meta.rig_from_node(node)
            if rig and _uuids([node]) & _uuids(rig.controls()):
                return None
        return self.tails()

    def reset(self):
        self._run('Reset', rt_pose.reset, self._pose_target())

    def mirror(self):
        self._run('Mirror', rt_pose.mirror, self._pose_target())

    def flip(self):
        self._run('Flip', rt_pose.mirror, self._pose_target(), flip=True)

    def key(self):
        self._run('Key', rt_pose.key, self._pose_target())

    def switch_space(self, ctrl, space):
        name = rt_space.spaces(ctrl)[space] if isinstance(space, int) else space
        self._run(f'{_short(ctrl)} in {name}', rt_space.switch_space, space, ctrl)

    def _run(self, label, fn, *args, **kwargs):
        '''
        Run an API call; report its refusal instead of raising. None on
        failure. The APIs return what they changed and warn themselves when
        that is nothing, so an empty result reads as nothing changed.
        '''
        try:
            out = fn(*args, **kwargs)
        except (ValueError, RuntimeError) as exc:
            self._report(f'{label}: {exc}', warn=True)
            self.sync()
            return None
        if out is not None and not out:
            self._report(f'{label}: nothing changed (see the Script Editor)')
        else:
            self._report(label)
        self.sync()
        return True if out is None else out

    def _report(self, text, warn=False):
        self.status.setText(text)
        if warn:
            cmds.warning(f'rigTail picker: {text}')

    # SCENE FOLLOWING --------------------------------------------------

    def _start_jobs(self):
        events = (('SelectionChanged', self.sync_selection),
                  ('timeChanged', self.sync), ('Undo', self.sync),
                  ('Redo', self.sync), ('SceneOpened', self.refresh),
                  ('NewSceneOpened', self.refresh))
        for event, fn in events:
            try:
                job = cmds.scriptJob(event=[event, fn])
            except RuntimeError:
                continue
            # None in mayapy, which runs no script jobs
            if job is not None:
                self._jobs.append(job)

    def kill_jobs(self):
        for job in self._jobs:
            if cmds.scriptJob(exists=job):
                cmds.scriptJob(kill=job, force=True)
        self._jobs = []

    def closeEvent(self, event):
        self.kill_jobs()
        super().closeEvent(event)


def get_maya_window():
    '''The Maya main window as a QWidget, or None without one (mayapy).'''
    try:
        import maya.OpenMayaUI as omui
        ptr = omui.MQtUtil.mainWindow()
    except (ImportError, RuntimeError):
        return None
    return wrapInstance(int(ptr), QtWidgets.QWidget) if ptr else None


def open_pickers(visible=True):
    '''Every Tail Picker window, from any import of this module.

    With visible=False, also the closed ones not yet deleted.

    '''
    return [widget for widget in QtWidgets.QApplication.topLevelWidgets()
            if widget.objectName() == 'rigTailPicker'
            and (widget.isVisible() or not visible)]


def show_ui():
    '''Show the Tail Picker, closing any previous one.

    The previous window is found by its object name rather than through a
    module global, because the shelf button purges this module before every
    launch and the global goes with it. Closing it kills its script jobs.

    '''
    global picker_window
    for old in open_pickers(visible=False):
        old.close()
        old.deleteLater()
    picker_window = TailPicker(parent=get_maya_window())
    picker_window.show()
    return picker_window
