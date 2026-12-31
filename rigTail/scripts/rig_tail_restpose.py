'''
# rig_tail_restpose.py
author: Daisy Jane @gnitemouse

Stores the rest pose of the skeleton, so that every build starts from the
same shape.

This header is a guide to the module. It explains how the pose is stored
and read, why it is stored, and what to watch for.

USING IT

        import rig_tail_restpose as rt_rest
        rt_rest.capture_rest_pose()             # once, at the start of a build
        rt_rest.curve_source_positions(rigname, joints)   # for the IK curve
        rt_rest.clear_rest_pose(['L_tail'])     # after moving its joints

HOW IT WORKS

    1. The first build stores the world matrix of each BN joint on the joint
       itself, in a locked attribute (REST_ATTR). It is saved with the
       scene. Next to it goes the body frame (body_frame, FRAME_ATTR):
       where the cog is with the root and cog at zero.
    2. Later builds find the attributes and leave them alone.
    3. Every reader gets the pose moved by as much as the body frame has
       moved since then (rest_matrices), so the tails stay with a rig that
       was moved by its top group or by the offsetParentMatrix of the root
       or cog.
    4. rig_tail_ik builds the IK curve from the stored positions
       (curve_source_positions).
    5. rig_tail_cleanup.capture_bn_poses reads it too. A rebuild and Remove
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

    A rest pose that an earlier version stored has no body frame. It is
    worked out from the base control group, which the build placed on the
    first joint's rest pose (anchor_rest_pose). The build calls it before it
    changes anything.

    A rebuild runs with the top group and the offsets of the root and cog
    at rest (rig_tail_keep). The rest pose is then read in the frame it was
    stored in, and the rig moves back afterwards.

Functions:
    capture_rest_pose: store the rest pose of joints that have none
    anchor_rest_pose: store the body frame of a rest pose that has none
    body_frame: where the cog is with the root and cog at zero
    base_turn: the turn of a base control group on its joint
    rest_matrix: the stored pose of one joint, where the rig is now
    rest_matrices: the same for a rig part's BN chain
    frame_shift: how far the body frame moved since the pose was stored
    curve_source_positions: the positions to build the IK curve from
    rest_positions: the stored positions of a chain, or None
    clear_rest_pose: remove the stored rest pose
'''

import maya.cmds as cmds
import maya.api.OpenMaya as om
from logger_config import logger_setup
import rig_tail_constants as rt_constants
import rig_tail_joint as rt_joint
import rig_tail_math as rt_math
import rig_tail_naming as rt_naming

logger = logger_setup(__name__)

# Locked world-matrix attribute holding a BN joint's stored rest pose. The
# whole matrix is stored, not only the position the IK curve uses, so
# rig_tail_cleanup.capture_bn_poses can put the joint's rest orientation
# back too. Storing it again after the first build would store the pose the
# spline has already smoothed, which is what this attribute is there to
# prevent.
REST_ATTR = 'restMatrix'
# Locked world matrix of the body frame (body_frame) when the rest pose was
# stored. The rest pose moves with the body frame by the difference
FRAME_ATTR = 'restFrame'


def _read(node, attr):
    '''A matrix attribute as an MMatrix, or None when the node has none.'''
    if not cmds.objExists(f'{node}.{attr}'):
        return None
    m = cmds.getAttr(f'{node}.{attr}')
    # Some callers read a matrix attribute back as [[16 floats]]
    if m and isinstance(m[0], (list, tuple)):
        m = list(m[0])
    return om.MMatrix(m) if m and len(m) == 16 else None


def _store(node, attr, matrix):
    '''Write a locked matrix attribute, in place of any it has.'''
    _delete(node, attr)
    cmds.addAttr(node, ln=attr, dt='matrix')
    cmds.setAttr(f'{node}.{attr}', list(matrix), type='matrix')
    cmds.setAttr(f'{node}.{attr}', lock=True)


def body_frame():
    '''
    Where the cog is with the root and cog at zero, as a world matrix. The
    tails hang from it, so it moves with the top group, and with the root
    or the cog when it is moved by its offsetParentMatrix. A pose on their
    channels doesn't move it.

    Before the first build has made the controls, the control group, or
    identity.

    Return
        MMatrix
    '''
    cog = rt_naming.fstr('', rt_constants.COG_CTRL)
    root = rt_naming.fstr('', rt_constants.ROOT_CTRL)

    def matrix(plug):
        return om.MMatrix(cmds.getAttr(plug))

    # A node's parentMatrix has its own offsetParentMatrix in it
    if cmds.objExists(cog):
        if root in (cmds.listRelatives(cog, p=True) or []):
            return matrix(f'{cog}.offsetParentMatrix') * matrix(f'{root}.parentMatrix[0]')
        return matrix(f'{cog}.parentMatrix[0]')
    if cmds.objExists(root):
        return matrix(f'{root}.parentMatrix[0]')
    group = rt_naming.fstr('', rt_constants.CONTROL_GRP)
    if cmds.objExists(group):
        return matrix(f'{group}.worldMatrix[0]')
    return om.MMatrix()


def _rigid(matrix):
    '''A matrix without its scale and shear.'''
    xform = om.MTransformationMatrix(matrix)
    xform.setScale([1.0, 1.0, 1.0], om.MSpace.kTransform)
    xform.setShear([0.0, 0.0, 0.0], om.MSpace.kTransform)
    return xform.asMatrix()


def _guessed_frame(rigname):
    '''
    The body frame of a rest pose that was stored without one, by a build
    before the frame was stored too.

    The build placed the base control group on the rest pose of the first
    joint, and the group keeps its place under the cog when the rig is
    moved. The frame is worked out from where the group is now.

    Return
        MMatrix or None: None without a base group to read
    '''
    joints = rt_constants.JOINTS_BN.get(rigname) or []
    base = rt_naming.fstr(rigname, rt_constants.BASECTRL)
    group = rt_naming.fstr(rigname, rt_constants.BASECTRL_GRP)
    rest = _read(joints[0], REST_ATTR) if joints and cmds.objExists(joints[0]) else None
    if rest is None or not cmds.objExists(group):
        return None
    aim = rt_math.get_local_orientation(joints)
    if aim not in rt_constants.ROT_AXIS_DICT:
        return None
    # The group's place under the cog, whichever space it is in
    placed = f'{base}_space_rest_multMatrix.matrixIn[0]'
    local = om.MMatrix(cmds.xform(group, q=True, os=True, matrix=True)) * om.MMatrix(
        cmds.getAttr(placed if cmds.objExists(placed) else f'{group}.offsetParentMatrix'))
    return local.inverse() * base_turn(aim) * _rigid(rest)


def base_turn(aim):
    '''
    The turn that the build gives a base control group on top of the first
    joint's orientation (rig_tail_control.create_basectrl).

    Arguments
        aim (str): The chain's aim axis, a key of ROT_AXIS_DICT

    Return
        MMatrix
    '''
    return om.MEulerRotation(
        [om.MAngle(v, om.MAngle.kDegrees).asRadians()
         for v in rt_constants.ROT_AXIS_DICT[aim]]).asMatrix()


def capture_rest_pose(rignames=None):
    '''
    Store each BN joint's rest world matrix, once, with the body frame.

    Call while BN is at its true rest, at the start of the build, before
    the IK curve and spline smooth anything. Only a joint without the
    attribute is stored, so a joint that already has one is left alone
    rather than stored again from a smoothed BN.

    Arguments
        rignames (list): Parts to capture, or None for all of
            rt_constants.RIGPARTS.
    '''
    rignames = rignames if rignames is not None else rt_constants.RIGPARTS
    anchor_rest_pose(rignames)
    frame = body_frame()
    for rigname in rignames:
        for jnt in rt_constants.JOINTS_BN.get(rigname, []):
            if not cmds.objExists(jnt):
                continue
            if cmds.attributeQuery(REST_ATTR, node=jnt, exists=True):
                continue  # already stored: never overwrite with the smoothed pose
            try:
                _store(jnt, REST_ATTR, cmds.xform(jnt, q=True, ws=True, m=True))
                _store(jnt, FRAME_ATTR, frame)
                logger.trace(f'Captured rest pose on {jnt}')
            except RuntimeError as e:
                logger.warning(f'Could not capture rest pose on {jnt}: {e}')


def anchor_rest_pose(rignames):
    '''
    Store the body frame of a rest pose that has none, as worked out from
    the built rig (_guessed_frame), or the frame of now.

    Call before the rig is changed, while the base control groups are where
    the last build put them.

    Arguments
        rignames (list): Parts to anchor
    '''
    for rigname in rignames:
        joints = [j for j in rt_constants.JOINTS_BN.get(rigname, [])
                  if cmds.objExists(j)
                  and cmds.attributeQuery(REST_ATTR, node=j, exists=True)
                  and not cmds.attributeQuery(FRAME_ATTR, node=j, exists=True)]
        if not joints:
            continue
        frame = _guessed_frame(rigname) or body_frame()
        for jnt in joints:
            try:
                _store(jnt, FRAME_ATTR, frame)
            except RuntimeError as e:
                logger.warning(f'Could not store the rest frame on {jnt}: {e}')


def rest_matrix(jnt, now=None):
    '''
    The stored rest pose of a joint as a world matrix, moved along with the
    body frame since it was stored.

    Arguments
        jnt (str): A BN joint
        now (MMatrix): body_frame(), when the caller has it already

    Return
        list or None: 16 floats, or None when nothing is stored
    '''
    rest = _read(jnt, REST_ATTR)
    if rest is None:
        return None
    frame = _read(jnt, FRAME_ATTR)
    if frame is None:
        return list(rest)
    return list(rest * frame.inverse() * (body_frame() if now is None else now))


def frame_shift(jnt):
    '''
    How the body frame moved since a joint's rest pose was stored. What was
    modeled around that pose has to move by this to fit the joints now.

    Arguments
        jnt (str): A BN joint

    Return
        MMatrix: identity when nothing is stored
    '''
    frame = _read(jnt, FRAME_ATTR)
    return om.MMatrix() if frame is None else frame.inverse() * body_frame()


def rest_matrices(rigname, joints=None):
    '''
    rest_matrix for each BN joint of a rig part. A rest pose without a frame
    is anchored with _guessed_frame.

    Arguments
        rigname (str): Rig part name
        joints (list): Its BN joints, as full paths when the caller has
            them, None for one that is missing. JOINTS_BN when not given

    Return
        list: 16 floats, or None, per joint
    '''
    if joints is None:
        joints = rt_constants.JOINTS_BN.get(rigname, [])
    now = body_frame()
    guessed = None
    out = []
    for jnt in joints:
        rest = _read(jnt, REST_ATTR) if jnt and cmds.objExists(jnt) else None
        if rest is None:
            out.append(None)
            continue
        frame = _read(jnt, FRAME_ATTR)
        if frame is None:
            if guessed is None:
                guessed = _guessed_frame(rigname) or now
            frame = guessed
        out.append(list(rest * frame.inverse() * now))
    return out


def rest_positions(rigname, joints):
    '''
    Stored rest world positions for a rig part, one per joint of a chain,
    where the body frame is now.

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
    matrices = rest_matrices(rigname)
    if any(m is None for m in matrices):
        return None
    return [(m[12], m[13], m[14]) for m in matrices]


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
            if cmds.objExists(jnt):
                for attr in (REST_ATTR, FRAME_ATTR):
                    _delete(jnt, attr)


def _delete(node, attr):
    '''Delete a locked attribute, if the node has it.'''
    if cmds.attributeQuery(attr, node=node, exists=True):
        cmds.setAttr(f'{node}.{attr}', lock=False)
        cmds.deleteAttr(f'{node}.{attr}')
