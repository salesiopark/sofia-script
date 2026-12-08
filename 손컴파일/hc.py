"""Hand-compile checker for 바이트코드.md step 3 (not the step-4 prototype: it does not compile Sofia).

    python hc.py ex1-7.src            # assemble, print the 3.1 listing, run, compare with the expected output
    python hc.py ex1-7.src -o out.md  # also write the listing

Input: hand-written listings with labels (see *.src). The tool only does a person's bookkeeping:
numbering, constant / field-site / inner-prototype tables, jump distances, register counts.
Then it executes the listing with the meaning of each instruction in 바이트코드.md 2.0.
"""

import math
import re
import sys

sys.stdout.reconfigure(encoding='utf-8')

# ------------------------------------------------------------------ source model


class Proto:
    def __init__(self, module, name, nparams, rest, parent, method, upvals):
        self.module = module
        self.name = name
        self.nparams = nparams        # register parameters, self included for methods
        self.rest = rest
        self.parent = parent          # name of the enclosing proto
        self.method = method
        self.upvals = upvals          # list of ('reg', k, name) | ('up', k, name) | ('class',)
        self.lines = []               # (line, op, [operand tokens]) or ('label', name)
        self.code = []                # assembled: dict(op, line, ops=[...], text)
        self.consts = []
        self.fields = []
        self.children = []            # proto names, P index order
        self.classes = []             # class names, C index order
        self.nregs = 0


class ClassDesc:
    def __init__(self, name, parent, fields, defaults, methods, default_proto):
        self.name = name
        self.has_parent = parent
        self.fields = fields              # own field names in declaration order
        self.defaults = defaults          # own fields that have a default
        self.methods = methods            # list of (method name, proto name)
        self.default_proto = default_proto


class Module:
    def __init__(self, name):
        self.name = name
        self.slots = []
        self.imports = []          # 'geom.dist'
        self.imports_mods = []     # module names imported
        self.symbols = []
        self.protos = {}
        self.order = []
        self.classes = {}


def parse(path):
    mods = []
    runs = []
    cur_mod = None
    cur_proto = None
    expect = None
    for raw in open(path, encoding='utf-8'):
        line = raw.rstrip('\n')
        if expect is not None:
            if line.strip() == 'endexpect':
                runs[-1]['expect'] = expect
                expect = None
            else:
                expect.append(line)
            continue
        s = strip_comment(line)
        if not s.strip():
            continue
        w = s.split()
        if w[0] == 'module':
            cur_mod = Module(w[1])
            mods.append(cur_mod)
        elif w[0] == 'slots':
            cur_mod.slots = w[1:]
        elif w[0] == 'imports':
            cur_mod.imports = w[1:]
            cur_mod.imports_mods = list(dict.fromkeys(x.split('.')[0] for x in w[1:]))
        elif w[0] == 'class':
            # class Unit [parent] fields a b= c= methods init:Unit.init ... defaults Unit.기본값
            name = w[1]
            i = 2
            has_parent = False
            if i < len(w) and w[i] == 'parent':
                has_parent = True
                i += 1
            fields, defaults, methods, dproto = [], [], [], None
            mode = None
            for tok in w[i:]:
                if tok in ('fields', 'methods', 'defaults'):
                    mode = tok
                    continue
                if mode == 'fields':
                    if tok.endswith('='):
                        tok = tok[:-1]
                        defaults.append(tok)
                    fields.append(tok)
                elif mode == 'methods':
                    m, p = tok.split(':')
                    methods.append((m, p))
                elif mode == 'defaults':
                    dproto = tok
            cur_mod.classes[name] = ClassDesc(name, has_parent, fields, defaults, methods, dproto)
        elif w[0] == 'proto':
            # proto NAME params N [rest] [in PARENT] [method] [up R2:n U0:x class]; NAME may be '<람다 3>'
            if w[1].startswith('<') and not w[1].endswith('>'):
                j = s.index('>')
                name = s[s.index('<'):j + 1]
                w = ['proto', name] + s[j + 1:].split()
            name = w[1]
            nparams = int(w[3])
            rest = 'rest' in w
            parent = w[w.index('in') + 1] if 'in' in w else None
            method = 'method' in w
            ups = []
            if 'up' in w:
                for tok in w[w.index('up') + 1:]:
                    if tok == 'class':
                        ups.append(('class',))
                    else:
                        k, nm = tok.split(':')
                        ups.append(('reg' if k[0] == 'R' else 'up', int(k[1:]), nm))
            cur_proto = Proto(cur_mod, name, nparams, rest, parent, method, ups)
            cur_mod.protos[name] = cur_proto
            cur_mod.order.append(name)
        elif w[0] == 'end':
            cur_proto = None
        elif w[0] == 'run':
            runs.append(dict(start=w[1], expect=None))
        elif w[0] == 'expect':
            expect = []
        elif s.strip().endswith(':') and len(w) == 1:
            cur_proto.lines.append(('label', w[0][:-1]))
        else:
            cur_proto.lines.append((int(w[0]), w[1], tokens(s.split(None, 2)[2] if len(w) > 2 else '')))
    return mods, runs


def strip_comment(line):
    out = []
    q = None
    for ch in line:
        if q:
            out.append(ch)
            if ch == q:
                q = None
            continue
        if ch in "'":
            q = ch
            out.append(ch)
            continue
        if ch == '#' and (not out or out[-1] in ' \t'):
            # '#5' is a number constant; a comment starts with '# '
            rest = line[len(out):]
            if rest.startswith('# ') or rest == '#':
                break
        out.append(ch)
    return ''.join(out)


def tokens(s):
    out = []
    i = 0
    while i < len(s):
        if s[i].isspace():
            i += 1
            continue
        if s[i] == "'":
            j = s.index("'", i + 1)
            out.append(s[i:j + 1])
            i = j + 1
            continue
        j = i
        if s.startswith('P:<', i):           # P:<람다 29> keeps its space
            j = s.index('>', i) + 1
        while j < len(s) and not s[j].isspace():
            j += 1
        out.append(s[i:j])
        i = j
    return out


# ------------------------------------------------------------------ assembler

KINDS = {
    'MOVE': 'rr', 'LOADK': 'rk', 'LOADNIL': 'rn', 'LOADBOOL': 'rn', 'LOADUNINIT': 'r',
    'GETUPVAL': 'ru', 'SETUPVAL': 'ru', 'GETMOD': 'rm', 'SETMOD': 'rm', 'GETIMPORT': 'ri',
    'GETBUILTIN': 'rs', 'CHKINIT': 'rkn',
    'ADD': 'rrr', 'SUB': 'rrr', 'MUL': 'rrr', 'DIV': 'rrr', 'IDIV': 'rrr', 'MOD': 'rrr',
    'UNM': 'rr', 'NOT': 'rr', 'EQ': 'rrrn', 'LT': 'rrrn', 'LE': 'rrrn',
    'TOSTR': 'rr', 'CONCAT': 'rrn',
    'JMP': 'j', 'TEST': 'rn', 'TESTSET': 'rrn', 'TESTNIL': 'rn', 'CLOSE': 'r',
    'FORPREP': 'rj', 'FORLOOP': 'rj', 'ITERPREP': 'rnj', 'ITERNEXT': 'rnj', 'ITEREND': 'r',
    'NEWLIST': 'rn', 'NEWDICT': 'rn', 'SETLIST': 'rn', 'DICTADD': 'r?rn', 'LOCK': 'rk', 'CHKCONST': 'rk',
    'CLOSURE': 'rp', 'CLASS': 'rc',
    'GETINDEX': 'rrr', 'SETINDEX': 'rrr', 'GETFIELD': 'rrf', 'SETFIELD': 'rfr',
    'GETSLOT': 'rrn', 'SETSLOT': 'rnr',
    'CALL': 'rnn', 'GETMETHOD': 'rrf', 'GETCOLON': 'rrk', 'GETSUPER': 'rk', 'CALLM': 'rnn', 'RETURN': 'rn',
}


def const_value(tok):
    if tok.startswith("'"):
        return tok[1:-1].replace('\\n', '\n')
    assert tok.startswith('#'), tok
    return float(tok[1:])


def fmt_const(v):
    if isinstance(v, str):
        return "'" + v + "'"
    return fmt_num(v)


def assemble(mod):
    for pname in mod.order:
        p = mod.protos[pname]
        labels = {}
        n = 0
        for item in p.lines:
            if item[0] == 'label':
                labels[item[1]] = n
            else:
                n += 1
        touched = set(range(p.nparams + (1 if p.rest else 0)))
        iter_n = {}
        for item in p.lines:
            if item[0] == 'label':
                continue
            line, op, toks = item
            kinds = KINDS[op]
            assert len(toks) == len(kinds), f'{mod.name} {pname} line {line}: {op} {toks}'
            ops = []
            for kind, tok in zip(kinds, toks):
                if kind == 'r':
                    ops.append(('r', int(tok)))
                elif kind == 'n':
                    ops.append(('n', int(tok)))
                elif kind == 'k':
                    v = const_value(tok)
                    key = (type(v), v)
                    keys = [(type(c), c) for c in p.consts]
                    if key not in keys:
                        p.consts.append(v)
                        keys.append(key)
                    ops.append(('k', keys.index(key)))
                elif kind == '?':
                    if tok.startswith(("'", '#')):
                        v = const_value(tok)
                        if v not in p.consts:
                            p.consts.append(v)
                        ops.append(('k', p.consts.index(v)))
                    else:
                        ops.append(('r', int(tok)))
                elif kind == 'u':
                    ops.append(('u', int(tok[1:])))
                elif kind == 'm':
                    assert tok.startswith('M:'), tok
                    ops.append(('m', mod.slots.index(tok[2:])))
                elif kind == 'i':
                    ops.append(('i', mod.imports.index(tok[2:])))
                elif kind == 's':
                    nm = tok[2:]
                    if nm not in mod.symbols:
                        mod.symbols.append(nm)
                    ops.append(('s', nm))
                elif kind == 'f':
                    nm = tok[2:]
                    if nm not in p.fields:
                        p.fields.append(nm)
                    ops.append(('f', p.fields.index(nm)))
                elif kind == 'p':
                    nm = tok[2:]
                    if nm not in p.children:
                        p.children.append(nm)
                    ops.append(('p', p.children.index(nm)))
                elif kind == 'c':
                    nm = tok[2:]
                    if nm not in p.classes:
                        p.classes.append(nm)
                    cd = mod.classes[nm]
                    for _, mp in cd.methods:
                        if mp not in p.children:
                            p.children.append(mp)
                    if cd.default_proto and cd.default_proto not in p.children:
                        p.children.append(cd.default_proto)
                    ops.append(('c', p.classes.index(nm)))
                elif kind == 'j':
                    target = labels[tok[1:]]
                    ops.append(('j', target - (len(p.code) + 1)))
            p.code.append(dict(op=op, line=line, ops=ops))
            # registers touched
            v = [o[1] for o in ops if o[0] == 'r']
            touched.update(v)
            a = ops[0][1] if ops and ops[0][0] == 'r' else None
            if op in ('CALL',):
                b, c = ops[1][1], ops[2][1]
                touched.update(range(a, a + max(b, 1)))
                touched.update(range(a, a + max(c - 1, 0)))
            elif op == 'CALLM':
                b, c = ops[1][1], ops[2][1]
                touched.update(range(a, a + max(b, 2)))
                touched.update(range(a, a + max(c - 1, 0)))
            elif op in ('GETMETHOD', 'GETCOLON', 'GETSUPER'):
                touched.update((a, a + 1))
            elif op in ('FORPREP', 'FORLOOP'):
                touched.update(range(a, a + 4))
            elif op in ('ITERPREP', 'ITERNEXT'):
                touched.update(range(a, a + 3 + ops[1][1]))
            elif op == 'CLASS' and mod.classes[p.classes[ops[1][1]]].has_parent:
                touched.add(a + 1)
            elif op == 'CONCAT':
                touched.update(range(ops[1][1], ops[1][1] + ops[2][1]))
            elif op == 'SETLIST':
                touched.update(range(a, a + ops[1][1] + 1))
            elif op == 'LOADNIL':
                touched.update(range(a, a + ops[1][1]))
            elif op == 'RETURN':
                touched.update(range(a, a + max(ops[1][1] - 1, 0)))
        p.nregs = max(touched) + 1 if touched else 0
        assert p.code and p.code[-1]['op'] == 'RETURN', f'{pname} must end with RETURN'


# ------------------------------------------------------------------ listing


def operand_text(o):
    kind, v = o
    if kind in ('r', 'n'):
        return str(v)
    if kind == 'j':
        return f'{v:+d}'
    if kind == 's':
        return f"'{v}'"
    return {'k': 'K', 'u': 'U', 'm': 'M', 'i': 'I', 'f': 'F', 'p': 'P', 'c': 'C'}[kind] + str(v)


def count_text(x, what):
    return '끝까지' if x == 0 else f'{x - 1}{what}'


def comment(mod, p, idx, ins):
    op, ops = ins['op'], ins['ops']
    notes = []
    for kind, v in ops:
        if kind == 'k':
            notes.append(fmt_const(p.consts[v]))
        elif kind == 'm':
            notes.append(mod.slots[v])
        elif kind == 'i':
            notes.append(mod.imports[v])
        elif kind == 'f':
            notes.append(repr_name(p.fields[v]))
        elif kind == 'p':
            notes.append(p.children[v])
        elif kind == 'c':
            notes.append(p.classes[v])
        elif kind == 'u':
            d = p.upvals[v]
            notes.append('정의된 클래스' if d[0] == 'class' else d[2])
        elif kind == 'j':
            notes.append(f'→ {idx + 1 + v + 1}')
    if op == 'CALL':
        notes.append(f'인자 {count_text(ops[1][1], "개")}, 받는 값 {count_text(ops[2][1], "개")}')
    elif op == 'CALLM':
        notes.append(f'self 칸과 인자 {count_text(ops[1][1], "칸")}, 받는 값 {count_text(ops[2][1], "개")}')
    elif op == 'RETURN':
        notes.append(f'값 {count_text(ops[1][1], "개")}')
    return '; ' + ', '.join(notes) if notes else ''


def repr_name(s):
    return "'" + s + "'"


def listing(mods):
    out = []
    for mod in mods:
        head = f'모듈 {mod.name}  칸: ' + (', '.join(f'M{i} {s}' for i, s in enumerate(mod.slots)) or '없음')
        if mod.imports:
            head += '  /  가져온 칸: ' + ', '.join(f'I{i} {s}' for i, s in enumerate(mod.imports))
        head += '  /  심볼: ' + (', '.join(mod.symbols) or '없음')
        out.append(head)
        out.append('')
        for pname in mod.order:
            p = mod.protos[pname]
            params = f'{p.nparams}' + (' + 나머지' if p.rest else '') + (' (self 포함)' if p.method else '')
            out.append(f'{mod.name} {pname}  매개변수 {params}, 레지스터 {p.nregs}, 상수 {len(p.consts)}, '
                       f'업밸류 {len(p.upvals)}')
            if p.consts:
                out.append('    상수: ' + ', '.join(f'K{i} {fmt_const(c)}' for i, c in enumerate(p.consts)))
            if p.upvals:
                parts = []
                for i, d in enumerate(p.upvals):
                    if d[0] == 'class':
                        parts.append(f'U{i} 정의된 클래스')
                    elif d[0] == 'reg':
                        parts.append(f'U{i} 바깥 레지스터 {d[1]} ({d[2]})')
                    else:
                        parts.append(f'U{i} 바깥 업밸류 {d[1]} ({d[2]})')
                out.append('    업밸류: ' + ', '.join(parts))
            if p.fields:
                out.append('    필드 자리: ' + ', '.join(f"F{i} '{f}'" for i, f in enumerate(p.fields)))
            if p.children:
                out.append('    안쪽 원형: ' + ', '.join(f'P{i} {c}' for i, c in enumerate(p.children)))
            for i, cn in enumerate(p.classes):
                cd = mod.classes[cn]
                fl = ', '.join(f + ('=' if f in cd.defaults else '') for f in cd.fields) or '없음'
                ml = ', '.join(f'{m} P{p.children.index(mp)}' for m, mp in cd.methods) or '없음'
                dp = f'P{p.children.index(cd.default_proto)}' if cd.default_proto else '없음'
                par = '부모 R(A+1)' if cd.has_parent else '부모 없음'
                out.append(f'    클래스 설명: C{i} {cn} — {par}, 자기 필드 {fl}, 메서드 {ml}, 기본값 함수 {dp}, '
                           f'조상 확정')
            for idx, ins in enumerate(p.code):
                ops = ' '.join(operand_text(o) for o in ins['ops'])
                c = comment(mod, p, idx, ins)
                ln = '[' + str(ins['line']) + ']'
                out.append(f'  {idx + 1:>3}  {ln:<5} {ins["op"]:<10} {ops:<13} {c}'.rstrip())
            out.append('')
    return '\n'.join(out)


# ------------------------------------------------------------------ runtime


class SofiaError(Exception):
    pass


class Uninit:
    def __repr__(self):
        return '<선언 전>'


class NoSelf:
    def __repr__(self):
        return '<self 없음>'


UNINIT = Uninit()
NOSELF = NoSelf()


class SList:
    def __init__(self, items):
        self.items = list(items)
        self.iterating = 0


class SDict:
    def __init__(self):
        self.d = {}
        self.iterating = 0


class Upval:
    def __init__(self, regs, idx):
        self.regs = regs
        self.idx = idx
        self.open = True
        self.value = None

    def get(self):
        return self.regs[self.idx] if self.open else self.value

    def set(self, v):
        if self.open:
            self.regs[self.idx] = v
        else:
            self.value = v

    def close(self):
        if self.open:
            self.value = self.regs[self.idx]
            self.open = False
            self.regs = None


class Closure:
    def __init__(self, proto, upvals):
        self.proto = proto
        self.upvals = upvals


class Builtin:
    def __init__(self, name, fn):
        self.name = name
        self.fn = fn


class SClass:
    def __init__(self, name, parent):
        self.name = name
        self.parent = parent
        self.layout = list(parent.layout) if parent else []
        self.methods = dict(parent.methods) if parent else {}
        self.defaults = list(parent.defaults) if parent else []


class SObj:
    def __init__(self, cls):
        self.cls = cls
        self.slots = [None] * len(cls.layout)


def fmt_num(x):
    if x != x:
        return 'nan'
    if x in (math.inf, -math.inf):
        return 'inf' if x > 0 else '-inf'
    return '%.14g' % x


def truthy(v):
    return v is not None and v is not False


class VM:
    def __init__(self, mods):
        self.mods = {m.name: m for m in mods}
        self.out = []
        self.iter_records = []     # (target, depth)
        self.depth = 0
        self.slots = {m.name: {s: UNINIT for s in m.slots} for m in mods}
        self.builtins = {
            'print': Builtin('print', self.b_print),
            'toStr': Builtin('toStr', lambda a: [self.to_str(a[0])]),
            'len': Builtin('len', lambda a: [float(len(a[0].items if isinstance(a[0], SList) else a[0]))]),
            'math.max': Builtin('math.max', lambda a: [max(a)]),
            'math.sqrt': Builtin('math.sqrt', lambda a: [math.sqrt(a[0])]),
            'math.PI': math.pi,
            'isObj': Builtin('isObj', self.b_isObj),
            'unpack': Builtin('unpack', lambda a: list(a[0].items)),
        }
        self.colon = {
            ('dict', 'has'): Builtin('d:has', lambda a: [a[1] in a[0].d]),
            ('list', 'push'): Builtin('l:push', self.b_push),
            ('list', 'join'): Builtin('l:join', lambda a: [a[1].join(self.to_str(x) for x in a[0].items)]),
            ('str', 'format'): Builtin('s:format', self.b_format),
        }

    # -- builtins
    def b_print(self, a):
        self.out.append(' '.join(self.to_str(v) for v in a))
        return []

    def b_isObj(self, a):
        o, c = a
        k = o.cls if isinstance(o, SObj) else None
        while k is not None:
            if k is c:
                return [True]
            k = k.parent
        return [False]

    def b_push(self, a):
        a[0].items.append(a[1])
        return []

    def b_format(self, a):
        fmt, v = a
        assert fmt == '%.4f'
        return ['%.4f' % v]

    def to_str(self, v, inner=False):
        if v is None:
            return 'nil'
        if v is True or v is False:
            return 'true' if v else 'false'
        if isinstance(v, float):
            return fmt_num(v)
        if isinstance(v, str):
            return "'" + v + "'" if inner else v
        if isinstance(v, SList):
            return '{' + ', '.join(self.to_str(x, True) for x in v.items) + '}'
        if isinstance(v, SObj):
            m = v.cls.methods.get('toStr')
            if m is not None:
                r = self.call(m, [v])
                return r[0]
            return f'{v.cls.name} obj'
        return f'<{type(v).__name__}>'

    def type_of(self, v):
        if isinstance(v, str):
            return 'str'
        if isinstance(v, SList):
            return 'list'
        if isinstance(v, SDict):
            return 'dict'
        return type(v).__name__

    # -- calls
    def call(self, f, args):
        if isinstance(f, Closure):
            return self.execute(f, args)
        if isinstance(f, Builtin):
            return f.fn(args)
        if isinstance(f, SClass):
            o = SObj(f)
            for d in f.defaults:
                self.execute(d, [o], hidden=True)
            init = f.methods.get('init')
            if init is not None:
                self.execute(init, [o] + args)
            elif args:
                raise SofiaError(f"class '{f.name}' has no init; got {len(args)} arguments")
            return [o]
        raise SofiaError(f'cannot call {self.type_of(f)}')

    def run_module(self, mod):
        p = mod.protos['<main>']
        return self.execute(Closure(p, []), [], body=True)

    def execute(self, cl, args, hidden=False, body=False):
        p = cl.proto
        mod = p.module
        slots = self.slots[mod.name]
        regs = [None] * max(p.nregs, 1)
        for i in range(p.nparams):
            regs[i] = args[i] if i < len(args) else None
        if p.rest:
            regs[p.nparams] = SList(args[p.nparams:])
        if not body and not hidden:
            self.depth += 1
        depth = len(self.iter_records), self.depth
        frame_depth = object()
        open_up = {}
        top = None
        pc = 0
        code = p.code

        def R(i):
            if i >= len(regs):
                raise SofiaError(f'{p.name}: register {i} outside the window ({p.nregs})')
            return regs[i]

        def W(i, v):
            if i >= p.nregs:
                raise SofiaError(f'{p.name}: write to register {i} outside the window ({p.nregs})')
            regs[i] = v

        def place(a, c, res):
            nonlocal top
            if c == 0:
                need = a + len(res)
                while len(regs) < need:
                    regs.append(None)
                for i, v in enumerate(res):
                    regs[a + i] = v
                top = a + len(res)
            else:
                for i in range(c - 1):
                    W(a + i, res[i] if i < len(res) else None)

        def close_from(k):
            for idx in sorted(list(open_up)):
                if idx >= k:
                    open_up.pop(idx).close()

        def upval_for(k):
            if k not in open_up:
                open_up[k] = Upval(regs, k)
            return open_up[k]

        def make_closure(child, cls=None):
            ups = []
            for d in child.upvals:
                if d[0] == 'class':
                    u = Upval(None, 0)
                    u.open = False
                    u.value = cls
                    ups.append(u)
                elif d[0] == 'reg':
                    ups.append(upval_for(d[1]))
                else:
                    ups.append(cl.upvals[d[1]])
            return Closure(child, ups)

        def K(o):
            return p.consts[o[1]]

        def pop_records():
            while len(self.iter_records) > depth[0]:
                t, _ = self.iter_records.pop()
                if not isinstance(t, str):
                    t.iterating -= 1

        while True:
            ins = code[pc]
            pc += 1
            op = ins['op']
            o = ins['ops']
            a = o[0][1] if o and o[0][0] == 'r' else None
            if op == 'MOVE':
                W(a, R(o[1][1]))
            elif op == 'LOADK':
                W(a, K(o[1]))
            elif op == 'LOADNIL':
                for i in range(o[1][1]):
                    W(a + i, None)
            elif op == 'LOADBOOL':
                W(a, bool(o[1][1]))
            elif op == 'GETUPVAL':
                W(a, cl.upvals[o[1][1]].get())
            elif op == 'SETUPVAL':
                cl.upvals[o[1][1]].set(R(a))
            elif op == 'GETMOD':
                W(a, slots[mod.slots[o[1][1]]])
            elif op == 'SETMOD':
                slots[mod.slots[o[1][1]]] = R(a)
            elif op == 'GETIMPORT':
                mname, sname = mod.imports[o[1][1]].split('.')
                W(a, self.slots[mname + '.sf'][sname])
            elif op == 'GETBUILTIN':
                W(a, self.builtins[o[1][1]])
            elif op == 'CHKINIT':
                if R(a) is UNINIT:
                    nm = K(o[1])
                    raise SofiaError(f"class '{nm}' used before its declaration" if o[2][1]
                                     else f"'{nm}' used before its declaration")
            elif op in ('ADD', 'SUB', 'MUL', 'DIV', 'MOD', 'IDIV'):
                x, y = R(o[1][1]), R(o[2][1])
                assert isinstance(x, float) and isinstance(y, float), (op, x, y)
                W(a, {'ADD': lambda: x + y, 'SUB': lambda: x - y, 'MUL': lambda: x * y,
                      'DIV': lambda: x / y, 'MOD': lambda: x - math.floor(x / y) * y,
                      'IDIV': lambda: float(math.floor(x / y))}[op]())
            elif op in ('EQ', 'LT', 'LE'):
                x, y = R(o[1][1]), R(o[2][1])
                k = o[3][1]
                if op == 'EQ':
                    r = (x == y) != bool(k)
                else:
                    if k:
                        x, y = y, x
                    r = x < y if op == 'LT' else x <= y
                W(a, r)
            elif op == 'TOSTR':
                W(a, self.to_str(R(o[1][1])))
            elif op == 'CONCAT':
                b, n = o[1][1], o[2][1]
                parts = [R(b + i) for i in range(n)]
                assert all(isinstance(s, str) for s in parts), parts
                W(a, ''.join(parts))
            elif op == 'JMP':
                pc += o[0][1]
            elif op == 'TEST':
                if truthy(R(a)) != bool(o[1][1]):
                    pc += 1
            elif op == 'TESTNIL':
                if (R(a) is None) != bool(o[1][1]):
                    pc += 1
            elif op == 'CLOSE':
                close_from(a)
            elif op == 'FORPREP':
                start, stop, step = R(a), R(a + 1), R(a + 2)
                if (step > 0 and start <= stop) or (step < 0 and start >= stop):
                    W(a + 3, start)
                else:
                    pc += o[1][1]
            elif op == 'FORLOOP':
                W(a, R(a) + R(a + 2))
                cur, stop, step = R(a), R(a + 1), R(a + 2)
                if (step > 0 and cur <= stop) or (step < 0 and cur >= stop):
                    W(a + 3, cur)
                    pc += o[1][1]
            elif op == 'ITERPREP':
                t = R(a)
                n = o[1][1]
                assert isinstance(t, (SList, SDict, str)), t
                self.iter_records.append((t, self.depth))      # every target, strings too
                if not isinstance(t, str):
                    t.iterating += 1
                items = self.items_of(t)
                W(a + 1, 0.0)
                W(a + 2, float(len(items)))
                if not items:
                    pc += o[2][1]
                else:
                    self.fill(t, regs, a, n, 0)
                    W(a + 1, 1.0)
            elif op == 'ITERNEXT':
                t = R(a)
                pos = int(R(a + 1))
                items = self.items_of(t)
                if pos < len(items):
                    self.fill(t, regs, a, o[1][1], pos)
                    W(a + 1, float(pos + 1))
                    pc += o[2][1]
            elif op == 'ITEREND':
                t, _ = self.iter_records.pop()
                assert t is R(a)
                if not isinstance(t, str):
                    t.iterating -= 1
            elif op == 'NEWLIST':
                W(a, SList([]))
            elif op == 'NEWDICT':
                W(a, SDict())
            elif op == 'SETLIST':
                n = o[1][1]
                vals = regs[a + 1:a + 1 + n] if n else regs[a + 1:top]
                R(a).items.extend(vals)
            elif op == 'CLOSURE':
                W(a, make_closure(mod.protos[p.children[o[1][1]]]))
            elif op == 'CLASS':
                cd = mod.classes[p.classes[o[1][1]]]
                parent = None
                if cd.has_parent:
                    parent = R(a + 1)
                    if not isinstance(parent, SClass):
                        raise SofiaError(f"class '{cd.name}': parent is not a class")
                cls = SClass(cd.name, parent)
                cls.layout += cd.fields
                for mname, mp in cd.methods:
                    cls.methods[mname] = make_closure(mod.protos[mp], cls)
                if cd.default_proto:
                    cls.defaults.append(make_closure(mod.protos[cd.default_proto], cls))
                W(a, cls)
            elif op == 'GETINDEX':
                t, k = R(o[1][1]), R(o[2][1])
                W(a, t.items[int(k)] if isinstance(t, SList) else t.d[k])
            elif op == 'SETINDEX':
                t, k, v = R(a), R(o[1][1]), R(o[2][1])
                if isinstance(t, SList):
                    t.items[int(k)] = v
                else:
                    t.d[k] = v
            elif op == 'GETFIELD':
                t = R(o[1][1])
                name = p.fields[o[2][1]]
                if isinstance(t, SObj):
                    W(a, t.slots[t.cls.layout.index(name)])
                else:
                    W(a, t.d[name])
            elif op == 'GETSLOT':
                W(a, R(o[1][1]).slots[o[2][1]])
            elif op == 'SETSLOT':
                R(a).slots[o[1][1]] = R(o[2][1])
            elif op == 'CALL':
                b, c = o[1][1], o[2][1]
                f = R(a)
                args = regs[a + 1:a + b] if b else regs[a + 1:top]
                place(a, c, self.call(f, args))
            elif op == 'GETMETHOD':
                recv = R(o[1][1])            # read first: B may equal A
                name = p.fields[o[2][1]]
                if isinstance(recv, SObj):
                    if name in recv.cls.layout:
                        W(a, recv.slots[recv.cls.layout.index(name)])
                        W(a + 1, NOSELF)
                    elif name in recv.cls.methods:
                        W(a, recv.cls.methods[name])
                        W(a + 1, recv)
                    else:
                        raise SofiaError(f"field '{name}' not found in {recv.cls.name} obj")
                else:
                    W(a, recv.d[name])
                    W(a + 1, NOSELF)
            elif op == 'GETCOLON':
                recv = R(o[1][1])
                name = K(o[2])
                W(a + 1, recv)
                W(a, self.colon[(self.type_of(recv), name)])
            elif op == 'GETSUPER':
                cls = R(a)
                W(a, cls.parent.methods[K(o[1])])
            elif op == 'CALLM':
                b, c = o[1][1], o[2][1]
                f = R(a)
                if R(a + 1) is NOSELF:
                    args = regs[a + 2:a + b] if b else regs[a + 2:top]
                else:
                    args = regs[a + 1:a + b] if b else regs[a + 1:top]
                assert NOSELF not in args
                place(a, c, self.call(f, args))
            elif op == 'RETURN':
                b = o[1][1]
                vals = regs[a:a + b - 1] if b else regs[a:top]
                close_from(0)
                pop_records()
                if not body and not hidden:
                    self.depth -= 1
                return list(vals)
            else:
                raise NotImplementedError(op)

    def items_of(self, t):
        if isinstance(t, str):
            return list(t)
        return t.items if isinstance(t, SList) else list(t.d)

    def fill(self, t, regs, a, n, pos):
        if isinstance(t, (SList, str)):
            items = self.items_of(t)
            if n == 1:
                regs[a + 3] = items[pos]
            else:
                regs[a + 3] = float(pos)
                regs[a + 4] = items[pos]
        else:
            k = list(t.d)[pos]
            regs[a + 3] = k
            regs[a + 4] = t.d[k]


def run(mods, start):
    byname = {m.name: m for m in mods}
    order = []

    def visit(name):
        if name in order:
            return
        for im in byname[name].imports_mods:
            visit(im + '.sf')
        order.append(name)
    visit(start)
    vm = VM([byname[n] for n in order])
    for n in order:
        vm.run_module(byname[n])
    m = vm.slots[start].get('main')
    if isinstance(m, Closure):
        vm.call(m, [])
    if vm.iter_records or vm.depth:
        vm.out.append(f'!! records {len(vm.iter_records)}, depth {vm.depth} at the end')
    return vm.out


def main(argv):
    path = argv[0]
    mods, runs = parse(path)
    for m in mods:
        assemble(m)
    text = listing(mods)
    if '-o' in argv:
        open(argv[argv.index('-o') + 1], 'w', encoding='utf-8').write(text)
    if '-q' not in argv:
        print(text)
    ok = True
    for r in runs:
        try:
            got = run(mods, r['start'])
        except Exception as e:
            got = [f'!! {type(e).__name__}: {e}']
        same = got == r['expect']
        ok &= same
        print(f"== 실행 {r['start']}: {'출력 일치' if same else '출력 다름'}")
        if not same:
            for g, w in zip(got + [''] * 20, r['expect'] + [''] * 20):
                if g or w:
                    print(f"   {'  ' if g == w else '!!'} got {g!r:40} want {w!r}")
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
