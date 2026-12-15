"""Tree-walking interpreter (언어명세 5장, 6장, 7장, 8.4)."""

import math
import os
import re
import sys

from . import ast as A
from .checker import Checker, Decl, Scope
from .errors import CompileError, CompileErrors, SofiaError, OVERFLOW
from .parser import parse_source
from .stdlib_names import TYPE_FUNCS, did_you_mean
from .values import (UNINIT, SList, SDict, Closure, Builtin, BoundMethod, SClass, SObj,
                     type_name, truthy, to_str, equal, fmt_num, is_func)

MAX_DEPTH = 1000
MAX_CCALLS = 200     # 명세 5.5: calls made from inside a standard or host function, one inside another (pcall,
                     # map, sort, toStr, field defaults; the C VM's loops on the C stack, SF_MAX_CCALLS)


def article(v):
    """'a list', 'a dict', 'an obj' for const messages (명세 4.3)."""
    return 'an obj' if isinstance(v, SObj) else f'a {type_name(v)}'


class Env:
    __slots__ = ('vars', 'parent')

    def __init__(self, parent=None):
        self.vars = {}
        self.parent = parent

    def find(self, decl):
        e = self
        while e is not None:
            if decl in e.vars:
                return e
            e = e.parent
        return None


class RetSig:
    __slots__ = ('values',)

    def __init__(self, values):
        self.values = values


BREAK = object()
CONTINUE = object()


class Frame:
    __slots__ = ('file', 'line', 'name', 'hidden')

    def __init__(self, file, line, name, hidden=False):
        self.file = file
        self.line = line
        self.name = name
        self.hidden = hidden      # field defaults: gives the position, not shown in traceback


class CallInfo:
    """What a builtin needs to write messages: its shown name, the receiver's source text."""
    __slots__ = ('display', 'recv_src', 'node')

    def __init__(self, display, recv_src=None, node=None):
        self.display = display
        self.recv_src = recv_src
        self.node = node


class Module:
    def __init__(self, name, file, path):
        self.name = name          # 'geom', 'util.text'
        self.file = file          # shown in messages: 'main.sf', 'util/text.sf'
        self.path = path
        self.ast = None
        self.exports = {}
        self.env = None
        self.executed = False
        self.is_builtin = False
        self.builtin_names = {}
        self.src = ''

    def has_export(self, name):
        return name in self.exports or (self.is_builtin and name in self.builtin_names)


class Interpreter:
    def __init__(self, root, out=None, err=None, lib_dirs=None):
        from . import stdlib
        self.root = root
        self.lib_dirs = [os.path.abspath(d) for d in (lib_dirs or ()) if d]
        self.out = out or sys.stdout
        self.err = err or sys.stderr
        self.modules = {}
        self.directory_cache = {}
        self.compiling = []
        self.frames = []
        self.depth = 0
        self.ccalls = 0           # calls through a standard function, one inside another (MAX_CCALLS)
        self.warnings = []
        self.errors = []
        self.builtin_scope = Scope(None, 'builtin', None)
        self.builtin_env = Env()
        self.std = stdlib.install(self)
        self.host_modules = {}

    # ---------- loading (명세 7.3) ----------
    # A module is its file: self.modules and self.compiling are keyed by the file's path in the project
    # folder ('ui/button.sf', 'lib/effect/main.sf'), so `import a.c` and `import .c` read one module.
    def module_file(self, path):
        return path.replace('.', '/') + '.sf'

    @staticmethod
    def module_name_of(rel):
        """The module's name in messages: its path without .sf, '/' -> '.'; a library's entry
        lib/<n>/main.sf is lib.<n>."""
        parts = rel[:-3].split('/')
        if len(parts) == 3 and parts[0] == 'lib' and parts[2] == 'main':
            return 'lib.' + parts[1]
        return '.'.join(parts)

    @staticmethod
    def base_of(rel):
        """A file's base folder: lib/<n>/ for a file of the library lib/<n>/, else the project folder."""
        parts = rel.split('/')
        return f'lib/{parts[1]}/' if len(parts) >= 3 and parts[0] == 'lib' else ''

    def _on_disk_at(self, base_dir, rel):
        from . import disk_name
        d, out, case = base_dir, [], False
        for p in rel.split('/'):
            real = disk_name(d, p, self.directory_cache)
            if real is None:
                return 'missing', None
            case = case or real != p
            out.append(real)
            d = os.path.join(d, real)
        return ('case', '/'.join(out)) if case else ('ok', rel)

    def _project_owns_library(self, n):
        st, _ = self._on_disk_at(self.root, 'lib')
        if st == 'case':
            return True
        if st == 'ok':
            if self._on_disk_at(self.root, f'lib/{n}')[0] != 'missing':
                return True
            if self._on_disk_at(self.root, f'lib/{n}.sf')[0] != 'missing':
                return True
        return False

    def _mounted_lib_dir(self, n):
        if not self.lib_dirs or self._project_owns_library(n):
            return None
        for d in self.lib_dirs:
            if not os.path.isdir(d):
                continue
            if self._on_disk_at(d, n)[0] != 'missing' or self._on_disk_at(d, f'{n}.sf')[0] != 'missing':
                return d
        return None

    def _disk_path_and_rel(self, rel):
        parts = rel.split('/')
        if self.lib_dirs and len(parts) >= 2 and parts[0] == 'lib':
            n = parts[1][:-3] if (len(parts) == 2 and parts[1].endswith('.sf')) else parts[1]
            mdir = self._mounted_lib_dir(n)
            if mdir is not None:
                return mdir, '/'.join(parts[1:]), 'lib/'
        return self.root, rel, ''

    def _full_path(self, rel):
        base_dir, sub_rel, _ = self._disk_path_and_rel(rel)
        return os.path.join(base_dir, sub_rel)

    def on_disk(self, rel):
        """('ok', rel) when every part of rel exists spelled so; ('case', spelling on disk) when one part
        differs only in case; ('missing', None)."""
        base_dir, sub_rel, prefix = self._disk_path_and_rel(rel)
        st, real = self._on_disk_at(base_dir, sub_rel)
        if st == 'case':
            return 'case', prefix + real
        if st == 'ok':
            return 'ok', rel
        return 'missing', None

    def library_error(self, n):
        """명세 7.3: lib/<n>/ must be a folder holding main.sf (both spelled exactly so)."""
        if not self._project_owns_library(n):
            mdir = self._mounted_lib_dir(n)
            if mdir is not None:
                st, real = self._on_disk_at(mdir, n)
                if st == 'case':
                    return f"module path 'lib/{n}' differs in case from 'lib/{real}'; use import lib.{real}"
                as_file = self._on_disk_at(mdir, f'{n}.sf')[0] != 'missing'
                if st == 'ok' and os.path.isdir(os.path.join(mdir, n)):
                    if as_file:
                        return f"library '{n}' has both lib/{n}.sf and lib/{n}/main.sf; remove lib/{n}.sf"
                    st, real = self._on_disk_at(mdir, f'{n}/main.sf')
                    if st == 'case':
                        return f"library entry 'lib/{real}' differs in case from 'lib/{n}/main.sf'; rename it to main.sf"
                    if st == 'missing':
                        return f"library '{n}' has no main.sf; add lib/{n}/main.sf"
                    return None
                if as_file:
                    return f"library '{n}' is a file; move it to lib/{n}/main.sf"
            return f"library '{n}' not found (lib/{n}/main.sf)"

        st, real = self._on_disk_at(self.root, 'lib')
        if st == 'case':
            return f"library folder '{real}' differs in case from 'lib'; rename it to lib"
        if st == 'ok':
            st, real = self._on_disk_at(self.root, f'lib/{n}')
            if st == 'case':
                return f"module path 'lib/{n}' differs in case from '{real}'; use import lib.{real.split('/')[1]}"
            as_file = self._on_disk_at(self.root, f'lib/{n}.sf')[0] != 'missing'
            if st == 'ok' and os.path.isdir(os.path.join(self.root, 'lib', n)):
                if as_file:
                    return f"library '{n}' has both lib/{n}.sf and lib/{n}/main.sf; remove lib/{n}.sf"
                st, real = self._on_disk_at(self.root, f'lib/{n}/main.sf')
                if st == 'case':
                    return f"library entry '{real}' differs in case from 'lib/{n}/main.sf'; rename it to main.sf"
                if st == 'missing':
                    return f"library '{n}' has no main.sf; add lib/{n}/main.sf"
                return None
            if as_file:
                return f"library '{n}' is a file; move it to lib/{n}/main.sf"
        return f"library '{n}' not found (lib/{n}/main.sf)"

    def start_error(self, relfile):
        """A start file is a .sf source file (명세 0장); inside lib/ it must belong to a library (7.3)."""
        if not relfile.endswith('.sf'):
            return "a source file's name ends in .sf"
        parts = relfile.split('/')
        if parts[0] != 'lib' or len(parts) < 2:
            return None
        if len(parts) == 2:
            n = parts[1][:-3]
            return f"library '{n}' is a file; move it to lib/{n}/main.sf"
        return self.library_error(parts[1])

    def compile_file(self, name, relfile):
        full = self._full_path(relfile)
        try:
            with open(full, 'rb') as f:
                raw = f.read()
        except OSError as e:
            msg = f'cannot open source file: {e.strerror}'
            raise CompileErrors([CompileError(relfile, 1, msg)], self.warnings) from None
        try:                                        # (line ends as open()'s text mode gave them)
            src = raw.decode('utf-8').replace('\r\n', '\n').replace('\r', '\n')
        except UnicodeDecodeError as e:             # 명세 8.2, at the line of the first bad byte
            line = raw.count(b'\n', 0, e.start) + raw.count(b'\r', 0, e.start) - raw.count(b'\r\n', 0, e.start) + 1
            self.errors.append(CompileError(relfile, line,
                                            'invalid UTF-8 in source file'))
            mod = self.modules[relfile] = Module(name, relfile, full)
            return mod
        if src.startswith('﻿'):
            src = src[1:]
        return self.compile_source(name, relfile, src, full)

    def compile_source(self, name, relfile, src, full=None):
        """Check an in-memory host module with the same rules as a source file."""
        mod = Module(name, relfile, full)
        mod.src = src
        # a.b.sf (a start file) and a/b.sf are both module 'a.b': one name is one module in a .sfc
        other = next((m for m in self.modules.values()
                      if m.name == name and not m.is_builtin and getattr(m, 'file', relfile) != relfile), None)
        if other is not None:
            self.errors.append(CompileError(relfile, 1, f"module '{name}' is both {other.file} and {relfile}; "
                                                        f"rename one of them"))
        self.modules[relfile] = mod
        self.compiling.append(relfile)
        try:
            mod.ast = parse_source(src, relfile)
        except CompileError as e:
            self.errors.append(e)
            self.compiling.pop()
            return mod
        ch = Checker(relfile, src, self, self.builtin_scope)
        mod.exports = ch.check_module(mod.ast)
        self.errors.extend(ch.errors)
        self.warnings.extend(ch.warnings)
        self.compiling.pop()
        return mod

    def clash(self, p, rel):
        """A file that is also a built-in, standard or host module's name (명세 7.3)."""
        if p in self.std.preloaded:
            return f"module '{p}' is both a built-in module and {rel}; rename the file"
        if p in self.std.importable:
            return f"module '{p}' is both a standard module and {rel}; rename the file"
        return f"module '{p}' is both a host module and {rel}; rename the file"

    def import_module(self, st, checker):
        """Called by the checker for an import statement (명세 7.3): `import a.b` from the file's base
        folder, `import .a.b` from the file's own folder, `import lib.<n>[.a.b]` from the project's lib/."""
        path, line, here = st.path, st.line, checker.file
        parts = path.split('.')

        def fail(msg):
            checker.error(line, msg)
            return None

        base = self.base_of(here)
        if st.rel:
            folder = here.rsplit('/', 1)[0] + '/' if '/' in here else ''
            if parts[0] == 'lib' and folder == base:
                # lib is the libraries' folder only right under the base folder (and there it is entered
                # by import lib.name); in any other folder (ui/lib/) it is a folder like the rest
                return fail(f"'lib' cannot follow '.' in an import; write import lib."
                            f"{'.'.join(parts[1:]) or 'name'}")
            target = folder + '/'.join(parts) + '.sf'
            if folder == base and len(parts) == 1 and self.on_disk(target)[0] != 'missing' and (
                    parts[0] in self.std.preloaded or parts[0] in self.std.importable or parts[0] in self.host_modules):
                return fail(self.clash(parts[0], target))      # (no such file: 'not found' below)
            return self.load_target(target, '.' + path, checker, line,
                                    lambda real: 'import .' + real[len(folder):-3].replace('/', '.'))
        if parts[0] == 'lib':
            return self.import_library(parts, checker, line)
        if len(parts) == 1:
            p = parts[0]
            if p in self.std.preloaded:
                return fail(f"'{p}' is built-in; no import needed")
            if p in self.std.importable or p in self.host_modules:     # json, os, host modules
                rel = base + p + '.sf'
                if self.on_disk(rel)[0] != 'missing':
                    return fail(self.clash(p, rel))
                return self.std.module(p) if p in self.std.importable else self.host_modules[p]
        target = base + self.module_file(path)
        return self.load_target(target, path, checker, line,
                                lambda real: 'import ' + real[len(base):-3].replace('/', '.'))

    def import_library(self, parts, checker, line):
        here = checker.file

        def fail(msg):
            checker.error(line, msg)
            return None

        if len(parts) == 1:
            lib_sf = self.base_of(here) + 'lib.sf'
            if self.on_disk(lib_sf)[0] != 'missing':
                return fail(f"'lib' is reserved for libraries; rename {lib_sf}")
            return fail("'lib' is reserved for libraries; write import lib.name")
        n, rest = parts[1], parts[2:]
        if n in ('lib', 'main'):
            return fail(f"a library cannot be named '{n}'; choose another name")
        hp = here.split('/')
        if len(hp) >= 3 and hp[0] == 'lib' and hp[1] == n:          # a library naming itself
            fix = '.'.join(rest) if rest else f'main as {n}'
            return fail(f"library '{n}' cannot import itself through lib; write import {fix}")
        msg = self.library_error(n)
        if msg:
            return fail(msg)
        if rest == ['main']:
            return fail(f"library entry point cannot be imported as 'lib.{n}.main'; write import lib.{n}")
        if rest and rest[0] == 'lib':
            dep = rest[1] if len(rest) > 1 else 'name'
            return fail(f"lib/{n}/lib/ holds the library's own dependencies; write import lib.{dep}")
        target = f'lib/{n}/' + ('/'.join(rest) + '.sf' if rest else 'main.sf')
        return self.load_target(target, 'lib.' + '.'.join(parts[1:]), checker, line,
                                lambda real: 'import ' + real[:-3].replace('/', '.'))

    def load_target(self, target, written, checker, line, fix):
        st, real = self.on_disk(target)
        if st == 'ok' and not os.path.isfile(self._full_path(target)):
            st = 'missing'                                  # a folder named x.sf is not a module
        if st == 'missing':
            checker.error(line, f"module '{written}' not found ({target})")
            return None
        if st == 'case':
            checker.error(line, f"module path '{target}' differs in case from '{real}'; use {fix(real)}")
            return None
        if target in self.compiling:
            names = [self.module_name_of(r) for r in self.compiling] + [self.module_name_of(target)]
            checker.error(line, 'circular import: ' + ' -> '.join(names))
            return None
        if target in self.modules:
            return self.modules[target]
        return self.compile_file(self.module_name_of(target), target)

    # ---------- host registration (언어명세 10장) ----------
    @staticmethod
    def check_name_text(name):
        """Every registered name (of a value, table, module, class, member or field) is one Sofia code can
        write: an ASCII letter or _, then letters, digits and _, not a keyword (lexer.py). The host list file
        and the hash take names as they are (C: sf_api.c name_ok)."""
        from .lexer import KEYWORDS
        if not (isinstance(name, str) and name and name.isascii() and (name[0].isalpha() or name[0] == '_')
                and all(ch.isalnum() or ch == '_' for ch in name) and name not in KEYWORDS):
            raise ValueError(f"cannot register {name!r}: not a name Sofia code can write")

    def check_host_name(self, name):
        """명세 7.3, VM개발방향 3.1: a host cannot reuse a pre-declared name, a standard module or a host module.
        This is a registration error (before any script is compiled), so scripts never see the clash."""
        self.check_name_text(name)
        if name in self.builtin_scope.names or name in self.std.importable or name in self.host_modules:
            raise ValueError(f"cannot register '{name}': the name is already a built-in or a module")

    def register_value(self, name, value):
        """A pre-declared host name: function (Builtin) or constant. Read-only in Sofia."""
        from .checker import Decl
        self.check_host_name(name)
        d = Decl(name, 'builtin', 0, self.builtin_scope)
        d.value = value
        self.builtin_scope.names[name] = d
        return d

    def register_func(self, name, fn, sig, display=None):
        """A native function as a pre-declared name: fn(*values) -> one value, checked by `sig`
        (see native.py; C: sf_func(S, "name", f, "nn"), VM개발방향 3.1)."""
        from .native import native
        return self.register_value(name, native(name, fn, sig, display))

    def register_table(self, name, table):
        """Host constants and helpers as a module-like name: `COLORS.yellow`."""
        from .checker import Decl
        self.check_host_name(name)
        for k in table:
            self.check_name_text(k)
        d = Decl(name, 'builtin_module', 0, self.builtin_scope)
        d.value = table
        self.builtin_scope.names[name] = d
        return d

    def register_class(self, name, methods, fields=(), parent=None, module=None):
        """A host class. `methods`: name -> fn(interp, [self] + args, info), unchecked, or (fn, sig): checked
        by the signature, which leaves self out, and called fn(self, *values) (native.py; C sf_class).
        Sofia classes can inherit it. module: the name of a host module registered before; the class is
        then its member (import px, then px.Image(8, 8); C sf_moduleclass), not a pre-declared name."""
        from .checker import ClassInfo
        from .native import native
        if module is None:
            self.check_host_name(name)
        else:
            self.check_name_text(name)
            m = self.host_modules.get(module)
            if m is None or module in self.std.importable:
                raise ValueError(f"cannot register class '{name}' in '{module}': register the host module first")
            if name in m.builtin_names:
                raise ValueError(f"cannot register class '{name}': module '{module}' has a member '{name}'")
        for m in list(fields) + list(methods):
            self.check_name_text(m)
        # no member twice; a field is none of the parent's members, a method may replace a parent's method
        # but not a field (C: sf_api.c reg_class)
        inherited = set(parent.field_names) | set(parent.methods) if parent is not None else set()
        own = list(fields) + list(methods)
        if len(set(own)) != len(own) or any(f in inherited for f in fields) or \
                (parent is not None and any(m in parent.field_names for m in methods)):
            raise ValueError(f"cannot register class '{name}': a member twice or a parent's field again")
        cls = SClass(name, parent, None)
        if parent is not None:
            cls.fields = list(parent.fields)
            cls.field_names = set(parent.field_names)
            cls.methods = dict(parent.methods)
        for f in fields:
            cls.fields.append((f, None))
            cls.field_names.add(f)
        for m, fn in methods.items():
            if isinstance(fn, tuple):
                cls.methods[m] = native(m, fn[0], fn[1], f'{name}.{m}', method=True)
            else:
                cls.methods[m] = Builtin(m, fn, f'{name}.{m}')
        cls.info = ClassInfo(name, parent.info if parent else None, True, list(fields), list(methods))
        if module is not None:
            self.host_modules[module].builtin_names[name] = cls
            return cls
        d = self.register_value(name, cls)
        d.info = cls.info
        return cls

    def register_module(self, name, table):
        """A host module for `import name` (7.3). `lib` is the libraries' folder (import lib.name)."""
        self.check_host_name(name)
        if name == 'lib':
            raise ValueError("cannot register module 'lib': import lib.name means a library in lib/")
        for k in table:
            self.check_name_text(k)
        m = Module(name, f'<{name}>', None)
        m.is_builtin = True
        m.executed = True
        m.builtin_names = dict(table)
        self.host_modules[name] = m
        return m

    def start_module(self, relfile):
        """Compile the start file. It is a module like the others ('ui/button.sf' -> 'ui.button'),
        so importing it from another module is a circular import (명세 7.6)."""
        try:
            msg = self.start_error(relfile)
            if msg:
                raise CompileErrors([CompileError(relfile, 1, msg)], self.warnings)
            return self.compile_file(self.module_name_of(relfile), relfile)
        finally:
            self.directory_cache.clear()

    def run_main(self, relfile='main.sf'):
        """Run the start file (명세 7.6): its top level first, then its func main() if it has one."""
        mod = self.start_module(relfile)
        if self.errors:
            raise CompileErrors(self.errors, self.warnings)
        self.execute_module(mod)
        d = mod.exports.get('main')
        if d is not None and d.kind == 'func':
            self.through_c(self.call_closure, mod.env.vars[d], [], None)    # (the host calls main)

    # ---------- errors ----------
    def where(self, line=None):
        if not self.frames:
            return ''
        f = self.frames[-1]
        return f'{f.file}:{line if line is not None else f.line}: '

    def raise_at(self, node, msg):
        line = node.line if node is not None else None
        raise SofiaError(self.where(line) + msg)

    def raise_here(self, msg):
        raise SofiaError(self.where() + msg)

    def src_of(self, node):
        if node is None or node.pos is None:
            return 'x'
        mod = self.current_module_src()
        t = mod[node.pos:node.end] if mod is not None else 'x'
        return t if len(t) <= 40 else 'x'

    def current_module_src(self):
        f = self.frames[-1] if self.frames else None
        if f is None:
            return None
        m = self.modules.get(f.file)
        return m.src if m is not None else None

    # ---------- modules ----------
    def execute_module(self, mod):
        if mod.executed or mod.is_builtin:
            return
        mod.executed = True
        for st in mod.ast.stats:
            if isinstance(st, A.Import) and st.module is not None and not st.module.is_builtin:
                self.execute_module(st.module)
        env = Env(self.builtin_env)
        mod.env = env
        self.frames.append(Frame(mod.file, 0, None))
        self.ccalls += 1                    # (the loader runs each body: one level, as in the C VM)
        try:
            sig = self.exec_stats(mod.ast, env, mod)
        finally:
            self.ccalls -= 1
            self.frames.pop()

    # ---------- blocks ----------
    def prepare(self, block, env, mod):
        for d in getattr(block, 'decls', ()):
            k = d.kind
            if k in ('let', 'const', 'class'):
                env.vars[d] = UNINIT
        for st in block.stats:
            if isinstance(st, A.FuncDecl):
                env.vars[st.decl] = Closure(st.func, env, mod)

    def exec_stats(self, block, env, mod):
        self.prepare(block, env, mod)
        for st in block.stats:
            sig = self.exec(st, env, mod)
            if sig is not None:
                return sig
        return None

    def exec_block(self, block, env, mod):
        if getattr(block, 'decls', None):
            env = Env(env)
        return self.exec_stats(block, env, mod)

    def exec(self, st, env, mod):
        return getattr(self, 'st_' + type(st).__name__)(st, env, mod)

    def st_Import(self, st, env, mod):
        if st.module is None:
            return None
        for d in st.decls:
            env.vars[d] = None
        return None

    def st_Local(self, st, env, mod):
        vals = self.eval_list(st.exprs, env, mod)
        if st.const:
            self.check_const(st, vals)
        for i, d in enumerate(st.decls):
            env.vars[d] = vals[i] if i < len(vals) else None
        return None

    def check_const(self, st, vals):
        """명세 4.3: a const holds an immutable value or a flat list/dict literal, which becomes read-only.
        Every value is checked before any name is bound."""
        lits = []
        for i, d in enumerate(st.decls):
            v = vals[i] if i < len(vals) else None
            lit = i < len(st.lit) and st.lit[i]
            if lit:
                if isinstance(v, SList):
                    for k, x in enumerate(v.items):
                        if isinstance(x, (SList, SDict, SObj)):
                            self.raise_at(st, f"cannot store {article(x)} at index {k} in const list '{d.name}'; use let")
                else:
                    for k, x in v.d.items():
                        if isinstance(x, (SList, SDict, SObj)):
                            self.raise_at(st, f"cannot store {article(x)} at key '{k}' in const dict '{d.name}'; use let")
                lits.append(v)
            elif isinstance(v, (SList, SDict, SObj)):
                what = 'an obj' if isinstance(v, SObj) else f'a non-literal {type_name(v)}'
                self.raise_at(st, f"cannot initialize const '{d.name}' with {what}; use let")
        for v in lits:
            v.locked = True

    def st_FuncDecl(self, st, env, mod):
        return None

    def st_CallStat(self, st, env, mod):
        self.eval_multi(st.call, env, mod)
        return None

    def st_Do(self, st, env, mod):
        return self.exec_block(st.block, env, mod)

    def st_If(self, st, env, mod):
        for c, b in zip(st.conds, st.blocks):
            if truthy(self.eval(c, env, mod)):
                return self.exec_block(b, env, mod)
        if st.orelse is not None:
            return self.exec_block(st.orelse, env, mod)
        return None

    def st_While(self, st, env, mod):
        while truthy(self.eval(st.cond, env, mod)):
            sig = self.exec_block(st.block, env, mod)
            if sig is BREAK:
                break
            if sig is CONTINUE:
                continue
            if sig is not None:
                return sig
        return None

    def num_for_value(self, v, what, node):
        if not isinstance(v, float) or v is True or v is False:
            self.raise_at(node, f"'for' {what} must be a num (got {type_name(v)})")
        return v

    def st_NumFor(self, st, env, mod):
        # 명세 5.6: all three values first, then the checks (바이트코드.md 2.1.9: FORPREP checks)
        start = self.eval(st.start, env, mod)
        stop = self.eval(st.stop, env, mod)
        step = self.eval(st.step, env, mod) if st.step is not None else 1.0
        start = self.num_for_value(start, 'start', st)
        stop = self.num_for_value(stop, 'end', st)
        step = self.num_for_value(step, 'step', st)
        if step == 0:
            self.raise_at(st, "'for' step cannot be 0")
        for what, v in (('start', start), ('step', step)):
            if v != v or v in (math.inf, -math.inf):
                self.raise_at(st, f"'for' {what} must be a finite num (got {fmt_num(v)})")
        if stop != stop:
            self.raise_at(st, "'for' end cannot be nan")
        i = start
        while (i <= stop) if step > 0 else (i >= stop):
            e = Env(env)
            e.vars[st.decl] = i
            sig = self.exec_block(st.block, e, mod)
            if sig is BREAK:
                break
            if sig is not None and sig is not CONTINUE:
                return sig
            next_i = i + step
            if next_i == i and math.isfinite(stop):
                if i == stop:
                    break
                self.raise_at(st, "'for' step is too small to change the loop variable")
            i = next_i
        return None

    def st_ForIn(self, st, env, mod):
        v = self.eval(st.expr, env, mod)
        two = len(st.names) == 2
        if isinstance(v, SList):
            v.iterating += 1
            try:
                i = 0
                while i < len(v.items):
                    e = Env(env)
                    if two:
                        e.vars[st.decls[0]] = float(i)
                        e.vars[st.decls[1]] = v.items[i]
                    else:
                        e.vars[st.decls[0]] = v.items[i]
                    sig = self.exec_block(st.block, e, mod)
                    if sig is BREAK:
                        break
                    if sig is not None and sig is not CONTINUE:
                        return sig
                    i += 1
            finally:
                v.iterating -= 1
            return None
        if isinstance(v, SDict):
            if not two:
                self.raise_at(st, 'a dict needs two loop names; use for k, v in d, or for k in d:keys()')
            v.iterating += 1
            try:
                for k in list(v.d.keys()):
                    e = Env(env)
                    e.vars[st.decls[0]] = k
                    e.vars[st.decls[1]] = v.d[k]
                    sig = self.exec_block(st.block, e, mod)
                    if sig is BREAK:
                        break
                    if sig is not None and sig is not CONTINUE:
                        return sig
            finally:
                v.iterating -= 1
            return None
        if isinstance(v, str):
            for i, ch in enumerate(v):
                e = Env(env)
                if two:
                    e.vars[st.decls[0]] = float(i)
                    e.vars[st.decls[1]] = ch
                else:
                    e.vars[st.decls[0]] = ch
                sig = self.exec_block(st.block, e, mod)
                if sig is BREAK:
                    break
                if sig is not None and sig is not CONTINUE:
                    return sig
            return None
        if is_func(v):
            self.raise_at(st, f'cannot loop over a func; did you mean {self.src_of(st.expr)}()?')
        self.raise_at(st, f'cannot loop over {article(v)}')

    def st_Return(self, st, env, mod):
        return RetSig(self.eval_list(st.exprs, env, mod))

    def st_Break(self, st, env, mod):
        return BREAK

    def st_Continue(self, st, env, mod):
        return CONTINUE

    def st_ClassDecl(self, st, env, mod):
        parent = None
        if st.parent is not None:
            parent = self.eval(st.parent, env, mod)
            if not isinstance(parent, SClass):
                self.raise_at(st, f"class '{st.name}': parent is not a class (got {type_name(parent)})")
        cls = SClass(st.name, parent, st.info)
        if parent is not None:
            cls.fields = list(parent.fields)
            cls.field_names = set(parent.field_names)
            cls.methods = dict(parent.methods)
            if not st.info.fully_known():      # any ancestor decided at run time (명세 6.3)
                for f in st.fields:
                    for n in f.names:
                        if n in parent.field_names or n in parent.methods:
                            self.raise_at(st, f"duplicate member '{n}' in class '{st.name}'")
                for m in st.methods:
                    if m.name in parent.field_names:
                        self.raise_at(st, f"duplicate member '{m.name}' in class '{st.name}'")
        for f in st.fields:
            for i, n in enumerate(f.names):
                # one declaration's defaults are computed together, like a let (명세 5.4, 6.4: the last call
                # gives all its values, an expression past the names still runs). The first name carries them.
                cls.fields.append((n, (f, env, mod) if i == 0 and f.exprs else None))
                cls.field_names.add(n)
        for m in st.methods:
            cls.methods[m.name] = Closure(m, env, mod, owner=cls)
        env.find(st.decl).vars[st.decl] = cls
        return None

    def st_Assign(self, st, env, mod):
        refs = [self.lvalue(t, env, mod) for t in st.targets]
        vals = self.eval_list(st.exprs, env, mod)
        for i, ref in enumerate(refs):
            self.store(ref, vals[i] if i < len(vals) else None, env, mod)
        return None

    def st_CompoundAssign(self, st, env, mod):
        ref = self.lvalue(st.target, env, mod)
        cur = self.load(ref, env, mod)
        rhs = self.eval(st.expr, env, mod)
        val = self.arith(st.op, cur, rhs, st)
        self.store(ref, val, env, mod)
        return None

    # ---------- l-values ----------
    def lvalue(self, t, env, mod):
        if isinstance(t, A.Paren):
            t = t.expr
        if isinstance(t, A.Name):
            return ('name', t)
        if isinstance(t, A.Field):
            return ('field', t, self.eval(t.obj, env, mod), t.name)
        if isinstance(t, A.Index):
            o = self.eval(t.obj, env, mod)
            k = self.eval(t.key, env, mod)
            return ('index', t, o, k)
        raise SofiaError('internal: bad assignment target')

    def load(self, ref, env, mod):
        if ref[0] == 'name':
            return self.read_name(ref[1], env)
        if ref[0] == 'field':
            return self.get_field(ref[2], ref[3], ref[1])
        return self.get_index(ref[2], ref[3], ref[1])

    def store(self, ref, val, env, mod):
        if ref[0] == 'name':
            n = ref[1]
            e = env.find(n.decl)
            if e.vars[n.decl] is UNINIT:            # 명세 4.4: a hoisted function ran before the declaration
                self.raise_at(n, f"'{n.decl.name}' used before its declaration")
            e.vars[n.decl] = val
            return
        if ref[0] == 'field':
            self.set_field(ref[2], ref[3], val, ref[1])
            return
        self.set_index(ref[2], ref[3], val, ref[1])

    # ---------- expressions ----------
    def eval(self, e, env, mod):
        r = getattr(self, 'ex_' + type(e).__name__)(e, env, mod)
        if type(r) is list:
            return r[0] if r else None
        return r

    def eval_multi(self, e, env, mod):
        if A.is_multi(e):
            return getattr(self, 'ex_' + type(e).__name__)(e, env, mod)
        return [self.eval(e, env, mod)]

    def eval_list(self, exprs, env, mod):
        out = []
        n = len(exprs)
        for i, e in enumerate(exprs):
            if i == n - 1:
                out.extend(self.eval_multi(e, env, mod))
            else:
                out.append(self.eval(e, env, mod))
        return out

    def ex_Nil(self, e, env, mod):
        return None

    def ex_TrueLit(self, e, env, mod):
        return True

    def ex_FalseLit(self, e, env, mod):
        return False

    def ex_Number(self, e, env, mod):
        return e.value

    def ex_String(self, e, env, mod):
        return e.value

    def ex_Paren(self, e, env, mod):
        return self.eval(e.expr, env, mod)

    def ex_Interp(self, e, env, mod):
        out = []
        for p in e.parts:
            if isinstance(p, str):
                out.append(p)
            else:
                v = self.eval(p, env, mod)
                self.set_line(e)                  # 2.1.17: toStr errors point at the interpolated string
                out.append(to_str(self, v))
        return ''.join(out)

    def ex_Vararg(self, e, env, mod):
        return list(env.find(e.decl).vars[e.decl])

    def ex_Func(self, e, env, mod):
        return Closure(e, env, mod)

    def here_for(self, file):
        """The file's own here() (명세 7.3): one function value per file."""
        cache = self.__dict__.setdefault('_here', {})
        h = cache.get(file)
        if h is None:
            from .herepath import make_here, folder_of
            h = cache[file] = make_here(folder_of(file))
        return h

    def read_name(self, n, env):
        d = n.decl
        if d.kind == 'builtin':
            if d is self.here_decl:              # bound to the file the name is written in
                return self.here_for(self.frames[-1].file if self.frames else '')
            return d.value
        if d.kind == 'import_name':
            if isinstance(d.export, str):
                return d.module.builtin_names[d.export]
            v = d.module.env.vars[d.export]
        else:
            e = env.find(d)
            if e is None:
                raise SofiaError(f'internal: unbound {d.name}')
            v = e.vars[d]
        if v is UNINIT:
            if d.kind == 'class' or (d.kind == 'import_name' and d.export.kind == 'class'):
                self.raise_at(n, f"class '{d.name}' used before its declaration")
            self.raise_at(n, f"'{d.name}' used before its declaration")
        return v

    def ex_Name(self, e, env, mod):
        return self.read_name(e, env)

    def ex_Self(self, e, env, mod):
        return env.find(e.decl).vars[e.decl]

    def ex_ModuleField(self, e, env, mod):
        d = e.module
        if d.kind == 'builtin_module':
            return d.value[e.name]
        m = d.module
        if m.is_builtin:
            return m.builtin_names[e.name]
        v = m.env.vars[m.exports[e.name]]
        if v is UNINIT:
            self.raise_at(e, f"'{e.name}' used before its declaration")
        return v

    def ex_ListLit(self, e, env, mod):
        return SList(self.eval_list(e.items, env, mod))

    def ex_DictLit(self, e, env, mod):
        d = {}
        for k, ve in zip(e.keys, e.values):
            # 명세 2.4: key, then value, then the checks when the pair is put in (one DICTADD, 바이트코드.md 2.1.28)
            key = k if isinstance(k, str) else self.eval(k, env, mod)
            v = self.eval(ve, env, mod)
            if not isinstance(key, str):
                self.raise_at(e, f'dict key must be a str (got {type_name(key)})')
            if key in d:
                self.raise_at(e, f"duplicate key '{key}' in dict literal")
            if v is None:
                self.raise_at(e, f"cannot store nil at key '{key}' in dict literal; leave the key out")
            d[key] = v
        return SDict(d)

    def ex_IfExpr(self, e, env, mod):
        for c, x in zip(e.conds, e.exprs):
            if truthy(self.eval(c, env, mod)):
                return self.eval(x, env, mod)
        return self.eval(e.orelse, env, mod)

    def ex_And(self, e, env, mod):
        l = self.eval(e.left, env, mod)
        if not truthy(l):
            return l
        return self.eval(e.right, env, mod)

    def ex_Or(self, e, env, mod):
        l = self.eval(e.left, env, mod)
        if truthy(l):
            return l
        return self.eval(e.right, env, mod)

    def ex_UnOp(self, e, env, mod):
        v = self.eval(e.operand, env, mod)
        if e.op == 'not':
            return not truthy(v)
        if not isinstance(v, float):
            hint = '; convert with toNum()' if isinstance(v, str) else ''
            self.raise_at(e, f'cannot negate {type_name(v)}{hint}')
        return -v

    def ex_BinOp(self, e, env, mod):
        a = self.eval(e.left, env, mod)
        b = self.eval(e.right, env, mod)
        op = e.op
        if op == '==':
            return equal(a, b)
        if op == '~=':
            return not equal(a, b)
        if op in ('<', '<=', '>', '>='):
            return self.compare(op, a, b, e)
        return self.arith(op, a, b, e)

    def ex_Chain(self, e, env, mod):
        # 0 <= i < n (명세 2.5, 5.7): each operand at most once, left to right; stop at the first false
        a = self.eval(e.operands[0], env, mod)
        for op, x in zip(e.ops, e.operands[1:]):
            b = self.eval(x, env, mod)
            if not self.compare(op, a, b, e):
                return False
            a = b
        return True

    def compare(self, op, a, b, node):
        ok = (isinstance(a, float) and isinstance(b, float)) or (isinstance(a, str) and isinstance(b, str))
        if not ok:
            ta, tb = type_name(a), type_name(b)
            hint = '; convert with toNum() or toStr()' if {ta, tb} == {'num', 'str'} else ''
            self.raise_at(node, f'cannot compare {ta} and {tb}{hint}')
        if op == '<':
            return a < b
        if op == '<=':
            return a <= b
        if op == '>':
            return a > b
        return a >= b

    VERBS = {'+': 'add', '-': 'subtract', '*': 'multiply', '/': 'divide', '//': 'divide', '%': 'divide'}

    def arith(self, op, a, b, node):
        if not (isinstance(a, float) and isinstance(b, float)):
            ta, tb = type_name(a), type_name(b)
            if op == '+' and {ta, tb} == {'str', 'num'}:
                self.raise_at(node, f"cannot add {ta} and {tb}; for math convert with toNum(), for text write '{{a}}{{b}}'")
            if op == '+' and ta == tb == 'str':
                self.raise_at(node, "cannot add str and str; join text with interpolation '{a}{b}'")
            hint = '; convert with toNum()' if {ta, tb} == {'str', 'num'} else ''
            self.raise_at(node, f'cannot {self.VERBS[op]} {ta} and {tb}{hint}')
        if op == '+':
            return a + b
        if op == '-':
            return a - b
        if op == '*':
            return a * b
        if op == '/':
            if b == 0:
                if a != a or a == 0:
                    return math.nan
                return math.copysign(math.inf, a) * math.copysign(1.0, b)
            return a / b
        if op == '//':
            if b == 0:
                self.raise_at(node, 'integer division by zero')
            q = a / b
            return float(math.floor(q)) if math.isfinite(q) else q
        if op == '%':
            if b == 0:
                self.raise_at(node, 'modulo by zero')
            if math.isinf(b):                   # 명세 3.1: a finite a keeps its value or takes b's sign
                if not math.isfinite(a):        # (inf % inf, nan % inf: nan, like inf % 2)
                    return math.nan
                return a if (a >= 0) == (b > 0) or a == 0 else b
            if not math.isfinite(a) or math.isnan(b):
                return math.nan
            # Keep the usual floor formula for decimals. Avoid an overflowing quotient,
            # a rounded large integer product or a negative ratio rounded to zero.
            q = a / b
            if abs(q) < 2 ** 52:
                product = math.floor(q) * b
                r = a - product
                if abs(product) < 2 ** 53 and (r == 0 or (r > 0) == (b > 0)):
                    return r
            r = math.fmod(a, b)
            if r == 0:
                return 0.0
            return r if (r > 0) == (b > 0) else r + b
        raise SofiaError('internal op ' + op)

    # ---------- indexing ----------
    def nil_index(self, objnode, node):
        if isinstance(objnode, A.Name):
            self.raise_at(node, f"cannot index nil (local '{objnode.name}'); check {objnode.name} ~= nil first")
        src = self.src_of(objnode)
        self.raise_at(node, f'cannot index nil; check {src} ~= nil first')

    def check_list_index(self, kind, seq_len, k, node, empty_hint=False):
        if not isinstance(k, float):
            hint = '; an empty dict is {=}, not {}' if empty_hint and isinstance(k, str) else ''
            self.raise_at(node, f'{kind} index must be a num (got {type_name(k)}){hint}')
        if not math.isfinite(k) or k != math.floor(k):          # nan and inf are not integers (9.0)
            self.raise_at(node, f'{kind} index must be an integer (got {fmt_num(k)})')
        if k < 0 or k >= seq_len:
            self.raise_at(node, f'{kind} index {fmt_num(k)} out of range (length {seq_len})')
        return int(k)

    def get_index(self, o, k, node):
        if isinstance(o, SList):
            return o.items[self.check_list_index('list', len(o.items), k, node, not o.items)]
        if isinstance(o, str):
            return o[self.check_list_index('str', len(o), k, node)]
        if isinstance(o, SDict):
            if not isinstance(k, str):
                self.raise_at(node, f'dict key must be a str (got {type_name(k)})')
            if k not in o.d:
                self.raise_at(node, f"key '{k}' not found in dict")
            return o.d[k]
        self.bad_index(o, k, node)

    def bad_index(self, o, k, node):
        if o is None:
            self.nil_index(node.obj, node)
        if isinstance(o, SObj):
            src = self.src_of(node.obj)
            if isinstance(k, str) and re.match(r'^[A-Za-z_][A-Za-z0-9_]*\Z', k):    # a name (ASCII, lexer)
                self.raise_at(node, f'cannot index obj with [ ]; write {src}.{k}')
            self.raise_at(node, f'cannot index obj with [ ]; read fields with {src}.name')
        desc = f" (local '{node.obj.name}')" if isinstance(node.obj, A.Name) else ''
        self.raise_at(node, f'cannot index {type_name(o)}{desc}')

    def ex_Index(self, e, env, mod):
        o = self.eval(e.obj, env, mod)
        k = self.eval(e.key, env, mod)
        return self.get_index(o, k, e)

    def set_index(self, o, k, v, node):
        if isinstance(o, SList):
            if o.locked:
                self.raise_at(node, f'cannot modify a const list; make a copy with {self.src_of(node.obj)}:copy()')
            i = self.check_list_index('list', len(o.items), k, node, not o.items)
            o.items[i] = v
            return
        if isinstance(o, SDict):
            if not isinstance(k, str):
                self.raise_at(node, f'dict key must be a str (got {type_name(k)})')
            self.dict_set(o, k, v, node)
            return
        if isinstance(o, str):
            self.raise_at(node, 'cannot modify a str; build a new one with interpolation and s:slice()')
        self.bad_index(o, k, node)

    def dict_set(self, o, k, v, node):
        if o.locked:
            self.raise_at(node, f'cannot modify a const dict; make a copy with {self.src_of(node.obj)}:copy()')
        if v is None:
            self.raise_at(node, f"cannot set a dict key to nil; remove it with {self.src_of(node.obj)}:remove('{k}')")
        if k not in o.d and o.iterating:
            self.raise_at(node, 'cannot add or remove dict keys while looping over it; loop over d:keys()')
        o.d[k] = v

    def get_field(self, o, name, node):
        if isinstance(o, SDict):
            if name in o.d:
                return o.d[name]
            hint = f'; for the dict function use {self.src_of(node.obj)}:{name}(...)' if name in TYPE_FUNCS['dict'] else ''
            self.raise_at(node, f"key '{name}' not found in dict{hint}")
        if isinstance(o, SObj):
            if name in o.fields:
                return o.fields[name]
            m = o.cls.methods.get(name)
            if m is not None:
                b = o.bound.get(name)
                if b is None or b.method is not m:
                    b = BoundMethod(o, m)
                    o.bound[name] = b
                return b
            self.field_not_found(o, name, node)
        self.no_field(o, name, node)

    def field_not_found(self, o, name, node):
        members = list(o.fields) + list(o.cls.methods)
        self.raise_at(node, f"field '{name}' not found in {o.cls.name} obj{did_you_mean(name, members)}")

    def no_field(self, o, name, node):
        if o is None:
            self.nil_index(node.obj, node)
        t = type_name(o)
        if isinstance(o, SClass):
            self.raise_at(node, f"class '{o.name}' has no fields; use an obj field or a module-level name")
        if t in ('list', 'str'):
            if name in TYPE_FUNCS[t]:
                self.raise_at(node, f"{t} value has no field '{name}'; use {self.src_of(node.obj)}:{name}(...)")
            if t == 'list' and not o.items:
                self.raise_at(node, f"list value has no field '{name}'; an empty dict is {{=}}, not {{}}")
        self.raise_at(node, f"{t} value has no field '{name}'")

    def ex_Field(self, e, env, mod):
        o = self.eval(e.obj, env, mod)
        return self.get_field(o, e.name, e)

    def set_field(self, o, name, v, node):
        if isinstance(o, SDict):
            self.dict_set(o, name, v, node)
            return
        if isinstance(o, SObj):
            if name in o.fields:
                o.fields[name] = v
                return
            if name in o.cls.methods:
                self.raise_at(node, f"cannot assign to method '{name}' of {o.cls.name}")
            self.field_not_found(o, name, node)
        if isinstance(o, SClass):
            self.raise_at(node, f"class '{o.name}' cannot be changed")
        self.no_field(o, name, node)

    # ---------- calls ----------
    def set_line(self, node):
        if self.frames:
            self.frames[-1].line = node.line

    def ex_Call(self, e, env, mod):
        f = e.func
        if isinstance(f, A.Field):
            # 명세 5.5: the function expression first — receiver, then the field or method lookup —
            # and only then the arguments (바이트코드.md 1.9)
            o = self.eval(f.obj, env, mod)
            self.set_line(e)
            if isinstance(o, SObj):
                if f.name in o.fields:
                    fv = o.fields[f.name]
                else:
                    m = o.cls.methods.get(f.name)
                    if m is None:
                        self.field_not_found(o, f.name, f)
                    args = self.eval_list(e.args, env, mod)
                    self.set_line(e)
                    return self.call_closure(m, args, o)
            else:
                fv = self.get_field(o, f.name, f)
            args = self.eval_list(e.args, env, mod)
            self.set_line(e)
            return self.call_plain(fv, args, e, f)
        fv = self.eval(f, env, mod)
        args = self.eval_list(e.args, env, mod)
        self.set_line(e)
        if isinstance(fv, Builtin):
            disp = fv.display
            if isinstance(f, A.ModuleField):
                disp = f'{self.src_of(f.module and f)}' if False else (fv.display)
            return fv.fn(self, args, CallInfo(disp, None, e))
        return self.call_plain(fv, args, e, f)

    def ccall_check(self):
        if self.ccalls >= MAX_CCALLS:
            self.raise_here(OVERFLOW)

    def through_c(self, fn, *a):
        """A call made from inside a standard or host function (명세 5.5, 바이트코드.md 1.12): checked, before
        anything starts, against MAX_CCALLS, and counted while it runs."""
        self.ccall_check()
        self.ccalls += 1
        try:
            return fn(*a)
        finally:
            self.ccalls -= 1

    def call_value(self, fv, args, node=None, fnode=None):
        """A call from a standard or host function (pcall, map, sort, toStr; C: sf_callslot): counted."""
        if isinstance(fv, Closure):
            return self.through_c(self.call_closure, fv, args, None)
        if isinstance(fv, BoundMethod):
            return self.through_c(self.call_closure, fv.method, args, fv.obj)
        if isinstance(fv, Builtin):
            return self.through_c(fv.fn, self, args, CallInfo(fv.display, None, node))
        if isinstance(fv, SClass):
            return [self.instantiate(fv, args, from_c=True)]
        return self.call_plain(fv, args, node, fnode)

    def call_plain(self, fv, args, node=None, fnode=None):
        """A call written in the program: a Sofia call, not counted in MAX_CCALLS."""
        if isinstance(fv, Closure):
            return self.call_closure(fv, args, None)
        if isinstance(fv, BoundMethod):
            return self.call_closure(fv.method, args, fv.obj)
        if isinstance(fv, Builtin):
            return fv.fn(self, args, CallInfo(fv.display, None, node))
        if isinstance(fv, SClass):
            return [self.instantiate(fv, args)]
        t = type_name(fv)
        desc = ''
        if isinstance(fnode, A.Name):
            desc = f" (local '{fnode.name}')"
        elif isinstance(fnode, A.Field):
            desc = f" (field '{fnode.name}')"
        hint = f'; check {self.src_of(fnode)} ~= nil first' if fv is None and fnode is not None else ''
        if node is not None:
            self.raise_at(node, f'cannot call {t}{desc}{hint}')
        self.raise_here(f'cannot call {t}{desc}{hint}')

    def call_closure(self, clo, args, self_obj):
        if isinstance(clo, Builtin):                  # native method of a host class
            return clo.fn(self, [self_obj] + list(args), CallInfo(clo.display, None, None))
        if self.depth >= MAX_DEPTH:
            self.raise_here(OVERFLOW)
        fn = clo.func
        env = Env(clo.env)
        if fn.self_decl is not None:
            env.vars[fn.self_decl] = self_obj
            env.vars[fn.class_decl] = clo.owner
        # an anonymous function is shown by where it was written: <main.sf:3> (traceback)
        self.frames.append(Frame(clo.module.file, fn.line, fn.name or f'<{clo.module.file}:{fn.line}>'))
        self.depth += 1
        try:
            for i, pd in enumerate(fn.param_decls):
                v = args[i] if i < len(args) else None
                env.vars[pd] = v
                if v is None and fn.defaults[i] is not None:
                    env.vars[pd] = self.eval(fn.defaults[i], env, clo.module)
            if fn.vararg_decl is not None:
                env.vars[fn.vararg_decl] = SList(list(args[len(fn.param_decls):]))   # 없으면 {}
            sig = self.exec_block(fn.body, env, clo.module)
        except RecursionError:
            # Python's own stack ran out first (recursion through field defaults is not counted, 바이트코드.md
            # 1.3): the same error, at the line running in the innermost frame, which is still on top here
            raise SofiaError(self.where() + OVERFLOW) from None
        finally:
            self.depth -= 1
            self.frames.pop()
        if isinstance(sig, RetSig):
            return sig.values
        return []

    def instantiate(self, cls, args, from_c=False):
        """from_c: the class was called from a standard or host function, so its init is a call through C
        too (MAX_CCALLS). The field defaults always are (the C VM runs them in a loop of their own)."""
        o = SObj(cls)
        for name, _ in cls.fields:
            o.fields[name] = None
        for _, thunk in cls.fields:
            if thunk is None:
                continue
            decl, env, mod = thunk
            self.ccall_check()                      # (at the line that made the object)
            # errors in a default point at the field's line in the class's own file (바이트코드.md 1.9)
            self.frames.append(Frame(mod.file, decl.exprs[0].line, None, hidden=True))
            self.ccalls += 1
            try:
                vals = self.eval_list(decl.exprs, env, mod)
                for name, v in zip(decl.names, vals):
                    o.fields[name] = v
            except RecursionError:                  # (see call_closure)
                raise SofiaError(self.where() + OVERFLOW) from None
            finally:
                self.ccalls -= 1
                self.frames.pop()
        init = cls.methods.get('init')
        if init is not None and from_c:
            self.through_c(self.call_closure, init, args, o)
        elif init is not None:
            self.call_closure(init, args, o)
        elif args:
            n = len(args)
            self.raise_here(f"class '{cls.name}' has no init; got {n} argument{'s' if n != 1 else ''}")
        return o

    def ex_SuperCall(self, e, env, mod):
        self_obj = env.find(e.self_decl).vars[e.self_decl]
        owner = env.find(e.class_decl).vars[e.class_decl]
        parent = owner.parent
        # 명세 5.5, 바이트코드.md 2.1.23: find the method (GETSUPER) before the arguments
        self.set_line(e)
        m = parent.methods.get(e.name) if parent is not None else None
        if m is None:
            self.raise_at(e, f"method '{e.name}' not found in parent class '{parent.name}'")
        args = self.eval_list(e.args, env, mod)
        self.set_line(e)
        return self.call_closure(m, args, self_obj)

    def ex_ColonCall(self, e, env, mod):
        o = self.eval(e.obj, env, mod)
        self.set_line(e)
        t = type_name(o)
        # 명세 5.5: find the function (by the receiver's type) before the arguments
        if t == 'obj':
            self.raise_at(e, f"obj value cannot use ':'; use {self.src_of(e.obj)}.{e.name}(...)")
        if t not in ('str', 'list', 'dict'):
            self.raise_at(e, f'{t} value has no functions')
        fn = self.std.colon[t].get(e.name)
        if fn is None:
            self.raise_at(e, f"{t} value has no function '{e.name}'")
        args = self.eval_list(e.args, env, mod)
        self.set_line(e)
        recv = self.src_of(e.obj)
        return fn(self, o, args, CallInfo(f'{recv}:{e.name}', recv, e))
