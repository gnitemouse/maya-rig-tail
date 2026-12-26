"""
# rig_tail_cache.py
author: Daisy Jane @gnitemouse

Tells a build which rig parts to work on, and whether the rig that is there
can be used again.

This header is a guide to the module. It explains the groups of rig parts,
the comparison with the last build, and what to watch for.

USING IT

        import rig_tail_cache as rt_cache
        for rigname in rt_cache.active_parts():     # in every build phase
            ...
        rt_cache.add_part('R_tail', anchor='L_tail')

WHICH RIG PARTS

    active_parts     the parts a build works on: RIGPARTS without the
                     excluded ones
    excluded_parts   the parts in RIGPARTS that are left alone
    built_parts      the parts that have a rig in the scene
    standing_parts   built parts that a build leaves alone, because they
                     are excluded or not in RIGPARTS

    The order of RIGPARTS is the order of the tails on the cog control.
    add_part puts a new part in its place without moving the others.

WHETHER THE RIG CAN BE USED AGAIN

    rig_tail_cleanup asks before it takes a rig down. The rig is taken down
    in full if one of these is true:

        the joints of the part aren't known yet, as in a new session
        a joint is missing, or there are more or fewer than before
        a joint moved further than JOINT_POS_TOLERANCE
        the control counts, INDIV_FK, or the choice of FK and IK changed

    The first three are checked for each part (validate_cache_joints), the
    last for the whole rig (validate_cache_structure). What the last build
    had is kept in rt_constants.LAST_BUILD.

THINGS TO WATCH FOR

    The validate functions also store the current state, so a second call
    compares with the first one. Call them once for each build.

    The record is in memory only. After Maya restarts, the first build takes
    every part down in full.

    This module is imported by most of the others. Import modules that need
    it inside a function, as cache_controls_ik does.

Functions:
    Rig parts:
        active_parts: the parts a build works on
        excluded_parts: the parts that are left alone
        include_parts: include excluded parts again
        is_built: whether a part has a rig in the scene
        built_parts: every part that has one
        standing_parts: the built parts that a build leaves alone
        scene_order: the parts in the order the cog lists them
        place_index: where a new part goes in a list of parts
        add_part: add a part to RIGPARTS
        order_parts: put a list of names in the order of RIGPARTS
    Last build:
        validate_cache: catch up with changes to RIGPARTS and ROOT
        validate_cache_structure: whether the rig's structure changed
        validate_cache_joints: whether the joints of a part changed
    IK controls:
        cache_controls_ik: find and store the IK controls of a part
        get_cached_controls_ik: the stored IK controls
        clear_control_cache: forget them
"""

import maya.cmds as cmds
from logger_config import logger_setup
import rig_tail_constants as rt_constants
import math

logger = logger_setup(__name__)

# Module-level control cache
_CONTROL_CACHE = {}


def active_parts():
    """
    Rig parts the build should act on: RIGPARTS minus RIGPARTS_EXCLUDE.

    Every build phase loops over this instead of RIGPARTS, so an excluded
    part is neither torn down nor rebuilt. Work for the whole roster, such
    as the attributes on the cog, still reads RIGPARTS.

    Falls back to the full RIGPARTS list when the loaded rig_tail_constants
    comes from older code without active_rigparts, since the Setup and
    Build launchers don't reload it.

    Return
        list: included rig part names, in RIGPARTS order
    """
    getter = rt_constants.active_rigparts
    return getter() if callable(getter) else list(rt_constants.RIGPARTS)


def excluded_parts():
    """
    Rig parts held back from the build, in RIGPARTS order.

    Return
        list: excluded rig part names
    """
    active = set(active_parts())
    return [p for p in rt_constants.RIGPARTS if p not in active]


def include_parts(rignames):
    """
    Lift the exclusion on the given parts.

    For the builds that name their parts (rig_tail_single,
    rig_tail_selected), which must build what was asked for.
    rig_tail_multiple doesn't call this, since the exclusion is the user's
    choice there.

    Arguments
        rignames (list): Rig part names to include
    """
    excluded = rt_constants.RIGPARTS_EXCLUDE or []
    named = set(rignames)
    keep = [p for p in excluded if p not in named]
    if len(keep) != len(excluded):
        lifted = [p for p in excluded if p in named]
        logger.debug(f"Building named parts: lifting exclusion on "
                     f"{', '.join(lifted)}")
        rt_constants.RIGPARTS_EXCLUDE = keep


def scene_order():
    """
    The rig parts the scene's cog has an IKFK switch for, in the order the
    channel box lists them. A part taken off RIGPARTS keeps its switch while
    its rig is in the scene, so this remembers where it was.

    Return
        list: rig part names; [] without a cog
    """
    import rig_tail_naming as rt_naming
    cog = rt_naming.fstr('', rt_constants.COG_CTRL)
    if not cmds.objExists(cog):
        return []
    retired = rt_constants.ALL_PREFIX.rstrip('_')
    out = []
    for attr in cmds.listAttr(cog, ud=True) or []:
        rigname = rt_naming.get_rigname(attr, rt_constants.IKFK)
        if rigname and rigname != retired and rigname not in out:
            out.append(rigname)
    return out


def is_built(name):
    """
    True when the scene holds a built rig for this part: its manifest or
    its base control.
    """
    import rig_tail_meta as rt_meta
    import rig_tail_naming as rt_naming
    try:
        if rt_meta.find_rig(name, namespace=''):
            return True
    except Exception:
        pass
    return cmds.objExists(rt_naming.fstr(name, rt_constants.BASECTRL))


def built_parts():
    """
    Every rig part with a built rig in the scene, whether or not RIGPARTS
    lists it.

    An unlisted part is recognized by its manifest or, on a rig built by a
    version without manifests, by a base control with the TWIST divider
    every build gives it. The name alone isn't enough: an autorigger's
    control can be named like a base control.

    Return
        list: the listed parts in RIGPARTS order, then the rest by name
    """
    import rig_tail_meta as rt_meta
    import rig_tail_naming as rt_naming
    try:
        found = {rig.rigname for rig in rt_meta.find_rigs('')}
    except ValueError as err:
        # A manifest from a newer version: go by the base controls
        logger.warning(str(err))
        found = set()
    before, after = rt_naming.fstr('*', rt_constants.BASECTRL).split('*')
    for ctrl in cmds.ls(f'{before}*{after}', type='transform') or []:
        if cmds.attributeQuery(rt_constants.TWIST_DIVIDER[0], n=ctrl, ex=True):
            leaf = ctrl.split('|')[-1]
            found.add(leaf[len(before):len(leaf) - len(after)])
    listed = [p for p in rt_constants.RIGPARTS if p in found or is_built(p)]
    return listed + sorted(found - set(listed))


def standing_parts():
    """
    The rig parts a build leaves as they are: the excluded ones, and any
    built part RIGPARTS doesn't list. Nothing a build does to the whole
    scene may take what belongs to them.

    Return
        list: rig part names
    """
    return excluded_parts() + [p for p in built_parts()
                               if p not in rt_constants.RIGPARTS]


def place_index(roster, name, anchor=None, scene=None):
    """
    Where a rig part joins a roster without moving any part already in it.

    Beside its neighbors on the cog when the scene still lists it (a part
    removed and added again goes back to its slot); otherwise right after
    anchor (a mirror target after its source); otherwise at the end.

    Arguments
        roster (list): Rig part names in order; name not among them
        name (str): The part joining
        anchor (str): Part to follow when the scene doesn't place it
        scene (list): scene_order(), when the caller has it already

    Return
        int: index to insert at
    """
    scene = scene_order() if scene is None else scene
    if name in scene:
        i = scene.index(name)
        for before in reversed(scene[:i]):
            if before in roster:
                return roster.index(before) + 1
        for after in scene[i + 1:]:
            if after in roster:
                return roster.index(after)
    if anchor in roster:
        return roster.index(anchor) + 1
    return len(roster)


def add_part(name, anchor=None):
    """
    Add a rig part to RIGPARTS in place (see place_index), leaving every
    other part where it is.

    Return
        bool: True when RIGPARTS gained the name
    """
    if not name or name in rt_constants.RIGPARTS:
        return False
    rt_constants.RIGPARTS.insert(
        place_index(rt_constants.RIGPARTS, name, anchor), name)
    return True


def order_parts(names):
    """
    A roster of these names: the ones RIGPARTS lists in its order, then
    each of the rest placed as add_part would, new names alphabetically.

    Arguments
        names (list): Rig part names

    Return
        list: the names in roster order
    """
    scene = scene_order()
    out = [p for p in rt_constants.RIGPARTS if p in names]
    for name in sorted(n for n in set(names) if n not in out):
        out.insert(place_index(out, name, scene=scene), name)
    return out


def validate_cache():
    """
    Bring the cache in step when RIGPARTS or ROOT differ from the
    LAST_BUILD state.

    A part that left RIGPARTS keeps its joint lists while its rig is in the
    scene: Remove Rig restores its skeleton from them. A part that joined is
    rebuilt in full, since the build settings may have changed while it was
    away.
    """
    # Check if RIGPARTS changed
    if set(rt_constants.RIGPARTS) != set(rt_constants.LAST_BUILD['rigparts']):
        removed = set(rt_constants.LAST_BUILD['rigparts']) - set(rt_constants.RIGPARTS)
        added = set(rt_constants.RIGPARTS) - set(rt_constants.LAST_BUILD['rigparts'])

        for rigname in added:
            rt_constants.LAST_BUILD['joints_pos'].pop(rigname, None)
        for rigname in removed:
            if is_built(rigname):
                continue
            rt_constants.JOINTS_FK.pop(rigname, None)
            rt_constants.JOINTS_IK.pop(rigname, None)
            rt_constants.JOINTS_BN.pop(rigname, None)

        logger.debug(f'RIGPARTS changed. Removed: {removed}, Added: {added}')
        rt_constants.LAST_BUILD['rigparts'] = rt_constants.RIGPARTS.copy()

    # Check if ROOT changed
    if rt_constants.ROOT != rt_constants.LAST_BUILD['root']:
        logger.debug(f"ROOT changed: '{rt_constants.LAST_BUILD['root']}' -> '{rt_constants.ROOT}'")
        rt_constants.LAST_BUILD['root'] = rt_constants.ROOT


def validate_cache_structure(fk=None, ik=None):
    """
    Whether the rig structure changed since the last build, which forces
    the full teardown path.

    NUM_CTRL_FK and NUM_CTRL_IK set the SDK group, curve CV and cluster
    layout, and INDIV_FK adds or removes the FK control of each joint, so
    reusing the previous nodes on the light path would mix two layouts.

    The build mode counts as structure too. The light path only touches the
    modes being built, so after a change from FK+IK to FK it would leave the
    old IK curves, clusters and handles in the scene.

    The stored values are updated on every call.

    Arguments
        fk (bool): FK is being built this run; None skips the mode check
        ik (bool): IK is being built this run; None skips the mode check

    Return
        bool: True if the structure changed (full rebuild needed)
    """
    prev_fk = rt_constants.LAST_BUILD.get('num_ctrl_fk')
    prev_ik = rt_constants.LAST_BUILD.get('num_ctrl_ik')
    prev_indiv = rt_constants.LAST_BUILD.get('indiv_fk')
    prev_mode = rt_constants.LAST_BUILD.get('build_mode')
    rt_constants.LAST_BUILD['num_ctrl_fk'] = rt_constants.NUM_CTRL_FK
    rt_constants.LAST_BUILD['num_ctrl_ik'] = rt_constants.NUM_CTRL_IK
    rt_constants.LAST_BUILD['indiv_fk'] = rt_constants.INDIV_FK
    mode = None if fk is None and ik is None else (bool(fk), bool(ik))
    if mode is not None:
        rt_constants.LAST_BUILD['build_mode'] = mode

    if prev_fk is None and prev_ik is None:
        # No recorded build in this session: joint validation decides
        return False
    changed = (prev_fk != rt_constants.NUM_CTRL_FK
               or prev_ik != rt_constants.NUM_CTRL_IK
               or prev_indiv != rt_constants.INDIV_FK)
    mode_changed = (mode is not None and prev_mode is not None
                    and prev_mode != mode)
    if mode_changed:
        logger.debug(f'Build mode changed: (fk, ik) {prev_mode} -> {mode}. '
                     f'Full rebuild.')
    if changed:
        logger.debug(f'Structure changed: NUM_CTRL_FK '
                    f'{prev_fk} -> {rt_constants.NUM_CTRL_FK}, NUM_CTRL_IK '
                    f'{prev_ik} -> {rt_constants.NUM_CTRL_IK}, INDIV_FK '
                    f'{prev_indiv} -> {rt_constants.INDIV_FK}. Full rebuild.')
    return changed or mode_changed


def validate_cache_joints(rigname, tol=None):
    """
    Whether a rig part's cached joints still exist in the scene and still
    sit where the last build left them.

    Positions are compared per joint by Euclidean distance within tol
    rather than exactly: building the rig drives the BN joints through
    the OPM network, which moves world positions by float noise.

    Arguments
        rigname (str): Name of rig component
        tol (float): Most a joint may have moved, in scene units.
            Defaults to rt_constants.JOINT_POS_TOLERANCE.

    Return
        bool: True if joints changed (full rebuild needed)
    """
    if tol is None:
        tol = rt_constants.JOINT_POS_TOLERANCE

    if rigname not in rt_constants.JOINTS_BN:
        return True  # No cache, need rebuild

    # Check if cached joints exist in scene
    for joint_dict in [rt_constants.JOINTS_BN, rt_constants.JOINTS_FK, rt_constants.JOINTS_IK]:
        if rigname in joint_dict:
            for jnt in joint_dict[rigname]:
                if not cmds.objExists(jnt):
                    logger.warning(f"Cached joint '{jnt}' no longer exists")
                    return True  # Joints changed

    # Compare current joint positions against last build within tolerance
    stored_pos = rt_constants.LAST_BUILD.get('joints_pos', {}).get(rigname)
    current_pos = [cmds.xform(j, q=1, ws=1, t=1)
                   for j in rt_constants.JOINTS_BN[rigname]]
    rt_constants.LAST_BUILD.setdefault('joints_pos', {})[rigname] = current_pos

    if stored_pos is None or len(stored_pos) != len(current_pos):
        logger.debug(f'{rigname}: No stored joint positions, rebuild needed')
        return True

    for jnt, old, new in zip(rt_constants.JOINTS_BN[rigname], stored_pos, current_pos):
        dist = math.dist(old, new)
        if dist > tol:
            logger.debug(f"{rigname}: '{jnt}' moved {dist:.4f} (tol {tol})")
            return True

    return False  # Joints unchanged


def cache_controls_ik(rigname):
    """
    Find a rig part's IK controls in the scene and store them.

    rig_tail_control is imported inside the call, since it imports this
    module in turn.

    Arguments
        rigname (str): Name of rig component

    Return
        tuple: (ik_controls, ik_ctrlgrps) dicts
    """
    global _CONTROL_CACHE
    if rigname not in _CONTROL_CACHE:
        import rig_tail_control as rt_control
        _CONTROL_CACHE[rigname] = rt_control.get_controls_ik(rigname)
    return _CONTROL_CACHE[rigname]


def clear_control_cache():
    """
    Drop every stored control, so the next read searches the scene again.

    Called at the start of each build and cleanup: the cache must never
    outlast the scene it was read from.
    """
    global _CONTROL_CACHE
    _CONTROL_CACHE.clear()


def get_cached_controls_ik(rigname):
    """
    A rig part's IK controls, searching the scene only when none are
    stored.

    Arguments
        rigname (str): Name of rig component

    Return
        tuple: (ik_controls, ik_ctrlgrps) dicts
    """
    return cache_controls_ik(rigname)
