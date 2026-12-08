"""The .sfc bytecode file (바이트코드.md 5장): one compiled program in one file.

    dump(vm, start_module) -> bytes      after compiling (the modules still have their AST)
    load(vm, data) -> [modules]          module 0 is the start file. No AST, no source: everything the VM
                                         runs comes from the bytes

Little-endian. Every section starts on a 4-byte boundary, so instruction words can be read in place.
`load` checks the file in this order before anything runs: header, sizes and indices while reading,
reserved bytes (always 0), the module graph, host symbols, then every prototype through verify.py (6장).
Any failure is a BytecodeError. Record sizes and reserved bytes: 바이트코드.md 5.3.
"""

import math
import struct
import zlib

from sofia import ast as A
from sofia.interp import Module
from sofia.values import UNINIT

from .compiler import Proto, ClassDesc, ImportEntry, Diag, MAX_REGS
from .encode import OPCODES, decode
from . import verify as V

MAGIC = b'\x1bSfc'
VERSION = 4                 # also fixes the GETCOLON name table (4.2) and the standard library names; 2: the
                            # constant-operand instructions (9.3); 3: os is imported (import os), like json;
                            # 4: here(), bound to each module's file (명세 7.3)
NUM_F64 = 1                 # numbers are IEEE 754 binary64
NONE = 0xFFFFFFFF           # "no string"
LINE_BLOCK = 128            # an absolute line every 128 instructions (5장)
HEADER = struct.Struct('<4sHBBIII')     # magic, version, number format, flags, host API, file size, strings

REF_NONE, REF_EXPR, REF_NAME, REF_FIELD = 0, 1, 2, 3
UP_KINDS = ('reg', 'up', 'class')


class BytecodeError(Exception):
    """The file cannot be run: wrong kind, version, host, or damaged (caught by the loader or verifier)."""


# ---------------------------------------------------------------- host API (VM개발방향 8.2)

def host_api_hash(vm):
    """Names, signatures, class parents and field order the compiler assumed, independent of the order
    the host registered them. The standard library is covered by VERSION."""
    lines = sorted(vm.host_api)
    return zlib.crc32('\n'.join(lines).encode('utf-8'))


# ---------------------------------------------------------------- writing

class Writer:
    def __init__(self):
        self.b = bytearray()
        self.strings = {}

    def u8(self, v):
        self.b += struct.pack('<B', v)

    def u16(self, v):
        self.b += struct.pack('<H', v)

    def u32(self, v):
        self.b += struct.pack('<I', v)

    def i32(self, v):
        self.b += struct.pack('<i', v)

    def f64(self, v):
        self.b += struct.pack('<d', v)

    def pad(self):
        while len(self.b) % 4:
            self.b.append(0)

    def s(self, text):
        """A string by its number in the string table (NONE for None)."""
        if text is None:
            self.u32(NONE)
            return
        i = self.strings.get(text)
        if i is None:
            i = self.strings[text] = len(self.strings)
        self.u32(i)


def node_text(mod, node):
    """What the reference interpreter's src_of shows: the source, or 'x' past 40 characters."""
    if node is None or node.pos is None or not mod.src:
        return 'x'
    t = mod.src[node.pos:node.end]
    return t if len(t) <= 40 else 'x'


def write_ref(w, mod, node):
    if node is None:
        w.u8(REF_NONE), w.u8(0), w.u16(0), w.u32(NONE), w.u32(NONE)
        return
    kind = REF_NAME if isinstance(node, A.Name) else REF_FIELD if isinstance(node, A.Field) else REF_EXPR
    w.u8(kind), w.u8(0), w.u16(0)
    w.s(node.name if kind != REF_EXPR else None)
    w.s(node_text(mod, node))


def subject_of(node):
    """2.3: the part of the node a message shows (the received value of an index, field or call, the
    iterated expression of a for … in)."""
    if isinstance(node, A.ForIn):
        return node.expr
    obj = getattr(node, 'obj', None)
    return obj if isinstance(obj, A.Node) else None


def write_lines(w, lines):
    n = len(lines)
    anchors = [lines[i] for i in range(0, n, LINE_BLOCK)]
    w.u32(len(anchors))
    for x in anchors:
        w.u32(x)
    escapes = []
    for i in range(n):
        if i % LINE_BLOCK == 0:
            w.u8(0)
            continue
        d = lines[i] - lines[i - 1]
        if -127 <= d <= 127:
            w.b += struct.pack('<b', d)
        else:
            w.b += struct.pack('<b', -128)
            escapes.append((i, lines[i]))
    w.pad()
    w.u32(len(escapes))
    for pc, line in escapes:
        w.u32(pc), w.u32(line)


def write_proto(w, mod, p):
    w.s(p.name), w.s(p.display), w.u32(p.line)
    w.u8(p.nparams), w.u8(int(p.rest) | int(p.is_method) << 1 | int(p.hidden) << 2), w.u8(p.nregs), w.u8(0)
    w.u32(len(p.words))
    for x in p.words:
        w.u32(x)
    write_lines(w, p.lines)
    w.u32(len(p.consts))
    for k in p.consts:
        if isinstance(k, float):
            w.u8(1), w.u8(0), w.u16(0), w.f64(k)
        elif isinstance(k, str):
            w.u8(2), w.u8(0), w.u16(0), w.s(k)
        else:
            raise BytecodeError(f'cannot write constant {k!r}')
    w.u32(len(p.fields))
    for name in p.fields:
        w.s(name)
    w.u32(len(p.upvals))
    for kind, k, name in p.upvals:
        w.u8(UP_KINDS.index(kind)), w.u8(0), w.u16(k), w.s(name)
    w.u32(len(p.protos))
    for child in p.protos:
        write_proto(w, mod, child)
    w.u32(len(p.classes))
    for c in p.classes:
        w.s(c.name), w.u32(c.node.line), w.u8(int(c.has_parent)), w.u8(0), w.u16(0)
        w.u32(len(c.fields))
        for name, has_default in c.fields:
            w.s(name), w.u32(int(has_default))
        w.u32(len(c.methods))
        for name, pi in c.methods:
            w.s(name), w.u32(pi)
        w.u32(len(c.default_protos))
        for pi in c.default_protos:
            w.u32(pi)
    recs = [(pc, d) for pc, d in enumerate(p.diag) if d is not None]
    w.u32(len(recs))
    for pc, d in recs:
        w.u32(pc), w.u32(d.node.line if d.node is not None else p.lines[pc])
        write_ref(w, mod, subject_of(d.node) if d.node is not None else None)
        write_ref(w, mod, d.fnode)
        w.s(d.name), w.s(d.recv), w.u8(int(bool(d.cls))), w.u8(0), w.u16(0)


def program_modules(start):
    """The start module first, then every Sofia module it imports, in the order they are first met
    (depth first; a stack instead of recursion, so a long import chain cannot reach the recursion limit)."""
    order, seen = [], set()
    stack = [start]
    while stack:
        m = stack.pop()
        if id(m) in seen or m.is_builtin:
            continue
        seen.add(id(m))
        order.append(m)
        stack.extend(reversed(m.deps))
    return order


def dump(vm, start):
    mods = program_modules(start)
    index = {id(m): i for i, m in enumerate(mods)}
    w = Writer()
    w.u32(len(mods))
    for m in mods:
        w.s(m.name), w.s(m.file)
        w.u32(len(m.slot_names))
        for name in m.slot_names:
            w.s(name)
        d = m.exports.get('main')
        w.i32(m.slot_index[d] if d is not None and d.kind == 'func' else -1)
        deps = [x for x in m.deps if not x.is_builtin]
        w.u32(len(deps))
        for x in deps:
            w.u32(index[id(x)])
        w.u32(len(m.imports))
        for e in m.imports:
            if e.module.is_builtin:
                w.u8(1), w.u8(0), w.u16(0), w.s(e.module.name), w.s(e.key)
            else:
                w.u8(0), w.u8(0), w.u16(0), w.u32(index[id(e.module)]), w.u32(e.module.slot_index[e.key])
            w.s(e.label)
        w.u32(len(m.symbols))
        for name in m.symbols:
            w.s(name)
        write_proto(w, m, m.proto)
    body = bytes(w.b)
    strings = bytearray()
    for text in w.strings:           # insertion order = string numbers
        raw = text.encode('utf-8')
        strings += struct.pack('<I', len(raw)) + raw
        while len(strings) % 4:
            strings.append(0)
    size = HEADER.size + len(strings) + len(body)
    head = HEADER.pack(MAGIC, VERSION, NUM_F64, 0, host_api_hash(vm), size, len(w.strings))
    return head + bytes(strings) + body


# ---------------------------------------------------------------- reading

class Reader:
    def __init__(self, data, pos=0):
        self.d = data
        self.p = pos
        self.strings = []

    def need(self, n):
        if n < 0 or self.p + n > len(self.d):
            raise BytecodeError('bytecode file is damaged: unexpected end of file')

    def take(self, fmt, n):
        self.need(n)
        v = struct.unpack_from(fmt, self.d, self.p)[0]
        self.p += n
        return v

    def u8(self):
        return self.take('<B', 1)

    def u16(self):
        return self.take('<H', 2)

    def u32(self):
        return self.take('<I', 4)

    def i32(self):
        return self.take('<i', 4)

    def i8(self):
        return self.take('<b', 1)

    def f64(self):
        v = self.take('<d', 8)
        return math.nan if v != v else v          # one NaN (1.15, VM개발방향 6.x)

    def pad(self):
        while self.p % 4:
            if self.u8() != 0:
                raise BytecodeError('bytecode file is damaged: padding is not zero')

    def zero(self, n):
        """Reserved bytes: always 0 (every format so far)."""
        for _ in range(n):
            if self.u8() != 0:
                raise BytecodeError('bytecode file is damaged: a reserved byte is not zero')

    def count(self, min_size):
        """A count of records that are at least min_size bytes each: no huge allocation from a bad count."""
        n = self.u32()
        if n * min_size > len(self.d) - self.p:
            raise BytecodeError('bytecode file is damaged: a count is larger than the file')
        return n

    def s(self, allow_none=False):
        i = self.u32()
        if i == NONE and allow_none:
            return None
        if i >= len(self.strings):
            raise BytecodeError('bytecode file is damaged: string number out of range')
        return self.strings[i]


def bad(msg):
    raise BytecodeError('bytecode file is damaged: ' + msg)


class DiagNode(A.Node):
    """The node a message helper receives: only what the diagnostic table (2.3) keeps."""
    fields = ('obj', 'expr', 'name', 'info')


def read_ref(r, line):
    kind = r.u8()
    r.zero(3)
    name = r.s(allow_none=True)
    text = r.s(allow_none=True)
    if kind == REF_NONE:
        return None
    if kind == REF_NAME:
        n = A.Name(line, name=name)
    elif kind == REF_FIELD:
        n = A.Field(line, name=name)
    elif kind == REF_EXPR:
        n = DiagNode(line)
    else:
        bad('unknown kind in the diagnostic table')
    if kind != REF_EXPR and name is None:
        bad('a name is missing in the diagnostic table')
    n._text = text if text is not None else 'x'
    return n


def read_lines(r, n):
    nanchor = r.count(4)
    if nanchor != (n + LINE_BLOCK - 1) // LINE_BLOCK:
        bad('line table size')
    anchors = [r.u32() for _ in range(nanchor)]
    r.need(n)
    deltas = [r.i8() for _ in range(n)]
    r.pad()
    nesc = r.count(8)
    esc = {}
    for _ in range(nesc):
        pc, line = r.u32(), r.u32()
        if pc >= n or pc in esc or deltas[pc] != -128 or pc % LINE_BLOCK == 0:
            bad('line table escape')
        esc[pc] = line
    lines = []
    cur = 0
    for i in range(n):
        if i % LINE_BLOCK == 0:
            if deltas[i] != 0:
                bad('line table')
            cur = anchors[i // LINE_BLOCK]
        elif deltas[i] == -128:
            if i not in esc:
                bad('line table escape')
            cur = esc[i]
        else:
            cur += deltas[i]
        if not 0 <= cur <= 0xFFFFFFFF:
            bad('line out of range')
        lines.append(cur)
    if len(esc) != sum(1 for i in range(n) if i % LINE_BLOCK and deltas[i] == -128):
        bad('line table escape')
    return lines


def read_proto(r, mod, depth=0):
    if depth > 200:
        bad('functions nested too deeply')
    name = r.s(allow_none=True)
    display = r.s()
    line = r.u32()
    p = Proto(mod, name, display, line)
    p.nparams, flags, p.nregs, z = r.u8(), r.u8(), r.u8(), r.u8()
    if flags & ~7 or z:
        bad('function header flags')
    p.rest, p.is_method, p.hidden = bool(flags & 1), bool(flags & 2), bool(flags & 4)
    n = r.count(4)
    if n == 0:
        bad('a function without instructions')
    p.words = [r.u32() for _ in range(n)]
    for i, x in enumerate(p.words):
        if x & 0x7F >= len(OPCODES):
            bad(f'{display} #{i + 1}: unknown instruction number {x & 0x7F}')
    p.code = [decode(x) for x in p.words]
    p.lines = read_lines(r, n)
    for _ in range(r.count(8)):
        tag = r.u8()
        if r.u8() or r.u16():
            bad('constant padding')
        if tag == 1:
            p.consts.append(r.f64())
        elif tag == 2:
            p.consts.append(r.s())
        else:
            bad('unknown constant kind')
    p.fields = [r.s() for _ in range(r.count(4))]
    for _ in range(r.count(8)):
        kind = r.u8()
        r.zero(1)
        k = r.u16()
        uname = r.s()
        if kind >= len(UP_KINDS):
            bad('unknown upvalue kind')
        p.upvals.append((UP_KINDS[kind], k, uname))
    for _ in range(r.count(24)):
        p.protos.append(read_proto(r, mod, depth + 1))
    for _ in range(r.count(24)):
        cname = r.s()
        cline = r.u32()
        has_parent = r.u8()
        r.zero(3)
        if has_parent > 1:
            bad('class flags')
        fields = []
        for _ in range(r.count(8)):
            fname, dflt = r.s(), r.u32()
            if dflt > 1:
                bad('class flags')
            fields.append((fname, bool(dflt)))
        methods = [(r.s(), r.u32()) for _ in range(r.count(8))]
        defaults = [r.u32() for _ in range(r.count(4))]
        node = DiagNode(cline, name=cname)
        c = ClassDesc.__new__(ClassDesc)
        c.node, c.name, c.info, c.has_parent = node, cname, None, bool(has_parent)
        c.fields, c.methods, c.default_protos = fields, methods, defaults
        p.classes.append(c)
    p.diag = [None] * n
    last = -1
    for _ in range(r.count(44)):
        pc, dline = r.u32(), r.u32()
        if pc >= n or pc <= last:
            bad('diagnostic table order')
        last = pc
        subject = read_ref(r, dline)
        fnode = read_ref(r, dline)
        dname = r.s(allow_none=True)
        recv = r.s(allow_none=True)
        cls = r.u8()
        r.zero(3)
        if cls > 1:
            bad('diagnostic class flag')
        node = DiagNode(dline, obj=subject, expr=subject)
        p.diag[pc] = Diag(node, fnode, recv, dname, bool(cls))
    for pc in range(n):                     # no record: a message falls back to its line only (5.5)
        if p.diag[pc] is None:
            p.diag[pc] = Diag(DiagNode(p.lines[pc]))
    return p


def resolve_symbol(vm, name, m=None):
    scope = vm.builtin_scope.names
    d = scope.get(name)
    if d is not None and d.kind == 'builtin':
        if d is vm.here_decl and m is not None:     # 형식 4: each module's here() knows its folder (명세 7.3)
            from sofia.herepath import file_ok
            if not file_ok(m.file):
                bad(f"module '{m.name}' has a file name here() cannot use")
            return vm.here_for(m.file)
        return d.value
    head, _, member = name.partition('.')
    d = scope.get(head)
    if member and d is not None and d.kind == 'builtin_module' and member in d.value:
        return d.value[member]
    raise BytecodeError(f"bytecode file needs '{name}', which this host does not provide")


def builtin_module(vm, name):
    if name in vm.std.importable:              # json, os
        return vm.std.module(name)
    m = vm.host_modules.get(name)
    if m is None:
        raise BytecodeError(f"bytecode file needs module '{name}', which this host does not provide")
    return m


def load(vm, data):
    data = bytes(data)
    if len(data) < HEADER.size or data[:4] != MAGIC:
        raise BytecodeError('not a SofiaScript bytecode file')
    magic, version, numfmt, flags, api, size, nstr = HEADER.unpack_from(data, 0)
    if version != VERSION:
        raise BytecodeError(f'bytecode format {version} is not supported (this VM reads format {VERSION})')
    if numfmt != NUM_F64:
        raise BytecodeError('bytecode file uses another number format (this VM uses 64-bit numbers)')
    if flags:
        bad('header flags')
    if size != len(data):
        bad(f'file size is {len(data)} bytes, the header says {size}')
    mine = host_api_hash(vm)
    if api != mine:
        raise BytecodeError(f'bytecode file was built for a different host (host API {api:08x}, this host {mine:08x})')
    r = Reader(data, HEADER.size)
    if nstr * 4 > len(data) - r.p:
        bad('a count is larger than the file')
    for _ in range(nstr):
        n = r.u32()
        r.need(n)
        try:
            r.strings.append(data[r.p:r.p + n].decode('utf-8'))
        except UnicodeDecodeError:
            bad('a string is not UTF-8')
        r.p += n
        r.pad()
    nmod = r.count(40)
    if nmod == 0:
        bad('no modules')
    mods, raw = [], []
    for _ in range(nmod):
        m = Module(r.s(), r.s(), None)
        m.slot_names = [r.s() for _ in range(r.count(4))]
        m.main_slot = r.i32()
        if not -1 <= m.main_slot < len(m.slot_names) or (m.main_slot >= 0 and m.slot_names[m.main_slot] != 'main'):
            bad('main slot')
        deps = [r.u32() for _ in range(r.count(4))]
        imports = []
        for _ in range(r.count(16)):
            kind = r.u8()
            r.zero(3)
            if kind == 0:
                target, key = r.u32(), r.u32()
            elif kind == 1:
                target, key = r.s(), r.s()
            else:
                bad('import kind')
            imports.append((kind, target, key, r.s()))
        m.symbols = [r.s() for _ in range(r.count(4))]
        m.proto = read_proto(r, m)
        mods.append(m)
        raw.append((deps, imports))
    if r.p != len(data):
        bad('bytes after the last module')
    names = set()
    files = set()
    for m, (deps, imports) in zip(mods, raw):
        if m.name in names:
            bad(f"module '{m.name}' twice")
        names.add(m.name)
        if m.file in files:                 # a module is its file (명세 7.3): one here() for each
            bad(f"module file '{m.file}' twice")
        files.add(m.file)
        for i in deps:
            if i >= nmod:
                bad('module number out of range')
        m.deps = [mods[i] for i in deps]
        m.imports = []
        for kind, target, key, label in imports:
            if kind == 0:
                if target >= nmod or key >= len(mods[target].slot_names):
                    bad('import out of range')
                if target not in deps:
                    bad(f"module '{m.name}' reads a module it does not import")
                m.imports.append(ImportEntry(mods[target], key, label))
            else:
                t = builtin_module(vm, target)
                if key not in t.builtin_names:
                    raise BytecodeError(f"bytecode file needs '{target}.{key}', which this host does not provide")
                m.imports.append(ImportEntry(t, key, label))
        m.symvals = [resolve_symbol(vm, s, m) for s in m.symbols]
        m.slots = [UNINIT] * len(m.slot_names)
        m.exports = {}
        m.executed = False
    state = {}                              # 1.8: the initialization order must have no cycle
    for root in mods:                       # depth first in the order of a recursive visit, with a stack:
        if state.get(id(root)) == 2:        # a long import chain must not reach the recursion limit
            continue
        state[id(root)] = 1
        stack = [[root, 0]]
        while stack:
            top = stack[-1]
            m, k = top
            if k < len(m.deps):
                top[1] += 1
                d = m.deps[k]
                if state.get(id(d)) == 1:
                    bad(f"modules import each other in a cycle ('{d.name}')")
                if state.get(id(d)) == 2:
                    continue
                state[id(d)] = 1
                stack.append([d, 0])
            else:
                state[id(m)] = 2
                stack.pop()
    for m in mods:
        try:
            V.verify(m.proto)
        except V.VerifyError as e:
            bad(str(e))
    return mods
