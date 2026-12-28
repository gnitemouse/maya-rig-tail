"""
# rig_tail_maya.py
author: Daisy Jane @gnitemouse

Helpers around Maya commands: nodes, connections, attributes, skinning, and
the scope a build runs in.

This header is a guide to the module. It shows the calls to use in place of
plain Maya commands, says why, and lists every function by topic.

USING IT

        import rig_tail_maya as rt_maya
        with rt_maya.build_performance_scope():
            rt_maya.create_node('multMatrix', 'L_tail_x_multMatrix')
            rt_maya.ensure_connect('a.matrixSum', 'b.matrixIn[0]')
            rt_maya.remove_nodes(old_nodes)

WHAT TO USE, AND WHY

    create_node        cmds.createNode. It does nothing if the name is
                       taken, so a rebuild uses the node that is there. It
                       also picks the node type name of the running Maya
                       (NODE_TYPE_ALIASES).
    ensure_connect     cmds.connectAttr. It does nothing if the two are
                       connected already.
    remove_nodes       cmds.delete, which also deletes nodes that are
                       connected to the ones you name. This disconnects
                       first.
    set_channel_flags  cmds.setAttr with lock, keyable or channelBox. It
                       writes only what changes, and undo works.
    edit_attribute     cmds.addAttr with edit. Undoing a default value that
                       was written that way would set it to 0.
    unique_path        a short name. Two nodes can have the same one.

HOW A BUILD RUNS FASTER

    build_performance_scope stops the viewport from redrawing, switches the
    evaluation mode, and puts the build into one undo step. It puts
    everything back afterwards, even after an error. A scope inside another
    does nothing. Call force_refresh where a build has to read a result that
    Maya hasn't evaluated yet.

    build_timer and timed measure the phases and steps of a build and write
    them to the log.

THINGS TO WATCH FOR

    Never create a node with shared=True. Maya puts shared nodes of a
    referenced rig in the scene's own namespace, so two references would use
    the same nodes. shared_node_names finds the ones that older builds left.

    A new node type that Maya 2027 has renamed goes into
    NODE_TYPE_ALIASES. cmds.ls with the old name finds nothing there. Use
    rig_tail_cleanup.resolve_node_types.

    Don't write a lock through the API. Undo doesn't know about it and stops
    partway through the build.

    Most helpers log a warning and go on when one node fails, so that a
    build isn't stopped by a locked attribute.

Functions:
    Running a build:
        build_performance_scope: the scope a build runs in
        build_timer: time each phase, and log the times
        timed: time one step
        force_refresh: evaluate the scene during a build
        ensure_plugins: load the plugins a build needs
    Finding nodes:
        obj_exists: whether a node exists
        existing: the nodes of a list that exist
        unique_path: the full path of a node, if there is only one
        leaf: the short name at the end of a path
        is_end_joint: whether a joint is an '_ee_' joint
        is_marked_stray: whether Tail Setup marked a joint as stray
        is_geometry: whether a node is a mesh
        list_hierarchy: every transform under a node
        get_geometry_from_scene: the meshes at the top level of the scene
        get_constraint: the constraints on a node
    Creating and deleting nodes:
        create_node: a node, unless its name is taken
        current_node_type: a node type's name in the running Maya
        create_group: a group
        create_condition: a condition node
        create_condition_multi: one that switches several attributes
        create_curveinfo: a curveInfo node on a curve
        get_num_cv: the number of CVs of a curve
        sdk: a set driven key
        swap_shapes: replace the shapes of a transform
        remove: delete one node
        remove_nodes: delete a list of nodes
        curveinfo_consumers: the curveInfo nodes that read some curves
        shared_node_names: the shared nodes of the scene
    Parenting and placing:
        parent_to: parent a node
        is_parent: whether it is parented there already
        match_transform: put a node where another is
        opm: move a node's transform into offsetParentMatrix
        reset_opm: clear offsetParentMatrix
        reset_transforms: set the transform channels to their defaults
    Connections:
        ensure_connect: connect two plugs
        break_connection: disconnect one plug
        disconnect_all: disconnect a node
        disconnect_nodes: disconnect a list of nodes
    Attributes and channels:
        ensure_attr: add an attribute, unless it is there
        add_attribute_enum: add or update an enum or proxy attribute
        edit_attribute: change an attribute's definition
        remove_attribute: delete an attribute
        set_attr_value: set a value, unless the plug is locked or driven
        attribute_is_reusable: whether it can be edited in place
        attribute_is_proxy: whether it is a proxy
        set_channel_flags: lock, hide or show channels
        has_non_default_locked_attributes: whether a posed channel is locked
        set_joint_channels: make a joint's channels keyable or not
        finalize_joint_channels: the same for every joint of the rig
    Visibility and color:
        set_visibility: a node's visibility and its channel, unless driven
        set_transform_visibility: the channels of a transform
        set_curve_visibility: the visibility of a curve
        set_group_visibility: the visibility of a group
        set_joint_color: the viewport color of a joint
        color_skeletons: the colors of the BN, IK and FK chains
    Binding:
        bind_enabled: whether geometry is bound at all
        keep_weights: whether painted weights are kept
        bind_geometry: bind the geometry of a rig part
        unbind_geometry: unbind it
        unbind_geometry_all: unbind every mesh
        geometry_transforms: the meshes in the geometry group
        geometry_matches_rigname: whether a mesh belongs to a rig part
        find_geometry_for_rigname: the meshes of a rig part
        report_missing_geometry: warn about parts without a mesh
        bind_skincluster: bind one mesh or curve
        unbind_skincluster: unbind it
        find_skincluster: the skinCluster of a mesh
        mesh_skinclusters: the skinClusters that deform a mesh itself
        skinclusters_for_joints: the skinClusters some joints drive
        skin_influence_indices: the index of each joint in a skinCluster
        joints_missing_from_skin: joints that a mesh has no weights for
        add_missing_influences: add joints at weight 0
        rebaseline_skin: make the current pose the skin's rest pose
"""

import maya.cmds as cmds
import maya.api.OpenMaya as om
from contextlib import contextmanager
from logger_config import logger_setup, abort_build
import rig_tail_constants as rt_constants
import rig_tail_layout as rt_layout
import rig_tail_meta as rt_meta
import rig_tail_naming as rt_naming
import re
import time

logger = logger_setup(__name__)


# BUILD PERFORMANCE SCOPE ==============================================

# True while build_performance_scope() has the viewport refresh suspended.
# cmds.refresh has no query for the suspend state, so it is kept here for
# force_refresh() to put back.
_REFRESH_SUSPENDED = False

def _refresh(**kwargs):
    """
    cmds.refresh that works in batch and mayapy sessions, where refresh can
    raise instead of doing nothing.
    """
    try:
        cmds.refresh(**kwargs)
    except RuntimeError as err:
        logger.trace(f'refresh skipped: {err}')

@contextmanager
def build_performance_scope(name='rig_tail build'):
    """
    Context manager that makes a full build run fast:

    - Viewport refresh is suspended.
    - The evaluation manager is set to DG mode. In serial or parallel mode
      every new node or connection makes Maya rebuild its evaluation graph.
      The previous mode is restored afterwards.
    - One undo chunk: the build undoes as a single step.

    A scope opened inside another one does nothing, so the entry points in
    rig_tail.py can each wrap their own steps. Everything is put back in a
    finally block, so a stopped build (abort_build raises) can't leave the
    viewport suspended.
    """
    global _REFRESH_SUSPENDED
    if _REFRESH_SUSPENDED:
        yield
        return

    try:
        em_mode = (cmds.evaluationManager(q=True, mode=True) or ['off'])[0]
    except (RuntimeError, AttributeError):
        em_mode = 'off'
    cmds.undoInfo(openChunk=True, chunkName=name)
    _refresh(suspend=True)
    _REFRESH_SUSPENDED = True
    if em_mode != 'off':
        cmds.evaluationManager(mode='off')
    try:
        yield
    finally:
        if em_mode != 'off':
            cmds.evaluationManager(mode=em_mode)
        _REFRESH_SUSPENDED = False
        _refresh(suspend=False)
        cmds.undoInfo(closeChunk=True)
        _refresh(force=True)

# The build_timer of the run in progress, so any step anywhere in the build
# can time itself with timed() without every function in between having to
# take a timer argument. None outside a build; nested timers restore the
# outer one on exit.
_ACTIVE_TIMER = None


@contextmanager
def build_timer(name='build'):
    """
    Time each phase of a run and report them as one line at the end.

    Which phase takes longest depends on the scene. Reported at INFO, so it
    shows up in a normal run.

        with build_timer('rig_tail_multiple') as timer:
            with timer.phase('cleanup'):
                ...

    Steps inside a phase are timed with the module's timed(), which finds
    this timer by itself and reports on a second line.

    Arguments
        name (str): Label for the run, normally the entry point's name

    Return
        _PhaseTimer: the with target; call .phase(label) around each phase
    """
    global _ACTIVE_TIMER
    timer = _PhaseTimer(name)
    previous = _ACTIVE_TIMER
    _ACTIVE_TIMER = timer
    try:
        yield timer
    finally:
        _ACTIVE_TIMER = previous
        # Report even on a stopped build: which phase it stopped in, and how
        # long it had been running, is what the report is for
        timer.report()


@contextmanager
def timed(label):
    """
    Time one step of the build in progress; does nothing outside a
    build_timer.

    Wrap a step to see its time in the log of the next build:

        with rt_maya.timed('cleanup.unbind'):
            rt_maya.unbind_geometry(rigname)

    A label used again adds to its total, and the call count is reported
    with it, so a cost that is paid once per part shows as such. Labels are
    free text, by convention '<phase>.<step>'.

    Arguments
        label (str): Step name, for example 'cleanup.unbind'
    """
    timer = _ACTIVE_TIMER
    if timer is None:
        yield
        return
    started = time.perf_counter()
    try:
        yield
    finally:
        elapsed = time.perf_counter() - started
        total, count = timer.steps.get(label, (0.0, 0))
        timer.steps[label] = (total + elapsed, count + 1)


class _PhaseTimer:
    """Adds up wall-clock time per phase label. See build_timer."""

    def __init__(self, name):
        self.name = name
        self.phases = []          # (label, seconds), in the order run
        self.steps = {}           # label -> (seconds, calls), from timed()
        self.start = time.perf_counter()

    @contextmanager
    def phase(self, label):
        """Time one phase. A label used again adds to its total."""
        started = time.perf_counter()
        try:
            yield
        finally:
            elapsed = time.perf_counter() - started
            for i, (existing, total) in enumerate(self.phases):
                if existing == label:
                    self.phases[i] = (label, total + elapsed)
                    break
            else:
                self.phases.append((label, elapsed))

    def report(self, top=12):
        """
        Log the summary: the time of each phase and the total, then the
        slowest timed() steps. These overlap the phases, and each other
        where a step wraps another, so they are listed rather than added.

        Arguments
            top (int): How many steps to list, slowest first
        """
        total = time.perf_counter() - self.start
        if not self.phases:
            logger.info(f'{self.name}: {total:.1f}s')
        else:
            parts = ' | '.join(f'{label} {secs:.1f}s'
                               for label, secs in self.phases)
            logger.info(f'{self.name} timing: {parts} | total {total:.1f}s')
        if not self.steps:
            return
        ranked = sorted(self.steps.items(), key=lambda kv: -kv[1][0])[:top]
        steps = ' | '.join(f'{label} {secs:.1f}s x{count}'
                           for label, (secs, count) in ranked)
        logger.info(f'{self.name} steps: {steps}')


def force_refresh():
    """
    Force a full evaluation and redraw even while build_performance_scope
    has refresh suspended, by resuming it for a moment. For the places that
    need the DG evaluated partway through a build, such as
    match_fk_to_ik_rest reading the IK joints' final rest.
    """
    if _REFRESH_SUSPENDED:
        _refresh(suspend=False)
    try:
        _refresh(force=True)
    finally:
        if _REFRESH_SUSPENDED:
            _refresh(suspend=True)


# PLUGINS ==============================================================

def ensure_plugins(plugins=('matrixNodes',)):
    """
    Load the plugins the build needs. When a node type's plugin isn't
    loaded, as is common in mayapy and batch sessions, cmds.createNode
    doesn't fail. It creates an 'unknown' node with no attributes, without
    a warning, so the plugins must be loaded before any node is created.

    Arguments
        plugins (tuple): Plugin names to load
    """
    for plugin in plugins:
        if not cmds.pluginInfo(plugin, q=True, loaded=True):
            try:
                cmds.loadPlugin(plugin, quiet=True)
                logger.debug(f"Loaded required plugin '{plugin}'")
            except RuntimeError as err:
                logger.warning(f"Could not load plugin '{plugin}': {err}")


# OBJECT EXISTENCE AND DELETION ========================================

def obj_exists(node):
    """
    Whether a Maya object exists.

    Arguments
        node (str): Node name

    Return
        bool: True if object exists
    """
    return cmds.objExists(node)


def unique_path(node):
    '''
    Resolve a node name to its one full DAG path.

    With two nodes called 'rivets' under different parents, a command that
    is given the short name fails with 'More than one object matches name'.
    Callers resolve names to full paths up front instead of catching that.

    Arguments
        node (str): Node name or DAG path (None or '' is accepted)

    Return
        str or None: full path, or None when the name is missing or
            matches more than one node (both are logged)
    '''
    if not node:
        return None
    matches = cmds.ls(node, long=True) or []
    if not matches:
        return None
    if len(matches) > 1:
        logger.warning(f"'{node}' matches {len(matches)} nodes "
                       f"({', '.join(matches[:3])}); skipped. Rename the "
                       f"duplicates so the name is unique.")
        return None
    return matches[0]


def leaf(node):
    '''
    The short name at the end of a DAG path.

    Use it before testing a name. On a full path, a parent with '_ee_' in
    its name would make every joint under it look like an end joint.

    Arguments
        node (str): Node name or DAG path

    Return
        str: the last path component, or the name unchanged
    '''
    return node.split('|')[-1] if node else node


def is_end_joint(node):
    '''
    Whether a node is a chain's '_ee_' end joint, by its own name.

    Arguments
        node (str): Node name or DAG path

    Return
        bool: True when the node's own name has the '_ee_' marker
    '''
    return '_ee_' in leaf(node)


def is_marked_stray(node):
    '''
    Whether a node has the Setup phase's '_del' mark, by its own name.

    The mark says no rig part owns this joint. Test for it wherever a name
    is read, because a name that can't be read otherwise counts as a joint
    of a hand-named chain.

    Arguments
        node (str): Node name or DAG path

    Return
        bool: True when the node's own name has the mark
    '''
    return rt_constants.STRAY_SUFFIX in leaf(node)


def remove(node):
    """
    Delete one node. The curveInfo nodes it drives go with it, and other
    nodes connected to it stay, because it is disconnected first; a
    constraint is deleted without that step.

    Arguments
        node (str): Node to delete
    """
    if cmds.objExists(node):
        consumers = curveinfo_consumers([node])
        if consumers:
            cmds.delete(consumers)
        if 'Constraint' not in cmds.objectType(node):
            disconnect_all(node)
        cmds.delete(node)


def curveinfo_consumers(nodes):
    """
    The curveInfo nodes driven by a list of nodes, including through their
    shapes.

    A curve is connected to its curveInfo from the shape
    ('curveShape.worldSpace[0] -> curveInfo.inputCurve'), so asking the
    transform for connections never finds it. Deleting the curve without
    this leaves a curveInfo with no input, which then prints 'No valid NURBS
    curve' on every evaluation for the rest of the session.

    Arguments
        nodes (list): Nodes about to be deleted

    Return
        list: curveInfo nodes that would be left with no input
    """
    nodes = [n for n in nodes if n]
    if not nodes:
        return []
    # listRelatives raises on a DG node ('not a DAG object'), and this is
    # called with lists of utility nodes, so ask which are DAG first
    dag = cmds.ls(nodes, dag=True) or []
    shapes = (cmds.listRelatives(dag, s=True, f=True) or []) if dag else []
    return list(dict.fromkeys(
        cmds.listConnections(nodes + shapes, s=False, d=True,
                             type='curveInfo') or []))


def remove_nodes(nodes):
    """
    remove() for a whole list of nodes, in a handful of commands.

    Deleting a connected node can take the nodes around it too, such as the
    composeMatrix nodes of an expression. Nothing is deleted until the whole
    list is disconnected. Constraints are left out of that pass, as in
    remove().

    Arguments
        nodes (list): Nodes to delete

    Return
        int: nodes deleted
    """
    nodes = existing(nodes)
    if not nodes:
        return 0

    # Downstream curveInfo nodes go too, as remove() does
    targets = list(dict.fromkeys(nodes + curveinfo_consumers(nodes)))
    constraints = set(cmds.ls(targets, type='constraint') or [])
    disconnect_nodes([n for n in targets if n not in constraints],
                     verified=True)
    # A delete can take connected nodes with it, so check again what exists
    targets = existing(targets)
    if targets:
        cmds.delete(targets)
    return len(targets)


def existing(nodes):
    """
    The nodes in a list that exist, in one command.

    cmds.ls resolves a whole list at once where objExists asks per node, and
    teardown filters lists of hundreds at a time.

    Arguments
        nodes (list): Node names, possibly with duplicates or None

    Return
        list: the existing ones, each once
    """
    nodes = [n for n in dict.fromkeys(nodes) if n]
    if not nodes:
        # cmds.ls with no arguments returns the whole scene, and this feeds
        # cmds.delete
        return []
    return cmds.ls(nodes) or []


# PARENT OPERATIONS ====================================================

def parent_to(node, parent, a=False, r=False):
    """
    Parent a node, unless it is already under that parent.

    Arguments
        node (str): Node to parent
        parent (str): Parent node
        a (bool): Absolute mode
        r (bool): Relative mode
    """
    if not is_parent(node, parent):
        if a:
            cmds.parent(node, parent, a=1)
        elif r:
            cmds.parent(node, parent, r=1)
        else:
            cmds.parent(node, parent)


def is_parent(node, parent):
    """
    Whether a node is already a child of parent.

    Arguments
        node (str): Child node
        parent (str): Parent node

    Return
        bool: True if already parented
    """
    node_parent = cmds.listRelatives(node, p=True, typ='transform') or []
    if parent in node_parent:
        return True
    return False


# SCENE QUERIES ========================================================

def get_constraint(node, typ=None):
    """
    The constraints on a node.

    Arguments
        node (str): Node to query
        typ (str): Specific constraint type or None for any

    Return
        list: List of constraint names
    """
    constraint_types = ['parentConstraint', 'pointConstraint', 'orientConstraint',
                        'scaleConstraint', 'aimConstraint']
    if typ:
        if typ in constraint_types:
            return cmds.listRelatives(node, typ=typ) or []
        else:
            logger.error(f"typ '{typ}' must be a valid constraint type.")
    else:
        return cmds.listRelatives(node, typ='constraint') or []


def get_geometry_from_scene():
    """
    The geometry that isn't in a group: the mesh transforms at the top
    level of the scene.

    Return
        list: List of mesh transform names
    """
    geometry = []
    objects = cmds.ls(assemblies=True)
    for obj in objects:
        if is_geometry(obj):
            geometry.append(obj)
    return geometry


def is_geometry(node):
    """
    Whether a node is a mesh or a transform with a mesh shape.

    Arguments
        node (str): Node to check

    Return
        bool: True if node is mesh or transform with mesh shape
    """
    if cmds.objectType(node, i='mesh'):
        return True
    elif cmds.objectType(node, i='transform'):
        # Full paths: short shape names are ambiguous when the scene has
        # two nodes of the same name ('rivetsShape' under two 'rivets'
        # transforms)
        shapes = cmds.listRelatives(node, s=True, f=True) or []
        for shp in shapes:
            if cmds.objectType(shp, i='mesh'):
                return True
    return False


def list_hierarchy(root, end=None, predicate=None):
    """
    Every transform under a node, walked without recursion.

    Arguments
        root (str): Starting transform
        end (str): Optional stop node
        predicate (callable): Optional filter function

    Return
        list: List of transforms matching criteria
    """
    result = []
    stack = [root]
    
    while stack:
        node = stack.pop()
        if node == end:
            break
        
        if predicate is None or predicate(node):
            result.append(node)
        
        children = cmds.listRelatives(node, typ='transform') or []
        stack.extend(reversed(children))
    
    return result


# CONNECTION OPERATIONS ================================================

def disconnect_all(node, source=True, destination=True, attrs=None):
    """
    Disconnect every connection to and from a node.

    Arguments
        node (str): Node to disconnect
        source (bool): Disconnect incoming connections
        destination (bool): Disconnect outgoing connections
        attrs (list): Only disconnect specific attributes
    """
    if not cmds.objExists(node):
        return

    def disconnect(src, dst):
        # One pair that can't be disconnected (a locked plug, a connection
        # into an unknown node such as the Node Editor's own) must not stop
        # the whole cleanup
        try:
            cmds.disconnectAttr(src, dst)
        except RuntimeError as err:
            logger.trace(f"Skip disconnect '{src}' -> '{dst}': {err}")

    if source:
        if attrs:
            for attr in attrs:
                conns = cmds.listConnections(f'{node}.{attr}', s=True, d=False, p=True, c=True) or []
                for i in range(0, len(conns), 2):
                    disconnect(conns[i + 1], conns[i])
        else:
            conns = cmds.listConnections(node, s=True, d=False, p=True, c=True) or []
            for i in range(0, len(conns), 2):
                disconnect(conns[i + 1], conns[i])

    if destination:
        if attrs:
            for attr in attrs:
                conns = cmds.listConnections(f'{node}.{attr}', s=False, d=True, p=True, c=True) or []
                for i in range(0, len(conns), 2):
                    disconnect(conns[i], conns[i + 1])
        else:
            conns = cmds.listConnections(node, s=False, d=True, p=True, c=True) or []
            for i in range(0, len(conns), 2):
                disconnect(conns[i], conns[i + 1])


def disconnect_nodes(nodes, source=True, destination=True, verified=False):
    """
    disconnect_all for a whole list of nodes, in two commands.

    Faster than a call per node, since listConnections takes a whole list.

    Arguments
        nodes (list): Nodes to disconnect
        source (bool): Disconnect incoming connections
        destination (bool): Disconnect outgoing connections
        verified (bool): The caller already dropped missing nodes

    Return
        int: connections broken
    """
    nodes = list(nodes) if verified else existing(nodes)
    if not nodes:
        return 0

    broken = 0
    def disconnect(src, dst):
        # One pair that can't be disconnected must not stop the cleanup;
        # the same rule as disconnect_all
        nonlocal broken
        try:
            cmds.disconnectAttr(src, dst)
            broken += 1
        except RuntimeError as err:
            logger.trace(f"Skip disconnect '{src}' -> '{dst}': {err}")

    if source:
        conns = cmds.listConnections(nodes, s=True, d=False, p=True, c=True) or []
        for i in range(0, len(conns), 2):
            disconnect(conns[i + 1], conns[i])
    if destination:
        conns = cmds.listConnections(nodes, s=False, d=True, p=True, c=True) or []
        for i in range(0, len(conns), 2):
            disconnect(conns[i], conns[i + 1])
    return broken


def ensure_connect(src, dst):
    """
    Connect src to dst unless the two are already connected, so a
    rebuild over a live rig only queries.

    Asks isConnected, ignoring the unitConversion Maya inserts on an
    angle plug, rather than comparing names: listConnections names a
    source 'node.worldMatrix' however it was connected, so a name test
    misses 'node.worldMatrix[0]' and connectAttr then warns.

    Arguments
        src (str): Source plug (node.attribute)
        dst (str): Destination plug (node.attribute)
    """
    if cmds.isConnected(src, dst, ignoreUnitConversion=True):
        return
    cmds.connectAttr(src, dst, f=1)


def break_connection(plug):
    """
    Disconnect a plug from its source.

    Arguments
        plug (str): Attribute plug to disconnect
    """
    # set_channel_flags rather than setAttr: this runs per plug from
    # reset_opm and reset_transforms, and most plugs are not locked.
    node, _, attr = plug.partition('.')
    set_channel_flags(node, [attr], l=False, compound=True)
    if not cmds.connectionInfo(plug, id=True):
        return
    plug = cmds.connectionInfo(plug, ged=True)

    # -icn also deletes the driver, an animCurve or a conversion node, so
    # that rebuilds leave no unused nodes. It does nothing on a read-only plug,
    # as on a referenced node. A plug that is still connected afterwards
    # gets a plain disconnect.
    try:
        cmds.delete(plug, icn=True)
    except RuntimeError as err:
        logger.trace(f"delete -icn on '{plug}' refused: {err}")
    if cmds.connectionInfo(plug, id=True):
        source = cmds.connectionInfo(plug, sfd=True)
        if source:
            cmds.disconnectAttr(source, plug)


# TRANSFORM OPERATIONS =================================================

IDENTITY_MATRIX = om.MMatrix()


def opm(node):
    """
    Move a node's local transform into its offsetParentMatrix, leaving the
    node at identity but in the same world position.

    A joint or group then holds its rest pose in offsetParentMatrix, and
    translate, rotate and scale are free for the rig to drive.

    When the local matrix is already identity, as on a new group, only the
    channels are unlocked, which is much faster.

    Arguments
        node (str): Node whose transform moves into offsetParentMatrix
    """
    local_matrix = om.MMatrix(cmds.xform(node, q=1, m=1, os=1))
    if local_matrix.isEquivalent(IDENTITY_MATRIX):
        # An identity local matrix means every channel is at its default,
        # which is all has_non_default_locked_attributes tests for, so the
        # locked attribute scan below can be skipped along with the bake.
        logger.trace(f"'{node}' is already at identity, nothing to bake")
        reset_transforms(node, local_matrix=local_matrix)
        return

    locked = cmds.listAttr(node, locked=True) or []
    if has_non_default_locked_attributes(node, locked=locked):
        abort_build(logger, f'Node {node} has at least one non default locked attribute(s)')

    offset_parent_matrix = om.MMatrix(cmds.getAttr(f"{node}.offsetParentMatrix"))
    baked_matrix = local_matrix * offset_parent_matrix
    cmds.setAttr(f"{node}.offsetParentMatrix", baked_matrix, typ='matrix')
    reset_transforms(node, local_matrix=local_matrix, locked=locked)


def reset_opm(node, unlock=True):
    """
    Set offsetParentMatrix back to identity.

    Arguments
        node (str): Node to reset
        unlock (bool): If True, unlock and break connections
    """
    identity_mtx = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
    opm_attr = f"{node}.offsetParentMatrix"
    if unlock:
        break_connection(opm_attr)
    if not cmds.getAttr(opm_attr, lock=True):
        cmds.setAttr(opm_attr, *identity_mtx, type='matrix')


def reset_transforms(node, unlock=True, local_matrix=None, locked=None):
    """
    Set translate, rotate and scale (and jointOrient on a joint) back to
    their defaults, clearing the locks and incoming connections in the way.

    The rig connects drivers to these channels next, and a locked or driven
    plug would refuse them.

    Shear is not reset.

    The caller may pass in what it already read, to save the queries.

    Arguments
        node (str): Node to reset
        unlock (bool): If True, unlock and break connections
        local_matrix (MMatrix): The node's local matrix if the caller
            already read it, so opm() doesn't read it twice
        locked (list): The node's locked attributes if already queried
    """
    conns = cmds.listConnections(node, s=True, d=False, p=True, c=True) or []
    connected = {conns[i].split('.', 1)[-1] for i in range(0, len(conns), 2)}
    if locked is None:
        locked = cmds.listAttr(node, locked=True) or []
    locked = set(locked)

    if not connected:
        if local_matrix is None:
            local_matrix = om.MMatrix(cmds.xform(node, q=1, m=1, os=1))
        if local_matrix.isEquivalent(IDENTITY_MATRIX):
            if unlock and locked:
                # jointOrient is passed whether or not this is a joint: a
                # node without it costs nothing to skip (set_channel_flags),
                # which is cheaper than asking
                set_channel_flags(node, ['translate', 'rotate', 'scale',
                                         'jointOrient'],
                                  l=False, compound=True)
            return

    attributes = ['translate', 'rotate', 'scale']
    if cmds.objectType(node, i='joint'):
        attributes.append('jointOrient')

    # One pass unlocks every channel and its compound parent. A plug that
    # stays locked, as on a referenced node, is skipped by the setAttr below
    if unlock and locked:
        set_channel_flags(node, attributes, l=False, compound=True)

    for attribute in attributes:
        default_value = 1 if attribute == "scale" else 0
        for axis in 'XYZ':
            attr = f"{attribute}{axis}"
            plug = f"{node}.{attr}"
            # A lock or connection on the compound parent blocks the child
            # plug too, and reports under the parent's name: a constraint
            # driving '.translate' never shows up as 'translateX'. Both
            # names are checked, or the plug looks free and setAttr raises.
            maybe_locked = attr in locked or attribute in locked
            maybe_connected = attr in connected or attribute in connected
            if unlock:
                if maybe_connected:
                    break_connection(plug)
                try:
                    cmds.setAttr(plug, default_value)
                except RuntimeError as err:
                    logger.trace(f"Could not reset '{plug}': {err}")
            elif not maybe_locked and not maybe_connected:
                # Not unlocking, so a driven plug is left as it is rather
                # than raising.
                cmds.setAttr(plug, default_value)


def match_transform(source, target, pos=False, rot=False, scl=False, moc=False, unlock=True):
    """
    Move source onto target and store the result in offsetParentMatrix.

    With moc, source's children keep their world positions across the move.
    They are parented under a temporary group at the target and then back.
    That is slow, so it is skipped when there are no children or when source
    matches target already, as the SDK groups do after a light teardown.

    Arguments
        source (str): Source node to modify
        target (str): Target node to match
        pos (bool): Match position
        rot (bool): Match rotation
        scl (bool): Match scale
        moc (bool): Maintain offset for children
        unlock (bool): Unlock attributes before matching
    """
    def apply_transform(source, target, pos, rot, scl):
        if not (pos or rot or scl):
            cmds.matchTransform(source, target)
        else:
            cmds.matchTransform(source, target, pos=pos, rot=rot, scl=scl)

    logger.trace(f"'{source}'->'{target}'")
    if unlock:
        disconnect_all(source, source=True)
    if moc:
        src_children = cmds.listRelatives(source, typ='transform', f=True) or []
        if not src_children:
            apply_transform(source, target, pos, rot, scl)
            opm(source)
            return
        src_matrix = om.MMatrix(cmds.xform(source, q=1, m=1, ws=1))
        if src_matrix.isEquivalent(om.MMatrix(cmds.xform(target, q=1, m=1, ws=1))):
            # Already in place, so there is no move. The move into
            # offsetParentMatrix still runs. It keeps the world matrix, so
            # the children don't move.
            logger.trace(f"'{source}' already matches '{target}', nothing to move")
            opm(source)
            return
        # Children are tracked by UUID and their path is read again before
        # each use, since reparenting can rename them on a clash
        child_uids = cmds.ls(src_children, uuid=True)
        # createNode rather than cmds.group(em=True): the same empty
        # transform at the origin, for much less, once per node on this path
        tmp_grp = cmds.createNode('transform', n=f"{source}_tmp", ss=1)
        apply_transform(tmp_grp, target, pos, rot, scl)

        for uid in child_uids:
            child = cmds.ls(uid, long=True)[0]
            if unlock and 'Constraint' not in child.split('|')[-1]:
                disconnect_all(child, source=True)
            cmds.parent(child, tmp_grp, a=1)

        apply_transform(tmp_grp, target, pos, rot, scl)
        opm(source)

        for uid in child_uids:
            cmds.parent(cmds.ls(uid, long=True)[0], source, a=1)
            child = cmds.ls(uid, long=True)[0]
            if cmds.objectType(child, i='joint'):
                transf = cmds.listRelatives(child, p=True, typ='transform', f=True)[0]
                if 'transform' in transf:
                    cmds.ungroup(transf)
                    child = cmds.ls(uid, long=True)[0]
            opm(child)
        cmds.delete(tmp_grp)
    else:
        apply_transform(source, target, pos, rot, scl)
        opm(source)


def has_non_default_locked_attributes(node, attrcheck=None, locked=None):
    """
    Whether a node has a locked attribute that isn't at its default.

    Arguments
        node (str): Node to check
        attrcheck (list): Specific attributes to check
        locked (list): The node's locked attributes if the caller already
            queried them (opm does), to save the second query

    Return
        bool: True if locked non-default attributes exist
    """
    attrvalid = ['translate', 'rotate', 'scale', 'shear', 'jointOrient']
    if not attrcheck:
        attrcheck = attrvalid
    else:
        for attribute in attrcheck:
            if attribute not in attrvalid:
                logger.error(f"Attribute invalid '{attribute}'")

    # Only a locked plug can make this True, so query the locked
    # attributes once instead of reading the value and lock of every plug.
    # This runs inside opm(), which the build calls for every SDK group and
    # control, so reading every plug would take much of the build's time.
    if locked is None:
        locked = cmds.listAttr(node, locked=True) or []
    if not locked:
        return False
    defaults = {f'{attribute}{axis}': (1 if attribute == 'scale' else 0)
                for attribute in attrcheck for axis in 'XYZ'}
    for attr in locked:
        default_value = defaults.get(attr)
        if default_value is None:
            continue
        if cmds.getAttr(f'{node}.{attr}') != default_value:
            return True
    return False


# VISIBILITY ===========================================================

def set_channel_flags(node, attrs, k=None, cb=None, l=None,
                      compound=False):
    """
    Set the keyable, channel box and lock flags on a node's plugs, in a way
    undo can reverse.

    A compound name ('translate') flags its children, translateX/Y/Z. The
    compound itself is only touched with compound=True, which is what
    unlocking needs: a lock on the compound blocks its children too, and
    clearing the per-axis locks alone leaves them stuck.

    The current flags are read through the API, and only a flag that changes
    is written. The write itself has to be cmds.setAttr. Undo never sees an
    API write, and a lock it doesn't know about stops it partway through
    the build.

    A plug is keyable, shown in the channel box or neither, never both, so
    k and cb together leave it shown and not keyable. The flag being cleared
    is written before the one being set: setting either clears the other
    without recording it, and undo wouldn't bring that one back.

    Arguments
        node (str): Node whose plugs to flag
        attrs (list): Attribute names, compound or leaf. One the node
            doesn't have is skipped
        k (bool|int|None): Keyable, None to leave alone
        cb (bool|int|None): Show in channel box, None to leave alone
        l (bool|int|None): Locked, None to leave alone
        compound (bool): Also flag the compound plug itself, not only its
            per-axis children

    Return
        bool: False when the node's name doesn't match exactly one node
    """
    sel = om.MSelectionList()
    try:
        sel.add(node)
        fn = om.MFnDependencyNode(sel.getDependNode(0))
    except RuntimeError as err:
        logger.warning(f"Could not set channel flags on '{node}': {err}")
        return False

    plugs = []
    for attr in attrs:
        try:
            plug = fn.findPlug(attr, False)
        except RuntimeError:
            # 'radius' on a plain transform, for one
            continue
        if plug.isCompound:
            if compound:
                plugs.append(plug)
            plugs.extend(plug.child(i) for i in range(plug.numChildren()))
        else:
            plugs.append(plug)

    for plug in plugs:
        keyable, shown = was = plug.isKeyable, plug.isChannelBox
        if k is not None:
            keyable, shown = bool(k), shown and not k
        if cb is not None:
            keyable, shown = keyable and not cb, bool(cb)

        writes = []
        if l is not None and not l and plug.isLocked:
            writes.append({'l': False})
        changes = [('k', was[0], keyable), ('cb', was[1], shown)]
        for value in (False, True):
            writes += [{flag: value} for flag, old, now in changes
                       if old != now and now is value]
        if l and not plug.isLocked:
            writes.append({'l': True})
        if not writes:
            continue

        name = f'{node}.{plug.partialName(useLongNames=True)}'
        for flags in writes:
            try:
                cmds.setAttr(name, **flags)
            except RuntimeError as err:
                logger.trace(f"Skip flags {flags} on '{name}': {err}")
    return True


def set_visibility(node, value, k=1, cb=1, l=0, keep_locked=False):
    """
    Set a node's visibility, and show, hide or lock its channel.

    A visibility that something other than keys drives is logged and left
    alone. Setting it would fail, or slip back at the next evaluation.

    Arguments
        node (str): Node to set visibility
        value (int): Visibility value (0 or 1)
        k (int): Keyable flag
        cb (int): Channel box flag
        l (int): Lock flag
        keep_locked (bool): Leave a locked visibility alone too. Off, it is
            unlocked, as Tail Setup and Remove Rig need for the skeleton
    """
    if not cmds.objExists(node):
        logger.error(f"'{node}' does not exist.")
        return
    # No attributeQuery for 'visibility': every DAG node has it, and this
    # runs on every group, control and joint the build touches.
    plug = f"{node}.visibility"
    if not keep_locked:
        set_channel_flags(node, ['visibility'], l=False)
    if rt_meta.blocked_by(plug):
        logger.warning(f"'{plug}' is locked or driven; leaving it unchanged")
        return
    cmds.setAttr(plug, value)
    set_channel_flags(node, ['visibility'], k=k, cb=cb, l=l)


def set_transform_visibility(node, k=1, cb=1, l=0):
    """
    Show, hide or lock a transform's translate and rotate channels.

    Arguments
        node (str): Node to modify
        k (int): Keyable flag
        cb (int): Channel box flag
        l (int): Lock flag
    """
    # translate/rotate exist on every transform-derived node, so no
    # per-axis attributeQuery (same reasoning as set_joint_channels)
    set_channel_flags(node, ['translate', 'rotate'], k=k, cb=cb, l=l)


def set_curve_visibility(curve, visibility=1):
    """
    Set a curve's visibility, and make it and its channels non-keyable.

    Arguments
        curve (str): Curve transform
        visibility (int): Visibility value
    """
    set_channel_flags(curve, ['translate', 'rotate', 'scale'],
                      k=False, cb=False, l=True)
    set_visibility(curve, visibility, k=1, cb=0, l=0)


def set_group_visibility(group, visibility=1):
    """
    Set a group's visibility, make it non-keyable, and hide its channels.

    Arguments
        group (str): Group transform
        visibility (int): Visibility value
    """
    # Called for every group of the build, so only write what changes
    set_channel_flags(group, ['translate', 'rotate', 'scale'],
                      k=False, cb=False, l=True)
    set_visibility(group, visibility, k=0, cb=1, l=0)


def set_joint_channels(joint, keyable, visibility=None):
    """
    Set the keyable state of a joint's channels (translate, rotate, scale,
    radius) without locking them, so the connections that drive them
    (offsetParentMatrix, constraints, SDKs) stay intact: a lock would break
    an incoming connection, but changing the keyable flag doesn't.

    keyable=False leaves the channels shown in the channel box (cb=1) but
    non-keyable, so they can be read but not keyed by accident.
    keyable=True makes them keyable again.

    Arguments
        joint (str): Joint transform.
        keyable (bool): Keyable state to apply.
        visibility (int|None): When not None, also set the joint's
            visibility to this value (0 or 1); its keyable flag follows
            keyable.
    """
    if not cmds.objExists(joint):
        logger.error(f"'{joint}' does not exist.")
        return
    k = 1 if keyable else 0
    cb = 0 if keyable else 1
    # translate/rotate/scale exist on every transform-derived node, and so
    # does radius on a joint, so no per-axis or per-attribute
    # attributeQuery. This runs on every rig joint at the end of every
    # build.
    set_channel_flags(joint, ['translate', 'rotate', 'scale', 'radius'],
                      k=k, cb=cb)
    if visibility is not None:
        set_visibility(joint, visibility, k=k, cb=1, l=0)


def finalize_joint_channels(keyable, visibility=None, joint_dicts=None):
    """
    Apply set_joint_channels to every stored rig joint.

    The build calls this with keyable=False for all four caches, so that no
    joint is keyed by accident. Setup calls it with keyable=True,
    visibility=1 and joint_dicts=[JOINTS_BN], so that the skeleton can be
    worked on.

    Arguments
        keyable (bool): Keyable state to apply to every joint.
        visibility (int|None): When not None, force every joint's
            visibility to this value.
        joint_dicts (list|None): Joint-cache dicts to process; defaults to
            all four (BN, IK, FK, FX).

    Return
        int: number of joints processed.
    """
    if joint_dicts is None:
        joint_dicts = [rt_constants.JOINTS_BN, rt_constants.JOINTS_IK,
                       rt_constants.JOINTS_FK, rt_constants.JOINTS_FX]
    count = 0
    for jdict in joint_dicts:
        for joints in jdict.values():
            for jnt in joints:
                if cmds.objExists(jnt):
                    set_joint_channels(jnt, keyable, visibility)
                    count += 1
    state = 'keyable' if keyable else 'non-keyable'
    vis = f', visibility={visibility}' if visibility is not None else ''
    logger.debug(f'Set {count} joints {state}{vis}')
    return count


def set_joint_color(joint, color):
    """
    Color a joint's viewport wireframe through the drawing override.

    Uses overrideColor (the index, "Wireframe - Index" color), the same way
    the controls are colored, not the outliner color, which only tints the
    outliner text and does nothing in the viewport. A joint draws from its
    own transform, with no separate shape, so the override goes on the
    joint itself. Locked or connected override plugs are skipped rather
    than failing.

    Arguments
        joint (str): Joint node.
        color (str|int): COLOR_OVERRIDE name, or a raw override index.
    """
    if not cmds.objExists(joint):
        return
    index = rt_constants.COLOR_OVERRIDE.get(color, color) if isinstance(color, str) \
        else color
    # The drawing-override plugs exist on every DAG node. Asking whether one
    # can be set costs as much as setting it, so set and skip the ones that
    # refuse.
    for plug, value in (('overrideEnabled', 1),
                        ('overrideRGBColors', 0),
                        ('overrideColor', index)):
        try:
            cmds.setAttr(f'{joint}.{plug}', value)
        except RuntimeError as err:
            # Locked, or driven by a display layer or a referenced override
            logger.trace(f"Skip '{joint}.{plug}': {err}")


def color_skeletons(bn_color=None, ik_color=None, fk_color=None):
    """
    Color each stored rig joint by its chain type (BN, IK, FK; FX follows
    the IK color), so the skeletons can be told apart at a glance.

    The colors default to the rt_constants *_COLOR settings; getattr
    fallbacks keep it working when the loaded rig_tail_constants comes from
    older code without them, since the Setup and Build launchers don't
    reload it.

    Arguments
        bn_color/ik_color/fk_color (str|int|None): override the defaults.

    Return
        int: number of joints colored.
    """
    bn = bn_color or rt_constants.BN_COLOR
    ik = ik_color or rt_constants.IK_COLOR
    fk = fk_color or rt_constants.FK_COLOR
    mapping = [(rt_constants.JOINTS_BN, bn), (rt_constants.JOINTS_IK, ik),
               (rt_constants.JOINTS_FK, fk), (rt_constants.JOINTS_FX, ik)]
    count = 0
    for jdict, color in mapping:
        for joints in jdict.values():
            for jnt in joints:
                if cmds.objExists(jnt):
                    set_joint_color(jnt, color)
                    count += 1
    logger.debug(f'Coloured {count} joints (BN={bn}, IK={ik}, FK={fk})')
    return count


def swap_shapes(target, source):
    """
    Replace target's shape nodes with source's.

    The target transform is never deleted, so anything parented under it
    stays parented.

    Every shape moves, so a control built from several shapes (a sphere
    is three circles) transfers whole.

    Full DAG paths are used throughout, and an ambiguous target or source is
    an error, since two shapes often have the same short name.

    Arguments
        target (str): Transform receiving the shapes
        source (str): Transform whose shapes are moved onto target

    Return
        list: Full paths of the target's shapes after the swap
    """
    target_paths = cmds.ls(target, long=True, type='transform') or []
    source_paths = cmds.ls(source, long=True, type='transform') or []
    if len(target_paths) != 1:
        logger.error(f"'{target}' matches {len(target_paths)} transforms, "
                     f'cannot swap shapes')
        return []
    if len(source_paths) != 1:
        logger.error(f"'{source}' matches {len(source_paths)} transforms, "
                     f'cannot swap shapes')
        return []
    target, source = target_paths[0], source_paths[0]

    new_shapes = cmds.listRelatives(source, s=True, f=True) or []
    if not new_shapes:
        logger.error(f"'{source}' has no shapes to move onto '{target}'")
        return []

    # Old shapes go first so the incoming ones can't clash by name
    old_shapes = cmds.listRelatives(target, s=True, f=True) or []
    if old_shapes:
        cmds.delete(old_shapes)
    for shape in new_shapes:
        # -r keeps the shape's local CVs, so it draws in the target's
        # space exactly as it did in the source's
        cmds.parent(shape, target, r=True, s=True)

    shapes = cmds.listRelatives(target, s=True, f=True) or []
    logger.trace(f"swapped {len(shapes)} shape(s) onto '{target}'")
    return shapes


# CREATE NODES =========================================================

# Built-in node types Maya 2027 renamed, in the build's spelling -> the new
# one. Maya 2024 and 2025 know only the old spelling. 2027 still creates a
# node from it, but warns for each one, and cmds.ls(type=<old spelling>)
# there matches nothing
NODE_TYPE_ALIASES = {
    'multDoubleLinear': 'multDL',
    'addDoubleLinear': 'addDL',
    'pointMatrixMult': 'pointMatrixMultDL',
}
_current_node_types = {}


def current_node_type(node_type):
    """
    The running Maya's spelling of a node type the build spells the old way;
    any other type comes back as it is. Stored for the session: these are
    built-in types, so no plugin load can change the result.
    """
    alias = NODE_TYPE_ALIASES.get(node_type)
    if alias is None:
        return node_type
    if node_type not in _current_node_types:
        known = set(cmds.allNodeTypes() or [])
        _current_node_types[node_type] = (alias if node_type not in known and alias in known
                                          else node_type)
    return _current_node_types[node_type]


def create_node(node_type, name, **kwargs):
    """
    Create a named node unless a node by that name already exists.

    A light rebuild uses the nodes that are there, by name. Not
    createNode(shared=True), which does the same but also marks the node
    shared. Shared nodes of a referenced rig load into the scene's root
    namespace, so a second reference would use the first one's nodes.

    Arguments
        node_type (str): Maya node type, either spelling of a renamed one
            (NODE_TYPE_ALIASES)
        name (str): Node name
        **kwargs: Passed to cmds.createNode, for example p= for a DAG parent

    Return
        str or None: The new node, or None when the name was taken
    """
    if cmds.objExists(name):
        return None
    return cmds.createNode(current_node_type(node_type), n=name, ss=True, **kwargs)


def shared_node_names():
    """
    Names of the scene's own shared nodes, skipping referenced ones.

    Nodes are shared only at creation and the flag can't be cleared, so a
    rig from a version that made shared nodes keeps them through every
    light rebuild. The build looks for them to know when a part needs
    a full teardown instead. Maya's own defaults are shared as well; callers
    filter by name.

    Return
        list: Node names
    """
    names = []
    it = om.MItDependencyNodes()
    while not it.isDone():
        fn = om.MFnDependencyNode(it.thisNode())
        if fn.isShared and not fn.isFromReferencedFile:
            names.append(fn.name())
        it.next()
    return names


def create_group(group, parent=None):
    """
    Create an empty transform group.

    Arguments
        group (str): Group name
        parent (str): Optional parent

    Return
        str: Group name
    """
    if not cmds.objExists(group):
        group = create_node('transform', group)
        set_group_visibility(group)

    if parent and cmds.objExists(parent):
        if not is_parent(group, parent):
            cmds.parent(group, parent)
    return group


def create_condition(node, firstTerm=None, secondTerm=0, op=0):
    """
    Create a condition node.

    Arguments
        node (str): Condition node name
        firstTerm (str): Plug to connect to firstTerm
        secondTerm (float): secondTerm value
        op (int): Operation (0=equal, 1=not equal, 2=greater, 3=greater or equal,
                  4=less, 5=less or equal)

    Return
        str: Condition node name
    """
    create_node('condition', node)
    cmds.setAttr(f"{node}.operation", op)
    cmds.setAttr(f"{node}.secondTerm", secondTerm)
    cmds.setAttr(f"{node}.colorIfTrueR", 1)
    cmds.setAttr(f"{node}.colorIfFalseR", 0)
    cmds.setAttr(f"{node}.colorIfTrueG", 0)
    cmds.setAttr(f"{node}.colorIfFalseG", 1)
    if firstTerm:
        ensure_connect(firstTerm, f"{node}.firstTerm")
    return node


def create_condition_multi(driveattr, drivenattrs, node=None, secondTerm=0, op=0):
    """
    Create a condition node whose on and off values drive several
    attributes.

    Arguments
        driveattr (str): Attribute that drives firstTerm
        drivenattrs (list): List of driven attributes
        node (str): Optional condition node name
        secondTerm (float): secondTerm value for the on state
        op (int): Operation

    Return
        str: Condition node name
    """
    driveattr_nn = driveattr.replace('.', '_')
    driven_nn = drivenattrs[0].replace('.', '_')
    if node:
        cond = create_node('condition', node)
    else:
        cond = create_node('condition', f"{driveattr_nn}_{driven_nn}")
    if cond:
        cmds.setAttr(f"{cond}.operation", op)
        cmds.setAttr(f"{cond}.secondTerm", secondTerm)
        cmds.setAttr(f"{cond}.colorIfTrueR", 1)
        cmds.setAttr(f"{cond}.colorIfFalseR", 0)
        cmds.setAttr(f"{cond}.colorIfTrueG", 0)
        cmds.setAttr(f"{cond}.colorIfFalseG", 1)
    else:
        cond = node
    ensure_connect(driveattr, f"{cond}.firstTerm")
    for attr in drivenattrs:
        ensure_connect(f"{cond}.outColor.outColorR", attr)
    return cond


# CURVE UTILITIES ======================================================

def get_num_cv(curve):
    """
    A curve's CV count, spans and degree.

    Arguments
        curve (str): Curve name

    Return
        tuple: (num_cv, spans, degree)
    """
    spans = cmds.getAttr(f"{curve}.spans")
    degree = cmds.getAttr(f"{curve}.degree")
    form = cmds.getAttr(f"{curve}.form")
    num_cv = spans + degree
    if form == 2:
        num_cv -= degree
    logger.trace(f"numcv:{num_cv} spans:{spans} degree:{degree} form:{form}")
    return num_cv, spans, degree


def create_curveinfo(rigname, curve, typ=''):
    """
    Create a curveInfo node that measures a curve's length.

    Arguments
        rigname (str): Rig component name
        curve (str): Curve name
        typ (str): Type prefix

    Return
        str: CurveInfo node name
    """
    curveinfo = rt_naming.fstr(rigname, rt_constants.CURVEINFO, typ)
    if cmds.objExists(curveinfo):
        return curveinfo
    crvshape = cmds.listRelatives(curve, s=True, ni=True)[0]
    connections = cmds.listConnections(f"{crvshape}.worldSpace[0]") or []
    bool_create_curveinfo = True
    for cnt in connections:
        if cmds.nodeType(cnt) == 'curveInfo':
            cmds.rename(cnt, curveinfo)
            bool_create_curveinfo = False
    if bool_create_curveinfo:
        create_node('curveInfo', curveinfo)
        ensure_connect(f"{crvshape}.worldSpace[0]", f"{curveinfo}.inputCurve")
    return curveinfo


# SDK ==================================================================

def sdk(driver, driven, dv, v):
    """
    Create one set driven key.

    Arguments
        driver (str): Attribute driving the SDK
        driven (str): Attribute controlled by the SDK
        dv (int): Driver value
        v (int): Driven value
    """
    cmds.setAttr(driver, k=1)
    cmds.setAttr(driven, k=1)
    cmds.setDrivenKeyframe(driven, cd=driver, dv=dv, v=v)


# ATTRIBUTES ===========================================================

def attribute_is_reusable(node, attr, pxy=None):
    """
    Whether an existing attribute can be updated in place by addAttr -e.

    In two cases it can't, and the attribute has to be deleted and made
    again:

    1. Proxy state. addAttr -e can't set or clear 'usedAsProxy'. An
       attribute whose master was deleted stays a proxy and is stuck at its
       default value. An attribute that already is a proxy of the wanted
       master can be kept, which also keeps its place in the channel box.
    2. Type. An attribute of another type, such as a float ikfk switch from
       a hand-built rig, can't become an enum.

    Arguments
        node (str): Node name
        attr (str): Attribute long name (must exist on node)
        pxy (str): Proxy source plug, when the attribute should be a proxy

    Return
        bool: True if addAttr -e can express the wanted definition
    """
    if pxy:
        # Already a proxy of the wanted master: keep it as is. Anything
        # else must be made again to get a new proxy link.
        if attribute_is_proxy(node, attr):
            src = cmds.listConnections(f'{node}.{attr}', s=1, d=0, p=1) or []
            if pxy in src:
                return True
        return False
    if attribute_is_proxy(node, attr):
        return False  # Make it again to drop the flag; -e can't clear it
    try:
        return cmds.getAttr(f'{node}.{attr}', type=1) == 'enum'
    except RuntimeError:
        return False  # Unreadable type (message, compound): rebuild

def attribute_is_proxy(node, attr):
    """
    Whether an attribute has Maya's 'usedAsProxy' flag.

    Read through the API because addAttr only takes usedAsProxy on create,
    so no command can query it.

    Arguments
        node (str): Node name
        attr (str): Attribute long name (must exist on node)

    Return
        bool: True if the attribute is flagged as a proxy
    """
    sel = om.MSelectionList()
    sel.add(node)
    mfn = om.MFnDependencyNode(sel.getDependNode(0))
    try:
        return om.MFnAttribute(mfn.attribute(attr)).isProxyAttribute
    except (AttributeError, RuntimeError):
        # isProxyAttribute is Maya 2019 and later. On older versions report
        # False, so an attribute that can't be queried is treated as an
        # ordinary one and edited in place.
        logger.trace(f"cannot query proxy state of '{node}.{attr}'")
        return False

def edit_attribute(plug, dv=None, **kwargs):
    """
    Edit an existing dynamic attribute's definition, for a rebuild that
    reuses it.

    The default doesn't go through addAttr's dv flag: undoing that sets the
    default to 0, even when the edit changed nothing, and Reset would then
    send the dial there. It is written through the API, and only when it
    differs. Undo leaves it at the new value.

    Arguments
        plug (str): node.attribute
        dv (float|int|None): Default value, None to leave alone
        **kwargs: Other addAttr flags to edit, which undo restores
    """
    if kwargs:
        cmds.addAttr(plug, e=1, **kwargs)
    if dv is None:
        return
    sel = om.MSelectionList()
    sel.add(plug)
    attribute = sel.getPlug(0).attribute()
    if attribute.hasFn(om.MFn.kEnumAttribute):
        fn = om.MFnEnumAttribute(attribute)
    else:
        fn = om.MFnNumericAttribute(attribute)
    if abs(fn.default - dv) > 1e-6:
        fn.default = dv


def set_attr_value(plug, value):
    """
    Set an attribute, skipping it when Maya won't keep the value.

    For the states a build sets at its end, such as visibility and the IKFK
    mode. A channel that is locked, or driven by anything but keys, is logged
    and left alone. Maya would take a value on a driven key or an animation
    layer, and drop it at the next evaluation.

    Arguments
        plug (str): node.attribute
        value: Value to set

    Return
        bool: True if the value was set
    """
    if not cmds.objExists(plug):
        logger.warning(f"'{plug}' does not exist; cannot set it")
        return False
    if not cmds.getAttr(plug, settable=True) or rt_meta.blocked_by(plug):
        logger.warning(f"'{plug}' is locked or driven; leaving it unchanged")
        return False
    try:
        cmds.setAttr(plug, value)
        return True
    except RuntimeError as err:
        logger.warning(f"could not set '{plug}' to {value}: {err}")
        return False

def remove_attribute(node, attr):
    """
    Delete a dynamic attribute, unlocking it and its incoming connection
    first so the delete can't fail on a locked or driven attribute.

    Static attributes are never touched.

    Arguments
        node (str): Node name
        attr (str): Attribute long name

    Return
        bool: True if the attribute was deleted
    """
    plug = f'{node}.{attr}'
    if attr not in (cmds.listAttr(node, ud=1) or []):
        logger.warning(f"'{plug}' is not a dynamic attribute, not deleting")
        return False
    try:
        cmds.setAttr(plug, l=0)
    except RuntimeError:
        pass
    for src in cmds.listConnections(plug, s=1, d=0, p=1) or []:
        cmds.disconnectAttr(src, plug)
    cmds.deleteAttr(plug)
    return True

def add_attribute_enum(plug, ln, nn, en=None, dv=0, pxy=None):
    """
    Add an enum or proxy attribute to a node.

    An attribute that already exists is updated in place where possible, and
    otherwise deleted and made again (see attribute_is_reusable).

    Arguments
        plug (str): Node plug (for example control.attribute)
        ln (str): Attribute long name
        nn (str): Attribute nice name
        en (str): Enum name options
        dv (int): Default value
        pxy (str): Proxy attribute
    """
    logger.trace(f"plug:'{plug}' ln:'{ln}' nn:'{nn}' en:'{en}' pxy:'{pxy}'")
    re_divider = re.search(r'(?i)[^-_\s]+(?=[-_\s]*divider)', ln)
    if '.' in plug:
        node, node_attr = plug.split('.', 1)
    else:
        node, node_attr = plug, ln
        plug = f"{node}.{ln}"

    exists = bool(cmds.attributeQuery(node_attr, n=node, ex=1))
    if exists and node_attr != ln:
        cmds.setAttr(plug, l=0)
        cmds.renameAttr(plug, ln)
        plug = f"{node}.{ln}"
        node_attr = ln
    if exists and not attribute_is_reusable(node, node_attr, pxy):
        logger.trace(f"cannot edit '{plug}' into wanted definition, rebuilding")
        exists = not remove_attribute(node, node_attr)
        if exists and pxy:
            # A static attribute, which can't be deleted, is in the way of a
            # proxy. Editing it can't make a proxy, so say so instead of
            # leaving a plain enum that looks right and drives nothing.
            logger.error(f"'{plug}' cannot be replaced by a proxy of "
                         f"'{pxy}'; leaving it unchanged")
            return

    if exists:
        if pxy:
            # attribute_is_reusable only lets an existing attribute
            # through with pxy when it is already a proxy of the wanted
            # master; its definition mirrors the master, nothing to edit
            logger.trace(f'kept proxy attribute {plug}')
            rt_layout.declare(node, ln)
            return
        if re_divider:
            if en:
                cmds.addAttr(plug, nn=nn, at='enum', e=1, en=en)
            else:
                cmds.addAttr(plug, nn='----------', at='enum', e=1, en=nn)
            cmds.setAttr(plug, cb=1, l=1)
        elif en:
            edit_attribute(plug, dv=dv, nn=nn, at='enum', en=en, k=1)
        else:
            edit_attribute(plug, dv=dv, nn=nn, at='enum', en='Hide:Show', k=1)
        logger.trace(f'edited attribute {plug}')
    else:
        if re_divider:
            if en:
                cmds.addAttr(node, ln=ln, nn=nn, at='enum', en=en, k=1)
            else:
                cmds.addAttr(node, ln=ln, nn='----------', at='enum', en=nn, k=1)
            cmds.setAttr(f"{node}.{ln}", cb=1, l=1)
        elif pxy:
            cmds.addAttr(node, ln=ln, nn=nn, at='enum', pxy=pxy, k=1)
        elif en:
            cmds.addAttr(node, ln=ln, nn=nn, at='enum', en=en, dv=dv, k=1)
        else:
            cmds.addAttr(node, ln=ln, nn=nn, at='enum', en='Hide:Show', dv=dv, k=1)
        logger.trace(f"added attribute {node}.{ln}")
    # Its place in the channel box: see rig_tail_layout
    rt_layout.declare(node, ln)


def ensure_attr(node, ln, **kwargs):
    """
    Add a dynamic attribute unless the node has it already, and declare it
    to the build's channel box layout (see rig_tail_layout) either way.

    Arguments
        node (str): Node name
        ln (str): Attribute long name
        **kwargs: addAttr flags for a new attribute

    Return
        bool: True if the attribute was added
    """
    added = not cmds.attributeQuery(ln, n=node, ex=1)
    if added:
        cmds.addAttr(node, ln=ln, **kwargs)
    rt_layout.declare(node, ln)
    return added


# GEOMETRY BINDING =====================================================

def geometry_matches_rigname(rigname, geo, warn=False):
    '''
    Whether a geometry name belongs to the rig part. The preferred name is
    '<rigname>_geo', with optional numeric indices ('tail_01_geo'); a bare
    '<rigname>' or '<rigname>_01' also matches, optionally with a warning
    that it doesn't follow the naming convention. Names of other parts never
    match ('R_tail_geo' doesn't belong to 'tail').

    Arguments
        rigname (str): Rig component name
        geo (str): Geometry transform name
        warn (bool): Warn when the name lacks a geo/mesh term

    Return
        bool: True if geo belongs to the rig part
    '''
    if rt_naming.name_contains_rigname_terms(rigname, geo,
                                          terms=r'mesh|geo|geometry'):
        return True
    if rt_naming.name_matches_rigname(rigname, geo):
        if warn:
            logger.warning(
                f"Geometry '{geo}' matches rig part '{rigname}' but not "
                f"the expected naming convention '<rigname>_geo'. "
                f"Binding it anyway; consider renaming.")
        return True
    return False


def bind_geometry(rigname):
    '''
    Bind every mesh named after the rig part to its BN joints.

    A part with several meshes works because every match binds: rigname
    'tail' takes 'tail_geo', 'tail_01_geo' and 'tail_02_geo'. A mesh named after the
    part but without the geo term ('tail', 'tail_01') is bound with a
    naming warning. A mesh belonging to another part is left alone
    ('R_tail_geo' is not bound by 'tail').

    Does nothing when no geometry matches, or with BIND_GEOMETRY off.

    Arguments
        rigname (str): Rig component name
    '''
    if not bind_enabled():
        logger.debug(f'{rigname}: BIND_GEOMETRY off, geometry left alone')
        return

    if rigname not in rt_constants.JOINTS_BN or not rt_constants.JOINTS_BN[rigname]:
        logger.warning(f'No BN joints found for {rigname}, skipping geometry bind')
        return

    geos = geometry_transforms()
    if not geos:
        logger.trace('No geometry under the geometry group, skip bind')
        return

    bound = []
    for geo in geos:
        if geometry_matches_rigname(rigname, geo, warn=True):
            geo_leaf = geo.split('|')[-1]
            bind_skincluster(rt_constants.JOINTS_BN[rigname], geo,
                             f'{geo_leaf}_skinCluster',
                             preserve=keep_weights())
            bound.append(geo_leaf)
    if not bound:
        logger.trace(f'{rigname}: No geometry named after rig part, skip bind')


def geometry_transforms(root=None):
    '''
    Mesh transforms under the geometry group (or any given root).

    Without a root, referenced meshes at the top level of the scene count
    too. A build leaves them there (rig_tail_cleanup.setup_rig), and one that
    has a rig part's name is still bound.

    One typed listRelatives for the whole subtree, which is faster than
    asking is_geometry about each transform. A build calls this several
    times for each rig part.

    Intermediate shapes (the 'Orig' mesh a skinCluster leaves behind) share
    their transform with the visible shape, so each transform is kept once,
    through dict.fromkeys, which keeps the scene order.

    Arguments
        root (str): Subtree to search, defaulting to the rig geometry group.

    Return
        list: full paths of mesh transforms (empty when there is no root).
    '''
    group = root or rt_naming.fstr('', rt_constants.GEOMETRY_GRP)
    if not cmds.objExists(group):
        return []
    # Full paths: short names under a geometry group are often ambiguous
    # (L_fin|body and R_fin|body both come back as 'body'), and an
    # ambiguous name binds the skinCluster to the wrong mesh
    shapes = cmds.listRelatives(group, typ='mesh', ad=1, f=1) or []
    geos = [s.rsplit('|', 1)[0] for s in shapes]
    if not root:
        geos += [g for g in cmds.ls(assemblies=True, long=True)
                 if cmds.referenceQuery(g, isNodeReferenced=True) and is_geometry(g)]
    return list(dict.fromkeys(geos))


def find_geometry_for_rigname(rigname):
    '''
    Geometry transforms under the geometry group that match a rig part.

    Uses the same name rule as bind_geometry and unbind_geometry
    (geometry_matches_rigname: '<rigname>_geo', '<rigname>', or
    '<rigname>_NN'). Full DAG paths, since short names under a geometry
    group are often ambiguous.

    Arguments
        rigname (str): Rig component name.

    Return
        list: full paths of matching geometry transforms (empty if none).
    '''
    return [g for g in geometry_transforms()
            if geometry_matches_rigname(rigname, g)]


def report_missing_geometry(rignames):
    '''
    Warn about rig parts with no geometry matching the naming convention.

    A part whose mesh isn't named '<rigname>_geo', '<rigname>' or
    '<rigname>_NN' can't be matched, so it is neither unbound before Setup
    orients the joints, which distorts the mesh, nor bound again by the
    build. Rather than guess, this logs one warning that lists every part
    without a match, so its mesh can be renamed. Does nothing when there is
    no geometry group to bind against.

    Arguments
        rignames (list): Rig parts to check.

    Return
        list: rignames with no matching geometry.
    '''
    if not cmds.objExists(rt_naming.fstr('', rt_constants.GEOMETRY_GRP)):
        return []
    # One subtree scan for every part, not one per part
    geos = geometry_transforms()
    missing = [rn for rn in rignames
               if not any(geometry_matches_rigname(rn, g) for g in geos)]
    if missing:
        logger.warning(
            f'Geometry not found for {len(missing)} rig part(s): '
            f'{", ".join(missing)}. Their meshes do not follow the naming '
            "convention ('<rigname>_geo', '<rigname>', or '<rigname>_NN'), "
            'so they will not bind or deform - rename the meshes to match.')
    return missing


def unbind_geometry(rigname, force=False):
    '''
    Unbind the skinClusters of a rig part's geometry.

    A mesh without a skinCluster isn't touched, so its history stays, and
    unbinding leaves the other deformers of a mesh on it.

    Geometry that already has a skinCluster is left bound, and returned,
    whenever an unbind couldn't be undone by a later bind:

      - KEEP_WEIGHTS on: an unbind would lose the painted weights. A caller
        that moves the joints has to call rebaseline_skin afterwards, as
        Setup does. The build's bind_geometry uses the cluster again.
      - BIND_GEOMETRY off: nothing would bind it again afterwards.

    Arguments
        rigname (str): Rig component name
        force (bool): Unbind regardless of either setting

    Return
        list: geometry left bound on purpose (empty when everything was
            unbound).
    '''
    logger.trace(f"{rigname}: Unbind geometry")
    preserve = not force and (keep_weights() or not bind_enabled())
    kept = []
    for geo in find_geometry_for_rigname(rigname):
        if preserve and mesh_skinclusters(geo):
            kept.append(geo)
            continue
        unbind_skincluster(geo)
    if kept:
        why = 'KEEP_WEIGHTS' if keep_weights() else 'BIND_GEOMETRY off'
        logger.debug(f'{rigname}: {why}, keeping the skin on '
                     f'{len(kept)} mesh(es): '
                     f'{", ".join(g.split("|")[-1] for g in kept)}')
    return kept


def unbind_geometry_all():
    '''
    Unbind every mesh at the top level of the scene and in the geometry
    group.
    '''
    logger.trace(f"Unbind geometry")
    geos = get_geometry_from_scene()
    for geo in geos:
        if is_geometry(geo):
            unbind_skincluster(geo)
    for geo in geometry_transforms():
        unbind_skincluster(geo)


def _delete_orphan_bindposes(poses):
    '''
    Delete bindPose (dagPose) nodes no skinCluster still uses.

    Called after unbinding. Maya creates a bindPose per bind and never
    removes it, so every rebind would leave one more unused bindPose.

    Arguments
        poses (list): Candidate dagPose node names
    '''
    for pose in poses:
        if not cmds.objExists(pose):
            continue
        users = cmds.listConnections(f'{pose}.message', s=False, d=True,
                                     t='skinCluster') or []
        if not users:
            cmds.delete(pose)


# SKIN PRESERVATION ----------------------------------------------------

def bind_enabled():
    '''
    Whether the build may bind (and unbind) geometry.

    Return
        bool: rt_constants.BIND_GEOMETRY
    '''
    return bool(rt_constants.BIND_GEOMETRY)


def keep_weights():
    '''
    Whether existing skinClusters and their painted weights are kept.

    Only read when bind_enabled() is on: an unbind with no bind after it
    never happens.

    Return
        bool: rt_constants.KEEP_WEIGHTS
    '''
    return bool(rt_constants.KEEP_WEIGHTS)


def find_skincluster(node):
    '''
    The skinCluster that deforms a node itself, the last one applied when it
    has several. One that skins the target of a blendShape doesn't count
    (see mesh_skinclusters).

    Arguments
        node (str): Geometry transform or shape

    Return
        str or None: skinCluster node name.
    '''
    if not cmds.objExists(node):
        return None
    skins = mesh_skinclusters(node)
    return skins[0] if skins else None


def _leaf(name):
    ''' Short name of a DAG path ('|geo|body' -> 'body'). '''
    return name.split('|')[-1]


def skin_influence_indices(skincluster):
    '''
    Map each influence to its logical index on the skinCluster.

    Influence indices can have gaps: a mesh that has had influences added
    and removed has gaps in them. bindPreMatrix[i] has to be found through the
    matrix connections, never by counting the influence list.

    Arguments
        skincluster (str): skinCluster node

    Return
        dict: {short joint name: logical index}
    '''
    conns = cmds.listConnections(f'{skincluster}.matrix', s=True, d=False,
                                 p=True, c=True) or []
    indices = {}
    # Pairs: [<skinCluster>.matrix[i], <joint>.worldMatrix[0], ...]
    for i in range(0, len(conns) - 1, 2):
        dest, src = conns[i], conns[i + 1]
        try:
            index = int(dest.rsplit('[', 1)[-1].rstrip(']'))
        except ValueError:
            continue
        indices[_leaf(src.split('.')[0])] = index
    return indices


def add_missing_influences(skincluster, joints):
    '''
    Add joints that are not yet influences of the skinCluster, at weight 0.

    Every existing weight stays as painted, and the new joints do nothing
    until they are painted in.

    Arguments
        skincluster (str): skinCluster node
        joints (list): Joints that should influence the mesh

    Return
        list: joints actually added
    '''
    existing = {_leaf(i) for i in
                (cmds.skinCluster(skincluster, q=True, inf=True) or [])}
    added = []
    for jnt in joints:
        if _leaf(jnt) in existing or not cmds.objExists(jnt):
            continue
        try:
            # lw/wt: join the cluster with no weight. The lock is released
            # again so the weights can still be painted.
            cmds.skinCluster(skincluster, e=True, ai=jnt, lw=True, wt=0.0)
            if cmds.attributeQuery('liw', node=jnt, exists=True):
                cmds.setAttr(f'{jnt}.liw', 0)
            added.append(jnt)
        except Exception as err:
            logger.warning(f"Could not add '{jnt}' as an influence of "
                           f"'{skincluster}': {err}")
    return added


def joints_missing_from_skin(rigname):
    '''
    BN joints that aren't yet influences of a mesh that is already skinned:
    the joints a bind that keeps weights is about to add at weight 0.

    This makes a change of joint count visible. A chain that has grown
    since the mesh was painted still has a cluster with the old
    influences; keeping weights keeps every painted weight on those, adds
    the new joints with no weight, and the mesh goes on following the
    joints it was painted to. Nothing fails, the rig builds, and the tail
    deforms as though the new joints weren't there.

    Meshes with no skinCluster aren't reported: those get a new bind to the
    whole chain, which is correct. Reads the stored chain, so JOINTS_BN
    must be filled (detect_joints_bn) for this to find anything.

    Arguments
        rigname (str): Rig component name

    Return
        list: (mesh short name, [joint short names]) per affected mesh
    '''
    joints = rt_constants.JOINTS_BN.get(rigname) or []
    if not joints:
        return []
    affected = []
    for geo in find_geometry_for_rigname(rigname):
        skincluster = find_skincluster(geo)
        if not skincluster:
            continue
        existing = {_leaf(i) for i in
                    (cmds.skinCluster(skincluster, q=True, inf=True) or [])}
        missing = [_leaf(j) for j in joints if _leaf(j) not in existing]
        if missing:
            affected.append((_leaf(geo), missing))
    return affected


def _chain_influence_joints(rigname):
    '''
    The rig part's BN joints plus its end ('ee') joint.

    get_joint_chain stops before the end joint, so JOINTS_BN leaves it out.
    But Setup orients it too and it is often an influence, so a rebaseline
    that skipped it would leave the mesh's tip behind.

    Arguments
        rigname (str): Rig component name

    Return
        list: joints to rebaseline
    '''
    joints = list(rt_constants.JOINTS_BN.get(rigname) or [])
    if not joints:
        return []
    # fullPath: the Setup phase fills JOINTS_BN with full DAG paths, and the
    # end joint returned here goes straight to the skin rebaseline. A short
    # name for it can't be used once another chain in the scene has an end
    # joint of the same name, which Setup allows.
    for child in cmds.listRelatives(joints[-1], c=True, typ='joint',
                                    fullPath=True) or []:
        if child not in joints:
            joints.append(child)
    return joints


def _rest_drift(bind_pre, joint):
    '''
    How far a joint has moved since the skinCluster's rest pose was set.

    bindPreMatrix holds the inverse of the joint's world matrix at bind
    time, so bindPreMatrix * worldMatrix is the identity while the joint
    sits where it was bound; its translation is how far it moved.

    Arguments
        bind_pre (list): Stored bindPreMatrix (16 floats)
        joint (str): Influence joint

    Return
        tuple: (distance moved in scene units, largest change of a
            rotation term)
    '''
    delta = om.MMatrix(bind_pre) * om.MMatrix(
        cmds.getAttr(f'{joint}.worldMatrix[0]'))
    pos = om.MVector(delta[12], delta[13], delta[14]).length()
    rot = max(abs(delta[r * 4 + c] - (1.0 if r == c else 0.0))
              for r in range(3) for c in range(3))
    return pos, rot


def skinclusters_for_joints(joints):
    '''
    Every skinCluster these joints drive, found through the connection
    rather than through the mesh's name.

    This finds a mesh that doesn't follow the naming convention. Setup has
    to rebaseline that one too, or the mesh would be deformed when the
    joints move.

    Arguments
        joints (list): Joints to trace.

    Return
        list: skinCluster nodes, in the order first met.
    '''
    found = []
    for jnt in joints:
        for node in cmds.listConnections(jnt, type='skinCluster',
                                         source=False, destination=True) or []:
            if node not in found:
                found.append(node)
    return found


def rebaseline_skin(rigname, tolerance=None):
    '''
    Make the joints' current pose the skin's rest pose.

    Setup turns and moves the BN joints, which deforms a bound mesh. This
    writes the inverse of each moved joint's new world matrix into the
    skinCluster's bindPreMatrix. The new pose then counts as the pose the
    mesh was bound in, and the mesh has its modeled shape again, with its
    weights.

    Only the rig part's own joints are rebaselined. Other influences on a
    shared mesh (a body skinned to head and limb joints as well) didn't
    move and are left alone. Joints still within tolerance are skipped, so
    a run that changed nothing writes nothing.

    Arguments
        rigname (str): Rig component name
        tolerance (float): How far a joint may have moved and still count
            as unchanged. Defaults to rt_constants.JOINT_POS_TOLERANCE.

    Return
        int: influences rebaselined
    '''
    joints = _chain_influence_joints(rigname)
    if not joints:
        return 0
    if tolerance is None:
        tolerance = rt_constants.JOINT_POS_TOLERANCE

    total = 0
    # Found from the joints, not from the mesh names: these joints are
    # about to move, so whatever they deform has to be rebaselined whether
    # or not it is named the way the convention asks.
    for skincluster in skinclusters_for_joints(joints):
        indices = skin_influence_indices(skincluster)
        written, max_drift = [], 0.0
        for jnt in joints:
            index = indices.get(_leaf(jnt))
            if index is None:
                continue
            plug = f'{skincluster}.bindPreMatrix[{index}]'
            pos, rot = _rest_drift(cmds.getAttr(plug), jnt)
            max_drift = max(max_drift, pos)
            if pos <= tolerance and rot <= 1e-5:
                continue
            cmds.setAttr(plug, cmds.getAttr(f'{jnt}.worldInverseMatrix[0]'),
                         type='matrix')
            written.append(jnt)
        updated = len(written)
        # Only what was written: a joint whose rest pose is unchanged needs
        # nothing in the bindPose, and every name passed on is one the pose
        # has to be searched for.
        if written:
            _reset_bindpose(skincluster, written)
        total += updated
        if updated:
            logger.info(f'{rigname}: re-baselined {updated} influence(s) on '
                        f"'{_leaf(skincluster)}' (max move {max_drift:.4f}); "
                        f'skin weights kept')
        else:
            logger.debug(f"{rigname}: '{_leaf(skincluster)}' rest pose "
                         'unchanged, no re-baseline needed')
    return total


def _reset_bindpose(skincluster, joints):
    '''
    Reset the bindPose for joints whose rest pose was written, so 'Go to
    Bind Pose' and any later bind agree with the skinCluster. A missing or
    shared bindPose is skipped rather than failing.

    Only the joints that are in the pose are passed on. For any other joint
    Maya prints 'Joint X is not in the pose', which can't be caught.

    Arguments
        skincluster (str): skinCluster node
        joints (list): Joints that moved
    '''
    poses = cmds.listConnections(f'{skincluster}.bindPose',
                                 s=True, d=False) or []
    for pose in poses:
        members = set(cmds.listConnections(f'{pose}.members',
                                           s=True, d=False) or [])
        held = [j for j in joints if _leaf(j) in {_leaf(m) for m in members}]
        if not held:
            continue
        try:
            cmds.dagPose(*held, reset=True, n=pose)
        except Exception as err:
            logger.debug(f"Could not reset bindPose '{pose}': {err}")


def bind_skincluster(joints, node, name, preserve=False):
    '''
    Bind joints to the node (an object such as a curve or geometry),
    creating a skinCluster with the given name.

    skinCluster options:
        normalizeWeights: interactive
        bindMethod: closest distance between joint and point on geo
        skinMethod: classic linear
        maximumInfluences: 4
        toSelectedBones: True

    An existing skinCluster with exactly these influences is always
    reused. One with other influences is deleted and made again, unless
    preserve is on: then the rig joints are added to it at weight 0 and
    its weights are kept. Only geometry passes preserve: the IK and FK
    driver curves belong to the rig, are rebuilt with it, and must be
    bound to exactly their own joints.

    Arguments
        joints (list): List of joints
        node (str): Object to bind
        name (str): Name for skinCluster
        preserve (bool): Keep an existing cluster with other influences

    Return
        str: skinCluster node name
    '''
    if not cmds.objExists(node):
        logger.warning(f'Node does not exist: {node}')
        return None
    logger.trace(f"Bind skinCluster '{name}' to object '{node}'")

    existing_skin = mesh_skinclusters(node)
    if existing_skin:
        logger.trace(f'SkinCluster already exists on {node}: {existing_skin[0]}')

        existing_influences = cmds.skinCluster(existing_skin[0], q=True, inf=True)
        if existing_influences is not None and set(existing_influences) == set(joints):
            logger.debug(f'Reusing existing skinCluster: {existing_skin[0]}')
            return existing_skin[0]
        elif existing_influences is not None and preserve:
            # Other influences are the normal case for a mesh the rig
            # shares with the rest of the character, or one whose weights
            # have been painted. Join the existing cluster instead of
            # replacing it: deleting it here would lose the painted weights.
            added = add_missing_influences(existing_skin[0], joints)
            if added:
                logger.warning(
                    f"'{_leaf(node)}' is already skinned "
                    f"('{existing_skin[0]}'), so KEEP_WEIGHTS kept its "
                    f"weights and added {len(added)} rig joint(s) as "
                    f"influences at WEIGHT 0 - the mesh will not follow "
                    f"this rig part until they are painted in. Turn Keep "
                    f"Weights off to rebind from scratch instead (which "
                    f"deletes the existing weights), or Bind Geometry off "
                    f"to leave the mesh alone entirely.")
            else:
                logger.debug(f'Reusing existing skinCluster (superset of the '
                             f'rig joints): {existing_skin[0]}')
            return existing_skin[0]
        else:
            logger.debug(f'Removing old skinCluster {existing_skin[0]} (different joints or invalid)')
            poses = cmds.listConnections(f'{existing_skin[0]}.bindPose',
                                         s=True, d=False) or []
            cmds.delete(existing_skin[0])
            _delete_orphan_bindposes(poses)

    # bm=0: closest-distance bind method
    return cmds.skinCluster(joints, node, n=name, nw=1, bm=0, sm=0, mi=4, tsb=True)


def mesh_skinclusters(node):
    '''
    The skinClusters that deform a node itself, wherever they are in its
    history. The history also reaches the targets of a blendShape, which
    can be skinned meshes of their own; those skinClusters aren't listed.

    Arguments
        node (str): Geometry or curve transform, or its shape

    Return
        list: skinCluster nodes, the last one applied first
    '''
    shapes = set(cmds.listRelatives(node, s=1, ni=1, f=1)
                 or cmds.ls(node, shapes=True, long=True) or [])
    return [skin for skin in cmds.ls(cmds.listHistory(node), type='skinCluster') or []
            if shapes & set(cmds.ls(cmds.skinCluster(skin, q=1, geometry=1), long=1))]


def unbind_skincluster(node, delete_history=False):
    '''
    Unbind the skinClusters of a node. Its blendShapes and other deformers
    stay, and a node without a skinCluster is left as it is.

    Arguments
        node (str): Object to unbind
        delete_history (bool): Delete all of its history too, for a curve
            that the rig owns
    '''
    if not cmds.objExists(node):
        return
    # Full paths: short shape names are ambiguous when the scene has two
    # nodes of the same name
    if not cmds.listRelatives(node, s=1, ni=1, f=1):
        logger.warning(f"No shapes found for '{node}'")
        return

    for skincluster in mesh_skinclusters(node):
        poses = cmds.listConnections(f'{skincluster}.bindPose',
                                     s=True, d=False) or []
        try:
            cmds.skinCluster(skincluster, e=1, ub=1)
        except Exception as err:
            logger.warning(f"Failed to unbind '{skincluster}' from '{node}': {err}")
        _delete_orphan_bindposes(poses)

    if delete_history:
        cmds.delete(node, ch=1)
