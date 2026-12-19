'''
rig_tail_ctrlall.py
author: Daisy Jane @gnitemouse

Main Controller dashboard for rigs with multiple tails.

Built during the connect phase of the build when MAIN_CONTROLLER is on
and RIGPARTS has two or more parts. The cog control becomes a dashboard:

  ALL TAILS section: one 'all_*' copy on the cog of every routed dial
    (STRETCH, TWIST, ANIMATION). JNT SCALE stays per-tail.
  INHERIT section: one '{rigname}_override' flag per tail, shown as
    '{Rigname} Inherit' and naming the control whose dials count. Cog
    (default) makes the tail take the ALL TAILS values; Base makes it use
    its own base control's. Every control carrying the routed dials shows
    the flag as an 'Inherit' proxy of the cog master, under an ALL TAILS
    divider, matching the convention that global truth lives on the cog
    (like the per-tail IKFK switches).

The flag routes dials only, never the mode: each tail's mode is its own
switch, so switching one tail never switches another. Builds before v1.1
also routed the mode through the flag (an ALL IKFK switch on the cog and a
hidden '{rigname}_ikfk_resolved' driver); retire_all_ikfk takes that out
of an older scene on its next build, carrying each tail's mode, keys
included, onto its own switch.

Routing is one condition node per tail per dial
('{rigname}_{attr}_override_condition'): firstTerm reads the flag,
colorIfTrueR the tail's own value, colorIfFalseR the ALL TAILS value, and
outColorR feeds whatever consumed the basectrl attribute before (remap
nodes, spline handle, FX expressions).

Consumers read resolved_plug(), which returns the plain basectrl plug when
the dashboard is off, so a single-tail build wires as though this module
did not exist. cleanup_ctrlall (from cleanup_rig) removes stale pieces
every build and strips all dashboard attributes when the option is off,
while keeping ALL TAILS values and Inherit choices across rebuilds.

Maya lists dynamic attributes in the order they were made and cannot move
one, so a cog built up over several builds lists its sections out of
order. lift_cog_layout lays the cog's Rig Tail sections down again, values
and connections kept, whenever no control is left proxying them: after
Remove Rig, or a Force Rebuild with no part excluded.

Functions:
    active: is the dashboard enabled for the current settings
    routed_attr_specs: the attributes routed through the dashboard
    add_dashboard_to_cog: add the ALL TAILS and INHERIT sections to the cog
    order_all_section: keep the ALL TAILS values in their intended order
    lift_cog_layout, restore_attrs: lay the cog's sections down in order
    add_override_to_control: proxy a tail's Inherit flag onto a control
    build_override_conditions: create/rewire a tail's override conditions
    resolved_plug: source plug a consumer reads for a routed attribute
    ikfk_driver: driver plug for a tail's IKFK mode SDKs
    retire_all_ikfk: take the pre-v1.1 mode routing out of a scene
    cleanup_ctrlall: remove stale or all dashboard nodes and attributes
    all_attr, condition_node: attribute and node name helpers
'''

import maya.cmds as cmds
from logger_config import logger_setup
import rig_tail_constants as rt_constants
import rig_tail_naming as rt_naming
import rig_tail_maya as rt_maya
import rig_tail_meta as rt_meta
import re

logger = logger_setup(__name__)

# NAMES ================================================================

def active():
    '''
    Whether the dashboard should be built: MAIN_CONTROLLER is on and
    RIGPARTS holds two or more parts, since a single tail has nothing to
    centralize. Computed here rather than in rig_tail_constants so a
    never-reloaded constants module cannot break the build.
    '''
    return rt_constants.MAIN_CONTROLLER and len(rt_constants.RIGPARTS) >= 2

def all_attr(attr):
    '''Name of the ALL copy of a routed attribute on the cog.'''
    return f'{rt_constants.ALL_PREFIX}{attr}'

def condition_node(rigname, attr):
    '''Name of the override condition for one tail's routed attribute.'''
    return f'{rigname}_{attr}_override_{rt_constants.COND}'


# ATTRIBUTE SPECS ======================================================

def routed_attr_specs(fk, ik):
    '''
    Specs of the attributes routed through the dashboard, honoring the
    same gates that create them on the basectrl. Each entry is
    (attr, addAttr kwargs) and MUST mirror the definitions in
    rig_tail_stretch.add_stretch_attributes_to_basectrl,
    rig_tail_connect.add_twist_attributes_to_basectrl and
    rig_tail_anim.add_anim_attributes_to_basectrl. The IKFK mode and the
    JNT SCALE attributes are deliberately left out: each tail decides
    those alone.

    Arguments
        fk (bool): FK is being built
        ik (bool): IK is being built

    Return
        list: [(attr, kwargs), ...] for the active build options
    '''
    specs = list()
    if rt_constants.EFFECTS['stretchy']:
        specs += [
            ('stretch', dict(at='float', dv=0, min=-10, max=10)),
            ('squash', dict(at='float', dv=0, min=-10, max=10)),
            ('preserveVolume', dict(at='float', dv=1, min=0, max=1)),
        ]
    # twist/roll/offset drive the IK spline handle AND the FK SDK network
    # (rig_tail_fk.connect_twist_roll), so they are routed whenever either
    # mode is built - gating them on ik alone left an FK-only rig with
    # basectrl attributes the ALL section could not reach, and left a
    # dual-mode rig's ALL values doing nothing while it sat in FK mode.
    if fk or ik:
        specs += [(atr, dict(at='float', dv=0))
                  for atr in ('twist', 'roll', 'offset')]
    if rt_constants.EFFECTS['wave']:
        specs += [(f'wave{axis}', dict(at='float', dv=0, min=-10, max=10))
                  for axis in 'XYZ']
        specs += [
            ('wave_frequency', dict(at='float', dv=2, min=0.1, max=5)),
            ('wave_speed', dict(at='float', dv=3, min=0, max=10)),
            ('wave_falloff', dict(at='float', dv=1, min=0.1, max=10)),
        ]
    if rt_constants.EFFECTS['curl']:
        specs += [(f'curl{axis}', dict(at='float', dv=0, min=-10, max=10))
                  for axis in 'XYZ']
        specs += [('curl_falloff', dict(at='float', dv=3.0, min=0.1, max=10))]
    if rt_constants.EFFECTS['noise']:
        specs += [
            ('noise', dict(at='float', dv=0, min=-10, max=10)),
            ('noise_frequency', dict(at='float', dv=1, min=0.1, max=5)),
            ('noise_speed', dict(at='float', dv=3, min=0, max=10)),
        ]
    if rt_constants.EFFECTS['loop']:
        # Deferred import: rig_tail_anim imports this module at its top
        import rig_tail_anim as rt_anim
        specs += [
            ('loop', dict(at='bool', dv=0)),
            ('loop_frame', dict(at='long', dv=rt_anim.LOOP_FRAME_DEFAULT, min=1)),
        ]
    return specs


# BUILD ================================================================

def inherit_nice_name(rigname):
    '''Nice name of a tail's Inherit flag on the cog ('C Tail Inherit').'''
    words = re.sub(r'[-_\s]+', ' ', rigname).title()
    return f'{words} {rt_constants.INHERIT_NICE}'


def add_dashboard_to_cog(cog_ctrl, fk, ik):
    '''
    Add the ALL TAILS and INHERIT sections to the cog control.
    Runs in the setup phase (connect_cog), after the per-tail IKFK
    switches, so the channel box reads: IKFK switches, ALL TAILS values,
    Inherit flags. Existing attributes are kept (values survive a
    rebuild) and relabeled in place; missing ones are added.

    Arguments
        cog_ctrl (str): Cog control
        fk (bool): FK is being built
        ik (bool): IK is being built
    '''
    logger.debug(f"Add main controller dashboard to '{cog_ctrl}'")

    # ALL TAILS section: one real copy of every routed dial. Nice names
    # are left to Maya ('all_wave_frequency' -> 'All Wave Frequency').
    rt_maya.add_attribute_enum(cog_ctrl, rt_constants.ALL_DIVIDER[0],
                              rt_constants.ALL_DIVIDER[1], rt_constants.ALL_DIVIDER[2])
    order_all_section(cog_ctrl, routed_attr_specs(fk, ik))

    # INHERIT section: per-tail flags. Cog (default) takes the ALL TAILS
    # values; Base the tail's own base control values.
    rt_maya.add_attribute_enum(cog_ctrl, rt_constants.OVERRIDE_DIVIDER[0],
                              rt_constants.OVERRIDE_DIVIDER[1],
                              rt_constants.OVERRIDE_DIVIDER[2])
    for rigname in rt_constants.RIGPARTS:
        ln = rt_naming.fstr(rigname, rt_constants.OVERRIDE)
        rt_maya.add_attribute_enum(cog_ctrl, ln, inherit_nice_name(rigname),
                                  rt_constants.OVERRIDE_ENUM, 0)

def order_all_section(cog_ctrl, specs):
    '''
    Put the ALL TAILS values in routed_attr_specs order, whatever order an
    earlier build left them in.

    The channel box orders dynamic attributes by CREATION, and there is no
    command to move one. So an attribute a later build adds - Stretch on a
    rig first built with Stretchy off, say - lands under everything already
    there, and stays under it for good. Adding the missing ones is not
    enough; the section has to be laid down again in one pass.

    Safe to delete and re-add because nothing proxies the ALL TAILS values:
    their values, keys and connections are carried across (lift_attrs).
    The per-tail switches and Inherit flags are proxied by every control,
    and are laid down again only when no control is left (lift_cog_layout).

    Arguments
        cog_ctrl (str): Cog control
        specs (list): [(attr, addAttr kwargs), ...] in the wanted order
    '''
    wanted = [(all_attr(attr), kwargs) for attr, kwargs in specs]
    names = [ln for ln, _ in wanted]
    present = [a for a in cmds.listAttr(cog_ctrl, ud=1) or [] if a in names]

    # Every one of them there, in order, is the only case that needs no
    # work. A missing one cannot simply be added: it would land at the
    # bottom whatever its place in the section, which is the disorder
    # this exists to undo.
    if present == names:
        return

    logger.debug(f"'{cog_ctrl}': laying the ALL TAILS section down in order")
    held = lift_attrs(cog_ctrl, present)
    for ln, kwargs in wanted:
        cmds.addAttr(cog_ctrl, ln=ln, k=1, **kwargs)
    restore_attrs(cog_ctrl, held)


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


def lift_cog_layout(cog_ctrl, fk, ik):
    '''
    Take the cog's Rig Tail sections (TAIL IKFK, ALL TAILS, INHERIT) off
    it when they list out of order and nothing stands in the way, so the
    build that follows makes them again in order. Call before the cog's
    attributes are added, and hand the result to restore_attrs after.

    In the way is a proxy of any of them on a control: deleting a proxy's
    master breaks the proxy for good, and a light rebuild keeps its
    controls. After Remove Rig, or a Force Rebuild with no part excluded,
    every control has been deleted by the time this runs. Attributes Rig
    Tail did not make keep their places, above the sections laid down.

    Arguments
        cog_ctrl (str): Cog control
        fk (bool): FK is being built
        ik (bool): IK is being built

    Return
        list: state for restore_attrs; [] when nothing was lifted
    '''
    if not cmds.objExists(cog_ctrl):
        return []
    wanted = cog_layout(fk, ik)
    present = [a for a in cmds.listAttr(cog_ctrl, ud=1) or [] if a in wanted]
    if present == wanted or not present:
        return []
    for attr in present:
        for dst in cmds.listConnections(f'{cog_ctrl}.{attr}', s=0, d=1, p=1) or []:
            if _is_proxy(dst):
                logger.debug(f"'{cog_ctrl}' sections stay where they are: "
                             f"'{dst}' proxies '{attr}'")
                return []
    logger.info(f"'{cog_ctrl}': laying its TAIL IKFK, ALL TAILS and INHERIT "
                f"sections down in order")
    return lift_attrs(cog_ctrl, present)


def _is_proxy(plug):
    # A proxy is always dynamic; querying a static plug (a condition's
    # firstTerm) prints an error even when caught
    node, _, attr = plug.partition('.')
    if attr not in (cmds.listAttr(node, ud=True) or []):
        return False
    try:
        return bool(cmds.addAttr(plug, q=True, usedAsProxy=True))
    except RuntimeError:
        return False


def lift_attrs(node, attrs):
    '''
    Delete dynamic attributes, keeping what restore_attrs needs to give
    them back their state once they are made again: the value and every
    connection in and out. Keys survive because an animCurve outlives the
    plug it drove; it is connected again.

    Return
        list: [(attr, value, sources, destinations)]
    '''
    held = []
    for attr in attrs:
        plug = f'{node}.{attr}'
        if not cmds.attributeQuery(attr, n=node, ex=1):
            continue
        sources = cmds.listConnections(plug, s=1, d=0, p=1) or []
        dests = cmds.listConnections(plug, s=0, d=1, p=1) or []
        value = cmds.getAttr(plug)
        for dst in dests:
            cmds.disconnectAttr(plug, dst)
        rt_maya.remove_attribute(node, attr)
        held.append((attr, value, sources[:1], dests))
    return held


def restore_attrs(node, held, fresh=()):
    '''
    Give attributes made again the state lift_attrs kept. The attributes
    in fresh keep the value the build has just given them; their
    connections come back all the same.
    '''
    for attr, value, sources, dests in held:
        plug = f'{node}.{attr}'
        if not cmds.attributeQuery(attr, n=node, ex=1):
            logger.warning(f"'{plug}' was not made again; its connections "
                           f"are dropped")
            continue
        if attr not in fresh and not cmds.getAttr(plug, lock=True):
            rt_maya.set_attr_value(plug, value)
        for src in sources:
            if cmds.objExists(src):
                rt_maya.ensure_connect(src, plug)
        for dst in dests:
            if cmds.objExists(dst):
                rt_maya.ensure_connect(plug, dst)


def add_override_to_control(rigname, control):
    '''
    Show the tail's Inherit flag on one of its controls as a proxy of the
    real flag on the cog (same direction as the IKFK switch proxy), under
    an ALL TAILS divider: the section on the cog it inherits from.

    Added to every control that carries the routed dials, not just the
    basectrl: the flag decides whether those dials are live, and an
    animator holding an IK control could not see it from there.
    It leads the channel box, above the IKFK section.

    Arguments
        rigname (str): Name of rig component
        control (str): Control to show the flag on
    '''
    cog_ctrl = rt_naming.fstr('', rt_constants.COG_CTRL)
    override = rt_naming.fstr(rigname, rt_constants.OVERRIDE)
    rt_maya.add_attribute_enum(control, rt_constants.OVERRIDE_ALL_DIVIDER[0],
                              rt_constants.OVERRIDE_ALL_DIVIDER[1],
                              rt_constants.OVERRIDE_ALL_DIVIDER[2])
    rt_maya.add_attribute_enum(control, override, rt_constants.INHERIT_NICE,
                              pxy=f'{cog_ctrl}.{override}')
    # A proxy keeps the nice name and enum labels it was made with,
    # whatever its master is renamed to since, so an older proxy is
    # relabeled here
    if cmds.attributeQuery(override, n=control, ex=1):
        cmds.addAttr(f'{control}.{override}', e=1, nn=rt_constants.INHERIT_NICE,
                     en=rt_constants.OVERRIDE_ENUM)

def build_override_conditions(rigname, fk, ik):
    '''
    Create/rewire the tail's override condition nodes: one per routed
    dial, hard 2-way switch (no partial blends).

        firstTerm    = cog.{rigname}_override   (== 1 -> Base)
        colorIfTrueR = the tail's own value     (basectrl attr)
        colorIfFalseR= cog.all_{attr}
        outColorR    -> the attribute's downstream consumer

    Idempotent: nodes and connections that already exist are reused, so
    a light rebuild only rewires what cleanup disconnected.

    Runs in the setup phase (connect_basectrl), after the basectrl and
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
    Plug consumers should read for a routed attribute: the override
    condition's output when the dashboard built one, otherwise the
    plain basectrl attribute. Self-gating, so every consumer (stretch
    remaps, spline handle, FX expressions) calls it unconditionally and
    a dashboard-off build wires straight to the basectrl.

    Arguments
        rigname (str): Name of rig component
        attr (str): Routed attribute name (e.g. 'stretch', 'waveX')

    Return
        str: Source plug for the attribute's consumers
    '''
    cond = condition_node(rigname, attr)
    if active() and cmds.objExists(cond):
        return f'{cond}.outColorR'
    return f'{rt_naming.fstr(rigname, rt_constants.BASECTRL)}.{attr}'

def ikfk_driver(rigname):
    '''
    Driver plug for the tail's IKFK mode SDKs: its own switch on the cog,
    with or without the dashboard, since the Inherit flag routes dials
    only.

    Arguments
        rigname (str): Name of rig component

    Return
        str: Driver plug for setup_switch_fk/ik/upvec
    '''
    cog_ctrl = rt_naming.fstr('', rt_constants.COG_CTRL)
    return f'{cog_ctrl}.{rt_naming.fstr(rigname, rt_constants.IKFK)}'


# RETIRING ALL IKFK ====================================================

def retire_all_ikfk(cog_ctrl, rebuilt):
    '''
    Take the pre-v1.1 mode routing out of a scene: the cog's ALL IKFK
    switch, each tail's IKFK override condition and its hidden resolved
    driver. Called from cleanup_ctrlall, before anything it reads is
    swept.

    Each tail keeps the mode it had: a tail whose flag read Cog ran on ALL
    IKFK, so ALL IKFK's value, or its keys, go onto the tail's own switch.
    A flag keyed to change over the shot is baked instead, the mode the
    tail had at every frame any of the three was keyed, stepped.

    An excluded part is not rebuilt, and its mode network still reads the
    resolved driver; that is kept, fed straight from the tail's own
    switch, until the part is next rebuilt.

    Arguments
        cog_ctrl (str): Cog control
        rebuilt (set): Parts this build rebuilds
    '''
    if not cmds.objExists(cog_ctrl):
        return
    suffix = f'_ikfk_override_{rt_constants.COND}'
    for cond in cmds.ls(f'*{suffix}', type='condition') or []:
        rigname = cond[:-len(suffix)]
        own = f'{cog_ctrl}.{rt_naming.fstr(rigname, rt_constants.IKFK)}'
        if not cmds.objExists(own):
            continue
        _carry_mode(rigname, cond, own)
        resolved = f'{cog_ctrl}.{rt_naming.fstr(rigname, rt_constants.IKFK_RESOLVED)}'
        if rigname not in rebuilt and cmds.objExists(resolved):
            cmds.connectAttr(own, resolved, f=1)
    all_ln = all_attr('ikfk')
    if cmds.attributeQuery(all_ln, n=cog_ctrl, ex=1):
        logger.info(f"'{cog_ctrl}': ALL IKFK retired; each tail's own IKFK "
                    f"switch decides its mode")
        rt_maya.remove_attribute(cog_ctrl, all_ln)


def _carry_mode(rigname, cond, own):
    '''Put on a tail's own switch the mode its IKFK condition gave it.'''
    flag = _source(f'{cond}.firstTerm')
    shared = _source(f'{cond}.colorIfFalseR')
    if flag is None or shared is None:
        return
    if _source(flag) is None:
        # One value for the whole shot
        if int(round(cmds.getAttr(flag))) == 1:
            return
        rt_meta.copy_channel(shared, own)
        return
    times = set()
    for plug in (flag, shared, own):
        times.update(cmds.keyframe(plug, q=1, tc=1) or [])
    modes = [(t, int(round(cmds.getAttr(f'{cond}.outColorR', time=t))))
             for t in sorted(times)]
    rt_meta.clear_channel(own)
    node, attr = own.split('.', 1)
    for t, mode in modes:
        cmds.setKeyframe(node, attribute=attr, t=t, v=mode, ott='step')
    logger.warning(f"{rigname}: its Inherit flag is keyed, so the mode it "
                   f"took from ALL IKFK was baked onto '{own}' "
                   f"({len(modes)} keys)")


def _source(plug):
    src = cmds.listConnections(plug, s=1, d=0, p=1) or []
    return src[0] if src else None


# CLEANUP ==============================================================

def cleanup_ctrlall(fk, ik):
    '''
    Remove dashboard leftovers before a rebuild; called from
    cleanup_rig every build. When the dashboard is off (option
    unchecked, or RIGPARTS dropped below 2) every dashboard attribute
    and condition node goes. When it is on, only stale pieces go:
    conditions/attrs of parts no longer in RIGPARTS, or of attributes
    whose effect/build gates turned off. Live pieces are kept so ALL
    TAILS values and per-tail Inherit choices survive the rebuild; the
    connect phase re-adds and re-wires them idempotently.

    Nodes are removed with rt_maya.remove (disconnect first), so a
    condition still referenced by an FX expression cannot cascade the
    delete through the expression web.

    Arguments
        fk (bool): FK is being built
        ik (bool): IK is being built
    '''
    import rig_tail_cache as rt_cache

    act = active()
    logger.debug(f'Cleanup main controller dashboard (active={act})')
    cog_ctrl = rt_naming.fstr('', rt_constants.COG_CTRL)
    rebuilt = set(rt_cache.active_parts())
    retire_all_ikfk(cog_ctrl, rebuilt)

    # Condition nodes: keep only the set the current build will rewire
    expected_nodes = set()
    if act:
        attrs = [attr for attr, _ in routed_attr_specs(fk, ik)]
        expected_nodes = {condition_node(rigname, attr)
                          for rigname in rt_constants.RIGPARTS for attr in attrs}
    # One disconnect pass and one delete for every stale condition
    # (rt_maya.remove_nodes keeps remove()'s disconnect-before-delete rule,
    # so a condition still referenced by an FX expression cannot cascade)
    rt_maya.remove_nodes([node for node
                         in cmds.ls(f'*_override_{rt_constants.COND}',
                                    type='condition') or []
                         if node not in expected_nodes])

    # Control Inherit attrs (before their cog masters, so a proxy is
    # not left pointing at a deleted master). When the dashboard is off
    # everything goes; when it is on, only the stale divider from the
    # old naming goes ('override_divider' now labels the cog section,
    # controls carry 'override_all_divider').
    # Every control carries the flag, not just the basectrl, and an
    # excluded part is not torn down and rebuilt - so the controls are
    # found by asking which of them holds the attribute rather than by
    # rebuilding the name of each set.
    for control in cmds.ls(f'*_{rt_constants.CTRL}', type='transform') or []:
        # The cog matches the pattern and holds the masters, and
        # 'override_divider' is its own INHERIT divider: swept from it, the
        # divider came back on every rebuild at the bottom of the cog,
        # under the flags it labels
        if control == cog_ctrl:
            continue
        held = set(cmds.listAttr(control, ud=1) or [])
        # Which tail's flag this control carries is what identifies it,
        # so a control named outside the templates is still swept
        flags = {rt_naming.fstr(rigname, rt_constants.OVERRIDE)
                 for rigname in rt_constants.RIGPARTS} & held
        if not flags:
            continue
        stale = {rt_constants.OVERRIDE_DIVIDER[0]}
        if not act:
            stale |= flags | {rt_constants.OVERRIDE_ALL_DIVIDER[0]}
        for attr in stale & held:
            rt_maya.remove_attribute(control, attr)

    if not cmds.objExists(cog_ctrl):
        return

    # Cog attributes: ALL TAILS values, dividers, Inherit flags, the old
    # resolved drivers. Sweep everything dashboard-shaped that the current
    # build does not expect.
    expected_attrs = set()
    if act:
        expected_attrs = {all_attr(attr)
                          for attr, _ in routed_attr_specs(fk, ik)}
        expected_attrs |= {rt_constants.ALL_DIVIDER[0],
                           rt_constants.OVERRIDE_DIVIDER[0]}
        for rigname in rt_constants.RIGPARTS:
            expected_attrs.add(rt_naming.fstr(rigname, rt_constants.OVERRIDE))
    # An excluded part's resolved driver feeds its untouched mode network
    # (retire_all_ikfk), with or without the dashboard
    for rigname in set(rt_constants.RIGPARTS) - rebuilt:
        expected_attrs.add(rt_naming.fstr(rigname, rt_constants.IKFK_RESOLVED))
    for attr in cmds.listAttr(cog_ctrl, ud=1) or []:
        dashboard = (attr.startswith(rt_constants.ALL_PREFIX)
                     or attr.endswith('_override')
                     or attr.endswith('_ikfk_resolved')
                     or attr in (rt_constants.ALL_DIVIDER[0],
                                 rt_constants.OVERRIDE_DIVIDER[0],
                                 rt_constants.OVERRIDE_ALL_DIVIDER[0]))
        if dashboard and attr not in expected_attrs:
            rt_maya.remove_attribute(cog_ctrl, attr)
