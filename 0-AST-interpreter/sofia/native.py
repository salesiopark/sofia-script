"""Native (host) functions registered with a signature string (VM개발방향 3.1, 언어명세 10.1).

The host writes a plain function and a signature; the VM checks the argument count and types
before the call, with the same messages as the standard functions. The function never checks.

    interp.register_func('add', lambda a, b: a + b, 'nn')
    interp.register_func('greet', greet, 's|i')         # second argument may be left out

Signature letters: n num, i integer num, s str, b bool, l list, d dict, f func, c class, o obj,
a any value (nil too). Letters after '|' are optional (missing or nil -> None). A final '*' takes
any number of further values.

Returning None means no value (like push or print); return NIL for an explicit nil value
(C: sf_ret(c, nil)). `input` at the end of input returns NIL (명세 10.2). A returned str that is not valid
text (a lone surrogate) is an error, as C's sf_retlstr checks UTF-8.

A host class's method may have a signature too (register_class with (fn, sig); C sf_class): self is not
in the signature nor in the argument numbers, and fn gets it first: fn(self, *values).
"""

import math

from .values import Builtin, type_name, fmt_num

INT_LIMIT = 2.0 ** 53      # integers are exact up to here (명세 3.1)
NIL = object()             # a native function returns this for an explicit nil value

TYPES = {'n': 'num', 'i': 'num', 's': 'str', 'b': 'bool', 'l': 'list', 'd': 'dict',
         'f': 'func', 'c': 'class', 'o': 'obj', 'a': None}


def article(t):
    return f'an {t}' if t == 'obj' else f'a {t}'


class HostError(Exception):
    """Raised by a native function; becomes a runtime error at the calling line (sf_error)."""


class HostArgError(Exception):
    """`argument N of f <what> (got v)` for a value the signature can't express (sf_argerror).
    index is 0-based: HostArgError(1, 'must be 0 or more')."""

    def __init__(self, index, what):
        super().__init__(what)
        self.index = index
        self.what = what


def parse_sig(sig):
    req, optional, rest = [], [], False
    part = req
    for k, ch in enumerate(sig):
        if ch == '|' and part is req:
            part = optional
        elif ch == '*' and k == len(sig) - 1:
            rest = True
        elif ch in TYPES:
            part.append(ch)
        else:
            raise ValueError(f'bad signature {sig!r} at {ch!r}')
    return req, optional, rest


def shown(v):
    return fmt_num(v) if isinstance(v, float) else type_name(v)


def native(name, fn, sig, display=None, method=False):
    """A Builtin that checks its arguments against `sig`, then calls fn(*values) -> one value
    (a method: fn(self, *values), args[0] being self)."""
    from .stdlib import arity
    req, optional, rest = parse_sig(sig)
    letters = req + optional
    lo = len(req)
    hi = None if rest else len(letters)

    def call(interp, args, info):
        me = None
        if method:
            me, args = args[0], args[1:]
        arity(interp, info, args, lo, hi)
        vals = []
        for i, ch in enumerate(letters):
            v = args[i] if i < len(args) else None
            if v is None and i >= lo:
                vals.append(None)
                continue
            want = TYPES[ch]
            if want is not None and type_name(v) != want:
                interp.raise_here(f'argument {i + 1} of {info.display} must be {article(want)} (got {type_name(v)})')
            if ch == 'i':
                # finite and whole first, then the exact-integer range (명세 3.1, 10.1); C gets an int64_t
                if not math.isfinite(v) or v != math.floor(v):
                    interp.raise_here(f'argument {i + 1} of {info.display} must be an integer (got {fmt_num(v)})')
                if abs(v) > INT_LIMIT:
                    interp.raise_here(f'argument {i + 1} of {info.display} must be an integer '
                                      f'between -2^53 and 2^53 (got {fmt_num(v)})')
                v = int(v)
            vals.append(v)
        if rest:
            vals.extend(args[len(letters):])
        try:
            r = fn(me, *vals) if method else fn(*vals)
        except HostArgError as e:
            got = args[e.index] if e.index < len(args) else None
            interp.raise_here(f'argument {e.index + 1} of {info.display} {e.what} (got {shown(got)})')
        except HostError as e:
            interp.raise_here(str(e))
        if isinstance(r, str) and any(0xD800 <= ord(ch) <= 0xDFFF for ch in r):
            interp.raise_here(f"host function '{info.display}' returned invalid UTF-8")    # C: sf_retlstr
        if r is None:
            return []                      # nothing returned: no value, like push or print (명세 10.1)
        if r is NIL:
            return [None]                  # an explicit nil value
        if isinstance(r, int) and not isinstance(r, bool):
            r = float(r)
        return [r]

    return Builtin(name, call, display or name, sig)
