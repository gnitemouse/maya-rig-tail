'''
# rig_tail_qt.py
author: Daisy Jane @gnitemouse

Gives the windows the Qt that comes with the running Maya, and the box that
asks a question.

USING IT

        from rig_tail_qt import QtWidgets, QtCore, QtGui, wrapInstance
        from rig_tail_qt import ask
        if ask(self, 'Remove Rig', 'Remove 3 rig parts?') == 'Yes':
            ...

    Import from here and never from PySide directly. Maya 2024 has PySide2,
    and later versions have PySide6. No Maya has both.

    Ask every question with ask, so that Cancel is always on the left.
    QMessageBox.warning puts it where the platform does, which on Windows is
    the right.

THINGS TO WATCH FOR

    PySide6 is tried first. If someone has installed PySide2 into a Maya
    with Qt6, importing it would crash Maya and not raise an ImportError.

    The windows only use names that are the same in both. Check a Qt class
    before you use it: QAction, for one, is in QtWidgets in Qt5 and in QtGui
    in Qt6. The short enum names, such as Qt.AlignCenter, work in both.

Names:
    QtWidgets, QtCore, QtGui: the modules of the binding
    wrapInstance: turns a Maya window pointer into a Qt widget
    QT_BINDING: 'PySide6' or 'PySide2'

Functions:
    ask: ask a question, with Cancel on the left
'''

__all__ = ['QtWidgets', 'QtCore', 'QtGui', 'wrapInstance', 'QT_BINDING', 'ask']

try:
    from PySide6 import QtWidgets, QtCore, QtGui
    from shiboken6 import wrapInstance
    QT_BINDING = 'PySide6'
except ImportError:
    from PySide2 import QtWidgets, QtCore, QtGui
    from shiboken2 import wrapInstance
    QT_BINDING = 'PySide2'


def ask(parent, title, text, actions=('Yes',), default='Cancel'):
    '''
    Ask a question, with Cancel on the left and the actions right of it.

    Arguments
        parent (QWidget): Window the box belongs to
        title (str): Title of the box
        text (str): The question
        actions (tuple): Labels of the other buttons, from left to right
        default (str): Label of the button that Enter presses

    Return
        str: label of the button pressed; 'Cancel' for a closed box
    '''
    box = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Warning, title, text,
                                QtWidgets.QMessageBox.Cancel, parent)
    # The GNOME order, on every platform. It lists buttons of one role from
    # the right, and puts a second one with AcceptRole left of Cancel
    box.setStyleSheet('QDialogButtonBox { button-layout: 3 }')
    buttons = {'Cancel': box.button(QtWidgets.QMessageBox.Cancel)}
    for label in reversed(actions):
        buttons[label] = box.addButton(label, QtWidgets.QMessageBox.YesRole)
    box.setDefaultButton(buttons[default])
    # PySide2 (Maya 2024) calls it exec_
    (box.exec if hasattr(box, 'exec') else box.exec_)()
    clicked = box.clickedButton()
    return next((label for label, button in buttons.items()
                 if button is clicked), 'Cancel')
