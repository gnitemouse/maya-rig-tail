'''
# rig_tail_stretch.py
author: Daisy Jane @gnitemouse

Makes a tail longer or shorter, and thinner or thicker to match.

This header is a guide to the module. It explains the one number everything
comes from, follows it to the joints in FK and in IK, and ends with how to
change it and what to watch for. For the dials, see Stretch and squash in
rig_tail_documentation.md.

USING IT

    A build calls this module twice, because the dials don't exist yet when
    the nodes are made:

        rt_stretch.build_stretch(rigname, curve, joints, typ)   # build
        rt_stretch.connect_stretch_to_joints(rigname, basectrl,
                                             fk, ik)            # connect

    To follow the global scale of a rig in a network of your own, connect
    global_scale_plug(rigname).

THE STRETCH RATIO

    One ratio drives everything. It is 1 at rest.

        Length      each joint's distance to the one above, times the ratio
        Thickness   scaleY and scaleZ of the BN joints, times ratio^-0.5

    The preserveVolume dial fades the change in thickness in and out,
    squash adds to it, and jntScaleYZ sets it for each joint. Thickness uses
    the ratio of the mode the tail is in (connect_squash_to_active_mode).

HOW IK STRETCHES

    1. The ratio is the length of the solver curve now, divided by its
       length at rest. A curveInfo measures it. The rest length is stored on
       the first build, so rebuilding a posed rig doesn't change it.
    2. The controls shape the curve. Pulling them apart makes it longer, and
       the joints follow.
    3. The stretch dial moves the controls apart in the same way
       (connect_stretch_to_ik_controls). If the dial changed the ratio
       directly, the tail would get longer than its curve and pass its own
       controls.

    All three IK sets spread at once and by the same factor, so a switch of
    mode doesn't move the tail. How a group is moved depends on its parent:

        spread_nested   the group is under another control of its set. Its
                        distance to that control is scaled.
        spread_flat     the group is under the base control. Its distance to
                        the first control of the set is scaled.

    SplineIK's mid is left out. It is constrained to bot and top and follows
    them.

HOW FK STRETCHES

    1. The ratio comes from the stretch dial alone. The FK curve follows the
       FK joints, so its length can't drive them.
    2. FK joints are under groups that already hold the rest offset. The
       module adds (ratio - 1) times that offset, which is nothing while the
       dial is at 0.

GLOBAL SCALE

    The skeleton isn't under the controls, so scaling the root doesn't scale
    it. The scale g is read from the part's scale group and multiplied into
    length and thickness. In IK the curve grows with the controls, so its
    rest length is multiplied by g as well. The ratio then has only the
    stretch in it.

ADDING TO IT

    A new dial: add it in add_stretch_attributes_to_basectrl, connect it in
    connect_stretch_to_joints, and add it to
    rig_tail_ctrlall.routed_attr_specs so that ALL TAILS can drive it.

    A new control set: give its groups to connect_stretch_to_ik_controls,
    with the rule that fits their parent.

THINGS TO WATCH FOR

    The IK controls come before the curve. A network that moves a control
    may read the dials and stored rest values. If it reads the curve, its
    length or the joints, it makes a cycle.

    The ratio is limited to a range (create_stretch). Global scale isn't
    part of the ratio, so it never reaches that limit.

    Scaling a joint would shear the joints under it. rig_tail_matrix cancels
    that, so a new scale on BN joints has to be cancelled there too.

    The spline IK's advanced twist is set up here as well. Its forward axis
    is negative on a mirrored side whose joints aim back up the chain
    (build_advanced_twist).

Functions:
    Build:
        build_stretch: make every node of the network
        set_curveinfo_stretch: measure the curve and store its rest length
        fallback_curve_length: a length from the joints, without a curve
        remap_stretch_attr: scale the stretch and squash dials
        create_stretch: the ratio
        create_squash: the thickness from the ratio and the dials
        create_world_scale: thickness times global scale
        create_joint_mult: the multiply nodes of each joint
        build_advanced_twist: the twist setup of the spline IK handle
    Connect:
        connect_stretch_to_joints: connect the dials and the joints
        add_stretch_attributes_to_basectrl: the stretch and squash dials
        add_jntscale_attributes_to_basectrl: the jntScaleYZ dials
        connect_preserve_volume: connect the preserveVolume dial
        connect_world_scale: connect the global scale
        connect_squash_to_active_mode: use the ratio of the active mode
        connect_joint_squash: thickness onto the BN joints
        connect_ik_stretch_to_joints: length onto the IK joints
        connect_fk_stretch_to_joints: length onto the FK groups
    Spreading the IK controls:
        connect_stretch_to_ik_controls: spread every IK set by the dial
        spread_factor_node: the factor they share
        spread_nested: spread groups that are under each other
        spread_flat: spread groups that are under the base control
        spread_rest: the stored rest translate of a group
        drive_group_translate: connect a plug to a group's translate
        ik_control_groups: the groups of the IK set
        float_control_groups: the groups of the Float set
        spline_control_groups: the groups of the SplineIK set
        numbered_control_groups: the groups of a numbered set
    Names and values:
        global_scale_plug: the rig's global scale
        stretch_length: the node with ratio times global scale
        fk_stretch_delta: the node with that length minus 1
        sdk_rest_offset: the rest offset stored in an FK group
        driven_source: whether the driver of a plug is itself driven
'''

import maya.cmds as cmds
from logger_config import logger_setup, abort_build
import rig_tail_constants as rt_constants
import rig_tail_naming as rt_naming
import rig_tail_maya as rt_maya
import rig_tail_ctrlall as rt_ctrlall
import rig_tail_mirror as rt_mirror

logger = logger_setup(__name__)

# Rest segment vector cached on each IK control group, so a rebuild reads
# the built rest rather than whatever the dial is currently spreading
REST_SEGMENT_ATTR = 'stretch_rest_segment'


# BUILD STRETCH NODES (Called from rig_tail) ===========================

def build_stretch(rigname, curve, joints, typ):
    '''
    Create the stretch/squash node network, without attributes.

    Runs before the base control has its sliders, so the remap inputs are
    left unconnected here; rig_tail_connect creates the attributes and
    calls connect_stretch_to_joints to wire them.

    Arguments
        rigname (str): Name of rig component
        curve (str): Name of curve driving joint chain
        joints (str list): List of joint names
        typ (str): Rig type identifier (TYPE_FK or TYPE_IK)
    '''
    logger.debug(f"{typ}_{rigname}: Build Stretch")

    # Create curveInfo for measurement
    curvelen = set_curveinfo_stretch(rigname, curve, typ)
    if not curvelen:
        abort_build(logger, 'Failed to create scale curveInfo')
        return

    # Create remap nodes (will be connected in connect phase)
    stretch_remap, squash_remap = remap_stretch_attr(rigname)

    # Create stretch calculation nodes
    stretch_ratio = create_stretch(rigname, joints, curvelen, stretch_remap, typ)

    # Create squash calculation nodes
    squash_blend, squash_pma = create_squash(rigname, curvelen, squash_remap, stretch_ratio, typ)

    # Create world scale nodes
    squash_world = create_world_scale(rigname, squash_pma)

    # Create joint multiply nodes (prepare for connection)
    stretch_jnt_mult, squash_jnt_mult = create_joint_mult(rigname, joints, typ)


# CONNECT STRETCH (Called from rig_tail_connect) =======================

def connect_stretch_to_joints(rigname, basectrl, fk, ik):
    '''
    Wire the base control's sliders and the network's outputs to the
    joints, and the stretch dial to the IK control row, which is how IK
    stretches at all.

    Called from rig_tail_connect.connect_stretch() once the attributes
    build_stretch left unconnected exist.

    Arguments
        rigname (str): Name of rig component
        basectrl (str): Base control with squash/stretch attr
        fk (bool): Connect FK stretch
        ik (bool): Connect IK stretch
    '''
    logger.trace(f'{rigname}: Connect stretch to joints')

    # Connect preserveVolume attribute to squash blend
    squash_blend = f'{rigname}_squash_volume_blendTwoAttr'
    connect_preserve_volume(rigname, basectrl, squash_blend)

    # Connect world scale
    connect_world_scale(rigname, basectrl)

    if fk and ik:
        connect_squash_to_active_mode(rigname)

    # Connect joint squash
    squash_world = f'{rigname}_squash_world_multiplyDivide'
    connect_joint_squash(rigname, basectrl, squash_world)

    # Apply stretch to joints
    if ik:
        # Length, not the ratio: the ratio is pure stretch, and the bones
        # also have to carry the rig's global scale
        length = stretch_length(rigname, rt_constants.TYPE_IK)
        connect_ik_stretch_to_joints(rigname, rt_constants.JOINTS_IK[rigname], length, rt_constants.TYPE_IK)
        # IK reads its ratio off the curve, so the dial reaches the joints
        # by moving the controls that shape it, not by a term of its own
        stretch_remap = f'{rigname}_stretch_remap_multiplyDivide'
        connect_stretch_to_ik_controls(rigname, stretch_remap, rt_constants.TYPE_IK)
    if fk:
        # The DELTA, not the ratio: FK adds to a rest offset already held
        # in the SDK group's offsetParentMatrix
        stretch_delta = fk_stretch_delta(rigname, rt_constants.TYPE_FK)
        connect_fk_stretch_to_joints(rigname, rt_constants.JOINTS_FK[rigname], stretch_delta, rt_constants.TYPE_FK)

def add_stretch_attributes_to_basectrl(rigname, basectrl):
    '''Add the stretch and squash dials to a base control.'''
    if not rt_constants.EFFECTS['stretchy']:
        return
    rt_maya.add_attribute_enum(basectrl, rt_constants.STRETCH_DIVIDER[0], rt_constants.STRETCH_DIVIDER[1], rt_constants.STRETCH_DIVIDER[2])

    rt_maya.ensure_attr(basectrl, 'stretch', at='float', k=1, dv=0, min=-10, max=10)
    rt_maya.ensure_attr(basectrl, 'squash', at='float', k=1, dv=0, min=-10, max=10)
    rt_maya.ensure_attr(basectrl, 'preserveVolume', at='float', k=1, dv=1, min=0, max=1)

def add_jntscale_attributes_to_basectrl(rigname, basectrl):
    '''
    Add per-joint scale tweak attributes under the JNT SCALE divider.
    Kept separate from add_stretch_attributes_to_basectrl so the channel
    box orders: STRETCH, TWIST, ANIMATION, then the long JNT SCALE list.
    '''
    if not rt_constants.EFFECTS['stretchy']:
        return
    rt_maya.add_attribute_enum(basectrl, rt_constants.SCALE_DIVIDER[0], rt_constants.SCALE_DIVIDER[1], rt_constants.SCALE_DIVIDER[2])

    for i, bn_jnt in enumerate(rt_constants.JOINTS_BN[rigname]):
        rt_maya.ensure_attr(basectrl, f'jntScaleYZ{i:02}', at='float', k=1, dv=1, min=0.5, max=10)


# CREATE NODES =========================================================

def global_scale_plug(rigname):
    '''
    The rig's global scale relative to the build, as one plug.

    The scale group is scaleConstrained to the base control with its
    offset kept (connect_world_scale), so it reads 1 at the scale the rig
    was built at, which is also the scale every baked rest length was
    measured at. Before the connect phase makes the constraint it reads 1
    as well, so the build phase can wire it already.

    Arguments
        rigname (str): Name of rig component

    Return
        str: scaleX plug of the rig part's scale group
    '''
    return f'{rt_naming.fstr(rigname, rt_constants.SCALE_GRP)}.scaleX'


def stretch_length(rigname, typ):
    '''
    Name of the node carrying (stretch ratio x global scale): how much
    longer than at rest each bone is. Shared by the build and connect
    sides like fk_stretch_delta.

    Arguments
        rigname (str): Name of rig component
        typ (str): Rig type identifier (TYPE_FK or TYPE_IK)

    Return
        str: multDoubleLinear node name
    '''
    return f'{typ}_{rigname}_stretch_length_multDoubleLinear'


def _connect_stretch_length(rigname, stretch_ratio, typ):
    length = stretch_length(rigname, typ)
    if not cmds.objExists(length):
        rt_maya.create_node('multDoubleLinear', length)
    rt_maya.ensure_connect(f'{stretch_ratio}.outputR', f'{length}.input1')
    rt_maya.ensure_connect(global_scale_plug(rigname), f'{length}.input2')
    return length


def fk_stretch_delta(rigname, typ=rt_constants.TYPE_FK):
    '''
    Name of the node carrying (stretch length - 1) for the FK chain.

    Both phases get the name from here.

    Arguments
        rigname (str): Name of rig component
        typ (str): Rig type identifier (TYPE_FK)

    Return
        str: plusMinusAverage node name
    '''
    return f'{typ}_{rigname}_stretch_delta_plusMinusAverage'


def driven_source(plug):
    '''
    Whether plug is fed by a node that is itself fed.

    A node left behind by a rebuild that dropped its mode still answers
    objExists and still holds a connection, so plain existence cannot tell
    a live driver from a stale one. Reading one step further up does: the
    stretch ratios all sit downstream of something, and an orphan has
    nothing above it.

    Arguments
        plug (str): Destination plug to inspect

    Return
        bool: True when plug's source node has an input of its own
    '''
    src = cmds.listConnections(plug, s=True, d=False) or []
    if not src:
        return False
    return bool(cmds.listConnections(src[0], s=True, d=False, skipConversionNodes=False))


def sdk_rest_offset(sdk_grp):
    '''
    An SDK group's rest bone offset, expressed in its OWN local frame.

    create_sdk_groups bakes each FK joint's rest transform into the top
    SDK group's offsetParentMatrix and leaves the local channels at zero,
    so the bone length is in that matrix rather than in translateX. This
    reads it back in the units the translate channel is in.

    offsetParentMatrix has the joint's ORIENTATION as well as its offset,
    and a local translate is applied before it. A raw (length, 0, 0) would
    push the joint along its own aim axis and not along the bone, which is
    wrong on a curved rest pose. Rotating the offset into the local frame
    corrects that.

    Dividing by each basis row's squared length also takes out any scale
    baked into the matrix.

    Arguments
        sdk_grp (str): SDK group whose offsetParentMatrix holds the rest

    Return
        list or None: [x, y, z] in the group's local frame, or None when a
            basis row is degenerate (a zero-length bone, which no ratio
            can stretch)
    '''
    mtx = cmds.getAttr(f'{sdk_grp}.offsetParentMatrix')
    trans = mtx[12:15]
    rest = list()
    for row in (mtx[0:3], mtx[4:7], mtx[8:11]):
        sqlen = row[0]*row[0] + row[1]*row[1] + row[2]*row[2]
        if sqlen < 1e-12:
            return None
        rest.append((trans[0]*row[0] + trans[1]*row[1] + trans[2]*row[2]) / sqlen)
    return rest


def remap_stretch_attr(rigname):
    '''
    Create the stretch and squash remap nodes, left for the connect
    phase to wire to the base control's dials.

    Arguments
        rigname (str): Name of rig component

    Return
        stretch_remap (str): Stretch remap node (-0.5 to 0.5)
        squash_remap (str): Squash remap node (-0.5 to 0.5)
    '''
    # Stretch remap: -10 to 10 -> -0.5 to 0.5
    stretch_remap = f'{rigname}_stretch_remap_multiplyDivide'
    if not cmds.objExists(stretch_remap):
        rt_maya.create_node('multiplyDivide', stretch_remap)
        cmds.setAttr(f'{stretch_remap}.operation', 1)  # multiply
        cmds.setAttr(f'{stretch_remap}.input2X', 0.05)

    # Squash remap: -10 to 10 -> -0.5 to 0.5
    squash_remap = f'{rigname}_squash_remap_multiplyDivide'
    if not cmds.objExists(squash_remap):
        rt_maya.create_node('multiplyDivide', squash_remap)
        cmds.setAttr(f'{squash_remap}.operation', 1)  # multiply
        cmds.setAttr(f'{squash_remap}.input2X', 0.05)

    logger.trace(f"Created remap nodes '{stretch_remap}' '{squash_remap}'")
    return stretch_remap, squash_remap

def create_stretch(rigname, joints, curvelen, stretch_remap, typ):
    '''
    Create stretch calculation node network.

    IK: Reactive stretch only (curve length / initial length). The dial
        reaches IK through the controls (connect_stretch_to_ik_controls)
    FK: User stretch only (0 to 2 range)

    Arguments
        rigname (str): Name of rig component
        joints (str list): list of joints
        curvelen (str): Curve length node
        typ (str): Rig type identifier (TYPE_IK, TYPE_FK)

    Return
        stretch_ratio (str): Stretch ratio multiplier
    '''
    if cmds.nodeType(curvelen) == 'curveInfo':
        crvlen = f'{curvelen}.arcLength'
        initial_len = cmds.getAttr(f'{curvelen}.initial_length')
    elif cmds.nodeType(curvelen) == 'remapValue':
        crvlen = f'{curvelen}.outValue'
        initial_len = cmds.getAttr(f'{curvelen}.outputMax')
    else:
        abort_build(logger, f'Unrecognized curvelen {curvelen}')
        return
    logger.trace(f'curvelen {curvelen} initial_len {initial_len:.3f}')

    if initial_len <= 0:
        # Degenerate rest length would make the reactive ratio divide
        # by zero; fall back to a neutral rest length
        logger.warning(f'{typ}_{rigname}: initial_len {initial_len} '
                       'invalid, using 1.0')
        initial_len = 1.0

    if typ == rt_constants.TYPE_IK:
        # IK: Reactive stretch based on current curve length
        # (nodes are reused on re-runs; only connections are refreshed)

        # (multiplyDivide) reactive stretch ratio (current_len / initial_len)
        stretch_reactive = f'{typ}_{rigname}_stretch_reactive_multiplyDivide'
        if not cmds.objExists(stretch_reactive):
            rt_maya.create_node('multiplyDivide', stretch_reactive)
        cmds.setAttr(f'{stretch_reactive}.operation', 2)  # divide
        rt_maya.ensure_connect(crvlen, f'{stretch_reactive}.input1X')

        # The curve grows with the controls' scale, so the rest length is
        # scaled with it; otherwise a global scale of 2 reads as a stretch
        # of 2, which also sits on the clamp's ceiling
        rest_world = f'{typ}_{rigname}_rest_world_multDoubleLinear'
        if not cmds.objExists(rest_world):
            rt_maya.create_node('multDoubleLinear', rest_world)
        cmds.setAttr(f'{rest_world}.input1', initial_len)
        rt_maya.ensure_connect(global_scale_plug(rigname), f'{rest_world}.input2')
        rt_maya.ensure_connect(f'{rest_world}.output', f'{stretch_reactive}.input2X')

        # The reactive ratio IS the whole IK ratio. The dial spreads the
        # controls instead (connect_stretch_to_ik_controls).
        #
        # Older rigs have a preserveVolume blend and a user sum here, which
        # must go. remove_nodes, not cmds.delete: both are BETWEEN the
        # reactive node and the clamp, and a delete could cascade into them.
        rt_maya.remove_nodes(
            [f'{typ}_{rigname}_stretch_preservevol_blendTwoAttr',
             f'{typ}_{rigname}_stretch_user_plusMinusAverage'])

        # (clamp) stretch_ratio
        stretch_ratio = f'{typ}_{rigname}_stretch_ratio'
        if not cmds.objExists(stretch_ratio):
            rt_maya.create_node('clamp', stretch_ratio)
        rt_maya.ensure_connect(f'{stretch_reactive}.outputX', f'{stretch_ratio}.inputR')
        cmds.setAttr(f'{stretch_ratio}.minR', 0.1)
        cmds.setAttr(f'{stretch_ratio}.maxR', 2.0)
        _connect_stretch_length(rigname, stretch_ratio, typ)

    elif typ == rt_constants.TYPE_FK:
        # Slider only. Nothing in variable FK pulls the tip, so there is no
        # goal length to react to, and the FK curveInfo cannot supply one:
        # that curve is skinned to the FK joints, so a length driving the
        # stretch would be measuring what the stretch moved.

        # A rebuild can meet a doubling node in this slot with nothing
        # reading it, which would sit in the graph as an orphan.
        stretch_double = f'{typ}_{rigname}_stretch_double_multiplyDivide'
        rt_maya.remove_nodes([stretch_double])

        # The remap scales the -10..10 dial to -0.5..0.5, the same term IK
        # adds to its reactive ratio, so one dial value means one amount of
        # stretch in either mode.
        stretch_pma = f'{typ}_{rigname}_stretch_user_plusMinusAverage'
        if not cmds.objExists(stretch_pma):
            rt_maya.create_node('plusMinusAverage', stretch_pma)
        cmds.setAttr(f'{stretch_pma}.operation', 1)  # sum
        cmds.setAttr(f'{stretch_pma}.input1D[0]', 1)  # Base ratio = 1
        rt_maya.ensure_connect(f'{stretch_remap}.outputX', f'{stretch_pma}.input1D[1]')

        # (clamp) stretch_ratio
        stretch_ratio = f'{typ}_{rigname}_stretch_ratio'
        if not cmds.objExists(stretch_ratio):
            rt_maya.create_node('clamp', stretch_ratio)
        rt_maya.ensure_connect(f'{stretch_pma}.output1D', f'{stretch_ratio}.inputR')
        cmds.setAttr(f'{stretch_ratio}.minR', 0.1)
        cmds.setAttr(f'{stretch_ratio}.maxR', 2.0)

        # The FK rest offset sits in an offsetParentMatrix, so the translate
        # channel carries only what stretch adds on top: the length less
        # its rest of 1 (see create_joint_mult).
        #
        # Read from the CLAMPED ratio and shared by every joint. The clamp
        # is what bounds how far the tail can stretch, and a delta taken
        # upstream of it would let length run past a bound that thickness
        # still obeys. Global scale comes in after the clamp, since it is
        # not stretch.
        length = _connect_stretch_length(rigname, stretch_ratio, typ)
        stretch_delta = fk_stretch_delta(rigname, typ)
        if not cmds.objExists(stretch_delta):
            rt_maya.create_node('plusMinusAverage', stretch_delta)
        cmds.setAttr(f'{stretch_delta}.operation', 2)  # subtract
        rt_maya.ensure_connect(f'{length}.output',
                               f'{stretch_delta}.input1D[0]')
        cmds.setAttr(f'{stretch_delta}.input1D[1]', 1)

    else:
        abort_build(logger, f'Invalid TYPE {typ}. Choose TYPE_FK or TYPE_IK.')

    return stretch_ratio

def create_squash(rigname, curvelen, squash_remap, stretch_ratio, typ):
    '''
    Create the squash node network: ratio^-0.5 blended by preserveVolume
    and trimmed by the squash dial.

    Arguments
        rigname (str): Name of rig component
        curvelen (str): Curve length node
        squash_remap (str): Squash remap node (-0.5 to 0.5)
        stretch_ratio (str): Stretch ratio multiplier
        typ (str): Rig type identifier (TYPE_FK or TYPE_IK)

    Return
        squash_blend (str): Volume preservation blend (reactive squash)
        squash_pma (str): Reactive squash + user squash
    '''
    if cmds.nodeType(curvelen) == 'curveInfo':
        crvlen = f'{curvelen}.arcLength'
    elif cmds.nodeType(curvelen) == 'remapValue':
        crvlen = f'{curvelen}.outValue'
    else:
        abort_build(logger, f'Unrecognized curvelen {curvelen}')

    # (multiplyDivide) squash_vol: inverse sqrt for volume preservation
    # Shared between FK and IK builds. With both built, the connect phase
    # puts a switch on the active mode here (connect_squash_to_active_mode).
    # FK gives way only to a LIVE IK ratio. A rebuild without IK leaves its
    # ratio node behind undriven, and thickness would then never change.
    squash_vol = f'{rigname}_squash_volume_multiplyDivide'
    if not cmds.objExists(squash_vol):
        rt_maya.create_node('multiplyDivide', squash_vol)
        cmds.setAttr(f'{squash_vol}.operation', 3)  # power
        cmds.setAttr(f'{squash_vol}.input2X', -0.5)
    if typ == rt_constants.TYPE_IK or not driven_source(f'{squash_vol}.input1X'):
        rt_maya.ensure_connect(f'{stretch_ratio}.outputR', f'{squash_vol}.input1X')

    # (blendTwoAttr) squash_blend: blend volume preservation on/off
    squash_blend = f'{rigname}_squash_volume_blendTwoAttr'
    if not cmds.objExists(squash_blend):
        rt_maya.create_node('blendTwoAttr', squash_blend)
        cmds.setAttr(f'{squash_blend}.input[0]', 1.0)
        rt_maya.ensure_connect(f'{squash_vol}.outputX', f'{squash_blend}.input[1]')
        # preserveVolume connection made later in connect phase

    # (plusMinusAverage) squash_pma: add user squash control
    squash_pma = f'{rigname}_squash_user_plusMinusAverage'
    if not cmds.objExists(squash_pma):
        rt_maya.create_node('plusMinusAverage', squash_pma)
        cmds.setAttr(f'{squash_pma}.operation', 1)  # sum
        rt_maya.ensure_connect(f'{squash_blend}.output', f'{squash_pma}.input1D[0]')
        rt_maya.ensure_connect(f'{squash_remap}.outputX', f'{squash_pma}.input1D[1]')

    logger.trace(f"Created squash nodes '{squash_vol}' '{squash_blend}' '{squash_pma}'")
    return squash_blend, squash_pma

def create_world_scale(rigname, squash_pma):
    '''
    Create the node that scales thickness with the rig, so a global scale
    of g makes the tail g times thicker as well as g times longer.

    Arguments
        rigname (str): Name of rig component
        squash_pma (str): Reactive squash + user squash

    Return
        squash_world (str): Thickness at the rig's global scale
    '''
    scale_grp = rt_naming.fstr(rigname, rt_constants.SCALE_GRP)

    # Set scale visibility for scale group
    for axis in 'XYZ':
        if cmds.attributeQuery(f'scale{axis}', n=scale_grp, ex=1):
            cmds.setAttr(f'{scale_grp}.scale{axis}', k=0, cb=1, l=0)

    # Rigs built before thickness followed global scale divided it by the
    # square of the scale through this node
    rt_maya.remove_nodes([f'{rigname}_scale_world_multiplyDivide'])

    # Operation and inputs set on every build, not only at creation, so an
    # existing rig's node is brought up to date by a light rebuild
    squash_world = f'{rigname}_squash_world_multiplyDivide'
    if not cmds.objExists(squash_world):
        rt_maya.create_node('multiplyDivide', squash_world)
    cmds.setAttr(f'{squash_world}.operation', 1)  # multiply
    rt_maya.ensure_connect(f'{squash_pma}.output1D', f'{squash_world}.input1X')
    rt_maya.ensure_connect(global_scale_plug(rigname), f'{squash_world}.input2X')

    logger.trace(f"Created world scale node '{squash_world}'")
    return squash_world

def create_joint_mult(rigname, joints, typ):
    '''
    Create the per-joint multiply nodes, left for the connect phase to
    wire.

    For stretch: scale the joint's rest bone offset. IK multiplies its
        translateX by the ratio; FK multiplies its whole offset vector by
        (ratio - 1), because its rest already sits in an SDK group's
        offsetParentMatrix (see sdk_rest_offset).
    For squash: multiply base squash by per-joint scale attribute

    Arguments
        rigname (str): Name of rig component
        joints (str list): List of joint names to apply stretch to
        typ (str): Rig type identifier (TYPE_FK or TYPE_IK)

    Return
        stretch_jnt_mult (str list): Stretch joint multiplier nodes
        squash_jnt_mult (str list): Squash joint multiplier nodes
    '''
    logger.trace(f"{rigname}: Create joint multiply nodes")
    # Stretch multiply nodes
    stretch_jnt_mult = list()
    if typ == rt_constants.TYPE_IK:
        for i, jnt in enumerate(joints[1:], 1):  # Skip first joint
            jnt_mult = f'{typ}_{rigname}_stretch_{i:02d}_multiplyDivide'
            if not cmds.objExists(jnt_mult):
                rt_maya.create_node('multiplyDivide', jnt_mult)
                cmds.setAttr(f'{jnt_mult}.operation', 1)  # multiply
            cmds.setAttr(f'{jnt_mult}.input1X', cmds.getAttr(f'{jnt}.translateX'))
            stretch_jnt_mult.append(jnt_mult)

    elif typ == rt_constants.TYPE_FK:
        # The whole rest offset rather than its aim component alone, so a
        # curved rest pose stretches along the bone (see sdk_rest_offset).
        # The multiply therefore runs on all three channels.
        for i, jnt in enumerate(joints[1:], 1):  # Skip first joint
            jnt_mult = f'{typ}_{rigname}_stretch_{i:02d}_multiplyDivide'
            # SDK groups are named for the joint's OWN number
            # (create_sdk_groups), which matches its position in the list
            # only on a chain numbered from zero.
            NN = rt_naming.get_index_from_name(jnt)
            first_sdk = rt_naming.fstr(rigname, rt_constants.SDK_GRP, typ, NN, 1)
            if not cmds.objExists(jnt_mult):
                rt_maya.create_node('multiplyDivide', jnt_mult)
                cmds.setAttr(f'{jnt_mult}.operation', 1)  # multiply
            if not cmds.objExists(first_sdk):
                logger.warning(f'SDK group {first_sdk} does not exist')
                stretch_jnt_mult.append(jnt_mult)
                continue
            rest = sdk_rest_offset(first_sdk)
            if rest is None:
                # A zero multiply holds the joint at its rest length rather
                # than scaling an offset with no direction to scale along
                logger.warning(f"'{first_sdk}' has a degenerate rest "
                               f"offset; '{jnt}' will not stretch")
                rest = (0, 0, 0)
            cmds.setAttr(f'{jnt_mult}.input1', *rest, type='double3')
            stretch_jnt_mult.append(jnt_mult)

    # Squash multiply nodes
    squash_jnt_mult = list()
    for i, jnt in enumerate(rt_constants.JOINTS_BN[rigname]):
        jnt_mult = f'{rigname}_squash_{i:02d}_multiplyDivide'
        if not cmds.objExists(jnt_mult):
            rt_maya.create_node('multiplyDivide', jnt_mult)
            cmds.setAttr(f'{jnt_mult}.operation', 1)  # multiply
            # Unit scale until connect_joint_squash wires it: the matrix
            # network divides by this output (squashInv) before then, and
            # Maya's default input of 0 warns once per joint
            cmds.setAttr(f'{jnt_mult}.input1', 1, 1, 1, type='double3')
        squash_jnt_mult.append(jnt_mult)

    return stretch_jnt_mult, squash_jnt_mult


# CONNECT NODES ========================================================

def connect_preserve_volume(rigname, basectrl, squash_blend):
    '''
    Connect preserveVolume attribute to the squash blend.

    preserveVolume is a THICKNESS dial only. In the IK length path,
    'preserveVolume = 0' would hold the ratio at 1.0, and the joints could
    not follow their own curve.

    Arguments
        rigname (str): Name of rig component
        basectrl (str): Name of basectrl
        squash_blend (str): Volume preservation blend (reactive squash)
    '''
    logger.trace(f"{rigname}: Connect preserveVolume to blend")
    if not cmds.attributeQuery('preserveVolume', n=basectrl, ex=1):
        logger.warning(f'preserveVolume attribute not found on {basectrl}')
        return

    # resolved_plug: override condition output when the main controller
    # dashboard is active, the basectrl attribute otherwise
    preservevol_src = rt_ctrlall.resolved_plug(rigname, 'preserveVolume')

    # Connect to squash blend
    if cmds.objExists(squash_blend):
        rt_maya.ensure_connect(preservevol_src,
                               f'{squash_blend}.attributesBlender')

def connect_world_scale(rigname, basectrl):
    '''
    Constrain scale_grp to basectrl, which is what makes global_scale_plug
    read the rig's global scale.

    Arguments
        rigname (str): Name of rig component
        basectrl (str): Name of basectrl
    '''
    logger.trace(f"{rigname}: Connect world scale")
    scale_grp = rt_naming.fstr(rigname, rt_constants.SCALE_GRP)
    if not cmds.objExists(scale_grp):
        abort_build(logger, f'Scale group not found: {scale_grp}')

    # Constrain scale group to basectrl
    scale_constr = rt_maya.get_constraint(scale_grp, typ='scaleConstraint')
    if not scale_constr:
        scale_constr = cmds.scaleConstraint(basectrl, scale_grp, mo=1)[0]

def connect_squash_to_active_mode(rigname):
    '''
    Feed thickness the stretch ratio of the mode the tail is in: FK's in
    FK mode, IK's in the three IK modes.

    In FK mode nothing drives the IK curve, so its ratio is for a chain the
    joints are not following. The switch reads the same plug and threshold
    as the BN blend (rig_tail_matrix), so thickness changes mode exactly
    when the joints do.

    Arguments
        rigname (str): Name of rig component
    '''
    fk_mode = rt_constants.ikfk_fk_mode_index()
    fk_ratio = f'{rt_constants.TYPE_FK}_{rigname}_stretch_ratio'
    ik_ratio = f'{rt_constants.TYPE_IK}_{rigname}_stretch_ratio'
    squash_vol = f'{rigname}_squash_volume_multiplyDivide'
    if fk_mode is None or not all(cmds.objExists(n) for n in
                                  (fk_ratio, ik_ratio, squash_vol)):
        return
    select = f'{rigname}_squash_mode_condition'
    if not cmds.objExists(select):
        rt_maya.create_node('condition', select)
    cmds.setAttr(f'{select}.operation', 2)  # greater than
    cmds.setAttr(f'{select}.secondTerm', fk_mode - 0.5)
    rt_maya.ensure_connect(rt_ctrlall.ikfk_driver(rigname), f'{select}.firstTerm')
    rt_maya.ensure_connect(f'{fk_ratio}.outputR', f'{select}.colorIfTrueR')
    rt_maya.ensure_connect(f'{ik_ratio}.outputR', f'{select}.colorIfFalseR')
    rt_maya.ensure_connect(f'{select}.outColorR', f'{squash_vol}.input1X')

def connect_joint_squash(rigname, basectrl, squash_world):
    '''
    Connect squash to the BN joints' scaleY/Z, through the per-joint
    multiply nodes so a parent's scale does not nest into its children's.

    Arguments
        rigname (str): Name of rig component
        basectrl (str): Name of basectrl
        squash_world (str): World scale compensation node
    '''
    logger.trace(f"{rigname}: Connect joint squash")
    if not cmds.objExists(squash_world):
        abort_build(logger, f'Missing squash world node: {squash_world}')

    for i, jnt in enumerate(rt_constants.JOINTS_BN[rigname]):
        jnt_mult = f'{rigname}_squash_{i:02d}_multiplyDivide'
        if not cmds.objExists(jnt_mult):
            logger.warning(f'Joint multiply node not found: {jnt_mult}')
            continue

        # Check if jntScaleYZ attribute exists
        jnt_scale_attr = f'jntScaleYZ{i:02}'
        if not cmds.attributeQuery(jnt_scale_attr, n=basectrl, ex=1):
            logger.warning(f'Attribute {jnt_scale_attr} not found on {basectrl}')
            continue

        # Connect squash network to joint
        rt_maya.ensure_connect(f'{squash_world}.outputX', f'{jnt_mult}.input1Y')
        rt_maya.ensure_connect(f'{squash_world}.outputX', f'{jnt_mult}.input1Z')
        rt_maya.ensure_connect(f'{basectrl}.{jnt_scale_attr}', f'{jnt_mult}.input2Y')
        rt_maya.ensure_connect(f'{basectrl}.{jnt_scale_attr}', f'{jnt_mult}.input2Z')

        # Apply to joint
        rt_maya.ensure_connect(f'{jnt_mult}.outputY', f'{jnt}.scaleY')
        rt_maya.ensure_connect(f'{jnt_mult}.outputZ', f'{jnt}.scaleZ')

def connect_ik_stretch_to_joints(rigname, joints, length, typ):
    '''
    Connect IK stretch to joints.

    Arguments
        rigname (str): Name of rig component
        joints (list): List of joint names to apply squash to
        length (str): Stretch length node (see stretch_length)
        typ (str): Rig type identifier (TYPE_IK, TYPE_FK)
    '''
    logger.trace(f"{rigname}: Connect IK stretch to joints")
    if not cmds.objExists(length):
        abort_build(logger, f'Stretch length node not found: {length}')

    for i, jnt in enumerate(joints[1:], 1):  # Skip first joint
        jnt_mult = f'{typ}_{rigname}_stretch_{i:02d}_multiplyDivide'
        if not cmds.objExists(jnt_mult):
            logger.warning(f'Joint multiply node not found: {jnt_mult}')
            continue

        rt_maya.ensure_connect(f'{length}.output', f'{jnt_mult}.input2X')
        # Connect to joint translateX
        rt_maya.ensure_connect(f'{jnt_mult}.outputX', f'{jnt}.translateX')

# The SplineIK set, in rt_constants.SPLINE_CONTROLS order, and the subset
# the spread drives. 'bot' is the anchor at the base of the tail, and 'mid'
# is parentConstrained to bot and top (constrain_spline_controls) - it
# follows them already, and its translate is not ours to drive.
SPLINE_ROLES = ('bot', 'bot_sml', 'mid', 'top_sml', 'top', 'mid_rot')
# Which rule a role spreads by is decided by its PARENT, not by its place in
# the row. bot_sml is under bot, top under mid_rot and top_sml under top, so
# each of those translates is a segment. mid_rot is under the BASE CONTROL,
# like bot and mid, so its translate is a whole offset from the base.
SPLINE_NESTED_ROLES = ('bot_sml', 'top', 'top_sml')
SPLINE_ANCHOR_ROLE = 'bot'
SPLINE_FLAT_ROLES = ('mid_rot',)


def connect_stretch_to_ik_controls(rigname, stretch_remap, typ=rt_constants.TYPE_IK):
    '''
    Spread all three IK control sets along the tail from the stretch dial.

    The IK ratio only follows the curve, so the dial has to lengthen the
    CURVE, by moving the controls. SplineIK, IK and Float share one spline,
    and so they share one ratio and one spread factor. Only the rule
    differs, see spread_nested and spread_flat.

    All three spread at once, whichever mode is active. Only the active
    set drives the clusters (setup_switch_ik), and a switch with the dial
    set doesn't move the tail.

    Every set spreads about its own FIRST control. SplineIK needs both
    rules for that, since mid_rot is under the base control and not under
    another spline control.

    Nothing here reads the curve, its length or the joints, which would make
    a cycle. The factor is the dial and a rest vector baked at build.

    Arguments
        rigname (str): Name of rig component
        stretch_remap (str): Stretch dial scaled to -0.5..0.5
        typ (str): Rig type identifier (TYPE_IK)
    '''
    logger.trace(f'{rigname}: Spread the IK control sets from the stretch dial')
    factor = spread_factor_node(rigname, stretch_remap, typ)

    built = set()
    built |= spread_nested(rigname, 'ik', ik_control_groups(rigname, typ)[1:],
                           factor, typ)

    spline = spline_control_groups(rigname, typ)
    if SPLINE_ANCHOR_ROLE in spline:
        built |= spread_flat(
            rigname, 'spline_base',
            [spline[SPLINE_ANCHOR_ROLE]]
            + [spline[role] for role in SPLINE_FLAT_ROLES if role in spline],
            factor, typ)
    built |= spread_nested(rigname, 'spline',
                           [spline[role] for role in SPLINE_NESTED_ROLES
                            if role in spline], factor, typ)

    built |= spread_flat(rigname, 'float',
                         float_control_groups(rigname, typ), factor, typ)

    # Which node drives which group is decided by the set's name and the
    # group's place in it, so a set that gains or loses a role renames its
    # whole row. Anything this pass did not write belongs to an older
    # layout and would sit driving nothing.
    stale = [node for node in cmds.ls(f'{typ}_{rigname}_spread_*') or []
             if node not in built and node != factor]
    if stale:
        rt_maya.remove_nodes(stale)

def spread_factor_node(rigname, stretch_remap, typ=rt_constants.TYPE_IK):
    '''
    The one number every control set scales its rest offset by: 1 + dial.

    Shared across the three sets. If one spread by a different amount, a
    mode switch would move the tail.

    Arguments
        rigname (str): Name of rig component
        stretch_remap (str): Stretch dial scaled to -0.5..0.5
        typ (str): Rig type identifier (TYPE_IK)

    Return
        str: plusMinusAverage node name
    '''
    node = f'{typ}_{rigname}_spread_factor_plusMinusAverage'
    if not cmds.objExists(node):
        rt_maya.create_node('plusMinusAverage', node)
    cmds.setAttr(f'{node}.operation', 1)  # sum
    cmds.setAttr(f'{node}.input1D[0]', 1)
    rt_maya.ensure_connect(f'{stretch_remap}.outputX', f'{node}.input1D[1]')
    return node

def spread_nested(rigname, setname, ctrlgrps, factor, typ=rt_constants.TYPE_IK):
    '''
    Scale each group's rest SEGMENT by the factor.

    For the sets whose controls nest: IK's single row, and SplineIK's two
    chains (bot -> bot_sml, and mid_rot -> top -> top_sml). Each group's
    translate is the offset from the control above it, so scaling every
    segment scales the chain about its base. No control has to read another.

    The caller drops the anchor group. It holds where the chain STARTS, and
    scaling it would slide the tail off its base.

    Arguments
        rigname (str): Name of rig component
        setname (str): Control set tag for node names ('ik', 'spline')
        ctrlgrps (list): Control groups to drive, anchor already dropped
        factor (str): Spread factor node
        typ (str): Rig type identifier (TYPE_IK)

    Return
        set: Nodes this wrote, for the caller's stale sweep
    '''
    built = set()
    for i, ctrlgrp in enumerate(ctrlgrps, 1):
        mult = f'{typ}_{rigname}_spread_{setname}_{i:02d}_multiplyDivide'
        if not cmds.objExists(mult):
            rt_maya.create_node('multiplyDivide', mult)
            cmds.setAttr(f'{mult}.operation', 1)  # multiply
        cmds.setAttr(f'{mult}.input1', *spread_rest(ctrlgrp), type='double3')
        for axis in 'XYZ':
            rt_maya.ensure_connect(f'{factor}.output1D', f'{mult}.input2{axis}')
        drive_group_translate(ctrlgrp, f'{mult}.output')
        built.add(mult)
    return built

def spread_flat(rigname, setname, ctrlgrps, factor, typ=rt_constants.TYPE_IK):
    '''
    Scale each group's rest offset FROM THE FIRST CONTROL by the factor.

    For groups that are directly under the base control: every Float control
    and SplineIK's mid_rot. Each translate is measured from the base.

    Scaling that whole offset would move the first control too, which the
    nested sets leave in place. So the anchor is subtracted and added back::

        translate = rest_1 + (rest_i - rest_1) * factor

    Arguments
        rigname (str): Name of rig component
        setname (str): Control set tag for node names ('float', 'spline')
        ctrlgrps (list): Control groups, base first, anchor included
        factor (str): Spread factor node
        typ (str): Rig type identifier (TYPE_IK)

    Return
        set: Nodes this wrote, for the caller's stale sweep
    '''
    built = set()
    if len(ctrlgrps) < 2:
        logger.warning(f'{rigname}: fewer than two {setname} control groups, '
                       'so the stretch dial has no row to spread')
        return built

    anchor = spread_rest(ctrlgrps[0])
    for i, ctrlgrp in enumerate(ctrlgrps[1:], 1):
        rest = spread_rest(ctrlgrp)
        span = [rest[k] - anchor[k] for k in range(3)]

        mult = f'{typ}_{rigname}_spread_{setname}_{i:02d}_multiplyDivide'
        if not cmds.objExists(mult):
            rt_maya.create_node('multiplyDivide', mult)
            cmds.setAttr(f'{mult}.operation', 1)  # multiply
        cmds.setAttr(f'{mult}.input1', *span, type='double3')
        for axis in 'XYZ':
            rt_maya.ensure_connect(f'{factor}.output1D', f'{mult}.input2{axis}')

        pma = f'{typ}_{rigname}_spread_{setname}_{i:02d}_plusMinusAverage'
        if not cmds.objExists(pma):
            rt_maya.create_node('plusMinusAverage', pma)
        cmds.setAttr(f'{pma}.operation', 1)  # sum
        rt_maya.ensure_connect(f'{mult}.output', f'{pma}.input3D[0]')
        cmds.setAttr(f'{pma}.input3D[1]', *anchor, type='double3')

        drive_group_translate(ctrlgrp, f'{pma}.output3D')
        built |= {mult, pma}
    return built

def drive_group_translate(ctrlgrp, plug):
    '''
    Connect a double3 plug onto a control group's translate.

    Maya refuses a compound connection while a child plug is driven, and
    force does not cover it (see connect_fk_stretch_to_joints), so the
    channels come apart first.

    Arguments
        ctrlgrp (str): Control group
        plug (str): double3 output plug to drive it with
    '''
    for axis in 'XYZ':
        rt_maya.break_connection(f'{ctrlgrp}.translate{axis}')
    rt_maya.ensure_connect(plug, f'{ctrlgrp}.translate')

def numbered_control_groups(rigname, template, typ=rt_constants.TYPE_IK):
    '''
    The groups of a NUM_CTRL_IK-long control set, base first.

    Arguments
        rigname (str): Name of rig component
        template (str): Control naming template
        typ (str): Rig type identifier (TYPE_IK)

    Return
        ctrlgrps (list): Control group names, in row order
    '''
    ctrlgrps = list()
    for NN in range(1, rt_constants.NUM_CTRL_IK+1):
        ctrl = rt_naming.fstr(rigname, template, typ, NN)
        ctrlgrp = f'{ctrl}_{rt_constants.GRP}'
        if cmds.objExists(ctrlgrp):
            ctrlgrps.append(ctrlgrp)
        else:
            logger.warning(f"Control group '{ctrlgrp}' does not exist")
    return ctrlgrps

def ik_control_groups(rigname, typ=rt_constants.TYPE_IK):
    '''The groups of the IK set.'''
    return numbered_control_groups(rigname, rt_constants.SPLINE_IK_CTRL, typ)

def float_control_groups(rigname, typ=rt_constants.TYPE_IK):
    '''The groups of the Float set.'''
    return numbered_control_groups(rigname, rt_constants.SPLINE_FLOAT_CTRL, typ)

def spline_control_groups(rigname, typ=rt_constants.TYPE_IK):
    '''
    The SplineIK control groups by role, skipping any that are missing.

    Keyed rather than indexed: this set is a fixed six with its own
    hierarchy, and which rule a group spreads by depends on which one it
    is, not on where it sits in a list (see SPLINE_NESTED_ROLES).

    Arguments
        rigname (str): Name of rig component
        typ (str): Rig type identifier (TYPE_IK)

    Return
        groups (dict): role -> control group name
    '''
    groups = dict()
    for role, template in zip(SPLINE_ROLES, rt_constants.SPLINE_CONTROLS):
        ctrl = rt_naming.fstr(rigname, template, typ)
        ctrlgrp = f'{ctrl}_{rt_constants.GRP}'
        if cmds.objExists(ctrlgrp):
            groups[role] = ctrlgrp
        else:
            logger.warning(f"Spline control group '{ctrlgrp}' does not exist")
    return groups

def spread_rest(ctrlgrp):
    '''
    A control group's rest translate, cached on the group itself.

    Once the spread network drives the group its translate reads the
    CURRENT spread, so a rebuild that re-baked it would fold the dial into
    the rest and compound it every time. Cached once on first build, the
    same guard set_curveinfo_stretch puts on initial_length.

    What the value MEANS depends on the set: a segment from the control
    above for the nested sets, an offset from the base control for Float.
    Both are just the group's own translate at rest.

    Arguments
        ctrlgrp (str): Control group

    Return
        rest (tuple): Rest translate in the group's parent frame
    '''
    if not cmds.attributeQuery(REST_SEGMENT_ATTR, node=ctrlgrp, exists=True):
        cmds.addAttr(ctrlgrp, ln=REST_SEGMENT_ATTR, at='double3')
        for axis in 'XYZ':
            cmds.addAttr(ctrlgrp, ln=f'{REST_SEGMENT_ATTR}{axis}', at='double',
                         parent=REST_SEGMENT_ATTR)
        cmds.setAttr(f'{ctrlgrp}.{REST_SEGMENT_ATTR}',
                     *cmds.getAttr(f'{ctrlgrp}.translate')[0], type='double3')
    return cmds.getAttr(f'{ctrlgrp}.{REST_SEGMENT_ATTR}')[0]

def connect_fk_stretch_to_joints(rigname, joints, stretch_delta, typ):
    '''
    Connect FK stretch to SDK groups.

    Each joint's multiply holds its rest bone offset in the SDK group's
    local frame (create_joint_mult). Multiplying by (ratio - 1) and writing
    to translate ADDS to the rest in the group's offsetParentMatrix, which
    puts the joint at rest * ratio, as in IK.

    At ratio 1 the channel is at 0, its built rest, so a rebuild over a
    stretched rig cannot take the pose for rest.

    Joint 0 is skipped, as in IK, which also leaves its translate to the
    'offset' dial driving the same channel one layer up (see
    rig_tail_fk.connect_twist_roll).

    Arguments
        rigname (str): Name of rig component
        joints (list): List of joint names to apply stretch to
        stretch_delta (str): Stretch delta node, (ratio - 1)
        typ (str): Rig type identifier (TYPE_FK)
    '''
    logger.trace(f"{rigname}: Connect FK stretch to SDK groups")

    if not cmds.objExists(stretch_delta):
        abort_build(logger, f'Stretch delta node not found: {stretch_delta}')

    for i, jnt in enumerate(joints[1:], 1):  # Skip first joint
        jnt_mult = f'{typ}_{rigname}_stretch_{i:02d}_multiplyDivide'
        NN = rt_naming.get_index_from_name(jnt)
        first_sdk = rt_naming.fstr(rigname, rt_constants.SDK_GRP, typ, NN, 1)
        if not cmds.objExists(jnt_mult):
            logger.warning(f'Joint multiply node not found: {jnt_mult}')
            continue
        if not cmds.objExists(first_sdk):
            logger.warning(f'SDK group not found: {first_sdk}')
            continue

        for axis in 'XYZ':
            rt_maya.ensure_connect(f'{stretch_delta}.output1D',
                                   f'{jnt_mult}.input2{axis}')

        # Maya refuses a compound connection while a child plug is driven,
        # and force does not cover it, so a rig holding translateX alone
        # needs its children cleared. break_connection also unlocks, which
        # is the state create_group leaves them in.
        for axis in 'XYZ':
            rt_maya.break_connection(f'{first_sdk}.translate{axis}')

        # The rest offset is a vector in this group's frame, not a length
        # on the aim axis, so all three channels carry it
        rt_maya.ensure_connect(f'{jnt_mult}.output', f'{first_sdk}.translate')


# MEASURE CURVE LENGTH =================================================

def set_curveinfo_stretch(rigname, curve, typ=''):
    '''
    Create the curveInfo the stretch ratio is measured from, and cache its
    rest length once.

    FK measures the skinned curve, IK the solver curve the ikHandle reads.
    The rest length is cached on first build only, so rebuilding a posed
    rig cannot adopt a stretched length as rest.

    Arguments
        curve (str): Name of curve
        rigname (str): Name of rig part
        typ (str): Rig type identifier (TYPE_FK or TYPE_IK)

    Return
        scale_curveinfo (str): Scaling curveInfo node
    '''
    if not cmds.objExists(curve):
        abort_build(logger, f'Curve {curve} does not exist')

    # Create curveInfo on curve (reused on re-run)
    scale_crvinfo = f'{typ}_{rigname}_scale_curveInfo'
    if not cmds.objExists(scale_crvinfo):
        rt_maya.create_node('curveInfo', scale_crvinfo)

    # Connect curve's worldSpace to curveInfo
    curve_shape = cmds.listRelatives(curve, s=1, ni=1)[0]
    rt_maya.ensure_connect(f'{curve_shape}.worldSpace[0]', f'{scale_crvinfo}.inputCurve')

    # Get initial_len and store as custom attribute; on re-run keep the
    # stored rest length instead of re-baking a possibly stretched curve
    cmds.dgeval(f'{scale_crvinfo}.arcLength')
    initial_len = cmds.getAttr(f'{scale_crvinfo}.arcLength')
    if not cmds.attributeQuery('initial_length', node=scale_crvinfo, exists=True):
        cmds.addAttr(scale_crvinfo, ln='initial_length', at='float', dv=initial_len)
    elif cmds.getAttr(f'{scale_crvinfo}.initial_length') <= 0 and initial_len > 0:
        # A zero rest length (from a failed earlier build) would divide
        # by zero downstream; refresh it from the current curve
        cmds.setAttr(f'{scale_crvinfo}.initial_length', initial_len)

    if initial_len <= 0:
        logger.warning(f"Curve '{curve}' - initial_len is invalid {initial_len:.3f}")
    else:
        logger.trace(f"Curve '{curve}' - initial_len {initial_len:.3f}")

    return scale_crvinfo

def fallback_curve_length(rigname, typ):
    '''
    Curve length from summed joint distances, for when the curve cannot be
    measured.

    Arguments
        rigname (str): Name of rig component
        typ (str): Rig type identifier (TYPE_IK, TYPE_FK)

    Return
        fallback_crvlen (str): fallback curve length remapValue node
    '''
    logger.warning(f"{typ}_{rigname}: Using fallback joint distance calculation")

    if typ == rt_constants.TYPE_FK:
        joints = rt_constants.JOINTS_FK[rigname]
    elif typ == rt_constants.TYPE_IK:
        joints = rt_constants.JOINTS_IK[rigname]
    else:
        abort_build(logger, f'Invalid TYPE {typ}. Choose TYPE_FK or TYPE_IK.')
        return None

    # Create remapValue node that outputs total joint chain length
    fallback_crvlen = f'{typ}_{rigname}_fallback_length'
    rt_maya.create_node('remapValue', fallback_crvlen)

    # Calculate total distance between joints
    total_distance = 0.0
    for i in range(1, len(joints)):
        pos1 = cmds.xform(joints[i-1], q=1, ws=1, t=1)
        pos2 = cmds.xform(joints[i], q=1, ws=1, t=1)
        distance = sum((pos2[j] - pos1[j]) ** 2 for j in range(3)) ** 0.5
        total_distance += distance

    # Set up the remap node to output this distance
    cmds.setAttr(f'{fallback_crvlen}.inputMin', 0)
    cmds.setAttr(f'{fallback_crvlen}.inputMax', 1)
    cmds.setAttr(f'{fallback_crvlen}.outputMin', 0)
    cmds.setAttr(f'{fallback_crvlen}.outputMax', total_distance)
    cmds.setAttr(f'{fallback_crvlen}.inputValue', 1)

    return fallback_crvlen


# SPLINE TWIST (IK) ====================================================

# Spline IK advanced-twist axis enums, keyed (axis, positive).
FORWARD_AXIS_ENUM = {('x', True): 0, ('x', False): 1,
                     ('y', True): 2, ('y', False): 3,
                     ('z', True): 4, ('z', False): 5}
UP_AXIS_ENUM = {('y', True): 0, ('y', False): 1,
                ('z', True): 3, ('z', False): 4,
                ('x', True): 6, ('x', False): 7}


def build_advanced_twist(ikhandle, start_obj, end_obj, start_vec, end_vec,
                         rigname):
    '''
    Build Spline IK advanced twist.

    The solver has to know the JOINT's local axes: which one runs down the
    chain and which is its up. Both come from ORIENT_AIM_AXIS and
    ORIENT_UP_AXIS, the Aim Axis and Up Axis of Tail Setup.

    The FORWARD axis is negative on a mirrored side whose aim runs
    child-to-parent (rt_mirror.aim_reversed). Without that, the chain twists
    along its whole length. The UP axis is the same on both sides, since
    each side has its own mirrored up objects.

    Arguments
        ikhandle (str): spline ik handle
        start_obj (str): First obj (cluster transform) for twist
        end_obj (str): Last obj (cluster transform) for twist
        start_vec (tuple): Start up vector
        end_vec (tuple): End up vector
        rigname (str): Rig part, for the mirrored-aim test
    '''
    aim = str(rt_constants.ORIENT_AIM_AXIS).strip().lower()
    up = str(rt_constants.ORIENT_UP_AXIS).strip().lower()
    forward_positive = not rt_mirror.aim_reversed(rigname)
    fwd_enum = FORWARD_AXIS_ENUM.get((aim, forward_positive))
    up_enum = UP_AXIS_ENUM.get((up, True))
    if fwd_enum is None or up_enum is None:
        logger.warning(f"{rigname}: Advanced twist: unusable aim '{aim}' or "
                       f"up '{up}' axis, leaving the solver's own defaults")
        fwd_enum = FORWARD_AXIS_ENUM[('x', forward_positive)]
        up_enum = UP_AXIS_ENUM[('z', True)]

    # advancedSplineIkTwist
    cmds.setAttr(f'{ikhandle}.dTwistControlEnable', 1)
    cmds.setAttr(f'{ikhandle}.dWorldUpType', 4)  # Rot up start/end
    cmds.setAttr(f'{ikhandle}.dForwardAxis', fwd_enum)
    cmds.setAttr(f'{ikhandle}.dWorldUpAxis', up_enum)
    # A wrong axis here twists a whole chain with nothing else to see, so
    # log it. At debug, since there is one line per rig part.
    logger.debug(f'{rigname}: Advanced twist: forward axis '
                 f'{"+" if forward_positive else "-"}{aim.upper()}, '
                 f'up +{up.upper()}')

    # Start / end obj
    rt_maya.ensure_connect(f'{start_obj}.xformMatrix', f'{ikhandle}.dWorldUpMatrix')
    rt_maya.ensure_connect(f'{end_obj}.xformMatrix', f'{ikhandle}.dWorldUpMatrixEnd')

    # Start / end vec
    cmds.setAttr(f'{ikhandle}.dWorldUpVectorX', start_vec[0])
    cmds.setAttr(f'{ikhandle}.dWorldUpVectorY', start_vec[1])
    cmds.setAttr(f'{ikhandle}.dWorldUpVectorZ', start_vec[2])
    cmds.setAttr(f'{ikhandle}.dWorldUpVectorEndX', end_vec[0])
    cmds.setAttr(f'{ikhandle}.dWorldUpVectorEndY', end_vec[1])
    cmds.setAttr(f'{ikhandle}.dWorldUpVectorEndZ', end_vec[2])
