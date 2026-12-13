'''
# rig_tail_pose.py
author: Daisy Jane @gnitemouse

Everyday pose work on a built tail: select its controls, reset them,
mirror them onto the other side, key them.

Runs on the animator's side, like rig_tail_matchpose: every control comes
from the rig manifest (rig_tail_meta), so it works on a referenced rig
under any namespace and never reads rig_tail_constants. Each call that
writes is one undo step.

WHAT A TARGET NAMES

    Every function takes a target: None for the selection, a RigPart, a
    node name, or a list of them.
        A control of a tail (as the manifest records it) names itself.
        A RigPart, or any other node of a tail (a joint, the manifest),
            names every control of that tail.
        The cog names nothing: every tail of a character shares it, and
            none of them lists it among its controls.
    The mode argument widens a target to whole tails and picks from them:
        None      what the target names, as above
        'all'     every control of each tail named, base control first
        'base'    each tail's base control
        'active'  the controls of the mode each tail is in now
        a mode    as RigPart.mode_index takes it: index, name or kind
    A mode's controls are RigPart.mode_controls: the IK-family modes list
    the up-vector pair with them, FK the base one that turns its root, and
    none lists the base control.

WHICH CHANNELS

    Every keyable channel a control shows, except visibility and proxy
    attributes. The proxies are the cog's mode switch and the base
    control's dials seen from the other controls; writing through one
    would write its master, which the base control's own channels (or the
    switch) already cover. A locked channel, or one driven by anything but
    an animCurve, is left alone and reported in a warning.

DIALS A TAIL INHERITS

    Under the Main Controller a tail whose Inherit flag reads Cog takes its
    stretch, twist and animation dials from the cog's ALL TAILS section,
    and the copies on its own base control drive nothing. Every tail on
    Cog shares those values, so writing them would change all of them.
    Instead:
        reset, mirror, flip   a write that would change a dial the tail
                              inherits switches the tail to Base first
                              (RigPart.set_inherit), which copies the ALL
                              TAILS values and keys onto its own dials so
                              nothing else moves; then the write lands on
                              the tail alone. A write that leaves the dial
                              where it is switches nothing.
        mirror, flip          read an inheriting source tail's dials from
                              ALL TAILS: the values it shows.
        key                   leaves out the base control's copies of the
                              dials a tail inherits, which nothing reads.
                              The shared values are the cog's to key.
    A tail whose flag is keyed or locked is not switched; its dials are
    left alone, with a warning.

KEYS

    key=None (default) keys only the channels written that already carry
    animation, so a reset or a mirror on an animated frame survives a time
    change; key=True keys every channel written; key=False keys nothing.

HOW A POSE IS MIRRORED

    The L and R tails of a pair are built as mirror images, and at rest
    every control's world frame is its partner's reflected through the
    cog's YZ plane, with each local axis possibly turned round: under the
    default 'mirror' behavior the IK-family controls turn Y and the FK
    controls turn all three. Call the turned axes' signs s, and det the
    product of the three: a reflection carries a channel across as
        translate along axis k   times s[k]
        rotate about axis k      times s[k] * det
        scale, and every dial    as is
    Each Euler factor reflects on its own, so this holds in any rotate
    order, and channels go across value by value: a keyed 370 degrees
    stays 370, not 10.

    The signs are measured, not read from MIRROR_BEHAVIOR, which in an
    animator's session says nothing about the rig in front of them. They
    hold between REST frames, and a posed parent turns its child's frame,
    so mirror puts both tails at rest, measures, puts every channel back
    and only then writes the mirrored values, all inside the one undo step,
    with Auto Key off so the trip to rest leaves no keys. A pair whose
    frames are not mirror images by axis signs is refused.

    Dials go across unchanged because the build signs them on the way in:
    under MIRROR_BEHAVIOR 'mirror' or 'symmetric' the same value moves a
    pair as mirror images (rig_tail_mirror). Under 'parallel' the same
    value moves both sides the same way, so there a dial copied across is
    not its mirror.

    The tail's mode goes across too when a whole tail is named, or a mode
    is; naming single controls copies just those. A partner whose switch
    also decides some third tail (the cog's ALL IKFK, on a rig built
    before v1.1 and not rebuilt since) is left in its mode, with a warning.

    A center tail has no partner and is skipped with a warning.

Usage:
    import rig_tail_pose as rt_pose
    rt_pose.select('C_tail_base_ctrl', mode='all')   # every control of the tail
    rt_pose.select(mode='active')                    # the selection's tails, live mode
    rt_pose.reset()                                  # the selected controls
    rt_pose.reset(rt_meta.find_rig('C_tail'))        # a whole tail
    rt_pose.mirror()                                 # selected side onto the other
    rt_pose.mirror(flip=True)                        # swap the two sides
    rt_pose.key(mode='fk')                           # key the selection's FK controls

Functions:
    controls: the controls a target names
    select: select them
    reset: put their channels back to their defaults
    mirror: pose their partners as their mirror image, or swap the two
    key: key their channels
'''

from contextlib import contextmanager

import maya.cmds as cmds
import maya.api.OpenMaya as om

import rig_tail_meta as rt_meta

TRANSLATE = ('translateX', 'translateY', 'translateZ')
ROTATE = ('rotateX', 'rotateY', 'rotateZ')
SCALE = ('scaleX', 'scaleY', 'scaleZ')

# The manifest lists a pair is matched across, index by index
CONTROL_LISTS = ('splineCtrls', 'ikCtrls', 'floatCtrls', 'upvecCtrls',
                 'varFkCtrls', 'indivFkCtrls')

# How far from +-1 an axis may lie from its partner's reflection and still
# count as its mirror: the build places both sides from mirrored joints,
# so they agree to float noise
MIRROR_TOLERANCE = 1e-3


# TARGETS ==============================================================

def controls(target=None, mode=None):
    '''
    The controls a target names, in tail order, each once.

    Arguments
        target: None for the selection; a RigPart, a node, or a list of
            them (see the module notes)
        mode: None, 'all', 'base', 'active', or a mode as
            RigPart.mode_index takes

    Return
        list: control names
    '''
    out = []
    for _rig, picked, _whole in _targets(target, mode):
        out.extend(c for c in picked if c not in out)
    return out


def _targets(target, mode):
    '''
    [(RigPart, controls, whole)] per tail a target names: the controls
    picked from it, and whether the target named the tail rather than
    some of its controls.
    '''
    out = []
    for rig, named in _resolve(target):
        whole = mode is not None or named is None
        if mode is None and named is not None:
            picked = named
        elif mode is None or mode == 'all':
            picked = rig.controls()
        elif mode == 'base':
            picked = [rig.basectrl] if rig.basectrl else []
        elif mode == 'active':
            picked = rig.mode_controls(rig.mode() or 0)
        else:
            picked = rig.mode_controls(mode)
        out.append((rig, picked, whole))
    return out


def _resolve(target):
    '''
    [(RigPart, controls or None)] for a target: the controls it names in a
    tail, or None where it names the whole tail. Tails in the order first
    named. Nodes of no tail are dropped, and so is the cog, which every
    tail of a character shares.
    '''
    if target is None:
        items = cmds.ls(sl=True) or []
    elif isinstance(target, (str, rt_meta.RigPart)):
        items = [target]
    else:
        items = list(target)
    found = {}
    for item in items:
        if isinstance(item, rt_meta.RigPart):
            rig, ctrl = item, None
        else:
            rig = rt_meta.rig_from_node(item)
            if rig is None or _same(item, rig.cog):
                continue
            ctrl = next((c for c in rig.controls() if _same(item, c)), None)
        named = found.setdefault(rig, [])
        if named is None:
            continue
        if ctrl is None:
            found[rig] = None
        elif ctrl not in named:
            named.append(ctrl)
    return [(rig, None if named is None else
             [c for c in rig.controls() if c in named])
            for rig, named in found.items()]


def _same(a, b):
    '''Whether two names are one node, however each is spelled.'''
    return bool(a and b) and cmds.ls(a, uuid=True) == cmds.ls(b, uuid=True)


# SELECT ===============================================================

def select(target=None, mode='all', add=False):
    '''
    Select the controls a target names. The selection is left as it is,
    with a warning, when the target names none.

    Arguments
        target: as controls(); None for the current selection
        mode: as controls(); 'all' by default, so a selected control
            selects its whole tail
        add (bool): Add to the selection instead of replacing it

    Return
        list: the controls selected
    '''
    ctrls = controls(target, mode)
    if not ctrls:
        cmds.warning('rigTail pose: nothing to select; name or select a '
                     'node of a rig tail')
        return []
    cmds.select(ctrls, add=add, replace=not add)
    return ctrls


# RESET ================================================================

def reset(target=None, mode=None, key=None):
    '''
    Put every channel of the controls a target names back to its default:
    transforms to identity, dials to the value they were made with.

    Arguments
        target: as controls(); None for the selected controls
        mode: as controls()
        key (bool or None): see KEYS in the module notes

    Return
        dict: {plug: value} for every channel written
    '''
    ctrls = controls(target, mode)
    written, skipped = {}, []
    with _undo_chunk('rigTail reset'):
        plan = {plug: _default(plug) for ctrl in ctrls for plug in _channels(ctrl)}
        _free_dials(plan)
        for plug, value in plan.items():
            _set(plug, value, written, skipped)
        _key(written, key)
    _warn_skipped(skipped)
    return written


def _default(plug):
    node, attr = plug.split('.', 1)
    if attr in SCALE:
        return 1.0
    if attr in TRANSLATE + ROTATE:
        return 0.0
    return cmds.attributeQuery(attr, n=node, listDefault=True)[0]


# MIRROR ===============================================================

def mirror(target=None, mode=None, flip=False, key=None):
    '''
    Pose the partner of each control a target names as its mirror image,
    or with flip, swap the two sides' poses.

    Arguments
        target: as controls(); None for the selected controls
        mode: as controls()
        flip (bool): Swap the poses of the controls named and their
            partners, both read before either is written
        key (bool or None): see KEYS in the module notes

    Return
        dict: {plug: value} for every channel written

    Raises
        ValueError: without flip, a control and its partner both named,
            which leaves no side to copy from; or a pair whose frames are
            not mirror images
    '''
    named = _targets(target, mode)
    ctrls = []
    for _rig, picked, _whole in named:
        ctrls.extend(c for c in picked if c not in ctrls)
    pairs, tails, lone = _mirror_pairs(ctrls)
    if lone:
        cmds.warning('rigTail mirror: no partner tail for '
                     + ', '.join(sorted(lone)))
    if not pairs:
        return {}
    if not flip:
        sources = {a for a, _ in pairs}
        both = sorted(b for _, b in pairs if b in sources)
        if both:
            raise ValueError(f'rigTail mirror: {both[0]} and its partner are '
                             f'both named; name one side, or flip')
    moves = list(pairs) + ([(b, a) for a, b in pairs] if flip else [])

    # The mode goes across only for a tail named whole, or by a mode
    whole = {rig for rig, _picked, w in named if w}
    switched = [(rig, partner) for rig, partner in tails
                if rig in whole or (flip and partner in whole)]

    written, skipped = {}, []
    with _undo_chunk('rigTail mirror'), _autokey_off():
        values = {src: _read(src) for src, _ in moves}
        _read_inherited(values)
        modes = {r: r.mode() for pair in switched for r in pair}
        signs = _measure_signs(pairs, tails)
        plan = {}
        for src, dst in moves:
            s = signs[(src, dst)] if (src, dst) in signs else signs[(dst, src)]
            det = s[0] * s[1] * s[2]
            channels = set(_channels(dst))
            for attr, value in values[src].items():
                if attr in TRANSLATE:
                    value *= s[TRANSLATE.index(attr)]
                elif attr in ROTATE:
                    value *= s[ROTATE.index(attr)] * det
                plug = f'{dst}.{attr}'
                if plug in channels:
                    plan[plug] = value
        _free_dials(plan)
        for plug, value in plan.items():
            _set(plug, value, written, skipped)
        for rig, partner in switched:
            _mirror_mode(partner, modes[rig], [rig], written, skipped)
            if flip:
                _mirror_mode(rig, modes[partner], [partner], written, skipped)
        _key(written, key)
    _warn_skipped(skipped)
    return written


def _mirror_pairs(ctrls):
    '''
    The (control, partner control) pairs for a list of controls, the
    (tail, partner tail) pairs they span, and the tails with no partner.
    '''
    pairs, tails, lone = [], [], set()
    for ctrl in ctrls:
        rig = rt_meta.rig_from_node(ctrl)
        partner = rig.mirror_partner
        if partner is None:
            lone.add(rig.rigname)
            continue
        other = _partner_control(rig, partner, ctrl)
        if other is None:
            continue
        pairs.append((ctrl, other))
        if (rig, partner) not in tails:
            tails.append((rig, partner))
    # A flip of both tails names the pair twice, once from each side
    tails = [t for i, t in enumerate(tails)
             if (t[1], t[0]) not in tails[:i]]
    return pairs, tails, lone


def _partner_control(rig, partner, ctrl):
    '''The control at the same place in the partner tail, or None.'''
    if ctrl == rig.basectrl:
        return partner.basectrl
    for attr in CONTROL_LISTS:
        mine = rig.nodes(attr)
        if ctrl in mine:
            theirs = partner.nodes(attr)
            i = mine.index(ctrl)
            return theirs[i] if i < len(theirs) else None
    return None


def _read(ctrl):
    '''{attr: value} for the channels a control shows.'''
    return {plug.split('.', 1)[1]: cmds.getAttr(plug) for plug in _channels(ctrl)}


def _measure_signs(pairs, tails):
    '''
    {(control, partner): (sx, sy, sz)}: how each local axis of the partner
    lies against the control's reflected through the cog's YZ plane, at
    rest. Both tails of every pair are put at rest to measure, then every
    channel is put back as it was.

    Raises
        ValueError: an axis that is not its partner's reflection, either
            way round, or a pair in different rotate orders
    '''
    rigs = []
    for rig, partner in tails:
        rigs.extend(r for r in (rig, partner) if r not in rigs)
    held = {}
    for rig in rigs:
        for ctrl in rig.controls():
            for plug in _channels(ctrl):
                if _writable(plug):
                    held[plug] = cmds.getAttr(plug)
    try:
        for plug in held:
            _setattr(plug, _default(plug))
        signs = {}
        for src, dst in pairs:
            if cmds.getAttr(f'{src}.rotateOrder') != cmds.getAttr(f'{dst}.rotateOrder'):
                raise ValueError(f'rigTail mirror: {src} and {dst} rotate in '
                                 f'different orders')
            space = _mirror_space(rt_meta.rig_from_node(src))
            a = _axes(src, space)
            b = _axes(dst, space)
            s = []
            for k in range(3):
                # The reflection through YZ negates every x component
                reflected = om.MVector(-a[k].x, a[k].y, a[k].z)
                cos = b[k] * reflected
                if abs(abs(cos) - 1.0) > MIRROR_TOLERANCE:
                    raise ValueError(
                        f'rigTail mirror: {dst} is not a mirror image of '
                        f'{src} (axis {"XYZ"[k]} lies at cos {cos:.3f})')
                s.append(1.0 if cos > 0 else -1.0)
            signs[(src, dst)] = tuple(s)
    finally:
        for plug, value in held.items():
            _setattr(plug, value)
    return signs


def _mirror_space(rig):
    '''The frame the reflection is taken in: the cog's, unscaled.'''
    if rig.cog is None:
        return om.MMatrix()
    tm = om.MTransformationMatrix(om.MMatrix(cmds.getAttr(f'{rig.cog}.worldMatrix[0]')))
    tm.setScale((1.0, 1.0, 1.0), om.MSpace.kWorld)
    tm.setShear((0.0, 0.0, 0.0), om.MSpace.kWorld)
    return tm.asMatrix()


def _axes(node, space):
    '''A node's three local axes in space, as unit vectors.'''
    m = om.MMatrix(cmds.getAttr(f'{node}.worldMatrix[0]')) * space.inverse()
    return [om.MVector(m.getElement(r, 0), m.getElement(r, 1),
                       m.getElement(r, 2)).normal() for r in range(3)]


def _mirror_mode(rig, mode, sources, written, skipped):
    '''
    Put a tail in a mode, unless the plug deciding it also decides a tail
    other than this one and the ones it mirrors from: the cog's ALL switch.
    '''
    if mode is None or rig.mode() == mode:
        return
    plug = rig.mode_plug()
    if plug is None:
        return
    others = [r.rigname for r in rt_meta.find_rigs(rig.namespace)
              if r.mode_plug() == plug and r != rig and r not in sources]
    if others:
        cmds.warning(f'rigTail mirror: {rig.rigname} follows {plug}, which '
                     f'{others[0]} follows too; left in {rig.modes[rig.mode()]}')
        return
    _set(plug, mode, written, skipped)


# KEY ==================================================================

def key(target=None, mode=None):
    '''
    Key every channel of the controls a target names, at the current
    frame, at the value it holds.

    Arguments
        target: as controls(); None for the selected controls
        mode: as controls()

    Return
        list: the plugs keyed
    '''
    plugs, skipped = [], []
    with _undo_chunk('rigTail key'):
        channels = [plug for ctrl in controls(target, mode) for plug in _channels(ctrl)]
        # Copies of dials the tail takes from the cog: nothing reads them
        unread = _inheriting(channels)
        for plug in channels:
            if plug in unread:
                continue
            if _writable(plug):
                node, attr = plug.split('.', 1)
                cmds.setKeyframe(node, attribute=attr)
                plugs.append(plug)
            else:
                skipped.append(plug)
    _warn_skipped(skipped)
    return plugs


# INHERITED DIALS ======================================================

def _inheriting(plugs):
    '''
    {plug: (RigPart, shared plug)} for those of plugs that are base control
    dials their tail takes from the cog's ALL TAILS right now.
    '''
    plugs = set(plugs)
    out, seen = {}, set()
    for plug in plugs:
        node = plug.split('.', 1)[0]
        if node in seen:
            continue
        seen.add(node)
        rig = rt_meta.rig_from_node(node)
        if rig is None or not _same(node, rig.basectrl) or not rig.inherits():
            continue
        for own, shared in rig.inherited_dials().items():
            if own in plugs:
                out[own] = (rig, shared)
    return out


def _read_inherited(values):
    '''Replace, in {control: {attr: value}}, the inherited dials by the values they show.'''
    plugs = [f'{ctrl}.{attr}' for ctrl, attrs in values.items() for attr in attrs]
    for own, (_rig, shared) in _inheriting(plugs).items():
        ctrl, attr = own.split('.', 1)
        values[ctrl][attr] = cmds.getAttr(shared)


def _free_dials(plan):
    '''
    Ready a {plug: value} write for the tails that inherit some of its
    dials: switch to Base each tail whose inherited dials it would change
    (see DIALS A TAIL INHERITS), and take out of plan the inherited dials
    left, which already show their value or whose tail could not be
    switched.

    Return
        list: the RigParts switched to Base
    '''
    dials = _inheriting(plan)
    changing = []
    for own, (rig, shared) in dials.items():
        if rig not in changing and abs(cmds.getAttr(shared) - plan[own]) > 1e-9:
            changing.append(rig)
    freed = []
    for rig in changing:
        try:
            rig.set_inherit(False)
            freed.append(rig)
        except ValueError as exc:
            cmds.warning(f'rigTail pose: {exc}')
    for own, (rig, _shared) in dials.items():
        if rig not in freed:
            del plan[own]
    if freed:
        om.MGlobal.displayInfo(
            f"rigTail pose: {', '.join(r.rigname for r in freed)} now use "
            f"their own dials (Inherit: Base)")
    return freed


# CHANNELS =============================================================

def _channels(ctrl):
    '''The plugs of a control an animator poses: see WHICH CHANNELS.'''
    user = set(cmds.listAttr(ctrl, userDefined=True) or [])
    out = []
    for attr in cmds.listAttr(ctrl, keyable=True) or []:
        if attr == 'visibility':
            continue
        plug = f'{ctrl}.{attr}'
        if attr in user and _is_proxy(plug):
            continue
        out.append(plug)
    return out


def _is_proxy(plug):
    try:
        return bool(cmds.addAttr(plug, q=True, usedAsProxy=True))
    except RuntimeError:
        return False


def _animated(plug):
    '''(driven, by an animCurve) for a plug's incoming connection.'''
    src = cmds.listConnections(plug, s=True, d=False, scn=True) or []
    return bool(src), bool(src) and cmds.nodeType(src[0]).startswith('animCurve')


def _writable(plug):
    if cmds.getAttr(plug, lock=True):
        return False
    driven, animated = _animated(plug)
    return animated or not driven


def _setattr(plug, value):
    if abs(cmds.getAttr(plug) - value) >= 1e-12:
        cmds.setAttr(plug, value)


def _set(plug, value, written, skipped):
    '''Write one channel, or report it when it is locked or driven.'''
    if not _writable(plug):
        skipped.append(plug)
        return
    _setattr(plug, value)
    written[plug] = value


def _key(written, key):
    '''Key the values written: all of them, or those already animated.'''
    if key is False:
        return
    for plug, value in written.items():
        if key or _animated(plug)[1]:
            node, attr = plug.split('.', 1)
            cmds.setKeyframe(node, attribute=attr, value=value)


def _warn_skipped(skipped):
    if skipped:
        cmds.warning('rigTail pose: left locked or driven channels alone: '
                     + ', '.join(sorted(set(skipped))[:8]))


@contextmanager
def _autokey_off():
    '''
    Auto Key off while mirror measures: with it on, putting the tails at
    rest and back keys every animated channel it passes through. Inside
    the undo chunk, since switching it is an undo step of its own.
    '''
    state = cmds.autoKeyframe(q=True, state=True)
    cmds.autoKeyframe(state=False)
    try:
        yield
    finally:
        cmds.autoKeyframe(state=state)


@contextmanager
def _undo_chunk(name):
    cmds.undoInfo(openChunk=True, chunkName=name)
    try:
        yield
    finally:
        cmds.undoInfo(closeChunk=True)
