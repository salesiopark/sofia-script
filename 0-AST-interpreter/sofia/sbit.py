"""bit module (표준함수모듈 8.2): bit operations on 32-bit unsigned integers, `import bit`.

Every value is an integer from 0 to 4294967295 (0xffffffff). Anything else is an error, never wrapped
quietly: a negative number or a fraction is almost always a mistake in the program.
"""

import math

from .values import Builtin, fmt_num

MASK = 0xFFFFFFFF


def u32(interp, info, args, i):
    from .stdlib import need
    v = need(interp, info, args, i, 'num')
    if not math.isfinite(v) or v != math.floor(v) or v < 0 or v > MASK:
        interp.raise_here(f'argument {i + 1} of {info.display} must be an integer from 0 to 4294967295 '
                          f'(got {fmt_num(v)})')
    return int(v)


def count(interp, info, args, i):
    """A shift count: an integer, 0 or more (32 and more shift every bit out)."""
    from .stdlib import need_int
    return need_int(interp, info, args, i)


def mk_bit(interp):
    from .stdlib import arity

    def fold(op):
        def g(interp, args, info):
            arity(interp, info, args, 2, None)
            r = u32(interp, info, args, 0)
            for i in range(1, len(args)):
                r = op(r, u32(interp, info, args, i))
            return [float(r)]
        return g

    def b_bnot(interp, args, info):
        arity(interp, info, args, 1, 1)
        return [float(~u32(interp, info, args, 0) & MASK)]

    def b_shl(interp, args, info):
        arity(interp, info, args, 2, 2)
        a, n = u32(interp, info, args, 0), count(interp, info, args, 1)
        return [float((a << n) & MASK if n < 32 else 0)]

    def b_shr(interp, args, info):
        arity(interp, info, args, 2, 2)
        a, n = u32(interp, info, args, 0), count(interp, info, args, 1)
        return [float(a >> n if n < 32 else 0)]

    def b_test(interp, args, info):
        from .stdlib import need_int
        arity(interp, info, args, 2, 2)
        a = u32(interp, info, args, 0)
        n = need_int(interp, info, args, 1, nonneg=False)
        if n < 0 or n > 31:
            interp.raise_here(f'argument 2 of {info.display} must be from 0 to 31 (got {fmt_num(float(n))})')
        return [bool((a >> n) & 1)]

    fns = {'band': fold(lambda x, y: x & y), 'bor': fold(lambda x, y: x | y), 'bxor': fold(lambda x, y: x ^ y),
           'bnot': b_bnot, 'shl': b_shl, 'shr': b_shr, 'test': b_test}
    return {name: Builtin(name, fn, f'bit.{name}') for name, fn in fns.items()}
