'''
# rig_tail_bench.py
author: Daisy Jane @gnitemouse

Times the slow tools on a fixed rig and writes the numbers to a file, so
that a change can be compared with the code before it.

USING IT

    With mayapy, from the root of the checkout to measure:

        mayapy rigTail/test/rig_tail_bench.py --out tmp/bench/before.json
        mayapy rigTail/test/rig_tail_bench.py --scene C:/.../rig.ma --out ...

    Then, with any Python, the two side by side:

        python rigTail/test/rig_tail_bench.py --compare before.json after.json

    Without --scene it builds the fixture: four tails of 30 joints with
    every effect, Indiv FK and the Main Controller. A scene is rebuilt with
    the settings its manifests and nodes show, on a scratch copy.

WHAT IT MEASURES

    Each case is run --runs times and the fastest is kept, since other
    programs can only slow a run down. One more run counts the Maya
    commands, which is slower and not timed.

        build_full      a rebuild with Force Rebuild on: the full teardown
        rebuild_light   a rebuild with nothing changed: the light teardown
        rebuild_one     a rebuild of one tail, the others excluded
        switch_all      match and switch every tail to IK and back to FK
        playback        milliseconds per frame over 48 keyed frames, no redraw,
                        in parallel evaluation, as the Maya window runs it
        playback_dg     the same in DG evaluation, where mayapy starts
        remove_rig      Remove Rig on every tail, once, last

    The build cases also keep the phase and step times of rt_maya's build
    timer from their fastest run.

THINGS TO WATCH FOR

    Wall times change with the machine and what else runs on it, so
    compare two files from the same machine and Maya version. Command
    counts don't change from run to run: --compare exits 1 when a case
    makes more commands than before by more than --max-growth percent, so
    it can guard a change that should only make the code faster.

    Run one benchmark at a time, and not beside the suite: they share the
    machine, and the harness's scratch folder.

Functions:
    run: measure every case and write the results
    compare: print two result files side by side
    main: the command line, as in USING IT
'''

import argparse
import contextlib
import json
import os
import subprocess
import sys
import time

FIXTURE_PARTS = ('L_tail', 'R_tail', 'C_tail', 'C_fin')
FIXTURE_JOINTS = 30
CASES = ('build_full', 'rebuild_light', 'rebuild_one', 'switch_all',
         'playback', 'playback_dg', 'remove_rig')


# MEASURING ============================================================

@contextlib.contextmanager
def _counting(stats):
    '''Count and time every maya.cmds call in the block, quietly (see
    rig_tail_build_test.profile_cmds, which prints a report).'''
    import maya.cmds as cmds
    originals = {}

    def wrap(name, func):
        def counted(*args, **kwargs):
            started = time.perf_counter()
            try:
                return func(*args, **kwargs)
            finally:
                entry = stats.setdefault(name, [0, 0.0])
                entry[0] += 1
                entry[1] += time.perf_counter() - started
        return counted

    for name in dir(cmds):
        func = getattr(cmds, name)
        if not name.startswith('_') and callable(func):
            originals[name] = func
            setattr(cmds, name, wrap(name, func))
    try:
        yield stats
    finally:
        for name, func in originals.items():
            setattr(cmds, name, func)


def _capture_timer():
    '''Keep the phases and steps of each finished build timer in a list.'''
    import rig_tail_maya as rt_maya
    reports = []
    report = rt_maya._PhaseTimer.report

    def keep(self, *args, **kwargs):
        reports.append({'phases': dict(self.phases),
                        'steps': {k: v[0] for k, v in self.steps.items()}})
        return report(self, *args, **kwargs)
    rt_maya._PhaseTimer.report = keep
    return reports


def _measure(fn, runs, reports, setup=None):
    '''
    The fastest of several runs of fn, and the commands of one more.

    Return
        dict: best and every wall time, the command total and the
            slowest commands, and the build timer of the fastest run
    '''
    import maya.cmds as cmds
    walls, timers = [], []
    for _ in range(runs):
        if setup:
            setup()
        cmds.flushUndo()
        reports.clear()
        started = time.perf_counter()
        value = fn()
        walls.append(time.perf_counter() - started)
        timers.append(reports[-1] if reports else None)
    if setup:
        setup()
    stats = {}
    with _counting(stats):
        fn()
    best = min(range(runs), key=walls.__getitem__)
    top = sorted(stats.items(), key=lambda kv: -kv[1][1])[:15]
    result = {'best': walls[best], 'walls': walls,
              'cmds': sum(c for c, _ in stats.values()),
              'top_cmds': {n: [c, round(s, 4)] for n, (c, s) in top}}
    if timers[best]:
        result['timer'] = timers[best]
    if isinstance(value, float):
        result['value'] = value
    return result


# SCENES ===============================================================

def _fixture():
    '''Build the fixture rig; its settings stay in rt_constants.'''
    import rig_tail_constants as rt_constants
    import rig_tail_test_fixture as rt_fixture
    rt_fixture.build_fixture(FIXTURE_PARTS, joints=FIXTURE_JOINTS,
                             indiv_fk=True, main_controller=True,
                             effects=tuple(rt_constants.EFFECTS), force=True)
    return rt_fixture.FIXTURE_ROOT


def _scene(path):
    '''
    Open a scene on a scratch name and set the build's settings to the
    ones it was built with: the counts and options from the first
    manifest, the effects and the Main Controller from the nodes.
    '''
    import maya.cmds as cmds
    import rig_tail_build_test as rt_build_test
    import rig_tail_cleanup as rt_cleanup
    import rig_tail_constants as rt_constants
    import rig_tail_meta as rt_meta
    import rig_tail_test_harness as mh
    mh.open_scene(path)
    rigs = rt_meta.find_rigs()
    if not rigs:
        raise RuntimeError(f'No built tails in {path}')
    first = rigs[0]
    rt_constants.RIGPARTS = [r.rigname for r in rigs]
    rt_constants.RIGPARTS_EXCLUDE = []
    rt_constants.BUILD_FK, rt_constants.BUILD_IK = first.build_fk, first.build_ik
    rt_constants.INDIV_FK = first.indiv_fk
    rt_constants.NUM_CTRL_FK, rt_constants.NUM_CTRL_IK = first.num_ctrl_fk, first.num_ctrl_ik
    rt_constants.MAIN_CONTROLLER = first.inherit_plug() is not None
    fx, squash = rt_build_test._effects(first)
    for key in rt_constants.EFFECTS:
        rt_constants.EFFECTS[key] = key in fx
    rt_constants.EFFECTS['stretchy'] = squash
    rt_constants.EFFECTS['loop'] = cmds.objExists(
        f'{first.rigname}_loop_time_expression')
    root = rt_cleanup.find_existing_root_grp()
    rt_constants.ROOT = root
    return root


# CASES ================================================================

def run(scene=None, runs=3, out=None):
    '''
    Measure every case on the fixture or on a scene, and write the results.

    Arguments
        scene (str): Scene file; None builds the fixture
        runs (int): Timed runs per case; the fastest is kept
        out (str): JSON file to write; None only prints

    Return
        dict: the results, as written
    '''
    import maya.cmds as cmds
    import rig_tail as rt
    import rig_tail_build_test as rt_build_test
    import rig_tail_cleanup as rt_cleanup
    import rig_tail_constants as rt_constants
    import rig_tail_matchpose as rt_matchpose
    import rig_tail_meta as rt_meta
    import rig_tail_test_fixture as rt_fixture

    reports = _capture_timer()
    root = _scene(scene) if scene else _fixture()
    parts = list(rt_constants.RIGPARTS)
    fk, ik = rt_constants.BUILD_FK, rt_constants.BUILD_IK

    def build(force=False, only=None):
        rt_constants.FORCE_REBUILD = force
        rt_constants.RIGPARTS_EXCLUDE = [p for p in parts if only and p != only]

        def go():
            rt.rig_tail_multiple(root=root, fk=fk, ik=ik)
        return go

    results = {}
    print(f'>>> build_full', flush=True)
    results['build_full'] = _measure(build(force=True), runs, reports)
    # The light cases measure a rebuild over the rig the last one left
    build()()
    print(f'>>> rebuild_light', flush=True)
    results['rebuild_light'] = _measure(build(), runs, reports)
    print(f'>>> rebuild_one', flush=True)
    results['rebuild_one'] = _measure(build(only=parts[0]), runs, reports)
    rt_constants.RIGPARTS_EXCLUDE = []

    rigs = [r for r in rt_meta.find_rigs() if r.modes]

    for i, rig in enumerate(rigs):
        rt_fixture.animate(rig, 'FK', seed=i + 1, frames=(1, 48))
    tips = [f'{r.bn_joints[-1]}.worldMatrix[0]' for r in rigs]

    def play():
        # Without a viewport nothing asks for the joints, so each frame
        # reads every tail's last BN joint, which pulls its whole chain
        cmds.currentTime(1, edit=True)
        for tip in tips:
            cmds.getAttr(tip)
        started = time.perf_counter()
        for frame in range(1, 49):
            cmds.currentTime(frame, edit=True)
            for tip in tips:
                cmds.getAttr(tip)
        return (time.perf_counter() - started) / 48 * 1000
    # mayapy starts in DG mode, and the Maya window in parallel, which is
    # the number an animator sees
    mode = cmds.evaluationManager(query=True, mode=True)[0]
    with rt_build_test.cached_playback_off():
        for case, em in (('playback', 'parallel'), ('playback_dg', 'off')):
            print(f'>>> {case}', flush=True)
            cmds.evaluationManager(mode=em)
            results[case] = _measure(play, runs, reports)
    cmds.evaluationManager(mode=mode)
    fingerprint = {'nodes': _node_counts(), 'pose': _pose(rigs)}

    # After the fingerprint, which a change to the fit would otherwise
    # change through what the switches leave on the controls. On frame 1
    # of the keyed motion
    def switch():
        for rig in rigs:
            rt_matchpose.match_and_switch(rig, 'ik', key=False)
        for rig in rigs:
            rt_matchpose.match_and_switch(rig, 'fk', key=False)

    def to_fk():
        cmds.currentTime(1, edit=True)
        for rig in rigs:
            rig.set_mode('fk')
        rt_fixture.evaluate()
    print(f'>>> switch_all', flush=True)
    results['switch_all'] = _measure(switch, runs, reports, setup=to_fk)

    print(f'>>> remove_rig', flush=True)
    results['remove_rig'] = _remove()

    data = {'meta': _meta(scene, parts), 'cases': results,
            'fingerprint': fingerprint}
    _print(data)
    if out:
        os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
        with open(out, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=1)
        print(f'Wrote {out}')
    return data


def _node_counts():
    '''How many nodes of each type the scene has.'''
    import maya.cmds as cmds
    counts = {}
    for node in cmds.ls() or []:
        kind = cmds.nodeType(node)
        counts[kind] = counts.get(kind, 0) + 1
    return counts


def _pose(rigs, frames=(1, 12, 24, 36, 48)):
    '''Every BN joint's world matrix at some frames of the keyed motion.'''
    import maya.cmds as cmds
    out = {}
    for frame in frames:
        cmds.currentTime(frame, edit=True)
        for rig in rigs:
            for jnt in rig.bn_joints:
                out[f'{frame}:{jnt}'] = [round(v, 6) for v in
                                         cmds.getAttr(f'{jnt}.worldMatrix[0]')]
    return out


def _remove():
    '''Remove Rig, timed once, then undone and counted.'''
    import maya.cmds as cmds
    import rig_tail_cleanup as rt_cleanup
    cmds.flushUndo()
    cmds.undoInfo(openChunk=True)
    started = time.perf_counter()
    rt_cleanup.remove_rig()
    wall = time.perf_counter() - started
    cmds.undoInfo(closeChunk=True)
    cmds.undo()
    stats = {}
    with _counting(stats):
        rt_cleanup.remove_rig()
    top = sorted(stats.items(), key=lambda kv: -kv[1][1])[:15]
    return {'best': wall, 'walls': [wall],
            'cmds': sum(c for c, _ in stats.values()),
            'top_cmds': {n: [c, round(s, 4)] for n, (c, s) in top}}


def _meta(scene, parts):
    import maya.cmds as cmds
    here = os.path.dirname(os.path.abspath(__file__))
    try:
        commit = subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], cwd=here,
                                capture_output=True, text=True).stdout.strip()
        branch = subprocess.run(['git', 'rev-parse', '--abbrev-ref', 'HEAD'], cwd=here,
                                capture_output=True, text=True).stdout.strip()
    except OSError:
        commit = branch = ''
    mode = (cmds.evaluationManager(query=True, mode=True) or ['?'])[0]
    return {'maya': cmds.about(version=True), 'commit': commit, 'branch': branch,
            'evaluation': mode,
            'scene': os.path.basename(scene) if scene else 'fixture',
            'parts': parts, 'date': time.strftime('%Y-%m-%d %H:%M')}


# REPORTING ============================================================

def _print(data):
    meta = data['meta']
    print(f"\n== BENCH  {meta['scene']}  Maya {meta['maya']}  {meta['branch']} {meta['commit']}")
    for name, case in data['cases'].items():
        value = f"  {case['value']:.2f} ms/frame" if 'value' in case else ''
        print(f"  {name:<15}{case['best']:>8.2f}s{case['cmds']:>10} cmds{value}")


def compare(before, after, max_growth=2.0):
    '''
    Print two result files side by side: the fastest wall time and the
    command count of each case, then the build phases.

    Arguments
        before (str): The older result file
        after (str): The newer one
        max_growth (float): Percent more commands a case may make

    Return
        bool: True when no case makes more commands than that allows
    '''
    with open(before, encoding='utf-8') as f:
        a = json.load(f)
    with open(after, encoding='utf-8') as f:
        b = json.load(f)
    ma, mb = a['meta'], b['meta']
    print(f"before: {ma['branch']} {ma['commit']}  Maya {ma['maya']}  {ma['scene']}  {ma['date']}")
    print(f"after:  {mb['branch']} {mb['commit']}  Maya {mb['maya']}  {mb['scene']}  {mb['date']}")
    if (ma['maya'], ma['scene']) != (mb['maya'], mb['scene']):
        print('!! different Maya version or scene: the times are not comparable')

    def pct(x, y):
        return (y - x) / x * 100 if x else 0.0

    ok = True
    print(f"\n  {'case':<15}{'before':>9}{'after':>9}{'change':>9}"
          f"{'cmds before':>13}{'after':>9}{'change':>9}")
    for name in CASES:
        ca, cb = a['cases'].get(name), b['cases'].get(name)
        if not ca or not cb:
            print(f'  {name:<15} missing from one file')
            ok = False
            continue
        ta, tb = ca.get('value', ca['best']), cb.get('value', cb['best'])
        unit = 'ms' if 'value' in ca else 's'
        grow = pct(ca['cmds'], cb['cmds'])
        flag = ''
        if grow > max_growth:
            flag, ok = '  << more commands', False
        print(f"  {name:<15}{ta:>8.2f}{unit[0]}{tb:>8.2f}{unit[0]}{pct(ta, tb):>8.1f}%"
              f"{ca['cmds']:>13}{cb['cmds']:>9}{grow:>8.1f}%{flag}")
    for name in ('build_full', 'rebuild_light', 'rebuild_one'):
        pa = (a['cases'].get(name) or {}).get('timer', {}).get('phases', {})
        pb = (b['cases'].get(name) or {}).get('timer', {}).get('phases', {})
        if pa or pb:
            print(f'\n  {name} phases')
            for phase in dict.fromkeys(list(pa) + list(pb)):
                x, y = pa.get(phase, 0.0), pb.get(phase, 0.0)
                print(f'    {phase:<20}{x:>8.2f}s{y:>8.2f}s{pct(x, y):>8.1f}%')
    same = _same_rig(a.get('fingerprint'), b.get('fingerprint'))
    print('\nRESULT:', 'OK' if ok and same else 'FAIL'
          + ('' if ok else f' (a case grew more than {max_growth}% in commands)')
          + ('' if same else ' (the rig changed)'))
    return ok and same


def _same_rig(fa, fb, tolerance=1e-4):
    '''
    Whether two runs left the same rig: the same nodes of each type, and
    the same joints in the same place over the keyed motion. Prints what
    differs. True when either run has no fingerprint to compare.
    '''
    if not fa or not fb:
        print('\n  no fingerprint in one file: the rig is not compared')
        return True
    same = True
    na, nb = fa['nodes'], fb['nodes']
    moved = {k: (na.get(k, 0), nb.get(k, 0)) for k in set(na) | set(nb)
             if na.get(k, 0) != nb.get(k, 0)}
    if moved:
        same = False
        print('\n  node counts that changed:')
        for kind, (x, y) in sorted(moved.items()):
            print(f'    {kind:<28}{x:>7} -> {y}')
    pa, pb = fa['pose'], fb['pose']
    if set(pa) != set(pb):
        print('\n  the two runs posed different joints')
        return False
    worst = max((max(abs(x - y) for x, y in zip(pa[k], pb[k])), k) for k in pa)
    print(f'\n  pose over the keyed motion: worst difference {worst[0]:.2e} at {worst[1]}')
    return same and worst[0] <= tolerance


def main(argv=None):
    parser = argparse.ArgumentParser(description='Time Rig Tail on a fixed rig.')
    parser.add_argument('--scene', help='scene file; the fixture without it')
    parser.add_argument('--runs', type=int, default=3)
    parser.add_argument('--out', help='JSON file to write')
    parser.add_argument('--compare', nargs=2, metavar=('BEFORE', 'AFTER'))
    parser.add_argument('--max-growth', type=float, default=2.0)
    args = parser.parse_args(argv)
    if args.compare:
        return 0 if compare(*args.compare, max_growth=args.max_growth) else 1

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import rig_tail_test_harness as mh
    mh.start(qt=False)
    import rig_tail_test_fixture as rt_fixture
    with rt_fixture.isolated_constants():
        run(args.scene, runs=args.runs, out=args.out)
    return 0


if __name__ == '__main__':
    code = main()
    sys.stdout.flush()
    sys.exit(code)
