'''
# rig_tail_fk.py
author: Daisy Jane @gnitemouse

Variable FK: a few controls that slide along a tail, each bending the joints
near it.

This header is a guide to the module. It explains what the animator sees,
follows the network step by step, and ends with how to change it and what to
watch for. For the attributes, see Variable FK in rig_tail_documentation.md.

USING IT

    rig_tail.rig_tail_fk builds the network once the FK curve and the
    controls exist:

        rt_fk.set_curveinfo_fk(rigname, curve, controls)
        group = rt_fk.create_sdk_groups(rigname, joints)
        layers = rt_fk.get_sdk_groups(joints)
        for n in range(rt_constants.NUM_CTRL_FK):
            rt_fk.falloff_rotation(rigname, n, joints, layers[n])

    rig_tail_connect adds twist, roll and offset, and the turn of the root.

WHAT A CONTROL HAS

        position    where it is: 0 at the base, 10 at the tip
        falloff     how far along the chain its bend goes
        rotate      the bend itself
        num_joints  how many joints are in range, to read only

HOW IT WORKS

    1. The control slides. Its position drives a pointOnCurveInfo on the FK
       curve, which places its group (set_curveinfo_fk).
    2. Each joint has a stack of groups above it: one for each variable FK
       control, and one for its individual control (create_sdk_groups). Each
       control turns its own layer, so the bends add up through the
       hierarchy.
    3. The bend fades with distance (falloff_rotation):

           weight = max(0, 1 - |joint_pos - ctrl_pos| / falloff)
           joint_rotation = rotation * weight / num_joints

       Because of num_joints, a wider falloff spreads the same bend over
       more joints. It doesn't add bend.
    4. A control also adds the rotation of the controls before it, so the
       tail bends as an FK chain does.
    5. connect_twist_roll gives the chain the twist, roll and offset
       attributes, which drive the IK spline handle too.
    6. connect_root_turn lets the up-vector base control turn the first
       joint. The tail then has a handle at its base in every mode.

POSITION AND JOINT_POS

    These two are not the same:

        position   what the animator sees. A fraction of the tail's length.
        joint_pos  what the network compares. A fraction of the curve's
                   parameter range, which pointOnCurveInfo needs.

    They differ wherever the bones have different lengths. A remapValue for
    each control turns the first into the second. Read it with
    control_position_plug, never from the attribute, so that a control bends
    the joints it is drawn on. falloff is in joint_pos units.

ADDING TO IT

    A new input that turns or moves the FK joints needs a channel of the
    stack that nothing else drives. These are taken:

        layer rotate             the variable FK controls
        first layer translate    stretch, and offset on the first joint
        SDK_JNT rotate           individual FK, twist and roll
        joint rotate             the root turn, on the first joint

    Twist and roll go through an add node, so an input can be added there.

THINGS TO WATCH FOR

    The number of nodes grows with controls times joints. Keep the network
    of one joint small.

    Twist gives every joint the same amount, and the hierarchy adds it up.
    Weighting it by joint would add it twice.

    FK offset is close to IK offset but not the same. IK moves the joints
    along the curve, and FK slides the whole chain. offset_unit_scale makes
    the attribute mean the same distance in both.

    connect_root_turn measures the frames of the joint and the control at
    build, so the rig must be at rest then. The build makes sure of that.

Functions:
    set_curveinfo_fk: make the controls slide along the curve
    control_position_plug: a control's position, in joint_pos units
    falloff_rotation: spread one control's rotation over its joints
    create_sdk_groups: the stack of groups above every FK joint
    get_sdk_groups: the existing groups, by layer
    put_jnt_under_sdk_groups: move a joint under its stack
    connect_twist_roll: the twist, roll and offset attributes for FK
    connect_root_turn: turn the first joint with the up-vector control
    offset_unit_scale: scene units for one unit of offset
    scale_root_offset: the first joint's share of the global scale

Credits:
- Variable FK based on elephant trunk rig by Jeff Brodsky (vimeo.com/72424469)
- Serguei Kalentchouk, 'Variable FK Revisited': the same method as a compiled
  C++ node, which needs fewer nodes but a plugin on every machine:
  https://medium.com/@k_serguei/variable-fk-revisited-9e8435c0c337
'''

import maya.cmds as cmds
from logger_config import logger_setup, abort_build
import rig_tail_constants as rt_constants
import rig_tail_naming as rt_naming
import rig_tail_maya as rt_maya
import rig_tail_math as rt_math
import rig_tail_ctrlall as rt_ctrlall
import rig_tail_mirror as rt_mirror
import rig_tail_stretch as rt_stretch

logger = logger_setup(__name__)


# ADD CURVEINFO (FK) ===================================================

def control_position_plug(control):
    '''
    The output plug of a control's position, in joint_pos units.

    Anything comparing a control against jnt.joint_pos must read this, not
    the raw attribute: the attribute is in tail length, joint_pos is a curve
    parameter fraction, and set_curveinfo_fk's remapValue is what converts
    between them.

    Falls back to the scaled attribute on an FK-only build that never ran
    set_curveinfo_fk, so there is no remap to read.

    Arguments
        control (str): Control node-name stem, e.g. 'FK_tail_01'

    Return
        str: plug name to connect from
    '''
    remap = f'{control}_position_remapValue'
    if cmds.objExists(remap):
        return f'{remap}.outValue'
    return f'{control}_control_position_multDoubleLinear.output'


def set_curveinfo_fk(rigname, curve, controls, typ=rt_constants.TYPE_FK):
    '''
    Slide each variable-FK control along the curve from its position attribute,
    by driving its parent group from a pointOnCurveInfo.

    The remapValue in that chain keeps a control drawn on the joints it
    rotates. poci.turnOnPercentage takes a fraction of the curve's parameter
    range, not of its length, and the two differ where the bones are uneven.
    The ramp has one point per joint, from that joint's length fraction to
    its Greville fraction. The points are sampled from the curve itself.

    falloff_rotation reads the same remap output through
    control_position_plug.

    The ramp is built from the rest curve, so the mapping is slightly off
    while the curve is stretched.

    Position, joint_pos and the curve parameter all run base to tip. Call
    after setting control attributes.

    Arguments
        rigname (str): Name of rig component
        curve (str): NURBS curve along joint chain
        controls (list): List of Variable FK control names
    '''
    logger.trace(f"{rigname}: Add control curveInfo")
    basectrl = rt_naming.fstr(rigname, rt_constants.BASECTRL)
    crvshape = cmds.listRelatives(curve, s=True, ni=True)[0]

    # Ramp points read from the curve, not from the joint list: the FK
    # curve has one CV per joint at the joint positions, so its CVs give
    # both measures, and its own degree keeps greville_fractions in step.
    num_cv, _spans, degree = rt_maya.get_num_cv(curve)
    cv_pos = [cmds.pointPosition(f'{curve}.cv[{i}]', w=True)
              for i in range(num_cv)]
    ramp_in = rt_math.length_fractions(cv_pos)
    ramp_out = rt_math.greville_fractions(num_cv, degree)

    for i, ctrl in enumerate(controls):
        NN = rt_naming.get_index_from_name(ctrl)
        ctrl_name = f'{typ}_{rigname}_{NN:02d}'

        # Create pointOnCurveInfo node
        poci = f'{ctrl_name}_pointOnCurveInfo'
        rt_maya.create_node('pointOnCurveInfo', poci)
        cmds.setAttr(f'{poci}.turnOnPercentage', 1)
        cmds.connectAttr(f'{crvshape}.worldSpace[0]', f'{poci}.inputCurve', f=1)

        # Get parent group above control
        ctrlgrp = cmds.listRelatives(ctrl, p=True, typ='transform')
        if ctrlgrp:
            ctrlgrp = ctrlgrp[0]
        else:
            abort_build(logger, f'Could not get parent of control {ctrl}.')

        # multDoubleLinear: Scale control position to range(0,1)
        ctrlpos = f'{ctrl_name}_control_position_multDoubleLinear'
        rt_maya.create_node('multDoubleLinear', ctrlpos)
        cmds.connectAttr(f'{ctrl}.position', f'{ctrlpos}.input1', f=1)
        cmds.setAttr(f'{ctrlpos}.input2', 0.1)
        # Output: f'{ctrlpos}.output' = scaled position (0-1)

        # remapValue: tail-length fraction -> curve parameter fraction.
        # One ramp point per joint, linear between them.
        remap = f'{ctrl_name}_position_remapValue'
        if not cmds.objExists(remap):
            rt_maya.create_node('remapValue', remap)
        for idx, (in_v, out_v) in enumerate(zip(ramp_in, ramp_out)):
            cmds.setAttr(f'{remap}.value[{idx}].value_Position', in_v)
            cmds.setAttr(f'{remap}.value[{idx}].value_FloatValue', out_v)
            cmds.setAttr(f'{remap}.value[{idx}].value_Interp', 1) # linear
        # Drop any ramp points left from a longer chain: an old entry past
        # the end of the new ramp would still be interpolated through
        for idx in cmds.getAttr(f'{remap}.value', mi=True) or []:
            if idx >= len(ramp_in):
                cmds.removeMultiInstance(f'{remap}.value[{idx}]', b=True)
        cmds.connectAttr(f'{ctrlpos}.output', f'{remap}.inputValue', f=1)
        cmds.connectAttr(f'{remap}.outValue', f'{poci}.parameter', f=1)

        # pointMatrixMult: Convert world position to local space
        pmm = f'{ctrl_name}_pointMatrixMult'
        rt_maya.create_node('pointMatrixMult', pmm)
        cmds.connectAttr(f'{basectrl}.worldInverseMatrix[0]', f'{pmm}.inMatrix', f=1)
        cmds.connectAttr(f'{poci}.position', f'{pmm}.inPoint', f=1)
        cmds.connectAttr(f'{pmm}.output', f'{ctrlgrp}.translate', f=1)


# FALLOFF ROTATION (FK) ================================================

def falloff_rotation(rigname, n, joints, sdks, typ=rt_constants.TYPE_FK):
    '''
    Distribute one control's rotation across the joints within its falloff.

    Each joint in range receives a share of the control's rotation on this
    control's SDK layer:

        weight = max(0, 1 - |joint_pos - ctrl_pos| / falloff)
        joint_rotation = rotation * weight / num_joints

    A symmetric linear tent: full strength under the control, fading to zero
    at either edge of the falloff. Dividing by num_joints means a wider
    falloff spreads the same total bend over more joints.

    rotation is this control's rotation plus that of every control before
    it, so the chain works as FK: bending control 1 moves 2 and 3 with it.

    Control attributes:
        position (0-10)   where the control sits, in tail-length units
        falloff (0.1-10)  how far along the chain it acts, in joint_pos units
                          (default 2)
        num_joints        joints currently in range, computed here from
                          falloff and reported back to the animator

    The weight comes from a single remapValue per joint. Its inputMin and
    inputMax are driven by ctrl_pos -/+ falloff. Those bounds are the same
    for every joint, so they are built once per control.

    A mirror multiply sits between the rotation sum and the weighting. On
    the mirrored side of an L/R pair the controls have a mirrored frame
    (rt_control.mirror_control_frames), with two axes pointing the other way
    from the joints'. Those two are negated here.

    Comparisons against jnt.joint_pos go through control_position_plug, so
    a control rotates the joints it is drawn on. See set_curveinfo_fk.

    Arguments
        rigname (str): Name of rig component
        n (int): Index of Variable FK control (0 to NUM_CTRL_FK-1)
        joints (list): List of FK joints
        sdks (list): SDK groups corresponding to this control's layer
    '''
    ctrl = rt_naming.fstr(rigname, rt_constants.CONTROL, '', n+1)
    logger.trace(f"Setup Falloff Rotations for '{ctrl}'")
    control = f'{typ}_{rigname}_{n+1:02d}'

    if len(sdks) != len(joints):
        logger.error('Lists of sdk groups and joints should match in length.')
        return

    # Scale control position to range(0,1)
    ctrlpos = f'{control}_control_position_multDoubleLinear'
    if not cmds.objExists(ctrlpos):
        rt_maya.create_node('multDoubleLinear', ctrlpos)
        cmds.connectAttr(f'{ctrl}.position', f'{ctrlpos}.input1', f=1)
        cmds.setAttr(f'{ctrlpos}.input2', 0.1)
    # The plug to compare with joint_pos is the remap's output, not this
    # node's: set_curveinfo_fk runs first (see rig_tail.rig_tail_fk), so the
    # remap is already there on a full build
    ctrlpos_plug = control_position_plug(control)

    # Scale control falloff to range(0,1)
    falloff = f'{control}_control_falloff_multDoubleLinear'
    if not cmds.objExists(falloff):
        rt_maya.create_node('multDoubleLinear', falloff)
        cmds.connectAttr(f'{ctrl}.falloff', f'{falloff}.input1', f=1)
        cmds.setAttr(f'{falloff}.input2', 0.1)
    # Output: f'{falloff}.output' = scaled falloff (0-1)

    # Remap falloff range(0,1) to num_joints range(1, len(joints))
    setrange = f'{control}_setRange'
    rt_maya.create_node('setRange', setrange)
    cmds.setAttr(f'{setrange}.oldMinX', 0)
    cmds.setAttr(f'{setrange}.oldMaxX', 1)
    cmds.setAttr(f'{setrange}.minX', 1)
    cmds.setAttr(f'{setrange}.maxX', len(joints))
    cmds.connectAttr(f'{falloff}.output', f'{setrange}.valueX', f=1)
    cmds.connectAttr(f'{setrange}.outValueX', f'{ctrl}.num_joints', f=1)

    # Calculate rotation sum (this control + all parent controls)
    rotsum = f'{control}_rotsum_plusMinusAverage'
    rt_maya.create_node('plusMinusAverage', rotsum)
    cmds.setAttr(f'{rotsum}.operation', 1) # Add
    cmds.connectAttr(f'{ctrl}.rotate', f'{rotsum}.input3D[0]', f=1)
    # Add rotations from all parent controls
    i = 1
    for parent_n in range(n):
        parent_ctrl = rt_naming.fstr(rigname, rt_constants.CONTROL, '', parent_n+1)
        cmds.connectAttr(f'{parent_ctrl}.rotate', f'{rotsum}.input3D[{i}]', f=1)
        i += 1
    # Output: f'{rotsum}.output3D' = accumulated rotation

    # One node per control. See the docstring for what the signs correct.
    rotation_plug = f'{rotsum}.output3D'
    signs = rt_mirror.control_signs(rigname)
    if signs:
        mirror_node = f'{control}_rotmirror_multiplyDivide'
        rt_maya.create_node('multiplyDivide', mirror_node)
        cmds.setAttr(f'{mirror_node}.operation', 1)  # multiply
        cmds.connectAttr(rotation_plug, f'{mirror_node}.input1', f=1)
        cmds.setAttr(f'{mirror_node}.input2',
                     signs['X'], signs['Y'], signs['Z'], type='double3')
        rotation_plug = f'{mirror_node}.output'

    # 1 / num_joints, which goes on each weight ramp's outputMax below
    # rather than needing a divide per joint
    inv_numjnt = f'{control}_inv_num_joints_multiplyDivide'
    if not cmds.objExists(inv_numjnt):
        rt_maya.create_node('multiplyDivide', inv_numjnt)
        cmds.setAttr(f'{inv_numjnt}.operation', 2) # divide
        cmds.setAttr(f'{inv_numjnt}.input1X', 1)
    # setRange holds num_joints at a minimum of 1, so this can't divide by 0
    cmds.connectAttr(f'{ctrl}.num_joints', f'{inv_numjnt}.input2X', f=1)

    # The control's range, as the pair of joint_pos values its ramp spans.
    # The window can never collapse: falloff's attribute minimum of 0.1,
    # scaled by 0.1 above, holds (max - min) at 0.02 or more, so the
    # normalization inside every remapValue below has a non-zero divisor.
    falloff_min = f'{control}_falloff_min_plusMinusAverage'
    rt_maya.create_node('plusMinusAverage', falloff_min)
    cmds.setAttr(f'{falloff_min}.operation', 2) # subtract
    cmds.connectAttr(ctrlpos_plug, f'{falloff_min}.input1D[0]', f=1)
    cmds.connectAttr(f'{falloff}.output', f'{falloff_min}.input1D[1]', f=1)

    falloff_max = f'{control}_falloff_max_plusMinusAverage'
    rt_maya.create_node('plusMinusAverage', falloff_max)
    cmds.setAttr(f'{falloff_max}.operation', 1) # add
    cmds.connectAttr(ctrlpos_plug, f'{falloff_max}.input1D[0]', f=1)
    cmds.connectAttr(f'{falloff}.output', f'{falloff_max}.input1D[1]', f=1)

    # For each joint, calculate weighted rotation
    for idx, jnt in enumerate(joints):
        sdk_grp = sdks[idx]
        NN = rt_naming.get_index_from_name(jnt)
        sdk_name = f'{control}_{NN:02d}'

        # The tent, in one node. joint_pos is normalized and clamped to the
        # window, and the ramp runs 0 -> 1 -> 0 over it. A joint past the
        # falloff reads 0, so no condition node is needed.
        #
        # outputMax holds the 1/num_joints scaling, so the weight comes out
        # already divided.
        weight = f'{sdk_name}_weight_remapValue'
        rt_maya.create_node('remapValue', weight)
        # value is a compound of (position, floatValue, interp), so a ramp
        # point is one setAttr rather than three. Interp 1 is linear.
        for r_idx, (r_pos, r_val) in enumerate(((0, 0), (0.5, 1), (1, 0))):
            cmds.setAttr(f'{weight}.value[{r_idx}]', r_pos, r_val, 1,
                         type='double3')
        cmds.connectAttr(f'{jnt}.joint_pos', f'{weight}.inputValue', f=1)
        cmds.connectAttr(f'{falloff_min}.output1D', f'{weight}.inputMin', f=1)
        cmds.connectAttr(f'{falloff_max}.output1D', f'{weight}.inputMax', f=1)
        cmds.connectAttr(f'{inv_numjnt}.outputX', f'{weight}.outputMax', f=1)

        # The joint's share. Out of range the weight is already 0, which
        # zeroes the product, so no gate node is needed.
        rotmult = f'{sdk_name}_rotmult_multiplyDivide'
        rt_maya.create_node('multiplyDivide', rotmult)
        cmds.setAttr(f'{rotmult}.operation', 1) # multiply
        cmds.connectAttr(rotation_plug, f'{rotmult}.input1', f=1)
        for axis in 'XYZ':
            cmds.connectAttr(f'{weight}.outValue', f'{rotmult}.input2{axis}', f=1)

        # Connect final rotation to SDK group
        cmds.connectAttr(f'{rotmult}.output', f'{sdk_grp}.rotate', f=1)


# SDK GROUPS (FK) ======================================================

def create_sdk_groups(rigname, joints, typ=rt_constants.TYPE_FK):
    '''
    Build the stack of SDK groups above every FK joint.

    One group per variable-FK control, plus one for the joint's own FK
    control, nested and topped by the joint:

        sdk_01 > sdk_02 > sdk_03 > ctrl_sdk > joint

    falloff_rotation writes one control's weighted rotation into one layer,
    so the influences add up through the hierarchy. Every layer also has a
    copy of the joint's joint_pos for the weighting network.

    Built from the tip down, with each layer's transform baked into
    offsetParentMatrix as it is placed, leaving local rotate at zero for
    falloff_rotation to drive.

    Existing groups are reused where they are, so there is little to do
    after a light teardown.

    One scene query first picks between two inner loops. With no SDK group
    for this part in the scene, the loop for new groups skips the reuse
    tests and the match and bake steps, and creates each group nested and
    unlocked.

    Arguments
        rigname (str): Name of rig component
        joints (list): List of FK joints
        typ (str): Type identifier (TYPE_FK)

    Return
        fkjnt_grp (str): Top group of the whole FK joint chain and its SDK
            groups
    '''
    logger.trace(f'{rigname}: Create {rt_constants.NUM_CTRL_FK + 1} SDK groups above '
                 f'each of {len(joints)} {typ} joints '
                 f"('{joints[0]}' .. '{joints[-1]}')")
    basejnt = joints[0]
    basectrl = rt_naming.fstr(rigname, rt_constants.BASECTRL)
    fkjnt_grp = rt_naming.fstr(rigname, rt_constants.GROUP, typ)
    first_sdk_grp = None

    if cmds.objExists(fkjnt_grp):
        logger.trace(f"fkjnt_grp exists:'{fkjnt_grp}' basectrl:'{basectrl}'")
        rt_maya.match_transform(fkjnt_grp, basectrl, moc=1)
    else:
        # Check if first_sdk_grp has a parent that could be fkjnt_grp
        first_sdk_parent = cmds.listRelatives(first_sdk_grp, p=True, typ='transform')
        if first_sdk_parent:
            logger.trace(f"fkjnt_grp found:'{first_sdk_parent[0]}' basectrl:'{basectrl}'")
            fkjnt_grp = cmds.rename(first_sdk_parent[0], fkjnt_grp)
            rt_maya.match_transform(fkjnt_grp, basectrl, moc=1)
        else:
            logger.trace(f"Create new fkjnt_grp:'{fkjnt_grp}' basectrl:'{basectrl}'")
            rt_maya.create_group(fkjnt_grp)
            rt_maya.match_transform(fkjnt_grp, basectrl, moc=0)

    # SDK_GRP and SDK_JNT both end with the SDK label, so one pattern covers
    # the whole stack. restore_fk_joint_chain deletes by the same pattern.
    sdk_pattern = f'{typ}_{rigname}_*_{rt_constants.SDK}'
    fresh = not cmds.ls(sdk_pattern, type='transform')

    # Create SDK groups for each joint (in reverse order for proper parenting)
    for jnt in reversed(joints):
        NN = rt_naming.get_index_from_name(jnt)
        jnt_name = rt_naming.fstr(rigname, rt_constants.JOINT, typ, NN, TAG='_sdk')
        prev_sdk_grp = None
        first_sdk_grp = None
        last_sdk_grp = None
        # Read the joint's position label once, not once per SDK layer
        joint_pos = cmds.getAttr(f'{jnt}.joint_pos')

        # Create NUM_CTRL_FK + 1 SDK groups
        for idx in range(rt_constants.NUM_CTRL_FK+1):
            if idx < rt_constants.NUM_CTRL_FK:
                sdk_grp = rt_naming.fstr(rigname, rt_constants.SDK_GRP, typ, NN, nn=idx+1)
            else:
                sdk_grp = rt_naming.fstr(rigname, rt_constants.SDK_JNT, typ, NN)

            if fresh:
                # Nested when created, and left unlocked. A new group sits
                # at identity, so creating it under the layer above places
                # it there; and falloff_rotation connects onto rotate later,
                # which a locked plug refuses.
                kwargs = {'p': prev_sdk_grp} if prev_sdk_grp else {}
                sdk_grp = rt_maya.create_node('transform', sdk_grp, **kwargs)
                rt_maya.set_channel_flags(
                    sdk_grp, ['translate', 'rotate', 'scale'],
                    k=False, cb=False)
                # Visibility is 1 on a new node, so only its flags are set
                rt_maya.set_channel_flags(sdk_grp, ['visibility'],
                                          k=False, cb=True, l=False)
            elif not cmds.objExists(sdk_grp):
                rt_maya.create_group(sdk_grp)

            if idx > 0:
                # The layer's own copy of joint_pos
                v = joint_pos
                if not fresh and cmds.attributeQuery('joint_pos', n=sdk_grp, ex=1):
                    rt_maya.set_channel_flags(sdk_grp, ['joint_pos'], l=False)
                    rt_maya.edit_attribute(f'{sdk_grp}.joint_pos', dv=v)
                else:
                    cmds.addAttr(sdk_grp, ln='joint_pos', nn='Joint Pos', at='float',
                        min=0, max=1, k=False, h=False, dv=v)
                cmds.setAttr(f'{sdk_grp}.joint_pos', v)
                rt_maya.set_channel_flags(sdk_grp, ['joint_pos'],
                                         cb=True, l=True)

            if prev_sdk_grp: # Nest current SDK group under previous
                # Only a reused group moves; a fresh one is already nested
                if not fresh:
                    rt_maya.parent_to(sdk_grp, prev_sdk_grp, r=True)
                    rt_maya.match_transform(sdk_grp, prev_sdk_grp, moc=1)
            else:
                first_sdk_grp = sdk_grp
            prev_sdk_grp = sdk_grp
        last_sdk_grp = prev_sdk_grp

        put_jnt_under_sdk_groups(jnt, first_sdk_grp, last_sdk_grp)


    # Move first_sdk_grp under fkjnt_grp
    rt_maya.parent_to(first_sdk_grp, fkjnt_grp)
    rt_maya.opm(first_sdk_grp)

    return fkjnt_grp

def get_sdk_groups(joints):
    '''
    Collect the SDK groups above each joint, grouped by layer.

    Walks up from each joint through the stack create_sdk_groups built.
    falloff_rotation takes one row of this: all the joints' groups for a
    single control.

    Arguments
        joints (list): List of FK joints

    Return
        sdk_list (list of lists): SDK groups by layer, outermost first
            sdk_list[0]             = [first SDK group for each joint]
            sdk_list[NUM_CTRL_FK]   = [control SDK group for each joint]
    '''
    logger.trace('Get lists of SDK groups for all joints')
    sdk_list = [list() for n in range(rt_constants.NUM_CTRL_FK+1)]
    for jnt in joints:
        child = jnt
        for num in reversed(range(rt_constants.NUM_CTRL_FK+1)):
            parent = cmds.listRelatives(child, p=True, typ='transform')
            if parent:
                parent = parent[0]
            else:
                abort_build(logger, f'{child} has no parent SDK group.')
            sdk_list[num].append(parent)
            child = parent
    return sdk_list

def put_jnt_under_sdk_groups(jnt, first_sdk_grp, last_sdk_grp):
    '''
    Nest a joint into its SDK stack without moving it.

    The stack takes the joint's place in the hierarchy: it is parented under
    the joint's own parent, cleared, placed on the joint and baked, and the
    joint then moves underneath it. The rest transform ends up in the top
    group's offsetParentMatrix, which leaves local rotate at zero for
    falloff_rotation to drive.

    The joint moves only once. Joints are wrapped tip first, so a joint has
    the whole wrapped chain below it, and reparenting that is slow on a long
    tail.

    Returns immediately if the joint is already nested, which is the usual
    case on a rebuild.

    Arguments
        jnt (str): Joint to nest
        first_sdk_grp (str): Top SDK group in hierarchy
        last_sdk_grp (str): Bottom SDK group (direct parent of joint)
    '''
    if rt_maya.is_parent(jnt, last_sdk_grp):
        return # Joint already under SDK groups

    jnt_parent = cmds.listRelatives(jnt, p=True) or []
    if jnt_parent:
        jnt_parent = jnt_parent[0]
        logger.trace(f"jnt:'{jnt}' jnt_parent:'{jnt_parent}' first_sdk_grp:'{first_sdk_grp}' last_sdk_grp:'{last_sdk_grp}'")

        # The joint stays where it is while the stack is built beside it:
        # they are siblings until the single move below, so the joint's
        # world transform is what the placement here reads.
        rt_maya.parent_to(first_sdk_grp, jnt_parent)
        cmds.matchTransform(first_sdk_grp, jnt_parent)
        rt_maya.reset_opm(first_sdk_grp)
        rt_maya.reset_transforms(first_sdk_grp)
        cmds.matchTransform(first_sdk_grp, jnt)
        rt_maya.opm(first_sdk_grp)

        # Absolute, so the rest transform stays on the stack's
        # offsetParentMatrix and the joint's own channels come out clear.
        # Any extra transform the reparent inserts on the way is dropped.
        rt_maya.parent_to(jnt, last_sdk_grp, a=1)
        transf = cmds.listRelatives(jnt, p=True, typ='transform')[0]
        if transf != last_sdk_grp:
            cmds.ungroup(transf)
    else:
        # No parent
        rt_maya.match_transform(first_sdk_grp, jnt, moc=0)
        rt_maya.parent_to(jnt, last_sdk_grp, a=1)


# TWIST / ROLL (FK) ====================================================

def connect_twist_roll(rigname, joints):
    '''
    Give the FK chain twist, roll and offset from the basectrl attributes.

    Builds the FK-side equivalent of what those three attributes do to the IK
    spline handle, so they work in either mode. The BN chain blends between
    the FK and IK drivers (rig_tail_matrix), so no switch is needed here.

    twist   linear world-space ramp, zero at the base to full at the tip.
        Every joint gets the same local step (twist / N) about the aim
        axis, on its SDK_JNT layer: local rotations add up down a chain,
        so a constant step adds up to a linear ramp. Don't weight it by
        joint index, which would add it twice.
    roll    rigid roll of the whole chain, no ramp. Only the first joint
        takes the value; the rest follow it through the hierarchy.
    offset  slides the chain along its own length, on the base joint's
        layer-1 translate. It comes close to the IK meaning but isn't the
        same: on the spline handle, offset moves the joints along the
        curve, which has no exact match in a chain shaped by rotations.
        Close on a straight or gently curved tail, not on a tight curl.

    Sources come from rt_ctrlall.resolved_plug, never the basectrl
    attribute directly, or the cog's 'All Twist' would do nothing in FK
    mode.

    All three are multiplied by an L/R mirror sign (rig_tail_mirror), so a
    pair follows MIRROR_BEHAVIOR on the aim axis the way curl and wave do on
    theirs. twist and roll turn the chain and take the rotation sign;
    offset slides it and takes the translation one, which mirrors by the
    opposite rule.

    The channels are chosen so no two drivers share one: FK stretch drives
    layer-1 translate on joints 1..N but skips joint 0, leaving the base
    joint's free for offset. With INDIV_FK, SDK_JNT.rotate may already be
    driven by an individual FK control, so twist and roll go through an add
    node rather than replacing it.

    Arguments
        rigname (str): Name of rig component
        joints (list): FK joints, base to tip
    '''
    basectrl = rt_naming.fstr(rigname, rt_constants.BASECTRL)
    if not cmds.objExists(basectrl) \
            or not cmds.attributeQuery('twist', n=basectrl, ex=1):
        return

    # plusMinusAverage's input3D[i] children are lowercase (.input3Dx),
    # unlike multiplyDivide's uppercase .outputX used elsewhere here.
    if rt_constants.ORIENT_AIM_AXIS not in ('x', 'y', 'z'):
        logger.warning(f"{rigname}: Unknown ORIENT_AIM_AXIS "
                       f"'{rt_constants.ORIENT_AIM_AXIS}', skipping twist/roll")
        return
    axis = rt_constants.ORIENT_AIM_AXIS
    n = len(joints)
    if not n:
        return

    twist_src = rt_ctrlall.resolved_plug(rigname, 'twist')
    roll_src = rt_ctrlall.resolved_plug(rigname, 'roll')
    offset_src = rt_ctrlall.resolved_plug(rigname, 'offset')

    # L/R mirror signs for the aim axis, which all three attributes act on
    aim_key = rt_mirror.aim_axis()
    rot_sign = rt_mirror.rotation_signs(rigname).get(aim_key, 1.0)
    trn_sign = rt_mirror.translation_signs(rigname).get(aim_key, 1.0)

    # twist / N, shared by every joint (see the docstring: the constant step
    # makes a linear ramp once it adds up down the hierarchy). The mirror
    # sign goes on the divisor rather than on a node of its own.
    twist_step = f'{rt_constants.TYPE_FK}_{rigname}_twist_step_multiplyDivide'
    if not cmds.objExists(twist_step):
        rt_maya.create_node('multiplyDivide', twist_step)
        cmds.setAttr(f'{twist_step}.operation', 2)  # divide
    cmds.connectAttr(twist_src, f'{twist_step}.input1X', f=1)
    cmds.setAttr(f'{twist_step}.input2X', n * rot_sign)

    # An unsigned roll goes straight onto the base joint's layer; only a
    # negated one needs a node for the sign
    roll_plug = roll_src
    roll_mult = f'{rt_constants.TYPE_FK}_{rigname}_roll_mirror_multiplyDivide'
    if rot_sign < 0:
        if not cmds.objExists(roll_mult):
            rt_maya.create_node('multiplyDivide', roll_mult)
            cmds.setAttr(f'{roll_mult}.operation', 1)  # multiply
        cmds.connectAttr(roll_src, f'{roll_mult}.input1X', f=1)
        cmds.setAttr(f'{roll_mult}.input2X', rot_sign)
        roll_plug = f'{roll_mult}.outputX'
    elif cmds.objExists(roll_mult):
        rt_maya.remove(roll_mult)

    for i, jnt in enumerate(joints):
        NN = rt_naming.get_index_from_name(jnt)
        sdk_jnt = rt_naming.fstr(rigname, rt_constants.SDK_JNT, rt_constants.TYPE_FK, NN)
        if not cmds.objExists(sdk_jnt):
            continue

        sum_node = f'{rt_constants.TYPE_FK}_{rigname}_{NN}_twistroll_plusMinusAverage'
        if not cmds.objExists(sum_node):
            rt_maya.create_node('plusMinusAverage', sum_node)
            cmds.setAttr(f'{sum_node}.operation', 1)  # add

        # Route whatever drives this SDK_JNT layer through the sum node
        # instead of replacing it. Skip it if it is already this sum node,
        # so a rebuild doesn't feed the node's own output back into itself.
        # The source is found past any unit conversion: a mirrored control's
        # multiplyDivide is connected to the layer through one into radians,
        # and moving that conversion onto the sum would convert the rotation
        # twice.
        existing = cmds.listConnections(f'{sdk_jnt}.rotate', s=True,
                                        d=False, p=True, scn=True) or []
        if existing and existing[0].split('.')[0] != sum_node:
            cmds.connectAttr(existing[0], f'{sum_node}.input3D[0]', f=1)

        cmds.connectAttr(f'{twist_step}.outputX',
                         f'{sum_node}.input3D[1].input3D{axis}', f=1)
        if i == 0:
            cmds.connectAttr(roll_plug,
                             f'{sum_node}.input3D[2].input3D{axis}', f=1)

        cmds.connectAttr(f'{sum_node}.output3D', f'{sdk_jnt}.rotate', f=1)

    # offset: rigid slide along the base joint's aim axis. Layer-1 of
    # joint 0 is free of FK stretch (which starts at joint 1), so this
    # needs no summing node. Scaled into the IK handle's units first.
    base_NN = rt_naming.get_index_from_name(joints[0])
    base_sdk = rt_naming.fstr(rigname, rt_constants.SDK_GRP, rt_constants.TYPE_FK, base_NN, 1)
    if not cmds.objExists(base_sdk):
        logger.warning(f'{rigname}: No base SDK group {base_sdk}, '
                       f'skipping FK offset')
        return
    scale_node = f'{rt_constants.TYPE_FK}_{rigname}_offset_scale_multiplyDivide'
    if not cmds.objExists(scale_node):
        rt_maya.create_node('multiplyDivide', scale_node)
        cmds.setAttr(f'{scale_node}.operation', 1)  # multiply
    cmds.connectAttr(offset_src, f'{scale_node}.input1X', f=1)
    # Translation sign, not the rotation one (see the docstring)
    cmds.setAttr(f'{scale_node}.input2X',
                 offset_unit_scale(rigname) * trn_sign)
    # The unit scale is measured at build scale; IK's offset is a curve
    # parameter, which grows with the curve, so FK's grows with the rig
    offset_world = f'{rt_constants.TYPE_FK}_{rigname}_offset_world_multDoubleLinear'
    if not cmds.objExists(offset_world):
        rt_maya.create_node('multDoubleLinear', offset_world)
    cmds.connectAttr(f'{scale_node}.outputX', f'{offset_world}.input1', f=1)
    cmds.connectAttr(rt_stretch.global_scale_plug(rigname),
                     f'{offset_world}.input2', f=1)

    root = scale_root_offset(rigname, base_sdk)
    # Maya refuses a compound connection while a child plug is driven, as
    # it is on a rig from a build where the root didn't scale
    for child in 'XYZ':
        rt_maya.break_connection(f'{base_sdk}.translate{child}')
    cmds.connectAttr(f'{offset_world}.output',
                     f'{root}.input3D[1].input3D{axis}', f=1)
    cmds.connectAttr(f'{root}.output3D', f'{base_sdk}.translate', f=1)


def connect_root_turn(rigname, ctrl, joint):
    '''
    Turn the FK chain at its root with the up-vector base control.

    In the IK modes the root joint aims along the curve, and this control
    gives it its twist. FK's root would turn only with the base control or a
    falloff wide enough to include it, which the variable FK layout rarely
    gives.
    Driving FK's root from the same control gives the tail one base handle
    in every mode, and Match and Switch an exact way to turn FK's root.

    The control's local rotation M becomes the same turn in world space on
    the joint's own rotate channels, which nothing else drives:

        rotate = C M C^-1,   C = joint rest x control parent space^-1

    (rotations only, row vectors as Maya multiplies them). C is the rest
    relation between the two frames, measured here, so the rig must be at
    rest when it is built. Both frames follow the base control in FK, so C
    holds while the tail moves. The control's translate does nothing in
    FK: it moves the curve's first point, which only IK reads.

    Arguments
        rigname (str): Name of rig component
        ctrl (str): The up-vector base control
        joint (str): The FK root joint
    '''
    import maya.api.OpenMaya as om

    typ = rt_constants.TYPE_FK
    pick = f'{typ}_{rigname}_root_turn_pickMatrix'
    mult = f'{typ}_{rigname}_root_turn_multMatrix'
    turn = f'{typ}_{rigname}_root_turn_decomposeMatrix'
    for node, kind in ((pick, 'pickMatrix'), (mult, 'multMatrix'),
                       (turn, 'decomposeMatrix')):
        if not cmds.objExists(node):
            rt_maya.create_node(kind, node)
    for attr in ('useTranslate', 'useScale', 'useShear'):
        cmds.setAttr(f'{pick}.{attr}', 0)

    def rotation(matrix):
        tm = om.MTransformationMatrix(om.MMatrix(matrix))
        return tm.rotation(asQuaternion=True).asMatrix()

    orient = om.MEulerRotation(
        [om.MAngle(v, om.MAngle.kDegrees).asRadians()
         for v in cmds.getAttr(f'{joint}.jointOrient')[0]]).asMatrix()
    rest = orient * rotation(cmds.getAttr(f'{joint}.parentMatrix[0]'))
    frame = rotation(om.MMatrix(cmds.getAttr(f'{ctrl}.offsetParentMatrix'))
                     * om.MMatrix(cmds.getAttr(f'{ctrl}.parentMatrix[0]')))
    c = rest * frame.inverse()
    cmds.setAttr(f'{mult}.matrixIn[0]', list(c), type='matrix')
    cmds.setAttr(f'{mult}.matrixIn[2]', list(c.inverse()), type='matrix')
    rt_maya.ensure_connect(f'{ctrl}.matrix', f'{pick}.inputMatrix')
    rt_maya.ensure_connect(f'{pick}.outputMatrix', f'{mult}.matrixIn[1]')
    rt_maya.ensure_connect(f'{mult}.matrixSum', f'{turn}.inputMatrix')
    rt_maya.ensure_connect(f'{joint}.rotateOrder', f'{turn}.inputRotateOrder')
    rt_maya.ensure_connect(f'{turn}.outputRotate', f'{joint}.rotate')


def scale_root_offset(rigname, base_sdk):
    '''
    The base joint's share of the rig's global scale, as a translate sum
    the offset attribute adds onto.

    FK gets global scale in its bone lengths (rig_tail_stretch), which
    covers every joint but the first: the base joint sits under the FK
    group at its rest offset, and the group follows the base control
    without its scale. Under a global scale of g that offset has to grow
    by (g - 1) times itself, as the IK chain's root does along with the
    curve. The offset is read in the SDK group's own frame, like each
    joint's stretch (rig_tail_stretch.sdk_rest_offset), and written to the
    same layer-1 translate the offset attribute uses.

    Arguments
        rigname (str): Name of rig component
        base_sdk (str): The base joint's top SDK group

    Return
        str: plusMinusAverage whose output3D is that group's translate;
            input3D[0] is the scaled rest offset, input3D[1] is free for
            the offset attribute
    '''
    typ = rt_constants.TYPE_FK
    g = rt_stretch.global_scale_plug(rigname)
    rest = rt_stretch.sdk_rest_offset(base_sdk) or (0.0, 0.0, 0.0)

    growth = f'{typ}_{rigname}_root_growth_plusMinusAverage'
    if not cmds.objExists(growth):
        rt_maya.create_node('plusMinusAverage', growth)
    cmds.setAttr(f'{growth}.operation', 2)  # subtract
    cmds.connectAttr(g, f'{growth}.input1D[0]', f=1)
    cmds.setAttr(f'{growth}.input1D[1]', 1)

    offset = f'{typ}_{rigname}_root_offset_multiplyDivide'
    if not cmds.objExists(offset):
        rt_maya.create_node('multiplyDivide', offset)
    cmds.setAttr(f'{offset}.operation', 1)  # multiply
    cmds.setAttr(f'{offset}.input1', *rest, type='double3')
    for child in 'XYZ':
        cmds.connectAttr(f'{growth}.output1D', f'{offset}.input2{child}', f=1)

    total = f'{typ}_{rigname}_root_translate_plusMinusAverage'
    if not cmds.objExists(total):
        rt_maya.create_node('plusMinusAverage', total)
    cmds.setAttr(f'{total}.operation', 1)  # sum
    cmds.connectAttr(f'{offset}.output', f'{total}.input3D[0]', f=1)
    return total


def offset_unit_scale(rigname):
    '''
    Scene units the chain slides per 1.0 of offset, so FK and IK offset
    move the tail the same at the same attribute value.

    On the spline handle .offset shifts the curve parameter, while the FK
    network writes scene units onto a translate. Without the conversion, the
    tail would jump when the mode is switched with an offset set.

    Measured against the curve the IK handle solves against, since its
    parameter range is what offset indexes. The FK curve is the fallback
    for an FK-only build, where there is no IK to match and the scale only
    has to be reasonable. Returns 1.0 if neither curve is there, keeping
    the attribute unscaled rather than guessing.

    Arguments
        rigname (str): Name of rig component

    Return
        float: multiplier from offset units to scene units
    '''
    curves = [rt_naming.fstr(rigname, rt_constants.CURVE, rt_constants.TYPE_IK, TAG='_spline'),
              rt_naming.fstr(rigname, rt_constants.CURVE, rt_constants.TYPE_FK)]
    for curve in curves:
        if not cmds.objExists(curve):
            continue
        shapes = cmds.listRelatives(curve, s=True, ni=True) or []
        if not shapes:
            continue
        span = (cmds.getAttr(f'{shapes[0]}.maxValue')
                - cmds.getAttr(f'{shapes[0]}.minValue'))
        if span <= 1e-6:
            continue
        scale = cmds.arclen(curve) / span
        logger.trace(f'{rigname}: FK offset unit scale {scale:.4f} '
                     f"from '{curve}'")
        return scale
    logger.warning(f'{rigname}: No curve to derive the FK offset unit '
                   f'scale from; offset stays in raw scene units')
    return 1.0
