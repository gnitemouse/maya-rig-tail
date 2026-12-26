"""
# rig_tail_joint.py
author: Daisy Jane @gnitemouse

Finds the joints of a chain, and labels them with their place along it.

USING IT

        import rig_tail_joint as rt_joint
        joints = rt_joint.get_joint_chain('BN_L_tail_00_jnt')

THINGS TO WATCH FOR

    The joints come back as full DAG paths. Two chains in a scene can have
    the same joint names, as when a new tail is made beside the old one.

    A chain ends at its '_ee_' joint, or where the next joint belongs to
    another rig part. Joints that Tail Setup marked as stray are skipped.

    joint_pos isn't a distance. It is the place on the FK curve where the
    joint is, from 0 to 1. The variable FK controls use the same measure
    (see rig_tail_fk).

Functions:
    get_joint_chain: the joints of a chain, base to tip
    get_joint_hierarchy: every joint under a joint, parents first
    get_joint_position_from_list: the world positions of some joints
    is_equal_joint: whether two joints are in the same place and pose
    set_joint_attributes: label each joint with its joint_pos
"""

import maya.cmds as cmds
from logger_config import logger_setup
import rig_tail_constants as rt_constants
import rig_tail_math as rt_math
import rig_tail_maya as rt_maya
import rig_tail_naming as rt_naming

logger = logger_setup(__name__)


def get_joint_chain(start, end=None):
    """
    The joints of a chain, from a start joint to an optional end joint.

    Follows the first child at each level, stopping at an end joint or
    where the chain stops being this rig part's (see _same_rigpart).

    Arguments
        start (str): Starting joint name or DAG path
        end (str): Optional last joint (name or path), where the walk stops

    Return
        list: List of joint DAG paths in chain order, empty when start
            doesn't match exactly one node
    """
    start = rt_maya.unique_path(start)
    if not start:
        return []
    end = rt_maya.unique_path(end) if end else None

    chain = [start]
    j = start
    while True:
        children = cmds.listRelatives(j, typ='joint', c=True,
                                      fullPath=True) or []
        # A '_del' joint belongs to no rig part. Its name can't be read, so
        # _same_rigpart would take it for a hand-named joint of this chain.
        # Filtered rather than stopped at, so a real sibling is still found.
        children = [c for c in children if not rt_maya.is_marked_stray(c)]
        if not children:
            break
        j = children[0]
        # The marker is in the joint's own name: testing the path would make
        # every descendant of an '_ee_' joint read as an end joint too.
        if rt_maya.is_end_joint(j):
            return chain
        # At a branch point children[0] can belong to another rig part, such
        # as a wing under a leg joint. The chain ends there.
        if not _same_rigpart(chain[-1], j):
            return chain
        chain.append(j)
        if j == end:
            return chain
    return chain


def _same_rigpart(parent, child):
    '''
    Whether a child joint belongs to the same rig part as its parent.

    A name that can't be read gives True, so a chain named by hand is still
    walked to its end. Only two joints whose names both have a rig part,
    and not the same one, are separated.

    Arguments
        parent (str): the joint already in the chain
        child (str): the candidate next joint

    Return
        bool: True to keep walking, False to end the chain at parent
    '''
    here = rt_naming.get_rigname(parent, rt_constants.JOINT)
    below = rt_naming.get_rigname(child, rt_constants.JOINT)
    return not (here and below and here != below)


def get_joint_hierarchy(start_jnt, end_jnt=None):
    """
    Every joint under a joint, in a fixed DAG order, parents first.

    Arguments
        start_jnt (str): Starting joint name or DAG path
        end_jnt (str): Optional ending joint (name or path)

    Return
        list: List of joint DAG paths in DAG order
    """
    start_jnt = rt_maya.unique_path(start_jnt)
    if not start_jnt:
        return []
    end_jnt = rt_maya.unique_path(end_jnt) if end_jnt else None

    dag = cmds.ls(start_jnt, dag=True, type='joint', long=True)
    if not dag:
        return []

    joints = []
    for j in dag:
        if rt_maya.is_end_joint(j):
            break
        joints.append(j)
        if end_jnt and j == end_jnt:
            break
    return joints


def get_joint_position_from_list(joints):
    """
    The world positions of a list of joints.

    Arguments
        joints (list): List of joint names

    Return
        list: List of [x, y, z] world positions
    """
    jnt_pos = []
    for jnt in joints:
        jnt_pos.append(rt_math.get_world_pos(jnt))
    return jnt_pos


def is_equal_joint(joint1, joint2, tolerance=0.1):
    """
    Whether two joints have the same world translation and rotation.

    Arguments
        joint1 (str): First joint name
        joint2 (str): Second joint name
        tolerance (float): Maximum allowed difference

    Return
        bool: True if joints are equal within tolerance
    """
    if not cmds.objExists(joint1):
        logger.error(f"joint '{joint1}' does not exist")
        return False
    if not cmds.objExists(joint2):
        logger.error(f"joint '{joint2}' does not exist")
        return False

    # Get translation
    jnt1_tr = cmds.xform(joint1, q=1, ws=1, t=1)
    jnt2_tr = cmds.xform(joint2, q=1, ws=1, t=1)
    # Get rotation
    jnt1_ro = cmds.xform(joint1, q=1, ws=1, ro=1)
    jnt2_ro = cmds.xform(joint2, q=1, ws=1, ro=1)
    logger.trace(f"{joint1} tr{jnt1_tr} ro{jnt1_ro}")
    logger.trace(f"{joint2} tr{jnt2_tr} ro{jnt2_ro}")

    if not all(abs(t1 - t2) < tolerance for t1, t2 in zip(jnt1_tr, jnt2_tr)):
        return False
    if not all(abs(r1 - r2) < tolerance for r1, r2 in zip(jnt1_ro, jnt2_ro)):
        return False
    return True


def set_joint_attributes(joints):
    """
    Label each joint with a locked 'joint_pos' attribute running 0 at the
    base to 1 at the tip.

    The value is the joint's normalized Greville abscissa on the FK curve,
    not a distance: the parameter fraction that lands on that joint. The
    variable FK controls are placed with the same measure. The animator's
    `position` dial is in tail-length units, and a remapValue converts it.
    See rig_tail_fk.set_curveinfo_fk.

    Arguments
        joints (list): List of joint names
    """
    logger.trace('Label joint positions')
    if not joints:
        logger.error('No joints provided')
        return

    fractions = rt_math.greville_fractions(len(joints), min(3, len(joints)-1))
    for jnt, v in zip(joints, fractions):
        logger.trace(f"joint '{jnt}' joint_pos {v}")

        if cmds.attributeQuery('joint_pos', n=jnt, ex=1):
            cmds.setAttr(f"{jnt}.joint_pos", l=0)  # Unlock
            rt_maya.edit_attribute(f"{jnt}.joint_pos", dv=v)
            cmds.setAttr(f"{jnt}.joint_pos", v)
            cmds.setAttr(f"{jnt}.joint_pos", cb=1, l=1)  # Channel box, lock
        else:
            cmds.addAttr(jnt, ln='joint_pos', nn='Joint Pos', at='float',
                         min=0, max=1, h=False, dv=v)
            cmds.setAttr(f"{jnt}.joint_pos", cb=1, l=1)
