'''
# rig_tail_space.py
author: Daisy Jane @gnitemouse

Space switching: changes what a control follows, without moving it.

This header is a guide to the module. It starts with using a switch from a
script, then follows one switch through the build and through a change of
space, and ends with how to add to it. For a list of the controls, spaces
and settings, see Space switching in rig_tail_documentation.md.

USING IT

    Select a control that has a Space attribute and run:

        import rig_tail_space as rt_space
        rt_space.switch_space('World')

    The control stays where it is and stops following the rig. To go back,
    look up its spaces and switch to the first one, which is the default:

        ctrl = 'C_tail_base_ctrl'           # the base control of C_tail
        rt_space.spaces(ctrl)               # such as ['Cog', 'Root', 'World']
        rt_space.switch_space('Cog', ctrl)

    Give a joint of the tail instead of a control to switch all of that
    tail's space controls at once.

HOW A SWITCH IS BUILT

    1. _space_specs lists the controls to give a switch, and the spaces of
       each one. The list depends on what is built: without IK there is
       only the base control, and the last IK and Float controls are found
       from NUM_CTRL_IK. Objects in SPACES_EXTRA come after World. One
       that isn't in the scene is left out, and build_spaces warns.

    2. add_space_attribute adds the Space attribute. rig_tail_connect calls
       it right after it adds the IKFK Switch, where there is one, because
       Maya lists attributes in the order they were made. Later, once the
       controls are in their final hierarchy, build_spaces calls
       _build_switch, which adds a choice node that the attribute selects
       from. The choice node has one input matrix for each space.

    3. The choice node drives the offsetParentMatrix of the control's
       group. That changes what the group follows and leaves the group's
       own channels free. The stretch needs them: it writes to the
       translate of the IK, SplineIK and Float groups to spread their
       controls along the tail.

    4. The default space only places the group, so a control in its default
       space behaves as if it had no switch. Every other space is

           placement x offset x space.worldMatrix x parent.worldInverseMatrix

       The last term cancels the group's real parent, and the space takes
       its place. World leaves out the space's matrix. The offset is
       measured during the build, so that every space gives the same
       position at rest.

    5. On a rebuild, _build_switch reuses the nodes it finds, and deletes
       the multMatrix of a space that has left the list.

HOW A SWITCH RUNS

    switch_space does this for the controls in its target:

    1. It checks that every control has the space. If one doesn't, it
       raises ValueError before it changes anything. A control already in
       that space is left out.
    2. It leaves out the controls that it couldn't switch and keep in
       place. _blocked finds them: something other than keys drives the
       Space, translate or rotate, or the Space or translate is locked. A
       warning lists each one. If no control is left, it raises ValueError
       before it changes anything.
    3. It stores the world matrix of each control, and of the tail's
       up-vector controls.
    4. It changes the Space attribute, then writes the control's own
       channels to put it back at the stored matrix. Parents go first,
       because a control's channels are solved from its parent's matrix.
    5. It puts back each up-vector control that moved. Their groups follow
       the controls at the ends of the tail, so a switch moves them too.
       If only an up-vector control's translate is locked or driven, it
       gets its rotation back. The warning lists one that isn't back in
       place.
    6. It sets keys, following the key argument, and holds the old motion
       with a key on the frame before. When a control's Space has keys, every
       channel written on it is keyed, and so are the tail's up-vector
       controls.

    rig_tail_matchpose does the writing and the keying, and its header says
    what is keyed (WHAT IS KEYED). A Float control's rotation is locked. It
    keeps its position but turns with its new space, which doesn't change
    the curve.

ADDING TO IT

    A space that follows an object in the scene: add the object to
    SPACES_EXTRA and rebuild. No code changes.

    A space on a new control: add the control and its spaces to
    _space_specs, default first. The manifest and the Tail Picker pick it
    up from there. Give it a label in the picker's _space_label, or the
    picker shows the control's name. Then follow ADDING TO IT in
    rig_tail_space_test.

    A new build function: add its name to BUILD_FUNCTIONS, so that
    test_reader_containment lets it import the build modules.

THINGS TO WATCH FOR

    Build from the rest pose. The offsets are measured at build, so a
    switch built over a posed rig takes that pose as its rest.

    A light rebuild keeps the offset of a space that still follows the
    same node. A full teardown measures every offset again. The space the
    animator chose is kept by rig_tail_keep in both.

    Don't put the switch on the control's own offsetParentMatrix. It would
    have to cancel the group through the group's worldInverseMatrix, and
    Maya then leaves the control's parentMatrix out of date. The
    constraints that read the control would use the wrong parent.

    The functions listed under Runtime run in an animator's scene, where
    the build modules may not be loaded and the rig may be referenced. They
    import only Maya, the standard library, rig_tail_meta and
    rig_tail_matchpose. rig_tail_space_test.test_reader_containment checks
    that. The functions in BUILD_FUNCTIONS import the build modules when
    they are called.

Functions:
    Build:
        add_space_attribute: add Space to a control that can switch
        build_spaces: give a rig part's space controls their switches
        built_space_controls: the controls that have one, for the manifest
    Runtime:
        switch_space: change the space and hold the controls in place
        space_controls: the space controls in a target
        spaces: the names of a control's spaces, default first
        current_space: the name of the space a control is in
'''

import re

import maya.cmds as cmds
import maya.api.OpenMaya as om

import rig_tail_matchpose as rt_matchpose
import rig_tail_meta as rt_meta

SPACE_ATTR = 'space'
BUILD_FUNCTIONS = ('add_space_attribute', 'build_spaces', 'built_space_controls',
                   '_space_specs', '_build_switch', '_space_node_name')


# BUILD ================================================================

def built_space_controls(rigname, ik):
    '''The controls of a rig part that have a space switch, base first.'''
    return [ctrl for ctrl, _spaces in _space_specs(rigname, ik)
            if cmds.objExists(ctrl)
            and cmds.attributeQuery(SPACE_ATTR, n=ctrl, ex=True)]


def add_space_attribute(rigname, ctrl):
    '''
    Add the Space attribute to a control of a rig part, if it is one that
    can switch. An attribute that is already there keeps its list and its
    value: _build_switch brings those up to date, once the controls are
    in their final hierarchy.

    Call it where Space belongs in the channel box, below the IKFK Switch.

    Arguments
        rigname (str): Rig part name
        ctrl (str): Control to add the attribute to
    '''
    import rig_tail_maya as rt_maya

    # ik=True lists every control that can switch. An FK-only build makes
    # only the base control, and never calls this for the others
    spaces = dict(_space_specs(rigname, True)).get(ctrl)
    if spaces:
        rt_maya.ensure_attr(ctrl, SPACE_ATTR, at='enum', k=True,
                            enumName=':'.join(name for name, _node in spaces))


def build_spaces(rigname, fk, ik):
    '''
    Give one rig part's space controls their switches: see HOW A SWITCH
    IS BUILT. Runs in the connect phase, once the controls sit in their
    final hierarchy and before anything poses them.

    Arguments
        rigname (str): Rig part name
        fk (bool): FK was built. Not used here
        ik (bool): IK was built
    '''
    import rig_tail_constants as rt_constants
    from logger_config import logger_setup

    for node in rt_constants.SPACES_EXTRA:
        if not cmds.objExists(node):
            logger_setup(__name__).warning(
                f"{rigname}: SPACES_EXTRA node '{node}' is not in the scene; "
                f'left out of the space switches')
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

    cog = rt_naming.fstr('', rt_constants.COG_CTRL)
    root = rt_naming.fstr('', rt_constants.ROOT_CTRL)
    base = rt_naming.fstr(rigname, rt_constants.BASECTRL)
    # build_spaces warns about a node that isn't in the scene
    extra = [(node.split('|')[-1].split(':')[-1], node)
             for node in rt_constants.SPACES_EXTRA if cmds.objExists(node)]
    out = [(base, [('Cog', cog), ('Root', root), ('World', None)] + extra)]
    if ik:
        top = rt_naming.fstr(rigname, rt_constants.SPLINE_TOP, rt_constants.TYPE_IK)
        last = rt_constants.NUM_CTRL_IK
        ik_tip = rt_naming.fstr(rigname, rt_constants.SPLINE_IK_CTRL,
                                rt_constants.TYPE_IK, last)
        float_tip = rt_naming.fstr(rigname, rt_constants.SPLINE_FLOAT_CTRL,
                                   rt_constants.TYPE_IK, last)
        mid_rot = rt_naming.fstr(rigname, rt_constants.SPLINE_MID_ROT,
                                 rt_constants.TYPE_IK)
        rest = [('Base', base), ('Cog', cog), ('Root', root), ('World', None)] + extra
        out.append((top, [('Spline', mid_rot)] + rest))
        # The IK row nests, so its tip follows the control before it by
        # default. A row of one has none, so its tip starts at Base, like
        # the Float tip.
        before = [('IK', rt_naming.fstr(rigname, rt_constants.SPLINE_IK_CTRL,
                                        rt_constants.TYPE_IK, last - 1))]
        out.append((ik_tip, (before if last > 1 else []) + rest))
        out.append((float_tip, rest))
    return out


def _space_node_name(ctrl, space):
    return f"{ctrl}_space_{re.sub(r'[^0-9A-Za-z]', '_', space)}_multMatrix"


def _build_switch(ctrl, spaces):
    '''One control's enum, choice and space matrices, kept where they match.'''
    names = [name for name, _node in spaces]
    grp = cmds.listRelatives(ctrl, p=True)[0]
    plug = f'{ctrl}.{SPACE_ATTR}'

    # The enum first, so the chosen space survives a change of the list.
    # add_space_attribute has made it, at its place in the channel box
    old = cmds.attributeQuery(SPACE_ATTR, n=ctrl, listEnum=True)[0].split(':')
    index = int(cmds.getAttr(plug))
    chosen = old[index] if index < len(old) else names[0]
    if old != names:
        cmds.addAttr(plug, e=True, enumName=':'.join(names))
    if not cmds.listConnections(plug, s=True, d=False):
        cmds.setAttr(plug, names.index(chosen) if chosen in names else 0)

    choice = f'{ctrl}_space_choice'
    rest = f'{ctrl}_space_rest_multMatrix'
    opm = f'{grp}.offsetParentMatrix'
    # The group's placement, which the build bakes into its
    # offsetParentMatrix, starts every space. Once the choice node drives
    # that plug, it holds the chosen space, so read the rest multMatrix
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
    The space controls in a target, each once.

    Arguments
        target: None for the selection; a RigPart, a node, or a list of
            them. A space control counts as itself, and any other control
            as nothing. A RigPart, or a node of a tail that isn't a control
            (a joint, the manifest), counts as every space control of that
            tail.

    Return
        list: control names, in the order of target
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
    '''A space control's spaces, by name, the default first; [] without a switch.'''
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
    '''A space's index on ctrl, from its name (any case) or its index.'''
    names = spaces(ctrl)
    if isinstance(space, int) and not isinstance(space, bool):
        if 0 <= space < len(names):
            return space
    elif isinstance(space, str):
        lowered = [n.lower() for n in names]
        if space.strip().lower() in lowered:
            return lowered.index(space.strip().lower())
    raise ValueError(f'rigTail space: {ctrl} has no space {space!r} in {names}')


def _blocked(ctrl, attrs=(SPACE_ATTR, 'translate', 'rotate')):
    '''
    Why a control can't be switched and kept in place: one line for each
    attribute in the way, or an empty list. Keys on the time slider are
    fine. A driven key isn't, because the driver sets the value again later.
    '''
    out = []
    for attr in attrs:
        # A connection to translate isn't listed on translateX, or the reverse
        axes = [''] if attr == SPACE_ATTR else ['', 'X', 'Y', 'Z']
        plugs = [f'{ctrl}.{attr}{axis}' for axis in axes]
        drivers = [src for src in cmds.listConnections(plugs, s=True, d=False, scn=True) or []
                   if not cmds.nodeType(src).startswith('animCurveT')]
        if drivers:
            out.append(f'{ctrl}.{attr} is driven by {drivers[0]}')
        # A Float control's rotation is always locked
        elif attr != 'rotate' and any(cmds.getAttr(p, lock=True) for p in plugs):
            out.append(f'{ctrl}.{attr} is locked')
    return out


def switch_space(space, target=None, key=None):
    '''
    Switch the space controls in target to a space, without moving them. A
    control that can't be switched and kept in place is left as it is, with
    a warning. One undo step.

    Arguments
        space (str or int): The space, by name (any case) or index
        target: as space_controls(); None for the selection
        key (bool or None): None keys every channel written if the
            control's Space has keys, and otherwise what is already
            animated. True keys every channel written and the switch, False
            nothing. Each key holds the old value on the frame before

    Return
        dict: {control: (old space, new space)} for every control switched

    Raises
        ValueError: a control in target doesn't have that space, or none of
            them can be switched. Nothing is changed then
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
    # Checked before anything is written, so that an error can't leave a tail
    # half switched
    reasons = {c: _blocked(c) for c in moving}
    moving = [c for c in moving if not reasons[c]]
    blocked = [why for lines in reasons.values() for why in lines]
    if not moving:
        raise ValueError(f"rigTail space: nothing switched: {'; '.join(blocked)}")
    # Parents before children: set_world solves a control's channels from
    # its parent's matrix, so the parent must already be back in place
    moving.sort(key=lambda c: cmds.ls(c, long=True)[0].count('|'))
    done = {c: (current_space(c), spaces(c)[wanted[c]]) for c in moving}

    keys = {c: rt_matchpose.key_for_switch(f'{c}.{SPACE_ATTR}', key) for c in moving}
    # The up-vector groups follow the end controls whole, rotation included
    held = []
    for ctrl in moving:
        for upvec in rt_meta.rig_from_node(ctrl).upvec_ctrls:
            keys[upvec] = keys.get(upvec) or keys[ctrl]
            if upvec not in held and upvec not in moving:
                held.append(upvec)

    written, skipped, left = {}, [], []
    with rt_matchpose.undo_chunk('rigTail space switch'), \
            rt_matchpose.auto_key_off(), rt_matchpose.cached():
        worlds = {c: _world(c) for c in moving + held}
        for ctrl in moving:
            rt_matchpose.write_switch(f'{ctrl}.{SPACE_ATTR}', wanted[ctrl], key)
            rt_matchpose.set_world(ctrl, worlds[ctrl], written, skipped)
        for upvec in held:
            if not _world(upvec).isEquivalent(worlds[upvec], 1e-9):
                why = _blocked(upvec, ('translate', 'rotate'))
                if not why:
                    rt_matchpose.set_world(upvec, worlds[upvec], written, skipped)
                    continue
                # A switch mostly turns it, so its rotation alone can be enough
                if not _blocked(upvec, ('rotate',)):
                    turn = rt_matchpose._local_euler(
                        upvec, worlds[upvec], cmds.getAttr(f'{upvec}.rotate')[0])
                    for attr, value in zip(rt_matchpose.ROTATE, turn):
                        rt_matchpose._set(f'{upvec}.{attr}', value, written, skipped,
                                          optional=True)
                if not _world(upvec).isEquivalent(worlds[upvec], 1e-6):
                    left.extend(why)
        for plug, values in written.items():
            rt_matchpose.key_written({plug: values}, keys[plug.split('.')[0]])
    notes = []
    if blocked:
        notes.append(f"left in their space: {'; '.join(blocked)}")
    if left:
        notes.append(f"up-vector controls not put back: {'; '.join(left)}")
    if notes:
        cmds.warning(f"rigTail space: {'. '.join(notes)}")
    if skipped:
        cmds.warning('rigTail space: left driven channels alone: '
                     + ', '.join(sorted(set(skipped))[:8]))
    return done
