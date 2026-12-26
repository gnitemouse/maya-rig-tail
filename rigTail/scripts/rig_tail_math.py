"""
# rig_tail_math.py
author: Daisy Jane @gnitemouse

Math for curves, distances, vectors and orientations.

USING IT

        import rig_tail_math as rt_math
        rt_math.length_fractions(points)     # 0 to 1 along a chain
        rt_math.get_local_orientation(joints)   # '+x': the aim of a chain

THINGS TO WATCH FOR

    The curve functions work out the same curve that
    rig_tail_curve.create_curve makes, without the scene. A rest shape can
    therefore be found while the rig is posed. If create_curve changes, they
    have to change too.

    The functions that take nodes read the scene and never change it.

Functions:
    Numbers and points:
        linspace: evenly spaced values
        cumulative_lengths: the distance along a chain, at each point
        length_fractions: the same, from 0 to 1
        nearest_index: the index of the closest value
    Curves:
        clamp_degree: the degree that create_curve uses
        clamped_uniform_knots: the knots of its curve
        greville_fractions: where each CV is on the curve, from 0 to 1
        bspline_point: a point on the curve
        bspline_arclength_table: points along the curve, with distances
        bspline_at_arclength: the point at a distance along it
    Vectors and matrices:
        transform_vector: turn a displacement by a matrix
        invert_matrix: the inverse of a matrix
        axis_vector_colinearity: the local axis closest to a vector
    Nodes:
        get_world_pos: the world position of a node
        get_local_pos: its local position
        get_vec_length: the distance between two nodes
        get_local_vec: the direction from one node to another
        get_local_vec_to_worldspace: a local axis in world space
        get_axis_orientation: the world axis that some nodes run along
        get_local_orientation: the local axis that a chain runs along
"""

import bisect
import math
import maya.cmds as cmds
import maya.api.OpenMaya as om
from logger_config import logger_setup, abort_build

logger = logger_setup(__name__)


def linspace(start, stop, n):
    """
    n evenly spaced values from start to stop, both included.

    Arguments
        start (float): Start value
        stop (float): End value
        n (int): Number of values to generate

    Return
        generator: each value in the sequence, as a float
    """
    if n == 1:
        yield stop
        return
    h = (stop - start) / (n - 1)
    for i in range(n):
        yield start + h * i


def cumulative_lengths(points):
    """
    Running distance along a chain of points, starting at 0.

    Arguments
        points (list): List of [x, y, z] positions

    Return
        list: Same length as points; entry i is the distance from points[0]
            to points[i] measured along the chain
    """
    out = [0.0]
    for i in range(1, len(points)):
        a, b = points[i-1], points[i]
        out.append(out[-1] + math.sqrt(sum((b[k]-a[k])**2 for k in range(3))))
    return out


def length_fractions(points):
    """
    cumulative_lengths scaled to 0..1, base to tip.

    This is the measure an animator reads as 'how far along the tail': it is
    evenly spaced in space, unlike the joint index, which bunches toward the
    tip on a tapered chain.

    Arguments
        points (list): List of [x, y, z] positions

    Return
        list: Fractions 0..1, or all zeros for a zero-length chain
    """
    lengths = cumulative_lengths(points)
    total = lengths[-1] if lengths else 0.0
    if total <= 0:
        return [0.0] * len(points)
    return [v / total for v in lengths]


def nearest_index(values, target):
    """
    Index of the entry in values closest to target.

    Arguments
        values (list): Sorted or unsorted numbers
        target (float): Value to match

    Return
        int: Index of the closest entry, or 0 for an empty list
    """
    if not values:
        return 0
    return min(range(len(values)), key=lambda i: abs(values[i] - target))


def greville_fractions(num, degree=3):
    """
    Normalized Greville abscissae for a clamped uniform NURBS curve.

    A CV influences a stretch of curve. Its Greville abscissa is the
    parameter that belongs to it most: for CV j of a degree-d curve, the
    mean of the d knots following knot j.

    The FK curve has one CV per joint, so a joint's Greville fraction, given
    to a pointOnCurveInfo with turnOnPercentage on, lands close to that
    joint. The first two joints are furthest off.

    Not a closest-point query, which would be more accurate at the first
    joints but might not increase from joint to joint. joint_pos must
    increase, or falloff_rotation would give one control's rotation to two
    separate stretches of tail.

    Arguments
        num (int): Number of CVs
        degree (int): Curve degree, clamped against num

    Return
        list: num fractions from 0.0 at the base to 1.0 at the tip
    """
    if num < 1:
        return []
    if num == 1:
        return [0.0]
    d = clamp_degree(num, degree)
    knots = clamped_uniform_knots(num, d)
    grev = [sum(knots[j+1:j+1+d]) / d for j in range(num)]
    if grev[-1] <= 0:
        return [0.0] * num
    return [g / grev[-1] for g in grev]


def clamp_degree(num, degree=3):
    """
    Curve degree for num CVs, clamped the way create_curve clamps it.

    Arguments
        num (int): Number of CVs
        degree (int): Requested degree

    Return
        int: Usable degree, at least 1
    """
    return max(1, min(degree, num - 1))


def clamped_uniform_knots(num, degree=3):
    """
    Full knot vector for the curve cmds.curve(p=...) builds: clamped ends,
    inner knots one apart, num+degree+1 knots.

    Maya's own .knots data leaves out the outermost knot at each end; this
    returns the whole vector, which is what an evaluator needs.

    Arguments
        num (int): Number of CVs
        degree (int): Curve degree (clamped against num)

    Return
        list: num+degree+1 knot values, 0 .. num-degree
    """
    d = clamp_degree(num, degree)
    spans = num - d
    return ([0.0] * (d + 1)
            + [float(i) for i in range(1, spans)]
            + [float(spans)] * (d + 1))


def transform_vector(vec, matrix):
    """
    Transform a displacement by a matrix: the 3x3 part only, no translation.

    Maya matrices are row-major and vectors multiply on the left (v * M).
    pointMatrixMult in vectorMultiply mode does the same, so with the
    inverse matrix it undoes a value worked out here and stored.

    Arguments
        vec (list): [x, y, z] displacement
        matrix (list): 16 floats, row-major, as cmds.getAttr returns

    Return
        list: [x, y, z] transformed displacement
    """
    return [sum(vec[k] * matrix[k*4 + c] for k in range(3)) for c in range(3)]


def invert_matrix(matrix):
    """
    Inverse of a 16-float row-major matrix, in the same layout.

    Goes through MMatrix rather than transposing the 3x3, which is only the
    inverse when the matrix is a pure rotation. The frames this is used on
    have the rig's global scale in them as well.

    Arguments
        matrix (list): 16 floats, row-major, as cmds.getAttr returns

    Return
        list: 16 floats, row-major
    """
    inv = om.MMatrix(matrix).inverse()
    return [inv.getElement(r, c) for r in range(4) for c in range(4)]


def bspline_point(cvs, u, degree=3):
    """
    Evaluate a clamped uniform B-spline at parameter u, by de Boor.

    Doesn't read the scene, so it gives the rest shape of the IK driver
    curve while the rig is posed.

    Arguments
        cvs (list): CV positions, each an [x, y, z]
        u (float): Parameter, clamped into the curve's range
        degree (int): Curve degree (clamped against the CV count)

    Return
        list: [x, y, z] point on the curve
    """
    n = len(cvs)
    if n == 0:
        return [0.0, 0.0, 0.0]
    if n == 1:
        return list(cvs[0])
    d = clamp_degree(n, degree)
    knots = clamped_uniform_knots(n, d)
    lo, hi = knots[d], knots[n]
    u = min(max(u, lo), hi)
    # Span containing u. The last span is closed on the right so u == hi
    # lands on the final CV instead of falling off the end.
    k = d
    while k < n - 1 and u >= knots[k+1]:
        k += 1
    pts = [list(cvs[k-d+j]) for j in range(d+1)]
    for r in range(1, d+1):
        for j in range(d, r-1, -1):
            i = k - d + j
            den = knots[i+d-r+1] - knots[i]
            a = 0.0 if den == 0 else (u - knots[i]) / den
            pts[j] = [(1.0-a)*pts[j-1][c] + a*pts[j][c] for c in range(3)]
    return pts[d]


def bspline_arclength_table(cvs, degree=3, samples=0):
    """
    Sample a clamped uniform B-spline and add up the arclength along it.

    For B-splines only. A curve that passes through its points needs another
    table.

    Arguments
        cvs (list): CV positions, each an [x, y, z]
        degree (int): Curve degree (clamped against the CV count)
        samples (int): Sample count; 0 picks 8 per CV, and at least 200

    Return
        (list, list): (points, cumulative); cumulative[i] is the arclength
            from the start to points[i], so cumulative[-1] is the total
    """
    n = len(cvs)
    if n < 2:
        return ([list(cvs[0])] if n else [[0.0, 0.0, 0.0]]), [0.0]
    d = clamp_degree(n, degree)
    knots = clamped_uniform_knots(n, d)
    lo, hi = knots[d], knots[n]
    if samples <= 0:
        samples = max(200, 8 * n)
    points = [bspline_point(cvs, lo + (hi - lo) * i / samples, d)
              for i in range(samples + 1)]
    cumulative = [0.0]
    for i in range(1, len(points)):
        a, b = points[i-1], points[i]
        cumulative.append(cumulative[-1]
                          + math.sqrt(sum((b[k]-a[k])**2 for k in range(3))))
    return points, cumulative


def bspline_at_arclength(points, cumulative, target):
    """
    Point at a given arclength along a sampled curve.

    Interpolates inside the sample interval. Snapping to the nearest sample
    would be too coarse for solver_curve_cvs, whose passes would then not
    converge.

    Clamps to the curve's end when target runs past it.

    Arguments
        points (list): Sampled positions from bspline_arclength_table
        cumulative (list): Matching cumulative arclengths
        target (float): Arclength to find

    Return
        list: [x, y, z] position on the curve
    """
    if target <= 0 or len(points) < 2:
        return list(points[0])
    if target >= cumulative[-1]:
        return list(points[-1])
    k = max(1, min(bisect.bisect_left(cumulative, target), len(points) - 1))
    span = cumulative[k] - cumulative[k-1]
    t = 0.0 if span <= 0 else (target - cumulative[k-1]) / span
    return [points[k-1][c] + t * (points[k][c] - points[k-1][c])
            for c in range(3)]


def get_axis_orientation(nodes, secondary_axis=False):
    """
    Guess the world axis a list of objects runs along, from the spread of
    their world pivot positions.

    Arguments
        nodes (list): List of objects
        secondary_axis (bool): If True, return a second axis to go with it;
            else the axis along which the pivots spread the most

    Return
        str: '+x', '+y', or '+z' representing the axis
    """
    node_pos = []
    for node in nodes:
        node_pos.append(cmds.xform(node, q=1, ws=1, rp=1))

    # Get range of XYZ values
    range_xyz = []
    for values in zip(*node_pos):
        floats = sorted(values)
        min_val = round(floats[0], 5)
        max_val = round(floats[-1], 5)
        axis_range = max_val - min_val
        range_xyz.append(axis_range)

    # Compare edges of bounding box
    if range_xyz[0] > range_xyz[1] and range_xyz[0] > range_xyz[2]:
        if not secondary_axis:
            return '+x'
        else:
            return '+y'
    elif range_xyz[1] > range_xyz[0] and range_xyz[1] > range_xyz[2]:
        if not secondary_axis:
            return '+y'
        else:
            return '+z'
    else:
        if not secondary_axis:
            return '+z'
        else:
            return '+y'


def get_local_orientation(nodes, tol=1e-5):
    """
    Which local axis of the first node the chain runs along.

    Compares the first node with the nearest following node that is not in
    the same place, since a chain can have several joints on one point.

    Returns None when every node is in the same place. Callers must not fall
    back to a default axis then, which would orient the whole rig part
    wrongly without an error.

    Arguments
        nodes (list): List of objects (minimum 2)
        tol (float): Minimum distance for a node to count as offset

    Return
        str: '+x', '+y', '+z', '-x', '-y', or '-z', or None if the chain
            direction can't be found
    """
    if len(nodes) < 2:
        logger.warning('Need at least 2 nodes to determine chain direction')
        return None

    # First node that is actually offset from the root of the chain
    pos1 = cmds.xform(nodes[0], q=1, ws=1, t=1)
    world_vec = None
    for node in nodes[1:]:
        pos2 = cmds.xform(node, q=1, ws=1, t=1)
        vec = [pos2[i] - pos1[i] for i in range(3)]
        mag = math.sqrt(sum(v * v for v in vec))
        if mag > tol:
            world_vec = [v / mag for v in vec]
            break

    if world_vec is None:
        logger.error(f"'{nodes[0]}': every node within {tol} of the first, "
                     f'cannot determine chain direction')
        return None

    # Get joint's world matrix
    matrix = cmds.xform(nodes[0], q=1, ws=1, m=1)

    # Extract local axes from matrix (each axis is 3 values)
    local_x = [matrix[0], matrix[1], matrix[2]]
    local_y = [matrix[4], matrix[5], matrix[6]]
    local_z = [matrix[8], matrix[9], matrix[10]]

    # Dot product to find which local axis aligns with world direction
    def dot(a, b):
        return sum(a[i] * b[i] for i in range(3))

    # Find max alignment
    dots = {'x': dot(world_vec, local_x),
            'y': dot(world_vec, local_y),
            'z': dot(world_vec, local_z)}
    max_axis = max(dots, key=lambda k: abs(dots[k]))
    sign = '+' if dots[max_axis] > 0 else '-'

    result = f'{sign}{max_axis}'
    logger.trace(f'Joint chain direction: {result}')
    return result


def get_local_pos(node):
    """
    A node's local (object space) position.

    Arguments
        node (str): Node name

    Return
        list: [x, y, z] local position
    """
    return cmds.xform(node, q=1, os=1, t=1)


def get_world_pos(node):
    """
    A node's world position.

    Arguments
        node (str): Node name

    Return
        list: [x, y, z] world position
    """
    return cmds.xform(node, q=1, ws=1, t=1)


def get_local_vec_to_worldspace(node, vec=om.MVector.kXaxisVector):
    """
    A local axis vector in world space.

    Arguments
        node (str): Node name
        vec (MVector): Local vector to transform (default X-axis)

    Return
        MVector: Normalized worldspace vector
    """
    matrix = om.MGlobal.getSelectionListByName(node).getDagPath(0).inclusiveMatrix()
    vec = (vec * matrix).normal()
    return vec


def get_local_vec(start_node, end_node):
    """
    The normalized direction vector from start to end node.

    Arguments
        start_node (str): Start node name
        end_node (str): End node name

    Return
        MVector: Normalized direction vector
    """
    start = om.MVector(get_world_pos(start_node))
    end = om.MVector(get_world_pos(end_node))
    vec = om.MVector(end - start).normal()
    return vec


def get_vec_length(start_node, end_node):
    """
    The distance between two nodes.

    Arguments
        start_node (str): Start node name
        end_node (str): End node name

    Return
        float: Distance between nodes
    """
    start = om.MVector(get_world_pos(start_node))
    end = om.MVector(get_world_pos(end_node))
    length = om.MVector(end - start).length()
    return length


def axis_vector_colinearity(node, vec):
    """
    Which local axis of a node points most nearly along a world vector.

    Arguments
        node (str): Node name
        vec (tuple/list): World vector to compare

    Return
        str: 'x', 'y', or 'z'
    """
    vec = om.MVector(vec)
    x = vec * get_local_vec_to_worldspace(node, vec=om.MVector.kXaxisVector)
    y = vec * get_local_vec_to_worldspace(node, vec=om.MVector.kYaxisVector)
    z = vec * get_local_vec_to_worldspace(node, vec=om.MVector.kZaxisVector)

    maxi = max(x, y, z)
    if maxi == x:
        return 'x'
    elif maxi == y:
        return 'y'
    elif maxi == z:
        return 'z'
    else:
        abort_build(logger, 'Failed to compute axis vector colinearity.')
