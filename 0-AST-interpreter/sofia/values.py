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


def _to_str_scalar(interp, v, inner):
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


def to_str(interp, v, active=None, inner=False):
    """toStr (표준함수 2). Iterative over nested lists/dicts to match C sf_tostr without recursion limits."""
    if not isinstance(v, (SList, SDict)):
        return _to_str_scalar(interp, v, inner)
    if active is None:
        active = set()
    out = []
    frames = []

    def open_container(c):
        if id(c) in active:
            out.append('{...}')
            return
        if isinstance(c, SList):
            if not c.items:
                out.append('{}')
                return
            active.add(id(c))
            c.iterating += 1            # writing it is looping over it: an obj's toStr() inside cannot
            out.append('{')             # change its length (명세 3.4, 3.5; 표준함수 2)
            frames.append([c, True, None, 0])
        else:
            if not c.d:
                out.append('{=}')
                return
            active.add(id(c))
            c.iterating += 1
            out.append('{')
            frames.append([c, False, list(c.d.keys()), 0])

    try:
        open_container(v)
        while frames:
            fr = frames[-1]
            c = fr[0]
            if fr[1]:
                idx = fr[3]
                if idx >= len(c.items):
                    out.append('}')
                    c.iterating -= 1
                    active.discard(id(c))
                    frames.pop()
                    continue
                if idx > 0:
                    out.append(', ')
                fr[3] = idx + 1
                x = c.items[idx]
            else:
                keys = fr[2]
                idx = fr[3]
                if idx >= len(keys):
                    out.append('}')
                    c.iterating -= 1
                    active.discard(id(c))
                    frames.pop()
                    continue
                if idx > 0:
                    out.append(', ')
                k = keys[idx]
                fr[3] = idx + 1
                key = k if is_ident(k) else '[' + quote(k) + ']'
                out.append(f'{key} = ')
                x = c.d[k]
            if isinstance(x, (SList, SDict)):
                open_container(x)
            else:
                out.append(_to_str_scalar(interp, x, True))
    finally:
        while frames:
            c = frames.pop()[0]
            c.iterating -= 1
            active.discard(id(c))
    return ''.join(out)


def equal(a, b, pairs=None):
    if not isinstance(a, (SList, SDict)) and not isinstance(b, (SList, SDict)):
        if a is b:
            return a == a if isinstance(a, float) else True
        ta, tb = type_name(a), type_name(b)
        if ta != tb:
            return False
        if ta in ('nil', 'bool', 'num', 'str'):
            return a == b
        if isinstance(a, BoundMethod) and isinstance(b, BoundMethod):
            return a.obj is b.obj and a.method is b.method
        return a is b
    if pairs is None:
        pairs = set()
    stack = [(a, b)]
    while stack:
        x, y = stack.pop()
        if x is y:
            if isinstance(x, float):
                if x != x:
                    return False
                continue
            if not isinstance(x, (SList, SDict)):
                continue
        tx, ty = type_name(x), type_name(y)
        if tx != ty:
            return False
        if tx in ('nil', 'bool', 'num', 'str'):
            if x != y:
                return False
        elif tx == 'list':
            key = (id(x), id(y))
            if key in pairs:
                continue
            if len(x.items) != len(y.items):
                return False
            pairs.add(key)
            for xi, yi in zip(x.items, y.items):
                stack.append((xi, yi))
        elif tx == 'dict':
            key = (id(x), id(y))
            if key in pairs:
                continue
            if len(x.d) != len(y.d):
                return False
            pairs.add(key)
            for k, xv in x.d.items():
                if k not in y.d:
                    return False
                stack.append((xv, y.d[k]))
        elif isinstance(x, BoundMethod) and isinstance(y, BoundMethod):
            if not (x.obj is y.obj and x.method is y.method):
                return False
        elif x is not y:
            return False
    return True
