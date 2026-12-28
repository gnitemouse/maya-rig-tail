'''
# rig_tail_build_ui.py
author: Daisy Jane @gnitemouse

The Tail Builder window and its editors.

This header is a guide to the module. It covers what the window does with
the settings, how it stays in step with Tail Setup, and how to add to it.
For what each button and option does, see Tail Builder in
rig_tail_documentation.md.

USING IT

        import rig_tail_build_ui
        rig_tail_build_ui.show_ui()

HOW THE WINDOW WORKS

    1. load_current_values fills the fields from rig_tail_constants, and
       save_current_values writes them back, on a build and on close.
    2. Build Rig checks that there is something to build, writes the fields,
       and asks the two questions below. It then calls
       rig_tail.rig_tail_multiple, and closes the window if the build works.
    3. Force Rebuild does the same with FORCE_REBUILD on. That is set for
       the one click and never saved.
    4. Remove Rig asks first, then calls rig_tail_cleanup.remove_rig.

    The editors write to rig_tail_constants when OK is clicked. Renaming and
    removing a built part in RigPartsEditor change the scene right away.

HOW THE TWO WINDOWS STAY IN STEP

    Tail Builder and Tail Setup share one set of settings. Each has some of
    them in its own fields and writes those back later. With both open, one
    could write old values over a config that the other has loaded. So the
    window that changes something calls one of these:

        reload_windows    after Load Config. The other window reads its
                          fields again.
        commit_windows    before Save Config. Every open window writes its
                          fields, so the file has the changes of both.
        refresh_windows   after a change to rig parts, names, sizes or the
                          root name. The other window redraws its summary.

    The windows find each other by object name (settings_windows). The shelf
    buttons reload these modules, so a module global would be lost while its
    window is still open.

ADDING TO IT

    A new option: add its setting to rig_tail_constants, a checkbox in
    setup_ui, and a line in load_current_values and in save_current_values.
    If update_display shows it, call refresh_windows after changing it.

THINGS TO WATCH FOR

    Get Qt from rig_tail_qt, never from PySide.

    Build Rig asks two questions, and Cancel on either changes nothing:

        confirm_unpainted_influences   before a build adds joints without
                                       weights to a painted mesh. Such a rig
                                       looks finished, but the mesh doesn't
                                       follow the new joints.
        confirm_losses                 before a build deletes work on the
                                       controls. rig_tail_keep.losses
                                       decides what counts as work, from the
                                       settings the fields were written to.

    Build Rig and Remove Rig refuse to run on an older rig_tail or
    rig_tail_cleanup in the session, and ask for Tail Reload.

Functions:
    show_ui: open the Tail Builder, closing the one that is open
    get_maya_window: Maya's main window, for parenting
    settings_windows: the open Tail Builder and Tail Setup windows
    commit_windows: write the fields of every open window
    reload_windows: read the fields again in the other window
    refresh_windows: redraw the summary of the other window
    RigTailUI: the Tail Builder window
    RigPartsEditor: the editor for the list of rig parts
    NamingTemplateEditor: the editor for naming templates
    ConstantsEditor: the editor for control counts and sizes
'''

import os

import maya.OpenMayaUI as omui
import maya.cmds as cmds
from rig_tail_qt import QtWidgets, QtCore, QtGui, wrapInstance
import rig_tail_cache as rt_cache
import rig_tail_constants as rt_constants
import rig_tail_naming as rt_naming

# The Builder and Setup windows each hold some of the shared settings in
# their own fields and write them back on close, so with both open, each has
# to know when the other loads, saves or edits the settings. They find each
# other, and show_ui finds its own previous window, by object name: the shelf
# buttons drop these modules before every launch, and a module global goes
# with them while the window stays open.
BUILDER_NAME = 'rigTailBuilder'
SETUP_NAME = 'rigTailSetup'


def settings_windows(names=(BUILDER_NAME, SETUP_NAME), visible=True):
    '''The open Builder and Setup windows, from any import of their modules.

    With visible=False, also the closed ones not yet deleted.

    '''
    app = QtWidgets.QApplication.instance()
    if not isinstance(app, QtWidgets.QApplication):
        return []
    return [widget for widget in app.topLevelWidgets()
            if widget.objectName() in names
            and (widget.isVisible() or not visible)]


def commit_windows(source):
    '''Write the fields of source and every other open window into
    rig_tail_constants, so a config saved from one window holds what is on
    screen in both.'''
    source.commit_fields()
    for window in settings_windows():
        if window is not source:
            window.commit_fields()


def reload_windows(source):
    '''Read the fields of every open window but source again from
    rig_tail_constants, after source loaded a config. Otherwise the other
    window keeps the old values and writes them back over the loaded ones on
    its next build, run or close.'''
    for window in settings_windows():
        if window is not source:
            window.load_current_values()


def refresh_windows(source):
    '''Redraw the summary of every open window but source, after source
    edited settings that no window holds in a field (RIGPARTS, ROOT, naming,
    sizes).'''
    for window in settings_windows():
        if window is not source:
            window.update_display()


class RigTailUI(QtWidgets.QDialog):
    '''Main Tail Builder window.'''

    # Label column of the configuration summary's list settings, sized to
    # its longest label so their values line up. The counts and control
    # sizes below keep their own inline layout.
    SUMMARY_W = len('IKFK_MODES')

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName(BUILDER_NAME)
        self.setWindowTitle('Tail Builder')
        self.setMinimumWidth(500)
        self.setup_ui()
        self.load_current_values()
        # Fit the height to the content so no empty space is left under the
        # buttons. Opens wider than the minimum width: the geometry and cog
        # toggles nearly fill a row of the minimum width on their own, and
        # would then sit with no gap to group them.
        self.resize(560, self.sizeHint().height())

    def setup_ui(self):
        '''Build the main window layout.'''
        main_layout = QtWidgets.QVBoxLayout(self)
        main_layout.setSpacing(10)
        main_layout.setContentsMargins(15, 10, 15, 10)

        # The title and its one-line description are one heading, so they
        # sit in their own tight layout instead of taking the main spacing.
        title_layout = QtWidgets.QVBoxLayout()
        title_layout.setSpacing(2)
        title = QtWidgets.QLabel('TAIL BUILDER')
        title.setStyleSheet('font-size: 18px; font-weight: bold; color: #FFFFFF;')
        title.setAlignment(QtCore.Qt.AlignCenter)
        title_layout.addWidget(title)

        subtitle = QtWidgets.QLabel('Build FK / IK / spline controls on the tail skeleton')
        subtitle.setStyleSheet('font-size: 10px; color: #999999;')
        subtitle.setAlignment(QtCore.Qt.AlignCenter)
        title_layout.addWidget(subtitle)
        main_layout.addLayout(title_layout)

        author = QtWidgets.QLabel('author Daisy Jane @gnitemouse')
        author.setStyleSheet('font-size: 10px; font-weight: normal; color: #4A90E2;')
        author.setAlignment(QtCore.Qt.AlignRight)
        main_layout.addWidget(author)

        display_group = self.create_group_box('Current Configuration')
        display_layout = QtWidgets.QVBoxLayout()

        self.txt_display = QtWidgets.QTextEdit()
        self.txt_display.setReadOnly(True)
        self.txt_display.setMaximumHeight(120)
        self.txt_display.setStyleSheet('''
            QTextEdit {
                background-color: #2b2b2b;
                color: #cccccc;
                font-family: Consolas, monospace;
                font-size: 11px;
                border: 1px solid #555555;
                border-radius: 4px;
                padding: 2px 20px;
            }
        ''')
        self.txt_display.document().setDocumentMargin(4)
        self.txt_display.setToolTip('Summary of build configuration')
        display_layout.setContentsMargins(8, 2, 8, 2)
        display_layout.setSpacing(4)
        display_layout.addWidget(self.txt_display)

        config_file_layout = QtWidgets.QHBoxLayout()
        lbl_config = QtWidgets.QLabel('File:')
        lbl_config.setMinimumWidth(24)

        self.txt_config = QtWidgets.QLineEdit()
        self.txt_config.setPlaceholderText('Default')
        self.txt_config.setStyleSheet('''
            QLineEdit {
                background-color: #2b2b2b;
                color: #4A90E2;
                font-size: 10px;
                border: 1px solid #555555;
                border-radius: 10px;
                padding: 2px 14px;
            }
            QLineEdit:focus {
                border-color: #F5D041;
            }
        ''')
        self.txt_config.setToolTip(
            'Config file in effect (Default = built-in). Type a path and '
            'press Enter to load it; Load/Save Config update it too.')
        self.txt_config.returnPressed.connect(self.load_config_from_text)
        config_file_layout.addWidget(lbl_config)
        config_file_layout.addWidget(self.txt_config)
        display_layout.addLayout(config_file_layout)

        config_btn_layout = QtWidgets.QHBoxLayout()
        self.btn_load_config = QtWidgets.QPushButton('Load Config')
        self.btn_save_config = QtWidgets.QPushButton('Save Config')
        self.btn_load_config.setToolTip('Import all settings from a JSON config file.')
        self.btn_save_config.setToolTip('Export all settings to a JSON config file.')
        self.btn_load_config.clicked.connect(self.load_config)
        self.btn_save_config.clicked.connect(self.save_config)
        self.style_button(self.btn_load_config, 0)
        self.style_button(self.btn_save_config, 0)
        config_btn_layout.addWidget(self.btn_load_config)
        config_btn_layout.addWidget(self.btn_save_config)
        display_layout.addLayout(config_btn_layout)
        display_layout.addSpacing(8)

        display_group.setLayout(display_layout)
        main_layout.addWidget(display_group)

        options_group = self.create_group_box('Build Options')
        options_layout = QtWidgets.QVBoxLayout()
        options_layout.setSpacing(8)

        root_layout = QtWidgets.QHBoxLayout()
        root_label = QtWidgets.QLabel('Root Name:')
        root_label.setMinimumWidth(100)
        self.txt_root = QtWidgets.QLineEdit()
        self.txt_root.setPlaceholderText('e.g. tail_root_grp')
        self.txt_root.setToolTip(
            'Name of the rig root group (ROOT). A trailing group label '
            'is stripped, e.g. tail_root_grp -> tail_root.')
        self.txt_root.editingFinished.connect(self.apply_root_name)
        self.txt_root.setStyleSheet('''
            QLineEdit {
                background-color: #3a3a3a;
                color: #cccccc;
                font-size: 11px;
                border: 1px solid #4A90E2;
                border-radius: 4px;
                padding: 4px 6px;
            }
            QLineEdit:focus {
                border-color: #F5D041;
            }
        ''')
        root_layout.addWidget(root_label)
        root_layout.addWidget(self.txt_root)
        options_layout.addLayout(root_layout)
        options_layout.addSpacing(8)

        # Build: two rows of two columns.
        #   Row 1: FK          Indiv FK (requires FK)
        #   Row 2: IK          Stretchy (requires IK)
        self.chk_fk = QtWidgets.QCheckBox('FK')
        self.chk_ik = QtWidgets.QCheckBox('IK')
        self.chk_indiv_fk = QtWidgets.QCheckBox('Indiv FK')
        self.chk_stretchy = QtWidgets.QCheckBox('Stretchy')
        # getattr defaults: reopening the tool reloads the code modules but
        # not rig_tail_constants, which holds the session's settings, so a
        # constant added to the code after this session started may be
        # missing from the loaded module. Fall back rather than fail.
        self.chk_fk.setChecked(rt_constants.BUILD_FK)
        self.chk_ik.setChecked(rt_constants.BUILD_IK)
        self.chk_indiv_fk.setChecked(rt_constants.INDIV_FK)
        self.chk_stretchy.setChecked(True)
        # First-column boxes share a width so the second column aligns
        self.chk_fk.setMinimumWidth(52)
        self.chk_ik.setMinimumWidth(52)
        self.chk_fk.toggled.connect(self.on_build_mode_changed)
        self.chk_ik.toggled.connect(self.on_build_mode_changed)
        self.chk_fk.setToolTip(
            'A few controls that slide along the tail, each bending the '
            'joints within its falloff. One of FK/IK must stay checked.')
        self.chk_ik.setToolTip(
            'Spline IK driven by cluster controls, giving the SplineIK, '
            'IK and Float modes. One of FK/IK must stay checked.')
        self.chk_indiv_fk.setToolTip(
            'A control at every joint for direct rotation, alongside the '
            'sliding FK controls. Requires FK.')
        self.chk_stretchy.setToolTip(
            'Squash and stretch dials for whichever chains are built. IK '
            'also stretches on its own as its controls pull the curve; '
            'variable FK follows the slider only.')
        self.style_checkbox(self.chk_fk)
        self.style_checkbox(self.chk_ik)
        self.style_checkbox(self.chk_indiv_fk, sub=True)
        self.style_checkbox(self.chk_stretchy, sub=True)

        build_row1 = QtWidgets.QHBoxLayout()
        build_label = QtWidgets.QLabel('Build:')
        build_label.setMinimumWidth(100)
        build_row1.addWidget(build_label)
        build_row1.addWidget(self.chk_fk)
        build_row1.addWidget(self.chk_indiv_fk)
        build_row1.addStretch()
        options_layout.addLayout(build_row1)

        build_row2 = QtWidgets.QHBoxLayout()
        build_empty_label = QtWidgets.QLabel('')
        build_empty_label.setMinimumWidth(100)
        build_row2.addWidget(build_empty_label)
        build_row2.addWidget(self.chk_ik)
        build_row2.addWidget(self.chk_stretchy)
        build_row2.addStretch()
        options_layout.addLayout(build_row2)
        options_layout.addSpacing(8)

        features_layout = QtWidgets.QHBoxLayout()
        features_label = QtWidgets.QLabel('Features:')
        features_label.setMinimumWidth(100)
        self.chk_wave = QtWidgets.QCheckBox('Wave')
        self.chk_curl = QtWidgets.QCheckBox('Curl')
        self.chk_noise = QtWidgets.QCheckBox('Noise')
        self.chk_loop = QtWidgets.QCheckBox('Loop')
        self.chk_wave.setChecked(False)
        self.chk_curl.setChecked(False)
        self.chk_noise.setChecked(False)
        self.chk_loop.setChecked(False)
        self.chk_wave.setToolTip(
            'A travelling sine ripple along the tail, with amplitude and '
            'frequency per axis.')
        self.chk_curl.setToolTip(
            'Rolls the tail up around its base, per axis.')
        self.chk_noise.setToolTip(
            'Random jitter on the joints, for organic motion.')
        self.chk_loop.setToolTip(
            'Cycles wave, curl and noise seamlessly over the timeline.')
        self.style_checkbox(self.chk_wave)
        self.style_checkbox(self.chk_curl)
        self.style_checkbox(self.chk_noise)
        self.style_checkbox(self.chk_loop)
        features_layout.addWidget(features_label)
        features_layout.addWidget(self.chk_wave)
        features_layout.addWidget(self.chk_curl)
        features_layout.addWidget(self.chk_noise)
        features_layout.addWidget(self.chk_loop)
        features_layout.addStretch()
        options_layout.addLayout(features_layout)
        options_layout.addSpacing(8)

        toggles_layout = QtWidgets.QHBoxLayout()
        self.chk_main = QtWidgets.QCheckBox('All Tails (Attrs on Cog)')
        self.chk_main.setEnabled(len(rt_constants.RIGPARTS) > 1)
        self.chk_main.setToolTip(
            'Drive every tail from one ALL section on the cog, with a '
            'per-tail Override to opt out. Needs 2+ rig parts.')
        self.chk_bind = QtWidgets.QCheckBox('Bind Geometry')
        self.chk_bind.setToolTip(
            'Bind each mesh named after a rig part to that part\'s BN '
            'joints. Off leaves geometry untouched, bound or not, for '
            'meshes another department owns or a model that is not '
            'final. The rig still builds and drives its joints.')
        self.chk_bind.toggled.connect(self.on_bind_geometry_changed)
        self.style_checkbox(self.chk_main)
        self.style_checkbox(self.chk_bind)
        toggles_layout.addStretch(1)
        toggles_layout.addWidget(self.chk_main)
        toggles_layout.addStretch(1)
        toggles_layout.addWidget(self.chk_bind)
        toggles_layout.addStretch(1)
        options_layout.addLayout(toggles_layout)
        options_layout.addSpacing(8)

        # What a rebuild keeps. Build Rig and Force Rebuild both follow
        # these. Keep Weights only means something while the build binds, so
        # it is grayed out with Bind Geometry off.
        keep_layout = QtWidgets.QHBoxLayout()
        self.chk_keep = QtWidgets.QCheckBox('Keep Weights')
        self.chk_keep.setToolTip(
            'Add rig joints to existing skinClusters at weight 0, so '
            'painted weights survive. Off rebinds from scratch. Only '
            'applies while Bind Geometry is on.')
        self.chk_keep_keys = QtWidgets.QCheckBox('Keep Keys')
        self.chk_keep_keys.setToolTip(
            'Keep the pose, keys, dials, driven keys, Space and IKFK mode '
            'of the controls. Off puts the controls back at rest.')
        self.chk_keep_constraints = QtWidgets.QCheckBox('Keep Constraints')
        self.chk_keep_constraints.setToolTip(
            'Keep the constraints you added to controls and their groups. '
            'Off deletes them.')
        self.chk_keep_shapes = QtWidgets.QCheckBox('Keep Shapes')
        self.chk_keep_shapes.setToolTip(
            'Keep the curves and colors of the controls. Control sizes then '
            'only count for new controls. Off builds them again, except the '
            'types ticked Preserve in Edit Constants: Control Size.')
        keep_layout.addStretch(1)
        for box in (self.chk_keep, self.chk_keep_keys,
                    self.chk_keep_constraints, self.chk_keep_shapes):
            self.style_checkbox(box)
            keep_layout.addWidget(box)
            keep_layout.addStretch(1)
        options_layout.addLayout(keep_layout)

        options_group.setLayout(options_layout)
        main_layout.addWidget(options_group)

        editors_group = self.create_group_box('Configuration Editor')
        editors_layout = QtWidgets.QVBoxLayout()
        editors_layout.setSpacing(4)

        editor_buttons = [
            ('Edit Rig Parts', lambda: self.open_rigparts_editor(),
             'Edit RIGPARTS: the list of {rigname} components to rig, '
             'one tail per entry. Can also be filled from selected joints.'),
            ('Edit Naming: Type Labels', lambda: self.open_naming_editor('types'),
             'Edit the naming labels used as suffixes in every template '
             '(grp, ctrl, jnt, sdk, ...).'),
            ('Edit Naming: Controls, Joints', lambda: self.open_naming_editor('controls'),
             'Edit naming templates for control curves, their offset '
             'groups, and joints.'),
            ('Edit Naming: Groups', lambda: self.open_naming_editor('groups'),
             'Edit naming templates for the rig hierarchy groups and '
             'SDK nodes.'),
            ('Edit Naming: Curves, Clusters', lambda: self.open_naming_editor('curves'),
             'Edit naming templates for curves, curveInfo, clusters, and '
             'up-vector controls.'),
            ('Edit Naming: Spline', lambda: self.open_naming_editor('spline'),
             'Edit naming templates for spline IK handle, effector, and '
             'spline mode controls.'),
            ('Edit Naming: IKFK, Switch, Divider', lambda: self.open_naming_editor('ikfk'),
             'Edit the ikfk attribute name, switch modes, and channel '
             'box divider attributes.'),
            ('Edit Constants: Number of Controls', lambda: self.open_constants_editor('num'),
             'Edit how many FK and IK controls are built along the tail.'),
            ('Edit Constants: Control Size', lambda: self.open_constants_editor('size'),
             'Edit the size of each control curve.'),
        ]

        for btn_text, btn_func, btn_tip in editor_buttons:
            btn = QtWidgets.QPushButton(btn_text)
            btn.clicked.connect(btn_func)
            btn.setToolTip(btn_tip)
            self.style_button(btn, 0)
            editors_layout.addWidget(btn)

        editors_group.setLayout(editors_layout)
        main_layout.addWidget(editors_group)
        main_layout.addSpacing(10)

        button_layout = QtWidgets.QHBoxLayout()
        button_layout.setSpacing(7)

        self.btn_remove = QtWidgets.QPushButton('Remove Rig')
        self.btn_force = QtWidgets.QPushButton('Force Rebuild')
        self.btn_build = QtWidgets.QPushButton('Build Rig')
        self.btn_remove.setToolTip(
            'Delete the rig, leaving only the skeleton at its rest pose and '
            'the geometry still bound to it. Not an undo: asks first.')
        self.btn_force.setToolTip(
            'Rebuild everything from scratch, ignoring the cache that '
            'normally leaves unchanged tails alone.')
        self.btn_build.setToolTip(
            'Build with the settings above, reusing tails whose joints '
            'have not changed since the last build.')

        # Lambdas so Qt's clicked(checked) bool can't end up in force
        self.btn_remove.clicked.connect(lambda: self.remove_rig())
        self.btn_force.clicked.connect(lambda: self.build_rig(force=True))
        self.btn_build.clicked.connect(lambda: self.build_rig())

        # Remove Rig has the same gray outline as Setup's Cancel: it is the
        # step back, not the one to draw the eye. Force Rebuild has the
        # burnt orange warning, and Build Rig the olive of the main action.
        self.style_button(self.btn_remove, 0)
        self.style_button(self.btn_force, 3)
        self.style_button(self.btn_build, 4)

        button_layout.addWidget(self.btn_remove)
        button_layout.addWidget(self.btn_force)
        button_layout.addWidget(self.btn_build)

        main_layout.addLayout(button_layout)

    def create_group_box(self, title):
        group = QtWidgets.QGroupBox(title)
        group.setStyleSheet('''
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
        ''')
        return group

    def style_button(self, button, style):
        if style == 0: # gray
            button.setStyleSheet('''
                QPushButton {
                    background-color: #3a3a3a;
                    color: #cccccc;
                    border: 1px solid #555555;
                    border-radius: 4px;
                    padding: 6px 12px;
                }
                QPushButton:hover {
                    background-color: #4a4a4a;
                    border-color: #666666;
                }
                QPushButton:pressed {
                    background-color: #2a2a2a;
                }
            ''')
        elif style == 1: # blue
            button.setStyleSheet('''
                QPushButton {
                    background-color: #4166F5;
                    color: white;
                    border: none;
                    border-radius: 4px;
                    padding: 8px 16px;
                    font-weight: bold;
                    text-align: center;
                }
                QPushButton:hover {
                    background-color: #4153F5;
                }
                QPushButton:pressed {
                    background-color: #304EB8;
                }
            ''')
        elif style == 2: # yellow
            button.setStyleSheet('''
                QPushButton {
                    background-color: #F5D041;
                    color: #555555;
                    border: none;
                    border-radius: 4px;
                    padding: 8px 16px;
                    font-weight: normal;
                    text-align: center;
                }
                QPushButton:hover {
                    background-color: #ECBE0C;
                }
                QPushButton:pressed {
                    background-color: #A58509;
                }
            ''')
        elif style == 3: # burnt orange (Force Rebuild)
            button.setStyleSheet('''
                QPushButton {
                    background-color: #8F3B12;
                    color: white;
                    border: none;
                    border-radius: 4px;
                    padding: 8px 16px;
                    font-weight: normal;
                    text-align: center;
                }
                QPushButton:hover {
                    background-color: #A6461A;
                }
                QPushButton:pressed {
                    background-color: #66290C;
                }
            ''')
        elif style == 4: # olive green (primary action)
            button.setStyleSheet('''
                QPushButton {
                    background-color: #6B7A45;
                    color: white;
                    border: none;
                    border-radius: 4px;
                    padding: 8px 16px;
                    font-weight: bold;
                    text-align: center;
                }
                QPushButton:hover {
                    background-color: #7C8C52;
                }
                QPushButton:pressed {
                    background-color: #525E33;
                }
            ''')
        button.setMinimumHeight(32)

    def style_checkbox(self, checkbox, sub=False):
        '''
        Style a build option checkbox. sub=True gives a secondary option
        (Indiv FK, Stretchy) lighter gray text, so it looks like a
        sub-option of the one above it. The disabled color is set too,
        otherwise the stylesheet text color would override Qt's dimming
        and a disabled sub-option would look enabled.
        '''
        style = '''
            QCheckBox {
                spacing: 6px;
            }
            QCheckBox::indicator {
                width: 18px;
                height: 18px;
            }
        '''
        if sub:
            style += '''
            QCheckBox {
                color: #999999;
            }
            QCheckBox:disabled {
                color: #5a5a5a;
            }
            '''
        checkbox.setStyleSheet(style)

    def load_current_values(self):
        '''Refresh UI fields and checkboxes from rig_tail_constants.'''
        self.txt_root.setText(rt_constants.ROOT)
        # FK and IK are set together with their signals blocked: set one at
        # a time, an IK-only config loaded over an FK-only window passes
        # through 'neither', and on_build_mode_changed would tick again the
        # box that was cleared. Checked once both hold the loaded values,
        # which also sets IKFK_MODES for them.
        fk, ik = bool(rt_constants.BUILD_FK), bool(rt_constants.BUILD_IK)
        for checkbox, value in ((self.chk_fk, fk or not ik),
                                (self.chk_ik, ik)):
            checkbox.blockSignals(True)
            checkbox.setChecked(value)
            checkbox.blockSignals(False)
        self.on_build_mode_changed()
        self.chk_indiv_fk.setChecked(rt_constants.INDIV_FK
                                     and self.chk_fk.isChecked())
        self.chk_stretchy.setChecked(rt_constants.EFFECTS.get('stretchy', False))
        self.chk_wave.setChecked(rt_constants.EFFECTS.get('wave', False))
        self.chk_curl.setChecked(rt_constants.EFFECTS.get('curl', False))
        self.chk_noise.setChecked(rt_constants.EFFECTS.get('noise', False))
        self.chk_loop.setChecked(rt_constants.EFFECTS.get('loop', False))
        self.chk_bind.setChecked(rt_constants.BIND_GEOMETRY)
        self.chk_keep.setChecked(rt_constants.KEEP_WEIGHTS)
        # On in a session whose rig_tail_constants is from before these
        self.chk_keep_keys.setChecked(getattr(rt_constants, 'KEEP_KEYS', True))
        self.chk_keep_constraints.setChecked(
            getattr(rt_constants, 'KEEP_CONSTRAINTS', True))
        self.chk_keep_shapes.setChecked(getattr(rt_constants, 'KEEP_SHAPES', True))
        self.on_bind_geometry_changed(self.chk_bind.isChecked())
        self.chk_main.setChecked(rt_constants.MAIN_CONTROLLER)
        self.update_display()

    def save_current_values(self):
        '''
        Write the main window's checkboxes into rig_tail_constants.

        Called on a build and from closeEvent, so the options are still set
        when the window is opened again.

        Individual FK needs FK, so it is stored as off without it. Stretchy
        works with whichever chains are built.
        '''
        fk = self.chk_fk.isChecked()
        ik = self.chk_ik.isChecked()
        setattr(rt_constants, 'BUILD_FK', fk)
        setattr(rt_constants, 'BUILD_IK', ik)
        rt_constants.INDIV_FK = self.chk_indiv_fk.isChecked() and fk
        rt_constants.BIND_GEOMETRY = self.chk_bind.isChecked()
        # Stored as ticked, not as 'ticked and binding'. Keep Weights does
        # nothing while Bind Geometry is off, but it isn't wrong, and
        # combining the two here would make a build with binding off throw
        # the weights away, without saying so, the next time binding is
        # turned back on.
        rt_constants.KEEP_WEIGHTS = self.chk_keep.isChecked()
        rt_constants.KEEP_KEYS = self.chk_keep_keys.isChecked()
        rt_constants.KEEP_CONSTRAINTS = self.chk_keep_constraints.isChecked()
        rt_constants.KEEP_SHAPES = self.chk_keep_shapes.isChecked()
        rt_constants.MAIN_CONTROLLER = self.chk_main.isChecked()
        rt_constants.EFFECTS = {
            'stretchy': self.chk_stretchy.isChecked(),
            'wave': self.chk_wave.isChecked(),
            'curl': self.chk_curl.isChecked(),
            'noise': self.chk_noise.isChecked(),
            'loop': self.chk_loop.isChecked(),
            }

    def commit_fields(self):
        '''Write every field, the Root Name included, into
        rig_tail_constants.'''
        self.apply_root_name()
        self.save_current_values()

    def closeEvent(self, event):
        '''Save the checkboxes before the window goes away.'''
        # A hidden window wrote its fields when it was closed. show_ui closes
        # it again, and Qt 5 (Maya 2024) sends that a close event too, which
        # would put back fields a config loaded since has replaced
        if self.isVisible():
            try:
                self.save_current_values()
            except Exception:
                # Never let an error while saving stop the window closing
                pass
        super().closeEvent(event)

    def _summary_line(self, label, value):
        '''One 'label = value' summary line, padded into the value column.'''
        return f'{label:<{self.SUMMARY_W}} = {value}'

    def update_display(self):
        '''Refresh the config-file textbox and configuration summary.'''
        self.txt_config.setText(rt_constants.LOADED_CONFIG or '')
        parts = list(rt_constants.RIGPARTS)
        lines = [
            self._summary_line('ROOT', f"'{rt_constants.ROOT}'"),
            self._summary_line('RIGPARTS', parts),
        ]
        # RIGPARTS isn't the list of what is built, so show the excluded
        # parts too. Labeled EXCLUDE, not RIGPARTS_EXCLUDE, to keep the
        # value column near the left edge.
        excluded = [p for p in parts
                    if p in set(rt_constants.RIGPARTS_EXCLUDE or [])]
        if excluded:
            lines.append(self._summary_line(
                'EXCLUDE',
                f'{excluded}   ({len(parts) - len(excluded)} of '
                f'{len(parts)} built)'))
        display_text = '\n'.join(lines + [
            self._summary_line('IKFK_MODES', rt_constants.IKFK_MODES),
            f'NUM_CTRL_FK = {rt_constants.NUM_CTRL_FK}   NUM_CTRL_IK = {rt_constants.NUM_CTRL_IK}',
            'Control Sizes:',
            f'  ROOT = {rt_constants.ROOT_CTRL_SZ}  COG = {rt_constants.COG_CTRL_SZ}  BASE = {rt_constants.BASE_CTRL_SZ}',
            f'  FK = {rt_constants.VARFK_CTRL_SZ}  {rt_constants.FK_CTRL_SZ}    IK = {rt_constants.IK_CTRL_SZ}',
            f'  SPLINE_BOT = {rt_constants.SPLINE_BOT_SZ}  MID = {rt_constants.SPLINE_MID_SZ}  TOP = {rt_constants.SPLINE_TOP_SZ}',
        ])
        self.txt_display.setText(display_text)
        self.chk_main.setEnabled(len(rt_constants.RIGPARTS) > 1)

    def apply_root_name(self):
        '''Write the Root Name textbox to rt_constants.ROOT, without a
        trailing group label, so the configuration summary and Save Config
        always show what is typed. A name already used by another node in
        the scene is refused: the build would take that node as the rig's
        root group. The root group of an earlier build is still allowed,
        so ROOT can be renamed between rebuilds.'''
        root = self.txt_root.text().strip()
        if root:
            stripped = rt_naming.strip_group_suffix(root)
            if stripped != rt_constants.ROOT:
                import rig_tail_cleanup as rt_cleanup
                if cmds.objExists(stripped) and \
                        stripped != rt_cleanup.find_existing_root_grp():
                    QtWidgets.QMessageBox.warning(
                        self, 'Invalid Root Name',
                        f"'{stripped}' is already a node in the scene. "
                        "The build would take over that node as the rig "
                        "root group. Choose a name not used by an "
                        "existing node.")
                    self.txt_root.setText(rt_constants.ROOT)
                    return
                rt_constants.ROOT = stripped
                self.update_display()
                refresh_windows(self)

    def on_build_mode_changed(self):
        '''
        Keep the build mode rules:
        - At least one of FK and IK stays checked; unchecking the last one
          is undone.
        - IKFK_MODES follows the build options: IK-only drops 'FK' from
          the switch modes, and checking FK again puts it back. The same
          check also runs at build time in setup_rig.
        '''
        if not self.chk_fk.isChecked() and not self.chk_ik.isChecked():
            sender = self.sender()
            if sender in (self.chk_fk, self.chk_ik):
                sender.blockSignals(True)
                sender.setChecked(True)
                sender.blockSignals(False)
        fk = self.chk_fk.isChecked()
        ik = self.chk_ik.isChecked()
        # Stretchy is always available: it builds for FK, IK or both, and
        # one of the two is always checked.
        # Individual FK controls require FK
        self.chk_indiv_fk.setEnabled(fk)
        if not fk:
            self.chk_indiv_fk.setChecked(False)
        if rt_constants.update_ikfk_modes(fk, ik):
            self.update_display()

    def on_bind_geometry_changed(self, checked):
        '''
        Keep Weights only decides what happens to the weights on a mesh
        the build is about to bind, so it is grayed out when Bind Geometry
        is off. It isn't unchecked with it: the setting does nothing here
        but isn't wrong, and clearing it would change, without saying so,
        what the next build with binding back on does.
        '''
        self.chk_keep.setEnabled(checked)

    def config_start_path(self):
        '''Config path to select first in file dialogs: the textbox path if
        one is typed or shown, otherwise the default CONFIG_FILE.'''
        return self.txt_config.text().strip() or rt_constants.CONFIG_FILE

    def load_config_path(self, filepath):
        '''Load the given config file and refresh the UI.'''
        if rt_constants.load_config(filepath):
            # load_current_values reconciles the loaded mode list with the
            # loaded FK/IK options
            self.load_current_values()
            reload_windows(self)
            QtWidgets.QMessageBox.information(
                self, 'Success', f'Configuration loaded from:\n{filepath}')
        else:
            QtWidgets.QMessageBox.warning(
                self, 'Warning', f'Failed to load configuration from:\n{filepath}')

    def load_config(self):
        '''Import configuration from a user-chosen JSON config file.'''
        filepath, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, 'Load Config', self.config_start_path(),
            'JSON Files (*.json);;All Files (*)')
        if filepath:
            self.load_config_path(filepath)

    def load_config_from_text(self):
        '''Load the config path typed into the config textbox (Enter).'''
        filepath = self.txt_config.text().strip()
        if not filepath:
            return
        if not os.path.isfile(filepath):
            QtWidgets.QMessageBox.warning(
                self, 'Warning', f'Config file not found:\n{filepath}')
            return
        self.load_config_path(filepath)

    def save_config(self):
        '''Export configuration to a user-chosen JSON config file.'''
        commit_windows(self)
        filepath, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, 'Save Config', self.config_start_path(),
            'JSON Files (*.json);;All Files (*)')
        if not filepath:
            return
        if rt_constants.save_config(filepath):
            # Both windows show the name of the saved file (LOADED_CONFIG)
            self.update_display()
            refresh_windows(self)
            QtWidgets.QMessageBox.information(
                self, 'Success', f'Configuration saved to:\n{filepath}')
        else:
            QtWidgets.QMessageBox.critical(
                self, 'Error', f'Failed to save configuration to:\n{filepath}')

    def open_rigparts_editor(self):
        '''Open the RIGPARTS pop-up editor.'''
        dialog = RigPartsEditor(self, phase='Build')
        if dialog.exec() == QtWidgets.QDialog.Accepted:
            self.update_display()
            refresh_windows(self)

    def open_naming_editor(self, section):
        '''Open the naming template pop-up editor for the given section.'''
        dialog = NamingTemplateEditor(section, self)
        if dialog.exec() == QtWidgets.QDialog.Accepted:
            if section == 'ikfk':
                # Work out the active modes again from the edited
                # IKFK_MODES_ALL for the current build checkboxes
                rt_constants.update_ikfk_modes(self.chk_fk.isChecked(),
                                         self.chk_ik.isChecked())
            self.update_display()
            # The naming templates decide Setup's L/R pairs
            refresh_windows(self)

    def open_constants_editor(self, section):
        '''Open the numeric constants pop-up editor for the given section.'''
        dialog = ConstantsEditor(section, self,
                                 keep_shapes=self.chk_keep_shapes.isChecked())
        if dialog.exec() == QtWidgets.QDialog.Accepted:
            self.update_display()

    def build_rig(self, force=False):
        '''
        Apply the UI options to rig_tail_constants and build the rig.

        force=True (the Force Rebuild button) makes a full teardown of every
        included part, even when nothing changed since the last build. The
        default gives an unchanged part a light rebuild. Both keep what the
        Keep options say.
        '''
        import rig_tail as rt

        # The shelf buttons load every module fresh, but a button from an
        # older install, or show_ui from the Script Editor, can leave an
        # older rig_tail in the session. It would delete what the Keep
        # options promise to keep
        if not hasattr(rt, 'prepare_rebuild'):
            QtWidgets.QMessageBox.warning(self, 'Build Rig',
                'This Maya session is running an older rig_tail.\n'
                'Run the TailReload shelf button, then try again.')
            return

        self.apply_root_name()
        # Pass the raw text through; rt_cleanup.set_root strips the group
        # label and renames the previous root group in the scene
        root = self.txt_root.text().strip() or None

        if not rt_constants.RIGPARTS:
            QtWidgets.QMessageBox.warning(self, 'Error',
                'RIGPARTS is empty. Add rig parts first.')
            return

        # Every part excluded means the build has nothing to do; say so
        # here rather than letting it run through and report success
        import rig_tail_cache as rt_cache
        parts = rt_cache.active_parts()
        if not parts:
            QtWidgets.QMessageBox.warning(self, 'Error',
                'Every rig part is Excluded, so there is nothing to build.\n'
                "Move at least one part back to Include in 'Edit Rig Parts'.")
            return

        fk = self.chk_fk.isChecked()
        ik = self.chk_ik.isChecked()
        if not fk and not ik:
            QtWidgets.QMessageBox.warning(self, 'Error',
                'Select at least FK or IK to build.')
            return

        # Warn about rig parts with no joints instead of failing mid-build
        import rig_tail_cleanup as rt_cleanup
        missing = [p for p in parts if not rt_cleanup.rigpart_has_joints(p)]
        if missing:
            QtWidgets.QMessageBox.warning(self, 'Missing Joints',
                'No BN joints found for: ' + ', '.join(missing) + '.\n'
                'Add joints matching the naming template, or Exclude/remove '
                'these parts in RIGPARTS, then build again.')
            return

        # A preserving bind onto a chain that has grown builds a rig that
        # looks right and deforms wrong, so ask before it happens
        if not self.confirm_unpainted_influences(parts):
            return

        # Write the checkboxes (BUILD_FK/IK, INDIV_FK, BIND_GEOMETRY,
        # the KEEP_ options, MAIN_CONTROLLER, EFFECTS) as closeEvent does.
        # The force flag belongs to the click, not to the settings: it lasts
        # one build and is never saved.
        self.save_current_values()
        # Reads the settings that were just written
        if not self.confirm_losses(fk, ik, parts):
            return
        rt_constants.FORCE_REBUILD = force

        try:
            rt.rig_tail_multiple(root=root, fk=fk, ik=ik)
            QtWidgets.QMessageBox.information(self, 'Success', 'Rig built successfully!')
            # Close on success only: a failed build leaves the window up so
            # the settings that produced it can be corrected and retried.
            # Every setting was written to rig_tail_constants above, and the
            # window reads them back on construction, so closing loses
            # nothing (see show_ui).
            self.close()
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, 'Error', f'Failed to build rig:\n{str(e)}')

    def confirm_losses(self, fk, ik, parts):
        '''
        List the hand-made work that this build would delete, and let the
        build be called off. Doesn't ask when there is none.

        Arguments
            fk (bool): FK is built
            ik (bool): IK is built
            parts (list): Rig parts this build will act on

        Return
            bool: True to go ahead with the build
        '''
        import rig_tail_keep as rt_keep

        found = rt_keep.losses(fk, ik, parts)
        if not found:
            return True
        lines = []
        for reason, items in found.items():
            lines.append(f'{reason}:')
            lines += [f'  {item}' for item in items[:8]]
            if len(items) > 8:
                lines.append(f'  ... and {len(items) - 8} more')
            lines.append('')
        detail = '\n'.join(lines)
        answer = QtWidgets.QMessageBox.warning(
            self, 'This Build Deletes Work',
            f'This build would delete work on the controls:\n\n{detail}\n'
            'Build anyway? One undo brings it back.',
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.Cancel,
            QtWidgets.QMessageBox.Cancel)
        return answer == QtWidgets.QMessageBox.Yes

    def confirm_unpainted_influences(self, parts):
        '''
        Warn before a preserving bind adds rig joints to an existing
        skinCluster at weight 0, and let the build be called off.

        This happens when a painted chain has gained joints. Nothing errors:
        the new joints join the skinCluster without weights, and the mesh
        goes on following the old ones.

        Reads the chains from the scene (detect_joints_bn), because the
        cached JOINTS_BN is empty in a fresh session. If the check fails, the
        build goes ahead, and its own log warning covers the case.

        Arguments
            parts (list): Rig parts this build will act on

        Return
            bool: True to go ahead with the build
        '''
        import rig_tail_maya as rt_maya
        import rig_tail_cleanup as rt_cleanup

        if not (self.chk_bind.isChecked() and self.chk_keep.isChecked()):
            return True
        # A session can still hold a rig_tail_maya without this function,
        # after a shelf button from an older install or show_ui from the
        # Script Editor; skip the check rather than fail
        if not hasattr(rt_maya, 'joints_missing_from_skin'):
            return True

        try:
            rt_cleanup.detect_joints_bn()
            affected = [(part, geo, missing) for part in parts
                        for geo, missing in
                        rt_maya.joints_missing_from_skin(part)]
        except Exception as err:
            # Warned about rather than hidden: a check that stops running
            # without a word looks the same as one that found nothing,
            # which is the wrong way round for a warning.
            cmds.warning(f'Could not check skinned geometry for missing '
                         f'influences: {err}')
            return True
        if not affected:
            return True

        detail = '\n'.join(
            f"  {geo}: {len(missing)} joint(s) - "
            f"{', '.join(missing[:4])}{' ...' if len(missing) > 4 else ''}"
            f"   ({part})"
            for part, geo, missing in affected[:8])
        if len(affected) > 8:
            detail += f'\n  ... and {len(affected) - 8} more mesh(es)'

        answer = QtWidgets.QMessageBox.warning(
            self, 'Skinned Geometry Has Fewer Joints',
            f'{len(affected)} already-skinned mesh(es) are missing rig '
            f'joints as influences:\n\n{detail}\n\n'
            'Keep Weights will add them to the existing skinCluster at '
            'WEIGHT 0. Every painted weight survives, but the mesh keeps '
            'following the joints it was painted to and the new ones do '
            'nothing - the rig will look built and deform as though the '
            'chain had not changed.\n\n'
            'Build anyway (then paint the new joints in), or Cancel and '
            'turn Keep Weights off to rebind these meshes from scratch.',
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.Cancel,
            QtWidgets.QMessageBox.Cancel)
        return answer == QtWidgets.QMessageBox.Yes

    def remove_rig(self):
        '''
        Take the rig back to the skeleton and geometry (the Remove Rig
        button).

        Confirms first, because this deletes controls and their animation.
        One undo brings them back. The scene is left with the BN skeleton at
        its rest pose and the geometry still bound to it, ready to build again
        or hand on.
        '''
        import rig_tail_cleanup as rt_cleanup

        # A session can still hold a rig_tail_cleanup without this
        # function, after a shelf button from an older install or show_ui
        # from the Script Editor, and the call below would fail with a bare
        # AttributeError
        if not hasattr(rt_cleanup, 'remove_rig'):
            QtWidgets.QMessageBox.warning(self, 'Remove Rig',
                'This Maya session is running an older rig_tail_cleanup.\n'
                'Run the TailReload shelf button, then try again.')
            return

        root_grp = rt_cleanup.find_existing_root_grp()
        if not root_grp:
            QtWidgets.QMessageBox.information(self, 'Remove Rig',
                'No built rig found in this scene.')
            return

        # Say what it will take before asking, since an excluded part stays
        parts, kept = rt_cleanup.removal_scope()
        if not parts:
            QtWidgets.QMessageBox.information(self, 'Remove Rig',
                'Every rig part is Excluded, so there is nothing to remove.\n'
                'Include the parts you want removed and try again.')
            return
        scope = (f"Remove {len(parts)} rig part(s):\n"
                 f"{', '.join(parts)}\n\n")
        if kept:
            scope += (f"{len(kept)} Excluded part(s) are left built and "
                      f"untouched:\n{', '.join(kept)}\n\n"
                      f"The rig hierarchy '{root_grp}' stays, because their "
                      f"controls and joints live in it.\n\n")
        else:
            scope += (f"The rig hierarchy '{root_grp}' goes with them, "
                      f"unless other rigging lives in it. Then it stays, "
                      f"with that rigging, the root and the cog.\n\n")

        answer = QtWidgets.QMessageBox.warning(
            self, 'Remove Rig',
            scope +
            'Controls, curves, clusters, FX networks and the FK/IK joint '
            'chains are deleted, along with any animation on them.\n\n'
            'The BN skeleton is kept at its rest pose and the geometry '
            'stays bound to it.\n\nOne undo brings the rig back.',
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.Cancel,
            QtWidgets.QMessageBox.Cancel)
        if answer != QtWidgets.QMessageBox.Yes:
            return

        try:
            # One undo chunk, so a failed teardown can be undone in one step
            cmds.undoInfo(openChunk=True, chunkName='rigTail Remove Rig')
            try:
                removed = rt_cleanup.remove_rig()
            finally:
                cmds.undoInfo(closeChunk=True)
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, 'Error',
                f'Failed to remove rig:\n{str(e)}')
            return

        if removed:
            QtWidgets.QMessageBox.information(self, 'Remove Rig',
                'Rig removed. The skeleton and geometry are still here.')
            self.update_display()
        else:
            QtWidgets.QMessageBox.warning(self, 'Remove Rig',
                'Nothing was removed - no rig root group was found.')


class RigPartsEditor(QtWidgets.QDialog):
    '''
    Pop-up editor for RIGPARTS and RIGPARTS_EXCLUDE.

    One list in RIGPARTS order, which is the order the cog lists the
    tails' switches and Inherit flags in. Drag a part to move it; untick it
    to exclude it. Nothing else moves a part: excluding one leaves it in its
    place, a part added goes beside its neighbors on the cog when the scene
    still has its switch (rt_cache.place_index), and Get from Selected
    Joints keeps the order of the parts already listed.

    Rig parts can be added and removed by hand or filled from the current
    joint selection. Rename renames the part in the scene right away, not
    at the build, so the list and the scene's node names always match.
    Removing a part that is built in the scene asks first, then removes its
    rig right away; like Rename, it doesn't wait for OK.

    Excluded parts stay in RIGPARTS and can be renamed. Setup does not
    orient or mirror them, and the build leaves their rig as it is. See
    rt_constants.RIGPARTS_EXCLUDE.

    The editor is shared by both windows, so phase is the caller ('Setup'
    or 'Build'), for the wording that would otherwise have to describe both
    at once.
    '''

    def __init__(self, parent=None, phase='Setup'):
        super().__init__(parent)
        self.phase = phase
        self.setWindowTitle('Edit Rig Parts')
        self.setMinimumSize(380, 380)
        self.setup_ui()

    LIST_STYLE = '''
        QListWidget {
            background-color: #2b2b2b;
            color: #cccccc;
            border: 1px solid #555555;
            border-radius: 4px;
            padding: 2px;
        }
        QListWidget::item {
            padding: 2px 4px;
        }
        QListWidget::item:selected {
            background-color: #4A90E2;
        }
    '''

    BUTTON_H = 26
    # An excluded part is grayed out, in its place
    EXCLUDED_COLOR = '#777777'

    def setup_ui(self):
        '''Build the dialog layout.'''
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(6)

        self.parts_list = QtWidgets.QListWidget()
        self.parts_list.setSelectionMode(
            QtWidgets.QAbstractItemView.ExtendedSelection)
        self.parts_list.setDragDropMode(QtWidgets.QAbstractItemView.InternalMove)
        self.parts_list.setDefaultDropAction(QtCore.Qt.MoveAction)
        self.parts_list.setStyleSheet(self.LIST_STYLE)
        self.parts_list.setToolTip(
            'Rig parts in the order the cog lists their switches and Inherit '
            'flags. Drag to reorder.\n'
            'Untick a part to exclude it from both Setup and Build: it keeps '
            'its place and its geometry stays bound; Setup leaves its joints '
            'alone, and the build neither tears its rig down nor rebuilds '
            'it. Use this to freeze a finished tail while the rest of the '
            'roster is iterated on.')
        excluded = set(rt_constants.RIGPARTS_EXCLUDE or [])
        for part in rt_constants.RIGPARTS:
            self._insert_part(part, included=part not in excluded)
        self.parts_list.itemChanged.connect(self._style_item)
        self.parts_list.model().rowsMoved.connect(self._refresh_counts)

        self.lbl_parts = QtWidgets.QLabel()
        lists_layout = QtWidgets.QVBoxLayout()
        lists_layout.setSpacing(3)
        lists_layout.addWidget(self.lbl_parts)
        lists_layout.addWidget(self.parts_list)

        btn_layout = QtWidgets.QHBoxLayout()
        btn_layout.setSpacing(4)
        self.btn_add = QtWidgets.QPushButton('Add')
        self.btn_rename = QtWidgets.QPushButton('Rename')
        self.btn_remove = QtWidgets.QPushButton('Remove')
        self.btn_add.setToolTip(
            'Add a rig part name to the list, beside its neighbours on the '
            'cog when the scene still has its switch, otherwise after the '
            'selected part. Warns if no matching joints exist in the scene '
            'yet.')
        self.btn_rename.setToolTip(
            'Rename the selected rig part immediately in the scene: every '
            'node belonging to the part is renamed and RIGPARTS is updated '
            'to match. Reverts to the old name if the rename fails.')
        self.btn_remove.setToolTip(
            'Take the selected rig part(s) off the list. For a part built in '
            'the scene this also removes its rig, immediately: it asks first, '
            'and offers Exclude instead.')
        self.btn_add.clicked.connect(self.add_item)
        self.btn_rename.clicked.connect(self.rename_item)
        self.btn_remove.clicked.connect(self.remove_item)
        # Compact: these are small list actions, not primary buttons, so
        # they keep the dialog narrow instead of stretching across it.
        for btn in (self.btn_add, self.btn_rename, self.btn_remove):
            self.parent().style_button(btn, 0)
            btn.setFixedHeight(self.BUTTON_H)
            btn.setMinimumWidth(0)
            btn_layout.addWidget(btn, 1)

        self.btn_get_rigparts = QtWidgets.QPushButton('Get from Selected Joints')
        self.btn_get_rigparts.setToolTip(
            'Replace the list with {rigname}s extracted from the joints '
            'selected in the scene (joints must follow the JOINT template). '
            'Parts already listed keep their order; every part is included, '
            'so any existing exclusion is cleared.')
        self.btn_get_rigparts.clicked.connect(self.get_rigparts_from_selection)
        self.parent().style_button(self.btn_get_rigparts, 2)
        # The yellow style pads 8px above and below the text, more than a
        # list-sized button has room for, so this one pads 3px and takes
        # its height from the font
        self.btn_get_rigparts.setStyleSheet(
            self.btn_get_rigparts.styleSheet()
            + 'QPushButton { padding-top: 3px; padding-bottom: 3px; }')
        self.btn_get_rigparts.setFixedHeight(max(
            self.BUTTON_H, self.btn_get_rigparts.fontMetrics().height() + 2 * 3 + 6))

        button_box = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel
        )
        button_box.accepted.connect(self.accept)
        button_box.rejected.connect(self.reject)

        # Worded for the window that opened the editor: both phases keep to
        # the exclusion, and this is the one place a user checks before
        # relying on it, so it describes the caller's own behavior rather
        # than both at once.
        hint = QtWidgets.QLabel(
            f'{self.phase} runs on ticked parts only. Drag to reorder.')
        hint.setStyleSheet('color: #999999; font-size: 10px;')
        hint.setWordWrap(True)

        layout.addLayout(lists_layout)
        layout.addWidget(hint)
        layout.addLayout(btn_layout)
        layout.addWidget(self.btn_get_rigparts)
        layout.addWidget(button_box)
        self._refresh_counts()

    def _insert_part(self, name, included=True, row=None):
        '''One checkable, draggable row; appended unless row is given.'''
        item = QtWidgets.QListWidgetItem(name)
        item.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable
                      | QtCore.Qt.ItemIsUserCheckable | QtCore.Qt.ItemIsDragEnabled)
        item.setCheckState(QtCore.Qt.Checked if included else QtCore.Qt.Unchecked)
        if row is None:
            self.parts_list.addItem(item)
        else:
            self.parts_list.insertItem(row, item)
        self._style_item(item)
        return item

    def _style_item(self, item):
        '''Gray an excluded part out, in its place.'''
        excluded = item.checkState() != QtCore.Qt.Checked
        item.setForeground(QtGui.QColor(self.EXCLUDED_COLOR) if excluded
                           else QtGui.QBrush())
        item.setToolTip(f'{item.text()}: excluded' if excluded else '')
        if hasattr(self, 'lbl_parts'):
            self._refresh_counts()

    def _names(self):
        return [self.parts_list.item(i).text()
                for i in range(self.parts_list.count())]

    def _refresh_counts(self, *_):
        '''Keep the heading showing the current counts.'''
        total = self.parts_list.count()
        excluded = sum(self.parts_list.item(i).checkState() != QtCore.Qt.Checked
                       for i in range(total))
        self.lbl_parts.setText(
            f'Rig parts ({total - excluded} included, {excluded} excluded):'
            if excluded else f'Rig parts ({total}):')

    def set_included(self, names, included=True):
        '''Tick or untick the named parts (scripted use and tests).'''
        for i in range(self.parts_list.count()):
            item = self.parts_list.item(i)
            if item.text() in names:
                item.setCheckState(QtCore.Qt.Checked if included
                                   else QtCore.Qt.Unchecked)
    def get_rigparts_from_selection(self):
        '''
        Replace the list with the rig names read from the selected joints.

        A joint whose name the template can't read is reported, not added.
        Its own name isn't a rig name: 'BN_L_leg_jnt' entered as a rig part
        makes every later lookup look for 'BN_BN_L_leg_jnt_00_jnt', so the
        part is missing everywhere after that, and the list looks full but
        refers to nothing. Saying which joints couldn't be read, and leaving
        them out, gives the user something to act on.
        '''
        selected = cmds.ls(selection=True, type='joint')
        if not selected:
            QtWidgets.QMessageBox.warning(self, 'Warning', 'No joints selected.')
            return

        rignames, unreadable = [], []
        for jnt in selected:
            rigname = rt_naming.get_rigname(jnt, rt_constants.JOINT)
            if rigname:
                if rigname not in rignames:
                    rignames.append(rigname)
            else:
                unreadable.append(jnt.split('|')[-1])

        if not rignames:
            QtWidgets.QMessageBox.warning(self, 'No Rig Parts',
                f'None of the {len(selected)} selected joint(s) follow the '
                f'JOINT naming template ({rt_constants.JOINT}), so no rig '
                'part name could be read from them. Conform the chain in '
                'Joint Chain Builder, or add the rig part by name with Add.')
            return

        # Every part listed is included, since the user has picked it.
        # Parts already listed keep their order; the rest go to their slot
        # on the cog.
        self.parts_list.clear()
        for name in rt_cache.order_parts(rignames):
            self._insert_part(name)
        self._refresh_counts()
        if unreadable:
            QtWidgets.QMessageBox.warning(self, 'Joints Skipped',
                f'{len(unreadable)} selected joint(s) do not follow the JOINT '
                f'naming template ({rt_constants.JOINT}) and were skipped: '
                f'{", ".join(unreadable[:6])}'
                f'{" ..." if len(unreadable) > 6 else ""}. Conform them in '
                'Joint Chain Builder, or add their rig parts with Add.')

    def add_item(self):
        '''
        Prompt for a new rig part name and put it in its place: its slot on
        the cog when the scene still has its switch, otherwise after the
        selected part, otherwise at the end.
        '''
        text, ok = QtWidgets.QInputDialog.getText(self, 'Add Rig Part', 'Enter rig part name:')
        if not (ok and text):
            return
        text = text.strip()
        if not text:
            return
        names = self._names()
        if text in names:
            QtWidgets.QMessageBox.warning(self, 'Already Listed',
                f"'{text}' is already in the list.")
            return
        current = self.parts_list.currentItem()
        anchor = current.text() if current is not None and current.isSelected() \
            else None
        self._insert_part(text, row=rt_cache.place_index(names, text, anchor))
        self._refresh_counts()
        # Check and warn: an added name with no joints builds nothing
        import rig_tail_cleanup as rt_cleanup
        if not rt_cleanup.rigpart_has_joints(text):
            QtWidgets.QMessageBox.warning(self, 'Missing Joints',
                f"No BN joints found for rig part '{text}'.")

    def rename_item(self):
        '''
        Rename the selected rig part immediately in the scene.

        The scene rename happens now, not on OK: rig_tail_cleanup replaces
        the rigname in every node of the part and updates RIGPARTS and the
        caches, so the list and the scene always match. A failed rename is
        undone and the old name is kept.
        '''
        item = self.parts_list.currentItem()
        if item is None or not item.isSelected():
            QtWidgets.QMessageBox.warning(self, 'Warning', 'No rig part selected.')
            return
        old = item.text()
        new, ok = QtWidgets.QInputDialog.getText(
            self, 'Rename Rig Part', f"Rename '{old}' to:",
            QtWidgets.QLineEdit.Normal, old)
        if not ok:
            return
        new = new.strip()
        if not new or new == old:
            return

        import rig_tail_cleanup as rt_cleanup
        success, message = rt_cleanup.rename_rigpart(old, new)
        if success:
            item.setText(new)
            # The scene is already renamed, so rename the stored exclusion
            # too, even if the dialog is canceled afterwards.
            stored = rt_constants.RIGPARTS_EXCLUDE or []
            rt_constants.RIGPARTS_EXCLUDE = [new if p == old else p for p in stored]
            # rig_tail_cleanup has updated RIGPARTS, ROOT and the caches;
            # refresh the main window
            if self.parent():
                self.parent().load_current_values()
            QtWidgets.QMessageBox.information(self, 'Renamed', message)
        else:
            QtWidgets.QMessageBox.warning(self, 'Rename Failed', message)

    def remove_item(self):
        '''
        Take the selected rig parts off the list.

        A part built in the scene asks first, since its rig is removed with
        it: right away rather than on OK, so RIGPARTS is updated then too,
        and a canceled dialog can't leave it listing a part whose rig is
        gone. A removal that fails keeps every selected part listed.
        '''
        items = sorted(self.parts_list.selectedItems(),
                       key=self.parts_list.row, reverse=True)
        built = [i.text() for i in reversed(items) if rt_cache.is_built(i.text())]
        if built:
            import rig_tail_cleanup as rt_cleanup
            _, kept = rt_cleanup.removal_scope(built)
            one = len(built) == 1
            box = QtWidgets.QMessageBox(self)
            box.setIcon(QtWidgets.QMessageBox.Warning)
            box.setWindowTitle('Remove Built Rig Part')
            box.setText(
                f'{", ".join(built)} {"is" if one else "are"} built in the '
                f'scene.\n\nRemove deletes {"its rig" if one else "their rigs"} '
                'now: controls and the animation on them, curves, FX and '
                'FK/IK joints. The BN skeleton goes back to its rest pose and '
                'the geometry stays bound to it. '
                + ('' if kept else 'No other part is built, so the rig '
                   'hierarchy goes too, unless other rigging lives in it. ')
                + ('One undo brings the rig back, but not the name in this '
                   'list: add it again.' if one else
                   'One undo brings the rigs back, but not the names in this '
                   'list: add them again.')
                + '\n\nExclude keeps '
                f'{"it as it is, in its" if one else "them as they are, in their"} '
                'place.')
            btn_exclude = box.addButton('Exclude', QtWidgets.QMessageBox.AcceptRole)
            btn_remove = box.addButton('Remove', QtWidgets.QMessageBox.DestructiveRole)
            box.addButton(QtWidgets.QMessageBox.Cancel)
            box.setDefaultButton(btn_exclude)
            # PySide2 (Maya 2024) calls it exec_
            (box.exec if hasattr(box, 'exec') else box.exec_)()
            clicked = box.clickedButton()
            if clicked is btn_exclude:
                self.set_included(built, False)
                return
            if clicked is not btn_remove:
                return
            try:
                # One undo chunk, as for Remove Rig
                cmds.undoInfo(openChunk=True, chunkName='rigTail Remove Rig Part')
                try:
                    rt_cleanup.remove_rig(built)
                finally:
                    cmds.undoInfo(closeChunk=True)
            except Exception as e:
                QtWidgets.QMessageBox.critical(self, 'Error',
                    f'Failed to remove {", ".join(built)}:\n{e}')
                return
            if self.parent():
                self.parent().update_display()
                refresh_windows(self.parent())
        for item in items:
            self.parts_list.takeItem(self.parts_list.row(item))
        self._refresh_counts()

    def accept(self):
        '''
        Write the list to rt_constants.RIGPARTS and RIGPARTS_EXCLUDE.

        RIGPARTS keeps every name in list order, so an exclusion leaves the
        roster whole and the cog's order follows the list;
        RIGPARTS_EXCLUDE records which of them Setup and Build skip.
        '''
        names = self._names()
        rt_constants.RIGPARTS = names
        rt_constants.RIGPARTS_EXCLUDE = [
            self.parts_list.item(i).text() for i in range(len(names))
            if self.parts_list.item(i).checkState() != QtCore.Qt.Checked]
        super().accept()

class NamingTemplateEditor(QtWidgets.QDialog):
    '''
    Pop-up editor for one section of the naming templates.

    Most fields are plain string templates set directly on
    rig_tail_constants. The 'ikfk' section also edits list and tuple
    attribute templates: those are shown as comma-separated values and
    read back on OK. IKFK_SWITCH's enum string comes from IKFK_MODES, so
    it isn't edited here; rt_constants.rebuild_derived() makes it again
    whenever the dialog is accepted.
    '''

    # Human-readable titles per section key
    SECTION_TITLES = {
        'types': 'Type Labels',
        'controls': 'Controls, Joints',
        'groups': 'Groups',
        'curves': 'Curves, Clusters',
        'spline': 'Spline',
        'ikfk': 'IKFK, Switch, Divider',
    }

    # Attrs edited as comma-separated values: name -> expected item count
    # (None = any number of items)
    LIST_FIELDS = {'IKFK_MODES': None}
    TUPLE_FIELDS = {
        'IKFK_SWITCH': 3,  # (longName, niceName, dv); enum from IKFK_MODES
        'IKFK_DIVIDER': 3,
        'STRETCH_DIVIDER': 3,
        'ANIM_DIVIDER': 3,
        'TWIST_DIVIDER': 3,
        'SCALE_DIVIDER': 3,
    }

    def __init__(self, section, parent=None):
        super().__init__(parent)
        self.section = section
        title = self.SECTION_TITLES.get(section, section.title())
        self.setWindowTitle(f'Edit Naming: {title}')
        self.setMinimumSize(500, 500)
        self.fields = {}
        self.setup_ui()

    def setup_ui(self):
        '''Build one line edit per template in this section.'''
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)

        if self.section == 'ikfk':
            note = QtWidgets.QLabel(
                'List/tuple values are comma-separated.\n'
                'IKFK_SWITCH is (longName, niceName, default index); its enum\n'
                'string is generated from IKFK_MODES.\n'
                'Dividers are (longName, niceName, enumLabel).\n')
            note.setStyleSheet('color: #999999; font-size: 10px;')
            layout.addWidget(note)

        form_layout = QtWidgets.QFormLayout()
        form_layout.setSpacing(8)

        templates = self.get_templates_for_section()
        tooltips = self.get_tooltips_for_section()

        for name, value in templates.items():
            line_edit = QtWidgets.QLineEdit(value)
            line_edit.setStyleSheet('''
                QLineEdit {
                    background-color: #3a3a3a;
                    color: #cccccc;
                    border: 1px solid #555555;
                    border-radius: 4px;
                    padding: 6px;
                }
            ''')
            if name in tooltips:
                line_edit.setToolTip(tooltips[name])
            self.fields[name] = line_edit
            form_layout.addRow(f'{name}:', line_edit)

        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll_widget = QtWidgets.QWidget()
        scroll_widget.setLayout(form_layout)
        scroll.setWidget(scroll_widget)

        button_box = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel
        )
        button_box.accepted.connect(self.accept)
        button_box.rejected.connect(self.reject)

        layout.addWidget(scroll)
        layout.addWidget(button_box)

    def get_templates_for_section(self):
        '''Return {attr name: display string} for this section.'''
        if self.section == 'types':
            return {
                'GRP': rt_constants.GRP,
                'CTRL': rt_constants.CTRL,
                'JNT': rt_constants.JNT,
                'SDK': rt_constants.SDK,
                'CRV': rt_constants.CRV,
                'CSR': rt_constants.CSR,
                'HDL': rt_constants.HDL,
                'EFF': rt_constants.EFF,
                'VIS': rt_constants.VIS,
                'COND': rt_constants.COND,
                'CST': rt_constants.CST,
            }
        elif self.section == 'controls':
            return {
                'ROOT_CTRL': rt_constants.ROOT_CTRL,
                'COG_CTRL': rt_constants.COG_CTRL,
                'BASECTRL_GRP': rt_constants.BASECTRL_GRP,
                'BASECTRL': rt_constants.BASECTRL,
                'CTRLROOT_GRP': rt_constants.CTRLROOT_GRP,
                'CTRL_GRP': rt_constants.CTRL_GRP,
                'CONTROL': rt_constants.CONTROL,
                'JOINT': rt_constants.JOINT,
            }
        elif self.section == 'groups':
            return {
                'ROOT_GRP': rt_constants.ROOT_GRP,
                'GEOMETRY_GRP': rt_constants.GEOMETRY_GRP,
                'CONTROL_GRP': rt_constants.CONTROL_GRP,
                'SKELETON_GRP': rt_constants.SKELETON_GRP,
                'RIG_SYSTEMS_GRP': rt_constants.RIG_SYSTEMS_GRP,
                'CLUSTERS_GRP': rt_constants.CLUSTERS_GRP,
                'SCALE_GRP': rt_constants.SCALE_GRP,
                'SDK_GRP': rt_constants.SDK_GRP,
                'SDK_JNT': rt_constants.SDK_JNT,
                'GROUP': rt_constants.GROUP,
            }
        elif self.section == 'curves':
            return {
                'CURVE': rt_constants.CURVE,
                'CURVE_SCALE': rt_constants.CURVE_SCALE,
                'CURVEINFO': rt_constants.CURVEINFO,
                'CLUSTER_GRP': rt_constants.CLUSTER_GRP,
                'CLUSTER': rt_constants.CLUSTER,
                'CLUSTER_HANDLE': rt_constants.CLUSTER_HANDLE,
                'UPV_CTRLGRP': rt_constants.UPV_CTRLGRP,
                'UPV_CTRL': rt_constants.UPV_CTRL,
                'CLUSTER_UPV': rt_constants.CLUSTER_UPV,
                'CLUSTER_UPV_HANDLE': rt_constants.CLUSTER_UPV_HANDLE,
            }
        elif self.section == 'spline':
            return {
                'SPLINE_GRP': rt_constants.SPLINE_GRP,
                'SPLINE_HANDLE': rt_constants.SPLINE_HANDLE,
                'SPLINE_EFFECTOR': rt_constants.SPLINE_EFFECTOR,
                'SPLINE_IK_CTRL': rt_constants.SPLINE_IK_CTRL,
                'SPLINE_FLOAT_CTRL': rt_constants.SPLINE_FLOAT_CTRL,
                'SPLINE_BOT': rt_constants.SPLINE_BOT,
                'SPLINE_BOT_SML': rt_constants.SPLINE_BOT_SML,
                'SPLINE_MID_ROT': rt_constants.SPLINE_MID_ROT,
                'SPLINE_MID': rt_constants.SPLINE_MID,
                'SPLINE_TOP_SML': rt_constants.SPLINE_TOP_SML,
                'SPLINE_TOP': rt_constants.SPLINE_TOP,
            }
        elif self.section == 'ikfk':
            return {
                'IKFK': rt_constants.IKFK,
                # Edit the full list; the active modes (IKFK_MODES) are
                # worked out from it again for the current build options
                'IKFK_MODES': ', '.join(rt_constants.IKFK_MODES_ALL),
                # Show (longName, niceName, dv); the enum comes from IKFK_MODES
                'IKFK_SWITCH': ', '.join([rt_constants.IKFK_SWITCH[0],
                                          rt_constants.IKFK_SWITCH[1],
                                          str(rt_constants.IKFK_SWITCH[3])]),
                'IKFK_DIVIDER': ', '.join(rt_constants.IKFK_DIVIDER),
                'STRETCH_DIVIDER': ', '.join(rt_constants.STRETCH_DIVIDER),
                'ANIM_DIVIDER': ', '.join(rt_constants.ANIM_DIVIDER),
                'TWIST_DIVIDER': ', '.join(rt_constants.TWIST_DIVIDER),
                'SCALE_DIVIDER': ', '.join(rt_constants.SCALE_DIVIDER),
            }
        return {}

    def get_tooltips_for_section(self):
        '''Return {attr name: tooltip} for this section.'''
        if self.section == 'ikfk':
            mode_lines = '\n'.join(
                f'{mode}: {desc}'
                for mode, desc in rt_constants.IKFK_MODE_DESCRIPTIONS.items())
            return {
                'IKFK': 'Name template of the per-tail switch attribute '
                        'on the cog control (e.g. tail_ikfk).',
                'IKFK_MODES': 'Modes offered by the IKFK switch:\n'
                              + mode_lines +
                              '\nModes are positional (1=SplineIK, 2=IK, '
                              '3=Float, 4=FK), so they can be renamed '
                              'freely. The FK mode is only offered when '
                              'FK is built alongside IK.',
                'IKFK_SWITCH': 'Switch attribute shown on every control: '
                               '(longName, niceName, default mode index).',
            }
        return {}

    def accept(self):
        '''Validate and commit all fields to rig_tail_constants.'''
        parsed = {}
        for name, line_edit in self.fields.items():
            text = line_edit.text()
            if name in self.LIST_FIELDS or name in self.TUPLE_FIELDS:
                items = [s.strip() for s in text.split(',') if s.strip()]
                count = self.TUPLE_FIELDS.get(name)
                if count is not None and len(items) != count:
                    QtWidgets.QMessageBox.warning(
                        self, 'Warning',
                        f'{name} needs {count} comma-separated values.')
                    return
                if name == 'IKFK_SWITCH':
                    try:
                        dv = int(items[2])
                    except ValueError:
                        QtWidgets.QMessageBox.warning(
                            self, 'Warning',
                            'IKFK_SWITCH default index must be an integer.')
                        return
                    # Empty enum for now; rebuild_derived() fills it from
                    # IKFK_MODES below
                    parsed[name] = (items[0], items[1], '', dv)
                elif name in self.TUPLE_FIELDS:
                    parsed[name] = tuple(items)
                elif name == 'IKFK_MODES':
                    if len(items) not in (3, 4):
                        QtWidgets.QMessageBox.warning(
                            self, 'Warning',
                            'IKFK_MODES needs 3 or 4 comma-separated '
                            'names (SplineIK, IK, Float and optionally '
                            'FK positions).')
                        return
                    # Write the full list; the active IKFK_MODES are worked
                    # out from it for the build options
                    parsed['IKFK_MODES_ALL'] = items
                else:
                    parsed[name] = items
            else:
                parsed[name] = text

        for name, value in parsed.items():
            setattr(rt_constants, name, value)
        rt_constants.rebuild_derived()
        super().accept()


class ConstantsEditor(QtWidgets.QDialog):
    '''
    Pop-up editor for numeric constants: control counts ('num') and
    control sizes ('size').
    '''

    # Which PRESERVE_CTRL control types each size constant controls.
    # Several sizes share a type (every spline control is sized from its
    # own constant but preserved as one set, and IK_CTRL_SZ builds both
    # the IK and Float sets), so their checkboxes are kept in step.
    PRESERVE_KEYS = {
        'ROOT_CTRL_SZ': ['root'],
        'COG_CTRL_SZ': ['cog'],
        'BASE_CTRL_SZ': ['base'],
        'VARFK_CTRL_SZ': ['varfk'],
        'FK_CTRL_SZ': ['fk'],
        'IK_CTRL_SZ': ['ik', 'float'],
        'SPLINE_UPV_SZ': ['upvec'],
        'SPLINE_BOT_SZ': ['spline'],
        'SPLINE_BOT_SML_SZ': ['spline'],
        'SPLINE_MID_ROT_SZ': ['spline'],
        'SPLINE_MID_SZ': ['spline'],
        'SPLINE_TOP_SML_SZ': ['spline'],
        'SPLINE_TOP_SZ': ['spline'],
    }

    def __init__(self, section, parent=None, keep_shapes=False):
        super().__init__(parent)
        self.section = section
        # Keep Shapes keeps every type, so the Preserve boxes do nothing
        self.keep_shapes = keep_shapes
        self.setWindowTitle(f'Edit Constants: {section.title()}')
        self.setMinimumSize(480, 440)
        self.fields = {}
        self.preserve_fields = {}
        self.setup_ui()

    def on_preserve_toggled(self, name, checked):
        '''
        Gray out the size this checkbox controls, and keep checkboxes that
        share a control type in step, so the same flag can't be shown
        checked on one row and unchecked on another.
        '''
        spinbox = self.fields.get(name)
        if spinbox:
            spinbox.setEnabled(not checked)

        keys = set(self.PRESERVE_KEYS.get(name, []))
        for other, box in self.preserve_fields.items():
            if other == name or not keys & set(self.PRESERVE_KEYS.get(other, [])):
                continue
            if box.isChecked() != checked:
                box.blockSignals(True)
                box.setChecked(checked)
                box.blockSignals(False)
                other_spin = self.fields.get(other)
                if other_spin:
                    other_spin.setEnabled(not checked)

    def setup_ui(self):
        '''Build one spinbox per constant in this section.'''
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)

        if self.section == 'size':
            text = (
                'Keep Shapes is on, so these sizes have no effect on existing '
                'controls. They only count for new ones. To resize existing '
                'controls, turn Keep Shapes off and build again. Types ticked '
                'Preserve stay as they are even then.'
                if self.keep_shapes else
                'Preserve keeps an existing control\'s curves as they are, '
                'so hand-tuned shapes survive a rebuild. The size next to it '
                'then has no effect and is greyed out. Controls that do not '
                'exist yet are always built from the size.')
            note = QtWidgets.QLabel(text)
            note.setWordWrap(True)
            note.setStyleSheet('color: #999999; padding-bottom: 6px;')
            layout.addWidget(note)

        form_layout = QtWidgets.QFormLayout()
        form_layout.setSpacing(8)

        constants = self.get_constants_for_section()

        for name, value in constants.items():
            if self.section == 'num':
                spinbox = QtWidgets.QSpinBox()
                spinbox.setRange(1, 20)
                spinbox.setValue(value)
            else:
                spinbox = QtWidgets.QDoubleSpinBox()
                spinbox.setRange(0.1, 100.0)
                spinbox.setDecimals(1)
                spinbox.setValue(value)

            spinbox.setStyleSheet('''
                QSpinBox, QDoubleSpinBox {
                    background-color: #3a3a3a;
                    color: #cccccc;
                    border: 1px solid #555555;
                    border-radius: 4px;
                    padding: 6px;
                }
                QSpinBox:disabled, QDoubleSpinBox:disabled {
                    background-color: #333333;
                    color: #666666;
                    border: 1px solid #444444;
                }
            ''')
            self.fields[name] = spinbox

            keys = self.PRESERVE_KEYS.get(name) if self.section == 'size' else None
            if not keys:
                form_layout.addRow(f'{name}:', spinbox)
                continue

            checkbox = QtWidgets.QCheckBox('Preserve')
            checkbox.setChecked(bool(rt_constants.PRESERVE_CTRL.get(keys[0], False)))
            checkbox.setToolTip(
                f"Keep existing shapes for: {', '.join(keys)}.\n"
                f'{name} is ignored while this is checked.')
            checkbox.toggled.connect(
                lambda checked, n=name: self.on_preserve_toggled(n, checked))
            checkbox.setEnabled(not self.keep_shapes)
            spinbox.setEnabled(self.keep_shapes or not checkbox.isChecked())
            self.preserve_fields[name] = checkbox

            row = QtWidgets.QWidget()
            row_layout = QtWidgets.QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.addWidget(spinbox, 1)
            row_layout.addWidget(checkbox)
            form_layout.addRow(f'{name}:', row)

        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll_widget = QtWidgets.QWidget()
        scroll_widget.setLayout(form_layout)
        scroll.setWidget(scroll_widget)

        button_box = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel
        )
        button_box.accepted.connect(self.accept)
        button_box.rejected.connect(self.reject)

        layout.addWidget(scroll)
        layout.addWidget(button_box)

    def get_constants_for_section(self):
        '''Return {attr name: current value} for this section.'''
        if self.section == 'num':
            return {
                'NUM_CTRL_FK': rt_constants.NUM_CTRL_FK,
                'NUM_CTRL_IK': rt_constants.NUM_CTRL_IK,
            }
        elif self.section == 'size':
            return {
                'ROOT_CTRL_SZ': rt_constants.ROOT_CTRL_SZ,
                'COG_CTRL_SZ': rt_constants.COG_CTRL_SZ,
                'BASE_CTRL_SZ': rt_constants.BASE_CTRL_SZ,
                'VARFK_CTRL_SZ': rt_constants.VARFK_CTRL_SZ,
                'FK_CTRL_SZ': rt_constants.FK_CTRL_SZ,
                'IK_CTRL_SZ': rt_constants.IK_CTRL_SZ,
                'SPLINE_UPV_SZ': rt_constants.SPLINE_UPV_SZ,
                'SPLINE_BOT_SZ': rt_constants.SPLINE_BOT_SZ,
                'SPLINE_BOT_SML_SZ': rt_constants.SPLINE_BOT_SML_SZ,
                'SPLINE_MID_ROT_SZ': rt_constants.SPLINE_MID_ROT_SZ,
                'SPLINE_MID_SZ': rt_constants.SPLINE_MID_SZ,
                'SPLINE_TOP_SML_SZ': rt_constants.SPLINE_TOP_SML_SZ,
                'SPLINE_TOP_SZ': rt_constants.SPLINE_TOP_SZ,
            }
        return {}

    def accept(self):
        '''Write all spinbox values and Preserve flags to rig_tail_constants.'''
        for name, spinbox in self.fields.items():
            setattr(rt_constants, name, spinbox.value())
        # Written into the existing dict so any control type without a
        # size constant of its own keeps its current setting
        for name, checkbox in self.preserve_fields.items():
            for key in self.PRESERVE_KEYS.get(name, []):
                rt_constants.PRESERVE_CTRL[key] = checkbox.isChecked()
        rt_constants.rebuild_derived()
        super().accept()

def get_maya_window():
    '''Return the Maya main window as a QWidget for parenting.'''
    ptr = omui.MQtUtil.mainWindow()
    return wrapInstance(int(ptr), QtWidgets.QWidget)

def show_ui():
    '''
    Show the Tail Builder, closing any previous instance.

    Settings are not held by the window. Every editor writes straight to
    rig_tail_constants, and the window reads them back when it is built,
    so closing and reopening keeps the current values and whichever
    config file was loaded.

    What does reset them is a fresh import of rig_tail_constants, which
    runs load_config() again. Reopening with

        rig_tail.main()          (or rig_tail_build_ui.show_ui())

    keeps the session's settings. Tail Reload drops every Rig Tail module,
    constants included, and starts again from the config file or the
    module defaults.
    '''
    global rig_tail_window
    # Found by object name, not by the module global, which the shelf
    # button has already dropped while the window it pointed to stays open.
    # Closing it writes its fields back, and the new window reads them.
    for old in settings_windows((BUILDER_NAME,), visible=False):
        old.close()
        old.deleteLater()

    parent = get_maya_window()
    rig_tail_window = RigTailUI(parent=parent)
    rig_tail_window.show()
    return rig_tail_window
