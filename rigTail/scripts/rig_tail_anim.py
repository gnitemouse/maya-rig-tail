'''
# rig_tail_anim.py
author: Daisy Jane @gnitemouse

Builds the animation effects: curl, wave and noise, and the loop clock they
run on.

This header is a guide to the module. It describes the effects, explains how
they move the joints and why some are nodes and some are expressions, and
ends with how to add one and what to watch for. For the dials, see Animation
effects in rig_tail_documentation.md.

USING IT

    rt_constants.EFFECTS says which effects are built. The build makes the
    dials first and the networks later:

        rt_anim.add_anim_attributes_to_basectrl(rigname, basectrl)
        rt_anim.build_anim_effects(rigname, fk, ik)

THE EFFECTS

    curl    A bend that doesn't move by itself. A curl value is the bend of
            the whole chain, whatever the joint count. Each joint gets the
            share u ** curl_falloff, where u runs from 0 at the base to 1 at
            the tip, and the shares add up to 1. One joint can't bend more
            than CURL_MAX_JOINT_DEGREES, which keeps the tip from folding
            out of the coil.
    wave    A sine wave that moves along the chain.
    noise   A slow wave with a small jitter on top.
    loop    A clock that starts again every loop_frame frames. Wave and
            noise use whole numbers of cycles with it, so the end meets the
            start.

HOW AN EFFECT MOVES THE JOINTS

    1. Each effect has a composeMatrix for each joint, made by
       rig_tail_matrix, and writes a rotation into it.
    2. rig_tail_matrix multiplies those in front of the transform that comes
       from FK or IK. Each joint turns about its own pivot, on top of what
       the controls do.
    3. Mirrored tails get a sign on each axis (rig_tail_mirror), so that a
       pair moves the way the mirror behavior says.

NODES OR EXPRESSIONS

    Maya evaluates an expression much more slowly than a few nodes. Curl and
    wave are node graphs for that reason, and only the wrapped clock of wave
    is an expression. Noise would need far too many nodes, so it is one
    expression for the whole tail. What the joints share is worked out once.

    Maya has no node for a sine or for rounding. sin_span_curve and
    step_curve are animation curves that do it.

ADDING TO IT

    A new effect:

    1. Add it to rt_constants.EFFECTS, and a checkbox in rig_tail_build_ui.
    2. Add its dials in add_anim_attributes_to_basectrl, and the same dials
       in rig_tail_ctrlall.routed_attr_specs.
    3. Add it to the effect list in
       rig_tail_matrix.build_matrix_offset_network, which makes its
       composeMatrix nodes.
    4. Write a build function that is called from build_anim_effects. Read
       the dials with rig_tail_ctrlall.resolved_plug and use the signs.
    5. Add its node names to rig_tail_cleanup.fx_effect_patterns, so that
       switching it off deletes them.

THINGS TO WATCH FOR

    The effects stay in the scene when an unchanged tail is rebuilt. Create
    a node only if it isn't there, and write expressions with
    sync_expressions, which leaves the ones that are right alone.

    Delete expressions with remove_expressions. A plain delete takes the
    nodes connected to them as well.

    An animation curve doesn't repeat past its last key when a node drives
    it. The input of the sine curve has to stay inside its keys, so
    wrapped_time_expression keeps time within one cycle.

Functions:
    build_anim_effects: build every effect that is on, for one part
    add_anim_attributes_to_basectrl: the dials of those effects
    build_loop: the loop clock
    build_wave: the wave network
    build_curl: the curl network
    build_noise: the noise expression
    sync_expressions: write only the expressions that need it
    remove_expressions: delete expressions without the nodes around them
    drop_per_joint_expressions: delete expressions of an older layout
    sin_span_curve: a curve that returns the sine of its input
    step_curve: a curve that rounds its input
    wrapped_time_expression: time multiplied by speed, within one cycle
'''

import math

import maya.cmds as cmds
from logger_config import logger_setup
import rig_tail_constants as rt_constants
import rig_tail_naming as rt_naming
import rig_tail_maya as rt_maya
import rig_tail_ctrlall as rt_ctrlall
import rig_tail_mirror as rt_mirror

logger = logger_setup(__name__)

# 2*pi, written into the expressions as this literal.
TWO_PI = 6.28318530718
# Default value of the base control's 'loop_frame' attribute. When the
# Loop effect isn't built there is no loop node to scale time, so wave and
# noise scale raw time by TWO_PI / LOOP_FRAME_DEFAULT. They then run at the
# same speed as on a rig with Loop built and loop off, whose loop node
# outputs time1.outTime * TWO_PI / loop_frame.
LOOP_FRAME_DEFAULT = 60
# Time-source expression for wave/noise when the Loop effect is not built.
UNLOOPED_TIME_SRC = f'(time1.outTime * {TWO_PI / LOOP_FRAME_DEFAULT})'
# Degrees of total bend, base to tip, per unit of a curl attribute. The
# attributes run -10..10, so 108 is three full turns at each end. Curl
# sets the whole chain's bend rather than an angle for each joint (see
# build_curl), so tails with few joints and with many curl by the same
# amount.
CURL_DEGREES_PER_UNIT = 108.0

# The most bend any one joint takes. The falloff profile peaks at the tip,
# and a chain with few joints can't take the total above without giving
# that last joint an angle that folds it out of the coil. Limiting the
# angle rather than the total lets the total go high: a chain with many
# joints spreads the bend thinly enough never to meet the limit, and one
# with few joints holds its last joints at the limit and stops curling
# tighter. So how tight a tail can curl depends on its joint count.
CURL_MAX_JOINT_DEGREES = 90.0


# Maya inserts one of these between an expression and the plug it writes,
# and they have to be deleted with it (see remove_expressions).
CONVERSION_TYPES = ['unitConversion', 'unitToTimeConversion',
                    'timeToUnitConversion']


def _mel_float(value):
    '''
    A Python float as a MEL literal that reads back as the same double.

    repr reads back as the same number, but can write it as '1e-17', and
    MEL wants a decimal point before the exponent.

    Arguments
        value (float): Value to write

    Return
        str: MEL float literal
    '''
    text = repr(float(value))
    if 'e' in text and '.' not in text:
        text = text.replace('e', '.0e')
    return text


def _expression_is_current(expr, code, plugs):
    '''
    Whether an expression holds this code and is what drives every plug it
    should.

    Matching code isn't enough, since an expression can be connected to
    nothing without any error. skipConversionNodes steps over the
    unitConversion that Maya inserts on an angle plug.

    The plugs go to listConnections in one call. It returns one entry per
    connected destination. If every entry is this expression and there are
    as many as plugs, it drives all of them.

    Arguments
        expr (str): Expression node name
        code (str): Code it should hold
        plugs (list): Plugs it should drive

    Return
        bool: True if the expression can be left alone
    '''
    if not cmds.ls(expr, type='expression'):
        return False
    # Maya stores the code without its last newline
    if cmds.expression(expr, q=True, s=True).rstrip() != code.rstrip():
        return False
    drivers = cmds.listConnections(plugs, s=True, d=False, scn=True) or []
    return len(drivers) == len(plugs) and set(drivers) == {expr}


def remove_expressions(exprs):
    '''
    Delete expressions together with the conversion nodes Maya inserted
    alongside them.

    A plain delete also takes the nodes connected to an expression: the loop
    node, the other expressions and their composeMatrix nodes.
    rt_maya.remove_nodes disconnects the whole list first. The conversions
    go in the same batch, since one left on a plug would block a replacement
    expression.

    Arguments
        exprs (list): Expression node names

    Return
        int: nodes deleted
    '''
    live = rt_maya.existing(exprs)
    if not live:
        return 0
    conversions = cmds.ls(cmds.listConnections(live) or [],
                          type=CONVERSION_TYPES) or []
    return rt_maya.remove_nodes(live + conversions)


def sync_expressions(specs):
    '''
    Write only the expressions that are not already what they should be.

    An FX expression's code depends only on the rig: the joint's place in
    the chain, the mirror signs, and the plugs from
    rt_ctrlall.resolved_plug. A rebuild of an unchanged rig therefore keeps
    every expression.

    The others are removed together (remove_expressions). Each target plug is
    cleared before it is written, since a unitConversion left from a deleted
    expression can still be on it.

    Arguments
        specs (list): (expression name, code, driven plugs) triples

    Return
        int: expressions rewritten
    '''
    stale = [spec for spec in specs if not _expression_is_current(*spec)]
    if not stale:
        return 0

    remove_expressions([name for name, _, _ in stale])
    for name, code, plugs in stale:
        for plug in plugs:
            rt_maya.break_connection(plug)
        cmds.expression(n=name, s=code, o='', ae=1, uc='all')

    logger.debug(f'{len(stale)} of {len(specs)} expressions rewritten')
    return len(stale)


def drop_per_joint_expressions(*patterns):
    '''
    Delete FX expressions that an older layout made, one per joint.

    The light teardown keeps the FX network, so nothing else deletes them.
    They would hold the plugs that the build needs. Patterns must not match
    a name in use, such as wave's phaseWrap expression, which would then be
    rebuilt every time.

    Arguments
        patterns (str): Name patterns for the older expressions

    Return
        int: nodes deleted
    '''
    return remove_expressions(cmds.ls(*patterns, type='expression') or [])


ensure_connect = rt_maya.ensure_connect


# Samples per cycle of the sin curve.
SIN_CYCLE_SAMPLES = 64

# Wave's phase is 2*pi*u*frequency plus a wrapped time term. u is at most 1,
# frequency is capped by the basectrl attribute, and wrapped_time_expression
# keeps time within one cycle. The whole phase therefore has a limit,
# however long the timeline runs. The margin below adds one cycle each side.
WAVE_PHASE_MAX_CYCLES = 6
SIN_SPAN_START = -TWO_PI
SIN_SPAN_CYCLES = WAVE_PHASE_MAX_CYCLES + 2


def sin_span_curve(name):
    '''
    An animCurveUU holding several cycles of sin, keyed once and read by
    every joint's phase.

    The keys cover any phase that the attributes and wrapped_time_expression
    can produce, with a cycle of margin on each side. One cycle set to
    repeat would not work: animCurveUU ignores preInfinity and postInfinity
    and holds its end key.

    Tangents are left to Maya. keyTangent measures its angle against an x
    axis in seconds, so an angle worked out from the slope would depend on
    the scene's frame rate.

    Arguments
        name (str): Node name

    Return
        tuple: (the curve node, True when it was made just now)
    '''
    step = TWO_PI / SIN_CYCLE_SAMPLES
    keys = [(SIN_SPAN_START + i * step, math.sin(SIN_SPAN_START + i * step))
            for i in range(SIN_CYCLE_SAMPLES * SIN_SPAN_CYCLES + 1)]
    if _keyed_as(name, keys):
        return name, False

    cmds.createNode('animCurveUU', n=name)
    for at, value in keys:
        cmds.setKeyframe(name, float=at, value=value)
    cmds.keyTangent(name, e=True, itt='auto', ott='auto')
    return name, True


def _keyed_as(name, keys):
    '''
    Whether a curve exists with these (input, value) keys. One that doesn't
    match, as from an older build, is deleted, so the caller can make it
    again under its name.
    '''
    if not cmds.objExists(name):
        return False
    floats = cmds.keyframe(name, q=True, floatChange=True) or []
    values = cmds.keyframe(name, q=True, valueChange=True) or []
    if len(floats) == len(keys) and all(
            abs(f - a) < 1e-6 and abs(v - b) < 1e-6
            for f, v, (a, b) in zip(floats, values, keys)):
        return True
    rt_maya.remove_nodes([name])
    return False


def step_curve(name, breakpoints):
    '''
    An animCurveUU holding a step function, which rounds its input.

    Wave's loop mode rounds frequency and speed to whole numbers, so that
    the end of the cycle meets its start. Base Maya has no floor or round
    node, so the steps are keyed, over the range the basectrl attributes
    allow.

    Arguments
        name (str): Node name
        breakpoints (list): (input at which the step rises, value) pairs

    Return
        str: The curve node
    '''
    if _keyed_as(name, breakpoints):
        return name

    cmds.createNode('animCurveUU', n=name)
    for at, value in breakpoints:
        cmds.setKeyframe(name, float=at, value=value)
    cmds.keyTangent(name, e=True, itt='clamped', ott='step')
    return name


def wrapped_time_expression(rigname, loop_time, speed_plug):
    '''
    t*speed, worked out and wrapped to [0, TWO_PI) inside one expression,
    so the sine curve never gets an input outside its keys.

    The multiply is in the expression and not in a multiplyDivide node,
    which stores its output in single precision. At high frame numbers the
    rounding would be larger than the remainder that the modulo needs. MEL
    works in double precision.

    Arguments
        rigname (str): Name of rig component
        loop_time (str): Optional loop time output plug; None when Loop
            isn't built, and then raw time1.outTime is read and scaled to
            match
        speed_plug (str): The resolved wave_speed source, already halved

    Return
        str: Plug holding the wrapped result, in [0, TWO_PI)
    '''
    time_src = loop_time if loop_time else 'time1.outTime'
    scale = 1.0 if loop_time else TWO_PI / LOOP_FRAME_DEFAULT

    wrap_node = f'{rigname}_wave_phaseWrap'
    if not cmds.objExists(wrap_node):
        cmds.createNode('network', n=wrap_node)
        cmds.addAttr(wrap_node, ln='wrapped', at='float', k=1)
    target = f'{wrap_node}.wrapped'

    code = f'''// t*speed for {rigname}'s wave, wrapped to one cycle
float $t = {time_src};
float $speed = {speed_plug};
float $x = $t * {_mel_float(scale)} * $speed;
{target} = $x - floor($x / {TWO_PI}) * {TWO_PI};
'''
    sync_expressions([(f'{rigname}_wave_phaseWrap_expression', code, [target])])
    return target


# BUILD ANIM EFFECTS ===================================================

def build_anim_effects(rigname, fk, ik):
    '''
    Build every enabled animation effect for one rig part.

    Each effect writes into its own composeMatrix, created beforehand by
    rig_tail_matrix.build_matrix_offset_network. The mirror signs are
    measured once here for every effect (see rt_mirror).

    Arguments
        rigname (str): Name of rig component
        fk (bool): Connect FK anim effects
        ik (bool): Connect IK anim effects
    '''
    logger.debug(f'{rigname}: Build Animation Effects (Matrix-Per-FX)')

    if rigname not in rt_constants.JOINTS_BN:
        logger.warning(f'{rigname}: No BN joints found')
        return

    basectrl = rt_naming.fstr(rigname, rt_constants.BASECTRL)
    joints = rt_constants.JOINTS_BN[rigname]
    signs = rt_mirror.rotation_signs(rigname)

    loop_time = None
    if rt_constants.EFFECTS['loop']:
        loop_time = build_loop(rigname, basectrl)

    if rt_constants.EFFECTS['wave']:
        build_wave(rigname, basectrl, joints, loop_time, signs)
    if rt_constants.EFFECTS['curl']:
        build_curl(rigname, basectrl, joints, signs)
    if rt_constants.EFFECTS['noise']:
        build_noise(rigname, basectrl, joints, loop_time, signs)

def add_anim_attributes_to_basectrl(rigname, basectrl):
    '''Add the dials of the effects that are on. This list must match
    rig_tail_ctrlall.routed_attr_specs.'''
    logger.debug(f'{rigname}: Add animation effect attributes to basectrl')

    if rt_constants.effects_enabled():
        rt_maya.add_attribute_enum(basectrl, rt_constants.ANIM_DIVIDER[0], rt_constants.ANIM_DIVIDER[1], rt_constants.ANIM_DIVIDER[2])

    wave_axes = [('X', 'waveX'), ('Y', 'waveY'), ('Z', 'waveZ')]
    curl_axes = [('X', 'curlX'), ('Y', 'curlY'), ('Z', 'curlZ')]

    if rt_constants.EFFECTS['wave']:
        for axis, attr in wave_axes:
            rt_maya.ensure_attr(basectrl, attr, nn=f'Wave {axis}', at='float', k=1, dv=0, min=-10, max=10)
        rt_maya.ensure_attr(basectrl, 'wave_frequency', nn='Wave Frequency', at='float', k=1, dv=2, min=0.1, max=5)
        rt_maya.ensure_attr(basectrl, 'wave_speed', nn='Wave Speed', at='float', k=1, dv=3, min=0, max=10)
        rt_maya.ensure_attr(basectrl, 'wave_falloff', nn='Wave Falloff', at='float', k=1, dv=1, min=0.1, max=10)

    if rt_constants.EFFECTS['curl']:
        for axis, attr in curl_axes:
            rt_maya.ensure_attr(basectrl, attr, nn=f'Curl {axis}', at='float', k=1, dv=0, min=-10, max=10)
        rt_maya.ensure_attr(basectrl, 'curl_falloff', nn='Curl Falloff', at='float', k=1, dv=3.0, min=0.1, max=10)

    if rt_constants.EFFECTS['noise']:
        rt_maya.ensure_attr(basectrl, 'noise', nn='Noise', at='float', k=1, dv=0, min=-10, max=10)
        rt_maya.ensure_attr(basectrl, 'noise_frequency', nn='Noise Frequency', at='float', k=1, dv=1, min=0.1, max=5)
        rt_maya.ensure_attr(basectrl, 'noise_speed', nn='Noise Speed', at='float', k=1, dv=3, min=0, max=10)

    if rt_constants.EFFECTS['loop']:
        rt_maya.ensure_attr(basectrl, 'loop', nn='Loop', at='bool', k=1, dv=0)
        rt_maya.ensure_attr(basectrl, 'loop_frame', nn='Loop Frame', at='long', k=1,
                            dv=LOOP_FRAME_DEFAULT, min=1)




# LOOP =================================================================

def build_loop(rigname, basectrl):
    '''
    Create the one expression node that outputs loop_time: time1.outTime
    as a phase, 2*pi for every loop_frame frames, wrapped to one loop while
    loop is on.

    Return
        str: Output attr plug for loop time (for example 'node.loop_time')
    '''
    logger.trace(f'{rigname}: Loop System (Modulo Time)')
    modulo_expr = f'{rigname}_loop_time_expression'
    loop_time = f'{rigname}_loop_time'

    if not cmds.objExists(loop_time):
        cmds.createNode('network', n=loop_time)
        cmds.addAttr(loop_time, ln='loop_time', at='time', k=1)

    # resolved_plug: the override condition output with the Main
    # Controller, the base control's attribute otherwise
    loop_src = rt_ctrlall.resolved_plug(rigname, 'loop')
    frame_src = rt_ctrlall.resolved_plug(rigname, 'loop_frame')

    expr_code = f'''// Loop modulo expression - normalized time output
float $loop_enabled = {loop_src};
float $loop_len = {frame_src};
float $t = time1.outTime;
float $two_pi = {TWO_PI};

if ($loop_enabled > 0.5) {{
    float $mod = $t - floor($t / $loop_len) * $loop_len;
    {loop_time}.loop_time = $mod * $two_pi / $loop_len;
}} else {{
    {loop_time}.loop_time = $t * $two_pi / $loop_len;
}}
'''

    sync_expressions([(modulo_expr, expr_code, [f'{loop_time}.loop_time'])])
    return f'{loop_time}.loop_time'


# WAVE =================================================================

def build_wave(rigname, basectrl, joints, loop_time=None, signs=None):
    '''
    Build the wave effect: a sine wave moving along the chain, with a
    falloff dial, as a node graph per joint rather than an expression.

    Wave = sin(2pi*u*frequency + time*speed) * amplitude * (u^falloff) * sign

    Only u varies down the chain, and the three axes differ only in
    amplitude. The clock, the frequencies and the amplitudes are therefore
    one node each for the whole part, and sin and pow are one node per
    joint.

    Base Maya has no node for sin, rounding or modulo. See sin_span_curve,
    step_curve and wrapped_time_expression, which is the one expression in
    this graph.

    Arguments
        rigname (str): Name of rig component
        basectrl (str): Base control with wave attributes
        joints (list): List of BN joints (the matrix network skips joint 00)
        loop_time (str): Optional loop time output plug
        signs (dict): Per-axis mirror signs from
            rt_mirror.rotation_signs; None
            leaves every axis unsigned
    '''
    logger.trace(f'{rigname}: Wave Animation Effect')
    if not joints or len(joints) < 2:
        logger.warning('Not enough joints for wave')
        return

    signs = signs or rt_mirror.NO_MIRROR
    wave_axes = [('X', 'waveX'), ('Y', 'waveY'), ('Z', 'waveZ')]
    span = float(len(joints) - 1)

    # First, so the graph finds free plugs: an older wave expression holds
    # the same composeMatrix inputs the graph is about to take
    drop_per_joint_expressions(f'{rigname}_*_wave?_expression',
                               f'{rigname}_wave_expression')

    # resolved_plug: the override condition output with the Main
    # Controller, the base control's attribute otherwise
    freq_src = rt_ctrlall.resolved_plug(rigname, 'wave_frequency')
    speed_src = rt_ctrlall.resolved_plug(rigname, 'wave_speed')
    falloff_src = rt_ctrlall.resolved_plug(rigname, 'wave_falloff')

    # wave_speed is halved before anything else reads it
    speed_scale = f'{rigname}_wave_speedScale_multiplyDivide'
    if not cmds.objExists(speed_scale):
        cmds.createNode('multiplyDivide', n=speed_scale)
    cmds.setAttr(f'{speed_scale}.operation', 1)
    ensure_connect(speed_src, f'{speed_scale}.input1X')
    cmds.setAttr(f'{speed_scale}.input2X', 0.5)

    # Loop mode rounds both to whole numbers, frequency to at least 1, so
    # the wave closes over the cycle. Keyed at the half-steps where the
    # rounding changes.
    freq_quant = step_curve(f'{rigname}_wave_freqQuant_animCurveUU',
                            [(0.0, 1), (1.5, 2), (2.5, 3), (3.5, 4), (4.5, 5)])
    speed_quant = step_curve(f'{rigname}_wave_speedQuant_animCurveUU',
                             [(0.0, 0), (0.5, 1), (1.5, 2), (2.5, 3),
                              (3.5, 4), (4.5, 5)])
    ensure_connect(freq_src, f'{freq_quant}.input')
    ensure_connect(f'{speed_scale}.outputX', f'{speed_quant}.input')

    # Rounded when loop is on, raw when it is off. 'loop' is a bool, so
    # the blend only ever sees 0 or 1 and picks rather than mixes; the
    # attribute exists only when the Loop effect is built.
    mode = f'{rigname}_wave_mode_blendColors'
    if not cmds.objExists(mode):
        cmds.createNode('blendColors', n=mode)
    ensure_connect(f'{freq_quant}.output', f'{mode}.color1R')
    ensure_connect(f'{speed_quant}.output', f'{mode}.color1G')
    ensure_connect(freq_src, f'{mode}.color2R')
    ensure_connect(f'{speed_scale}.outputX', f'{mode}.color2G')
    if loop_time:
        ensure_connect(rt_ctrlall.resolved_plug(rigname, 'loop'),
                       f'{mode}.blender')
    else:
        cmds.setAttr(f'{mode}.blender', 0)

    # $t * $speed, wrapped to one cycle (see wrapped_time_expression)
    t_speed_wrapped = wrapped_time_expression(rigname, loop_time,
                                              f'{mode}.outputG')

    # All three amplitudes in one node, with the mirror sign on the factor
    # for each unit as in build_curl
    amp = f'{rigname}_wave_amp_multiplyDivide'
    if not cmds.objExists(amp):
        cmds.createNode('multiplyDivide', n=amp)
    cmds.setAttr(f'{amp}.operation', 1)
    for rot_axis, wave_attr in wave_axes:
        ensure_connect(rt_ctrlall.resolved_plug(rigname, wave_attr),
                       f'{amp}.input1{rot_axis}')
        cmds.setAttr(f'{amp}.input2{rot_axis}', 3.0 * signs[rot_axis])

    sin_template, remade = sin_span_curve(f'{rigname}_wave_sinSpan_animCurveUU')
    if remade:
        # The joints' copies of an older template go with it
        rt_maya.remove_nodes(cmds.ls(f'{rigname}_wave_*_sin_animCurveUU') or [])

    driven = 0
    for idx, jnt in enumerate(joints[1:], 1):
        NN = rt_naming.get_index_from_name(jnt)
        compose_node = f'{rigname}_{NN:02d}_wave_composeMatrix'

        if not cmds.objExists(compose_node):
            logger.trace(f'{compose_node} does not exist, skipping wave joint')
            continue

        u = idx / span

        # 2pi*u is constant per joint, so the phase is one multiply and
        # one add against the part's shared clock
        phase_u = f'{rigname}_wave_{NN:02d}_phaseU_multiplyDivide'
        if not cmds.objExists(phase_u):
            cmds.createNode('multiplyDivide', n=phase_u)
        cmds.setAttr(f'{phase_u}.operation', 1)
        cmds.setAttr(f'{phase_u}.input1X', TWO_PI * u)
        ensure_connect(f'{mode}.outputR', f'{phase_u}.input2X')

        phase = f'{rigname}_wave_{NN:02d}_phase_plusMinusAverage'
        if not cmds.objExists(phase):
            cmds.createNode('plusMinusAverage', n=phase)
        cmds.setAttr(f'{phase}.operation', 1)
        ensure_connect(f'{phase_u}.outputX', f'{phase}.input1D[0]')
        ensure_connect(t_speed_wrapped, f'{phase}.input1D[1]')

        # Duplicated from the template rather than keyed again: the keys
        # are identical for every joint. A rebuild keeps them, like the
        # rest of the network
        sin_node = f'{rigname}_wave_{NN:02d}_sin_animCurveUU'
        if not cmds.objExists(sin_node):
            cmds.duplicate(sin_template, n=sin_node)
        ensure_connect(f'{phase}.output1D', f'{sin_node}.input')

        falloff = f'{rigname}_wave_{NN:02d}_falloff_multiplyDivide'
        if not cmds.objExists(falloff):
            cmds.createNode('multiplyDivide', n=falloff)
        cmds.setAttr(f'{falloff}.operation', 3)  # power
        cmds.setAttr(f'{falloff}.input1X', u)
        ensure_connect(falloff_src, f'{falloff}.input2X')

        val_fall = f'{rigname}_wave_{NN:02d}_valFall_multiplyDivide'
        if not cmds.objExists(val_fall):
            cmds.createNode('multiplyDivide', n=val_fall)
        cmds.setAttr(f'{val_fall}.operation', 1)
        ensure_connect(f'{sin_node}.output', f'{val_fall}.input1X')
        ensure_connect(f'{falloff}.outputX', f'{val_fall}.input2X')

        # One node for all three axes: the same sin*falloff times the
        # three amplitudes
        out = f'{rigname}_wave_{NN:02d}_out_multiplyDivide'
        if not cmds.objExists(out):
            cmds.createNode('multiplyDivide', n=out)
        cmds.setAttr(f'{out}.operation', 1)
        for rot_axis, _ in wave_axes:
            ensure_connect(f'{val_fall}.outputX', f'{out}.input1{rot_axis}')
            ensure_connect(f'{amp}.output{rot_axis}', f'{out}.input2{rot_axis}')
            ensure_connect(f'{out}.output{rot_axis}',
                           f'{compose_node}.inputRotate{rot_axis}')
        driven += 1

    logger.debug(f'{rigname}: Wave effect built ({driven} joints, node graph)')


# CURL =================================================================

def build_curl(rigname, basectrl, joints, signs=None):
    '''
    Build the curl effect: a bend that grows down the chain and doesn't
    move by itself, with a falloff dial, as a node graph per joint rather
    than an expression.

    Math, for joint i of n (u = i / (n - 1), 0 at the base, 1 at the tip):

        share_i  = u_i ** curl_falloff / SUM_j(u_j ** curl_falloff)
        rotate_i = clamp(curl * CURL_DEGREES_PER_UNIT * share_i,
                         +/- CURL_MAX_JOINT_DEGREES)

    The shares add up to one, so a curl attribute is the total bend of the
    whole chain. The falloff only decides where that bend is: near the tip
    when it is high, almost even when it is low. Without the sum, a chain
    with more joints would curl more.

    The clamp keeps the tip in the coil (see CURL_MAX_JOINT_DEGREES). It
    takes away some of the total on a chain with few joints. A lower
    curl_falloff gets most of that back.

    The profile (u**falloff and its sum) is built once per chain and shared
    by all three axes. The tip always adds u**falloff = 1, so the divisor
    can't be zero. The clamp is one node per joint, with the three
    axes on its R/G/B channels.

    Arguments
        rigname (str): Name of rig component
        basectrl (str): Base control with curl attributes
        joints (list): List of BN joints (joint 00 is skipped)
        signs (dict): Per-axis mirror signs from
            rt_mirror.rotation_signs; None
            leaves every axis unsigned
    '''
    logger.trace(f'{rigname}: Curl Animation Effect')
    if not joints or len(joints) < 2:
        logger.warning('Not enough joints for curl')
        return

    signs = signs or rt_mirror.NO_MIRROR
    curl_axes = [('X', 'curlX'), ('Y', 'curlY'), ('Z', 'curlZ')]
    # Rotation axis -> its clamp channel (one clamp per joint)
    clamp_channel = {'X': 'R', 'Y': 'G', 'Z': 'B'}
    curl_joints = list(enumerate(joints[1:], 1))
    span = float(len(joints) - 1)

    # Shared falloff profile: u ** curl_falloff per joint, and their sum,
    # as nodes because curl_falloff can be animated.
    total = f'{rigname}_curl_falloffSum_plusMinusAverage'
    if not cmds.objExists(total):
        cmds.createNode('plusMinusAverage', n=total)
    cmds.setAttr(f'{total}.operation', 1)  # sum

    weights = {}
    clamps = {}
    for slot, (i, jnt) in enumerate(curl_joints):
        NN = rt_naming.get_index_from_name(jnt)

        falloff_node = f'{rigname}_curl_{NN:02d}_falloff_multiplyDivide'
        if not cmds.objExists(falloff_node):
            cmds.createNode('multiplyDivide', n=falloff_node)
        cmds.setAttr(f'{falloff_node}.operation', 3)  # power
        cmds.setAttr(f'{falloff_node}.input1X', i / span)
        # resolved_plug: the override condition output with the Main
        # Controller, the base control's attribute otherwise
        ensure_connect(rt_ctrlall.resolved_plug(rigname, 'curl_falloff'),
                       f'{falloff_node}.input2X')
        ensure_connect(f'{falloff_node}.outputX', f'{total}.input1D[{slot}]')

        weight = f'{rigname}_curl_{NN:02d}_weight_multiplyDivide'
        if not cmds.objExists(weight):
            cmds.createNode('multiplyDivide', n=weight)
        cmds.setAttr(f'{weight}.operation', 2)  # divide
        ensure_connect(f'{falloff_node}.outputX', f'{weight}.input1X')
        ensure_connect(f'{total}.output1D', f'{weight}.input2X')
        weights[NN] = weight

        # Curl runs both ways, so the limit is the same on both sides of
        # zero. Set on every build, not only on creation, so a changed
        # CURL_MAX_JOINT_DEGREES applies to a rig that cleanup kept.
        clamp = f'{rigname}_curl_{NN:02d}_clamp'
        if not cmds.objExists(clamp):
            cmds.createNode('clamp', n=clamp)
        for channel in 'RGB':
            cmds.setAttr(f'{clamp}.min{channel}', -CURL_MAX_JOINT_DEGREES)
            cmds.setAttr(f'{clamp}.max{channel}', CURL_MAX_JOINT_DEGREES)
        clamps[NN] = clamp

    for rot_axis, curl_attr in curl_axes:
        remap = f'{rigname}_curl{rot_axis}_remap_multiplyDivide'
        if not cmds.objExists(remap):
            cmds.createNode('multiplyDivide', n=remap)
        cmds.setAttr(f'{remap}.operation', 1)
        # The mirror sign goes on the degrees-per-unit factor, the one place
        # a whole axis passes through, so nothing after it needs to know
        # which side of a pair it is on
        cmds.setAttr(f'{remap}.input2X',
                     CURL_DEGREES_PER_UNIT * signs[rot_axis])
        ensure_connect(rt_ctrlall.resolved_plug(rigname, curl_attr), f'{remap}.input1X')

        for _, jnt in curl_joints:
            NN = rt_naming.get_index_from_name(jnt)
            compose_node = f'{rigname}_{NN:02d}_curl_composeMatrix'
            if not cmds.objExists(compose_node):
                continue

            curl_mult = f'{rigname}_curl{rot_axis}_{NN:02d}_multiplyDivide'
            if not cmds.objExists(curl_mult):
                cmds.createNode('multiplyDivide', n=curl_mult)
            cmds.setAttr(f'{curl_mult}.operation', 1)
            ensure_connect(f'{remap}.outputX', f'{curl_mult}.input1X')
            ensure_connect(f'{weights[NN]}.outputX', f'{curl_mult}.input2X')
            channel = clamp_channel[rot_axis]
            ensure_connect(f'{curl_mult}.outputX',
                           f'{clamps[NN]}.input{channel}')
            ensure_connect(f'{clamps[NN]}.output{channel}',
                           f'{compose_node}.inputRotate{rot_axis}')
            logger.trace(f'Connected curl{rot_axis} to {compose_node}')

    logger.debug(f'{rigname}: Curl effect built '
                 f'({len(curl_joints)} joints, '
                 f'{CURL_DEGREES_PER_UNIT:g} deg total per unit, '
                 f'{CURL_MAX_JOINT_DEGREES:g} deg max per joint)')


# NOISE ================================================================

def build_noise(rigname, basectrl, joints, loop_time=None, signs=None):
    '''
    Build the noise effect: a jitter for kelp and tentacle motion, as one
    expression per part driving every joint and axis.

    A slow wave moves along the chain, with a smaller, faster jitter on
    top, under a falloff for each joint that keeps the root near its axis
    and leaves the tip loose. Given loop_time the
    harmonic counts are integers, so the animation loops exactly.

    The seed comes from the joint index and axis, so an L/R pair already
    jitters by the same numbers; the mirror signs (rt_mirror) make the two
    sides jitter as mirror images.

    Everything that comes from the seed is fixed at build time: the phases,
    the spatial offset, the jitter frequency and the falloff. It is written
    into the code as literals. The harmonic rates depend only on time, so
    they are computed once at the top.

    Arguments
        rigname (str): Name of rig component
        basectrl (str): Base control with noise attributes
        joints (list): List of BN joints (joint 00 is skipped)
        loop_time (str): Optional loop time output plug
        signs (dict): Per-axis mirror signs from
            rt_mirror.rotation_signs; None
            leaves every axis unsigned
    '''
    logger.trace(f'{rigname}: Noise Effect (wavy, loopable)')
    if not joints or len(joints) < 2:
        logger.warning('Not enough joints for noise')
        return

    signs = signs or rt_mirror.NO_MIRROR
    effect_axes = ['X', 'Y', 'Z']
    axis_offsets = {'X': 0.0, 'Y': 100.0, 'Z': 200.0}
    span = float(len(joints) - 1)
    # With no loop node, scale raw time as the loop node does at its
    # default loop_frame with loop off, so noise runs at the same speed as
    # on a rig with Loop built.
    time_source = loop_time if loop_time else UNLOOPED_TIME_SRC
    # The loop attribute only exists when the Loop effect is built; when it
    # isn't, use a literal 0 so the expression still compiles and takes
    # the branch that doesn't loop. resolved_plug: the override condition
    # output with the Main Controller, the base control's attribute
    # otherwise.
    loop_enabled_src = rt_ctrlall.resolved_plug(rigname, 'loop') if loop_time else '0'
    amp_src = rt_ctrlall.resolved_plug(rigname, 'noise')
    freq_src = rt_ctrlall.resolved_plug(rigname, 'noise_frequency')
    speed_src = rt_ctrlall.resolved_plug(rigname, 'noise_speed')

    lines = [f'// Noise for {rigname} - every joint and axis',
             f'float $loop_enabled = {loop_enabled_src};',
             f'float $noise_freq = {freq_src};',
             f'float $noise_speed = {speed_src} * 0.2;',
             f'float $t = {time_source};']
    lines += [f'float $amp{axis} = {amp_src} * {_mel_float(signs[axis])};'
              for axis in effect_axes]
    lines += ['float $f1;',
              'float $f2;',
              'float $f3;',
              'float $speed;',
              'if ($loop_enabled > 0.5) {',
              '    // quantize base to integer counts so sin(loop_time * N) loops exactly',
              '    $f1 = floor($noise_freq + 0.5);',
              '    if ($f1 < 1.0) $f1 = 1.0;          // ensure at least 1',
              '    $f2 = $f1 * 2.0;                   // integer multiple',
              '    $f3 = $f1 * 3.0;                   // integer multiple',
              '    $speed = floor($noise_speed + 0.5);',
              '} else {',
              '    // freer fractional frequencies for organic motion',
              '    $f1 = $noise_freq * 0.5;   // gentle base when free (tweakable)',
              '    $f2 = $noise_freq * 1.7;',
              '    $f3 = $noise_freq * 2.3;',
              '    $speed = $noise_speed;',
              '}',
              '',
              '// the three harmonic clocks, shared by every joint and axis',
              'float $w1 = $t * $f1 * $speed;',
              'float $w2 = $t * $f2 * $speed;',
              'float $w3 = $t * $f3 * $speed;']

    plugs = []
    for idx, jnt in enumerate(joints[1:], 1):
        NN = rt_naming.get_index_from_name(jnt)
        compose_node = f'{rigname}_{NN:02d}_noise_composeMatrix'

        if not cmds.objExists(compose_node):
            logger.trace(f'{compose_node} does not exist, skipping noise joint')
            continue

        u = idx / span
        # a small wave that moves along the chain: the part that depends on u
        spatial = u * 6.28318530718 * 0.75
        # loose decay so base stays nearly straight
        fall = pow(u, 1.1)
        lines += ['', f'// joint {NN:02d}']

        for axis in effect_axes:
            # a fixed seed for each joint and axis, in [0,1), and the phases
            # and jitter frequency it sets
            h = math.sin((idx * 12.9898) + (axis_offsets[axis] * 78.233)) \
                * 43758.5453
            seed = h - math.floor(h)
            p1 = seed * 6.28318530718
            jf = max(math.floor(seed * 6.0 + 0.5), 1.0)

            # weighted sum of harmonics (zero-mean), then the jitter
            noise = (f'0.6 * sin($w1 + {_mel_float(p1 + spatial)})'
                     f' + 0.35 * sin($w2 + {_mel_float(p1 + 1.234 + spatial * 0.7)})'
                     f' + 0.2 * sin($w3 + {_mel_float(p1 + 2.468 + spatial * 0.4)})'
                     f' + 0.12 * sin($t * {_mel_float(jf)}'
                     f' + {_mel_float(seed * 3.14159265)})')
            lines.append(f'{compose_node}.inputRotate{axis} = ({noise})'
                         f' * $amp{axis} * {_mel_float(fall)};')
            plugs.append(f'{compose_node}.inputRotate{axis}')

    drop_per_joint_expressions(f'{rigname}_*_noise_?_expression')
    if not plugs:
        logger.warning(f'{rigname}: No noise composeMatrix nodes to drive')
        return

    sync_expressions([(f'{rigname}_noise_expression',
                       '\n'.join(lines) + '\n', plugs)])
    logger.debug(f'{rigname}: Noise effect built ({len(plugs)} plugs)')
