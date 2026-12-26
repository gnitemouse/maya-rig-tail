'''
# rig_tail_setup.py
author: Daisy Jane @gnitemouse

Tail Setup: orients and mirrors the BN joints before a build.

This header is a guide to the module. It starts with running Setup from a
script, follows one run step by step, explains how frames are made, and ends
with what to watch for. For what each option does, see Tail Setup and
Skeleton features in rig_tail_documentation.md.

USING IT

    Setup runs on the BN joints in the scene. It is optional, and a build
    never runs it. Turn on the steps you want, then run it:

        import rig_tail_setup as rt_setup
        import rig_tail_constants as rt_constants
        rt_constants.ORIENT_JOINTS = True
        rt_constants.MIRROR_ORIENT = True
        rt_setup.setup_tails(dry_run=True)      # list the changes
        rt_setup.setup_tails()                  # make them

    MIRROR_JOINTS mirrors positions as well, and creates a side that
    doesn't exist. To turn one chain about its length:

        rt_setup.roll_chain('L_tail', 90)

HOW A RUN WORKS

    setup_tails does these in order, for the rig parts that aren't
    excluded. The whole run is one undo step.

    1. It finds the chains, including those of excluded parts.
    2. mark_stray_nodes renames joints that no rig part can own to
       '<name>_delN' and puts them in REVIEW_SET.
    3. A rig part name that two chains still have is ambiguous. The run
       skips that part and puts both chains in REVIEW_SET.
    4. With MIRROR_JOINTS:
       - supersede_mismatched_subtrees marks a target side whose chains are
         arranged differently from the source side.
       - create_missing_chains builds the target chains that don't exist.
         'L_leg' alone is enough. 'R_leg' is built and added to RIGPARTS.
       - reconcile_chain_structure moves each target chain under the mirror
         of its source's parent.
    5. Skinned meshes are unbound, unless KEEP_WEIGHTS is on.
    6. run_setup orients the chains, then mirrors them, so that a mirror
       copies a clean source.
    7. With KEEP_WEIGHTS, the new position of each joint is stored in the
       skinCluster as its rest position. The mesh keeps its shape and its
       painted weights.

HOW ORIENTATION IS CHOSEN

    The positions of the joints decide where each one aims. That leaves
    only the roll about the aim (aim_frames):

        cascade     starts from how the first joint is turned, and takes
                    that down the chain. It keeps a mirror or a roll that
                    is already there.
        best-fit    takes the roll from the plane the chain bends in, and
                    replaces the one that is there. On a nearly straight
                    chain it uses a world axis, which isn't mirrored
                    between the sides.

    Use best-fit for the first run on a new skeleton, and cascade after
    that. Orientation goes into jointOrient, and rotate stays at zero.

    mirror_frames reflects the aim and up of the source and builds a new
    frame from them. MIRROR_BEHAVIOR decides which axes are then turned
    round. The header of rig_tail_mirror explains the choice.

WHY JOINTS ARE MARKED AND NOT DELETED

    A joint that looks like garbage may still have skin, a constraint or
    unfinished work on it. A rename can be reversed, and it is enough: the
    joint no longer has a rig part's name, so the part has one chain again.
    These are marked:

    - A copy with digits that Maya added, such as 'BN_L_wing_jnt1'.
    - A chain of one side under a joint of the other side.
    - A second chain of one name, if exactly one of them is under the
      parent that the mirror gives it. If that can't be settled, nothing is
      marked and the part is skipped.
    - An end joint that the source side doesn't have.

ADDING TO IT

    A new step: add its setting to rig_tail_constants, run it from
    run_setup, and add a checkbox in rig_tail_setup_ui. Make it follow
    dry_run and skip. rig_tail_setup_test checks the math and the runs.

THINGS TO WATCH FOR

    Every step looks at joints by name. Marking takes a name away, so a dry
    run has to leave out the joints it would have marked. _PENDING_MARKS
    holds them, and _live_chains leaves them out.

    What blocks a name is a joint in the scene, listed or not. Two joints
    named 'BN_L_fin_jnt' stop a listed 'L_finridge' under them, even when
    'L_fin' isn't in RIGPARTS. Only an excluded part is off limits.

    Never put a chain under its source's own parent when the mirrored one
    can't be found. The joints would be in the right place and deform with
    the wrong side. Leave it and report it.

    The end joint isn't part of the chain and swings with its parent. Read
    its position before turning the parent (_end_joint_position).

    The joints of a built rig are driven through offsetParentMatrix.
    _apply_frames and _reparent disconnect that first, or the joints jump.
    The build connects it again.

    A locked rotate or jointOrient refuses the write, with the joints above
    it already turned. Check the whole chain with _locked_channel before
    writing to any of it.

Functions:
    Run:
        setup_tails: find the chains and run every step that is on
        run_setup: orient and mirror the chains already found
        roll_chain: turn one chain about its aim axis
    Steps:
        mark_stray_nodes: rename joints that no rig part can own
        supersede_mismatched_subtrees: mark a side arranged differently
        create_missing_chains: build the target chains that don't exist
        reconcile_chain_structure: put target chains under the right parent
        orient_chains: aim each chain and take out the twist
        mirror_chains: mirror orientation, positions or both
    Frames:
        aim_frames: world frames aimed down a chain, without twist
        mirror_frames: world frames reflected from a source chain
    For the window:
        rignames_from_selection: the rig parts of the selected joints
        rigname_from_selection: the rig part of the selected joint
        show_joint_orients: show or hide the axes of the joints
        find_mirror_pairs: rig parts paired by 'L_' and 'R_'
'''

import maya.cmds as cmds
from logger_config import logger_setup
import rig_tail_constants as rt_constants
import rig_tail_cleanup as rt_cleanup
import rig_tail_cache as rt_cache
import rig_tail_maya as rt_maya
import rig_tail_naming as rt_naming
import rig_tail_mirror as rt_mirror
import math
import re

logger = logger_setup(__name__)

# Rig part prefix that marks a mirrored side, e.g. 'L_fintail'. Defined
# with the pairing it serves, in rig_tail_naming.
_SIDE_RE = rt_naming.SIDE_RE
_EPS = 1e-9

# Nodes Setup could not resolve on its own, gathered into one Maya set so
# they can be selected and dealt with by hand. Setup deletes no joint, so
# whatever it had to refuse has to stay findable after the run.
REVIEW_SET = 'rig_tail_review_SET'

# Suffix marking a joint no rig part can own. Renaming rather than deleting
# keeps the node and everything wired to it recoverable, while taking the
# name out of the convention so detection stops competing with it. Held in
# rig_tail_constants because the chain walk has to recognize it too.
STRAY_SUFFIX = rt_constants.STRAY_SUFFIX

# Joints a PREVIEW would have marked. Marking clears a name out of the
# convention, and every stage after it reads the scene by name. A preview
# renames nothing, so those stages have to be told which joints to leave
# out. setup_tails fills this and empties it again.
_PENDING_MARKS = set()


def _cst(name):
    '''Read a Setup setting from the constants module.'''
    return getattr(rt_constants, name)


def _active():
    '''
    The rig parts the batch operations act on: RIGPARTS without the
    excluded ones.

    The build asks the same helper, so Setup and the build always agree on
    which parts take part.
    '''
    return rt_cache.active_parts()


# ENTRY ================================================================

def setup_tails(root=None, dry_run=None):
    '''
    Run Tail Setup on the tail skeleton: see HOW A RUN WORKS.

    Re-orienting a bound joint distorts the mesh. With KEEP_WEIGHTS on, the
    skinned meshes are given the new pose as their rest afterwards, and
    keep their weights. With it off, they are unbound first, for the build
    to bind again. Run this on the raw skeleton, check it, then build.

        rt_setup.setup_tails('squid')          # make the changes
        rt_setup.setup_tails('squid', True)    # only list them

    Arguments
        root (str): Rig root name, which sets rt_constants.ROOT; None
            leaves it as it is
        dry_run (bool): Overrides MIRROR_DRYRUN; None uses the setting.
            When true, nothing is created, unbound or changed

    Return
        dict: the summary from run_setup, plus 'created' (chains built for
            a mirror target), 'missing_chains' (included parts still
            without a BN chain), 'missing_geo' (parts with no matching mesh)
            and 'excluded' (parts held back by RIGPARTS_EXCLUDE)
    '''
    if root:
        rt_cleanup.set_root(root)

    # Same performance scope the build entry points use (viewport refresh
    # suspended, evaluation manager in DG mode, one undo chunk). Setup
    # rewrites the world matrix of every joint in every chain, and each
    # write would otherwise trigger a redraw and an EM graph rebuild.
    # See rig_tail_maya.
    # Emptied first, since a list left by an interrupted preview would hide
    # joints that are really there.
    _PENDING_MARKS.clear()
    with rt_maya.build_performance_scope('rig_tail setup'), \
            rt_maya.build_timer('setup_tails') as timer:
        # Detect over all of RIGPARTS, so JOINTS_BN is filled for excluded
        # parts too, which roll_chain needs. Everything below that changes
        # the scene is limited to the active parts
        with timer.phase('detect'):
            found = rt_cleanup.detect_joints_bn()
        if not found:
            logger.warning('Setup: no BN joints found for any RIGPART')
            return {'oriented': 0, 'mirrored': 0, 'dry_run': True,
                    'created': [], 'marked': [], 'superseded': [],
                    'reparented': [], 'unresolved': [],
                    'duplicates': [], 'missing_chains': list(_active()),
                    'missing_geo': [], 'excluded': rt_cache.excluded_parts()}

        excluded = rt_cache.excluded_parts()
        if excluded:
            logger.info(f'Setup: skipping {len(excluded)} excluded rig '
                        f'part(s): {", ".join(excluded)}')

        preview = dry_run if dry_run is not None \
            else bool(_cst('MIRROR_DRYRUN'))
        # A preview lets the roster grow, since every later step pairs the
        # sides from it, and puts it back at the end.
        roster = list(rt_constants.RIGPARTS)

        # Marked before the roster is resolved, because a stray competes for
        # a rig part's name: taking it out of the convention is what lets
        # the part below resolve to one chain instead of being held back.
        with timer.phase('strays'):
            marked = mark_stray_nodes(preview)
        if marked and not preview:
            found = rt_cleanup.detect_joints_bn()
        elif preview:
            # A preview renamed nothing, so the stages below would still
            # read joints the real run has taken out of the convention
            _PENDING_MARKS.update(m[3] for m in marked)

        # Settled before anything acts on a chain: every step below resolves
        # one chain per rig part, and orienting, reparenting or mirroring
        # the wrong one of two would look like success
        with timer.phase('duplicates'):
            # A preview renames nothing, so the chains that marking would
            # take out still compete for their names here. Without leaving
            # them out, the preview would report an ambiguity the real run
            # never sees
            ambiguous = _report_duplicate_chains(
                preview, {m[3] for m in marked} if preview else set())
        skip = set(ambiguous)

        # A target side whose shape differs from its source's is superseded
        # before creation rather than reconciled after it. Reconciliation
        # moves the chains that the names pair up, and here the names pair
        # the wrong joints. Marking frees the names, so the rebuild below
        # can take them
        with timer.phase('supersede'):
            shape = supersede_mismatched_subtrees(preview, skip) \
                if bool(_cst('MIRROR_JOINTS')) \
                else {'superseded': [], 'marked': []}
        marked += shape['marked']
        if shape['marked'] and not preview:
            found = rt_cleanup.detect_joints_bn()
        elif preview:
            _PENDING_MARKS.update(m[3] for m in shape['marked'])

        # Build any mirror target that has no chain yet, before the geometry
        # check and the unbind. A chain created here is part of this run, so
        # its mesh has to be matched, and it has to be oriented and mirrored
        roster_before = list(rt_constants.RIGPARTS)
        with timer.phase('create'):
            created = create_missing_chains(preview, set(found), skip) \
                if bool(_cst('MIRROR_JOINTS')) else []
        # A part added to RIGPARTS by adoption has a chain in the scene that
        # the first detection never looked for. JOINTS_BN has nothing for
        # it, so every step below would read it as missing and offer to
        # create the chain it already has. A created part is already stored
        if rt_constants.RIGPARTS != roster_before:
            with timer.phase('redetect'):
                found = rt_cleanup.detect_joints_bn()

        have = set(found) | set(created)
        # Read RIGPARTS again rather than reuse included: creating an
        # implied target adds it to RIGPARTS, and its geometry has to be
        # checked and its chain oriented like any other
        active = [p for p in _active() if p in have and p not in skip]
        missing_chains = _report_chain_gaps(have, created, preview)

        # Structure before orientation: both passes read each joint's parent
        # frame, so a chain that still has to move would be oriented against
        # the hierarchy it is about to leave
        with timer.phase('reconcile'):
            structure = reconcile_chain_structure(preview, skip) \
                if bool(_cst('MIRROR_JOINTS')) \
                else {'reparented': [], 'unresolved': []}
        # Chains are stored as full DAG paths, so a reparent changes the
        # path of the chain that moved and of every chain under it
        if structure['reparented'] and not preview:
            with timer.phase('redetect'):
                rt_cleanup.detect_joints_bn()

        # Warn about parts whose mesh doesn't follow the naming convention.
        # They aren't unbound before re-orienting, so their mesh distorts,
        # and the build doesn't bind them again. The warning lets the meshes
        # be renamed. A part is checked only once it has a chain, so an L
        # side created above is matched against its existing mesh
        missing_geo = rt_maya.report_missing_geometry(active)

        skinned = []
        if not preview:
            # Excluded parts stay bound: nothing moves their joints, so
            # unbinding would only throw away their skin. With KEEP_WEIGHTS
            # on, skinned meshes stay bound too, and get the new pose as
            # their rest below instead of losing their painted weights
            with timer.phase('unbind'):
                for rigname in active:
                    # A chain with a locked joint isn't going to move either
                    if _locked_channel(rt_constants.JOINTS_BN.get(rigname)):
                        continue
                    if rt_maya.unbind_geometry(rigname):
                        skinned.append(rigname)

        with timer.phase('orient/mirror'):
            result = run_setup(dry_run=dry_run, skip=skip)

        # Now that the joints have moved, tell each skinCluster they drive
        # that this is its rest pose. Until this runs, the re-orient drags
        # the mesh out of shape.
        #
        # Every part this run touched, not only those the unbind found by
        # name. That one never finds a mesh outside the naming convention,
        # whose joints would then move out from under its skin. Tracing the
        # skinCluster from the joints finds it by any name. A part that
        # didn't move writes nothing
        with timer.phase('rebaseline'):
            # Nothing moved in a preview, so there is no new rest pose
            for rigname in ([] if preview
                            else sorted(set(active) | set(skinned))):
                rt_maya.rebaseline_skin(rigname)

        result['created'] = created
        result['marked'] = marked
        result['superseded'] = shape['superseded']
        result['reparented'] = structure['reparented']
        result['unresolved'] = structure['unresolved']
        result['duplicates'] = ambiguous
        result['missing_chains'] = missing_chains
        result['missing_geo'] = missing_geo
        result['excluded'] = excluded
        if preview:
            rt_constants.RIGPARTS[:] = roster
        return result


def run_setup(dry_run=None, skip=None):
    '''
    Run the orient and mirror steps that are on, on the BN skeleton.

    orient_chains runs first when ORIENT_JOINTS is on, then mirror_chains
    when MIRROR_ORIENT or MIRROR_JOINTS is on, so each L/R pair mirrors a
    clean source. It expects rt_constants.JOINTS_BN to be filled, which
    setup_tails does, and the affected geometry unbound. The orientation
    steps keep positions; MIRROR_JOINTS moves the target side's joints.

    Arguments
        dry_run (bool): Overrides MIRROR_DRYRUN; None uses the setting
        skip (set): Rig parts to leave alone, on top of RIGPARTS_EXCLUDE.
            setup_tails passes the parts whose chain it couldn't narrow to
            one candidate, so that nothing acts on an arbitrary pick

    Return
        dict: {'oriented': n, 'mirrored': n, 'dry_run': bool, 'locked':
            {rigname: the locked channel its chain was skipped for}}
    '''
    if dry_run is None:
        dry_run = bool(_cst('MIRROR_DRYRUN'))
    skip = skip or set()
    do_orient = bool(_cst('ORIENT_JOINTS'))
    mir_orient = bool(_cst('MIRROR_ORIENT'))
    mir_joints = bool(_cst('MIRROR_JOINTS'))
    mode = ' [dry-run]' if dry_run else ''
    behavior = f' ({_behavior()})' if mir_orient else ''
    up_mode = f' ({_up_mode()})' if do_orient else ''
    logger.info(f'Setup{mode}: orient_joints={do_orient}{up_mode}, '
                f'mirror_orient={mir_orient}{behavior}, '
                f'mirror_joints={mir_joints}')

    locked = {}
    oriented = orient_chains(dry_run, skip, locked) if do_orient else 0
    mirrored = mirror_chains(dry_run, mir_orient, mir_joints, skip, locked) \
        if (mir_orient or mir_joints) else 0
    if not (do_orient or mir_orient or mir_joints):
        logger.info('Setup: nothing enabled (ORIENT_JOINTS, MIRROR_ORIENT '
                    'and MIRROR_JOINTS all off)')

    # The artist inspects and poses the raw skeleton during Setup, so keep
    # every joint keyable and visible. The build later makes the rig joints
    # non-keyable. Skipped on a dry run, which changes nothing
    if not dry_run:
        rt_maya.finalize_joint_channels(
            keyable=True, visibility=1, joint_dicts=[rt_constants.JOINTS_BN])
        # Only the chains this run touched. Clearing can't be undone by a
        # rebuild: the anchor is captured once and never again, so a cleared
        # part rebuilds its rest from whatever pose BN is in. A run with
        # every option off, or with parts held back, moved nothing
        if do_orient or mir_orient or mir_joints:
            _clear_rest_pose([p for p in rt_cache.active_parts()
                              if p not in skip and p not in locked])

    return {'oriented': oriented, 'mirrored': mirrored, 'dry_run': dry_run,
            'locked': locked}


def _clear_rest_pose(rignames=None):
    '''
    Clear any rest pose an earlier build stored on the BN joints.

    Re-orienting or moving the skeleton makes the stored rest pose (the
    rest anchor, rig_tail_restpose) wrong: its restMatrix describes the old
    orientation, so the next build would drive the IK curve from an old
    pose and the chain would jump. Clearing it makes the build capture the
    corrected skeleton. A failure is logged, and the rest go on.

    Pass only the parts that moved. Clearing the rest of an excluded part
    would re-anchor a rig this run must not touch, and the anchor can't be
    recovered.

    Arguments
        rignames (list): Parts to clear, or None for every part in RIGPARTS
    '''
    try:
        import rig_tail_restpose as rt_rest
        rt_rest.clear_rest_pose(rignames)
    except Exception as err:
        logger.warning(f'Setup: could not clear stored rest pose: {err}')


def show_joint_orients(show=True):
    '''
    Show or hide the local rotation axes of every BN chain joint.

    A quick check of the orient result: Maya draws each joint's local
    X/Y/Z as a colored cross (the joint's displayLocalAxis). It finds the
    BN joints for the current RIGPARTS first, so it works before or after
    a run, and it never changes the orientation.

    Arguments
        show (bool): True to show the axes, False to hide them

    Return
        int: the number of joints changed
    '''
    rt_cleanup.detect_joints_bn()
    val = 1 if show else 0
    count = 0
    for joints in rt_constants.JOINTS_BN.values():
        for jnt in joints:
            # All of it inside the try: cmds.objExists returns True for a
            # name two joints share, and attributeQuery then raises on it.
            # Chains hold full paths, but one bad joint still mustn't cost
            # the others their axes
            try:
                if cmds.attributeQuery('displayLocalAxis', node=jnt,
                                       exists=True):
                    cmds.setAttr(f'{jnt}.displayLocalAxis', val)
                    count += 1
            except Exception as err:
                logger.debug(f'Setup: could not toggle axes on {jnt}: {err}')
    logger.info(f'Setup: joint local axes '
                f'{"shown" if show else "hidden"} on {count} BN joints')
    return count


# OPERATIONS ===========================================================
# These work on the BN skeleton only (rt_constants.JOINTS_BN)

def _locked_channel(joints):
    '''
    The first locked rotate or jointOrient channel of a chain or its end
    joint, or None. Connections don't matter, since _apply_frames breaks
    them.

    Arguments
        joints (list): Chain joints, root first; None for no chain

    Return
        str or None: '<joint>.<channel>', the joint by its short name
    '''
    if not joints:
        return None
    ee = _find_end_joint(joints[-1])
    for jnt in list(joints) + ([ee] if ee else []):
        for attr in ('rotate', 'jointOrient'):
            for axis in 'XYZ':
                if cmds.getAttr(f'{jnt}.{attr}{axis}', lock=True):
                    return f'{rt_maya.leaf(jnt)}.{attr}{axis}'
    return None


def orient_chains(dry_run, skip=None, locked=None):
    '''
    Aim every BN chain down its length, without twist between its joints.

    Each joint is aimed down its own chain with one up reference, so the up
    axis doesn't twist from joint to joint. ORIENT_UP_MODE picks that
    reference (see aim_frames): 'cascade' takes the first joint's current
    up down the chain, keeping the roll it already has, and 'best-fit'
    takes the roll from the chain's bend plane instead. It works on every
    rig part, both sides. It skips chains with fewer than two joints, and,
    with a warning, chains with a joint that is locked against turning. To
    turn one chain onto another plane afterwards, use roll_chain.

    Arguments
        dry_run (bool): Only log the changes, and make none
        skip (set): Rig parts to leave alone this run
        locked (dict): Filled with {rigname: locked channel} for the chains
            skipped for one

    Return
        int: the joints re-oriented, or that would be in a dry run
    '''
    skip = skip or set()
    aim_axis = _cst('ORIENT_AIM_AXIS')
    up_axis = _cst('ORIENT_UP_AXIS')
    up_mode = _up_mode()
    mode = ' [dry-run]' if dry_run else ''
    count = 0
    for rigname in _active():
        joints = rt_constants.JOINTS_BN.get(rigname)
        if rigname in skip or not joints or len(joints) < 2:
            continue
        channel = _locked_channel(joints)
        if channel:
            logger.warning(f'Orient: {channel} is locked, so {rigname} was '
                           f'not oriented. Unlock it and run Setup again')
            if locked is not None:
                locked[rigname] = channel
            continue
        try:
            positions = [cmds.xform(j, q=True, ws=True, translation=True)
                         for j in joints]
            # Read the end joint before re-orienting its parent, which would
            # swing it (see _end_joint_position)
            ee_pos = _end_joint_position(joints[-1])
            # Cascade starts from the chain as it is now, so this has to be
            # read before _apply_frames rewrites it
            up_ref = _current_up(joints[0], up_axis) \
                if up_mode == 'cascade' else None
            frames = aim_frames(positions, aim_axis, up_axis, up_ref)
            logger.info(f'Orient{mode}: aim {rigname} ({len(joints)} jnts, '
                        f'{up_mode})')
            # Re-aiming a joint swings everything below it. This chain's
            # own joints keep their positions, since the frames are built
            # at them; a rig part under one of them has to be held in place
            held = [] if dry_run else _hold_world(_foreign_children(joints))
            count += _apply_frames(joints, frames, dry_run)
            # The end ('_ee_') joint isn't in the chain, so give it the
            # chain's final frame, or it keeps its old orientation
            _orient_end_joint(joints[-1], frames[-1], dry_run, position=ee_pos)
            _restore_world(held)
            if not dry_run:
                _report_twist(rigname, joints, positions, aim_axis, up_axis)
        except Exception as err:
            logger.error(f'Orient: aim failed on {rigname}: {err}')
    return count


def _report_twist(rigname, joints, positions, aim_axis, up_axis):
    '''
    Log a chain's planarity and the twist left at each joint, after orienting.

    Reads back each joint's actual world matrix, so it reports what the
    skeleton really ended up as (not what was intended). Twist is the roll
    of the up axis about the aim axis between consecutive joints; a clean
    aim-orient keeps it near zero. Planarity is the summed segment-normal
    length over the summed segment length: 0 for a planar chain, near 1 for
    a highly non-planar one. A non-planar chain cannot be fully twist-free
    about one plane normal, so residual twist is expected with a high value.
    '''
    idx = {'x': 0, 'y': 1, 'z': 2}
    ai, ui = idx.get(aim_axis, 0), idx.get(up_axis, 2)

    # Planarity, from the positions
    segs = [_sub(positions[i + 1], positions[i]) for i in range(len(positions) - 1)]
    seg_len = sum(_length(s) for s in segs) or 1.0
    normal = [0.0, 0.0, 0.0]
    for i in range(len(segs) - 1):
        normal = _add(normal, _cross(segs[i], segs[i + 1]))
    planarity = _length(normal) / (seg_len * seg_len)

    # The twist left, from the joints' actual world axes
    rows = []
    for j in joints:
        m = cmds.xform(j, q=True, ws=True, matrix=True)
        rows.append(([m[0], m[1], m[2]], [m[4], m[5], m[6]], [m[8], m[9], m[10]]))
    aims = [_norm(r[ai]) for r in rows]
    ups = [_norm(r[ui]) for r in rows]
    rolls = []
    for i in range(len(joints) - 1):
        a = aims[i]
        u0 = _norm(_sub(ups[i], _scale(a, _dot(ups[i], a))))
        u1 = _norm(_sub(ups[i + 1], _scale(a, _dot(ups[i + 1], a))))
        if _length(u0) > _EPS and _length(u1) > _EPS:
            rolls.append(math.degrees(math.acos(max(-1.0, min(1.0, _dot(u0, u1))))))
    total = sum(rolls)
    mx = max(rolls) if rolls else 0.0
    logger.info(f'Orient: {rigname} residual twist total={total:.1f} '
                f'max/seg={mx:.1f} deg, planarity={planarity:.3f} '
                f'(aim={aim_axis}, up={up_axis}, {len(rolls)} segs)')


def mirror_chains(dry_run, do_orient, do_positions, skip=None, locked=None):
    '''
    Reflect each L/R pair's BN chain across the symmetry plane.

    The target side gets the mirror of the source side, which
    rt_constants.MIRROR_SOURCE_SIDE picks. The flags turn on two separate
    effects:
        do_orient    reflect the source's orientation onto the target, so
                     the target's joints face as mirror images. Positions
                     stay. MIRROR_BEHAVIOR picks the roll of the mirrored
                     frames; see mirror_frames.
        do_positions reflect the source's positions onto the target, so
                     the target's joints sit at the exact mirror of the
                     source.

    The symmetry plane passes through the world origin, with MIRROR_AXIS as
    its normal ('x' is the YZ plane at x = 0). Orientation is copied as it
    is, so it doesn't remove twist; run orient_chains first for a clean
    source. Does nothing when RIGPARTS has no L/R pair. A target with a
    joint that is locked against turning is skipped, with a warning.

    Arguments
        dry_run (bool): Only log the changes, and make none
        do_orient (bool): Reflect orientation (MIRROR_ORIENT)
        do_positions (bool): Reflect positions (MIRROR_JOINTS)
        skip (set): Rig parts to leave alone this run
        locked (dict): As in orient_chains

    Return
        int: the joints changed, or that would be in a dry run
    '''
    skip = skip or set()
    axis = _cst('MIRROR_AXIS')
    aim_axis = _cst('ORIENT_AIM_AXIS')
    up_axis = _cst('ORIENT_UP_AXIS')
    behavior = _behavior()
    keep = {'x': 0, 'y': 1, 'z': 2}.get(str(axis).lower(), 0)
    mode = ' [dry-run]' if dry_run else ''
    what = '+'.join(w for w, on in (('orient', do_orient),
                                    ('positions', do_positions)) if on)
    # Behavior only shapes a reflected orientation, so log it only then
    if do_orient:
        what = f'{what} ({behavior})'
    # Pair over the active parts only. Excluding one side of a pair stops
    # the pair mirroring, since mirroring onto that side would move it
    pairs, _ = find_mirror_pairs(_active())
    if not pairs:
        logger.info(f'Mirror{mode}: no L/R pairs in RIGPARTS, skipping')
        return 0
    count = 0
    done = []
    # Parents first: mirroring positions moves joints, and a joint moves
    # its children with it, so a child placed on its mirror and then dragged
    # by its parent would need another whole run to settle
    for source, target in _hierarchy_order(pairs):
        if source in skip or target in skip:
            continue
        src = rt_constants.JOINTS_BN.get(source)
        tgt = rt_constants.JOINTS_BN.get(target)
        # Which side is missing decides what can be done about it, so say
        # which one rather than only the pair. _report_chain_gaps gives the
        # advice; this only records the skip
        if not src:
            logger.warning(f'Mirror: source {source} has no BN chain, so '
                           f'{target} was not mirrored')
            continue
        if not tgt:
            if dry_run and do_positions:
                logger.info(f'Mirror [dry-run]: {target} would be created '
                            f'from {source} and mirrored')
            else:
                logger.warning(f'Mirror: {target} has no BN chain to mirror '
                               f'{source} onto')
            continue
        if len(src) != len(tgt):
            logger.warning(f'Mirror: {source} ({len(src)}) and {target} '
                           f'({len(tgt)}) differ in joint count; mirroring '
                           f'the first {min(len(src), len(tgt))}')
        channel = _locked_channel(tgt)
        if channel:
            logger.warning(f'Mirror: {channel} is locked, so {source} was '
                           f'not mirrored onto {target}. Unlock it and run '
                           f'Setup again')
            if locked is not None:
                locked[target] = channel
            continue
        try:
            src_mats = [cmds.xform(j, q=True, ws=True, matrix=True)
                        for j in src]
            before = [cmds.xform(j, q=True, ws=True, matrix=True) for j in tgt]
            # Read the target's end joint before re-orienting its parent,
            # which would swing it (see _end_joint_position)
            tgt_ee_pos = _end_joint_position(tgt[-1])

            # Target orientation: the mirror of the source, or (orient off)
            # the target's own current orientation, kept unchanged.
            if do_orient:
                frames = mirror_frames(src_mats, axis, aim_axis, up_axis,
                                       behavior)
            else:
                frames = [_matrix_rows(m) for m in before]

            # Target positions: the reflected source positions, or (positions
            # off) None so _apply_frames keeps each joint where it is.
            positions = [_reflect([m[12], m[13], m[14]], keep)
                         for m in src_mats] if do_positions else None

            logger.debug(f'Mirror{mode}: {source} to {target} '
                         f'(axis={axis}, {what})')
            # Everything under this chain that isn't part of it stays where
            # it is: the mirror describes this part's joints, not the rig
            # parts that sit under them
            held = [] if dry_run else _hold_world(_foreign_children(tgt))
            count += _apply_frames(tgt, frames, dry_run, positions=positions)

            # End joint: orient to the chain's final frame. Move it to the
            # mirrored source-end position when positions are mirrored,
            # otherwise keep it where it started, never at the swung position
            ee_pos = tgt_ee_pos
            src_ee = _find_end_joint(src[-1])
            if do_positions and src_ee:
                sp = cmds.xform(src_ee, q=True, ws=True, translation=True)
                ee_pos = _reflect(sp, keep)
            # A source tip the target never had: _orient_end_joint only
            # aligns an end joint that exists, and only a chain built from
            # scratch gets one made for it, so a target that grew children
            # where the source has a tip would never get one
            if src_ee and not _find_end_joint(tgt[-1]):
                _mirror_end_joint(target, tgt[-1], src_ee, ee_pos, dry_run)
            _orient_end_joint(tgt[-1], frames[-1], dry_run, position=ee_pos)
            _restore_world(held)

            done.append(target)
            if not dry_run:
                _report_mirror_delta(target, tgt, before)
        except Exception as err:
            logger.error(f'Mirror: failed on {source} to {target}: {err}')
    if done:
        logger.info(f'Mirror{mode}: {len(done)} pair(s) {what} - '
                    f'{", ".join(done)}')
    return count


def _report_mirror_delta(rigname, joints, before_mats):
    '''
    Log how much a mirror changed the target chain.

    Both effects are reported, because each mirror flag moves only one of
    them: the angle each joint turned (MIRROR_ORIENT) and the world
    distance each joint moved (MIRROR_JOINTS). With only one, a mirror of
    positions alone would read '0 joints changed' and look skipped.

    A change near zero on an effect that is on is normal, and doesn't mean
    the chain was skipped: the target already matched the source's mirror,
    as on a skeleton that is already symmetric, or after orient. The
    'Mirror: <source> to <target>' line above it confirms the chain was
    processed.
    '''
    rot_deltas = []
    pos_deltas = []
    for jnt, m0 in zip(joints, before_mats):
        m1 = cmds.xform(jnt, q=True, ws=True, matrix=True)
        # relative rotation angle from the trace of R0^T * R1 (rows are axes)
        r0 = ([m0[0], m0[1], m0[2]], [m0[4], m0[5], m0[6]], [m0[8], m0[9], m0[10]])
        r1 = ([m1[0], m1[1], m1[2]], [m1[4], m1[5], m1[6]], [m1[8], m1[9], m1[10]])
        trace = sum(_dot(r0[k], r1[k]) for k in range(3))
        rot_deltas.append(
            math.degrees(math.acos(max(-1.0, min(1.0, (trace - 1.0) / 2.0)))))
        pos_deltas.append(_length(_sub([m1[12], m1[13], m1[14]],
                                       [m0[12], m0[13], m0[14]])))
    n = len(rot_deltas)
    rot_moved = sum(1 for d in rot_deltas if d > 0.5)
    pos_moved = sum(1 for d in pos_deltas if d > 1e-4)
    rot_max = max(rot_deltas) if rot_deltas else 0.0
    pos_max = max(pos_deltas) if pos_deltas else 0.0
    line = (f'Mirror: {rigname} re-oriented {rot_moved}/{n} joints '
            f'(max {rot_max:.1f} deg), moved {pos_moved}/{n} joints '
            f'(max {pos_max:.4f} units)')
    # A pair that already matched its mirror is the ordinary case on a
    # re-run, and saying so once per part buries the ones that moved.
    if rot_moved or pos_moved:
        logger.info(line)
    else:
        logger.debug(line)


# CREATION =============================================================

def create_missing_chains(dry_run, detected=None, skip=None):
    '''
    Build the BN chain for any mirror target that has none (MIRROR_JOINTS).

    A listed rig part without joints, such as 'L_fintail', gets a full
    chain mirrored from 'R_fintail', end joint included. Only Mirror Joints
    can do this, because the source gives it positions. The other steps
    warn about the missing chain (_report_chain_gaps).

    A source-side part whose partner isn't in RIGPARTS implies it
    (_implied_mirror_pairs): listing 'L_leg' is enough to have 'R_leg'
    built. The name is added to RIGPARTS once the chain exists, so every
    later step sees an ordinary rig part.

    The new joints get the mirrored orientation too, so the chain is usable
    with Mirror Orient off. Pairs come from the included parts only. A pair
    whose source side is missing is left alone, since mirroring the other
    way would overwrite the side the artist made.

    Arguments
        dry_run (bool): Only log what would be created, and create nothing
        detected (set): Rig parts whose chain this run detected. JOINTS_BN
            is never cleared, so an entry an earlier run left for a chain
            deleted since would read as present and stop the creation.
            None trusts JOINTS_BN
        skip (set): Rig parts to leave alone this run. A part whose own
            name finds two chains can't be a source either

    Return
        list: the target rig parts whose chain was created, empty on a dry
            run. rt_constants.JOINTS_BN is updated for each, and an implied
            target is added to rt_constants.RIGPARTS
    '''
    if detected is None:
        detected = set(rt_constants.JOINTS_BN)
    skip = skip or set()
    pairs, _ = find_mirror_pairs(_active())
    implied = _implied_mirror_pairs(detected)
    # Look in the scene for what already exists. Detection only looks for
    # the parts RIGPARTS lists, and an implied target isn't one yet, so it
    # would read as missing on every run and be created again
    in_scene = set(rt_cleanup.bn_start_candidates())
    created, adopted = [], []
    for source, target in _hierarchy_order(pairs + implied):
        if source not in detected or source in skip or target in skip:
            continue
        if target in detected or target in in_scene:
            # Nothing to create, but an implied target still has to be on
            # the roster, or it is never paired and never mirrored
            if _adopt_existing_target(target, source, dry_run):
                adopted.append(target)
            continue
        src = rt_constants.JOINTS_BN.get(source)
        if not src:
            continue
        # Found before anything is built: a chain that can't go under its
        # own side isn't built at all. Putting it under the source's parent
        # would put left joints on the right side of the rig, which is
        # worse than the missing chain
        parent, note = _counterpart_parent(src[0])
        if note:
            logger.warning(f'Mirror: {target} was not created - it belongs '
                           f'under the mirror of {rt_maya.leaf(src[0])}\'s '
                           f'parent, but {note}. Create or mirror that '
                           f'parent first, then run Setup again.')
            continue
        if dry_run:
            listed = '' if (source, target) not in implied \
                else f', and listed as a rig part alongside {source}'
            logger.info(f'Mirror [dry-run]: would create {target} '
                        f'({len(src)} joints) mirrored from {source}{listed}')
            continue
        try:
            chain = _build_mirror_chain(src, target, parent)
        except Exception as err:
            logger.error(f'Mirror: could not create {target} from '
                         f'{source}: {err}')
            continue
        rt_constants.JOINTS_BN[target] = chain
        created.append(target)
        # Only now, with joints in the scene for it: a name added before a
        # failed build would leave RIGPARTS listing a chain that isn't there
        # Beside its source, not at the end: RIGPARTS order is the cog's
        # channel-box order
        if rt_cache.add_part(target, anchor=source):
            logger.info(f'Mirror: added {target} to RIGPARTS (implied by '
                        f'{source} with Mirror Joints on)')
        logger.info(f'Mirror: created {target} ({len(chain)} joints) '
                    f'mirrored from {source}')
    if adopted:
        mode = ' [dry-run]' if dry_run else ''
        logger.info(f'Mirror{mode}: paired {len(adopted)} rig part(s) whose '
                    f'chain the scene already holds - {", ".join(adopted)}')
    return created


def _adopt_existing_target(target, source, dry_run):
    '''
    List a mirror target whose chain is already in the scene.

    Pairing reads the roster. A target that already exists but isn't listed
    would never be paired, and so never mirrored.

    The roster is state that outlives the run and is written back to the
    config, so a preview must not touch it either.

    Return
        bool: True when the roster gained the name.
    '''
    if target in rt_constants.RIGPARTS:
        return False
    # Adopted even in a preview. Without the name there are no L/R pairs, and
    # the dry run would report nothing about the mirror. setup_tails puts the
    # roster back afterwards.
    rt_cache.add_part(target, anchor=source)
    mode = ' [dry-run]' if dry_run else ''
    would = 'would be added to' if dry_run else 'added to'
    logger.debug(f'Mirror{mode}: {target} {would} RIGPARTS (implied by '
                 f'{source}; its chain is already in the scene, so it is '
                 'paired rather than created)')
    return True


def supersede_mismatched_subtrees(dry_run, skip=None):
    '''
    Mark a target side that doesn't have the source side's shape, so the
    mirror is built again instead of reconciled joint by joint.

    Reconciliation moves a chain to where its mirror belongs, which repairs
    a target whose joints match the source's. It can't repair one whose
    names match different joints. An example is a side renamed on the
    source only, where 'L_finridge' is the mirror of 'R_fin' and every
    pairing is off by one. Names are the only match this tool has, so the
    shape of the two subtrees is compared to catch that.

    The shape is the set of (rig part, its parent's rig part), with the
    side token dropped so the two sides can be compared. Any difference
    supersedes: the whole target subtree is marked '<name>_delN', and
    create_missing_chains rebuilds it from the source, so the names come
    from the source and are right.

    This happens only when every rig part of the source subtree is in
    RIGPARTS. A part that isn't listed is never created, so with some parts
    missing a side would be marked and only half of it rebuilt. The
    missing names are reported instead.

    Nothing is deleted, and the old joints keep whatever is connected to
    them. A rebuilt side is a new set of joints, so skin, constraints and
    animation stay on the marked ones, to transfer or discard by hand.

    Arguments
        dry_run (bool): only log what would be superseded, mark nothing.
        skip (set): rignames to leave alone this run.

    Return
        dict: {'superseded': [rigname, ...], 'marked': [(rename), ...]}
    '''
    skip = skip or set()
    held_back = set(rt_cache.excluded_parts()) | skip
    active = set(_active())
    mode = ' [dry-run]' if dry_run else ''
    joints = [j for j in cmds.ls(type='joint', long=True) or []
              if not _pending(j)]
    candidates = _live_chains()
    superseded, marked = [], []

    for source_root, target_root in _mirror_subtree_roots(candidates):
        src_parts = _subtree_parts(source_root, joints)
        tgt_parts = _subtree_parts(target_root, joints)
        if held_back & (src_parts | tgt_parts):
            continue
        if _subtree_signature(source_root, joints) == \
                _subtree_signature(target_root, joints):
            continue
        # A side whose parts are all there, joint for joint, isn't rebuilt.
        # Reconciliation puts each chain under the parent the mirror gives
        # it, and Mirror Joints moves it onto the mirrored position.
        # Together they repair a shape whose chains are only under the wrong
        # parents. A rebuild is for a target with joints that match nothing
        if not _joint_counts_differ(source_root, target_root, joints):
            logger.debug(
                f'Mirror: {rt_maya.leaf(target_root)} is shaped differently '
                f'from {rt_maya.leaf(source_root)} but has a joint for each '
                'of its own, so it is reconciled rather than rebuilt')
            continue

        unlisted = sorted(p for p in src_parts if p not in active)
        if unlisted:
            # Not something to fix. A part is left out of RIGPARTS to keep
            # Setup away from a chain that is already rigged, and a rebuild
            # would replace it with the rest of the subtree. Reconciliation
            # still puts those chains under the right parent
            logger.info(
                f'Mirror: {rt_maya.leaf(target_root)} is shaped differently '
                f'from {rt_maya.leaf(source_root)}, but rebuilding it would '
                f'take {", ".join(unlisted)} with it, which '
                f'{"is" if len(unlisted) == 1 else "are"} not Setup\'s to '
                'replace. Reconciling the hierarchy instead.')
            continue

        doomed = _chain_from(target_root, None, joints)
        reason = f'superseded by a fresh mirror of {rt_maya.leaf(source_root)}'
        logger.warning(
            f'Mirror{mode}: {rt_maya.leaf(target_root)} does not have '
            f'{rt_maya.leaf(source_root)}\'s shape, so its {len(doomed)} '
            f'joint(s) are superseded and the side is rebuilt from '
            f'{", ".join(sorted(src_parts))}. Skin, constraints and '
            'animation stay on the marked joints.')
        for node in sorted(doomed, key=lambda p: -p.count('|')):
            if dry_run:
                marked.append((rt_maya.leaf(node),
                               _stray_name(rt_maya.leaf(node)), reason, node))
                continue
            done = _mark_one(node, reason)
            if done:
                marked.append(done)
        superseded.extend(sorted(tgt_parts))
    return {'superseded': superseded, 'marked': marked}


def _joint_counts_differ(source_root, target_root, joints):
    '''
    Whether the two sides have a different number of joints for a rig
    part, counting each side's parts by their name without the side.

    No reparenting or mirroring can settle that: a chain with nothing on
    the other side to match, joint for joint, has to be built rather than
    moved.
    '''
    def census(root):
        counts = {}
        for node in joints:
            if node != root and not node.startswith(f'{root}|'):
                continue
            # An '_ee_' isn't part of the chain. Counting it would rebuild a
            # side that only lacks its end joint, which the mirror can add
            # by itself
            if rt_maya.is_end_joint(node):
                continue
            rigname = rt_naming.get_rigname(rt_maya.leaf(node),
                                            rt_constants.JOINT)
            if rigname:
                key = _sideless(rigname)
                counts[key] = counts.get(key, 0) + 1
        return counts
    return census(source_root) != census(target_root)


def _mirror_subtree_roots(candidates):
    '''
    Source-side chains that top a mirrored subtree, paired with the target
    chain they are mirrored onto.

    A subtree root is a source-side chain whose parent isn't itself part of
    the same side's subtree, so one root stands for a whole wing rather
    than each of its chains counting as a root of its own.

    Return
        list: [(source root path, target root path), ...]
    '''
    source_side = str(_cst('MIRROR_SOURCE_SIDE')).upper()
    roots = []
    for rigname, starts in candidates.items():
        if len(starts) != 1 or _side_of(rigname) != source_side:
            continue
        start = starts[0]
        parent = _parent_of(start)
        parent_rig = rt_naming.get_rigname(rt_maya.leaf(parent),
                                           rt_constants.JOINT) if parent else None
        if parent_rig and _side_of(parent_rig) == source_side:
            continue
        target = _swap_side(rt_maya.leaf(start))
        found = cmds.ls(target, long=True) or []
        if len(found) == 1:
            roots.append((start, found[0]))
    return roots


def _subtree_parts(root, joints):
    '''Every rig part that a joint at or under root belongs to.'''
    parts = set()
    for node in joints:
        if node != root and not node.startswith(f'{root}|'):
            continue
        rigname = rt_naming.get_rigname(rt_maya.leaf(node),
                                        rt_constants.JOINT)
        if rigname:
            parts.add(rigname)
    return parts


def _subtree_signature(root, joints):
    '''
    A subtree's shape as (rig part, parent rig part) pairs with the side
    token dropped, so the two sides are described in the same terms.

    The joints of one rig part make one entry, so a chain's length isn't
    part of the shape. The mirror takes that from the source, and a target
    one joint short is reconciled, not rebuilt.
    '''
    signature = set()
    for node in joints:
        if node != root and not node.startswith(f'{root}|'):
            continue
        rigname = rt_naming.get_rigname(rt_maya.leaf(node),
                                        rt_constants.JOINT)
        if not rigname:
            continue
        parent = _parent_of(node)
        parent_rig = rt_naming.get_rigname(rt_maya.leaf(parent),
                                           rt_constants.JOINT) if parent else None
        if parent_rig == rigname:
            continue
        signature.add((_sideless(rigname), _sideless(parent_rig)))
    return signature


def _sideless(rigname):
    '''A rig part name without its side token, so 'L_fin' and 'R_fin' match.'''
    match = _SIDE_RE.match(rigname) if rigname else None
    return match.group(2) if match else rigname


def _hierarchy_order(pairs):
    '''
    Order pairs so a chain is dealt with before anything under it.

    Creation needs it because a created chain goes under the mirror of the
    source's parent, which has to exist first. 'L_rear_wing' and 'L_rear_eye'
    under 'L_leg' are refused if 'R_leg' isn't there yet.

    Mirroring needs it because moving a joint also moves its children. A
    child placed first would be dragged off its position by its parent, and
    would only come right on a second run.

    The order comes from the source side's own shape, shallower roots first
    and siblings in the order they have under their parent. RIGPARTS order
    would only be right by luck.

    Arguments
        pairs (list): [(source_rigname, target_rigname), ...]

    Return
        list: the same pairs, parents before children
    '''
    def where(pair):
        joints = rt_constants.JOINTS_BN.get(pair[0]) or []
        # A pair with no chain is skipped anyway; sort it last rather than
        # let it take depth 0 and go first
        if not joints:
            return (1 << 30, 0)
        return (joints[0].count('|'), _sibling_index(joints[0]))
    return sorted(pairs, key=where)


def _sibling_index(joint):
    '''
    Where a joint sits among its parent's joint children, for ordering the
    created chains the way the source side is ordered.

    Arguments
        joint (str): Joint DAG path

    Return
        int: its position under its parent, 0 when it has no joint parent
    '''
    parents = cmds.listRelatives(joint, parent=True, typ='joint',
                                 fullPath=True) or []
    if not parents:
        return 0
    kids = cmds.listRelatives(parents[0], children=True, typ='joint',
                              fullPath=True) or []
    return kids.index(joint) if joint in kids else 0


def _implied_mirror_pairs(detected):
    '''
    Pairs for source-side parts whose partner isn't in RIGPARTS.

    find_mirror_pairs returns the pairs RIGPARTS lists; this adds the ones
    it implies. A part on the mirror source side that has a chain, and
    whose other-side name no rig part has, implies its own target: 'L_leg'
    with MIRROR_SOURCE_SIDE 'L' implies 'R_leg'. It only ever adds the
    target side, so the side the artist made is never written to.

    The side letter is swapped in place, so a lowercase 'l_leg' implies
    'r_leg' rather than bringing a second convention into RIGPARTS.

    Arguments
        detected (set): Rig parts whose chain this run detected

    Return
        list: [(source_rigname, target_rigname), ...] in RIGPARTS order
    '''
    source_side = str(_cst('MIRROR_SOURCE_SIDE')).upper()
    known = {rp.upper() for rp in rt_constants.RIGPARTS}
    pairs = []
    for rp in _active():
        m = _SIDE_RE.match(rp)
        if not m or m.group(1).upper() != source_side or rp not in detected:
            continue
        letter = 'R' if source_side == 'L' else 'L'
        # Keep the source's own case, so 'l_leg' implies 'r_leg'.
        if m.group(1).islower():
            letter = letter.lower()
        target = f'{letter}_{m.group(2)}'
        if target.upper() in known:
            continue
        pairs.append((rp, target))
    return pairs


def _build_mirror_chain(src_joints, target, parent):
    '''
    Create one chain as the mirror of another and return its joints.

    Joints are named from the naming template under the target rigname,
    each with its source joint's own index, so the two sides are numbered
    alike, also when the source has no index. _mirror_index says what
    numbering an unnumbered source would cost.

    Positions and orientations are the reflected source's, written by the
    same _apply_frames the batch mirror uses.

    Every name is checked before the first joint is made. Maya adds digits
    to a name that is taken, and 'BN_L_wing_jnt1' matches no naming
    template. The part would read as still missing, and every run would
    leave another copy. Refusing leaves the scene as it was.

    Arguments
        src_joints (list): The source chain's joints, root first
        target (str): Rig part name for the new chain
        parent (str): Node to put the chain under, or None for the world
            root. The caller finds it, and refuses the whole chain rather
            than let it land on the source side

    Return
        list: the new chain's joints as full DAG paths, root first

    Raises
        RuntimeError: a name the chain needs is already taken
    '''
    axis = _cst('MIRROR_AXIS')
    keep = {'x': 0, 'y': 1, 'z': 2}.get(str(axis).lower(), 0)
    src_mats = [cmds.xform(j, q=True, ws=True, matrix=True) for j in src_joints]
    positions = [_reflect([m[12], m[13], m[14]], keep) for m in src_mats]
    frames = mirror_frames(src_mats, axis, _cst('ORIENT_AIM_AXIS'),
                           _cst('ORIENT_UP_AXIS'))

    names = [rt_naming.fstr(target, rt_constants.JOINT, rt_constants.TYPE_BN,
                            _mirror_index(src_jnt, i))
             for i, src_jnt in enumerate(src_joints)]
    src_ee = _find_end_joint(src_joints[-1])
    if src_ee:
        names.append(rt_naming.fstr(target, rt_constants.JOINT,
                                    rt_constants.TYPE_BN, 'ee'))
    taken = [n for n in names if cmds.objExists(n)]
    if taken:
        raise RuntimeError(
            f'{len(taken)} of its joint names already exist in the scene '
            f'({", ".join(taken[:3])}). Rename or delete them, or exclude '
            f'{target} - creating it now would leave uniquified copies '
            'nothing can see.')

    chain = []
    for src_jnt, name in zip(src_joints, names):
        jnt = _create_joint(name, parent)
        _copy_joint_attrs(src_jnt, jnt)
        chain.append(jnt)
        parent = jnt
    _apply_frames(chain, frames, dry_run=False, positions=positions)

    # The '_ee_' joint isn't in the chain, so it is created and placed here
    # rather than by _apply_frames
    if src_ee:
        ee = _create_joint(names[-1], chain[-1])
        _copy_joint_attrs(src_ee, ee)
        ee_pos = _reflect(cmds.xform(src_ee, q=True, ws=True,
                                     translation=True), keep)
        _orient_end_joint(chain[-1], frames[-1], False, position=ee_pos)
    return chain


def _mirror_index(src_jnt, position):
    '''
    The index a created joint gets, from the source joint's own.

    The two sides must have the same name except for the side token, so the
    source's index is used as it is, also when there is none. A one-joint
    chain is often unnumbered. If the mirror of 'BN_L_leg_jnt' became
    'BN_R_leg_00_jnt', the lookup for 'BN_R_leg_jnt' would miss it, and
    every chain under that joint would be refused.

    Arguments
        src_jnt (str): The source joint being mirrored
        position (int): Its position in the chain, the numbering to fall
            back on

    Return
        int or str: the index for rt_naming.fstr; '' for an unnumbered
            joint, which fstr leaves out of the name
    '''
    index = rt_naming.get_index_from_name(src_jnt)
    if index is None:
        return ''
    if index == 'ee':
        # get_joint_chain stops at an '_ee_', so one inside the chain is a
        # stray name rather than an end joint: number it by position rather
        # than make a second '_ee_' for the target
        return position
    return index


def _counterpart_parent(src_root):
    '''
    The other-side node a mirrored chain belongs under, when exactly one
    can be found.

    A parent whose name has a side token ('L'/'R') gives its other-side
    partner, so a chain parented under an arm joint lands under the other
    arm. A center or unsided parent is shared by both sides and comes back
    as itself, which covers the usual case of both tails under the same
    body joint.

    The source's own parent is never used instead. It is on the wrong side,
    and the joints would be in the right place but follow that side. A chain
    that cannot be placed on its own side is not created and not moved, only
    reported.

    Arguments
        src_root (str): The source chain's root joint

    Return
        tuple: (parent DAG path or None, note). None means the world root
            when the note is empty, and a partner that can't be found when
            it isn't, so the two cases can be told apart
    '''
    parent = _parent_of(src_root)
    if not parent:
        return None, ''
    counterpart = _swap_side(rt_maya.leaf(parent))
    if counterpart == rt_maya.leaf(parent):
        return parent, ''
    found = [f for f in cmds.ls(counterpart, long=True) or []
             if not _pending(f)]
    if len(found) == 1:
        return found[0], ''
    if len(found) > 1:
        return None, f"{len(found)} nodes are named '{counterpart}'"
    return None, f"there is no '{counterpart}'"


def _pending(node):
    '''
    Whether a preview has already counted this joint as a stray, so the
    stages after marking read the scene the real run would see.
    '''
    return node in _PENDING_MARKS


def _live_chains():
    '''
    The scene's chain starts, less anything a preview would have marked.

    Every stage after marking has to see the scene as the real run does,
    without the chains that were marked.

    Return
        dict: {rigname: [chain start path, ...]}
    '''
    live = {}
    for rigname, paths in rt_cleanup.bn_start_candidates().items():
        kept = [p for p in paths if not _pending(p)]
        if kept:
            live[rigname] = kept
    return live


def _parent_of(node):
    '''A node's parent as a full DAG path, or None at the world root.'''
    return (cmds.listRelatives(node, parent=True, fullPath=True) or [None])[0]


def _swap_side(name):
    '''Swap the single-letter L/R side tokens in a name split at underscores.'''
    swap = {'L': 'R', 'R': 'L', 'l': 'r', 'r': 'l'}
    return '_'.join(swap.get(p, p) if len(p) == 1 else p
                    for p in name.split('_'))


def _create_joint(name, parent=None):
    '''
    Create a joint under parent and return its full DAG path.

    It is created already parented, and the path is built from the name
    Maya actually used. cmds.createNode returns a short name, which can't
    be used while the scene has another joint of that name, and a clash
    under one parent gets made unique anyway.
    '''
    made = cmds.createNode('joint', name=name, parent=parent) if parent \
        else cmds.createNode('joint', name=name)
    leaf = rt_maya.leaf(made)
    if not parent:
        return f'|{leaf}'
    return f'{(cmds.ls(parent, long=True) or [parent])[0]}|{leaf}'


def _copy_joint_attrs(src, dst):
    '''
    Copy the channels the rest of the pipeline reads onto a new joint, so a
    created chain matches the one it mirrors. The radius is only for
    display, but a new joint draws at Maya's default 1.0 and swamps the
    chain.
    '''
    for attr in ('rotateOrder', 'preferredAngleX', 'preferredAngleY',
                 'preferredAngleZ', 'radius'):
        try:
            cmds.setAttr(f'{dst}.{attr}', cmds.getAttr(f'{src}.{attr}'))
        except (RuntimeError, ValueError) as err:
            logger.debug(f'Setup: could not copy {attr} {src} to {dst}: {err}')


def reconcile_chain_structure(dry_run, skip=None):
    '''
    Put each mirror target's chain where the mirror of its source says it
    belongs (MIRROR_JOINTS).

    Mirroring writes world matrices, so a target chain under the wrong
    parent still gets every joint in the right place, but deforms with that
    parent. This moves the target's root under the partner of the source
    root's parent.

    Only that root is moved, and everything below it goes along. A nested
    rig part therefore stays attached, and is reconciled on its own turn
    against its own source.

    Nothing is deleted. A target whose mirrored parent can't be found as
    exactly one node is left where it is and reported. The source side's
    own parent would be worse than the one the chain has.

    Arguments
        dry_run (bool): Only log the moves, and reparent nothing
        skip (set): Rig parts to leave alone, ambiguous ones among them

    Return
        dict: {'reparented': [rigname, ...], 'unresolved': [rigname, ...]}
    '''
    skip = skip or set()
    mode = ' [dry-run]' if dry_run else ''
    reparented, unresolved = [], []
    for source, target, src_start, tgt_start in _scene_mirror_pairs(skip):
        # Looked up again for each pair: an earlier move in this pass
        # changes the stored path of everything under it
        src_root = _live_path(src_start)
        tgt_root = _live_path(tgt_start)
        if not src_root or not tgt_root:
            continue

        want, note = _counterpart_parent(src_root)
        have = _parent_of(tgt_root)
        if note:
            logger.warning(f'Mirror: {target} belongs under the mirror of '
                           f"{rt_maya.leaf(src_root)}'s parent, but {note}. "
                           f'Leaving it under {have}. Mirror or create that '
                           'parent first, then run Setup again.')
            unresolved.append(target)
            continue
        if want == have:
            continue
        if want and (want == tgt_root or want.startswith(f'{tgt_root}|')):
            logger.warning(f'Mirror: {target} cannot hang under {want}, '
                           f'which is inside its own chain. Leaving it '
                           f'under {have}.')
            unresolved.append(target)
            continue

        logger.info(f'Mirror{mode}: reparent {target} from {have} to {want}')
        if dry_run:
            reparented.append(target)
            continue
        try:
            _reparent(tgt_root, want)
        except Exception as err:
            logger.error(f'Mirror: could not reparent {target} under '
                         f'{want}: {err}')
            unresolved.append(target)
            continue
        reparented.append(target)
    return {'reparented': reparented, 'unresolved': unresolved}


def _scene_mirror_pairs(skip=None):
    '''
    L/R pairs read from the scene rather than from RIGPARTS.

    RIGPARTS lists the parts Setup may rewrite. A chain under one that
    moves has to move too, listed or not. An unlisted L_fintail under a fin
    that is reparented would otherwise be left behind. Listing it only for
    that would let the orient and mirror passes change a tail that is
    already rigged.

    An excluded part is still excluded. Only a pair where each side finds
    exactly one chain is offered, so nothing is taken from an ambiguity.

    Arguments
        skip (set): Rig parts to leave alone this run

    Return
        list: [(source, target, source root path, target root path), ...]
    '''
    held_back = set(rt_cache.excluded_parts()) | (skip or set())
    source_side = str(_cst('MIRROR_SOURCE_SIDE')).upper()
    candidates = _live_chains()
    pairs = []
    for rigname, starts in candidates.items():
        match = _SIDE_RE.match(rigname or '')
        if not match or len(starts) != 1:
            continue
        if match.group(1).upper() != source_side or rigname in held_back:
            continue
        letter = 'L' if source_side == 'R' else 'R'
        if match.group(1).islower():
            letter = letter.lower()
        target = f'{letter}_{match.group(2)}'
        target_starts = candidates.get(target) or []
        if target in held_back or len(target_starts) != 1:
            continue
        pairs.append((rigname, target, starts[0], target_starts[0]))
    return pairs


def _foreign_children(chain):
    '''
    Joint children of a chain that aren't part of it.

    Moving or re-aiming a joint also moves everything below it. A part Setup
    owns is put back on its own turn, since parents go first. One it does
    not own, such as an already-rigged tail under a fin, would stay moved.

    The '_ee_' is left out, because _orient_end_joint places it.

    Arguments
        chain (list): The chain being rewritten, as full DAG paths

    Return
        list: DAG paths of the joints under it that belong to something
            else
    '''
    own = set(chain)
    foreign = []
    for jnt in chain:
        for child in cmds.listRelatives(jnt, typ='joint', children=True,
                                        fullPath=True) or []:
            if child not in own and not rt_maya.is_end_joint(child):
                foreign.append(child)
    return foreign


def _hold_world(nodes):
    '''
    The world matrices to put back after a move that shouldn't have moved
    these nodes with it.
    '''
    return [(n, cmds.xform(n, q=True, ws=True, matrix=True)) for n in nodes]


def _restore_world(held):
    '''
    Put each node back on the world matrix it was holding.

    Each node is tried on its own: one child that can't be placed mustn't
    cost the rest of them their positions.
    '''
    for node, matrix in held:
        try:
            cmds.xform(node, ws=True, matrix=matrix)
        except (RuntimeError, ValueError) as err:
            logger.warning(f'Setup: could not hold {rt_maya.leaf(node)} '
                           f'where it was: {err}')


def _reparent(node, parent):
    '''
    Move a joint under a new parent without moving it in world.

    Maya compensates for the new parent only when it can write the joint's
    transform. A BN joint of a built rig is driven through the
    offsetParentMatrix network, so it would jump to its new parent's origin.

    The drivers are taken off first, as in _apply_frames, and the world
    matrix is put back afterwards. The build rebuilds the network. The
    outgoing worldMatrix that feeds a skinCluster is left alone.
    '''
    world = cmds.xform(node, q=True, ws=True, matrix=True)
    rt_maya.disconnect_all(node, source=True, destination=False)
    rt_maya.reset_opm(node)
    if parent:
        cmds.parent(node, parent)
    else:
        cmds.parent(node, world=True)
    live = _live_path(node) or node
    cmds.xform(live, ws=True, matrix=world)


def _live_path(node):
    '''
    Look up again a DAG path that an earlier reparent in the same pass may
    have changed.

    Chains are stored as full paths, so moving one chain rewrites the path
    of every chain under it. Ambiguous rig parts are held back before this
    runs, which is what makes a chain root's leaf name enough to find it
    again.

    Return
        str or None: the current full path, or None when the name isn't
            exactly one node
    '''
    found = cmds.ls(node, long=True) or []
    if len(found) == 1:
        return found[0]
    found = cmds.ls(rt_maya.leaf(node), long=True) or []
    return found[0] if len(found) == 1 else None


def mark_stray_nodes(dry_run, skip=None):
    '''
    Rename joints no rig part can own to '<name>_delN'.

    These kinds are marked:

        UNIQUIFIED  Maya adds digits to a name that is taken, so a second
            'BN_L_wing_base_jnt' becomes 'BN_L_wing_base_jnt1'. That is
            outside the naming template, and detection cannot see it.
        CROSS-SIDE  a chain of one side with an ancestor of the other, such
            as 'BN_L_finridge_jnt' under 'BN_R_fin_jnt'.
        MISPLACED   one of several chains of one name, when the mirror shows
            which one is in the right place (_misplaced_duplicates).
        SPARE TIP   an '_ee_' joint that the source side doesn't have.

    The header says why they are renamed and not deleted.

    Only the active parts count, so an excluded part's joints are left
    alone like the rest of its skeleton.

    Arguments
        dry_run (bool): Only log the renames, and rename nothing
        skip (set): Rig parts to leave alone this run

    Return
        list: [(old leaf, new leaf, reason), ...] for each joint renamed
    '''
    mode = ' [dry-run]' if dry_run else ''
    strays = _stray_joints(skip)
    marked = []
    # Deepest first: renaming a parent changes the paths below it, and the
    # deeper entries of this scan would go stale
    for node in sorted(strays, key=lambda p: -p.count('|')):
        reason = strays[node]
        old = rt_maya.leaf(node)
        # Why each one was picked is the detail; the summary below is what
        # the run reports
        logger.debug(f'Setup{mode}: {old} is {reason}, marking it '
                     f'{_stray_name(old)}')
        if dry_run:
            marked.append((old, _stray_name(old), reason, node))
            continue
        done = _mark_one(node, reason)
        if done:
            marked.append(done)
    if marked:
        names = ', '.join(new for _, new, _, _ in marked[:6])
        if len(marked) > 6:
            names += f', and {len(marked) - 6} more'
        did = 'would mark' if dry_run else 'marked'
        logger.warning(
            f'Setup{mode}: {did} {len(marked)} joint(s) no rig part can own '
            f"- {names}. They are in '{REVIEW_SET}'; nothing was deleted, so "
            'check them and delete them yourself. Raise the log level for '
            'why each was picked.')
    return marked


def _stray_joints(skip=None):
    '''
    Joints that have a rig part's name, but that no rig part can own.

    One scene scan covers every rig part, and each node comes back with
    the reason it was picked, so the caller can report it without
    measuring twice.

    Arguments
        skip (set): Rig parts to leave alone this run

    Return
        dict: {joint DAG path: reason}
    '''
    # Held back by name, not by RIGPARTS. An unlisted 'BN_L_fin_jnt' that
    # matches two nodes stops L_finridge reconciling just as a listed one
    # does. Only an excluded part is off limits
    held_back = set(rt_cache.excluded_parts()) | (skip or set())
    reasons = {}
    joints = [j for j in cmds.ls(type='joint', long=True) or []
              if not _pending(j)]
    # Reading a name is a regex match, and the ancestor walk below asks
    # about the same names for every joint of a chain, so keep one result
    # per name
    resolved = {}

    def rigname_of(name):
        if name not in resolved:
            resolved[name] = rt_naming.get_rigname(name, rt_constants.JOINT)
        return resolved[name]

    for node in joints:
        leaf = rt_maya.leaf(node)
        # Setup works on the BN skeleton and nothing else. An FK or IK
        # joint belongs to the build, which rebuilds it, and renaming one
        # takes a node away from a rig that is still connected to it
        if rt_constants.TYPE_BN not in leaf:
            continue
        rigname = rigname_of(leaf)
        if not rigname:
            # Only a name the convention would otherwise have accepted:
            # anything else in the scene is somebody else's node.
            base = leaf.rstrip('0123456789')
            owner = rigname_of(base) if base != leaf else None
            if owner and owner not in held_back:
                reasons[node] = (f"'{base}' with Maya's uniquifying suffix, "
                                 'which no naming template matches')
            continue
        if rigname in held_back:
            continue
        side = _side_of(rigname)
        if not side:
            continue
        # A tip the source side doesn't have, left from when the chain had
        # no child chain
        if rt_maya.is_end_joint(node) and _source_lacks_end_joint(rigname):
            reasons[node] = (f'an end joint for {rigname}, where its mirror '
                             'source keeps none')
            continue
        for ancestor in node.split('|')[1:-1]:
            other = _side_of(rigname_of(ancestor))
            if other and other != side:
                reasons[node] = (f'a {side} joint hanging under {ancestor} '
                                 f'on the {other} side')
                break
    reasons.update(_misplaced_duplicates(held_back, reasons, joints))
    return reasons


def _misplaced_duplicates(held_back, already, joints):
    '''
    Of several chains with one rig part name, the ones that aren't where
    that part's mirror says it belongs.

    Setup doesn't choose between two chains of one name, unless the source
    side settles it. The source says which parent the target belongs under.
    If exactly one candidate is there, the others are misplaced.

    Nothing is marked without a source side to compare with, when the
    mirrored parent can't be resolved, or when several candidates are placed
    equally well. The whole chain is marked, because with only the root
    renamed the next joint would read as a new start.

    Arguments
        held_back (set): Rig parts to leave alone
        already (dict): Nodes another rule has claimed
        joints (list): Every joint in the scene, as full paths

    Return
        dict: {joint DAG path: reason}
    '''
    reasons = {}
    candidates = _live_chains()
    for rigname, starts in candidates.items():
        if len(starts) < 2 or rigname in held_back:
            continue
        source = _mirror_source_root(rigname, candidates)
        if not source:
            continue
        want, note = _counterpart_parent(source)
        if note or not want:
            continue
        placed = [s for s in starts if _parent_of(s) == want]
        if len(placed) != 1:
            continue
        for start in starts:
            if start in placed:
                continue
            for node in _chain_from(start, rigname, joints):
                if node not in already:
                    reasons[node] = (
                        f'a second {rigname} chain, not under '
                        f'{rt_maya.leaf(want)} where the mirror of '
                        f'{rt_maya.leaf(source)} puts it')
    return reasons


def _mirror_source_root(rigname, candidates):
    '''
    The root of the chain a rig part mirrors from, taken from the scene
    rather than from RIGPARTS.

    find_mirror_pairs reads RIGPARTS, and this part may not be in it. Only
    the target side gets a result, and only when the source is one chain.

    Arguments
        rigname (str): The rig part to find a source for
        candidates (dict): {rigname: [chain start path, ...]} for the scene

    Return
        str or None: the source chain's root joint
    '''
    side = _side_of(rigname)
    source_side = str(_cst('MIRROR_SOURCE_SIDE')).upper()
    if not side or side == source_side:
        return None
    match = _SIDE_RE.match(rigname)
    letter = source_side.lower() if match.group(1).islower() else source_side
    starts = candidates.get(f'{letter}_{match.group(2)}') or []
    return starts[0] if len(starts) == 1 else None


def _chain_from(start, rigname, joints):
    '''
    Every joint at or under start, or only those of one rig part when
    rigname is given, so a chain is marked whole rather than only its root.
    '''
    under = [j for j in joints if j == start or j.startswith(f'{start}|')]
    if rigname is None:
        return under
    return [j for j in under
            if rt_naming.get_rigname(rt_maya.leaf(j),
                                     rt_constants.JOINT) == rigname]


def _mark_one(node, reason):
    '''
    Rename one joint to '<name>_delN' and put it in the review set.

    Return
        tuple or None: (old leaf, new leaf, reason), None when the rename
            failed
    '''
    old = rt_maya.leaf(node)
    new = _stray_name(old)
    try:
        renamed = cmds.rename(node, new)
    except (RuntimeError, ValueError) as err:
        logger.error(f'Setup: could not mark {old} as {new}: {err}')
        return None
    _flag_for_review([renamed])
    return (old, new, reason, node)


def _source_lacks_end_joint(rigname):
    '''
    Whether this rig part mirrors a source that has no end joint of its own.

    It checks by name rather than by walking the source chain: the '_ee_'
    a rig part would own gets its name from the same template on either
    side, so a missing name settles it without finding a chain that may
    itself be ambiguous.

    Only the target side of a pair can return True.

    Arguments
        rigname (str): The rig part the end joint belongs to

    Return
        bool: True when the mirrored side has no end joint here
    '''
    side = _side_of(rigname)
    source_side = str(_cst('MIRROR_SOURCE_SIDE')).upper()
    match = _SIDE_RE.match(rigname or '')
    if not match or not side or side == source_side:
        return False
    letter = source_side.lower() if match.group(1).islower() else source_side
    source = f'{letter}_{match.group(2)}'
    # The source part has to exist; a name with no chain behind it says
    # nothing about what its tip should be
    if not (cmds.ls(rt_naming.fstr(source, rt_constants.JOINT,
                                   rt_constants.TYPE_BN, ''), long=True)
            or rt_constants.JOINTS_BN.get(source)):
        return False
    return not cmds.objExists(rt_naming.fstr(source, rt_constants.JOINT,
                                             rt_constants.TYPE_BN, 'ee'))


def _side_of(rigname):
    '''
    The 'L'/'R' side token of a rig part name, or None for a center or
    unsided one.
    '''
    match = _SIDE_RE.match(rigname) if rigname else None
    return match.group(1).upper() if match else None


def _stray_name(leaf):
    '''
    A free '<name>_delN' for a stray. Maya's own digits are stripped first,
    so the mark is added to the name the joint was meant to have.
    '''
    base = leaf.rstrip('0123456789') or leaf
    index = 1
    while cmds.objExists(f'{base}{STRAY_SUFFIX}{index}'):
        index += 1
    return f'{base}{STRAY_SUFFIX}{index}'


def _report_duplicate_chains(dry_run, ignore=None):
    '''
    Hold back and flag every rig part that has more than one BN chain.

    Detection picks one of the candidates, but the pick is arbitrary. The
    run could orient or mirror a chain that nothing is bound to and still
    look right, so it skips an ambiguous part.

    Every candidate goes into REVIEW_SET, because either may be the chain
    with the skin.

    It reports every rig part name in the scene, listed or not. An unlisted
    name that matches two joints blocks the listed part whose mirrored
    parent has that name, and the report has to give that cause. Only
    listed parts are held back.

    Arguments
        dry_run (bool): Only log, and flag nothing
        ignore (set): Chain start paths that marking has already taken out
            of the convention. A preview renames nothing, so without this
            it would report an ambiguity the real run settles a step earlier

    Return
        list: the listed rig parts with more than one chain, in RIGPARTS
            order
    '''
    ignore = ignore or set()
    excluded = set(rt_cache.excluded_parts())
    duplicates = {}
    for rigname, paths in _live_chains().items():
        if rigname in excluded:
            continue
        left = [p for p in paths if p not in ignore]
        if len(left) > 1:
            duplicates[rigname] = left
    if not duplicates:
        return []
    listed = set(_active())
    for rigname, paths in duplicates.items():
        blocked = f'{rigname} was left untouched this run' if rigname in listed \
            else (f'{rigname} is not a rig part here, but anything whose '
                  f'mirrored parent resolves to one of these is blocked by it')
        logger.warning(
            f'Setup: {len(paths)} BN chains carry the rig part name '
            f'{rigname} ({", ".join(paths)}). Setup cannot tell which one '
            f'the rig means, so {blocked}. Delete or rename the chain you '
            'do not want, then run Setup again.')
        if not dry_run:
            _flag_for_review(paths)
    if not dry_run:
        logger.warning(f"Setup: the ambiguous chains are in '{REVIEW_SET}' - "
                       'select it to find them.')
    return [p for p in _active() if p in duplicates]


def _flag_for_review(nodes):
    '''
    Add nodes to REVIEW_SET, creating it on first use.

    Return
        list: the nodes actually added
    '''
    nodes = [n for n in nodes if cmds.objExists(n)]
    if not nodes:
        return []
    try:
        if cmds.objExists(REVIEW_SET):
            cmds.sets(nodes, addElement=REVIEW_SET)
        else:
            cmds.sets(nodes, name=REVIEW_SET)
    except (RuntimeError, ValueError) as err:
        logger.warning(f'Setup: could not flag {len(nodes)} node(s) for '
                       f'review: {err}')
        return []
    return nodes


def _report_chain_gaps(have, created, dry_run):
    '''
    Log which included rig parts still have no BN chain, and what that means
    for each operation that is on.

    An operation can only rewrite joints that exist, so orient and both
    mirrors skip a listed part with no chain. This reports it once, for the
    included parts and the L/R pairs among them, and says what to do in
    each case.

    Arguments
        have (set): Rig parts that now have a BN chain
        created (list): Rig parts whose chain was just created
        dry_run (bool): A preview, so nothing was actually created

    Return
        list: the included rig parts with no BN chain, in RIGPARTS order
    '''
    included = _active()
    missing = [p for p in included if p not in have]
    if created:
        logger.info(f'Setup: created {len(created)} missing chain(s): '
                    f'{", ".join(created)}')
    if not missing:
        return []

    do_orient = bool(_cst('ORIENT_JOINTS'))
    mir_orient = bool(_cst('MIRROR_ORIENT'))
    mir_joints = bool(_cst('MIRROR_JOINTS'))
    gone = set(missing)
    pairs, paired = find_mirror_pairs(included)

    # Only when a mirror is on, and only one way round per pair: no source
    # means nothing to mirror from, and no target means nothing to mirror
    # onto
    for source, target in (pairs if (mir_orient or mir_joints) else ()):
        if source in gone:
            logger.warning(
                f'Mirror: {source} is the mirror source side and has no BN '
                f'chain, so {target} was not mirrored. Build {source} in '
                f'Joint Chain Builder, or set Mirror Source Side to the '
                f'{target.split("_")[0]} side.')
        elif target in gone and not mir_joints:
            logger.warning(
                f'Mirror: {target} has no BN chain and Mirror Orient cannot '
                f'create one. Enable Mirror Joints to build it from '
                f'{source}, or build it in Joint Chain Builder.')
        elif target in gone and not dry_run:
            logger.warning(f'Mirror: {target} has no BN chain and could not '
                           f'be created from {source}.')

    unpaired = [p for p in missing if p not in paired]
    if unpaired:
        logger.warning(
            f'Setup: {len(unpaired)} included rig part(s) have no BN chain '
            f'and no L/R counterpart to build one from: '
            f'{", ".join(unpaired)}. Build them in Joint Chain Builder, or '
            "move them to Exclude in 'Edit Rig Parts'.")
    if do_orient:
        logger.warning(f'Orient: skipping {len(missing)} included rig part(s) '
                       f'with no BN chain: {", ".join(missing)}')
    if not (do_orient or mir_orient or mir_joints):
        logger.warning(f'Setup: {len(missing)} included rig part(s) have no '
                       f'BN chain: {", ".join(missing)}')
    return missing


# PAIRING ==============================================================

# Pairing depends only on rig part names, so it lives in rig_tail_naming,
# where the build can reach it too: rig_tail_setup.py is an optional
# install that a Builder-only setup leaves out. Re-exported so
# rt_setup.find_mirror_pairs still works for the UI and the tests
find_mirror_pairs = rt_naming.find_mirror_pairs


# FRAMES ===============================================================

def aim_frames(positions, aim_axis, up_axis, up_ref=None):
    '''
    A world frame for each joint that aims down the chain, with an up that
    doesn't twist.

    The aim comes from the positions, so the only freedom is the roll about
    it, which the up reference sets:
        up_ref given (ORIENT_UP_MODE 'cascade'): that world vector is the up
            of the first joint, normally the one it has now. Parallel
            transport takes it down the chain (_cascade_frames). That
            removes twist and keeps the chain's roll, from a mirror or
            roll_chain.
        up_ref None ('best-fit'): the normal of the chain's best-fit plane,
            which is the summed cross product of consecutive segments. A
            straight chain uses the world axis most perpendicular to the
            first segment. How the joints are turned now is ignored, so an
            earlier roll is overwritten.
    Either way each joint's up is the reference made perpendicular to its
    own aim.

    Arguments
        positions (list): [[x, y, z], ...] joint world positions
        aim_axis (str): Local axis aimed down the chain, 'x'|'y'|'z'
        up_axis (str): Local axis aligned to the up reference, 'x'|'y'|'z'
        up_ref (list): [x, y, z] world up reference, or None to take it
            from the chain's best-fit plane. A zero-length vector is
            ignored, so a caller can pass a failed lookup straight through

    Return
        list: one [X_row, Y_row, Z_row] world frame per joint
    '''
    n = len(positions)
    segs = [_sub(positions[i + 1], positions[i]) for i in range(n - 1)]
    aims = [_norm(segs[i] if i < n - 1 else segs[-1]) for i in range(n)]
    if up_ref is not None and _length(up_ref) > _EPS:
        return _cascade_frames(aims, up_ref, aim_axis, up_axis)

    normal = [0.0, 0.0, 0.0]
    for i in range(len(segs) - 1):
        normal = _add(normal, _cross(segs[i], segs[i + 1]))
    if _length(normal) < _EPS:
        normal = _world_axis_perp(_norm(segs[0])) if segs else [0, 0, 1]
    normal = _norm(normal)

    frames = []
    prev_up = None
    for aim in aims:
        up = _sub(normal, _scale(aim, _dot(normal, aim)))
        if _length(up) <= _EPS:
            # The aim is nearly parallel to the plane normal, at a joint that
            # bends out of the plane, often the tip. Reuse the previous
            # joint's up so the frames stay continuous. A world axis instead
            # would flip that one joint and break L/R mirror symmetry, since
            # a world axis isn't mirrored between sides
            ref = prev_up if prev_up is not None else _world_axis_perp(aim)
            up = _sub(ref, _scale(aim, _dot(ref, aim)))
            if _length(up) <= _EPS:
                up = _world_axis_perp(aim)
        up = _norm(up)
        frames.append(_assign_rows(aim, up, aim_axis, up_axis))
        prev_up = up
    return frames


def _cascade_frames(aims, seed, aim_axis, up_axis):
    '''
    Take one up reference down the chain, adding no twist ('cascade').

    Each joint's up is the previous joint's up rotated by the minimal
    rotation that takes the previous aim onto this one (parallel transport).
    The relative twist about the aim is then zero for any seed.

    Projecting one fixed reference onto each aim, as the best-fit branch
    does, is only free of twist while that reference stays near the
    chain's plane normal. A seed taken from the chain's own orientation
    usually doesn't: after a 90 degree roll it lies in the bend plane,
    where the projection swings with every change of aim. Transport avoids
    that.

    Arguments
        aims (list): The unit aim direction of each joint, down the chain
        seed (list): [x, y, z] world up reference for the first joint
        aim_axis (str): Local axis aimed down the chain, 'x'|'y'|'z'
        up_axis (str): Local axis aligned to the up reference, 'x'|'y'|'z'

    Return
        list: one [X_row, Y_row, Z_row] world frame per joint
    '''
    frames = []
    up = _norm(seed)
    prev_aim = None
    for aim in aims:
        if prev_aim is not None:
            up = _transport(up, prev_aim, aim)
        # Make it perpendicular to this aim again: the seed is rarely
        # exactly perpendicular to the first one, and transport leaves
        # rounding error
        perp = _sub(up, _scale(aim, _dot(up, aim)))
        if _length(perp) <= _EPS:
            # The seed lies along the aim, at a joint whose up points down
            # its own chain. Nothing of the roll is left, so fall back to a
            # perpendicular world axis rather than a zero vector
            perp = _world_axis_perp(aim)
        up = _norm(perp)
        frames.append(_assign_rows(aim, up, aim_axis, up_axis))
        prev_aim = aim
    return frames


def _transport(vec, from_aim, to_aim):
    '''
    Rotate a vector by the minimal rotation taking one aim onto another.

    Arguments
        vec (list): [x, y, z] vector to rotate
        from_aim (list): Unit direction the rotation starts at
        to_aim (list): Unit direction it ends at

    Return
        list: the rotated vector, unchanged when the aims are parallel
    '''
    axis = _cross(from_aim, to_aim)
    if _length(axis) <= _EPS:
        return vec
    angle = math.degrees(math.acos(
        max(-1.0, min(1.0, _dot(from_aim, to_aim)))))
    return _roll_about(vec, _norm(axis), angle)


def roll_chain(rigname, degrees):
    '''
    Roll one chain about its aim axis by an angle, as a fix by hand.

    It turns a chain that is oriented correctly but faces the wrong way
    onto the right plane, without moving any joint. It reads each joint's
    current world orientation and rolls it in place about the aim axis, so
    it keeps what the orient and mirror steps made and only adds the roll.
    orient_chains, by contrast, works the frame out again from the
    positions. The same roll on every joint adds no twist between them.

    The window runs it on request, after the orient and mirror steps. A
    bound joint would drag the mesh. With KEEP_WEIGHTS on, the chain's
    geometry gets the rolled pose as its rest and keeps its weights; with
    it off, it is unbound for the build to bind again. Either way, the
    stored rest pose is cleared.

    Arguments
        rigname (str): The rig part whose chain to roll
        degrees (float): Roll angle about the aim axis

    Return
        int: the joints rolled; 0 for a chain under two joints, an angle
            of 0, or a joint locked against turning
    '''
    rt_cleanup.detect_joints_bn()
    joints = rt_constants.JOINTS_BN.get(rigname)
    if not joints or len(joints) < 2:
        logger.warning(f'Roll: {rigname} has no BN chain to roll')
        return 0
    if not degrees:
        logger.info(f'Roll: {rigname} angle is 0, nothing to do')
        return 0
    channel = _locked_channel(joints)
    if channel:
        logger.warning(f'Roll: {channel} is locked, so {rigname} was not '
                       f'rolled. Unlock it first')
        return 0

    aim_axis = _cst('ORIENT_AIM_AXIS')
    up_axis = _cst('ORIENT_UP_AXIS')
    idx = {'x': 0, 'y': 1, 'z': 2}
    ai, ui = idx.get(aim_axis, 0), idx.get(up_axis, 2)

    # Rewrites every joint's world matrix, as orient_chains does, so it
    # gets the same performance scope (see setup_tails)
    with rt_maya.build_performance_scope('rig_tail roll'):
        skinned = rt_maya.unbind_geometry(rigname)

        # Read the end joint before re-orienting its parent, which would
        # swing it (see _end_joint_position)
        ee_pos = _end_joint_position(joints[-1])

        # Roll each joint's current frame about its own aim axis
        frames = []
        for j in joints:
            rows = _matrix_rows(cmds.xform(j, q=True, ws=True, matrix=True))
            aim = _norm(rows[ai])
            up = _roll_about(_norm(rows[ui]), aim, degrees)
            frames.append(_assign_rows(aim, up, aim_axis, up_axis))
        count = _apply_frames(joints, frames, dry_run=False)
        _orient_end_joint(joints[-1], frames[-1], dry_run=False,
                          position=ee_pos)
        if skinned:
            rt_maya.rebaseline_skin(rigname)
        _clear_rest_pose()
    logger.info(f'Roll: {rigname} rolled {degrees:g} deg about {aim_axis} '
                f'({count} joints)')
    return count


def rignames_from_selection():
    '''
    The rig parts of every selected node, for the Select button by Roll's
    Chain box.

    The naming convention maps each selected node back to a rig part. Any
    joint of a chain works, also an FK, IK or end joint, and several joints
    of one chain give one name.

    Return
        list[str]: the matching rig parts in selection order, without
            duplicates. Empty when nothing is selected or no selected node
            is a recognized rig part
    '''
    import rig_tail_naming as rt_naming
    rignames = []
    for node in cmds.ls(selection=True) or []:
        rigname = rt_naming.get_rigname(node.split('|')[-1], rt_constants.JOINT)
        if rigname and rigname in rt_constants.RIGPARTS and rigname not in rignames:
            rignames.append(rigname)
    return rignames


def rigname_from_selection():
    '''
    The rig part of the first selected node.

    The one-chain form of rignames_from_selection, for callers that only
    act on one chain.

    Return
        str or None: the matching rig part, or None when nothing is
            selected or the selection isn't a recognized rig part
    '''
    rignames = rignames_from_selection()
    return rignames[0] if rignames else None


def mirror_frames(src_matrices, axis, aim_axis, up_axis, behavior=None):
    '''
    Mirror source world orientations across the symmetry plane.

    Reflects each axis vector across the symmetry plane, which negates its
    component along the plane normal. A reflection flips handedness, so
    only the aim and up are reflected, and _assign_rows builds the third
    axis as it does for aim_frames.

    This is a reflection, not a 180-degree rotation about the normal, which
    would leave the aim pointing the same way as the source.

    The header of rig_tail_mirror has the table of behaviors, and says which
    rotations and translations mirror under each one. An example is a tail
    along +X with up +Z:

        behavior     aim of the target    up of the target
        'mirror'     +X, back up it       -Z
        'symmetric'  -X, down the chain   -Z
        'parallel'   -X, down the chain   +Z

    A +rotate about up turns both tails about world +Z under 'parallel', so
    one tip rises and the other drops. Under 'symmetric' both tips rise.

    'symmetric' and 'parallel' differ only by a 180-degree roll about the
    aim, so roll_chain(target, 180) turns one into the other. 'mirror' also
    reverses the aim, which no roll can do.

    Arguments
        src_matrices (list): The source world matrix of each joint, 16
            floats
        axis (str): Symmetry-plane normal, 'x'|'y'|'z'
        aim_axis (str): Local axis aimed down the chain, 'x'|'y'|'z'
        up_axis (str): Local axis aligned to the plane normal, 'x'|'y'|'z'
        behavior (str): 'mirror', 'symmetric' or 'parallel'; None reads
            rt_constants.MIRROR_BEHAVIOR. An unrecognized value falls back
            to rt_mirror.BEHAVIOR_DEFAULT, with a warning

    Return
        list: one [X_row, Y_row, Z_row] world frame per joint
    '''
    idx = {'x': 0, 'y': 1, 'z': 2}
    keep = idx.get(str(axis).lower(), 0)
    ai, ui = idx[aim_axis], idx[up_axis]
    mode = _behavior(behavior)
    # 'parallel' keeps the reflected up; the other two negate it. 'mirror'
    # negates the aim as well. _assign_rows then puts the third axis on its
    # own negated reflection to stay right-handed, so all three come out
    # opposite without negating each one
    up_sign = 1.0 if mode == 'parallel' else -1.0
    aim_sign = -1.0 if mode == 'mirror' else 1.0
    frames = []
    for m in src_matrices:
        rows = _matrix_rows(m)
        aim = _scale(_norm(_reflect(rows[ai], keep)), aim_sign)
        up = _scale(_norm(_reflect(rows[ui], keep)), up_sign)
        frames.append(_assign_rows(aim, up, aim_axis, up_axis))
    return frames


def _behavior(behavior=None):
    '''
    The mirror behavior to use, checked against the valid values.

    The valid values and the default live in rig_tail_mirror, which the
    build reads too, so Setup and the build can't disagree about what is
    valid.

    Arguments
        behavior (str): A value, or None to read MIRROR_BEHAVIOR

    Return
        str: 'mirror', 'symmetric' or 'parallel'
    '''
    value = str(behavior if behavior is not None
                else _cst('MIRROR_BEHAVIOR')).strip().lower()
    if value not in rt_mirror.BEHAVIORS:
        logger.warning(f"Mirror: unknown behavior '{value}', "
                       f"using '{rt_mirror.BEHAVIOR_DEFAULT}'")
        return rt_mirror.BEHAVIOR_DEFAULT
    return value


def _up_mode(mode=None):
    '''
    The orient up-reference mode to use, 'cascade' when it isn't valid.

    Arguments
        mode (str): A value, or None to read ORIENT_UP_MODE

    Return
        str: 'cascade' or 'best-fit'
    '''
    value = str(mode if mode is not None
                else _cst('ORIENT_UP_MODE')).strip().lower()
    if value not in ('cascade', 'best-fit'):
        logger.warning(f"Orient: unknown up mode '{value}', using 'cascade'")
        return 'cascade'
    return value


def _matrix_rows(matrix):
    '''The three axis rows (local X/Y/Z in world) of a 16-float matrix.'''
    return ([matrix[0], matrix[1], matrix[2]],
            [matrix[4], matrix[5], matrix[6]],
            [matrix[8], matrix[9], matrix[10]])


def _current_up(joint, up_axis):
    '''
    A joint's current world up-axis direction (the cascade seed).

    Read before anything re-orients the chain, so 'cascade' can keep the
    roll the joint already has. Returns None when the joint can't be read,
    which aim_frames treats as 'take the reference from the plane'.

    Arguments
        joint (str): The joint to read
        up_axis (str): Which local axis is the up, 'x'|'y'|'z'

    Return
        list or None: [x, y, z] unit world vector, or None
    '''
    ui = {'x': 0, 'y': 1, 'z': 2}.get(up_axis, 2)
    try:
        rows = _matrix_rows(cmds.xform(joint, q=True, ws=True, matrix=True))
    except Exception as err:
        logger.warning(f'Orient: could not read up axis of {joint}: {err}')
        return None
    up = rows[ui]
    return _norm(up) if _length(up) > _EPS else None


def _reflect(vec, keep):
    '''
    Reflect a vector across the plane whose normal is axis index keep,
    which negates that one component.
    '''
    return [(-v if i == keep else v) for i, v in enumerate(vec)]


def _assign_rows(aim, up, aim_axis, up_axis):
    '''
    Build a right-handed world rotation from an aim and up direction.

    Returns three axis rows (Maya order: rows 0/1/2 are the local X/Y/Z
    axes in world), placing aim on aim_axis, up on up_axis, and the cross
    product on the remaining axis, flipped if needed to stay right-handed.

    Arguments
        aim (list): Unit aim direction, down the chain
        up (list): Unit up direction, perpendicular to aim
        aim_axis (str): Local axis for aim, 'x'|'y'|'z'
        up_axis (str): Local axis for up, 'x'|'y'|'z'

    Return
        list: [X_row, Y_row, Z_row]
    '''
    idx = {'x': 0, 'y': 1, 'z': 2}
    a, u = idx[aim_axis], idx[up_axis]
    t = 3 - a - u  # remaining axis index
    third = _cross(aim, up)
    rows = [None, None, None]
    rows[a] = aim
    rows[u] = up
    rows[t] = third
    # Keep it right-handed (X cross Y == Z); flip the third axis if not
    if _dot(_cross(rows[0], rows[1]), rows[2]) < 0:
        rows[t] = _scale(third, -1.0)
    return rows


# APPLY ================================================================

def _find_end_joint(parent):
    '''
    The '_ee_' child of a joint, the end joint of its chain, or None.

    It works in full paths, and tests the marker on the child's own name.
    The BN chains hold full DAG paths (rt_joint.get_joint_chain), because a
    scene may have two chains with the same joint names, and a short name
    wouldn't say which end joint this is.
    '''
    for c in cmds.listRelatives(parent, typ='joint', children=True,
                                fullPath=True) or []:
        if rt_maya.is_end_joint(c):
            return c
    return None


def _end_joint_position(parent):
    '''
    World position of a joint's '_ee_' child, or None when it has none.

    Read it before the parent is re-oriented. _apply_frames doesn't place
    the end joint, so it swings with its parent. On a chain whose last bone
    ran along the negative aim axis, it would end up pointing back up the
    chain. Pass the position to _orient_end_joint.

    Arguments
        parent (str): The last real joint of the chain

    Return
        list or None: [x, y, z] world position
    '''
    ee = _find_end_joint(parent)
    if not ee:
        return None
    return cmds.xform(ee, q=True, ws=True, translation=True)


def _mirror_end_joint(rigname, parent, src_ee, position, dry_run):
    '''
    Give a mirrored chain the end joint its source has and it lacks.

    An '_ee_' isn't part of the chain, so nothing in the orient or mirror
    pass creates one: _build_mirror_chain makes it for a chain built from
    scratch, and _orient_end_joint only aligns one already there. Without
    this, a target that grew children where the source has a tip would
    never get a tip, and the two sides would never match.

    Arguments
        rigname (str): The rig part the end joint belongs to
        parent (str): The last real joint of the target chain
        src_ee (str): The source chain's end joint, for its channels
        position (list): World position for the new joint
        dry_run (bool): Only log, and create nothing

    Return
        str or None: the new end joint, None on a dry run or a failure
    '''
    name = rt_naming.fstr(rigname, rt_constants.JOINT,
                          rt_constants.TYPE_BN, 'ee')
    if dry_run:
        logger.info(f'  [dry-run] {name}: end joint created under '
                    f'{rt_maya.leaf(parent)} to match {rt_maya.leaf(src_ee)}')
        return None
    if cmds.objExists(name):
        logger.warning(f'Mirror: {rigname} has no end joint and {name} is '
                       'already taken, so none was created. Rename or '
                       'delete that node.')
        return None
    try:
        ee = _create_joint(name, parent)
    except (RuntimeError, ValueError) as err:
        logger.error(f'Mirror: could not create {name}: {err}')
        return None
    _copy_joint_attrs(src_ee, ee)
    cmds.xform(ee, ws=True, translation=position)
    logger.info(f'Mirror: created {name} to match {rt_maya.leaf(src_ee)}')
    return ee


def _orient_end_joint(parent, frame, dry_run, position=None):
    '''
    Orient the end ('_ee_') joint to continue the chain.

    get_joint_chain stops before the '_ee_' joint, so orient_chains and
    mirror_chains never touch it. This gives it the last real joint's frame,
    which is the chain's final aim and up. Its drivers are disconnected as
    in _apply_frames, since the offsetParentMatrix of a built end joint is
    driven.

    Callers must pass position, read with _end_joint_position before
    re-orienting the chain. The end joint swings with its parent, so by the
    time this runs its current position is already wrong; reading it here
    would keep that swing.

    Arguments
        parent (str): The last real joint of the chain
        frame (list): The last joint's [X_row, Y_row, Z_row], to apply
        dry_run (bool): Only log, and change nothing
        position (list): World position for the end joint, read before the
            chain was re-oriented. None uses its current position, which is
            only correct when the parent hasn't moved

    Return
        int: 1 if an end joint was oriented, or would be, else 0
    '''
    ee = _find_end_joint(parent)
    if not ee:
        return 0
    if dry_run:
        # Aligning a tip that already exists follows from its chain, which
        # the caller has already reported
        logger.debug(f'  [dry-run] {ee}: end joint aligned to chain')
        return 1
    pos = position if position is not None \
        else cmds.xform(ee, q=True, ws=True, translation=True)
    rt_maya.disconnect_all(ee, source=True, destination=False)
    rt_maya.reset_opm(ee)
    cmds.setAttr(f'{ee}.rotate', 0, 0, 0)
    cmds.setAttr(f'{ee}.jointOrient', 0, 0, 0)
    cmds.xform(ee, ws=True, matrix=_world_matrix(frame, pos))
    rot = cmds.getAttr(f'{ee}.rotate')[0]
    cmds.setAttr(f'{ee}.jointOrient', rot[0], rot[1], rot[2])
    cmds.setAttr(f'{ee}.rotate', 0, 0, 0)
    logger.debug(f'  aligned end joint {ee} to chain')
    return 1


def _apply_frames(joints, frames, dry_run, positions=None):
    '''
    Write world orientations onto joints, at kept or given world positions.

    It works from root to tip at each joint's own position, so re-orienting
    a parent can't move a child, and there is no reparenting to drift. The
    full world matrix is set directly, which doesn't depend on the rotate
    order. With jointOrient zeroed the orientation lands in rotate, which
    is then moved into jointOrient, and rotate is cleared.

    By default each joint keeps its current world position. Pass positions,
    one per joint and root first, to move the joints, as a mirror of
    positions does.

    If the chain is already built, the build's offsetParentMatrix network
    drives its BN joints. Setting a world matrix while that is connected
    would add its rotation to jointOrient, which flips the result, and
    leave the build half connected. So each joint's incoming connections
    are removed and its offsetParentMatrix reset to identity first, which
    makes it a plain joint again. The outgoing connection to the skin is
    kept, and the build makes the offsetParentMatrix network again. The
    current world positions are read first, while the drivers are still
    connected, so they are exact.

    Arguments
        joints (list): Chain joints, root first
        frames (list): The matching [X_row, Y_row, Z_row] world frames
        dry_run (bool): Only log, and change nothing
        positions (list): The world position to move each joint to; None
            keeps each joint's current position

    Return
        int: the joints re-oriented, or that would be in a dry run
    '''
    n = min(len(joints), len(frames))
    if positions is not None:
        n = min(n, len(positions))
    else:
        positions = [cmds.xform(joints[i], q=True, ws=True, translation=True)
                     for i in range(n)]
    if dry_run:
        # One line per joint, each with a full DAG path, buries the preview
        # of a long chain in its own detail. The caller already logs the
        # chain; this is the detail behind it
        for i in range(n):
            before = cmds.xform(joints[i], q=True, ws=True, ro=True)
            logger.debug(f'  [dry-run] {joints[i]}: world rot '
                         f'{[round(v, 2) for v in before]} to aligned')
        return n

    for i in range(n):
        jnt = joints[i]
        # Remove the build's incoming connections, keeping the outgoing
        # worldMatrix -> skinCluster bind, and clear offsetParentMatrix so
        # the joint re-orients as a plain joint, root to tip
        rt_maya.disconnect_all(jnt, source=True, destination=False)
        rt_maya.reset_opm(jnt)
        cmds.setAttr(f'{jnt}.rotate', 0, 0, 0)
        cmds.setAttr(f'{jnt}.jointOrient', 0, 0, 0)
        cmds.xform(jnt, ws=True, matrix=_world_matrix(frames[i], positions[i]))
        rot = cmds.getAttr(f'{jnt}.rotate')[0]
        cmds.setAttr(f'{jnt}.jointOrient', rot[0], rot[1], rot[2])
        cmds.setAttr(f'{jnt}.rotate', 0, 0, 0)
    logger.debug(f'  re-oriented {n} joints ({joints[0]} ...)')
    return n


def _world_matrix(rows, pos):
    '''A 16-float row-major world matrix from axis rows and a position.'''
    return [rows[0][0], rows[0][1], rows[0][2], 0.0,
            rows[1][0], rows[1][1], rows[1][2], 0.0,
            rows[2][0], rows[2][1], rows[2][2], 0.0,
            pos[0], pos[1], pos[2], 1.0]


# VECTORS ==============================================================

def _sub(a, b): return [a[i] - b[i] for i in range(3)]
def _add(a, b): return [a[i] + b[i] for i in range(3)]
def _scale(a, s): return [x * s for x in a]
def _dot(a, b): return sum(a[i] * b[i] for i in range(3))
def _cross(a, b): return [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]]
def _length(a): return math.sqrt(_dot(a, a))


def _norm(a):
    '''Normalize a vector; returns a zero vector when its length is ~0.'''
    l = _length(a)
    return [x / l for x in a] if l > _EPS else [0.0, 0.0, 0.0]


def _roll_about(vec, axis, degrees):
    '''
    Rotate vec about a unit axis by an angle (Rodrigues' rotation).

    The full formula, which doesn't assume vec is perpendicular to axis,
    so any input works. axis should be unit length. Returns a normalized
    vector.
    '''
    t = math.radians(degrees)
    c, s = math.cos(t), math.sin(t)
    cr = _cross(axis, vec)
    d = _dot(axis, vec)
    rotated = [vec[k] * c + cr[k] * s + axis[k] * d * (1.0 - c)
               for k in range(3)]
    return _norm(rotated)


def _world_axis_perp(aim):
    '''The unit world axis least aligned with aim, made perpendicular to it.'''
    best = min(([1, 0, 0], [0, 1, 0], [0, 0, 1]), key=lambda ax: abs(_dot(ax, aim)))
    return _norm(_sub(best, _scale(aim, _dot(best, aim))))
