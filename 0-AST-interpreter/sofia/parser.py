"""Recursive-descent parser (언어명세 2장, 1.2 줄 규칙)."""

from . import ast as A
from .errors import CompileError
from .lexer import Lexer, Token, LONG_HINT, end_line
from .values import quote as values_quote

BLOCK_END = {'end', 'else', 'elseif'}
COMPOPS = {'+=', '-=', '*=', '/=', '//=', '%='}
BINPREC = {
    'or': 1, 'and': 2,
    '<': 3, '>': 3, '<=': 3, '>=': 3, '~=': 3, '==': 3,
    '+': 4, '-': 4,
    '*': 5, '/': 5, '//': 5, '%': 5,
}
ORDER_OPS = ('<', '<=', '>', '>=')      # these chain: 0 <= i < n (명세 2.5)
UNARY_PREC = 6


def parse_source(src, file):
    toks = Lexer(src, file).tokens()
    p = Parser(toks, src, file)
    return p.program()


class Parser:
    def __init__(self, toks, src, file):
        self.toks = toks
        self.src = src
        self.file = file
        self.k = 0
        self.prev = None
        self.rest_stack = []        # rest-parameter names of the enclosing functions
        self.declared = None        # names this file declares somewhere (file_declares)

    # ---------- helpers ----------
    @property
    def t(self):
        return self.toks[self.k]

    def look(self, n=1):
        j = min(self.k + n, len(self.toks) - 1)
        return self.toks[j]

    def prev_line(self):
        """The line where the token before this one ends: a long string, or a string with \\ + newline,
        ends below the line it starts on (명세 1.2: the next statement starts on a new line)."""
        return end_line(self.src, self.prev)

    def file_declares(self, name):
        """Whether this file declares `name` somewhere: let, const, func, class, a parameter, a for variable,
        an import. The Lua-shaped hints (명세 1.5, 7.2) are for names that are not declared. Scopes are not
        known while parsing, so a declaration anywhere in the file makes the name an ordinary one."""
        if self.declared is None:
            out = set()
            toks = self.toks
            n = len(toks)
            for i, t in enumerate(toks):
                if t.kind != 'kw':
                    continue
                j = i + 1
                if t.value in ('let', 'const', 'for'):
                    while j < n and toks[j].kind == 'name':
                        out.add(toks[j].value)
                        if not toks[j + 1].is_('sym', ','):
                            break
                        j += 2
                elif t.value in ('func', 'class'):
                    if toks[j].kind == 'name':
                        out.add(toks[j].value)
                        j += 1
                    if t.value == 'func' and toks[j].is_('sym', '('):
                        depth = 0
                        while toks[j].kind != 'eof':
                            x = toks[j]
                            if x.kind == 'sym' and x.value in ('(', '[', '{'):
                                depth += 1
                            elif x.kind == 'sym' and x.value in (')', ']', '}'):
                                depth -= 1
                                if depth == 0:
                                    break
                            elif x.kind == 'name' and depth == 1 and toks[j - 1].kind == 'sym' \
                                    and toks[j - 1].value in ('(', ',', '...'):
                                out.add(x.value)
                            j += 1
                elif t.value == 'import':
                    while toks[j].kind != 'eof' and toks[j].line == t.line:
                        if toks[j].kind == 'name':
                            out.add(toks[j].value)
                        j += 1
            self.declared = out
        return name in self.declared

    def adv(self):
        tok = self.toks[self.k]
        if tok.kind != 'eof':
            self.k += 1
        self.prev = tok
        return tok

    def err(self, msg, tok=None):
        tok = tok or self.t
        if self.long_string_ended_early(tok):
            msg = LONG_HINT
        raise CompileError(self.file, tok.line, msg)

    def long_string_ended_early(self, tok):
        """명세 1.8: a [[...]] on this line closed at the first ']]', and another ']]' (two adjacent ']'
        tokens) is still left later on the line: the ']]' was probably meant to be inside the string."""
        toks = self.toks
        idx = next((i for i, t in enumerate(toks) if t is tok), None)
        if idx is None:
            return False
        line = tok.line
        j = idx - 1
        while j >= 0 and not (toks[j].long and end_line(self.src, toks[j]) == line):
            if toks[j].line != line:
                return False
            j -= 1
        if j < 0:
            return False
        k = j + 1
        while k + 1 < len(toks) and toks[k + 1].line == line:
            a, b = toks[k], toks[k + 1]
            if a.is_('sym', ']') and b.is_('sym', ']') and a.end == b.pos:
                return True
            k += 1
        return False

    def check(self, kind, value=None):
        return self.t.is_(kind, value)

    def sym(self, v):
        return self.t.kind == 'sym' and self.t.value == v

    def kw(self, v):
        return self.t.kind == 'kw' and self.t.value == v

    def accept_sym(self, v):
        if self.sym(v):
            return self.adv()
        return None

    def expect_sym(self, v, what=None):
        if not self.sym(v):
            self.unexpected(what or f"'{v}'")
        return self.adv()

    def expect_kw(self, v):
        if not self.kw(v):
            self.unexpected(f"'{v}'")
        return self.adv()

    def expect_name(self):
        if self.t.kind != 'name':
            self.unexpected('a name')
        return self.adv()

    def unexpected(self, expected):
        t = self.t
        if t.kind == 'eof':
            self.err(f'{expected} expected near end of file')
        if t.kind == 'bad':
            self.err(f"unexpected character '{t.value}'")
        if t.kind == 'kw' and expected == 'a name':
            self.err(f"'{t.value}' is a reserved word; choose another name")
        if t.kind == 'sym' and t.value in COMPOPS:
            self.err(f"'{t.value}' is a statement, not an expression; put it on its own line")
        desc = t.value if t.kind in ('sym', 'kw', 'name') else {'num': 'number', 'str': 'string', 'interp': 'string'}[t.kind]
        if t.kind == 'sym':
            self.special_symbol(t)
        self.err(f"{expected} expected near '{desc}'")

    def special_symbol(self, t):
        if t.value == '..':
            self.err("'..' is not an operator in SofiaScript; join text with interpolation '{a}{b}'", t)
        if t.value in ('^', '^='):
            self.err("'^' is not an operator in SofiaScript; use math.pow(x, y)", t)
        if t.value == ';':
            self.err("';' is not used; put each statement on its own line", t)
        if t.value == '#':
            self.err("'#' is not an operator in SofiaScript; use len(x)", t)

    def text(self, a, b):
        return self.src[a:b]

    def mk(self, cls, start_tok, **kw):
        end = self.prev.end if self.prev is not None else start_tok.end
        return cls(start_tok.line, pos=start_tok.pos, end=end, **kw)

    # ---------- program / blocks ----------
    def program(self):
        imports = []
        last_line = None
        while self.kw('import'):
            if last_line is not None and self.t.line == last_line:       # 명세 1.2: imports are statements
                self.err('two statements on one line; put each on its own line')
            imports.append(self.import_stat())
            last_line = self.prev_line()
        block = self.block(top=True, last_line=last_line)
        if self.t.kind != 'eof':
            self.unexpected("'<eof>'")
        block.stats = imports + block.stats
        return block

    def block(self, top=False, last_line=None):
        """last_line: the line where the statement before this block's first one ended (the imports)."""
        stats = []
        start = self.t
        while True:
            t = self.t
            if t.kind == 'eof' or (t.kind == 'kw' and t.value in BLOCK_END):
                break
            if last_line is not None and t.line == last_line:
                if t.is_('sym', ';'):
                    self.err("';' is not used; put each statement on its own line")
                if t.kind == 'bad':             # (let x = 1 @ 2: the character, not "two statements")
                    self.err(f"unexpected character '{t.value}'")
                self.err('two statements on one line; put each on its own line')
            if t.is_('sym', ';'):
                self.err("';' is not used; put each statement on its own line")
            if t.kind == 'kw' and t.value == 'import':
                self.err('import must be at the top of the file')
            st = self.statement()
            stats.append(st)
            last_line = self.prev_line()
            ender = st
            while isinstance(ender, A.Do) and ender.block.stats:      # do return end (1.2)
                ender = ender.block.stats[-1]
            if isinstance(ender, (A.Return, A.Break, A.Continue)):
                st = ender
            if isinstance(st, (A.Return, A.Break, A.Continue)):
                nt = self.t
                if not (nt.kind == 'eof' or (nt.kind == 'kw' and nt.value in BLOCK_END)):
                    what = {A.Return: 'return', A.Break: 'break', A.Continue: 'continue'}[type(st)]
                    self.err(f"unreachable code after '{what}'; delete it or put the {what} inside an if", nt)
                break
        return A.Block(start.line, stats=stats)

    def import_stat(self):
        tok = self.adv()  # import
        rel = False
        if self.t.kind == 'sym' and self.t.value in ('..', '...') and self.t.line == tok.line:
            self.err(f"'{self.t.value}' cannot be used in import; write a path from the base folder, e.g. import a.c")
        if self.sym('.') and self.t.line == tok.line:        # import .a.b: from this file's folder (7.3)
            self.adv()
            rel = True
            if self.t.kind == 'eof' or self.t.line != tok.line or self.t.kind not in ('name', 'kw'):
                self.err("missing module name after '.'; write import .name", self.prev)
        elif self.t.kind == 'eof' or self.t.line != tok.line:     # 명세 7.2: the path is on import's line
            self.err("missing module name after 'import'; write import name", tok)
        parts = [self.expect_name().value]
        while self.t.kind == 'sym' and self.t.value in ('.', '..', '...') and self.t.line == tok.line:
            if self.t.value != '.':
                self.err(f"unexpected '{self.t.value}' in import path; write import {'.' if rel else ''}"
                         f"{'.'.join(parts)}.name")
            self.adv()
            if self.t.kind == 'eof' or self.t.line != tok.line:
                self.err(f"missing module name after '.'; write import {'.' if rel else ''}"
                         f"{'.'.join(parts)}.name", self.prev)
            parts.append(self.expect_name().value)
        path = '.'.join(parts)
        alias = None
        names = None
        if self.t.kind == 'name' and self.t.value == 'as' and self.t.line == tok.line:
            self.adv()
            alias = self.expect_name().value
            if self.sym('(') and self.t.line == self.prev_line():
                self.err("cannot rename a module and list names in one import; write two import lines")
        elif self.sym('(') and self.t.line == self.prev_line():
            self.adv()
            names = []
            while True:
                if self.sym('*'):                 # import geom (*): there is no import * (명세 7.1)
                    mod = ('.' if rel else '') + path
                    self.err(f"'*' is not used in import; write import {mod}, "
                             f"or list the names: import {mod} (name1, name2)")
                n = self.expect_name().value
                a = None
                if self.t.kind == 'name' and self.t.value == 'as':
                    self.adv()
                    a = self.expect_name().value
                names.append((n, a))
                if self.accept_sym(','):
                    if self.sym(')'):
                        break
                    continue
                break
            self.expect_sym(')')
        elif self.sym('{') and self.t.line == self.prev_line():
            # import geom {Vec, Vec3}
            j = self.k
            depth = 0
            while True:
                tt = self.toks[j]
                if tt.kind == 'eof':
                    break
                if tt.is_('sym', '{'):
                    depth += 1
                if tt.is_('sym', '}'):
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            inner = self.src[self.t.end:self.toks[j].pos].strip()
            self.err(f"import names go in parentheses; write import {'.' if rel else ''}{path} ({inner})")
        return A.Import(tok.line, pos=tok.pos, end=self.prev.end, path=path, alias=alias, names=names, rel=rel)

    # ---------- statements ----------
    def statement(self):
        t = self.t
        if t.kind == 'kw':
            v = t.value
            if v == 'let':
                return self.let_stat()
            if v == 'const':
                return self.const_stat()
            if v == 'func':
                return self.func_stat()
            if v == 'class':
                return self.class_stat()
            if v == 'if':
                return self.if_stat()
            if v == 'while':
                return self.while_stat()
            if v == 'for':
                return self.for_stat()
            if v == 'do':
                self.adv()
                b = self.block()
                self.expect_kw('end')
                return A.Do(t.line, block=b)
            if v == 'return':
                self.adv()
                exprs = []
                nt = self.t
                if not (nt.kind == 'eof' or (nt.kind == 'kw' and nt.value in BLOCK_END)) and nt.line == t.line:
                    exprs = self.explist()
                return A.Return(t.line, exprs=exprs)
            if v == 'break':
                self.adv()
                return A.Break(t.line)
            if v == 'continue':
                self.adv()
                return A.Continue(t.line)
        if t.kind == 'name':
            nt = self.look()
            same = nt.line == t.line
            # 명세 1.5, 7.2: the hints are for names the file does not declare (`let repeat = 0` makes
            # repeat an ordinary name: repeat += 1)
            foreign = t.value in ('local', 'function', 'goto', 'repeat', 'use') and not self.file_declares(t.value)
            if foreign and t.value in ('local', 'function', 'goto') and nt.kind in ('name', 'kw') and same \
                    and not nt.is_('sym', '='):
                msg = {'local': "'local' is not in SofiaScript; use let",
                       'function': "'function' is not in SofiaScript; use func",
                       'goto': "'goto' is not in SofiaScript; use break, or move the code into a func and return"}[t.value]
                self.err(msg)
            if foreign and t.value == 'repeat':
                self.err("'repeat' is not in SofiaScript; use while true do ... if cond then break end end")
            if foreign and t.value == 'use' and nt.kind == 'name' and same:
                path = self.modpath_text(1)
                self.err(f"'use' is not in SofiaScript; write import {path} at the top of the file")
            if t.value == 'from' and same and (nt.kind == 'name' or (
                    nt.kind == 'sym' and nt.value in ('.', '..', '...') and self.import_on_line(t.line))):
                self.from_import_error()         # (`from.x = 1` with a variable named from is not one)
        return self.expr_stat()

    def import_on_line(self, line):
        j = self.k
        while self.toks[j].kind != 'eof' and self.toks[j].line == line:
            if self.toks[j].is_('kw', 'import'):
                return True
            j += 1
        return False

    def modpath_text(self, off):
        parts = [self.look(off).value]
        j = off + 1
        while self.look(j).is_('sym', '.') and self.look(j + 1).kind == 'name':
            parts.append(self.look(j + 1).value)
            j += 2
        return '.'.join(parts)

    def from_import_error(self):
        first = self.look(1)
        if first.kind == 'sym' and first.value in ('..', '...'):
            self.err(f"'from' is not in SofiaScript, and '{first.value}' cannot be used in import; "
                     f"write a path from the base folder, e.g. import a.b")
        if first.is_('sym', '.'):                 # from . import c / from .c import f (명세 7.2)
            if self.look(2).kind == 'name' and not self.look(2).is_('kw', 'import'):
                path = '.' + self.modpath_text(2)
            else:
                path = None
        else:
            path = self.modpath_text(1)
        j = self.k + 1
        while self.toks[j].kind != 'eof' and not self.toks[j].is_('kw', 'import'):
            j += 1
        if self.toks[j].kind == 'eof':
            self.err('syntax error')
        line = self.toks[j].line
        k = j + 1
        while self.toks[k].kind != 'eof' and self.toks[k].line == line:
            k += 1
        names = self.src[self.toks[j].end:self.toks[k - 1].end].strip()
        many = names == '*' or ',' in names
        if path == '.lib' or (path is None and names.split(' ')[0] == 'lib' and not many):
            lib = 'lib.name' if path is None or many else 'lib.' + names      # from .lib import fx [as f]
            self.err(f"'from' is not in SofiaScript; write import {lib} at the top of the file")
        if path is not None and path.startswith('.lib.'):                      # from .lib.fx import glow
            path = path[1:]
        if path is None:                          # from . import c [as x]: the names are files here
            if many:
                self.err("'from' is not in SofiaScript; write one import .name line for each file "
                         "at the top of the file")
            self.err(f"'from' is not in SofiaScript; write import .{names} at the top of the file")
        if names == '*':
            self.err(f"'from' is not in SofiaScript; write import {path} at the top of the file")
        self.err(f"'from' is not in SofiaScript; write import {path} ({names}) at the top of the file")

    def namelist(self):
        names = [self.expect_name()]
        while self.accept_sym(','):
            names.append(self.expect_name())
        return names

    def let_stat(self):
        t = self.adv()
        if self.kw('func'):
            self.err("'let func' is not used; write func f() ... end, or let f = func() ... end")
        names = self.namelist()
        exprs = []
        if self.accept_sym('='):
            exprs = self.explist()
        return A.Local(t.line, pos=t.pos, end=self.prev.end, names=[n.value for n in names], exprs=exprs, const=False)

    def const_stat(self):
        t = self.adv()
        names = self.namelist()
        if not self.accept_sym('='):
            self.err(f"const '{names[0].value}' needs a value; write const {names[0].value} = ...", t)
        exprs = self.explist()
        return A.Local(t.line, pos=t.pos, end=self.prev.end, names=[n.value for n in names], exprs=exprs, const=True)

    def func_stat(self):
        t = self.adv()
        name = self.expect_name()
        if self.sym('.') or self.sym(':'):
            path = name.value
            while self.sym('.') or self.sym(':'):
                self.adv()
                path += '.' + self.expect_name().value
            self.err(f"'func {path}()' is not used; write {path} = func(...) ... end", t)
        f = self.funcbody(t, name.value)
        return A.FuncDecl(t.line, name=name.value, func=f)

    def funcbody(self, start, name, is_method=False):
        self.expect_sym('(')
        params, defaults, vararg = [], [], None
        seen_default = None
        if not self.sym(')'):
            while True:
                if self.sym('...'):
                    dots = self.adv()
                    if self.t.kind == 'name' and self.t.line == dots.line:
                        vararg = self.adv().value
                    else:
                        head = 'func' + (f' {name}' if name else '')
                        before = ''.join(p + ', ' for p in params)
                        self.err(f'name the rest parameter; write {head}({before}...args)', dots)
                    if self.sym(','):
                        self.err(f"the rest parameter '...{vararg}' must be the last parameter")
                    break
                n = self.expect_name()
                d = None
                if self.accept_sym('='):
                    d = self.expr()
                    seen_default = n
                elif seen_default is not None:
                    self.err(f"'{n.value}' needs a default value; parameters after a default must have one too", n)
                params.append(n.value)
                defaults.append(d)
                if not self.accept_sym(','):
                    break
        self.expect_sym(')')
        self.rest_stack.append(vararg)
        try:
            body = self.block()
        finally:
            self.rest_stack.pop()
        self.expect_kw('end')
        return self.mk(A.Func, start, params=params, defaults=defaults, vararg=vararg, body=body, name=name,
                       is_method=is_method)

    def class_stat(self):
        t = self.adv()
        name = self.expect_name()
        parent = None
        if self.sym(':'):
            self.err(f"':' is not used for inheritance; write class {name.value}(B)")
        if self.sym('(') and self.t.line == name.line:
            self.adv()
            if self.sym(')'):
                self.err(f"missing parent class in 'class {name.value}()'")
            parent = self.expr()
            if self.sym(','):
                self.err('class can inherit from only one parent')
            self.expect_sym(')')
        fields, methods = [], []
        last_line = None
        while not self.kw('end'):
            m = self.t
            if m.kind == 'eof':
                self.unexpected("'end'")
            if m.line == last_line:
                self.err('two statements on one line; put each on its own line')
            if m.is_('kw', 'let'):
                self.adv()
                names = self.namelist()
                exprs = []
                if self.accept_sym('='):
                    exprs = self.explist()
                fields.append(A.FieldDecl(m.line, names=[n.value for n in names], exprs=exprs))
            elif m.is_('kw', 'func'):
                self.adv()
                mn = self.expect_name()
                methods.append(self.funcbody(m, mn.value, is_method=True))
            elif m.is_('kw', 'const'):
                self.err("'const' is not allowed in a class body; use a module-level const")
            elif m.kind == 'name' and m.value == 'static':
                self.err("'static' is not in SofiaScript; use a module-level let or func")
            elif m.kind == 'name' and self.look().is_('sym', '='):
                self.adv()
                self.adv()
                try:
                    self.explist()
                    end = self.prev.end
                except Exception:
                    end = self.line_end(m)
                self.err(f"a field needs 'let'; write let {self.src[m.pos:end].strip()}", m)
            else:
                self.err('only fields (let) and methods (func) are allowed in a class body')
            last_line = self.prev_line()
        self.adv()
        return A.ClassDecl(t.line, pos=t.pos, end=self.prev.end, name=name.value, parent=parent,
                           fields=fields, methods=methods)

    def line_end(self, tok):
        j = self.src.find('\n', tok.pos)
        return len(self.src) if j < 0 else j

    def if_stat(self):
        t = self.adv()
        conds, blocks = [], []
        conds.append(self.expr())
        self.expect_kw('then')
        blocks.append(self.block())
        orelse = None
        while True:
            if self.kw('elseif'):
                self.adv()
                conds.append(self.expr())
                self.expect_kw('then')
                blocks.append(self.block())
            elif self.kw('else'):
                self.adv()
                orelse = self.block()
                self.expect_kw('end')
                break
            else:
                self.expect_kw('end')
                break
        return A.If(t.line, conds=conds, blocks=blocks, orelse=orelse)

    def while_stat(self):
        t = self.adv()
        cond = self.expr()
        self.expect_kw('do')
        b = self.block()
        self.expect_kw('end')
        return A.While(t.line, cond=cond, block=b)

    def for_stat(self):
        t = self.adv()
        n1 = self.expect_name()
        if self.sym('='):
            self.adv()
            start = self.expr()
            self.expect_sym(',')
            stop = self.expr()
            step = None
            if self.accept_sym(','):
                step = self.expr()
            self.expect_kw('do')
            b = self.block()
            self.expect_kw('end')
            return A.NumFor(t.line, pos=t.pos, end=self.prev.end, var=n1.value, start=start, stop=stop, step=step, block=b)
        names = [n1.value]
        if self.accept_sym(','):
            names.append(self.expect_name().value)
        self.expect_kw('in')
        e = self.expr()
        self.expect_kw('do')
        b = self.block()
        self.expect_kw('end')
        return A.ForIn(t.line, names=names, expr=e, block=b)

    def expr_stat(self):
        t = self.t
        e = self.suffixedexp()
        nt = self.t
        if nt.is_('sym', '=') or nt.is_('sym', ','):
            targets = [e]
            while self.accept_sym(','):
                targets.append(self.suffixedexp())
            if self.sym('+=') or self.sym('-=') or self.sym('*=') or self.sym('/=') or self.sym('//=') or self.sym('%='):
                self.err(f"'{self.t.value}' takes one target; put each on its own line")
            self.expect_sym('=')
            for tg in targets:
                self.check_target(tg)
            exprs = self.explist()
            return A.Assign(t.line, targets=targets, exprs=exprs)
        if nt.kind == 'sym' and nt.value in COMPOPS:
            self.adv()
            self.check_target(e)
            rhs = self.expr()
            return A.CompoundAssign(t.line, target=e, op=nt.value[:-1], expr=rhs)
        if nt.kind == 'sym' and nt.value == '++':
            self.err(f"'++' is not an operator in SofiaScript; use {self.text(e.pos, e.end)} += 1")
        if nt.kind == 'sym' and nt.value == '..=':
            self.adv()
            rhs = self.expr()
            tgt = self.text(e.pos, e.end)
            if isinstance(rhs, A.String):
                tail = values_quote(rhs.value)[1:-1]
            else:
                tail = '{' + self.text(rhs.pos, rhs.end) + '}'
            self.err(f"'..=' is not an operator in SofiaScript; write {tgt} = '{{{tgt}}}{tail}'", nt)
        if nt.kind == 'sym' and nt.value == '^=':
            self.err("'^' is not an operator in SofiaScript; use math.pow(x, y)")
        if isinstance(e, (A.Call, A.ColonCall, A.SuperCall)):
            return A.CallStat(t.line, call=e)
        if nt.kind == 'sym':
            self.special_symbol(nt)
        if (nt.kind in ('sym', 'kw') and nt.value in BINPREC) and nt.line == self.prev_line():
            self.err('an expression alone is not a statement; assign the result or call a function', t)
        if nt.line == self.prev_line() and nt.kind in ('str', 'interp') or nt.is_('sym', '{') and nt.line == self.prev_line():
            # print 'hi' / f{x = 1}
            if nt.kind in ('str', 'interp'):
                arg = self.text(nt.pos, nt.end)
            else:
                arg = self.text(nt.pos, self.matching_brace_end())
            self.err(f"call needs parentheses; write {self.text(e.pos, e.end)}({arg})")
        if nt.line == self.prev_line() and isinstance(e, (A.Name, A.Field)):
            arg = self.bare_argument()              # print x, use geom (a declared use, 명세 7.2)
            if arg is not None:
                self.err(f"call needs parentheses; write {self.text(e.pos, e.end)}({arg})")
        if nt.line == self.prev_line() and nt.kind not in ('eof',) and not (nt.kind == 'kw' and nt.value in BLOCK_END):
            self.err('two statements on one line; put each on its own line', nt)
        self.err('an expression alone is not a statement; assign the result or call a function', t)

    def bare_argument(self):
        """`f x`, `f a.b`, `f 3` up to the end of the line: the argument's text, else None."""
        toks = self.toks
        j = self.k
        first = toks[j]
        if first.kind == 'num':
            j += 1
        elif first.kind == 'name':
            j += 1
            while toks[j].is_('sym', '.') and toks[j + 1].kind == 'name' and toks[j + 1].line == first.line:
                j += 2
        else:
            return None
        nx = toks[j]
        if nx.kind != 'eof' and nx.line == first.line and not (nx.kind == 'kw' and nx.value in BLOCK_END):
            return None
        return self.text(first.pos, toks[j - 1].end)

    def matching_brace_end(self):
        j = self.k
        depth = 0
        while self.toks[j].kind != 'eof':
            tt = self.toks[j]
            if tt.is_('sym', '{'):
                depth += 1
            elif tt.is_('sym', '}'):
                depth -= 1
                if depth == 0:
                    return tt.end
            j += 1
        return self.toks[j].pos

    def check_target(self, e):
        if isinstance(e, (A.Name, A.Index, A.Field)):       # 명세 2.2 var: no (x) = 2
            return
        self.err('syntax error: cannot assign to this expression')

    # ---------- expressions ----------
    def explist(self):
        es = [self.expr()]
        while self.accept_sym(','):
            es.append(self.expr())
        return es

    def expr(self):
        """A full expression: if-expression or operator expression."""
        if self.kw('if'):
            e = self.if_expr()
            nt = self.t
            if nt.kind in ('sym', 'kw') and nt.value in BINPREC and nt.line == self.prev_line():
                src = self.text(e.pos, e.end)
                self.err(f'if expression next to an operator needs parentheses; write ({src})')
            return e
        return self.binexpr(0)

    def if_expr(self):
        t = self.adv()
        conds, exprs = [], []
        conds.append(self.expr())
        self.expect_kw('then')
        exprs.append(self.expr())
        while self.kw('elseif'):
            self.adv()
            conds.append(self.expr())
            self.expect_kw('then')
            exprs.append(self.expr())
        if not self.kw('else'):
            self.err("if expression needs 'else'")
        self.adv()
        orelse = self.expr()
        return self.mk(A.IfExpr, t, conds=conds, exprs=exprs, orelse=orelse)

    def binop_token(self):
        t = self.t
        if t.kind == 'sym' and t.value in BINPREC:
            return t.value
        if t.kind == 'kw' and t.value in ('and', 'or'):
            return t.value
        return None

    def binexpr(self, limit):
        start = self.t
        if (self.kw('not')) or self.sym('-'):
            op = self.adv().value
            operand = self.binexpr(UNARY_PREC)
            left = self.mk(A.UnOp, start, op=op, operand=operand)
        else:
            left = self.simpleexp()
        while True:
            t = self.t
            if t.kind == 'sym' and t.value in ('..', '^'):
                self.special_symbol(t)
            op = self.binop_token()
            if op is None or BINPREC[op] <= limit:
                break
            self.adv()
            if self.kw('if'):
                ie = self.if_expr()
                src = self.text(ie.pos, ie.end)
                self.err(f'if expression next to an operator needs parentheses; write ({src})', t)
            right = self.binexpr(BINPREC[op])
            if op == 'and':
                left = self.mk(A.And, start, left=left, right=right)
            elif op == 'or':
                left = self.mk(A.Or, start, left=left, right=right)
            elif op in ORDER_OPS and isinstance(left, A.BinOp) and left.op in ORDER_OPS:
                # 0 <= i < n: neighbours compared, joined with and (명세 2.5). A parenthesized (a < b) is a Paren
                left = self.mk(A.Chain, start, ops=[left.op, op], operands=[left.left, left.right, right])
            elif op in ORDER_OPS and isinstance(left, A.Chain):
                left.ops.append(op)
                left.operands.append(right)
                left.end = self.prev.end
            else:
                left = self.mk(A.BinOp, start, op=op, left=left, right=right)
        return left

    def simpleexp(self):
        t = self.t
        if t.kind == 'num':
            self.adv()
            return self.mk(A.Number, t, value=t.value)
        if t.kind == 'kw':
            if t.value == 'nil':
                self.adv()
                return self.mk(A.Nil, t)
            if t.value == 'true':
                self.adv()
                return self.mk(A.TrueLit, t)
            if t.value == 'false':
                self.adv()
                return self.mk(A.FalseLit, t)
            if t.value == 'func':
                self.adv()
                return self.funcbody(t, None)
            if t.value == 'if':
                ie = self.if_expr()
                self.err(f'if expression next to an operator needs parentheses; write ({self.text(ie.pos, ie.end)})', t)
        if t.is_('sym', '...'):
            self.dots_error(t)
        return self.suffixedexp()

    def dots_error(self, t):
        rest = self.rest_stack[-1] if self.rest_stack else None
        if rest:
            self.err(f"'...' is not an expression; use {rest}", t)
        self.err("'...' is not an expression; use the rest parameter, e.g. func f(...args)", t)

    def primaryexp(self):
        t = self.t
        if t.kind == 'name':
            self.adv()
            return self.mk(A.Name, t, name=t.value)
        if t.is_('kw', 'self'):
            self.adv()
            return self.mk(A.Self, t)
        if t.is_('kw', 'super'):
            self.adv()
            if not self.sym('.'):
                self.err("'super' can only be used as super.name(...)", t)
            self.adv()
            n = self.expect_name()
            if not (self.sym('(') and self.t.line == n.line):
                self.err("'super' can only be used as super.name(...)", t)
            args = self.args()
            return self.mk(A.SuperCall, t, name=n.value, args=args)
        if t.is_('sym', '('):
            self.adv()
            e = self.expr()
            self.expect_sym(')')
            return self.mk(A.Paren, t, expr=e)
        if t.kind == 'str':
            self.adv()
            return self.mk(A.String, t, value=t.value)
        if t.kind == 'interp':
            self.adv()
            parts = []
            for p in t.value:
                if isinstance(p, str):
                    parts.append(p)
                else:
                    sub = Parser(p, self.src, self.file)
                    sub.rest_stack = self.rest_stack        # '{...}' names the rest parameter too (5.3)
                    e = sub.expr()
                    if sub.t.kind != 'eof':
                        sub.unexpected("'}'")
                    parts.append(e)
            return self.mk(A.Interp, t, parts=parts)
        if t.is_('sym', '{'):
            return self.table()
        if t.kind == 'sym':
            self.special_symbol(t)
        self.unexpected('an expression')

    def suffixedexp(self):
        start = self.t
        e = self.primaryexp()
        while True:
            t = self.t
            if t.is_('sym', '.'):
                self.adv()
                n = self.expect_name()
                e = self.mk(A.Field, start, obj=e, name=n.value)
            elif t.is_('sym', '['):
                self.adv()
                k = self.expr()
                self.expect_sym(']')
                e = self.mk(A.Index, start, obj=e, key=k)
            elif t.is_('sym', ':'):
                self.adv()
                n = self.expect_name()
                if not (self.sym('(') and self.t.line == n.line):
                    from .stdlib_names import module_of
                    mod = module_of(n.value) or 'list'
                    self.err(f"':' must be followed by a call; to pass a function as a value use {mod}.{n.value}")
                args = self.args()
                e = self.mk(A.ColonCall, start, obj=e, name=n.value, args=args)
            elif t.is_('sym', '(') and t.line == self.prev_line():
                args = self.args()
                e = self.mk(A.Call, start, func=e, args=args)
            else:
                return e

    def args(self):
        self.expect_sym('(')
        if self.accept_sym(')'):
            return []
        es = self.explist()
        self.expect_sym(')')
        return es

    def table(self):
        t = self.adv()  # {
        if self.accept_sym('}'):
            return self.mk(A.ListLit, t, items=[])
        if self.sym('=') and self.look().is_('sym', '}'):
            self.adv()
            self.adv()
            return self.mk(A.DictLit, t, keys=[], values=[])
        is_dict = None
        items, keys, values = [], [], []
        seen = {}
        while True:
            if self.sym('}'):
                break
            field_dict = (self.t.kind == 'name' and self.look().is_('sym', '=')) or self.sym('[')
            if is_dict is None:
                is_dict = field_dict
            elif is_dict != field_dict:
                self.err('cannot mix list items and dict fields')
            if field_dict:
                if self.sym('['):
                    kt = self.adv()
                    k = self.expr()
                    self.expect_sym(']')
                    if isinstance(k, A.String):
                        kv = k.value
                    elif isinstance(k, A.Number):
                        self.err('dict key must be a str (got num)', kt)
                    elif isinstance(k, (A.TrueLit, A.FalseLit)):
                        self.err('dict key must be a str (got bool)', kt)
                    elif isinstance(k, A.Nil):
                        self.err('dict key must be a str (got nil)', kt)
                    else:
                        kv = None
                    key = kv if kv is not None else k
                else:
                    kv = self.adv().value
                    key = kv
                self.expect_sym('=')
                if kv is not None:
                    if kv in seen:
                        self.err(f"duplicate key '{kv}' in dict literal")
                    seen[kv] = True
                keys.append(key)
                values.append(self.expr())
            else:
                items.append(self.expr())
            if self.accept_sym(','):
                continue
            if self.sym(';'):
                self.err("';' cannot separate items; for rows write {{1, 2}, {3, 4}}")
            break
        self.expect_sym('}')
        if is_dict:
            return self.mk(A.DictLit, t, keys=keys, values=values)
        return self.mk(A.ListLit, t, items=items)
