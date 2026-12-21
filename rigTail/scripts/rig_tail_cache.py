"""
rig_tail_cache.py
author: Daisy Jane @gnitemouse

Cache operations for Rig Tail, over the persistent state in
rig_tail_constants.

Answers one question for the build: can the previous rig be reused, or
must it be fully torn down. A rebuild is needed (joints changed) if any
of:

    1. There's no cached BN joint list for this rigname in rt_constants.JOINTS_BN
        (fresh session or first build)
    2. Any cached BN/FK/IK joint no longer exists in scene
    3. Any BN joint moved more than JOINT_POS_TOLERANCE (scene units) from
        the positions stored in rt_constants.LAST_BUILD['joints_pos'] at the last
        build. Stored positions are refreshed on every call, so float drift
        from the rig driving the joints never accumulates into a rebuild.

Also owns the rig-part roster question every phase asks: which parts is
this run acting on (active_parts), and which are held back (excluded_parts).
And where a part joins the roster: RIGPARTS order is the cog's channel-box
order, so a part is inserted without moving the others (add_part).
Both live here because this is the leaf module Setup, cleanup, build and
connect all already import.

Functions:
    active_parts: Parts the run acts on (RIGPARTS minus RIGPARTS_EXCLUDE)
    excluded_parts: Parts held back from this run
    include_parts: Lift the exclusion on explicitly named parts
    is_built: Whether the scene holds a built rig for a part
    built_parts: Every rig part built in the scene, listed or not
    standing_parts: Parts a build must leave as they are
    scene_order: Rig parts in the order the cog's switches list them
    place_index / add_part / order_parts: add parts to the roster without
        moving the parts already in it
    validate_cache: Clear cache if RIGPARTS or ROOT changed
    validate_cache_structure: Check if control counts changed
    validate_cache_joints: Check if cached joints still exist
    cache_controls_ik: Cache IK controls for a rigname
    clear_control_cache: Clear all cached controls
    get_cached_controls_ik: Get cached IK controls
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

    Every build phase (cleanup, setup, build, connect) iterates this
    instead of RIGPARTS, so an excluded part is left exactly as it is -
    neither torn down nor rebuilt. Excluded names stay in RIGPARTS, so
    the roster-level questions (is the dashboard warranted, which cog
    attributes exist, which override conditions are stale) still see them.

    Falls back to the full RIGPARTS list on a session started before
    active_rigparts existed, since rig_tail_constants is never reloaded.

    Return:
        list: included rig part names, in RIGPARTS order
    """
    getter = rt_constants.active_rigparts
    return getter() if callable(getter) else list(rt_constants.RIGPARTS)


def excluded_parts():
    """
    Rig parts held back from the build, in RIGPARTS order.

    Return:
        list: excluded rig part names
    """
    active = set(active_parts())
    return [p for p in rt_constants.RIGPARTS if p not in active]


def include_parts(rignames):
    """
    Lift the exclusion on the given parts.

    The entry points that name their parts outright (rig_tail_single,
    rig_tail_selected) must build what was asked for: a stale entry in
    RIGPARTS_EXCLUDE would otherwise make the build a silent no-op. The
    roster-wide build (rig_tail_multiple) does not call this - there the
    exclusion is the user's current choice.

    Arguments:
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
    its rig stands, so this remembers where it was.

    Return:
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

    An unlisted part is recognized by its manifest or, on a rig built
    before there was one, by a base control carrying the TWIST divider every
    build gives it. The name alone is not enough: an autorigger's control can
    be named like a base control.

    Return:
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
    built part RIGPARTS does not list. Nothing scene-wide in a build may
    take what belongs to them.

    Return:
        list: rig part names
    """
    return excluded_parts() + [p for p in built_parts()
                               if p not in rt_constants.RIGPARTS]


def place_index(roster, name, anchor=None, scene=None):
    """
    Where a rig part joins a roster without moving any part already in it.

    Beside its neighbours on the cog when the scene still lists it (a part
    removed and added again goes back to its slot); otherwise right after
    anchor (a mirror target after its source); otherwise at the end.

    Arguments:
        roster (list): Rig part names in order; name not among them
        name (str): The part joining
        anchor (str): Part to follow when the scene does not place it
        scene (list): scene_order(), when the caller has it already

    Return:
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

    Return:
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

    Arguments:
        names (list): Rig part names

    Return:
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

    A part that left RIGPARTS keeps its joint lists while its rig stands:
    Remove Rig restores its skeleton from them. A part that joined is rebuilt
    in full, since the build settings may have changed while it was away.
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
    layout, and INDIV_FK adds or removes the per-joint FK controls, so
    reusing the previous nodes down the light path would mix two layouts.

    The BUILD MODE counts as structure too. cleanup_rigname only tears
    down the modes it is asked to build, so switching FK+IK to FK-only
    down the light path would leave the previous run's IK curves,
    clusters and spline handles standing, and the next FK+IK build would
    meet half an IK system it had not created. Forcing full teardown
    sends it through cleanup_rig, which runs across BOTH modes.

    Stored values are refreshed on every call.

    Arguments:
        fk (bool): FK is being built this run; None skips the mode check
        ik (bool): IK is being built this run; None skips the mode check

    Return:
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
    the OPM network, which perturbs world positions by float noise.

    Arguments:
        rigname (str): Name of rig component
        tol (float): Max per-joint position drift in scene units.
            Defaults to rt_constants.JOINT_POS_TOLERANCE.

    Return:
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
    Scan the scene for a rig part's IK controls and cache them.

    rig_tail_control is imported inside the call, since it imports this
    module in turn.

    Arguments:
        rigname (str): Name of rig component

    Return:
        tuple: (ik_controls, ik_ctrlgrps) dicts
    """
    global _CONTROL_CACHE
    if rigname not in _CONTROL_CACHE:
        import rig_tail_control as rt_control
        _CONTROL_CACHE[rigname] = rt_control.get_controls_ik(rigname)
    return _CONTROL_CACHE[rigname]


def clear_control_cache():
    """
    Drop every cached control, so the next read rescans the scene.

    Called at the start of each build and cleanup: the cache must never
    outlive the scene state it was read from.
    """
    global _CONTROL_CACHE
    _CONTROL_CACHE.clear()


def get_cached_controls_ik(rigname):
    """
    A rig part's IK controls, scanning the scene only on a cache miss.

    Arguments:
        rigname (str): Name of rig component

    Return:
        tuple: (ik_controls, ik_ctrlgrps) dicts
    """
    return cache_controls_ik(rigname)
