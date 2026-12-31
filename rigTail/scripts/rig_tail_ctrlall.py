'''
# rig_tail_ctrlall.py
author: Daisy Jane @gnitemouse

The Main Controller: attributes on the cog that drive every tail.

This header is a guide to the module. It says how to read an attribute from the
build, how the attributes are built and routed, and how to add one. For the
attributes and Inherit as an animator sees them, see Main Controller in
rig_tail_documentation.md.

USING IT

    The build calls this module. It is active when MAIN_CONTROLLER is on
    and RIGPARTS has two or more parts.

    Code that uses one of the shared attributes must ask for its plug:

        import rig_tail_ctrlall as rt_ctrlall
        plug = rt_ctrlall.resolved_plug(rigname, 'stretch')

    Don't connect the base control's attribute directly. The tail would
    ignore its Inherit flag for that attribute alone, and nothing would warn
    you. Without the Main Controller, resolved_plug returns the base
    control's attribute, so the same code works in both cases.

HOW IT IS BUILT

    1. add_dashboard_to_cog adds two sections to the cog. ALL TAILS has one
       attribute for each routed attribute, named all_*. INHERIT has one flag
       for each tail, {rigname}_override, with the values Cog and Base.
    2. add_override_to_control shows the flag on every control of the
       tail, as a proxy named Attrs from.
    3. build_override_conditions makes one condition node per tail and
       attribute. It passes on the base control's value when the flag is on
       Base, and the ALL TAILS value when it is on Cog.
    4. The connect phase reads the output of the condition node through
       resolved_plug.

    routed_attr_specs lists the routed attributes: stretch, twist and the
    animation effects that are on. Jnt Scale isn't one of them. The mode
    isn't either, so switching one tail never switches another.

    cleanup_ctrlall runs at the start of every build. It removes what the
    settings no longer need, and everything when the Main Controller is
    off. The ALL TAILS values stay across rebuilds, and so does whatever a
    tail outside the build still reads. It goes by whole
    names (all_dial_names, all_condition_nodes, _flagged_parts), because
    other rigging can keep an 'all_fingers' or a 'hand_override' on the same
    cog, or have a 'hand_override_condition' in the scene.

    Every build puts its tails on Base (switch_to_base). The ALL TAILS values
    and keys are copied to the attributes of a tail that was on Cog, so it
    doesn't move.

    cog_layout gives the order of the sections, with the tails in RIGPARTS
    order. Maya can't move an attribute, so rig_tail_layout makes them
    again at the end of the build when the order is wrong.

ADDING TO IT

    A new shared attribute: add it to routed_attr_specs, with the same range
    and default as on the base control, and connect whatever uses it through
    resolved_plug.

THINGS TO WATCH FOR

    A proxy keeps the name and labels it was made with.
    add_override_to_control sets them again, so a rebuild relabels a proxy
    made with other labels.

Functions:
    active: whether the Main Controller is built with these settings
    routed_attr_specs: the attributes that the cog shares
    all_dial_names: every ALL TAILS name a build can put on the cog
    all_condition_nodes: every condition node a build has made for some
        parts
    switch_to_base: put the tails of a build on Base
    add_dashboard_to_cog: add the ALL TAILS and INHERIT sections to the cog
    inherit_nice_name: the label of a tail's Inherit flag on the cog
    cog_layout: the cog's Rig Tail attributes, in channel-box order
    add_override_to_control: show a tail's Inherit flag on a control
    build_override_conditions: create or rewire a tail's condition nodes
    resolved_plug: the plug to read for a shared attribute
    ikfk_driver: the plug to read for a tail's mode
    cleanup_ctrlall: remove what the settings no longer need
    all_attr, condition_node: the names of the attributes and nodes
'''

import maya.cmds as cmds
from logger_config import logger_setup
import rig_tail_constants as rt_constants
import rig_tail_naming as rt_naming
import rig_tail_maya as rt_maya
import re

logger = logger_setup(__name__)

# NAMES ================================================================

def active():
    '''
    Whether the Main Controller is built: MAIN_CONTROLLER is on and
    RIGPARTS has two or more parts, since a single tail has nothing to
    share. Worked out here and not in rig_tail_constants, so that a
    constants module that was never reloaded can't break the build.
    '''
    return rt_constants.MAIN_CONTROLLER and len(rt_constants.RIGPARTS) >= 2

def all_attr(attr):
    '''Name of a routed attribute's ALL TAILS copy on the cog.'''
    return f'{rt_constants.ALL_PREFIX}{attr}'

def condition_node(rigname, attr):
    '''Name of the condition node for one tail's routed attribute.'''
    return f'{rigname}_{attr}_override_{rt_constants.COND}'


# ATTRIBUTE SPECS ======================================================

def routed_attr_specs(fk, ik, effects=None):
    '''
    The attributes routed through the Main Controller, under the same settings
    that make them on the base control. Each entry is (attr, addAttr
    kwargs), and must match the definitions in
    rig_tail_stretch.add_stretch_attributes_to_basectrl,
    rig_tail_connect.add_twist_attributes_to_basectrl and
    rig_tail_anim.add_anim_attributes_to_basectrl. The IKFK mode and the
    JNT SCALE attributes are left out, because each tail decides those alone.

    Arguments
        fk (bool): FK is being built
        ik (bool): IK is being built
        effects (dict): The effects that are on; None for the settings

    Return
        list: [(attr, kwargs), ...] for the settings given
    '''
    effects = rt_constants.EFFECTS if effects is None else effects
    specs = list()
    if effects['stretchy']:
        specs += [
            ('stretch', dict(at='float', dv=0, min=-10, max=10)),
            ('squash', dict(at='float', dv=0, min=-10, max=10)),
            ('preserveVolume', dict(at='float', dv=1, min=0, max=1)),
        ]
    # twist, roll and offset drive the IK spline handle and the FK set
    # driven keys (rig_tail_fk.connect_twist_roll), so they are routed
    # whenever either mode is built
    if fk or ik:
        specs += [(atr, dict(at='float', dv=0))
                  for atr in ('twist', 'roll', 'offset')]
    if effects['wave']:
        specs += [(f'wave{axis}', dict(at='float', dv=0, min=-10, max=10))
                  for axis in 'XYZ']
        specs += [
            ('wave_frequency', dict(at='float', dv=2, min=0.1, max=5)),
            ('wave_speed', dict(at='float', dv=3, min=0, max=10)),
            ('wave_falloff', dict(at='float', dv=1, min=0.1, max=10)),
        ]
    if effects['curl']:
        specs += [(f'curl{axis}', dict(at='float', dv=0, min=-10, max=10))
                  for axis in 'XYZ']
        specs += [('curl_falloff', dict(at='float', dv=3.0, min=0.1, max=10))]
    if effects['noise']:
        specs += [
            ('noise', dict(at='float', dv=0, min=-10, max=10)),
            ('noise_frequency', dict(at='float', dv=1, min=0.1, max=5)),
            ('noise_speed', dict(at='float', dv=3, min=0, max=10)),
        ]
    if effects['loop']:
        # Deferred import: rig_tail_anim imports this module at its top
        import rig_tail_anim as rt_anim
        specs += [
            ('loop', dict(at='bool', dv=0)),
            ('loop_frame', dict(at='long', dv=rt_anim.LOOP_FRAME_DEFAULT, min=1)),
        ]
    return specs


def _all_dials():
    '''Every attribute a build can route, whether or not its effect is on.'''
    every = dict.fromkeys(rt_constants.EFFECTS, True)
    return [attr for attr, _ in routed_attr_specs(True, True, every)]


def all_dial_names():
    '''
    The ALL TAILS attributes a build can put on the cog, whether their
    effects are on now or not.

    Return
        set: attribute long names
    '''
    return {all_attr(attr) for attr in _all_dials()}


def all_condition_nodes(parts):
    '''
    The condition nodes in the scene that a build has made for some parts,
    whichever effects are on now. They are found by whole name, so that a
    condition of other rigging is never taken for one.

    Arguments
        parts (iterable): Rig part names

    Return
        set: node names
    '''
    names = [condition_node(rigname, attr) for rigname in parts for attr in _all_dials()]
    return set(cmds.ls(names, type='condition') or []) if names else set()


# BUILD ================================================================

def inherit_nice_name(rigname):
    '''Nice name of a tail's Inherit flag on the cog ('C Tail Inherit').'''
    words = re.sub(r'[-_\s]+', ' ', rigname).title()
    return f'{words} {rt_constants.INHERIT_NICE}'


def switch_to_base():
    '''
    Switch the tails of this build that are on Cog to Base. The ALL TAILS
    values and keys are copied to their own attributes first
    (RigPart.set_inherit), so nothing moves.

    A flag with keys is animation, and keeps them. A tail that can't be
    switched stays on Cog, with a warning.

    It also runs in a build that turns the Main Controller off, which
    deletes the flags and ALL TAILS. A tail on Cog then keeps the values it
    shows, as in any other build.

    Runs before rig_tail_keep sets the attributes aside, while they still have
    their values and the condition nodes are there to read.
    '''
    import rig_tail_cache as rt_cache
    import rig_tail_meta as rt_meta

    for rigname in rt_cache.active_parts():
        rig = rt_meta.find_rig(rigname, '')
        if rig is None or not rig.inherits() \
                or rt_meta.animated(rig.inherit_plug())[1]:
            continue
        try:
            rig.set_inherit(False)
            logger.info(f'{rigname}: Inherit switched from Cog to Base')
        except ValueError as error:
            logger.warning(f'{error}. It stays on Cog')


def add_dashboard_to_cog(cog_ctrl, fk, ik):
    '''
    Add the ALL TAILS and INHERIT sections to the cog control. Runs in the
    setup phase (connect_cog), after each tail's IKFK switch, so the
    channel box lists the IKFK switches, then the ALL TAILS attributes, then
    the Inherit flags. An attribute that is already there keeps its value
    and gets its label again; a missing one is added.

    Arguments
        cog_ctrl (str): Cog control
        fk (bool): FK is being built
        ik (bool): IK is being built
    '''
    logger.debug(f"Add main controller dashboard to '{cog_ctrl}'")

    # ALL TAILS section: one real copy of every routed attribute. Maya makes
    # the nice names ('all_wave_frequency' becomes 'All Wave Frequency')
    rt_maya.add_attribute_enum(cog_ctrl, rt_constants.ALL_DIVIDER[0],
                              rt_constants.ALL_DIVIDER[1], rt_constants.ALL_DIVIDER[2])
    for attr, kwargs in routed_attr_specs(fk, ik):
        rt_maya.ensure_attr(cog_ctrl, all_attr(attr), k=1, **kwargs)

    # INHERIT section: one flag per tail. Base, the default, takes the
    # tail's own base control values; Cog takes the ALL TAILS values
    rt_maya.add_attribute_enum(cog_ctrl, rt_constants.OVERRIDE_DIVIDER[0],
                              rt_constants.OVERRIDE_DIVIDER[1],
                              rt_constants.OVERRIDE_DIVIDER[2])
    for rigname in rt_constants.RIGPARTS:
        ln = rt_naming.fstr(rigname, rt_constants.OVERRIDE)
        rt_maya.add_attribute_enum(cog_ctrl, ln, inherit_nice_name(rigname),
                                  rt_constants.OVERRIDE_ENUM,
                                  rt_constants.OVERRIDE_DEFAULT)

def cog_layout(fk, ik):
    '''The cog's Rig Tail attributes, in the order the channel box should list them.'''
    out = []
    if ik:
        out.append(rt_constants.TAIL_IKFK_DIVIDER[0])
        out += [rt_naming.fstr(r, rt_constants.IKFK) for r in rt_constants.RIGPARTS]
    if active():
        out.append(rt_constants.ALL_DIVIDER[0])
        out += [all_attr(attr) for attr, _ in routed_attr_specs(fk, ik)]
        out.append(rt_constants.OVERRIDE_DIVIDER[0])
        out += [rt_naming.fstr(r, rt_constants.OVERRIDE) for r in rt_constants.RIGPARTS]
    return out


def add_override_to_control(rigname, control):
    '''
    Show the tail's Inherit flag on one of its controls, as a proxy of the
    real flag on the cog (like the IKFK switch proxy). It is named Attrs
    from, and sits under an INHERIT divider.

    Every control of the tail gets it, not only the base control: the flag
    decides whether the tail's attributes are live, and an animator holding an
    IK control couldn't see it otherwise. It comes first in the channel
    box, above the IKFK section.

    Arguments
        rigname (str): Name of rig component
        control (str): Control to show the flag on
    '''
    cog_ctrl = rt_naming.fstr('', rt_constants.COG_CTRL)
    override = rt_naming.fstr(rigname, rt_constants.OVERRIDE)
    rt_maya.add_attribute_enum(control, rt_constants.OVERRIDE_ALL_DIVIDER[0],
                              rt_constants.OVERRIDE_ALL_DIVIDER[1],
                              rt_constants.OVERRIDE_ALL_DIVIDER[2])
    rt_maya.add_attribute_enum(control, override, rt_constants.ATTRS_FROM_NICE,
                              pxy=f'{cog_ctrl}.{override}')
    # A proxy keeps the nice name and enum labels it was made with, even
    # after its master is relabeled, so it gets them again here
    if cmds.attributeQuery(override, n=control, ex=1):
        cmds.addAttr(f'{control}.{override}', e=1, nn=rt_constants.ATTRS_FROM_NICE,
                     en=rt_constants.OVERRIDE_ENUM)

def build_override_conditions(rigname, fk, ik):
    '''
    Create or rewire the tail's condition nodes, one per routed attribute. Each
    switches between two values and never blends them:

        firstTerm     = cog.{rigname}_override   (1 is Base)
        colorIfTrueR  = the tail's own value     (base control attribute)
        colorIfFalseR = cog.all_{attr}
        outColorR     -> whatever reads the attribute

    Nodes and connections that are already there are reused, so a light
    rebuild only rewires what the cleanup disconnected.

    Runs in the setup phase (connect_basectrl), once the base control and
    cog attributes exist and before the connect phase reads
    resolved_plug().

    Arguments
        rigname (str): Name of rig component
        fk (bool): FK is being built
        ik (bool): IK is being built
    '''
    logger.debug(f'{rigname}: Build override conditions')
    cog_ctrl = rt_naming.fstr('', rt_constants.COG_CTRL)
    basectrl = rt_naming.fstr(rigname, rt_constants.BASECTRL)
    override_plug = f'{cog_ctrl}.{rt_naming.fstr(rigname, rt_constants.OVERRIDE)}'

    for attr, _ in routed_attr_specs(fk, ik):
        cond = condition_node(rigname, attr)
        if not cmds.objExists(cond):
            rt_maya.create_node('condition', cond)
        cmds.setAttr(f'{cond}.operation', 0)  # equal
        cmds.setAttr(f'{cond}.secondTerm', 1)
        rt_maya.ensure_connect(override_plug, f'{cond}.firstTerm')
        rt_maya.ensure_connect(f'{basectrl}.{attr}', f'{cond}.colorIfTrueR')
        rt_maya.ensure_connect(f'{cog_ctrl}.{all_attr(attr)}', f'{cond}.colorIfFalseR')


# RESOLVED PLUGS =======================================================

def resolved_plug(rigname, attr):
    '''
    The plug to read for a routed attribute: the condition node's output when
    the Main Controller built one, the base control's attribute otherwise.
    It checks this itself, so everything that reads an attribute (the stretch
    remaps, the spline handle, the effect expressions) calls it in every
    build, and a build without the Main Controller connects straight to
    the base control.

    Arguments
        rigname (str): Name of rig component
        attr (str): Routed attribute name, such as 'stretch' or 'waveX'

    Return
        str: the plug to connect from
    '''
    cond = condition_node(rigname, attr)
    if active() and cmds.objExists(cond):
        return f'{cond}.outColorR'
    return f'{rt_naming.fstr(rigname, rt_constants.BASECTRL)}.{attr}'

def ikfk_driver(rigname):
    '''
    The plug that drives the tail's IKFK mode set driven keys: its own
    switch on the cog, with or without the Main Controller, since the
    Inherit flag routes only attributes.

    Arguments
        rigname (str): Name of rig component

    Return
        str: Driver plug for setup_switch_fk/ik/upvec
    '''
    cog_ctrl = rt_naming.fstr('', rt_constants.COG_CTRL)
    return f'{cog_ctrl}.{rt_naming.fstr(rigname, rt_constants.IKFK)}'


def _source(plug):
    src = cmds.listConnections(plug, s=1, d=0, p=1) or []
    return src[0] if src else None


# CLEANUP ==============================================================

def _flagged_parts(cog_ctrl):
    '''
    The rig parts whose Inherit flag may be on the cog: the listed ones,
    the built ones, and any whose flag is still there after its rig was
    deleted by hand. Such a flag is recognized by its labels, so another
    tool's '_override' attribute is left alone.

    Arguments
        cog_ctrl (str): Cog control

    Return
        set: rig part names
    '''
    import rig_tail_cache as rt_cache

    parts = set(rt_constants.RIGPARTS) | set(rt_cache.built_parts())
    if not cmds.objExists(cog_ctrl):
        return parts
    for attr in cmds.listAttr(cog_ctrl, ud=1) or []:
        rigname = rt_naming.get_rigname(attr, rt_constants.OVERRIDE)
        if rigname and cmds.attributeQuery(attr, n=cog_ctrl, enum=1) \
                and cmds.attributeQuery(attr, n=cog_ctrl, listEnum=1)[0] \
                == rt_constants.OVERRIDE_ENUM:
            parts.add(rigname)
    return parts


def cleanup_ctrlall(fk, ik):
    '''
    Remove what the Main Controller settings no longer need, before a
    rebuild. cleanup_rig calls it in every build.

    With the Main Controller off (MAIN_CONTROLLER off, or fewer than two
    parts in RIGPARTS), every attribute and condition node it made goes.
    With it on, only the pieces nothing uses go: those of parts no longer
    built, and of attributes whose settings are off. The rest is kept, so the
    ALL TAILS values and the keys of each Inherit flag survive the rebuild,
    and the connect phase adds and rewires only what is missing.

    A part this build leaves standing (rt_cache.standing_parts) reads its
    attributes through its condition nodes. Those stay whatever the settings
    are, with the flag and the ALL TAILS values they read.

    Condition nodes are disconnected before they are deleted
    (rt_maya.remove_nodes), so one that an effect expression still reads
    can't take the expressions with it.

    Arguments
        fk (bool): FK is being built
        ik (bool): IK is being built
    '''
    import rig_tail_cache as rt_cache

    act = active()
    logger.debug(f'Cleanup main controller dashboard (active={act})')
    cog_ctrl = rt_naming.fstr('', rt_constants.COG_CTRL)
    rebuilt = set(rt_cache.active_parts())
    standing = rt_cache.standing_parts()

    # Condition nodes: keep the set the current build will rewire, and the
    # ones a standing part reads
    standing_nodes = all_condition_nodes(standing)
    expected_nodes = set(standing_nodes)
    if act:
        attrs = [attr for attr, _ in routed_attr_specs(fk, ik)]
        expected_nodes |= {condition_node(rigname, attr)
                           for rigname in rt_constants.RIGPARTS for attr in attrs}
    # One disconnect pass and one delete for every unused condition.
    # rt_maya.remove_nodes disconnects first, like remove(), so a condition
    # that an effect expression still reads can't take it with it
    rt_maya.remove_nodes(sorted(all_condition_nodes(_flagged_parts(cog_ctrl))
                                - expected_nodes))

    # The controls' Attrs from proxies, before their masters on the cog, so
    # that no proxy is left pointing at a deleted master. With the Main
    # Controller off, all of them go. With it on, only an
    # 'override_divider' goes: that one labels the cog's section, and
    # controls use 'override_all_divider'. Only the parts being rebuilt: a
    # standing part's controls keep theirs.
    for control in cmds.ls(f'*_{rt_constants.CTRL}', type='transform') or []:
        # The cog matches the pattern and holds the masters, and
        # 'override_divider' is its own INHERIT divider. Removed from the
        # cog, it would come back at the bottom on the next rebuild, under
        # the flags it labels
        if control == cog_ctrl:
            continue
        held = set(cmds.listAttr(control, ud=1) or [])
        # Every control of a tail has the flag, so the flags a control has
        # say which tail it belongs to. A control named outside the
        # templates is still found
        flags = {rt_naming.fstr(rigname, rt_constants.OVERRIDE)
                 for rigname in rebuilt} & held
        if not flags:
            continue
        stale = {rt_constants.OVERRIDE_DIVIDER[0]}
        if not act:
            stale |= flags | {rt_constants.OVERRIDE_ALL_DIVIDER[0]}
        for attr in stale & held:
            rt_maya.remove_attribute(control, attr)

    if not cmds.objExists(cog_ctrl):
        return

    # Cog attributes: ALL TAILS values, dividers, Inherit flags. Remove
    # every one the current build doesn't expect, and nothing that only
    # looks like one
    expected_attrs = set()
    if act:
        expected_attrs = {all_attr(attr)
                          for attr, _ in routed_attr_specs(fk, ik)}
        expected_attrs |= {rt_constants.ALL_DIVIDER[0],
                           rt_constants.OVERRIDE_DIVIDER[0]}
        for rigname in rt_constants.RIGPARTS:
            expected_attrs.add(rt_naming.fstr(rigname, rt_constants.OVERRIDE))
    for node in standing_nodes:
        for term in ('firstTerm', 'colorIfFalseR'):
            source = _source(f'{node}.{term}')
            if source:
                expected_attrs.add(source.split('.', 1)[1])
    if standing_nodes:
        expected_attrs |= {rt_constants.ALL_DIVIDER[0],
                           rt_constants.OVERRIDE_DIVIDER[0]}
    made = all_dial_names() | {rt_constants.ALL_DIVIDER[0],
                               rt_constants.OVERRIDE_DIVIDER[0],
                               rt_constants.OVERRIDE_ALL_DIVIDER[0]}
    for rigname in _flagged_parts(cog_ctrl):
        made.add(rt_naming.fstr(rigname, rt_constants.OVERRIDE))
    for attr in cmds.listAttr(cog_ctrl, ud=1) or []:
        if attr in made and attr not in expected_attrs:
            rt_maya.remove_attribute(cog_ctrl, attr)
