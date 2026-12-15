"""Bytecode VM (바이트코드.md 1장, 2.0).

`VM` extends the reference interpreter: module loading, host registration, the standard library and the
message-making helpers (get_index, arith, call_value errors, ...) are shared, so both executors give the
same messages. Only execution is new: prototypes run instruction by instruction.

- Sofia -> Sofia calls push a frame in the same loop (1.3). A builtin or the host calling Sofia starts a
  new loop (1.12, `run`).
- Registers are per-frame Python lists; an open upvalue is (list, index), closed by CLOSE/RETURN (1.6).
- Iteration records: one stack for every `for … in`, popped by ITEREND, RETURN and pcall's unwinding (1.10).
"""

import collections
import math
import os

from sofia import ast as A
from sofia.errors import CompileErrors, CompileError, SofiaError
from sofia.stdlib import arity
from sofia.interp import Interpreter, CallInfo, MAX_DEPTH, OVERFLOW, article
from sofia.values import (UNINIT, SList, SDict, Closure, Builtin, BoundMethod, SClass, SObj,
                          type_name, truthy, to_str, equal, fmt_num, is_func)

from .compiler import compile_module, CompileLimit
from .encode import COLON_NAMES
from . import sfc


class NoSelf:
    """The second internal value (2.0): GETMETHOD found a field value, so CALLM passes no self."""
    __slots__ = ()

    def __repr__(self):
        return '<self 없음>'


NOSELF = NoSelf()

OP_COUNTS = collections.Counter()      # executed instructions, for the coverage report (run_tests.py)


class Cell:
    __slots__ = ('regs', 'idx', 'value', 'open')

    def __init__(self, regs, idx):
        self.regs = regs
        self.idx = idx
        self.value = None
        self.open = True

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


def closed_cell(v):
    c = Cell(None, 0)
    c.open = False
    c.value = v
    return c


class VMClosure(Closure):
    __slots__ = ('proto', 'upvals')

    def __init__(self, proto, upvals):
        self.proto = proto
        self.upvals = upvals
        self.func = None
        self.env = None
        self.module = proto.module
        self.owner = None
        self.name = proto.name


class ColonFn:
    """GETCOLON's result: a str/list/dict function waiting for its receiver (CALLM)."""
    __slots__ = ('fn',)

    def __init__(self, fn):
        self.fn = fn


class VMFrame:
    __slots__ = ('cl', 'proto', 'regs', 'pc', 'file', 'name', 'hidden', 'cells', 'top', 'ret_a', 'ret_c',
                 'entry', 'counted')

    def __init__(self, cl, regs, hidden):
        p = cl.proto
        self.cl = cl
        self.proto = p
        self.regs = regs
        self.pc = 0
        self.file = p.module.file
        self.name = p.name
        self.hidden = hidden
        self.cells = {}
        self.top = 0
        self.ret_a = 0
        self.ret_c = 1
        self.entry = False
        self.counted = True

    @property
    def line(self):
        """1.11: the frame's line comes from its instruction position."""
        return self.proto.lines[self.pc - 1] if self.pc > 0 else self.proto.line


class VM(Interpreter):
    def __init__(self, root, out=None, err=None, lib_dirs=None):
        super().__init__(root, out, err, lib_dirs=lib_dirs)
        self.records = []                 # (target, frame): iteration records (1.10)
        vm = self

        def pcall(interp, args, info):    # 1.11: the protection point and the unwinding order
            arity(interp, info, args, 1, None)
            mark = (len(vm.frames), vm.depth, len(vm.records))
            try:
                return [True] + list(vm.call_value(args[0], list(args[1:])))
            except SofiaError as e:
                vm.unwind(*mark)
                return [False, e.msg]
            except RecursionError:        # Python's stack ran out before the depth limit: the same error,
                msg = vm.where() + OVERFLOW   # at the line running in the innermost frame (before the unwind)
                vm.unwind(*mark)
                return [False, msg]
        self.builtin_scope.names['pcall'].value = Builtin('pcall', pcall)
        self.host_api = []                # what the host registered: the .sfc host API hash (5장)
        self.last_sfc = None              # the bytes of the last program run (run.py --save)
        self.import_aliases = {}
        self.H = {name[3:]: getattr(self, name) for name in dir(self) if name.startswith('op_')}

    # ---------- host registration, recorded for the host API hash ----------
    def record_api(self, line, replace=False):
        api = getattr(self, 'host_api', None)
        if api is None:
            return
        if replace and api:
            api.pop()
        api.append(line)

    @staticmethod
    def api_member(name, v):
        """One member of a table, module or class for the host API hash: its kind and, for a host function,
        its signature (5.6)."""
        if isinstance(v, Builtin):
            return f'{name}:func({v.sig})' if v.sig is not None else f'{name}:func'
        return f'{name}:{type_name(v)}'

    def register_value(self, name, value):
        d = super().register_value(name, value)
        self.record_api(f'value {self.api_member(name, value)}')
        return d

    def register_func(self, name, fn, sig, display=None):
        d = super().register_func(name, fn, sig, display)
        self.record_api(f'func {name} {sig}', replace=True)
        return d

    def register_class(self, name, methods, fields=(), parent=None, module=None):
        cls = super().register_class(name, methods, fields, parent, module)
        ms = ','.join(sorted(self.api_member(m, cls.methods[m]) for m in methods))
        full = name if module is None else f'{module}.{name}'      # (a class in a host module: px.Image)
        pname = '' if parent is None else getattr(parent, 'api_name', parent.name)
        cls.api_name = full
        self.record_api(f"class {full} parent={pname} fields={','.join(fields)} methods={ms}",
                        replace=module is None)     # (register_value recorded a 'value' line to replace)
        return cls

    def register_table(self, name, table):
        d = super().register_table(name, table)
        self.record_api(f"table {name} {','.join(sorted(self.api_member(k, v) for k, v in table.items()))}")
        return d

    def register_module(self, name, table):
        m = super().register_module(name, table)
        self.record_api(f"module {name} {','.join(sorted(self.api_member(k, v) for k, v in table.items()))}")
        return m

    def src_of(self, node):
        """Nodes rebuilt from the .sfc diagnostic table carry their source text (2.3)."""
        text = getattr(node, '_text', None)
        if text is not None:
            return text
        return super().src_of(node)

    # The AST executor must never run here: everything goes through prototypes.
    def eval(self, *a):
        raise AssertionError('AST eval called inside the VM')

    exec = exec_stats = exec_block = eval_multi = eval_list = eval

    def unwind(self, nframes, depth, nrec):
        """1.11 order: close the open upvalues of the discarded frames, pop the iteration records, then drop
        the frames and restore the depth. (Python lists would keep closures working without the first step;
        a C value stack reuses the slots, so the prototype does it the C way.)"""
        for f in self.frames[nframes:]:
            if isinstance(f, VMFrame):
                for cell in f.cells.values():
                    cell.close()
                f.cells.clear()
        self.pop_records(nrec)
        del self.frames[nframes:]
        self.depth = depth

    def pop_records(self, n):
        while len(self.records) > n:
            t, _ = self.records.pop()
            if isinstance(t, (SList, SDict)):
                t.iterating -= 1

    # ---------- loading (1.8) ----------
    def alias_member(self, namespace, name, target, member):
        """A compile-time spelling for an existing export. SFC imports keep their real owner."""
        ns = self.host_modules[namespace]
        self.check_name_text(name)
        if ns.has_export(name) or not target.has_export(member):
            raise ValueError(f"invalid or duplicate binding {namespace}.{name}")
        key = member if target.is_builtin else target.exports[member]
        if not target.is_builtin and key.kind != 'class':
            raise ValueError(f"{member} must be a class")
        ns.builtin_names[name] = target.builtin_names.get(member)
        self.import_aliases[ns, name] = target, key

    def compile_program(self, relfile='main.sf', *, prelude=None, extensions=(), bindings=(), entry_source=None):
        """Compile the start file and everything it imports; returns the .sfc bytes (5장)."""
        early = []
        self.compiling.append(relfile)
        try:
            if prelude and prelude != relfile:
                if '/' in prelude or '\\' in prelude or not prelude.endswith('.sf'):
                    raise ValueError('prelude must be a root .sf file')
                early.append(self.compile_file(self.module_name_of(prelude), prelude))
            if self.errors:
                raise CompileErrors(self.errors, self.warnings)
            for namespace, name, member in bindings:
                self.alias_member(namespace, name, early[0], member)
            for namespace, name, source in extensions:
                label = f'<{namespace}.{name}>'
                ext = self.compile_source(label, label + '.sf', source)
                if self.errors:
                    raise CompileErrors(self.errors, self.warnings)
                self.alias_member(namespace, name, ext, name)
                early.append(ext)
        finally:
            self.compiling.pop()
        if self.errors:
            raise CompileErrors(self.errors, self.warnings)
        mod = (self.start_module(relfile) if entry_source is None else
               self.compile_source(self.module_name_of(relfile), relfile, entry_source))
        if self.errors:
            raise CompileErrors(self.errors, self.warnings)
        for m in list(self.modules.values()):
            if not m.is_builtin and m.ast is not None and getattr(m, 'proto', None) is None:
                try:
                    compile_module(m)
                except CompileLimit as e:                  # 명세 8.7
                    raise CompileErrors([CompileError(m.file, e.line, e.msg)], self.warnings)
                m.deps = [st.module for st in m.ast.stats       # 1.8: the initialization order
                          if isinstance(st, A.Import) and st.module is not None and not st.module.is_builtin]
                for entry in m.imports:
                    if entry.module.is_builtin:
                        target = self.import_aliases.get((entry.module, entry.key))
                        if target:
                            entry.module, entry.key = target
        if early:
            mod.deps = list(dict.fromkeys(early + mod.deps))
        return sfc.dump(self, mod)

    def run_main(self, relfile='main.sf'):
        """6단계: every program runs from its .sfc bytes. The compiled modules (with their AST and source)
        are dropped first, so nothing the VM runs can reach them."""
        data = self.compile_program(relfile)
        for name in [n for n, m in self.modules.items() if not m.is_builtin]:
            del self.modules[name]
        self.run_sfc(data)

    def run_sfc(self, data):
        mods = sfc.load(self, data)        # kept apart from self.modules, which the compiler uses (a second
        self.last_sfc = bytes(data)        # run_main compiles its imports again)
        self.run_loaded(mods[0])

    def run_loaded(self, start):
        """The loaded program from its start module: every module body in order, then func main()."""
        mark = (len(self.frames), self.depth, len(self.records))
        try:
            self.execute_module(start)
            if start.main_slot >= 0:
                fn = start.slots[start.main_slot]
                if not isinstance(fn, VMClosure):          # 6.3: only a damaged file gets here
                    raise sfc.BytecodeError("bytecode file is damaged: the 'main' slot does not hold a function")
                self.through_c(self.call_closure, fn, [], None)     # (the host calls main: sf_callslot)
        except RecursionError:
            msg = self.where() + OVERFLOW
            self.unwind(*mark)
            raise SofiaError(msg) from None
        except BaseException:
            # an error nobody caught leaves the VM as it was (C: sf_protect at the top): no frames of this
            # run in a later traceback, no list left "being looped over"
            self.unwind(*mark)
            raise

    def execute_module(self, mod):
        """1.8: a module's body after the bodies of the modules it imports. A list, not Python recursion
        (sfc.py and the C VM do the same): a chain of imports is as long as the program likes."""
        if mod.executed or mod.is_builtin:
            return
        mod.executed = True
        todo = [[mod, 0]]                     # (module, the next import to look at)
        while todo:
            top = todo[-1]
            m, i = top
            if i < len(m.deps):
                top[1] = i + 1
                dep = m.deps[i]
                if not (dep.executed or dep.is_builtin):
                    dep.executed = True
                    todo.append([dep, 0])
            else:
                todo.pop()
                self.through_c(self.run, VMClosure(m.proto, []), [], None, False, True)   # (C: run_body)

    # ---------- calls from Python (1.12) ----------
    def call_value(self, fv, args, node=None, fnode=None):
        """A call from a standard or host function (C: sf_callslot): a loop of its own, counted (MAX_CCALLS)."""
        if isinstance(fv, VMClosure):
            return self.through_c(self.call_closure, fv, args, None)
        if isinstance(fv, BoundMethod):
            return self.through_c(self.call_closure, fv.method, args, fv.obj)
        return super().call_value(fv, args, node, fnode)

    def call_closure(self, clo, args, self_obj):
        if isinstance(clo, Builtin):                      # native method of a host class
            return clo.fn(self, [self_obj] + list(args), CallInfo(clo.display, None, None))
        if self.depth >= MAX_DEPTH:
            self.raise_here(OVERFLOW)
        return self.run(clo, list(args), self_obj)

    def instantiate(self, cls, args, from_c=False):
        """from_c: called from a standard or host function, so init is a loop of its own too (C: sf_callslot);
        from CALL, init is a frame of this loop (the C VM's ctor frame). Field defaults always run in a loop
        of their own (C: call_hidden), counted in MAX_CCALLS."""
        o = SObj(cls)
        for name, _ in cls.fields:
            o.fields[name] = None
        for d in getattr(cls, 'defaults', ()):           # parent first, hidden frames (1.9)
            self.through_c(self.run, d, [o], None, True)
        init = cls.methods.get('init')
        if init is not None and from_c:
            self.through_c(self.call_closure, init, args, o)
        elif init is not None:
            self.call_closure(init, args, o)
        elif args:
            n = len(args)
            self.raise_here(f"class '{cls.name}' has no init; got {n} argument{'s' if n != 1 else ''}")
        return o

    def run(self, cl, args, self_obj=None, hidden=False, body=False):
        f = self.push_frame(cl, args, self_obj, hidden, counted=not (hidden or body))
        f.entry = True
        return self.loop(f)

    def push_frame(self, cl, args, self_obj, hidden=False, counted=True):
        p = cl.proto
        regs = [None] * max(p.nregs, 1)
        k = 0
        if p.is_method:
            regs[0] = self_obj
            k = 1
        np = p.nparams - k
        n = len(args)
        for i in range(np):
            regs[k + i] = args[i] if i < n else None
        if p.rest:
            regs[p.nparams] = SList(list(args[np:]))
        f = VMFrame(cl, regs, hidden)
        f.counted = counted
        self.frames.append(f)
        if counted:
            self.depth += 1
        return f

    # ---------- the loop ----------
    def loop(self, f):
        H = self.H
        counts = OP_COUNTS
        while True:
            ins = f.proto.code[f.pc]
            f.pc += 1
            counts[ins[0]] += 1
            r = H[ins[0]](f, ins)
            if r is not None:
                if r.__class__ is list:
                    return r
                f = r

    def place(self, f, a, c, vals):
        regs = f.regs
        if c == 0:
            n = len(vals)
            need = a + n
            if need > len(regs):
                regs.extend([None] * (need - len(regs)))
            regs[a:need] = vals
            f.top = need
        else:
            for i in range(c - 1):
                regs[a + i] = vals[i] if i < len(vals) else None

    def diag(self, f):
        return f.proto.diag[f.pc - 1]

    def node(self, f):
        d = f.proto.diag[f.pc - 1]
        return d.node if d is not None else None

    def make_closure(self, f, child, cls=None):
        ups = []
        for kind, k, _ in child.upvals:
            if kind == 'class':
                ups.append(closed_cell(cls))
            elif kind == 'reg':
                cell = f.cells.get(k)
                if cell is None:
                    cell = Cell(f.regs, k)
                    f.cells[k] = cell
                ups.append(cell)
            else:
                ups.append(f.cl.upvals[k])
        return VMClosure(child, ups)

    def invoke(self, f, a, c, fv, args, diag):
        """CALL and CALLM without self: a Sofia function gets a frame in this loop (1.3)."""
        if isinstance(fv, VMClosure):
            if self.depth >= MAX_DEPTH:
                self.raise_here(OVERFLOW)
            nf = self.push_frame(fv, args, None)
            nf.ret_a, nf.ret_c = a, c
            return nf
        if isinstance(fv, BoundMethod):
            return self.invoke_method(f, a, c, fv.method, fv.obj, args)
        if isinstance(fv, Builtin):
            res = fv.fn(self, args, CallInfo(fv.display, None, diag.node))
        elif isinstance(fv, SClass):
            res = [self.instantiate(fv, args)]
        else:
            res = self.call_plain(fv, args, diag.node, diag.fnode)    # raises 'cannot call …'
        self.place(f, a, c, res)
        return None

    def invoke_method(self, f, a, c, m, obj, args):
        if isinstance(m, VMClosure):
            if self.depth >= MAX_DEPTH:
                self.raise_here(OVERFLOW)
            nf = self.push_frame(m, args, obj)
            nf.ret_a, nf.ret_c = a, c
            return nf
        res = m.fn(self, [obj] + list(args), CallInfo(m.display, None, None))
        self.place(f, a, c, res)
        return None

    # ---------- 값 넣기 ----------
    def op_MOVE(self, f, ins):
        f.regs[ins[1]] = f.regs[ins[2]]

    def op_LOADK(self, f, ins):
        f.regs[ins[1]] = f.proto.consts[ins[2]]

    def op_LOADNIL(self, f, ins):
        a = ins[1]
        for i in range(ins[2]):
            f.regs[a + i] = None

    def op_LOADBOOL(self, f, ins):
        f.regs[ins[1]] = bool(ins[2])

    def op_LOADUNINIT(self, f, ins):
        f.regs[ins[1]] = UNINIT

    # ---------- 이름 ----------
    def marked(self, f, a):
        """6장: a module slot or an upvalue may hold the 'declared later' marker, which the verifier cannot
        follow. The compiler always checks such a read with CHKINIT right after it, so any other read that
        gets the marker comes from a damaged file."""
        nxt = f.proto.code[f.pc] if f.pc < len(f.proto.code) else None
        if nxt is None or nxt[0] != 'CHKINIT' or nxt[1] != a:
            raise sfc.BytecodeError("bytecode file is damaged: a name read before its declaration without CHKINIT")

    def op_GETUPVAL(self, f, ins):
        v = f.regs[ins[1]] = f.cl.upvals[ins[2]].get()
        if v is UNINIT:
            self.marked(f, ins[1])

    def op_SETUPVAL(self, f, ins):
        f.cl.upvals[ins[2]].set(f.regs[ins[1]])

    def op_GETMOD(self, f, ins):
        v = f.regs[ins[1]] = f.proto.module.slots[ins[2]]
        if v is UNINIT:
            self.marked(f, ins[1])

    def op_SETMOD(self, f, ins):
        f.proto.module.slots[ins[2]] = f.regs[ins[1]]

    def op_GETIMPORT(self, f, ins):
        e = f.proto.module.imports[ins[2]]
        t = e.module
        if t.is_builtin:
            f.regs[ins[1]] = t.builtin_names[e.key]
        else:
            v = f.regs[ins[1]] = t.slots[e.key]      # the live value (1.5); the .sfc keeps the slot number
            if v is UNINIT:
                self.marked(f, ins[1])

    def op_GETBUILTIN(self, f, ins):
        f.regs[ins[1]] = f.proto.module.symvals[ins[2]]

    def op_CHKINIT(self, f, ins):
        if f.regs[ins[1]] is UNINIT:
            d = self.diag(f)                     # name and kind come from the diagnostic table (2.3)
            if d.cls:
                self.raise_at(d.node, f"class '{d.name}' used before its declaration")
            self.raise_at(d.node, f"'{d.name}' used before its declaration")

    # ---------- 연산 ----------
    def arith_op(self, f, ins, sym):
        x, y = f.regs[ins[2]], f.regs[ins[3]]
        f.regs[ins[1]] = self.arith(sym, x, y, self.node(f))

    def op_ADD(self, f, ins):
        x, y = f.regs[ins[2]], f.regs[ins[3]]
        if x.__class__ is float and y.__class__ is float:
            f.regs[ins[1]] = x + y
        else:
            f.regs[ins[1]] = self.arith('+', x, y, self.node(f))

    def op_SUB(self, f, ins):
        x, y = f.regs[ins[2]], f.regs[ins[3]]
        if x.__class__ is float and y.__class__ is float:
            f.regs[ins[1]] = x - y
        else:
            f.regs[ins[1]] = self.arith('-', x, y, self.node(f))

    def op_MUL(self, f, ins):
        self.arith_op(f, ins, '*')

    def op_DIV(self, f, ins):
        self.arith_op(f, ins, '/')

    def op_IDIV(self, f, ins):
        self.arith_op(f, ins, '//')

    def op_MOD(self, f, ins):
        self.arith_op(f, ins, '%')

    # format 2 (바이트코드.md 9.3): K(C) is a number (the verifier checks); k = 1: it is the left operand
    def arith_k(self, f, ins, sym):
        x, y = f.regs[ins[2]], f.proto.consts[ins[3]]
        if ins[4]:
            x, y = y, x
        if x.__class__ is float and y.__class__ is float and sym in ('+', '-'):
            f.regs[ins[1]] = x + y if sym == '+' else x - y
        else:
            f.regs[ins[1]] = self.arith(sym, x, y, self.node(f))

    def op_ADDK(self, f, ins):
        self.arith_k(f, ins, '+')

    def op_SUBK(self, f, ins):
        self.arith_k(f, ins, '-')

    def op_MULK(self, f, ins):
        self.arith_k(f, ins, '*')

    def op_DIVK(self, f, ins):
        self.arith_k(f, ins, '/')

    def op_IDIVK(self, f, ins):
        self.arith_k(f, ins, '//')

    def op_MODK(self, f, ins):
        self.arith_k(f, ins, '%')

    def op_EQK(self, f, ins):
        r = equal(f.regs[ins[2]], f.proto.consts[ins[3]])
        f.regs[ins[1]] = (not r) if ins[4] else r

    def op_LTK(self, f, ins):
        f.regs[ins[1]] = self.compare('>' if ins[4] else '<', f.regs[ins[2]], f.proto.consts[ins[3]], self.node(f))

    def op_LEK(self, f, ins):
        f.regs[ins[1]] = self.compare('>=' if ins[4] else '<=', f.regs[ins[2]], f.proto.consts[ins[3]], self.node(f))

    def op_UNM(self, f, ins):
        v = f.regs[ins[2]]
        if not isinstance(v, float):
            hint = '; convert with toNum()' if isinstance(v, str) else ''
            self.raise_at(self.node(f), f'cannot negate {type_name(v)}{hint}')
        f.regs[ins[1]] = -v

    def op_NOT(self, f, ins):
        f.regs[ins[1]] = not truthy(f.regs[ins[2]])

    def op_EQ(self, f, ins):
        r = equal(f.regs[ins[2]], f.regs[ins[3]])
        f.regs[ins[1]] = (not r) if ins[4] else r

    def op_LT(self, f, ins):
        f.regs[ins[1]] = self.compare('>' if ins[4] else '<', f.regs[ins[2]], f.regs[ins[3]], self.node(f))

    def op_LE(self, f, ins):
        f.regs[ins[1]] = self.compare('>=' if ins[4] else '<=', f.regs[ins[2]], f.regs[ins[3]], self.node(f))

    # ---------- 문자열 ----------
    def op_TOSTR(self, f, ins):
        f.regs[ins[1]] = to_str(self, f.regs[ins[2]])

    def op_CONCAT(self, f, ins):
        b = ins[2]
        f.regs[ins[1]] = ''.join(f.regs[b:b + ins[3]])

    # ---------- 흐름 ----------
    def op_JMP(self, f, ins):
        f.pc += ins[1]

    def op_TEST(self, f, ins):
        if truthy(f.regs[ins[1]]) != bool(ins[2]):
            f.pc += 1

    def op_TESTSET(self, f, ins):
        v = f.regs[ins[2]]
        if truthy(v) == bool(ins[3]):
            f.regs[ins[1]] = v
        else:
            f.pc += 1

    def op_TESTNIL(self, f, ins):
        if (f.regs[ins[1]] is None) != bool(ins[2]):
            f.pc += 1

    def op_CLOSE(self, f, ins):
        a = ins[1]
        for k in [k for k in f.cells if k >= a]:
            f.cells.pop(k).close()

    def op_FORPREP(self, f, ins):
        a = ins[1]
        regs = f.regs
        st = self.node(f)
        start = self.num_for_value(regs[a], 'start', st)
        stop = self.num_for_value(regs[a + 1], 'end', st)
        step = self.num_for_value(regs[a + 2], 'step', st)
        if step == 0:
            self.raise_at(st, "'for' step cannot be 0")
        for what, v in (('start', start), ('step', step)):
            if v != v or v in (math.inf, -math.inf):
                self.raise_at(st, f"'for' {what} must be a finite num (got {fmt_num(v)})")
        if stop != stop:
            self.raise_at(st, "'for' end cannot be nan")
        if (start <= stop) if step > 0 else (start >= stop):
            regs[a + 3] = start
        else:
            f.pc += ins[2]

    def op_FORLOOP(self, f, ins):
        a = ins[1]
        regs = f.regs
        i = regs[a] + regs[a + 2]
        if i == regs[a] and math.isfinite(regs[a + 1]):
            if i == regs[a + 1]:
                return
            self.raise_here("'for' step is too small to change the loop variable")
        regs[a] = i
        if (i <= regs[a + 1]) if regs[a + 2] > 0 else (i >= regs[a + 1]):
            regs[a + 3] = i
            f.pc -= ins[2]                       # Bx back to the body

    def op_ITERPREP1(self, f, ins):
        self.iterprep(f, ins, 1)

    def op_ITERPREP2(self, f, ins):
        self.iterprep(f, ins, 2)

    def iterprep(self, f, ins, n):
        a = ins[1]
        regs = f.regs
        v = regs[a]
        st = self.node(f)
        if isinstance(v, SList):
            length = len(v.items)
        elif isinstance(v, SDict):
            if n != 2:
                self.raise_at(st, 'a dict needs two loop names; use for k, v in d, or for k in d:keys()')
            keys = list(v.d.keys())
            length = len(keys)
        elif isinstance(v, str):
            length = len(v)
        elif is_func(v):
            self.raise_at(st, f'cannot loop over a func; did you mean {self.src_of(st.expr)}()?')
        else:
            self.raise_at(st, f'cannot loop over {article(v)}')
        self.records.append((v, f))           # every target, strings too (1.10)
        if isinstance(v, (SList, SDict)):
            v.iterating += 1
        regs[a + 1] = 0.0
        regs[a + 2] = keys if isinstance(v, SDict) else float(length)
        if length == 0:
            f.pc += ins[2]
            return
        self.fill(v, regs, a, 0)
        regs[a + 1] = 1.0

    def op_ITERNEXT(self, f, ins):
        a = ins[1]
        regs = f.regs
        v = regs[a]
        pos = int(regs[a + 1])
        if isinstance(v, SList):
            more = pos < len(v.items)
        elif isinstance(v, SDict):
            more = pos < len(regs[a + 2])
        else:
            more = pos < len(v)
        if more:
            self.fill(v, regs, a, pos)
            regs[a + 1] = float(pos + 1)
            f.pc -= ins[2]                       # Bx back to the body

    @staticmethod
    def fill(v, regs, a, pos):
        """R(A+3) position or key, R(A+4) element, character or value. One loop name is R(A+4) (4.2)."""
        if isinstance(v, SDict):
            k = regs[a + 2][pos]
            if k not in v.d:                    # the loop's dict cannot lose a key (명세 3.4): a damaged file
                raise sfc.BytecodeError('bytecode file is damaged: a for … in loop lost its dict')
            regs[a + 3] = k
            regs[a + 4] = v.d[k]
            return
        regs[a + 3] = float(pos)
        regs[a + 4] = v.items[pos] if isinstance(v, SList) else v[pos]

    def op_ITEREND(self, f, ins):
        t, _ = self.records.pop()
        if isinstance(t, (SList, SDict)):
            t.iterating -= 1

    # ---------- 만들기 ----------
    def op_NEWLIST(self, f, ins):
        f.regs[ins[1]] = SList([])

    def op_NEWDICT(self, f, ins):
        f.regs[ins[1]] = SDict({})

    def op_SETLIST(self, f, ins):
        a, n = ins[1], ins[2]
        vals = f.regs[a + 1:a + 1 + n] if n else f.regs[a + 1:f.top]
        f.regs[a].items.extend(vals)

    def op_DICTADD(self, f, ins):
        a, b, c, k = ins[1], ins[2], ins[3], ins[4]
        d = f.regs[a]
        key = f.proto.consts[b] if k else f.regs[b]
        v = f.regs[c]
        e = self.node(f)
        # 명세 2.4: the checks when the pair is put in
        if not isinstance(key, str):
            self.raise_at(e, f'dict key must be a str (got {type_name(key)})')
        if key in d.d:
            self.raise_at(e, f"duplicate key '{key}' in dict literal")
        if v is None:
            self.raise_at(e, f"cannot store nil at key '{key}' in dict literal; leave the key out")
        d.d[key] = v

    def op_LOCK(self, f, ins):
        v = f.regs[ins[1]]
        d = self.diag(f)
        name, st = d.name, d.node
        if isinstance(v, SList):
            for k, x in enumerate(v.items):
                if isinstance(x, (SList, SDict, SObj)):
                    self.raise_at(st, f"cannot store {article(x)} at index {k} in const list '{name}'; use let")
        else:
            for k, x in v.d.items():
                if isinstance(x, (SList, SDict, SObj)):
                    self.raise_at(st, f"cannot store {article(x)} at key '{k}' in const dict '{name}'; use let")
        v.locked = True

    def op_CHKCONST(self, f, ins):
        v = f.regs[ins[1]]
        if isinstance(v, (SList, SDict, SObj)):
            name = self.diag(f).name
            what = 'an obj' if isinstance(v, SObj) else f'a non-literal {type_name(v)}'
            self.raise_at(self.node(f), f"cannot initialize const '{name}' with {what}; use let")

    def op_CLOSURE(self, f, ins):
        f.regs[ins[1]] = self.make_closure(f, f.proto.protos[ins[2]])

    def op_CLASS(self, f, ins):
        a = ins[1]
        desc = f.proto.classes[ins[2]]
        st = desc.node
        parent = None
        if desc.has_parent:
            parent = f.regs[a + 1]
            if not isinstance(parent, SClass):
                self.raise_at(st, f"class '{desc.name}': parent is not a class (got {type_name(parent)})")
        cls = SClass(desc.name, parent, None)
        cls.defaults = []
        if parent is not None:
            cls.fields = list(parent.fields)
            cls.field_names = set(parent.field_names)
            cls.methods = dict(parent.methods)
            cls.defaults = list(getattr(parent, 'defaults', ()))
            # 명세 6.3: always checked here (cheap, once per class). A file cannot vouch for the layout.
            for n, _ in desc.fields:
                if n in parent.field_names or n in parent.methods:
                    self.raise_at(st, f"duplicate member '{n}' in class '{desc.name}'")
            for m, _ in desc.methods:
                if m in parent.field_names:
                    self.raise_at(st, f"duplicate member '{m}' in class '{desc.name}'")
        for n, _ in desc.fields:
            cls.fields.append((n, None))
            cls.field_names.add(n)
        for m, pi in desc.methods:
            cls.methods[m] = self.make_closure(f, f.proto.protos[pi], cls)
        for pi in desc.default_protos:
            cls.defaults.append(self.make_closure(f, f.proto.protos[pi], cls))
        f.regs[a] = cls

    # ---------- 인덱스·필드 ----------
    def op_GETINDEX(self, f, ins):
        f.regs[ins[1]] = self.get_index(f.regs[ins[2]], f.regs[ins[3]], self.node(f))

    def op_SETINDEX(self, f, ins):
        self.set_index(f.regs[ins[1]], f.regs[ins[2]], f.regs[ins[3]], self.node(f))

    def op_GETFIELD(self, f, ins):
        f.regs[ins[1]] = self.get_field(f.regs[ins[2]], f.proto.fields[ins[3]], self.node(f))

    def op_SETFIELD(self, f, ins):
        self.set_field(f.regs[ins[1]], f.proto.fields[ins[2]], f.regs[ins[3]], self.node(f))

    def slot_name(self, o, s):
        """6장: the verifier cannot prove the layout GETSLOT assumes, so it is checked when it runs. Only a
        damaged file can fail here."""
        if not isinstance(o, SObj) or not 0 <= s < len(o.cls.fields):
            raise sfc.BytecodeError('bytecode file is damaged: GETSLOT/SETSLOT on a value without that slot')
        return o.cls.fields[s][0]

    def op_GETSLOT(self, f, ins):
        o = f.regs[ins[2]]
        name = self.slot_name(o, ins[3])
        f.regs[ins[1]] = o.fields[name]

    def op_SETSLOT(self, f, ins):
        o = f.regs[ins[1]]
        name = self.slot_name(o, ins[2])
        o.fields[name] = f.regs[ins[3]]

    # ---------- 호출 ----------
    def op_CALL(self, f, ins):
        a, b, c = ins[1], ins[2], ins[3]
        regs = f.regs
        args = regs[a + 1:a + b] if b else regs[a + 1:f.top]
        return self.invoke(f, a, c, regs[a], args, self.diag(f))

    def op_GETMETHOD(self, f, ins):
        a = ins[1]
        regs = f.regs
        o = regs[ins[2]]                       # read first: B may be A
        name = f.proto.fields[ins[3]]
        node = self.node(f)
        if isinstance(o, SObj):
            if name in o.fields:
                regs[a] = o.fields[name]
                regs[a + 1] = NOSELF
                return
            m = o.cls.methods.get(name)
            if m is None:
                self.field_not_found(o, name, node)
            regs[a] = m
            regs[a + 1] = o
            return
        regs[a] = self.get_field(o, name, node)
        regs[a + 1] = NOSELF

    def op_GETCOLON(self, f, ins):
        a = ins[1]
        regs = f.regs
        o = regs[ins[2]]
        name = COLON_NAMES[ins[3]]               # C: the fixed name table (4.2)
        d = self.diag(f)
        t = type_name(o)
        if t == 'obj':
            self.raise_at(d.node, f"obj value cannot use ':'; use {d.recv or 'x'}.{name}(...)")
        if t not in ('str', 'list', 'dict'):
            self.raise_at(d.node, f'{t} value has no functions')
        fn = self.std.colon[t].get(name)
        if fn is None:
            self.raise_at(d.node, f"{t} value has no function '{name}'")
        regs[a + 1] = o
        regs[a] = ColonFn(fn)

    def op_GETSUPER(self, f, ins):
        a = ins[1]
        cls = f.regs[a]
        name = f.proto.consts[ins[2]]
        if not isinstance(cls, SClass) or cls.parent is None:      # 6.3: only a damaged file gets here
            raise sfc.BytecodeError('bytecode file is damaged: GETSUPER without a class that has a parent')
        me = f.regs[a + 1]
        k = me.cls if isinstance(me, SObj) else None
        while k is not None and k is not cls:
            k = k.parent
        if k is None:
            raise sfc.BytecodeError('bytecode file is damaged: GETSUPER without an object of that class')
        parent = cls.parent
        m = parent.methods.get(name) if parent is not None else None
        if m is None:
            self.raise_at(self.node(f), f"method '{name}' not found in parent class '{parent.name}'")
        f.regs[a] = m

    def op_CALLM(self, f, ins):
        a, b, c = ins[1], ins[2], ins[3]
        regs = f.regs
        fv, recv = regs[a], regs[a + 1]
        args = regs[a + 2:a + b] if b else regs[a + 2:f.top]
        d = self.diag(f)
        if recv is NOSELF:
            return self.invoke(f, a, c, fv, args, d)
        if fv.__class__ is ColonFn:
            fn = fv.fn                            # (not fv.fn.__call__: that enters the function through C, and
            #                                        Python's own C recursion limit came before depth 1000)
            res = fn(self, recv, args, CallInfo(d.name or 'x', d.recv or 'x', d.node))
            self.place(f, a, c, res)
            return None
        return self.invoke_method(f, a, c, fv, recv, args)

    def op_RETURN(self, f, ins):
        a, b = ins[1], ins[2]
        regs = f.regs
        vals = regs[a:a + b - 1] if b else regs[a:f.top]
        for cell in f.cells.values():
            cell.close()
        recs = self.records
        while recs and recs[-1][1] is f:
            t, _ = recs.pop()
            if isinstance(t, (SList, SDict)):
                t.iterating -= 1
        self.frames.pop()
        if f.counted:
            self.depth -= 1
        if f.entry:
            return list(vals)
        caller = self.frames[-1]
        self.place(caller, f.ret_a, f.ret_c, vals)
        return caller
