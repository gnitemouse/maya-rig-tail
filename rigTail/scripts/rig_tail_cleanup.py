'''
# rig_tail_cleanup.py
author: Daisy Jane @gnitemouse

Takes down the old rig before a build, finds the joint chains, and removes
a rig when it is asked to.

This header is a guide to the module. It covers the teardown at the start
of a build, the removal of a rig, and how chains are found, and ends with
what to watch for. For what Remove Rig keeps and deletes, see Removing a rig
in rig_tail_documentation.md.

USING IT

    A build calls cleanup_rig and setup_rig (see rig_tail). To remove a rig
    from a script:

        import rig_tail_cleanup as rt_cleanup
        rt_cleanup.remove_rig()              # every included rig part
        rt_cleanup.remove_rig(['L_tail'])    # one part
        rt_cleanup.rig_leftovers()           # what is still in the scene

    To rename a rig part in the scene and in the settings:

        rt_cleanup.rename_rigpart('tail', 'C_tail')

HOW A TEARDOWN IS CHOSEN

    cleanup_rig looks at each rig part and takes one of two ways:

    1. Full (cleanup_rigname): deletes the curves, clusters, effects and
       utility nodes, and the controls that the new layout doesn't have
       (rig_tail_control.wanted_controls). The other controls stay, so that
       what people added to them stays too. It is used when the joints
       moved or changed, when the control counts or the FK/IK options
       changed, and with Force Rebuild.
    2. Light (cleanup_connections): keeps the nodes and only disconnects
       them, so the build can use them again. It is used for the rest.

    rig_tail_cache says whether something changed. Both ways keep the BN
    joints and the geometry bound to them. The networks of effects that are
    switched off are deleted in both (cleanup_disabled_effects).

HOW A REMOVAL WORKS

    remove_rig uses the full teardown, then goes further:

    1. The rest pose of every BN joint is read while the rig still works.
    2. The rig of each part is deleted, with its controls and its FK and IK
       chains. Objects under the controls are moved out (free_children).
    3. The BN joints become plain joints in that pose. The skinClusters
       stay connected.
    4. If no other part is built, the skeleton and geometry are moved out
       and the root group is deleted. A hierarchy that other rigging uses is
       kept.
    5. The nodes that a teardown by name misses are deleted.

HOW CHAINS ARE FOUND

    detect_joints_bn finds the BN chain of each rig part by the naming
    template. set_joints then makes the FK and IK chains as copies of it.
    It keeps existing ones when fk_ik_match_bn finds them in the same place
    and facing the same way.

THINGS TO WATCH FOR

    Leave the parts that aren't being built alone. A part that is excluded,
    or built but not in RIGPARTS, is a standing part
    (rig_tail_cache.standing_parts). Its nodes and its cog attributes have
    to survive anything that works on the whole scene.

    Leave driven keys that the build didn't make alone, wherever they are:
    on other rigging, on the cog's dials or on a dial of a tail's control.
    part_sdk_curves picks out the ones the build made.

    Disconnect a node before deleting it. Maya deletes nodes along a
    connection, so use rt_maya.remove_nodes and not cmds.delete.

    Only cut the incoming connections of a BN joint. The outgoing
    worldMatrix is what the geometry is bound to.

    List nodes by type with resolve_node_types. Some node types have
    another name in Maya 2027, and cmds.ls finds nothing for the old one.

    When matching names, include the underscore after the rig part name.
    'tail_' keeps a teardown of 'tail' away from 'tail2'.

    Move only what belongs to the parts being built. The scene can hold the
    rest of the character, and other rigging can depend on where it is
    (_own_top_level).

    Rigs from older builds can have shared nodes, which break when the rig
    is referenced twice. The flag can't be removed, so remove_shared_nodes
    deletes the nodes and the part gets a full teardown.

Functions:
    Teardown:
        cleanup_rig: take down every part that is being built
        cleanup_rigname: the full teardown of one part
        cleanup_connections: the light teardown of one part
        free_children: move objects out from under controls that go
        cleanup_anim_effects: delete the effect networks of one part
        cleanup_disabled_effects: delete those of effects switched off
        cleanup_dangling_unit_conversions: delete unused conversion nodes
        cleanup_dangling_curveinfo: delete curveInfo nodes without a curve
        remove_shared_nodes: delete the shared nodes of an older build
        part_sdk_curves: the driven-key curves the build made for some parts
        fx_expression_patterns: names of the effect expressions of a part
        fx_effect_patterns: names of the nodes one effect owns
        resolve_node_types: node type names as this Maya spells them
    Removal:
        remove_rig: strip the rig down to skeleton and geometry
        removal_scope: the parts a removal takes, and those it leaves
        rig_leftovers: rig nodes still in the scene after a removal
        capture_bn_poses: the rest matrix of every BN joint
        restore_bn_skeleton: turn BN chains back into plain joints
    Hierarchy:
        setup_rig: create the root, cog, base controls and groups
        set_root: set ROOT and match the root group in the scene to it
        find_existing_root_grp: the rig root group in the scene
        rename_components: rename nodes from older versions
    Chains:
        detect_joints_bn: find the BN chain of every rig part
        detect_joints_fk_ik: find the FK and IK chains of one part
        set_joints_auto: find or make the chains of every part
        set_joints: find or make the chains of one part
        create_rename_joints: rename BN, or copy FK and IK from it
        rename: rename a node, if it exists
        fk_ik_match_bn: whether FK and IK are still in line with BN
        restore_fk_joint_chain: take the FK joints out of their groups
        fk_sdk_structure_is_current: whether those groups can be reused
        bn_start_candidates: every BN chain in the scene, by rig part
        duplicate_rigparts: rig parts that several chains have
        rigpart_has_joints: whether a part has BN joints
        rename_rigpart: rename a part in the scene and the settings
        unique_path: the one full path of a node name
'''

import fnmatch
import math
import re
import maya.cmds as cmds
import maya.api.OpenMaya as om
from logger_config import logger_setup, abort_build
import rig_tail_constants as rt_constants
import rig_tail_naming as rt_naming
import rig_tail_maya as rt_maya
import rig_tail_joint as rt_joint
import rig_tail_cache as rt_cache
import rig_tail_control as rt_control
import rig_tail_connect as rt_connect
import rig_tail_ctrlall as rt_ctrlall
import rig_tail_mirror as rt_mirror
import rig_tail_meta as rt_meta
import rig_tail_space as rt_space
import rig_tail_stretch as rt_stretch

logger = logger_setup(__name__)

# The conversion sweep covers the whole scene, so running it per rig part
# would walk every conversion node in the scene again to find the same
# unused ones. While cleanup_rig defers it, callers only record that one is
# due, and it runs once at the end. A caller on its own still sweeps at
# once, so the helper is safe to call by itself.
_DEFER_CONVERSION_SWEEP = False
_CONVERSION_SWEEP_PENDING = False

# The utility node types the build creates and a teardown deletes. It is
# both the type filter for cmds.ls and the set of name suffixes, since the
# build names each node for its type (see cleanup_rigname).
UTILITY_NODE_TYPES = ['condition', 'multiplyDivide', 'plusMinusAverage',
                      'multDoubleLinear', 'pointMatrixMult', 'blendTwoAttr',
                      'clamp', 'setRange', 'choice', 'curveInfo',
                      'pointOnCurveInfo', 'remapValue', 'aimMatrix']

# Node types Maya has renamed (see rig_tail_maya). cmds.ls(type=<old
# spelling>) matches nothing on a Maya that renamed them, so every scan by
# type here passes its list through resolve_node_types first
NODE_TYPE_ALIASES = rt_maya.NODE_TYPE_ALIASES


def resolve_node_types(types):
    '''
    The node type names that the running Maya's cmds.ls knows.

    Each name is kept if this Maya knows it, and swapped for its alias if
    not (NODE_TYPE_ALIASES), so one list works in every Maya version. Only
    one spelling is passed: cmds.ls warns rather than raises on a type it
    doesn't know, which would be a warning per scan per rig part.

    A name neither spelling covers is dropped. It is a type from a plugin
    that isn't loaded, matrixNodes or quatNodes.

    allNodeTypes is read on each call rather than cached, because a plugin
    can load partway through a session and a cached list would go stale.

    Arguments
        types (list): Node type names, in the build's own spelling

    Return
        list: the names to pass to cmds.ls, each once, in order
    '''
    known = set(cmds.allNodeTypes() or [])
    resolved = []
    for typ in types:
        if typ in known:
            resolved.append(typ)
        alias = NODE_TYPE_ALIASES.get(typ)
        if alias and alias in known:
            resolved.append(alias)
    return list(dict.fromkeys(resolved))


def fx_expression_patterns(rigname):
    '''
    The FX expression nodes, which no teardown can usefully keep: build_loop,
    build_wave and build_noise each build their expression again, whatever
    they find.

    Both teardowns use it. The light one deletes only these and keeps the
    rest of the FX network, since build_curl reuses its nodes in place.

    The wave and noise patterns are loose enough to catch every spelling of
    the names a scene may have, not only the one in use.

    Arguments
        rigname (str): Name of rig component

    Return
        list: name patterns, matched against a node's leaf name
    '''
    return [
        f'{rigname}_*wave*_expression',
        f'{rigname}_*noise*_expression',
        f'{rigname}_loop_time_expression',
    ]


def fx_effect_patterns(rigname, effect):
    '''
    The nodes one animation effect owns, matched against a leaf name.

    Only the effects rig_tail_anim builds. rt_constants.EFFECTS also has
    'stretchy', whose network belongs to rig_tail_stretch and is deleted
    with the rest of the stretch rig.

    Arguments
        rigname (str): Name of rig component
        effect (str): Key from rt_constants.EFFECTS

    Return
        list: name patterns, empty for an effect owning no network here
    '''
    typ = rt_constants.TYPE_FX
    return {
        'wave': [f'{rigname}_*wave*_expression',
                 f'{rigname}_*_wave_composeMatrix',
                 f'{rigname}_wave_*',
                 f'{typ}_{rigname}_wave_*'],
        'noise': [f'{rigname}_*noise*_expression',
                  f'{rigname}_*_noise_composeMatrix'],
        'curl': [f'{rigname}_curl*_multiplyDivide',
                 f'{rigname}_curl*_plusMinusAverage',
                 f'{rigname}_curl*_clamp',
                 f'{rigname}_*_curl_composeMatrix',
                 f'{typ}_{rigname}_curl_*'],
        'loop': [f'{rigname}_loop_time_expression',
                 f'{rigname}_loop_time',
                 f'{typ}_{rigname}_loop_*'],
    }.get(effect, [])


def cleanup_disabled_effects(rigname):
    '''
    Delete the networks of the animation effects that are switched off.

    The light teardown keeps the FX network for the build to reuse. For an
    effect that is switched off nothing would delete it, and it would go on
    evaluating at every frame.

    It reads the current settings, not the previous build. LAST_BUILD is
    empty after a restart while the nodes are still in the scene.

    Arguments
        rigname (str): Name of rig component

    Return
        int: nodes deleted
    '''
    patterns = []
    for effect in ('wave', 'curl', 'noise', 'loop'):
        if not rt_constants.EFFECTS.get(effect):
            patterns += fx_effect_patterns(rigname, effect)
    if not patterns:
        return 0

    # One scene scan however many patterns, then match in Python, where a
    # name test costs nothing (see cleanup_anim_effects)
    typ = rt_constants.TYPE_FX
    candidates = cmds.ls(f'{rigname}_*', f'{typ}_{rigname}_*') or []
    nodes = [n for n in dict.fromkeys(candidates)
             if any(fnmatch.fnmatchcase(n.split('|')[-1], p)
                    for p in patterns)]
    if not nodes:
        return 0

    # Expressions first, and as one batch: a delete spreads through the
    # nodes connected to an expression (see cleanup_anim_effects)
    expressions = [n for n in nodes if cmds.nodeType(n) == 'expression']
    removed = rt_maya.remove_nodes(expressions)
    removed += rt_maya.remove_nodes([n for n in nodes
                                     if n not in set(expressions)])
    cleanup_dangling_unit_conversions()

    logger.debug(f'{rigname}: {removed} node(s) removed for disabled effects')
    return removed


# CLEANUP ==============================================================

def cleanup_rig(fk, ik):
    '''
    Clear the way for a rebuild, across every rig part being built
    (rig_tail_cache.active_parts: RIGPARTS without RIGPARTS_EXCLUDE). The
    build runs it before anything is created.

    Each part takes one of two ways, chosen from the caches:

        cleanup_rigname       full: delete, and let the build make it
                              again. Used when the skeleton or the node
                              layout changed, or a rebuild was forced.
        cleanup_connections   light: keep the nodes and cut their drivers.
                              Used when both caches say nothing changed.

    A full teardown always takes down both modes, not only the ones being
    rebuilt: an earlier build may have left the other mode's curves,
    clusters and spline handles behind, and the build makes only what was
    asked for.

    The scan of utility nodes by type and the conversion sweep cover the
    whole scene, so they run once and not per part.

    A standing part (rt_cache.standing_parts: excluded, or built but not
    listed) isn't torn down, so nothing here that covers the whole scene
    may take its nodes either. See part_sdk_curves.

    Arguments
        fk (bool): Clean up FK components
        ik (bool): Clean up IK components
    '''
    logger.debug(f'-----------------------------------------------------')
    logger.info(f"Cleanup Rig")

    # Clear control cache
    rt_connect.clear_control_cache()
    # The mirror measurement is stored per build, and Setup can re-orient a
    # chain between two builds of one session
    rt_mirror.clear_sign_cache()
    # Before the caches are validated, since this can delete cached joints
    legacy_parts = remove_shared_nodes(rt_cache.active_parts())
    # Validate cache
    rt_cache.validate_cache()
    # Control count and build-mode changes invalidate the node layout for
    # every part
    structure_changed = rt_cache.validate_cache_structure(fk, ik)

    # The build's own SDK animCurves in one delete. The rest of the scene's
    # belong to someone else: a standing part, other rigging, or a dial that
    # was given a driven key
    logger.trace(f"Cleaning up SDK curves")
    with rt_maya.timed('cleanup.sdk_curves'):
        anim_curves = cmds.ls(type=['animCurveUU', 'animCurveUL', 'animCurveUA', 'animCurveTT'])
        own_curves = part_sdk_curves(anim_curves, rt_cache.active_parts())
        other_curves = [c for c in anim_curves if c not in own_curves
                        and cmds.listConnections(c, s=False, d=True)]
        # The wave's curves stay with the rest of its network: the light
        # teardown keeps it, and the full teardown and
        # cleanup_disabled_effects delete it by name. Deleting them here
        # would also take the wave's expression along
        doomed = [c for c in own_curves if not _is_wave_curve(c)]
        if doomed:
            cmds.delete(doomed)

    global _DEFER_CONVERSION_SWEEP
    _DEFER_CONVERSION_SWEEP = True
    try:
        cleanup_dangling_unit_conversions()

        # Shared by every part. rt_maya.remove_nodes skips nodes an earlier
        # part already deleted, and cleanup creates nothing, so one scan
        # stays correct for the whole loop.
        utility_nodes = cmds.ls(type=resolve_node_types(UTILITY_NODE_TYPES)) or []

        for rigname in rt_cache.active_parts():
            joints_changed = rt_cache.validate_cache_joints(rigname)
            with rt_maya.timed('cleanup.unbind'):
                rt_maya.unbind_geometry(rigname)

            if (rt_constants.FORCE_REBUILD or joints_changed
                    or structure_changed or rigname in legacy_parts):
                with rt_maya.timed('cleanup.teardown_full'):
                    cleanup_rigname(rigname, fk=True, ik=True,
                                    utility_nodes=utility_nodes,
                                    keep=rt_control.wanted_controls(rigname, fk, ik))
            else:
                with rt_maya.timed('cleanup.teardown_light'):
                    cleanup_connections(rigname, fk, ik)
    finally:
        _DEFER_CONVERSION_SWEEP = False
    if _CONVERSION_SWEEP_PENDING:
        with rt_maya.timed('cleanup.conversions'):
            cleanup_dangling_unit_conversions()
            # The same idea for curveInfo nodes, which cmds.ikHandle leaves
            # on the temporary curve it makes for every spline build
            cleanup_dangling_curveinfo()

    # The dashboard last, so that on a full teardown the expressions
    # referencing its override conditions are already gone.
    with rt_maya.timed('cleanup.ctrlall'):
        rt_ctrlall.cleanup_ctrlall(fk, ik)

    # A driven key on a dial or control that the teardown deleted has
    # nothing left to drive. A referenced curve can't be deleted
    dead = [c for c in rt_maya.existing(other_curves)
            if not cmds.listConnections(c, s=False, d=True, scn=True)
            and not cmds.referenceQuery(c, isNodeReferenced=True)]
    if dead:
        cmds.delete(dead)
        cleanup_dangling_unit_conversions()

def remove_shared_nodes(parts):
    '''
    Delete the shared nodes an older build left on these parts, and return
    the parts that had any, which then need a full teardown.

    A rig file with shared nodes cannot be referenced twice (see
    rt_maya.create_node). The flag cannot be cleared, and both teardowns
    keep some nodes for reuse, so the nodes have to go. The build then
    makes unshared ones in their place.

    A node belongs to the part in its name (rt_naming.part_owner), which
    also leaves out Maya's own shared defaults.

    Arguments
        parts (list): Rig part names

    Return
        set: the parts that had shared nodes
    '''
    shared = rt_maya.shared_node_names()
    if not shared:
        return set()
    legacy = set()
    owner = _scene_part_owner(parts)
    for rigname in parts:
        nodes = [n for n in shared if owner(n) == rigname and cmds.objExists(n)]
        if nodes:
            logger.info(f'{rigname}: replacing {len(nodes)} shared nodes '
                        f'from an older build with a full rebuild')
            # Curve readers first: deleted in one batch with the rest, a
            # curveInfo is evaluated partway through, after its curve
            # connection has gone, and Maya reports it as an error
            readers = cmds.ls(nodes, type=['curveInfo', 'pointOnCurveInfo']) or []
            if readers:
                cmds.delete(readers)
            cmds.delete([n for n in nodes if cmds.objExists(n)])
            legacy.add(rigname)
    return legacy


def _scene_part_owner(parts):
    '''rt_naming.part_owner over these parts, RIGPARTS and what is built.'''
    return rt_naming.part_owner(set(parts) | set(rt_constants.RIGPARTS)
                                | set(rt_cache.built_parts()))


def removal_scope(parts=None):
    '''
    What a removal takes and what it leaves.

    Arguments
        parts (list): Rig parts to remove; None for what Remove Rig takes,
            the included parts and any built part not in RIGPARTS

    Return
        tuple: (parts to remove, built parts that stay). With none staying,
            the rig hierarchy goes too
    '''
    built = rt_cache.built_parts()
    if parts is None:
        parts = rt_cache.active_parts() + [
            p for p in built if p not in rt_constants.RIGPARTS]
    return list(parts), [p for p in built if p not in parts]


def _load_joints(parts):
    '''
    Fill the joint caches of the parts about to be removed. The session may
    never have built them, and without its joint list a part's skeleton
    collapses with the network that poses it.

    The manifest comes first, since it is what the build used; then the
    cache, if its joints are all there; then the scene.
    '''
    try:
        manifests = {rig.rigname: rig for rig in rt_meta.find_rigs('')
                     if rig.rigname in parts}
    except ValueError as err:
        # Written by a newer version: go by the cache and the scene
        logger.warning(str(err))
        manifests = {}
    find_start = None
    for rigname in parts:
        for cache in (rt_constants.JOINTS_BN, rt_constants.JOINTS_FK,
                      rt_constants.JOINTS_IK):
            if not all(cmds.objExists(j) for j in cache.get(rigname, [])):
                del cache[rigname]
        if rigname in manifests and manifests[rigname].bn_joints:
            rt_constants.JOINTS_BN[rigname] = manifests[rigname].bn_joints
        elif not rt_constants.JOINTS_BN.get(rigname):
            find_start = find_start or _bn_start_finder()
            start = find_start(rigname)
            chain = rt_joint.get_joint_chain(start) if start else None
            if chain:
                rt_constants.JOINTS_BN[rigname] = chain
        detect_joints_fk_ik(rigname)


def _drop_attribute(node, attr):
    '''Delete a dynamic attribute if the node has it, with its animation.'''
    if attr not in (cmds.listAttr(node, ud=True) or []):
        return
    rt_meta.clear_channel(f'{node}.{attr}')
    rt_maya.remove_attribute(node, attr)


def _structure_names():
    '''Names of the groups and controls every build shares between its parts.'''
    return {rt_naming.fstr('', t) for t in (
        rt_constants.GEOMETRY_GRP, rt_constants.CONTROL_GRP,
        rt_constants.SKELETON_GRP, rt_constants.RIG_SYSTEMS_GRP,
        rt_constants.CLUSTERS_GRP, rt_constants.ROOT_CTRL,
        rt_constants.COG_CTRL)} | {
            rt_naming.fstr('', rt_constants.SKELETON_GRP, t)
            for t in (rt_constants.TYPE_FK, rt_constants.TYPE_IK)}


def _part_prefixes(parts):
    '''What the name of a node the build made for one of the parts starts with.'''
    return tuple(f'{t}_{p}_' for p in parts for t in (
        rt_constants.TYPE_FK, rt_constants.TYPE_IK, rt_constants.TYPE_FX))


def _other_rigging(root_grp, parts, joint_ids=()):
    '''
    What uses the rig hierarchy besides the removed parts: nodes the build
    didn't make under its groups, root or cog, and constraints elsewhere
    that follow the root or cog. Called after the parts are torn down.

    The geometry and skeleton groups are not searched, since what they hold
    can move out (_rescue_from_root).

    Arguments
        root_grp (str): The rig root group
        parts (list): Rig parts removed
        joint_ids (list): UUIDs of their BN joints, which do not count

    Return
        list: node paths, empty when the hierarchy can go
    '''
    made = _structure_names()
    prefixes = _part_prefixes(parts)
    joints = set(cmds.ls(joint_ids, l=True)) if joint_ids else set()
    movable = {rt_naming.fstr('', t) for t in (rt_constants.GEOMETRY_GRP,
                                              rt_constants.SKELETON_GRP)}

    def children(node):
        return cmds.listRelatives(node, c=True, typ='transform', f=True) or []

    top = [c for c in children(root_grp)
           if c.split('|')[-1] in made - movable]
    found, todo = [], list(top)
    while todo:
        for child in children(todo.pop()):
            leaf = child.split('|')[-1]
            if leaf in made:
                todo.append(child)
            elif not (child in joints or leaf.startswith(prefixes)
                      or cmds.objectType(child, isAType='constraint')):
                found.append(child)

    inside = tuple(f'{c}|' for c in top)
    for template in (rt_constants.ROOT_CTRL, rt_constants.COG_CTRL):
        ctrl = unique_path(rt_naming.fstr('', template))
        followers = cmds.listConnections(
            ctrl, s=False, d=True, type='constraint') if ctrl else None
        if followers:
            found += [c for c in cmds.ls(followers, l=True)
                      if not c.startswith(inside) and c not in found]
    return found


def _strip_shared(parts):
    '''
    Take the build's own share off a hierarchy that stays for other rigging:
    the cog's tail attributes, and the groups left empty with the root's
    toggles for them.
    '''
    _remove_cog_attributes(parts)
    cog_ctrl = rt_naming.fstr('', rt_constants.COG_CTRL)
    if cmds.objExists(cog_ctrl):
        made = rt_ctrlall.all_dial_names() | {
            rt_constants.TAIL_IKFK_DIVIDER[0], rt_constants.ALL_DIVIDER[0],
            rt_constants.OVERRIDE_DIVIDER[0]}
        for attr in cmds.listAttr(cog_ctrl, ud=True) or []:
            if attr in made:
                _drop_attribute(cog_ctrl, attr)

    root_ctrl = rt_naming.fstr('', rt_constants.ROOT_CTRL)
    if not cmds.objExists(root_ctrl):
        return
    keep = {rt_naming.fstr('', t) for t in (rt_constants.GEOMETRY_GRP,
                                           rt_constants.SKELETON_GRP)}
    for attr, _, group, _, _ in rt_connect.rootctrl_attr_specs(True, True, root_ctrl):
        if not group or group in keep:
            continue
        path = unique_path(group)
        if path and not cmds.listRelatives(path, c=True):
            rt_maya.remove(path)
        if not cmds.objExists(group):
            _drop_attribute(root_ctrl, attr)


def _remove_cog_attributes(parts):
    '''Take the switches and Inherit flags of parts that left off the cog, keys too.'''
    cog_ctrl = rt_naming.fstr('', rt_constants.COG_CTRL)
    if not cmds.objExists(cog_ctrl):
        return
    for rigname in parts:
        for template in (rt_constants.IKFK_RESOLVED, rt_constants.OVERRIDE,
                         rt_constants.IKFK):
            _drop_attribute(cog_ctrl, rt_naming.fstr(rigname, template))


def remove_rig(parts=None):
    '''
    Strip the rig back to the skeleton and the geometry, to hand a scene on
    or start over. Animation on the controls goes with the controls. This
    doesn't restore the scene from before the build.

    Kept: the BN joints, at their rest pose, as plain joints, and all
    geometry, still bound to them. Removed: controls, curves, clusters,
    ikHandles, FX and utility networks, the FK and IK copies of the chains,
    and the whole rig group hierarchy, root and cog included. When other
    rigging lives in that hierarchy or follows its root or cog
    (_other_rigging), the hierarchy stays where it is and only the build's
    share of it goes.

    With no parts given it takes the included rig parts and any built part
    not in RIGPARTS. An excluded part is left alone. Parts given by name
    are also taken out of RIGPARTS, RIGPARTS_EXCLUDE and the cog.

    While any other part is still built, this is a partial removal and the
    rig hierarchy stays, since that part's controls and joints are in it.

    The order matters:

    1. Load the joint lists (_load_joints), then read every BN joint's
       world matrix, while the build's drivers are still connected. The build
       zeroes BN local TRS and drives the pose through offsetParentMatrix
       (rig_tail_matrix), so deleting that network without reading the pose
       first collapses the skeleton onto its parents.
    2. The full teardown of each part (cleanup_rigname), then delete the
       FK and IK copies of the chains, which the teardown unwraps but
       doesn't remove.
    3. Turn each BN joint back into a plain joint at its read matrix:
       incoming drivers removed, offsetParentMatrix at identity, the
       orientation moved into jointOrient. Only incoming connections are
       cut, so the outgoing worldMatrix -> skinCluster bind stays.
    4. Move the skeleton, the geometry and anything else the build didn't
       make out of the rig hierarchy before deleting the root group. If a
       node can't be moved out, the root group is kept.
    5. Sweep what the teardown of each part misses: set-driven-key
       curves that drive nothing, and any utility or anim node with a rig
       part's name.
    6. Drop the FK, IK and FX caches and the last-build record, so a later
       build finds the chains again from the skeleton.

    Every scene node is used by its full DAG path. Two nodes with the same
    short name under different parents would otherwise raise 'More than one
    object matches name' and stop the removal.

    Arguments
        parts (list): Rig parts to remove and take out of RIGPARTS; None
            for the removal removal_scope gives

    Return
        bool: True if a rig was found and removed
    '''
    logger.debug('-----------------------------------------------------')
    logger.info('Remove Rig')

    rt_connect.clear_control_cache()
    root_grp = unique_path(find_existing_root_grp()
                           or rt_naming.fstr('', rt_constants.ROOT_GRP))
    named = parts is not None
    parts, kept = removal_scope(parts)
    leaving = [p for p in parts if named or p not in rt_constants.RIGPARTS]
    if kept:
        logger.info(f'Removing {len(parts)} part(s); leaving '
                    f'{len(kept)} built: {", ".join(kept)}')
    if not parts:
        logger.warning('Every rig part is excluded; nothing to remove')
        return False

    # 1. Read the skeleton while the rig still drives it (see
    # capture_bn_poses: rest where it is stored, live otherwise), keyed by
    # full path so step 3 can't find a different node
    _load_joints(parts)
    poses = capture_bn_poses(parts)
    bn_paths = {rigname: [p for p in
                          (unique_path(j)
                           for j in rt_constants.JOINTS_BN.get(rigname, []))
                          if p]
                for rigname in parts}
    # By UUID: step 4 moves the joints, which changes their paths
    joint_ids = cmds.ls(list(poses), uuid=True) if poses else []
    logger.debug(f'Captured {len(poses)} BN joint poses')

    # 2. Tear down each part, then the duplicated chains. One conversion
    # sweep for the whole teardown instead of one per part (see cleanup_rig)
    global _DEFER_CONVERSION_SWEEP
    _DEFER_CONVERSION_SWEEP = True
    try:
        for rigname in parts:
            # cleanup_rigname ends with cleanup_anim_effects, so the FX
            # network is already gone by the time it returns
            cleanup_rigname(rigname, fk=True, ik=True)
        for rigname in parts:
            for typ in (rt_constants.TYPE_FK, rt_constants.TYPE_IK):
                chain_root = rt_naming.fstr(rigname, rt_constants.JOINT, typ, 0)
                if cmds.objExists(chain_root):
                    rt_maya.remove(chain_root)
                jnt_grp = rt_naming.fstr(rigname, rt_constants.GROUP, typ)
                if cmds.objExists(jnt_grp):
                    rt_maya.remove(jnt_grp)
    finally:
        _DEFER_CONVERSION_SWEEP = False

    # 3. Restore the skeleton as plain joints, root to tip
    restore_bn_skeleton(parts, poses=poses, bn_paths=bn_paths)
    # Leave the skeleton keyable and visible, as Setup does. Outside the
    # part loop, since it walks the whole BN cache on every call. Only for
    # the parts being removed: a kept part's rig still drives its joints,
    # which must stay non-keyable.
    rt_maya.finalize_joint_channels(
        True, visibility=1,
        joint_dicts=[{p: rt_constants.JOINTS_BN[p] for p in parts
                      if p in rt_constants.JOINTS_BN}])

    # 4. Move the skeleton and geometry out, then delete the hierarchy, but
    # only when nothing built is left. A kept part's controls and joints are in
    # this hierarchy.
    removed = False
    if kept:
        logger.debug(f"Kept '{root_grp}': other parts are still built")
        _remove_cog_attributes(leaving)
        removed = True
    elif root_grp and cmds.objExists(root_grp):
        others = _other_rigging(root_grp, parts, joint_ids)
        if others:
            names = [n.split('|')[-1] for n in others]
            logger.info(f"Kept '{root_grp}' for the other rigging in it: "
                        f"{', '.join(names[:5])}"
                        + (f' and {len(names) - 5} more' if names[5:] else ''))
            _strip_shared(parts)
            stuck = []
        else:
            rescued, stuck = _rescue_from_root(root_grp, parts, joint_ids)
            logger.debug(f"Moved {rescued} node(s) out of '{root_grp}'")
        if stuck:
            abort_build(logger,
                        f"Remove Rig stopped: {len(stuck)} node(s) could not "
                        f"be moved out of '{root_grp}', and deleting the "
                        f"group would delete them too: "
                        f"{', '.join(stuck[:5])}. Reparent them by hand, "
                        f"then run Remove Rig again.")
        if not others:
            rt_maya.remove(root_grp)
        removed = True
    else:
        logger.warning('No rig root group found; nothing to remove')

    # 5. Sweep the DG nodes left over
    swept = _sweep_rig_leftovers(parts)
    cleanup_dangling_unit_conversions()
    swept += cleanup_dangling_curveinfo()
    if swept:
        logger.debug(f'Swept {swept} leftover rig node(s)')

    # 6. Forget the build, for the parts that went. LAST_BUILD keeps its
    # keys, since rig_tail_cache indexes them directly and an empty dict
    # would raise a KeyError on the next build.
    for rigname in parts:
        for jdict in (rt_constants.JOINTS_FK, rt_constants.JOINTS_IK, rt_constants.JOINTS_FX):
            jdict.pop(rigname, None)
        (rt_constants.LAST_BUILD.get('joints_pos') or {}).pop(rigname, None)
    for rigname in leaving:
        rt_constants.JOINTS_BN.pop(rigname, None)
    rt_constants.RIGPARTS = [p for p in rt_constants.RIGPARTS
                             if p not in leaving]
    rt_constants.RIGPARTS_EXCLUDE = [
        p for p in rt_constants.RIGPARTS_EXCLUDE or [] if p not in leaving]
    if kept:
        # A partial removal: the kept parts are still built, so their
        # build record has to stay, or the next build would treat them as
        # new and rebuild what it was told to leave alone
        rt_constants.LAST_BUILD['rigparts'] = [
            p for p in rt_constants.LAST_BUILD.get('rigparts') or []
            if p not in parts]
    else:
        rt_constants.LAST_BUILD.update({
            'rigparts': [],
            'root': '',
            'joints_pos': {},
            'num_ctrl_fk': None,
            'num_ctrl_ik': None,
            'indiv_fk': None,
            'build_mode': None,
        })

    standing = len(cmds.ls(joint_ids) or []) if joint_ids else 0
    if standing < len(joint_ids):
        logger.warning(f'Remove Rig: {len(joint_ids) - standing} of '
                       f'{len(joint_ids)} skeleton joints were deleted')
    logger.info(f'Remove Rig complete ({standing} skeleton joints kept)')
    return removed


def _rigid(matrix):
    '''
    The rigid part of a 4x4 row-major world matrix.

    A BN joint's world matrix isn't rigid. Volume preservation drives .sy
    and .sz (rig_tail_stretch), so a chain at rest still reads a scale a
    little above 1, and multiplying the offsetParentMatrix chain leaves
    shear in the low digits. A joint has no shear attribute, so writing such a
    matrix straight back would put scale into the skeleton, and give Maya a
    transform it can't store on a joint.

    Gram-Schmidt from X, the axis the chain aims down: X keeps its
    direction exactly, Z is made perpendicular to X and the incoming Y, and
    Y is built from those. Translation is copied as it is, so world
    positions come back exact; only the scale and the skew go.

    Arguments
        matrix (list): 16 floats, row-major

    Return
        list: 16 floats, orthonormal basis and the original translation
    '''
    x = om.MVector(matrix[0], matrix[1], matrix[2])
    y = om.MVector(matrix[4], matrix[5], matrix[6])
    z = x ^ y
    # A degenerate basis has no rigid version to find; keep the caller's
    # matrix rather than writing an invalid frame
    if x.length() < 1e-9 or z.length() < 1e-9:
        return list(matrix)
    x.normalize()
    z.normalize()
    y = z ^ x
    return [x.x, x.y, x.z, 0.0,
            y.x, y.y, y.z, 0.0,
            z.x, z.y, z.z, 0.0,
            matrix[12], matrix[13], matrix[14], 1.0]


def capture_bn_poses(parts, rest=True):
    '''
    The world matrix of each BN joint, for restoring the skeleton later.

    The rest pose, not the live one, wherever a rest pose is stored
    (rig_tail_restpose), moved along with the rig since it was stored. With
    the live matrices, Remove Rig on a posed rig would freeze the skeleton
    in that pose. The live matrix is used for a
    joint with nothing stored: a chain that has never been built, or one
    that Joint Chain Builder re-spaced.

    Every matrix is made rigid on the way out (see _rigid).

    Arguments
        parts (list): Rig parts to read
        rest (bool): False to read the live pose and ignore any stored rest

    Return
        dict: {joint full path: 16-float world matrix}
    '''
    try:
        import rig_tail_restpose as rt_rest
    except Exception as err:
        logger.warning(f'Could not load the rest pose module, capturing live: {err}')
        rt_rest = None

    poses = {}
    stored = 0
    for rigname in parts:
        paths = [unique_path(j) for j in rt_constants.JOINTS_BN.get(rigname, [])]
        matrices = [None] * len(paths)
        if rest and rt_rest:
            try:
                matrices = rt_rest.rest_matrices(rigname, paths)
            except RuntimeError as err:
                logger.warning(f"{rigname}: Could not read the rest pose: {err}")
        for path, matrix in zip(paths, matrices):
            if not path:
                continue
            if matrix is not None:
                stored += 1
            else:
                matrix = cmds.xform(path, q=True, ws=True, matrix=True)
            poses[path] = _rigid(matrix)
    logger.debug(f'Captured {len(poses)} BN poses ({stored} from the stored rest)')
    return poses


def restore_bn_skeleton(parts, poses=None, bn_paths=None):
    '''
    Turn the BN chains back into plain joints at their captured pose.

    The build drives BN joints through offsetParentMatrix with their own
    channels at zero, so a built skeleton has its shape only in the node
    network. Changing that network collapses the chain onto its parent.

    This puts the pose in jointOrient, with offsetParentMatrix at identity
    and no incoming connections, as a first build finds it.

    Only incoming connections are cut, so the outgoing worldMatrix ->
    skinCluster bind stays and the mesh keeps deforming.

    Arguments
        parts (list): Rig parts to restore
        poses (dict): Matrices from capture_bn_poses, read here when not
            given. Callers that tear the rig down first must read them
            before that and pass them in
        bn_paths (dict): rigname -> joint paths, when the caller already
            has them

    Return
        int: joints restored
    '''
    if poses is None:
        poses = capture_bn_poses(parts)
    if bn_paths is None:
        bn_paths = {rigname: [p for p in
                              (unique_path(j)
                               for j in rt_constants.JOINTS_BN.get(rigname, []))
                              if p]
                    for rigname in parts}

    restored = 0
    for rigname in parts:
        # Root to tip: each joint is written in world space, so a parent has
        # to be at its own restored pose before its child is placed
        for jnt in bn_paths.get(rigname, []):
            if not cmds.objExists(jnt) or jnt not in poses:
                continue
            rt_maya.disconnect_all(jnt, source=True, destination=False)
            rt_maya.reset_opm(jnt)
            cmds.setAttr(f'{jnt}.rotate', 0, 0, 0)
            cmds.setAttr(f'{jnt}.jointOrient', 0, 0, 0)
            cmds.setAttr(f'{jnt}.scale', 1, 1, 1)
            cmds.xform(jnt, ws=True, matrix=poses[jnt])
            # The matrix is rigid, so this leaves scale at 1 and shear at 0,
            # rather than putting back the squash scale in the live matrix
            rot = cmds.getAttr(f'{jnt}.rotate')[0]
            cmds.setAttr(f'{jnt}.jointOrient', rot[0], rot[1], rot[2])
            cmds.setAttr(f'{jnt}.rotate', 0, 0, 0)
            restored += 1
    logger.debug(f'Restored {restored} BN joints as plain joints')
    return restored


def unique_path(node):
    '''
    Resolve a node name to its one full DAG path.

    Alias of rt_maya.unique_path, for the teardown code that calls it here.

    Arguments
        node (str): Node name or DAG path; None and '' are accepted

    Return
        str or None: the full path, or None when the name is missing or
            matches more than one node, which are both logged
    '''
    return rt_maya.unique_path(node)


def _rescue_from_root(root_grp, parts, joint_ids=()):
    '''
    Move the skeleton and geometry out of the rig hierarchy to the scene
    root, so deleting the rig root group can't take them with it.

    Everything directly under the geometry and skeleton groups is moved,
    not only the cached BN chains. On a rig from an older build they can
    also hold meshes and joints of the rest of the character. Then comes
    everything else directly under the root that the build didn't make, and
    last any kept chain that is elsewhere in the hierarchy.

    Children are used by full path (see unique_path). A node that can't be
    moved is returned to the caller, which keeps the root group.

    Arguments
        root_grp (str): The rig root group about to be deleted
        parts (list): Rig parts removed
        joint_ids (list): UUIDs of the BN joints that must stay

    Return
        tuple: (nodes moved out, list of nodes that couldn't be moved)
    '''
    moved = 0
    stuck = []

    def children(grp):
        return cmds.listRelatives(grp, c=True, typ='transform', f=True) or []

    def move_out(nodes):
        nonlocal moved
        for node in nodes:
            try:
                cmds.parent(node, world=True)
                moved += 1
            except Exception as e:
                # Every exception type: Maya reports an ambiguous name as
                # ValueError from some commands and RuntimeError from others
                logger.warning(f"Could not move '{node}' out of "
                               f"'{root_grp}': {e}")
                stuck.append(node)

    for template in (rt_constants.GEOMETRY_GRP, rt_constants.SKELETON_GRP):
        grp = unique_path(rt_naming.fstr('', template))
        if grp:
            move_out(children(grp))

    made = _structure_names()
    prefixes = _part_prefixes(parts)
    move_out([c for c in children(root_grp)
              if c.split('|')[-1] not in made
              and not c.split('|')[-1].startswith(prefixes)])

    def inside():
        return [j for j in (cmds.ls(joint_ids, l=True) if joint_ids else [])
                if j.startswith(f'{root_grp}|')]

    # Top joints only: the rest of a chain comes out with its first
    kept = inside()
    move_out([j for j in kept if j.rpartition('|')[0] not in kept])
    return moved, stuck + [j for j in inside() if j not in stuck]


# Node types the leftover sweep is allowed to delete. Utility, matrix and
# animation nodes only: no joint, transform, mesh, nurbsCurve, skinCluster
# or dagPose type appears here, so a sweep can never take the skeleton, the
# geometry or the skin the removal is meant to keep.
_SWEEP_TYPES = [
    'condition', 'multiplyDivide', 'plusMinusAverage', 'multDoubleLinear',
    'addDoubleLinear', 'pointMatrixMult', 'blendTwoAttr', 'blendColors',
    'clamp', 'setRange', 'choice', 'curveInfo', 'pointOnCurveInfo',
    'remapValue', 'reverse', 'expression', 'composeMatrix', 'blendMatrix',
    'decomposeMatrix', 'multMatrix', 'inverseMatrix', 'addMatrix',
    'wtAddMatrix', 'pickMatrix', 'aimMatrix', 'quatToEuler', 'eulerToQuat',
    'angleBetween', 'distanceBetween', 'cluster', 'ikHandle', 'ikEffector',
    'animCurveUU', 'animCurveUL', 'animCurveUA', 'animCurveTT',
]


def _ls_types(types):
    '''
    cmds.ls(type=...) that allows a node type this Maya doesn't know.

    The matrix nodes come from the matrixNodes plugin, and cmds.ls raises on
    the whole query if one type in the list is unknown. On failure this
    queries type by type and skips the ones Maya rejects.

    Renamed types are resolved first (see resolve_node_types), or a newer
    Maya would find none of those nodes.

    Arguments
        types (list): Node type names

    Return
        list: matching nodes
    '''
    types = resolve_node_types(types)
    try:
        return cmds.ls(type=types) or []
    except RuntimeError:
        found = []
        for typ in types:
            try:
                found.extend(cmds.ls(type=typ) or [])
            except RuntimeError:
                logger.trace(f"Unknown node type '{typ}', skipped")
        return found


def _sweep_rig_leftovers(parts, delete=True):
    '''
    Delete the DG nodes a per-part teardown leaves behind.

    cleanup_rigname deletes by name pattern, and every pattern starts with a
    type prefix ('FK_tail_*'). Some rig nodes have no prefix: the
    dashboard's '{rigname}_stretch_override_condition', the FX expressions
    and the set-driven-key animCurves.

    A node is swept when it belongs to one of the parts by name
    (rt_naming.part_owner) and its type is in _SWEEP_TYPES. The type is the
    safety net: the skeleton, the meshes and their skinClusters share those
    names, and none of their types can be swept.

    Arguments
        parts (list): Rig part names being removed
        delete (bool): False to only report (used by rig_leftovers)

    Return
        int or list: nodes deleted, or the node list when delete is False
    '''
    if not parts:
        return 0 if delete else []
    owner = _scene_part_owner(parts)
    found = [n for n in _ls_types(_SWEEP_TYPES) if owner(n) in parts]
    if not delete:
        return found
    # Expressions first, then everything else, in two batched passes (see
    # cleanup_anim_effects)
    expressions = [n for n in found if cmds.nodeType(n) == 'expression']
    count = rt_maya.remove_nodes(expressions)
    count += rt_maya.remove_nodes([n for n in found
                                  if n not in set(expressions)])
    return count


def rig_leftovers(parts=None):
    '''
    Rig nodes still in the scene, for checking a removal was complete.

    It lists what Remove Rig should have deleted: the rig root group unless
    other rigging keeps it, anything whose name starts with a rig type
    prefix, and any utility or anim node the sweep would take that has a
    part's name. It changes nothing.

    Arguments
        parts (list): Rig parts to check, defaulting to RIGPARTS

    Return
        dict: {'root': [...], 'prefixed': [...], 'utility': [...],
               'manifest': [...]}
    '''
    parts = list(parts if parts is not None else rt_constants.RIGPARTS)
    root_grp = rt_naming.fstr('', rt_constants.ROOT_GRP)
    prefixes = (rt_constants.TYPE_FK, rt_constants.TYPE_IK, rt_constants.TYPE_FX)
    prefixed = []
    for typ in prefixes:
        for part in parts:
            prefixed.extend(cmds.ls(f'{typ}_{part}_*', long=True) or [])
    return {
        'root': [r for r in cmds.ls(root_grp, long=True) or []
                 if not _other_rigging(r, parts)],
        'prefixed': sorted(dict.fromkeys(prefixed)),
        'utility': _sweep_rig_leftovers(parts, delete=False),
        'manifest': [r.node for r in rt_meta.find_rigs('')
                     if r.rigname in parts],
    }


def restore_fk_joint_chain(rigname):
    '''
    Unwrap the FK SDK hierarchy, leaving a plain FK joint chain.

    create_sdk_groups needs each FK joint to come in as a plain joint whose
    parent is the previous joint. An earlier build leaves every joint inside
    its own SDK stack, and wrapping one of those again would parent the new
    stack under its own descendant, which Maya rejects as a cycle.

    So it lifts the joints out to the world, deletes the SDK groups, and
    parents the joints into a chain again. The groups go by name pattern
    rather than by counting layers, which also clears a stack built under a
    different NUM_CTRL_FK.

    Arguments
        rigname (str): Name of rig component
    '''
    if rigname not in rt_constants.JOINTS_FK:
        return
    logger.trace(f'{rigname}: Restoring flat FK joint chain')
    joints = rt_constants.JOINTS_FK[rigname]
    fkjnt_grp = rt_naming.fstr(rigname, rt_constants.GROUP, rt_constants.TYPE_FK)

    # One cmds.parent for the whole chain. A reparent is among the most
    # expensive commands there is, being a DAG restructure plus undo state.
    # The root joint's rotate is driven by the root turn
    # (rt_fk.connect_root_turn). Freed and zeroed first, so the lift below
    # can keep the joint where it is; the build connects it again.
    if joints and cmds.objExists(joints[0]):
        for src in cmds.listConnections(f'{joints[0]}.rotate', s=True, d=False,
                                        p=True) or []:
            cmds.disconnectAttr(src, f'{joints[0]}.rotate')
        cmds.setAttr(f'{joints[0]}.rotate', 0, 0, 0)

    loose = []
    for jnt in joints:
        if cmds.objExists(jnt):
            jnt_parent = cmds.listRelatives(jnt, p=True, typ='transform') or []
            if jnt_parent and jnt_parent[0] != fkjnt_grp:
                loose.append(jnt)
    if loose:
        cmds.parent(*loose, world=True)

    # SDK_GRP and SDK_JNT both end with the SDK label, so one pattern finds
    # the whole stack. Disconnected first, then deleted in one call: there
    # are NUM_CTRL_FK + 1 of these per joint.
    sdk_pattern = f'{rt_constants.TYPE_FK}_{rigname}_*_{rt_constants.SDK}'
    sdk_groups = cmds.ls(sdk_pattern, type='transform') or []
    rt_maya.disconnect_nodes(sdk_groups)
    sdk_groups = [g for g in sdk_groups if cmds.objExists(g)]
    if sdk_groups:
        cmds.delete(sdk_groups)

    # Re-parent FK joints in proper hierarchy
    for i in range(len(joints)-1, 0, -1):  # Reverse order
        if cmds.objExists(joints[i]) and cmds.objExists(joints[i-1]):
            rt_maya.parent_to(joints[i], joints[i-1])


def fk_sdk_structure_is_current(rigname):
    '''
    Whether the scene's FK SDK hierarchy matches what this build makes:
    every FK joint parented directly under its own SDK_JNT group. False
    when the joints are unwrapped, with no earlier build, or wrapped in an
    old layout, such as one with a different set of SDK layers from an
    older version. The joint and control caches can't detect that on their
    own.

    Arguments
        rigname (str): Name of rig component

    Return
        bool: True if the existing SDK structure can be safely reused as-is
    '''
    if rigname not in rt_constants.JOINTS_FK:
        return True
    for jnt in rt_constants.JOINTS_FK[rigname]:
        if not cmds.objExists(jnt):
            return False
        NN = rt_naming.get_index_from_name(jnt)
        sdk_jnt = rt_naming.fstr(rigname, rt_constants.SDK_JNT, rt_constants.TYPE_FK, NN)
        jnt_parent = cmds.listRelatives(jnt, p=True, typ='transform') or []
        if not jnt_parent or jnt_parent[0] != sdk_jnt:
            return False
    return True


def free_children(rigname, keep=()):
    '''
    Move out what someone parented under the controls of a rig part that are
    about to be deleted, so that it isn't deleted with them.

    Each object goes to the top level of the scene and keeps its world
    position. One whose channels are keyed, driven or locked goes into a new
    group there, which has the position of its old parent. At the top level
    alone, its channels would put it somewhere else.

    Call it before the pose of the controls changes. The build does
    (rig_tail_keep.set_aside), and cleanup_rigname calls it again for a
    caller that didn't.

    Arguments
        rigname (str): Name of rig component
        keep (iterable): Controls that stay, with everything under them

    Return
        list: the objects that were moved
    '''
    built = rt_control.built_controls(rigname)
    fkroot_grp = rt_naming.fstr(rigname, rt_constants.CTRLROOT_GRP, rt_constants.TYPE_FK)
    going = [n for ctrl, (group, _) in built.items() if ctrl not in keep
             for n in (ctrl, group)]
    # The group of the FK controls stays while there are any
    if not any(kind in ('varfk', 'fk') for ctrl, (_, kind) in built.items()
               if ctrl in keep):
        going.append(fkroot_grp)
    made = {fkroot_grp} | set(built) | {group for group, _ in built.values()}

    moved = []
    for node in rt_maya.existing(going):
        for child in cmds.listRelatives(node, c=True, typ='transform', f=True) or []:
            leaf = rt_maya.leaf(child)
            if leaf in made or cmds.objectType(child, isAType='constraint'):
                continue
            uuid = cmds.ls(child, uuid=True)
            plugs = [f'{child}.{attr}{axis}' for attr in ('translate', 'rotate', 'scale')
                     for axis in ('', 'X', 'Y', 'Z')]
            if (cmds.listConnections(plugs, s=True, d=False)
                    or any(cmds.getAttr(plug, lock=True) for plug in plugs)):
                holder = cmds.createNode('transform', n=f'{leaf}_from_{node}', ss=True)
                cmds.xform(holder, ws=True,
                           matrix=cmds.xform(node, q=True, ws=True, matrix=True))
                cmds.parent(child, holder, r=True)
            else:
                cmds.parent(child, world=True)
            moved += cmds.ls(uuid, long=True)
            logger.warning(f"{rigname}: '{node}' is deleted, so '{leaf}' was "
                           f"moved out of it to '{moved[-1]}'")
    return moved


def _strip_control(ctrl, group, switches):
    '''
    Take off a control what its last build measured: the space switch and
    the stored length of the stretch. The build measures both again, as it
    does on a new control.

    Arguments
        ctrl (str): Control
        group (str): Its group, which may be missing
        switches (bool): Whether the build gives this control a space
            switch again. If not, its Space attribute goes too
    '''
    nodes = cmds.ls(f'{ctrl}_space_*', type=['choice', 'multMatrix'])
    rt_maya.remove_nodes(nodes)
    if nodes and not switches:
        _drop_attribute(ctrl, rt_space.SPACE_ATTR)
    if cmds.objExists(group) and cmds.attributeQuery(
            rt_stretch.REST_SEGMENT_ATTR, n=group, ex=True):
        cmds.deleteAttr(f'{group}.{rt_stretch.REST_SEGMENT_ATTR}')


def cleanup_rigname(rigname, fk, ik, utility_nodes=None, keep=()):
    '''
    The full teardown for one rig part: delete everything the build makes,
    leaving the skeleton and the bound geometry. Also usable on its own, and
    used by remove_rig.

    A build passes the controls it is about to make again in keep. Those
    stay, with their groups, because a control has more on it than the
    build knows: attributes, connections to other rigging, child objects,
    its place in sets and display layers. The build puts them back at rest
    (rig_tail_control.create_control).

    Numbered below in the order it runs, and the order matters in one place:
    constraints and skinClusters come off before the nodes they are on are
    deleted, so the delete spreads to nothing else.

    What stays: BN joints keep their outgoing worldMatrix -> skinCluster,
    which is the geometry bind, and lose only their incoming drivers. FK,
    IK and FX joints have no skin, so both directions go. The joints stay,
    and the FK and IK copies are unwrapped back to plain chains.

    The work is done per chain and per subtree rather than per node, since
    listRelatives and listConnections both take a whole list in one
    command.

    Arguments
        rigname (str): Name of rig component
        fk (bool): Clean up FK components
        ik (bool): Clean up IK components
        utility_nodes (list): Every utility node in the scene, when the
            caller has already listed them (cleanup_rig does, once for the
            whole teardown). Listed here when not given
        keep (iterable): Controls to leave in the scene
    '''
    logger.debug(f"{rigname}: Cleanup rig part")
    types = ['', rt_constants.TYPE_BN, rt_constants.TYPE_IK, rt_constants.TYPE_FK, rt_constants.TYPE_FX]
    basectrl_grp = rt_naming.fstr(rigname, rt_constants.BASECTRL_GRP)
    basectrl = rt_naming.fstr(rigname, rt_constants.BASECTRL)
    fkroot_grp = rt_naming.fstr(rigname, rt_constants.CTRLROOT_GRP, rt_constants.TYPE_FK)
    free_children(rigname, keep)

    # 1. Disconnect the skeleton and drop its constraints, a chain at a time
    logger.trace(f"{rigname}: Cleaning up skeleton constraints")
    for joints in [rt_constants.JOINTS_BN, rt_constants.JOINTS_FK, rt_constants.JOINTS_IK, rt_constants.JOINTS_FX]:
        if rigname in joints:
            chain = [j for j in joints[rigname] if cmds.objExists(j)]
            if not chain:
                continue
            constraints = cmds.listRelatives(chain, type='constraint') or []
            if constraints:
                cmds.delete(constraints)
            # BN's outgoing side is the geometry bind; see the docstring
            keep_skin = joints is rt_constants.JOINTS_BN
            rt_maya.disconnect_nodes(chain, source=True,
                                    destination=not keep_skin)

    # 2. Control constraints. A constraint is a child of what it constrains,
    # so the children of the controls and their groups are all of them. One
    # further down is on an object that someone parented there, and stays.
    built = rt_control.built_controls(rigname)
    layout = rt_maya.existing([fkroot_grp] + [
        n for ctrl, (group, _) in built.items() for n in (group, ctrl)])
    constraints = cmds.listRelatives(layout, type='constraint', f=True) if layout else None
    if constraints:
        cmds.delete(constraints)

    # 3. Delete skinClusters from curves
    logger.trace(f"{rigname}: Cleaning up skinClusters")
    if fk:
        curve_fk = rt_naming.fstr(rigname, rt_constants.CURVE, rt_constants.TYPE_FK)
        rt_maya.unbind_skincluster(curve_fk, delete_history=True)
    if ik:
        curve_ik = rt_naming.fstr(rigname, rt_constants.CURVE, rt_constants.TYPE_IK)
        curve_ik_spline = rt_naming.fstr(rigname, rt_constants.CURVE, rt_constants.TYPE_IK, TAG='_spline')
        rt_maya.unbind_skincluster(curve_ik, delete_history=True)
        rt_maya.unbind_skincluster(curve_ik_spline, delete_history=True)

    # 4. Delete the controls and groups that don't stay. A group that stays
    # comes out from under one that goes first.
    logger.trace(f"{rigname} Cleaning up controls and groups")
    if basectrl in keep and basectrl in built:
        staying = {n for ctrl, (group, _) in built.items() if ctrl in keep
                   for n in (ctrl, group)}
        if any(kind in ('varfk', 'fk') for ctrl, (_, kind) in built.items()
               if ctrl in keep):
            staying.add(fkroot_grp)
        going = [n for n in layout if n not in staying]
        switching = [c for c, _ in rt_space._space_specs(rigname, 'ik' in {
            kind for _, kind in keep.values()})]
        for ctrl, (group, _) in built.items():
            _strip_control(ctrl, group, ctrl in switching)
            if ctrl not in keep:
                continue
            parent = (cmds.listRelatives(group, p=True) or [None])[0] \
                if cmds.objExists(group) else None
            if parent in going:
                cmds.parent(group, basectrl)
        rt_maya.remove_nodes(going)
    else:
        rt_maya.remove(basectrl_grp)
        rt_maya.remove(basectrl)
        if fk:
            rt_maya.remove(fkroot_grp)

    # The FK joints come out of their SDK stack here, not deleted with it
    if fk and rigname in rt_constants.JOINTS_FK:
        restore_fk_joint_chain(rigname)

    # 5. The utility networks: conditions, math nodes, the FK falloff and
    # curve-info nodes.
    #
    # Found by type and narrowed by name in Python, because every name
    # pattern given to cmds.ls walks the whole scene. cleanup_rig hands the
    # same scan to every part.
    #
    # The name test is '{typ}_{rigname}_*{nodetype}'. The underscore after
    # rigname keeps a 'tail' teardown out of 'tail2'.
    logger.trace(f"{rigname}: Cleaning up utility nodes")
    if utility_nodes is None:
        utility_nodes = cmds.ls(type=resolve_node_types(UTILITY_NODE_TYPES)) or []
    prefixes = tuple(f'{typ}_{rigname}_' for typ in types if typ)
    suffixes = tuple(UTILITY_NODE_TYPES)
    found = [n for n in utility_nodes
             if n.split('|')[-1].startswith(prefixes)
             and n.endswith(suffixes)]
    rt_maya.remove_nodes(found)

    # 7. Delete curves, clusters, ikHandles
    logger.trace(f"{rigname}: Cleaning up curves and clusters")
    if fk:
        curve_fk = rt_naming.fstr(rigname, rt_constants.CURVE, rt_constants.TYPE_FK)
        spline_grp_fk = rt_naming.fstr(rigname, rt_constants.SPLINE_GRP, rt_constants.TYPE_FK)
        cluster_grp_fk = rt_naming.fstr(rigname, rt_constants.CLUSTER_GRP, rt_constants.TYPE_FK)
        rt_maya.remove(curve_fk)
        rt_maya.remove(spline_grp_fk)
        rt_maya.remove(cluster_grp_fk)

    if ik:
        curve_ik = rt_naming.fstr(rigname, rt_constants.CURVE, rt_constants.TYPE_IK)
        curve_ik_spline = rt_naming.fstr(rigname, rt_constants.CURVE, rt_constants.TYPE_IK, TAG='_spline')
        spline_grp_ik = rt_naming.fstr(rigname, rt_constants.SPLINE_GRP, rt_constants.TYPE_IK)
        cluster_grp_ik = rt_naming.fstr(rigname, rt_constants.CLUSTER_GRP, rt_constants.TYPE_IK)
        spline_handle = rt_naming.fstr(rigname, rt_constants.SPLINE_HANDLE, rt_constants.TYPE_IK)
        spline_effector = rt_naming.fstr(rigname, rt_constants.SPLINE_EFFECTOR, rt_constants.TYPE_IK)
        rt_maya.remove(spline_handle)
        rt_maya.remove(spline_effector)
        rt_maya.remove(curve_ik)
        rt_maya.remove(curve_ik_spline)
        rt_maya.remove(spline_grp_ik)
        rt_maya.remove(cluster_grp_ik)

    # Clean up animation effects
    cleanup_anim_effects(rigname, fk, ik)

    # The manifest describes nodes this teardown has deleted
    rt_meta.remove_manifest(rigname)

    # Delete scale group
    scale_grp = rt_naming.fstr(rigname, rt_constants.SCALE_GRP)
    rt_maya.remove(scale_grp)

    # Clean up old visibility conditions
    basectrl_name = basectrl.rsplit(rt_constants.CTRL, 1)[0]
    rt_maya.remove(f'{basectrl_name}{rt_constants.VIS}{rt_constants.COND}')

    # Clean up old items. Only exact names go to cmds.ls, since a wildcard
    # makes it walk the scene. The one wildcard pattern is matched against
    # the typed scan, which has the switch conditions in it.
    patterns = list()
    for typ in types:
        patterns.extend([
            f'{typ}_{rigname}_revik_{rt_constants.NUM_CTRL_IK:02d}{rt_constants.CTRL}{rt_constants.GRP}',
            f'{typ}_{rigname}_measure_scale{rt_constants.GRP}'
        ])
    switch_cond = tuple(f'{typ}_{rigname}_switch_' for typ in types if typ)
    switch_end = f'{rt_constants.VIS}{rt_constants.COND}'
    patterns.extend(n for n in utility_nodes
                    if n.split('|')[-1].startswith(switch_cond)
                    and n.endswith(switch_end))
    # Guard the unpack: cmds.ls() with no pattern returns the whole scene,
    # and this one goes straight into cmds.delete
    nodes = cmds.ls(*patterns) if patterns else []
    if nodes:
        cmds.delete(nodes)

def cleanup_connections(rigname, fk, ik):
    '''
    The light teardown: keep the rig's nodes and cut their drivers, where
    cleanup_rigname deletes them and the build makes them again. Chosen
    when the caches report that neither the skeleton nor the node layout
    changed.

    The SDK hierarchy, the control shapes and the whole FX network stay,
    because the build reuses them. The FK utility networks are deleted.
    set_curveinfo_fk and falloff_rotation write them again in any case, and
    the delete also removes the ones the current settings don't need.

    The SDK hierarchy can only be reused if it has the layout that this
    version builds (fk_sdk_structure_is_current). An older layout is
    unwrapped back to a plain chain first. Building over it would wrap
    joints twice and end in a parenting cycle.

    Arguments
        rigname (str): Name of rig component
        fk (bool): Clean FK components
        ik (bool): Clean IK components
    '''
    logger.debug(f'{rigname}: Cleanup connections')

    if fk and not fk_sdk_structure_is_current(rigname):
        logger.debug(f'{rigname}: FK SDK layout is stale; rebuilding it from a flat chain')
        restore_fk_joint_chain(rigname)

    # Per chain, not per joint (see cleanup_rigname step 1)
    for joints in [rt_constants.JOINTS_BN, rt_constants.JOINTS_FK, rt_constants.JOINTS_IK]:
        if rigname in joints:
            chain = [j for j in joints[rigname] if cmds.objExists(j)]
            if not chain:
                continue
            # Keep BN joints' outgoing worldMatrix -> skinCluster (the
            # geometry bind); only their incoming drivers are rebuilt.
            keep_skin = joints is rt_constants.JOINTS_BN
            rt_maya.disconnect_nodes(chain, source=True,
                                    destination=not keep_skin)
            # Remove constraints
            constraints = cmds.listRelatives(chain, type='constraint') or []
            if constraints:
                cmds.delete(constraints)

    # Disconnect FK SDK groups, the whole stack of every joint in two
    # commands (there are NUM_CTRL_FK + 1 of them per joint)
    if fk and rigname in rt_constants.JOINTS_FK:
        sdk_groups = []
        for jnt in rt_constants.JOINTS_FK[rigname]:
            NN = rt_naming.get_index_from_name(jnt)
            for idx in range(rt_constants.NUM_CTRL_FK + 1):
                if idx < rt_constants.NUM_CTRL_FK:
                    sdk_grp = rt_naming.fstr(rigname, rt_constants.SDK_GRP, rt_constants.TYPE_FK, NN, nn=idx+1)
                else:
                    sdk_grp = rt_naming.fstr(rigname, rt_constants.SDK_JNT, rt_constants.TYPE_FK, NN)
                sdk_groups.append(sdk_grp)
        rt_maya.disconnect_nodes(sdk_groups, source=True, destination=False)

    # The FK utility networks, which the build writes again in any case (see
    # the docstring). Deleting them also removes the rotmirror node of a
    # part that isn't mirrored: MIRROR_BEHAVIOR doesn't cause a full
    # teardown. Underscore after rigname, so 'tail' can't match 'tail2'.
    if fk:
        typ = rt_constants.TYPE_FK
        fk_patterns = [
            f'{typ}_{rigname}_*{rt_constants.COND}',
            f'{typ}_{rigname}_*multiplyDivide',
            f'{typ}_{rigname}_*plusMinusAverage',
            f'{typ}_{rigname}_*multDoubleLinear',
            f'{typ}_{rigname}_*pointMatrixMult',
            f'{typ}_{rigname}_*setRange',
            f'{typ}_{rigname}_*pointOnCurveInfo',
            # set_curveinfo_fk's position remap (tail length -> parameter)
            f'{typ}_{rigname}_*remapValue',
            # Exact name, not '*curveInfo', which would also match stretch's
            # _scale_curveInfo. That one stores a rest length and must stay
            f'{typ}_{rigname}_curveInfo',
        ]
        rt_maya.remove_nodes(dict.fromkeys(cmds.ls(*fk_patterns) or []))

    # The FX network of an effect that is on stays, and both halves of it
    # are rebuilt in place: build_curl reuses its nodes through objExists
    # and ensure_connect, and rig_tail_anim.sync_expressions compares each
    # expression with the code it should have, rewriting only what differs.
    # The rig decides an expression's code, so on an unchanged rig that is
    # a query per expression, rather than a teardown and a rewrite of every
    # one. An effect that is off has no such rebuild coming, so its network
    # goes now.
    cleanup_disabled_effects(rigname)

def cleanup_anim_effects(rigname, fk, ik):
    '''
    Delete the whole FX network of one part, in the full teardown: the
    expressions, the loop clock, and the curl and wave networks.

    Expressions go in the first batch. cmds.delete on a connected
    expression spreads through every node connected to it, taking the loop
    network, the other expressions and their composeMatrix nodes, so they
    are disconnected before anything is deleted.

    Arguments
        rigname (str): Name of rig component
        fk (bool): Clean FK effects
        ik (bool): Clean IK effects
    '''
    logger.trace(f'{rigname}: Cleanup animation effects')
    typ = rt_constants.TYPE_FX
    node_patterns = fx_expression_patterns(rigname) + [
        f'{rigname}_loop_time',
        f'{rigname}_curl*_multiplyDivide',
        f'{rigname}_curl*_plusMinusAverage',
        f'{rigname}_curl*_clamp',
        f'{rigname}_wave_*',
        f'{typ}_{rigname}_wave_*',
        f'{typ}_{rigname}_curl_*',
        f'{typ}_{rigname}_dynOffset_*',
        f'{typ}_{rigname}_loop_*',
        f'{typ}_{rigname}_*_blender_plusMinusAverage',
        f'{typ}_{rigname}_*_ikfk_blendColors',
        f'{typ}_{rigname}_*_ikfk_remap_condition'
    ]
    # Every pattern above starts with '{rigname}_' or '{typ}_{rigname}_', so
    # those two cover them all: Maya walks the scene twice instead of once
    # per pattern, and the patterns are then matched in Python, where a name
    # test costs nothing (see cleanup_rigname).
    candidates = cmds.ls(f'{rigname}_*', f'{typ}_{rigname}_*') or []
    nodes = [n for n in dict.fromkeys(candidates)
             if any(fnmatch.fnmatchcase(n.split('|')[-1], p)
                    for p in node_patterns)]
    # Split on node type rather than relying on pattern order, so the
    # expressions-first rule holds even for one matching a later pattern
    expressions = [n for n in nodes if cmds.nodeType(n) == 'expression']
    rt_maya.remove_nodes(expressions)
    rt_maya.remove_nodes([n for n in nodes if n not in set(expressions)])

    cleanup_dangling_unit_conversions()

def _is_wave_curve(curve):
    '''Whether a curve is one of the wave effect's ({rigname}_wave_...).'''
    return '_wave_' in curve.split('|')[-1] and curve.endswith('_animCurveUU')


def part_sdk_curves(anim_curves, parts):
    '''
    The SDK animCurves the build made for these rig parts.

    A curve belongs to the node it drives, which for the build's own is
    always a group or a constraint of one part, whereas the driver is the
    shared cog. The build never puts a driven key on a control, so one that
    is there was set by hand on a dial. skipConversionNodes steps over the
    unitConversion that Maya inserts on angle-unit SDKs, so the real driven
    node is read, not 'unitConversion57'.

    The curves of the wave effect go by their own name, since they drive
    utility nodes. So does a curve that drives nothing: the wave's sine
    curve is a template the build only copies from.

    Arguments
        anim_curves (list): Candidate SDK animCurves from the scene
        parts (list): Rig part names

    Return
        set: the curves among them that are the build's
    '''
    if not parts or not anim_curves:
        return set()

    owner = _scene_part_owner(parts)
    made = _part_prefixes(parts) + tuple(f'{p}_upvec_' for p in parts)
    control = f'_{rt_constants.CTRL}'

    def is_ours(node):
        leaf = node.split('|')[-1]
        return (owner(leaf) in parts and leaf.startswith(made)
                and not leaf.endswith(control))

    found = set()
    for crv in anim_curves:
        driven = cmds.listConnections(crv, s=False, d=True, scn=True) or []
        # A referenced curve can't be deleted
        part = None if ':' in crv else owner(crv)
        if part in parts and (not driven or crv.startswith(f'{part}_wave_')):
            found.add(crv)
        elif any(is_ours(node) for node in driven):
            found.add(crv)
    return found

def cleanup_dangling_unit_conversions():
    '''
    Sweep conversion nodes orphaned by deleting SDK animCurves or
    expressions, otherwise they accumulate with every rebuild.
    timeToUnitConversion / unitToTimeConversion are separate node types
    from unitConversion (created for time-attribute connections) and
    need sweeping too.

    Deferred while cleanup_rig runs its loop over the parts: the sweep
    covers the whole scene, so repeating it per rig part would walk every
    conversion node in the scene again to find the same unused ones.
    cleanup_rig runs the one deferred sweep at the end (see
    _DEFER_CONVERSION_SWEEP).
    '''
    global _CONVERSION_SWEEP_PENDING
    if _DEFER_CONVERSION_SWEEP:
        _CONVERSION_SWEEP_PENDING = True
        return
    _CONVERSION_SWEEP_PENDING = False

    conversions = cmds.ls(type=['unitConversion', 'timeToUnitConversion',
                                'unitToTimeConversion']) or []
    if not conversions:
        return

    # Two queries for the whole scene's conversion nodes, not two per node:
    # cmds.listConnections takes the list, and with connections=True each
    # result includes the plug it came from, so the owning node can be read
    # from it.
    def _wired(source, suffix):
        conns = cmds.listConnections(conversions, s=source, d=not source,
                                     p=True, c=True) or []
        return {conns[i].rsplit('.', 1)[0]
                for i in range(0, len(conns), 2)
                if conns[i].endswith(suffix)}

    has_input = _wired(True, '.input')
    has_output = _wired(False, '.output')
    dangling = [uc for uc in conversions
                if uc not in has_input or uc not in has_output]
    if dangling:
        cmds.delete(dangling)


def cleanup_dangling_curveinfo():
    '''
    Sweep curveInfo nodes with no input curve.

    A curveInfo whose curve is gone prints 'No valid NURBS curve' every time
    the graph evaluates. cmds.ikHandle makes one on the temporary curve of a
    spline solver. rt_maya.remove_nodes deletes it with the curve
    (rt_maya.curveinfo_consumers), and this clears the ones that older
    builds left in the scene.

    A curveInfo with no input curve does nothing, whoever made it, so a
    sweep of the whole scene is safe.

    Return
        int: nodes deleted
    '''
    curveinfos = cmds.ls(type='curveInfo') or []
    if not curveinfos:
        return 0
    conns = cmds.listConnections(curveinfos, s=True, d=False,
                                 p=True, c=True) or []
    fed = {conns[i].rsplit('.', 1)[0] for i in range(0, len(conns), 2)
           if conns[i].endswith('.inputCurve')}
    dead = [c for c in curveinfos if c not in fed]
    if dead:
        logger.debug(f'Deleting {len(dead)} curveInfo node(s) with no '
                     f'input curve: {", ".join(dead[:5])}')
        cmds.delete(dead)
    return len(dead)


# SETUP ================================================================

def _own_top_level():
    '''
    What this build moves from the top level of the scene into the rig's
    groups. Everything else there belongs to the rest of the character, and
    moving it could break it.

    Return
        tuple: (meshes, controls, joints), as full paths

        - Meshes skinned to a chain that is being built, also when other
          joints drive them too. With BIND_GEOMETRY on, also a mesh without a
          skinCluster that has the name of one of the parts, because
          bind_geometry is about to bind it. Not a referenced one.
        - Controls that a manifest records, so those of any built part
        - The chains being built, with their FK and IK copies
    '''
    top = cmds.ls(assemblies=True, long=True)
    parts = [p for p in rt_cache.active_parts() if rt_constants.JOINTS_BN.get(p)]

    skinned = set()
    for part in parts:
        for skin in rt_maya.skinclusters_for_joints(rt_constants.JOINTS_BN[part]):
            shapes = cmds.skinCluster(skin, q=True, geometry=True) or []
            skinned.update(cmds.listRelatives(shapes, parent=True, fullPath=True) or [])

    def is_ours(mesh):
        if mesh in skinned:
            return True
        return (rt_maya.bind_enabled() and not rt_maya.find_skincluster(mesh)
                and any(rt_maya.geometry_matches_rigname(p, mesh) for p in parts))

    def is_recorded(ctrl):
        if not cmds.listRelatives(ctrl, shapes=True, type='nurbsCurve', fullPath=True):
            return False
        manifests = cmds.listConnections(f'{ctrl}.message', s=False, d=True,
                                         type='network') or []
        return any(cmds.attributeQuery(rt_meta.MARKER, n=m, ex=True) for m in manifests)

    local = [n for n in top if not cmds.referenceQuery(n, isNodeReferenced=True)]
    meshes = [n for n in local if rt_maya.is_geometry(n) and is_ours(n)]
    controls = [n for n in local if is_recorded(n)]
    starts = [chains[p][0] for p in parts
              for chains in (rt_constants.JOINTS_BN, rt_constants.JOINTS_FK,
                             rt_constants.JOINTS_IK) if chains.get(p)]
    starts = set(cmds.ls(starts, long=True))
    return meshes, controls, [n for n in top if n in starts]


def setup_rig(fk, ik):
    '''
    Create the rig hierarchy groups and the root and cog controls, and
    connect them. What belongs to the parts being built is moved into the
    groups from the top level of the scene (_own_top_level).

    It runs after cleanup and before any rig part is built, so every later
    phase can count on the hierarchy being there to parent into. Older IK
    component names are renamed here (rename_components), and RIGPARTS is
    checked before anything is created.

    Arguments
        fk (bool): Set up FK components
        ik (bool): Set up IK components
    '''
    logger.debug('-----------------------------------------------------')
    logger.info('Setup rig components')

    # The offsetParentMatrix network needs matrixNodes; load it first
    rt_maya.ensure_plugins()

    # Joint orientation and L/R mirroring aren't done here. They are Tail
    # Setup (rig_tail_setup, run from the Tail Setup window or
    # rig_tail_setup.setup_tails), which the artist runs on the skeleton
    # before building. Keeping it out of the build means a rebuild never
    # re-orients joints without asking.

    # Match IKFK_MODES to the build options before the switch attribute is
    # created (connect_cog): an IK-only build mustn't offer 'FK'
    if rt_constants.update_ikfk_modes(fk, ik):
        logger.debug(f'IKFK_MODES updated for build options: {rt_constants.IKFK_MODES}')

    root_grp = rt_naming.fstr('', rt_constants.ROOT_GRP)
    root_ctrl = rt_naming.fstr('', rt_constants.ROOT_CTRL)
    cog_ctrl = rt_naming.fstr('', rt_constants.COG_CTRL)
    geometry_grp = rt_naming.fstr('', rt_constants.GEOMETRY_GRP)
    control_grp = rt_naming.fstr('', rt_constants.CONTROL_GRP)
    skeleton_grp = rt_naming.fstr('', rt_constants.SKELETON_GRP)
    rig_systems_grp = rt_naming.fstr('', rt_constants.RIG_SYSTEMS_GRP)
    clusters_grp = rt_naming.fstr('', rt_constants.CLUSTERS_GRP)

    if fk and not ik:
        groups = [geometry_grp, control_grp, skeleton_grp, rig_systems_grp, clusters_grp]
    else:
        fk_skeleton_grp = rt_naming.fstr('', rt_constants.SKELETON_GRP, rt_constants.TYPE_FK)
        ik_skeleton_grp = rt_naming.fstr('', rt_constants.SKELETON_GRP, rt_constants.TYPE_IK)
        groups = [geometry_grp, control_grp, skeleton_grp,
                  fk_skeleton_grp, ik_skeleton_grp,
                  rig_systems_grp, clusters_grp]
    rt_control.create_root_cog()
    meshes, controls, joints = _own_top_level()

    # Create structure groups
    for group in groups:
        rt_maya.create_group(group, parent=root_grp)
        if group == geometry_grp:
            for geo in meshes:
                # Refuse to make two siblings with one name: Maya would
                # rename the incoming node, and the clashing shape names
                # ('rivetsShape') break later lookups by short name
                leaf = geo.split('|')[-1]
                if cmds.objExists(f'{geometry_grp}|{leaf}'):
                    logger.warning(
                        f"Skip parenting '{geo}' under '{geometry_grp}': "
                        f"a child named '{leaf}' already exists there. "
                        f"Rename or delete one of the duplicates.")
                    continue
                rt_maya.parent_to(geo, geometry_grp)
        elif group == control_grp:
            for ctrl in controls:
                rt_maya.parent_to(ctrl, control_grp)
        elif group == skeleton_grp:
            for joint in joints:
                rt_maya.parent_to(joint, skeleton_grp)
        else:
            logger.trace(f"Group exists '{group}'")

    if ik: # Replace names
        rename_components()

    rt_connect.connect_root(fk, ik)
    rt_connect.connect_cog(fk, ik)
    for rigname in rt_cache.active_parts():
        # Parts without joints were skipped by set_joints/set_joints_auto
        if rigname not in rt_constants.JOINTS_BN:
            logger.warning(f"{rigname}: No joints set, skipping setup")
            continue
        rt_control.create_basectrl(rigname)
        rt_connect.connect_basectrl(rigname, fk, ik)

def set_root(root):
    '''
    Set the root name for the rig. A trailing group label is stripped,
    as in tail_root_grp -> tail_root. When ROOT changes between builds,
    the earlier root group is renamed to the new name, so the rig isn't
    split across two hierarchies.

    Arguments
        root (str): New root name (with or without group suffix)
    '''
    if not root:
        logger.error(f"Invalid argument '{root}'.")
        return

    rt_constants.ROOT = rt_naming.strip_group_suffix(root)
    root_grp = rt_naming.fstr('', rt_constants.ROOT_GRP)
    logger.debug(f"Set ROOT '{rt_constants.ROOT}'")

    if cmds.objExists(root) and root != root_grp:
        # The caller passed an existing group name: rename it to the
        # template name
        cmds.rename(root, root_grp)
    elif not cmds.objExists(root_grp):
        # ROOT changed since the rig was built: rename the existing root
        # group to the new name
        prev_root_grp = find_existing_root_grp()
        if prev_root_grp and prev_root_grp != root_grp:
            logger.debug(
                f"ROOT changed: rename root group "
                f"'{prev_root_grp}' -> '{root_grp}'")
            cmds.rename(prev_root_grp, root_grp)
    if cmds.objExists(root_grp):
        if cmds.nodeType(root_grp) != 'transform':
            rt_maya.remove(root_grp)

def find_existing_root_grp():
    '''
    The root group of an earlier build, whatever its name: the parent of
    the structure groups (geometry, skeleton, controls), which are only
    ever directly under the root group.

    Return
        str or None: the existing root group, or None if no rig is built
    '''
    for template in (rt_constants.GEOMETRY_GRP, rt_constants.SKELETON_GRP,
                     rt_constants.CONTROL_GRP):
        grp = rt_naming.fstr('', template)
        if cmds.objExists(grp):
            parent = cmds.listRelatives(grp, p=True, typ='transform') or []
            if parent:
                return parent[0]
    return None


# JOINTS ===============================================================

def set_joints_auto():
    '''
    Find or rebuild the BN, FK and IK chains of every active rig part, by
    matching scene joints against the naming template.

    One scene scan covers every rig part (_bn_start_finder), so the cost
    doesn't grow with the number of tails.
    '''
    logger.debug('Auto-detect joints for all RIGPARTS')

    # Excluded parts are skipped: set_joints copies the FK and IK chains
    # from BN again, which would delete the joints their rig is built on.
    find_start = _bn_start_finder()
    for rigname in rt_cache.active_parts():
        start_jnt = find_start(rigname)
        if not start_jnt:
            logger.warning(f"{rigname}: No joints found, skipping")
            continue

        # Set the joints of this rig part, finding the end from the start
        set_joints(rigname, start_jnt=start_jnt, end_jnt=None)

def _bn_start_finder():
    '''
    A lookup of BN start joints that shares one scene scan across parts.

    Testing cmds.objExists on the expected start name would be cheaper, but
    it can't see a second chain with the same rig part name.

    Start joints are returned as full DAG paths, since two chains can share
    a short name. A rig part matched by more than one chain resolves to the
    one under rt_constants.ROOT (see bn_start_candidates).

    Return
        callable: find(rigname) -> start joint DAG path, or None
    '''
    index = None

    def find(rigname):
        nonlocal index
        if index is None:
            index = bn_start_candidates()
        found = index.get(rigname) or []
        if not found:
            return None
        if len(found) > 1:
            chosen = _prefer_under_root(found)
            logger.warning(
                f"{rigname}: {len(found)} joint chains carry this rig part "
                f"name ({', '.join(found[:3])}). Using {chosen}. Rename the "
                f"others so each chain has its own rig part name - Tail Build "
                f"will not run until they do.")
            return chosen
        logger.debug(f"{rigname}: Found start joint '{found[0]}'")
        return found[0]

    return find


def bn_start_candidates():
    '''
    Each rig part, with every BN chain start joint in the scene whose name
    gives exactly that rigname through the naming template, so 'tail'
    never takes 'BN_R_tail_00_jnt', which belongs to 'R_tail'.

    Every candidate is kept, not only the first. A scene has two chains for
    one rig part while a replacement tail is made beside the old one, and
    Setup must not mirror the wrong one.

    A start joint is a BN joint whose parent isn't a BN joint of the same
    rig part. The parent is read from the DAG path, which needs one scene
    listing and not a call per joint.

    Return
        dict: {rigname: [joint DAG path, ...]} in scene order
    '''
    found = {}
    for j in cmds.ls(type='joint', long=True) or []:
        parts = j.split('|')
        leaf = parts[-1]
        if rt_constants.TYPE_BN not in leaf:
            continue
        # An '_ee_' marks a chain's tip and can never be its root. One under
        # a joint of another rig part would pass the parent test below and
        # be taken for a whole chain.
        if rt_maya.is_end_joint(leaf):
            continue
        rigname = rt_naming.get_rigname(leaf, rt_constants.JOINT)
        if not rigname:
            continue
        # parts[0] is '' (paths are absolute), so a world-root node has no
        # parent component to read.
        parent_leaf = parts[-2] if len(parts) > 2 else ''
        if parent_leaf and rt_naming.get_rigname(
                parent_leaf, rt_constants.JOINT) == rigname:
            continue
        found.setdefault(rigname, []).append(j)
    return found


def duplicate_rigparts(rignames=None):
    '''
    Rig parts that have more than one joint chain in the scene.

    Two chains may share a rig part name while a replacement tail is made
    beside the old one. A build can't work with that, since every node it
    creates is named after the rig part. rig_tail.guard_unique_rigparts
    calls this and stops the build.

    Arguments
        rignames (list): Rig parts to check, or None for RIGPARTS

    Return
        dict: {rigname: [joint DAG path, ...]} for the parts with more than
            one chain, empty when every part has one
    '''
    wanted = set(rignames if rignames is not None else rt_constants.RIGPARTS)
    candidates = bn_start_candidates()
    return {rigname: paths for rigname, paths in candidates.items()
            if rigname in wanted and len(paths) > 1}


def _prefer_under_root(candidates):
    '''
    Pick the chain under the rig root group when a rig part name matches
    more than one.

    A loose chain at the scene root is probably work in progress. This is a
    guess, so the caller logs which chain it took. A build stops instead
    (rig_tail.guard_unique_rigparts).

    Arguments
        candidates (list): Joint DAG paths

    Return
        str: the chosen path; the first candidate when none is under ROOT,
            or when several are
    '''
    root = unique_path(rt_constants.ROOT)
    if root:
        under = [c for c in candidates if c.startswith(f'{root}|')]
        if under:
            return under[0]
    return candidates[0]

def _find_bn_start(rigname):
    '''
    The BN start joint of a rig part, found as set_joints_auto finds it:
    the exact BN start-joint name first, then any BN joint whose name gives
    exactly this rigname. None when the part has no joints.

    Use _bn_start_finder() directly for several parts in a row; this
    wrapper can't share its scene scan with the next call.
    '''
    return _bn_start_finder()(rigname)

def detect_joints_bn():
    '''
    Fill rt_constants.JOINTS_BN for every rig part by finding the chains
    only, with no FK or IK copies and no renaming. Tail Setup uses it
    (rig_tail_setup.setup_tails): it re-orients the raw BN skeleton before
    any rig components exist, and the build's set_joints_auto later makes
    the FK and IK chains from the oriented BN.

    Return
        list: the rig parts whose BN chain was found and stored
    '''
    logger.debug('Detect BN joints for all RIGPARTS (Setup phase)')
    found = []
    find_start = _bn_start_finder()
    # Detection covers all of RIGPARTS, so roll_chain can still use an
    # excluded part, but only an included part missing its chain is worth
    # a warning; an excluded one was held back on purpose.
    included = set(rt_cache.active_parts())
    for rigname in rt_constants.RIGPARTS:
        start_jnt = find_start(rigname)
        if not start_jnt:
            if rigname in included:
                logger.warning(f'{rigname}: No BN joints found, skipping')
            else:
                logger.debug(f'{rigname}: No BN joints found (excluded)')
            continue
        chain = rt_joint.get_joint_chain(start_jnt)
        if not chain:
            logger.warning(f'{rigname}: Empty joint chain from {start_jnt}')
            continue
        rt_constants.JOINTS_BN[rigname] = chain
        found.append(rigname)
        logger.debug(f'{rigname}: {len(chain)} BN joints detected')
    return found

# Lowest per-axis cosine at which a copied chain still counts as facing
# the way its BN source does, about one degree. Loose enough for the float
# noise a rebuilt offsetParentMatrix network leaves on a world matrix, and
# tight enough that a joint turned by hand fails.
ORIENT_COS_TOLERANCE = 0.9998


def detect_joints_fk_ik(rigname):
    '''
    Fill a rig part's FK and IK chains from the scene when nothing has
    filled them this session.

    detect_joints_bn fills JOINTS_BN on every build. JOINTS_FK and JOINTS_IK
    are written only by set_joints, so without this the first build of a
    session would copy both chains again.

    It doesn't walk first children. create_sdk_groups puts groups between
    every pair of FK joints, so a joint's direct children are groups. The
    whole subtree is collected and filtered to this rig part's own joints.

    This doesn't check the hierarchy: a joint reparented within the subtree
    still comes back. fk_ik_match_bn checks the count, position and
    orientation.

    Ordered by the index in each joint's name rather than by traversal,
    since rig_tail_matrix pairs these lists against BN one to one.

    Short names, matching what create_rename_joints stores. The build has
    already refused to run if more than one chain has a rig part's name, so
    each name finds exactly one node.

    Arguments
        rigname (str): Name of rig component
    '''
    for typ, cache in ((rt_constants.TYPE_FK, rt_constants.JOINTS_FK),
                       (rt_constants.TYPE_IK, rt_constants.JOINTS_IK)):
        if rigname in cache:
            continue
        root = rt_naming.fstr(rigname, rt_constants.JOINT, typ, 0)
        if not cmds.objExists(root):
            continue
        chain = []
        for jnt in cmds.ls(root, dag=True, type='joint') or []:
            leaf = jnt.split('|')[-1]
            if rt_naming.get_rigname(leaf, rt_constants.JOINT) != rigname:
                continue
            index = rt_naming.get_index_from_name(leaf)
            # The end joint isn't part of the chain the build indexes
            if index == 'ee' or index is None:
                continue
            chain.append((index, leaf))
        if chain:
            cache[rigname] = [leaf for _, leaf in sorted(chain)]
            logger.debug(f'{rigname}: {len(chain)} {typ} joints recovered '
                         f'from the scene')


def fk_ik_match_bn(rigname, tol=None):
    '''
    Whether the cached FK and IK chains still match BN joint for joint, in
    the same place and facing the same way.

    FK and IK are copied from BN and are exactly on it at rest. If they
    still are, set_joints can reuse them.

    Orientation is tested too. A chain can be in the right place and still
    be turned, and twist and roll would then go wrong without an error.

    The position tolerance is rt_constants.JOINT_POS_TOLERANCE, the same one
    rt_cache.validate_cache_joints uses, and for the same reason: the
    offsetParentMatrix network moves world positions by float noise.
    Comparing the IK chain this way is safe only while the solver curve sits
    exactly on the joints (rig_tail_curve.connect_driver_to_solver_curve); a
    spline that left its joints off BN would report a change on every build.

    Arguments
        rigname (str): Rig part to check
        tol (float): The largest distance allowed at each joint; None uses
            rt_constants.JOINT_POS_TOLERANCE

    Return
        bool: True when both copies match BN, False when either doesn't,
            or when any chain is missing
    '''
    if tol is None:
        tol = rt_constants.JOINT_POS_TOLERANCE
    bn = rt_constants.JOINTS_BN.get(rigname)
    if not bn:
        return False
    try:
        bn_mtx = [cmds.xform(j, q=True, ws=True, matrix=True) for j in bn]
    except (RuntimeError, ValueError):
        return False
    for typ, cache in ((rt_constants.TYPE_FK, rt_constants.JOINTS_FK),
                       (rt_constants.TYPE_IK, rt_constants.JOINTS_IK)):
        dup = cache.get(rigname)
        if not dup or len(dup) != len(bn):
            logger.debug(f'{rigname}: cached {typ} chain is '
                         f'{len(dup) if dup else 0} joints against '
                         f'{len(bn)} BN, regenerating')
            return False
        for bn_jnt, dup_jnt, bn_m in zip(bn, dup, bn_mtx):
            try:
                dup_m = cmds.xform(dup_jnt, q=True, ws=True, matrix=True)
            except (RuntimeError, ValueError):
                return False
            dist = math.dist(bn_m[12:15], dup_m[12:15])
            if dist > tol:
                logger.debug(f"{rigname}: {typ} '{dup_jnt}' is {dist:.4f} off "
                             f"'{bn_jnt}' (tol {tol}), regenerating")
                return False
            cos = _axis_agreement(bn_m, dup_m)
            if cos < ORIENT_COS_TOLERANCE:
                logger.debug(f"{rigname}: {typ} '{dup_jnt}' faces "
                             f"{math.degrees(math.acos(max(-1.0, min(1.0, cos)))):.1f} "
                             f"deg off '{bn_jnt}', regenerating")
                return False
    return True


def _axis_agreement(m1, m2):
    '''
    Worst per-axis cos between two world matrices' local axes.

    Rows are normalized because the squash network drives BN scale, and a
    dot product without that would read a scaled joint as turned.

    Arguments
        m1 (list): 16-float world matrix
        m2 (list): 16-float world matrix

    Return
        float: lowest of the three axis cosines, 1.0 for a perfect match
    '''
    worst = 1.0
    for row in (0, 4, 8):
        a = m1[row:row + 3]
        b = m2[row:row + 3]
        la = math.sqrt(sum(v * v for v in a))
        lb = math.sqrt(sum(v * v for v in b))
        if la < 1e-9 or lb < 1e-9:
            return 0.0
        worst = min(worst, sum(a[i] * b[i] for i in range(3)) / (la * lb))
    return worst


def set_joints(rigname, start_jnt=None, end_jnt=None):
    '''
    Find one rig part's BN chain and copy the FK and IK chains from it,
    storing all three in the joint caches.

    The BN chain is renamed in place and FK and IK are copied from it, so
    the artist's joints stay the ones the geometry is bound to. Joints are
    expected to follow the naming template. Cached joints that still exist
    and still pass the checks are reused rather than rebuilt.

    Arguments
        rigname (str): Name of rig component
        start_jnt (str): First joint in the chain; None finds it
        end_jnt (str): Last joint in the chain; None finds it
    '''
    joints_list = [rt_constants.JOINTS_BN, rt_constants.JOINTS_FK, rt_constants.JOINTS_IK]
    types = [rt_constants.TYPE_BN, rt_constants.TYPE_FK, rt_constants.TYPE_IK]

    # A scene opened this session has chains no cache describes. Find them
    # before the tests below, so the reuse decision is made against what is
    # in the scene rather than against what this session built.
    detect_joints_fk_ik(rigname)

    # Check if cached joints are still valid
    cache_valid = True
    for i, joints in enumerate(joints_list):
        if rigname in joints:
            # Verify all cached joints still exist
            if not all(cmds.objExists(j) for j in joints[rigname]):
                logger.trace(f'{rigname}: Cached {types[i]} joints invalid, rebuilding')
                cache_valid = False
                del joints[rigname]
        else:
            cache_valid = False

    # Existing isn't enough. After Joint Chain Builder re-spaces a chain,
    # every cached name can still exist while FK and IK have the old count
    # and positions. rig_tail_matrix pairs them with BN one to one.
    if cache_valid and not fk_ik_match_bn(rigname):
        cache_valid = False

    # FORCE_REBUILD means 'assume nothing is reusable', so it skips the
    # chain caches as well as the teardown decision
    if rt_constants.FORCE_REBUILD:
        cache_valid = False

    # If all caches valid, skip rebuild
    if cache_valid:
        logger.debug(f"{rigname}: Using cached joints (all valid)")
        return

    # Detect or validate start joint
    if not start_jnt:
        start_jnt = rt_naming.fstr(rigname, rt_constants.JOINT, rt_constants.TYPE_BN, 0)
        logger.debug(f"{rigname}: Auto-detect start_jnt: {start_jnt}")

    if not cmds.objExists(start_jnt):
        logger.error(f"{rigname}: start_jnt '{start_jnt}' does not exist")
        return
    if end_jnt and not cmds.objExists(end_jnt):
        logger.error(f"{rigname}: end_jnt '{end_jnt}' does not exist")
        return

    logger.debug(f"{rigname}: Setting joints - start:{start_jnt} end:{end_jnt}")

    joint_chain = rt_joint.get_joint_chain(start_jnt, end_jnt)
    if not joint_chain:
        logger.error(f"{rigname}: No joints found")
        return
    logger.trace(f'Joint Chain: {joint_chain}')

    # Rename the BN joints, which are always set
    rt_constants.JOINTS_BN[rigname] = create_rename_joints(rigname, joint_chain, rt_constants.TYPE_BN)
    logger.debug(f'{rigname}: Processed {rt_constants.TYPE_BN} joints: {len(rt_constants.JOINTS_BN[rigname])} joints')
    # Make the FK and IK joints here, since setup runs before the build
    rt_constants.JOINTS_FK[rigname] = create_rename_joints(rigname, rt_constants.JOINTS_BN[rigname], rt_constants.TYPE_FK)
    rt_constants.JOINTS_IK[rigname] = create_rename_joints(rigname, rt_constants.JOINTS_BN[rigname], rt_constants.TYPE_IK)


def create_rename_joints(rigname, joints, typ):
    '''
    Rename the BN chain, or copy an FK or IK chain from it.

    TYPE_BN:
        - joints are the BN chain itself
        - renamed in place only

    TYPE_FK, TYPE_IK:
        - the existing target chain is deleted
        - the BN root is copied once, with its whole hierarchy
        - the copied joints are renamed

    Joints come in as full DAG paths (rt_joint.get_joint_chain) and go out
    as short names, which the rest of the build uses. That is safe only
    inside a build, where rig_tail.guard_unique_rigparts has made sure that
    each name is unique. The tools that run before a build use paths.
    '''
    logger.trace(f"rigname:'{rigname}' joints:'{typ}'")

    # BN: rename in place
    if typ == rt_constants.TYPE_BN:
        out = []
        for jnt in joints:
            NN = rt_naming.get_index_from_name(jnt)
            new_name = rt_naming.fstr(rigname, rt_constants.JOINT, rt_constants.TYPE_BN, NN)
            # Compare leaf to leaf: a path never equals a name, so comparing
            # them whole renames every joint in the chain to the name it
            # already has.
            if jnt.split('|')[-1] != new_name:
                cmds.rename(jnt, new_name)
            if NN == 'ee':
                break
            out.append(new_name)
        return out

    # FK and IK: copy the BN hierarchy, whose root must already exist
    bn_root = joints[0]
    target_root = rt_naming.fstr(rigname, rt_constants.JOINT, typ, 0)

    # Remove the existing FK or IK chain
    if cmds.objExists(target_root):
        cmds.delete(target_root)

    # Copy the whole hierarchy once
    dup_root = cmds.duplicate(bn_root, n=target_root, rc=True)[0]
    # Collect duplicated joints in DAG order
    dup_jnts = cmds.ls(dup_root, dag=True, type='joint')

    out = []
    for jnt in dup_jnts:
        NN = rt_naming.get_index_from_name(jnt)
        new_name = rt_naming.fstr(rigname, rt_constants.JOINT, typ, NN)
        if jnt != new_name:
            jnt = cmds.rename(jnt, new_name)
        if NN == 'ee':
            break
        out.append(jnt)
    return out


# RENAME ===============================================================

def rename(source, target):
    '''
    Rename a node, or log and do nothing when it doesn't exist.

    Arguments
        source (str): Current node name
        target (str): New node name
    '''
    if cmds.objExists(source):
        cmds.rename(source, target)
        logger.debug(f"Renamed '{source}' -> '{target}'")
    else:
        logger.trace(f"Cancel rename '{source}' -> '{target}'. Source '{source}' does not exist.")

def rigpart_has_joints(rigname):
    '''
    Whether the scene has BN joints for rigname, found as set_joints_auto
    finds them: an exact BN start joint, or any BN joint whose name gives
    exactly this rigname through the naming template.

    Callers warn on a RIGPARTS entry that would have nothing to build.

    Arguments
        rigname (str): Rig part name to check

    Return
        bool: True if BN joints exist for this rig part
    '''
    return _find_bn_start(rigname) is not None


def rename_rigpart(old, new):
    '''
    Rename a rig part in place: swap the rigname token old -> new in every
    node that has it, joints and any rig nodes already built, then update
    RIGPARTS and the joint caches so the names stay consistent.

    Only whole tokens match, so renaming 'tail' doesn't touch 'detail' or
    'tail2'. Renames are keyed by UUID, which a rename doesn't change, and
    all are undone if any one fails, so on failure the scene is left as it
    was. If ROOT equals the old rigname, as for a single default tail whose
    root group has the same name, ROOT is updated too, so it keeps matching
    the renamed root group.

    Arguments
        old (str): Current rig part name
        new (str): New rig part name

    Return
        (bool, str): (success, message); nothing is changed on failure
    '''
    new = (new or '').strip()
    if not new:
        return False, 'New name is empty.'
    if new == old:
        return False, 'New name is unchanged.'
    if not re.match(r'^[A-Za-z_][A-Za-z0-9_]*$', new):
        return False, ('Invalid name. Use letters, digits and underscores; '
                       'do not start with a digit.')

    old_token = re.compile(rf'(?<![A-Za-z0-9]){re.escape(old)}(?![A-Za-z0-9])')
    new_token = re.compile(rf'(?<![A-Za-z0-9]){re.escape(new)}(?![A-Za-z0-9])')

    all_nodes = cmds.ls(long=True)
    # Refuse if any node already uses the new name, which would clash
    if any(new_token.search(n.split('|')[-1]) for n in all_nodes):
        return False, f"Name '{new}' is already used in the scene."

    targets = [n for n in all_nodes if old_token.search(n.split('|')[-1])]
    if not targets:
        # Nothing built for this part yet: only move the list and cache
        # entries
        _migrate_rigpart_state(old, new, old_token)
        return True, f"Renamed '{old}' -> '{new}' (no scene nodes yet)."

    # A rename doesn't change a UUID; look up the current path at each
    # step, so renaming a parent never breaks a child still to come.
    uuids = cmds.ls(targets, uuid=True)
    done = []  # (uuid, old_short) for rollback
    try:
        for uuid in uuids:
            cur = cmds.ls(uuid, long=True)
            if not cur:
                continue
            short = cur[0].split('|')[-1]
            new_short = old_token.sub(new, short)
            if new_short == short:
                continue
            cmds.rename(cur[0], new_short)
            done.append((uuid, short))
    except Exception as e:
        for uuid, old_short in reversed(done):
            cur = cmds.ls(uuid, long=True)
            if cur:
                try:
                    cmds.rename(cur[0], old_short)
                except Exception:
                    pass
        logger.warning(f"Rename '{old}' -> '{new}' failed, reverted: {e}")
        return False, f'Rename failed and was reverted: {e}'

    _migrate_rigpart_state(old, new, old_token)
    rt_meta.rename_manifest(old, new)
    logger.debug(f"Renamed rig part '{old}' -> '{new}' ({len(done)} nodes)")
    return True, f"Renamed rig part '{old}' -> '{new}' ({len(done)} nodes)."


def _migrate_rigpart_state(old, new, old_token):
    '''Move RIGPARTS, ROOT (if it matched) and joint caches from old to new.'''
    rt_constants.RIGPARTS = [new if p == old else p for p in rt_constants.RIGPARTS]
    for jdict in (rt_constants.JOINTS_BN, rt_constants.JOINTS_FK,
                  rt_constants.JOINTS_IK, rt_constants.JOINTS_FX):
        if old in jdict:
            jdict[new] = [old_token.sub(new, j) for j in jdict.pop(old)]
    lb = rt_constants.LAST_BUILD
    lb['rigparts'] = [new if p == old else p for p in lb.get('rigparts', [])]
    jp = lb.get('joints_pos') or {}
    if old in jp:
        jp[new] = jp.pop(old)
    if rt_constants.ROOT == old:
        rt_constants.ROOT = new
        lb['root'] = new


def rename_components():
    '''
    Rename IK controls and attributes that have older names to the current
    convention, so a rig built by an earlier version rebuilds.

    Only nodes whose names have an older marker are touched: several
    replacements ('Handle' -> 'handle', 'Sml' -> '_sml', ...) would
    otherwise break names that already follow the current convention,
    such as clusterHandle and splineHandle.

    The replacements are written into the code, so check them against the
    naming convention when it changes.
    '''
    replace_names = {
        'srt': 'grp',
        'spineRig1_': '',
        'spineRig': '',
        'splineIk': 'ik',
        'Handle': 'handle',
        'Effector': 'effector',
        'ikSplineCurve': 'ikspline_crv',
        'fkSpline': 'ik',
        'spineSpline': 'spline',
        'floatSpline': 'float',
        'cntrlBase': 'bot',
        'cntrlMid': 'mid',
        'rotMid': 'mid_rot',
        'cntrlTop': 'top',
        'Sml': '_sml',
        '__' : '_',
        'hierarchySwitch': 'switch'
        }
    # Substrings that only appear in older names; nodes without one
    # already follow the current convention and are left alone
    legacy_markers = ('spineRig', 'splineIk', 'ikSplineCurve', 'fkSpline',
                      'spineSpline', 'floatSpline', 'cntrlBase', 'cntrlMid',
                      'rotMid', 'cntrlTop', 'hierarchySwitch')

    def legacy_rename(node):
        if not any(marker in node for marker in legacy_markers):
            return
        node_name = node
        for old_name, new_name in replace_names.items():
            node_name = node_name.replace(old_name, new_name)
        # Renames can change names listed earlier, such as the shapes of a
        # renamed transform, so check that the node still exists
        if node != node_name and cmds.objExists(node):
            logger.trace(f"Rename legacy node '{node}' -> '{node_name}'")
            cmds.rename(node, node_name)

    # Ask Maya for the nodes that have an older marker, instead of listing
    # every node in the scene and testing each one in Python. This runs on
    # every IK build, and a character scene can have tens of thousands of
    # nodes, of which only a few ever match.
    marker_patterns = [f'*{marker}*' for marker in legacy_markers]

    # Remove old IKFK switch attributes; add any others here.
    # One attribute-pattern ls per switch instead of an attributeQuery on
    # every transform in the scene. An attribute's long name can't contain
    # spaces, so a name such as 'IKFK Switch' never needs listing.
    old_switches = ['hierarchySwitch']
    for old_switch in old_switches:
        carriers = cmds.ls(f'*.{old_switch}', o=True, r=True) or []
        for node in cmds.ls(carriers, type='transform'):
            cmds.deleteAttr(node, at=old_switch)
            rt_maya.add_attribute_enum(node, rt_constants.IKFK_DIVIDER[0], rt_constants.IKFK_DIVIDER[1], rt_constants.IKFK_DIVIDER[2])
            rt_maya.add_attribute_enum(node, rt_constants.IKFK_SWITCH[0], rt_constants.IKFK_SWITCH[1], rt_constants.IKFK_SWITCH[2], rt_constants.IKFK_SWITCH[3])

    # Rename older DAG nodes, then older utility nodes. Maya narrows both
    # sets to the names that match a marker.
    util_nodes = ['condition', 'multiplyDivide', 'plusMinusAverage',
                  'curveInfo', 'pointOnCurveInfo', 'blendTwoAttr',
                  'multDoubleLinear', 'pointMatrixMult', 'setRange', 'clamp',
                  'remapValue']
    legacy_nodes = list(cmds.ls(*marker_patterns, dag=True) or [])
    legacy_nodes += cmds.ls(*marker_patterns,
                            type=resolve_node_types(util_nodes)) or []
    for node in dict.fromkeys(legacy_nodes):
        legacy_rename(node)
