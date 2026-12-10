"""Tests of the .sfc file and its verifier (바이트코드.md 5·6장, 6단계).

    python sfc_tests.py          # all four parts
    python sfc_tests.py -v       # details of failures
    python sfc_tests.py --fuzz N # N damaged files (default 3000)

1. 소스 없이: every example program is compiled into one .sfc, written to another folder, and run from that
   file alone (no .sf files there). Output and errors must be what the example says, also for the other
   start files of an example (`geom.sf`를 실행하면) and the host examples.
2. 파일 머리와 호스트: wrong magic, format, number format, file size, a different host API.
3. 검증 규칙: real programs with one instruction or description broken by hand, one per rule; each must be
   refused with that rule's message.
4. 깨뜨린 파일: seeded random changes to real .sfc files (bytes, words, truncation). The loader and the
   verifier refuse them, or they run; nothing may crash. A crash is any Python exception other than the VM's
   own (SofiaError, BytecodeError), the step budget, or the recursion limit.
"""

import io
import os
import random
import re
import shutil
import struct
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sofiavm                                     # noqa: E402
from sofia import run_big_stack                     # noqa: E402
from sofia.errors import SofiaError, CompileErrors  # noqa: E402
from sofiavm import sfc                            # noqa: E402
from sofiavm.vm import VM, OP_COUNTS                # noqa: E402
from sofiavm.compiler import compile_module         # noqa: E402
from sofiavm.encode import encode                   # noqa: E402
from sofia import ast as A                          # noqa: E402

sys.path.insert(0, os.path.join(HERE, '..', '0-AST-interpreter'))
import run_examples                                 # noqa: E402
from fake_host import FakeHost                      # noqa: E402


def write_files(d, files):
    for name, src in files.items():
        p = os.path.join(d, *name.split('/'))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w', encoding='utf-8') as f:
            f.write(src + '\n')


def compile_bytes(files, start='main.sf', host=None):
    with tempfile.TemporaryDirectory() as d:
        write_files(d, files)
        vm = VM(d, out=io.StringIO())
        if host is not None:
            host.setup(vm)
        return vm.compile_program(start)


# ---------------------------------------------------------------- 1. 소스 없이

def run_sfc_alone(data, host=None):
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, 'prog.sfc')
        with open(p, 'wb') as f:
            f.write(data)
        assert not [x for x in os.listdir(d) if x.endswith('.sf')]
        buf = io.StringIO()
        res = sofiavm.run_file(p, out=buf, host=host)
        return buf.getvalue().rstrip('\n'), res


def ast_run(files, start, host):
    with tempfile.TemporaryDirectory() as d:
        write_files(d, files)
        buf = io.StringIO()
        res = sofiavm.ast_run_file(os.path.join(d, *start.split('/')), out=buf, host=host)
        return buf.getvalue().rstrip('\n'), res


def test_no_source(verbose):
    """Every example (with or without an expected output) and every start file: the reference interpreter
    on the sources and the VM on the .sfc alone must give the same output, stage, error strings
    (`file:line: message`) and, for host examples, the same host calls in the same order."""
    ok = total = 0
    for fid, fname in run_examples.FILES:
        for ex in run_examples.parse_examples(os.path.join(run_examples.EXAMPLE_DIR, fname)):
            if not ex['code']:
                continue
            host_example = ex['output'] is None and '호스트' in ex['title']
            files = run_examples.split_files(ex['code'])
            for start in ['main.sf'] + [s for s, _ in ex['runs']]:
                total += 1
                key = f'{fid}-{ex["num"]} {start}'
                h1 = FakeHost() if host_example else None
                out1, r1 = ast_run(files, start, h1)
                try:
                    data = compile_bytes(files, start, FakeHost() if host_example else None)
                except CompileErrors as e:
                    if r1.stage == 'compile' and [str(x) for x in e.errors] == r1.errors:
                        ok += 1
                    else:
                        print(f'FAIL {key}: compile errors differ: {[str(x) for x in e.errors]} vs {r1.errors}')
                    continue
                except Exception as e:      # noqa: BLE001
                    print(f'FAIL {key}: {e!r}')
                    continue
                h2 = FakeHost() if host_example else None
                out2, r2 = run_sfc_alone(data, h2)
                same = (out1 == out2 and r1.stage == r2.stage and r1.errors == r2.errors
                        and (h1 is None or h1.log == h2.log))
                if same:
                    ok += 1
                else:
                    print(f'FAIL {key}: AST {r1.stage} {r1.errors} / .sfc {r2.stage} {r2.errors}')
                    if verbose:
                        print('     AST :', out1[:300])
                        print('     .sfc:', out2[:300])
    for name, src, expected in SAVED_RUNS:          # 6장's list of normal inputs to keep passing
        total += 1
        try:
            out, res = run_sfc_alone(compile_bytes({'main.sf': src}))
        except Exception as e:      # noqa: BLE001
            print(f'FAIL {name}: {e!r}')
            continue
        if res.stage == 'ok' and out == expected:
            ok += 1
        else:
            print(f'FAIL {name}: stage {res.stage} {res.errors} got {out!r}')
    print(f'소스 없이 .sfc만 실행 (기준 실행기와 대조): {ok}/{total} 통과')
    return ok, total


SAVED_RUNS = [
    ('return f(g())', "func g() return 1, 2 end\nfunc f(...xs) return len(xs) end\nfunc h() return f(g()) end\nprint(h())", '2'),
    ('return obj.m(other.n())',
     "class A\n    func m(...xs) return xs end\nend\nclass B\n    func n() return 7, 8 end\nend\n"
     "func go(o, p) return o.m(p.n()) end\nprint(go(A(), B()))", '{7, 8}'),
    ('겹친 for 안의 break·return',
     "func find(grid)\n    for y, row in grid do\n        for x, v in row do\n            if v == 0 then continue end\n"
     "            if v > 5 then return '{x},{y}' end\n            if v == 3 then break end\n        end\n    end\n"
     "    return 'none'\nend\nprint(find({{0, 3, 9}, {1, 2, 6}}), find({{1}}))", '2,1 none'),
    ('반복 변수를 잡는 클로저',
     "let fs = {}\nfor i = 1, 3 do fs:push(func() return i * 10 end) end\nfor v in {'a', 'b'} do fs:push(func() return v end) end\n"
     "print(fs:map(func(f) return f() end))", "{10, 20, 30, 'a', 'b'}"),
]


# ---------------------------------------------------------------- 2. 파일 머리와 호스트

SAMPLE = {'main.sf': "func f(n)\n    let t = {}\n    for i = 0, n - 1 do t:push('{i}') end\n    return t:join(',')\nend\n"
                     "print(f(3))"}


def load_error(data, vm=None):
    vm = vm or VM('.', out=io.StringIO())
    try:
        sfc.load(vm, data)
    except sfc.BytecodeError as e:
        return str(e)
    return None


def test_header(verbose):
    data = compile_bytes(SAMPLE)
    cases = []

    def patched(off, fmt, v):
        b = bytearray(data)
        struct.pack_into(fmt, b, off, v)
        return bytes(b)

    cases.append(('magic', b'XSfc' + data[4:], 'not a SofiaScript bytecode file'))
    cases.append(('short', data[:10], 'not a SofiaScript bytecode file'))
    cases.append(('format', patched(4, '<H', sfc.VERSION + 1),
                  f'bytecode format {sfc.VERSION + 1} is not supported (this VM reads format {sfc.VERSION})'))
    cases.append(('numbers', patched(6, '<B', 2), 'bytecode file uses another number format'))
    cases.append(('size', data + b'\0\0\0\0', 'bytecode file is damaged: file size is'))
    cases.append(('cut', patched(12, '<I', len(data) - 8)[:-8], 'bytecode file is damaged:'))
    host_data = compile_bytes({'main.sf': 'print(COLORS.red)'}, host=FakeHost())
    cases.append(('host', host_data, 'bytecode file was built for a different host'))
    ok = 0
    for name, d, want in cases:
        got = load_error(d)
        if got is not None and got.startswith(want):
            ok += 1
        else:
            print(f'FAIL header {name}: got {got!r}, want {want!r}')
    # the right host loads it
    vm = VM('.', out=io.StringIO())
    FakeHost().setup(vm)
    got = load_error(host_data, vm)
    if got is None:
        ok += 1
    else:
        print(f'FAIL header same host: {got}')
    print(f'파일 머리와 호스트: {ok}/{len(cases) + 1} 통과')
    return ok, len(cases) + 1


# ---------------------------------------------------------------- 3. 검증 규칙

def compiled(src):
    """Compile a one-file program and return (vm, start module) with its prototypes still editable."""
    d = tempfile.mkdtemp()
    write_files(d, {'main.sf': src})
    vm = VM(d, out=io.StringIO())
    name = 'main'
    mod = vm.compile_file(name, 'main.sf')
    if vm.errors:
        raise CompileErrors(vm.errors, vm.warnings)
    compile_module(mod)
    mod.deps = []
    shutil.rmtree(d, ignore_errors=True)
    return vm, mod


def protos(p):
    yield p
    for c in p.protos:
        yield from protos(c)


def find(mod, op, nth=0):
    k = 0
    for p in protos(mod.proto):
        for i, ins in enumerate(p.code):
            if ins[0] == op:
                if k == nth:
                    return p, i
                k += 1
    raise LookupError(op)


def find_in(mod, display, test):
    for p in protos(mod.proto):
        if p.display == display:
            for i, ins in enumerate(p.code):
                if test(ins):
                    return p, i
    raise LookupError(display)


def put(p, i, ins):
    p.code[i] = list(ins)
    p.words[i] = encode(list(ins))


def rewrite(p, code, nregs):
    """Hand-written instructions over the start of a prototype (the rest becomes JMP 0, a step to the next
    instruction; the final RETURN stays). For paths no compiled program has."""
    assert len(code) < len(p.code), (len(code), len(p.code))
    for i, ins in enumerate(code):
        put(p, i, ins)
    for i in range(len(code), len(p.code) - 1):
        put(p, i, ['JMP', 0])
    p.nregs = max(p.nregs, nregs)


def mutate_rule(name, src, edit, want):
    vm, mod = compiled(src)
    edit(mod)
    data = sfc.dump(vm, mod)
    return name, load_error(data), want


def rules():
    func_src = 'func f(x)\n    let y = x + x\n    return y\nend\nprint(f(1))'   # ADD (x + 1 is ADDK, 9.3)
    meth_src = 'class P\n    let n = 1\n    func m() return self.n end\nend\nlet o = P()\nprint(o.m())'
    call_src = 'func g() return 1, 2 end\nfunc f()\n    print(g())\nend\nf()'
    left_src = 'func g() return 1 end\nfunc f()\n    let a = g()\n    let b = 1\n    return a + b\nend\nprint(f())'
    for_src = 'func f()\n    for i = 1, 3 do print(i) end\nend\nf()'
    iter_src = 'func f()\n    for v in {1, 2} do print(v) end\nend\nf()'
    str_src = "func f(x) return '{x}!' end\nprint(f(1))"
    clo_src = 'func f()\n    let a = 1\n    let g = func() return a end\n    return g()\nend\nprint(f())'
    list_src = 'func f() return {1, 2} end\nprint(f())'

    def first(op, k=0):
        def get(mod):
            return find(mod, op, k)
        return get

    def e_reg(mod):
        p, i = find(mod, 'ADD')
        put(p, i, ['ADD', p.nregs, p.code[i][2], p.code[i][3]])

    def e_jump(mod):
        p, i = find(mod, 'FORPREP')
        put(p, i, ['FORPREP', p.code[i][1], 5000])

    def e_opcode(mod):
        p, i = find(mod, 'ADD')
        p.words[i] = 127

    def e_unset(mod):
        p, i = find(mod, 'ADD')                          # y = x + 1 reads y itself, which nothing wrote yet
        put(p, i, ['ADD', p.code[i][1], p.code[i][2], p.code[i][1]])

    def e_noself(mod):
        p, i = find(mod, 'CALLM')
        a = p.code[i][1]
        put(p, i, ['MOVE', a, a + 1])

    def e_noprep(mod):
        p, i = find(mod, 'GETMETHOD')
        a, b = p.code[i][1], p.code[i][2]
        put(p, i, ['MOVE', a, b])

    def e_open(mod):
        p, i = find_in(mod, 'f', lambda ins: ins[0] == 'CALL' and ins[2] == 0)   # print(…) taking g's results
        put(p, i, ['LOADNIL', p.code[i][1], 1])

    def e_leftover(mod):
        p, i = find_in(mod, 'f', lambda ins: ins[0] == 'CALL')   # let a = g() then let b = 1: b reads what g left
        j = next(j for j in range(i + 1, len(p.code)) if p.code[j][0] == 'LOADK')
        put(p, j, ['MOVE', p.code[j][1], p.code[i][1] + 1])

    def e_forstate(mod):
        p, i = find(mod, 'FORLOOP')
        a = p.code[i][1]
        put(p, i - 1, ['MOVE', a + 1, a + 3])            # the body's last instruction overwrites the hidden end

    def e_iterend(mod):
        p, i = find(mod, 'ITEREND')
        put(p, i, ['ITEREND', p.code[i][1] + 1])

    def e_concat(mod):
        p, i = find(mod, 'TOSTR')
        put(p, i, ['MOVE', p.code[i][1], p.code[i][2]])

    def e_upval(mod):
        p, _ = find(mod, 'GETUPVAL')
        k, n = p.upvals[0][1], p.upvals[0][2]
        p.upvals[0] = ('reg', 249, n)

    def e_skip(mod):
        p, i = find(mod, 'TEST')
        put(p, i + 1, ['LOADNIL', 0, 1])

    def e_method(mod):
        p, _ = find(mod, 'CLASS')
        c = p.classes[0]
        c.methods[0] = (c.methods[0][0], c.default_protos[0])

    def e_setlist(mod):
        p, i = find(mod, 'NEWLIST')
        put(p, i, ['NEWDICT', p.code[i][1], 0])

    def e_return(mod):
        p, _ = find(mod, 'ADD')
        p.code.pop()
        p.words.pop()
        p.lines.pop()
        p.diag.pop()

    held_src = "func f()\n    let s = 'a'\n    let g = func() s = 1 end\n    g()\n    return '{s}!'\nend\nprint(f())"
    exit_src = 'func f()\n    for i = 1, 3 do print(i) end\n    let z = 0\n    return z\nend\nprint(f())'
    chk_src = 'print(pcall(f))\nlet debug = true\nfunc f() return debug end'     # 명세 4.4: read before it runs
    main_src = "func main() print(1) end"

    def e_held(mod):
        p, i = find_in(mod, 'f', lambda ins: ins[0] == 'TOSTR')     # '{s}' after g() may have changed s
        put(p, i, ['MOVE', p.code[i][1], p.code[i][2]])

    def e_exit(mod):
        p, i = find_in(mod, 'f', lambda ins: ins[0] == 'FORLOOP')
        a = p.code[i][1]
        j = next(j for j in range(i + 1, len(p.code)) if p.code[j][0] == 'LOADK')
        put(p, j, ['MOVE', p.code[j][1], a + 3])                    # the loop variable after an empty range

    def e_nodiag(mod):
        p, i = find(mod, 'CHKINIT')
        p.diag[i] = None

    def e_root(mod):
        mod.proto.nparams = 1
        mod.proto.nregs = max(mod.proto.nregs, 1)

    def e_classup(mod):
        p, _ = find_in(mod, 'P.m', lambda ins: True)
        put(p, 0, ['SETUPVAL', 0, 0])

    def e_clash(mod):
        p, _ = find(mod, 'CLASS')
        c = p.classes[0]
        c.methods.append((c.fields[0][0], c.methods[0][1]))

    def e_mainslot(mod):
        i = mod.slot_names.index('main')
        mod.slot_names[i] = 'mian'

    reuse_src = ("func f()\n    let d1 = {a = 1}\n    let d2 = {x = 1, y = 2}\n    for k, v in d1 do\n"
                 "        for k2, v2 in d2 do\n            break\n        end\n        d2:remove('y')\n    end\n"
                 "end\nf()")

    def e_reuse(mod):
        # the inner loop on the outer loop's registers: its ITEREND would unlock d2 while the outer loop
        # still goes over d2's keys, and d2:remove('y') then leaves the outer ITERNEXT a missing key
        # (agy review: the C VM read through a null pointer, the reference stopped with a Python KeyError)
        p, i = find_in(mod, 'f', lambda ins: ins[0] == 'ITERPREP2')
        a1 = p.code[i][1]
        j = next(j for j in range(i + 1, len(p.code)) if p.code[j][0] == 'ITERPREP2')
        a2 = p.code[j][1]
        for k, ins in enumerate(p.code):
            if ins[0] in ('MOVE', 'ITERPREP2', 'ITERNEXT', 'ITEREND') and ins[1] == a2:
                put(p, k, [ins[0], a1] + list(ins[2:]))

    super_src = ('class A\n    func m() return 1 end\nend\nclass B(A)\n    func m() return super.m() + 1 end\nend\n'
                 'print(B().m())')
    kop_src = 'func f(x)\n    print(x + 1, x == 2, x < 3)\nend\nf(1)'      # ADDK, EQK, LTK (9.3)

    def e_kstr(op):
        def edit(mod):
            # a constant-operand instruction pointing at a string constant (Codex·agy, 8단계 검토)
            p, i = find(mod, op)
            p.consts.append('a')
            ins = list(p.code[i])
            ins[3] = len(p.consts) - 1
            put(p, i, ins)
        return edit

    def e_methcall(mod):
        # GETMETHOD's method called by CALL: a host method would run without its object (agy review, 8.8:
        # the C VM read C data through a null pointer, the reference stopped with a Python IndexError)
        p, i = find(mod, 'CALLM')
        put(p, i, ['CALL', p.code[i][1], 1, p.code[i][3]])

    def e_supermove(mod):
        p, i = find_in(mod, 'B.m', lambda ins: ins[0] == 'CALLM')      # GETSUPER's method copied away
        a = p.code[i][1]
        put(p, i, ['MOVE', a + 1, a])

    # Neon review 1.1 (2026-12-01): three paths both verifiers let through
    long_src = 'func f()\n' + ''.join(f'    let v{i} = {i}.5\n' for i in range(20)) + 'end\nf()'

    def numk(p):
        return next(i for i, k in enumerate(p.consts) if isinstance(k, float))

    def e_forshift(mod):
        # the FORLOOP of a third loop on registers two other loops prepared: with one kind for all three
        # hidden registers it read a counter as its step (0: a loop that never ends)
        p, _ = find_in(mod, 'f', lambda ins: True)
        k = numk(p)
        rewrite(p, [['LOADK', r, k] for r in range(3)] + [
            ['FORPREP', 0, 10],         # 3: loop 0 (R0..R2, variable R3), body 4..12, exit 14
            ['LOADK', 4, k],
            ['LOADK', 5, k],
            ['FORPREP', 3, 6],          # 6: loop 3 (R3..R5), body 7..11, exit 13
            ['JMP', 2],                 # 7: to the FORLOOP of loop 1, past its FORPREP
            ['FORPREP', 1, 2],          # 8: loop 1, body 9, exit 11 (never run)
            ['JMP', 0],                 # 9
            ['FORLOOP', 1, 2],          # 10: R1 is loop 0's limit, R2 its step, R3 loop 3's counter
            ['RETURN', 0, 1],           # 11
            ['FORLOOP', 3, 6],          # 12
            ['FORLOOP', 0, 10],         # 13
        ], 8)

    def e_lockset(mod):
        p, i = find(mod, 'LOCK')                             # const t = {1, 2}: LOCK before its SETLIST
        j = max(k for k in range(i) if p.code[k][0] == 'SETLIST')
        for arr in (p.code, p.words, p.lines, p.diag):
            arr[i], arr[j] = arr[j], arr[i]

    def e_iterset(mod):
        p, _ = find_in(mod, 'f', lambda ins: True)
        k = numk(p)
        rewrite(p, [
            ['NEWLIST', 5, 0],
            ['MOVE', 0, 5],             # the same list in R0
            ['ITERPREP1', 0, 3],        # 2: a loop over it (body 3..5, exit 6)
            ['LOADK', 6, k],
            ['SETLIST', 5, 1],          # … which grows while the loop runs
            ['ITERNEXT', 0, 3],         # 5
            ['ITEREND', 0],             # 6
        ], 7)

    def e_callm1(mod):
        p, i = find(mod, 'CALLM')
        put(p, i, ['CALLM', p.code[i][1], 1, p.code[i][3]])

    return [
        ('FORLOOP on the registers of two other loops', long_src, e_forshift,
         'must hold the counter of a numeric for here, but may hold the limit of a numeric for'),
        ('SETLIST after LOCK', 'const t = {1, 2}\nprint(t)', e_lockset, 'must hold a list literal here, but may hold any value'),
        ('SETLIST into the list a loop goes over', long_src, e_iterset,
         'must hold a list literal here, but may hold any value'),
        ('CALLM with B = 1', meth_src, e_callm1, 'B is 1'),
        ("GETMETHOD's method called by CALL", meth_src, e_methcall, 'the method GETMETHOD or GETSUPER found'),
        ("GETSUPER's method copied", super_src, e_supermove, 'the method GETMETHOD or GETSUPER found'),
        ('closure changed a held register', held_src, e_held, 'must hold a string'),
        ('loop variable after an empty range', exit_src, e_exit, 'which may be unset'),
        ('CHKINIT without its record', chk_src, e_nodiag, 'needs a diagnostic record'),
        ('module body with a parameter', func_src, e_root, 'a module body takes no parameters'),
        ('writing the defined-class upvalue', meth_src, e_classup, 'read-only'),
        ('field and method with one name', meth_src, e_clash, 'repeats a member'),
        ("'main' slot under another name", main_src, e_mainslot, 'main slot'),
        ('register outside the window', func_src, e_reg, 'outside the window'),
        ('jump outside the code', for_src, e_jump, 'outside the code'),
        ('unknown instruction number', func_src, e_opcode, 'unknown instruction number 127'),
        ('reads an unset register', func_src, e_unset, 'which may be unset'),
        ("the 'no self' marker leaks", meth_src, e_noself, "the 'no self' marker"),
        ('CALLM without preparation', meth_src, e_noprep, 'no GETMETHOD, GETCOLON or GETSUPER'),
        ('open results not used', call_src, e_open, 'the open results of the call before are not used'),
        ('a call’s leftovers read', left_src, e_leftover, 'left over from a call'),
        ('numeric for state overwritten', for_src, e_forstate, 'the limit of a numeric for'),
        ('ITEREND of another loop', iter_src, e_iterend, 'exit is not ITEREND of the same A'),
        ('CONCAT of a non-string', str_src, e_concat, 'must hold a string'),
        ('upvalue outside the parent', clo_src, e_upval, 'outside the parent'),
        ('TEST does not skip a JMP', 'func f(x)\n    if x then print(1) end\nend\nf(1)', e_skip, 'is not a JMP'),
        ('class method is not a method', meth_src, e_method, 'is not a method prototype'),
        ('SETLIST into a dict', list_src, e_setlist, 'must hold a list literal'),
        ('no final RETURN', func_src, e_return, 'does not end with RETURN'),
        ("an inner loop on a live loop's registers", reuse_src, e_reuse,
         'which holds the state of a live for … in loop'),
        ('ADDK with a string constant', kop_src, e_kstr('ADDK'), 'constant operand is not a number'),
        ('EQK with a string constant', kop_src, e_kstr('EQK'), 'constant operand is not a number'),
        ('LTK with a string constant', kop_src, e_kstr('LTK'), 'constant operand is not a number'),
    ]


def test_rules(verbose):
    ok = n = 0
    for name, src, edit, want in rules():
        n += 1
        try:
            _, got, _ = mutate_rule(name, src, edit, want)
        except Exception as e:      # noqa: BLE001
            print(f'FAIL rule {name}: {e!r}')
            continue
        if got is not None and want in got:
            ok += 1
            if verbose:
                print(f'ok   rule {name}: {got}')
        else:
            print(f'FAIL rule {name}: got {got!r}, want ...{want}...')
    print(f'검증 규칙: {ok}/{n} 통과')
    return ok, n


def test_misc(verbose):
    from pathlib import Path
    import contextlib
    results = []

    def check(name, good, detail=''):
        results.append(good)
        if not good:
            print(f'FAIL {name}: {detail}')

    # module cycle (1.8)
    vm, start = compiled_program({'main.sf': 'import helper\nprint(helper.x)', 'helper.sf': 'const x = 3'})
    helper = [m for m in sfc.program_modules(start) if m.name == 'helper'][0]
    helper.deps = [start]
    got = load_error(sfc.dump(vm, start))
    check('module cycle', got is not None and 'cycle' in got, got)
    # GETSUPER on a value that is not an object of the class: the run-time check (6.3)
    vm, mod = compiled('class A\n    func m() return 1 end\nend\nclass B(A)\n    func m() return super.m() + 1 end\nend\nprint(B().m())')
    p, i = find_in(mod, 'B.m', lambda ins: ins[0] == 'GETSUPER')
    put(p, i - 1, ['LOADBOOL', p.code[i][1] + 1, 1])
    vm2 = VM('.', out=io.StringIO())
    try:
        vm2.run_sfc(sfc.dump(vm, mod))
        got = None
    except sfc.BytecodeError as e:
        got = str(e)
    check('GETSUPER without an object', got is not None and 'GETSUPER without an object' in got, got)
    # the same VM runs a program twice (compile-time modules apart from loaded ones)
    with tempfile.TemporaryDirectory() as d:
        write_files(d, {'main.sf': 'import helper\nprint(helper.x)', 'helper.sf': 'const x = 3'})
        buf = io.StringIO()
        vm = VM(d, out=buf)
        vm.run_main('main.sf')
        vm.run_main('main.sf')
        check('same VM twice', buf.getvalue() == '3\n3\n', repr(buf.getvalue()))
        # a pathlib path
        res = sofiavm.run_file(Path(d) / 'main.sf', out=io.StringIO())
        check('pathlib path', res.stage == 'ok', res.errors)
        # --list knows the console host's input
        write_files(d, {'in.sf': 'print(input())'})
        import importlib.util                         # 1-bytecode/run.py (not the reference interpreter's)
        spec = importlib.util.spec_from_file_location('bytecode_run', os.path.join(HERE, 'run.py'))
        run_cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(run_cli)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
            rc = run_cli.listing(os.path.join(d, 'in.sf'))
        check('--list with input', rc == 0, err.getvalue())
    # host API: a member's signature is part of it; a table name cannot be registered twice
    from sofia.native import native

    def api(sig):
        v = VM('.', out=io.StringIO())
        v.register_module('phys', {'fall': native('fall', lambda x: x, sig)})
        return sfc.host_api_hash(v)
    check('host API covers signatures', api('n') != api('s'))
    v = VM('.', out=io.StringIO())
    v.register_table('T', {'one': 1.0})
    try:
        v.register_table('T', {'two': 2.0})
        check('table registered twice', False, 'no error')
    except ValueError:
        check('table registered twice', True)
    # names the host list file and the hash could not carry, and a parent's field again (8.8; C: SF_EBAD)
    refused = []
    for bad in ('', '1a', 'a b', 'a,b', 'a:b', 'end', 'self', 'naïve'):
        for how in (lambda v: v.register_func(bad, lambda: None, ''),
                    lambda v: v.register_table('T', {bad: 1.0}),
                    lambda v: v.register_module('M', {bad: 1.0}),
                    lambda v: v.register_class('C', {}, fields=(bad,)),
                    lambda v: v.register_class(bad, {})):
            try:
                how(VM('.', out=io.StringIO()))
                refused.append(False)
            except ValueError:
                refused.append(True)
    v = VM('.', out=io.StringIO())
    p = v.register_class('P', {'m': (lambda me: None, '')}, fields=('x',))
    for kw in ({'fields': ('x',)}, {'fields': ('m',)}, {'fields': ('y', 'y')}):
        try:
            v.register_class('Q', {}, parent=p, **kw)
            refused.append(False)
        except ValueError:
            refused.append(True)
    v.register_class('R', {'m': (lambda me: None, 'n')}, parent=p)       # a parent's method replaced: fine
    for name in ('os', 'json', 'math', 'print'):    # the standard modules (imported or not) and built-ins (명세 7.3)
        for how in (lambda v: v.register_module(name, {'f': 1.0}), lambda v: v.register_table(name, {'f': 1.0}),
                    lambda v: v.register_class(name, {})):
            try:
                how(VM('.', out=io.StringIO()))
                refused.append(False)
            except ValueError:
                refused.append(True)
    check('host names and members refused', all(refused), refused)
    # Neon review 1.7: a long chain of imports runs without Python recursion, each module after its imports
    import types
    v = VM('.', out=io.StringIO())
    order = []
    v.run = lambda cl, args, *a, **kw: order.append(cl.proto.k)
    chain = [types.SimpleNamespace(executed=False, is_builtin=False, deps=[],
                                   proto=types.SimpleNamespace(name='', module=None, k=k)) for k in range(5000)]
    for a, b in zip(chain, chain[1:]):
        a.deps.append(b)
    chain[-1].deps.append(chain[0])                 # back to the first: already under way, skipped
    v.execute_module(chain[0])
    check('5,000 modules in a chain', order == list(range(4999, -1, -1)), order[:5])
    # … and an error nobody caught leaves the VM as it was: no frames of that run, no list left "being
    # looped over"
    with tempfile.TemporaryDirectory() as d:
        write_files(d, {'main.sf': "let l = {1, 2}\nkeep(l)\nfunc f()\n    for v in l do\n        error('stop')\n"
                                   "    end\nend\nf()"})
        v = VM(d, out=io.StringIO())
        kept = []
        v.register_func('keep', lambda x: kept.append(x), 'a')
        try:
            v.run_main('main.sf')
            got = 'no error'
        except SofiaError as e:
            got = e.msg
        state = (got, len(v.frames), v.depth, len(v.records), kept[0].iterating if kept else None)
        check('clean after an uncaught error', state == ('main.sf:5: stop', 0, 0, 0, 0), state)
    print(f'그 밖의 확인 (모듈 순환, GETSUPER, 같은 VM 두 번, 경로, --list, 호스트 API, 긴 사슬, 오류 뒤 정리): '
          f'{sum(results)}/{len(results)} 통과')
    return sum(results), len(results)


# ---------------------------------------------------------------- 4. 깨뜨린 파일

class Budget(Exception):
    pass


class BudgetVM(VM):
    """The VM with a step budget: a damaged file may loop forever, which is not a crash."""
    LIMIT = 20000

    steps = 0

    def loop(self, f):
        """Every instruction counts, those of loops run inside this one (pcall, map, toStr) too."""
        H = self.H
        while True:
            self.steps += 1
            if self.steps > self.LIMIT:
                raise Budget()
            ins = f.proto.code[f.pc]
            f.pc += 1
            r = H[ins[0]](f, ins)
            if r is not None:
                if r.__class__ is list:
                    return r
                f = r


def fuzz_programs():
    progs = []
    for fid, fname in run_examples.FILES:
        for ex in run_examples.parse_examples(os.path.join(run_examples.EXAMPLE_DIR, fname)):
            if ex['output'] is not None and ex['code']:
                progs.append((f'{fid}-{ex["num"]}', run_examples.split_files(ex['code'])))
    return progs


def mutate(rng, data):
    b = bytearray(data)
    kind = rng.randrange(6)
    if kind == 0:                                   # one byte
        i = rng.randrange(20, len(b))
        b[i] = rng.randrange(256)
    elif kind == 1:                                 # a few bytes
        for _ in range(rng.randint(2, 6)):
            i = rng.randrange(20, len(b))
            b[i] = rng.randrange(256)
    elif kind == 2:                                 # one aligned word: an instruction, count or index
        i = rng.randrange(20 // 4, len(b) // 4) * 4
        struct.pack_into('<I', b, i, rng.getrandbits(32) if rng.random() < .5 else rng.randrange(300))
    elif kind == 3:                                 # one bit
        i = rng.randrange(20, len(b))
        b[i] ^= 1 << rng.randrange(8)
    elif kind == 4:                                 # cut short (size fixed below, so the reader sees it)
        b = b[:rng.randrange(20, len(b))]
    else:                                           # bytes inserted
        i = rng.randrange(20, len(b))
        b[i:i] = bytes(rng.randrange(256) for _ in range(rng.choice((1, 4, 8))))
    if rng.random() < .9:                           # mostly keep the header size right: test what is past it
        struct.pack_into('<I', b, 12, len(b))
    return bytes(b)


def run_damaged(data):
    out = {}

    def body():
        vm = BudgetVM('.', out=io.StringIO())
        try:
            mods = sfc.load(vm, data)
        except sfc.BytecodeError as e:
            msg = str(e)
            out['r'] = 'refused (header)' if 'damaged' not in msg else \
                'refused by the reader' if msg.count(':') <= 1 or 'unknown instruction' in msg else 'refused by the verifier'
            return
        except Exception as e:      # noqa: BLE001
            out['r'] = 'CRASH'
            out['e'] = e
            return
        try:
            for m in mods:
                vm.modules[m.name] = m
            vm.run_loaded(mods[0])                  # (with run_sfc's check of the 'main' slot, 6.3)
            out['r'] = 'ran'
        except sfc.BytecodeError:
            out['r'] = 'stopped by a run-time check'
        except SofiaError:
            out['r'] = 'ran (Sofia error)'
        except Budget:
            out['r'] = 'ran (step budget)'
        except RecursionError:
            out['r'] = 'ran (recursion)'
        except Exception as e:      # noqa: BLE001
            out['r'] = 'CRASH'
            out['e'] = e
    run_big_stack(body)
    return out


def compiled_program(files):
    """(vm, start module) after compile_program: the prototypes can still be edited and dumped again."""
    d = tempfile.mkdtemp()
    write_files(d, files)
    vm = VM(d, out=io.StringIO())
    vm.compile_program('main.sf')
    shutil.rmtree(d, ignore_errors=True)
    return vm, vm.modules['main.sf']


def word_damage(rng, vm, start):
    """One instruction of a real program replaced by a random word with a valid instruction number: the file
    reads fine, so only the verifier (and the run-time checks) stand between it and the VM."""
    from sofiavm.encode import decode, OPCODES
    mods = sfc.program_modules(start)
    m = rng.choice(mods)
    ps = list(protos(m.proto))
    p = rng.choice(ps)
    i = rng.randrange(len(p.words))
    old = p.words[i], p.code[i]
    w = rng.randrange(len(OPCODES)) | rng.getrandbits(25) << 7
    if rng.random() < .5:                         # keep the instruction, change one operand field
        w = (old[0] & ~(0xFF << 7)) | rng.randrange(256) << 7 if rng.random() < .5 else \
            (old[0] & ~(0xFF << 16)) | rng.randrange(256) << 16
    p.words[i], p.code[i] = w, decode(w)
    try:
        return sfc.dump(vm, start)
    finally:
        p.words[i], p.code[i] = old


def test_fuzz(verbose, n):
    rng = random.Random(20261128)
    progs = fuzz_programs()
    datas, comps = [], []
    for key, files in progs:
        try:
            datas.append((key, compile_bytes(files)))
            comps.append((key, compiled_program(files)))
        except CompileErrors:
            pass
    ok_all = total_all = 0
    saved = dict(OP_COUNTS)
    for label, make in (('바이트를 바꾼 파일', lambda k: (datas[k % len(datas)][0], mutate(rng, datas[k % len(datas)][1]))),
                        ('명령 낱말을 바꾼 파일', lambda k: (comps[k % len(comps)][0], word_damage(rng, *comps[k % len(comps)][1])))):
        counts = {}
        crashes = []
        for k in range(n):
            key, bad = make(k)
            r = run_damaged(bad)
            counts[r['r']] = counts.get(r['r'], 0) + 1
            if r['r'] == 'CRASH':
                crashes.append((key, k, r['e']))
        for key, k, e in crashes[:10]:
            print(f'CRASH {label} {key} #{k}: {e!r}')
        summary = ', '.join(f'{name} {c}' for name, c in sorted(counts.items(), key=lambda x: -x[1]))
        print(f'{label} {n}개 (예제 {len(datas)}개에서): {summary}')
        print(f'{label}: 멈춤 없이 처리 {n - len(crashes)}/{n}')
        ok_all += n - len(crashes)
        total_all += n
    OP_COUNTS.clear()
    OP_COUNTS.update(saved)
    return ok_all, total_all


def main(argv):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    v = '-v' in argv
    n = 3000
    if '--fuzz' in argv:
        n = int(argv[argv.index('--fuzz') + 1])
    rc = 0
    for test in (test_no_source, test_header, test_rules, test_misc):
        ok, total = test(v)
        rc |= int(ok != total)
    ok, total = test_fuzz(v, n)
    rc |= int(ok != total)
    return rc


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
