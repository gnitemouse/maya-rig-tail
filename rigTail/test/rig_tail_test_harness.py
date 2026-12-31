'''
# rig_tail_test_harness.py
author: Daisy Jane @gnitemouse

Runs a test on a real scene with mayapy, without touching the scene file.

USING IT

    In a script that you run with mayapy, not in an open Maya:

        import sys
        sys.path.insert(0, r'<repo>/rigTail/test')
        import rig_tail_test_harness as mh
        mh.start()                    # start(qt=True) to open windows
        mh.open_scene(r'C:/.../my_rig.ma')
        c = mh.Checks('SCENE')
        c.check('the scene has tails', len(rt_meta.find_rigs()) > 0)
        mh.finish(c)

    open_scene gives the open scene another file name at once, so a save
    can't overwrite the original.

Functions:
    start: set the path and start Maya
    open_scene: open a file and rename the scene
    evaluate: make Maya evaluate the scene
    positions: the world positions of some nodes
    moved: how far they have moved since
    Checks: collects the results
    finish: print the results, and exit with 0 if every check passed
'''

import os
import sys
import tempfile

_SCRATCH = os.path.join(tempfile.gettempdir(), 'rig_tail_harness')
# This file sits in <module>/test, beside <module>/scripts
_MODULE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def start(qt=False):
    '''
    Start Maya standalone with rigTail/scripts and rigTail/test importable.

    Arguments
        qt (bool): Make an offscreen QApplication first, for the picker and the
            Builder/Setup windows (standalone's own cannot hold widgets)
    '''
    for folder in ('test', 'scripts'):
        path = os.path.join(_MODULE, folder)
        if path not in sys.path:
            sys.path.insert(0, path)
    if qt:
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        fonts = os.path.join(os.environ.get('WINDIR', ''), 'Fonts')
        if os.path.isdir(fonts):
            os.environ.setdefault('QT_QPA_FONTDIR', fonts)
        from rig_tail_qt import QtWidgets
        if QtWidgets.QApplication.instance() is None:
            start.app = QtWidgets.QApplication(sys.argv[:1] or ['mayapy'])
    import maya.standalone
    maya.standalone.initialize()


def open_scene(path):
    '''Open a scene, then point it at a scratch file so it cannot be saved over.'''
    import maya.cmds as cmds
    cmds.file(path, open=True, force=True)
    os.makedirs(_SCRATCH, exist_ok=True)
    cmds.file(rename=os.path.join(_SCRATCH, os.path.basename(path)).replace('\\', '/'))
    return path


def evaluate():
    '''Settle expressions and IK the way the Rig Tail tests do: a time change.'''
    import maya.cmds as cmds
    t = cmds.currentTime(q=True)
    cmds.currentTime(t + 1, e=True)
    cmds.currentTime(t, e=True)


def positions(nodes):
    '''The world positions of some nodes.'''
    import maya.cmds as cmds
    return [cmds.xform(n, q=True, ws=True, t=True) for n in nodes]


def moved(nodes, before):
    '''The furthest any node moved since positions(nodes) gave before.'''
    evaluate()
    return max(max(abs(a - b) for a, b in zip(p, q))
               for p, q in zip(before, positions(nodes)))


class Checks(object):
    '''Collects ok/FAIL lines; result() is True when nothing failed.'''

    def __init__(self, title):
        self.title = title
        self.lines = [f'== {title}']
        self.failed = []

    def section(self, name):
        self.lines.append(f'-- {name}')

    def note(self, text):
        self.lines.append(f'     {text}')

    def check(self, label, ok, detail=''):
        self.lines.append(('ok   ' if ok else 'FAIL ') + label
                          + (f'  [{detail}]' if detail != '' else ''))
        if not ok:
            self.failed.append(label)
        return ok

    def guard(self, label, fn, *args, **kwargs):
        '''Run fn; an exception becomes a FAIL line instead of ending the run.'''
        try:
            return fn(*args, **kwargs)
        except Exception as e:
            self.check(f'{label} raised', False, repr(e))

    def result(self):
        return not self.failed


def finish(*checks):
    '''Print every Checks, stop Maya and exit 0 when all passed, else 1.'''
    ok = True
    for c in checks:
        print('\n'.join(c.lines))
        ok = ok and c.result()
    failed = [f for c in checks for f in c.failed]
    print(f'== {len(failed)} failed' + (': ' + '; '.join(failed) if failed else ''))
    sys.stdout.flush()
    # A normal shutdown, as the suite's tests end: on 2027 os._exit, with or
    # without uninitialize(), can leave mayapy stuck mid-exit for minutes
    sys.exit(0 if ok else 1)
