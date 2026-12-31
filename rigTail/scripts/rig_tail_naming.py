"""
# rig_tail_naming.py
author: Daisy Jane @gnitemouse

Makes node names from the naming templates, and reads them back.

This header is a guide to the module. It explains the templates, what counts
as a match when a name is read, and what to watch for.

USING IT

        import rig_tail_naming as rt_naming
        rt_naming.fstr('L_tail', rt_constants.JOINT, 'BN', 3)
                                                 # 'BN_L_tail_03_jnt'
        rt_naming.get_rigname('BN_L_tail_03_jnt', rt_constants.JOINT)
                                                 # 'L_tail'

HOW IT WORKS

    The templates are in rig_tail_constants, for example
    '{TYPE}_{rigname}_{NN}_{JNT}'. fstr fills one in.
    compile_template_to_regex turns the same template into a pattern, which
    get_rigname uses to read a name. A changed template therefore changes
    both.

    When a name is read:

        the type (BN, FK, IK) always has to be there
        the number can be missing, as in 'BN_L_leg_jnt'
        the label (jnt) can be missing only with lenient=True

THINGS TO WATCH FOR

    Always make a name with fstr. A name that is written out in the code
    breaks when somebody changes the templates.

    These functions work on names, not on the scene, except rename_shapes.
    They take a full path as well and look only at its last part.

    For geometry, compare whole names (name_matches_rigname and
    name_contains_rigname_terms). 'R_tail_geo' has 'tail' in it but doesn't
    belong to the rig part 'tail'.

Functions:
    Templates:
        fstr: make a name from a template
        get_rigname: the rig part in a node's name, or None
        part_owner: a function that finds the rig part of a node
        compile_template_to_regex: a pattern that matches a template
        parse_placeholder: the parts of one placeholder
    Numbers:
        get_index_from_name: the number in a name
        replace_index_in_name: change the number in a name
    Rig parts:
        find_mirror_pairs: pair rig parts by L_ and R_
        mirror_partner: the rig part that this one is mirrored from
        name_matches_rigname: whether a name is the rig part name alone
        name_contains_rigname_terms: whether it is that plus a term like geo
    Text:
        strip_group_suffix: remove the group label from a name
        titlecase: text with capital letters
        rename_shapes: name shape nodes after their transform
"""

import maya.cmds as cmds
from logger_config import logger_setup
import rig_tail_constants as rt_constants
import re

logger = logger_setup(__name__)

# Compiled f-string per naming template. Every node name goes through fstr,
# and eval() on a string would compile the template on every call. Only the
# code object is cached; the evaluation still sees the caller's values.
_TEMPLATE_CODE = {}

# The index token in a node's own name: digits, or the 'ee' end-joint
# marker. Shared by get_index_from_name and replace_index_in_name so the
# token that is read is exactly the token that gets written.
_INDEX_PATTERN = (
    r'(?:(?<=\s)(?:\d+|ee)|'
    r'(?<=_)(?:\d+|ee)|'
    r'(?<=-)(?:\d+|ee)|'
    r'^(?:\d+|ee))'
)
_INDEX_PATTERN_ANY = r'(?:\d+|ee)'

# Rig part prefix that marks a mirrored side, for example 'L_fintail'.
SIDE_RE = re.compile(r'^([LlRr])_(.+)$')


def _template_code(template):
    """
    Compiled f-string expression for a naming template.

    Arguments
        template (str): Naming template with placeholders

    Return
        code: Compiled 'eval' code object for the template
    """
    code = _TEMPLATE_CODE.get(template)
    if code is None:
        code = compile(f"f'''{template}'''", '<rig_tail naming template>',
                       'eval')
        _TEMPLATE_CODE[template] = code
    return code


def fstr(rigname, template, TYPE='', NN='', nn='', TAG=''):
    """
    Fill in a naming template.

    Arguments
        rigname (str): Name of rig component
        template (str): Naming template with placeholders
        TYPE (str): Type prefix (FK, IK, BN, FX)
        NN (int/str): Primary index number
        nn (int/str): Secondary index number
        TAG (str): Additional tag suffix

    Return
        str: The name the template gives
    """
    DFORMAT = rt_constants.DFORMAT
    GRP = rt_constants.GRP
    CTRL = rt_constants.CTRL
    JNT = rt_constants.JNT
    SDK = rt_constants.SDK
    CRV = rt_constants.CRV
    CSR = rt_constants.CSR
    HDL = rt_constants.HDL
    EFF = rt_constants.EFF
    VIS = rt_constants.VIS
    COND = rt_constants.COND
    CST = rt_constants.CST

    if '{ROOT}' in template:
        template = template.replace('{ROOT}', rt_constants.ROOT)
    if NN != '' and NN != 'ee':
        NN = f"{DFORMAT.format(int(NN))}"
    if nn != '' and nn != 'ee':
        nn = f"{DFORMAT.format(int(nn))}"
    # eval on the cached code object, not on the template text: it runs in
    # this frame either way, so the locals above are still what the
    # placeholders resolve against
    name_eval = eval(_template_code(template))
    # Clean double / leading / trailing underscores
    parts = name_eval.split('_')
    name = '_'.join([p for p in parts if p])
    return name


def get_rigname(node, template, lenient=False):
    """
    The rigname a node's name resolves to under a naming template, or
    None when it doesn't follow the convention.

    A DAG path is reduced to its leaf first, since the template describes a
    node's own name. Joint chains are passed around as full paths.

    Example:
        jnt = 'FK_L_tail3_00_jnt'
        template = '{TYPE}{rigname}_{NN:02d}{JNT}'
        get_rigname(jnt, template) = 'L_tail3'

    Arguments
        node (str): Node name or DAG path to extract rigname from
        template (str): Naming template with {rigname} placeholder
        lenient (bool): Also accept a name that is the convention with its
            type labels left off, for example 'BN_C_fintail_1' for
            '{TYPE}_{rigname}_{NN}_{JNT}'. Off by default: callers that
            decide whether a node is a rig part's node want the strict
            result. See compile_template_to_regex.

    Note:
        The index token is optional in both modes, so an unnumbered joint
        such as 'BN_L_leg_jnt' reads as rig part 'L_leg'. See
        compile_template_to_regex.

    Return
        str or None: Extracted rigname, or None if not found
    """
    if '{rigname}' not in template:
        logger.warning('Invalid naming template. Ensure template includes {rigname}.')
        return None
    if not node:
        return None

    regex = compile_template_to_regex(template, lenient)
    m = regex.match(node.split('|')[-1])
    return m.group('rigname') if m else None


def part_owner(rignames):
    """
    A lookup from a node name to the rig part it belongs to, for names no
    single template covers.

    A part is matched as a whole token ('tail' in 'FK_tail_02_condition',
    never in 'detail'), and the longest part that fits wins: with both
    'tail' and 'C_tail' given, 'FK_C_tail_00_sdk' is C_tail's. Pass every
    part the scene may hold, or a shorter name claims a longer one's nodes.

    Arguments
        rignames (iterable): Rig part names

    Return
        callable: owner(node) -> rig part name, or None
    """
    tokens = [(p, re.compile(rf'(?<![A-Za-z0-9]){re.escape(p)}(?![A-Za-z0-9])'))
              for p in sorted(rignames, key=len, reverse=True)]

    def owner(node):
        leaf = node.split('|')[-1]
        return next((p for p, token in tokens if token.search(leaf)), None)

    return owner


def compile_template_to_regex(template, lenient=False):
    """
    Compile a naming template to a regex that captures the rigname.

    Known placeholders (TYPE, NN/nn, type labels such as JNT/GRP/CTRL)
    resolve to their exact values; only {rigname} is captured.

    The index token is optional, along with the separator in front of it,
    because a chain of one joint often has no number ('BN_L_leg_jnt').
    {rigname} is non-greedy, so 'BN_L_tail3_00_jnt' still reads as 'L_tail3'
    index 00, never 'L_tail3_00'.

    Arguments
        template (str): Naming template with placeholders
        lenient (bool): Make the type label placeholders (JNT, GRP, CTRL:
            anything that is a plain rt_constants string) optional, along
            with the separator in front of them.

            This is for chains named only in part: 'BN_C_fintail_1' is rig
            part 'C_fintail' joint 1, though it has no '_jnt'. The TYPE is
            still required, so 'tentacle_bone_01', named by hand, still
            doesn't match.

    Return
        re.Pattern: Compiled regex pattern
    """
    # Break into tokens: {placeholder} or literal text
    tokens = re.findall(r'\{[^}]+\}|[^{}]+', template)
    # (kind, pattern) rather than bare patterns, so the lenient pass can
    # tell a type label from an index from a plain separator afterwards.
    parts = []

    for tok in tokens:
        if tok.startswith('{') and tok.endswith('}'):
            raw = tok[1:-1]
            leading, name, trailing = parse_placeholder(raw)

            # Insert leading literal
            if leading:
                parts.append(('literal', re.escape(leading)))

            # Capture rigname; resolve every other placeholder to its
            # exact value so the neighboring tokens anchor the capture:
            # NN/nn are indices (digits or 'ee'), TYPE is one of the
            # joint type labels, and labels like JNT/GRP/CTRL resolve
            # to their rt_constants values. This keeps rignames of several
            # tokens unambiguous without greedy captures:
            # 'BN_C_tail_00_jnt' -> 'C_tail', never 'C' or 'C_tail_00'.
            if name == 'rigname':
                parts.append(('rigname', r'(?P<rigname>.+?)'))
            elif name in ('NN', 'nn'):
                parts.append(('index', r'(?:\d+|ee)'))
            elif name == 'TYPE':
                types = [rt_constants.TYPE_BN, rt_constants.TYPE_IK,
                         rt_constants.TYPE_FK, rt_constants.TYPE_FX]
                parts.append(('type', '(?:' + '|'.join(
                    re.escape(t) for t in types) + ')'))
            else:
                const = getattr(rt_constants, name, None)
                if isinstance(const, str) and const:
                    parts.append(('label', re.escape(const)))
                else:
                    # Unknown placeholder (such as TAG): wildcard
                    parts.append(('wildcard', r'.+?'))

            # Insert trailing literal
            if trailing:
                parts.append(('literal', re.escape(trailing)))

        else:
            # Literal text outside placeholders
            parts.append(('literal', re.escape(tok)))

    # Index first, then labels: relaxing an index takes in the separator
    # before it, and relaxing a label takes in the separator before that
    # one, so each still finds a plain literal where it expects one.
    parts = _relax_indices(parts)
    if lenient:
        parts = _relax_labels(parts)

    pattern = ''.join(pattern for _, pattern in parts)
    return re.compile(pattern + r'\Z')


def _relax_indices(parts):
    """
    Make every index token optional, together with the separator in front
    of it, so an unnumbered name still parses.

    The separator has to come inside the optional group for the same reason
    it does in _relax_labels: with '{TYPE}_{rigname}_{NN}_{JNT}', making
    only the '{NN}' optional leaves 'BN_L_leg_jnt' one '_' short.

    Arguments
        parts (list): (kind, pattern) pairs from compile_template_to_regex

    Return
        list: the same pairs with 'index' entries relaxed
    """
    return _relax(parts, 'index')


def _relax_labels(parts):
    """
    Make every type label in a compiled template optional, together with the
    separator before it.

    The separator has to come inside the optional group: with the template
    '{TYPE}_{rigname}_{NN}_{JNT}', making only the '{JNT}' optional leaves a
    '_' at the end that 'BN_C_fintail_1' doesn't have.

    Arguments
        parts (list): (kind, pattern) pairs from compile_template_to_regex

    Return
        list: the same pairs with 'label' entries relaxed
    """
    return _relax(parts, 'label')


def _relax(parts, want):
    """
    Make every part of one kind optional, together with the separator
    before it.

    Arguments
        parts (list): (kind, pattern) pairs from compile_template_to_regex
        want (str): the kind to relax ('label' or 'index')

    Return
        list: the same pairs with entries of that kind relaxed
    """
    out = []
    for kind, pattern in parts:
        if kind != want:
            out.append((kind, pattern))
            continue
        # Take in a separator literal just before it ('_', '-', '.', ' ').
        # Anything else is real text the name still has to have.
        sep = ''
        if out and out[-1][0] == 'literal':
            plain = re.sub(r'\\(.)', r'\1', out[-1][1])
            if re.fullmatch(r'[_\-. ]+', plain):
                sep = out.pop()[1]
        out.append((kind, f'(?:{sep}{pattern})?'))
    return out


def parse_placeholder(raw):
    """
    Split a placeholder into its leading text, name and trailing text.

    Arguments
        raw (str): Content inside { ... }

    Return
        tuple: (leading_literal, name, trailing_literal)
    """
    # Strip formatting, as in NN_:02d -> NN_
    raw_no_fmt = raw.split(':')[0]

    # Leading literal = non-alphanumeric prefix
    m = re.match(r'(\W+)([\w\W]+)', raw_no_fmt)
    if m:
        leading, rest = m.groups()
    else:
        leading = ''
        rest = raw_no_fmt

    # Trailing literal = non-alphanumeric suffix
    m = re.match(r'([A-Za-z0-9]+)(\W+)$', rest)
    if m:
        name, trailing = m.groups()
    else:
        name = rest
        trailing = ''

    return leading, name, trailing


def get_index_from_name(node, first=False, underscore=True):
    """
    The numerical index (int) in a node name.

    A DAG path is reduced to its leaf first, so a joint without an index
    doesn't get one from a parent's name.

    Arguments
        node (str): Node name or DAG path
        first (bool): If True, return first valid index; else return last
        underscore (bool): If True, the index must follow whitespace, an
            underscore or a dash, or start the name

    Return
        int or str or None: Index number, 'ee' for an end joint, or None if
            not found

    Examples:
        'R_tail_01_jnt' -> 1 (underscore=True)
        '01_tail_jnt' -> 1 (start of string)
        'Rtail01_jnt' -> None (underscore=True, preceded by 'l')
    """
    if not node:
        return None
    node = node.split('|')[-1]

    pattern = _INDEX_PATTERN if underscore else _INDEX_PATTERN_ANY

    if first:
        m = re.search(pattern, node)
        if not m:
            return None
        token = m.group()
        return token if token == 'ee' else int(token)

    matches = re.findall(pattern, node)
    if not matches:
        return None
    token = matches[-1]
    return token if token == 'ee' else int(token)


def replace_index_in_name(node, index, underscore=True):
    """
    Change a name's own numeric index token to index, keeping the rest of
    the name exactly as it is.

    The inverse of get_index_from_name, with the same pattern. It numbers
    the joints of a chain whose names don't follow the template, and keeps
    the artist's naming.

    The last numeric token is the one changed, matching
    get_index_from_name's default. An existing 'ee' token is not an index
    and is never touched, so an end joint keeps its marker.

    Arguments
        node (str): Node name or DAG path
        index (int or 'ee'): New index, formatted with rt_constants.DFORMAT.
            Pass 'ee' to write the end-joint marker in the index's place,
            which is how an end joint is named for a chain that doesn't
            follow the template: 'squiggle_04_bone' -> 'squiggle_ee_bone'.
        underscore (bool): If True, the index must follow whitespace, an
            underscore or a dash, or start the name

    Return
        str: The leaf name with its index changed, unchanged when it has no
            numeric index token

    Examples:
        replace_index_in_name('R_tail_01_jnt', 7)    -> 'R_tail_07_jnt'
        replace_index_in_name('spine_ctrl', 7)       -> 'spine_ctrl'
        replace_index_in_name('R_tail_ee_jnt', 7)    -> 'R_tail_ee_jnt'
        replace_index_in_name('R_tail_01_jnt', 'ee') -> 'R_tail_ee_jnt'
    """
    if not node:
        return node
    leaf = node.split('|')[-1]
    pattern = _INDEX_PATTERN if underscore else _INDEX_PATTERN_ANY

    last = None
    for m in re.finditer(pattern, leaf):
        if m.group() != 'ee':
            last = m
    if last is None:
        return leaf
    token = 'ee' if index == 'ee' else rt_constants.DFORMAT.format(int(index))
    return leaf[:last.start()] + token + leaf[last.end():]


def strip_group_suffix(name):
    """
    Strip a trailing group label (rt_constants.GRP) and its separator from a
    name, as in 'tail_root_grp' -> 'tail_root'. Names that don't end with
    the group label are returned unchanged, with whitespace stripped.

    Arguments
        name (str): Name to strip

    Return
        str: Name without the trailing group label
    """
    name = name.strip()
    grp = rt_constants.GRP
    if grp and name != grp and name.endswith(grp):
        stripped = name[:-len(grp)].rstrip('_- ')
        if stripped:
            return stripped
    return name


def titlecase(text, underscore=True):
    """
    Text in title case, with spaces between the words.

    Arguments
        text (str): Text to convert
        underscore (bool): If True, split on underscores; else split on whitespace

    Return
        str: Title-cased text with spaces
    """
    if underscore:
        words = text.split('_')
    else:
        words = text.split()
    return ' '.join(word.title() for word in words)


def find_mirror_pairs(rigparts):
    """
    Pair rig parts into (source, target) by their side prefix.

    A pair exists when both an 'L_<base>' and an 'R_<base>' rig part are
    present (the prefix match ignores case; the base must be identical).
    The source side is rt_constants.MIRROR_SOURCE_SIDE; the other side is
    the target that gets overwritten. Center and unpaired parts are ignored.
    A lone source side becomes a pair once Mirror Joints has built its
    target (rig_tail_setup._implied_mirror_pairs).

    Here and not in rig_tail_setup because the build needs it too
    (rig_tail_mirror), and an install can leave out rig_tail_setup.py.

    Arguments
        rigparts (list): RIGPARTS names.

    Return
        tuple: (pairs, paired_names).
            pairs (list): [(source_rigname, target_rigname), ...].
            paired_names (set): every rigname that belongs to a pair.
    """
    source_side = str(rt_constants.MIRROR_SOURCE_SIDE).upper()
    groups = {}
    for rp in rigparts:
        m = SIDE_RE.match(rp)
        if not m:
            continue
        groups.setdefault(m.group(2), {})[m.group(1).upper()] = rp

    pairs = []
    paired = set()
    for base, sides in groups.items():
        if 'L' in sides and 'R' in sides:
            target_side = 'L' if source_side == 'R' else 'R'
            pairs.append((sides[source_side], sides[target_side]))
            paired.add(sides['L'])
            paired.add(sides['R'])
    return pairs, paired


def mirror_partner(rigname, rigparts=None):
    """
    The rig part that rigname is mirrored from, or None when it isn't.

    Only the target side of a pair gets a partner, so a caller acting on
    the result moves exactly one side of the pair and leaves the source
    the artist made alone. A center part, an unpaired part and the source
    side all return None.

    Arguments
        rigname (str): Name of rig component
        rigparts (list): Roster to pair over; None reads rt_constants.RIGPARTS

    Return
        str or None: the source-side partner, or None
    """
    parts = rt_constants.RIGPARTS if rigparts is None else rigparts
    for source, target in find_mirror_pairs(parts)[0]:
        if target == rigname:
            return source
    return None


def name_matches_rigname(rigname, name):
    """
    Whether name is exactly the rigname, optionally followed by numeric
    index tokens: rigname 'tail' matches 'tail', 'tail_01',
    but not 'R_tail', 'tail_geo', or 'detail'.

    Arguments
        rigname (str): Rigname to match
        name (str): Name to check (a DAG path is reduced to its leaf)

    Return
        bool: True if name matches
    """
    sep = r'[_\-\s]+'
    idx = rf'(?:{sep}\d+)*'
    leaf = name.split('|')[-1]
    return re.match(rf'(?i)^{re.escape(rigname)}{idx}$', leaf) is not None


def name_contains_rigname_terms(rigname, name, terms=r'mesh|geo|geometry'):
    """
    Whether name is exactly rigname plus a terms token, in either order,
    with optional numeric index tokens in between or after (separated by
    underscore, dash or space).

    Matching is anchored to the whole name, so rig parts whose names are
    inside one another's can't be mixed up: rigname 'tail' matches
    'tail_geo', 'tail_01_geo', or 'geo_tail', but not 'R_tail_geo'
    (that mesh belongs to rig part 'R_tail').

    Arguments
        rigname (str): Rigname to match
        name (str): Name to check (a DAG path is reduced to its leaf)
        terms (str): Regex pattern of terms to match

    Return
        bool: True if name matches pattern
    """
    # Valid separators: underscore, dash, space
    sep = r'[_\-\s]+'
    # Optional numeric index tokens, as in tail_01_geo, tail_geo_01
    idx = rf'(?:{sep}\d+)*'
    leaf = name.split('|')[-1]
    rig = re.escape(rigname)
    pattern = (
        rf'(?i)^{rig}{idx}{sep}(?:{terms}){idx}$'
        rf'|^(?:{terms}){idx}{sep}{rig}{idx}$'
    )
    return re.match(pattern, leaf) is not None


def rename_shapes(node, typ='ctrl', prefix='', suffix='Shape'):
    """
    Rename shape nodes to match their transform.

    Arguments
        node (str): Transform node name
        typ (str): Type suffix in name (for example 'ctrl', 'crv')
        prefix (str): Optional prefix for shape name
        suffix (str): Suffix for shape name (default 'Shape')
    """
    shapes = cmds.listRelatives(node, s=True, f=True) or []
    name = node.lstrip('|').rsplit(f"_{typ}", 1)[0]
    i = 0
    for shape in shapes:
        if 'Orig' in shape:
            cmds.rename(shape, f"{prefix}{name}_{typ}{suffix}Orig")
        else:
            if i > 0:
                cmds.rename(shapes[i], f"{prefix}{name}_{i:02}_{typ}{suffix}")
            else:
                cmds.rename(shapes[0], f"{prefix}{name}_{typ}{suffix}")
            i += 1
