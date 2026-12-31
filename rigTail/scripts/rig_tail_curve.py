'''
# rig_tail_curve.py
author: Daisy Jane @gnitemouse

Makes the curves of a tail, its spline IK handle, and the clusters that the
IK controls move.

This header is a guide to the module. It explains which curves there are,
how the two IK curves work together, and what to watch for. The controls
are made in rig_tail_control, and rig_tail_connect connects them to the
clusters.

USING IT

    rig_tail.rig_tail_ik calls these in order, with the rest positions of
    the joints from base to tip:

        driver = rt_curve.create_curve(rigname, positions, 'IK')
        solver = rt_curve.create_curve(rigname, positions, 'IK',
                                       tag='spline')
        clusters = rt_curve.create_clusters_on_curve(rigname, driver, 'IK')
        rt_curve.create_spline_handle(rigname, joints, solver, 'IK')
        rt_curve.connect_driver_to_solver_curve(rigname, driver, solver,
                                                'IK', jnt_pos=positions)

    FK needs only create_curve.

THE THREE CURVES

    FK curve         a CV for each joint. The variable FK controls read
                     their positions from it, and nothing deforms it.
    IK driver curve  a CV for each cluster control, and one at each end for
                     the up-vector controls. Each control moves one CV.
    IK solver curve  a CV for each joint. The ikHandle reads this one.

HOW THE IK CURVES WORK TOGETHER

    The driver curve has too few CVs to follow the shape of the chain. If
    the joints followed it directly, the tail would lose its shape and the
    curve would be shorter than the chain. So the driver curve only moves
    the solver curve away from its rest shape:

        solver_cv[i] = driver_sample(t_i)
                       + (rest_cv[i] - driver_rest(t_i))

    1. solver_curve_cvs finds the rest CVs of the solver curve. A cubic
       curve doesn't pass through its CVs, so putting them on the joints
       would leave the joints off their rest positions. It corrects the CVs
       a few times until the joints, placed by their bone lengths, are
       where they belong.
    2. connect_driver_to_solver_curve makes a pointOnCurveInfo for each
       solver CV, which samples the driver curve.
    3. It stores the part in brackets as a constant. The constant has to
       turn with the tail, so it is kept in a frame that follows the driver
       curve at that point (wire_aim_frame) and is multiplied back out.

    At rest the two driver terms cancel, and the solver curve is the shape
    of the joint chain.

THINGS TO WATCH FOR

    Work out rest shapes from the joint positions, never from a curve in
    the scene. The rig may be posed when it is rebuilt.

    rest_aim_frames and the rig must build the frame in the same way, or
    the correction is wrong. Both call wire_aim_frame.

    The CVs are driven in world space, by the FK joints, the clusters and
    the network. The curves don't inherit the transform of their groups, or
    moving the rig's top group would move them twice.

    Curves are left without construction history.

    Don't double the end CVs of the solver curve. The end tangent would be
    zero, and the last joints would crowd together and kink.

Functions:
    create_curve: the FK, IK driver or IK solver curve
    driver_curve_positions: the CVs of the driver curve at rest
    solver_curve_cvs: the CVs of the solver curve at rest
    connect_driver_to_solver_curve: wire the driver into the solver
    wire_aim_frame: the frame that follows the driver curve at a CV
    base_up_node: the up direction of those frames
    rest_aim_frames: those frames at rest
    create_spline_handle: the spline ikHandle on the solver curve
    rename_spline_handle: give a new handle its names and its group
    get_spline_handle: the existing handle, effector and curve
    create_cluster: one cluster on some CVs
    create_clusters_on_curve: every cluster of the driver curve
'''

import maya.cmds as cmds
from logger_config import logger_setup
import rig_tail_constants as rt_constants
import rig_tail_naming as rt_naming
import rig_tail_maya as rt_maya
import rig_tail_math as rt_math
import rig_tail_joint as rt_joint

logger = logger_setup(__name__)


# CURVE ================================================================

def driver_curve_positions(jnt_pos):
    '''
    CV positions of the IK driver curve: NUM_CTRL_IK joints picked evenly
    by index, with the first and last doubled for the up-vector clusters.

    create_curve and connect_driver_to_solver_curve both call this, so both
    get the same rest CVs from the same joint positions, rather than one of
    them reading the live curve.

    Arguments
        jnt_pos (list): Joint world positions, base to tip

    Return
        list: NUM_CTRL_IK + 2 CV positions
    '''
    indices = rt_math.linspace(0, len(jnt_pos)-1, rt_constants.NUM_CTRL_IK)
    return [jnt_pos[0]] + [jnt_pos[round(i)] for i in indices] + [jnt_pos[-1]]


SOLVER_CV_PASSES = 4


def solver_curve_cvs(jnt_pos, degree=3, passes=SOLVER_CV_PASSES):
    '''
    CV positions whose curve puts the joints back where they belong.

    A degree-3 curve doesn't pass through its own CVs. With the CVs at the
    joints, the spline would place the joints slightly off, and every
    rebuild would add to that.

    The ikSpline places joints by arc length, so the curve doesn't have to
    pass through the joints. The joints, placed by their own bone lengths,
    have to land on their rest positions::

        P = joints
        repeat:  P += joints - place_by_arclength(curve(P))

    Each pass makes the error smaller. This runs at build time and adds no
    nodes.

    Arguments
        jnt_pos (list): Joint rest positions, base to tip
        degree (int): Curve degree, lowered to fit the CV count
        passes (int): Correction passes; 0 returns jnt_pos unchanged

    Return
        list: CV positions, one per joint
    '''
    if len(jnt_pos) < 3 or passes <= 0:
        return [list(p) for p in jnt_pos]

    bones = [rt_math.cumulative_lengths(jnt_pos[i-1:i+1])[-1]
             for i in range(1, len(jnt_pos))]
    cvs = [list(p) for p in jnt_pos]
    for _ in range(passes):
        points, table = rt_math.bspline_arclength_table(cvs, degree)
        acc = 0.0
        landed = [points[0]]
        for bone in bones:
            acc += bone
            landed.append(rt_math.bspline_at_arclength(points, table, acc))
        cvs = [[cvs[i][k] + (jnt_pos[i][k] - landed[i][k]) for k in range(3)]
               for i in range(len(cvs))]
    return cvs


def create_curve(rigname, jnt_pos, typ, tag=''):
    '''
    Create a NURBS curve from joint positions.

    Three kinds, by typ and tag:
    - FK (no tag): one CV per joint, for the skinCluster and for the varFK
      controls to read their position from
    - IK driver (no tag): NUM_CTRL_IK CVs plus two doubled ends for the
      up-vector clusters, so each control owns exactly one CV
    - IK solver (tag='spline'): one CV per joint, ends not doubled, read
      by the ikHandle

    An existing curve of the same name is reused as it is.

    Arguments
        rigname (str): Name of rig component for curve naming
        jnt_pos (list): List of joint world positions (tuples)
        typ (str): Rig type identifier (TYPE_FK or TYPE_IK)
        tag (str): Additional tag for curve name ('spline' for the IK solver)

    Return
        str: name of the curve, or None if given fewer than 2 positions
    '''
    curve = rt_naming.fstr(rigname, rt_constants.CURVE, typ, TAG=tag)
    logger.debug(f"{rigname}: Create curve '{curve}'")
    logger.trace(f'jnt_pos len{len(jnt_pos)} {jnt_pos}')

    # Safe on a rebuild: reuse the existing curve as it is. The curve only
    # exists here when the joints are unchanged (cleanup_connections);
    # making it again would clash by name and leave the skinCluster, cluster
    # and pointOnCurveInfo connections with nothing. A real joint change
    # goes through cleanup_rigname, which deletes the curve first.
    if cmds.objExists(curve):
        logger.trace(f"Curve '{curve}' exists, reusing")
        return curve

    # Validate input
    if len(jnt_pos) < 2:
        logger.error(f'Need at least 2 joint positions, got {len(jnt_pos)}')
        return None

    if typ == rt_constants.TYPE_FK:
        # FK: a curve exactly on the joint positions, for the skinCluster
        degree = min(3, len(jnt_pos)-1)
        curve = cmds.curve(n=curve, d=degree, p=jnt_pos)

    elif typ == rt_constants.TYPE_IK:
        if tag:
            # IK spline solver curve: one CV per joint, ends not doubled.
            # Only the driver curve needs that, for the up-vector clusters.
            # Coincident end CVs here would give a zero end tangent, and the
            # last joints would crowd together and kink.
            degree = min(3, len(jnt_pos)-1)
            curve = cmds.curve(n=curve, d=degree, p=jnt_pos)
        else:
            # IK driver curve: control CVs, plus doubled ends for the
            # up-vector clusters. One cluster per CV gives each IK control a
            # single CV to move.
            all_pos = driver_curve_positions(jnt_pos)
            degree = min(3, len(all_pos)-1)
            curve = cmds.curve(n=curve, d=degree, p=all_pos)
    else:
        # Any other type: a plain curve
        degree = min(3, len(jnt_pos)-1)
        curve = cmds.curve(p=jnt_pos, d=degree, n=curve)

    # Clean up and organize
    rt_naming.rename_shapes(curve, typ='crv')
    rt_maya.set_curve_visibility(curve)
    cmds.delete(curve, ch=1) # Delete construction history

    # Before parenting, so a rig that has been moved can't offset it
    cmds.setAttr(f'{curve}.inheritsTransform', 0)
    spline_grp = rt_naming.fstr(rigname, rt_constants.SPLINE_GRP, typ)
    rt_maya.parent_to(curve, spline_grp)

    num_cv = cmds.getAttr(f'{curve}.controlPoints', size=True)
    logger.trace(f"Created curve '{curve}' with {num_cv} CVs, degree {degree}")
    return curve

# The rest correction's frame: +X follows the driver curve, +Z rolls toward
# the base control. Any axes would do, as long as rest_aim_frames and the
# rig use the same ones.
AIM_PRIMARY_AXIS = (1, 0, 0)
AIM_SECONDARY_AXIS = (0, 0, 1)


def wire_aim_frame(node, tangent_plug, up_plug, base_plug):
    '''
    Connect one aimMatrix into the frame the rest correction is held in.

    Called for the runtime nodes and for the temporary one that reads the
    rest frames, because the bake must invert the same frame the rig
    evaluates. inputMatrix is the base control, which gives the rig's global
    scale and a stable roll. Only the aim axis follows the curve.

    Arguments
        node (str): aimMatrix node name
        tangent_plug (str): Plug supplying the curve tangent (double3)
        up_plug (str): Plug supplying the roll reference (double3)
        base_plug (str): Base control worldMatrix plug

    Return
        str: the node name
    '''
    cmds.setAttr(f'{node}.primaryMode', 2) # align to a vector, not a point
    cmds.setAttr(f'{node}.secondaryMode', 2)
    cmds.setAttr(f'{node}.primaryInputAxis', *AIM_PRIMARY_AXIS, type='double3')
    cmds.setAttr(f'{node}.secondaryInputAxis', *AIM_SECONDARY_AXIS, type='double3')
    rt_maya.ensure_connect(base_plug, f'{node}.inputMatrix')
    rt_maya.ensure_connect(tangent_plug, f'{node}.primaryTargetVector')
    rt_maya.ensure_connect(up_plug, f'{node}.secondaryTargetVector')
    return node


def base_up_node(rigname, typ, basectrl):
    '''
    The roll reference for every rest frame: the base control's +Z in world.

    One per rig part, shared by all its CVs. A tangent alone leaves the roll
    about it open, and the curve's own normal can't set it: that flips where
    the curve runs straight, which is most of a tail.

    Arguments
        rigname (str): Name of rig component
        typ (str): Type identifier (TYPE_IK)
        basectrl (str): Base control

    Return
        str: pointMatrixMult node name
    '''
    node = f'{typ}_{rigname}_restup_pointMatrixMult'
    if not cmds.objExists(node):
        rt_maya.create_node('pointMatrixMult', node)
    cmds.setAttr(f'{node}.vectorMultiply', 1)
    cmds.setAttr(f'{node}.inPoint', *AIM_SECONDARY_AXIS, type='double3')
    rt_maya.ensure_connect(f'{basectrl}.worldMatrix[0]', f'{node}.inMatrix')
    return node


def rest_aim_frames(rest_cvs, params, basectrl, up_plug):
    '''
    The frame each CV's correction is measured in, at rest.

    Read from a temporary curve with the rest CVs and not computed in
    Python. The bake divides the correction by this frame and the rig
    multiplies it back by the live one, so both use wire_aim_frame.

    The base control is read live. Its pose is inverted out here and
    multiplied back in at evaluation, so it doesn't have to be at rest.

    Arguments
        rest_cvs (list): Driver curve CV positions at rest, world space
        params (list): Driver curve parameter per solver CV
        basectrl (str): Base control
        up_plug (str): Roll reference plug (base_up_node)

    Return
        list: One 16-float matrix per parameter
    '''
    degree = min(3, len(rest_cvs)-1)
    tmp_curve = cmds.curve(d=degree, p=rest_cvs)
    tmp_shape = cmds.listRelatives(tmp_curve, s=1, ni=1)[0]
    tmp_poci = cmds.createNode('pointOnCurveInfo', ss=1)
    tmp_aim = cmds.createNode('aimMatrix', ss=1)
    cmds.connectAttr(f'{tmp_shape}.worldSpace[0]', f'{tmp_poci}.inputCurve')
    wire_aim_frame(tmp_aim, f'{tmp_poci}.normalizedTangent', up_plug,
                   f'{basectrl}.worldMatrix[0]')

    frames = list()
    for param in params:
        cmds.setAttr(f'{tmp_poci}.parameter', param)
        frames.append(cmds.getAttr(f'{tmp_aim}.outputMatrix'))

    # remove_nodes, not cmds.delete, which would also delete the up node
    # upstream of tmp_aim. The runtime frames still need it.
    rt_maya.remove_nodes([tmp_aim, tmp_poci, tmp_curve])
    return frames


def connect_driver_to_solver_curve(rigname, driver_curve, solver_curve, typ,
                                   jnt_pos=None):
    '''
    Connect the driver curve, which the clusters deform, into the solver
    curve as an offset from rest rather than an absolute position.

    Each solver CV gets a pointOnCurveInfo sampling the driver curve at a
    fixed parameter, and is driven as::

        solver_cv[i] = driver_sample(t_i) + (rest_cv[i] - driver_rest(t_i))

    The bracketed term is a build-time constant: how far the low-CV driver
    curve falls short of the real shape at that CV. The header says why
    absolute positions don't work.

    The constant is a local displacement, not a world vector, because it
    has to turn with the character. A pointMatrixMult in vectorMultiply
    mode multiplies it out through a live frame (3x3 only, since it is a
    displacement and not a position).

    That frame follows the driver curve, not the base control. In the base
    control's frame the correction wouldn't turn when the tail bends, and
    would push an S into the curve. An aimMatrix per CV takes its aim from
    the tangent of the same pointOnCurveInfo. inputMatrix is basectrl, which
    keeps the rig's global scale in the correction.

    A cluster owns a single CV with the handle's rotate pivot on it, so
    rotating an IK control does nothing to the curve. That is also why the
    control-to-cluster constraints in rig_tail_connect are safe without
    maintainOffset.

    Arguments
        rigname (str): Name of rig component
        driver_curve (str): Curve with clusters (low CV set)
        solver_curve (str): Curve used by ikHandle (one CV per joint)
        typ (str): Type identifier (TYPE_IK)
        jnt_pos (list): Joint rest positions the curves were built from.
            The rest correction needs them, and is skipped without them,
            leaving the CVs driven by absolute position.
    '''
    logger.trace(f"Connect driver curve '{driver_curve}' to solver curve '{solver_curve}'")

    # Get curve shape nodes for connections
    driver_shape = cmds.listRelatives(driver_curve, s=1, ni=1)[0]
    solver_shape = cmds.listRelatives(solver_curve, s=1, ni=1)[0]

    # Get curve information for parameterization
    solver_num_cv = cmds.getAttr(f'{solver_curve}.controlPoints', size=True)
    driver_num_cv = cmds.getAttr(f'{driver_curve}.controlPoints', size=True)

    # Use solver curve's actual parameter range (after ikHandle rebuilding)
    solver_min_param = cmds.getAttr(f'{solver_curve}.minValue')
    solver_max_param = cmds.getAttr(f'{solver_curve}.maxValue')
    solver_param_range = solver_max_param - solver_min_param

    # Driver curve parameter range for sampling
    driver_min_param = cmds.getAttr(f'{driver_curve}.minValue')
    driver_max_param = cmds.getAttr(f'{driver_curve}.maxValue')
    driver_param_range = driver_max_param - driver_min_param

    logger.trace(f'Solver CVs: {solver_num_cv}, Driver CVs: {driver_num_cv}')
    logger.trace(f'Solver param range: {solver_min_param:.3f} to {solver_max_param:.3f}')
    logger.trace(f'Driver param range: {driver_min_param:.3f} to {driver_max_param:.3f}')

    # Rest reference for the offset. Both sides come from jnt_pos, not from
    # the scene, so this is the same on every rebuild. The lengths must
    # match: the solver curve is one CV per joint (see create_curve), so
    # anything else means the two were built from different joints, and a
    # correction would be a guess.
    # The correction is held in a frame aimed down the driver curve (see
    # the docstring), and that frame still takes its roll and the rig's
    # global scale from the base control. Without a basectrl there is
    # nothing to take either from, so skip the correction rather than store
    # an offset fixed in world space.
    # Parameters first: the rest frames are read in one pass over a
    # temporary curve, rather than one per CV inside the loop.
    if solver_num_cv == 1:
        driver_params = [driver_min_param + (driver_param_range * 0.5)]
    else:
        driver_params = [driver_min_param + driver_param_range
                         * (float(i) / (solver_num_cv - 1))
                         for i in range(solver_num_cv)]

    rest_cv = None
    basectrl = rt_naming.fstr(rigname, rt_constants.BASECTRL)
    if jnt_pos and len(jnt_pos) == solver_num_cv and cmds.objExists(basectrl):
        # Not jnt_pos itself: a degree-3 curve doesn't pass through its own
        # CVs, so aiming the correction at the joints would leave the spline
        # placing them off it. solver_curve_cvs solves for the CVs that put
        # the joints where they belong (see there).
        rest_cv = solver_curve_cvs(jnt_pos, min(3, len(jnt_pos)-1))
        driver_rest_cv = driver_curve_positions(jnt_pos)
        up_node = base_up_node(rigname, typ, basectrl)
        rest_frames = rest_aim_frames(driver_rest_cv, driver_params, basectrl,
                                      f'{up_node}.output')
    elif jnt_pos and not cmds.objExists(basectrl):
        logger.warning(
            f"{rigname}: No base control '{basectrl}' to anchor the IK rest "
            f'correction to - skipping it, so the IK rest shape will be the '
            f'low-CV driver curve as before')
    elif jnt_pos:
        logger.warning(
            f'{rigname}: {len(jnt_pos)} joint positions against '
            f'{solver_num_cv} solver CVs - skipping the rest correction, so '
            f'the IK rest shape will be the low-CV driver curve as before')

    # Create pointOnCurveInfo nodes for each solver curve CV (reuse existing)
    for cv_i in range(solver_num_cv):
        # Create pointOnCurveInfo node to sample driver curve
        poci = f'{typ}_{rigname}_poci_{cv_i:02d}_pointOnCurveInfo'
        if not cmds.objExists(poci):
            rt_maya.create_node('pointOnCurveInfo', poci)
        rt_maya.ensure_connect(f'{driver_shape}.worldSpace[0]', f'{poci}.inputCurve')

        # Solver CV position mapped evenly onto the driver curve's parameters
        driver_param = driver_params[cv_i]
        cmds.setAttr(f'{poci}.parameter', driver_param)
        logger.trace(f'CV {cv_i}: parameter {driver_param:.3f}')

        src = poci
        src_attr = ('positionX', 'positionY', 'positionZ')
        if rest_cv is not None:
            # Rest correction: what the low-CV driver curve can't follow at
            # this CV, held in the curve's own frame here, so it turns with a
            # local bend and not only with the rig
            sample = rt_math.bspline_point(driver_rest_cv, driver_param)
            offset = [rest_cv[cv_i][k] - sample[k] for k in range(3)]
            local = rt_math.transform_vector(
                offset, rt_math.invert_matrix(rest_frames[cv_i]))

            # aimMatrix: the driver curve's frame at this parameter
            restaim = f'{typ}_{rigname}_restaim_{cv_i:02d}_aimMatrix'
            if not cmds.objExists(restaim):
                rt_maya.create_node('aimMatrix', restaim)
            wire_aim_frame(restaim, f'{poci}.normalizedTangent',
                           f'{up_node}.output', f'{basectrl}.worldMatrix[0]')

            # pointMatrixMult, vectorMultiply: local offset back out to world
            restvec = f'{typ}_{rigname}_restfix_{cv_i:02d}_pointMatrixMult'
            if not cmds.objExists(restvec):
                rt_maya.create_node('pointMatrixMult', restvec)
            cmds.setAttr(f'{restvec}.vectorMultiply', 1)
            cmds.setAttr(f'{restvec}.inPoint', *local, type='double3')
            rt_maya.ensure_connect(f'{restaim}.outputMatrix',
                                   f'{restvec}.inMatrix')

            restfix = f'{typ}_{rigname}_restfix_{cv_i:02d}_plusMinusAverage'
            if not cmds.objExists(restfix):
                rt_maya.create_node('plusMinusAverage', restfix)
            cmds.setAttr(f'{restfix}.operation', 1) # add
            rt_maya.ensure_connect(f'{poci}.position', f'{restfix}.input3D[0]')
            rt_maya.ensure_connect(f'{restvec}.output', f'{restfix}.input3D[1]')
            src = restfix
            src_attr = ('output3Dx', 'output3Dy', 'output3Dz')
            if cv_i == 0 or cv_i == solver_num_cv-1:
                logger.trace(f'CV {cv_i}: rest offset {offset} local {local}')

        # Connect position to solver curve CV
        for attr, axis in zip(src_attr, 'xyz'):
            rt_maya.ensure_connect(
                f'{src}.{attr}',
                f'{solver_shape}.controlPoints[{cv_i}].{axis}Value')

    logger.trace(f'Created {solver_num_cv} pointOnCurveInfo connections')

    # Store driver curve reference on solver curve for cleanup and debugging
    if not cmds.attributeQuery('driver_curve', n=solver_curve, ex=1):
        cmds.addAttr(solver_curve, ln='driver_curve', dt='string')
        cmds.setAttr(f'{solver_curve}.driver_curve', driver_curve, type='string')


# SPLINE ===============================================================

# The fewest joints the spline handle is made for. The check and its
# message both read it, so the two can't disagree
SPLINE_MIN_JOINTS = 3


def create_spline_handle(rigname, joints, curve, typ=rt_constants.TYPE_IK):
    '''
    Create a spline IK handle reading the given solver curve.

    cmds.ikHandle builds its own curve and simplifies it to a few CVs. The
    handle is created with that temporary curve, then the solver curve is
    connected to .inCurve in its place and the temporary one is deleted.

    Any handle and effector with these names are removed first, so there is
    never a second node with the same name.

    Arguments
        rigname (str): Name of rig component
        joints (list): List of joints for IK chain (at least
            SPLINE_MIN_JOINTS)
        curve (str): IK solver curve name
        typ (str): Rig type identifier (TYPE_IK)

    Return
        spline_list (list): [ikhandle, effector, curve] after renaming, or
            None when there are fewer than SPLINE_MIN_JOINTS joints
    '''
    if len(joints) < SPLINE_MIN_JOINTS:
        logger.error(f'Needs at least {SPLINE_MIN_JOINTS} joints, got '
                     f"{len(joints)}: '{joints}'")
        return None

    # Remove the earlier handle and effector by name, so a rebuild over an
    # existing rig (the light teardown, which keeps these nodes) can't leave
    # a second node of the same name for a later short-name lookup to fail
    # on ("Too many objects or values"). The full teardown removes them the
    # same way.
    # Not through get_spline_handle: it returns [] whenever the handle's
    # joint-list query is empty, which is its state on a rebuilt chain, the
    # very case where the old handle has to go. It also returns the solver
    # curve, which is the one passed in here (create_curve reuses it) and
    # connected to the new handle below, so removing that list would delete
    # the curve about to be used. cmds.ikHandle below always makes the
    # handle and effector again, so removing them by name can't break a
    # working part.
    rt_maya.remove('curveInfo1')
    rt_maya.remove(rt_naming.fstr(rigname, rt_constants.SPLINE_HANDLE, typ))
    rt_maya.remove(rt_naming.fstr(rigname, rt_constants.SPLINE_EFFECTOR, typ))

    # Make the IK handle: [ikhandle, effector, temp_curve]
    spline_list = cmds.ikHandle(n=rt_naming.fstr(rigname, rt_constants.SPLINE_HANDLE, typ),
                                sj=joints[0],
                                ee=joints[-1],
                                sol='ikSplineSolver')

    # Get curve CV information
    num_cv, _spans, _degree = rt_maya.get_num_cv(spline_list[2])
    logger.trace(f"ikHandle curve '{spline_list[2]}' has {num_cv} CVs, {_spans} spans, degree {_degree}")

    # Replace the ikHandle's curve with the solver curve
    # Get shape nodes
    ikhandle_crvshape = cmds.listRelatives(spline_list[2], s=1, ni=1)[0]
    ikspline_crvshape = cmds.listRelatives(curve, s=1, ni=1)[0]
    # Disconnect the temporary curve from the ikHandle. On a rebuild the
    # connection may already be gone; the connection below sets inCurve
    # either way, so only disconnect when the connection exists.
    if cmds.isConnected(f'{ikhandle_crvshape}.worldSpace[0]', f'{spline_list[0]}.inCurve'):
        cmds.disconnectAttr(f'{ikhandle_crvshape}.worldSpace[0]', f'{spline_list[0]}.inCurve')
    # Connect solver curve to ikHandle
    rt_maya.ensure_connect(f'{ikspline_crvshape}.worldSpace[0]', f'{spline_list[0]}.inCurve')

    return rename_spline_handle(rigname, spline_list, curve, typ)

def rename_spline_handle(rigname, spline_list, curve, typ):
    '''
    Bring a handle and effector onto the naming template, parent them under
    the spline group and delete the temporary curve.

    Arguments
        rigname (str): Name of rig component
        spline_list (list): [ikhandle, effector, temp_curve] from cmds.ikHandle
        curve (str): Solver curve name
        typ (str): Rig type identifier (TYPE_IK)

    Return
        list: [renamed_handle, renamed_effector, curve]
    '''
    spline_handle = rt_naming.fstr(rigname, rt_constants.SPLINE_HANDLE, typ)
    spline_effector = rt_naming.fstr(rigname, rt_constants.SPLINE_EFFECTOR, typ)

    # Rename components
    cmds.rename(spline_list[0], spline_handle)
    cmds.rename(spline_list[1], spline_effector)
    rt_maya.remove(spline_list[2]) # Delete temp curve

    # Organize
    rt_maya.parent_to(spline_list[0], rt_naming.fstr(rigname, rt_constants.SPLINE_GRP, typ))
    rt_naming.rename_shapes(curve, typ='crv')
    rt_maya.set_curve_visibility(curve)

    return [spline_handle, spline_effector, curve]

def get_spline_handle(rigname, joints=None):
    '''
    Find the existing spline handle by name, and its effector and curve.

    Arguments
        rigname (str): Name of rig component
        joints (list): Joints the handle must span; checked when given

    Return
        tuple: (ikhandle, effector, curve), or [] when the handle is
            missing, isn't an ikHandle, has no joint list, or spans joints
            other than the ones given
    '''
    spline_handle = rt_naming.fstr(rigname, rt_constants.SPLINE_HANDLE, rt_constants.TYPE_IK)

    if not cmds.objExists(spline_handle):
        return []

    # Check that it is an ikHandle, not another node left with the name
    if cmds.nodeType(spline_handle) != 'ikHandle':
        logger.warning(f'{spline_handle} exists but is not an ikHandle')
        return []

    # Get spline handle info
    try:
        effector = cmds.ikHandle(spline_handle, q=True, ee=True)
        curve = cmds.ikHandle(spline_handle, q=True, c=True).split('|')[-2]
        jl = cmds.ikHandle(spline_handle, q=True, jl=True)
    except (RuntimeError, TypeError) as e:
        logger.warning(f'Failed to query ikHandle {spline_handle}: {e}')
        return []

    # Validate joint list
    if jl is None:
        logger.warning(f'IK handle {spline_handle} has no joint list')
        return []

    # If joints provided, validate against them
    if joints:
        if not (rt_joint.is_equal_joint(jl[0], joints[0]) and rt_joint.is_equal_joint(jl[-1], joints[-2])):
            logger.warning(f'IK handle joint mismatch')
            return []

    logger.trace(f'({spline_handle}, {effector}, {curve})')
    return (spline_handle, effector, curve)


# CLUSTERS =============================================================

def create_cluster(cluster_names, curve, cv_i):
    '''
    Create a cluster on given CVs of a curve, reusing one that exists.

    Arguments
        cluster_names (list): [cluster_node_name, cluster_handle_name]
        curve (str): Target curve name
        cv_i (int or str): CV index, or a CV range string ('curve.cv[1:5]')

    Return
        list: [cluster_node, cluster_handle]
    '''
    cluster_node, cluster_handle = cluster_names

    if cmds.objExists(cluster_node):
        logger.trace(f'Cluster exists: {cluster_node}')
        return [cluster_node, cluster_handle]
    else:
        if isinstance(cv_i, int):
            cv_target = f'{curve}.cv[{cv_i}]'
        else:
            cv_target = cv_i
        logger.trace(f'Creating cluster: {cluster_node} on {cv_target}')
        cluster = cmds.cluster(cv_target, n=cluster_node, rel=False)
        return cluster

def create_clusters_on_curve(rigname, curve, typ, show_handle=False):
    '''
    Create the whole row of clusters on a curve: the up-vector pair on the
    first and last CV, then one control cluster per inner CV.

    IK only; any other typ logs an error and returns []. Nothing deforms
    the FK curve: the varFK controls only read positions from it
    (set_curveinfo_fk), and FK twist and roll come from their own SDK-layer
    network (connect_twist_roll). The up-vector pair is for IK only:
    build_advanced_twist uses it as the spline handle's world-up objects,
    which needs an ikHandle.

    Clusters already on the curve are deleted first, handles included,
    since a handle left behind would clash by name with the new cluster's.

    Arguments
        rigname (str): Name of rig component
        curve (str): NURBS curve name
        typ (str): Must be TYPE_IK
        show_handle (bool): Show Maya's clusterHandles in the viewport

    Return
        list: (cluster_node, cluster_handle) pairs, the up-vector base and
            end first, then the control clusters in CV order.
            create_controls_ik depends on that order
    '''
    if typ != rt_constants.TYPE_IK:
        logger.error(f'Invalid TYPE {typ}. Clusters are IK only.')
        return []

    logger.debug(f"Create clusters on curve '{curve}'")
    clusters = list()

    # Delete old clusters, with their handle transforms: a handle left
    # behind would clash by name with the new cluster's handle
    crvshape = cmds.listRelatives(curve, shapes=True, noIntermediate=True) or []
    for shape in crvshape:
        deformers = cmds.listHistory(shape) or []
        for node in deformers:
            if cmds.objExists(node) and cmds.nodeType(node) == 'cluster':
                handles = cmds.listConnections(f'{node}.matrix', s=True, d=False) or []
                cmds.delete(node)
                for handle in handles:
                    if cmds.objExists(handle):
                        rt_maya.remove(handle)

    # Get curve CV information
    num_cv, _spans, _degree = rt_maya.get_num_cv(curve)
    logger.trace(f"Curve '{curve}' has {num_cv} CVs, {_spans} spans, degree {_degree}")

    # IK: the up-vector clusters at the first and last CVs
    cluster_upv_bse = rt_naming.fstr(rigname, rt_constants.CLUSTER_UPV, typ, TAG='base')
    cluster_handle_bse = rt_naming.fstr(rigname, rt_constants.CLUSTER_UPV_HANDLE, typ, TAG='base')
    cluster_upv_end = rt_naming.fstr(rigname, rt_constants.CLUSTER_UPV, typ, TAG='end')
    cluster_handle_end = rt_naming.fstr(rigname, rt_constants.CLUSTER_UPV_HANDLE, typ, TAG='end')

    clusters.append(create_cluster([cluster_upv_bse, cluster_handle_bse], curve, 0))
    clusters.append(create_cluster([cluster_upv_end, cluster_handle_end], curve, num_cv-1))

    # Control clusters for the inner CVs (1 to num_cv-2). The order matters:
    # create_controls_ik takes handles[0:2] as the up-vector pair and
    # handles[2:] as the controls (its duplicate_ends flag).
    for i in range(1, num_cv-1):
        cluster_node = rt_naming.fstr(rigname, rt_constants.CLUSTER, typ, i)
        cluster_handle = rt_naming.fstr(rigname, rt_constants.CLUSTER_HANDLE, typ, i)
        clusters.append(create_cluster([cluster_node, cluster_handle], curve, i))

    # Put them under the cluster group. The callers make it, but it can be
    # missing after a build that was stopped or switched modes.
    cluster_grp = rt_naming.fstr(rigname, rt_constants.CLUSTER_GRP, typ)
    if not cmds.objExists(cluster_grp):
        logger.warning(f"Cluster group '{cluster_grp}' missing, creating it")
        rt_maya.create_group(cluster_grp,
                            parent=rt_naming.fstr('', rt_constants.CLUSTERS_GRP))
    for cluster_node, cluster_handle in clusters:
        rt_maya.parent_to(cluster_handle, cluster_grp)
        cmds.setAttr(f'{cluster_handle}.displayHandle', show_handle)
        logger.trace(f'[{cluster_node}, {cluster_handle}],')

    logger.trace(f'Created {len(clusters)} clusters for {typ}')
    cmds.select(clear=True)
    return clusters
