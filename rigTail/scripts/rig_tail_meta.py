'''
# rig_tail_meta.py
author: Daisy Jane @gnitemouse

The rig manifest: a node in the scene that says what a built tail is made
of.

This header is a guide to the module. It starts with reading a tail, then
says what the manifest holds and when it is written, and ends with how to
add to it.

USING IT

        import rig_tail_meta as rt_meta
        rig = rt_meta.find_rig('C_tail')
        rig.controls()                      # every control, base first
        rig.mode_controls('fk')             # the ones that pose FK
        rig.modes[rig.mode()]               # the name of the current mode

    find_rigs() returns every tail in the scene, and rig_from_node(node)
    returns the tail a control or joint belongs to. Each one is a RigPart.
    A RigPart reads the scene every time, so one that you keep across a
    rebuild describes the rebuilt rig.

WHY THERE IS A MANIFEST

    The build knows its rig through rig_tail_constants and what the session
    remembers. An animator's session has neither. The scene usually
    references the rig under a namespace, and may have been opened without
    ever loading the build. The manifest holds what they need inside the
    scene.

HOW IT IS WRITTEN

    1. Every build writes one network node per tail, at the end of the
       connect phase (write_manifest). A full teardown deletes it.
    2. The nodes of the rig are recorded as message connections, one list
       for each kind (NODE_LISTS), base to tip. Connections still work
       under a namespace, in a reference and after a rename.
    3. Everything else is a plain attribute: the modes, the attribute names
       of the switches, the control counts.
    4. _rest_fit stores where each control and cluster of the IK modes sits
       at rest, relative to its nearest joint. rig_tail_matchpose needs it
       to match out of FK. It is measured only when those controls are at
       rest. A rebuild of a posed rig keeps the values it had.

HOW MODES AND DIALS ARE READ

    A mode has a name and a kind. The build gives each mode its behavior by
    its place in the list, so the kind stays right when a mode is renamed.
    mode_index accepts a name, a kind or an index.

    Under the Main Controller, inherits() says whether the tail takes its
    dials from ALL TAILS. inherited_dials() pairs each dial of the base
    control with the ALL TAILS dial that replaces it. It reads the pairs
    off the condition nodes, so it holds for any set of dials.

    set_inherit(False) copies the ALL TAILS values, keys and driven keys to
    the tail's own dials and then switches the flag, so nothing moves.
    set_inherit(True) only switches the flag. A keyed, driven or locked
    flag raises ValueError, and so does a dial of the tail's own that the
    copy would overwrite while it is locked or driven.

WHAT COUNTS AS DRIVEN

    A key on the time slider can be written over. Anything else that feeds
    a channel sets its value again later: a driven key, an animation layer,
    a connection, an expression, a constraint. blocked_by returns what it
    is, and counts a connection to the whole translate or rotate too. The
    modules that write to controls ask it, animated or check_switch first.
    rig_tail_space is the exception: its own _blocked checks a control's
    Space, translate and rotate together by the same rule, except that a
    locked rotation doesn't count.

ADDING TO IT

    A new list of nodes: add it to NODE_LISTS, record it in write_manifest,
    and give RigPart a property. nodes() returns an empty list for a
    manifest that was written without it.

    Raise MANIFEST_VERSION when the layout changes, and say in the comment
    next to it what the version added. A reader refuses a manifest with a
    higher version than it knows. rig_tail_meta_test checks both halves.

THINGS TO WATCH FOR

    The functions under Reader run in an animator's scene. They import only
    Maya and the standard library, and never read rig_tail_constants, whose
    values there may describe another rig. The functions under Writer
    import the build modules when they are called.
    rig_tail_meta_test.test_reader_containment checks both rules.

    Don't look for a manifest by name. find_rigs looks for the MARKER
    attribute, which also finds a renamed one.

    A rig built before v1.1 under the Main Controller, and not rebuilt
    since, takes its mode from ALL IKFK on the cog while it inherits.
    mode_plug() returns that plug, and writing to it switches every tail
    that follows it.

    Older manifests have no restFit (before version 2) or spaceCtrls
    (before version 3).

Functions:
    Writer:
        write_manifest: create or refresh one tail's manifest
        remove_manifest: delete one tail's manifest
        rename_manifest: follow the renaming of a rig part
        manifest_name: the node name of a tail's manifest
    Reader:
        find_rigs: every tail in the scene, or in one namespace
        find_rig: one tail by name
        rig_from_node: the tail a control or joint belongs to
        rig_label: a tail's name for a message, told apart from others
        RigPart: what one manifest says
        rig_scale: the scale a tail is under
        animated: whether a channel is driven, and whether by keys
        blocked_by: what keeps a channel from being set
        check_switch: refuse a mode switch that can't be set
        copy_channel, clear_channel: copy a channel with its keys, or free it
'''

import json

import maya.cmds as cmds
import maya.api.OpenMaya as om

# 2: restFit, the rest frames rig_tail_matchpose fits FK poses with
# 3: spaceCtrls, the controls with a space switch (rig_tail_space)
MANIFEST_VERSION = 3

# Marker attribute: a network node that has it is a manifest. Discovery
# goes by this rather than by node name, so a renamed or namespaced
# manifest is still found.
MARKER = 'rigTailManifest'
NAME_TEMPLATE = '{rigname}_rigTail_meta'

# Mode kinds, positional like rig_tail_constants.IKFK_MODES_ALL: the build
# maps behavior to a mode by its position, so the manifest records the
# kind of each slot and a custom mode name never changes what it means.
MODE_KINDS = ('spline', 'ik', 'float', 'fk')

# Multi message attributes, one per list of nodes. Order within each list
# is the build's order (base to tip), kept by the multi index.
NODE_LISTS = (
    'bnJoints', 'fkJoints', 'ikJoints',
    'splineCtrls', 'ikCtrls', 'floatCtrls', 'upvecCtrls',
    'varFkCtrls', 'indivFkCtrls',
    'clusters', 'upvecClusters', 'spaceCtrls',
)
# Single message attributes
NODE_SINGLES = ('cog', 'baseCtrl')
# String attributes
STRINGS = ('rigName', 'modes', 'modeKinds', 'switchAttr', 'resolvedAttr',
           'overrideAttr', 'allAttr', 'side', 'mirrorPartner', 'restFit')

# The control lists restFit covers, by the key it stores each under
REST_FIT_LISTS = (('spline', 'splineCtrls'), ('ik', 'ikCtrls'),
                  ('float', 'floatCtrls'), ('upvec', 'upvecCtrls'))
# Integer attributes
INTS = ('version', 'numCtrlIk', 'numCtrlFk')
BOOLS = ('buildFk', 'buildIk', 'indivFk')


# WRITER ===============================================================

def manifest_name(rigname):
    '''Node name of a rig part's manifest.'''
    return NAME_TEMPLATE.format(rigname=rigname)


def _ensure_attrs(node):
    if not cmds.attributeQuery(MARKER, n=node, ex=True):
        cmds.addAttr(node, ln=MARKER, at='bool', dv=True)
    for attr in NODE_LISTS:
        if not cmds.attributeQuery(attr, n=node, ex=True):
            cmds.addAttr(node, ln=attr, at='message', multi=True,
                         indexMatters=True)
    for attr in NODE_SINGLES:
        if not cmds.attributeQuery(attr, n=node, ex=True):
            cmds.addAttr(node, ln=attr, at='message')
    for attr in STRINGS:
        if not cmds.attributeQuery(attr, n=node, ex=True):
            cmds.addAttr(node, ln=attr, dt='string')
    for attr in INTS:
        if not cmds.attributeQuery(attr, n=node, ex=True):
            cmds.addAttr(node, ln=attr, at='long')
    for attr in BOOLS:
        if not cmds.attributeQuery(attr, n=node, ex=True):
            cmds.addAttr(node, ln=attr, at='bool')


def _clear_connections(node):
    '''Drop every recorded node, so a rebuild cannot leave a stale index.'''
    for attr in NODE_LISTS:
        for i in cmds.getAttr(f'{node}.{attr}', multiIndices=True) or []:
            cmds.removeMultiInstance(f'{node}.{attr}[{i}]', b=True)
    for attr in NODE_SINGLES:
        for src in cmds.listConnections(f'{node}.{attr}', s=True, d=False,
                                        p=True) or []:
            cmds.disconnectAttr(src, f'{node}.{attr}')


def _record(node, attr, nodes):
    '''Connect each existing node's message into node.attr[i], in order.'''
    for i, item in enumerate(n for n in nodes if n and cmds.objExists(n)):
        cmds.connectAttr(f'{item}.message', f'{node}.{attr}[{i}]', f=True)


def write_manifest(rigname, fk, ik):
    '''
    Create or refresh one rig part's manifest. Runs at the end of the
    connect phase, when every node it records exists and has its final
    name.

    The node is reused across rebuilds, so anything another tool adds to
    it survives, but every recorded connection is cleared and rewritten:
    a rebuild that changed a control count must not leave the old count's
    last controls listed.

    Arguments
        rigname (str): Rig part name
        fk (bool): FK was built
        ik (bool): IK was built

    Return
        str: the manifest node
    '''
    import rig_tail_constants as rt_constants
    import rig_tail_naming as rt_naming
    import rig_tail_control as rt_control
    import rig_tail_ctrlall as rt_ctrlall
    import rig_tail_space as rt_space

    node = manifest_name(rigname)
    if not cmds.objExists(node):
        node = cmds.createNode('network', n=node, ss=True)
    _ensure_attrs(node)
    _clear_connections(node)

    cog = rt_naming.fstr('', rt_constants.COG_CTRL)
    basectrl = rt_naming.fstr(rigname, rt_constants.BASECTRL)
    for attr, target in (('cog', cog), ('baseCtrl', basectrl)):
        if cmds.objExists(target):
            cmds.connectAttr(f'{target}.message', f'{node}.{attr}', f=True)

    _record(node, 'bnJoints', rt_constants.JOINTS_BN.get(rigname, []))
    _record(node, 'fkJoints', rt_constants.JOINTS_FK.get(rigname, []) if fk else [])
    _record(node, 'ikJoints', rt_constants.JOINTS_IK.get(rigname, []) if ik else [])

    if ik:
        controls, _ = rt_control.get_controls_ik(rigname)
        _record(node, 'splineCtrls', controls['spline'])
        _record(node, 'ikCtrls', controls['ik'])
        _record(node, 'floatCtrls', controls['float'])
        _record(node, 'upvecCtrls', controls['upvec'])
        _record(node, 'clusters', [
            rt_naming.fstr(rigname, rt_constants.CLUSTER_HANDLE,
                           rt_constants.TYPE_IK, NN)
            for NN in range(1, rt_constants.NUM_CTRL_IK + 1)])
        _record(node, 'upvecClusters', [
            rt_naming.fstr(rigname, rt_constants.CLUSTER_UPV_HANDLE,
                           rt_constants.TYPE_IK, TAG=tag)
            for tag in ('base', 'end')])
    if fk:
        # The variable-FK control names have no type prefix and count from
        # 1; the per-joint ones have FK and count from 0, one per joint
        _record(node, 'varFkCtrls', [
            rt_naming.fstr(rigname, rt_constants.CONTROL, '', NN)
            for NN in range(1, rt_constants.NUM_CTRL_FK + 1)])
        if rt_constants.INDIV_FK:
            _record(node, 'indivFkCtrls', [
                rt_naming.fstr(rigname, rt_constants.CONTROL,
                               rt_constants.TYPE_FK, i)
                for i in range(len(rt_constants.JOINTS_FK.get(rigname, [])))])
    _record(node, 'spaceCtrls', rt_space.built_space_controls(rigname, ik))

    # The switch only exists when IK was built; an FK-only rig has one mode
    modes = list(rt_constants.IKFK_MODES) if ik else []
    switch = rt_naming.fstr(rigname, rt_constants.IKFK)
    resolved = rt_naming.fstr(rigname, rt_constants.IKFK_RESOLVED)
    override = rt_naming.fstr(rigname, rt_constants.OVERRIDE)
    all_ikfk = rt_ctrlall.all_attr('ikfk')

    def on_cog(attr):
        return attr if (cmds.objExists(cog)
                        and cmds.attributeQuery(attr, n=cog, ex=True)) else ''

    partner, side = '', ''
    pairs, _ = rt_naming.find_mirror_pairs(rt_constants.RIGPARTS)
    for a, b in pairs:
        if rigname in (a, b):
            partner = b if rigname == a else a
    m = rt_naming.SIDE_RE.match(rigname)
    if m:
        side = m.group(1).upper()

    strings = {
        'rigName': rigname,
        'modes': ':'.join(modes),
        'modeKinds': ':'.join(MODE_KINDS[:len(modes)]),
        'switchAttr': on_cog(switch),
        'resolvedAttr': on_cog(resolved),
        'overrideAttr': on_cog(override),
        'allAttr': on_cog(all_ikfk),
        'side': side,
        'mirrorPartner': partner,
    }
    for attr, value in strings.items():
        cmds.setAttr(f'{node}.{attr}', value, type='string')
    ints = {'version': MANIFEST_VERSION,
            'numCtrlIk': rt_constants.NUM_CTRL_IK if ik else 0,
            'numCtrlFk': rt_constants.NUM_CTRL_FK if fk else 0}
    for attr, value in ints.items():
        cmds.setAttr(f'{node}.{attr}', value)
    bools = {'buildFk': bool(fk), 'buildIk': bool(ik),
             'indivFk': bool(fk and rt_constants.INDIV_FK)}
    for attr, value in bools.items():
        cmds.setAttr(f'{node}.{attr}', value)

    if ik:
        fit = _rest_fit(RigPart(node))
        if fit is not None:
            cmds.setAttr(f'{node}.restFit', json.dumps(fit), type='string')
    else:
        cmds.setAttr(f'{node}.restFit', '', type='string')
    return node


def _rest_fit(rig):
    '''
    Where each IK-family control and cluster sits relative to its nearest
    BN joint, measured at rest: what rig_tail_matchpose places them by when
    fitting an FK pose, which has no controls of these modes to read.

    Controls are stored as whole matrices in the joint's unscaled frame,
    clusters as pivot points in it. Measured only when every one of these
    controls is at rest (translate and rotate zero); a rebuild run over a
    posed rig returns None and the manifest keeps the frames it had.

    Return
        dict or None: {'spline' | 'ik' | 'float' | 'upvec': [[joint, m16]],
            'clusters': [[joint, [x, y, z]]], 'scale': float}, lists in
            manifest order
    '''
    lists = {key: rig.nodes(attr) for key, attr in REST_FIT_LISTS}
    for ctrls in lists.values():
        for ctrl in ctrls:
            for attr in ('translate', 'rotate'):
                if any(abs(v) > 1e-6 for v in cmds.getAttr(f'{ctrl}.{attr}')[0]):
                    return None
    joints = rig.bn_joints
    if not joints:
        return None
    frames = [_unscaled(_world(j)) for j in joints]
    points = [om.MPoint(cmds.xform(j, q=True, ws=True, t=True)) for j in joints]

    def nearest(point):
        return min(range(len(points)), key=lambda i: (points[i] - point).length())

    fit = {}
    for key, ctrls in lists.items():
        rows = []
        for ctrl in ctrls:
            world = _world(ctrl)
            j = nearest(om.MPoint(world[12], world[13], world[14]))
            rows.append([j, list(world * frames[j].inverse())])
        fit[key] = rows
    rows = []
    for cluster in rig.clusters:
        pivot = om.MPoint(cmds.xform(cluster, q=True, ws=True, rp=True))
        j = nearest(pivot)
        local = pivot * frames[j].inverse()
        rows.append([j, [local.x, local.y, local.z]])
    fit['clusters'] = rows
    # Offsets are in scene units at this scale; a fit at another global
    # scale multiplies them by the base control's scale over this one
    fit['scale'] = rig_scale(rig)
    return fit


def rig_scale(rig):
    '''The uniform scale the rig is under, read off its base control.'''
    if not rig.basectrl:
        return 1.0
    return om.MTransformationMatrix(_world(rig.basectrl)).scale(om.MSpace.kWorld)[0]


def _world(node):
    return om.MMatrix(cmds.getAttr(f'{node}.worldMatrix[0]'))


def _unscaled(matrix):
    '''A world matrix with its scale and shear taken out: a joint's frame.'''
    tm = om.MTransformationMatrix(matrix)
    tm.setScale((1.0, 1.0, 1.0), om.MSpace.kWorld)
    tm.setShear((0.0, 0.0, 0.0), om.MSpace.kWorld)
    return tm.asMatrix()


def remove_manifest(rigname):
    '''
    Delete one rig part's manifest. Called from the full teardown, so a
    torn-down part is never described by a manifest pointing at nothing.
    '''
    node = manifest_name(rigname)
    if cmds.objExists(node):
        cmds.delete(node)


def rename_manifest(old, new):
    '''
    Bring a manifest's rigName in step after rig_tail_cleanup.rename_rigpart
    has renamed its node. The node name follows the rename on its own; the
    string attribute does not.
    '''
    node = manifest_name(new)
    if cmds.objExists(node) and cmds.attributeQuery('rigName', n=node, ex=True):
        if cmds.getAttr(f'{node}.rigName') == old:
            cmds.setAttr(f'{node}.rigName', new, type='string')


# READER ===============================================================

def _is_manifest(node):
    return (cmds.objExists(node) and cmds.nodeType(node) == 'network'
            and cmds.attributeQuery(MARKER, n=node, ex=True))


def _same_node(a, b):
    '''Whether two names are one node, however each is spelled.'''
    return cmds.ls(a, uuid=True) == cmds.ls(b, uuid=True)


def _source_plug(plug):
    '''The plug connected into plug, or None.'''
    src = cmds.listConnections(plug, s=True, d=False, p=True) or []
    return src[0] if src else None


def _drivers(plug):
    '''The nodes that drive a channel, or the compound it is part of.'''
    # A connection to translate isn't listed on translateX
    node, attr = plug.split('.', 1)
    parent = cmds.attributeQuery(attr, n=node, listParent=True) or []
    return cmds.listConnections([plug] + [f'{node}.{p}' for p in parent],
                                s=True, d=False, scn=True) or []


def _on_time(node):
    '''Whether a node is a curve of keys on the time slider.'''
    return cmds.nodeType(node).startswith('animCurveT')


def animated(plug):
    '''
    (driven, by keys on the time slider) for a channel. A driven key is
    driven and not animated.
    '''
    src = _drivers(plug)
    return bool(src), bool(src) and all(_on_time(s) for s in src)


def blocked_by(plug):
    '''
    What keeps a channel from being set: 'locked', or 'driven by' and the
    node when anything but keys drives it. None when it can be set.
    '''
    if cmds.getAttr(plug, lock=True):
        return 'locked'
    other = [s for s in _drivers(plug) if not _on_time(s)]
    return f'driven by {other[0]}' if other else None


def check_switch(plug):
    '''Raise ValueError if a switch is locked or driven by anything but keys.'''
    why = blocked_by(plug)
    if why:
        raise ValueError(f'{plug} is {why}; cannot switch it')


def _same_drive(a, b):
    '''
    Whether one plug drives both channels, or a driven key and an exact
    copy of it do.
    '''
    src = [_source_plug(a), _source_plug(b)]
    if None in src or src[0] == src[1]:
        return src[0] == src[1] is not None
    curves = [s.split('.', 1)[0] for s in src]
    if not all(cmds.nodeType(c).startswith('animCurveU') for c in curves):
        return False
    shape = [(_source_plug(f'{c}.input'),
              cmds.keyframe(c, q=True, floatChange=True, valueChange=True),
              cmds.keyTangent(c, q=True, ia=True, oa=True, iw=True, ow=True),
              cmds.getAttr(f'{c}.preInfinity'), cmds.getAttr(f'{c}.postInfinity'))
             for c in curves]
    return shape[0] == shape[1]


def clear_channel(plug):
    '''Take whatever drives plug off it, deleting an animCurve left driving nothing.'''
    src = _source_plug(plug)
    if src is None:
        return
    cmds.disconnectAttr(src, plug)
    node = src.split('.', 1)[0]
    if (cmds.nodeType(node).startswith('animCurve')
            and not cmds.listConnections(node, s=False, d=True)):
        cmds.delete(node)


def copy_channel(src, dst):
    '''
    Make dst hold what src holds at every frame: a copy of src's animCurve
    when it has keys or a driven key, the same driver when something else
    drives it, its value otherwise. Whatever drove dst before is taken off.
    '''
    clear_channel(dst)
    driver = _source_plug(src)
    if driver is None:
        cmds.setAttr(dst, cmds.getAttr(src))
        return
    node = driver.split('.', 1)[0]
    if cmds.nodeType(node).startswith('animCurve'):
        # Named for its new plug, outside any namespace: a referenced rig's
        # namespace is read-only
        name = dst.split('|')[-1].split(':')[-1].replace('.', '_')
        curve = cmds.duplicate(node, n=name)[0]
        # The driver of a driven key, which duplicate leaves out
        feed = _source_plug(f'{node}.input')
        if feed:
            cmds.connectAttr(feed, f'{curve}.input')
        cmds.connectAttr(f'{curve}.output', dst)
    else:
        cmds.connectAttr(driver, dst)


def _namespace(node):
    '''The namespace a node sits in, '' for the root namespace.'''
    leaf = node.split('|')[-1]
    return leaf.rpartition(':')[0]


def find_rigs(namespace=None):
    '''
    Every rig part manifest in the scene.

    Arguments
        namespace (str): Only manifests in this namespace ('' for the root
            namespace); None for every namespace

    Return
        list: RigPart per manifest, sorted by namespace then rig name
    '''
    rigs = [RigPart(n) for n in cmds.ls(type='network') or []
            if cmds.attributeQuery(MARKER, n=n, ex=True)]
    if namespace is not None:
        namespace = namespace.strip(':')
        rigs = [r for r in rigs if r.namespace == namespace]
    return sorted(rigs, key=lambda r: (r.namespace, r.rigname))


def find_rig(rigname, namespace=None):
    '''
    One rig part by its name.

    Arguments
        rigname (str): Rig part name as it was built ('C_tail')
        namespace (str): Namespace to look in; None accepts any, as long as
            only one namespace holds that rig part

    Return
        RigPart or None

    Raises
        ValueError: the rig part exists in more than one namespace and none
            was named, as with two referenced characters that each have a
            'C_tail'
    '''
    matches = [r for r in find_rigs(namespace) if r.rigname == rigname]
    if len(matches) > 1:
        spaces = ', '.join(repr(r.namespace) for r in matches)
        raise ValueError(f"'{rigname}' is in several namespaces ({spaces}); "
                         f'name one')
    return matches[0] if matches else None


def rig_label(rig):
    '''
    A tail's name for a message or a result: its rig name, with the
    namespace in front when another tail in the scene has the same name.
    '''
    same = [r for r in find_rigs() if r.rigname == rig.rigname]
    if len(same) > 1 and rig.namespace:
        return f'{rig.namespace}:{rig.rigname}'
    return rig.rigname


def rig_from_node(node):
    '''
    The rig part a node belongs to: any control, joint or cluster the
    manifest records, or the manifest itself.

    Return
        RigPart or None
    '''
    if not cmds.objExists(node):
        return None
    if _is_manifest(node):
        return RigPart(node)
    for dst in cmds.listConnections(f'{node}.message', s=False, d=True,
                                    type='network') or []:
        if _is_manifest(dst):
            return RigPart(dst)
    return None


class RigPart(object):
    '''
    One rig part as its manifest describes it.

    Every accessor reads the scene when called, so a RigPart held across a
    rebuild describes the rebuilt rig.
    '''

    def __init__(self, node):
        if not _is_manifest(node):
            raise ValueError(f"'{node}' is not a rig tail manifest")
        version = cmds.getAttr(f'{node}.version')
        if version > MANIFEST_VERSION:
            raise ValueError(
                f"'{node}' was written by a newer rig tail (manifest "
                f'version {version}, this reader knows {MANIFEST_VERSION})')
        self.node = node

    def __repr__(self):
        return f'RigPart({self.node!r})'

    def __eq__(self, other):
        return isinstance(other, RigPart) and other.node == self.node

    def __hash__(self):
        return hash(self.node)

    # Plain values ---------------------------------------------------------

    def _str(self, attr):
        return cmds.getAttr(f'{self.node}.{attr}') or ''

    @property
    def namespace(self):
        return _namespace(self.node)

    @property
    def rigname(self):
        return self._str('rigName')

    @property
    def version(self):
        return cmds.getAttr(f'{self.node}.version')

    @property
    def modes(self):
        '''Mode names in switch order, [] for an FK-only rig.'''
        value = self._str('modes')
        return value.split(':') if value else []

    @property
    def mode_kinds(self):
        '''What each mode is ('spline', 'ik', 'float', 'fk'), in switch order.'''
        value = self._str('modeKinds')
        return value.split(':') if value else []

    @property
    def build_fk(self):
        return bool(cmds.getAttr(f'{self.node}.buildFk'))

    @property
    def build_ik(self):
        return bool(cmds.getAttr(f'{self.node}.buildIk'))

    @property
    def indiv_fk(self):
        return bool(cmds.getAttr(f'{self.node}.indivFk'))

    @property
    def num_ctrl_ik(self):
        return cmds.getAttr(f'{self.node}.numCtrlIk')

    @property
    def num_ctrl_fk(self):
        return cmds.getAttr(f'{self.node}.numCtrlFk')

    @property
    def side(self):
        return self._str('side')

    @property
    def mirror_partner(self):
        '''The partner side's RigPart in the same namespace, or None.'''
        name = self._str('mirrorPartner')
        return find_rig(name, self.namespace) if name else None

    # Nodes ----------------------------------------------------------------

    def nodes(self, attr):
        '''
        The nodes recorded under one list attribute, in build order; none
        for an attribute an older manifest was written without.
        '''
        if not cmds.attributeQuery(attr, n=self.node, ex=True):
            return []
        out = []
        for i in cmds.getAttr(f'{self.node}.{attr}', multiIndices=True) or []:
            src = cmds.listConnections(f'{self.node}.{attr}[{i}]', s=True,
                                       d=False) or []
            if src:
                out.append(src[0])
        return out

    def single(self, attr):
        src = cmds.listConnections(f'{self.node}.{attr}', s=True, d=False) or []
        return src[0] if src else None

    cog = property(lambda self: self.single('cog'))
    basectrl = property(lambda self: self.single('baseCtrl'))

    @property
    def root(self):
        '''
        The root control, which every tail of a character shares, or None.
        The manifest doesn't record it. The build parents the cog under it,
        so it is the first node above the cog that has a shape. A group put
        between the two has none and is passed over.
        '''
        node = self.cog
        while node:
            node = (cmds.listRelatives(node, parent=True, path=True) or [None])[0]
            if node and cmds.listRelatives(node, shapes=True):
                return node
        return None

    bn_joints = property(lambda self: self.nodes('bnJoints'))
    fk_joints = property(lambda self: self.nodes('fkJoints'))
    ik_joints = property(lambda self: self.nodes('ikJoints'))
    spline_ctrls = property(lambda self: self.nodes('splineCtrls'))
    ik_ctrls = property(lambda self: self.nodes('ikCtrls'))
    float_ctrls = property(lambda self: self.nodes('floatCtrls'))
    upvec_ctrls = property(lambda self: self.nodes('upvecCtrls'))
    varfk_ctrls = property(lambda self: self.nodes('varFkCtrls'))
    indivfk_ctrls = property(lambda self: self.nodes('indivFkCtrls'))
    clusters = property(lambda self: self.nodes('clusters'))
    upvec_clusters = property(lambda self: self.nodes('upvecClusters'))
    # [] on a manifest older than version 3
    space_ctrls = property(lambda self: self.nodes('spaceCtrls'))

    @property
    def rest_fit(self):
        '''
        The rest frames recorded for fitting (see _rest_fit), or None for a
        manifest written before they were, or by an FK-only build.
        '''
        if not cmds.attributeQuery('restFit', n=self.node, ex=True):
            return None
        text = cmds.getAttr(f'{self.node}.restFit')
        return json.loads(text) if text else None

    @property
    def root_turn_ctrl(self):
        '''
        The control that turns FK's root joint (the up-vector base control,
        rig_tail_fk.connect_root_turn), read off the joint's rotate; None on
        a rig built without one.
        '''
        if not self.fk_joints:
            return None
        node = f'{self.fk_joints[0]}.rotate'
        for kind, plug in (('decomposeMatrix', 'inputMatrix'),
                           ('multMatrix', 'matrixIn[1]'),
                           ('pickMatrix', 'inputMatrix'), ('transform', None)):
            found = cmds.listConnections(node, s=True, d=False, type=kind) or []
            if not found:
                return None
            node = f'{found[0]}.{plug}' if plug else found[0]
        return node

    def mode_controls(self, mode):
        '''
        The controls an animator poses in one mode. The up-vector pair is
        shared by every IK mode and listed with each of them; FK lists the
        up-vector base control too where it turns FK's root joint.

        Arguments
            mode (int or str): Mode index, name or kind
        '''
        kind = self.mode_kinds[self.mode_index(mode)] if self.modes else 'fk'
        if kind == 'fk':
            turn = self.root_turn_ctrl
            upvec = [c for c in self.upvec_ctrls if turn and _same_node(c, turn)]
            return self.varfk_ctrls + self.indivfk_ctrls + upvec
        lists = {'spline': self.spline_ctrls, 'ik': self.ik_ctrls,
                 'float': self.float_ctrls}
        return lists[kind] + self.upvec_ctrls

    def controls(self):
        '''Every animator control of this rig part, base control first.'''
        out = [self.basectrl] if self.basectrl else []
        for attr in ('splineCtrls', 'ikCtrls', 'floatCtrls', 'upvecCtrls',
                     'varFkCtrls', 'indivFkCtrls'):
            out.extend(self.nodes(attr))
        return out

    # Mode -----------------------------------------------------------------

    def mode_index(self, mode):
        '''
        Index of a mode given as an index, a mode name or a mode kind.

        Raises
            ValueError: no such mode on this rig
        '''
        modes, kinds = self.modes, self.mode_kinds
        if isinstance(mode, int) and not isinstance(mode, bool):
            if 0 <= mode < len(modes):
                return mode
        elif isinstance(mode, str):
            key = mode.strip().lower()
            for i, (name, kind) in enumerate(zip(modes, kinds)):
                if key in (name.lower(), kind):
                    return i
        raise ValueError(f'{self.rigname}: no mode {mode!r} in {modes}')

    def _cog_plug(self, attr_slot):
        attr = self._str(attr_slot)
        cog = self.cog
        if not (attr and cog and cmds.attributeQuery(attr, n=cog, ex=True)):
            return None
        return f'{cog}.{attr}'

    def mode_plug(self):
        '''
        The plug that decides this tail's mode right now, which is the one
        to write to switch it: the tail's own switch on the cog.

        A rig built before v1.1 under the Main Controller, and not rebuilt
        since, routed the mode through its Inherit flag: on Cog it follows
        the cog's ALL IKFK switch, which switches every tail following it.

        Return
            str or None: None for an FK-only rig, which has no switch
        '''
        own = self._cog_plug('switchAttr')
        override = self._cog_plug('overrideAttr')
        all_plug = self._cog_plug('allAttr')
        if override and all_plug and self._cog_plug('resolvedAttr'):
            # OVERRIDE_ENUM 'Cog:Basectrl': 0 follows ALL, 1 uses its own
            if cmds.getAttr(override) == 0:
                return all_plug
        return own

    def mode(self):
        '''
        The mode the rig is in, as the joints see it: the resolved driver
        when the dashboard built one, the tail's own switch otherwise.

        Return
            int or None: None for an FK-only rig
        '''
        plug = self._cog_plug('resolvedAttr') or self._cog_plug('switchAttr')
        return int(round(cmds.getAttr(plug))) if plug else None

    def set_mode(self, mode):
        '''
        Switch the mode with no matching: the raw switch, as the channel box
        does it. Pose matching lives in rig_tail_matchpose.

        Raises
            ValueError: no such mode, an FK-only rig with no switch, or a
                switch that is locked or driven by anything but keys
        '''
        plug = self.mode_plug()
        if plug is None:
            raise ValueError(f'{self.rigname}: FK-only rig has no mode switch')
        index = self.mode_index(mode)
        check_switch(plug)
        cmds.setAttr(plug, index)

    # Inherit --------------------------------------------------------------

    def inherit_plug(self):
        '''
        The tail's Inherit flag on the cog (Main Controller only), or None.
        0 (Cog) takes the dials from the cog's ALL TAILS section, 1 (Base)
        from the tail's own base control.
        '''
        return self._cog_plug('overrideAttr')

    def inherits(self):
        '''Whether the tail takes its dials from the cog's ALL TAILS now.'''
        plug = self.inherit_plug()
        return bool(plug) and int(round(cmds.getAttr(plug))) == 0

    def inherited_dials(self):
        '''
        {own plug: shared plug} for every dial the Inherit flag routes: the
        base control's dial, and the ALL TAILS dial it gives way to on Cog.
        Read off the flag's condition nodes, so it holds for whatever set
        of dials the rig was built with.
        '''
        flag = self.inherit_plug()
        if not flag:
            return {}
        out = {}
        for dst in cmds.listConnections(flag, s=False, d=True, p=True,
                                        type='condition') or []:
            node, attr = dst.rsplit('.', 1)
            if attr != 'firstTerm':
                continue
            own = _source_plug(f'{node}.colorIfTrueR')
            shared = _source_plug(f'{node}.colorIfFalseR')
            # A pre-v1.1 rig also routes its mode here, from the cog
            if own and shared and not (
                    self.cog and _same_node(own.split('.', 1)[0], self.cog)):
                out[own] = shared
        return out

    def set_inherit(self, cog):
        '''
        Set where the tail's dials come from: the cog's ALL TAILS (cog=True)
        or its own base control.

        To Base, nothing moves: the ALL TAILS values the tail shows are
        copied onto its own dials first, keys and all (copy_channel), so it
        holds the same values at every frame and only stops following the
        cog. To Cog, the tail takes the ALL TAILS values as they are, and
        moves where they differ from its own.

        Return
            bool: whether the flag changed

        Raises
            ValueError: no Inherit flag; the flag keyed, driven or locked;
                or, to Base, a dial of the tail's own that is locked or
                driven by anything but keys. A dial that already has the
                ALL TAILS dial's driver is kept instead
        '''
        flag = self.inherit_plug()
        if flag is None:
            raise ValueError(f'{self.rigname}: no Inherit flag (the Main '
                             f'Controller is off)')
        if self.inherits() == bool(cog):
            return False
        if cmds.getAttr(flag, lock=True) or _source_plug(flag):
            raise ValueError(f'{self.rigname}: its Inherit flag is keyed, '
                             f'driven or locked; set it in the channel box')
        if not cog:
            dials = {own: shared for own, shared in self.inherited_dials().items()
                     if not _same_drive(own, shared)}
            for own in dials:
                why = blocked_by(own)
                if why:
                    raise ValueError(f'{self.rigname}: cannot take over {own}, '
                                     f'which is {why}')
            for own, shared in dials.items():
                copy_channel(shared, own)
        cmds.setAttr(flag, 0 if cog else 1)
        return True
