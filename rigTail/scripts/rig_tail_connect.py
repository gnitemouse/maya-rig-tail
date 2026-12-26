'''
# rig_tail_connect.py
author: Daisy Jane @gnitemouse

Connects the pieces of a build into a working rig: the hierarchy, the dials,
the mode switch, and the geometry.

This header is a guide to the module. It follows the connect phase step by
step, explains where the dials are and how a mode is switched, and ends with
how to add to it and what to watch for. For what the modes do, see Modes in
rig_tail_documentation.md.

USING IT

    A build uses this module in two phases:

        rig_tail_cleanup.setup_rig    calls connect_root, connect_cog and
                                      connect_basectrl, which make the dials
        rig_tail                      calls connect_rig_tail at the end

HOW THE CONNECT PHASE RUNS

    connect_rig_tail does steps 1 to 5 for each rig part:

    1. connect_fk and connect_ik parent the joints and controls into the
       rig and connect the mode switch.
    2. rig_tail_space adds the Space switch. The controls are at rest in
       their final places by now.
    3. rig_tail_matrix drives the BN joints.
    4. rig_tail_anim builds the effects, and connect_stretch connects the
       stretch dials.
    5. The geometry is bound to the BN joints.
    6. match_fk_to_ik_rest moves the FK joints onto the IK joints, so that
       a switch at rest doesn't move the tail.
    7. rig_tail_meta records the finished rig in its manifest.

WHERE THE DIALS ARE

    root control   visibility and display (rootctrl_attr_specs)
    cog control    the IKFK switch of each tail, and with Main Controller
                   the ALL TAILS dials and Inherit flags
    base control   stretch, twist and effect dials of its tail
    others         proxies of the dials of their tail

HOW A MODE IS SWITCHED

    1. constrain_spline_controls constrains each cluster to a control of
       SplineIK, IK and Float at once.
    2. setup_switch_ik keys the weights of those constraints on the switch,
       so only one of them counts. It keys the visibility too.
    3. setup_switch_fk does the same for the visibility of FK. The BN joints
       change between FK and IK in rig_tail_matrix, which reads the same
       switch.

ADDING TO IT

    A new dial on the base control: create it in connect_basectrl, at its
    place in the channel box. Add it to rig_tail_ctrlall.routed_attr_specs,
    so that ALL TAILS can drive it, and to the proxies in
    add_proxy_attributes_to_controls. Read it with
    rig_tail_ctrlall.resolved_plug.

    A new mode: every cluster needs a target for it in
    constrain_spline_controls, and a set of keys in setup_switch_ik.

THINGS TO WATCH FOR

    Never read a dial from the base control or the switch from the cog. The
    Main Controller can override both. rig_tail_ctrlall.resolved_plug and
    ikfk_driver return the plug to read.

    Maya can only add an attribute at the end of the channel box.
    enforce_attr_order deletes and adds attributes to change the order, so
    the caller has to connect them again.

    A light rebuild keeps the control groups but cuts what drives them, so
    the constraint of the last build is still under its group and does
    nothing. Constrain such a group through _constrain_group. Calling
    cmds.parentConstraint alone adds another constraint at every build.

    get_cached_controls_ik saves scene searches within one build. The cache
    is cleared at the start of each build.

Functions:
    Run:
        connect_rig_tail: the whole connect phase
        match_fk_to_ik_rest: move the FK rest pose onto the IK one
    Hierarchy:
        connect_root: parent the root and add its attributes
        connect_cog: parent the cog and add the switches
        connect_basectrl: parent a base control and add its dials
        connect_fk: connect the FK side of a part
        connect_ik: connect the IK side of a part
        connect_spline_fk: parent the FK curve
        connect_spline_ik: parent the spline handle, curves and controls
        connect_effects: connect the stretch, if it is on
        connect_stretch: connect the stretch and squash dials
    Attributes:
        rootctrl_attr_specs: the root control's attributes, in order
        enforce_attr_order: put a node's attributes in order
        add_ikfk_attributes_to_basectrl: a proxy of the switch
        add_twist_attributes_to_basectrl: the twist, roll and offset dials
        add_attributes_ikfk_switch: the switches on the cog
        add_switch_proxies_to_control: the Inherit and switch proxies
        add_proxy_attributes_to_controls: the dial proxies
        connect_twist_roll_ik: twist, roll and offset on the spline handle
    Switching:
        constrain_spline_controls: constrain each cluster to every mode
        weight_mid_to_its_place: how far mid follows bot and top
        setup_switch_fk: key the FK side on the switch
        setup_switch_ik: key the IK side on the switch
        setup_switch_upvec: key the up-vector controls on the switch
    Cache:
        cache_controls_ik: store the IK controls of a part
        get_cached_controls_ik: the stored IK controls
        clear_control_cache: forget them
'''

import maya.cmds as cmds
from logger_config import logger_setup

import rig_tail_constants as rt_constants
import rig_tail_control as rt_control
import rig_tail_curve as rt_curve
import rig_tail_naming as rt_naming
import rig_tail_maya as rt_maya
import rig_tail_cache as rt_cache
import rig_tail_joint as rt_joint
import rig_tail_matrix as rt_matrix
import rig_tail_ctrlall as rt_ctrlall
import rig_tail_mirror as rt_mirror
import rig_tail_stretch as rt_stretch
import rig_tail_anim as rt_anim
import rig_tail_fk as rt_fk
import rig_tail_meta as rt_meta
import rig_tail_space as rt_space
import re

logger = logger_setup(__name__)


# CONTROL CACHE ========================================================

_CONTROL_CACHE = {}

def cache_controls_ik(rigname):
    '''Store the IK controls of a part.'''
    if rigname not in _CONTROL_CACHE:
        _CONTROL_CACHE[rigname] = rt_control.get_controls_ik(rigname)
    return _CONTROL_CACHE[rigname]

def clear_control_cache():
    '''Forget the stored IK controls of every part.'''
    _CONTROL_CACHE.clear()

def get_cached_controls_ik(rigname):
    '''The stored IK controls.'''
    return cache_controls_ik(rigname)


# CONNECTIONS ==========================================================

def connect_rig_tail(fk, ik):
    '''Run the connect phase for every included rig part (see the header).'''
    logger.info('-----------------------------------------------------')
    logger.info('Connect Rig Components')

    clear_control_cache()

    parts = rt_cache.active_parts()
    for rigname in parts:
        # Parts without joints were skipped during setup and build
        if rigname not in rt_constants.JOINTS_BN:
            logger.warning(f"{rigname}: No joints set, skipping connect")
            continue
        # Step timings (rt_maya.timed) report on the build_timer's second
        # line, so a slow connect phase says which step it was slow in
        with rt_maya.timed('connect.fk'):
            connect_fk(rigname, fk, ik)
        with rt_maya.timed('connect.ik'):
            connect_ik(rigname, fk, ik)
        # Once every control is in its final hierarchy, at rest
        with rt_maya.timed('connect.spaces'):
            rt_space.build_spaces(rigname, fk, ik)
        with rt_maya.timed('connect.matrix'):
            rt_matrix.build_matrix_offset_network(rigname, fk, ik)
        with rt_maya.timed('connect.fx'):
            rt_anim.build_anim_effects(rigname, fk, ik)
            connect_effects(rigname, fk, ik)
        with rt_maya.timed('connect.bind'):
            rt_maya.bind_geometry(rigname)

    # One warning for all the parts whose mesh name didn't match, so the
    # geometry that wasn't bound can be found and renamed. With
    # BIND_GEOMETRY off nothing is bound at all, so a report on which
    # meshes were missed would be about a step that never runs.
    if rt_maya.bind_enabled():
        rt_maya.report_missing_geometry(parts)

    # Once everything is connected the IK spline has its final shape, and
    # the IK joints read their true rest. FK is matched onto it so the two
    # modes agree and the tail doesn't jump on a switch.
    # Timed on its own: it dirties and evaluates the whole scene, the one
    # step here whose cost depends on the whole scene rather than on this
    # rig.
    with rt_maya.timed('connect.match_rest'):
        match_fk_to_ik_rest(fk, ik)

    # Rig joints are driven by the rig, never keyed: make every joint
    # channel non-keyable, still shown in the channel box, so animators
    # can't key them by accident. Not locked, because a lock would break
    # the offsetParentMatrix, constraint and SDK connections that drive
    # the joints.
    with rt_maya.timed('connect.joint_channels'):
        rt_maya.finalize_joint_channels(keyable=False)

    # Color each skeleton by its type (BN_COLOR, IK_COLOR and FK_COLOR in
    # rig_tail_constants) so they can be told apart in the viewport.
    if rt_constants.COLOR_SKELETON:
        with rt_maya.timed('connect.color'):
            rt_maya.color_skeletons()

    # Last, once every node it records exists under its final name: the
    # manifest is how tools in an animator's scene find this rig without
    # the build session (rig_tail_meta)
    with rt_maya.timed('connect.manifest'):
        for rigname in parts:
            if rigname in rt_constants.JOINTS_BN:
                rt_meta.write_manifest(rigname, fk, ik)

    logger.debug('DONE Connected Rig Components')
    logger.debug('-----------------------------------------------------')

def match_fk_to_ik_rest(fk, ik):
    '''
    Snap each FK joint onto its IK joint, so FK and IK share one rest pose
    and the tail doesn't jump when the IKFK switch changes between them.

    Runs at the end of the build, from connect_rig_tail. The IK spline
    takes its final shape only once the IK system is fully connected, in
    particular once connect_driver_to_solver_curve's rest correction is
    connected. This is the first point where the IK joints read their true
    rest. An earlier read, even after a forced evaluation, gets the pose
    the raw solver gives the joints for a moment.

    The two rests still differ slightly: a curve with CVs at the joints
    passes near them rather than through them, so the IK joints end up a
    little off while FK sits on them exactly. That difference is what would
    jump. This would do nothing only if the solver curve were built to pass
    through the joints.

    The FK joint sits at the bottom of the variable FK SDK stack and the
    controls drive the groups above it, so moving the joint changes only
    the rest, and the controls still animate from there. Matched base to
    tip.

    Only runs when both systems are built; a single-mode build has no other
    mode to jump to.

    Arguments
        fk (bool): FK was built
        ik (bool): IK was built
    '''
    if not (fk and ik):
        return
    # The IK system is fully connected now, so a forced evaluation gives
    # the spline its final shape before it is read. Earlier in the build the
    # driver to solver network wasn't complete, and no evaluation could.
    cmds.dgdirty(allPlugs=True)
    # force_refresh resumes the viewport refresh that
    # build_performance_scope suspends, for a moment, so the evaluation
    # still happens when the build runs inside that scope
    rt_maya.force_refresh()
    for rigname in rt_cache.active_parts():
        fk_joints = rt_constants.JOINTS_FK.get(rigname, [])
        ik_joints = rt_constants.JOINTS_IK.get(rigname, [])
        if not fk_joints or not ik_joints or len(fk_joints) != len(ik_joints):
            continue
        logger.debug(f'{rigname}: Match FK rest to the settled IK rest')
        for fk_jnt, ik_jnt in zip(fk_joints, ik_joints):
            if cmds.objExists(fk_jnt) and cmds.objExists(ik_jnt):
                cmds.matchTransform(fk_jnt, ik_jnt, pos=True, rot=True)

def rootctrl_attr_specs(fk, ik, root_ctrl):
    '''
    The root control's visibility and display attributes, in channel box
    order.

    One ordered list is used for creating them, ordering them and setting
    their values after a build: geometry and controls shown, the rig's
    inner groups hidden, and the Export Geometry display override
    Unlocked.

    'Locators' is only included when the control already has it. It comes
    from another autorigger, and this rig builds no locators group.

    Arguments
        fk (bool): FK is being built
        ik (bool): IK is being built
        root_ctrl (str): the root control

    Return
        list: (ln, nn, group, value, en) per attribute, in order. group is
            None for attributes that drive nothing; value is None for
            dividers, which are locked; en is None for the 'Hide:Show'
            default.
    '''
    specs = [
        ('visibilityDivider', 'VISIBILITY', None, None, None),
        ('geo', 'Geometry', rt_naming.fstr('', rt_constants.GEOMETRY_GRP), 1, None),
        ('controls', 'Controls', rt_naming.fstr('', rt_constants.CONTROL_GRP), 1, None),
        ('rig_systems', 'Rig Systems',
         rt_naming.fstr('', rt_constants.RIG_SYSTEMS_GRP), 0, None),
        ('skeleton', 'Skeleton', rt_naming.fstr('', rt_constants.SKELETON_GRP), 0, None),
    ]
    if fk and ik:
        specs += [
            ('ik_skeleton', 'IK Skeleton',
             rt_naming.fstr('', rt_constants.SKELETON_GRP, rt_constants.TYPE_IK), 0, None),
            ('fk_skeleton', 'FK Skeleton',
             rt_naming.fstr('', rt_constants.SKELETON_GRP, rt_constants.TYPE_FK), 0, None),
        ]
    if cmds.attributeQuery('locators', n=root_ctrl, ex=1):
        specs.append(('locators', 'Locators', None, 0, None))
    specs += [
        # Clusters is a visibility toggle, so it belongs above the DISPLAY
        # divider; enforce_attr_order moves it on a rig where it was
        # created out of order.
        ('clusters', 'Clusters', rt_naming.fstr('', rt_constants.CLUSTERS_GRP), 0, None),
        ('dispDivider', 'DISPLAY', None, None, None),
    ]
    # export_geo is only created when there is a geometry group to drive. A
    # reorder must not delete an attribute that isn't put back.
    if cmds.objExists(rt_naming.fstr('', rt_constants.GEOMETRY_GRP)):
        specs.append(
            ('export_geo', 'Export Geometry', None, 0, 'Unlocked:Wireframe:Locked'))
    return specs


def enforce_attr_order(node, wanted):
    '''
    Make a node's dynamic attributes appear in the wanted order.

    Maya adds each new attribute at the end of the channel box and has no
    reorder command. Deleting and adding it again is the only way to move
    one.

    Only acts when the order is wrong, so a rebuild keeps the values. When
    it does act, the caller must add every attribute and its connections
    again.

    The attributes already there must be the exact start of the wanted
    order. The right relative order isn't enough, because a missing
    attribute is added at the end. With only 'geo' and 'controls' there,
    'visibilityDivider' would end up below them.

    Arguments
        node (str): Node holding the attributes
        wanted (list): attribute long names, in the wanted order

    Return
        bool: True if attributes were deleted and need adding again
    '''
    wanted_set = set(wanted)
    existing = [a for a in (cmds.listAttr(node, ud=True) or [])
                if a in wanted_set]
    if existing == wanted[:len(existing)]:
        return False
    logger.info(f"'{node}': rebuilding {len(existing)} attribute(s) to fix "
                f'channel box order')
    for attr in existing:
        rt_maya.remove_attribute(node, attr)
    return True


def connect_root(fk, ik):
    '''Parent the root and add its attributes.'''
    root_ctrl = rt_naming.fstr('', rt_constants.ROOT_CTRL)
    geometry_grp = rt_naming.fstr('', rt_constants.GEOMETRY_GRP)
    control_grp = rt_naming.fstr('', rt_constants.CONTROL_GRP)
    logger.debug(f'Connect root \'{root_ctrl}\'')
    rt_maya.parent_to(root_ctrl, control_grp)

    rootctrl_attrs = rootctrl_attr_specs(fk, ik, root_ctrl)
    enforce_attr_order(root_ctrl, [s[0] for s in rootctrl_attrs])

    for ln_attr, nn_attr, group, value, en in rootctrl_attrs:
        # export_geo is created here but connected further down, next to
        # the display override code it belongs to.
        if ln_attr == 'export_geo':
            continue
        rt_maya.add_attribute_enum(root_ctrl, ln_attr, nn_attr, en=en,
                                  dv=(0 if value is None else value))
        if group:
            if cmds.objExists(group):
                rt_maya.ensure_connect(f'{root_ctrl}.{ln_attr}', f'{group}.visibility')
            else:
                logger.warning(f'Group \'{group}\' does not exist, skipping visibility connection.')
        # Force the value, not just the default: a rebuild reuses the
        # existing attribute, which would otherwise keep whatever the
        # animator last set it to.
        if value is not None:
            rt_maya.set_attr_value(f'{root_ctrl}.{ln_attr}', value)

    if cmds.objExists(geometry_grp):
        rt_maya.add_attribute_enum(root_ctrl, ln='export_geo', nn='Export Geometry',
                           en='Unlocked:Wireframe:Locked', dv=0)
        # Some incoming scenes, from modeling or an autorigger, put the
        # geometry group in a display layer, such as 'disp_geo'. That layer
        # drives geometry.drawOverride, which turns overrideEnabled on, so
        # the export_geo block below is skipped. It also combines the
        # layer's own visibility with the mesh's, so root_ctrl.geo ->
        # geometry.v can't show it. Move the group back to the default
        # layer so the rig controls its own visibility and display type.
        # Rig Tail doesn't create this layer, so nothing of the rig's is
        # lost.
        member_layers = cmds.listConnections(
            geometry_grp, type='displayLayer', s=True, d=False) or []
        for layer in set(member_layers):
            if layer != 'defaultLayer':
                cmds.editDisplayLayerMembers('defaultLayer', geometry_grp,
                                             noRecurse=True)
                logger.info(
                    f"Removed '{geometry_grp}' from display layer '{layer}' so "
                    f"the root ctrl can drive geometry visibility/display.")
                break
        # Display overrides only change how the geometry looks: if
        # overrideEnabled is still locked or driven after the move above,
        # leave the existing setup in place instead of failing the build.
        if cmds.getAttr(f'{geometry_grp}.overrideEnabled', settable=True):
            cmds.setAttr(f'{geometry_grp}.overrideEnabled', 1)
            # Turning the override on uses whatever overrideVisibility the
            # group came in with. Scenes from modeling or an autorigger
            # sometimes leave it off, which hides all geometry once the
            # override is on. Set it visible; the Show/Hide toggle is on the
            # separate .visibility -> geometry.v channel.
            if cmds.getAttr(f'{geometry_grp}.overrideVisibility', settable=True):
                cmds.setAttr(f'{geometry_grp}.overrideVisibility', 1)
            rt_maya.ensure_connect(f'{root_ctrl}.export_geo',
                                   f'{geometry_grp}.overrideDisplayType')
            # Unlocked (0): Locked (2) leaves the geometry unselectable in
            # the viewport.
            rt_maya.set_attr_value(f"{root_ctrl}.export_geo", 0)
        else:
            logger.warning(
                f"'{geometry_grp}.overrideEnabled' is locked or driven "
                f"(display layer?); skipping export_geo display override.")

def connect_cog(fk, ik):
    '''Parent the cog under the root, with the switches and the ALL TAILS
    dials.'''
    root_ctrl = rt_naming.fstr('', rt_constants.ROOT_CTRL)
    cog_ctrl = rt_naming.fstr('', rt_constants.COG_CTRL)
    logger.debug(f'Connect cog \'{cog_ctrl}\'')
    rt_maya.parent_to(cog_ctrl, root_ctrl)

    # Sections out of order on a cog built up over several builds are laid
    # down again at the end of the build (rig_tail_layout)
    if ik:
        add_attributes_ikfk_switch(cog_ctrl, fk, ik)

    # Main Controller: the ALL TAILS dials and each tail's Inherit flag
    if rt_ctrlall.active():
        rt_ctrlall.add_dashboard_to_cog(cog_ctrl, fk, ik)

def connect_basectrl(rigname, fk, ik):
    '''Parent one base control under the cog and add its dials.'''
    cog_ctrl = rt_naming.fstr('', rt_constants.COG_CTRL)
    basectrl_grp = rt_naming.fstr(rigname, rt_constants.BASECTRL_GRP)
    basectrl = rt_naming.fstr(rigname, rt_constants.BASECTRL)
    logger.debug(f'{rigname}: Connect basectrl \'{basectrl}\'')

    rt_maya.parent_to(basectrl_grp, cog_ctrl)

    # Channel box order: ALL TAILS / Inherit (dashboard only), IKFK (the
    # switch, then Space), STRETCH, TWIST, ANIMATION, JNT SCALE
    # (STRETCH attributes always come before TWIST attributes)
    if rt_ctrlall.active():
        rt_ctrlall.add_override_to_control(rigname, basectrl)
    if ik:
        add_ikfk_attributes_to_basectrl(rigname, basectrl)
    # Outside the ik check: the base control can switch space without IK too
    rt_space.add_space_attribute(rigname, basectrl)
    rt_stretch.add_stretch_attributes_to_basectrl(rigname, basectrl)
    if ik or fk:
        add_twist_attributes_to_basectrl(rigname, basectrl, fk, ik)
    rt_anim.add_anim_attributes_to_basectrl(rigname, basectrl)
    rt_stretch.add_jntscale_attributes_to_basectrl(rigname, basectrl)

    # Route every Main Controller dial through its override condition: the
    # base control's own value or the cog's ALL TAILS value. Runs here, in
    # the setup phase, so the connect phase (stretch remaps, spline handle,
    # FX expressions) can read the resolved plugs.
    if rt_ctrlall.active():
        rt_ctrlall.build_override_conditions(rigname, fk, ik)


# CONNECT FK ===========================================================

def connect_fk(rigname, fk, ik):
    '''Connect the FK joints and controls of one part. Does nothing without
    fk.'''
    if not fk:
        return
    logger.debug(f'{rigname}: Connect FK')

    basectrl = rt_naming.fstr(rigname, rt_constants.BASECTRL)
    fkroot_grp = rt_naming.fstr(rigname, rt_constants.CTRLROOT_GRP, rt_constants.TYPE_FK)
    fkjnt_grp = rt_naming.fstr(rigname, rt_constants.GROUP, rt_constants.TYPE_FK)

    cmds.parentConstraint(basectrl, fkjnt_grp, mo=1)
    connect_spline_fk(rigname)

    # Connect the individual FK controls, one per joint, to the joint SDK
    # layer. Only built when INDIV_FK is on; otherwise the SDK_JNT layer is
    # left as an identity group and joints follow the variable FK controls.
    if rt_constants.INDIV_FK:
        # Where these controls have a mirrored frame
        # (rt_control.mirror_control_frames), the constraint that makes them
        # follow the chain has to keep that offset, and their rotation has
        # to be negated to match. Neither does anything without one.
        signs = rt_mirror.control_signs(rigname)
        for i, jnt in enumerate(rt_constants.JOINTS_FK[rigname]):
            fk_ctrl = rt_naming.fstr(rigname, rt_constants.CONTROL, rt_constants.TYPE_FK, i)
            fk_ctrl_grp = rt_naming.fstr(rigname, rt_constants.CTRL_GRP, rt_constants.TYPE_FK, i)
            last_sdk = rt_naming.fstr(rigname, rt_constants.SDK_GRP, rt_constants.TYPE_FK, i, rt_constants.NUM_CTRL_FK)
            sdk_grp = rt_naming.fstr(rigname, rt_constants.SDK_JNT, rt_constants.TYPE_FK, i)

            if not cmds.objExists(f'{fk_ctrl_grp}_parentConstraint1'):
                cmds.parentConstraint(last_sdk, fk_ctrl_grp, mo=bool(signs))

            rotation_plug = f'{fk_ctrl}.rotate'
            mirror_node = f'{rt_constants.TYPE_FK}_{rigname}_{i:02d}_ctrlmirror_multiplyDivide'
            if signs:
                if not cmds.objExists(mirror_node):
                    rt_maya.create_node('multiplyDivide', mirror_node)
                    cmds.setAttr(f'{mirror_node}.operation', 1)  # multiply
                rt_maya.ensure_connect(rotation_plug, f'{mirror_node}.input1')
                cmds.setAttr(f'{mirror_node}.input2',
                             signs['X'], signs['Y'], signs['Z'], type='double3')
                rotation_plug = f'{mirror_node}.output'
            elif cmds.objExists(mirror_node):
                rt_maya.remove(mirror_node)

            rt_maya.ensure_connect(rotation_plug, f'{sdk_grp}.rotate')

    # Twist, roll and offset for FK. Runs after the INDIV_FK block above so
    # it routes that block's SDK_JNT connection through its add node rather
    # than being replaced by it. It reads rt_ctrlall.resolved_plug, so the
    # cog's ALL TAILS dials drive FK mode the same way they drive IK.
    rt_fk.connect_twist_roll(rigname, rt_constants.JOINTS_FK[rigname])

    if ik:
        fk_skeleton_grp = rt_naming.fstr('', rt_constants.SKELETON_GRP, rt_constants.TYPE_FK)
        rt_maya.parent_to(fkjnt_grp, fk_skeleton_grp)
        setup_switch_fk(rigname, fkroot_grp, fkjnt_grp)
    else:
        skeleton_grp = rt_naming.fstr('', rt_constants.SKELETON_GRP)
        rt_maya.parent_to(fkjnt_grp, skeleton_grp)

    # Stretch is built for whichever chains are built, so an FK-only rig
    # needs its Stretch, Squash and Preserve Volume dials on the controls
    # the animator uses. The IKFK part of the proxy set is left out by
    # itself when there is no switch to point to.
    for i in range(rt_constants.NUM_CTRL_FK):
        fk_ctrl = rt_naming.fstr(rigname, rt_constants.CONTROL, '', i+1)
        add_proxy_attributes_to_controls(rigname, fk_ctrl, rt_constants.TYPE_FK)

def connect_spline_fk(rigname):
    '''Parent the FK curve.'''
    curve_fk = rt_naming.fstr(rigname, rt_constants.CURVE, rt_constants.TYPE_FK)
    spline_grp_fk = rt_naming.fstr(rigname, rt_constants.SPLINE_GRP, rt_constants.TYPE_FK)
    rt_maya.parent_to(curve_fk, spline_grp_fk)


# CONNECT IK ===========================================================

def connect_ik(rigname, fk, ik):
    '''Connect the IK side of a part.'''
    if not ik:
        return
    logger.debug(f'{rigname}: Connect IK')

    ik_skeleton_grp = rt_naming.fstr('', rt_constants.SKELETON_GRP, rt_constants.TYPE_IK)
    ikjnt_grp = rt_naming.fstr(rigname, rt_constants.GROUP, rt_constants.TYPE_IK)

    if not cmds.objExists(ikjnt_grp):
        ikjnt_grp = cmds.group(em=True, n=ikjnt_grp)
        rt_maya.parent_to(ikjnt_grp, ik_skeleton_grp)
    rt_maya.parent_to(rt_constants.JOINTS_IK[rigname][0], ikjnt_grp)
    rt_maya.parent_to(ikjnt_grp, ik_skeleton_grp)

    spline_constraints = constrain_spline_controls(rigname)
    setup_switch_ik(rigname, ikjnt_grp, spline_constraints)
    setup_switch_upvec(rigname)
    if fk:
        upvec_base = rt_naming.fstr(rigname, rt_constants.UPV_CTRL, TAG='base')
        rt_fk.connect_root_turn(rigname, upvec_base,
                                rt_constants.JOINTS_FK[rigname][0])
    connect_spline_ik(rigname)

    ik_controls, ik_ctrlgrps = get_cached_controls_ik(rigname)
    for i in range(rt_constants.NUM_CTRL_IK):
        add_proxy_attributes_to_controls(rigname, ik_controls['ik'][i], rt_constants.TYPE_IK)
        add_proxy_attributes_to_controls(rigname, ik_controls['float'][i], rt_constants.TYPE_IK)
    for spline_ctrl in ik_controls['spline']:
        add_proxy_attributes_to_controls(rigname, spline_ctrl, rt_constants.TYPE_IK)
    # The up-vector pair takes the mode and the flag but not the dials
    for tag in ('base', 'end'):
        upvec = rt_naming.fstr(rigname, rt_constants.UPV_CTRL, TAG=tag)
        if cmds.objExists(upvec):
            add_switch_proxies_to_control(rigname, upvec)

def connect_spline_ik(rigname):
    '''Parent the spline handle, curves and controls.'''
    ik_controls, ik_ctrlgrps = get_cached_controls_ik(rigname)
    logger.trace(f'ik_controls {ik_controls} ik_ctrlgrps {ik_ctrlgrps}')

    spline_grp_ik = rt_naming.fstr(rigname, rt_constants.SPLINE_GRP, rt_constants.TYPE_IK)
    driver_curve = rt_naming.fstr(rigname, rt_constants.CURVE, rt_constants.TYPE_IK)
    # get_spline_handle returns [] when the handle is missing or has no
    # joint list. Stop this part's IK connect with a clear message rather
    # than failing on a three-way unpack of an empty list.
    spline_info = rt_curve.get_spline_handle(rigname)
    if not spline_info:
        logger.warning(f'{rigname}: No valid spline handle to connect; '
                       f'skipping IK spline connect')
        return
    ikhandle, effector, solver_curve = spline_info
    rt_maya.parent_to(ikhandle, spline_grp_ik)
    rt_maya.parent_to(solver_curve, spline_grp_ik)
    rt_maya.parent_to(driver_curve, spline_grp_ik)

    basectrl = rt_naming.fstr(rigname, rt_constants.BASECTRL)
    contents = list()
    contents.append(ik_ctrlgrps['ik'][0])
    contents.extend(ik_ctrlgrps['float'])
    contents.extend([ik_ctrlgrps['spline'][0], ik_ctrlgrps['spline'][-1]])
    for obj in contents:
        rt_maya.parent_to(obj, basectrl)

    spline_handle = rt_naming.fstr(rigname, rt_constants.SPLINE_HANDLE, rt_constants.TYPE_IK)
    if cmds.objExists(spline_handle):
        connect_twist_roll_ik(rigname, spline_handle)


def connect_twist_roll_ik(rigname, spline_handle):
    '''
    Drive the spline handle's own twist, roll and offset from the base
    control's dials, with the L/R mirror sign.

    The FK equivalent is rig_tail_fk.connect_twist_roll, and the two must
    use the same signs: the BN chain blends between the two drivers
    (rig_tail_matrix), so a dial that mirrors in one mode and not the other
    would make the tail jump on an IK/FK switch.

    twist and roll turn the chain about its own axis and take the rotation
    sign; offset moves the joints along the curve, which is a slide, so it
    takes the translation sign (see rig_tail_mirror).

    A sign of +1 connects the dial straight to the handle, so only a
    negated axis needs a node. Any negation node already on this side is
    removed first, so changing the behavior or the source side can't leave
    an old one driving the handle.

    Arguments
        rigname (str): Name of rig component
        spline_handle (str): The part's IK spline handle
    '''
    aim_key = rt_mirror.aim_axis()
    rot_sign = rt_mirror.rotation_signs(rigname).get(aim_key, 1.0)
    # offset asks for its own signs rather than negating the rotation ones:
    # the two differ on every part that has nothing to mirror
    trn_sign = rt_mirror.translation_signs(rigname).get(aim_key, 1.0)
    signs = {'twist': rot_sign, 'roll': rot_sign, 'offset': trn_sign}
    for attr, sign in signs.items():
        src = rt_ctrlall.resolved_plug(rigname, attr)
        mirror_node = f'{rt_constants.TYPE_IK}_{rigname}_{attr}_mirror_multiplyDivide'
        if sign < 0:
            if not cmds.objExists(mirror_node):
                rt_maya.create_node('multiplyDivide', mirror_node)
                cmds.setAttr(f'{mirror_node}.operation', 1)  # multiply
            rt_maya.ensure_connect(src, f'{mirror_node}.input1X')
            cmds.setAttr(f'{mirror_node}.input2X', sign)
            src = f'{mirror_node}.outputX'
        elif cmds.objExists(mirror_node):
            rt_maya.remove(mirror_node)
        rt_maya.ensure_connect(src, f'{spline_handle}.{attr}')


# CONNECT EFFECTS =====================================================

def connect_effects(rigname, fk, ik):
    '''Connect the stretch, if it is on.'''
    logger.debug(f'{rigname}: Connect animation effects')

    if rt_constants.EFFECTS['stretchy']:
        connect_stretch(rigname, fk, ik)

def connect_stretch(rigname, fk, ik):
    '''Connect the stretch and squash dials to the nodes of
    rig_tail_stretch.build_stretch.'''
    logger.debug(f'{rigname}: Connect stretch')
    basectrl = rt_naming.fstr(rigname, rt_constants.BASECTRL)

    stretch_remap = f'{rigname}_stretch_remap_multiplyDivide'
    squash_remap = f'{rigname}_squash_remap_multiplyDivide'

    if not cmds.objExists(stretch_remap):
        logger.warning(f'Stretch remap node not found: {stretch_remap}')
        return
    if not cmds.objExists(squash_remap):
        logger.warning(f'Squash remap node not found: {squash_remap}')
        return

    # resolved_plug: the override condition output when the dashboard is
    # active, the basectrl attribute otherwise
    if cmds.attributeQuery('stretch', n=basectrl, ex=1):
        rt_maya.ensure_connect(rt_ctrlall.resolved_plug(rigname, 'stretch'),
                         f'{stretch_remap}.input1X')
    if cmds.attributeQuery('squash', n=basectrl, ex=1):
        rt_maya.ensure_connect(rt_ctrlall.resolved_plug(rigname, 'squash'),
                         f'{squash_remap}.input1X')

    rt_stretch.connect_stretch_to_joints(rigname, basectrl, fk, ik)


# ATTRIBUTES ===========================================================

def add_ikfk_attributes_to_basectrl(rigname, basectrl):
    '''Add a proxy of the switch.'''
    cog_ctrl = rt_naming.fstr('', rt_constants.COG_CTRL)
    ikfk_switch = rt_naming.fstr(rigname, rt_constants.IKFK)
    rt_maya.add_attribute_enum(basectrl, rt_constants.IKFK_DIVIDER[0], rt_constants.IKFK_DIVIDER[1], rt_constants.IKFK_DIVIDER[2])
    rt_maya.add_attribute_enum(basectrl, rt_constants.IKFK_SWITCH[0], rt_constants.IKFK_SWITCH[1],
                       pxy=f'{cog_ctrl}.{ikfk_switch}')

def add_twist_attributes_to_basectrl(rigname, basectrl, fk, ik):
    '''
    Add the twist, roll and offset dials.

    Each is created once and drives the networks of both modes: the IK
    spline handle's own .twist, .roll and .offset (connect_twist_roll_ik)
    and the FK SDK network (rig_tail_fk.connect_twist_roll). The BN chain
    follows a blendMatrix of the FK and IK drivers (rig_tail_matrix), so one
    dial works in whichever mode is active.

    This list must stay in step with rig_tail_ctrlall.routed_attr_specs, or
    the Main Controller's ALL TAILS dials can't drive these attributes.
    '''
    rt_maya.add_attribute_enum(basectrl, rt_constants.TWIST_DIVIDER[0], rt_constants.TWIST_DIVIDER[1], rt_constants.TWIST_DIVIDER[2])

    for attr in ['twist', 'roll', 'offset']:
        rt_maya.ensure_attr(basectrl, attr, at='float', k=1, dv=0)

def add_attributes_ikfk_switch(control, fk, ik):
    '''Add the switches to the cog.'''
    # The autorigger leaves its own empty switch divider on the cog
    # (ln 'ikfkDivider', labeled TAIL IKFK); Rig Tail's takes over that
    # label, so delete the autorigger's rather than showing two dividers
    if cmds.attributeQuery('ikfkDivider', n=control, ex=1):
        rt_maya.remove_attribute(control, 'ikfkDivider')

    # A part taken off the roster keeps its switch while its rig is in the
    # scene, because its controls and mode network read it; with the rig
    # gone too, the switch drives nothing. A switch another rig put on the
    # cog, such as an autorigger's limb, is never removed: only one with
    # Rig Tail's mode labels that drives nothing is deleted
    for rigname in rt_cache.scene_order():
        if rigname in rt_constants.RIGPARTS or rt_cache.is_built(rigname):
            continue
        ln_ikfk = rt_naming.fstr(rigname, rt_constants.IKFK)
        plug = f'{control}.{ln_ikfk}'
        labels = cmds.attributeQuery(ln_ikfk, n=control, listEnum=True) or ['']
        if labels[0] != rt_constants.IKFK_SWITCH[2] or \
                cmds.listConnections(plug, s=0, d=1):
            continue
        logger.info(f"'{control}': removing the IKFK switch of '{rigname}', "
                    f"which is neither listed nor built")
        rt_maya.remove_attribute(control, ln_ikfk)

    rt_maya.add_attribute_enum(control, rt_constants.TAIL_IKFK_DIVIDER[0], rt_constants.TAIL_IKFK_DIVIDER[1], rt_constants.TAIL_IKFK_DIVIDER[2])

    # Start every build in the default mode for what was built: FK when FK
    # was built, otherwise SplineIK (rt_constants.ikfk_default_index, which
    # update_ikfk_modes applies to IKFK_SWITCH). Set as well as made the
    # default, since a rebuild reuses the existing attribute and would
    # otherwise keep whatever mode the switch was left in.
    dv = rt_constants.IKFK_SWITCH[3]
    # The switch is created for the whole roster. An excluded part is not
    # rebuilt, but its rig still needs its switch, and keeps its mode. Only
    # the parts being rebuilt have their mode reset.
    rebuilt = set(rt_cache.active_parts())
    for rigname in rt_constants.RIGPARTS:
        ln_ikfk = rt_naming.fstr(rigname, rt_constants.IKFK)
        nn_ikfk = re.sub(r'[-_\s]+', ' ', ln_ikfk).title()
        rt_maya.add_attribute_enum(control, ln_ikfk, nn_ikfk, rt_constants.IKFK_SWITCH[2], dv)
        if rigname in rebuilt:
            rt_maya.set_attr_value(f'{control}.{ln_ikfk}', dv)

def add_switch_proxies_to_control(rigname, control):
    '''
    The two proxies every control of a tail has: whose dials are live
    (Inherit) and which mode it is in (IKFK Switch). Space goes below them,
    on the controls that can switch space.

    Separate from the dial proxies, because the up-vector controls take
    only these. The STRETCH and TWIST dials would mean nothing on them.

    Channel box order: ALL TAILS / Inherit, then IKFK with the switch and
    Space. The flag comes first because it decides whether the dials under
    it are live.

    Arguments
        rigname (str): Name of rig component
        control (str): Control to add the proxies to
    '''
    cog_ctrl = rt_naming.fstr('', rt_constants.COG_CTRL)
    if rt_ctrlall.active():
        rt_ctrlall.add_override_to_control(rigname, control)

    # The switch is on the cog and only exists when IK is built. Without it,
    # skip the whole section, divider included.
    ikfk_switch = rt_naming.fstr(rigname, rt_constants.IKFK)
    if cmds.objExists(cog_ctrl) and \
            cmds.attributeQuery(ikfk_switch, n=cog_ctrl, ex=1):
        rt_maya.add_attribute_enum(control, rt_constants.IKFK_DIVIDER[0], rt_constants.IKFK_DIVIDER[1], rt_constants.IKFK_DIVIDER[2])
        rt_maya.add_attribute_enum(control, rt_constants.IKFK_SWITCH[0], rt_constants.IKFK_SWITCH[1],
                           pxy=f'{cog_ctrl}.{ikfk_switch}')
    rt_space.add_space_attribute(rigname, control)

def add_proxy_attributes_to_controls(rigname, control, typ):
    '''Add the dial proxies.'''
    basectrl = rt_naming.fstr(rigname, rt_constants.BASECTRL)

    add_switch_proxies_to_control(rigname, control)

    # STRETCH proxies always come before TWIST proxies
    if rt_constants.EFFECTS['stretchy']:
        rt_maya.add_attribute_enum(control, rt_constants.STRETCH_DIVIDER[0], rt_constants.STRETCH_DIVIDER[1], rt_constants.STRETCH_DIVIDER[2])
        for atr, nice in [('stretch', 'Stretch'), ('squash', 'Squash'),
                          ('preserveVolume', 'Preserve Volume')]:
            rt_maya.add_attribute_enum(control, ln=atr, nn=nice, pxy=f'{basectrl}.{atr}')

    # Twist attributes exist on the base control whenever IK is built,
    # whether or not stretchy is on
    if typ == rt_constants.TYPE_IK:
        rt_maya.add_attribute_enum(control, rt_constants.TWIST_DIVIDER[0], rt_constants.TWIST_DIVIDER[1], rt_constants.TWIST_DIVIDER[2])
        for atr in ['twist', 'roll', 'offset']:
            rt_maya.add_attribute_enum(control, ln=atr, nn=rt_naming.titlecase(atr), pxy=f'{basectrl}.{atr}')


# CONSTRAINTS ==========================================================

def _constrain_group(targets, group):
    '''
    parentConstraint a control group, keeping its offset, and delete the
    constraints that earlier builds left on it. Those are known by Maya's
    default name and by having exactly these targets. A constraint that
    someone else put there is left alone.

    Arguments
        targets (list): The controls to follow
        group (str): The control group

    Return
        str: the new constraint
    '''
    default = re.compile(re.escape(f'{rt_maya.leaf(group)}_parentConstraint') + r'\d+')
    old = [c for c in cmds.listRelatives(group, type='parentConstraint', fullPath=True) or []
           if default.fullmatch(rt_maya.leaf(c))
           and set(cmds.ls(cmds.parentConstraint(c, q=1, targetList=1) or [], uuid=True))
           == set(cmds.ls(targets, uuid=True))]
    rt_maya.remove_nodes(old)
    return cmds.parentConstraint(targets, group, mo=1)[0]

def constrain_spline_controls(rigname, typ=rt_constants.TYPE_IK):
    '''Constrain each cluster to every mode.'''
    logger.trace(f"{rigname}: Constrain clusters to spline controls")
    ik_controls, ik_ctrlgrps = get_cached_controls_ik(rigname)

    cluster_handles = list()
    for NN in range(1, rt_constants.NUM_CTRL_IK+1):
        cluster_handle = rt_naming.fstr(rigname, rt_constants.CLUSTER_HANDLE, typ, NN)
        cluster_handles.append(cluster_handle)
    logger.trace(f'Get cluster handles for spline constraint:\n{cluster_handles}')

    # Constraint targets per cluster: W0=spline, W1=ik, W2=float.
    # IK and Float controls map 1:1 to clusters; the spline target
    # comes from the fixed bot/mid/top set via spline_control_index.
    num_clusters = len(cluster_handles)
    spline_constraints = list()
    for i, clstr in enumerate(cluster_handles):
        spline_ctrl = ik_controls['spline'][rt_control.spline_control_index(i, num_clusters)]
        constrain_objs = [spline_ctrl,
                          ik_controls['ik'][i],
                          ik_controls['float'][i],
                          clstr]
        cluster_constr = cmds.parentConstraint(constrain_objs)[0]
        spline_constraints.append(cluster_constr)
    logger.trace(f'constraints {spline_constraints}')

    mid_constraint = _constrain_group(
        [ik_controls['spline'][0], ik_controls['spline'][4]],
        ik_ctrlgrps['spline'][2])
    # Average blends each target's rotation as its parent's and its own
    # combined, so the same top orientation through a different parent (a
    # space switch, a turned mid_rot) can land in the other quaternion
    # hemisphere and swing the mid. Shortest uses the orientation alone.
    cmds.setAttr(f'{mid_constraint}.interpType', 2)
    weight_mid_to_its_place(mid_constraint, ik_controls['spline'][0],
                            ik_controls['spline'][4], ik_ctrlgrps['spline'][2])

    return spline_constraints

def weight_mid_to_its_place(constraint, bot, top, mid_grp):
    '''
    Weight the spline mid control's constraint by where it actually sits
    between bot and top.

    mid is placed on the middle joint, which isn't halfway between bot and
    top when the bones have different lengths. With even weights mid would
    fall behind mid_rot when the stretch dial moves top away from bot.

    The constraint has maintainOffset, so the weights don't change the rest
    pose. They only decide how mid moves when bot and top move apart.

    Arguments
        constraint (str): The mid group's parentConstraint
        bot (str): Bottom spline control, constraint target 0
        top (str): Top spline control, constraint target 1
        mid_grp (str): The constrained group
    '''
    aliases = cmds.parentConstraint(constraint, q=1, weightAliasList=1) or []
    if len(aliases) != 2:
        logger.warning(f"'{constraint}' has {len(aliases)} targets, expected "
                       f'bot and top; leaving its weights even')
        return

    b = cmds.xform(bot, q=1, ws=1, rp=1)
    t = cmds.xform(top, q=1, ws=1, rp=1)
    m = cmds.xform(mid_grp, q=1, ws=1, rp=1)
    row = [t[i] - b[i] for i in range(3)]
    span = sum(v * v for v in row)
    if span < 1e-9:
        logger.warning(f'{bot} and {top} are in the same place, so there is '
                       f'no row to place the mid control along')
        return

    # Projected onto the row, so a mid control off the line between them
    # still gets the right fraction along it
    frac = sum((m[i] - b[i]) * row[i] for i in range(3)) / span
    frac = max(0.0, min(1.0, frac))
    cmds.setAttr(f'{constraint}.{aliases[0]}', 1.0 - frac)
    cmds.setAttr(f'{constraint}.{aliases[1]}', frac)
    logger.trace(f"'{constraint}': mid sits {frac:.3f} of the way from "
                 f'{bot} to {top}')


# IKFK MODE SWITCH =====================================================

def setup_switch_fk(rigname, fkroot_grp, fkjnt_grp):
    '''Key the FK side on the switch.'''
    # ikfk_driver: the tail's own switch on the cog
    ikfk_attr = rt_ctrlall.ikfk_driver(rigname)
    fk_mode = rt_constants.ikfk_fk_mode_index()
    if fk_mode is None:
        logger.warning(f"{rigname}: No 'FK' mode in IKFK_MODES, skip FK switch")
        return

    for mode in range(len(rt_constants.IKFK_MODES)):
        v = 1 if mode == fk_mode else 0
        rt_maya.sdk(ikfk_attr, f'{fkroot_grp}.visibility', dv=mode, v=v)
        rt_maya.sdk(ikfk_attr, f'{fkjnt_grp}.visibility', dv=mode, v=v)

def setup_switch_ik(rigname, ikjnt_grp, spline_constraints):
    '''Key the IK side on the switch.'''
    ik_controls, ik_ctrlgrps = get_cached_controls_ik(rigname)
    ikfk_attr = rt_ctrlall.ikfk_driver(rigname)
    fk_mode = rt_constants.ikfk_fk_mode_index()
    num_clusters = len(spline_constraints)

    # Constraint weights: each cluster constraint has targets
    # W0=spline, W1=ik, W2=float; only the active mode's target weighs in.
    # The spline target per cluster comes from the fixed bot/mid/top set.
    for j in range(num_clusters):
        constraint = spline_constraints[j]
        targets = [ik_controls['spline'][rt_control.spline_control_index(j, num_clusters)],
                   ik_controls['ik'][j],
                   ik_controls['float'][j]]
        for i, ctrl in enumerate(targets):
            for mode in range(len(rt_constants.IKFK_MODES)):
                v = 1 if mode == i else 0
                rt_maya.sdk(ikfk_attr, f'{constraint}.{ctrl}W{i}', dv=mode, v=v)

    # Control visibility: each control set is only shown in its own mode
    # (ik_ctrlgrps['spline'] includes the mid_rot group)
    for i, ctrltyp in enumerate(['spline', 'ik', 'float']):
        for ctrl_grp in ik_ctrlgrps[ctrltyp]:
            for mode in range(len(rt_constants.IKFK_MODES)):
                v = 1 if (mode == i and mode != fk_mode) else 0
                rt_maya.sdk(ikfk_attr, f'{ctrl_grp}.visibility', dv=mode, v=v)

    for mode in range(len(rt_constants.IKFK_MODES)):
        v = 0 if mode == fk_mode else 1
        rt_maya.sdk(ikfk_attr, f'{ikjnt_grp}.visibility', dv=mode, v=v)

def setup_switch_upvec(rigname, typ=rt_constants.TYPE_IK):
    '''Key the up-vector controls on the switch.'''
    logger.trace(f"{rigname}: Space switching for upvec")
    ik_controls, ik_ctrlgrps = get_cached_controls_ik(rigname)
    ikfk_attr = rt_ctrlall.ikfk_driver(rigname)

    upvec_bsectrl = ik_controls['upvec'][0]
    upvec_endctrl = ik_controls['upvec'][1]
    upvec_bsegrp = ik_ctrlgrps['upvec'][0]
    upvec_endgrp = ik_ctrlgrps['upvec'][1]

    # Base follows the first control of each set, end follows the last.
    # spline[4] is the fixed 'top' control; ik/float vary with NUM_CTRL_IK.
    base_parents = [
        ik_controls['spline'][0],
        ik_controls['ik'][0],
        ik_controls['float'][0]
    ]
    end_parents = [
        ik_controls['spline'][4],
        ik_controls['ik'][-1],
        ik_controls['float'][-1]
    ]

    base_constr = _constrain_group(base_parents, upvec_bsegrp)
    end_constr = _constrain_group(end_parents, upvec_endgrp)
    upvec_SDKs = {
        base_constr: base_parents,
        end_constr: end_parents
    }

    fk_mode = rt_constants.ikfk_fk_mode_index()
    for constr, parents in upvec_SDKs.items():
        for i, parent in enumerate(parents):
            for mode in range(len(rt_constants.IKFK_MODES)):
                v = 1 if (mode == i and mode != fk_mode) else 0
                rt_maya.sdk(ikfk_attr, f'{constr}.{parent}W{i}', dv=mode, v=v)

    # The base control also turns FK's root (rt_fk.connect_root_turn), so
    # it stays visible in FK; the end control is IK's alone
    for grp in (upvec_bsegrp, upvec_endgrp):
        for mode in range(len(rt_constants.IKFK_MODES)):
            v = 0 if (mode == fk_mode and grp == upvec_endgrp) else 1
            rt_maya.sdk(ikfk_attr, f'{grp}.visibility', dv=mode, v=v)

    cluster_handle_bse = rt_naming.fstr(rigname, rt_constants.CLUSTER_UPV_HANDLE, typ, TAG='base')
    cluster_handle_end = rt_naming.fstr(rigname, rt_constants.CLUSTER_UPV_HANDLE, typ, TAG='end')

    # These handles are the spline solver's up reference
    # (rt_stretch.build_advanced_twist), so the tail's twist is measured from
    # their rest orientation. maintainOffset keeps that while the control
    # itself is oriented along the chain. Without it, orienting the control
    # would twist the tail.
    for ctrl, handle in ((upvec_bsectrl, cluster_handle_bse),
                         (upvec_endctrl, cluster_handle_end)):
        if not cmds.objExists(handle):
            logger.warning(f'Upvec cluster handle not found: {handle}')
            continue
        # A handle with a constraint from an earlier build would keep that
        # pose as the new rest. Rotation goes back to identity first; that
        # deforms nothing, because the pivot is on its single CV.
        for constr in cmds.listRelatives(handle, type='constraint') or []:
            cmds.delete(constr)
        for axis in 'XYZ':
            rt_maya.break_connection(f'{handle}.rotate{axis}')
            cmds.setAttr(f'{handle}.rotate{axis}', 0)
        cmds.parentConstraint(ctrl, handle, mo=1)
