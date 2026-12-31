'''
# rig_tail_pose.py
author: Daisy Jane @gnitemouse

Everyday pose work on a built tail: selects its controls, resets them,
mirrors them onto the other side, keys them, and copies poses and keys from
one tail or frame to another.

This header is a guide to the module. It starts with the calls, says how the
controls and channels are chosen, and then how a mirror and a paste work. For
the buttons and the tables of targets and modes, see Posing in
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

    To copy from one tail to another, keep what the copy returns and pass
    it to the paste:

        left, right = rt_meta.find_rig('L_tail'), rt_meta.find_rig('R_tail')
        pose = rt_pose.copy_pose(left)
        rt_pose.paste_pose(pose, right)
        keys = rt_pose.copy_keys(left, frames=(1, 20), switch=True)
        rt_pose.paste_keys(keys, right)     # from the current frame on

    Each call that writes is one undo step. reset, mirror and paste_pose take
    a key argument: None keys only the channels that already have animation,
    True keys every channel written, and False keys nothing. The calls for
    keys take a switch argument, which adds each tail's mode switch, and an
    inherit argument, which adds its Inherit flag.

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
    and proxies. A proxy shows an attribute of the cog or the base control, and
    writing to it would change that attribute. Locked channels, and channels
    driven by anything but keys, are left alone and listed in a warning
    (rt_meta.blocked_by).

    Tails on Inherit: Cog all use the ALL TAILS attributes. A write to one tail
    must not change the others:

        reset, mirror,  _free_dials switches a tail to Base first if the
        the pastes      write would change an attribute it inherits. The
                        ALL TAILS values are copied to its own attributes,
                        so nothing else moves. If the tail's Inherit flag
                        has keys, it is switched with a key at the current
                        frame (rt_matchpose.switch_inherit). A tail that
                        can't be switched keeps its attributes, with a
                        warning. So does an attribute that is driven on the
                        cog, since the copy would be driven too.
        mirror,         read an inheriting tail's attributes from ALL TAILS.
        the copies
        key,            leave inherited attributes out. They are the cog's.
        delete_keys

    Once the Inherit flag has keys, a tail can be on Cog at one frame and on
    Base at another. delete_keys then takes the keys of its own attributes too,
    and copy_keys with inherit=True copies those instead of ALL TAILS',
    since the flag that says when they show goes along. A paste that brings
    keys for the flag doesn't switch the tail first.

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
           attributes       unchanged

       Each rotate channel mirrors on its own. That works in any rotate
       order, and a key at 370 degrees stays at 370.
    4. _switch_mode copies the mode too, if the target was a whole tail or
       a mode.

HOW A COPY IS PASTED

    1. A copy holds no node names. It stores each control by its place in
       the manifest (_places), so it can be pasted on any tail, also in
       another scene. A control the other tail doesn't have is left out.
    2. _source_for picks the copied tail for each tail pasted on. A single
       copied tail goes onto all of them. If several were copied, each one
       goes back onto itself, or onto the tail of the same name in another
       namespace.
    3. paste_pose writes the values as they were copied, and doesn't mirror
       them. It copies the mode under the same rule as a mirror.
    4. copy_keys takes the keys of a range of frames. A key between two
       frames belongs to the earlier one, as on Maya's time slider.
       paste_keys puts the first frame of that range at the current frame.
       On each channel that has copied keys, the keys already in the range
       it covers are replaced. The other channels keep theirs.
    5. A key keeps its tangent types. Only a fixed tangent has an angle and
       a weight of its own, so those are the only ones stored.

HOW KEYS ARE OFFSET

    offset_keys moves all keys of a control by its place along the tail times
    a number of frames, so the motion runs from base to tip. The first
    control of each list and the base control stay. The place doesn't depend
    on what else is selected, so doing half of a tail and then the other half
    is the same as doing all of it.

    _along gives the places. Two controls don't follow the order of their
    list: the one that turns the middle of the spline goes with the middle
    control, and the up-vector end control goes with the last control of the
    current IK mode.

    The mode switch and the Inherit flag stay where they are, since they are
    one key for the whole tail.

ADDING TO IT

    A new list of controls in the manifest: add it to CONTROL_LISTS. Mirror
    and paste pair the controls of two tails by their place in each list.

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

    Attributes are copied as they are because the build gives them their sign,
    under the behaviors 'mirror' and 'symmetric'. Under 'parallel' the same
    value moves both sides the same way, so a copied attribute isn't a mirror.

    Setting a key at a given time doesn't update the channel until the time
    changes, so _follow_curve sets the channel after its keys have changed.
    With Auto Key on, that would add a key. It is off meanwhile.

    A mode is copied as its index. That is safe between tails, because the
    build gives every tail the same kinds of mode in the same order.

Functions:
    controls: the controls in a target
    select: select them
    reset: put their channels back to their defaults
    mirror: pose their partners as their mirror image, or swap the two
    copy_pose: read their pose, to paste it
    paste_pose: put a copied pose on them
    key: key their channels
    copy_keys: read their keys in a range of frames, to paste them
    paste_keys: put copied keys on them, from the current frame on
    delete_keys: delete their keys in a range of frames
    offset_keys: move their keys in time, further for each control
'''

from contextlib import contextmanager

import maya.cmds as cmds
import maya.api.OpenMaya as om

import rig_tail_matchpose as rt_matchpose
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

# How close two keys may be, in frames, and still be one
KEY_NEAR = 1e-3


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
    transforms to identity, attributes to the value they were made with.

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
        _free_dials(plan, skipped, key=key)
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
        _free_dials(plan, skipped, key=key)
        for plug, value in plan.items():
            _set(plug, value, written, skipped)
        for rig, partner in switched:
            _switch_mode(partner, modes[rig], written, skipped)
            if flip:
                _switch_mode(rig, modes[partner], written, skipped)
        _key(written, key)
    _warn_skipped(skipped)
    return written


def _mirror_pairs(ctrls):
    '''
    The (control, partner control) pairs for a list of controls, the
    (tail, partner tail) pairs they span, and the tails with no partner.
    '''
    pairs, tails, lone, places = [], [], set(), {}
    for ctrl in ctrls:
        rig = rt_meta.rig_from_node(ctrl)
        partner = rig.mirror_partner
        if partner is None:
            lone.add(rig.rigname)
            continue
        if rig not in places:
            places[rig] = _places(rig)
        other = _at_place(partner, places[rig][ctrl])
        if other is None:
            continue
        pairs.append((ctrl, other))
        if (rig, partner) not in tails:
            tails.append((rig, partner))
    # A flip of both tails finds the pair twice, once from each side
    tails = [t for i, t in enumerate(tails)
             if (t[1], t[0]) not in tails[:i]]
    return pairs, tails, lone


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


# COPY AND PASTE A POSE ================================================

def copy_pose(target=None, mode=None):
    '''
    Read the pose of the controls in a target, for paste_pose. Nothing in
    the scene changes.

    Arguments
        target: as controls(); None for the selected controls
        mode: as controls()

    Return
        dict: {(namespace, rig name): {'controls': {place: {attr: value}},
            'mode': index}} for each tail. The mode is None where the target
            is some of a tail's controls. Empty when the target has none
    '''
    named = _targets(target, mode)
    values = {ctrl: _read(ctrl) for _rig, picked, _whole in named for ctrl in picked}
    _read_inherited(values)
    pose = {}
    for rig, picked, whole in named:
        places = _places(rig)
        pose[_tail_key(rig)] = {'controls': {places[c]: values[c] for c in picked},
                                'mode': rig.mode() if whole else None}
    return pose


def paste_pose(pose, target=None, mode=None, key=None):
    '''
    Put a copied pose on the controls in a target, at the current frame.
    The header says which copied tail goes onto which.

    Arguments
        pose (dict): What copy_pose returned
        target: as controls(); None for the selected controls
        mode: as controls()
        key (bool or None): None keys channels already animated, True keys
            every channel written, False keys nothing

    Return
        dict: {plug: value} for every channel written
    '''
    plan, modes = {}, []
    pairs = _pairs_to_paste(pose, target, mode)
    for rig, picked, whole, source in pairs:
        places = _places(rig)
        for ctrl in picked:
            values = source['controls'].get(places[ctrl], {})
            for plug in _channels(ctrl):
                attr = plug.split('.', 1)[1]
                if attr in values:
                    plan[plug] = values[attr]
        if whole and source['mode'] is not None:
            modes.append((rig, source['mode']))
    if not plan and not modes:
        if pairs:
            cmds.warning('rigTail paste: the copied pose has none of these controls')
        return {}
    written, skipped = {}, []
    with _undo_chunk('rigTail paste pose'):
        _free_dials(plan, skipped, key=key)
        for plug, value in plan.items():
            _set(plug, value, written, skipped)
        for rig, index in modes:
            _switch_mode(rig, index, written, skipped)
        _key(written, key)
    _warn_skipped(skipped)
    return written


def _pairs_to_paste(copied, target, mode):
    '''
    _targets(target, mode) with the copied tail that goes onto each. A tail
    that none goes onto is left out, with a warning.
    '''
    out, left = [], []
    for rig, picked, whole in _targets(target, mode):
        source = _source_for(copied, rig)
        if source is None:
            left.append(rt_meta.rig_label(rig))
        else:
            out.append((rig, picked, whole, source))
    if left:
        cmds.warning('rigTail paste: several tails were copied, and none of '
                     f"them is {', '.join(left)}")
    return out


def _source_for(copied, rig):
    '''What was copied for a tail: see HOW A COPY IS PASTED. None for nothing.'''
    if len(copied) == 1:
        return list(copied.values())[0]
    if _tail_key(rig) in copied:
        return copied[_tail_key(rig)]
    same = [tail for (_ns, name), tail in copied.items() if name == rig.rigname]
    return same[0] if len(same) == 1 else None


def _tail_key(rig):
    '''What a copy knows a tail by, also in another scene.'''
    return rig.namespace, rig.rigname


# KEYS =================================================================

def key(target=None, mode=None, switch=False, inherit=False):
    '''
    Key every channel of the controls in a target, at the current frame
    and value.

    Arguments
        target: as controls(); None for the selected controls
        mode: as controls()
        switch (bool): Key the mode switch of each tail in target too
        inherit (bool): Key their Inherit flags too

    Return
        list: the plugs keyed
    '''
    plugs, skipped = [], []
    with _undo_chunk('rigTail key'):
        for plug in _own_channels(target, mode, switch, inherit):
            if rt_meta.blocked_by(plug):
                skipped.append(plug)
                continue
            node, attr = plug.split('.', 1)
            cmds.setKeyframe(node, attribute=attr)
            plugs.append(plug)
    _warn_skipped(skipped)
    return plugs


def copy_keys(target=None, mode=None, frames=None, switch=False, inherit=False):
    '''
    Read the keys that the controls in a target have in a range of frames,
    for paste_keys. Nothing in the scene changes.

    Arguments
        target: as controls(); None for the selected controls
        mode: as controls()
        frames (tuple): First and last frame, both included; None for the
            current frame
        switch (bool): Copy the keys of each tail's mode switch too
        inherit (bool): Copy the keys of its Inherit flag too

    Return
        dict: {'length': frames in the range, 'tails': {(namespace, rig
            name): {'controls': {place: {attr: keys}}, 'switch': keys,
            'inherit': keys}}}, the keys as _read_keys returns them. Empty
            when there are none
    '''
    first, last = _frame_range(frames)
    tails, skipped = {}, []

    def read(plug):
        driven, by_keys = rt_meta.animated(plug)
        if driven and not by_keys:
            skipped.append(plug)
        return _read_keys(plug, first, last) if by_keys else None

    for rig, picked, _whole in _targets(target, mode):
        shown = {ctrl: _channels(ctrl) for ctrl in picked}
        shared = {own: plug for own, (_rig, plug) in _inheriting(
            [plug for plugs in shown.values() for plug in plugs],
            always=inherit).items()}
        ctrls, places = {}, _places(rig)
        for ctrl, plugs in shown.items():
            keys = {plug.split('.', 1)[1]: read(shared.get(plug, plug)) for plug in plugs}
            ctrls[places[ctrl]] = {a: k for a, k in keys.items() if k}
        flags = _flags(rig, switch, inherit)
        tails[_tail_key(rig)] = {'controls': ctrls, **{
            name: read(flags[name]) if name in flags else None
            for name in ('switch', 'inherit')}}
    _warn_skipped(skipped)
    if not any(t['switch'] or t['inherit'] or any(t['controls'].values())
               for t in tails.values()):
        cmds.warning(f'rigTail copy: no keys {_said(first, last)}')
        return {}
    return {'length': last - first + 1, 'tails': tails}


def paste_keys(keys, target=None, mode=None, switch=False, inherit=False):
    '''
    Put copied keys on the controls in a target. The first copied frame
    goes to the current frame. The header says which copied tail goes onto
    which, and what happens to the keys already there.

    Arguments
        keys (dict): What copy_keys returned
        target: as controls(); None for the selected controls
        mode: as controls()
        switch (bool): Paste the copied keys of the mode switch too
        inherit (bool): Paste the copied keys of the Inherit flag too

    Return
        list: the plugs that got keys
    '''
    now = cmds.currentTime(q=True)
    plan = {}
    pairs = _pairs_to_paste(keys['tails'], target, mode)
    for rig, picked, _whole, source in pairs:
        places = _places(rig)
        for ctrl in picked:
            curves = source['controls'].get(places[ctrl], {})
            for plug in _channels(ctrl):
                attr = plug.split('.', 1)[1]
                if attr in curves:
                    plan[plug] = curves[attr]
        for name, plug in _flags(rig, switch, inherit).items():
            if source[name]:
                plan[plug] = source[name]
    if not plan:
        if pairs:
            cmds.warning('rigTail paste: there are no copied keys for these controls')
        return []

    def changes(shared, curve):
        return any(abs(cmds.getAttr(shared, time=now + k['at']) - k['value']) > 1e-6
                   for k in curve['keys'])

    plugs, skipped = [], []
    with _undo_chunk('rigTail paste keys'), _autokey_off():
        _free_dials(plan, skipped, changes)
        for plug, curve in plan.items():
            if rt_meta.blocked_by(plug):
                skipped.append(plug)
                continue
            _write_keys(plug, curve, now, keys['length'])
            plugs.append(plug)
    _warn_skipped(skipped)
    return plugs


def delete_keys(target=None, mode=None, frames=None, switch=False, inherit=False):
    '''
    Delete the keys that the controls in a target have in a range of frames.

    Arguments
        target: as controls(); None for the selected controls
        mode: as controls()
        frames (tuple): as copy_keys()
        switch (bool): Delete the keys of each tail's mode switch too
        inherit (bool): Delete the keys of its Inherit flag too

    Return
        list: the plugs that lost keys
    '''
    first, last = _frame_range(frames)
    plugs, skipped = [], []
    for plug in _own_channels(target, mode, switch, inherit, always=True):
        if any(_in_range(t, first, last) for t in _key_times(plug)):
            (skipped if rt_meta.blocked_by(plug) else plugs).append(plug)
    _warn_skipped(skipped)
    if not plugs:
        cmds.warning(f'rigTail delete keys: no keys to delete {_said(first, last)}')
        return []
    with _undo_chunk('rigTail delete keys'), _autokey_off():
        for plug in plugs:
            node, attr = plug.split('.', 1)
            cmds.cutKey(node, attribute=attr, time=(first, last + 1),
                        includeUpperBound=False, clear=True)
            _follow_curve(plug)
    return plugs


def offset_keys(target=None, mode=None, step=1):
    '''
    Move all keys of the controls in a target in time, each control's step
    frames further than those of the control before it, from base to tip.

    Arguments
        target: as controls(); None for the selected controls
        mode: as controls()
        step (float): Frames from one control to the next. With a negative
            step the tip moves first

    Return
        list: the plugs whose keys were moved
    '''
    moves, skipped = {}, []
    for rig, picked, _whole in _targets(target, mode):
        along = _along(rig)
        for ctrl in picked:
            shift = along[ctrl] * step
            for plug in _channels(ctrl) if shift else ():
                if not _key_times(plug):
                    continue
                if rt_meta.blocked_by(plug):
                    skipped.append(plug)
                else:
                    moves[plug] = shift
    _warn_skipped(skipped)
    if not moves:
        cmds.warning('rigTail offset keys: no keys to move. The first control '
                     'of a tail stays where it is')
        return []
    with _undo_chunk('rigTail offset keys'), _autokey_off():
        for plug, shift in moves.items():
            node, attr = plug.split('.', 1)
            cmds.keyframe(node, attribute=attr, edit=True, relative=True,
                          timeChange=shift)
            _follow_curve(plug)
    return list(moves)


def _along(rig):
    '''{control: its place along the tail, 0 at the base}. See the header.'''
    out = {rig.basectrl: 0}
    for attr in CONTROL_LISTS:
        out.update({ctrl: i for i, ctrl in enumerate(rig.nodes(attr))})
    # The first five spline controls run from base to tip, and the sixth
    # turns the middle one
    if len(rig.spline_ctrls) > 5:
        out[rig.spline_ctrls[5]] = out[rig.spline_ctrls[2]]
    if len(rig.upvec_ctrls) > 1:
        kind = rig.mode_kinds[rig.mode()]
        last = {'spline': rig.spline_ctrls[:5], 'float': rig.float_ctrls}.get(
            kind, rig.ik_ctrls)
        out[rig.upvec_ctrls[1]] = len(last) - 1
    return out


def _own_channels(target, mode, switch, inherit, always=False):
    '''
    The channels of the controls in a target, without the attributes a tail
    takes from the cog: nothing reads the tail's own. With switch and inherit,
    also those flags of each tail. always is as in _inheriting.
    '''
    channels = [plug for ctrl in controls(target, mode) for plug in _channels(ctrl)]
    unread = _inheriting(channels, always)
    out = [plug for plug in channels if plug not in unread]
    for rig, _picked, _whole in _targets(target, mode):
        out.extend(_flags(rig, switch, inherit).values())
    return out


def _flags(rig, switch, inherit):
    '''
    The plugs on the cog that a call for keys includes for a tail: its mode
    switch as 'switch' and its Inherit flag as 'inherit', where it has them.
    '''
    plugs = {'switch': rig.mode_plug() if switch else None,
             'inherit': rig.inherit_plug() if inherit else None}
    return {name: plug for name, plug in plugs.items() if plug}


def _frame_range(frames):
    '''(first, last) of a range of frames, or the current frame twice for None.'''
    now = cmds.currentTime(q=True)
    return frames or (now, now)


def _said(first, last):
    '''A range of frames in words, for a message.'''
    return (f'at frame {first:g}' if first == last else
            f'from frame {first:g} to {last:g}')


def _in_range(time, first, last):
    '''Whether a key is in a range, up to the frame after the last one.'''
    return first <= time < last + 1


def _key_times(plug):
    '''
    The frames a channel has keys at. keyframe finds none on a locked
    channel, so for that one its curve is asked.
    '''
    node, attr = plug.split('.', 1)
    times = cmds.keyframe(node, attribute=attr, q=True, timeChange=True)
    if not times:
        curve = _curve(plug)
        times = cmds.keyframe(curve, q=True, timeChange=True) if curve else None
    return times or []


def _curve(plug):
    '''The animCurve connected to a channel, or None.'''
    found = cmds.listConnections(plug, s=True, d=False, scn=True, type='animCurve')
    return found[0] if found else None


def _read_keys(plug, first, last):
    '''
    The keys of a channel in a range of frames, or None without any:
    {'weighted': whether its tangents have weights, 'keys': one dict per
    key}. 'at' is the key's distance from the first frame. 'tangent' has the
    keyTangent flags that put its tangents back.
    '''
    curve = _curve(plug)
    times = cmds.keyframe(curve, q=True, timeChange=True)
    if not any(_in_range(t, first, last) for t in times):
        return None
    values = cmds.keyframe(curve, q=True, valueChange=True)
    kinds, angles, weights = ([cmds.keyTangent(curve, q=True, **{flag: True}) for flag in pair]
                              for pair in (('inTangentType', 'outTangentType'),
                                           ('inAngle', 'outAngle'),
                                           ('inWeight', 'outWeight')))
    locks = cmds.keyTangent(curve, q=True, lock=True)
    weighted = cmds.keyTangent(curve, q=True, weightedTangents=True)[0]
    keys = []
    for i, time in enumerate(times):
        if not _in_range(time, first, last):
            continue
        tangent = {}
        for side, name in enumerate(('in', 'out')):
            if kinds[side][i] == 'fixed':
                tangent[f'{name}Angle'] = angles[side][i]
                if weighted:
                    tangent[f'{name}Weight'] = weights[side][i]
        keys.append({'at': time - first, 'value': values[i], 'in': kinds[0][i],
                     'out': kinds[1][i], 'tangent': tangent, 'lock': locks[i]})
    return {'weighted': weighted, 'keys': keys}


def _write_keys(plug, curve, start, length):
    '''
    Put the keys _read_keys returned on a channel from the frame start on,
    in place of the keys it has in those length frames.
    '''
    node, attr = plug.split('.', 1)
    on = {'attribute': attr}
    old = _key_times(plug)
    new = [start + key['at'] for key in curve['keys']]
    for time, key in zip(new, curve['keys']):
        # setKeyframe refuses 'fixed'. A tangent gets it with its angle, below
        kinds = {f'{side}TangentType': 'auto' if key[side] == 'fixed' else key[side]
                 for side in ('in', 'out')}
        cmds.setKeyframe(node, time=time, value=key['value'], **kinds, **on)
    # After the new keys are set, because a curve that loses its last key is
    # deleted, and its infinity with it
    for time in old:
        if (_in_range(time, start, start + length - 1)
                and not any(abs(time - t) < KEY_NEAR for t in new)):
            cmds.cutKey(node, time=(time,), clear=True, **on)
    # Weights stay on a curve that has them, for the keys outside the range
    if curve['weighted'] or not old:
        cmds.keyTangent(node, edit=True, weightedTangents=curve['weighted'], **on)
    for time, key in zip(new, curve['keys']):
        # A new key is locked. Locked tangents turn together, so unlock them
        # to set their angles
        if key['tangent'] or not key['lock']:
            cmds.keyTangent(node, edit=True, time=(time,), lock=False, **on)
            for flag, value in key['tangent'].items():
                cmds.keyTangent(node, edit=True, time=(time,), **{flag: value}, **on)
            cmds.keyTangent(node, edit=True, time=(time,), lock=key['lock'], **on)
    _follow_curve(plug)


def _follow_curve(plug):
    '''Set a channel to its curve's value at the current frame, if it has a curve.'''
    node, attr = plug.split('.', 1)
    now = cmds.currentTime(q=True)
    value = cmds.keyframe(node, attribute=attr, q=True, eval=True, time=(now,))
    if value:
        cmds.setAttr(plug, value[0])


# INHERITED ATTRIBUTES =================================================

def _inheriting(plugs, always=False):
    '''
    {plug: (RigPart, shared plug)} for those of plugs that are base control
    attributes their tail takes from the cog's ALL TAILS right now. With
    always, a tail whose Inherit flag has keys is left out, since it may be on
    Base at another frame.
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
        if always and rt_meta.animated(rig.inherit_plug())[1]:
            continue
        for own, shared in rig.inherited_dials().items():
            if own in plugs:
                out[own] = (rig, shared)
    return out


def _read_inherited(values):
    '''
    Replace, in {control: {attr: value}}, the inherited attributes by the
    values they show.
    '''
    plugs = [f'{ctrl}.{attr}' for ctrl, attrs in values.items() for attr in attrs]
    for own, (_rig, shared) in _inheriting(plugs).items():
        ctrl, attr = own.split('.', 1)
        values[ctrl][attr] = cmds.getAttr(shared)


def _free_dials(plan, skipped, changes=None, key=None):
    '''
    Ready a {plug: value} write for the tails that inherit some of its
    attributes. Each tail whose inherited attributes it would change is
    switched to Base. These inherited attributes are taken out of plan:
    - one that anything but keys drives on the cog, which goes to skipped
    - every one of a tail left on Cog, because the write changes none of
      its attributes or its Inherit flag can't be switched

    A tail that gets keys on its Inherit flag from the same plan isn't
    switched, and keeps all of its attributes in plan.

    Arguments
        plan (dict): {plug: value}, edited in place
        skipped (list): Gets the plugs left out because they are driven
        changes (callable): Given an ALL TAILS plug and the value in plan,
            whether writing it changes the attribute; None compares the two
        key (bool or None): as rt_matchpose.switch_inherit()

    Return
        list: the RigParts switched to Base
    '''
    if changes is None:
        def changes(shared, value):
            return abs(cmds.getAttr(shared) - value) > 1e-9
    dials = {own: (rig, shared) for own, (rig, shared) in _inheriting(plan).items()
             if rig.inherit_plug() not in plan or rt_meta.blocked_by(rig.inherit_plug())}
    changing = []
    for own, (rig, shared) in dials.items():
        if not changes(shared, plan[own]):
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
            rt_matchpose.switch_inherit(rig, False, key)
            freed.append(rig)
        except ValueError as exc:
            cmds.warning(f'rigTail pose: {exc}')
    for own, (rig, _shared) in dials.items():
        if rig not in freed:
            plan.pop(own, None)
    if freed:
        om.MGlobal.displayInfo(
            f"rigTail pose: {', '.join(r.rigname for r in freed)} now use "
            f"their own attributes (Inherit: Base)")
    return freed


# PLACES ===============================================================

def _places(rig):
    '''{control: (manifest list, index in it)} for every control of a tail.'''
    out = {rig.basectrl: ('baseCtrl', 0)}
    for attr in CONTROL_LISTS:
        out.update({ctrl: (attr, i) for i, ctrl in enumerate(rig.nodes(attr))})
    return out


def _at_place(rig, place):
    '''The control at a place in a tail, or None where it has none.'''
    attr, i = place
    if attr == 'baseCtrl':
        return rig.basectrl
    ctrls = rig.nodes(attr)
    return ctrls[i] if i < len(ctrls) else None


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


def _switch_mode(rig, mode, written, skipped):
    '''Put a tail in a mode through its switch. None leaves the mode as it is.'''
    if mode is None or rig.mode() == mode:
        return
    plug = rig.mode_plug()
    if plug is not None:
        _set(plug, mode, written, skipped)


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
    Auto Key off while mirror measures, and while keys are pasted or deleted.
    With it on, putting the tails at rest and back keys every animated
    channel it passes through, and _follow_curve adds a key. Inside the undo
    chunk, since switching it is an undo step of its own.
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
