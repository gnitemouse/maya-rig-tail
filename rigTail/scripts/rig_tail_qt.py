'''
# rig_tail_qt.py
author: Daisy Jane @gnitemouse

Gives the windows the Qt that comes with the running Maya.

USING IT

        from rig_tail_qt import QtWidgets, QtCore, QtGui, wrapInstance

    Import from here and never from PySide directly. Maya 2024 has PySide2,
    and later versions have PySide6. No Maya has both.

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
'''

__all__ = ['QtWidgets', 'QtCore', 'QtGui', 'wrapInstance', 'QT_BINDING']

try:
    from PySide6 import QtWidgets, QtCore, QtGui
    from shiboken6 import wrapInstance
    QT_BINDING = 'PySide6'
except ImportError:
    from PySide2 import QtWidgets, QtCore, QtGui
    from shiboken2 import wrapInstance
    QT_BINDING = 'PySide2'
