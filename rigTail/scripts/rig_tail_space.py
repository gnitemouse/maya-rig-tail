'''
# rig_tail_space.py
author: Daisy Jane @gnitemouse

Space switching: let a control follow something other than its rig
parent, and switch what it follows without it moving.

Two halves with different rules, like rig_tail_meta:

    Build: build_spaces, built_space_controls (BUILD_FUNCTIONS). Run in
        the connect phase; import the build modules lazily, inside the
        functions.
    Runtime: space_controls, spaces, current_space, switch_space. Run in
        an animator's session: they read the rig through its manifest and
        write through rig_tail_matchpose, so they work on a referenced rig
        under any namespace. rig_tail_space_test.test_reader_containment
        holds them to importing nothing else.

WHICH CONTROLS, WHICH SPACES

    The base control           Cog, Root, World
    The SplineIK top control   Spline, Base, Cog, Root, World
    The last Float control     Base, Cog, Root, World

    A space is named after what it follows. The first is the default:
    what the control's group hangs from in the hierarchy, so a control in
    its default space behaves exactly as it did without the switch. The
    top control lets the tip of a SplineIK tail stay planted while the
    body moves; the last Float control does the same for Float; the base
    control lets the whole tail hold still under a moving cog.
    SPACES_EXTRA appends nodes outside the rig, a body's hip joint say,
    each named by its short name. World is the scene's own world.

HOW A SWITCH IS BUILT

    On the offsetParentMatrix of the control's group, which swaps what the
    group hangs from and leaves its own channels alone: the stretch spreads
    the IK-family controls along the tail through their groups' translates,
    and that spread carries on in every space.

    A choice node, selected by the control's enum SPACE_ATTR, feeds the
    offsetParentMatrix one matrix per space. Each starts with the group's
    placement, which the build bakes into that same offsetParentMatrix
    (rt_maya.opm) and which a switch has to carry. The default space's is
    the placement alone, so a control in its default space is exactly the
    control the rig had without a switch. Every other space's is
        placement  x  offset  x  space.worldMatrix  x  parent.worldInverseMatrix
    where parent is the group's own parent: it cancels that parent and
    hangs the group from the space instead. The offset is the parent's
    world matrix against the space's, measured at build, so every space
    agrees at rest; a switch built over a posed rig takes that pose for its
    rest, so build from rest. World is the same product without the
    space's matrix.

    Not the control's own offsetParentMatrix: a switch there has to cancel
    the group through the group's worldInverseMatrix, and Maya then leaves
    the control's parentMatrix plug stale, which the constraints reading
    the control (the SplineIK mid follows the top) take for its parent.

    The build meets its own switch again on a light rebuild: a space whose
    multMatrix still reads the same node keeps its offset, and the
    animator's chosen space carries over by name, so adding to
    SPACES_EXTRA only adds. A switch the build makes new (a full teardown)
    has every offset measured again.

HOW A SWITCH RUNS

    switch_space captures each control's world matrix, writes the enum,
    and puts the control back at that matrix through its own channels: a
    match and switch for one control, using matchpose's writing, its
    rules for locked and driven channels and its keying (key=None keys
    what is already animated). Controls nested under one another switch
    parents first, from matrices all captured before anything moved.

    A control whose rotation is locked (Float) keeps its position only: it
    turns with its new space. That reaches no joint directly, since only
    cluster positions shape the curve, but the up-vector groups follow the
    end controls whole, so the tail's up-vector controls are held as well.

Usage:
    import rig_tail_space as rt_space
    rt_space.switch_space('World')               # the selected space controls
    rt_space.switch_space('Root', 'C_tail_base_ctrl')
    rt_space.spaces('IK_C_tail_spline_top_ctrl') # ['Spline', 'Base', ...]

Functions:
    Build:
        build_spaces: give one rig part's space controls their switches
        built_space_controls: the controls of a rig part that have one
    Runtime:
        space_controls: the space controls a target names
        spaces / current_space: a control's spaces, and the one it is in
        switch_space: switch spaces, holding the controls where they are
'''

import re

import maya.cmds as cmds
import maya.api.OpenMaya as om

import rig_tail_matchpose as rt_matchpose
import rig_tail_meta as rt_meta

SPACE_ATTR = 'space'
BUILD_FUNCTIONS = ('build_spaces', 'built_space_controls', '_space_specs',
                   '_build_switch', '_space_node_name')


# BUILD ================================================================

def built_space_controls(rigname, ik):
    '''The controls of a rig part that carry a space switch, base first.'''
    return [ctrl for ctrl, _spaces in _space_specs(rigname, ik)
            if cmds.objExists(ctrl)
            and cmds.attributeQuery(SPACE_ATTR, n=ctrl, ex=True)]


def build_spaces(rigname, fk, ik):
    '''
    Give one rig part's space controls their switches: see HOW A SWITCH
    IS BUILT. Runs in the connect phase, once the controls stand in their
    final hierarchy and before anything poses them.

    Arguments
        rigname (str): Rig part name
        fk (bool): FK was built
        ik (bool): IK was built
    '''
    for ctrl, spaces in _space_specs(rigname, ik):
        if cmds.objExists(ctrl):
            _build_switch(ctrl, spaces)


def _space_specs(rigname, ik):
    '''
    [(control, [(space name, node)])] for one rig part, the default first.
    World's node is None.
    '''
    import rig_tail_constants as rt_constants
    import rig_tail_naming as rt_naming
    from logger_config import logger_setup

    cog = rt_naming.fstr('', rt_constants.COG_CTRL)
    root = rt_naming.fstr('', rt_constants.ROOT_CTRL)
    base = rt_naming.fstr(rigname, rt_constants.BASECTRL)
    extra = []
    for node in rt_constants.SPACES_EXTRA:
        if cmds.objExists(node):
            extra.append((node.split('|')[-1].split(':')[-1], node))
        else:
            logger_setup(__name__).warning(
                f"{rigname}: SPACES_EXTRA node '{node}' is not in the scene; "
                f'left out of the space switches')
    out = [(base, [('Cog', cog), ('Root', root), ('World', None)] + extra)]
    if ik:
        top = rt_naming.fstr(rigname, rt_constants.SPLINE_TOP, rt_constants.TYPE_IK)
        tip = rt_naming.fstr(rigname, rt_constants.SPLINE_FLOAT_CTRL,
                             rt_constants.TYPE_IK, rt_constants.NUM_CTRL_IK)
        mid_rot = rt_naming.fstr(rigname, rt_constants.SPLINE_MID_ROT,
                                 rt_constants.TYPE_IK)
        rest = [('Base', base), ('Cog', cog), ('Root', root), ('World', None)] + extra
        out.append((top, [('Spline', mid_rot)] + rest))
        out.append((tip, rest))
    return out


def _space_node_name(ctrl, space):
    return f"{ctrl}_space_{re.sub(r'[^0-9A-Za-z]', '_', space)}_multMatrix"


def _build_switch(ctrl, spaces):
    '''One control's enum, choice and space matrices, kept where they match.'''
    names = [name for name, _node in spaces]
    grp = cmds.listRelatives(ctrl, p=True)[0]
    plug = f'{ctrl}.{SPACE_ATTR}'

    # The enum first, so the chosen space survives a change of the list
    chosen = names[0]
    if cmds.attributeQuery(SPACE_ATTR, n=ctrl, ex=True):
        old = cmds.attributeQuery(SPACE_ATTR, n=ctrl, listEnum=True)[0].split(':')
        index = int(cmds.getAttr(plug))
        chosen = old[index] if index < len(old) else names[0]
        if old != names:
            cmds.addAttr(plug, e=True, enumName=':'.join(names))
    else:
        cmds.addAttr(ctrl, ln=SPACE_ATTR, at='enum', enumName=':'.join(names),
                     k=True)
    if not cmds.listConnections(plug, s=True, d=False):
        cmds.setAttr(plug, names.index(chosen) if chosen in names else 0)
    # Its place in the channel box (see rig_tail_layout); deferred, as the
    # animator's side of this module never builds
    import rig_tail_layout as rt_layout
    rt_layout.declare(ctrl, SPACE_ATTR)

    choice = f'{ctrl}_space_choice'
    rest = f'{ctrl}_space_rest_multMatrix'
    opm = f'{grp}.offsetParentMatrix'
    # The group's placement, which the build bakes into its
    # offsetParentMatrix: every space carries it
    if cmds.objExists(choice) and cmds.objExists(rest) \
            and cmds.isConnected(f'{choice}.output', opm):
        placed = om.MMatrix(cmds.getAttr(f'{rest}.matrixIn[0]'))
    else:
        placed = om.MMatrix(cmds.getAttr(opm))

    if not cmds.objExists(choice):
        cmds.createNode('choice', n=choice)
    if not cmds.isConnected(plug, f'{choice}.selector'):
        cmds.connectAttr(plug, f'{choice}.selector', f=True)
    for i in cmds.getAttr(f'{choice}.input', multiIndices=True) or []:
        if i >= len(spaces):
            cmds.removeMultiInstance(f'{choice}.input[{i}]', b=True)

    if not cmds.objExists(rest):
        cmds.createNode('multMatrix', n=rest)
    cmds.setAttr(f'{rest}.matrixIn[0]', list(placed), type='matrix')
    if not cmds.isConnected(f'{rest}.matrixSum', f'{choice}.input[0]'):
        cmds.connectAttr(f'{rest}.matrixSum', f'{choice}.input[0]', f=True)

    # Measured from the group's parent, which no switch of this group moves
    parent = cmds.listRelatives(grp, p=True)[0]
    parent_world = om.MMatrix(cmds.getAttr(f'{parent}.worldMatrix[0]'))
    wanted = {rest}
    for i, (name, node) in enumerate(spaces[1:], start=1):
        mm = _space_node_name(ctrl, name)
        wanted.add(mm)
        # placed x offset x space x parent inverse
        inputs = ([f'{node}.worldMatrix[0]'] if node else []) \
            + [f'{parent}.worldInverseMatrix[0]']
        if not cmds.objExists(mm):
            cmds.createNode('multMatrix', n=mm)
        # A multMatrix still reading the same nodes keeps its offset
        held = cmds.getAttr(f'{mm}.matrixIn', multiIndices=True) or []
        same = len(held) == len(inputs) + 2 and all(
            cmds.isConnected(src, f'{mm}.matrixIn[{j}]')
            for j, src in enumerate(inputs, start=2))
        if not same:
            space_world = om.MMatrix(cmds.getAttr(inputs[0])) if node else om.MMatrix()
            offset = parent_world * space_world.inverse()
            for j in held:
                cmds.removeMultiInstance(f'{mm}.matrixIn[{j}]', b=True)
            cmds.setAttr(f'{mm}.matrixIn[1]', list(offset), type='matrix')
            for j, src in enumerate(inputs, start=2):
                cmds.connectAttr(src, f'{mm}.matrixIn[{j}]', f=True)
        cmds.setAttr(f'{mm}.matrixIn[0]', list(placed), type='matrix')
        if not cmds.isConnected(f'{mm}.matrixSum', f'{choice}.input[{i}]'):
            cmds.connectAttr(f'{mm}.matrixSum', f'{choice}.input[{i}]', f=True)
    stale = [n for n in cmds.ls(f'{ctrl}_space_*_multMatrix', type='multMatrix') or []
             if n not in wanted]
    if stale:
        cmds.delete(stale)

    if not cmds.isConnected(f'{choice}.output', opm):
        cmds.connectAttr(f'{choice}.output', opm, f=True)

# RUNTIME ==============================================================

def space_controls(target=None):
    '''
    The space controls a target names, each once.

    Arguments
        target: None for the selection; a RigPart, a node, or a list of
            them. A space control names itself and any other control
            nothing; a RigPart, or a node of a tail that is no control (a
            joint, the manifest), names every space control of that tail.

    Return
        list: control names, in the order named
    '''
    if target is None:
        items = cmds.ls(sl=True) or []
    elif isinstance(target, (str, rt_meta.RigPart)):
        items = [target]
    else:
        items = list(target)
    out = []
    for item in items:
        if isinstance(item, rt_meta.RigPart):
            picked = item.space_ctrls
        else:
            rig = rt_meta.rig_from_node(item)
            if rig is None:
                continue
            uuid = cmds.ls(item, uuid=True)
            own = [c for c in rig.space_ctrls if cmds.ls(c, uuid=True) == uuid]
            if own:
                picked = own
            elif any(cmds.ls(c, uuid=True) == uuid
                     for c in rig.controls() + [rig.cog]):
                picked = []
            else:
                picked = rig.space_ctrls
        out.extend(c for c in picked if c not in out)
    return out


def spaces(ctrl):
    '''A space control's spaces, by name, the default first.'''
    if not cmds.attributeQuery(SPACE_ATTR, n=ctrl, ex=True):
        return []
    return cmds.attributeQuery(SPACE_ATTR, n=ctrl, listEnum=True)[0].split(':')


def current_space(ctrl):
    '''The space a control is in now, by name, or None without a switch.'''
    names = spaces(ctrl)
    if not names:
        return None
    index = int(cmds.getAttr(f'{ctrl}.{SPACE_ATTR}'))
    return names[index] if 0 <= index < len(names) else None


def _world(node):
    return om.MMatrix(cmds.getAttr(f'{node}.worldMatrix[0]'))


def _space_index(ctrl, space):
    names = spaces(ctrl)
    if isinstance(space, int) and not isinstance(space, bool):
        if 0 <= space < len(names):
            return space
    elif isinstance(space, str):
        lowered = [n.lower() for n in names]
        if space.strip().lower() in lowered:
            return lowered.index(space.strip().lower())
    raise ValueError(f'rigTail space: {ctrl} has no space {space!r} in {names}')


def switch_space(space, target=None, key=None):
    '''
    Switch the space controls a target names into a space, holding each
    where it stands. One undo step.

    Arguments
        space (str or int): The space, by name (any case) or index
        target: as space_controls(); None for the selection
        key (bool or None): None keys what is already animated, True every
            channel written and the switch, False nothing

    Return
        dict: {control: (old space, new space)} for every control switched

    Raises
        ValueError: a control named that has no such space; nothing is
            written then
    '''
    ctrls = space_controls(target)
    if not ctrls:
        cmds.warning('rigTail space: select or name a control with a space '
                     'switch, or a node of a tail')
        return {}
    wanted = {c: _space_index(c, space) for c in ctrls}
    moving = [c for c in ctrls if int(cmds.getAttr(f'{c}.{SPACE_ATTR}')) != wanted[c]]
    if not moving:
        return {}
    # Parents before children: a nested control's matrix is read before its
    # parent moves, and written after
    moving.sort(key=lambda c: cmds.ls(c, long=True)[0].count('|'))
    done = {c: (current_space(c), spaces(c)[wanted[c]]) for c in moving}

    # The up-vector groups follow the end controls whole, rotation included
    held = []
    for ctrl in moving:
        for upvec in rt_meta.rig_from_node(ctrl).upvec_ctrls:
            if upvec not in held and upvec not in moving:
                held.append(upvec)

    written, skipped = {}, []
    with rt_matchpose.undo_chunk('rigTail space switch'), rt_matchpose.cached():
        worlds = {c: _world(c) for c in moving + held}
        for ctrl in moving:
            rt_matchpose.write_switch(f'{ctrl}.{SPACE_ATTR}', wanted[ctrl], key)
            rt_matchpose.set_world(ctrl, worlds[ctrl], written, skipped)
        for upvec in held:
            if not _world(upvec).isEquivalent(worlds[upvec], 1e-9):
                rt_matchpose.set_world(upvec, worlds[upvec], written, skipped)
        rt_matchpose.key_written(written, key)
    if skipped:
        cmds.warning('rigTail space: left driven channels alone: '
                     + ', '.join(sorted(set(skipped))[:8]))
    return done
