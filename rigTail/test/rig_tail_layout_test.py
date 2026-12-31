'''
# rig_tail_layout_test.py
author: Daisy Jane @gnitemouse

Tests that attributes and tails keep their order across rebuilds
(rig_tail_layout, and add_part and order_parts of rig_tail_cache).

USING IT

        import rig_tail_layout_test as t
        t.run_all()

    Every test opens a new scene and builds its own rig. A rebuild that
    changes options, adds a tail or moves one has to end with the attributes
    in the order that a new rig would have, with their values, keys and
    connections.

Functions:
    run_all: every test, with a summary
    test_option_toggles: turn Stretchy, effects and Main Controller off and on
    test_space_place: Space comes right below the IKFK Switch
    test_roster_order: reorder, exclude, remove and add a tail
    test_roster_helpers: the functions that place a rig part in the list
    orders: the attribute order of every control
    order_diff: where two orders differ
    pose_at: a tail's joints at one frame
    Checks: collects the results
    RelayLog: collects what relay logs
'''

import os
import tempfile

import maya.cmds as cmds

import rig_tail_cache as rt_cache
import rig_tail_constants as rt_constants
import rig_tail_ctrlall as rt_ctrlall
import rig_tail_naming as rt_naming
import rig_tail_test_fixture as rt_fixture

COG = 'cog_ctrl'


class Checks:
    '''Collects the results.'''
    def __init__(self, title):
        self.results = []
        print(f'\n=== {title} ===\n')

    def __call__(self, label, ok, detail=''):
        self.results.append(bool(ok))
        print(f'  {"PASS" if ok else "FAIL"}  {label}'
              + (f'  ({detail})' if detail and not ok else ''))
        return ok

    def ok(self):
        ok = all(self.results)
        print('RESULT:', 'PASS' if ok else 'FAIL')
        return ok


def orders():
    '''{node: user-defined attributes in channel-box order} for the cog and every control.'''
    nodes = [n for n in cmds.ls('*_ctrl', type='transform') or []]
    return {n: cmds.listAttr(n, ud=True) or [] for n in nodes}


def order_diff(want, got):
    '''Nodes whose attributes list differently, with where they first part.'''
    out = []
    for node in sorted(set(want) | set(got)):
        a, b = want.get(node), got.get(node)
        if a == b:
            continue
        if a is None or b is None:
            out.append(f'{node}: only in {"fresh" if b is None else "rebuilt"}')
            continue
        i = next((k for k, (x, y) in enumerate(zip(a, b)) if x != y),
                 min(len(a), len(b)))
        out.append(f'{node}[{i}]: fresh {a[i:i + 3]} rebuilt {b[i:i + 3]}')
    return out


class RelayLog:
    """Record what each rig_tail_layout.relay call made again."""
    def __enter__(self):
        import rig_tail_layout as rt_layout
        self.module, self.calls = rt_layout, []
        self.original = rt_layout.relay

        def relay():
            laid = self.original()
            self.calls.append(laid)
            return laid
        rt_layout.relay = relay
        return self

    def __exit__(self, *exc):
        self.module.relay = self.original


def pose_at(rig, frame):
    '''A tail's joints at one frame.'''
    return rt_fixture.bn_matrices_at(rig, frame)


def _same_pose(a, b, tol=1e-3):
    d = rt_fixture.compare_matrices(a, b)
    return d['pos'] < tol and d['rot'] < 0.05, d


# OPTION TOGGLES =======================================================

PLAIN = dict(effects=(), main_controller=False)
FULL = dict(effects=('stretchy', 'wave'), main_controller=True)
PARTS = ('L_tail', 'R_tail')


def test_option_toggles(force=False):
    '''
    A light rebuild that turns Stretchy, Wave and the Main Controller on,
    then off again, lists every attribute as a build from scratch would:
    attributes of an option turned off are deleted, keys and all, and the rest
    keep their keys and what they drive.
    '''
    c = Checks('ATTRIBUTE ORDER: OPTION TOGGLES')
    with rt_fixture.isolated_constants():
        rt_fixture.build_fixture(PARTS, force=force, **FULL)
        fresh_full = orders()
        rigs = rt_fixture.build_fixture(PARTS, force=True, **PLAIN)
        fresh_plain = orders()
        base = rigs['L_tail'].basectrl

        # Keys that making the attributes again has to keep: an attribute on a
        # base control, and a tail's mode switch on the cog
        for t, v in ((1, 0.0), (10, 40.0)):
            cmds.setKeyframe(base, attribute='twist', t=t, v=v)
        for t, v in ((1, 3), (10, 1)):
            cmds.setKeyframe(COG, attribute='R_tail_ikfk', t=t, v=v, ott='step')
        posed = pose_at(rigs['L_tail'], 10)

        rigs = rt_fixture.build_fixture(PARTS, new_scene=False, **FULL)
        diff = order_diff(fresh_full, orders())
        c('turning options on lists every attribute as a fresh build',
          not diff, '; '.join(diff[:4]))
        c('a keyed attribute keeps its keys',
          abs(cmds.getAttr(f'{base}.twist', time=10) - 40.0) < 1e-6)
        c('a keyed switch keeps its keys',
          cmds.getAttr(f'{COG}.R_tail_ikfk', time=10) == 1)
        cond = rt_ctrlall.condition_node('L_tail', 'twist')
        c('the attribute still feeds its Inherit condition',
          cmds.isConnected(f'{base}.twist', f'{cond}.colorIfTrueR'))
        cmds.setAttr(f'{COG}.L_tail_override', 1)
        same, d = _same_pose(posed, pose_at(rigs['L_tail'], 10))
        c('with Inherit on Base, the keyed twist poses the tail as before',
          same, str(d))
        flat = pose_at(rigs['L_tail'], 1)
        cmds.setAttr(f'{COG}.all_waveY', 5)
        cmds.setAttr(f'{base}.waveY', 5)
        waved, _ = _same_pose(flat, pose_at(rigs['L_tail'], 1))
        c('wave still drives the joints', not waved)
        cmds.setAttr(f'{base}.waveY', 0)
        cmds.setAttr(f'{COG}.all_waveY', 0)
        ctrl = [n for n in rigs['L_tail'].controls() if n != base
                and cmds.attributeQuery('L_tail_override', n=n, ex=True)][-1]
        c(f'a control ({ctrl}) still proxies the cog',
          cmds.listConnections(f'{ctrl}.L_tail_override', s=1, d=0, p=1)
          == [f'{COG}.L_tail_override'])

        with RelayLog() as log:
            rt_fixture.build_fixture(PARTS, new_scene=False, **FULL)
        c('a rebuild that changes nothing lays nothing down',
          log.calls == [[]], str(log.calls))

        # An attribute of an option about to be turned off, keyed
        for t, v in ((1, 0.0), (10, 4.0)):
            cmds.setKeyframe(base, attribute='waveY', t=t, v=v)
        wave_curve = cmds.listConnections(f'{base}.waveY', s=1, d=0)[0]

        rigs = rt_fixture.build_fixture(PARTS, new_scene=False, **PLAIN)
        diff = order_diff(fresh_plain, orders())
        c('turning them off again lists every attribute as a fresh build, '
          'their attributes gone', not diff, '; '.join(diff[:4]))
        c("a removed attribute's keys go with it", not cmds.objExists(wave_curve))
        same, d = _same_pose(posed, pose_at(rigs['L_tail'], 10))
        c('the keyed twist still poses the tail as before', same, str(d))
    return c.ok()


# SPACE ================================================================

def _space_misplaced(rigs):
    '''The space controls where Space isn't right below the IKFK Switch.'''
    out = []
    for rig in rigs.values():
        for ctrl in rig.space_ctrls:
            attrs = cmds.listAttr(ctrl, ud=True)
            i = attrs.index('space')
            if attrs[i - 2:i] != [rt_constants.IKFK_DIVIDER[0],
                                  rt_constants.IKFK_SWITCH[0]]:
                out.append(f'{ctrl}: {attrs}')
    return out


def _space_to_bottom(ctrl):
    '''Make Space again as the last attribute, where older builds put it.'''
    import rig_tail_layout as rt_layout
    spec = rt_layout._snapshot(ctrl, 'space')
    rt_layout._remove(ctrl, 'space')
    rt_layout._make(ctrl, spec)
    rt_layout._restore(ctrl, spec)


def test_space_place(force=False):
    '''
    Space is right below the IKFK Switch on every control that has it, on
    a new rig and on an older one, where it was last, after a rebuild. The
    rebuild keeps its value, its keys and what it drives.
    '''
    c = Checks('ATTRIBUTE ORDER: SPACE')
    with rt_fixture.isolated_constants():
        for main in (False, True):
            label = f"Main Controller {'on' if main else 'off'}"
            options = dict(effects=('stretchy', 'wave'), main_controller=main)
            with RelayLog() as log:
                rigs = rt_fixture.build_fixture(PARTS, force=True, **options)
            c(f'{label}: every tail has its four space controls',
              all(len(r.space_ctrls) == 4 for r in rigs.values()))
            wrong = _space_misplaced(rigs)
            c(f'{label}: a new rig lists Space below the IKFK Switch',
              not wrong, '; '.join(wrong[:2]))
            c(f'{label}: a new rig needs nothing laid down again',
              log.calls == [[]], str(log.calls))
            fresh = orders()

            base, tip = rigs['L_tail'].basectrl, rigs['L_tail'].ik_ctrls[-1]
            world = cmds.attributeQuery('space', n=tip, listEnum=True)[0].split(':').index('World')
            cmds.setAttr(f'{tip}.space', world)
            for t, v in ((1, 0), (10, 1)):
                cmds.setKeyframe(base, attribute='space', t=t, v=v, ott='step')
            for rig in rigs.values():
                for ctrl in rig.space_ctrls:
                    _space_to_bottom(ctrl)
            c(f'{label}: the older order is in place before the rebuild',
              len(_space_misplaced(rigs)) == 8)
            posed = pose_at(rigs['L_tail'], 10)

            rigs = rt_fixture.build_fixture(PARTS, new_scene=False, **options)
            diff = order_diff(fresh, orders())
            c(f'{label}: a rebuild gives an older rig the order of a new one',
              not diff, '; '.join(diff[:4]))
            c(f'{label}: a chosen space is kept',
              cmds.getAttr(f'{tip}.space') == world)
            c(f'{label}: a keyed space keeps its keys',
              cmds.keyframe(f'{base}.space', q=True, vc=True) == [0.0, 1.0])
            c(f'{label}: Space still drives its switch',
              all(cmds.isConnected(f'{ctrl}.space', f'{ctrl}_space_choice.selector')
                  for r in rigs.values() for ctrl in r.space_ctrls))
            same, d = _same_pose(posed, pose_at(rigs['L_tail'], 10))
            c(f'{label}: the tail keeps its pose', same, str(d))
            with RelayLog() as log:
                rt_fixture.build_fixture(PARTS, new_scene=False, **options)
            c(f'{label}: a second rebuild lays nothing down',
              log.calls == [[]], str(log.calls))
    return c.ok()


# ROSTER ORDER =========================================================

def _switches():
    '''The tails the cog lists, without the switch added for another rig.'''
    return [p for p in rt_cache.scene_order() if p != 'L_limb']


def test_roster_order(force=False):
    '''
    The cog lists the tails in RIGPARTS order through a reorder, an
    exclusion and a remove-and-add; an excluded tail holds the cog as it
    is until it is included again.
    '''
    import rig_tail as rt
    c = Checks('ATTRIBUTE ORDER: ROSTER')
    with rt_fixture.isolated_constants():
        three = ('L_tail', 'R_tail', 'C_tail')
        rt_fixture.build_fixture(three, main_controller=True, force=force)
        c('a fresh build lists the tails in roster order',
          _switches() == list(three), str(_switches()))
        for t, v in ((1, 0), (10, 3)):
            cmds.setKeyframe(COG, attribute='R_tail_ikfk', t=t, v=v, ott='step')
        cmds.setAttr(f'{COG}.L_tail_override', 1)
        # Another rig's switch on the cog (an autorigger's limb): never Rig Tail's
        cmds.addAttr(COG, ln='L_limb_ikfk', at='enum', en='IK:FK', k=True)
        cmds.connectAttr(f'{COG}.L_limb_ikfk', f'{cmds.createNode("transform", n="limb_blend")}.visibility')

        moved = ('C_tail', 'L_tail', 'R_tail')
        rigs = rt_fixture.build_fixture(moved, main_controller=True, new_scene=False)
        c('moving a tail up the roster moves it on the cog',
          _switches() == list(moved), str(_switches()))
        wanted = rt_ctrlall.cog_layout(True, True)
        got = [a for a in cmds.listAttr(COG, ud=True) if a in wanted]
        c('and the cog lists its sections in order', got == wanted,
          f'{got} != {wanted}')
        c('a switch keeps its keys', cmds.getAttr(f'{COG}.R_tail_ikfk', time=10) == 3)
        c('an Inherit choice survives', cmds.getAttr(f'{COG}.L_tail_override') == 1)
        base = rigs['L_tail'].basectrl
        c('the controls proxy the cog again',
          cmds.listConnections(f'{base}.L_tail_override', s=1, d=0, p=1)
          == [f'{COG}.L_tail_override'])

        # Excluded: its controls proxy the cog, and nothing rebuilds them
        rt_constants.RIGPARTS = list(three)
        rt_constants.RIGPARTS_EXCLUDE = ['R_tail']
        # Stretchy off with R excluded: nothing touches R or its attributes
        rt_constants.EFFECTS['stretchy'] = False
        rt.rig_tail_multiple(root=rt_fixture.FIXTURE_ROOT, fk=True, ik=True)
        r_base = rt_naming.fstr('R_tail', rt_constants.BASECTRL)
        l_base = rt_naming.fstr('L_tail', rt_constants.BASECTRL)
        c('an option turned off takes its attributes off the parts it builds',
          not cmds.attributeQuery('stretch', n=l_base, ex=True))
        c("and leaves an excluded part's attributes alone",
          cmds.attributeQuery('stretch', n=r_base, ex=True))
        rt_constants.EFFECTS['stretchy'] = True
        c('with a tail excluded, the cog waits as it is',
          _switches() == list(moved), str(_switches()))
        c('and the excluded tail still proxies its switch',
          cmds.listConnections(f'{r_base}.ikfk_switch', s=1, d=0, p=1)
          == [f'{COG}.R_tail_ikfk'])
        rt_constants.RIGPARTS_EXCLUDE = []
        rt.rig_tail_multiple(root=rt_fixture.FIXTURE_ROOT, fk=True, ik=True)
        c('included again, the cog follows the roster',
          _switches() == list(three), str(_switches()))
        with RelayLog() as log:
            rt.rig_tail_multiple(root=rt_fixture.FIXTURE_ROOT, fk=True, ik=True)
        c('a rebuild that changes nothing lays nothing down',
          log.calls == [[]], str(log.calls))

        # Removed while built: its switch keeps its slot, so adding it back
        # puts it where it was
        rt_fixture.build_fixture(('L_tail', 'C_tail'), main_controller=True,
                                 new_scene=False)
        built = rt_cache.is_built('R_tail')
        rt_constants.RIGPARTS = ['L_tail', 'C_tail']
        rt_cache.add_part('R_tail')
        if built:
            c('a removed tail that stands goes back to its slot',
              rt_constants.RIGPARTS == list(three), str(rt_constants.RIGPARTS))
        else:
            c('a removed tail that is gone takes its switch with it',
              'R_tail' not in _switches(), str(_switches()))
        rt_fixture.build_fixture(tuple(rt_constants.RIGPARTS),
                                 main_controller=True, new_scene=False)
        c("another rig's switch on the cog stays",
          cmds.attributeQuery('L_limb_ikfk', n=COG, ex=True))
        c('rebuilt, the cog follows the roster',
          _switches() == rt_constants.RIGPARTS,
          f'{_switches()} != {rt_constants.RIGPARTS}')
    return c.ok()


# HELPERS ==============================================================

def test_roster_helpers():
    '''place_index, add_part and order_parts, and a config round trip.'''
    c = Checks('ROSTER HELPERS')
    with rt_fixture.isolated_constants():
        cmds.file(new=True, force=True)
        rt_constants.RIGPARTS = ['L_a', 'C_b']
        rt_cache.add_part('R_a', anchor='L_a')
        c('without a cog, a mirror target follows its source',
          rt_constants.RIGPARTS == ['L_a', 'R_a', 'C_b'], str(rt_constants.RIGPARTS))
        rt_cache.add_part('Z_new')
        c('a new name goes to the end',
          rt_constants.RIGPARTS[-1] == 'Z_new', str(rt_constants.RIGPARTS))

        cog = cmds.createNode('transform', n=COG)
        for name in ('A_t', 'B_t', 'C_t', 'D_t'):
            cmds.addAttr(cog, ln=f'{name}_ikfk', at='enum', en='a:b', k=True)
        c('scene_order reads the cog', _switches() == ['A_t', 'B_t', 'C_t', 'D_t'])
        c('a name the cog lists goes to its slot',
          rt_cache.place_index(['A_t', 'D_t'], 'C_t') == 1)
        c('its slot beats an anchor',
          rt_cache.place_index(['A_t', 'D_t'], 'C_t', anchor='D_t') == 1)
        c('with no listed neighbour before it, before the next one',
          rt_cache.place_index(['C_t', 'D_t'], 'A_t') == 0)
        rt_constants.RIGPARTS = ['D_t', 'A_t']
        got = rt_cache.order_parts(['B_t', 'new_t', 'A_t', 'D_t'])
        c('order_parts keeps the roster and slots the rest',
          got == ['D_t', 'A_t', 'B_t', 'new_t'], str(got))

        rt_constants.RIGPARTS = ['C_t', 'A_t', 'B_t']
        rt_constants.RIGPARTS_EXCLUDE = ['A_t']
        path = os.path.join(tempfile.gettempdir(), 'rig_tail_layout_test.json')
        rt_constants.save_config(path)
        rt_constants.RIGPARTS = []
        rt_constants.RIGPARTS_EXCLUDE = []
        rt_constants.load_config(path)
        c('a config keeps the roster order and the exclusion',
          (rt_constants.RIGPARTS, rt_constants.RIGPARTS_EXCLUDE)
          == (['C_t', 'A_t', 'B_t'], ['A_t']),
          f'{rt_constants.RIGPARTS} {rt_constants.RIGPARTS_EXCLUDE}')
        os.remove(path)
    return c.ok()


def run_all(force=False):
    '''Run every test and print a summary.'''
    results = [test_roster_helpers(),
               test_option_toggles(force=force),
               test_space_place(force=True),
               test_roster_order(force=True)]
    ok = all(results)
    print('\nLAYOUT SUITE:', 'PASS' if ok else 'FAIL')
    return ok
