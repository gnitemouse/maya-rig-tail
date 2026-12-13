'''
# rig_tail_test_fixture.py
author: Daisy Jane @gnitemouse

A known rig to test against: builds synthetic tails in a fresh scene.

The other test modules check whatever rig is open, which is the right
thing for a rigger's scene and the wrong thing for a test that has to
mean the same on every machine. This module builds the same rig every
time, from joint positions computed here, so a result can be compared
across runs and a test can run headless in mayapy:

    mayapy -c "import rig_tail_meta_test as t; t.run_all(build=True)"

Building OPENS A NEW SCENE. In the GUI, build_fixture refuses while the
open scene has unsaved changes unless force=True is passed.

The build reads its settings from rig_tail_constants, which also holds the
session's roster and caches. isolated_constants saves those values first
and puts them back afterwards, so running a test does not leave the
builder's settings pointing at the fixture.

Functions:
    build_fixture: new scene, synthetic chains, build; returns RigParts
    guard_unsaved: refuse to replace a GUI scene with unsaved changes
    isolated_constants: context manager restoring rig_tail_constants
    evaluate: force the scene to evaluate after a batch of setAttrs
    bn_matrices / compare_matrices: BN pose capture and comparison
    reset_pose: every control channel back to its default
'''

import contextlib
import copy
import math

import maya.cmds as cmds

import rig_tail_constants as rt_constants
import rig_tail_meta as rt_meta

FIXTURE_ROOT = 'fixture'

# Settings the fixture overrides. Saved and restored by value; the dicts and
# lists among them are deep-copied so an in-place edit cannot leak through.
SAVED_CONSTANTS = (
    'RIGPARTS', 'RIGPARTS_EXCLUDE', 'ROOT', 'BUILD_FK', 'BUILD_IK',
    'INDIV_FK', 'MAIN_CONTROLLER', 'SPACES_EXTRA', 'BIND_GEOMETRY', 'KEEP_WEIGHTS',
    'FORCE_REBUILD', 'EFFECTS', 'NUM_CTRL_FK', 'NUM_CTRL_IK',
    'IKFK_MODES', 'IKFK_SWITCH', 'JOINTS_BN', 'JOINTS_FK', 'JOINTS_IK',
    'JOINTS_FX', 'LAST_BUILD',
)


@contextlib.contextmanager
def isolated_constants():
    '''Restore every SAVED_CONSTANTS value on exit, error or not.'''
    saved = {name: copy.deepcopy(getattr(rt_constants, name))
             for name in SAVED_CONSTANTS}
    try:
        yield
    finally:
        for name, value in saved.items():
            setattr(rt_constants, name, value)


def guard_unsaved(force=False):
    '''
    Refuse to go on when a GUI session's open scene has unsaved changes,
    since the fixture is about to replace it. Headless sessions proceed.

    Raises
        RuntimeError: unsaved changes and force is off
    '''
    if (not force and not cmds.about(batch=True)
            and cmds.file(q=True, modified=True)):
        raise RuntimeError('The open scene has unsaved changes; save it, '
                           'or pass force=True to discard them')


def _chain_points(n, side, length=20.0):
    '''
    Joint positions for one tail: a curve rising then dipping in YZ, with
    an X offset per side so an L/R pair stands apart as mirror images.
    Bones shorten toward the tip, as most tails do, so uniform-length bugs
    have something to show up against.
    '''
    weights = [1.0 - 0.5 * i / max(n - 2, 1) for i in range(n - 1)]
    total = sum(weights)
    x = {'L': 3.0, 'R': -3.0}.get(side, 0.0)
    points, z, u = [], 0.0, 0.0
    for i in range(n):
        points.append((x, 10.0 + 2.5 * math.sin(u * math.pi * 1.2), -z))
        if i < n - 1:
            step = length * weights[i] / total
            z += step
            u += weights[i] / total
    return points


def _make_chain(rigname, n):
    side = rigname[0].upper() if rigname[:2].upper() in ('L_', 'R_') else 'C'
    cmds.select(cl=True)
    names = [f'BN_{rigname}_{i:02d}_jnt' for i in range(n - 1)]
    names.append(f'BN_{rigname}_ee_jnt')
    for name, p in zip(names, _chain_points(n, side)):
        cmds.joint(n=name, p=p)
    cmds.joint(names[0], e=True, oj='xyz', sao='yup', ch=True, zso=True)
    cmds.select(cl=True)
    return names[0]


def build_fixture(parts=('C_tail',), joints=12, indiv_fk=True,
                  num_ctrl_ik=5, num_ctrl_fk=3, main_controller=False,
                  effects=('stretchy',), spaces_extra=(), force=False,
                  new_scene=True, force_rebuild=False):
    '''
    Open a new scene, make one synthetic BN chain per part and build them.

    Call inside isolated_constants() to keep the session's own settings:
    the build writes the values it is given into rig_tail_constants.

    Arguments
        parts (tuple): Rig part names to build, e.g. ('L_tail', 'R_tail')
        joints (int): Joints per chain, the _ee_ end joint included
        indiv_fk (bool): Build the per-joint FK controls
        num_ctrl_ik (int): NUM_CTRL_IK
        num_ctrl_fk (int): NUM_CTRL_FK
        main_controller (bool): MAIN_CONTROLLER (needs two or more parts)
        effects (tuple): EFFECTS to switch on; the rest are switched off
        spaces_extra (tuple): SPACES_EXTRA, nodes the caller has made
        force (bool): Discard unsaved changes in the open scene
        new_scene (bool): False to rebuild in the open scene instead
        force_rebuild (bool): FORCE_REBUILD, the Tail Builder's Force
            Rebuild: tear every part down rather than reuse it

    Return
        dict: {rigname: rig_tail_meta.RigPart}
    '''
    import rig_tail as rt

    if new_scene:
        guard_unsaved(force)
        cmds.file(new=True, force=True)
        for rigname in parts:
            _make_chain(rigname, joints)
        cmds.group([f'BN_{p}_00_jnt' for p in parts], n=FIXTURE_ROOT)

    rt_constants.RIGPARTS = list(parts)
    rt_constants.RIGPARTS_EXCLUDE = []
    rt_constants.INDIV_FK = indiv_fk
    rt_constants.MAIN_CONTROLLER = main_controller
    rt_constants.BIND_GEOMETRY = False
    rt_constants.FORCE_REBUILD = force_rebuild
    rt_constants.NUM_CTRL_IK = num_ctrl_ik
    rt_constants.NUM_CTRL_FK = num_ctrl_fk
    rt_constants.SPACES_EXTRA = list(spaces_extra)
    for key in rt_constants.EFFECTS:
        rt_constants.EFFECTS[key] = key in effects

    rt.rig_tail_multiple(root=FIXTURE_ROOT, fk=True, ik=True)
    return {p: rt_meta.find_rig(p, '') for p in parts}


# EVALUATION AND MEASUREMENT ===========================================

def evaluate():
    '''
    Make the scene evaluate. Queries pull values on their own, but a time
    change is what every other rig tail test uses, and it is the one that
    also settles expressions and the IK solver.
    '''
    t = cmds.currentTime(q=True)
    cmds.currentTime(t + 1, e=True)
    cmds.currentTime(t, e=True)


def bn_matrices(rig):
    '''World matrix of every BN joint, base to tip.'''
    return [cmds.xform(j, q=True, ws=True, m=True) for j in rig.bn_joints]


def bn_matrices_at(rig, frame):
    '''bn_matrices at a frame, the current time moved there.'''
    cmds.currentTime(frame, e=True)
    return bn_matrices(rig)


def _rows(m):
    return [m[0:3], m[4:7], m[8:11]]


def _unit(v):
    length = math.sqrt(sum(c * c for c in v)) or 1.0
    return [c / length for c in v]


def compare_matrices(a, b):
    '''
    How far two lists of world matrices are apart.

    Return
        dict: max over the list of
            pos   distance between translations, scene units
            rot   angle between orientations, degrees (scale removed)
            scale difference between axis lengths
    '''
    worst = {'pos': 0.0, 'rot': 0.0, 'scale': 0.0}
    for ma, mb in zip(a, b):
        worst['pos'] = max(worst['pos'], math.dist(ma[12:15], mb[12:15]))
        ra, rb = _rows(ma), _rows(mb)
        for va, vb in zip(ra, rb):
            la = math.sqrt(sum(c * c for c in va))
            lb = math.sqrt(sum(c * c for c in vb))
            worst['scale'] = max(worst['scale'], abs(la - lb))
        ua, ub = [_unit(v) for v in ra], [_unit(v) for v in rb]
        # trace(Ra^T Rb) = sum of dot products of matching rows
        trace = sum(sum(x * y for x, y in zip(va, vb)) for va, vb in zip(ua, ub))
        cos = max(-1.0, min(1.0, (trace - 1.0) / 2.0))
        worst['rot'] = max(worst['rot'], math.degrees(math.acos(cos)))
    return worst


def _is_proxy(plug):
    # addAttr queries print an error on a static attribute before raising
    node, attr = plug.split('.', 1)
    if attr not in (cmds.listAttr(node, userDefined=True) or []):
        return False
    try:
        return bool(cmds.addAttr(plug, q=True, usedAsProxy=True))
    except RuntimeError:
        return False


def reset_pose(rig):
    '''
    Every keyable channel of every control back to its default value:
    transforms to identity, dials to the value they were created with.

    Proxy attributes are skipped. They are the cog's mode switch and the
    base control's dials seen from another control, so resetting them
    through a proxy would reset the master, and the base control's own
    channels already cover the dials.
    '''
    for ctrl in rig.controls():
        for attr in cmds.listAttr(ctrl, k=True) or []:
            plug = f'{ctrl}.{attr}'
            if attr == 'visibility' or _is_proxy(plug):
                continue
            if cmds.getAttr(plug, lock=True) or cmds.listConnections(
                    plug, s=True, d=False):
                continue
            if attr.startswith('scale'):
                default = 1.0
            elif attr.startswith(('translate', 'rotate')):
                default = 0.0
            else:
                default = cmds.attributeQuery(attr, n=ctrl, listDefault=True)[0]
            cmds.setAttr(plug, default)
