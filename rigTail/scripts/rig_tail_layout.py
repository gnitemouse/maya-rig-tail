'''
# rig_tail_layout.py
author: Daisy Jane @gnitemouse

Keeps the attributes of the controls in the same channel box order, however
the rig got its options.

This header is a guide to the module. It explains the problem, how the order
is restored at the end of a build, and what to watch for.

USING IT

    rig_tail wraps every build in it:

        with rt_layout.recording():
            ...                              # the build
            rt_layout.sweep(skip=[cog])      # then
            rt_layout.relay()

    rt_maya.add_attribute_enum and rt_maya.ensure_attr call declare, so an
    attribute made with them needs nothing more.

WHY IT IS NEEDED

    Maya lists attributes in the order they were made and can't move one. A
    rebuild keeps the attributes that are there. If Stretchy is turned on
    later, or a tail is added, the new attributes would end up at the bottom
    of the channel box.

HOW THE ORDER IS RESTORED

    1. A build asks for every attribute it wants, also those that exist. The
       order in which it asks is the order a new rig would have, and declare
       records it.
    2. sweep deletes the attributes of options that are off, with their keys.
    3. relay compares each control with the record. From the first attribute
       that is out of place, it deletes the rest and makes them again. The
       values, keys and connections are kept.

THINGS TO WATCH FOR

    A proxy attribute breaks for good when its master is deleted. relay
    therefore makes the proxies again together with their master. If a proxy
    is on a control that this build didn't touch, as on an excluded tail,
    the master's control is left in its old order.

    Attributes that the build doesn't know, such as your own, stay above the
    ones that are made again. sweep only deletes names that belong to the
    build (build_dial). A new attribute has to be known there.

Functions:
    recording: the context a build runs in
    declare: record that the build wants an attribute
    declared: what has been recorded so far
    build_dial: whether an attribute name belongs to the build
    sweep: delete the attributes of options that are off
    relay: put the attributes in order
    is_proxy: whether an attribute is a proxy
'''

from contextlib import contextmanager

import maya.cmds as cmds
from logger_config import logger_setup

logger = logger_setup(__name__)

# {node uuid: [attr, ...]} while a build records; None otherwise
_declared = None


@contextmanager
def recording():
    '''
    Record the attributes one build declares. Nested builds share the
    outermost recording.
    '''
    global _declared
    if _declared is not None:
        yield
        return
    _declared = {}
    try:
        yield
    finally:
        _declared = None


def declare(node, attr):
    '''
    Record that the build wants attr on node. The first declaration fixes
    its place; outside a recording this does nothing.
    '''
    if _declared is None:
        return
    uuid = (cmds.ls(node, uuid=True) or [None])[0]
    if uuid is None:
        return
    attrs = _declared.setdefault(uuid, [])
    if attr not in attrs:
        attrs.append(attr)


def declared():
    '''{node name: [attr, ...]} of the recording in progress.'''
    out = {}
    for uuid, attrs in (_declared or {}).items():
        names = cmds.ls(uuid, long=True)
        if names:
            out[names[0]] = list(attrs)
    return out


# SWEEP ================================================================

def build_dial(attr):
    '''
    True for an attribute the build makes on a control when some option is on:
    the STRETCH, TWIST, ANIMATION and JNT SCALE attributes, their proxies and
    dividers, and the IKFK section. The cog's own sections are
    rig_tail_ctrlall's to sweep.
    '''
    import re
    import rig_tail_constants as rt_constants
    dividers = {rt_constants.IKFK_DIVIDER[0], rt_constants.STRETCH_DIVIDER[0],
                rt_constants.TWIST_DIVIDER[0], rt_constants.ANIM_DIVIDER[0],
                rt_constants.SCALE_DIVIDER[0]}
    dials = {rt_constants.IKFK_SWITCH[0], 'stretch', 'squash', 'preserveVolume',
             'twist', 'roll', 'offset', 'waveX', 'waveY', 'waveZ',
             'wave_frequency', 'wave_speed', 'wave_falloff', 'curlX', 'curlY',
             'curlZ', 'curl_falloff', 'noise', 'noise_frequency', 'noise_speed',
             'loop', 'loop_frame'}
    return attr in dividers or attr in dials or bool(re.fullmatch(r'jntScaleYZ\d+', attr))


def sweep(skip=()):
    '''
    Delete the build's attributes that this build didn't declare, from every
    control it touched: those of an option that is off, or the joint-scale
    attributes of joints that are gone. They drive nothing. Their keys go with
    them. Call at the end of a build, before relay.

    Arguments
        skip (iterable): nodes to leave alone (the cog)

    Return
        list: 'node.attr' of every attribute deleted
    '''
    skip = {(cmds.ls(n, long=True) or [n])[0] for n in skip}
    stale = []
    for node, attrs in declared().items():
        if node in skip:
            continue
        kept = set(attrs)
        stale += [f'{node}.{a}' for a in cmds.listAttr(node, ud=True) or []
                  if a not in kept and build_dial(a)]
    # A proxy before its master, so none is left pointing at nothing
    stale.sort(key=lambda plug: not is_proxy(plug))
    for plug in stale:
        if not cmds.objExists(plug):
            continue
        node, attr = plug.split('.', 1)
        curves = [c for c in cmds.listConnections(plug, s=1, d=0) or []
                  if cmds.nodeType(c).startswith('animCurve')]
        _remove(node, attr)
        for curve in curves:
            if cmds.objExists(curve) and not cmds.listConnections(curve, s=0, d=1):
                cmds.delete(curve)
    if stale:
        names = sorted({p.split('.', 1)[1] for p in stale})
        logger.info(f"Removed {len(stale)} attribute(s) of options turned off from "
                    f"{len({p.split('.', 1)[0] for p in stale})} control(s): "
                    f"{', '.join(names[:8])}{' ...' if len(names) > 8 else ''}")
    return [p.rsplit('|', 1)[-1] for p in stale]


# RELAY ================================================================

def relay():
    '''
    Make the attributes again, in the declared order, on every declared
    node whose attributes are listed in another order. Call once, at the
    end of a build.

    Return
        list: names of the nodes whose attributes were made again
    '''
    wanted = {}
    for node, attrs in declared().items():
        present = cmds.listAttr(node, ud=True) or []
        attrs = [a for a in attrs if a in present]
        if attrs:
            wanted[node] = attrs

    starts = {}
    for node, attrs in wanted.items():
        listed = [a for a in cmds.listAttr(node, ud=True) or [] if a in attrs]
        if listed == attrs:
            continue
        first = next(i for i, (a, b) in enumerate(zip(listed, attrs)) if a != b)
        reach, blocked = _closure(wanted, {node: first})
        if blocked:
            logger.info(f"'{_short(node)}' stays as it is until a build "
                        f"touches '{blocked}' too, which proxies it")
            continue
        for other, start in reach.items():
            starts[other] = min(start, starts.get(other, start))
    if not starts:
        return []

    order = _master_first(wanted, starts)
    if order is None:
        logger.warning('Attribute order: proxies form a cycle; leaving the '
                       'channel box as it is')
        return []

    held = {node: [_snapshot(node, a) for a in wanted[node][starts[node]:]]
            for node in order}
    for node in order:
        logger.info(f"'{_short(node)}': laying {len(held[node])} attribute(s) "
                    f"down in order")

    # Holders before masters, so no proxy is left without its master
    for node in reversed(order):
        for spec in held[node]:
            _remove(node, spec['ln'])
    for node in order:
        for spec in held[node]:
            _make(node, spec)
    for node in order:
        for spec in held[node]:
            _restore(node, spec)
    return [_short(n) for n in order]


def _closure(wanted, seed):
    '''
    The nodes whose attributes are made again with seed's, each with the
    index to start at: a master made again takes every proxy of it with
    it, and the attributes after that proxy.

    Return
        tuple: ({node: start index}, None), or (partial, holder plug) when a
            proxy of a master made again is one the build didn't declare
    '''
    starts = dict(seed)
    todo = list(seed)
    while todo:
        node = todo.pop()
        for attr in wanted[node][starts[node]:]:
            for holder in _proxies_of(f'{node}.{attr}'):
                hnode, hattr = holder.split('.', 1)
                hnode = (cmds.ls(hnode, long=True) or [hnode])[0]
                if hattr not in wanted.get(hnode, ()):
                    return starts, holder
                start = wanted[hnode].index(hattr)
                if start < starts.get(hnode, len(wanted[hnode])):
                    starts[hnode] = start
                    todo.append(hnode)
    return starts, None


def _master_first(wanted, starts):
    '''The nodes in starts, ordered so each master's node comes before its
    holders.'''
    after = {node: set() for node in starts}
    for node in starts:
        for attr in wanted[node][starts[node]:]:
            for holder in _proxies_of(f'{node}.{attr}'):
                hnode = (cmds.ls(holder.split('.', 1)[0], long=True) or [None])[0]
                if hnode in after and hnode != node:
                    after[node].add(hnode)
    needs = {node: 0 for node in starts}
    for node, holders in after.items():
        for h in holders:
            needs[h] += 1
    ready = [n for n in starts if not needs[n]]
    order = []
    while ready:
        node = ready.pop(0)
        order.append(node)
        for h in sorted(after[node]):
            needs[h] -= 1
            if not needs[h]:
                ready.append(h)
    return order if len(order) == len(starts) else None


# ONE ATTRIBUTE ========================================================

def is_proxy(plug):
    '''True when a dynamic attribute is a proxy of another.'''
    node, _, attr = plug.partition('.')
    # A static plug prints an error when queried, even when caught
    if attr not in (cmds.listAttr(node, ud=True) or []):
        return False
    try:
        return bool(cmds.addAttr(plug, q=True, usedAsProxy=True))
    except RuntimeError:
        return False


def _proxies_of(plug):
    return [d for d in cmds.listConnections(plug, s=0, d=1, p=1) or []
            if is_proxy(d)]


def _query(node, attr, **flag):
    try:
        return cmds.attributeQuery(attr, n=node, **flag)
    except RuntimeError:
        return None


def _snapshot(node, attr):
    '''What _make and _restore need to give an attribute back as it was.'''
    plug = f'{node}.{attr}'
    proxy = is_proxy(plug)
    sources = cmds.listConnections(plug, s=1, d=0, p=1, scn=True) or []
    spec = dict(
        ln=attr,
        nn=_query(node, attr, niceName=True) or attr,
        at=cmds.addAttr(plug, q=True, attributeType=True),
        keyable=cmds.getAttr(plug, keyable=True),
        cb=cmds.getAttr(plug, channelBox=True),
        lock=cmds.getAttr(plug, lock=True),
        master=sources[0] if proxy and sources else None,
        sources=[] if proxy else sources[:1],
        # A proxy of this one is made again with it, and made a proxy again
        dests=[d for d in cmds.listConnections(plug, s=0, d=1, p=1, scn=True) or []
               if not is_proxy(d)],
        value=None if proxy else cmds.getAttr(plug),
    )
    if spec['at'] == 'enum':
        spec['en'] = (_query(node, attr, listEnum=True) or [''])[0]
    if not proxy:
        spec['dv'] = cmds.addAttr(plug, q=True, defaultValue=True)
        for exists, value, key in (('minExists', 'minimum', 'min'),
                                   ('maxExists', 'maximum', 'max'),
                                   ('softMinExists', 'softMin', 'smn'),
                                   ('softMaxExists', 'softMax', 'smx')):
            if _query(node, attr, **{exists: True}):
                spec[key] = _query(node, attr, **{value: True})[0]
    return spec


def _remove(node, attr):
    plug = f'{node}.{attr}'
    try:
        cmds.setAttr(plug, lock=False)
    except RuntimeError:
        pass
    for src in cmds.listConnections(plug, s=1, d=0, p=1) or []:
        cmds.disconnectAttr(src, plug)
    cmds.deleteAttr(plug)


def _make(node, spec):
    plug = f"{node}.{spec['ln']}"
    kwargs = dict(ln=spec['ln'], nn=spec['nn'], at=spec['at'])
    if spec['master']:
        if not cmds.objExists(spec['master']):
            logger.warning(f"'{plug}' is not made again: its master "
                           f"'{spec['master']}' is gone")
            return
        cmds.addAttr(node, pxy=spec['master'], **kwargs)
        if 'en' in spec:
            cmds.addAttr(plug, e=True, en=spec['en'])
    else:
        for key in ('en', 'dv', 'min', 'max', 'smn', 'smx'):
            if key in spec:
                kwargs[key] = spec[key]
        cmds.addAttr(node, **kwargs)
    cmds.setAttr(plug, keyable=spec['keyable'])
    if not spec['keyable']:
        cmds.setAttr(plug, channelBox=spec['cb'])


def _restore(node, spec):
    plug = f"{node}.{spec['ln']}"
    if not cmds.objExists(plug):
        return
    if spec['value'] is not None and not spec['sources']:
        try:
            cmds.setAttr(plug, spec['value'])
        except RuntimeError as err:
            logger.warning(f"could not give '{plug}' back {spec['value']}: {err}")
    for src in spec['sources']:
        if cmds.objExists(src) and not cmds.isConnected(src, plug):
            cmds.connectAttr(src, plug, f=True)
    for dst in spec['dests']:
        if cmds.objExists(dst) and not cmds.isConnected(plug, dst,
                                                        ignoreUnitConversion=True):
            cmds.connectAttr(plug, dst, f=True)
    if spec['lock']:
        cmds.setAttr(plug, lock=True)


def _short(node):
    return node.rsplit('|', 1)[-1]
