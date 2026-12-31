'''
# rig_tail_keep_test.py
author: Daisy Jane @gnitemouse

Tests what a rebuild keeps of the work that people did on the controls, and
that the Keep options turn it off.

USING IT

        import rig_tail_keep_test as t
        t.run_all()

    Every test opens a new scene and builds its own rig. Most run twice, for
    a light rebuild and for Force Rebuild.

Functions:
    run_all: every test, with a summary
    test_like_new: a rebuild of a rig nobody touched is the same as a new
        rig, also after a change of the control counts
    test_controls_stay: what is on the control nodes survives a teardown
    test_children: objects under a control stay, or move out with their
        place when the control is deleted
    test_mesh_history: a mesh keeps its history, and unbinding it leaves its
        blendShapes
    test_keys: poses, keys, attributes, driven keys, Space, mode, layers
    test_links: connections from other nodes, with every option off
    test_linked_controls: a control that drives another through a node
    test_changed_counts: a rebuild with other control counts
    test_constraints: constraints on controls and on their groups
    test_added_targets: a target added to a constraint of the build
    test_shapes: edited curves and colors
    test_root_toggles: the visibility toggles on the root
    test_posed_body: a rebuild while the root and cog are posed
    test_moved_rig: a rebuild after the whole rig was moved
    test_top_group: the joints and meshes move with the top group, no more
    test_bind_again: a mesh bound again with Keep Weights off stays in place
        and no less
    test_selected: a build of the selected tail keeps the other tails too
    test_single: a build of one tail leaves the others and the rig's
        settings alone
    test_single_names: the same with a mesh named like the tail
    test_single_roster: the rig parts and names after a build of one tail
    test_new_session: a first build after a reload
    test_reopened: a build after another scene was opened
    test_undo: one undo takes back a rebuild
    test_failed_build: a build that stops gives everything back
    test_losses: the list of what a build would delete
    test_config: the settings are saved and loaded
'''

import math
import os
import tempfile

import maya.api.OpenMaya as om
import maya.cmds as cmds

import rig_tail as rt
import rig_tail_cache as rt_cache
import rig_tail_cleanup as rt_cleanup
import rig_tail_constants as rt_constants
import rig_tail_control as rt_control
import rig_tail_keep as rt_keep
import rig_tail_layout as rt_layout
import rig_tail_maya as rt_maya
import rig_tail_meta as rt_meta
import rig_tail_mirror as rt_mirror
import rig_tail_naming as rt_naming
import rig_tail_restpose as rt_rest
import rig_tail_space as rt_space
import rig_tail_test_fixture as rt_fixture
from rig_tail_removal_test import Checks, Log, _lost, _responds, _state
from rig_tail_setup_test import _run_setup_on

COG = 'cog_ctrl'
ROOT = 'root_ctrl'
ALL_EFFECTS = ('stretchy', 'wave', 'curl', 'noise', 'loop')
PAIR = ('L_tail', 'R_tail')
FRAMES = (1, 7, 20)
OPTIONS = ('KEEP_KEYS', 'KEEP_CONSTRAINTS', 'KEEP_SHAPES')
KINDS = ((False, 'light'), (True, 'full'))


# HELPERS ==============================================================

def _build(parts=PAIR, **kwargs):
    '''Build in the open scene, or in a new one with new_scene=True.'''
    kwargs.setdefault('new_scene', False)
    kwargs.setdefault('main_controller', len(parts) > 1)
    kwargs.setdefault('effects', ALL_EFFECTS)
    return rt_fixture.build_fixture(parts, force=True, **kwargs)


def _new(parts=PAIR, **kwargs):
    '''
    A new scene with a new rig, and every Keep option on. A pair is mirrored
    first, as Tail Setup does it, so L_tail has mirrored controls.
    '''
    _options(True)
    if parts != PAIR:
        return _build(parts, new_scene=True, **kwargs)
    cmds.file(new=True, force=True)
    cmds.group([rt_fixture._make_chain(p, 12) for p in parts],
               n=rt_fixture.FIXTURE_ROOT)
    _run_setup_on(parts, mir_orient=True, behavior='symmetric')
    rigs = _build(parts, **kwargs)
    assert rt_mirror.control_signs('L_tail')
    return rigs


def _options(on, *names):
    '''Set the Keep options, or only those named.'''
    for name in names or OPTIONS:
        setattr(rt_constants, name, on)


def _uuid(node):
    return (cmds.ls(node, uuid=True) or [None])[0]


def _world(node):
    return cmds.xform(node, q=True, ws=True, matrix=True)


def _close(a, b, tol=1e-3):
    return all(abs(x - y) < tol for x, y in zip(a, b))


def _controls(parts):
    return [c for p in parts for c in rt_control.built_controls(p)]


def _motion(parts, frames=FRAMES):
    '''{frame: {node: world matrix}} of the controls and BN joints.'''
    nodes = _controls(parts) + [j for p in parts for j in rt_constants.JOINTS_BN[p]]
    out = {}
    for frame in frames:
        cmds.currentTime(frame)
        out[frame] = {n: _world(n) for n in nodes}
    return out


def _drift(a, b):
    '''(the largest difference between two motions, frame, node).'''
    return max((max(abs(x - y) for x, y in zip(a[f][n], b[f][n])), f, n)
               for f in a for n in a[f] if n in b[f])


def _values(nodes):
    '''{plug: value} of every number on the nodes that can be animated.'''
    out = {}
    for node in nodes:
        attrs = rt_keep.CHANNELS + ['visibility', 'rotateOrder'] + [
            a for a in cmds.listAttr(node, ud=True) or []
            if not rt_layout.is_proxy(f'{node}.{a}')]
        for attr in attrs:
            value = cmds.getAttr(f'{node}.{attr}')
            if isinstance(value, (int, float)):
                out[f'{node}.{attr}'] = value
    return out


def _changed(a, b, tol=1e-4):
    '''The plugs whose values differ between two _values results.'''
    return [(p, a[p], b.get(p)) for p in a if p not in b or abs(a[p] - b[p]) > tol]


def _picture():
    '''
    Everything a build decides: nodes, connections, attributes in order,
    values, places. bindPose indexes are left out, since they depend on what
    was bound before.
    '''
    rt_fixture.evaluate()
    nodes = {n for n in cmds.ls() if 'nodeGraph' not in cmds.nodeType(n)
             and 'Conversion' not in cmds.nodeType(n)}
    controls = _controls(rt_constants.RIGPARTS) + [COG, ROOT]
    links = set()
    for node in nodes:
        conns = cmds.listConnections(node, s=True, d=False, p=True, c=True, scn=True) or []
        links |= {(src, dst) for dst, src in zip(conns[::2], conns[1::2])
                  if 'bindPose' not in src + dst and 'Editor' not in src + dst}
    return dict(nodes=nodes, links=links,
                order={c: cmds.listAttr(c, ud=True) for c in controls},
                values=_values(controls),
                places={n: _world(n) for n in nodes
                        if n.endswith(('_ctrl', '_jnt')) and cmds.objectType(n, isa='transform')},
                points={s: cmds.getAttr(f'{s}.controlPoints[*]') for c in controls
                        for s in cmds.listRelatives(c, s=True) or []})


def _same_picture(check, label, a, b):
    '''Check that two _picture results agree.'''
    check(f'{label}: the same nodes', a['nodes'] == b['nodes'],
          f"{sorted(a['nodes'] ^ b['nodes'])[:6]}")
    check(f'{label}: the same connections', a['links'] == b['links'],
          f"{sorted(a['links'] ^ b['links'])[:4]}")
    check(f'{label}: the same attributes, in order', a['order'] == b['order'],
          [(c, a['order'][c], b['order'].get(c)) for c in a['order']
           if a['order'][c] != b['order'].get(c)][:1])
    check(f'{label}: the same values', not _changed(a['values'], b['values']),
          _changed(a['values'], b['values'])[:4])
    off = [n for n in a['places'] if n in b['places']
           and not _close(a['places'][n], b['places'][n])]
    check(f'{label}: everything in the same place', not off, off[:4])
    shapes = [s for s in a['points'] if not b['points'].get(s) or any(
        not _close(p, q) for p, q in zip(a['points'][s], b['points'][s]))]
    check(f'{label}: the same shapes', not shapes, shapes[:4])


def _dress_static(part):
    '''Pose a tail without keys on its controls: channels, attributes, a driven
    key on an attribute, Space and the mode.'''
    ik = f'IK_{part}_ik'
    cmds.setAttr(f'{ik}_03_ctrl.rotate', 5, 12, -8)
    cmds.setAttr(f'{ik}_05_ctrl.translate', 0.4, 0.2, -0.3)
    cmds.setAttr(f'{part}_02_ctrl.rotateZ', 14)
    cmds.setAttr(f'{part}_02_ctrl.position', 6.5)
    cmds.setAttr(f'{part}_02_ctrl.falloff', 3.5)
    cmds.setAttr(f'{part}_base_ctrl.translateY', 0.7)
    cmds.setAttr(f'{part}_base_ctrl.twist', 25)
    cmds.setAttr(f'{part}_base_ctrl.curlY', 2)
    cmds.setAttr(f'{part}_base_ctrl.{part}_override', 1)
    driver = cmds.spaceLocator(n=f'{part}_dial_driver')[0]
    for dv, v in ((0, 0), (10, 5)):
        cmds.setDrivenKeyframe(f'{part}_base_ctrl.curlX',
                               cd=f'{driver}.translateX', dv=dv, v=v)
    cmds.setAttr(f'{driver}.translateX', 4)
    cmds.setAttr(f'IK_{part}_ik_05_ctrl.space',
                 rt_space.spaces(f'IK_{part}_ik_05_ctrl').index('World'))
    cmds.setAttr(f'{COG}.{part}_ikfk', 1)


def _light(before):
    '''Whether the last build was a light one: a full one makes the driver
    curve again.'''
    return _uuid('IK_L_tail_crv') == before


# TEARDOWN =============================================================

def test_like_new(force=False):
    '''A rebuild gives what a new build gives, whatever the counts were.'''
    check = Checks('A REBUILD IS LIKE A NEW RIG')
    counts = ((5, 3), (3, 2), (7, 5))
    new = {}
    for ik, fk in counts:
        _new(num_ctrl_ik=ik, num_ctrl_fk=fk)
        new[ik] = _picture()
    for on in (True, False):
        _new(num_ctrl_ik=5, num_ctrl_fk=3)
        _options(on)
        ids = {c: _uuid(c) for c in _controls(PAIR)}
        word = 'options on' if on else 'options off'
        for i, (ik, fk, full) in enumerate(
                ((5, 3, False), (5, 3, True), (5, 3, True), (3, 2, False),
                 (7, 5, False), (5, 3, False))):
            _build(num_ctrl_ik=ik, num_ctrl_fk=fk, force_rebuild=full)
            _same_picture(check, f'{word}, {i + 1}: {ik} IK {fk} FK', _picture(), new[ik])
            if i < 3:
                check(f'{word}, {i + 1}: the control nodes are kept',
                      all(_uuid(c) == u for c, u in ids.items()))
    return check.ok()


def test_controls_stay(force=False):
    '''What the build doesn't know about stays on the controls.'''
    check = Checks('WHAT IS ON THE CONTROL NODES STAYS')
    for full, word in KINDS:
        _new()
        _options(False)
        ctrl, group = 'IK_L_tail_ik_03_ctrl', 'IK_L_tail_ik_03_ctrl_grp'
        cmds.addAttr(ctrl, ln='mine', at='float', k=True)
        cmds.setAttr(f'{ctrl}.mine', 4.5)
        cmds.addAttr(group, ln='mine', at='float', k=True)
        cmds.setAttr(f'{ctrl}.rotateOrder', 3)
        cmds.sets(ctrl, n='my_set')
        layer = cmds.createDisplayLayer([ctrl], n='my_layer', noRecurse=True)
        follower = cmds.spaceLocator(n='follower')[0]
        cmds.connectAttr(f'{ctrl}.mine', f'{follower}.translateX')
        cmds.connectAttr(f'{ctrl}.worldMatrix[0]', f'{follower}.offsetParentMatrix')
        joined = cmds.spaceLocator(n='joined')[0]
        cmds.parentConstraint(ctrl, joined, mo=True)
        curve = _uuid('IK_L_tail_crv')
        _build(force_rebuild=full)
        check(f'{word}: it was a {word} rebuild', _light(curve) != full)
        check(f'{word}: added attributes', cmds.getAttr(f'{ctrl}.mine') == 4.5
              and cmds.attributeQuery('mine', n=group, ex=True))
        check(f'{word}: rotate order', cmds.getAttr(f'{ctrl}.rotateOrder') == 3)
        check(f'{word}: set', ctrl in (cmds.sets('my_set', q=True) or []))
        check(f'{word}: display layer',
              ctrl in (cmds.editDisplayLayerMembers(layer, q=True) or []))
        check(f'{word}: connections out',
              cmds.isConnected(f'{ctrl}.mine', f'{follower}.translateX')
              and cmds.isConnected(f'{ctrl}.worldMatrix[0]',
                                   f'{follower}.offsetParentMatrix'))
        before = _world(joined)
        cmds.setAttr(f'{ctrl}.translateX', 2)
        check(f'{word}: an object constrained to it follows it',
              not _close(before, _world(joined)))
    return check.ok()


def test_children(force=False):
    '''Objects under a control are not deleted with it.'''
    check = Checks('OBJECTS UNDER THE CONTROLS')

    def add(name, parent, at, lock=False, key=False):
        node = cmds.spaceLocator(n=name)[0]
        cmds.parent(node, parent, r=True)
        cmds.setAttr(f'{node}.translate', *at)
        if key:
            for frame, value in ((1, 0), (20, 3)):
                cmds.setKeyframe(node, attribute='translateX', t=frame, v=value)
        if lock:
            cmds.setAttr(f'{node}.translateX', lock=True)
        return node

    for full, word in KINDS:
        _new()
        cmds.setAttr('IK_L_tail_ik_02_ctrl.rotateX', 20)
        kid = add('kid', 'IK_L_tail_ik_03_ctrl', (1, 2, 3))
        cmds.pointConstraint('IK_R_tail_ik_03_ctrl', add('held', kid, (0, 0, 0)))
        uuid, place = _uuid(kid), _world(kid)
        _build(force_rebuild=full)
        check(f'{word}: stays under a control that stays', _uuid(kid) == uuid
              and cmds.listRelatives(kid, p=True) == ['IK_L_tail_ik_03_ctrl'])
        check(f'{word}: in the same place', _close(place, _world(kid)))
        check(f'{word}: a constraint under it stays',
              bool(cmds.listRelatives('held', type='pointConstraint')))

    _new()
    cmds.setAttr(f'{COG}.L_tail_ikfk', 1)
    cmds.setAttr('IK_L_tail_ik_02_ctrl.rotateX', 20)
    cmds.setAttr('IK_L_tail_ik_05_ctrl.rotateY', 30)
    free = add('free', 'IK_L_tail_ik_05_ctrl', (1, 2, 3))
    locked = add('locked', 'IK_L_tail_ik_05_ctrl', (3, 2, 1), lock=True)
    keyed = add('keyed', 'IK_L_tail_ik_05_ctrl_grp', (0, 1, 0), key=True)
    inner = add('inner', free, (0, 0, 1))
    cmds.setAttr(f'{free}.scale', 2, 2, 2)
    before = {n: _world(n) for n in (free, locked, keyed, inner)}
    with Log() as log:
        _build(num_ctrl_ik=3)
    check('goes: the control is gone', not cmds.objExists('IK_L_tail_ik_05_ctrl'))
    for node, place in before.items():
        check(f"goes: '{node}' is in the same place",
              cmds.objExists(node) and _close(place, _world(node)),
              cmds.objExists(node) and _world(node))
        check(f"goes: '{node}' is in the log",
              node == 'inner' or any(f"'{node}'" in line for line in log.lines))
    check('goes: the lock stays', cmds.getAttr(f'{locked}.translateX', lock=True))

    _new()
    cmds.setAttr(f'{COG}.L_tail_ikfk', 1)
    cmds.setAttr('IK_L_tail_ik_02_ctrl.rotateX', 20)
    before = {}
    for name, parent in (('a', 'IK_L_tail_ik_03_ctrl'), ('b', 'L_tail_base_ctrl'),
                         ('c', 'L_tail_02_ctrl_grp')):
        before[add(name, parent, (1, 2, 3))] = None
    before = {n: _world(n) for n in before}
    rt_cleanup.remove_rig()
    for node, place in before.items():
        check(f"Remove Rig: '{node}' is in the same place",
              cmds.objExists(node) and _close(place, _world(node)))
    return check.ok()


def test_mesh_history(force=False):
    '''A build changes the skin of a mesh and nothing else of its history.'''
    check = Checks('MESH HISTORY')

    def mesh(blend=True):
        geo = cmds.polyCube(n='L_tail_geo', sx=6, sy=2, sz=20, w=2, h=2, d=20)[0]
        cmds.setAttr(f'{geo}.translate', 3, 10, -10)
        if blend:
            target = cmds.duplicate(geo, n='bulge')[0]
            cmds.move(0, 5, 0, f'{target}.vtx[0]', r=True)
            cmds.blendShape(target, geo, n='my_blend')
        return geo

    def history(geo):
        return {cmds.nodeType(n) for n in cmds.listHistory(geo, pdo=True) or []}

    for bind, keep in ((False, True), (False, False), (True, True), (True, False)):
        rt_constants.KEEP_WEIGHTS = keep
        for full, word in KINDS:
            _new()
            geo = mesh()
            label = (f"{word}, Bind Geometry {'on' if bind else 'off'}, "
                     f"Keep Weights {'on' if keep else 'off'}")
            _build(bind_geometry=bind, force_rebuild=full)
            check(f'{label}: a mesh without a skin keeps its history',
                  {'blendShape', 'polyCube'} <= history(geo), history(geo))
            check(f'{label}: bound or not', ('skinCluster' in history(geo)) == bind)
            if not bind:
                continue
            skin = rt_maya.mesh_skinclusters(geo)[0]
            cmds.skinPercent(skin, f'{geo}.vtx[0]', transformValue=('BN_L_tail_05_jnt', 1))
            uuid = _uuid(skin)
            _build(bind_geometry=bind, force_rebuild=full)
            found = rt_maya.mesh_skinclusters(geo)
            check(f'{label}: a skinned mesh keeps its blendShape',
                  {'blendShape', 'polyCube'} <= history(geo), history(geo))
            check(f'{label}: one skinCluster', len(found) == 1, found)
            check(f'{label}: the skin is {"kept" if keep else "made again"}',
                  (_uuid(found[0]) == uuid) == keep)
            cmds.setAttr('my_blend.weight[0]', 1)
            check(f'{label}: the blendShape still works',
                  cmds.pointPosition(f'{geo}.vtx[0]')[1] > 12)
    rt_constants.KEEP_WEIGHTS = True

    # A deformer after the skin hides it from the shape
    _new()
    geo = mesh(blend=False)
    _build(bind_geometry=True)
    skin = _uuid(rt_maya.mesh_skinclusters(geo)[0])
    target = cmds.duplicate(geo, n='late_target')[0]
    cmds.blendShape(target, geo, n='late_blend', after=True)
    _build(bind_geometry=True, force_rebuild=True)
    check('a skin under a later blendShape is kept',
          [_uuid(s) for s in rt_maya.mesh_skinclusters(geo)] == [skin])
    rt_constants.KEEP_WEIGHTS = False
    _build(bind_geometry=True, force_rebuild=True)
    found = rt_maya.mesh_skinclusters(geo)
    check('and is made again with Keep Weights off',
          len(found) == 1 and _uuid(found[0]) != skin
          and 'blendShape' in history(geo), found)
    rt_constants.KEEP_WEIGHTS = True

    # The target of a blendShape with a skin of its own
    _new()
    geo = mesh()
    cmds.select(clear=True)
    other = cmds.joint(n='other_jnt')
    target_skin = cmds.skinCluster(other, 'bulge', n='bulge_skin', tsb=True)[0]
    check("a target's skin isn't the mesh's", rt_maya.find_skincluster(geo) is None,
          rt_maya.find_skincluster(geo))
    check('nor counted as one the joints are missing from',
          not rt_maya.joints_missing_from_skin('L_tail'),
          rt_maya.joints_missing_from_skin('L_tail'))
    _build(bind_geometry=True, force_rebuild=True)
    found = rt_maya.mesh_skinclusters(geo)
    check('the mesh is bound', len(found) == 1 and found[0] != target_skin, found)
    check("and the target's skin is left alone",
          rt_maya.mesh_skinclusters('bulge') == [target_skin])
    return check.ok()


# KEEP KEYS ============================================================

def test_keys(force=False):
    '''Keep Keys, on and off.'''
    check = Checks('KEEP KEYS')
    for full, word in KINDS:
        rigs = _new()
        rest = _motion(PAIR)
        cmds.setAttr(f'{COG}.L_tail_override', 1)
        rt_fixture.animate(rigs['L_tail'], 'IK')
        cmds.setKeyframe('IK_L_tail_ik_05_ctrl.space', t=1, v=0)
        cmds.setKeyframe('IK_L_tail_ik_05_ctrl.space', t=10, v=3)
        cmds.setKeyframe('L_tail_base_ctrl.waveX', t=1, v=0)
        cmds.setKeyframe('L_tail_base_ctrl.waveX', t=20, v=4)
        cmds.setKeyframe('IK_L_tail_ik_02_ctrl.visibility', t=1, v=1)
        cmds.setKeyframe('IK_L_tail_ik_02_ctrl.visibility', t=20, v=0)
        cmds.setKeyframe(f'{COG}.all_twist', t=1, v=10)
        _dress_static('R_tail')
        cmds.setAttr(f'{COG}.all_roll', 15)
        cmds.setAttr('IK_R_tail_ik_01_ctrl.visibility', 0)
        cmds.setAttr('R_tail_base_ctrl.squash', 2)
        cmds.setAttr('R_tail_base_ctrl.squash', lock=True)
        # An animation layer over a channel and an attribute
        cmds.select(cl=True)
        layer = cmds.animLayer('my_layer')
        for plug, value in (('IK_L_tail_ik_03_ctrl.rotateX', 25),
                            ('L_tail_base_ctrl.twist', 30)):
            cmds.animLayer(layer, e=True, attribute=plug)
            node, attr = plug.split('.')
            cmds.setKeyframe(node, attribute=attr, t=5, v=value, animLayer=layer)
        nodes = _controls(PAIR) + [COG, ROOT]
        before = _motion(PAIR)
        check(f'{word}: the pose took', _drift(rest, before)[0] > 1)
        cmds.currentTime(7)
        values, keys = _values(nodes), rt_fixture.key_state(nodes)
        curves = {n for n in cmds.ls(type='animCurve')}
        curve = _uuid('IK_L_tail_crv')

        for i in range(3):
            cmds.currentTime(7)
            _build(force_rebuild=full)
            label = f'{word}, rebuild {i + 1}'
            cmds.currentTime(7)
            check(f'{label}: values', not _changed(values, _values(nodes)),
                  _changed(values, _values(nodes))[:4])
            check(f'{label}: keys', rt_fixture.key_state(nodes) == keys)
            drift = _drift(before, _motion(PAIR))
            check(f'{label}: the motion is the same', drift[0] < 1e-3, drift)
            check(f'{label}: no more and no fewer curves',
                  len(cmds.ls(type='animCurve')) == len(curves),
                  f"{len(curves)} -> {len(cmds.ls(type='animCurve'))}")
            check(f'{label}: nothing left of the stand-ins',
                  not cmds.ls(f'*{rt_keep.HOLDER}*'))
        check(f'{word}: it was a {word} rebuild', _light(curve) != full)
        check(f'{word}: the driven key follows its driver', _follows('R_tail'))
        check(f'{word}: the layer still has both channels',
              set(cmds.animLayer('my_layer', q=True, attribute=True) or [])
              == {'IK_L_tail_ik_03_ctrl.rotateX', 'L_tail_base_ctrl.twist'},
              cmds.animLayer('my_layer', q=True, attribute=True))
        check(f'{word}: the lock on an attribute',
              cmds.getAttr('R_tail_base_ctrl.squash', lock=True))

        # Off: at rest, with the keys gone
        _options(False, 'KEEP_KEYS')
        _build(force_rebuild=full)
        for plug in ('L_tail_base_ctrl.twist', 'IK_L_tail_ik_03_ctrl.rotateX',
                     'R_tail_base_ctrl.curlX', f'{COG}.L_tail_ikfk'):
            check(f'{word}, off: no keys on {plug}',
                  not cmds.listConnections(plug, s=True, d=False))
        check(f'{word}, off: mode', cmds.getAttr(f'{COG}.R_tail_ikfk')
              == rt_constants.IKFK_SWITCH[3])
        check(f'{word}, off: Space',
              rt_space.current_space('IK_R_tail_ik_05_ctrl') == 'IK')
        check(f'{word}, off: ALL TAILS stays', cmds.getAttr(f'{COG}.all_roll') == 15)
        check(f'{word}, off: controls are shown',
              cmds.getAttr('IK_R_tail_ik_01_ctrl.visibility'))
        cmds.setAttr(f'{COG}.all_roll', 0)
        cmds.cutKey(COG, attribute='all_twist')
        cmds.setAttr(f'{COG}.all_twist', 0)
        cmds.setAttr(f'{COG}.R_tail_override', 0)
        cmds.setAttr(f'{COG}.L_tail_override', 0)
        drift = _drift(rest, _motion(PAIR))
        check(f'{word}, off: every control at rest', drift[0] < 1e-3, drift)
    return check.ok()


def _follows(part):
    '''Whether the driven attribute of _dress_static moves with its driver.'''
    dial = f'{part}_base_ctrl.curlX'
    driver = f'{part}_dial_driver.translateX'
    held = cmds.getAttr(driver)
    before = cmds.getAttr(dial)
    cmds.setAttr(driver, 8)
    after = cmds.getAttr(dial)
    cmds.setAttr(driver, held)
    return abs(after - before) > 0.5


def test_links(force=False):
    '''A connection that is neither keys nor a constraint needs no option.'''
    check = Checks('CONNECTIONS FROM OTHER NODES')
    for on in (True, False):
        for full, word in KINDS:
            _new()
            _options(on)
            word = f"{word}, options {'on' if on else 'off'}"
            driver = cmds.spaceLocator(n='driver')[0]
            cmds.setAttr(f'{driver}.translate', 1, 2, 3)
            cmds.setAttr(f'{driver}.rotate', 10, 20, 30)
            cmds.connectAttr(f'{driver}.translate', 'IK_L_tail_ik_02_ctrl.translate')
            cmds.connectAttr(f'{driver}.rotateX', 'IK_L_tail_ik_02_ctrl.rotateX')
            cmds.connectAttr(f'{driver}.translateX', 'L_tail_base_ctrl.curlX')
            cmds.connectAttr(f'{driver}.translateY', 'IK_L_tail_ik_03_ctrl.rotateY')
            cmds.expression(s='IK_L_tail_ik_04_ctrl.translateZ = driver.translateY * 0.5;',
                            n='my_expression')
            cmds.connectAttr(f'{driver}.matrix', 'IK_L_tail_float_02_ctrl.offsetParentMatrix')
            wanted = {'IK_L_tail_ik_02_ctrl.translateY': 2,
                      'IK_L_tail_ik_02_ctrl.rotateX': 10,
                      'L_tail_base_ctrl.curlX': 1, 'IK_L_tail_ik_03_ctrl.rotateY': 2,
                      'IK_L_tail_ik_04_ctrl.translateZ': 1}
            for i in (1, 2):
                _build(force_rebuild=full)
                got = {p: cmds.getAttr(p) for p in wanted}
                check(f'{word}, rebuild {i}: they drive the controls', all(
                    abs(got[p] - v) < 1e-4 for p, v in wanted.items()), got)
                check(f'{word}, rebuild {i}: a matrix link', cmds.isConnected(
                    f'{driver}.matrix', 'IK_L_tail_float_02_ctrl.offsetParentMatrix'))
    return check.ok()


def test_linked_controls(force=False):
    '''A control that drives another through a node, by a whole compound.'''
    check = Checks('CONTROLS LINKED THROUGH A NODE')
    for driver, driven in (('IK_L_tail_ik_04_ctrl', 'IK_L_tail_ik_02_ctrl'),
                           ('IK_L_tail_ik_02_ctrl', 'IK_L_tail_ik_04_ctrl')):
        for full, word in KINDS:
            _new()
            word = f'{word}, {driver} drives {driven}'
            link = cmds.createNode('multiplyDivide', n='link')
            cmds.setAttr(f'{link}.input2', 0.5, 0.5, 0.5)
            cmds.connectAttr(f'{driver}.rotate', f'{link}.input1')
            cmds.connectAttr(f'{link}.output', f'{driven}.rotate')
            cmds.setAttr(f'{driver}.rotate', 10, 20, 30)
            before = _motion(PAIR)
            for i in (1, 2):
                _build(force_rebuild=full)
                label = f'{word}, rebuild {i}'
                check(f'{label}: nothing is left set aside',
                      not cmds.objExists(rt_keep.HOLDER))
                check(f'{label}: the link drives it', cmds.listConnections(
                    f'{driven}.rotate', s=True, d=False, scn=True) == [link])
                check(f'{label}: the pose stays',
                      _close(cmds.getAttr(f'{driver}.rotate')[0], (10, 20, 30)))
                drift = _drift(before, _motion(PAIR))
                check(f'{label}: the same motion', drift[0] < 1e-3, drift)
    return check.ok()


def test_changed_counts(force=False):
    '''Controls that stay keep their keys; those that go are listed.'''
    check = Checks('OTHER CONTROL COUNTS')
    _new()
    kept, gone = 'IK_L_tail_ik_02_ctrl', 'IK_L_tail_ik_05_ctrl'
    for ctrl in (kept, gone):
        for frame, value in ((1, 0), (20, 15)):
            cmds.setKeyframe(ctrl, attribute='rotateX', t=frame, v=value)
    cmds.setAttr('L_tail_02_ctrl.rotateY', 9)
    cmds.setAttr('L_tail_01_ctrl.position', 1.5)
    cmds.setAttr('L_tail_base_ctrl.curlX', 3)
    cmds.setAttr('L_tail_base_ctrl.twist', 12)
    keys = rt_fixture.key_state([kept])
    with Log(rt_keep) as log:
        _build(num_ctrl_ik=3, num_ctrl_fk=2, effects=('stretchy',))
    text = ' '.join(log.lines)
    check('the control that stays has its keys', rt_fixture.key_state([kept]) == keys)
    check('the pose stays', cmds.getAttr('L_tail_02_ctrl.rotateY') == 9)
    check('a moved position stays', cmds.getAttr('L_tail_01_ctrl.position') == 1.5)
    check('one that nobody moved gets its new place',
          abs(cmds.getAttr('L_tail_02_ctrl.position')
              - cmds.getAttr('L_tail_02_ctrl.orig_position')) < 1e-4)
    check('an attribute stays', cmds.getAttr('L_tail_base_ctrl.twist') == 12)
    check('the control that goes is listed', f'{gone} (keys)' in text, text)
    check('the attribute of an option that is off is listed',
          'L_tail_base_ctrl.curlX' in text, text)
    check('nothing else is listed', 'R_tail' not in text and kept not in text, text)
    check('its curves are gone', not cmds.ls(f'{gone}_*'), cmds.ls(f'{gone}_*'))

    # The number of a mode or space belongs to its label
    _new()
    cmds.setAttr(f'{COG}.L_tail_ikfk', 2)
    for frame, value in ((1, 1), (20, 3)):
        cmds.setKeyframe('IK_L_tail_float_05_ctrl.space', t=frame, v=value)
    target = cmds.spaceLocator(n='extra')[0]
    _build(spaces_extra=(target,), force_rebuild=True)
    check('the mode is still Float',
          cmds.getAttr(f'{COG}.L_tail_ikfk', asString=True) == 'Float')
    cmds.currentTime(20)
    check('the keys of Space still say World',
          rt_space.current_space('IK_L_tail_float_05_ctrl') == 'World')
    return check.ok()


# KEEP CONSTRAINTS =====================================================

def test_constraints(force=False):
    '''Keep Constraints, on and off.'''
    check = Checks('KEEP CONSTRAINTS')
    for full, word in KINDS:
        _new()
        cmds.setAttr(f'{COG}.L_tail_ikfk', 1)
        targets = []
        for i in range(4):
            targets.append(cmds.spaceLocator(n=f'target_{i}')[0])
            cmds.setAttr(f'{targets[i]}.translate', i, 3 + i, 2)
        on_control = 'IK_L_tail_ik_02_ctrl'
        # A control, one with keys as well, a mirrored FK group, a group
        # that the build constrains too, and one that the stretch drives
        for frame, value in ((1, 0), (20, 2)):
            cmds.setKeyframe('IK_L_tail_ik_04_ctrl', attribute='translateX', t=frame, v=value)
        made = [
            cmds.parentConstraint(targets[0], on_control, mo=True)[0],
            cmds.pointConstraint(targets[1], 'IK_L_tail_ik_04_ctrl', mo=True)[0],
            cmds.orientConstraint(targets[1], 'L_tail_02_ctrl_grp', mo=True)[0],
            cmds.parentConstraint(targets[2], 'L_tail_base_ctrl_grp', mo=True,
                                  n='my_constraint')[0],
            cmds.orientConstraint(targets[3], 'L_tail_03_ctrl_grp', mo=True)[0],
        ]
        # Maya adds this target to the build's constraint on the group,
        # which a rebuild makes again
        mid = 'IK_L_tail_spline_mid_ctrl_grp'
        cmds.parentConstraint(targets[3], mid, mo=True)

        def on_mid():
            found = cmds.listRelatives(mid, type='parentConstraint') or []
            return len(found) == 1 and targets[3] in (
                cmds.parentConstraint(found[0], q=True, targetList=True) or [])
        for i, node in enumerate(targets):
            cmds.setAttr(f'{node}.rotate', 5 * i + 5, 10, 0)
            cmds.setAttr(f'{node}.translateX', i + 0.5)
        offsets = {c: cmds.listAttr(c, ud=True) for c in made}
        ids = {c: _uuid(c) for c in made}
        before = _motion(PAIR)
        count = len(cmds.ls(type='constraint'))
        for i in range(3):
            _build(force_rebuild=full)
            label = f'{word}, rebuild {i + 1}'
            check(f'{label}: the same constraints',
                  all(_uuid(c) == u for c, u in ids.items()),
                  [c for c, u in ids.items() if _uuid(c) != u])
            check(f'{label}: with their targets',
                  all(cmds.listAttr(c, ud=True) == a for c, a in offsets.items()))
            check(f"{label}: the target added to the build's", on_mid())
            check(f'{label}: no others', len(cmds.ls(type='constraint')) == count,
                  f"{count} -> {len(cmds.ls(type='constraint'))}")
            drift = _drift(before, _motion(PAIR))
            check(f'{label}: the pose is the same', drift[0] < 2e-3, drift)
        held = _world(on_control)
        cmds.setAttr(f'{targets[0]}.translateY', 9)
        check(f'{word}: they still work', not _close(held, _world(on_control)))

        _options(False, 'KEEP_CONSTRAINTS')
        rest = cmds.getAttr(f'{on_control}.translate')[0]
        _build(force_rebuild=full)
        check(f'{word}, off: all gone', not cmds.ls(list(ids.values())) and not on_mid())
        check(f'{word}, off: the channel keeps its value',
              _close(rest, cmds.getAttr(f'{on_control}.translate')[0]))
        check(f'{word}, off: the keys stay',
              cmds.keyframe('IK_L_tail_ik_04_ctrl', attribute='translateX',
                            q=True, valueChange=True) == [0, 2])
        check(f"{word}, off: the build's own are there", len(
            cmds.listRelatives('IK_L_tail_spline_mid_ctrl_grp', type='constraint') or []) == 1)

        # Keys off, constraints on
        _options(True)
        _options(False, 'KEEP_KEYS')
        mine = cmds.pointConstraint(targets[1], 'IK_L_tail_ik_04_ctrl', mo=True)[0]
        _build(force_rebuild=full)
        check(f'{word}, Keep Keys off: the constraint stays and the keys go',
              cmds.objExists(mine) and cmds.isConnected(
                  f'{mine}.constraintTranslateX', 'IK_L_tail_ik_04_ctrl.translateX'))
    return check.ok()


def test_added_targets(force=False):
    '''A target that a person added to a constraint of the build.'''
    check = Checks("TARGETS ADDED TO THE BUILD'S CONSTRAINTS")
    ctrl = 'L_tail_upvec_end_ctrl'
    fk_mode = rt_constants.ikfk_fk_mode_index()

    def targets(group):
        found = cmds.listRelatives(group, type='parentConstraint') or []
        if len(found) != 1:
            return found, {}
        names = [n.split('|')[-1] for n in
                 cmds.parentConstraint(found[0], q=True, targetList=True)]
        aliases = cmds.parentConstraint(found[0], q=True, weightAliasList=True)
        return found[0], dict(zip(names, aliases))

    for full, word in KINDS:
        _new()
        group = rt_control.built_controls('L_tail')[ctrl][0]
        prop = cmds.spaceLocator(n='prop')[0]
        cmds.setAttr(f'{prop}.translate', 1, 4, 2)
        constraint = cmds.parentConstraint(prop, group, mo=True)[0]
        weight = targets(group)[1][prop]
        for frame, value in ((1, 0.25), (20, 0.75)):
            cmds.setKeyframe(f'{constraint}.{weight}', t=frame, v=value)
        cmds.setAttr(f'{prop}.translateX', 3)
        before = _motion(PAIR)
        for i in (1, 2):
            _build(force_rebuild=full)
            label = f'{word}, rebuild {i}'
            constraint, found = targets(group)
            check(f'{label}: one constraint, with the target added',
                  len(found) == 4 and prop in found, (constraint, found))
            check(f'{label}: its weight keeps its keys', prop in found and cmds.keyframe(
                f'{constraint}.{found[prop]}', q=True, valueChange=True) == [0.25, 0.75])
            drift = _drift(before, _motion(PAIR))
            check(f'{label}: the same motion', drift[0] < 1e-3, drift)

        _build(num_ctrl_ik=3, force_rebuild=full)
        constraint, found = targets(group)
        ours = ['IK_L_tail_spline_top_ctrl', 'IK_L_tail_ik_03_ctrl', 'IK_L_tail_float_03_ctrl']
        check(f'{word}, other counts: the new targets and the added one',
              sorted(found) == sorted(ours + [prop]), found)
        for mode in range(3):
            if mode == fk_mode or sorted(found) != sorted(ours + [prop]):
                continue
            cmds.setAttr(f'{COG}.L_tail_ikfk', mode)
            got = [cmds.getAttr(f'{constraint}.{found[t]}') for t in ours]
            check(f'{word}, other counts, mode {mode}: the weights of the build',
                  got == [1 if j == mode else 0 for j in range(3)], got)

        _options(False, 'KEEP_CONSTRAINTS')
        lost = rt_keep.losses(fk=True, ik=True).get('Keep Constraints is off', [])
        check(f'{word}, off: it is listed',
              any(item.startswith(f'{prop} as a target of') for item in lost), lost)
        _build(num_ctrl_ik=3, force_rebuild=full)
        constraint, found = targets(group)
        check(f'{word}, off: it is gone', sorted(found) == sorted(ours), found)
        check(f'{word}, off: and its keys', not cmds.ls(f'{constraint.split("|")[-1]}_prop*',
                                                        type='animCurve'))
    return check.ok()


# KEEP SHAPES ==========================================================

def test_shapes(force=False):
    '''Keep Shapes, on and off, and the PRESERVE_CTRL ticks.'''
    check = Checks('KEEP SHAPES')

    def shapes(ctrl):
        found = cmds.listRelatives(ctrl, s=True, f=True) or []
        return [(cmds.getAttr(f'{s}.controlPoints[*]'),
                 cmds.getAttr(f'{s}.overrideColor')) for s in found]

    def same(a, b):
        return len(a) == len(b) and all(
            ca == cb and all(_close(p, q) for p, q in zip(pa, pb))
            for (pa, ca), (pb, cb) in zip(a, b))

    ticks = dict(rt_constants.PRESERVE_CTRL)
    for full, word in KINDS:
        _new()
        new = {c: shapes(c) for c in _controls(PAIR)}
        edited = ['L_tail_base_ctrl', 'L_tail_02_ctrl', 'FK_L_tail_03_ctrl',
                  'IK_L_tail_ik_03_ctrl', 'IK_L_tail_float_02_ctrl',
                  'IK_L_tail_spline_mid_ctrl', 'L_tail_upvec_base_ctrl']
        edited = [c for c in edited if cmds.objExists(c)]
        for ctrl in edited:
            cmds.move(0.3, 0.6, 0, f'{ctrl}.cv[0:2]', r=True, os=True)
            rt_control.set_control_color(ctrl, 'yellow')
        held = {c: shapes(c) for c in _controls(PAIR)}
        for i in range(2):
            _build(force_rebuild=full)
            off = [c for c in held if not same(held[c], shapes(c))]
            check(f'{word}, rebuild {i + 1}: every shape is kept', not off, off)
        # New controls between kept ones, the up-vector ones included
        _options(False, 'KEEP_SHAPES')
        rt_constants.PRESERVE_CTRL['ik'] = True
        _build(force_rebuild=full)
        for ctrl in edited:
            kept = ctrl == 'IK_L_tail_ik_03_ctrl'
            check(f"{word}, off: {ctrl} is {'kept' if kept else 'new'}",
                  same(shapes(ctrl), (held if kept else new)[ctrl]))
        rt_constants.PRESERVE_CTRL.update(ticks)
    _new()
    ends = [c for c, (_, kind) in rt_control.built_controls('L_tail').items()
            if kind == 'upvec']
    place = {c: shapes(c) for c in ends}
    cmds.delete([rt_control.built_controls('L_tail')[ends[0]][0]])
    _build(force_rebuild=True)
    check('a new up-vector control gets its offset, a kept one stays',
          all(same(place[c], shapes(c)) for c in ends))
    return check.ok()


# THE REST =============================================================

def test_root_toggles(force=False):
    '''The visibility toggles on the root keep their values and keys.'''
    check = Checks('ROOT TOGGLES')
    for full, word in KINDS:
        _new()
        default = dict(geo=1, controls=1, rig_systems=0, skeleton=0, ik_skeleton=0,
                       fk_skeleton=0, clusters=0, export_geo=0)
        got = {a: cmds.getAttr(f'{ROOT}.{a}') for a in default}
        check(f'{word}: a new root has the defaults', got == default, got)
        mine = dict(default, geo=0, skeleton=1, clusters=1, export_geo=2)
        for attr, value in mine.items():
            cmds.setAttr(f'{ROOT}.{attr}', value)
        cmds.setKeyframe(f'{ROOT}.controls', t=1, v=0)
        # Put out of order, as an edit by hand can leave them
        order = cmds.listAttr(ROOT, ud=True)
        cmds.deleteAttr(f'{ROOT}.geo')
        cmds.addAttr(ROOT, ln='geo', nn='Geometry', at='enum', en='Hide:Show', k=True)
        cmds.connectAttr(f'{ROOT}.geo', 'geometry.visibility', f=True)
        _build(force_rebuild=full)
        got = {a: cmds.getAttr(f'{ROOT}.{a}') for a in default}
        check(f'{word}: they keep their values', got == dict(mine, controls=0), got)
        check(f'{word}: and keys', cmds.keyframe(f'{ROOT}.controls', q=True, kc=True) == 1)
        check(f'{word}: and are in order again', cmds.listAttr(ROOT, ud=True) == order,
              cmds.listAttr(ROOT, ud=True))
        check(f'{word}: and connected', not cmds.getAttr('geometry.visibility'))
    return check.ok()


def test_posed_body(force=False):
    '''A rebuild with the root and cog posed.'''
    check = Checks('ROOT AND COG POSED')
    for full, word in KINDS:
        _new()
        rest = _motion(PAIR)
        cmds.setAttr(f'{ROOT}.translate', 2, 0, 5)
        for frame, value in ((1, 10), (20, 60)):
            cmds.setKeyframe(COG, attribute='rotateY', t=frame, v=value)
        cmds.setAttr('IK_L_tail_ik_05_ctrl.space', 3)
        cmds.setAttr(f'{COG}.L_tail_ikfk', 1)
        before = _motion(PAIR)
        for i in range(2):
            cmds.currentTime(20)
            _build(force_rebuild=full)
            drift = _drift(before, _motion(PAIR))
            check(f'{word}, rebuild {i + 1}: the same motion', drift[0] < 1e-3, drift)
        cmds.cutKey(COG)
        cmds.setAttr(f'{COG}.rotateY', 0)
        cmds.setAttr(f'{ROOT}.translate', 0, 0, 0)
        cmds.setAttr('IK_L_tail_ik_05_ctrl.space', 0)
        cmds.setAttr(f'{COG}.L_tail_ikfk', rt_constants.IKFK_SWITCH[3])
        drift = _drift(rest, _motion(PAIR))
        check(f'{word}: at zero the tail is where it was built', drift[0] < 1e-3, drift)
    return check.ok()


def test_moved_rig(force=False):
    '''A rebuild after the whole rig was moved: the tails stay with it.'''
    check = Checks('RIG MOVED')
    place = cmds.createNode('transform')
    cmds.setAttr(f'{place}.translate', 2, 0, 5)
    cmds.setAttr(f'{place}.rotate', 0, 30, 0)
    offset = cmds.getAttr(f'{place}.matrix')
    cmds.delete(place)

    def move_top():
        # The fixture sets ROOT
        top = rt_naming.fstr('', rt_constants.ROOT_GRP)
        cmds.setAttr(f'{top}.translate', 2, 0, 5)
        cmds.setAttr(f'{top}.rotateY', 30)

    def posed():
        move_top()
        for frame, value in ((1, 10), (20, 60)):
            cmds.setKeyframe(COG, attribute='rotateY', t=frame, v=value)

    def built_before():
        # A rest pose stored before the frame was
        for joint in [j for p in PAIR for j in rt_constants.JOINTS_BN[p]]:
            cmds.setAttr(f'{joint}.{rt_rest.FRAME_ATTR}', lock=False)
            cmds.deleteAttr(f'{joint}.{rt_rest.FRAME_ATTR}')
        move_top()

    moves = (('the top group', move_top),
             ('the offset of the root', lambda: cmds.setAttr(
                 f'{ROOT}.offsetParentMatrix', offset, type='matrix')),
             ('the offset of the cog', lambda: cmds.setAttr(
                 f'{COG}.offsetParentMatrix', offset, type='matrix')),
             ('the top group, with the cog posed', posed),
             ('a rig built before the frame was stored', built_before))
    for name, move in moves:
        for full, word in KINDS:
            _new()
            move()
            before = _motion(PAIR)
            for i in (1, 2):
                _build(force_rebuild=full)
                drift = _drift(before, _motion(PAIR))
                check(f'{word}, {name}, rebuild {i}: the tails stay with it',
                      drift[0] < 1e-3, drift)

    # Remove Rig leaves the skeleton where the rig is
    _new()
    moved = (2, 0, 5)
    cmds.setAttr(f"{rt_naming.fstr('', rt_constants.ROOT_GRP)}.translate", *moved)
    joints = [j for p in PAIR for j in rt_constants.JOINTS_BN[p]]
    # The rest pose, not the live one, which the spline has smoothed a
    # little at the tip
    rest = {j: cmds.getAttr(f'{j}.{rt_rest.REST_ATTR}')[12:15] for j in joints}
    rt_cleanup.remove_rig()
    off = [j for j in joints if not _close(
        [r + m for r, m in zip(rest[j], moved)],
        cmds.xform(j, q=True, ws=True, t=True))]
    check('Remove Rig: the skeleton stays where the rig was moved to', not off, off)
    return check.ok()


def test_top_group(force=False):
    '''The joints, controls and meshes move with the top group exactly.'''
    check = Checks('TOP GROUP MOVED')
    rt_constants.KEEP_WEIGHTS = True
    _new()
    top = rt_naming.fstr('', rt_constants.ROOT_GRP)
    joints = [j for p in PAIR for j in rt_constants.JOINTS_BN[p]]

    def move(t=(0, 0, 0), r=(0, 0, 0)):
        cmds.setAttr(f'{top}.translate', *t)
        cmds.setAttr(f'{top}.rotate', *r)

    def places():
        points = []
        for node in joints + _controls(PAIR):
            points.append(_world(node)[12:15])
        for part in PAIR:
            flat = cmds.xform(f'{part}_geo.vtx[*]', q=True, ws=True, t=True)
            points += [flat[i:i + 3] for i in range(0, len(flat), 3)]
        # Two more points on each joint, for its rotation
        for joint in joints:
            matrix = om.MMatrix(_world(joint))
            points += [list(om.MPoint(p) * matrix)[:3] for p in ((1, 0, 0), (0, 1, 0))]
        return points

    def off(a, b, matrix=om.MMatrix()):
        return max((om.MPoint(p) * matrix).distanceTo(om.MPoint(q))
                   for p, q in zip(a, b))

    def pose(mode):
        for part in PAIR:
            rig = rt_meta.find_rig(part, '')
            cmds.setAttr(rig.mode_plug(), mode)
            for i, ctrl in enumerate(rig.mode_controls(rig.modes[mode])):
                for attr, value in (('translateX', 0.3 * i), ('rotateZ', 8), ('rotateY', 5)):
                    if cmds.getAttr(f'{ctrl}.{attr}', settable=True):
                        cmds.setAttr(f'{ctrl}.{attr}', value)

    def follows(label):
        for mode in range(4):
            pose(mode)
            for name, t, r in (('moved', (10, 30, 0), (0, 0, 0)),
                               ('turned', (0, 0, 0), (20, 30, 40))):
                move()
                rest = places()
                move(t, r)
                error = off(rest, places(), om.MMatrix(_world(top)))
                # The last CV of the solver curve is a little off after any
                # turn, one of root_ctrl too
                check(f'{label}, mode {mode}, {name}: it stays in one piece',
                      error < 0.02, error)
        move()

    def meshes():
        for part in PAIR:
            mesh = cmds.polyCylinder(n=f'{part}_geo', sy=8, h=20, ax=(0, 0, 1))[0]
            cmds.xform(mesh, ws=True, t=_world(f'BN_{part}_05_jnt')[12:15])
            cmds.parent(mesh, 'geometry')
        _build(bind_geometry=True)

    meshes()
    follows('a new rig')
    for full, word in KINDS:
        pose(1)
        home = places()
        move((10, 30, 0), (20, 30, 40))
        _build(bind_geometry=True, force_rebuild=full)
        move()
        error = off(home, places())
        check(f'{word} rebuild while it is moved: it goes back', error < 1e-3, error)
        follows(f'{word} rebuild')

    # A mesh that was bound by an older version, or by hand
    skins = [rt_maya.find_skincluster(f'{p}_geo') for p in PAIR]
    for skin in skins:
        cmds.setAttr(f'{skin}.relativeSpaceMode', 0)
    move((10, 30, 0))
    _build(bind_geometry=True)
    follows('a mesh bound before')
    # One that was placed by hand afterwards stays where it is
    cmds.setAttr(f'{skins[0]}.relativeSpaceMode', 0)
    for axis in 'XYZ':
        cmds.setAttr(f'L_tail_geo.translate{axis}', lock=False)
    cmds.move(0, 4, 0, 'L_tail_geo', r=True)
    before = places()
    _build(bind_geometry=True)
    error = off(before, places())
    check('a mesh placed by hand after binding stays there', error < 1e-3, error)

    # A new rest pose, as Setup makes it, under a group that has been moved
    _new()
    meshes()
    rt_cleanup.remove_rig()
    group = cmds.group('BN_L_tail_00_jnt', 'L_tail_geo')
    cmds.setAttr(f'{group}.translate', 10, 30, 0)
    cmds.setAttr(f'{group}.rotate', 20, 30, 40)
    before = cmds.xform('L_tail_geo.vtx[*]', q=True, ws=True, t=True)
    joint = 'BN_L_tail_04_jnt'
    kids = cmds.listRelatives(joint, c=True, f=True)
    kids = cmds.parent(kids, w=True)
    cmds.rotate(30, 0, 0, joint, r=True, os=True)
    cmds.parent(kids, joint)
    check('a turned joint bends the mesh first', not _close(
        before, cmds.xform('L_tail_geo.vtx[*]', q=True, ws=True, t=True)))
    rt_maya.rebaseline_skin('L_tail')
    check('a new rest pose leaves the mesh where it is', _close(
        before, cmds.xform('L_tail_geo.vtx[*]', q=True, ws=True, t=True)))
    return check.ok()


def test_bind_again(force=False):
    '''
    With Keep Weights off a mesh is bound again where it is, with the same
    weights, wherever the rig is.
    '''
    check = Checks('BOUND AGAIN')
    top = rt_fixture.FIXTURE_ROOT
    offset = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 17, 0, 1]

    geos = [f'{p}_geo' for p in PAIR]

    def meshes():
        cmds.group(em=True, n='geometry', p=top)
        for part, geo in zip(PAIR, geos):
            cmds.polyCylinder(n=geo, sy=8, h=20, ax=(0, 0, 1))
            cmds.parent(geo, 'geometry', r=True)
            cmds.xform(geo, ws=True, t=_world(f'BN_{part}_05_jnt')[12:15])

    def points():
        return [cmds.pointPosition(v) for g in geos
                for v in cmds.ls(f'{g}.vtx[*]', fl=True)]

    def weights():
        return [cmds.skinPercent(rt_maya.find_skincluster(g), v, q=True, v=True)
                for g in geos for v in cmds.ls(f'{g}.vtx[*]', fl=True)]

    def off(a, b):
        return max(math.dist(p, q) for p, q in zip(a, b))

    def offset_cog():
        # The cog of an autorigger, whose place is in its offset
        cmds.circle(n=ROOT)
        cmds.parent(ROOT, top)
        cmds.circle(n=COG)
        cmds.parent(COG, ROOT)
        cmds.setAttr(f'{COG}.offsetParentMatrix', offset, type='matrix')

    def move_top():
        cmds.setAttr(f'{top}.translate', 10, 30, 0)

    def turn_top():
        move_top()
        cmds.setAttr(f'{top}.rotate', 0, 30, 20)

    def move_root():
        cmds.setAttr(f'{ROOT}.offsetParentMatrix', offset, type='matrix')

    def pose_body():
        cmds.setAttr(f'{ROOT}.translate', 3, 4, 5)
        cmds.setAttr(f'{COG}.rotate', 10, 20, 30)

    # What is in place before the first build, and what moves after it
    for name, before, after in (
            ('at the origin', None, None),
            ('a cog with an offset', offset_cog, None),
            ('that cog and the root posed', offset_cog, pose_body),
            ('first built on a moved top group', move_top, None),
            ('the top group moved and turned', None, turn_top),
            ('the root moved by its offset', None, move_root)):
        for full, word in KINDS:
            cmds.file(new=True, force=True)
            cmds.group([rt_fixture._make_chain(p, 12) for p in PAIR], n=top)
            if before:
                before()
            meshes()
            modeled = points()
            rt_constants.KEEP_WEIGHTS = True
            _build(bind_geometry=True)
            error, painted = off(modeled, points()), weights()
            # The spline smooths the joints a little
            check(f'{name}, first build: the meshes stay', error < 0.01, error)
            if after:
                after()
            placed = points()
            rt_constants.KEEP_WEIGHTS = False
            for i in (1, 2):
                _build(bind_geometry=True, force_rebuild=full)
                error = off(placed, points())
                check(f'{word}, {name}, rebuild {i}: the meshes stay',
                      error < 0.005, error)
                error = off(painted, weights())
                check(f'{word}, {name}, rebuild {i}: the same weights',
                      error < 0.02, error)
            rt_constants.KEEP_WEIGHTS = True
    return check.ok()


def test_selected(force=False):
    '''
    rig_tail_selected builds every included tail, not only the one whose
    first joint is selected, so all of them keep their work.
    '''
    check = Checks('A BUILD FROM A SELECTED JOINT')
    for full, word in KINDS:
        rigs = _new()
        rt_fixture.animate(rigs['L_tail'], 'IK')
        _dress_static('R_tail')
        before, keys = _motion(PAIR), rt_fixture.key_state(_controls(PAIR))
        rt_constants.FORCE_REBUILD = full
        for i in range(2):
            cmds.select('BN_L_tail_00_jnt')
            rt.rig_tail_selected(root=rt_fixture.FIXTURE_ROOT)
            drift = _drift(before, _motion(PAIR))
            check(f'{word}, build {i + 1}: the same motion', drift[0] < 1e-3, drift)
            check(f'{word}, build {i + 1}: the same keys',
                  rt_fixture.key_state(_controls(PAIR)) == keys)
    return check.ok()


def _setup_of_rig():
    '''What a build of one tail must not change: the settings and the cog.'''
    return dict(parts=list(rt_constants.RIGPARTS),
                excluded=list(rt_constants.RIGPARTS_EXCLUDE),
                root=rt_constants.ROOT,
                top=rt_cleanup.find_existing_root_grp(),
                cog=cmds.listAttr(COG, ud=True),
                flags=[cmds.getAttr(f'{COG}.{p}_override') for p in PAIR])


def test_single(force=False):
    '''
    rig_tail_single on either tail of a pair. L_tail is the mirrored one, so
    its controls depend on finding R_tail in RIGPARTS.
    '''
    check = Checks('ONE TAIL OF A PAIR')
    for full, word in KINDS:
        for part, other in (PAIR, PAIR[::-1]):
            for posed in (False, True):
                rigs = _new()
                name = f"{word}, {part}, {'posed' if posed else 'at rest'}"
                for p in PAIR:
                    cmds.setAttr(f'{COG}.{p}_ikfk', 1)
                cmds.setAttr(f'{COG}.{other}_override', 1)
                if posed:
                    rt_fixture.animate(rigs[part], 'IK')
                    _dress_static(other)
                before, keys = _motion(PAIR), rt_fixture.key_state(_controls(PAIR))
                rig, untouched = _setup_of_rig(), _state(other)
                rt_constants.FORCE_REBUILD = full
                for i in range(2):
                    rt.rig_tail_single(root=part)
                    drift = _drift(before, _motion(PAIR))
                    check(f'{name}, build {i + 1}: the same motion', drift[0] < 1e-3, drift)
                check(f'{name}: the same keys',
                      rt_fixture.key_state(_controls(PAIR)) == keys)
                now = _setup_of_rig()
                check(f'{name}: the same settings, top group and cog', now == rig,
                      [(k, rig[k], now[k]) for k in rig if now[k] != rig[k]])
                gone, cut = _lost(untouched, _state(other))
                check(f'{name}: {other} is not touched', not gone and not cut,
                      (gone[:4], cut[:2]))
                if not posed:
                    for p in PAIR:
                        dials = _responds(p)
                        check(f'{name}: the attributes move {p}', all(dials.values()), dials)
    return check.ok()


def test_single_names(force=False):
    '''A mesh with the tail's name isn't taken for the top group.'''
    check = Checks('A MESH NAMED LIKE THE TAIL')
    for full, word in KINDS:
        _new()
        for part in PAIR:
            mesh = cmds.polyCylinder(n=part, sy=8, h=20, ax=(0, 0, 1))[0]
            cmds.xform(mesh, ws=True, t=_world(f'BN_{part}_05_jnt')[12:15])
            cmds.skinCluster(rt_constants.JOINTS_BN[part], mesh, tsb=True)
            cmds.parent(mesh, 'geometry')
            cmds.setAttr(f'{COG}.{part}_ikfk', 1)
            cmds.setAttr(f'IK_{part}_ik_03_ctrl.rotateX', 25)
        points = {p: cmds.xform(f'{p}.vtx[*]', q=True, ws=True, t=True) for p in PAIR}
        rt_constants.FORCE_REBUILD = full
        for part in PAIR:
            rt.rig_tail_single(root=part)
            rt_fixture.evaluate()
            check(f'{word}, {part}: the meshes stay where they are', all(
                _close(points[p], cmds.xform(f'{p}.vtx[*]', q=True, ws=True, t=True))
                for p in PAIR))
            check(f'{word}, {part}: the top group too', cmds.listRelatives(
                'geometry', p=True) == [rt_fixture.FIXTURE_ROOT])
    return check.ok()


def test_single_roster(force=False):
    '''Which rig parts and names a build of one tail leaves behind.'''
    check = Checks('SETTINGS AFTER A BUILD OF ONE TAIL')

    def settings(label, parts, root, excluded=()):
        found = (rt_constants.RIGPARTS, rt_constants.ROOT, rt_constants.RIGPARTS_EXCLUDE,
                 rt_cleanup.find_existing_root_grp())
        check(label, found == (list(parts), root, list(excluded), root), found)

    # The first build in a scene, and a rebuild of a rig with one tail
    _new(('C_tail',))
    before = _motion(('C_tail',))
    for full, word in KINDS:
        rt_constants.FORCE_REBUILD = full
        rt.rig_tail_single(root='C_tail')
        settings(f'one tail, {word}: the rig is named after it', ['C_tail'], 'C_tail')
        drift = _drift(before, _motion(('C_tail',)))
        check(f'one tail, {word}: it stays where it is', drift[0] < 1e-3, drift)
    cmds.file(new=True, force=True)
    _forget()
    rt_constants.RIGPARTS = list(PAIR)
    for part in PAIR:
        rt_fixture._make_chain(part, 12)
    rt.rig_tail_single(root='L_tail')
    settings('no rig yet: the rig is named after the tail', ['L_tail'], 'L_tail')
    check('no rig yet: only that tail is built', rt_cache.built_parts() == ['L_tail'])

    # A second tail joins the rig that the first one made
    before = _motion(('L_tail',))
    rt.rig_tail_single(root='R_tail')
    settings('a second tail joins the rig', PAIR, 'L_tail')
    check('and both are built', rt_cache.built_parts() == list(PAIR))
    drift = _drift(before, _motion(('L_tail',)))
    check('and the first one stays where it is', drift[0] < 1e-3, drift)

    # Exclusions, also after a build that stops
    _new()
    name = rt_fixture.FIXTURE_ROOT
    rt_constants.RIGPARTS_EXCLUDE = ['R_tail']
    rt.rig_tail_single(root='L_tail')
    settings('an excluded tail stays excluded', PAIR, name, ['R_tail'])
    rt.rig_tail_single(root='R_tail')
    settings('the tail itself is included again', PAIR, name)
    real = rt.rt_connect.connect_rig_tail

    def stop(fk, ik):
        raise RuntimeError('stopped by the test')

    rt.rt_connect.connect_rig_tail = stop
    try:
        rt.rig_tail_single(root='L_tail')
    except RuntimeError as err:
        check('the build stopped', str(err) == 'stopped by the test', err)
    finally:
        rt.rt_connect.connect_rig_tail = real
    settings('a build that stops excludes nothing', PAIR, name)

    # A new session, with the settings of another scene
    _new()
    for part in PAIR:
        cmds.setAttr(f'{COG}.{part}_ikfk', 1)
        cmds.setAttr(f'IK_{part}_ik_03_ctrl.rotateX', 25)
    before = _motion(PAIR)
    _forget()
    rt_constants.RIGPARTS, rt_constants.ROOT = ['tail_a', 'tail_b'], 'other'
    rt.rig_tail_single(root='L_tail')
    settings('a new session takes the parts and name of the rig', PAIR, name)
    drift = _drift(before, _motion(PAIR))
    check('and the tails stay where they are', drift[0] < 1e-3, drift)
    return check.ok()


def _forget():
    '''Forget the last build, as a new session does.'''
    for name in ('JOINTS_BN', 'JOINTS_FK', 'JOINTS_IK', 'JOINTS_FX'):
        getattr(rt_constants, name).clear()
    rt_constants.LAST_BUILD = dict(
        rigparts=[], root='', joints_pos={}, curves={}, num_ctrl_fk=None, num_ctrl_ik=None,
        indiv_fk=None, build_mode=None)


def test_new_session(force=False):
    '''The first build of a session is a full one, also for a posed rig.'''
    check = Checks('FIRST BUILD OF A SESSION')
    rigs = _new()
    rt_fixture.animate(rigs['L_tail'], 'IK')
    _dress_static('R_tail')
    kid = cmds.spaceLocator(n='kid')[0]
    cmds.parent(kid, 'FK_L_tail_09_ctrl', r=True)
    before = _motion(PAIR)
    curve = _uuid('IK_L_tail_crv')
    _forget()
    with Log() as log:
        _build()
    check('it was a full rebuild', not _light(curve))
    drift = _drift(before, _motion(PAIR))
    check('the motion is the same', drift[0] < 1e-3, drift)
    check('nothing was moved out', cmds.listRelatives(kid, p=True) == ['FK_L_tail_09_ctrl']
          and not any('moved out' in line for line in log.lines), log.lines[:3])
    return check.ok()


def test_reopened(force=False):
    '''
    After opening a scene, a rig that the last build didn't make gets a full
    rebuild, however much it looks like it. One it did make gets a light one.
    '''
    check = Checks('ANOTHER SCENE OPENED')
    folder = tempfile.mkdtemp()
    first, last = (os.path.join(folder, f'{n}.ma').replace('\\', '/')
                   for n in ('first', 'last'))

    def save(path):
        cmds.file(rename=path)
        cmds.file(save=True, type='mayaAscii')

    _new()
    save(first)
    _build(force_rebuild=True)
    save(last)
    for path, full in ((last, False), (first, True), (last, True)):
        cmds.file(path, open=True, force=True)
        name = f"{os.path.basename(path)}, {'another' if full else 'the last'} build"
        curve, before = _uuid('IK_L_tail_crv'), _motion(PAIR)
        _build()
        check(f"{name}: {'full' if full else 'light'}", _light(curve) != full)
        drift = _drift(before, _motion(PAIR))
        check(f'{name}: the same motion', drift[0] < 1e-3, drift)
    cmds.file(new=True, force=True)
    for path in (first, last):
        os.remove(path)
    os.rmdir(folder)
    return check.ok()


def test_undo(force=False):
    '''One undo takes back a rebuild, and what was set aside with it.'''
    check = Checks('UNDO')
    cmds.undoInfo(state=True, infinity=True)
    for on in (True, False):
        for full, word in KINDS:
            rigs = _new()
            _options(on)
            word = f"{word}, options {'on' if on else 'off'}"
            rt_fixture.animate(rigs['L_tail'], 'IK')
            _dress_static('R_tail')
            target = cmds.spaceLocator(n='target')[0]
            mine = cmds.parentConstraint(target, 'IK_R_tail_ik_02_ctrl', mo=True)[0]
            cmds.move(0, 1, 0, 'L_tail_base_ctrl.cv[0]', r=True)
            cmds.currentTime(7)
            nodes = _controls(PAIR) + [COG, ROOT]
            before = (_values(nodes), rt_fixture.key_state(nodes), set(cmds.ls()),
                      cmds.pointPosition('L_tail_base_ctrl.cv[0]', l=True))
            places = {n: _world(n) for n in nodes}
            _build(force_rebuild=full)
            cmds.undo()
            check(f'{word}: values', not _changed(before[0], _values(nodes)),
                  _changed(before[0], _values(nodes))[:4])
            check(f'{word}: keys', rt_fixture.key_state(nodes) == before[1])
            check(f'{word}: nodes', set(cmds.ls()) == before[2],
                  sorted(set(cmds.ls()) ^ before[2])[:6])
            check(f'{word}: shapes', _close(before[3], cmds.pointPosition(
                'L_tail_base_ctrl.cv[0]', l=True)))
            check(f'{word}: the constraint', cmds.objExists(mine))
            off = [n for n in nodes if not _close(places[n], _world(n))]
            check(f'{word}: places', not off, off[:4])
    return check.ok()


def test_failed_build(force=False):
    '''A build that stops partway leaves nothing on the stand-ins.'''
    check = Checks('A BUILD THAT STOPS')
    rigs = _new()
    rt_fixture.animate(rigs['L_tail'], 'IK')
    keys = rt_fixture.key_state(_controls(PAIR))
    real = rt.rt_connect.connect_rig_tail

    def stop(fk, ik):
        raise RuntimeError('stopped by the test')

    rt.rt_connect.connect_rig_tail = stop
    try:
        _build(force_rebuild=True)
        said = ''
    except RuntimeError as err:
        said = str(err)
    finally:
        rt.rt_connect.connect_rig_tail = real
    check('the error is the one of the build', said == 'stopped by the test', said)
    check('the keys are on the controls', rt_fixture.key_state(_controls(PAIR)) == keys)
    check('nothing left of the stand-ins', not cmds.ls(f'*{rt_keep.HOLDER}*'))
    return check.ok()


def test_losses(force=False):
    '''losses lists hand-made work that would go, and nothing else.'''
    check = Checks('WHAT A BUILD WOULD DELETE')

    def ask(**kwargs):
        for name, value in kwargs.items():
            setattr(rt_constants, name, value)
        before = set(cmds.ls())
        found = rt_keep.losses(True, True)
        check('the scene is not changed', set(cmds.ls()) == before)
        return found

    for parts in (PAIR, ('C_tail',)):
        _new(parts)
        check(f'{parts[0]}: nothing on a new rig', not ask(), ask())
        _options(False)
        check(f'{parts[0]}: nothing on a new rig with the options off', not ask(), ask())
    _new()
    cmds.setAttr('IK_L_tail_ik_02_ctrl.rotateX', 20)
    cmds.setKeyframe('IK_L_tail_ik_05_ctrl', attribute='rotateX', t=1, v=3)
    target = cmds.spaceLocator(n='target')[0]
    mine = cmds.parentConstraint(target, 'IK_R_tail_ik_02_ctrl', mo=True)[0]
    cmds.setAttr('L_tail_base_ctrl.curlX', 3)
    cmds.move(0, 1, 0, 'R_tail_base_ctrl.cv[0]', r=True)
    check('options on: nothing', not ask(), ask())
    effects = dict(rt_constants.EFFECTS)
    found = ask(NUM_CTRL_IK=3)
    check('fewer controls: only the one with keys',
          found == {'Controls that the new layout does not have':
                    ['IK_L_tail_ik_05_ctrl (keys)']}, found)
    found = ask(NUM_CTRL_IK=5, EFFECTS=dict(effects, curl=False))
    check('Curl off: its attribute', found == {
        'Attributes of options that are turned off': ['L_tail_base_ctrl.curlX']}, found)
    cmds.setKeyframe(f'{COG}.all_curlX', t=1, v=2)
    found = ask(EFFECTS=dict(effects, curl=False))
    check('Curl off: its ALL TAILS attribute too', found == {
        'Attributes of options that are turned off':
            ['L_tail_base_ctrl.curlX', f'{COG}.all_curlX']}, found)
    found = ask(EFFECTS=effects, MAIN_CONTROLLER=False)
    check('Inherit off: the attribute on the cog', found == {
        'Attributes of options that are turned off': [f'{COG}.all_curlX']}, found)
    check('and nothing with it on', not ask(MAIN_CONTROLLER=True), ask())
    cmds.cutKey(COG, attribute='all_curlX')
    cmds.setAttr(f'{COG}.all_curlX', 0)
    found = ask(EFFECTS=effects, KEEP_KEYS=False)
    check('Keep Keys off', set(found.get('Keep Keys is off', [])) == {
        'IK_L_tail_ik_02_ctrl (pose)', 'IK_L_tail_ik_05_ctrl (keys)',
        'L_tail_base_ctrl (attributes)'} and len(found) == 1, found)
    found = ask(KEEP_KEYS=True, KEEP_CONSTRAINTS=False)
    check('Keep Constraints off', found == {'Keep Constraints is off': [mine]}, found)
    found = ask(KEEP_CONSTRAINTS=True, KEEP_SHAPES=False)
    check('Keep Shapes off', found == {'Keep Shapes is off': ['R_tail_base_ctrl']}, found)
    rt_constants.PRESERVE_CTRL['base'] = True
    check('Keep Shapes off, its type ticked', not ask(), ask())
    rt_constants.PRESERVE_CTRL['base'] = False
    return check.ok()


def test_config(force=False):
    '''The options go through a config file, and are on for an older one.'''
    check = Checks('CONFIG')
    folder = tempfile.mkdtemp()
    path = os.path.join(folder, 'keep.json').replace('\\', '/')
    loaded = rt_constants.LOADED_CONFIG
    _options(False)
    rt_constants.save_config(path)
    _options(True)
    rt_constants.load_config(path)
    check('saved and loaded', not any(getattr(rt_constants, n) for n in OPTIONS))
    with open(path, 'w') as f:
        f.write('{"ROOT": "%s"}' % rt_constants.ROOT)
    rt_constants.load_config(path)
    check('on for a config without them', all(getattr(rt_constants, n) for n in OPTIONS))
    held = {n: rt_constants.__dict__.pop(n) for n in OPTIONS}
    check('on in a session without them', all(rt_keep.keeps(n) for n in OPTIONS)
          and rt_control.keeps_shapes('base'))
    rt_constants.__dict__.update(held)
    rt_constants.LOADED_CONFIG = loaded
    os.remove(path)
    os.rmdir(folder)
    return check.ok()


TESTS = (test_like_new, test_controls_stay, test_children, test_mesh_history,
         test_keys, test_links, test_linked_controls, test_changed_counts,
         test_constraints, test_added_targets, test_shapes,
         test_root_toggles, test_posed_body, test_moved_rig, test_top_group, test_bind_again, test_selected, test_single,
         test_single_names, test_single_roster, test_new_session, test_reopened, test_undo, test_failed_build, test_losses, test_config)


def run_all(force=False, names=None):
    '''
    Run every test and print a summary.

    Arguments
        force (bool): Discard unsaved changes in the open scene
        names (list): Only the tests with these names

    Return
        bool: True if all passed
    '''
    rt_fixture.guard_unsaved(force)
    with rt_fixture.isolated_constants():
        results = {t.__name__: t(force) for t in TESTS
                   if names is None or t.__name__ in names}
    print('\nSUMMARY')
    for name, passed in results.items():
        print(f'  {"PASS" if passed else "FAIL"}  {name}')
    return all(results.values())
