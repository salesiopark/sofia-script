"""Bytecode compiler (바이트코드.md 2.1): a checked AST -> function prototypes.

The front end (lexer, parser, checker) is the reference interpreter's. The checker has bound every
name to a Decl; this file only allocates registers and emits the instructions of 바이트코드.md 2.0.
"""

from sofia import ast as A

from .encode import COLON_ID, MAX_BX, MAX_SJ, MAX_C, encode, decode

ARITH = {'+': 'ADD', '-': 'SUB', '*': 'MUL', '/': 'DIV', '//': 'IDIV', '%': 'MOD'}
KARITH = {'ADD': 'ADDK', 'SUB': 'SUBK', 'MUL': 'MULK', 'DIV': 'DIVK', 'IDIV': 'IDIVK', 'MOD': 'MODK'}   # 9.3
KCMP = {'==': ('EQK', 0), '~=': ('EQK', 1), '<': ('LTK', 0), '<=': ('LEK', 0), '>': ('LTK', 1), '>=': ('LEK', 1)}
SLOT_KINDS = ('let', 'const', 'func', 'class')

# 바이트코드.md 4.3 limits, 명세 8.7 messages
MAX_LOCALS = 200
MAX_REGS = 250
MAX_UPVALS = 255
MAX_FIELDS = MAX_C + 1               # field sites per function (C operand)
MAX_TABLE = MAX_BX + 1               # constants, inner functions, classes; module slots, imports, symbols
SETLIST_BATCH = 50
MSG_LOCALS = f'too many local variables (limit {MAX_LOCALS}); split the function'
MSG_REGS = 'expression is too complex; split it into smaller statements'
MSG_UPVALS = f'function uses too many outer locals (limit {MAX_UPVALS}); pass some of them as arguments'
MSG_FIELDS = f'function uses too many different field names (limit {MAX_FIELDS}); split the function'
MSG_LOOP = 'loop body is too long; move part of it into a function'
MSG_FUNC = 'function is too large; split it'
MSG_FILE = 'file is too large; split it'
FORWARD = ('FORPREP', 'ITERPREP1', 'ITERPREP2')     # Bx forward to the exit


def is_multi(e):
    return isinstance(e, (A.Call, A.ColonCall, A.SuperCall))


class CompileBug(Exception):
    pass


class CompileLimit(Exception):
    """A limit of 바이트코드.md 4.3 was crossed: a compile error with a line (명세 8.7)."""

    def __init__(self, line, msg):
        super().__init__(msg)
        self.line = line
        self.msg = msg


# ---------------------------------------------------------------- prototypes


class Proto:
    def __init__(self, module, name, display, line):
        self.module = module        # interpreter Module (file name, slots, symbols, imports)
        self.name = name            # traceback name: None = main chunk, 'f', '<main.sf:3>'
        self.display = display      # listing name: '<main>', 'f', '<람다 3>', 'Unit.hit', 'Unit.<기본값>'
        self.line = line
        self.nparams = 0            # register parameters, self included for methods
        self.rest = False
        self.is_method = False
        self.hidden = False         # field-default function (1.9)
        self.code = []              # [op, a, b, c, d]
        self.lines = []
        self.diag = []              # 2.3: what messages need (the prototype keeps AST nodes)
        self.consts = []
        self.kindex = {}
        self.findex = {}
        self.upvals = []            # ('reg', k, name) | ('up', k, name) | ('class', 0, '')
        self.fields = []            # field sites F(x): names
        self.protos = []
        self.classes = []
        self.nregs = 0


class ClassDesc:
    def __init__(self, node, fields, methods, default_protos):
        self.node = node
        self.name = node.name
        self.info = node.info
        self.has_parent = node.parent is not None
        self.fields = fields                    # own fields: [(name, has_default)]
        self.methods = methods                  # [(name, proto index)]
        self.default_protos = default_protos    # proto indices, run in order (usually one)


class ImportEntry:
    def __init__(self, module, key, label):
        self.module = module        # interpreter Module
        self.key = key              # export Decl (Sofia module) or name (host / standard module)
        self.label = label          # 'geom.dist'


class Diag:
    __slots__ = ('node', 'fnode', 'recv', 'name', 'cls')

    def __init__(self, node=None, fnode=None, recv=None, name=None, cls=False):
        self.node = node            # the AST node whose line and source the message uses
        self.fnode = fnode          # call: the function expression (local / field description)
        self.recv = recv            # colon call: receiver source text
        self.name = name            # colon call: shown name; CHKINIT, LOCK, CHKCONST: the declared name
        self.cls = cls              # CHKINIT: the name is a class


# ---------------------------------------------------------------- analysis


class Loop:
    def __init__(self, node):
        self.node = node
        self.has_capture = False


class Analysis:
    """One walk over a module before code generation (decides what code generation cannot see yet).

    - captured: locals read or written by a function other than their owner (CLOSE at block ends)
    - chk: Name nodes whose read needs CHKINIT (a let/const read inside a hoisted func, 1.7)
    - chkw: Name nodes assigned to in the same place: the old value is read for a CHKINIT first (명세 4.4)
    - needs_uninit: block-level let/const that such a read or assignment can see (LOADUNINIT at block entry)
    - loop capture: a loop declares a local that is captured (CLOSE at the turn end, before break)
    """

    def __init__(self):
        self.owner = {}
        self.captured = set()
        self.chk = set()
        self.chkw = set()
        self.needs_uninit = set()
        self.early_init = set()
        self.decl_loops = {}
        self.loops = {}           # id(loop node) -> Loop
        self.funcs = []           # stack of (key, hoisted)
        self.loop_stack = []

    def compute_early_init(self, module_block):
        """Top-level declarations provably initialized before any user code can run or a runtime error
        can abort the module body (used to skip redundant CHKINIT without changing semantics)."""
        early = self.early_init
        early_num = set()

        def is_num(e):
            while isinstance(e, A.Paren):
                e = e.expr
            if isinstance(e, A.Number):
                return True
            if isinstance(e, A.Name):
                return e.decl in early_num
            if isinstance(e, A.UnOp):
                return e.op == '-' and is_num(e.operand)
            if isinstance(e, A.BinOp):
                return e.op in ('+', '-', '*') and is_num(e.left) and is_num(e.right)
            return False

        def is_pure(e):
            while isinstance(e, A.Paren):
                e = e.expr
            if isinstance(e, (A.Nil, A.TrueLit, A.FalseLit, A.Number, A.String, A.Func)):
                return True
            if isinstance(e, A.Name):
                return e.decl in early
            if isinstance(e, A.UnOp):
                return (e.op == 'not' and is_pure(e.operand)) or (e.op == '-' and is_num(e.operand))
            if isinstance(e, A.BinOp):
                return e.op in ('+', '-', '*') and is_num(e.left) and is_num(e.right)
            if isinstance(e, A.ListLit):
                return all(is_pure(x) for x in e.items)
            if isinstance(e, A.DictLit):
                return (all(isinstance(k, str) for k in e.keys)
                        and len(e.keys) == len(set(e.keys))
                        and all(is_pure(v) for v in e.values))
            return False

        for st in module_block.stats:
            t = type(st)
            if t is A.Import or t is A.FuncDecl:
                continue
            if t is A.ClassDecl:
                if st.parent is None or (isinstance(st.parent, A.Name)
                                         and st.parent.decl in early and st.parent.decl.kind == 'class'):
                    early.add(st.decl)
                    continue
                break
            if t is A.Local:
                if all(is_pure(x) for x in st.exprs):
                    if (len(st.decls) == 1 and len(st.exprs) == 1
                            and st.decls[0] is not None and st.decls[0].kind == 'const'
                            and is_num(st.exprs[0])):
                        early_num.add(st.decls[0])
                    early.update(d for d in st.decls if d is not None)
                    continue
                break
            break

    def run(self, module_block):
        self.compute_early_init(module_block)
        self.funcs.append(('module', False))
        self.block(module_block)
        self.funcs.pop()
        for d in self.captured:
            for lp in self.decl_loops.get(d, ()):
                lp.has_capture = True

    def declare(self, d):
        if d is None:
            return
        self.owner[d] = self.funcs[-1][0]
        self.decl_loops[d] = list(self.loop_stack)

    def ref(self, d, node, read):
        if d is None:
            return
        marks = self.chk if read else self.chkw
        if d.scope is not None and d.scope.kind == 'module':
            if d.kind in ('let', 'const') and d not in self.early_init and any(h for _, h in self.funcs[1:]):
                marks.add(id(node))
            return
        own = self.owner.get(d)
        if own is None:
            return
        if own is not self.funcs[-1][0]:
            self.captured.add(d)
        if d.kind in ('let', 'const'):
            for key, hoisted in reversed(self.funcs):
                if key is own:
                    break
                if hoisted:
                    marks.add(id(node))
                    self.needs_uninit.add(d)
                    break

    def block(self, b):
        for st in b.stats:
            if isinstance(st, A.FuncDecl):
                self.declare(st.decl)
            elif isinstance(st, A.ClassDecl):
                self.declare(st.decl)
        for st in b.stats:
            self.stat(st)

    def stat(self, st):
        t = type(st)
        if t is A.Local:
            for e in st.exprs:
                self.expr(e)
            for d in st.decls:
                self.declare(d)
        elif t is A.Assign:
            for x in st.targets:
                self.target(x, read=False)
            for e in st.exprs:
                self.expr(e)
        elif t is A.CompoundAssign:
            self.target(st.target, read=True)
            self.expr(st.expr)
        elif t is A.CallStat:
            self.expr(st.call)
        elif t is A.Do:
            self.block(st.block)
        elif t is A.While:
            self.expr(st.cond)
            self.loop(st, lambda: self.block(st.block))
        elif t is A.If:
            for c in st.conds:
                self.expr(c)
            for b in st.blocks:
                self.block(b)
            if st.orelse is not None:
                self.block(st.orelse)
        elif t is A.NumFor:
            self.expr(st.start)
            self.expr(st.stop)
            if st.step is not None:
                self.expr(st.step)

            def body():
                self.declare(st.decl)
                self.block(st.block)
            self.loop(st, body)
        elif t is A.ForIn:
            self.expr(st.expr)

            def body():
                for d in st.decls:
                    self.declare(d)
                self.block(st.block)
            self.loop(st, body)
        elif t is A.FuncDecl:
            self.func(st.func, hoisted=True)
        elif t is A.ClassDecl:
            if st.parent is not None:
                self.expr(st.parent)
            self.funcs.append((st, False))           # the field-default function
            saved, self.loop_stack = self.loop_stack, []
            for f in st.fields:
                for e in f.exprs:
                    self.expr(e)
            self.loop_stack = saved
            self.funcs.pop()
            for m in st.methods:
                self.func(m, hoisted=False)
        elif t is A.Return:
            for e in st.exprs:
                self.expr(e)
        elif t in (A.Break, A.Continue, A.Import):
            pass
        else:
            raise CompileBug(f'statement {t.__name__}')

    def loop(self, node, body):
        lp = Loop(node)
        self.loops[id(node)] = lp
        self.loop_stack.append(lp)
        body()
        self.loop_stack.pop()

    def target(self, t, read):
        if isinstance(t, A.Paren):
            t = t.expr
        if isinstance(t, A.Name):
            self.ref(t.decl, t, read)
        elif isinstance(t, A.Field):
            self.expr(t.obj)
        elif isinstance(t, A.Index):
            self.expr(t.obj)
            self.expr(t.key)
        else:
            self.expr(t)

    def func(self, f, hoisted):
        self.funcs.append((f, hoisted))
        saved, self.loop_stack = self.loop_stack, []
        if f.self_decl is not None:
            self.declare(f.self_decl)
        for d in f.param_decls:
            self.declare(d)
        if f.vararg_decl is not None:
            self.declare(f.vararg_decl)
        for dflt in f.defaults:
            if dflt is not None:
                self.expr(dflt)
        self.block(f.body)
        self.loop_stack = saved
        self.funcs.pop()

    def expr(self, e):
        if e is None or isinstance(e, str):
            return
        t = type(e)
        if t is A.Name:
            self.ref(e.decl, e, True)
        elif t is A.Self:
            self.ref(e.decl, e, True)
        elif t is A.SuperCall:
            self.ref(e.self_decl, e, True)
            for a in e.args:
                self.expr(a)
        elif t is A.Func:
            self.func(e, hoisted=False)
        elif t is A.DictLit:
            for k, v in zip(e.keys, e.values):
                if not isinstance(k, str):
                    self.expr(k)
                self.expr(v)
        else:
            for name in e.fields:
                v = getattr(e, name)
                if isinstance(v, A.Node):
                    self.expr(v)
                elif isinstance(v, list):
                    for x in v:
                        if isinstance(x, A.Node):
                            self.expr(x)


# ---------------------------------------------------------------- code generation


class LoopCtx:
    def __init__(self, kind, base, has_capture):
        self.kind = kind
        self.base = base            # first register of the loop's locals (CLOSE on break)
        self.has_capture = has_capture
        self.breaks = []
        self.conts = []


class FuncState:
    def __init__(self, parent, proto):
        self.parent = parent
        self.proto = proto
        self.locals = {}
        self.upmap = {}
        self.nactive = 0
        self.freereg = 0
        self.loops = []
        self.blocks = []
        self.init_classes = set()
        self.self_decl = None
        self.class_info = None
        self.user_upvals = 0


class Compiler:
    def __init__(self, mod):
        self.mod = mod
        self.src = mod.src
        self.an = Analysis()
        self.fs = None
        self.last_line = 1
        self.cur_line = 1                 # the source line being compiled (limit errors, 4.3)
        self.symindex = {}
        self.impindex = {}

    # ---------- module ----------
    def compile_module(self):
        mod = self.mod
        mod.slot_names = []
        mod.slot_index = {}
        for d in mod.ast.decls:
            if d.kind in SLOT_KINDS:
                self.slot(d)
        mod.symbols = []
        mod.symvals = []
        mod.imports = []
        self.an.run(mod.ast)
        proto = Proto(mod, None, '<main>', 1)
        self.fs = FuncState(None, proto)
        self.fs.blocks.append([])
        self.block(mod.ast, module_level=True)
        src = self.src or ''
        self.emit('RETURN', 0, 1, line=max(1, src.count('\n') + (0 if src.endswith('\n') else 1)))
        for table in (mod.slot_names, mod.imports, mod.symbols):
            if len(table) > MAX_TABLE:
                raise CompileLimit(self.last_line, MSG_FILE)
        self.words(proto)
        mod.proto = proto
        return proto

    def words(self, p):
        """4장: every instruction goes through its 32-bit word; the VM runs what decoding gives back."""
        p.words = [encode(ins) for ins in p.code]
        p.code = [decode(w) for w in p.words]
        for child in p.protos:
            self.words(child)

    def slot(self, d):
        mod = self.mod
        if d not in mod.slot_index:
            if len(mod.slot_names) >= MAX_TABLE:
                raise CompileLimit(d.line or self.last_line, MSG_FILE)
            mod.slot_index[d] = len(mod.slot_names)
            mod.slot_names.append(d.name)
        return mod.slot_index[d]

    def symbol(self, name, value):
        mod = self.mod
        i = self.symindex.get(name)
        if i is None:
            if len(mod.symbols) >= MAX_TABLE:
                raise CompileLimit(self.cur_line, MSG_FILE)
            mod.symbols.append(name)
            mod.symvals.append(value)
            i = self.symindex[name] = len(mod.symbols) - 1
        return i

    def import_entry(self, target, key, label):
        ident = (id(target), key if isinstance(key, str) else id(key))   # host exports are names (Codex 검토 5)
        i = self.impindex.get(ident)
        if i is not None:
            return i
        if len(self.mod.imports) >= MAX_TABLE:
            raise CompileLimit(self.cur_line, MSG_FILE)
        self.mod.imports.append(ImportEntry(target, key, label))
        i = self.impindex[ident] = len(self.mod.imports) - 1
        return i

    # ---------- emitting ----------
    def emit(self, op, *args, line=None, diag=None):
        p = self.fs.proto
        if line is None:
            line = self.last_line
        else:
            self.last_line = line
        p.code.append([op, *args])
        p.lines.append(line)
        p.diag.append(diag)
        return len(p.code) - 1

    def here(self):
        return len(self.fs.proto.code)

    def patch(self, idx, target=None):
        """JMP: signed distance from the next instruction. FORPREP, ITERPREP*: forward distance (Bx)."""
        p = self.fs.proto
        if target is None:
            target = len(p.code)
        ins = p.code[idx]
        d = target - (idx + 1)
        if ins[0] == 'JMP':
            if abs(d) > MAX_SJ:
                raise CompileLimit(p.lines[idx], MSG_FUNC)
            ins[1] = d
        else:
            if not 0 <= d <= MAX_BX:
                raise CompileLimit(p.lines[idx], MSG_LOOP)
            ins[2] = d

    def back(self, op, a, body, line):
        """FORLOOP, ITERNEXT: Bx back to the loop body."""
        d = self.here() + 1 - body
        if d > MAX_BX:
            raise CompileLimit(line, MSG_LOOP)
        self.emit(op, a, d, line=line)

    def jump_back(self, target, line):
        d = target - (self.here() + 1)
        if abs(d) > MAX_SJ:
            raise CompileLimit(line, MSG_FUNC)
        self.emit('JMP', d, line=line)

    def const(self, v):
        p = self.fs.proto
        key = (type(v), repr(v))          # repr keeps 0.0 and -0.0 apart
        i = p.kindex.get(key)
        if i is not None:
            return i
        if len(p.consts) >= MAX_TABLE:
            raise CompileLimit(self.cur_line, MSG_FUNC)
        p.consts.append(v)
        p.kindex[key] = len(p.consts) - 1
        return len(p.consts) - 1

    def field_site(self, name):
        p = self.fs.proto
        i = p.findex.get(name)
        if i is None:
            if len(p.fields) >= MAX_FIELDS:
                raise CompileLimit(self.cur_line, MSG_FIELDS)
            p.fields.append(name)
            i = p.findex[name] = len(p.fields) - 1
        return i

    def alloc(self, n=1):
        r = self.fs.freereg
        self.grow(r + n)
        return r

    def grow(self, top):
        """Every register window ends here: temporaries, call results, LOADNIL (4.3 register limit)."""
        fs = self.fs
        fs.freereg = top
        if top > fs.proto.nregs:
            if top > MAX_REGS:
                raise CompileLimit(self.cur_line, MSG_REGS)
            fs.proto.nregs = top

    def add_local(self, fs, d, r, line=None):
        """A named local gets register r (parameters, self, for names, let, const, func, class)."""
        fs.locals[d] = r
        if len(fs.locals) > MAX_LOCALS:
            raise CompileLimit(line or d.line or self.last_line, MSG_LOCALS)

    def add_child(self, table, item, line=None):
        """line: where the thing is declared (4.3: the place in the source that went past the limit, not
        the last line compiled, which is the end of an inner function's body)."""
        if len(table) >= MAX_TABLE:
            raise CompileLimit(line or self.cur_line, MSG_FUNC)
        table.append(item)
        return len(table) - 1

    def src_of(self, node):
        if node is None or node.pos is None:
            return 'x'
        t = self.src[node.pos:node.end]
        return t if len(t) <= 40 else 'x'

    # ---------- names ----------
    def resolve(self, d):
        k = d.kind
        if k == 'builtin':
            return 'builtin', self.symbol(d.name, d.value)
        if k == 'import_name':
            key = d.export
            return 'import', self.import_entry(d.module, key, f'{d.module.name}.{key if isinstance(key, str) else key.name}')
        if d.scope is not None and d.scope.kind == 'module' and k in SLOT_KINDS:
            return 'mod', self.slot(d)
        return self.find_local(self.fs, d)

    def find_local(self, fs, d):
        if d in fs.locals:
            return 'reg', fs.locals[d]
        if d in fs.upmap:
            return 'up', fs.upmap[d]
        if fs.parent is None:
            raise CompileBug(f'unbound name {d.name} ({d.kind})')
        kind, idx = self.find_local(fs.parent, d)
        if d.kind != 'classref':           # the defined class (super) is hidden: 255 user upvalues + 1 (4.3)
            if fs.user_upvals >= MAX_UPVALS:
                raise CompileLimit(self.cur_line, MSG_UPVALS)
            fs.user_upvals += 1
        fs.proto.upvals.append(('reg' if kind == 'reg' else 'up', idx, d.name))
        fs.upmap[d] = len(fs.proto.upvals) - 1
        return 'up', fs.upmap[d]

    def class_needs_check(self, d, kind):
        if kind == 'mod' and d in self.an.early_init:
            return False
        return not (kind in ('reg', 'mod') and d in self.fs.init_classes)

    def local_reg(self, e):
        """A register that already holds e's value and that nothing evaluated after it can change."""
        if isinstance(e, A.Name) and e.decl is not None:
            d = e.decl
            fs = self.fs
            if d in fs.locals and d not in self.an.captured and id(e) not in self.an.chk \
                    and not (d.kind == 'class' and d not in fs.init_classes):
                return fs.locals[d]
        if isinstance(e, A.Self) and e.decl is not None and self.fs.locals.get(e.decl) == 0:
            return 0
        return None

    def expr_any(self, e):
        r = self.local_reg(e)
        if r is not None:
            return r
        t = self.alloc()
        self.expr(e, t)
        return t

    def fresh(self, dst):
        """dst is the newest temporary: not a live local (x = 10 - x must not write x early)."""
        return dst == self.fs.freereg - 1 and dst >= self.fs.nactive

    def first_operand(self, e, dst):
        """The first operand of an instruction that writes dst: computed in dst itself when dst is the
        newest temporary (nothing else reads it), as a hand translation would (3단계 목록)."""
        r = self.local_reg(e)
        if r is not None:
            return r
        if self.fresh(dst):
            self.expr(e, dst)
            return dst
        return self.expr_any(e)

    def keep(self, e, written=()):
        """Containers and keys of assignment targets: copied unless nothing can change them before the store
        (2.1.3): the right-hand side cannot (uncaptured local, self) and no name target to the left writes it."""
        r = self.local_reg(e)
        if r is not None and r not in written:
            return r
        t = self.alloc()
        self.expr(e, t)
        return t

    def store_name(self, kind, idx, r, line):
        if kind == 'reg':
            if idx != r:
                self.emit('MOVE', idx, r, line=line)
        elif kind == 'up':
            self.emit('SETUPVAL', r, idx, line=line)
        elif kind == 'mod':
            self.emit('SETMOD', r, idx, line=line)
        else:
            raise CompileBug(f'store to {kind}')

    # ---------- blocks ----------
    def block(self, blk, module_level=False):
        fs = self.fs
        save = fs.nactive
        if fs.freereg != fs.nactive:
            raise CompileBug('temporaries alive at a block start')
        decls = [d for d in (getattr(blk, 'decls', None) or []) if d.kind in SLOT_KINDS]
        fs.blocks.append([])
        reserved = []
        if not module_level:
            for d in decls:
                if d.kind in ('func', 'class') or d in self.an.needs_uninit or d in self.an.captured:
                    r = self.alloc()
                    fs.nactive = fs.freereg
                    self.add_local(fs, d, r)
                    fs.blocks[-1].append(d)
                    reserved.append(d)
        # 2.1.1: the block's func declarations first, in declaration order
        for st in blk.stats:
            if isinstance(st, A.FuncDecl):
                p = self.function(st.func, hoisted=True)
                if module_level:
                    t = self.alloc()
                    self.emit('CLOSURE', t, p, line=st.line)
                    self.emit('SETMOD', t, self.slot(st.decl), line=st.line)
                    fs.freereg = fs.nactive
                else:
                    self.emit('CLOSURE', fs.locals[st.decl], p, line=st.line)
        for d in reserved:
            if d.kind == 'class' or d in self.an.needs_uninit:
                self.emit('LOADUNINIT', fs.locals[d], line=d.line)
        for st in blk.stats:
            self.stat(st)
        mine = fs.blocks.pop()
        if not module_level:
            if any(d in self.an.captured for d in mine) and not self.ends_with_jump(blk):
                self.emit('CLOSE', save)
            for d in mine:
                fs.locals.pop(d, None)
                fs.init_classes.discard(d)
        fs.nactive = save
        fs.freereg = save

    @staticmethod
    def ends_with_jump(b):
        return bool(b.stats) and isinstance(b.stats[-1], (A.Return, A.Break, A.Continue))

    # ---------- statements ----------
    def stat(self, st):
        self.last_line = st.line
        self.cur_line = st.line
        getattr(self, 's_' + type(st).__name__)(st)
        self.fs.freereg = self.fs.nactive

    def s_Import(self, st):
        pass

    def s_FuncDecl(self, st):
        pass                        # made at block entry (2.1.1)

    def s_Local(self, st):
        fs = self.fs
        n = len(st.decls)
        base = fs.freereg
        self.explist(st.exprs, base, n)
        if fs.freereg < base + n:
            self.alloc(base + n - fs.freereg)
        if st.const:
            m = len(st.exprs)
            for i, d in enumerate(st.decls):
                if i < m:
                    e = st.exprs[i]
                    if i < len(st.lit) and st.lit[i]:
                        self.emit('LOCK', base + i, line=st.line, diag=Diag(st, name=d.name))
                    elif not self.simple_value(e):
                        self.emit('CHKCONST', base + i, line=st.line, diag=Diag(st, name=d.name))
                elif m and is_multi(st.exprs[-1]):
                    self.emit('CHKCONST', base + i, line=st.line, diag=Diag(st, name=d.name))
        module_level = n and st.decls[0].scope is not None and st.decls[0].scope.kind == 'module'
        if module_level:
            for i, d in enumerate(st.decls):
                self.emit('SETMOD', base + i, self.slot(d), line=st.line)
            return
        top = fs.nactive                        # (== base: a statement starts with no temporaries)
        for i, d in enumerate(st.decls):
            if d in fs.locals:                  # reserved at block entry (read by a hoisted func)
                self.emit('MOVE', fs.locals[d], base + i, line=st.line)
            else:
                if top != base + i:             # close the gap a reserved name's value left below: without
                    self.emit('MOVE', top, base + i, line=st.line)      # this the register stayed unused
                self.add_local(fs, d, top, st.line)                    # until the block ended
                fs.blocks[-1].append(d)
                top += 1
        fs.nactive = top
        fs.freereg = top

    def simple_value(self, e):
        """Values that can never be a list, dict or obj (2.1.2: no CHKCONST)."""
        while isinstance(e, A.Paren):
            e = e.expr
        if isinstance(e, (A.Number, A.String, A.Interp, A.TrueLit, A.FalseLit, A.Nil, A.Func)):
            return True
        if isinstance(e, (A.BinOp, A.Chain)):
            return True
        if isinstance(e, A.UnOp):
            return True
        return False

    def explist(self, exprs, base, want):
        """Values of exprs, left to right, into base..; `want` values (-1: all, the last call open).
        Returns the count placed when want == -1 and nothing is open, else None."""
        fs = self.fs
        m = len(exprs)
        for i, e in enumerate(exprs):
            r = base + i
            self.cur_line = e.line
            if fs.freereg != r:
                if fs.freereg > r:
                    raise CompileBug('explist registers')
                self.alloc(r - fs.freereg)
            if i == m - 1 and is_multi(e):
                k = -1 if want < 0 else max(want - i, 0)
                self.call(e, r, k)
                if want < 0:
                    return None
                self.grow(max(fs.freereg, base + want))
                return None
            self.alloc()
            self.expr(e, r)
            fs.freereg = r + 1
        if want >= 0 and m < want:
            if fs.freereg != base + m:
                self.alloc(base + m - fs.freereg)
            self.emit('LOADNIL', base + m, want - m)
            self.alloc(want - m)
        return m

    def s_Assign(self, st):
        fs = self.fs
        targets = [t.expr if isinstance(t, A.Paren) else t for t in st.targets]
        if len(targets) == 1 and len(st.exprs) == 1 and isinstance(targets[0], A.Name):
            t = targets[0]
            kind, idx = self.resolve(t.decl)
            e = st.exprs[0]
            if kind == 'reg' and self.writes_once(e):
                self.expr(e, idx)
            else:
                r = self.alloc()
                self.expr(e, r)
                self.check_write(t, kind, idx)
                self.store_name(kind, idx, r, st.line)
            return
        refs = []
        written = set()                     # registers stored by name targets to the left (stored first)
        for t in targets:
            self.cur_line = t.line
            if isinstance(t, A.Name):
                kind, idx = self.resolve(t.decl)
                refs.append(('name', (kind, idx), t))
                if kind == 'reg':
                    written.add(idx)
            elif isinstance(t, A.Field):
                o = self.keep(t.obj, written)
                s = self.self_slot(t)
                refs.append(('slot', o, s, t) if s is not None else ('field', o, self.field_site(t.name), t))
            elif isinstance(t, A.Index):
                o = self.keep(t.obj, written)
                k = self.keep(t.key, written)
                refs.append(('index', o, k, t))
            else:
                raise CompileBug('assignment target')
        base = fs.freereg
        if len(refs) == 1 and len(st.exprs) == 1 and not is_multi(st.exprs[0]):
            vals = [self.expr_any(st.exprs[0])]
        else:
            self.explist(st.exprs, base, len(targets))
            vals = [base + i for i in range(len(refs))]
        for i, ref in enumerate(refs):
            v = vals[i]
            if ref[0] == 'name':
                kind, idx = ref[1]
                self.check_write(ref[2], kind, idx)
                self.store_name(kind, idx, v, st.line)
            elif ref[0] == 'slot':
                self.emit('SETSLOT', ref[1], ref[2], v, line=ref[3].line, diag=Diag(ref[3]))
            elif ref[0] == 'field':
                self.emit('SETFIELD', ref[1], ref[2], v, line=ref[3].line, diag=Diag(ref[3]))
            else:
                self.emit('SETINDEX', ref[1], ref[2], v, line=ref[3].line, diag=Diag(ref[3]))

    @staticmethod
    def writes_once(e):
        while isinstance(e, A.Paren):
            e = e.expr
        return not isinstance(e, (A.And, A.Or, A.Chain, A.IfExpr, A.ListLit, A.DictLit))

    def self_slot(self, field):
        """Slot index of self.name when the method's class layout is fixed (1.9), else None."""
        if not isinstance(field.obj, A.Self) or field.obj.decl is None:
            return None
        fs = self.fs
        while fs is not None and fs.self_decl is not field.obj.decl:
            fs = fs.parent
        if fs is None or fs.class_info is None or not fs.class_info.fully_known():
            return None
        slot = fs.class_info.field_slots().get(field.name)
        if slot is None or slot > MAX_C:
            return None                     # past slot 255: by name (GETFIELD), 4.3
        return slot

    def s_CompoundAssign(self, st):
        t = st.target
        if isinstance(t, A.Paren):
            t = t.expr
        op = ARITH[st.op]
        if isinstance(t, A.Name):
            d = t.decl
            kind, idx = self.resolve(d)
            if kind == 'reg':
                if d in self.an.captured:
                    c = self.alloc()
                    self.emit('MOVE', c, idx, line=st.line)
                else:
                    c = idx
                self.check_read(t, d, kind, c)
                self.arith_into(op, idx, c, st.expr, st.line, Diag(st))
                return
            c = self.alloc()
            self.load_name(kind, idx, c, t.line)
            self.check_read(t, d, kind, c)
            self.arith_into(op, c, c, st.expr, st.line, Diag(st))
            self.store_name(kind, idx, c, st.line)
            return
        if isinstance(t, A.Field):
            o = self.keep(t.obj)
            s = self.self_slot(t)
            c = self.alloc()
            if s is not None:
                self.emit('GETSLOT', c, o, s, line=t.line)
            else:
                f = self.field_site(t.name)
                self.emit('GETFIELD', c, o, f, line=t.line, diag=Diag(t))
            self.arith_into(op, c, c, st.expr, st.line, Diag(st))
            if s is not None:
                self.emit('SETSLOT', o, s, c, line=t.line)
            else:
                self.emit('SETFIELD', o, f, c, line=t.line, diag=Diag(t))
            return
        if isinstance(t, A.Index):
            o = self.keep(t.obj)
            k = self.keep(t.key)
            c = self.alloc()
            self.emit('GETINDEX', c, o, k, line=t.line, diag=Diag(t))
            self.arith_into(op, c, c, st.expr, st.line, Diag(st))
            self.emit('SETINDEX', o, k, c, line=t.line, diag=Diag(t))
            return
        raise CompileBug('compound target')

    def load_name(self, kind, idx, dst, line):
        op = {'reg': 'MOVE', 'up': 'GETUPVAL', 'mod': 'GETMOD', 'builtin': 'GETBUILTIN', 'import': 'GETIMPORT'}[kind]
        if kind == 'reg' and idx == dst:
            return
        self.emit(op, dst, idx, line=line)

    def check_read(self, node, d, kind, r):
        if d.kind == 'class':
            if self.class_needs_check(d, kind):
                self.emit('CHKINIT', r, line=node.line, diag=Diag(node, name=d.name, cls=True))
        elif id(node) in self.an.chk:
            self.emit('CHKINIT', r, line=node.line, diag=Diag(node, name=d.name))

    def check_write(self, node, kind, idx):
        """명세 4.4: an assignment before the declaration ran is the same error as a read (a hoisted function
        called early). The store does not look at what it replaces, so the old value is read into a
        temporary for CHKINIT, after the right-hand side as in the reference."""
        if id(node) in self.an.chkw:
            t = self.alloc()
            self.load_name(kind, idx, t, node.line)
            self.emit('CHKINIT', t, line=node.line, diag=Diag(node, name=node.decl.name))
            self.fs.freereg = t

    def s_CallStat(self, st):
        self.call(st.call, self.fs.freereg, 0)

    def s_Do(self, st):
        self.block(st.block)

    def s_If(self, st):
        fs = self.fs
        ends = []
        n = len(st.conds)
        for i, (c, b) in enumerate(zip(st.conds, st.blocks)):
            r = self.expr_any(c)
            self.emit('TEST', r, 0, line=c.line)
            j = self.emit('JMP', 0, line=c.line)
            fs.freereg = fs.nactive
            self.block(b)
            more = i < n - 1 or st.orelse is not None
            if more and not self.ends_with_jump(b):
                ends.append(self.emit('JMP', 0))
            self.patch(j)
        if st.orelse is not None:
            self.block(st.orelse)
        for j in ends:
            self.patch(j)

    def s_While(self, st):
        fs = self.fs
        top = self.here()
        r = self.expr_any(st.cond)
        self.emit('TEST', r, 0, line=st.line)
        jexit = self.emit('JMP', 0, line=st.line)
        fs.freereg = fs.nactive
        ctx = LoopCtx('while', fs.nactive, self.an.loops[id(st)].has_capture)
        fs.loops.append(ctx)
        self.block(st.block)
        self.jump_back(top, st.line)
        fs.loops.pop()
        self.patch(jexit)
        for j in ctx.breaks:
            self.patch(j)

    def s_NumFor(self, st):
        fs = self.fs
        a = self.alloc(3)
        self.expr(st.start, a)
        fs.freereg = a + 3
        self.expr(st.stop, a + 1)
        fs.freereg = a + 3
        if st.step is not None:
            self.expr(st.step, a + 2)
        else:
            self.emit('LOADK', a + 2, self.const(1.0), line=st.line)
        fs.freereg = a + 3
        v = self.alloc()
        fs.nactive = fs.freereg
        self.add_local(fs, st.decl, v, st.line)
        prep = self.emit('FORPREP', a, 0, line=st.line, diag=Diag(st))
        body = self.here()
        ctx = LoopCtx('for', v, self.an.loops[id(st)].has_capture)
        fs.loops.append(ctx)
        self.block(st.block)
        fs.loops.pop()
        for j in ctx.conts:
            self.patch(j)
        if ctx.has_capture:
            self.emit('CLOSE', v, line=st.line)
        self.back('FORLOOP', a, body, st.line)
        self.patch(prep)
        for j in ctx.breaks:
            self.patch(j)
        fs.locals.pop(st.decl, None)
        fs.nactive = a
        fs.freereg = a

    def s_ForIn(self, st):
        fs = self.fs
        a = self.alloc()
        self.expr(st.expr, a)
        fs.freereg = a + 1
        self.alloc(2)
        n = len(st.decls)
        first = self.alloc(2)               # R(A+3) position or key, R(A+4) value; one name is the value
        fs.nactive = fs.freereg
        for i, d in enumerate(st.decls):
            self.add_local(fs, d, first + i + (2 - n), st.line)
        prep = self.emit('ITERPREP1' if n == 1 else 'ITERPREP2', a, 0, line=st.line, diag=Diag(st))
        body = self.here()
        ctx = LoopCtx('for', first, self.an.loops[id(st)].has_capture)
        fs.loops.append(ctx)
        self.block(st.block)
        fs.loops.pop()
        for j in ctx.conts:
            self.patch(j)
        if ctx.has_capture:
            self.emit('CLOSE', first, line=st.line)
        self.back('ITERNEXT', a, body, st.line)
        self.patch(prep)
        for j in ctx.breaks:
            self.patch(j)
        self.emit('ITEREND', a, line=st.line)
        for d in st.decls:
            fs.locals.pop(d, None)
        fs.nactive = a
        fs.freereg = a

    def s_Break(self, st):
        ctx = self.fs.loops[-1]
        if ctx.has_capture:
            self.emit('CLOSE', ctx.base, line=st.line)
        ctx.breaks.append(self.emit('JMP', 0, line=st.line))

    def s_Continue(self, st):
        ctx = self.fs.loops[-1]
        ctx.conts.append(self.emit('JMP', 0, line=st.line))

    def s_Return(self, st):
        fs = self.fs
        ex = st.exprs
        if not ex:
            self.emit('RETURN', 0, 1, line=st.line)
            return
        if len(ex) == 1 and not is_multi(ex[0]):
            r = self.expr_any(ex[0])
            self.emit('RETURN', r, 2, line=st.line)
            return
        base = fs.freereg
        n = self.explist(ex, base, -1)
        self.emit('RETURN', base, 0 if n is None else n + 1, line=st.line)

    def s_ClassDecl(self, st):
        fs = self.fs
        methods = []
        for m in st.methods:
            p = self.function(m, method=True, class_info=st.info, class_name=st.name)
            methods.append((m.name, p))
        own = []
        has_default = False
        for f in st.fields:
            for i, n in enumerate(f.names):
                d = i < self.default_count(f)
                own.append((n, d))
                has_default = has_default or bool(f.exprs)
        dps = self.defaults_functions(st) if has_default else []
        desc = ClassDesc(st, own, methods, dps)
        ci = self.add_child(fs.proto.classes, desc, st.line)
        a = self.alloc(2 if desc.has_parent else 1)
        if desc.has_parent:
            self.expr(st.parent, a + 1)
        self.emit('CLASS', a, ci, line=st.line, diag=Diag(st))
        if st.decl.scope is not None and st.decl.scope.kind == 'module':
            self.emit('SETMOD', a, self.slot(st.decl), line=st.line)
        else:
            self.emit('MOVE', fs.locals[st.decl], a, line=st.line)
        fs.init_classes.add(st.decl)

    # ---------- functions ----------
    def function(self, f, hoisted=False, method=False, class_info=None, class_name=None):
        mod = self.mod
        tb_name = f.name or f'<{mod.file}:{f.line}>'
        if method:
            display = f'{class_name}.{f.name}'
        else:
            display = f.name or f'<람다 {f.line}>'
        proto = Proto(mod, tb_name, display, f.line)
        parent = self.fs
        fs = FuncState(parent, proto)
        reg = 0
        self.fs = fs
        if method:
            proto.is_method = True
            self.add_local(fs, f.self_decl, 0, f.line)
            fs.self_decl = f.self_decl
            fs.class_info = class_info
            fs.upmap[f.class_decl] = 0
            proto.upvals.append(('class', 0, ''))
            reg = 1
        for pd in f.param_decls:
            self.add_local(fs, pd, reg, f.line)
            reg += 1
        proto.nparams = reg
        if f.vararg_decl is not None:
            self.add_local(fs, f.vararg_decl, reg, f.line)
            reg += 1
            proto.rest = True
        fs.nactive = fs.freereg = proto.nregs = reg
        fs.blocks.append([])
        saved_line = self.last_line
        self.last_line = f.line
        for i, dflt in enumerate(f.defaults):
            if dflt is None:
                continue
            r = fs.locals[f.param_decls[i]]
            self.emit('TESTNIL', r, 0, line=dflt.line)
            j = self.emit('JMP', 0, line=dflt.line)
            self.expr(dflt, r)
            fs.freereg = fs.nactive
            self.patch(j)
        self.block(f.body)
        if not (f.body.stats and isinstance(f.body.stats[-1], A.Return)):
            end = f.line                    # 2.1.12: the last statement is not return; the line of `end` (3.1)
            if f.pos is not None and f.end is not None and self.src:
                end += self.src.count('\n', f.pos, f.end)
            self.emit('RETURN', 0, 1, line=end)
        self.fs = parent
        self.last_line = saved_line
        return self.add_child(parent.proto.protos, proto, f.line)

    DEFAULT_SITES = 128                 # by-name stores per hidden default function (4.4)

    def defaults_functions(self, st):
        """The declared fields' defaults into self (1.2, 2.1.14). Usually one hidden function; fields stored by
        name (slot past 255, or a layout decided at run time) take field sites, so after 128 of them the
        compiler starts another function. An object can have any number of fields (명세 8.7)."""
        known = st.info.fully_known()
        slots = st.info.field_slots() if known else None
        items = [f for f in st.fields if f.exprs]       # one declaration is one unit, like a let (명세 5.4)
        chunks, cur, byname = [], [], 0
        for f in items:
            need = sum(1 for n in f.names[:self.default_count(f)] if not known or slots[n] > MAX_C)
            if cur and need and byname + need > self.DEFAULT_SITES:
                chunks.append(cur)
                cur, byname = [], 0
            cur.append(f)
            byname += need
        chunks.append(cur)
        return [self.defaults_function(st, chunk, k, len(chunks)) for k, chunk in enumerate(chunks)]

    @staticmethod
    def default_count(f):
        """How many names of a field declaration get a value from its expressions (the rest stay nil)."""
        if not f.exprs:
            return 0
        if len(f.exprs) < len(f.names) and is_multi(f.exprs[-1]):
            return len(f.names)                         # the last call may give the rest
        return min(len(f.names), len(f.exprs))

    def defaults_function(self, st, items, k, count):
        label = '<기본값>' if count == 1 else f'<기본값 {k + 1}>'
        proto = Proto(self.mod, None, f'{st.name}.{label}', items[0].exprs[0].line)
        proto.hidden = True
        proto.nparams = 1
        parent = self.fs
        fs = FuncState(parent, proto)
        fs.class_info = st.info
        fs.nactive = fs.freereg = proto.nregs = 1
        fs.blocks.append([])
        self.fs = fs
        saved_line = self.last_line
        known = st.info.fully_known()
        slots = st.info.field_slots() if known else None
        for f in items:
            want = self.default_count(f)
            base = fs.freereg
            self.explist(f.exprs, base, want)           # (every expression runs, also one past the names)
            if fs.freereg < base + want:
                self.alloc(base + want - fs.freereg)
            for i, n in enumerate(f.names[:want]):
                line = f.exprs[min(i, len(f.exprs) - 1)].line
                slot = slots[n] if known else None
                if known and slot <= MAX_C:
                    self.emit('SETSLOT', 0, slot, base + i, line=line)
                else:
                    self.emit('SETFIELD', 0, self.field_site(n), base + i, line=line)
            fs.freereg = fs.nactive
        self.emit('RETURN', 0, 1)
        self.fs = parent
        self.last_line = saved_line
        return self.add_child(parent.proto.protos, proto, st.line)

    # ---------- calls ----------
    def call(self, e, base, nres):
        """e at register base (the function), arguments above it; nres results (-1: open, 0: none)."""
        fs = self.fs
        if fs.freereg != base:
            raise CompileBug('call base is not the top')
        c = 0 if nres < 0 else nres + 1
        if isinstance(e, A.Call) and isinstance(e.func, A.Field):
            f = e.func
            self.alloc(2)
            r = self.local_reg(f.obj)
            if r is None:
                self.expr(f.obj, base)
                r = base
            self.emit('GETMETHOD', base, r, self.field_site(f.name), line=f.line, diag=Diag(f))
            b = self.args(e.args, base + 2, 2)
            self.emit('CALLM', base, b, c, line=e.line, diag=Diag(e, f))
        elif isinstance(e, A.Call):
            self.alloc()
            self.expr(e.func, base)
            b = self.args(e.args, base + 1, 1)
            self.emit('CALL', base, b, c, line=e.line, diag=Diag(e, e.func))
        elif isinstance(e, A.ColonCall):
            self.alloc(2)
            r = self.local_reg(e.obj)
            if r is None:
                self.expr(e.obj, base)
                r = base
            recv = self.src_of(e.obj)
            self.emit('GETCOLON', base, r, COLON_ID[e.name], line=e.line,
                      diag=Diag(e, recv=recv, name=f'{recv}:{e.name}'))
            b = self.args(e.args, base + 2, 2)
            self.emit('CALLM', base, b, c, line=e.line, diag=Diag(e, recv=recv, name=f'{recv}:{e.name}'))
        elif isinstance(e, A.SuperCall):
            self.alloc(2)
            kind, idx = self.find_local(fs, e.class_decl)
            self.emit('GETUPVAL', base, idx, line=e.line)
            kind, idx = self.find_local(fs, e.self_decl)
            if kind == 'reg':
                self.emit('MOVE', base + 1, idx, line=e.line)
            else:
                self.emit('GETUPVAL', base + 1, idx, line=e.line)
            self.emit('GETSUPER', base, self.const(e.name), line=e.line, diag=Diag(e))
            b = self.args(e.args, base + 2, 2)
            self.emit('CALLM', base, b, c, line=e.line, diag=Diag(e))
        else:
            raise CompileBug('not a call')
        self.grow(base + max(nres, 0))      # the fixed result window counts too (Codex 검토 5)

    def args(self, args, first, extra):
        """Arguments into first..; returns the B operand (count + extra, or 0 when the last is open)."""
        fs = self.fs
        n = self.explist(args, first, -1)
        return 0 if n is None else n + extra

    # ---------- expressions ----------
    def expr(self, e, dst):
        self.cur_line = e.line
        save = self.fs.freereg
        getattr(self, 'e_' + type(e).__name__)(e, dst)
        self.fs.freereg = save

    def e_Nil(self, e, dst):
        self.emit('LOADNIL', dst, 1, line=e.line)

    def e_TrueLit(self, e, dst):
        self.emit('LOADBOOL', dst, 1, line=e.line)

    def e_FalseLit(self, e, dst):
        self.emit('LOADBOOL', dst, 0, line=e.line)

    def e_Number(self, e, dst):
        self.emit('LOADK', dst, self.const(e.value), line=e.line)

    def e_String(self, e, dst):
        self.emit('LOADK', dst, self.const(e.value), line=e.line)

    def e_Paren(self, e, dst):
        self.expr(e.expr, dst)

    def e_Name(self, e, dst):
        d = e.decl
        kind, idx = self.resolve(d)
        checked = (d.kind == 'class' and self.class_needs_check(d, kind)) or id(e) in self.an.chk
        if checked and not self.fresh(dst) and not (kind == 'reg' and idx == dst):
            # check before the destination changes: a failed read must not leave the mark in a live local
            t = self.alloc()
            self.load_name(kind, idx, t, e.line)
            self.check_read(e, d, kind, t)
            self.emit('MOVE', dst, t, line=e.line)
            return
        self.load_name(kind, idx, dst, e.line)
        if checked:
            self.check_read(e, d, kind, dst)

    def e_Self(self, e, dst):
        kind, idx = self.find_local(self.fs, e.decl)
        self.load_name(kind, idx, dst, e.line)

    def e_ModuleField(self, e, dst):
        d = e.module
        if d.kind == 'builtin_module':
            self.emit('GETBUILTIN', dst, self.symbol(f'{d.name}.{e.name}', d.value[e.name]), line=e.line)
            return
        target = d.module
        key = e.name if target.is_builtin else target.exports[e.name]
        self.emit('GETIMPORT', dst, self.import_entry(target, key, f'{target.name}.{e.name}'), line=e.line)

    def e_Index(self, e, dst):
        o = self.first_operand(e.obj, dst)
        k = self.expr_any(e.key)
        self.emit('GETINDEX', dst, o, k, line=e.line, diag=Diag(e))

    def e_Field(self, e, dst):
        s = self.self_slot(e)
        o = self.first_operand(e.obj, dst)
        if s is not None:
            self.emit('GETSLOT', dst, o, s, line=e.line)
        else:
            self.emit('GETFIELD', dst, o, self.field_site(e.name), line=e.line, diag=Diag(e))

    def e_call(self, e, dst):
        fs = self.fs
        if self.fresh(dst):
            fs.freereg = dst
            self.call(e, dst, 1)
        else:
            b = fs.freereg
            self.call(e, b, 1)
            self.emit('MOVE', dst, b, line=e.line)

    e_Call = e_ColonCall = e_SuperCall = e_call

    def num_k(self, e):
        """A number literal as the constant operand of a K instruction (9.3): its constant number, or None (not a
        number literal, or past C's 255: then LOADK as before)."""
        if isinstance(e, A.Number):
            i = self.const(e.value)
            return i if i <= MAX_C else None
        return None

    def arith_into(self, op, dst, left, expr, line, diag):
        """dst = left op expr for compound assignment (x += 1): a number literal as K(C)"""
        k = self.num_k(expr)
        if k is not None:
            self.emit(KARITH[op], dst, left, k, 0, line=line, diag=diag)
        else:
            v = self.expr_any(expr)
            self.emit(op, dst, left, v, line=line, diag=diag)

    def e_BinOp(self, e, dst):
        op = e.op
        d = Diag(e)
        kr = self.num_k(e.right) if op in ARITH or op in KCMP else None
        if kr is not None:                  # x + 1, i % 7, n < 2, d == 0: the literal as K(C)
            a = self.first_operand(e.left, dst)
            if op in ARITH:
                self.emit(KARITH[ARITH[op]], dst, a, kr, 0, line=e.line, diag=d)
            else:
                self.emit(KCMP[op][0], dst, a, kr, KCMP[op][1], line=e.line, diag=d)
            return
        kl = self.num_k(e.left) if op in ARITH else None
        if kl is not None:                  # 1 + check(t): K(C) op R(B), k = 1 (the literal has no effects)
            b = self.first_operand(e.right, dst)
            self.emit(KARITH[ARITH[op]], dst, b, kl, 1, line=e.line, diag=d)
            return
        a = self.first_operand(e.left, dst)
        b = self.expr_any(e.right)
        if op in ARITH:
            self.emit(ARITH[op], dst, a, b, line=e.line, diag=d)
        elif op == '==':
            self.emit('EQ', dst, a, b, 0, line=e.line, diag=d)
        elif op == '~=':
            self.emit('EQ', dst, a, b, 1, line=e.line, diag=d)
        elif op == '<':
            self.emit('LT', dst, a, b, 0, line=e.line, diag=d)
        elif op == '<=':
            self.emit('LE', dst, a, b, 0, line=e.line, diag=d)
        elif op == '>':
            self.emit('LT', dst, a, b, 1, line=e.line, diag=d)
        elif op == '>=':
            self.emit('LE', dst, a, b, 1, line=e.line, diag=d)
        else:
            raise CompileBug('binop ' + op)

    CMP = {'<': ('LT', 0), '<=': ('LE', 0), '>': ('LT', 1), '>=': ('LE', 1)}

    def e_Chain(self, e, dst):
        """0 <= i < n (바이트코드.md 2.1.25): every operand once, a middle value kept in its register;
        TEST/JMP after each comparison but the last. dst is written only when nothing reads it later."""
        t = dst if self.fresh(dst) else self.alloc()
        slots = []                  # two temporaries at most: the operand just compared and the next one

        def place(x, keep):
            r = self.local_reg(x)
            if r is not None:
                return r
            for s in slots:
                if s != keep:
                    self.expr(x, s)
                    return s
            s = self.alloc()
            slots.append(s)
            self.expr(x, s)
            return s

        a = place(e.operands[0], None)
        ends = []
        last = len(e.ops) - 1
        for i, op in enumerate(e.ops):
            b = place(e.operands[i + 1], a)
            name, k = self.CMP[op]
            self.emit(name, t, a, b, k, line=e.line, diag=Diag(e))
            if i < last:
                self.emit('TEST', t, 0, line=e.line)
                ends.append(self.emit('JMP', 0, line=e.line))
            a = b
        for j in ends:
            self.patch(j)
        if t != dst:
            self.emit('MOVE', dst, t, line=e.line)

    def e_UnOp(self, e, dst):
        x = self.first_operand(e.operand, dst)
        if e.op == 'not':
            self.emit('NOT', dst, x, line=e.line)
        else:
            self.emit('UNM', dst, x, line=e.line, diag=Diag(e))

    def e_And(self, e, dst):
        self.andor(e, dst, 0)

    def e_Or(self, e, dst):
        self.andor(e, dst, 1)

    def andor(self, e, dst, k):
        self.expr(e.left, dst)
        self.emit('TESTSET', dst, dst, k, line=e.line)
        j = self.emit('JMP', 0, line=e.line)
        self.expr(e.right, dst)
        self.patch(j)

    def e_IfExpr(self, e, dst):
        fs = self.fs
        ends = []
        for c, x in zip(e.conds, e.exprs):
            save = fs.freereg
            r = self.expr_any(c)
            self.emit('TEST', r, 0, line=c.line)
            j = self.emit('JMP', 0, line=c.line)
            fs.freereg = save
            self.expr(x, dst)
            ends.append(self.emit('JMP', 0))
            self.patch(j)
        self.expr(e.orelse, dst)
        for j in ends:
            self.patch(j)

    def e_ListLit(self, e, dst):
        b = dst if self.fresh(dst) else self.alloc()
        items = e.items
        self.emit('NEWLIST', b, min(len(items), MAX_C), line=e.line)
        # batches of 50, fewer when the registers are nearly used up (4.4; Codex 검토 5)
        batch = max(1, min(SETLIST_BATCH, MAX_REGS - (b + 1)))
        for start in range(0, len(items), batch):
            chunk = items[start:start + batch]
            last = start + batch >= len(items)
            self.fs.freereg = b + 1
            if last:
                m = self.explist(chunk, b + 1, -1)          # the last element may be open
            else:
                self.explist(chunk, b + 1, len(chunk))      # a call in the middle gives one value: the
                m = len(chunk)                              # count is fixed (explist gives None after a call)
            self.emit('SETLIST', b, 0 if m is None else m, line=e.line)
        self.fs.freereg = b + 1
        if b != dst:
            self.emit('MOVE', dst, b, line=e.line)

    def e_DictLit(self, e, dst):
        fs = self.fs
        b = dst if self.fresh(dst) else self.alloc()
        self.emit('NEWDICT', b, min(len(e.keys), MAX_C), line=e.line)
        for k, v in zip(e.keys, e.values):
            save = fs.freereg
            if isinstance(k, str) and self.const(k) <= MAX_C:
                vr = self.expr_any(v)
                self.emit('DICTADD', b, self.const(k), vr, 1, line=e.line, diag=Diag(e))
            elif isinstance(k, str):                        # constant past K255: LOADK, then k = 0 (4.3)
                kr = self.alloc()
                self.emit('LOADK', kr, self.const(k), line=e.line)
                vr = self.expr_any(v)
                self.emit('DICTADD', b, kr, vr, 0, line=e.line, diag=Diag(e))
            else:
                kr = self.expr_any(k)
                vr = self.expr_any(v)
                self.emit('DICTADD', b, kr, vr, 0, line=e.line, diag=Diag(e))
            fs.freereg = save
        if b != dst:
            self.emit('MOVE', dst, b, line=e.line)

    def e_Func(self, e, dst):
        p = self.function(e)
        self.emit('CLOSURE', dst, p, line=e.line)

    def e_Interp(self, e, dst):
        parts = [p for p in e.parts if not (isinstance(p, str) and p == '')]
        if not parts:
            self.emit('LOADK', dst, self.const(''), line=e.line)
            return
        if len(parts) == 1:
            p = parts[0]
            if isinstance(p, str):
                self.emit('LOADK', dst, self.const(p), line=e.line)
            else:
                r = self.expr_any(p)
                self.emit('TOSTR', dst, r, line=e.line, diag=Diag(e))
            return
        if self.fresh(dst):
            b = dst
            self.alloc(len(parts) - 1)
        else:
            b = self.alloc(len(parts))
        for i, p in enumerate(parts):
            if isinstance(p, str):
                self.emit('LOADK', b + i, self.const(p), line=e.line)
                continue
            r = self.local_reg(p)
            if r is None:
                self.expr(p, b + i)
                r = b + i
            self.emit('TOSTR', b + i, r, line=e.line, diag=Diag(e))
        self.emit('CONCAT', dst, b, len(parts), line=e.line)


def compile_module(mod):
    return Compiler(mod).compile_module()
