'''
# rig_tail_keep.py
author: Daisy Jane @gnitemouse

Keeps the work that people did on the controls when a rig is built again.

This header is a guide to the module. It follows a rebuild from the start
to the end, says what each Keep option covers, and ends with how to add to
it and what to watch for. For a table of what survives, see What a rebuild
keeps in rig_tail_documentation.md.

USING IT

    rig_tail wraps every build in it:

        with rt_keep.keeping() as kept:
            kept.set_aside(fk, ik)           # before anything is changed
            ...                              # the build
                                             # put back on the way out

    To list what a build with the current settings would delete:

        rt_keep.losses(fk=True, ik=True)

HOW A REBUILD KEEPS THINGS

    The build measures the rig, so it has to run with the controls at rest.
    What is on them is taken off first and put back at the end.

    1. set_aside makes a stand-in for each control, an empty transform in
       a temporary group. It moves the keys and connections of the control's
       channels to the same channels of the stand-in, writes down the values,
       and sets the control to its defaults.
    2. A constraint that a person made moves under the stand-in too. It has
       another name while it is there, so nothing in the build takes it for
       one of its own. A target that a person added to a constraint of the
       build is taken off it, and added to the new one at the end.
    3. The build runs. It uses the same control nodes again, also in a full
       teardown (rig_tail_cleanup.cleanup_rigname). Everything on a control
       that isn't listed here therefore stays without any help: added
       attributes, child objects, sets, display layers and rotate order.
    4. put_back moves it all back and deletes the stand-ins. It logs a
       warning with whatever has no place in the new layout.

WHAT EACH OPTION COVERS

    KEEP_KEYS          values and keys of the controls' channels and dials,
                       driven keys, Space, and the mode of the tail
    KEEP_CONSTRAINTS   constraints on the controls and on their groups, and
                       targets added to the build's constraints on the groups
    KEEP_SHAPES        curves and colors. rig_tail_control reads this one
                       (keeps_shapes), since shapes need no setting aside

    With an option off, those things are deleted. A connection from
    anything else, such as an expression or an attribute of another object,
    is always kept.

    The ALL TAILS dials and the Inherit flags on the cog are always kept,
    and so is the pose of the root and the cog. Tails that aren't being
    built use them too. Where the whole rig was moved is kept as well: the
    top group, and the offsetParentMatrix of the root and cog. The build
    runs with them at rest, as when the rig was first built.

ADDING TO IT

    A new dial on a control needs nothing here if rig_tail_layout.build_dial
    knows it. Otherwise add it to OWN_DIALS.

    A new constraint that the build puts on a control group: add its targets
    to _added_targets. It would otherwise be taken for a person's, and come
    back next to the new one at every rebuild.

    A control with another default shape: change LOOKS as well.

THINGS TO WATCH FOR

    A stand-in must not have the name of a rig part in its name. The
    cleanup deletes driven keys that drive a node named after a part.

    An animation curve or a conversion node that drives nothing is deleted
    by the cleanup. That is why connections move to a stand-in and are not
    just written down.

    put_back runs after rig_tail_layout.relay, which makes attributes again.

    A compound that is connected as a whole, such as rotate from a
    multiplyDivide, moves to the stand-in without its axes. Each axis is
    connected through the compound, so writing it back would fail.

    A pose is put back as numbers. If the control counts change, a control
    with the same name can be at another place on the tail, and the same
    numbers give another pose.

Functions:
    keeping: the context a build runs in
    losses: what a build with the current settings would delete
    keeps: whether a Keep option is on
    Kept: what one build has set aside
'''

import re
from contextlib import contextmanager

import maya.cmds as cmds
import maya.api.OpenMaya as om

from logger_config import logger_setup
import rig_tail_constants as rt_constants
import rig_tail_cache as rt_cache
import rig_tail_cleanup as rt_cleanup
import rig_tail_control as rt_control
import rig_tail_ctrlall as rt_ctrlall
import rig_tail_layout as rt_layout
import rig_tail_maya as rt_maya
import rig_tail_math as rt_math
import rig_tail_meta as rt_meta
import rig_tail_naming as rt_naming
import rig_tail_restpose as rt_rest
import rig_tail_space as rt_space

logger = logger_setup(__name__)

HOLDER = 'rigTailKeep'

COMPOUNDS = ('translate', 'rotate', 'scale', 'shear')
CHANNELS = [f'{attr}{axis}' for attr in COMPOUNDS[:3] for axis in 'XYZ'] \
    + ['shearXY', 'shearXZ', 'shearYZ']
# Their defaults, which are the same on every node. Most of what Keep holds
# is one of these, so knowing them saves thousands of queries a build
CHANNEL_DEFAULTS = {a: 1.0 if a.startswith('scale') else 0.0 for a in CHANNELS}
OPM = 'offsetParentMatrix'
# Dials of the controls that rig_tail_layout.build_dial doesn't list.
# num_joints and orig_position are left out: the build works them out
OWN_DIALS = (rt_space.SPACE_ATTR, 'position', 'falloff')

# The shape and color each type of control is built with, for telling an
# edited shape from a new one: (shape, circle normal, color). The names are
# the keys of PRESERVE_CTRL, and mid_rot is the one SplineIK sphere
LOOKS = {
    'root': ('circle', 'y', 'lightgreen'),
    'cog': ('circle', 'y', 'cyan'),
    'base': ('circle', 'y', 'magenta'),
    'varfk': ('cube', None, 'lightpink'),
    'fk': ('circle', 'x', 'pink'),
    'ik': ('cube', None, 'neonyellow'),
    'float': ('cube', None, 'cyan'),
    'spline': ('cube', None, 'neonred'),
    'mid_rot': ('sphere', None, 'neongreen'),
    'upvec': ('sphere', None, 'purple'),
}


def keeps(option):
    '''
    Whether a Keep option is on: 'KEEP_KEYS', 'KEEP_CONSTRAINTS' or
    'KEEP_SHAPES'.

    The shelf buttons don't reload rig_tail_constants, so a session that was
    open during an update can lack the setting. That counts as on, which is
    the default.
    '''
    return bool(getattr(rt_constants, option, True))


@contextmanager
def keeping():
    '''
    Give back what set_aside took, at the end of the block.

    It is given back after an error too, so that a build that stopped
    doesn't leave the keys on the stand-ins.

    Return
        Kept: call its set_aside before the build changes anything
    '''
    kept = Kept()
    try:
        yield kept
    except Exception:
        kept.put_back()
        raise
    with rt_maya.timed('layout.put_back'):
        kept.put_back()


# READING A CONTROL ====================================================

def _dials(ctrl):
    '''The dials of a control that hold a value of their own.'''
    return [a for a in cmds.listAttr(ctrl, ud=True) or []
            if (a in OWN_DIALS or rt_layout.build_dial(a))
            and 'divider' not in a.lower()
            and not rt_layout.is_proxy(f'{ctrl}.{a}')]


def _source(plug):
    '''The plug connected straight into a plug, or None.'''
    src = cmds.listConnections(plug, s=True, d=False, p=True) or []
    return src[0] if src else None


def _default(node, attr):
    '''The default value of an attribute.'''
    if attr == OPM:
        return list(om.MMatrix())
    if attr in CHANNEL_DEFAULTS:
        return CHANNEL_DEFAULTS[attr]
    return cmds.attributeQuery(attr, n=node, listDefault=True)[0]


def _differs(a, b):
    '''Whether two values, or two matrices, are different.'''
    if isinstance(a, (list, tuple)):
        return any(abs(x - y) > 1e-6 for x, y in zip(a, b))
    return abs(a - b) > 1e-6


def _labels(node, attr):
    '''The labels of an enum attribute, or None for any other.'''
    if attr in CHANNEL_DEFAULTS or attr == OPM:
        return None
    if not cmds.attributeQuery(attr, n=node, enum=True):
        return None
    return cmds.attributeQuery(attr, n=node, listEnum=True)[0].split(':')


def _is_curve(node):
    return cmds.nodeType(node).startswith('animCurve')


def _layers(plug):
    '''The animation layers a channel is on.'''
    return cmds.listConnections(plug, s=False, d=True, type='animLayer') or []


def _key_curves(plug):
    '''
    The curves with the keys of a channel: keys on the time slider and
    driven keys. Maya puts a pairBlend between them when the channel has a
    constraint too, and a blendWeighted when several drivers have keys.
    '''
    out = []
    for src in cmds.listConnections(plug, s=True, d=False, scn=True) or []:
        typ = cmds.nodeType(src)
        feeds = [src]
        if typ == 'blendWeighted':
            feeds = cmds.listConnections(f'{src}.input', s=True, d=False, scn=True)
        elif typ == 'pairBlend':
            attr = plug.rsplit('.', 1)[1]
            feeds = cmds.listConnections(
                [f'{src}.in{attr[0].upper()}{attr[1:]}{n}' for n in (1, 2)],
                s=True, d=False, scn=True)
        out += [c for c in feeds or [] if _is_curve(c)]
    return out


def _delete_keys(plug):
    '''
    Delete the keys of a channel, in every animation layer. A curve that
    drives something else as well, or a referenced one, is only
    disconnected. A constraint or link on the channel stays.
    '''
    for layer in set(_layers(plug)):
        cmds.animLayer(layer, e=True, removeAttribute=plug)
    for curve in _key_curves(plug):
        dests = cmds.listConnections(curve, s=False, d=True, p=True, scn=True) or []
        if len(dests) > 1 or cmds.referenceQuery(curve, isNodeReferenced=True):
            src = _source(plug)
            if src and src.split('.', 1)[0] == curve:
                cmds.disconnectAttr(src, plug)
            continue
        cmds.delete(curve)


def _added_targets(constraint, ctrl, kind, controls):
    '''
    The targets a person added to a constraint that the build made on a
    control group. The build's has the name Maya gives it, and the targets
    rig_tail_connect uses, or none, which an older build could leave.

    Arguments
        constraint (str): The constraint
        ctrl (str): The control under the group
        kind (str): The control's type
        controls (dict): built_controls of the rig part

    Return
        list or None: the added targets, empty when there are none. None
            when the build didn't make the constraint
    '''
    group, _ = controls[ctrl]
    if not re.fullmatch(re.escape(group) + r'_parentConstraint\d+',
                        rt_maya.leaf(constraint)):
        return None
    targets = cmds.parentConstraint(constraint, q=True, targetList=True) or []
    if not targets:
        return []
    if kind == 'fk':
        # The last SDK group of its joint, whose number is NUM_CTRL_FK
        ours = [t for t in targets if t.endswith(f'_{rt_constants.SDK}')]
        return [t for t in targets if t not in ours] if len(ours) == 1 else None
    # The IK and Float target of the end up-vector control is the last of
    # its row, so its number depends on NUM_CTRL_IK. Only the row counts
    ours = [t for t in targets if rt_maya.leaf(t) in controls]
    row = sorted(controls[rt_maya.leaf(t)][1] for t in ours)
    if row != {'upvec': ['float', 'ik', 'spline'],
               'spline': ['spline', 'spline']}.get(kind):
        return None
    return [t for t in targets if t not in ours]


def _is_build_constraint(constraint, ctrl, kind, controls):
    '''Whether the build made a constraint on a control group, with or
    without targets that a person added.'''
    return _added_targets(constraint, ctrl, kind, controls) is not None


def _extended_constraints(ctrl, controls):
    '''
    The build's constraints on a control group that a person added targets
    to.

    Return
        list: (constraint, [added targets]) per constraint
    '''
    group, kind = controls[ctrl]
    if not cmds.objExists(group):
        return []
    out = []
    for constraint in _own_constraints(group):
        added = _added_targets(constraint, ctrl, kind, controls)
        if added:
            out.append((constraint, added))
    return out


def _target_plugs(constraint, target):
    '''
    The plugs of one target of a parentConstraint.

    Return
        tuple: (the target's plug, its weight plug) as
            '<constraint>.target[i]' and '<constraint>.<alias>'
    '''
    targets = cmds.parentConstraint(constraint, q=True, targetList=True) or []
    aliases = cmds.parentConstraint(constraint, q=True, weightAliasList=True) or []
    path = cmds.ls(target, long=True)[0]
    weight = next(a for t, a in zip(targets, aliases)
                  if cmds.ls(t, long=True)[0] == path)
    for i in cmds.getAttr(f'{constraint}.target', multiIndices=True) or []:
        src = cmds.listConnections(f'{constraint}.target[{i}].targetParentMatrix',
                                   s=True, d=False) or []
        if src and cmds.ls(src[0], long=True)[0] == path:
            return f'{constraint}.target[{i}]', f'{constraint}.{weight}'
    raise RuntimeError(f'{target} is not a target of {constraint}')


def _own_constraints(node):
    '''The constraints directly under a node, as full paths.'''
    return cmds.listRelatives(node, type='constraint', f=True) or []


def _added_constraints(ctrl, controls):
    '''The constraints a person put on a control or on its group.'''
    group, kind = controls[ctrl]
    out = _own_constraints(ctrl)
    if cmds.objExists(group):
        out += [c for c in _own_constraints(group)
                if not _is_build_constraint(c, ctrl, kind, controls)]
    return out


def _added_sources(rigname, group, constraints):
    '''
    The channels of a control group that something other than the build
    drives. The build's nodes are named after the rig part.

    Arguments
        rigname (str): Name of rig component
        group (str): The control group
        constraints (list): The person's constraints on it

    Return
        list: attribute names
    '''
    added = set(cmds.ls(constraints, uuid=True)) if constraints else set()
    prefixes = rt_cleanup._part_prefixes([rigname]) + (f'{rigname}_',)
    out = []
    for attr in COMPOUNDS + tuple(CHANNELS) + (OPM,):
        for src in cmds.listConnections(f'{group}.{attr}', s=True, d=False,
                                        scn=True) or []:
            typ = cmds.nodeType(src)
            if (typ.startswith(('animCurveT', 'animBlend')) or typ == 'pairBlend'
                    or cmds.ls(src, uuid=True)[0] in added
                    or not rt_maya.leaf(src).startswith(prefixes)):
                out.append(attr)
                break
    return out


# TELLING WHAT HAS WORK ON IT ==========================================

def _shape_edited(ctrl, look):
    '''
    Whether the curves or the color of a control are different from what the
    build makes. The size doesn't count, since the size settings can have
    changed since the control was built.
    '''
    shape, normal, color = LOOKS[look]
    curves = cmds.listRelatives(ctrl, shapes=True, type='nurbsCurve', f=True) or []
    if len(curves) != (3 if shape == 'sphere' else 1):
        return True
    for curve in curves:
        if cmds.getAttr(f'{curve}.overrideEnabled') and (
                cmds.getAttr(f'{curve}.overrideRGBColors')
                or cmds.getAttr(f'{curve}.overrideColor')
                != rt_constants.COLOR_OVERRIDE[color]):
            return True

    rows = [cmds.getAttr(f'{curve}.controlPoints[*]') for curve in curves]
    if shape == 'cube':
        size = max(abs(v) for p in rows[0] for v in p)
        unit = max(abs(v) for p in rt_constants.CUBE_CTRL_PTS for v in p)
        return len(rows[0]) != len(rt_constants.CUBE_CTRL_PTS) or any(
            abs(a / size - b / unit) > 1e-3
            for p, q in zip(rows[0], rt_constants.CUBE_CTRL_PTS) for a, b in zip(p, q))

    # The points of a new circle are all at one distance from its center, an
    # eighth of a turn apart. The up-vector shapes are moved along Y
    flats = []
    for points in rows:
        points = points[:8]
        center = [sum(p[i] for p in points) / len(points) for i in range(3)]
        if len(points) != 8 or abs(center[0]) > 1e-3 or abs(center[2]) > 1e-3 \
                or (look != 'upvec' and abs(center[1]) > 1e-3):
            return True
        points = [[p[i] - center[i] for i in range(3)] for p in points]
        radius = max(abs(v) for p in points for v in p)
        corner = 0.5 ** 0.5
        flat = [i for i in range(3) if all(abs(p[i]) < 1e-3 * radius for p in points)]
        spots = {tuple(round(v / radius, 2) for v in p) for p in points}
        wanted = {round(v, 2) for v in (0, 1, -1, corner, -corner)}
        if len(flat) != 1 or len(spots) != 8 or any(
                v not in wanted for p in spots for v in p):
            return True
        flats.append('xyz'[flat[0]])
    return sorted(flats) != (['x', 'y', 'z'] if shape == 'sphere' else [normal])


def _look(rigname, ctrl, kind):
    '''The entry of LOOKS for a control.'''
    mid_rot = rt_naming.fstr(rigname, rt_constants.SPLINE_MID_ROT, rt_constants.TYPE_IK)
    return 'mid_rot' if ctrl == mid_rot else kind


def _has_keys(plug):
    return bool(_layers(plug) or _key_curves(plug)
                or any(cmds.nodeType(s).startswith('animBlend') for s in
                       cmds.listConnections(plug, s=True, d=False) or []))


def _animation_on(ctrl):
    '''What Keep Keys covers on a control: a list of 'keys', 'pose', 'dials'.'''
    out = []
    dials = _dials(ctrl)
    for attr in CHANNELS + ['visibility', OPM] + dials:
        plug = f'{ctrl}.{attr}'
        if _has_keys(plug):
            out.append('keys')
        elif attr != 'visibility' and not cmds.connectionInfo(plug, id=True) \
                and _differs(cmds.getAttr(plug), _default(ctrl, attr)):
            out.append('dials' if attr in dials else 'pose')
    return list(dict.fromkeys(out))


def _work_on(rigname, ctrl, controls):
    '''Everything of a person's that is deleted with a control.'''
    kind = controls[ctrl][1]
    out = _animation_on(ctrl)
    added = {rt_maya.leaf(c) for c in _added_constraints(ctrl, controls)}
    if added or _extended_constraints(ctrl, controls):
        out.append('constraints')
    prefixes = rt_cleanup._part_prefixes([rigname]) + (f'{rigname}_',)
    if any(rt_maya.leaf(c) not in added
           and not rt_maya.leaf(c).startswith(prefixes) for c in
           cmds.listConnections(ctrl, s=False, d=True, type='constraint') or []):
        out.append('constraints that follow it')
    if _shape_edited(ctrl, _look(rigname, ctrl, kind)):
        out.append('edited shape')
    return out


def losses(fk, ik, parts=None):
    '''
    The hand-made work that a build with the current settings would delete.
    Nothing in the scene is changed.

    Skin weights aren't covered. Maya doesn't tell painted weights from
    those of a new bind.

    Arguments
        fk (bool): FK is built
        ik (bool): IK is built
        parts (list): Rig parts of the build; None for the included ones

    Return
        dict: {reason: [what is deleted, ...]}, empty when nothing is
    '''
    dials_off = 'Dials of options that are turned off'
    parts = rt_cache.active_parts() if parts is None else parts
    rt_cleanup.detect_joints_bn()
    out = {}

    def lose(reason, item):
        out.setdefault(reason, []).append(item)

    cog = rt_naming.fstr('', rt_constants.COG_CTRL)
    root = rt_naming.fstr('', rt_constants.ROOT_CTRL)
    dials = {attr for attr, _ in rt_ctrlall.routed_attr_specs(fk, ik)}
    routed = {name[len(rt_constants.ALL_PREFIX):]
              for name in rt_ctrlall.all_dial_names()}
    for rigname in parts:
        controls = rt_control.built_controls(rigname)
        wanted = rt_control.wanted_controls(rigname, fk, ik)
        for ctrl, (_group, kind) in controls.items():
            if ctrl not in wanted:
                work = _work_on(rigname, ctrl, controls)
                if work:
                    lose('Controls that the new layout does not have',
                         f"{ctrl} ({', '.join(work)})")
                continue
            if not keeps('KEEP_KEYS'):
                work = _animation_on(ctrl)
                if work:
                    lose('Keep Keys is off', f"{ctrl} ({', '.join(work)})")
            else:
                for attr in _dials(ctrl):
                    plug = f'{ctrl}.{attr}'
                    if attr in routed - dials and (
                            _has_keys(plug) or
                            _differs(cmds.getAttr(plug), _default(ctrl, attr))):
                        lose(dials_off, plug)
            if not keeps('KEEP_CONSTRAINTS'):
                for constraint in _added_constraints(ctrl, controls):
                    lose('Keep Constraints is off', rt_maya.leaf(constraint))
                for constraint, targets in _extended_constraints(ctrl, controls):
                    for target in targets:
                        lose('Keep Constraints is off', f'{rt_maya.leaf(target)} '
                             f'as a target of {rt_maya.leaf(constraint)}')
            if not rt_control.keeps_shapes(kind) and _shape_edited(ctrl, _look(rigname, ctrl, kind)):
                lose('Keep Shapes is off', ctrl)
        mode = rt_ctrlall.ikfk_driver(rigname)
        if controls and not keeps('KEEP_KEYS') and cmds.objExists(mode) \
                and not cmds.getAttr(mode, lock=True) and _has_keys(mode):
            lose('Keep Keys is off', f'{mode} (keys)')
    if cmds.objExists(cog) and not rt_cache.standing_parts():
        # The ALL TAILS dials. While a tail that isn't built reads them,
        # they stay
        wanted = {rt_ctrlall.all_attr(attr) for attr in dials} \
            if rt_ctrlall.active() else set()
        gone = rt_ctrlall.all_dial_names() - wanted
        for attr in cmds.listAttr(cog, ud=True) or []:
            plug = f'{cog}.{attr}'
            if attr in gone and (
                    _has_keys(plug)
                    or _differs(cmds.getAttr(plug), _default(cog, attr))):
                lose(dials_off, plug)
    for ctrl, kind in ((root, 'root'), (cog, 'cog')):
        if cmds.objExists(ctrl) and not rt_control.keeps_shapes(kind) \
                and _shape_edited(ctrl, kind):
            lose('Keep Shapes is off', ctrl)
    return out


# SETTING ASIDE ========================================================

class Kept:
    '''
    What one build has set aside. keeping makes one for every build.

    set_aside takes it off the controls and put_back returns it.
    '''

    def __init__(self):
        self._channels = []
        self._constraints = []
        self._targets = []
        self._stand_ins = {}
        self._gone = []

    # TAKE -------------------------------------------------------------

    def set_aside(self, fk, ik, parts=None):
        '''
        Take everything off the controls that the build would measure or
        overwrite, and leave the controls at rest.

        Call it once the BN chains are known (detect_joints_bn) and before
        the skeleton is restored. Parts without controls are skipped.

        Arguments
            fk (bool): FK is being built
            ik (bool): IK is being built
            parts (list): Rig parts that are built; None for the included
                ones
        '''
        parts = rt_cache.active_parts() if parts is None else parts
        cog = rt_naming.fstr('', rt_constants.COG_CTRL)
        controls = {p: rt_control.built_controls(p) for p in parts}
        controls = {p: found for p, found in controls.items() if found}
        if not controls:
            return
        if cmds.objExists(cog):
            # It moves the keys of the old ALL IKFK switch to the switches
            # of the tails, so it has to come before those are set aside
            rt_ctrlall.retire_all_ikfk(cog, set(parts))

        # First, while the pose is still on: what comes out from under a
        # control keeps the place it has now
        wanted = {p: rt_control.wanted_controls(p, fk, ik) for p in controls}
        for rigname in controls:
            rt_cleanup.free_children(rigname, wanted[rigname])

        self._hold_frame()
        if cmds.objExists(cog):
            self._hold_cog(cog, controls)
        for rigname, found in controls.items():
            for ctrl in found:
                if ctrl in wanted[rigname]:
                    self._hold_control(rigname, ctrl, found)
                else:
                    self._note_gone(rigname, ctrl, found)

    def _hold_frame(self):
        '''
        Where the whole rig was moved to: the top group, and the
        offsetParentMatrix of the root and cog. The build places its parts
        in world space as though the rig were where it was first built, so
        it runs with these at rest, and the rig moves back with them at the
        end. The rest pose is read in the same frame
        (rig_tail_restpose.body_frame).
        '''
        top = rt_naming.fstr('', rt_constants.ROOT_GRP)
        if cmds.objExists(top) and cmds.nodeType(top) == 'transform':
            self._hold(top, COMPOUNDS + tuple(CHANNELS) + (OPM,))
        for template in (rt_constants.ROOT_CTRL, rt_constants.COG_CTRL):
            node = rt_naming.fstr('', template)
            if cmds.objExists(node):
                self._hold(node, (OPM,))

    def _hold_cog(self, cog, controls):
        '''The pose of the root and cog, and the cog's attributes.'''
        root = rt_naming.fstr('', rt_constants.ROOT_CTRL)
        if _body_is_posed(root, cog, controls):
            for node in (root, cog):
                self._hold(node, COMPOUNDS + tuple(CHANNELS))
        held = set(cmds.listAttr(cog, ud=True) or [])
        flags = [rt_naming.fstr(p, rt_constants.OVERRIDE) for p in controls]
        self._hold(cog, [a for a in list(rt_ctrlall.all_dial_names()) + flags
                         if a in held])
        for rigname in controls:
            plug = rt_ctrlall.ikfk_driver(rigname)
            if plug.split('.', 1)[1] not in held:
                continue
            if not keeps('KEEP_KEYS') and not cmds.getAttr(plug, lock=True):
                _delete_keys(plug)
            # The build leaves a mode that it can't set alone, and says so
            if not rt_meta.blocked_by(plug):
                self._hold(cog, [plug.split('.', 1)[1]], keep=keeps('KEEP_KEYS'))

    def _hold_control(self, rigname, ctrl, controls):
        '''One control and its group.'''
        group = controls[ctrl][0]
        added = _added_constraints(ctrl, controls)
        # Read before a constraint is deleted, since the channel keeps the
        # value that the constraint gave it
        attrs = COMPOUNDS + tuple(CHANNELS) + (OPM,) + tuple(_dials(ctrl))
        values = {a: cmds.getAttr(f'{ctrl}.{a}') for a in attrs if a not in COMPOUNDS}
        if added and not keeps('KEEP_CONSTRAINTS'):
            cmds.delete(added)
            added = []
        extended = _extended_constraints(ctrl, controls)

        if cmds.objExists(group):
            self._hold(group, _added_sources(rigname, group, added),
                       keep=keeps('KEEP_KEYS'), pose=False)
        self._hold(ctrl, attrs, keep=keeps('KEEP_KEYS'), values=values)
        self._hold_visibility(ctrl)
        for constraint in added:
            self._hold_constraint(constraint)
        # Taken off, so that the build knows the constraint for its own. Once
        # a person's constraints are moved, the group has no other
        # parentConstraint for the edit to find
        for constraint, targets in extended:
            for target in targets:
                self._hold_target(constraint, target, keeps('KEEP_CONSTRAINTS'))

    def _hold_visibility(self, ctrl):
        '''
        The visibility of a control. The build shows the control, and leaves
        a visibility alone that is locked or driven. It doesn't delete keys,
        so with Keep Keys on only a value has to be written down.
        '''
        plug = f'{ctrl}.visibility'
        if rt_meta.blocked_by(plug):
            return
        if not keeps('KEEP_KEYS'):
            _delete_keys(plug)
        elif not _has_keys(plug):
            self._channels.append(dict(
                uuid=cmds.ls(ctrl, uuid=True)[0], attr='visibility', name=plug,
                value=cmds.getAttr(plug), default=True, labels=None, slot=None,
                lock=False))

    def _hold(self, node, attrs, keep=True, values=None, pose=True):
        '''
        Move what drives some attributes of a node to its stand-in, write
        down their values and set them to their defaults.

        Arguments
            node (str): The control, its group, the root or the cog
            attrs (list): Attribute names. A compound is only looked at for
                a connection of its own
            keep (bool): Keep keys and values. If not, the keys are deleted
                and only other connections are kept
            values (dict): {attribute: value}, when read already
            pose (bool): False to leave the values alone: a group is placed
                by the build
        '''
        uuid = cmds.ls(node, uuid=True)[0]
        made = []
        # Compounds with a connection of their own. Their axes follow it
        driven = set()
        for attr in attrs:
            plug = f'{node}.{attr}'
            compound = attr in COMPOUNDS
            if attr in CHANNELS and attr.rstrip('XYZ') in driven:
                continue
            value = None if compound else (values or {}).get(attr, cmds.getAttr(plug))
            if not keep:
                if not compound:
                    _delete_keys(plug)
                value = None
            source, slot = _source(plug), None
            lock = not compound and cmds.getAttr(plug, lock=True)
            if source:
                if compound:
                    driven.add(attr)
                slot = self._slot(node, attr)
                if lock:
                    cmds.setAttr(plug, lock=False)
                cmds.disconnectAttr(source, plug)
                cmds.connectAttr(source, slot)
            elif compound:
                continue
            made.append(dict(
                uuid=uuid, attr=attr, name=f'{rt_maya.leaf(node)}.{attr}',
                value=value if pose else None, slot=slot, lock=lock,
                default=None if compound else _default(node, attr),
                labels=None if compound else _labels(node, attr)))
            # One at a time, so that put_back has it if the next one fails
            self._channels.append(made[-1])
        # Once nothing drives the compounds any more. The axes of a driven
        # compound come back with its connection, so only their defaults are
        # written
        if not pose:
            return
        for channel in made:
            if channel['attr'] not in COMPOUNDS:
                _write(f"{node}.{channel['attr']}", channel['default'])
        for attr in CHANNELS:
            if attr.rstrip('XYZ') in driven:
                _write(f'{node}.{attr}', _default(node, attr))

    def _slot(self, node, attr):
        '''The plug on a node's stand-in that takes an attribute's connection.'''
        stand_in = self._stand_in(node)
        if not cmds.attributeQuery(attr, n=stand_in, ex=True):
            kwargs = dict(at=cmds.attributeQuery(attr, n=node, attributeType=True))
            labels = _labels(node, attr)
            if labels:
                kwargs['en'] = ':'.join(labels)
            cmds.addAttr(stand_in, ln=attr, **kwargs)
        return f'{stand_in}.{attr}'

    def _stand_in(self, node):
        '''The stand-in of a node, made when it is first needed.'''
        uuid = cmds.ls(node, uuid=True)[0]
        if uuid not in self._stand_ins:
            if not cmds.objExists(HOLDER):
                cmds.createNode('transform', n=HOLDER, ss=True)
            self._stand_ins[uuid] = cmds.createNode(
                'transform', n=f'{HOLDER}_{len(self._stand_ins):03d}',
                p=HOLDER, ss=True)
        return self._stand_ins[uuid]

    def _hold_constraint(self, constraint):
        '''A person's constraint. Its connections were moved by _hold.'''
        node = cmds.listRelatives(constraint, p=True, f=True)[0]
        self._constraints.append(dict(
            uuid=cmds.ls(constraint, uuid=True)[0],
            parent=cmds.ls(node, uuid=True)[0], name=rt_maya.leaf(constraint)))
        moved = cmds.parent(constraint, self._stand_in(node), r=True)[0]
        cmds.rename(moved, f'{HOLDER}_constraint_{len(self._constraints):03d}')

    def _hold_target(self, constraint, target, keep):
        '''
        A target that a person added to a constraint of the build. It is
        taken off the constraint, and with keep, its offset and weight are
        written down and what drives the weight moves to a stand-in.
        '''
        group = cmds.listRelatives(constraint, p=True, f=True)[0]
        slot = None
        if keep:
            plug, weight = _target_plugs(constraint, target)
            if not keeps('KEEP_KEYS'):
                _delete_keys(weight)
            source = _source(weight)
            if source:
                slot = self._slot(constraint, weight.rsplit('.', 1)[1])
                cmds.disconnectAttr(source, weight)
                cmds.connectAttr(source, slot)
            self._targets.append(dict(
                group=cmds.ls(group, uuid=True)[0],
                target=cmds.ls(target, uuid=True)[0],
                name=f'{rt_maya.leaf(target)} as a target of {rt_maya.leaf(constraint)}',
                translate=cmds.getAttr(f'{plug}.targetOffsetTranslate')[0],
                rotate=cmds.getAttr(f'{plug}.targetOffsetRotate')[0],
                weight=cmds.getAttr(weight), slot=slot))
        else:
            _delete_keys(_target_plugs(constraint, target)[1])
        cmds.parentConstraint(target, group, e=True, remove=True)

    def _note_gone(self, rigname, ctrl, controls):
        '''A control that the new layout doesn't have. Its curves would stay
        behind when it is deleted.'''
        work = _work_on(rigname, ctrl, controls)
        if work:
            self._gone.append(f"{ctrl} ({', '.join(work)})")
        for attr in CHANNELS + ['visibility'] + _dials(ctrl):
            _delete_keys(f'{ctrl}.{attr}')

    # GIVE BACK --------------------------------------------------------

    def put_back(self):
        '''
        Put everything back that set_aside took, and delete the stand-ins.
        Logs one warning with the controls and the dials that are gone.

        Something that can't go back is logged, and the rest still goes
        back. Undo returns the scene to how it was before the build.
        '''
        for channel in self._channels:
            self._try(self._put_back_channel, channel, channel['name'])
        # Before a person's own constraints come back to the groups
        for target in self._targets:
            self._try(self._put_back_target, target, target['name'])
        for constraint in self._constraints:
            self._try(self._put_back_constraint, constraint, constraint['name'])
        if cmds.objExists(HOLDER):
            # Disconnected first, so the delete takes nothing along
            rt_maya.disconnect_nodes(list(self._stand_ins.values()))
            cmds.delete(HOLDER)
        if self._gone:
            logger.warning('Not in the new layout, so what was on it is gone: '
                           + '; '.join(self._gone))
        self.__init__()

    @staticmethod
    def _try(put, held, name):
        '''Put one thing back, and log it if that fails.'''
        try:
            put(held)
        except Exception as error:
            logger.warning(f"Couldn't put back {name}: {error}")

    def _put_back_channel(self, channel):
        '''One attribute: its value, then its keys or connection.'''
        source = _source(channel['slot']) if channel['slot'] else None
        node = (cmds.ls(channel['uuid']) or [None])[0]
        attr, value = channel['attr'], channel['value']
        if node is None or not cmds.objExists(f'{node}.{attr}'):
            # The dial of an option that is off now
            if source or (value is not None and _differs(value, channel['default'])):
                self._gone.append(channel['name'])
            if source and _is_curve(source.split('.', 1)[0]):
                cmds.delete(source.split('.', 1)[0])
            return

        plug = f'{node}.{attr}'
        old, new = channel['labels'], None if attr in COMPOUNDS else _labels(node, attr)
        if value is not None and _differs(value, channel['default']):
            _write(plug, _by_label(value, old, new) if old and new else value)
        if source:
            if old and new and old != new:
                self._relabel_keys(source, old, new)
            for driven in _related(node, attr):
                for src in cmds.listConnections(driven, s=True, d=False, p=True) or []:
                    cmds.disconnectAttr(src, driven)
            lock = cmds.getAttr(plug, lock=True)
            if lock:
                cmds.setAttr(plug, lock=False)
            cmds.connectAttr(source, plug, f=True)
            if lock:
                cmds.setAttr(plug, lock=True)
        if channel['lock']:
            cmds.setAttr(plug, lock=True)

    @staticmethod
    def _relabel_keys(source, old, new):
        '''Give the keys of an enum the numbers its labels have now.'''
        curve = source.split('.', 1)[0]
        if not _is_curve(curve):
            return
        for i, value in enumerate(cmds.keyframe(curve, q=True, valueChange=True) or []):
            cmds.keyframe(curve, e=True, index=(i, i),
                          valueChange=_by_label(value, old, new))

    def _put_back_target(self, held):
        '''An added target, on the constraint that the build made now.'''
        group = cmds.ls(held['group'], long=True)
        target = cmds.ls(held['target'], long=True)
        source = _source(held['slot']) if held['slot'] else None
        if not group or not target or not cmds.listRelatives(
                group[0], type='parentConstraint'):
            self._gone.append(held['name'])
            if source and _is_curve(source.split('.', 1)[0]):
                cmds.delete(source.split('.', 1)[0])
            return
        constraint = cmds.parentConstraint(target[0], group[0], weight=held['weight'])[0]
        plug, weight = _target_plugs(constraint, target[0])
        cmds.setAttr(f'{plug}.targetOffsetTranslate', *held['translate'])
        cmds.setAttr(f'{plug}.targetOffsetRotate', *held['rotate'])
        if source:
            cmds.connectAttr(source, weight, f=True)

    def _put_back_constraint(self, held):
        '''A constraint, under its own name. One that the build made on the
        same group and that drives nothing now is deleted first.'''
        constraint = cmds.ls(held['uuid'])
        parent = cmds.ls(held['parent'], long=True)
        if not constraint or not parent:
            return
        for other in _own_constraints(parent[0]):
            path = cmds.ls(other, long=True)[0]
            if cmds.ls(other, uuid=True)[0] in [c['uuid'] for c in self._constraints]:
                continue
            driven = [n for n in cmds.listConnections(other, s=False, d=True) or []
                      if cmds.ls(n, long=True)[0] != path]
            if not driven:
                curves = [c for c in cmds.listConnections(other, s=True, d=False) or []
                          if _is_curve(c)]
                cmds.delete(other)
                rt_maya.remove_nodes(curves)
        moved = cmds.parent(constraint[0], parent[0], r=True)[0]
        cmds.rename(moved, held['name'])


def _related(node, attr):
    '''An attribute with its compound and its axes. A connection to one of
    them blocks the others.'''
    names = [attr]
    names += cmds.attributeQuery(attr, n=node, listParent=True) or []
    if attr in COMPOUNDS:
        names += [a for a in CHANNELS if a.startswith(attr)]
    return [f'{node}.{name}' for name in names]


def _by_label(value, old, new):
    '''The number an enum value has in a new list of labels. 0, the default,
    for a label that isn't in it.'''
    index = int(round(value))
    label = old[index] if 0 <= index < len(old) else None
    return new.index(label) if label in new else 0


def _write(plug, value):
    '''Set a plug that nothing drives, locked or not.'''
    if not _differs(cmds.getAttr(plug), value):
        return
    lock = cmds.getAttr(plug, lock=True)
    if lock:
        cmds.setAttr(plug, lock=False)
    if isinstance(value, (list, tuple)):
        cmds.setAttr(plug, value, type='matrix')
    else:
        cmds.setAttr(plug, value)
    if lock:
        cmds.setAttr(plug, lock=True)


# THE POSE OF THE BODY =================================================

def _body_is_posed(root, cog, parts):
    '''
    Whether the root or cog is away from where it was when the tails were
    built, and at zero would be there again.

    A base control group is placed on the first BN joint, under the cog. A
    build with the cog posed would place it there from the wrong side, and
    the tail would come loose when the cog goes back. Each base group is
    compared with the rest pose of its joint, which moves with the top
    group and the offsetParentMatrix of the root and cog
    (rig_tail_restpose.body_frame). When zero isn't the answer either, as
    when the joints were moved since the build, False is returned and the
    build takes the cog as it is.

    Arguments
        root (str): Root control
        cog (str): Cog control
        parts (iterable): Built rig parts

    Return
        bool: True to set the pose of both aside
    '''
    if not cmds.objExists(root) or root not in (cmds.listRelatives(cog, p=True) or []):
        return False

    def matrix(plug):
        return om.MMatrix(cmds.getAttr(plug))

    at_zero = matrix(f'{cog}.{OPM}') * matrix(f'{root}.parentMatrix[0]')
    now = matrix(f'{cog}.worldMatrix[0]')
    moved = False
    for rigname in parts:
        joints = rt_constants.JOINTS_BN.get(rigname) or []
        base = rt_naming.fstr(rigname, rt_constants.BASECTRL)
        group = rt_naming.fstr(rigname, rt_constants.BASECTRL_GRP)
        stored = rt_rest.rest_matrix(joints[0], now=at_zero) if joints else None
        if not stored or not cmds.objExists(group):
            continue
        aim = rt_math.get_local_orientation(joints)
        if aim not in rt_constants.ROT_AXIS_DICT:
            continue
        # The group's place under the cog, whichever space it is in
        placed = f'{base}_space_rest_multMatrix.matrixIn[0]'
        local = om.MMatrix(cmds.xform(group, q=True, os=True, matrix=True)) \
            * matrix(placed if cmds.objExists(placed) else f'{group}.{OPM}')
        rest = rt_rest.base_turn(aim) * om.MMatrix(rt_cleanup._rigid(stored))
        if (local * now).isEquivalent(rest, 1e-3):
            continue
        if not (local * at_zero).isEquivalent(rest, 1e-3):
            return False
        moved = True
    return moved
