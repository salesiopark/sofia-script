"""Basic functions (표준함수.md) and standard modules (표준함수모듈.md 3~8)."""

import math
import random
import re
import time

from . import lpattern
from .checker import Decl
from .errors import SofiaError, OVERFLOW
from .values import (SList, SDict, Closure, Builtin, BoundMethod, SClass, SObj,
                     type_name, truthy, to_str, equal, fmt_num, is_func)

# ---------------------------------------------------------------- helpers

INT_LIMIT = 2.0 ** 53      # integers are exact up to here (명세 3.1)



def arity(interp, info, args, lo, hi):
    n = len(args)
    if lo <= n and (hi is None or n <= hi):
        return
    if hi is None:
        exp = f'{lo} or more'
    elif lo == hi:
        exp = f'{lo}'
    elif hi == lo + 1:
        exp = f'{lo} or {hi}'
    else:
        exp = f'{lo} to {hi}'
    interp.raise_here(f'wrong number of arguments to {info.display} (expected {exp}, got {n})')


def need(interp, info, args, i, types, what=None):
    v = args[i] if i < len(args) else None
    t = type_name(v)
    if isinstance(types, str):
        types = (types,)
    if t not in types:
        interp.raise_here(f'argument {i + 1} of {info.display} must be a {what or " or ".join(types)} (got {t})')
    return v


def need_int(interp, info, args, i, nonneg=True):
    v = need(interp, info, args, i, 'num')
    if not math.isfinite(v) or v != math.floor(v):
        interp.raise_here(f'argument {i + 1} of {info.display} must be an integer (got {fmt_num(v)})')
    if abs(v) > INT_LIMIT:
        interp.raise_here(f'argument {i + 1} of {info.display} must be an integer between -2^53 and 2^53 '
                          f'(got {fmt_num(v)})')
    if nonneg and v < 0:
        interp.raise_here(f'argument {i + 1} of {info.display} must be 0 or more (got {fmt_num(v)})')
    return int(v)


def opt(args, i):
    return args[i] if i < len(args) else None


def call1(interp, f, args):
    r = interp.call_value(f, args)
    return r[0] if r else None


def ASCII_upper(s):
    return ''.join(chr(ord(c) - 32) if 'a' <= c <= 'z' else c for c in s)


def ASCII_lower(s):
    return ''.join(chr(ord(c) + 32) if 'A' <= c <= 'Z' else c for c in s)


SPACES = ' \t\n\r\f\v'

# ---------------------------------------------------------------- basics


def b_print(interp, args, info):
    interp.out.write(' '.join(to_str(interp, a) for a in args) + '\n')
    return []


def b_type(interp, args, info):
    arity(interp, info, args, 1, 1)
    return [type_name(args[0])]


def b_len(interp, args, info):
    arity(interp, info, args, 1, 1)
    v = args[0]
    if isinstance(v, str):
        return [float(len(v))]
    if isinstance(v, SList):
        return [float(len(v.items))]
    if isinstance(v, SDict):
        return [float(len(v.d))]
    interp.raise_here(f'argument 1 of len must be a str, list or dict (got {type_name(v)})')


def b_toStr(interp, args, info):
    arity(interp, info, args, 1, 1)
    return [to_str(interp, args[0])]


DEC_RE = re.compile(r'[+-]?(?:\d+\.?\d*(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?)\Z', re.ASCII)   # 0-9 only (literals)
HEX_RE = re.compile(r'[+-]?0[xX][0-9a-fA-F]+\Z')
DIGITS = '0123456789abcdefghijklmnopqrstuvwxyz'


def int_value(digits, base):
    """The digits as an exact integer, then one rounding to a float (to even on a tie); inf when it is
    past the largest double. The integer stops growing once it is surely inf, so a string of any length
    costs its length (and int()'s limit on digits is never met). C: sf_base.c int_value."""
    total = 0
    for d in digits:
        total = total * base + d
        if total.bit_length() > 1100:
            return math.inf
    try:
        return float(total)
    except OverflowError:
        return math.inf


def digit_of(ch):
    """0-9, a-z, A-Z only: str.lower() would also turn the kelvin sign (U+212A) into 'k'."""
    return DIGITS.find(ch.lower()) if ch.isascii() else -1


def parse_num(s, base=None):
    s = s.strip(SPACES)
    if base is None:
        if DEC_RE.match(s):
            return float(s)
        if HEX_RE.match(s):
            neg = s[0] == '-'
            v = int_value([digit_of(ch) for ch in s[(3 if s[0] in '+-' else 2):]], 16)
            return -v if neg and v != 0 else v      # an integer first, then a float: -0x0 is +0
        return None
    neg = s.startswith('-')
    body = s[1:] if neg else s
    if not body:
        return None
    digits = []
    for ch in body:
        d = digit_of(ch)
        if d < 0 or d >= base:
            return None
        digits.append(d)
    v = int_value(digits, base)
    return -v if neg and v != 0 else v


def b_toNum(interp, args, info):
    arity(interp, info, args, 1, 2)
    s = need(interp, info, args, 0, 'str')
    base = None
    if len(args) > 1 and args[1] is not None:
        base = need_int(interp, info, args, 1, nonneg=False)    # -2 is "not 2 to 36" too (표준함수 3)
        if not 2 <= base <= 36:
            interp.raise_here(f'argument 2 of toNum must be from 2 to 36 (got {base})')
    return [parse_num(s, base)]


def b_isSame(interp, args, info):
    arity(interp, info, args, 2, 2)
    a, b = args
    if isinstance(a, (float, str, bool)) or a is None:
        return [equal(a, b)]
    if isinstance(a, BoundMethod) and isinstance(b, BoundMethod):
        return [a.obj is b.obj and a.method is b.method]
    return [a is b]


def b_isObj(interp, args, info):
    arity(interp, info, args, 2, 2)
    cls = need(interp, info, args, 1, 'class')
    o = args[0]
    if not isinstance(o, SObj):
        return [False]
    c = o.cls
    while c is not None:
        if c is cls:
            return [True]
        c = c.parent
    return [False]


def b_unpack(interp, args, info):
    arity(interp, info, args, 1, 1)
    l = need(interp, info, args, 0, 'list')
    return list(l.items)


def b_error(interp, args, info):
    arity(interp, info, args, 1, 2)
    msg = need(interp, info, args, 0, 'str')
    level = 1
    if len(args) > 1 and args[1] is not None:
        level = need(interp, info, args, 1, 'num')
        if level != level or level < 0:                  # nan is not 0 or more
            interp.raise_here(f'argument 2 of error must be 0 or more (got {fmt_num(level)})')
        level = int(level) if level != math.inf else len(interp.frames) + 1   # inf: past every frame
    prefix = ''
    if level >= 1 and level <= len(interp.frames):
        f = interp.frames[-level]
        if f.line:
            prefix = f'{f.file}:{f.line}: '
    raise SofiaError(prefix + msg)


def b_assert(interp, args, info):
    arity(interp, info, args, 1, 2)
    if truthy(args[0]):
        return [args[0]]                   # 표준함수 6: assert(v [, msg]) -> v
    msg = args[1] if len(args) > 1 and args[1] is not None else 'assertion failed!'
    if not isinstance(msg, str):
        interp.raise_here(f'argument 2 of assert must be a str (got {type_name(msg)})')
    interp.raise_here(msg)


def b_pcall(interp, args, info):
    arity(interp, info, args, 1, None)
    f = args[0]
    nframes, depth = len(interp.frames), interp.depth
    try:
        r = interp.call_value(f, list(args[1:]))
        return [True] + list(r)
    except SofiaError as e:
        del interp.frames[nframes:]
        interp.depth = depth
        return [False, e.msg]
    except RecursionError:                          # outside any Sofia function (call_closure turns the
        msg = interp.where() + OVERFLOW             # others into a SofiaError at the innermost line)
        del interp.frames[nframes:]
        interp.depth = depth
        return [False, msg]


def b_traceback(interp, args, info):
    arity(interp, info, args, 0, 1)
    lines = []
    if args and args[0] is not None:
        lines.append(need(interp, info, args, 0, 'str'))
    lines.append('stack traceback:')
    for f in reversed([f for f in interp.frames if not f.hidden]):
        if f.name is None:
            where = 'main chunk'
        elif f.name.startswith('<'):
            where = f'function {f.name}'           # anonymous function: function <main.sf:3>
        else:
            where = f"function '{f.name}'"
        lines.append(f'\t{f.file}:{f.line}: in {where}')
    return ['\n'.join(lines)]


# ---------------------------------------------------------------- str


def check_list_mut(interp, l, info):
    if l.locked:
        interp.raise_here(f'cannot modify a const list; make a copy with {info.recv_src}:copy()')


def check_list_len(interp, l, info):
    check_list_mut(interp, l, info)
    if l.iterating:
        interp.raise_here(f'cannot change list length while looping over it; loop over {info.recv_src}:copy(), '
                          f'or remove backwards with a numeric for')


def clamp_range(interp, info, args, n, i_idx=0):
    i = need_int(interp, info, args, i_idx)
    j = n
    if len(args) > i_idx + 1 and args[i_idx + 1] is not None:
        j = need_int(interp, info, args, i_idx + 1)
    i, j = min(i, n), min(j, n)
    return i, j


def s_slice(interp, s, args, info):
    arity(interp, info, args, 1, 2)
    i, j = clamp_range(interp, info, args, len(s))
    return [s[i:j] if i < j else '']


def s_upper(interp, s, args, info):
    arity(interp, info, args, 0, 0)
    return [ASCII_upper(s)]


def s_lower(interp, s, args, info):
    arity(interp, info, args, 0, 0)
    return [ASCII_lower(s)]


def s_trim(interp, s, args, info):
    arity(interp, info, args, 0, 0)
    return [s.strip(SPACES)]


def s_rep(interp, s, args, info):
    arity(interp, info, args, 1, 1)
    n = need_int(interp, info, args, 0, nonneg=False)
    return [s * max(n, 0)]


def s_split(interp, s, args, info):
    arity(interp, info, args, 1, 1)
    sep = need(interp, info, args, 0, 'str')
    if sep == '':
        interp.raise_here(f"argument 1 of {info.display} must be a non-empty str (got ''); "
                          f"for each character use for ch in {info.recv_src}")
    return [SList(s.split(sep))]


def s_contains(interp, s, args, info):
    arity(interp, info, args, 1, 1)
    return [need(interp, info, args, 0, 'str') in s]


def s_startsWith(interp, s, args, info):
    arity(interp, info, args, 1, 1)
    return [s.startswith(need(interp, info, args, 0, 'str'))]


def s_endsWith(interp, s, args, info):
    arity(interp, info, args, 1, 1)
    return [s.endswith(need(interp, info, args, 0, 'str'))]


def s_indexOf(interp, s, args, info):
    arity(interp, info, args, 1, 2)
    part = need(interp, info, args, 0, 'str')
    init = 0
    if len(args) > 1 and args[1] is not None:
        init = min(need_int(interp, info, args, 1), len(s))
    if part == '':
        return [float(init)]
    k = s.find(part, init)
    return [float(k) if k >= 0 else None]


def pattern_call(interp, fn):
    try:
        return fn()
    except lpattern.PatternError as e:
        interp.raise_here(str(e))


def s_match(interp, s, args, info):
    arity(interp, info, args, 1, 2)
    pat = need(interp, info, args, 0, 'str')
    init = 0
    if len(args) > 1 and args[1] is not None:
        init = min(need_int(interp, info, args, 1), len(s))
    r = pattern_call(interp, lambda: lpattern.find(s, pat, init))
    if r is None:
        return [None]
    return list(r[2])


def s_matchAll(interp, s, args, info):
    arity(interp, info, args, 1, 1)
    pat = need(interp, info, args, 0, 'str')
    r = pattern_call(interp, lambda: lpattern.gmatch(s, pat))
    return [SList([s[a:b] for (a, b, _) in r])]


def s_replace(interp, s, args, info):
    arity(interp, info, args, 2, 2)
    old = need(interp, info, args, 0, 'str')
    new = need(interp, info, args, 1, 'str')
    if old == '':
        interp.raise_here(f"argument 1 of {info.display} must be a non-empty str (got '')")
    return [s.replace(old, new)]


def s_gsub(interp, s, args, info):
    arity(interp, info, args, 2, 3)
    pat = need(interp, info, args, 0, 'str')
    repl = args[1]
    max_n = None
    if len(args) > 2 and args[2] is not None:
        max_n = need_int(interp, info, args, 2)
    if isinstance(repl, str):
        def fn(whole, caps):
            out = []
            i = 0
            while i < len(repl):
                c = repl[i]
                if c == '%':
                    if i + 1 >= len(repl):          # a % that ends the text escapes nothing
                        interp.raise_here("invalid use of '%' in replacement string")
                    d = repl[i + 1]
                    if d == '0':
                        out.append(whole)
                    elif '1' <= d <= '9':
                        k = int(d) - 1
                        if k >= len(caps):
                            interp.raise_here(f"invalid capture index %{d} in replacement string")
                        cv = caps[k]
                        out.append(cv if isinstance(cv, str) else fmt_num(cv))
                    elif d == '%':
                        out.append('%')
                    else:
                        interp.raise_here("invalid use of '%' in replacement string")
                    i += 2
                    continue
                out.append(c)
                i += 1
            return ''.join(out)
    elif is_func(repl):
        def fn(whole, caps):
            r = call1(interp, repl, list(caps))
            if not isinstance(r, str):
                interp.raise_here(f'gsub function must return a str (got {type_name(r)})')
            return r
    else:
        interp.raise_here(f'argument 2 of {info.display} must be a str or func (got {type_name(repl)})')
    return [pattern_call(interp, lambda: lpattern.gsub(s, pat, fn, max_n))]


FMT_RE = re.compile(r'%([-0]*)([1-9]\d*|)(?:\.(\d+))?([a-zA-Z])', re.ASCII)
FMT_ANY_RE = re.compile(r'%[-+#0-9.]*')
FMT_MAX = 99                    # the widest width and precision (Lua's limit; 표준함수모듈 3.2)
FMT_INSTEAD = {'e': '%f', 'E': '%f', 'g': '%f', 'G': '%f', 'c': 'str.fromCode(n)',
               'q': 'interpolation "\'{s}\'"', 'i': '%d'}


def format_specs(interp, fmt):
    """Split fmt into text pieces and specs; every '%' must start %% or a spec in the table (표준함수모듈 3.2)."""
    parts = []
    text = []
    pos = 0
    n = len(fmt)
    while pos < n:
        ch = fmt[pos]
        if ch != '%':
            text.append(ch)
            pos += 1
            continue
        if pos + 1 < n and fmt[pos + 1] == '%':
            text.append('%')
            pos += 2
            continue
        m = FMT_RE.match(fmt, pos)
        if m and m.group(4) in 'dfxXs':
            flags, width, prec, conv = m.groups()
            # Leading zeroes belong to flags, never to width. Normalize precision once
            # before passing it to int() or Python's numeric formatter.
            if prec is not None:
                prec = prec.lstrip('0') or '0'
            if any(len(g) > 2 or int(g) > FMT_MAX for g in (width, prec) if g):
                interp.raise_here(f"'{m.group(0)}' is not supported in format; width and precision go up to {FMT_MAX}")
            if conv == 's' and '0' in flags:
                interp.raise_here(f"'{m.group(0)}' is not supported in format; the 0 flag is for %d, %f and %x")
            parts.append(''.join(text))
            text = []
            parts.append((flags, width, prec, conv))
            pos = m.end()
            continue
        if m:
            conv = m.group(4)
            interp.raise_here(f"'%{conv}' is not supported in format; "
                              f"use {FMT_INSTEAD.get(conv, '%d, %f, %x or %s')}")
        q = FMT_ANY_RE.match(fmt, pos).end()
        if q < n and fmt[q].isascii() and fmt[q].isalpha():
            interp.raise_here(f"'{fmt[pos:q + 1]}' is not supported in format; use %d, %f, %x or %s "
                              f"with only the - and 0 flags")
        interp.raise_here(f"'{fmt[pos:q]}' is not supported in format; write %% for a literal %")
    parts.append(''.join(text))
    return parts


def s_format(interp, fmt, args, info):
    parts = format_specs(interp, fmt)
    nspec = len(parts) // 2
    if len(args) != nspec:
        interp.raise_here(f'wrong number of arguments to {info.display} (expected {nspec}, got {len(args)})')
    out = []
    argi = 0
    for part in parts:
        if isinstance(part, str):
            out.append(part)
            continue
        flags, width, prec, conv = part
        v = args[argi]
        argi += 1
        spec = '%' + flags + width + ('.' + prec if prec is not None else '')
        if conv == 's':
            sv = to_str(interp, v)
            w = int(width) if width else 0
            if prec is not None:
                sv = sv[:int(prec)]
            out.append(sv.ljust(w) if '-' in flags else sv.rjust(w))
            continue
        if not isinstance(v, float):
            hint = '; convert with toNum()' if isinstance(v, str) else ''
            interp.raise_here(f"argument {argi} of {info.display} must be a num for '%{conv}' "
                              f"(got {type_name(v)}){hint}")
        if conv in 'dxX':
            if not math.isfinite(v) or v != math.floor(v):
                interp.raise_here(f"argument {argi} of {info.display} must be an integer for '%{conv}' "
                                  f"(got {fmt_num(v)}); convert with math.floor() or math.round()")
            out.append((spec + conv) % int(v))
        else:
            out.append((spec + 'f') % v)
    return [''.join(out)]


def s_code(interp, s, args, info):
    arity(interp, info, args, 0, 0)
    if s == '':
        interp.raise_here('cannot get the code of an empty str')
    return [float(ord(s[0]))]


def m_fromCode(interp, args, info):
    out = []
    for i in range(len(args)):
        n = need_int(interp, info, args, i, nonneg=False)
        if n < 0 or n > 0x10FFFF or 0xD800 <= n <= 0xDFFF:
            interp.raise_here(f'argument {i + 1} of {info.display} must be a code point from 0 to 0x10FFFF, '
                              f'except 0xD800 to 0xDFFF (got {n})')
        out.append(chr(n))
    return [''.join(out)]


# ---------------------------------------------------------------- list


def l_push(interp, l, args, info):
    arity(interp, info, args, 1, 1)
    check_list_len(interp, l, info)
    l.items.append(args[0])
    return []


def l_pop(interp, l, args, info):
    arity(interp, info, args, 0, 0)
    check_list_mut(interp, l, info)
    if not l.items:
        interp.raise_here(f'cannot pop from an empty list; check len({info.recv_src}) > 0 first')
    check_list_len(interp, l, info)
    return [l.items.pop()]


def l_insert(interp, l, args, info):
    arity(interp, info, args, 2, 2)
    check_list_mut(interp, l, info)
    i = need(interp, info, args, 0, 'num')
    if not math.isfinite(i) or i != math.floor(i):      # inf and nan are not integers
        interp.raise_here(f'argument 1 of {info.display} must be an integer (got {fmt_num(i)})')
    if i < 0 or i > len(l.items):
        interp.raise_here(f'list index {fmt_num(i)} out of range (length {len(l.items)})')
    check_list_len(interp, l, info)
    l.items.insert(int(i), args[1])
    return []


def l_remove(interp, l, args, info):
    arity(interp, info, args, 1, 1)
    check_list_mut(interp, l, info)
    i = need(interp, info, args, 0, 'num')
    if not math.isfinite(i) or i != math.floor(i):      # inf and nan are not integers
        interp.raise_here(f'argument 1 of {info.display} must be an integer (got {fmt_num(i)})')
    if i < 0 or i >= len(l.items):
        interp.raise_here(f'list index {fmt_num(i)} out of range (length {len(l.items)})')
    check_list_len(interp, l, info)
    return [l.items.pop(int(i))]


def l_indexOf(interp, l, args, info):
    arity(interp, info, args, 1, 2)
    init = 0
    if len(args) > 1 and args[1] is not None:
        init = min(need_int(interp, info, args, 1), len(l.items))
    for k in range(init, len(l.items)):
        if equal(l.items[k], args[0]):
            return [float(k)]
    return [None]


def l_contains(interp, l, args, info):
    arity(interp, info, args, 1, 1)
    return [any(equal(x, args[0]) for x in l.items)]


def l_slice(interp, l, args, info):
    arity(interp, info, args, 1, 2)
    i, j = clamp_range(interp, info, args, len(l.items))
    return [SList(l.items[i:j] if i < j else [])]


def l_copy(interp, l, args, info):
    arity(interp, info, args, 0, 0)
    return [SList(list(l.items))]


def with_iter(l, fn):
    l.iterating += 1
    try:
        return fn()
    finally:
        l.iterating -= 1


def l_map(interp, l, args, info):
    arity(interp, info, args, 1, 1)
    f = need(interp, info, args, 0, 'func')
    return [SList(with_iter(l, lambda: [call1(interp, f, [x]) for x in list(l.items)]))]


def l_filter(interp, l, args, info):
    arity(interp, info, args, 1, 1)
    f = need(interp, info, args, 0, 'func')
    return [SList(with_iter(l, lambda: [x for x in list(l.items) if truthy(call1(interp, f, [x]))]))]


def l_join(interp, l, args, info):
    arity(interp, info, args, 0, 1)
    sep = ''
    if args and args[0] is not None:
        sep = need(interp, info, args, 0, 'str')
    return [with_iter(l, lambda: sep.join(to_str(interp, x) for x in l.items))]


def l_sort(interp, l, args, info):
    arity(interp, info, args, 0, 1)
    check_list_mut(interp, l, info)
    less = None
    if args and args[0] is not None:
        less = need(interp, info, args, 0, 'func')

    if less is None:
        if any(isinstance(x, float) and x != x for x in l.items):     # the default order has no place for nan
            interp.raise_here('cannot sort a list that holds nan; find it with math.isNan')

        def lt(a, b):
            return interp.compare('<', a, b, info.node)
    else:
        def lt(a, b):
            return truthy(call1(interp, less, [a, b]))

    items = with_iter(l, lambda: merge_sort(list(l.items), lt))
    l.items[:] = items
    return []


def merge_sort(a, lt):
    """The order of sort (표준함수모듈 4): a bottom-up stable merge sort that asks lt(right, left) once per
    step, the right one first only when it is less. It fixes which pairs `less` sees and in what order, so
    the first error of a mixed list, a `less` with side effects and the step budget are the same in every
    implementation (2-c/src/sf_std.c is this loop)."""
    n = len(a)
    tmp = list(a)
    width = 1
    while width < n:
        for lo in range(0, n, 2 * width):
            mid, hi = min(lo + width, n), min(lo + 2 * width, n)
            i, j, o = lo, mid, lo
            while i < mid and j < hi:
                if lt(a[j], a[i]):
                    tmp[o] = a[j]
                    j += 1
                else:
                    tmp[o] = a[i]
                    i += 1
                o += 1
            tmp[o:hi] = a[i:mid] if i < mid else a[j:hi]
        a[:] = tmp
        width *= 2
    return a


def l_shuffle(interp, l, args, info):
    arity(interp, info, args, 0, 0)
    check_list_mut(interp, l, info)
    interp.rng.shuffle(l.items)
    return []


def l_pick(interp, l, args, info):
    arity(interp, info, args, 0, 0)
    if not l.items:
        interp.raise_here(f'cannot pick from an empty list; check len({info.recv_src}) > 0 first')
    return [interp.rng.choice(l.items)]


# ---------------------------------------------------------------- dict


def need_key(interp, info, args, i=0):
    return need(interp, info, args, i, 'str')


def d_has(interp, d, args, info):
    arity(interp, info, args, 1, 1)
    return [need_key(interp, info, args) in d.d]


def d_get(interp, d, args, info):
    arity(interp, info, args, 1, 2)
    k = need_key(interp, info, args)
    return [d.d.get(k, opt(args, 1))]


def d_remove(interp, d, args, info):
    arity(interp, info, args, 1, 1)
    if d.locked:
        interp.raise_here(f'cannot modify a const dict; make a copy with {info.recv_src}:copy()')
    k = need_key(interp, info, args)
    if k in d.d and d.iterating:
        interp.raise_here('cannot add or remove dict keys while looping over it; loop over d:keys()')
    return [d.d.pop(k, None)]


def d_keys(interp, d, args, info):
    arity(interp, info, args, 0, 0)
    return [SList(list(d.d.keys()))]


def d_copy(interp, d, args, info):
    arity(interp, info, args, 0, 0)
    return [SDict(dict(d.d))]


# ---------------------------------------------------------------- math


def num_args(interp, info, args, n):
    arity(interp, info, args, n, n)
    return [need(interp, info, args, i, 'num') for i in range(n)]


def mk_math(interp):
    def f1(name, fn):
        def g(interp, args, info):
            (x,) = num_args(interp, info, args, 1)
            try:
                return [float(fn(x))]
            except (ValueError, OverflowError):
                return [math.nan]
        return Builtin(name, g, 'math.' + name)

    def ln(x):
        if x < 0 or x != x:
            return math.nan
        if x == 0:
            return -math.inf
        return math.log(x)

    def safe_log(x, base=None):
        lx = ln(x)
        if base is None:
            return lx
        lb = ln(base)
        if lb == 0:                     # IEEE division: x/0 is +-inf, 0/0 is nan
            return math.nan if lx == 0 or lx != lx else math.copysign(math.inf, lx)
        return lx / lb

    def m_round(x):
        if not math.isfinite(x):
            return x
        a = abs(x)                      # not floor(a + 0.5): that sum rounds (0.49999999999999994 gave 1,
        r = math.floor(a)               # 2^52 + 1 gave 2^52 + 2). a - r is exact
        if a - r >= 0.5:
            r += 1
        return math.copysign(float(r), x) if r != 0 else 0.0

    def m_floor(x):
        return float(math.floor(x)) if math.isfinite(x) else x

    def m_ceil(x):
        return float(math.ceil(x)) if math.isfinite(x) else x

    def m_sqrt(x):
        return math.sqrt(x) if x >= 0 else math.nan

    def m_exp(x):
        try:
            return math.exp(x)
        except OverflowError:
            return math.inf

    def m_log(interp, args, info):
        arity(interp, info, args, 1, 2)
        x = need(interp, info, args, 0, 'num')
        if len(args) > 1 and args[1] is not None:
            return [safe_log(x, need(interp, info, args, 1, 'num'))]
        return [safe_log(x)]

    def m_minmax(pick):
        def g(interp, args, info):
            arity(interp, info, args, 1, None)
            vals = [need(interp, info, args, i, 'num') for i in range(len(args))]
            best = vals[0]
            for v in vals[1:]:
                if pick(v, best):
                    best = v
            return [best]
        return g

    def m_clamp(interp, args, info):
        x, lo, hi = num_args(interp, info, args, 3)
        return [min(max(x, lo), hi)]

    def m_pow(interp, args, info):
        x, y = num_args(interp, info, args, 2)
        # IEEE 754, as C's pow gives it (표준함수모듈 6). Python raises where C returns a value:
        odd = math.isfinite(y) and y == math.floor(y) and math.fmod(y, 2) != 0
        try:
            return [float(math.pow(x, y))]
        except OverflowError:               # too large: inf with the result's sign
            return [-math.inf if x < 0 and odd else math.inf]
        except ValueError:
            if x == 0 and y < 0:            # division by zero: inf (-inf for -0 and an odd whole y)
                return [math.copysign(math.inf, x) if odd else math.inf]
            return [math.nan]               # a negative x and a y that is no whole number

    def m_sin(interp, args, info):
        (d,) = num_args(interp, info, args, 1)
        return [math.sin(math.radians(d)) if math.isfinite(d) else math.nan]

    def m_cos(interp, args, info):
        (d,) = num_args(interp, info, args, 1)
        return [math.cos(math.radians(d)) if math.isfinite(d) else math.nan]

    def m_tan(interp, args, info):
        (d,) = num_args(interp, info, args, 1)
        return [math.tan(math.radians(d)) if math.isfinite(d) else math.nan]

    def m_inverse(fn):
        # asin/acos in degrees; outside -1..1 (and nan) gives nan like C, no error (표준함수모듈 6)
        def call(interp, args, info):
            (x,) = num_args(interp, info, args, 1)
            return [math.degrees(fn(x)) if -1 <= x <= 1 else math.nan]
        return call

    def m_atan(interp, args, info):
        # math.atan(y [, x]) like Lua 5.3+: x defaults to 1 (omitted or nil). C atan2 picks the quadrant
        # from both signs, so x == 0 works: atan(1, 0) -> 90, atan(0, 0) -> 0 (표준함수모듈 6)
        arity(interp, info, args, 1, 2)
        y = need(interp, info, args, 0, 'num')
        x = need(interp, info, args, 1, 'num') if len(args) > 1 and args[1] is not None else 1.0
        return [math.degrees(math.atan2(y, x))]

    def m_isNan(interp, args, info):
        (x,) = num_args(interp, info, args, 1)
        return [x != x]

    def m_random(interp, args, info):
        n = len(args)
        if n == 0:
            return [interp.rng.random()]
        if n != 2:
            interp.raise_here(f'wrong number of arguments to math.random (expected 0 or 2, got {n}); '
                              f'for 1 to n write math.random(1, n)')
        a = need_int(interp, info, args, 0, nonneg=False)
        b = need_int(interp, info, args, 1, nonneg=False)
        if a > b:
            interp.raise_here(f'argument 2 of math.random must be {a} or more (got {b})')
        return [float(interp.rng.randint(a, b))]

    def m_randomSeed(interp, args, info):
        (x,) = num_args(interp, info, args, 1)
        if x != x:                      # hash(nan) is not the same from run to run: no repeatable sequence
            interp.raise_here('argument 1 of math.randomSeed must not be nan')
        interp.rng.seed(x)
        return []

    mod = {
        'PI': math.pi,                   # constants are UPPER_SNAKE (명세 4.8)
        'HUGE': math.inf,
        'abs': f1('abs', abs),
        'floor': f1('floor', m_floor),
        'ceil': f1('ceil', m_ceil),
        'round': f1('round', m_round),
        'sqrt': f1('sqrt', m_sqrt),
        'exp': f1('exp', m_exp),
    }
    for name, fn in (('log', m_log), ('min', m_minmax(lambda a, b: a < b)), ('max', m_minmax(lambda a, b: a > b)),
                     ('clamp', m_clamp), ('pow', m_pow), ('sin', m_sin), ('cos', m_cos), ('tan', m_tan),
                     ('asin', m_inverse(math.asin)), ('acos', m_inverse(math.acos)), ('atan', m_atan),
                     ('isNan', m_isNan), ('random', m_random), ('randomSeed', m_randomSeed)):
        mod[name] = Builtin(name, fn, 'math.' + name)
    return mod


# ---------------------------------------------------------------- os


DATE_CODES = 'aAbBcdHIjmMpSUwWxXyY%'      # os.date (not %Z: its name depends on the system language)


def mk_os(interp):
    def o_time(interp, args, info):
        arity(interp, info, args, 0, 1)
        if not args or args[0] is None:
            return [float(int(time.time()))]
        d = need(interp, info, args, 0, 'dict')

        def g(k, default=None):
            v = d.d.get(k, default)
            if v is None:
                interp.raise_here(f"field '{k}' missing in date dict")
            if not isinstance(v, float):
                interp.raise_here(f"field '{k}' of date dict must be a num (got {type_name(v)})")
            if not math.isfinite(v) or v != math.floor(v):
                interp.raise_here(f"field '{k}' of date dict must be an integer (got {fmt_num(v)})")
            return int(v)
        t = (g('year'), g('month'), g('day'), g('hour', 12.0), g('min', 0.0), g('sec', 0.0), 0, 0, -1)
        try:
            return [float(time.mktime(t))]
        except (OverflowError, ValueError):
            interp.raise_here('argument 1 of os.time is a date out of range')

    def o_date(interp, args, info):
        arity(interp, info, args, 0, 2)
        fmt = need(interp, info, args, 0, 'str') if args and args[0] is not None else '%c'
        i = 0
        while i < len(fmt):                 # the codes every platform writes the same (표준함수모듈 7)
            if fmt[i] == '%':
                code = fmt[i + 1] if i + 1 < len(fmt) else ''
                if code == '' or code not in DATE_CODES:
                    interp.raise_here(f"'%{code}' is not supported in os.date; "
                                      f"use %Y %m %d %H %M %S and the like, %% for a literal %")
                i += 2
            else:
                i += 1
        t = time.time()
        if len(args) > 1 and args[1] is not None:
            t = need(interp, info, args, 1, 'num')
        try:
            return [time.strftime(fmt, time.localtime(math.floor(t) if math.isfinite(t) else t))]
        except (OverflowError, OSError, ValueError):
            interp.raise_here('argument 2 of os.date is a time out of range')

    def o_clock(interp, args, info):
        arity(interp, info, args, 0, 0)
        return [time.process_time()]

    def o_monotonic(interp, args, info):
        arity(interp, info, args, 0, 0)
        return [time.monotonic()]

    return {'time': Builtin('time', o_time, 'os.time'), 'date': Builtin('date', o_date, 'os.date'),
            'clock': Builtin('clock', o_clock, 'os.clock'),
            'monotonic': Builtin('monotonic', o_monotonic, 'os.monotonic')}


# ---------------------------------------------------------------- install

COLON = {
    'str': {'slice': s_slice, 'upper': s_upper, 'lower': s_lower, 'trim': s_trim, 'rep': s_rep,
            'split': s_split, 'contains': s_contains, 'startsWith': s_startsWith, 'endsWith': s_endsWith,
            'indexOf': s_indexOf, 'match': s_match, 'matchAll': s_matchAll, 'replace': s_replace,
            'gsub': s_gsub, 'format': s_format, 'code': s_code},
    'list': {'push': l_push, 'pop': l_pop, 'insert': l_insert, 'remove': l_remove, 'indexOf': l_indexOf,
             'contains': l_contains, 'slice': l_slice, 'copy': l_copy, 'map': l_map, 'filter': l_filter,
             'join': l_join, 'sort': l_sort, 'shuffle': l_shuffle, 'pick': l_pick},
    'dict': {'has': d_has, 'get': d_get, 'remove': d_remove, 'keys': d_keys, 'copy': d_copy},
}


def module_value_fn(tname, name, fn):
    """str.upper etc. taken as values: the receiver becomes argument 1."""
    def g(interp, args, info):
        from .interp import CallInfo
        if not args:
            interp.raise_here(f'argument 1 of {tname}.{name} must be a {tname} (got nil)')
        recv = args[0]
        if type_name(recv) != tname:
            interp.raise_here(f'argument 1 of {tname}.{name} must be a {tname} (got {type_name(recv)})')
        return fn(interp, recv, list(args[1:]), CallInfo(f'{tname}.{name}', 'x', info.node))
    return Builtin(name, g, f'{tname}.{name}')


class Std:
    def __init__(self, interp):
        self.interp = interp
        self.colon = COLON
        self.preloaded = {'math', 'str', 'list', 'dict'}
        self.importable = ('json', 'os', 'bit', 'file')    # standard modules a file imports (표준함수모듈 7, 8; 명세 7.3)
        self._mods = {}

    def module(self, name):
        """An importable standard module (`import json`, `import os`), made once per interpreter."""
        m = self._mods.get(name)
        if m is None:
            from .interp import Module
            m = Module(name, f'<{name}>', None)
            m.is_builtin = True
            m.executed = True
            if name == 'json':
                from . import sjson
                m.builtin_names = {
                    'encode': Builtin('encode', sjson.j_encode, 'json.encode'),
                    'decode': Builtin('decode', sjson.j_decode, 'json.decode'),
                }
            elif name == 'bit':
                from .sbit import mk_bit
                m.builtin_names = mk_bit(self.interp)
            elif name == 'file':
                from .sfile import mk_file
                m.builtin_names = mk_file(self.interp)
            else:
                m.builtin_names = mk_os(self.interp)
            self._mods[name] = m
        return m


def install(interp):
    std = Std(interp)
    interp.rng = random.Random()
    interp.rng.seed(time.time())
    scope = interp.builtin_scope

    def add(name, value, kind='builtin'):
        d = Decl(name, kind, 0, scope)
        d.value = value
        scope.names[name] = d

    for name, fn in (('print', b_print), ('type', b_type), ('len', b_len), ('toStr', b_toStr),
                     ('toNum', b_toNum), ('isSame', b_isSame), ('isObj', b_isObj), ('unpack', b_unpack),
                     ('error', b_error),
                     ('assert', b_assert), ('pcall', b_pcall), ('traceback', b_traceback)):
        add(name, Builtin(name, fn))
    add('global', SDict())
    from .herepath import unbound
    add('here', Builtin('here', unbound))         # one function per file: Interpreter.here_for (명세 7.3)
    interp.here_decl = scope.names['here']
    for tname in ('str', 'list', 'dict'):
        mod = {name: module_value_fn(tname, name, fn) for name, fn in COLON[tname].items()}
        if tname == 'str':
            mod['fromCode'] = Builtin('fromCode', m_fromCode, 'str.fromCode')
        add(tname, mod, 'builtin_module')
    add('math', mk_math(interp), 'builtin_module')     # os and json: Std.module (import)
    return std
