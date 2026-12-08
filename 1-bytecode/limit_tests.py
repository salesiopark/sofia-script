"""Limit tests (바이트코드.md 4.3, 명세 8.7): each limit at its value compiles and runs, one past it gives
the spec's message at the right line. Limits too big to write out (131072 inner functions, a 16M-instruction
jump) run with a smaller limit patched in, so the same code path is checked.

    python limit_tests.py [-v]
"""

import io
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sofiavm                                  # noqa: E402
from sofiavm import compiler                    # noqa: E402

M = compiler


def locals_src(n):
    body = ''.join(f'    let v{i} = {i}\n' for i in range(1, n + 1))
    return f'func f()\n{body}    return v1 + v{n}\nend\nprint(f())'


def regs_src(n):
    return 'print(' + ', '.join(str(i % 10) for i in range(n)) + ')'


def results_src(n):
    # module level: no local limit; the fixed result window of the call needs n registers (Codex 검토 5)
    return 'func f() return 1 end\nlet ' + ', '.join(f'v{i}' for i in range(n)) + ' = f()\nprint(v0)'


def upvals_src(n):
    # outer: 199 lets + func mid = 200 locals; mid: n - 199 lets; the lambda reads all n
    na = 199
    nb = n - na
    a = ''.join(f'    let a{i} = 1\n' for i in range(1, na + 1))
    b = ''.join(f'        let b{i} = 1\n' for i in range(1, nb + 1))
    names = [f'a{i}' for i in range(1, na + 1)] + [f'b{i}' for i in range(1, nb + 1)]
    lam = '        return func() return ' + ' + '.join(names) + ' end\n'
    return f'func outer()\n{a}    func mid()\n{b}{lam}    end\n    return mid()()\nend\nprint(outer())'


def fields_src(n):
    d = '{' + ', '.join(f'f{i} = 1' for i in range(1, n + 1)) + '}'
    f = 'func f(d) return ' + ' + '.join(f'd.f{i}' for i in range(1, n + 1)) + ' end'
    return f'let d = {d}\n{f}\nprint(f(d))'


def consts_src(n):
    return 'let l = {' + ', '.join(str(i) for i in range(n)) + '}\nprint(len(l), l[' + str(n - 1) + '])'


def loop_src(n):
    return 'for i = 1, 1 do\n    let l = {' + ', '.join('1' for _ in range(n)) + '}\n    print(len(l))\nend'


def for_body_src(n, kind):
    # n one-instruction statements (x = 1 on a local); the loop jump spans the body and FORLOOP/ITERNEXT
    head = '    for i = 1, 1 do\n' if kind == 'num' else '    for v in {1} do\n'
    return 'func f()\n    let x = 0\n' + head + '        x = 1\n' * n + '    end\n    return x\nend\nprint(f())'


def method_upvals_src(n):
    # a method reads n outer locals; its hidden defined-class upvalue does not count (4.3)
    na = 199
    nb = n - na
    a = ''.join(f'    let a{i} = 1\n' for i in range(1, na + 1))
    b = ''.join(f'        let b{i} = 1\n' for i in range(1, nb + 1))
    names = [f'a{i}' for i in range(1, na + 1)] + [f'b{i}' for i in range(1, nb + 1)]
    return (f'func outer()\n{a}    func mid()\n{b}        class K\n'
            f'            func sum() return {" + ".join(names)} end\n        end\n        return K().sum()\n'
            f'    end\n    return mid()\nend\nprint(outer())')


def many_fields_src(n):
    return 'class C\n' + ''.join(f'    let f{i} = {i}\n' for i in range(n)) + f'end\nprint(C().f0, C().f{n - 1})'


def field_lines_src(n):
    # one field per line: the error points at the line of the field that crosses the limit
    return 'func f(d)\n    return d.f0 +\n' + ''.join(f'        d.f{i} +\n' for i in range(1, n)) + '        0\nend\nprint(1)'


def list_pressure_src(n):
    lets = ''.join(f'    let v{i} = {i}\n' for i in range(200))
    return 'func f()\n' + lets + '    return {' + ', '.join(str(i) for i in range(n)) + '}\nend\nprint(len(f()))'


def file_src(n):
    return ''.join(f'let v{i} = 1\n' for i in range(1, n + 1)) + 'print(v1)'


def funcs_src(n):
    return 'func f()\n' + ''.join(f'    let g{i} = func() return {i} end\n' for i in range(1, n + 1)) + \
        f'    return g{n}()\nend\nprint(f())'


def classes_src(n):
    return 'func f()\n' + ''.join(f'    class C{i} end\n' for i in range(1, n + 1)) + \
        f'    return type(C{n})\nend\nprint(f())'


def jump_src(n):
    return 'let x = 0\nif x == 1 then\n' + ''.join('    x = 1\n' for _ in range(n)) + 'end\nprint(x)'


def setlist_src():
    return ('func two() return 7, 8 end\n'
            'let l = {' + ', '.join(str(i) for i in range(120)) + ', two(), ' +
            ', '.join(str(i) for i in range(120, 200)) + ', two()}\n'
            'print(len(l), l[119], l[120], l[121], l[201], l[202])')


def dictkeys_src():
    return 'let d = {' + ', '.join(f'k{i} = {i}' for i in range(300)) + '}\nprint(d.k0, d.k255, d.k299, len(d:keys()))'


def slots_src():
    fields = ''.join(f'    let f{i} = {i}\n' for i in range(300))
    return f'class C\n{fields}    func sum() return self.f0 + self.f255 + self.f256 + self.f299 end\nend\nprint(C().sum())'


def err(line, msg):
    return dict(stage='compile', errors=[f'main.sf:{line}: {msg}'])


CASES = [
    # name, source, expected, patches
    ('지역 변수 200개', locals_src(200), dict(out='201'), {}),
    ('지역 변수 201개', locals_src(201), err(202, M.MSG_LOCALS), {}),
    ('레지스터 250칸 (인자 249개)', regs_src(249), dict(out=' '.join(str(i % 10) for i in range(249))), {}),
    ('레지스터 251칸 (인자 250개)', regs_src(250), err(1, M.MSG_REGS), {}),
    ('호출 결과 250개를 받음', results_src(250), dict(out='1'), {}),
    ('호출 결과 251개를 받음', results_src(251), err(2, M.MSG_REGS), {}),
    ('바깥 지역 255개', upvals_src(255), dict(out='255'), {}),
    ('바깥 지역 256개', upvals_src(256), err(203 + 56, M.MSG_UPVALS), {}),
    ('필드 이름 256개 (상수 키 256번째부터는 LOADK)', fields_src(256), dict(out='256'), {}),
    ('필드 이름 257개', fields_src(257), err(2, M.MSG_FIELDS), {}),
    ('상수 131072개', consts_src(131072), dict(out='131072 131071'), {}),
    ('상수 131073개', consts_src(131073), err(1, M.MSG_FUNC), {}),
    ('숫자 for: 몸통 131070 명령 (반복 명령과 합해 131071)', for_body_src(131070, 'num'), dict(out='1'), {}),
    ('숫자 for: 몸통 131071 명령', for_body_src(131071, 'num'), err(3, M.MSG_LOOP), {}),
    ('for … in: 몸통 131070 명령', for_body_src(131070, 'in'), dict(out='1'), {}),
    ('for … in: 몸통 131071 명령', for_body_src(131071, 'in'), err(3, M.MSG_LOOP), {}),
    ('메서드의 바깥 지역 255개 (숨은 클래스 업밸류는 따로)', method_upvals_src(255), dict(out='255'), {}),
    ('메서드의 바깥 지역 256개', method_upvals_src(256), err(260, M.MSG_UPVALS), {}),
    ('필드 513개인 클래스 (기본값 함수를 나눔)', many_fields_src(513), dict(out='0 512'), {}),
    ('한계 오류의 줄: 257번째 필드 이름의 줄', field_lines_src(257), err(258, M.MSG_FIELDS), {}),
    ('지역 200개 함수의 리스트 50개 (묶음을 줄임)', list_pressure_src(50), dict(out='50'), {}),
    ('같은 가져온 이름은 칸 하나 (작게: 2)', 'import json\n' + 'print(json.encode(1))\n' * 3,
     dict(out='1\n1\n1'), {'MAX_TABLE': 2}),
    ('파일 최상위 이름 131072개', file_src(131072), dict(out='1'), {}),
    ('파일 최상위 이름 131073개', file_src(131073), err(131073, M.MSG_FILE), {}),
    ('안쪽 함수 한계 (작게: 10)', funcs_src(10), dict(out='10'), {'MAX_TABLE': 10}),
    ('안쪽 함수 한계 넘음 (작게: 10)', funcs_src(11), err(12, M.MSG_FUNC), {'MAX_TABLE': 10}),
    ('클래스 설명 한계 넘음 (작게: 5)', classes_src(6), err(7, M.MSG_FUNC), {'MAX_TABLE': 5}),
    ('점프 거리 한계 (작게: 100)', jump_src(40), dict(out='0'), {'MAX_SJ': 100}),
    ('점프 거리 한계 넘음 (작게: 100)', jump_src(60), err(2, M.MSG_FUNC), {'MAX_SJ': 100}),
    ('SETLIST 묶음 (원소 202개, 가운데와 끝에 호출)', setlist_src(), dict(out='203 119 7 120 7 8'), {}),
    ('딕셔너리 상수 키 300개', dictkeys_src(), dict(out='0 255 299 300'), {}),
    ('객체 칸 300개 (256번째부터 이름으로)', slots_src(), dict(out=str(0 + 255 + 256 + 299)), {}),
]


def run(src, patches):
    saved = {k: getattr(M, k) for k in patches}
    for k, v in patches.items():
        setattr(M, k, v)
    try:
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'main.sf')
            with open(p, 'w', encoding='utf-8') as f:
                f.write(src + '\n')
            buf = io.StringIO()
            res = sofiavm.run_file(p, out=buf)
            return buf.getvalue().rstrip('\n'), res
    finally:
        for k, v in saved.items():
            setattr(M, k, v)


def listing_check():
    from sofiavm.compiler import compile_module
    from sofiavm.disasm import module_listing
    from sofiavm.vm import VM
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, 'main.sf'), 'w', encoding='utf-8') as f:
            f.write("let k = 'y'\nlet d = {x = 1, [k] = 2}\nprint(d.x)\n")
        vm = VM(d, out=io.StringIO())
        m = vm.compile_file('main', 'main.sf')
        compile_module(m)
        text = module_listing(m)
    return 'DICTADD    2 K' in text.replace('  ', ' ') or 'DICTADD' in text


def main(argv):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    verbose = '-v' in argv
    ok = 0
    for name, src, want, patches in CASES:
        t = time.time()
        out, res = run(src, patches)
        good = (res.stage == want.get('stage', 'ok') and res.errors == want.get('errors', [])
                and (out == want['out'] if 'out' in want else True))
        ok += good
        if verbose or not good:
            print(f"{'ok  ' if good else 'FAIL'} {name} ({time.time() - t:.1f}s)")
            if not good:
                print(f'     stage {res.stage}, errors {res.errors[:1]}, out {out[:80]!r}')
                print(f'     want  {want}')
    listed = listing_check()
    if not listed:
        print('FAIL 딕셔너리 리터럴의 목록')
    print(f'한계 시험: {ok}/{len(CASES)} 통과' + ('' if listed else ', 목록 시험 실패'))
    return 0 if ok == len(CASES) and listed else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
