'''
# rig_tail_test_fixture.py
author: Daisy Jane @gnitemouse

Builds the same small rig every time, in a new scene, for the tests to use.

USING IT

        import rig_tail_test_fixture as rt_fixture
        with rt_fixture.isolated_constants():
            rigs = rt_fixture.build_fixture(('L_tail', 'R_tail'))
            rig = rigs['L_tail']            # a rig_tail_meta.RigPart

    build_fixture opens a new scene. If the open scene in Maya has unsaved
    changes, it stops, unless you pass force=True.

    A build writes to rig_tail_constants. isolated_constants puts the
    settings back afterwards, so a test doesn't change yours.

Functions:
    build_fixture: open a new scene, make joint chains and build them
    isolated_constants: put the settings back after a block
    guard_unsaved: stop if the open scene has unsaved changes
    evaluate: make Maya evaluate the scene
    bn_matrices: the world matrices of a tail's BN joints
    bn_matrices_at: the same at one frame
    animate: key a tail in one mode, moving over a range of frames
    motion: a tail's BN joints at several frames
    motion_drift: how far two motions differ, and where
    key_state: every key of some nodes, with its tangents
    compare_matrices: how far two sets of matrices differ
    reset_pose: set every control to its defaults
'''

import contextlib
import copy
import math
import random

import maya.cmds as cmds

import rig_tail_constants as rt_constants
import rig_tail_meta as rt_meta

FIXTURE_ROOT = 'fixture'

# Settings the fixture sets. Saved and put back by value; the dicts and
# lists among them are deep-copied, so an edit in place can't get through.
SAVED_CONSTANTS = (
    'RIGPARTS', 'RIGPARTS_EXCLUDE', 'ROOT', 'BUILD_FK', 'BUILD_IK',
    'INDIV_FK', 'MAIN_CONTROLLER', 'SPACES_EXTRA', 'BIND_GEOMETRY', 'KEEP_WEIGHTS',
    'KEEP_KEYS', 'KEEP_CONSTRAINTS', 'KEEP_SHAPES', 'PRESERVE_CTRL',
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
    an X offset per side, so an L/R pair sits apart as mirror images.
    Bones shorten toward the tip, as most tails do, so a bug that assumes
    bones of one length has something to show up against.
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
                  num_ctrl_ik=5, num_ctrl_fk=3, main_controller=False, on_cog=False,
                  effects=('stretchy',), spaces_extra=(), force=False,
                  new_scene=True, force_rebuild=False, bind_geometry=False):
    '''
    Open a new scene, make one synthetic BN chain per part and build them.

    Call inside isolated_constants() to keep the session's own settings:
    the build writes the values it is given into rig_tail_constants.

    Arguments
        parts (tuple): Rig part names to build, for example
            ('L_tail', 'R_tail')
        joints (int): Joints per chain, the _ee_ end joint included
        indiv_fk (bool): Build the per-joint FK controls
        num_ctrl_ik (int): NUM_CTRL_IK
        num_ctrl_fk (int): NUM_CTRL_FK
        main_controller (bool): MAIN_CONTROLLER (needs two or more parts)
        on_cog (bool): With main_controller, set every tail's Inherit flag
            to Cog after the build. New ones are on Base
        effects (tuple): EFFECTS to switch on; the rest are switched off
        spaces_extra (tuple): SPACES_EXTRA, nodes the caller has made
        force (bool): Discard unsaved changes in the open scene
        new_scene (bool): False to rebuild in the open scene instead
        force_rebuild (bool): FORCE_REBUILD, the Tail Builder's Force
            Rebuild: tear every part down rather than reuse it
        bind_geometry (bool): BIND_GEOMETRY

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
    rt_constants.BIND_GEOMETRY = bind_geometry
    rt_constants.FORCE_REBUILD = force_rebuild
    rt_constants.NUM_CTRL_IK = num_ctrl_ik
    rt_constants.NUM_CTRL_FK = num_ctrl_fk
    rt_constants.SPACES_EXTRA = list(spaces_extra)
    for key in rt_constants.EFFECTS:
        rt_constants.EFFECTS[key] = key in effects

    rt.rig_tail_multiple(root=FIXTURE_ROOT, fk=True, ik=True)
    rigs = {p: rt_meta.find_rig(p, '') for p in parts}
    if on_cog:
        for rig in rigs.values():
            cmds.setAttr(rig.inherit_plug(), 0)
    return rigs


# EVALUATION AND MEASUREMENT ===========================================

def evaluate():
    '''
    Make the scene evaluate. Queries pull values by themselves, but a time
    change is what every other Rig Tail test uses, and it is the one that
    also evaluates expressions and the IK solver.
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


def animate(rig, mode, seed=1, frames=(1, 20)):
    '''
    Key every control of a tail and its switch, in one mode, at two frames
    with a different pose at each, so that every frame between them differs.
    '''
    rng = random.Random(seed)
    rig.set_mode(mode)
    for frame in frames:
        for ctrl in rig.mode_controls(mode):
            for attr, reach in [(f't{a}', 0.6) for a in 'xyz'] + [(f'r{a}', 12) for a in 'xyz']:
                if cmds.getAttr(f'{ctrl}.{attr}', settable=True):
                    cmds.setAttr(f'{ctrl}.{attr}', rng.uniform(-reach, reach))
        cmds.setKeyframe(rig.controls(), time=(frame,))
        cmds.setKeyframe(rig.mode_plug(), time=(frame,))


def motion(rig, frames):
    '''{frame: bn_matrices} for each frame.'''
    return {f: bn_matrices_at(rig, f) for f in frames}


def motion_drift(a, b):
    '''(the most a joint moved between two motions, the frame) over b's frames.'''
    return max((compare_matrices(a[f], b[f])['pos'], f) for f in b)


def key_state(nodes):
    '''{plug: (times, values, tangent types and angles)} for the keyed channels.'''
    out = {}
    for node in nodes:
        for attr in cmds.listAttr(node, k=True) or []:
            on = {'attribute': attr, 'q': True}
            times = cmds.keyframe(node, timeChange=True, **on)
            if times:
                out[f'{node}.{attr}'] = (
                    times, cmds.keyframe(node, valueChange=True, **on),
                    cmds.keyTangent(node, itt=True, ott=True, **on),
                    [round(a, 6) for a in cmds.keyTangent(node, ia=True, oa=True, **on)])
    return out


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
    transforms to identity, attributes to the value they were created with.

    Proxy attributes are skipped. They are the cog's mode switch and the
    base control's attributes seen from another control, so resetting them
    through a proxy would reset the master, and the base control's own
    channels already cover the attributes.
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
