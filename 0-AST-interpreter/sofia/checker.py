"""Name resolution and compile-time checks (언어명세 4장, 5장, 6장, 7장, 8.2).

Every Name/Self/Vararg/SuperCall node gets a `decl` so that the interpreter looks
variables up by declaration identity, never by spelling.
"""

from . import ast as A
from .errors import CompileError
from .lexer import KEYWORDS
from .stdlib_names import (TYPE_FUNCS, ALL_COLON, STR_MODULE_ONLY, TYPE_NAMES, OTHER_TYPE_NAMES,
                           did_you_mean, case_hint, module_of)

TYPE_MODULES = ('str', 'list', 'dict')


class Decl:
    def __init__(self, name, kind, line=0, scope=None):
        self.name = name
        self.kind = kind     # let const func class param for self classref vararg builtin builtin_module module import_name
        self.line = line
        self.scope = scope
        self.info = None     # ClassInfo (class decls, imported classes)
        self.module = None   # runtime/compiled module for module & import_name
        self.export = None   # export Decl for import_name
        self.value = None    # builtin value

    def __repr__(self):
        return f'Decl({self.name!r}, {self.kind})'


class ClassInfo:
    def __init__(self, name, parent, parent_known, fields, methods):
        self.name = name
        self.parent = parent
        self.parent_known = parent_known
        self.fields = fields
        self.methods = methods
        self._field_slots = None

    def all_fields(self):
        return (self.parent.all_fields() if self.parent else []) + self.fields

    def field_slots(self):
        if self._field_slots is None:
            self._field_slots = {name: i for i, name in enumerate(self.all_fields())}
        return self._field_slots

    def all_methods(self):
        return (self.parent.all_methods() if self.parent else []) + self.methods

    def members(self):
        return set(self.all_fields()) | set(self.all_methods())

    def fully_known(self):
        return self.parent_known and (self.parent is None or self.parent.fully_known())


class Scope:
    def __init__(self, parent, kind, ctx):
        self.parent = parent
        self.kind = kind          # builtin module block function
        self.ctx = ctx
        self.names = {}
        self.decls = []           # every declaration, in order ('_' may repeat: names keeps the last)
        self.pending = set()      # let/const names declared later in this block
        self.forbidden = {}       # parameter-default checks: name -> param being defaulted
        self.head = False         # holds what a block's first line declares (parameters, for variables):
        #                           the block right inside is the same scope for 'already declared' (4.2)


class FuncCtx:
    def __init__(self, parent, name, is_method=False, class_info=None):
        self.parent = parent
        self.name = name
        self.is_method = is_method
        self.class_info = class_info
        self.loops = []
        self.vararg_decl = None
        self.self_decl = None
        self.class_decl = None
        self.field_default = False

    @property
    def method(self):
        c = self
        while c is not None:
            if c.is_method:
                return c
            if c.field_default:         # a field default is no part of the method around its class
                return None
            c = c.parent
        return None


class Checker:
    def __init__(self, file, src, loader, builtin_scope):
        self.file = file
        self.src = src
        self.loader = loader
        self.errors = []
        self.warnings = []
        self.builtin_scope = builtin_scope
        self.scope = None
        self.ctx = None
        self.exports = {}

    # ---------- helpers ----------
    def error(self, line, msg):
        self.errors.append(CompileError(self.file, line, msg))

    def text(self, node):
        if node is None or node.pos is None:
            return 'x'
        t = self.src[node.pos:node.end]
        return t if len(t) <= 40 else 'x'

    def span(self, a, b):
        """Source text between two offsets, shortened like text()."""
        t = self.src[a:b]
        return t if len(t) <= 40 else 'x'

    def push(self, kind, ctx=None):
        self.scope = Scope(self.scope, kind, ctx or self.ctx)
        return self.scope

    def pop(self):
        s = self.scope
        self.scope = s.parent
        return s

    def declare(self, name, kind, line, scope=None):
        scope = scope or self.scope
        if name == 'global':
            self.error(line, "cannot declare 'global'")
        outer = scope.parent
        # a function body and its parameters, a loop body and its variables: one scope (명세 4.2)
        head = name != '_' and outer is not None and outer.head and name in outer.names
        if (name in scope.names and name != '_') or head:    # '_' is a placeholder: may repeat (4.2)
            self.error(line, f"'{name}' is already declared")
        if not head:
            self.shadow_warning(name, line, scope)
        d = Decl(name, kind, line, scope)
        d.used = False
        scope.names[name] = d
        scope.decls.append(d)
        scope.pending.discard(name)
        return d

    LOCAL_KINDS = ('let', 'const', 'func', 'class', 'param', 'for')

    def shadow_warning(self, name, line, scope):
        if name == 'global' or name.startswith('_'):
            return
        if name in self.builtin_scope.names:
            self.warn(line, f"'{name}' shadows a built-in name")
            return
        s = scope.parent
        while s is not None and s.kind != 'builtin':
            d = s.names.get(name)
            if d is not None:
                if d.kind in self.LOCAL_KINDS:
                    self.warn(line, f"'{name}' shadows an outer local (line {d.line}); rename one of them")
                return
            s = s.parent

    def unused_warnings(self, scope):
        if scope.kind == 'module':
            return
        for name, d in scope.names.items():
            if d.kind in ('let', 'const', 'func', 'for') and not name.startswith('_') and not getattr(d, 'used', True):
                fix = 'rename it to _' if d.kind == 'for' else f'remove it or rename it to _{name}'
                self.warn(d.line, f"'{name}' is declared but never used; {fix}")

    def lookup(self, name, line, report=True):
        s = self.scope
        crossed = None
        below = None
        while s is not None:
            if name in s.forbidden:
                if report:
                    self.error(line, f"cannot use '{name}' in the default of '{s.forbidden[name]}'; "
                                     f"a default can use only parameters to its left")
                return None
            if name in s.names:
                return s.names[name]
            if below is None and name in s.pending and crossed is not None:
                below = crossed         # not visible yet (4.2): an outer or built-in name of that name is
            if s.kind == 'function':    # what the function reads; only when there is none, this error
                crossed = f"function '{s.ctx.name or 'function'}'"
            elif s.kind == 'fields':
                crossed = f"class '{s.class_name}'"
            s = s.parent
        if below is not None and report:
            self.error(line, f"'{name}' is declared below {below}; move it above")
        return None

    def decl_in_method(self, decl, method_ctx):
        s = decl.scope
        while s is not None:
            if s.kind == 'function' and s.ctx is method_ctx:
                return True
            s = s.parent
        return False

    # ---------- module ----------
    def check_module(self, block):
        mctx = FuncCtx(None, None)
        self.ctx = mctx
        self.scope = Scope(self.builtin_scope, 'module', mctx)
        self.module_scope = self.scope
        self.visit_block_stats(block, self.scope)
        block.decls = list(self.scope.decls)
        self.check_main(block)
        for name, d in self.scope.names.items():
            if d.kind in ('let', 'const', 'func', 'class') and not name.startswith('_'):
                self.exports[name] = d
        return self.exports

    def check_main(self, block):
        """명세 7.6: a top-level 'main' is only func main() with no parameters (any file can be a start file)."""
        d = self.scope.names.get('main')
        if d is None:
            return
        if d.kind != 'func':
            self.error(d.line, "'main' at the top level must be func main(); use another name")
            return
        for st in block.stats:
            if isinstance(st, A.FuncDecl) and st.decl is d and (st.func.params or st.func.vararg):
                self.error(d.line, 'func main() cannot have parameters; it is called with no arguments')

    # ---------- blocks / statements ----------
    def visit_block(self, block):
        scope = self.push('block')
        self.visit_block_stats(block, scope)
        block.decls = list(scope.decls)
        self.unused_warnings(scope)
        self.pop()

    def visit_block_stats(self, block, scope):
        for st in block.stats:
            if isinstance(st, A.FuncDecl):
                st.decl = self.declare(st.name, 'func', st.line, scope)
            elif isinstance(st, A.ClassDecl):
                st.decl = self.declare(st.name, 'class', st.line, scope)
                st.decl.node = st
        for st in block.stats:
            if isinstance(st, A.Local):
                for n in st.names:
                    if n not in scope.names:
                        scope.pending.add(n)
        for st in block.stats:
            self.visit_stat(st)

    def visit_stat(self, st):
        m = getattr(self, 'stat_' + type(st).__name__)
        m(st)

    def stat_Import(self, st):
        mod = self.loader.import_module(st, self)
        if mod is None:
            return
        st.module = mod
        st.decls = []
        if st.names is None:
            name = st.alias or st.path.split('.')[-1]
            d = self.declare(name, 'module', st.line)
            d.module = mod
            st.decls.append(d)
        else:
            for (n, a) in st.names:
                ex = mod.exports.get(n)
                if ex is None:
                    if mod.is_builtin and n in mod.builtin_names:
                        d = self.declare(a or n, 'import_name', st.line)
                        d.module = mod
                        d.export = n
                        st.decls.append(d)
                        continue
                    self.error(st.line, f"module '{mod.name}' has no export '{n}'{case_hint(n, self.export_names(mod))}")
                    continue
                if ex.kind == 'let':            # (the module's local name: state for import ui.state)
                    self.error(st.line, f"'{n}' is a let in module '{mod.name}'; read it as "
                                        f"{st.path.split('.')[-1]}.{n}")
                    continue
                d = self.declare(a or n, 'import_name', st.line)
                d.module = mod
                d.export = ex
                d.info = ex.info
                st.decls.append(d)

    def stat_Local(self, st):
        for n in st.names:                     # `let f = func() f() end`: f is not visible yet
            self.scope.pending.discard(n)
        st.exprs = [self.expr(e) for e in st.exprs]
        st.decls = [self.declare(n, 'const' if st.const else 'let', st.line) for n in st.names]
        st.lit = []
        if st.const:
            self.check_const(st)

    # ---------- const (명세 4.3) ----------
    ARTICLE = {'list': 'a list', 'dict': 'a dict', 'obj': 'an obj'}
    MUTATING = {'list': ('push', 'pop', 'insert', 'remove', 'sort', 'shuffle'), 'dict': ('remove',)}

    @staticmethod
    def unparen(e):
        while isinstance(e, A.Paren):
            e = e.expr
        return e

    def const_kind_of_name(self, e):
        """'list' or 'dict' when e names a const made from a flat literal (here, imported, or geom.NAME)."""
        e = self.unparen(e)
        d = None
        if isinstance(e, A.Name):
            d = e.decl
            if d is not None and d.kind == 'import_name':
                d = d.export if isinstance(d.export, Decl) else None
        elif isinstance(e, A.ModuleField) and e.module is not None and e.module.kind == 'module':
            mod = e.module.module
            d = mod.exports.get(e.name) if mod is not None else None
        return getattr(d, 'const_kind', None) if d is not None else None

    def static_value_kind(self, e):
        """'list', 'dict' or 'obj' when the value's kind is visible at compile time."""
        e = self.unparen(e)
        if isinstance(e, A.ListLit):
            return 'list'
        if isinstance(e, A.DictLit):
            return 'dict'
        if isinstance(e, A.Call):
            f = self.unparen(e.func)
            if isinstance(f, A.Name) and self.class_info_of(f) is not None:
                return 'obj'
            if isinstance(f, A.ModuleField) and e.func is not None and f.module is not None \
                    and f.module.kind == 'module' and f.module.module is not None:
                ex = f.module.module.exports.get(f.name)
                if ex is not None and ex.kind == 'class':
                    return 'obj'
            return None
        return self.const_kind_of_name(e)

    def check_const(self, st):
        for i, e in enumerate(st.exprs):
            core = self.unparen(e)
            name = st.names[i] if i < len(st.names) else None
            if isinstance(core, (A.ListLit, A.DictLit)):
                st.lit.append(True)
                if name is None:
                    continue
                kind = 'list' if isinstance(core, A.ListLit) else 'dict'
                st.decls[i].const_kind = kind
                if kind == 'list':
                    for k, item in enumerate(core.items):
                        bad = self.static_value_kind(item)
                        if bad:
                            self.error(st.line, f"cannot store {self.ARTICLE[bad]} at index {k} "
                                                f"in const list '{name}'; use let")
                else:
                    for key, val in zip(core.keys, core.values):
                        bad = self.static_value_kind(val)
                        if bad and isinstance(key, str):
                            self.error(st.line, f"cannot store {self.ARTICLE[bad]} at key '{key}' "
                                                f"in const dict '{name}'; use let")
            else:
                st.lit.append(False)
                bad = self.static_value_kind(core)
                if bad and name is not None:
                    what = 'an obj' if bad == 'obj' else f'a non-literal {bad}'
                    self.error(st.line, f"cannot initialize const '{name}' with {what}; use let")

    def const_write_check(self, obj, line, kinds=('list', 'dict')):
        k = self.const_kind_of_name(obj)
        if k in kinds:
            self.error(line, f'cannot modify a const {k}; make a copy with {self.text(obj)}:copy()')

    def stat_Assign(self, st):
        st.targets = [self.target(t) for t in st.targets]
        st.exprs = [self.expr(e) for e in st.exprs]

    def stat_CompoundAssign(self, st):
        st.target = self.target(st.target)
        if isinstance(st.target, A.Name) and st.target.decl is not None:
            st.target.decl.used = True
        st.expr = self.expr(st.expr)

    def target(self, t):
        if isinstance(t, A.Paren):
            t = t.expr
        if isinstance(t, A.Name):
            d = self.lookup(t.name, t.line)
            if d is None:
                self.unresolved(t)
                return t
            t.decl = d
            k = d.kind
            msg = None
            if k == 'const':
                msg = f"cannot assign to const '{t.name}'; use let for a value that changes"
            elif k == 'func':
                msg = f"cannot assign to func '{t.name}'; use let {t.name} = func ... end for a function that changes"
            elif k == 'class':
                msg = f"cannot assign to class '{t.name}'"
            elif k in ('import_name', 'module'):
                msg = f"cannot assign to import '{t.name}'"
            elif k == 'builtin_module' or k == 'builtin':
                if t.name == 'global':
                    msg = "cannot assign to 'global'; set its keys instead, e.g. global.x = 1"
                else:
                    msg = f"cannot assign to built-in '{t.name}'"
            if msg:
                self.error(t.line, msg)
            self.check_bare_member(t, d)
            return t
        if isinstance(t, A.Field):
            if isinstance(t.obj, A.Name):
                d = self.lookup(t.obj.name, t.line, report=False)
                if d is not None and d.kind in ('module', 'builtin_module'):
                    self.error(t.line, f"module '{t.obj.name}' is read-only")
                    return t
                if d is not None and (d.kind == 'class' or (d.kind == 'import_name' and d.info is not None)):
                    self.error(t.line, f"class '{t.obj.name}' cannot be changed")
                    return t
            info = self.module_class(t.obj)
            if info is not None:                # geom.Vec.x = 1
                self.error(t.line, f"class '{info.name}' cannot be changed")
                return t
            if isinstance(t.obj, A.Self):       # 명세 8.3: self.name of a class known at compile time
                m = self.ctx.method
                if m is not None and m.class_info.fully_known() and t.name in m.class_info.all_methods():
                    self.error(t.line, f"cannot assign to method '{t.name}' of {m.class_info.name}")
                    return t
            self.private_check(t)
            self.field_checks(t)
            t.obj = self.expr(t.obj)
            self.const_write_check(t.obj, t.line, ('dict',))
            return t
        if isinstance(t, A.Index):
            t.obj = self.expr(t.obj)
            t.key = self.expr(t.key)
            self.const_write_check(t.obj, t.line)
            return t
        return self.expr(t)

    def stat_CallStat(self, st):
        st.call = self.expr(st.call)

    def stat_Do(self, st):
        self.visit_block(st.block)

    def stat_While(self, st):
        st.cond = self.expr(st.cond)
        self.ctx.loops.append('while')
        self.visit_block(st.block)
        self.ctx.loops.pop()

    def stat_If(self, st):
        st.conds = [self.expr(c) for c in st.conds]
        for b in st.blocks:
            self.visit_block(b)
        if st.orelse:
            self.visit_block(st.orelse)

    def stat_NumFor(self, st):
        st.start = self.expr(st.start)
        st.stop = self.expr(st.stop)
        if st.step is not None:
            st.step = self.expr(st.step)
        elif self.is_num_literal(st.start) and self.is_num_literal(st.stop):
            a, b = self.num_literal(st.start), self.num_literal(st.stop)
            if a > b:
                self.warn(st.line, f"'for {st.var} = {self.text(st.start)}, {self.text(st.stop)}' never runs "
                                   f"(the step is 1); to count down write for {st.var} = {self.text(st.start)}, "
                                   f"{self.text(st.stop)}, -1")
        self.push('block').head = True
        st.decl = self.declare(st.var, 'for', st.line)
        self.ctx.loops.append('for')
        self.visit_block(st.block)
        self.ctx.loops.pop()
        self.unused_warnings(self.scope)
        self.pop()

    @staticmethod
    def is_num_literal(e):
        return isinstance(e, A.Number) or (isinstance(e, A.UnOp) and e.op == '-' and isinstance(e.operand, A.Number))

    @staticmethod
    def num_literal(e):
        return e.value if isinstance(e, A.Number) else -e.operand.value

    def warn(self, line, msg):
        self.warnings.append(CompileError(self.file, line, msg))

    def stat_ForIn(self, st):
        st.expr = self.expr(st.expr)
        self.push('block').head = True
        st.decls = [self.declare(n, 'for', st.line) for n in st.names]
        self.ctx.loops.append('for')
        self.visit_block(st.block)
        self.ctx.loops.pop()
        self.unused_warnings(self.scope)
        self.pop()

    def stat_FuncDecl(self, st):
        st.func = self.func(st.func)

    def stat_Return(self, st):
        if self.ctx.parent is None and not self.ctx.is_method and self.ctx.name is None and not self.ctx.field_default:
            self.error(st.line, "cannot use 'return' at the top level of a file")
        st.exprs = [self.expr(e) for e in st.exprs]

    def stat_Break(self, st):
        if not self.ctx.loops:
            self.error(st.line, "cannot use 'break' outside a loop; to leave a function use return")

    def stat_Continue(self, st):
        if not self.ctx.loops:
            self.error(st.line, "cannot use 'continue' outside a loop")
        elif self.ctx.loops[-1] == 'while':
            self.error(st.line, "'continue' cannot be used in a while loop; put the rest of the body inside an if")

    def class_info_of(self, e):
        """The class a parent expression names, when the compiler knows it: a class declared above or
        imported by name, or geom.Vec of an imported module (명세 6.3)."""
        if isinstance(e, A.Name):
            d = self.lookup(e.name, e.line, report=False)
            if d is not None and d.info is not None:
                return d.info
        return self.module_class(e)

    def module_class(self, e):
        """geom.Vec, before or after it became a ModuleField: the class's info, else None."""
        if isinstance(e, A.Field) and isinstance(e.obj, A.Name):
            d = self.lookup(e.obj.name, e.obj.line, report=False)
            name = e.name
        elif isinstance(e, A.ModuleField):
            d, name = e.module, e.name
        else:
            return None
        if d is None or d.kind != 'module' or d.module is None or d.module.is_builtin:
            return None
        ex = d.module.exports.get(name)
        return ex.info if ex is not None and ex.kind == 'class' else None

    def stat_ClassDecl(self, st):
        parent_info = None
        parent_known = True
        if st.parent is not None:
            parent_info = self.class_info_of(st.parent)
            parent_known = parent_info is not None
            st.parent = self.expr(st.parent)
        own_fields, own_methods = [], []
        seen = set()
        for f in st.fields:
            for n in f.names:
                if n in seen:
                    self.error(f.line, f"duplicate member '{n}' in class '{st.name}'")
                seen.add(n)
                own_fields.append(n)
        for m in st.methods:
            if m.name in seen:
                self.error(m.line, f"duplicate member '{m.name}' in class '{st.name}'")
            seen.add(m.name)
            own_methods.append(m.name)
        if parent_info is not None:
            pf, pm = set(parent_info.all_fields()), set(parent_info.all_methods())
            for n in own_fields:
                if n in pf or n in pm:
                    self.error(st.line, f"duplicate member '{n}' in class '{st.name}'")
            for n in own_methods:
                if n in pf:
                    self.error(st.line, f"duplicate member '{n}' in class '{st.name}'")
        info = ClassInfo(st.name, parent_info, parent_known, own_fields, own_methods)
        st.info = info
        st.decl.info = info
        # field defaults
        fctx = FuncCtx(self.ctx, None)
        fctx.field_default = True
        fctx.loops = []
        saved = self.ctx
        self.ctx = fctx
        self.push('fields', fctx).class_name = st.name    # defaults run at C(), like a function body
        for f in st.fields:
            f.exprs = [self.expr(e) for e in f.exprs]
        self.pop()
        self.ctx = saved
        # methods
        for m in st.methods:
            self.func(m, class_info=info, has_parent=st.parent is not None)
        # init warning
        if 'init' in own_methods and st.parent is not None:
            parent_has_init = parent_info is not None and 'init' in parent_info.all_methods()
            if parent_has_init:
                init = next(m for m in st.methods if m.name == 'init')
                if not self.calls_super_init(init.body):
                    self.warn(init.line, f"init in '{st.name}' does not call super.init (parent "
                                         f"'{parent_info.name}' has an init); call super.init(...) in init")

    def calls_super_init(self, node):
        found = False

        def walk(n):
            nonlocal found
            if found or n is None:
                return
            if isinstance(n, A.SuperCall) and n.name == 'init':
                found = True
                return
            if isinstance(n, list):
                for x in n:
                    walk(x)
                return
            if isinstance(n, A.Node):
                for f in type(n).fields:            # (not n.fields: a ClassDecl's own field list)
                    v = getattr(n, f)
                    if isinstance(v, (A.Node, list)):
                        walk(v)
        walk(node)
        return found

    # ---------- functions ----------
    def func(self, f, class_info=None, has_parent=False):
        ctx = FuncCtx(self.ctx, f.name, is_method=class_info is not None, class_info=class_info)
        ctx.has_parent = has_parent
        saved = self.ctx
        self.ctx = ctx
        scope = self.push('function', ctx)
        scope.head = True
        if class_info is not None:
            ctx.self_decl = Decl('self', 'self', f.line, scope)
            ctx.class_decl = Decl('<class>', 'classref', f.line, scope)
            f.self_decl, f.class_decl = ctx.self_decl, ctx.class_decl
        f.param_decls = []
        for i, p in enumerate(f.params):
            d = f.defaults[i]
            if d is not None:                   # (the rest parameter is to the right of them all, 5.3)
                for later in f.params[i:] + ([f.vararg] if f.vararg else []):
                    scope.forbidden.setdefault(later, p)
                f.defaults[i] = self.expr(d)
                scope.forbidden = {}
            pd = Decl(p, 'param', f.line, scope)
            if p == 'global':                   # a parameter is a declaration too (4.2, 4.6)
                self.error(f.line, "cannot declare 'global'")
            self.shadow_warning(p, f.line, scope)
            if p in scope.names and p != '_':   # '_' may repeat: func f(_, _, x)
                self.error(f.line, f"'{p}' is already declared")
            scope.names[p] = pd
            f.param_decls.append(pd)
        if f.vararg:
            rd = Decl(f.vararg, 'param', f.line, scope)
            if f.vararg == 'global':
                self.error(f.line, "cannot declare 'global'")
            self.shadow_warning(f.vararg, f.line, scope)
            if f.vararg in scope.names and f.vararg != '_':
                self.error(f.line, f"'{f.vararg}' is already declared")
            scope.names[f.vararg] = rd
            ctx.vararg_decl = rd
            f.vararg_decl = rd
        self.visit_block(f.body)
        self.pop()
        self.ctx = saved
        return f

    # ---------- expressions ----------
    def expr(self, e):
        m = getattr(self, 'ex_' + type(e).__name__, None)
        if m is None:
            return e
        r = m(e)
        return e if r is None else r

    def unresolved(self, n):
        name = n.name
        if name == 'require':
            self.error(n.line, f"'require' is not in SofiaScript; {self.require_hint(getattr(n, 'require_arg', None))}")
            return
        if name == 'input':
            # only a console host registers input (명세 10.2); games read input through callbacks
            self.error(n.line, "'input' is not available in this host; read keys and text through host callbacks")
            return
        mctx = self.ctx.method
        if mctx is not None and name in mctx.class_info.members():
            self.member_error(n, mctx)
            return
        self.error(n.line, f"undeclared variable '{name}'")

    def member_error(self, n, mctx):
        if n.name in mctx.class_info.all_fields():
            self.error(n.line, f"'{n.name}' is a field; write self.{n.name}")
        else:
            self.error(n.line, f"'{n.name}' is a method; write self.{n.name}(...)")

    def check_bare_member(self, n, d):
        mctx = self.ctx.method
        if mctx is None or d.kind in ('builtin', 'builtin_module'):
            return
        if n.name in mctx.class_info.members() and not self.decl_in_method(d, mctx):
            self.member_error(n, mctx)

    def ex_Name(self, n):
        before = len(self.errors)
        d = self.lookup(n.name, n.line)
        if d is None:
            if len(self.errors) == before:
                self.unresolved(n)
            return n
        if d.kind in ('module', 'builtin_module'):
            self.error(n.line, f"module '{n.name}' is not a value; use {n.name}.name")
        n.decl = d
        d.used = True
        self.check_bare_member(n, d)
        return n

    def ex_Self(self, n):
        m = self.ctx.method                 # (None inside a field default, also one of a class in a method)
        if m is None:
            if self.in_field_default():
                self.error(n.line, "'self' cannot be used in a field default; set it in init")
            else:
                self.error(n.line, "'self' can only be used inside a method")
            return n
        n.decl = m.self_decl
        return n

    def in_field_default(self):
        c = self.ctx
        while c is not None:
            if c.field_default:
                return True
            c = c.parent
        return False

    def ex_Vararg(self, n):
        if self.ctx.vararg_decl is None:
            self.error(n.line, "cannot use '...' outside a vararg function; add ... to the parameters")
        n.decl = self.ctx.vararg_decl
        return n

    def ex_SuperCall(self, n):
        m = self.ctx.method
        if m is None:
            self.error(n.line, "'super' can only be used inside a method")
        elif not getattr(m, 'has_parent', False):
            self.error(n.line, f"'super' used in class '{m.class_info.name}' without a parent")
        else:
            n.self_decl, n.class_decl = m.self_decl, m.class_decl
            p = m.class_info.parent
            if p is not None and m.class_info.parent_known and p.fully_known() and n.name not in p.all_methods():
                self.error(n.line, f"method '{n.name}' not found in parent class '{p.name}'")
        n.args = [self.expr(a) for a in n.args]
        return n

    def field_checks(self, n):
        """self.x of a known class, and fields on literals ('abc'.upper)."""
        obj = n.obj
        if isinstance(obj, A.Self):
            m = self.ctx.method
            if m is not None and m.class_info.fully_known() and n.name not in m.class_info.members():
                info = m.class_info
                hint = did_you_mean(n.name, sorted(info.members()))
                self.error(n.line, f"field '{n.name}' not found in {info.name} obj{hint}")
            return
        lit = 'str' if isinstance(obj, (A.String, A.Interp)) else 'list' if isinstance(obj, A.ListLit) else None
        if lit is not None:
            if n.name in TYPE_FUNCS[lit]:
                self.error(n.line, f"{lit} value has no field '{n.name}'; use {self.text(obj)}:{n.name}(...)")
            elif lit == 'list' and not obj.items:       # {}.x: the same hint as when run (명세 5.11.2)
                self.error(n.line, f"list value has no field '{n.name}'; an empty dict is {{=}}, not {{}}")
            else:
                self.error(n.line, f"{lit} value has no field '{n.name}'")

    def private_check(self, n):
        if n.name.startswith('_') and not isinstance(n.obj, A.Self):
            if isinstance(n.obj, A.Name):
                d = self.lookup(n.obj.name, n.line, report=False)
                if d is not None and d.kind in ('module', 'builtin_module'):
                    self.error(n.line, f"'{n.name}' is private to module '{n.obj.name}'")
                    return
            self.error(n.line, f"'{n.name}' is private; use self.{n.name} in a method, or d['{n.name}'] for a dict key")

    @staticmethod
    def export_names(mod):
        return list(mod.exports) + (list(mod.builtin_names) if mod.is_builtin else [])

    def module_field(self, n, d):
        mod = d.module if d.kind == 'module' else d.value
        mf = A.ModuleField(n.line, pos=n.pos, end=n.end, module=d, name=n.name)
        if n.name.startswith('_'):              # (one error: a private name is no export either)
            self.error(n.line, f"'{n.name}' is private to module '{n.obj.name}'")
            return mf
        if d.kind == 'module':
            if not mod.has_export(n.name):
                hint = case_hint(n.name, self.export_names(mod))
                self.error(n.line, f"module '{mod.name}' has no export '{n.name}'{hint}")
        else:
            if n.name not in mod:
                self.error(n.line, f"module '{n.obj.name}' has no export '{n.name}'{case_hint(n.name, mod)}")
        return mf

    def ex_Field(self, n):
        obj = n.obj
        if isinstance(obj, A.Name):
            d = self.lookup(obj.name, obj.line, report=False)
            if d is not None and d.kind in ('module', 'builtin_module'):
                self.check_bare_member(obj, d)      # an imported module named like a field (6.4)
                return self.module_field(n, d)
            if d is None and obj.name in self.loader.std.importable:
                # what ex_Name says first (declared below, a default's right parameter, a field without self.),
                # then the import instead of 'undeclared variable'
                before = len(self.errors)
                self.lookup(obj.name, obj.line)
                mctx = self.ctx.method
                if len(self.errors) > before:
                    pass
                elif mctx is not None and obj.name in mctx.class_info.members():
                    self.member_error(obj, mctx)
                else:
                    self.error(n.line, f"'{obj.name}' is a standard module; add import {obj.name} at the top of the file")
                return n
            if d is not None and (d.kind == 'class' or (d.kind == 'import_name' and d.info is not None)):
                self.error(n.line, f"class '{obj.name}' has no fields; use an obj field or a module-level name")
                return n
        info = self.module_class(obj)
        if info is not None:                    # geom.Vec.x
            self.error(n.line, f"class '{info.name}' has no fields; use an obj field or a module-level name")
            return n
        self.private_check(n)
        self.field_checks(n)
        n.obj = self.expr(obj)
        return n

    def ex_Index(self, n):
        n.obj = self.expr(n.obj)
        n.key = self.expr(n.key)
        return n

    def ex_Call(self, n):
        f = n.func
        if isinstance(f, A.Field) and isinstance(f.obj, A.Name) and f.obj.name in TYPE_MODULES:
            d = self.lookup(f.obj.name, f.line, report=False)
            if d is not None and d.kind == 'builtin_module' and f.name in TYPE_FUNCS[f.obj.name]:
                recv = self.text(n.args[0]) if n.args else 'x'
                rest = ', '.join(self.text(a) for a in n.args[1:])
                self.error(n.line, f"cannot call {self.text(n)} by module name; use {recv}:{f.name}({rest})")
                return n
        if isinstance(f, A.Name) and f.name == 'require':
            f.require_arg = n.args[0] if len(n.args) == 1 else None
        n.func = self.expr(f)
        n.args = [self.expr(a) for a in n.args]
        d = getattr(n.func, 'decl', None) if isinstance(n.func, A.Name) else None
        if d is not None and d is getattr(self.loader, 'here_decl', None) and len(n.args) == 1                 and isinstance(n.args[0], A.String):      # here('x.png'): the path is checked now (명세 7.3)
            from .herepath import path_error
            msg = path_error(n.args[0].value)
            if msg:
                self.error(n.line, msg)
        return n

    @staticmethod
    def require_hint(arg):
        """require('ui/button.lua') -> 'import ui.button'; anything else -> a general hint (7.2)."""
        if isinstance(arg, A.String):
            path = arg.value.replace('\\', '/')
            for ext in ('.sf', '.lua'):
                if path.endswith(ext):
                    path = path[:-len(ext)]
            if path.startswith('./'):
                path = path[2:]
            parts = path.replace('/', '.').split('.')
            if all(p.isidentifier() and p.isascii() and p not in KEYWORDS for p in parts):
                return f"write import {'.'.join(parts)} at the top of the file"
        return 'use import at the top of the file'

    def ex_ColonCall(self, n):
        obj = n.obj
        name = n.name
        if isinstance(obj, A.Name):
            d = self.lookup(obj.name, obj.line, report=False)
            if d is not None and d.kind in ('module', 'builtin_module'):
                if obj.name in TYPE_MODULES and d.kind == 'builtin_module' and name in TYPE_FUNCS[obj.name]:
                    recv = self.text(n.args[0]) if n.args else 'x'
                    rest = ', '.join(self.text(a) for a in n.args[1:])
                    self.error(n.line, f"cannot call {self.text(n)} by module name; use {recv}:{name}({rest})")
                else:
                    self.error(n.line, f"module '{obj.name}' cannot use ':'; use {obj.name}.{name}(...)")
                return n
        lit = None
        while isinstance(obj, A.Paren):
            obj = obj.expr
        if isinstance(obj, (A.Number, A.TrueLit, A.FalseLit, A.Nil)):
            lit = {A.Number: 'num', A.TrueLit: 'bool', A.FalseLit: 'bool', A.Nil: 'nil'}[type(obj)]
            self.error(n.line, f'{lit} value has no functions')
            return n
        if isinstance(obj, (A.String, A.Interp)):
            lit = 'str'
        elif isinstance(obj, A.ListLit):
            lit = 'list'
        elif isinstance(obj, A.DictLit):
            lit = 'dict'
        if name in STR_MODULE_ONLY:
            self.error(n.line, f"cannot call {name} with ':'; write str.{name}(...)")
        elif lit is not None and name not in TYPE_FUNCS[lit]:
            self.error(n.line, f"{lit} value has no function '{name}'")
        elif name not in ALL_COLON:
            hint = did_you_mean(name, ALL_COLON)
            sep = ' ' if hint else '; '
            self.error(n.line, f"no str/list/dict function named '{name}'{hint}{sep}"
                               f"for an obj method use {self.text(obj)}.{name}(...)")
        n.obj = self.expr(obj)
        n.args = [self.expr(a) for a in n.args]
        k = self.const_kind_of_name(n.obj)
        if k is not None and name in self.MUTATING[k]:
            self.const_write_check(n.obj, n.line, (k,))
        return n

    def ex_Func(self, n):
        return self.func(n)

    ORDER_OPS = ('<', '<=', '>', '>=')
    EQUALITY_OPS = ('==', '~=')

    def certainly_bool(self, e):
        e = self.unparen(e)
        return (isinstance(e, (A.Chain, A.TrueLit, A.FalseLit))
                or (isinstance(e, A.BinOp) and e.op in self.ORDER_OPS + self.EQUALITY_OPS)
                or (isinstance(e, A.UnOp) and e.op == 'not'))

    def bool_order_check(self, n, operands):
        """An order comparison with an operand that is always a bool fails whenever it runs: a compile error
        (명세 2.5, 8.3). The hints follow what a Python reader meant."""
        whole = self.text(n)
        for k, x in enumerate(operands):
            if not self.certainly_bool(x):
                continue
            rest = self.span(x.end, n.end)
            if k > 0:
                self.error(n.line, f"'{whole}' compares {self.text(operands[k - 1])} with a bool")
            elif isinstance(x, A.UnOp):              # not 0 < x < 10: not binds first, as in Lua
                inner = self.span(x.operand.pos, n.end)
                self.error(n.line, f"'{whole}' means (not {self.text(x.operand)}){rest}; write not ({inner})")
            elif isinstance(x, A.BinOp) and x.op in self.EQUALITY_OPS:   # x == 5 < 9
                if self.certainly_bool(x.left):      # x > 0 == y > 0
                    fix = f'({self.text(x.left)}) {x.op} ({self.text(x.right)}{rest})'
                else:
                    fix = f'{self.text(x)} and {self.text(x.right)}{rest}'
                self.error(n.line, f"'{whole}' compares a bool with {self.text(operands[1])}; write {fix}")
            elif isinstance(x, A.Paren) and isinstance(self.unparen(x), (A.BinOp, A.Chain)) \
                    and getattr(self.unparen(x), 'op', '<') in self.ORDER_OPS:     # (a < b) < c
                self.error(n.line, f"'{whole}' compares a bool with {self.text(operands[1])}; "
                                   f"write {self.text(self.unparen(x))}{rest}")
            else:
                self.error(n.line, f"'{whole}' compares a bool with {self.text(operands[1])}")
            return

    def ex_BinOp(self, n):
        if n.op in ('==', '~='):
            for a, b in ((n.left, n.right), (n.right, n.left)):
                if (isinstance(a, A.Call) and isinstance(a.func, A.Name) and a.func.name == 'type'
                        and isinstance(b, A.String) and b.value not in TYPE_NAMES):
                    d = self.lookup('type', a.line, report=False)
                    if d is not None and d.kind == 'builtin':
                        sug = OTHER_TYPE_NAMES.get(b.value)
                        hint = f"; did you mean '{sug}'?" if sug else did_you_mean(b.value, TYPE_NAMES)
                        self.error(n.line, f"'{b.value}' is not a type name{hint}")
        if n.op in self.EQUALITY_OPS and isinstance(n.left, A.BinOp) and n.left.op in self.EQUALITY_OPS:
            # a == b == c is (a == b) == c as in Lua, not Python's a == b and b == c (명세 2.5)
            self.warn(n.line, f"'{self.text(n)}' means ({self.text(n.left)}) {n.op} {self.text(n.right)}; "
                              f"write {self.text(n.left)} and {self.text(n.left.right)} {n.op} {self.text(n.right)}")
        if n.op in self.ORDER_OPS:
            self.bool_order_check(n, [n.left, n.right])
        if n.op == '==' and isinstance(n.left, A.UnOp) and n.left.op == 'not':
            a, b = self.text(n.left.operand), self.text(n.right)
            self.warn(n.line, f"'not {a} == {b}' means (not {a}) == {b}; write {a} ~= {b}")
        n.left = self.expr(n.left)
        n.right = self.expr(n.right)
        return n

    def ex_Chain(self, n):
        """0 <= i < n (명세 2.5): one direction only; a < b > c is a compile error."""
        up = [op in ('<', '<=') for op in n.ops]
        if any(up) and not all(up):
            first = n.ops[0]
            other = next(op for op, u in zip(n.ops, up) if u != up[0])
            calls = [x for x in n.operands[1:-1] if isinstance(self.unparen(x), (A.Call, A.ColonCall, A.SuperCall))]
            if calls:                       # writing it twice would call it twice
                self.error(n.line, f"'{self.text(n)}' mixes {first} and {other}; "
                                   f"put {self.text(calls[0])} in a let first, then compare it with and")
            else:
                parts = ' and '.join(f'{self.text(a)} {op} {self.text(b)}'
                                     for a, op, b in zip(n.operands, n.ops, n.operands[1:]))
                self.error(n.line, f"'{self.text(n)}' mixes {first} and {other}; write {parts}")
        self.bool_order_check(n, n.operands)
        n.operands = [self.expr(x) for x in n.operands]
        return n

    def ex_UnOp(self, n):
        n.operand = self.expr(n.operand)
        return n

    def ex_And(self, n):
        n.left = self.expr(n.left)
        n.right = self.expr(n.right)
        return n

    def ex_Or(self, n):
        if isinstance(n.left, A.And) and isinstance(n.left.right, (A.FalseLit, A.Nil)):
            self.warn(n.line, "'and false or' always gives the or side; use an if expression")
        n.left = self.expr(n.left)
        n.right = self.expr(n.right)
        return n

    def ex_IfExpr(self, n):
        n.conds = [self.expr(c) for c in n.conds]
        n.exprs = [self.expr(e) for e in n.exprs]
        n.orelse = self.expr(n.orelse)
        return n

    def ex_ListLit(self, n):
        n.items = [self.expr(e) for e in n.items]
        return n

    def ex_DictLit(self, n):
        n.keys = [k if isinstance(k, str) else self.expr(k) for k in n.keys]
        n.values = [self.expr(v) for v in n.values]
        for k, v in zip(n.keys, n.values):
            # 명세 2.4: a literal nil value is a compile error; a computed key or value is checked when run
            while isinstance(v, A.Paren):
                v = v.expr
            if isinstance(v, A.Nil) and isinstance(k, str):
                self.error(v.line, f"cannot store nil at key '{k}' in dict literal; leave the key out")
        return n

    def ex_Paren(self, n):
        n.expr = self.expr(n.expr)
        return n

    def ex_Interp(self, n):
        n.parts = [p if isinstance(p, str) else self.expr(p) for p in n.parts]
        return n
