'''
# rig_tail.py
author: Daisy Jane @gnitemouse

Builds the rig: the entry point that runs every phase of a build in order.

This header is a guide to the build. It starts with the calls, follows one
build phase by phase, explains the ideas the phases share, and ends with
how to add to it and what to watch for. The nodes a build makes are drawn in
Rig hierarchy in rig_tail_documentation.md.

USING IT

        import rig_tail as rt
        rt.main()                              # open the Tail Builder
        rt.main_setup()                        # open Tail Setup

    To build from a script, without a window:

        import rig_tail_constants as rt_constants
        rt_constants.RIGPARTS = ['L_tail', 'R_tail']
        rt.rig_tail_multiple(root='squid')     # every included rig part
        rt.rig_tail_selected(root='squid')     # select a joint per chain
        rt.rig_tail_single(root='tail')        # only the tail named 'tail'

    fk=False or ik=False leaves that half out.

HOW A BUILD RUNS

    rig_tail_multiple, rig_tail_selected and rig_tail_single run the same
    phases. They differ only in which rig parts they take.

    1. guard_unique_rigparts stops the build if two chains in the scene
       have one rig part name. Nothing has changed at that point.
    2. Cleanup. prepare_rebuild finds the BN chains and has rig_tail_keep
       set aside what people added to the controls. It then turns the BN
       joints back into plain joints (restore_bn_for_build), so that a
       rebuild starts from what a first build has. rig_tail_cleanup makes
       the FK and IK chains, and takes down as much of the old rig as it
       has to.
    3. Setup. rig_tail_cleanup.setup_rig makes the root, the cog, the base
       controls and the groups.
    4. Build. build_rig_tail stores the rest pose, then makes the curves,
       clusters, controls and stretch nodes (rig_tail_fk, rig_tail_ik).
    5. Connect. rig_tail_connect wires the switch, the matrices and the
       effects, and binds the geometry.
    6. Layout. rig_tail_layout puts the channel box in order.
    7. Put back. When the build leaves rig_tail_keep.keeping, what was set
       aside goes back on the controls. It goes back after an error too.

    Tail Setup (rig_tail_setup) is separate and a build never runs it.

IDEAS THE PHASES SHARE

    Every build is a rebuild
        A node has a fixed name. The build looks for that name first, and
        makes the node only if it isn't there.
    Matrices drive the joints
        BN joints get their whole transform through offsetParentMatrix, and
        FK and IK are blended as matrices (rig_tail_matrix). There are no
        constraints on them, and their own channels stay at zero.
    The rest pose is stored
        The IK curve is built from a stored pose (rig_tail_restpose), not
        from where the joints are now. Building many times gives the same
        rig.
    Only nodes that come with Maya
        A scene opens on any machine with Maya, and every value can be
        inspected in the Node Editor. The cost is a larger number of nodes.

ADDING TO IT

    A new phase or step goes into all three rig_tail_ functions. Wrap it in
    rt_maya.timed so that the build log shows its time.

THINGS TO WATCH FOR

    Loop over rig_tail_cache.active_parts(), not RIGPARTS. RIGPARTS also
    has the parts that are excluded from a build.

    Nothing may delete the FK or IK chains before restore_bn_for_build has
    run. They hold the shape of the BN chain.

Functions:
    rig_tail_multiple: build every included rig part
    rig_tail_selected: build the chains of the selected joints
    rig_tail_single: build one rig part
    main: open the Tail Builder window
    main_setup: open the Tail Setup window
    reopen_windows: open the open Rig Tail windows again
    setup_tails: run Tail Setup, from rig_tail_setup
    build_rig_tail: the build phase, for every included part
    rig_tail_fk: the FK curve, controls and joints of one part
    rig_tail_ik: the IK curves, clusters and controls of one part
    prepare_rebuild: set work on the controls aside, restore the BN chains
    restore_bn_for_build: turn the BN chains back into plain joints
    guard_unique_rigparts: stop if two chains have one rig part name
'''

import maya.cmds as cmds

from logger_config import logger_setup, abort_build

import rig_tail_constants as rt_constants
import rig_tail_joint as rt_joint
import rig_tail_layout as rt_layout
import rig_tail_naming as rt_naming
import rig_tail_cache as rt_cache
import rig_tail_maya as rt_maya
import rig_tail_control as rt_control
import rig_tail_ctrlall as rt_ctrlall
import rig_tail_curve as rt_curve
import rig_tail_fk as rt_fk
import rig_tail_stretch as rt_stretch
import rig_tail_keep as rt_keep
import rig_tail_connect as rt_connect
# rig_tail_cleanup: teardown, and the setup of the rig's structure
import rig_tail_cleanup as rt_cleanup
# rig_tail_setup (Tail Setup, which orients and mirrors before the build) is
# not imported here. The build never calls it; only setup_tails below does,
# so it is imported there. That keeps the Build tool importable when the
# installer ran without the Setup shelf button, which leaves rig_tail_setup
# off disk.
import rig_tail_restpose as rt_rest

# Plain imports, no importlib.reload sweep. Picking up edited code is the
# launchers' job: each shelf button drops its modules from sys.modules and
# imports them again. That is both cheaper (a module runs once per launch
# rather than twice) and safer (no reload order to keep in step with the
# dependency graph).
#
# Which modules a launcher drops is the difference between them. The
# Chain, Setup, Build and Picker buttons drop every rig_tail module except
# rig_tail_constants. The settings edited in the window, the loaded config
# path and the joint and rest caches are module globals there, so they last
# across relaunches. Reload drops everything for a clean start, constants
# included. Importing constants again runs load_config() on the default
# config file, so the settings go back to that file, or to the module
# defaults if there is none.
# To pick up an edited naming template without losing the rest:
#     import importlib; importlib.reload(rt_constants)

logger = logger_setup(__name__)

# The object name of each window, and the module that shows it. A module that
# only some installs have is imported only if its window is open.
WINDOWS = {
    'rigTailChainBuilder': 'rig_tail_chain_build_ui',
    'rigTailSetup': 'rig_tail_setup_ui',
    'rigTailBuilder': 'rig_tail_build_ui',
    'rigTailPicker': 'rig_tail_picker',
}


# BUILD ================================================================

def build_rig_tail(fk, ik):
    '''
    The build phase for every included rig part: the rest pose, then the
    FK and IK halves. Safe to run on a part that is already built.

    Arguments
        fk (bool): Build FK components
        ik (bool): Build IK components
    '''
    # Rest anchor: record each BN joint's rest pose now, before the IK curve
    # and the offsetParentMatrix network move BN off it. rig_tail_ik builds
    # the curve from this. Only the first build captures it; see
    # rig_tail_restpose.
    rt_rest.capture_rest_pose(rt_cache.active_parts())

    for rigname in rt_cache.active_parts():
        # Parts without joints were skipped during setup
        if rigname not in rt_constants.JOINTS_BN:
            logger.warning(f"{rigname}: No joints set, skipping build")
            continue
        # Step timings (rt_maya.timed) report on the build_timer's second
        # line; the phase total alone never says which half was slow
        if fk:
            with rt_maya.timed('build.fk'):
                rig_tail_fk(rigname)
        if ik:
            with rt_maya.timed('build.ik'):
                rig_tail_ik(rigname)
        # FK is matched to the IK rest after connect_rig_tail (see
        # rig_tail_connect.match_fk_to_ik_rest): the IK spline only takes its
        # final low-CV shape once the IK system is fully connected, so the IK
        # joints can't be read reliably here.

def rig_tail_fk(rigname, typ=rt_constants.TYPE_FK):
    '''
    Build one part's FK half: its curve, controls, SDK groups and falloff,
    the variable FK method.
    '''
    logger.debug('-----------------------------------------------------')
    logger.info(f"{rigname}: Build FK tail")
    logger.trace(f'joints {rt_constants.JOINTS_FK[rigname]}')

    joints = rt_constants.JOINTS_FK[rigname]
    jnt_pos = rt_joint.get_joint_position_from_list(joints)
    rt_joint.set_joint_attributes(joints)

    # Create groups
    rig_systems_grp = rt_naming.fstr('', rt_constants.RIG_SYSTEMS_GRP)
    spline_grp_fk = rt_naming.fstr(rigname, rt_constants.SPLINE_GRP, typ)
    scale_grp = rt_naming.fstr(rigname, rt_constants.SCALE_GRP)
    rt_maya.create_group(spline_grp_fk, parent=rig_systems_grp)
    rt_maya.create_group(scale_grp, parent=rig_systems_grp)
    # No FK cluster group, since nothing deforms the FK curve

    # Create curve
    curve_fk = rt_curve.create_curve(rigname, jnt_pos, typ)

    # Create controls
    with rt_maya.timed('build.fk.controls'):
        varfk_controls = rt_control.create_controls_fk(rigname, joints, jnt_pos)
        rt_control.add_fk_attributes_to_controls(varfk_controls, joints)
    rt_fk.set_curveinfo_fk(rigname, curve_fk, varfk_controls)

    # Create SDK groups
    with rt_maya.timed('build.fk.sdk_groups'):
        fkjnt_grp = rt_fk.create_sdk_groups(rigname, joints)
        sdk_groups = rt_fk.get_sdk_groups(joints)

    # Falloff Rotation
    with rt_maya.timed('build.fk.falloff'):
        for n in range(rt_constants.NUM_CTRL_FK):
            rt_fk.falloff_rotation(rigname, n, joints, sdk_groups[n])

    # Bind curve
    logger.debug(f"Bind Curve '{curve_fk}' to FK joints")
    with rt_maya.timed('build.fk.bind_curve'):
        rt_maya.bind_skincluster(joints, curve_fk, f'{curve_fk}_skinCluster')

    # Build stretch
    if rt_constants.EFFECTS['stretchy']:
        with rt_maya.timed('build.fk.stretch'):
            rt_stretch.build_stretch(rigname, curve_fk, joints, typ)

def rig_tail_ik(rigname, typ=rt_constants.TYPE_IK):
    '''
    Build one part's IK half: its curves, clusters, spline IK and controls.
    '''
    logger.debug('-----------------------------------------------------')
    logger.info(f"{rigname}: Build IK tail")
    logger.trace(f'joints {rt_constants.JOINTS_IK[rigname]}')

    joints = rt_constants.JOINTS_IK[rigname]
    # Rest anchor: build the IK curve from the captured rest pose, so
    # rebuilds don't add up. With no rest stored, it uses the joints'
    # current positions. See rig_tail_restpose.
    jnt_pos = rt_rest.curve_source_positions(rigname, joints)

    # Create groups
    rig_systems_grp = rt_naming.fstr('', rt_constants.RIG_SYSTEMS_GRP)
    clusters_grp = rt_naming.fstr('', rt_constants.CLUSTERS_GRP)
    spline_grp_ik = rt_naming.fstr(rigname, rt_constants.SPLINE_GRP, typ)
    cluster_grp_ik = rt_naming.fstr(rigname, rt_constants.CLUSTER_GRP, typ)
    scale_grp = rt_naming.fstr(rigname, rt_constants.SCALE_GRP)
    rt_maya.create_group(spline_grp_ik, parent=rig_systems_grp)
    rt_maya.create_group(cluster_grp_ik, parent=clusters_grp)
    rt_maya.create_group(scale_grp, parent=rig_systems_grp)

    # Create curves
    curve_ik = rt_curve.create_curve(rigname, jnt_pos, typ) # Driver curve
    curve_ik_spline = rt_curve.create_curve(rigname, jnt_pos, typ, tag='spline') # Solver curve

    # Create clusters
    with rt_maya.timed('build.ik.clusters'):
        clusters = rt_curve.create_clusters_on_curve(rigname, curve_ik, typ)

    # Create spline
    with rt_maya.timed('build.ik.spline'):
        spline_list = rt_curve.create_spline_handle(rigname, joints, curve_ik_spline, typ)
        # Connect curves
        # jnt_pos makes the solver curve rest on the joints rather than on
        # the low-CV driver curve's smoothed version of them
        rt_curve.connect_driver_to_solver_curve(rigname, curve_ik,
                                                curve_ik_spline, typ,
                                                jnt_pos=jnt_pos)

    # Create controls
    with rt_maya.timed('build.ik.controls'):
        ik_controls, ik_ctrlgrps = rt_control.create_controls_ik(rigname, joints, clusters)

    # Build stretch
    if rt_constants.EFFECTS['stretchy']:
        with rt_maya.timed('build.ik.stretch'):
            rt_stretch.build_stretch(rigname, curve_ik, joints, typ)

            # Advanced twist
            srt_vec = cmds.xform(joints[0], q=1, ws=1, m=1)[8:11]
            end_vec = cmds.xform(joints[-1], q=1, ws=1, m=1)[8:11]
            rt_stretch.build_advanced_twist(spline_list[0], clusters[0][1], clusters[1][1],
                                 srt_vec, end_vec, rigname)


# RUN: RIG TAIL ========================================================

def prepare_rebuild(kept, fk, ik):
    '''
    Set aside what people added to the controls, then put the BN skeleton
    back to plain joints (restore_bn_for_build). The first thing a build
    does with the parts, in this order: the skeleton can only be read with
    the controls at rest, and free objects only while they are posed.

    Covers every included part, also when the build was started from a
    selection, since cleanup_rig and build_rig_tail do too.

    Arguments
        kept (rig_tail_keep.Kept): Takes what is set aside
        fk (bool): FK is being built
        ik (bool): IK is being built
    '''
    # Chain detection only: fills JOINTS_BN without duplicating FK and IK,
    # which mustn't run first. Timed separately because it scans the whole
    # scene, as set_joints_auto does again after it.
    with rt_maya.timed('cleanup.detect_bn'):
        rt_cleanup.detect_joints_bn()
    # A rest pose stored before the body frame was is anchored from the base
    # control groups, while they are where the last build put them
    rt_rest.anchor_rest_pose(rt_cache.active_parts())
    rt_ctrlall.switch_to_base()
    with rt_maya.timed('cleanup.set_aside'):
        kept.set_aside(fk, ik)
    restore_bn_for_build()


def restore_bn_for_build(rignames=None):
    '''
    Put the BN skeleton back to plain joints before the build touches it.

    Every build depends on this. In a built rig the skeleton's shape is
    only in the offsetParentMatrix network, and that network reads the FK
    and IK chains. Cleanup deletes those chains first (create_rename_joints),
    which would collapse the BN chain onto its parent.

    It restores the stored rest pose where there is one, so rebuilding a
    posed rig doesn't freeze the pose into the skeleton. See
    rig_tail_cleanup.capture_bn_poses.

    Runs after detect_joints_bn and before set_joints/set_joints_auto, and
    only on the parts being built. An excluded part's rig still drives its
    joints.

    Arguments
        rignames (list): Parts to restore, or None for the active parts
    '''
    parts = rignames if rignames is not None else rt_cache.active_parts()
    parts = [p for p in parts if p in rt_constants.JOINTS_BN]
    if not parts:
        return
    with rt_maya.timed('cleanup.restore_bn'):
        rt_cleanup.restore_bn_skeleton(parts)


def rig_tail_single(root=None, fk=True, ik=True, start_jnt=None, end_jnt=None):
    '''
    Rig a single tail from a single joint chain.

    On a rig that has other tails, only this one is built. RIGPARTS, ROOT and
    the top group stay as they are, and the other tails are left alone, as if
    they were excluded. A tail that is new to the rig joins RIGPARTS.

    Without other tails, root is also the name of the rig: RIGPARTS becomes
    [root].

    Arguments
        root (str): Name of the rig part
        fk (bool): Build FK components
        ik (bool): Build IK components
        start_jnt (str): First joint of the chain; None finds it by name
        end_jnt (str): Last joint of the chain; None finds it by name
    '''
    guard_unique_rigparts([root])
    rig_name = root
    others = [p for p in rt_cache.built_parts() if p != root]
    if others:
        # The build reads the whole of RIGPARTS: a mirrored tail finds its
        # partner there, and the Main Controller needs two or more parts.
        # A list with none of the scene's tails was left by another scene
        if not set(others) & set(rt_constants.RIGPARTS):
            rt_constants.RIGPARTS = rt_cache.order_parts(others + [root])
        rt_cache.add_part(root)
        # Not named after the tail: another node, such as the tail's mesh,
        # can have that name and would be taken for the top group
        rig_name = rt_cleanup.find_existing_root_grp() or rt_constants.ROOT
    else:
        rt_constants.RIGPARTS = [root]
    # Asked for by name, so build it even if RIGPARTS_EXCLUDE has it
    rt_cache.include_parts([root])
    excluded = rt_constants.RIGPARTS_EXCLUDE
    rt_constants.RIGPARTS_EXCLUDE = [p for p in rt_constants.RIGPARTS if p != root]
    try:
        _build_single(root, rig_name, fk, ik, start_jnt, end_jnt)
    finally:
        rt_constants.RIGPARTS_EXCLUDE = excluded

def _build_single(rigname, rig_name, fk, ik, start_jnt, end_jnt):
    '''The phases of rig_tail_single, with the other parts excluded.'''
    # build_performance_scope: viewport refresh suspended, evaluation
    # manager in DG mode, one undo chunk. The build runs much faster and
    # does the same thing (see rig_tail_maya)
    # build_timer: logs where the time went, per phase
    with rt_maya.build_performance_scope(), \
            rt_maya.build_timer('rig_tail_single') as timer, \
            rt_layout.recording(), rt_keep.keeping() as kept:
        with timer.phase('cleanup'):
            rt_cleanup.set_root(rig_name)
            prepare_rebuild(kept, fk, ik)
            rt_cleanup.set_joints(rigname, start_jnt, end_jnt)
            rt_cleanup.cleanup_rig(fk, ik)
        with timer.phase('setup'):
            rt_cleanup.setup_rig(fk, ik)
        with timer.phase('build'):
            build_rig_tail(fk, ik)
        with timer.phase('connect'):
            rt_connect.connect_rig_tail(fk, ik)
        with timer.phase('layout'):
            rt_layout.sweep(skip=[rt_naming.fstr('', rt_constants.COG_CTRL)])
            rt_layout.relay()

def rig_tail_multiple(root=None, fk=True, ik=True):
    '''
    Rig every included part in RIGPARTS (see rig_tail_constants).

    Arguments
        root (str): Name of rig; name of root group
        fk (bool): Build FK components
        ik (bool): Build IK components
    '''
    guard_unique_rigparts()
    # _build_single says why the performance scope and timer are used
    with rt_maya.build_performance_scope(), \
            rt_maya.build_timer('rig_tail_multiple') as timer, \
            rt_layout.recording(), rt_keep.keeping() as kept:
        with timer.phase('cleanup'):
            rt_cleanup.set_root(root)
            prepare_rebuild(kept, fk, ik)
            # Timed on its own, since duplicating the FK/IK chains here can
            # take a large part of the cleanup phase
            with rt_maya.timed('cleanup.set_joints'):
                rt_cleanup.set_joints_auto()
            rt_cleanup.cleanup_rig(fk, ik)
        with timer.phase('setup'):
            rt_cleanup.setup_rig(fk, ik)
        with timer.phase('build'):
            build_rig_tail(fk, ik)
        with timer.phase('connect'):
            rt_connect.connect_rig_tail(fk, ik)
        with timer.phase('layout'):
            rt_layout.sweep(skip=[rt_naming.fstr('', rt_constants.COG_CTRL)])
            rt_layout.relay()

def rig_tail_selected(root=None, fk=True, ik=True):
    '''
    Rig the chains of the selected joints.

    Select the first joint of each chain. The rig part and the end of each
    chain are found from the joint. The other included tails are built too.
    '''
    selected = cmds.ls(sl=True)
    if not selected:
        abort_build(logger, 'Select joint to rig tail')

    # The rig parts come from the selection below, so the check is on the
    # rig parts of those joints.
    guard_unique_rigparts(
        [r for r in (rt_naming.get_rigname(j, rt_constants.JOINT)
                     for j in selected if cmds.objectType(j, i='joint')) if r])

    # _build_single says why the performance scope and timer are used
    with rt_maya.build_performance_scope(), \
            rt_maya.build_timer('rig_tail_selected') as timer, \
            rt_layout.recording(), rt_keep.keeping() as kept:
        with timer.phase('cleanup'):
            rt_cleanup.set_root(root)
            # Rig parts first, then the BN restore, then the chains.
            # set_joints deletes the FK and IK chains the rig drives BN
            # through, so prepare_rebuild has to run before it.
            picked = []
            for jnt in selected:
                if cmds.objectType(jnt, i='joint'):
                    rigname = rt_naming.get_rigname(jnt, rt_constants.JOINT)
                    rt_cache.add_part(rigname)
                    # Selected by hand, so build it even if it was excluded
                    rt_cache.include_parts([rigname])
                    picked.append((rigname, jnt))
            prepare_rebuild(kept, fk, ik)
            for rigname, jnt in picked:
                rt_cleanup.set_joints(rigname, jnt)
            # The build covers the other included tails as well. Without new
            # FK and IK chains they would move a little at every build
            for rigname in rt_cache.active_parts():
                if rigname not in [r for r, _ in picked]:
                    rt_cleanup.set_joints(rigname)
            rt_cleanup.cleanup_rig(fk, ik)
        with timer.phase('setup'):
            rt_cleanup.setup_rig(fk, ik)
        with timer.phase('build'):
            build_rig_tail(fk, ik)
        with timer.phase('connect'):
            rt_connect.connect_rig_tail(fk, ik)
        with timer.phase('layout'):
            rt_layout.sweep(skip=[rt_naming.fstr('', rt_constants.COG_CTRL)])
            rt_layout.relay()

def guard_unique_rigparts(rignames=None):
    '''
    Stop the build when more than one joint chain in the scene has a rig
    part's name.

    Every node a build creates is named after its rig part, so two chains
    with one name would be wired into a single rig. Joint Chain Builder and
    Tail Setup can work with such a scene. A replacement tail can therefore
    stay beside the one it replaces until the build.

    It runs before cleanup. Stopping after that would leave the scene
    without a rig.

    Arguments
        rignames (list): Rig parts to check, or None for RIGPARTS
    '''
    duplicates = rt_cleanup.duplicate_rigparts(rignames)
    if not duplicates:
        return
    detail = '; '.join(
        f"{rigname}: {', '.join(paths)}" for rigname, paths in
        sorted(duplicates.items()))
    abort_build(logger,
        f'{len(duplicates)} rig part name(s) are carried by more than one '
        f'joint chain - {detail}. Give each chain its own rig part name '
        '(Joint Chain Builder can rename one), or remove the extra chain, '
        'then build again.')


# SETUP: TAIL SKELETON =================================================

def setup_tails(root=None, dry_run=None):
    '''
    Run rig_tail_setup.setup_tails, Tail Setup.

    Setup is optional and never runs during the build; it orients and
    mirrors the skeleton before it. See rig_tail_setup.

    Arguments
        root (str): Rig root name; sets rt_constants.ROOT when given
        dry_run (bool): Overrides MIRROR_DRYRUN; None uses the setting.
            When true, nothing is created, unbound or changed

    Return
        dict: the summary from rig_tail_setup.setup_tails
    '''
    # Imported here rather than at module scope so the Build tool stays
    # usable if Setup is unavailable. See the import block at the top.
    import rig_tail_setup as rt_setup

    return rt_setup.setup_tails(root=root, dry_run=dry_run)

def main():
    '''
    Open the Tail Builder window.
    '''
    # Reloaded here, not left to the import: the shelf button already
    # drops the UI module, but rt.main() typed in the Script Editor would
    # otherwise reopen the window from old code.
    import importlib
    import rig_tail_build_ui as rt_build_ui
    importlib.reload(rt_build_ui)
    return rt_build_ui.show_ui()

def main_setup():
    '''
    Open the Tail Setup window, which orients and mirrors the skeleton
    before the build.
    '''
    import importlib
    import rig_tail_setup_ui as rt_setup_ui
    importlib.reload(rt_setup_ui)
    return rt_setup_ui.show_ui()

def reopen_windows():
    '''
    Close the Rig Tail windows that are open, and open them again where they
    were. Tail Reload calls it, because a window left open would go on
    running the old code and settings.
    '''
    import importlib
    from rig_tail_qt import QtWidgets
    # By object name: the open windows come from modules that Tail Reload has
    # already dropped
    places = {widget.objectName(): widget.pos()
              for widget in QtWidgets.QApplication.topLevelWidgets()
              if widget.objectName() in WINDOWS and widget.isVisible()}
    for name, place in places.items():
        # show_ui closes the old window
        importlib.import_module(WINDOWS[name]).show_ui().move(place)
