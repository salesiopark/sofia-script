"""Tests taken from 언어명세.md itself.

    python spec_tests.py          # 부록 A 조각 + 8장 오류 표 대조
    python spec_tests.py -v       # 틀린 것의 자세한 내용

1. 부록 A "받아들여야 하는 것": 조각마다 컴파일 오류가 없어야 한다(전제한 이름의 undeclared는 뺀다).
2. 부록 A "거부해야 하는 것": 조각마다 컴파일 오류, `(실행 오류)`라고 적힌 조각은 실행 오류.
3. 8장 표(8.2, 8.4, 8.5): '상황' 칸의 코드를 돌려 '메시지' 칸의 문구가 나오는지 대조한다.
   코드가 없는 줄, 코드가 조각이라 혼자 돌 수 없는 줄은 "대조 못 함"으로 따로 센다.
"""

import io
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from sofia import run_file  # noqa: E402

SPEC = os.path.join(HERE, '..', '언어명세.md')
SPAN = re.compile(r'``\s?(.+?)\s?``|`([^`]*)`')

PRELUDE = {
    'MAX': 'const MAX = 10', 'nums': 'let nums = {1, 2, 3}', 'a': 'let a = 1', 'b': 'let b = 2',
    'd': 'let d = {x = 1}', 'x': 'let x = 1', 'hp': 'let hp = 3', 'hit': 'let hit = true',
    'l': 'let l = {1, 2}', 's': "let s = 'abc'", 'ok': 'let ok = true', 'name': "let name = 'n'",
    'e': 'class E0\n    let tag\nend\nlet e = E0()', 'enemy': 'class Enemy\n    func hit() end\n    func remove() end\nend\nlet enemy = Enemy()',
    'getEnemies': 'func getEnemies() return {} end', 'p': 'let p = nil', 'f': 'func f() end',
    'W': 'const W = 4', 'i': 'let i = 5', 'score': 'let score = 0', 'r': 'let r = 1',
    'Enemy': 'class Enemy\n    let hp = 1\n    func hit() end\nend', 'A': 'class A end',
    'Player': 'class Player\n    let health = 1\nend', 'c': 'let c = 3', 'n': 'let n = 5', 'v': 'let v = 1',
    'Rect': 'class Rect\n    func setXY(x, y) return self end\n    func setRot(r) return self end\n    func getX() return 0 end\nend',
    'Group': 'class Group\n    func init() end\nend', 'star': 'let star = {waveScale = func(o) end}',
    'scores': 'let scores = {1}', 'double': 'func double(v) return v * 2 end', 'g': 'func g() end',
    'names': "let names = {'a'}",
}
MODULES = {
    'geom.sf': 'let count = 0\nconst PI2 = 6.28\nfunc area(r) return r * r end\n'
               'func dist(x1, y1, x2, y2) return 0 end\nclass Vec end\nclass Vec3 end\n',
    'util.sf': 'func helper() return 1 end\n',
}


class ModuleHost:
    """Registers a host module `physics` (언어명세 7.3, 10장)."""

    def setup(self, interp):
        from sofia.values import Builtin
        interp.register_module('physics', {'gravity': 9.8,
                                           'step': Builtin('step', lambda i, a, c: [], 'physics.step')})

    def run(self, interp):
        pass


class NativeHost:
    """Native functions with signatures (언어명세 10.1, VM개발방향 3.1)."""

    def setup(self, interp):
        from sofia.native import native, HostArgError, HostError

        def greet(name, times):
            return ' '.join([f'Hello, {name}!'] * (times or 1))

        def clamp_to(x, lo, hi):
            if lo > hi:
                raise HostArgError(2, f'must be {lo:g} or more')
            return min(max(x, lo), hi)

        def load(path):
            raise HostError(f"cannot open '{path}'")

        interp.register_func('add', lambda a, b: a + b, 'nn')
        interp.register_func('greet', greet, 's|i')
        interp.register_func('clampTo', clamp_to, 'nnn')
        interp.register_func('load', load, 's')
        interp.register_module('physics', {
            'gravity': 9.8,
            'fall': native('fall', lambda t: 0.5 * 9.8 * t * t, 'n', 'physics.fall'),
        })

    def run(self, interp):
        pass


def native_example():
    """언어명세 10.1의 예: 코드와, print 줄마다 ` -- ` 뒤에 적은 기대 출력."""
    text = open(SPEC, encoding='utf-8').read().replace('\r\n', '\n')
    sec = text[text.index('### 10.1 호스트 함수'):text.index('## 부록 A')]
    code = sec[sec.index('```lua') + 6:]
    code = code[:code.index('```')].strip('\n')
    expected = [ln.split(' -- ', 1)[1].strip() for ln in code.split('\n')
                if ln.startswith('print(') and ' -- ' in ln]
    return code, '\n'.join(expected)


def run_src(src, host=None):
    if isinstance(src, dict):
        host = host or (ModuleHost() if src.get('<host>') == 'physics' else None)
        with tempfile.TemporaryDirectory() as dirn:
            for name, msrc in src.items():
                if name.startswith('<'):
                    continue
                full = os.path.join(dirn, *name.split('/'))
                os.makedirs(os.path.dirname(full), exist_ok=True)
                with open(full, 'w', encoding='utf-8') as fh:
                    fh.write(msrc + '\n')
            return run_file(os.path.join(dirn, 'main.sf'), out=io.StringIO(), host=host)
    lines = src.split('\n')
    imports = [l for l in lines if l.startswith('import ')]
    body = [l for l in lines if not l.startswith('import ')]
    # imports first only when the snippet itself has them at the top
    if lines and not lines[0].startswith('import '):
        imports, body = [], lines
    with tempfile.TemporaryDirectory() as dirn:
        for name, msrc in MODULES.items():
            with open(os.path.join(dirn, name), 'w', encoding='utf-8') as fh:
                fh.write(msrc)
        with open(os.path.join(dirn, 'main.sf'), 'w', encoding='utf-8') as fh:
            fh.write('\n'.join(imports + body) + '\n')
        buf = io.StringIO()
        return run_file(os.path.join(dirn, 'main.sf'), out=buf)


def undeclared(msg):
    m = re.search(r"undeclared variable '(\w+)'$", msg)
    return m.group(1) if m else None


def strip_pos(msg):
    return re.sub(r'^[\w/.]+\.sf:\d+: ', '', msg)


def run_with_prelude(code, allow=True, keep=()):
    """Run; when names are undeclared, declare them with PRELUDE and retry."""
    if isinstance(code, dict):
        return run_src(code)
    added = []
    res = None
    for _ in range(8):
        pre = [PRELUDE[n] for n in added]
        lines = code.split('\n')
        if lines[0].startswith('import '):
            k = 0
            while k < len(lines) and lines[k].startswith('import '):
                k += 1
            src = '\n'.join(lines[:k] + pre + lines[k:])
        else:
            src = '\n'.join(pre + lines)
        res = run_src(src)
        if not allow:
            return res
        nxt = None
        for e in res.errors:
            n = undeclared(e)
            if n in ('geom', 'area', 'count') and n not in keep and not code.startswith('import'):
                code = ('import geom' if n == 'geom' else f'import geom ({n})') + '\n' + code
                nxt = n
                break
            if n and n in PRELUDE and n not in added and n not in keep:
                nxt = n
                added.append(n)
                break
        if nxt is None:
            return res
    return res


# ---------------------------------------------------------------- 부록 A

def code_part(line):
    """Line without comment and string contents (for block counting)."""
    out = []
    i = 0
    q = None
    while i < len(line):
        c = line[i]
        if q:
            if c == '\\':
                i += 2
                continue
            if c == q:
                q = None
            i += 1
            continue
        if c in '\'"`':
            q = c
            out.append(' ')
            i += 1
            continue
        if line.startswith('--', i):
            break
        out.append(c)
        i += 1
    return ''.join(out)


def balance(line):
    toks = re.findall(r'[A-Za-z_]\w*|\S', code_part(line))
    b = 0
    prev = None
    for t in toks:
        if t in ('func', 'do', 'class'):
            b += 1
        elif t == 'if' and (prev is None or prev in ('then', 'do', 'else', ')', 'end')):
            b += 1
        elif t == 'end':
            b -= 1
        prev = t
    return b


def has_comment(line):
    return code_part(line) != line.rstrip() and '--' in line


def split_snippets(block, rejected):
    snippets = []
    cur = []
    bal = 0
    commented = False
    for line in block.split('\n'):
        if not line.strip():
            continue
        starts_new = not line[0].isspace() and bal == 0 and cur
        if starts_new and not rejected:
            snippets.append(cur)
            cur, commented = [], False
        elif starts_new and rejected and commented:
            snippets.append(cur)
            cur, commented = [], False
        cur.append(line)
        bal += balance(line)
        if has_comment(line):
            commented = True
    if cur:
        snippets.append(cur)
    return ['\n'.join(s) for s in snippets]


def appendix_blocks():
    text = open(SPEC, encoding='utf-8').read().replace('\r\n', '\n')
    a = text.index('## 부록 A')
    sec = text[a:text.index('## 부록 B')]
    acc = sec[sec.index('\n받아들여야 하는 것:'):]
    acc = acc[acc.index('```lua') + 6:]
    acc = acc[:acc.index('```')]
    rej = sec[sec.index('\n거부해야 하는 것:'):]
    rej = rej[rej.index('```lua') + 6:]
    rej = rej[:rej.index('```')]
    return acc.strip('\n'), rej.strip('\n')


def test_appendix(verbose):
    acc, rej = appendix_blocks()
    fails = []
    n = ok = 0
    for snip in split_snippets(acc, False):
        n += 1
        res = run_with_prelude(snip, allow=False)
        errs = [e for e in res.errors if not undeclared(e)] if res.stage == 'compile' else []
        if errs:
            fails.append(('받아들여야 함', snip, errs))
        else:
            ok += 1
    for snip in split_snippets(rej, True):
        n += 1
        runtime = '(실행 오류)' in snip
        about_names = '선언하지 않은' in snip or '선언되지 않은' in snip
        res = run_with_prelude(snip, allow=not about_names)
        if runtime:
            good = res.stage == 'runtime'
        else:
            errs = res.errors if res.stage == 'compile' else []
            good = bool(errs) and (about_names or any(not undeclared(e) for e in errs))
        if good:
            ok += 1
        else:
            fails.append(('거부해야 함' + (' (실행 오류)' if runtime else ''), snip,
                          [f'stage={res.stage}'] + res.errors))
    print(f'부록 A 조각: {ok}/{n} 통과')
    for kind, snip, info in fails:
        print(f'  FAIL [{kind}] {snip!r}')
        if verbose:
            for e in info:
                print(f'       {e}')
    return ok, n


# ---------------------------------------------------------------- 8장 표

def spans(cell):
    return [x or y for x, y in SPAN.findall(cell)]


def chapter8_rows():
    text = open(SPEC, encoding='utf-8').read().replace('\r\n', '\n')
    a = text.index('### 8.2 ')
    b = text.index('### 8.6 ')
    rows = []
    sec = None
    for ln in text[a:b].split('\n'):
        m = re.match(r'^### (8\.\d)', ln)
        if m:
            sec = m.group(1)
            continue
        if ln.startswith('| ') and not ln.startswith('| 상황') and not ln.startswith('|---'):
            cells = [c.strip() for c in ln.strip().strip('|').split(' | ')]
            if len(cells) >= 2:
                rows.append((sec, cells[0], cells[1]))
    return rows


def candidate_programs(situation):
    """Code spans in the situation cell that look like programs.

    `a` 뒤 `b` is one program of two lines; other spans are separate programs.
    """
    progs = []
    raw = [(m.start(), m.end(), (m.group(1) or m.group(2)).strip()) for m in SPAN.finditer(situation)]
    for i, (st, en, s) in enumerate(raw):
        if not s or s in ('nil', 'true', 'false', ';', ':', '.', '..', '{}', '{=}', '(', ')', 'x', '_',
                          '//', '%', '+', '<', 'and', 'or', 'not', '...'):
            continue
        if re.match(r'^[\w.]+$', s) and '(' not in s:      # bare names like `require`, `let`
            continue
        s = s.replace('…', '...')
        if i > 0 and situation[raw[i - 1][1]:st].strip() == '뒤' and progs:
            progs[-1] = progs[-1] + '\n' + s
            continue
        if s.startswith('for ') and ' do' not in s:
            s += ' do end'
        elif s.startswith(('for ', 'while ')) and not s.endswith('end'):
            s += ' end'
        if s.startswith(('func ', 'class ')) and not s.endswith('end'):
            s += ' end'
        progs.append(s)
    return progs


# Rows whose situation cell has only fragments (`\`, `toStr()`, `%d`) or needs a class around it:
# the program to run instead. Key: start of the situation cell.
OVERRIDES = {
    '정해지지 않은 `\\` 조합': ["print('a\\q')", "print('a\nb')"],
    '따옴표 문자열에서 짝 없는': ["print('여는 { 하나')", "print('닫는 } 하나')"],
    '백틱 문자열': ["let name = 'a'\nprint(`hi {name}`)"],
    '`type(…)`을 자료형 이름이': ["let x = 1\nif type(x) == 'number' then print(1) end"],
    '본문에 `let` 없는 필드': ['class A hp = 3 end'],
    '선언하지 않은 필드': ['class Player\n    let health = 1\n    func f() self.helath = 1 end\nend'],
    '없는 필드·메서드 읽기': ['class Enemy end\nprint(Enemy().hp)'],
    '메서드에 대입': ['class Enemy\n    func hit() end\nend\nlet e = Enemy()\ne.hit = print'],
    '`toStr()`이 문자열이 아닌 값을': ['class A\n    func toStr() return 1 end\nend\nprint(A())'],
    '`l:pop()`, `l:pick()`에 빈 리스트': ['let l = {}\nl:pop()', 'let l = {}\nprint(l:pick())'],
    '`less` 없는 `l:sort()`에': ['let l = {0/0, 1}\nl:sort()'],
    '`format`의 `%d`·`%x`에': ["let s = '%d'\nprint(s:format(2.5))", "let s = '%d'\nprint(s:format('3'))"],
    '`math.random(a, b)`에서': ['print(math.random(3, 1))'],
    '가져와 쓰는 표준 모듈을 import 없이 씀': ['print(json.encode(1))', 'print(os.time())'],
    '`os.time`의 날짜 딕셔너리가 틀림': ['import os\nprint(os.time({year = 2026, month = 1}))',
                                "import os\nprint(os.time({year = '2026', month = 1, day = 1}))",
                                'import os\nprint(os.time({year = 2026, month = 1.5, day = 1}))',
                                'import os\nprint(os.time({year = 1e9, month = 1, day = 1}))'],
    '`bit`에 32비트 부호 없는 정수가 아닌 값': ['import bit\nprint(bit.band(-1, 1))', 'import bit\nprint(bit.test(1, 32))'],
    '`file`이 읽거나 쓸 수 없음': ["import file\nprint(file.read('a.txt'))",
                             "import file\nfile.write('save/a.txt', 'x')",
                             "import file\nfile.writeBytes('icon.png', {137, 80})\nprint(file.read('icon.png'))"],
    '블록 안에서 선언하고 읽지 않은 이름': ['func f()\n    let dmg = 3\nend'],
    '`..` 연산자': ["let s = 'a' .. 'b'"],
    '숫자 바로 뒤에 글자': ['let n = 3x'],
    '`return`·`break`·`continue` 뒤의 문장': ["func f()\n    return\n    print('x')\nend"],
    '감싸는 반복문이 없는 `break`': ['func f() break end'],
    '감싸는 반복문이 없는 `continue`': ['func f() continue end'],
    '가장 안쪽 반복이 `while`인': ['while true do continue end'],
    '같은 범위에 같은 이름을 다시 선언': ['let x = 1\nlet x = 2'],
    '함수·필드 기본값보다 아래에 선언된': ['func f() return limit end\nlet limit = 1',
                                  'class C\n    let x = later\nend\nlet later = 1'],
    '클래스 이름에 대입': ['class Enemy end\nEnemy = nil'],
    '메서드 밖의 `self`': ['func f() return self end'],
    '메서드 안에서 `self.` 없이': ['let speed = 5\nclass P\n    let speed = 1\n    func go() return speed end\nend'],
    '숨긴 이름을 `self`·`super` 밖에서': ['class E\n    let _hp = 1\nend\nlet e = E()\nprint(e._hp)'],
    '본문에 `static`': ['class B static func f() end end'],
    '본문에 `const`': ['class B\n    const MAX = 3\nend'],
    '본문에 실행문': ['class B\n    print(1)\nend'],
    '같은 이름 두 번': ['class Enemy\n    let hit = 1\n    func hit() end\nend'],
    '필드 기본값에 `self`': ['class P let n = self.x end'],
    '부모 없는 클래스에서 `super`': ['class A func f() super.f() end end'],
    '부모에 없는 메서드를 `super`로': ['class A func g() end end\nclass B(A) func g() super.f() end end',
                                 'class A func g() end end\nfunc pick() return A end\n'
                                 'class B(pick()) func g() super.f() end end\nB().g()'],
    '메서드 밖에서 `super`': ['func f() super.g() end'],
    '파일 맨 위가 아닌 곳의 import': ['let x = 1\nimport geom'],
    '가져와 쓰는 표준 모듈과 같은 이름의': [{'main.sf': 'import json\nprint(1)', 'json.sf': 'let a = 1'},
                                {'main.sf': 'import os\nprint(1)', 'os.sf': 'let a = 1'}],
    '호스트 모듈과 같은 이름의': [{'<host>': 'physics', 'main.sf': 'import physics\nprint(physics.gravity)',
                                   'physics.sf': 'let a = 1'}],
    '최상위 `return`': ['return 1'],
    '없는 모듈 파일': [{'main.sf': 'import geom'}],
    '모듈의 `_` 이름을 밖에서': ['import geom\nprint(geom._cache)'],
    '순환 import': [{'main.sf': 'import enemy', 'enemy.sf': 'import player', 'player.sf': 'import enemy'}],
    # 명세 7.3, 7.3.1 (2026-11-30): import .a.b, libraries in lib/
    '없는 상대 모듈': [{'main.sf': 'import a.b', 'a/b.sf': 'import .c'}],
    '기준 폴더의 파일에서 `import .lib…`': [{'main.sf': 'import .lib.effect', 'lib/effect/main.sf': ''}],
    'import 경로의 `..`': [{'main.sf': 'import ..x'}],
    '`import .` 뒤에': [{'main.sf': 'import .\nprint(1)'}],
    '모듈 경로의 대소문자가': [{'main.sf': 'import ui.Button', 'ui/button.sf': ''}],
    '`import lib`': [{'main.sf': 'import lib'}],
    '없는 라이브러리': [{'main.sf': 'import lib.effect'}],
    '`main.sf`가 없는 라이브러리': [{'main.sf': 'import lib.effect', 'lib/effect/util.sf': ''}],
    '라이브러리를 파일로 둠': [{'main.sf': 'import lib.tween', 'lib/tween.sf': ''}],
    '진입 파일을 `lib.effect.main`으로': [{'main.sf': 'import lib.effect.main as e', 'lib/effect/main.sf': ''}],
    '설치된 라이브러리의 개발용': [{'main.sf': 'import lib.effect.lib.tween as t', 'lib/effect/main.sf': '',
                                 'lib/effect/lib/tween/main.sf': ''}],
    '라이브러리가 자기를': [{'main.sf': 'import lib.effect', 'lib/effect/main.sf': 'import lib.effect.util',
                            'lib/effect/util.sf': ''}],
    '라이브러리 이름이 `main`': [{'main.sf': 'import lib.main'}],
    '괄호 목록에 `*`': [{'main.sf': 'import geom (*)', 'geom.sf': 'func area() end'}],
    '`here`에 쓸 수 없는 경로': ["print(here('../x.png'))", "let p = '../x.png'\nprint(here(p))"],
    '클래스에서 필드 읽기': ['class Enemy end\nprint(Enemy.count)'],
    '부모의 필드를 다시 선언, 부모의 필드↔메서드를 바꿈':
        ['class A\n    let hit = 1\nend\nfunc pick() return A end\nclass Enemy(pick())\n    func hit() end\nend'],
    '`//`에서 0으로 나눔': ['print(5 // 0)'],
    '`%`에서 0으로 나눔': ['print(5 % 0)'],
    '함수 인자의 자료형이 틀림': ["print(math.floor('2.5'))"],
    '`nil`을 인덱싱': ['let p = nil\nprint(p.x)'],
    '숫자끼리·문자열끼리가 아닌 크기 비교': ["print(1 < '2')"],
    '함수 호출 깊이 한계를 넘음': ['func f() return f() end\nf()'],
    '범위 밖 인덱스': ['let l = {1, 2, 3}\nprint(l[5])'],
    '딕셔너리 리터럴의 계산한 키가 겹침': ["let k = 'x'\nlet d = {x = 1, [k] = 2}"],
    '딕셔너리 리터럴의 계산한 키가 문자열이 아님': ['let k = 1\nlet d = {[k] = 2}'],
    '`const` 초기값이 객체': ['class Point\n    let x = 0\nend\nconst O = Point()',
                         'class Point\n    let x = 0\nend\nfunc make() return Point() end\nconst O = make()'],
    '`const` 초기값이 리터럴이 아닌': ['const A = {1}\nconst B = A'],
    '`const` 리터럴 안에': ['const L = {{1}}', 'const D = {path = {1}}'],
    '읽기 전용 표에 씀': ['const COLORS = {red = 1}\nCOLORS.red = 2', 'const NAMES = {1}\nNAMES:push(2)'],
    '리스트를 도는 중에 길이를 바꿈': ['let l = {1}\nfor v in l do l:push(v) end'],
    '딕셔너리를 도는 중에 키를': ['let d = {a = 1}\nfor _, v in d do d.b = v end'],
    '`in` 뒤에 돌 수 없는 값': ['for _ in 5 do end'],
    '숫자 `for`의 간격이 0': ['for _ = 1, 2, 0 do end'],
    '숫자·불리언·`nil`·함수·클래스에 `:`': ['let n = 5\nprint(n:slice(0))'],
    '리스트·문자열에 `.`로 그 밖의 이름': ['let l = {1}\nprint(l.foo)'],
    '끌어올린 함수가 아직 실행되지 않은': ['print(f())\nlet debug = true\nfunc f() return debug end',
                               'g()\nlet debug = true\nfunc g() debug = false end\nprint(debug)'],
    # Neon review (2026-12-01): rows the chapter did not have
    '닫지 않은 긴 문자열, 긴 주석': ['let s = [[abc', '--[[ abc'],
    '길이 연산자 `#`': ['let l = {1}\nprint(#l)'],
    '문법에 맞지 않는 자리': ['let x = 1\nif x print(1) end', 'print(1'],
    '대입할 수 없는 식에 대입': ['func f() end\nf() = 1', 'let x = 1\n(x) = 2'],
    '`global`이라는 이름을 선언': ['let global = 1', 'func f(global) end',
                            {'main.sf': 'import util as global', 'util.sf': ''}],
    '`import` 뒤 그 줄에 경로가 없음': ['import\njson'],
    '선언문이 실행되기 전에 클래스를 씀': ['print(Bullet())\nclass Bullet end'],
    '부모가 클래스가 아님': ['let P = nil\nclass Enemy(P) end'],
    '`gsub`의 함수가 문자열이 아닌': ["print('a':gsub('a', func(m) return nil end))"],
    '`toNum`의 `base`가 2~36이 아님': ["print(toNum('ff', 40))"],
    '`json.encode`에 JSON으로 쓸 수 없는': ['import json\nprint(json.encode(1 / 0))'],
    '`json.decode`에 잘못된 글': ['import json\nprint(json.decode([[{"a": 1 "b": 2}]]))',
                                 'import json\nprint(json.decode([[{"x": 1, "x": 2}]]))'],
    '최상위 이름 `main`이 `func`가 아님': ['let main = 1',
                                    {'main.sf': 'import geom (area as main)', 'geom.sf': 'func area() end'}],
    '매개변수가 있는 `func main`': ['func main(args) end'],
    '부모가 `init`을 가졌는데': ['class Sprite\n    func init() end\nend\nclass Enemy(Sprite)\n    func init() end\nend'],
}


def normalize(msg):
    msg = re.sub(r'\\[{}]', r'\\_', msg)                    # write \{ / write \} ("the same shape")
    msg = re.sub(r'\b\w+\.sf\b', '_.sf', msg)                # a file name: json.sf, os.sf
    return re.sub(r'\d+(\.\d+)?', '0', re.sub(r"'[^']*'", "'_'", msg))


def test_chapter8(verbose):
    rows = chapter8_rows()
    matched, shape, unmatched, skipped = [], [], [], []
    for sec, situation, message in rows:
        expected = [x for x in spans(message) if len(x) > 3]
        progs = candidate_programs(situation)
        untestable = listed = False
        for key, ov in OVERRIDES.items():
            if situation.startswith(key):
                progs = ov
                untestable = ov is None
                listed = True               # programs written for the row: each must give the message (agy)
        if untestable:
            skipped.append((sec, situation))
            continue
        if not progs or not expected:
            skipped.append((sec, situation))
            continue
        got = []
        each = []
        for prog in progs:
            mine = []
            for attempt in ((prog,) if isinstance(prog, dict) else (prog, f'print({prog})')):
                try:
                    res = run_with_prelude(attempt)
                except Exception as ex:
                    mine = [f'CRASH {ex!r}']
                    break
                msgs = [strip_pos(e) for e in res.errors] + [strip_pos(w) for w in res.warnings]
                fragment = any(m.startswith(('an expression alone', 'two statements on one line'))
                               or 'expected near' in m for m in msgs)
                if (fragment and attempt == prog and isinstance(prog, str) and '\n' not in prog
                        and not any(e in msgs for e in expected)):
                    continue
                mine = msgs
                break
            got += mine
            each.append(any(normalize(e) in [normalize(g) for g in mine] for e in expected))
        if listed and not all(each):
            unmatched.append((sec, situation, expected, got))
        elif any(e in got for e in expected):
            matched.append((sec, situation))
        elif any(normalize(e) in [normalize(g) for g in got] for e in expected):
            shape.append((sec, situation))
        else:
            unmatched.append((sec, situation, expected, got))
    total = len(matched) + len(shape) + len(unmatched)
    print(f'8장 표: {len(matched)}/{total} 그대로 일치, {len(shape)}줄은 이름·숫자만 다름(형식 일치), '
          f'{len(unmatched)}줄 다름. {len(skipped)}줄은 대조 못 함')
    if verbose:
        for sec, situation in skipped:
            print(f'  대조 못 함 [{sec}] {situation[:90]}')
        for sec, situation in shape:
            print(f'  형식 일치 [{sec}] {situation[:90]}')
    for sec, situation, expected, got in unmatched:
        print(f'  다름 [{sec}] {situation[:90]}')
        if verbose:
            print(f'       명세: {expected}')
            print(f'       실제: {got[:4]}')
    return len(matched) + len(shape), total


def test_host(verbose):
    """언어명세 10장의 예(호스트 클래스 상속, 콜백)를 가짜 호스트로 돌린다. 호스트 모듈 import도 본다."""
    from fake_host import FakeHost
    text = open(SPEC, encoding='utf-8').read().replace('\r\n', '\n')
    sec = text[text.index('## 10. 호스트 연결'):text.index('## 부록 A')]
    code = sec[sec.index('```lua') + 6:]
    code = code[:code.index('```')].strip('\n')
    host = FakeHost()
    res = run_src({'main.sf': code}, host)
    ok1 = res.stage == 'ok'
    res2 = run_src({'<host>': 'physics', 'main.sf': 'import physics\nprint(physics.gravity)'})
    ok2 = res2.stage == 'ok'
    native_code, native_expected = native_example()
    with tempfile.TemporaryDirectory() as dirn:
        with open(os.path.join(dirn, 'main.sf'), 'w', encoding='utf-8') as fh:
            fh.write(native_code + '\n')
        buf = io.StringIO()
        res3 = run_file(os.path.join(dirn, 'main.sf'), out=buf, host=NativeHost())
    got3 = buf.getvalue().rstrip('\n')
    ok3 = res3.stage == 'ok' and got3 == native_expected
    n_ok = ok1 + ok2 + ok3
    print(f'10장 호스트: {n_ok}/3 통과' + (f'  (가짜 호스트: {", ".join(host.log)})' if ok1 else ''))
    for ok, r, what in ((ok1, res, '10장 예'), (ok2, res2, 'import physics'), (ok3, res3, '호스트 함수')):
        if not ok:
            print(f'  FAIL {what}: {r.errors}')
    if not ok3:
        for g, e in zip(got3.split('\n') + [''] * 20, native_expected.split('\n')):
            if g != e:
                print(f'     got: {g}\n     exp: {e}')
    return n_ok, 3


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    v = '-v' in sys.argv
    test_appendix(v)
    print()
    test_chapter8(v)
    print()
    test_host(v)
