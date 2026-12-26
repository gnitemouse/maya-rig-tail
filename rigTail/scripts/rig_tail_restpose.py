'''
# rig_tail_restpose.py
author: Daisy Jane @gnitemouse

Stores the rest pose of the skeleton, so that every build starts from the
same shape.

This header is a guide to the module. It explains why the pose is stored,
who reads it, and what to watch for.

USING IT

        import rig_tail_restpose as rt_rest
        rt_rest.capture_rest_pose()             # once, at the start of a build
        rt_rest.curve_source_positions(rigname, joints)   # for the IK curve
        rt_rest.clear_rest_pose(['L_tail'])     # after moving its joints

HOW IT WORKS

    1. The first build stores the world matrix of each BN joint on the joint
       itself, in a locked attribute (REST_ATTR). It is saved with the
       scene.
    2. Later builds find the attribute and leave it alone.
    3. rig_tail_ik builds the IK curve from the stored positions
       (curve_source_positions).
    4. rig_tail_cleanup.capture_bn_poses reads it too. A rebuild and Remove
       Rig put the BN joints back in the stored pose.

WHY IT IS STORED

    The IK curve is made from the joints, and the spline puts the joints
    back on that curve, slightly smoother than before. A build that read the
    joints again would smooth them again, and a curved tail would get
    straighter with every rebuild.

THINGS TO WATCH FOR

    This isn't a cache. It can't be worked out again from a built rig.

    Clear it only for joints that you have moved yourself, as Tail Setup and
    Joint Chain Builder do. The next build stores the pose the joints are in
    then, so clearing it on a posed rig makes that pose the rest pose.

Functions:
    capture_rest_pose: store the rest pose of joints that have none
    curve_source_positions: the positions to build the IK curve from
    rest_positions: the stored positions of a chain, or None
    clear_rest_pose: remove the stored rest pose
'''

import maya.cmds as cmds
from logger_config import logger_setup
import rig_tail_constants as rt_constants
import rig_tail_joint as rt_joint

logger = logger_setup(__name__)

# Locked world-matrix attribute holding a BN joint's stored rest pose. The
# whole matrix is stored, not only the position the IK curve uses, so
# rig_tail_cleanup.capture_bn_poses can put the joint's rest orientation
# back too. Storing it again after the first build would store the pose the
# spline has already smoothed, which is what this attribute is there to
# prevent.
REST_ATTR = 'restMatrix'


def capture_rest_pose(rignames=None):
    '''
    Store each BN joint's rest world matrix, once.

    Call while BN is at its true rest, at the start of the build, before
    the IK curve and spline smooth anything. Only a joint without the
    attribute is stored, so a joint that already has one is left alone
    rather than stored again from a smoothed BN.

    Arguments
        rignames (list): Parts to capture, or None for all of
            rt_constants.RIGPARTS.
    '''
    for rigname in (rignames if rignames is not None else rt_constants.RIGPARTS):
        for jnt in rt_constants.JOINTS_BN.get(rigname, []):
            if not cmds.objExists(jnt):
                continue
            if cmds.attributeQuery(REST_ATTR, node=jnt, exists=True):
                continue  # already stored: never overwrite with the smoothed pose
            try:
                mtx = cmds.xform(jnt, q=True, ws=True, m=True)
                cmds.addAttr(jnt, ln=REST_ATTR, dt='matrix')
                cmds.setAttr(f'{jnt}.{REST_ATTR}', mtx, type='matrix')
                cmds.setAttr(f'{jnt}.{REST_ATTR}', lock=True)
                logger.trace(f'Captured rest pose on {jnt}')
            except RuntimeError as e:
                logger.warning(f'Could not capture rest pose on {jnt}: {e}')


def rest_positions(rigname, joints):
    '''
    Stored rest world positions for a rig part, one per joint of a chain.

    Rest is stored on the BN chain, and FK and IK are copied from BN one to
    one, so the BN rest positions line up with whichever chain is passed
    in. Returns None when no complete rest pose is stored (a joint without
    its attribute, or chains of different lengths), so callers use the
    live positions instead.

    Arguments
        rigname (str): Rig part name.
        joints (list): Target chain the positions must align with.

    Return
        list or None: [(x, y, z), ...] rest positions, or None.
    '''
    bn = rt_constants.JOINTS_BN.get(rigname, [])
    if len(bn) != len(joints):
        return None
    out = []
    for jnt in bn:
        if not cmds.objExists(jnt) or not cmds.attributeQuery(REST_ATTR, node=jnt, exists=True):
            return None
        m = cmds.getAttr(f'{jnt}.{REST_ATTR}')
        out.append((m[12], m[13], m[14]))
    return out


def curve_source_positions(rigname, joints):
    '''
    Positions the IK curve should be built from.

    Returns the stored rest pose when one is complete, so every rebuild
    starts from the same positions. Falls back to the joints' live world
    positions when nothing is stored yet or the stored pose is incomplete.

    Arguments
        rigname (str): Rig part name.
        joints (list): IK joint chain the curve is built for.

    Return
        list: [(x, y, z), ...] positions to feed create_curve.
    '''
    rest = rest_positions(rigname, joints)
    if rest is not None:
        return rest
    return rt_joint.get_joint_position_from_list(joints)


def clear_rest_pose(rignames=None):
    '''
    Remove the stored rest pose from a part's BN joints.

    For storing it again on a corrected scene, or resetting it in tests.
    The next build stores whatever pose BN is in, so only clear it when BN
    is in the pose you want stored, or will be before the next build.

    Arguments
        rignames (list): Parts to clear, or None for all of rt_constants.RIGPARTS.
    '''
    for rigname in (rignames if rignames is not None else rt_constants.RIGPARTS):
        for jnt in rt_constants.JOINTS_BN.get(rigname, []):
            if cmds.objExists(jnt) and cmds.attributeQuery(REST_ATTR, node=jnt, exists=True):
                cmds.setAttr(f'{jnt}.{REST_ATTR}', lock=False)
                cmds.deleteAttr(f'{jnt}.{REST_ATTR}')
