'''
# rig_tail_picker.py
author: Daisy Jane @gnitemouse

The Tail Picker window, for animating built tails.

This header is a guide to how the window works and how to change it. For what
each panel and button does, see Tail Picker in rig_tail_documentation.md.

USING IT

        import rig_tail_picker
        rig_tail_picker.show_ui()

HOW THE WINDOW WORKS

    The window holds no rig logic. It finds the tails through their
    manifests and calls the modules that do the work:

        Selecting, posing, keying, copying        rig_tail_pose
        Switching and matching modes, Inherit     rig_tail_matchpose
        Switching spaces                          rig_tail_space
        Finding the root and cog                  RigPart in rig_tail_meta

    1. _build makes the panels once. refresh lists the tails.
    2. _fill rebuilds the buttons for the first picked tail, self.rig, and
       hides the panels it has no use for. It runs when another tail is
       picked. The Rig row stays, and _show_rig_row finds its root and cog
       again.
    3. sync updates the marks: the selection, the mode, Inherit and the
       spaces. Script jobs run it when the time changes and on undo and
       redo. It restyles the buttons only when something changed, because
       playback calls it on every frame.
    4. An action takes the picked tails from tails(). The Pose and Key
       buttons use the selected controls of those tails, or the whole tails
       if none is selected (_pose_target).
    5. _run makes the call. It shows a refusal in the status line instead
       of raising it, and lists the tails that were switched to Base.

    _fill makes a menu for every space control of the tail. The Spaces panel
    shows the base control's and those of the current mode's controls
    (_show_spaces), and changes with the marks when the mode changes.

    Match Pose to has no function of its own in rig_tail_matchpose.
    match_pose switches to the other mode without matching, then matches
    back into the mode the tail was in. It checks every tail before that,
    because a refusal after the switch would leave an undo step.

    All Controls, Base Control and Active Mode stay on until something else
    is selected. Base Control and Active Mode can be on together (_on). The
    window remembers what it selected (_toggle_sel) and turns the buttons off
    when the scene's selection is different.

    The Rig row takes the root and cog of the shown tail's character. With
    no tail picked it keeps those of the last tail shown (_rig_row_tail).
    It only selects them. Every tail shares them, so the toggles and the
    Pose and Key buttons leave them out.

    A copied pose and copied keys are kept apart, in the window
    (_copied_pose, _copied_keys). They stay when another tail is picked or
    another scene is opened, and are gone when the window closes. Copy and
    Delete in the Key row take the frames highlighted on the time slider
    (_highlighted), like Maya's own commands for keys. Offset always moves
    whole curves, so that no key runs into one outside the range.

    The mode switch and the Inherit flag are on the cog, so they aren't
    channels of a tail's controls. Key Mode and Key Inherit add them to the
    Key calls (_key_flags). Each checkbox sits in the panel of its setting,
    and is hidden with it on a tail that doesn't have one.

    The icons come with Maya (POSE_BUTTONS, KEY_BUTTONS). They are in every
    supported version. Without the Maya window some don't load, and those
    buttons show their text alone.

ADDING TO IT

    A button for a pose or key tool: write the tool in rig_tail_pose, so
    that scripts can use it too, then add a row to POSE_BUTTONS or
    KEY_BUTTONS and a method that calls _pose.

    A new kind of control: add a row to _control_rows. For a control with a
    space switch, add its label to _space_label.

    rig_tail_picker_test presses the buttons on a built pair of tails.

THINGS TO WATCH FOR

    The window runs in an animator's scene, so nothing here imports a build
    module. rig_tail_picker_test.test_containment checks that.

    show_ui closes the window that is already open. It finds it by object
    name, through open_pickers. A module global wouldn't work: the shelf
    button loads the module again, and the old window would stay open with
    its script jobs running.

    Set _toggle_sel before selecting. Maya can report the new selection
    while the select command is still running.

    The installer treats this module as optional. The modules it calls are
    always installed, because the build uses them.

Functions:
    show_ui: open the window, closing the one that is open
    open_pickers: every Tail Picker window
    get_maya_window: Maya's main window, or None without one
    TailPicker: the window
'''

from contextlib import contextmanager

import maya.cmds as cmds
import maya.mel as mel
from rig_tail_qt import QtWidgets, QtCore, QtGui, wrapInstance

import rig_tail_matchpose as rt_matchpose
import rig_tail_meta as rt_meta
import rig_tail_pose as rt_pose
import rig_tail_space as rt_space

SPLINE_LABELS = ['Bot', 'Bot s', 'Mid', 'Top s', 'Top', 'Mid rot']
UPVEC_LABELS = ['Base', 'End']
ROW_COLUMNS = 8
IK_FAMILY = ('spline', 'ik', 'float')
# The tail list grows with the scene's tails between these, then scrolls
TAIL_ROWS_MIN = 4
TAIL_ROWS_MAX = 6
ROW_LABEL_WIDTH = 90
# The Rig row's buttons: the text, and the RigPart property with the control
RIG_BUTTONS = (('Root', 'root'), ('Cog', 'cog'))
# The selection toggles under Controls, by the mode rt_pose.controls takes
TOGGLES = (('All Controls', 'all', 'every control of the picked tails', ''),
           ('Base Control', 'base', "the picked tails' base controls",
            '. Can be on together with Active Mode'),
           ('Active Mode', 'active', "the controls the picked tails' current "
            'mode poses', '. Can be on together with Base Control'))
# The Pose and Key rows: the text, the TailPicker method, Maya's icon and the
# tooltip. ROW_TIP, on the name of each row, says which controls they act on
POSE_BUTTONS = (
    ('Copy', 'copy_pose', 'polyCopyUV', 'Copy the pose'),
    ('Paste', 'paste_pose', 'polyPasteUV', 'Paste the copied pose onto the picked tails'),
    ('Flip', 'flip', 'polyFlip', 'Swap the poses of the two sides'),
    ('Mirror', 'mirror', 'polyMirrorGeometry', 'Pose the other side as the mirror image'),
    ('Reset', 'reset', 'refresh', 'Put every channel back to its default'))
KEY_BUTTONS = (
    ('Copy', 'copy_keys', 'polyCopyUV',
     'Copy the keys at the current frame, or in the highlighted time range'),
    ('Paste', 'paste_keys', 'polyPasteUV',
     'Paste the copied keys from the current frame on, replacing the keys there'),
    ('Delete', 'delete_keys', 'delete',
     'Delete the keys at the current frame, or in the highlighted time range'),
    ('Key', 'key', 'setKeyframe', 'Key every channel, spaces included, at the current frame'),
    ('Offset', 'offset_keys', 'crvOffset',
     'Move all keys later from base to tip, each control by this many frames '
     'more than the one before'))
ROW_TIP = 'For the selected controls, or the whole picked tails if none is selected'
ICON_SIZE = 16

ACCENT = '#4A90E2'
# The Tail Builder's colors: Force Rebuild's burnt orange marks the current
# mode, Build Rig's olive a selection toggle that is on, and the yellow of
# Get from Selected Joints reads a selection
MODE_COLOR = '#8F3B12'
MODE_TEXT = '#E08A5C'
ON_COLOR = '#6B7A45'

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
    QPushButton:disabled {
        background-color: #303030;
        color: #666666;
        border-color: #444444;
    }
'''

TOGGLE_STYLE = f'''
    QPushButton {{
        background-color: #3a3a3a;
        color: #cccccc;
        border: 1px solid #555555;
        border-radius: 4px;
        padding: 6px 12px;
    }}
    QPushButton:hover {{ background-color: #4a4a4a; border-color: #666666; }}
    QPushButton:checked {{
        background-color: {ON_COLOR};
        color: white;
        border: 1px solid {ON_COLOR};
        font-weight: bold;
    }}
    QPushButton:checked:hover {{ background-color: #7C8C52; }}
'''

GET_STYLE = '''
    QPushButton {
        background-color: #F5D041;
        color: #555555;
        border: none;
        border-radius: 4px;
        padding: 6px 16px;
    }
    QPushButton:hover { background-color: #ECBE0C; }
    QPushButton:pressed { background-color: #A58509; }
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
    QPushButton:disabled {{
        background-color: #303030;
        color: #666666;
        border-color: #444444;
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
    QPushButton:disabled { color: #666666; }
'''

ROW_ACTIVE_STYLE = f'''
    QPushButton {{
        background: transparent;
        color: {MODE_TEXT};
        border: none;
        border-left: 3px solid {MODE_COLOR};
        text-align: left;
        padding: 2px 4px;
        font-weight: bold;
    }}
    QPushButton:hover {{ color: #ffffff; }}
'''

MODE_ACTIVE_STYLE = f'''
    QPushButton {{
        background-color: {MODE_COLOR};
        color: white;
        border: 1px solid {MODE_COLOR};
        border-radius: 4px;
        padding: 4px 8px;
        font-weight: bold;
    }}
    QPushButton:hover {{ background-color: #A6461A; }}
'''

# An Inherit choice is a setting that is on, not a mode, so it takes the
# toggles' olive rather than the mode's orange
INHERIT_ACTIVE_STYLE = f'''
    QPushButton {{
        background-color: {ON_COLOR};
        color: white;
        border: 1px solid {ON_COLOR};
        border-radius: 4px;
        padding: 4px 8px;
        font-weight: bold;
    }}
    QPushButton:hover {{ background-color: #7C8C52; }}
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
        self.setMinimumWidth(460)
        self.rig = None
        self._buttons = {}      # control -> pick button
        self._rows = []         # (label button, kind)
        self._rig_buttons = {}  # 'root' or 'cog' -> pick button
        self._rig_ctrls = {}    # 'root' or 'cog' -> control, or None
        self._last_rig = None   # the last tail shown, for the Rig row
        self._modes = {}        # mode name -> Switch Mode to button
        self._match_modes = {}  # mode name -> Match Pose to button
        self._combos = {}       # space control -> combo
        self._toggles = {}      # selection toggle mode -> button
        self._on = []           # the toggles that are on, by mode
        self._toggle_sel = set()  # the uuids they selected
        self._shown_mode = None # the picked tails' modes the marks show
        self._fk_upvec = False  # the shown tail's up-vector base turns FK's root
        self._copied_pose = {}  # what rt_pose.copy_pose returned
        self._copied_keys = {}  # and rt_pose.copy_keys
        self._jobs = []
        self._build()
        self.refresh(pick_first=True)
        self._start_jobs()

    # LAYOUT -----------------------------------------------------------

    def _build(self):
        layout = QtWidgets.QVBoxLayout(self)
        layout.setSpacing(8)
        layout.setContentsMargins(12, 10, 12, 10)

        # Title and descriptor as one heading, as in the other tools
        heading = QtWidgets.QVBoxLayout()
        heading.setSpacing(2)
        title = QtWidgets.QLabel('TAIL PICKER')
        title.setStyleSheet('font-size: 18px; font-weight: bold; color: #FFFFFF;')
        title.setAlignment(QtCore.Qt.AlignCenter)
        heading.addWidget(title)
        subtitle = QtWidgets.QLabel('Select, pose, match and switch the built tails')
        subtitle.setStyleSheet('font-size: 10px; color: #999999;')
        subtitle.setAlignment(QtCore.Qt.AlignCenter)
        heading.addWidget(subtitle)
        layout.addLayout(heading)
        author = QtWidgets.QLabel('author Daisy Jane @gnitemouse')
        author.setStyleSheet('font-size: 10px; font-weight: normal; color: #4A90E2;')
        author.setAlignment(QtCore.Qt.AlignRight)
        layout.addWidget(author)

        tails = _group_box('Tails')
        grid = QtWidgets.QGridLayout(tails)
        grid.setSpacing(6)
        self.tail_list = QtWidgets.QListWidget()
        self.tail_list.setStyleSheet(LIST_STYLE)
        self.tail_list.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.tail_list.setToolTip('The tails the window acts on')
        self.tail_list.itemSelectionChanged.connect(lambda: self._tail_picked())
        grid.addWidget(self.tail_list, 0, 0)
        side = QtWidgets.QVBoxLayout()
        side.setSpacing(4)
        for text, tip, fn in (
                ('Refresh', 'Find the tails in the scene again', self.refresh),
                ('Select All', 'Pick every tail', self.tail_list.selectAll),
                ('Select None', 'Pick no tail', self.tail_list.clearSelection)):
            button = _button(text, tip)
            button.clicked.connect(lambda _=False, f=fn: f())
            side.addWidget(button)
        side.addStretch(1)
        grid.addLayout(side, 0, 1)
        get = _button('Get from Selected', 'Pick the tails of the controls '
                      'selected in the scene', GET_STYLE)
        get.clicked.connect(lambda: self.get_from_selected())
        grid.addWidget(get, 1, 0, 1, 2)
        layout.addWidget(tails)

        controls = _group_box('Controls')
        box = QtWidgets.QVBoxLayout(controls)
        # Built once, outside rows_layout: _fill clears that one, and the
        # Rig row stays when no tail is picked
        for text, key in RIG_BUTTONS:
            button = _button(text, style=PICK_STYLE)
            button.setCheckable(True)
            button.clicked.connect(lambda _=False, k=key: self._rig_clicked([k]))
            self._rig_buttons[key] = button
        row, self.rig_label = self._control_row(
            'Rig', 'Pick the root and cog controls', self._rig_buttons.values())
        self.rig_label.clicked.connect(
            lambda: self._rig_clicked([key for _text, key in RIG_BUTTONS]))
        box.addLayout(row)
        self.rows_layout = QtWidgets.QVBoxLayout()
        self.rows_layout.setSpacing(3)
        box.addLayout(self.rows_layout)
        row = QtWidgets.QHBoxLayout()
        row.setSpacing(6)
        for text, mode, tip, more in TOGGLES:
            button = _button(text, f'Keep {tip} selected; click again to '
                             f'deselect them{more}', TOGGLE_STYLE)
            button.setCheckable(True)
            # PySide before 6.8 drops clicked's checked argument when the
            # slot has more than one defaulted parameter, so read the button
            button.clicked.connect(
                lambda _=False, m=mode, b=button: self.toggle_select(m, b.isChecked()))
            row.addWidget(button)
            self._toggles[mode] = button
        box.addLayout(row)
        self.controls_box = controls
        layout.addWidget(controls)

        modes = _group_box('Modes')
        box = QtWidgets.QVBoxLayout(modes)
        box.setSpacing(4)
        self.modes_layout = QtWidgets.QHBoxLayout()
        self.match_layout = QtWidgets.QHBoxLayout()
        for text, tip, lay in (
                ('Switch Mode to', "Switch the picked tails' mode; with "
                 "'Match pose when switching' on, the new mode holds the pose",
                 self.modes_layout),
                ('Match Pose to', "Pose the current mode's controls to the "
                 "pose another mode's controls hold, staying in the current "
                 'mode', self.match_layout)):
            row = QtWidgets.QHBoxLayout()
            label = QtWidgets.QLabel(text)
            label.setStyleSheet('color: #999999;')
            label.setToolTip(tip)
            label.setFixedWidth(ROW_LABEL_WIDTH)
            row.addWidget(label)
            row.addLayout(lay)
            box.addLayout(row)
        self.chk_match = QtWidgets.QCheckBox('Match pose when switching')
        # Off: a match takes a moment, a fit out of FK several seconds
        self.chk_match.setChecked(False)
        self.chk_match.setToolTip(
            "On: Switch Mode to poses the new mode's controls to hold the "
            'pose, then switches. Off: the raw switch, as the channel box '
            'does it')
        self.chk_key_mode = QtWidgets.QCheckBox('Key Mode')
        self.chk_key_mode.setChecked(True)
        self.chk_key_mode.setToolTip("The Key row includes each tail's mode switch")
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.chk_match)
        row.addStretch(1)
        row.addWidget(self.chk_key_mode)
        box.addLayout(row)
        self.modes_box = modes
        layout.addWidget(modes)

        pose = _group_box('Pose and Key')
        self.pose_box = pose
        # One grid, so that the buttons of the two rows line up
        grid = QtWidgets.QGridLayout(pose)
        grid.setSpacing(6)
        self._pose_buttons, self._key_buttons = {}, {}
        for i, (name, buttons, found) in enumerate((
                ('Pose', POSE_BUTTONS, self._pose_buttons),
                ('Key', KEY_BUTTONS, self._key_buttons))):
            label = QtWidgets.QLabel(name)
            label.setStyleSheet('color: #999999;')
            label.setToolTip(ROW_TIP)
            grid.addWidget(label, i, 0)
            for j, (text, method, icon, tip) in enumerate(buttons):
                button = _button(text, tip)
                button.setIcon(QtGui.QIcon(f':/{icon}.png'))
                button.setIconSize(QtCore.QSize(ICON_SIZE, ICON_SIZE))
                button.clicked.connect(lambda _=False, f=getattr(self, method): f())
                grid.addWidget(button, i, j + 1)
                grid.setColumnStretch(j + 1, 1)
                found[text] = button
        self.offset_frames = QtWidgets.QSpinBox()
        self.offset_frames.setRange(-99, 99)
        self.offset_frames.setValue(2)
        self.offset_frames.setToolTip('Frames from one control to the next for '
                                      'Offset. Negative: the tip moves first')
        # Beside its button, in the same cell of the grid
        cell = QtWidgets.QHBoxLayout()
        cell.setSpacing(3)
        cell.addWidget(self._key_buttons['Offset'], 1)
        cell.addWidget(self.offset_frames)
        grid.addLayout(cell, 1, len(KEY_BUTTONS))
        layout.addWidget(pose)

        inherit = _group_box('Inherit')
        row = QtWidgets.QHBoxLayout(inherit)
        label = QtWidgets.QLabel('Attrs from')
        label.setStyleSheet('color: #999999;')
        label.setToolTip('Where the stretch, twist and animation attributes '
                         'of the picked tails come from')
        label.setFixedWidth(ROW_LABEL_WIDTH)
        row.addWidget(label)
        self._inherit = {}
        for text, cog, tip in (
                ('Cog', True, "Use the cog's ALL TAILS attributes, shared with "
                 'every tail on Cog; a tail moves where its own values differ'),
                ('Base', False, "Use the attributes of each tail's own base "
                 'control, starting from the ALL TAILS values and keys, so '
                 'nothing moves')):
            button = _button(text, tip)
            button.clicked.connect(lambda _=False, c=cog: self.set_inherit(c))
            row.addWidget(button)
            self._inherit[cog] = button
        self.chk_key_inherit = QtWidgets.QCheckBox('Key Inherit')
        # Off: once the flag has keys, Cog and Base change part of the shot
        # instead of all of it
        self.chk_key_inherit.setChecked(False)
        self.chk_key_inherit.setToolTip(
            "The Key row includes each tail's Inherit setting. Once it has "
            'keys, Cog and Base set a key at the current frame')
        row.addSpacing(8)
        row.addWidget(self.chk_key_inherit)
        # One width, so that the two checkboxes line up on the right
        keyed = (self.chk_key_mode, self.chk_key_inherit)
        width = max(box.sizeHint().width() for box in keyed)
        for box in keyed:
            box.setFixedWidth(width)
        self.inherit_box = inherit
        layout.addWidget(inherit)

        spaces = _group_box('Spaces')
        self.spaces_layout = QtWidgets.QVBoxLayout(spaces)
        self.spaces_box = spaces
        layout.addWidget(spaces)

        self.status = QtWidgets.QLabel('')
        self.status.setStyleSheet('color: #999999; font-size: 10px;')
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        layout.addStretch(1)

    @staticmethod
    def _control_row(name, tip, buttons):
        '''A row of the Controls panel: (its layout, the button of its name).'''
        row = QtWidgets.QHBoxLayout()
        # Set here, because a row otherwise takes the spacing of the layout
        # it is added to, and the Rig row is in another one than the rest
        row.setSpacing(3)
        label = _button(name, tip, ROW_STYLE)
        label.setFixedWidth(ROW_LABEL_WIDTH)
        row.addWidget(label, 0, QtCore.Qt.AlignTop)
        grid = QtWidgets.QGridLayout()
        grid.setSpacing(3)
        for i, button in enumerate(buttons):
            grid.addWidget(button, i // ROW_COLUMNS, i % ROW_COLUMNS)
        row.addLayout(grid)
        row.addStretch(1)
        return row, label

    def _fill(self):
        '''Rebuild the control, mode and space panels for self.rig.'''
        for lay in (self.rows_layout, self.modes_layout, self.match_layout,
                    self.spaces_layout):
            _clear(lay)
        self._buttons, self._rows, self._combos = {}, [], {}
        self._modes, self._match_modes = {}, {}
        self._shown_mode = None
        rig = self.rig
        self._show_rig_row()
        # With no tail picked, only Tails and the Rig row of Controls show
        for button in self._toggles.values():
            button.setVisible(rig is not None)
        self.pose_box.setVisible(rig is not None)
        self.modes_box.setVisible(bool(rig and rig.modes))
        self.inherit_box.setVisible(bool(rig and rig.inherit_plug()))
        self.spaces_box.setVisible(bool(rig and rig.space_ctrls))
        notes = ('Pick a tail under Tails', 'No tail in the scene')
        if rig is None:
            self.controls_box.setTitle('Controls')
            self.status.setText(notes[0] if self.tail_list.count() else notes[1])
            return
        if self.status.text() in notes:
            self.status.setText('')
        self.controls_box.setTitle(f'Controls: {rig.rigname}')
        self._fk_upvec = rig.root_turn_ctrl is not None

        for name, kind, ctrls, labels in self._control_rows(rig):
            buttons = []
            for i, ctrl in enumerate(ctrls):
                text = labels[i] if labels and i < len(labels) else str(i + 1)
                button = _button(text, _short(ctrl), PICK_STYLE)
                button.setCheckable(True)
                button.clicked.connect(lambda _=False, c=ctrl: self._clicked([c]))
                buttons.append(button)
                self._buttons[ctrl] = button
            row, label = self._control_row(name, f'Pick every {name} control', buttons)
            label.clicked.connect(lambda _=False, c=list(ctrls): self._clicked(c))
            self.rows_layout.addLayout(row)
            self._rows.append((label, kind))

        # Switch Mode to follows the checkbox; Match Pose to stays in the mode
        for mode in rig.modes:
            button = _button(mode)
            button.clicked.connect(lambda _=False, m=mode: self.switch_mode(m))
            self.modes_layout.addWidget(button)
            self._modes[mode] = button
            button = _button(mode)
            button.clicked.connect(lambda _=False, m=mode: self.match_pose(m))
            self.match_layout.addWidget(button)
            self._match_modes[mode] = button

        for ctrl in rig.space_ctrls:
            combo = QtWidgets.QComboBox()
            combo.addItems(rt_space.spaces(ctrl))
            combo.setToolTip(f'What {_short(ctrl)} follows')
            combo.activated.connect(lambda i, c=ctrl: self.switch_space(c, i))
            # A widget per row, for _show_spaces to hide. In a form layout
            # the hidden rows would leave gaps in Qt 5
            line = QtWidgets.QWidget()
            row = QtWidgets.QHBoxLayout(line)
            row.setContentsMargins(0, 0, 0, 0)
            label = QtWidgets.QLabel(self._space_label(rig, ctrl))
            label.setMinimumWidth(ROW_LABEL_WIDTH)
            label.setToolTip(combo.toolTip())
            row.addWidget(label)
            row.addWidget(combo, 1)
            self.spaces_layout.addWidget(line)
            self._combos[ctrl] = combo

    def _rig_row_tail(self):
        '''
        The tail whose root and cog the Rig row selects: the shown one. With
        none picked it is the last one shown, or the first in the scene once
        that one is gone. None without a tail in the scene.
        '''
        if self._last_rig is None or not cmds.objExists(self._last_rig.node):
            rigs = rt_meta.find_rigs()
            self._last_rig = rigs[0] if rigs else None
        return self._last_rig

    def _show_rig_row(self):
        '''Find the root and cog again, and grey out the button of a missing one.'''
        rig = self._rig_row_tail()
        for _text, key in RIG_BUTTONS:
            ctrl = getattr(rig, key) if rig else None
            self._rig_ctrls[key] = ctrl
            button = self._rig_buttons[key]
            button.setEnabled(ctrl is not None)
            # The namespace says which character it is, so it stays on
            button.setToolTip(ctrl.split('|')[-1] if ctrl else
                              self._rig_missing(rig, key))
        self.rig_label.setEnabled(any(self._rig_ctrls.values()))

    @staticmethod
    def _rig_missing(rig, key):
        '''Why the Rig row has no control for key ('root' or 'cog').'''
        if rig is None:
            return 'No tail in the scene'
        if rig.cog is None:
            return ('The cog control is missing' if key == 'cog' else
                    'The root control is found through the cog, which is missing')
        return f"No root control above {rig.cog.split('|')[-1]}"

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
        if ctrl in rig.ik_ctrls:
            return 'IK tip'
        if ctrl in rig.float_ctrls:
            return 'Float tip'
        return _short(ctrl)

    def _fit_tail_list(self):
        '''Show the tails, between TAIL_ROWS_MIN and TAIL_ROWS_MAX rows.'''
        lst = self.tail_list
        # An empty list has no row to measure, so measure a font line
        row = lst.sizeHintForRow(0) if lst.count() else -1
        if row <= 0:
            row = lst.fontMetrics().height() + 4
        rows = max(TAIL_ROWS_MIN, min(TAIL_ROWS_MAX, lst.count()))
        # The style sheet's padding and border, and the frame, around the rows
        lst.setFixedHeight(rows * row + 2 * lst.frameWidth() + 8)

    # STATE ------------------------------------------------------------

    def refresh(self, pick_first=False):
        '''
        Find the tails again, keeping the ones picked where they remain.
        With pick_first, pick the first tail when none is: on opening, and
        in a scene just opened.
        '''
        picked = {i.data(QtCore.Qt.UserRole) for i in self.tail_list.selectedItems()}
        if pick_first:
            self._set_toggles([])
        self.tail_list.blockSignals(True)
        self.tail_list.clear()
        for rig in rt_meta.find_rigs():
            label = f'{rig.namespace}:{rig.rigname}' if rig.namespace else rig.rigname
            item = QtWidgets.QListWidgetItem(label)
            item.setData(QtCore.Qt.UserRole, rig.node)
            self.tail_list.addItem(item)
            item.setSelected(rig.node in picked)
        if pick_first and not self.tail_list.selectedItems() and self.tail_list.count():
            self.tail_list.item(0).setSelected(True)
        self.tail_list.blockSignals(False)
        self._fit_tail_list()
        self._tail_picked()

    def _tail_picked(self, node=None):
        '''
        Show node's tail, or the first picked one, and keep what the
        toggles select.
        '''
        if node is None:
            items = self.tail_list.selectedItems()
            node = items[0].data(QtCore.Qt.UserRole) if items else None
        self.rig = rt_meta.RigPart(node) if node and cmds.objExists(node) else None
        if self.rig is not None:
            self._last_rig = self.rig
        self._fill()
        if self._on:
            self._select_toggles(self._on)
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

    def _picked(self, label):
        '''The picked tails, warning when there are none.'''
        tails = self.tails()
        if not tails:
            self._report(f'{label}: pick a tail under Tails', warn=True)
        return tails

    def sync(self):
        '''Show the scene's selection, mode and spaces.'''
        if self.rig is not None and not cmds.objExists(self.rig.node):
            self.refresh()
            return
        self.sync_selection()
        if self.rig is None:
            return
        tails = self.tails()
        # timeChanged runs this every frame of playback: restyle only on a change
        state = tuple((r.node, r.mode(), r.inherits()) for r in tails)
        if state != self._shown_mode:
            self._shown_mode = state
            self._show_mode(self.rig.mode(), [r for r in tails if r.modes])
            self._show_spaces()
            self._show_inherit()
        for ctrl, combo in self._combos.items():
            if cmds.objExists(ctrl):
                combo.blockSignals(True)
                combo.setCurrentIndex(int(cmds.getAttr(f'{ctrl}.{rt_space.SPACE_ATTR}')))
                combo.blockSignals(False)

    def _show_mode(self, index, tails):
        '''
        Mark the shown tail's mode and the rows it poses. A Match Pose to
        button is on where some picked tail can be matched to its mode.
        '''
        kind = self.rig.mode_kinds[index] if index is not None else 'fk'
        for label, row_kind in self._rows:
            on = row_kind == kind or (row_kind == 'upvec' and (
                kind in IK_FAMILY or self._fk_upvec))
            label.setStyleSheet(ROW_ACTIVE_STYLE if on else ROW_STYLE)
        for i, mode in enumerate(self._modes):
            switch, match = self._modes[mode], self._match_modes[mode]
            current = i == index
            switch.setStyleSheet(MODE_ACTIVE_STYLE if current else BUTTON_STYLE)
            switch.setToolTip(f'{mode} is the current mode' if current else
                              f"Switch to {mode}; matched when 'Match pose "
                              "when switching' is on")
            checks = {rig: self._can_match_from(rig, mode) for rig in tails}
            checks = {rig: check for rig, check in checks.items() if check}
            match.setEnabled(any(ok for ok, _exact, _why in checks.values()))
            if self.rig in checks:
                here = self.rig.modes[index]
                ok, exact, why = checks[self.rig]
                match.setToolTip(
                    f"Pose {here}'s controls to {mode}'s pose, staying in {here}"
                    + ('' if ok and exact else
                       f' ({"fitted" if ok else "no match"}: {why})'))
            elif checks:
                match.setToolTip(f"Pose the other picked tails' controls to "
                                 f"{mode}'s pose, staying in their modes")
            else:
                match.setToolTip(f'The picked tails are in {mode}')

    def _show_spaces(self):
        '''
        Show the space menus of the base control, which moves the tail in
        every mode, and of the controls the current mode poses.
        '''
        # An FK-only rig has no mode index, and mode_controls then lists FK
        posed = [self.rig.basectrl] + self.rig.mode_controls(self.rig.mode() or 0)
        for ctrl, combo in self._combos.items():
            combo.parentWidget().setVisible(ctrl in posed)

    def _show_inherit(self):
        '''Mark where the shown tail's attributes come from.'''
        if not self.rig.inherit_plug():
            return
        cog = self.rig.inherits()
        for value, button in self._inherit.items():
            button.setStyleSheet(INHERIT_ACTIVE_STYLE if value == cog else BUTTON_STYLE)

    @staticmethod
    def _can_match_from(rig, mode):
        '''
        can_match for posing rig's current mode to mode's pose; None when
        rig is already in mode or has no such mode.
        '''
        try:
            source = rig.mode_index(mode)
        except ValueError:
            return None
        current = rig.mode()
        if current is None or current == source:
            return None
        return rt_matchpose.can_match(rig, current, source=source)

    def sync_selection(self):
        selected = _uuids(cmds.ls(sl=True))
        # A selection made anywhere else turns the toggles off
        if self._on and selected != self._toggle_sel:
            self._set_toggles([])
        for ctrl, button in self._buttons.items():
            button.setChecked(bool(selected) and bool(_uuids([ctrl]) & selected))
        for key, button in self._rig_buttons.items():
            # A missing one is turned off too: a click has just checked it
            ctrl = self._rig_ctrls[key]
            button.setChecked(bool(ctrl) and bool(_uuids([ctrl]) & selected))

    # ACTIONS ----------------------------------------------------------

    def get_from_selected(self):
        '''Pick the tails of the selected controls, the first one shown.'''
        rigs = []
        for node in cmds.ls(sl=True) or []:
            rig = rt_meta.rig_from_node(node)
            # Every tail shares the cog, so it picks none of them
            if rig is None or (rig.cog and _uuids([node]) == _uuids([rig.cog])):
                continue
            if rig not in rigs:
                rigs.append(rig)
        if not rigs:
            self._report('Get from Selected: select a control of a tail', warn=True)
            return []
        nodes = [r.node for r in rigs]
        lst = self.tail_list
        lst.blockSignals(True)
        lst.clearSelection()
        for i in range(lst.count()):
            item = lst.item(i)
            item.setSelected(item.data(QtCore.Qt.UserRole) in nodes)
            if item.data(QtCore.Qt.UserRole) == nodes[0]:
                lst.scrollToItem(item)
        lst.blockSignals(False)
        self._tail_picked(nodes[0])
        self._report(f"Picked {', '.join(rt_meta.rig_label(r) for r in rigs)}")
        return rigs

    def _clicked(self, ctrls):
        mods = QtWidgets.QApplication.keyboardModifiers()
        if mods & QtCore.Qt.ShiftModifier:
            self.pick(ctrls, 'toggle')
        elif mods & QtCore.Qt.ControlModifier:
            self.pick(ctrls, 'remove')
        else:
            self.pick(ctrls)

    def _rig_clicked(self, keys):
        '''
        Pick the root, the cog or both. They are looked up again here, so one
        that was deleted since the row was filled gives a message.
        '''
        if not cmds.objExists(self._last_rig.node):
            # Its tail is gone. The next one may be another character's, so
            # show the new list instead of selecting that one's controls
            self.refresh()
            self._report('Rig: the tail it belonged to is gone; the list is '
                         'up to date again', warn=True)
            return
        self._show_rig_row()
        ctrls = [self._rig_ctrls[key] for key in keys if self._rig_ctrls[key]]
        if ctrls:
            self._clicked(ctrls)
        missing = [self._rig_missing(self._last_rig, key) for key in keys
                   if not self._rig_ctrls[key]]
        if missing:
            self._report('; '.join(missing), warn=True)
            # The click checked the button, and nothing was selected
            self.sync_selection()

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

    def toggle_select(self, mode, on=True):
        '''
        Turn a selection toggle ('all', 'base', 'active') on, selecting
        those controls of every picked tail, or off, deselecting them.
        'base' and 'active' can be on together. 'all' has their controls
        too, so it is never on with them.
        '''
        others = [m for m in self._on if m != mode]
        if on:
            if not self._picked('Select'):
                self._set_toggles([])
                return
            if mode == 'all' or 'all' in others:
                others = []
            self._select_toggles(others + [mode])
        elif others:
            self._select_toggles(others)
        else:
            ctrls = self._toggle_ctrls(mode)
            self._set_toggles([])
            if ctrls:
                cmds.select(ctrls, d=True)
        self.sync_selection()

    def _toggle_ctrls(self, mode):
        '''The controls of the picked tails that a toggle selects.'''
        return [c for c in rt_pose.controls(self.tails(), mode) if cmds.objExists(c)]

    def _set_toggles(self, modes):
        '''Turn these toggles on, and the others off.'''
        self._on = list(modes)
        if not modes:
            self._toggle_sel = set()
        for name, button in self._toggles.items():
            button.setChecked(name in modes)

    def _select_toggles(self, modes):
        '''
        Turn these toggles on and select their controls of the picked tails.
        One that has no controls there goes off.
        '''
        found = {mode: self._toggle_ctrls(mode) for mode in modes}
        self._set_toggles([mode for mode in modes if found[mode]])
        ctrls = [c for mode in modes for c in found[mode]]
        if not ctrls:
            return
        # Before selecting: SelectionChanged can run inside cmds.select, and
        # would turn the toggles off against the old set
        self._toggle_sel = _uuids(ctrls)
        cmds.select(ctrls, r=True)

    def switch_mode(self, mode, match=None):
        '''
        Switch every picked tail, as one undo step: matched
        (match_and_switch) or raw; match=None follows the checkbox.
        '''
        if match is None:
            match = self.chk_match.isChecked()
        tails = self._picked(mode)
        done = []
        with rt_matchpose.undo_chunk('rigTail picker switch'), self._busy():
            for rig in tails:
                if not rig.modes:
                    continue
                name = rt_meta.rig_label(rig)
                if not match:
                    ok = self._run(f'{name}: {mode}', rig.set_mode, mode)
                else:
                    try:
                        supported, _exact, why = rt_matchpose.can_match(rig, mode)
                    except ValueError as exc:
                        self._report(str(exc), warn=True)
                        continue
                    if not supported:
                        self._report(f'{name}: cannot match to {mode}: {why}', warn=True)
                        continue
                    self._working(f'Matching {name} to {mode}...')
                    ok = self._run(f'{name}: {mode}',
                                   rt_matchpose.match_and_switch, rig, mode)
                if ok is not None:
                    done.append(name)
            # Keep the toggles' selection. Active Mode follows the new mode
            if done and self._on:
                self._select_toggles(self._on)
        self.sync()
        if done:
            self._report(f"{mode}{' matched' if match else ''}: {', '.join(done)}")

    def match_pose(self, mode):
        '''
        Pose each picked tail's current mode to the pose that mode's
        controls hold, and stay in the current mode, as one undo step.

        The tail is switched to mode without matching, so the joints take
        mode's pose. match_and_switch then takes it back to its own mode,
        holding that pose. Only controls that the two modes share are
        written on mode's side: the up-vectors within the IK modes, and
        the up-vector base and the stretch attribute into FK.

        A tail that can't be matched is left out with a warning, before the
        undo step begins.
        '''
        tails = self._picked(f'Match Pose to {mode}')
        ready, refused = [], False
        for rig in tails:
            check = self._can_match_from(rig, mode) if rig.modes else None
            if check is None:
                continue
            current = rig.modes[rig.mode()]
            ok, _exact, why = check
            if ok:
                try:
                    rt_matchpose.check_match(rig, current, source=mode)
                except (ValueError, NotImplementedError) as exc:
                    ok, why = False, exc
            if ok:
                ready.append((rig, current))
            else:
                refused = True
                self._report(f'{rt_meta.rig_label(rig)}: cannot match {current} to '
                             f'{mode}: {why}', warn=True)
        if ready:
            self._match_tails(ready, mode)
        elif tails and not refused:
            self._report(f'Match Pose to {mode}: nothing to match')

    def _match_tails(self, ready, mode):
        '''Match each (tail, its current mode) to mode's pose, as one undo step.'''
        done = []
        # Auto Key would key the switch on the way through mode
        with rt_matchpose.undo_chunk('rigTail picker match pose'), \
                rt_matchpose.auto_key_off(), self._busy():
            for rig, current in ready:
                name = rt_meta.rig_label(rig)
                self._working(f'Matching {name} {current} to {mode}...')
                out = self._run(f'{name}: {current} matched to {mode}',
                                self._match_from, rig, mode)
                if isinstance(out, dict):
                    done.append(name)
            if done and self._on:
                self._select_toggles(self._on)
        self.sync()
        if done:
            self._report(f"Matched to {mode}: {', '.join(done)}")

    @staticmethod
    def _match_from(rig, mode):
        '''Switch raw to mode, then match back into the current mode.'''
        current = rig.mode()
        rig.set_mode(mode)
        try:
            return rt_matchpose.match_and_switch(rig, current)
        except Exception:
            # Back to where the tail was, so a refusal leaves it in its mode
            rig.set_mode(current)
            raise

    @contextmanager
    def _busy(self):
        '''A wait cursor while a switch, a match or a Pose or Key call runs.'''
        try:
            cmds.waitCursor(state=True)
        except RuntimeError:
            pass
        try:
            yield
        finally:
            try:
                if cmds.waitCursor(q=True, state=True):
                    cmds.waitCursor(state=False)
            except RuntimeError:
                pass

    def _working(self, text):
        '''Show text in the status line now, before a slow call blocks.'''
        self.status.setText(text)
        self.status.repaint()

    def _pose_target(self, label):
        '''
        The selected controls of the picked tails, or the picked tails when
        none of theirs is selected; None when no tail is picked.
        '''
        tails = self._picked(label)
        if not tails:
            return None
        selected = _uuids(cmds.ls(sl=True))
        ctrls = [c for rig in tails for c in rig.controls()
                 if selected and _uuids([c]) & selected]
        return ctrls or tails

    def _pose(self, label, fn, **kwargs):
        '''Run a call of rt_pose on the target; what it returns, or None.'''
        target = self._pose_target(label)
        if target is not None:
            with self._busy():
                return self._run(label, fn, target, **kwargs)
        return None

    def reset(self):
        self._pose('Reset', rt_pose.reset)

    def mirror(self):
        self._pose('Mirror', rt_pose.mirror)

    def flip(self):
        self._pose('Flip', rt_pose.mirror, flip=True)

    def copy_pose(self):
        '''Keep the target's pose for paste_pose.'''
        pose = self._pose('Copy Pose', rt_pose.copy_pose)
        if pose:
            self._copied_pose = pose
            self._report(f'Copied the pose of {self._names(pose)}')

    def paste_pose(self):
        if not self._copied_pose:
            self._report('Paste Pose: copy a pose first', warn=True)
            return
        self._pose('Paste Pose', lambda target: rt_pose.paste_pose(
            self._copied_pose, target))

    def _key_flags(self):
        '''What the Key calls include besides the channels of the controls.'''
        return {'switch': self.chk_key_mode.isChecked(),
                'inherit': self.chk_key_inherit.isChecked()}

    def key(self):
        self._pose('Key', rt_pose.key, **self._key_flags())

    def offset_keys(self):
        step = self.offset_frames.value()
        if self._pose('Offset Keys', rt_pose.offset_keys, step=step):
            self._report(f'Offset the keys, {step:+d} frames from one control to the next')

    def copy_keys(self):
        '''
        Keep the target's keys for paste_keys. Without any, the last copy
        stays.
        '''
        frames = self._highlighted()
        keys = self._pose('Copy Keys', rt_pose.copy_keys, frames=frames,
                          **self._key_flags())
        if keys:
            self._copied_keys = keys
            self._report(f"Copied the keys of {self._names(keys['tails'])}, "
                         f'{self._frames_text(frames)}')

    def paste_keys(self):
        if not self._copied_keys:
            self._report('Paste Keys: copy keys first', warn=True)
            return
        self._pose('Paste Keys', lambda target: rt_pose.paste_keys(
            self._copied_keys, target, **self._key_flags()))

    def delete_keys(self):
        frames = self._highlighted()
        if self._pose('Delete Keys', rt_pose.delete_keys, frames=frames,
                      **self._key_flags()):
            self._report(f'Deleted the keys, {self._frames_text(frames)}')

    @staticmethod
    def _highlighted():
        '''
        (first, last) frame highlighted on the time slider, or None without a
        highlight. Maya gives the frame after the last one as its end.
        '''
        # The name is empty in mayapy, which has no time slider
        slider = mel.eval('global string $gPlayBackSlider; '
                          'string $rtSlider = $gPlayBackSlider;')
        if not slider or not cmds.timeControl(slider, q=True, rangeVisible=True):
            return None
        first, end = cmds.timeControl(slider, q=True, rangeArray=True)
        return first, end - 1

    @staticmethod
    def _frames_text(frames):
        first, last = frames or [cmds.currentTime(q=True)] * 2
        return f'frame {first:g}' if first == last else f'frames {first:g} to {last:g}'

    @staticmethod
    def _names(copied):
        '''The tails in a copy, by name.'''
        return ', '.join(f'{ns}:{name}' if ns else name for ns, name in copied)

    def set_inherit(self, cog):
        '''
        Take the picked tails' attributes from the cog (cog=True) or from
        their own base controls.
        '''
        tails = [r for r in self._picked('Inherit') if r.inherit_plug()]
        where = 'Cog' if cog else 'Base'
        done, refused = [], []
        with rt_matchpose.undo_chunk('rigTail picker inherit'):
            for rig in tails:
                try:
                    if rt_matchpose.switch_inherit(rig, cog):
                        done.append(rt_meta.rig_label(rig))
                except ValueError as exc:
                    refused.append(str(exc))
        self.sync()
        if refused:
            self._report('; '.join(refused), warn=True)
        elif done:
            self._report(f"Inherit {where}: {', '.join(done)}")
        elif tails:
            self._report(f'The picked tails already inherit from {where}')

    def switch_space(self, ctrl, space):
        name = rt_space.spaces(ctrl)[space] if isinstance(space, int) else space
        self._run(f'{_short(ctrl)} in {name}', rt_space.switch_space, space, ctrl)

    def _run(self, label, fn, *args, **kwargs):
        '''
        Run an API call, and show a refusal in the status line instead of
        raising it; None after a refusal. The API calls return what they
        changed and warn themselves when that is nothing, so an empty
        result shows as nothing changed. The status line lists the tails
        the call switched to Base to change an attribute they inherited.
        '''
        before = self._inheriting()
        try:
            out = fn(*args, **kwargs)
        except (ValueError, RuntimeError) as exc:
            self._report(f'{label}: {exc}', warn=True)
            self.sync()
            return None
        freed = sorted(before - self._inheriting())
        note = f" ({', '.join(freed)} now Inherit: Base)" if freed else ''
        if out is not None and not out and not freed:
            self._report(f'{label}: nothing changed (see the Script Editor)')
        else:
            self._report(label + note)
        self.sync()
        return True if out is None else out

    @staticmethod
    def _inheriting():
        '''The tails in the scene taking their attributes from the cog.'''
        return {f'{r.namespace}:{r.rigname}' if r.namespace else r.rigname
                for r in rt_meta.find_rigs() if r.inherits()}

    def _report(self, text, warn=False):
        self.status.setText(text)
        if warn:
            cmds.warning(f'rigTail picker: {text}')

    # SCENE FOLLOWING --------------------------------------------------

    def _start_jobs(self):
        def opened():
            self.refresh(pick_first=True)

        events = (('SelectionChanged', self.sync_selection),
                  ('timeChanged', self.sync), ('Undo', self.sync),
                  ('Redo', self.sync), ('SceneOpened', opened),
                  ('NewSceneOpened', opened))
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
    '''
    Every Tail Picker window, from any import of this module. With
    visible=False, also the closed ones not yet deleted.
    '''
    return [widget for widget in QtWidgets.QApplication.topLevelWidgets()
            if widget.objectName() == 'rigTailPicker'
            and (widget.isVisible() or not visible)]


def show_ui():
    '''
    Show the Tail Picker, closing any previous one.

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
