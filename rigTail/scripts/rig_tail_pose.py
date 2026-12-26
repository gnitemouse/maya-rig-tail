'''
# rig_tail_pose.py
author: Daisy Jane @gnitemouse

Everyday pose work on a built tail: selects its controls, resets them,
mirrors them onto the other side and keys them.

This header is a guide to the module. It starts with the calls, says how the
controls and channels are chosen, and then how a mirror works. For the
buttons and the tables of targets and modes, see Posing in
rig_tail_documentation.md.

USING IT

    With controls selected:

        import rig_tail_pose as rt_pose
        rt_pose.reset()                     # the selected controls
        rt_pose.mirror()                    # the selected side onto the other
        rt_pose.mirror(flip=True)           # swap the two sides
        rt_pose.key()

    To work on a whole tail, pass the tail or a mode:

        import rig_tail_meta as rt_meta
        rt_pose.reset(rt_meta.find_rig('C_tail'))
        rt_pose.select(mode='active')       # the current mode's controls
        rt_pose.key(mode='fk')

    Each call that writes is one undo step. reset and mirror take a key
    argument: None keys only the channels that already have animation, True
    keys every channel written, and False keys nothing.

HOW THE CONTROLS ARE CHOSEN

    1. _resolve turns the target into tails and controls. The target is the
       selection when it is None. Otherwise it is a RigPart, a node, or a
       list of them. A control means itself. Any other node of a tail, such
       as a joint, means all the controls of that tail. The cog means
       nothing, because every tail shares it.
    2. With mode, _targets takes the whole tails instead and picks from
       them: 'all', 'base', 'active', or one mode. The IK modes include the
       up-vector controls. FK includes the up-vector base control where it
       turns FK's root joint. No mode includes the base control, which
       'base' picks on its own.

HOW THE CHANNELS ARE CHOSEN

    _channels returns every keyable channel of a control except visibility
    and proxies. A proxy shows a dial of the cog or the base control, and
    writing to it would change that dial. Locked channels, and channels
    driven by anything but keys, are left alone and listed in a warning
    (rt_meta.blocked_by).

    Tails on Inherit: Cog all use the ALL TAILS dials. A write to one tail
    must not change the others:

        reset, mirror   _free_dials switches a tail to Base first if the
                        write would change a dial it inherits. The ALL TAILS
                        values are copied to its own dials, so nothing else
                        moves. A tail that set_inherit refuses to switch
                        keeps its dials, with a warning. So does a dial
                        that is driven on the cog, since the copy would be
                        driven too.
        mirror          reads an inheriting tail's dials from ALL TAILS.
        key             leaves inherited dials out. They are the cog's.

HOW A MIRROR WORKS

    1. _mirror_pairs finds the partner of each control. Center tails have
       none and are skipped with a warning.
    2. _measure_signs puts both tails at rest and compares the axes of each
       pair of controls through the cog's YZ plane. Then it puts every
       channel back. Auto Key is off for this. A rotation that can't be
       set is taken out of the result instead (_rest_matrix).
    3. The values are written to the partner with those signs. If s is the
       sign of an axis and det is the product of the three signs:

           translate   times s
           rotate      times s x det
           scale       unchanged
           dials       unchanged

       Each rotate channel mirrors on its own. That works in any rotate
       order, and a key at 370 degrees stays at 370.
    4. _mirror_mode copies the mode too, if the target was a whole tail or
       a mode.

ADDING TO IT

    A new list of controls in the manifest: add it to CONTROL_LISTS, which
    pairs the controls of two tails by their place in each list.

    rig_tail_pose_test checks every call on a built pair.

THINGS TO WATCH FOR

    The module runs in an animator's scene. It reads the rig through its
    manifest and never reads rig_tail_constants. The signs are measured for
    the same reason: MIRROR_BEHAVIOR in that session may not describe the
    rig.

    Measure the signs at rest. A posed parent turns the frames of its
    children. _rest_matrix only sees DAG parents: a control whose group
    follows a control with a connected rotation through a constraint or a
    space can't be measured. Its translate and rotate are left alone, with
    a warning. Any other pair that isn't symmetrical refuses the mirror,
    whatever else on the tails is locked (_follows_stuck).

    Dials are copied as they are because the build gives them their sign,
    under the behaviors 'mirror' and 'symmetric'. Under 'parallel' the same
    value moves both sides the same way, so a copied dial isn't a mirror.

    On a rig built before v1.1 and not rebuilt since, one switch can decide
    several tails. mirror leaves a partner's mode alone if its switch also
    decides a third tail, and warns.

Functions:
    controls: the controls in a target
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
    The controls in a target, in tail order, each once.

    Arguments
        target: None for the selection; a RigPart, a node, or a list of
            them (see the header)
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
    [(RigPart, controls, whole)] for each tail in a target: the controls
    picked from it, and whether the target is the whole tail or a mode
    rather than some of its controls.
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
    [(RigPart, controls or None)] for a target: the controls it has in a
    tail, or None where it refers to the whole tail. Tails come in the
    order the target first refers to them. Nodes of no tail are dropped,
    and so is the cog, which every tail of a character shares.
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
    Select the controls in a target. If there are none, the selection stays
    as it is, with a warning.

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
    Put every channel of the controls in a target back to its default:
    transforms to identity, dials to the value they were made with.

    Arguments
        target: as controls(); None for the selected controls
        mode: as controls()
        key (bool or None): None keys channels already animated, True keys
            every channel written, False keys nothing

    Return
        dict: {plug: value} for every channel written
    '''
    ctrls = controls(target, mode)
    written, skipped = {}, []
    with _undo_chunk('rigTail reset'):
        plan = {plug: _default(plug) for ctrl in ctrls for plug in _channels(ctrl)}
        _free_dials(plan, skipped)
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
    Pose the partner of each control in a target as its mirror image, or
    with flip, swap the two sides' poses.

    Arguments
        target: as controls(); None for the selected controls
        mode: as controls()
        flip (bool): Swap the poses of the controls in target and their
            partners, both read before either is written
        key (bool or None): None keys channels already animated, True keys
            every channel written, False keys nothing

    Return
        dict: {plug: value} for every channel written

    Raises
        ValueError: without flip, a control and its partner both in
            target, which leaves no side to copy from; or a pair whose
            frames are not mirror images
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

    # The mode goes across only for a whole tail, or a tail picked by mode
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
            if s is None:
                cmds.warning(f'rigTail mirror: cannot tell how {dst} mirrors '
                             f'{src} while a control it follows has a driven '
                             f'or locked rotation; left its translate and '
                             f'rotate alone')
            det = s[0] * s[1] * s[2] if s else 0
            channels = set(_channels(dst))
            for attr, value in values[src].items():
                if s is None and attr in TRANSLATE + ROTATE:
                    continue
                if attr in TRANSLATE:
                    value *= s[TRANSLATE.index(attr)]
                elif attr in ROTATE:
                    value *= s[ROTATE.index(attr)] * det
                plug = f'{dst}.{attr}'
                if plug in channels:
                    plan[plug] = value
        _free_dials(plan, skipped)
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
    # A flip of both tails finds the pair twice, once from each side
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
    channel is put back as it was. None for a pair that can't be measured,
    because a control it follows can't be put at rest.

    Raises
        ValueError: an axis that is not its partner's reflection at rest,
            either way round; or a pair in different rotate orders
    '''
    rigs = []
    for rig, partner in tails:
        rigs.extend(r for r in (rig, partner) if r not in rigs)
    held, stuck = {}, set()
    for rig in rigs:
        for ctrl in rig.controls():
            for plug in _channels(ctrl):
                # Also true of a driven key and a layer: they let go of the
                # channel until they are evaluated again
                if cmds.getAttr(plug, settable=True):
                    held[plug] = cmds.getAttr(plug)
            if any(f'{ctrl}.{a}' not in held and abs(cmds.getAttr(f'{ctrl}.{a}')) > 1e-9
                   for a in ROTATE):
                stuck.add(cmds.ls(ctrl, long=True)[0])
    try:
        for plug in held:
            _setattr(plug, _default(plug))
        signs = {}
        for src, dst in pairs:
            if cmds.getAttr(f'{src}.rotateOrder') != cmds.getAttr(f'{dst}.rotateOrder'):
                raise ValueError(f'rigTail mirror: {src} and {dst} rotate in '
                                 f'different orders')
            space = _mirror_space(rt_meta.rig_from_node(src))
            a = _axes(src, space, stuck)
            b = _axes(dst, space, stuck)
            s = []
            for k in range(3):
                # The reflection through YZ negates every x component
                reflected = om.MVector(-a[k].x, a[k].y, a[k].z)
                cos = b[k] * reflected
                if abs(abs(cos) - 1.0) > MIRROR_TOLERANCE:
                    if _follows_stuck(src, stuck) or _follows_stuck(dst, stuck):
                        s = None
                        break
                    raise ValueError(
                        f'rigTail mirror: {dst} is not a mirror image of '
                        f'{src} (axis {"XYZ"[k]} lies at cos {cos:.3f})')
                s.append(1.0 if cos > 0 else -1.0)
            signs[(src, dst)] = s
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


def _rest_matrix(node, stuck):
    '''
    A node's world matrix with the controls in stuck (long names) at rest,
    itself or those above it.
    '''
    path = cmds.ls(node, long=True)[0]
    if not any(path == c or path.startswith(c + '|') for c in stuck):
        return om.MMatrix(cmds.getAttr(f'{node}.worldMatrix[0]'))
    m = om.MMatrix()
    while path:
        if path not in stuck:
            m *= om.MMatrix(cmds.getAttr(f'{path}.matrix'))
        m *= om.MMatrix(cmds.getAttr(f'{path}.offsetParentMatrix'))
        path = path.rpartition('|')[0]
    return m


def _follows_stuck(node, stuck):
    '''
    Whether a control in stuck (long names) turns node, or a parent of it,
    through a constraint or a space, where _rest_matrix can't take its
    rotation out. It doesn't when the two sit under it together: it turns
    both, so nothing between them changes.
    '''
    def under(path, ctrl):
        return path == ctrl or path.startswith(ctrl + '|')

    path = cmds.ls(node, long=True)[0] if stuck else ''
    while path:
        feeds = cmds.listRelatives(path, type='constraint', fullPath=True) or []
        # The matrix of the space the control is in (rig_tail_space)
        for choice in cmds.listConnections(f'{path}.offsetParentMatrix', s=True,
                                           d=False, type='choice') or []:
            space = cmds.getAttr(f'{choice}.selector')
            feeds += cmds.listConnections(f'{choice}.input[{space}]', s=True,
                                          d=False) or []
        followed = cmds.listConnections(feeds, s=True, d=False,
                                        type='transform') if feeds else []
        if any(under(f, c) != under(path, c)
               for f in cmds.ls(followed or [], long=True) for c in stuck):
            return True
        path = path.rpartition('|')[0]
    return False


def _axes(node, space, stuck):
    '''A node's three local axes in space at rest, as unit vectors.'''
    m = _rest_matrix(node, stuck) * space.inverse()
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
    Key every channel of the controls in a target, at the current frame
    and value.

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
            if rt_meta.blocked_by(plug):
                skipped.append(plug)
                continue
            node, attr = plug.split('.', 1)
            cmds.setKeyframe(node, attribute=attr)
            plugs.append(plug)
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


def _free_dials(plan, skipped):
    '''
    Ready a {plug: value} write for the tails that inherit some of its
    dials. Each tail whose inherited dials it would change is switched to
    Base. These inherited dials are taken out of plan:
    - one that anything but keys drives on the cog, which goes to skipped
    - every one of a tail left on Cog, because the write changes none of
      its dials or set_inherit refused to switch it

    Return
        list: the RigParts switched to Base
    '''
    dials = _inheriting(plan)
    changing = []
    for own, (rig, shared) in dials.items():
        if abs(cmds.getAttr(shared) - plan[own]) <= 1e-9:
            continue
        driven, by_keys = rt_meta.animated(shared)
        if driven and not by_keys:
            skipped.append(shared)
            del plan[own]
        elif rig not in changing:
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
            plan.pop(own, None)
    if freed:
        om.MGlobal.displayInfo(
            f"rigTail pose: {', '.join(r.rigname for r in freed)} now use "
            f"their own dials (Inherit: Base)")
    return freed


# CHANNELS =============================================================

def _channels(ctrl):
    '''The plugs of a control an animator poses, see the header.'''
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


def _setattr(plug, value):
    if abs(cmds.getAttr(plug) - value) >= 1e-12:
        cmds.setAttr(plug, value)


def _set(plug, value, written, skipped):
    '''Write one channel, or report it when it is locked or driven.'''
    if rt_meta.blocked_by(plug):
        skipped.append(plug)
        return
    _setattr(plug, value)
    written[plug] = value


def _key(written, key):
    '''Key the values written: all of them, or those already animated.'''
    if key is False:
        return
    for plug, value in written.items():
        if key or rt_meta.animated(plug)[1]:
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
