'''
# rig_tail_matrix.py
author: Daisy Jane @gnitemouse

Drives the BN joints from the FK and IK chains with matrices.

This header is a guide to the module. It explains what drives a joint,
follows the network of one joint, and ends with how to add to it and what to
watch for.

USING IT

    rig_tail_connect calls it for each rig part, before the effects are
    built:

        rt_matrix.build_matrix_offset_network(rigname, fk, ik)

WHAT DRIVES A JOINT

    Translate, rotate and jointOrient of a BN joint stay at zero. Its
    transform comes in through offsetParentMatrix:

        offsetParentMatrix = effects * baseLocal * squashInv

        effects    the rotations of curl, wave and noise (rig_tail_anim).
                   They come first, so a joint turns about its own pivot.
        baseLocal  the motion of the FK or IK joint, relative to the one
                   above it
        squashInv  the inverse of the parent's squash. Without it, a scaled
                   joint would shear every joint under it.

    A part that isn't needed is left out.

HOW THE NETWORK IS BUILT

    1. Every BN joint of the part is set to zero.
    2. For each joint, a blendMatrix takes the world matrices of its FK and
       IK joints. The mode switch sets the blend.
    3. A multMatrix multiplies that by the inverse of the same blend one
       joint up. The result is baseLocal. The first joint uses the inverse
       of its parent in the scene.
    4. The effect and squash matrices are multiplied in, and the result is
       connected to offsetParentMatrix.

ADDING TO IT

    A new layer: decide where it goes in the product, and add its plug to
    matrix_plugs in create_matrix_nodes_for_joint. A new effect only has to
    be added to the list in build_matrix_offset_network.

THINGS TO WATCH FOR

    From step 1 until step 4 is done, the pose of the skeleton exists only
    in the FK and IK joints. A build that stops in between leaves the BN
    joints stacked on one point. rig_tail_restpose has the rest pose.

    baseLocal uses the parent of the driver, not the BN parent. An effect on
    the BN parent is then passed on to the joints under it and not
    cancelled.

    The mode comes from rig_tail_ctrlall.ikfk_driver, the plug that the
    controls use too. The joints and the controls must never be in different
    modes.

Functions:
    build_matrix_offset_network: build the network for one rig part
    create_matrix_nodes_for_joint: build the network for one joint
'''

import maya.cmds as cmds
from logger_config import logger_setup
import rig_tail_constants as rt_constants
import rig_tail_naming as rt_naming
import rig_tail_maya as rt_maya
import rig_tail_ctrlall as rt_ctrlall

logger = logger_setup(__name__)


def build_matrix_offset_network(rigname, fk, ik):
    '''
    Zero the BN chain and build each joint's offsetParentMatrix network.

    The driver's jointOrient is already folded into its worldMatrix, so
    nothing has to cancel it here.

    Arguments:
        rigname (str): Name of rig part
        fk (bool): If True and ik is False, use FK joints as drivers
        ik (bool): If True, use IK joints as drivers (preferred when both True)
    '''

    logger.debug(f'{rigname}: Building matrix OPM network')

    if rigname not in rt_constants.JOINTS_BN:
        logger.warning(f'{rigname}: No BN joints found')
        return

    joints = rt_constants.JOINTS_BN[rigname]
    # The same plug the mode SDKs read: the joints are what 'the tail is in
    # FK' means, so they must never read a different mode than the controls
    ikfk_plug = rt_ctrlall.ikfk_driver(rigname)

    # Build FX list from constants
    fx_list = []
    if rt_constants.EFFECTS.get('curl'):
        fx_list.append('curl')
    if rt_constants.EFFECTS.get('wave'):
        fx_list.append('wave')
    if rt_constants.EFFECTS.get('noise'):
        fx_list.append('noise')

    logger.debug(f'{rigname}: Zeroing OPM and local TRS on {len(joints)} BN joints')

    # Zero everything before building network (no bind-time baking)
    identity = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]

    # jointOrient exists on every joint and these are all joints, so no
    # per-joint attributeQuery
    for bn_jnt in joints:
        cmds.setAttr(f'{bn_jnt}.offsetParentMatrix', *identity, type='matrix')
        cmds.setAttr(f'{bn_jnt}.translate', 0, 0, 0)
        cmds.setAttr(f'{bn_jnt}.rotate', 0, 0, 0)
        cmds.setAttr(f'{bn_jnt}.scale', 1, 1, 1)
        cmds.setAttr(f'{bn_jnt}.jointOrient', 0, 0, 0)

    logger.debug(f'{rigname}: Building runtime matrix networks')

    for i, bn_jnt in enumerate(joints):
        driver_jnt = _get_driver_joint(rigname, i, fk, ik)
        if driver_jnt:
            create_matrix_nodes_for_joint(
                rigname, bn_jnt, driver_jnt, i, ikfk_plug, fx_list,
                fk, ik
            )
        else:
            logger.warning(f'{rigname}: No driver for {bn_jnt} at index {i}')

    logger.debug(
        f'{rigname}: Matrix OPM network complete '
        f'({len(joints)} joints, {len(fx_list)} FX layers)'
    )


def _get_driver_joint(rigname, index, fk, ik):
    '''
    Get appropriate driver joint for a given index.

    Arguments:
        rigname (str): Rig component name
        index (int): Joint index
        fk (bool): Use FK joints
        ik (bool): Use IK joints (takes priority)

    Return:
        str or None: Driver joint name
    '''
    if ik and rigname in rt_constants.JOINTS_IK:
        return rt_constants.JOINTS_IK[rigname][index]
    elif fk and rigname in rt_constants.JOINTS_FK:
        return rt_constants.JOINTS_FK[rigname][index]
    return None


# Which output attribute composeMatrix has, found once per session since it
# depends only on the running Maya. None until the first detection.
_COMPOSE_OUTPUT = None


def _get_compose_output_attr(node):
    '''
    Detect composeMatrix output attribute name (Maya version-dependent).
    Maya 2020+: .outputMatrix
    Maya 2019-: .output

    Detected once and cached for the session (see _COMPOSE_OUTPUT); an
    unrecognized node is not cached, so a genuine oddity still warns every
    time rather than poisoning the answer for the rest of the build.

    Arguments:
        node (str): composeMatrix node name

    Return:
        str: Full attribute path (e.g. 'node.outputMatrix' or 'node.output')
    '''
    global _COMPOSE_OUTPUT
    if _COMPOSE_OUTPUT:
        return f'{node}.{_COMPOSE_OUTPUT}'
    if cmds.attributeQuery('outputMatrix', node=node, exists=True):
        _COMPOSE_OUTPUT = 'outputMatrix'
    elif cmds.attributeQuery('output', node=node, exists=True):
        _COMPOSE_OUTPUT = 'output'
    else:
        logger.warning(
            f'Unknown composeMatrix output attr on {node}, '
            f'defaulting to .outputMatrix'
        )
        return f'{node}.outputMatrix'
    return f'{node}.{_COMPOSE_OUTPUT}'


def _get_parent_squash_inverse(rigname, parent_index):
    '''
    Get matrix plug that cancels the parent BN joint's squash scale.

    The squash network (rig_tail_stretch) drives BN scaleY/Z through
    {rigname}_squash_NN_multiplyDivide. Children are positioned by
    offsetParentMatrix, which is multiplied by the parent's world matrix,
    so the parent's squash scale would shear every child position.
    Appending inverse(parentSquash) at the end of the child's OPM chain
    cancels it exactly (diagonal scale matrices multiply elementwise).

    Arguments:
        rigname (str): Rig component name
        parent_index (int): Index (NN) of the parent BN joint

    Return:
        str or None: composeMatrix output plug, or None when no squash
            network exists (stretchy disabled)
    '''
    parent_mult = f'{rigname}_squash_{parent_index:02d}_multiplyDivide'
    if not cmds.objExists(parent_mult):
        return None

    inv = f'{rigname}_{parent_index:02d}_squashInv_multiplyDivide'
    if not cmds.objExists(inv):
        rt_maya.create_node('multiplyDivide', inv)
        cmds.setAttr(f'{inv}.operation', 2)  # divide
        cmds.setAttr(f'{inv}.input1', 1, 1, 1, type='double3')
        cmds.setAttr(f'{inv}.input2', 1, 1, 1, type='double3')
        rt_maya.ensure_connect(f'{parent_mult}.outputY', f'{inv}.input2Y')
        rt_maya.ensure_connect(f'{parent_mult}.outputZ', f'{inv}.input2Z')

    compose = f'{rigname}_{parent_index:02d}_squashInv_composeMatrix'
    if not cmds.objExists(compose):
        rt_maya.create_node('composeMatrix', compose)
        rt_maya.ensure_connect(f'{inv}.outputY', f'{compose}.inputScaleY')
        rt_maya.ensure_connect(f'{inv}.outputZ', f'{compose}.inputScaleZ')
    return _get_compose_output_attr(compose)


def create_matrix_nodes_for_joint(
    rigname, bn_jnt, driver_jnt, index, ikfk_plug, fx_list,
    fk=True, ik=True):
    '''
    Create the offsetParentMatrix network for a single BN joint, in the
    layers the module docstring gives.

    The FK/IK blendMatrix is only weighted by the switch attribute when
    both chains are built; a single-chain build drives the blendMatrix
    input directly and needs no switch.

    Arguments:
        rigname (str): Rig component name
        bn_jnt (str): BN joint name
        driver_jnt (str): Driver joint name (IK or FK based on priority)
        index (int): Joint index
        ikfk_plug (str): Plug the FK blend weight is remapped from
        fx_list (list): List of FX effect names (e.g. ['curl', 'wave', 'noise'])
        fk (bool): FK components are being built
        ik (bool): IK components are being built
    '''
    NN = rt_naming.get_index_from_name(bn_jnt)

    # Create BlendMatrix for IK/FK switching
    blend_mtx = f'{rigname}_{NN:02d}_ikfk_blendMatrix'
    if not cmds.objExists(blend_mtx):
        rt_maya.create_node('blendMatrix', blend_mtx)

    # Connect IK or FK driver worldMatrix (based on _get_driver_joint logic)
    rt_maya.ensure_connect(f'{driver_jnt}.worldMatrix[0]', f'{blend_mtx}.inputMatrix')

    # If current driver is IK, get FK for blend target; if FK, get IK
    fk_driver = _get_driver_joint(rigname, index, fk=True, ik=False)
    ik_driver = _get_driver_joint(rigname, index, fk=False, ik=True)

    # IK/FK blending only applies when both chains are built
    # Switch attribute on the cog only exists when IK is built
    fk_mode = rt_constants.ikfk_fk_mode_index()
    blending = (fk and ik and fk_mode is not None
                and fk_driver and ik_driver and fk_driver != ik_driver)
    ikfk_remap = f'{rigname}_{NN:02d}_ikfk_remap_condition'

    if blending:
        # Condition remaps the switch enum to FK weight (1 in FK mode)
        if not cmds.objExists(ikfk_remap):
            rt_maya.create_node('condition', ikfk_remap)
            cmds.setAttr(f'{ikfk_remap}.operation', 2)
            cmds.setAttr(f'{ikfk_remap}.colorIfTrueR', 1)
            cmds.setAttr(f'{ikfk_remap}.colorIfFalseR', 0)
        # Outside the create guard: turning the dashboard on or off changes
        # which plug this reads, and a surviving node would otherwise keep
        # the old one
        rt_maya.ensure_connect(ikfk_plug, f'{ikfk_remap}.firstTerm')
        # FK is not necessarily the last mode; re-derive threshold each build
        cmds.setAttr(f'{ikfk_remap}.secondTerm', fk_mode - 0.5)

        # Connect alternate driver to target[0] for blending
        alt_driver = fk_driver if driver_jnt == ik_driver else ik_driver
        rt_maya.ensure_connect(f'{alt_driver}.worldMatrix[0]', f'{blend_mtx}.target[0].targetMatrix')
        # Connect blend weight from remap condition
        rt_maya.ensure_connect(f'{ikfk_remap}.outColorR', f'{blend_mtx}.target[0].weight')
    else:
        # Re-run safety: break stale blend target left by a previous
        # both-chains build so the unrigged chain cannot bleed in
        for attr in ('target[0].targetMatrix', 'target[0].weight'):
            plug = f'{blend_mtx}.{attr}'
            for src in cmds.listConnections(plug, s=True, d=False, p=True) or []:
                cmds.disconnectAttr(src, plug)

    # Find BN parent
    bn_parent = cmds.listRelatives(bn_jnt, p=True, f=True)
    bn_parent = bn_parent[0] if bn_parent else None

    # baseLocal = bn_parent.worldInverseMatrix * driver.worldMatrix
    # Driver's worldMatrix already includes its jointOrient, no cancellation needed
    baselocal_mult = f'{rigname}_{NN:02d}_baseLocal_multMatrix'
    if not cmds.objExists(baselocal_mult):
        rt_maya.create_node('multMatrix', baselocal_mult)

    if index == 0:
        # Root: parent is skeleton. OPM = fx * driver.world * skeleton.worldInverse
        rt_maya.ensure_connect(f'{blend_mtx}.outputMatrix', f'{baselocal_mult}.matrixIn[0]')
        if bn_parent:
            rt_maya.ensure_connect(f'{bn_parent}.worldInverseMatrix[0]', f'{baselocal_mult}.matrixIn[1]')
    else:
        rt_maya.ensure_connect(f'{blend_mtx}.outputMatrix', f'{baselocal_mult}.matrixIn[0]') # driver-child world
        # parent term is driver parent inverse, not bn_parent, so curl propagates
        parent_NN = rt_naming.get_index_from_name(bn_parent)
        parent_blend = f'{rigname}_{parent_NN:02d}_ikfk_blendMatrix'
        parent_inv = f'{rigname}_{NN:02d}_driverParentInv_inverseMatrix'
        if not cmds.objExists(parent_inv):
            rt_maya.create_node('inverseMatrix', parent_inv)
            rt_maya.ensure_connect(f'{parent_blend}.outputMatrix', f'{parent_inv}.inputMatrix')
        rt_maya.ensure_connect(f'{parent_inv}.outputMatrix', f'{baselocal_mult}.matrixIn[1]')

    # Assemble the OPM chain: FX layers go before baseLocal so each joint
    # rotates about its own pivot, squash compensation goes last so it
    # meets the parent's world matrix first.
    # OPM = fxCurl * fxWave * fxNoise * baseLocal * squashInvParent
    matrix_plugs = []
    for fx_name in fx_list:
        fx_compose = f'{rigname}_{NN:02d}_{fx_name}_composeMatrix'
        if not cmds.objExists(fx_compose):
            rt_maya.create_node('composeMatrix', fx_compose)
            cmds.setAttr(f'{fx_compose}.inputTranslate', 0, 0, 0, type='double3')
            cmds.setAttr(f'{fx_compose}.inputScale', 1, 1, 1, type='double3')
        matrix_plugs.append(_get_compose_output_attr(fx_compose))

    matrix_plugs.append(f'{baselocal_mult}.matrixSum')

    # Volume-preserving squash scales the parent BN joint's Y/Z; the OPM
    # translation lives in parent space, so without compensation the
    # parent scale shears every child position and the error compounds
    # down the chain (tail end drifts off the end control on bent poses).
    if index > 0 and rt_constants.EFFECTS.get('stretchy'):
        squash_inv = _get_parent_squash_inverse(rigname, parent_NN)
        if squash_inv:
            matrix_plugs.append(squash_inv)

    if len(matrix_plugs) == 1:
        # No FX layers and no squash: drive OPM from baseLocal directly
        rt_maya.ensure_connect(matrix_plugs[0], f'{bn_jnt}.offsetParentMatrix')
    else:
        final_mult = f'{rigname}_{NN:02d}_final_multMatrix'
        if not cmds.objExists(final_mult):
            rt_maya.create_node('multMatrix', final_mult)
        for idx, plug in enumerate(matrix_plugs):
            rt_maya.ensure_connect(plug, f'{final_mult}.matrixIn[{idx}]')
        # Re-run safety: drop stale inputs left over when FX/squash
        # options shrink between builds
        for idx in cmds.getAttr(f'{final_mult}.matrixIn', mi=True) or []:
            if idx >= len(matrix_plugs):
                plug = f'{final_mult}.matrixIn[{idx}]'
                for src in cmds.listConnections(plug, s=True, d=False, p=True) or []:
                    cmds.disconnectAttr(src, plug)
                cmds.removeMultiInstance(plug, b=True)
        rt_maya.ensure_connect(f'{final_mult}.matrixSum', f'{bn_jnt}.offsetParentMatrix')

    # Ensure local TRS stays at zero (critical for matrix approach)
    for attr in ('translateX', 'translateY', 'translateZ',
                 'rotateX', 'rotateY', 'rotateZ'):
        cmds.setAttr(f'{bn_jnt}.{attr}', 0, l=0)
    cmds.setAttr(f'{bn_jnt}.scale', 1, 1, 1, type='double3')
