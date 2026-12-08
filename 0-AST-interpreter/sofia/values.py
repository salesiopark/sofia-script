"""Runtime values (언어명세 3장, 표준함수 2 toStr 규칙)."""

import math

from .lexer import KEYWORDS


class Uninit:
    """Slot of a declaration whose statement has not run yet (4.4)."""
    __slots__ = ()

    def __repr__(self):
        return '<uninit>'


UNINIT = Uninit()


class SList:
    __slots__ = ('items', 'locked', 'iterating')

    def __init__(self, items=None):
        self.items = items if items is not None else []
        self.locked = False       # made by a const flat literal (명세 4.3)
        self.iterating = 0


class SDict:
    __slots__ = ('d', 'locked', 'iterating')

    def __init__(self, d=None):
        self.d = d if d is not None else {}
        self.locked = False       # made by a const flat literal (명세 4.3)
        self.iterating = 0


class Closure:
    __slots__ = ('func', 'env', 'module', 'owner', 'name')

    def __init__(self, func, env, module, owner=None):
        self.func = func          # A.Func
        self.env = env
        self.module = module      # module record (file name for error positions)
        self.owner = owner        # SClass for methods
        self.name = func.name


class Builtin:
    __slots__ = ('name', 'fn', 'display', 'sig')

    def __init__(self, name, fn, display=None, sig=None):
        self.name = name
        self.fn = fn              # fn(interp, args, call_info) -> list of values
        self.display = display or name
        self.sig = sig            # a host function's signature ('nn'), None for the standard library


class BoundMethod:
    __slots__ = ('obj', 'method')

    def __init__(self, obj, method):
        self.obj = obj
        self.method = method


class SClass:
    def __init__(self, name, parent, info):
        self.name = name
        self.parent = parent
        self.info = info
        self.fields = []          # [(name, default_thunk or None)] parent first
        self.field_names = set()
        self.methods = {}         # name -> Closure (flat, parent copied first)


class SObj:
    __slots__ = ('cls', 'fields', 'bound', 'native')

    def __init__(self, cls):
        self.cls = cls
        self.fields = {}
        self.bound = {}
        self.native = {}          # state kept by host (native) classes


def type_name(v):
    if v is None:
        return 'nil'
    if v is True or v is False:
        return 'bool'
    if isinstance(v, float):
        return 'num'
    if isinstance(v, str):
        return 'str'
    if isinstance(v, SList):
        return 'list'
    if isinstance(v, SDict):
        return 'dict'
    if isinstance(v, (Closure, Builtin, BoundMethod)):
        return 'func'
    if isinstance(v, SClass):
        return 'class'
    if isinstance(v, SObj):
        return 'obj'
    raise TypeError(f'not a Sofia value: {v!r}')


def is_func(v):
    return isinstance(v, (Closure, Builtin, BoundMethod))


def truthy(v):
    return not (v is None or v is False)


def fmt_num(x):
    if x != x:
        return 'nan'
    if x == math.inf:
        return 'inf'
    if x == -math.inf:
        return '-inf'
    s = '%.14g' % x
    return s


STR_ESC = {'\\': '\\\\', "'": "\\'", '\n': '\\n', '\t': '\\t', '\r': '\\r', '\a': '\\a', '\b': '\\b',
           '\f': '\\f', '\v': '\\v', '{': '\\{', '}': '\\}'}


def quote(s):
    out = []
    for ch in s:
        if ch in STR_ESC:
            out.append(STR_ESC[ch])
        elif ord(ch) < 32 or ord(ch) == 127:
            out.append('\\u{%X}' % ord(ch))
        else:
            out.append(ch)
    return "'" + ''.join(out) + "'"


def is_ident(k):
    if not k or k in KEYWORDS:
        return False
    if not (k[0].isascii() and (k[0].isalpha() or k[0] == '_')):
        return False
    return all(c.isascii() and (c.isalnum() or c == '_') for c in k)


def to_str(interp, v, active=None, inner=False):
    """toStr (표준함수 2). `interp` is needed to call obj toStr methods."""
    if v is None:
        return 'nil'
    if v is True:
        return 'true'
    if v is False:
        return 'false'
    if isinstance(v, float):
        return fmt_num(v)
    if isinstance(v, str):
        return quote(v) if inner else v
    if isinstance(v, (SList, SDict)):
        if active is None:
            active = set()
        if id(v) in active:
            return '{...}'
        active.add(id(v))
        v.iterating += 1                # writing it is looping over it: an obj's toStr() inside cannot
        try:                            # change its length (명세 3.4, 3.5; 표준함수 2)
            if isinstance(v, SList):
                if not v.items:
                    return '{}'
                return '{' + ', '.join(to_str(interp, x, active, True) for x in v.items) + '}'
            if not v.d:
                return '{=}'
            parts = []
            for k, x in v.d.items():
                key = k if is_ident(k) else '[' + quote(k) + ']'
                parts.append(f'{key} = {to_str(interp, x, active, True)}')
            return '{' + ', '.join(parts) + '}'
        finally:
            v.iterating -= 1
            active.discard(id(v))
    if isinstance(v, SObj):
        m = v.cls.methods.get('toStr')
        if m is not None:
            r = interp.call_value(BoundMethod(v, m), [])
            r = r[0] if r else None
            if not isinstance(r, str):
                interp.raise_here('toStr() must return a str')
            return r
        return f'{v.cls.name} obj'
    if isinstance(v, SClass):
        return f'class {v.name}'
    if is_func(v):
        return 'func'
    return str(v)


def equal(a, b, pairs=None):
    if a is b:
        if isinstance(a, float):
            return a == a
        if isinstance(a, (SList, SDict)):
            pass            # still compare contents (nan inside)
        else:
            return True
    ta, tb = type_name(a), type_name(b)
    if ta != tb:
        return False
    if ta in ('nil', 'bool', 'num', 'str'):
        return a == b
    if ta == 'list' or ta == 'dict':
        if pairs is None:
            pairs = set()
        key = (id(a), id(b))
        if key in pairs:
            return True
        pairs.add(key)
        if ta == 'list':
            if len(a.items) != len(b.items):
                return False
            return all(equal(x, y, pairs) for x, y in zip(a.items, b.items))
        if len(a.d) != len(b.d):
            return False
        for k, x in a.d.items():
            if k not in b.d or not equal(x, b.d[k], pairs):
                return False
        return True
    if isinstance(a, BoundMethod) and isinstance(b, BoundMethod):
        return a.obj is b.obj and a.method is b.method
    return a is b
