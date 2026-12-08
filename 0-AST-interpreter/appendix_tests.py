"""Run the error tables (부록 A) of 예제1.md / 예제2.md / 예제3.md.

Each row is a snippet and the message it must produce. Names the table assumes to exist
(`l`, `d`, `enemy`, `getEnemies`, `a`, `b`, `x`, ...) are declared by a prelude when the
snippet does not declare them, and small `geom`/`util` modules are provided.
"""

import io
import os
import re
import tempfile

from run_examples import EXAMPLE_DIR, FILES
from sofia import run_file

SPAN = re.compile(r'``\s?(.+?)\s?``|`([^`]*)`')

PRELUDE = {
    'l': 'let l = {1, 2}',
    'd': 'let d = {x = 1}',
    's': "let s = 'abc'",
    'enemy': 'class Enemy\n    func hit() end\n    func remove() end\nend\nlet enemy = Enemy()',
    'getEnemies': 'func getEnemies() return {} end',
    'a': 'let a = 1', 'b': 'let b = 2', 'x': 'let x = 1', 'ok': 'let ok = true',
    'hit': 'let hit = true', 'hp': 'let hp = 3',
    'A': 'class A\n    func init() end\nend',          # the row notes say A has an init
}
MODULES = {
    'geom.sf': 'let count = 0\nconst PI2 = 6.28\nfunc area(r) return r * r end\n'
               'func dist(x1, y1, x2, y2) return 0 end\nclass Vec end\nclass Vec3 end\n',
    'util.sf': 'func helper() return 1 end\n',
}


def spans(cell):
    return [a or b for a, b in SPAN.findall(cell)]


def programs(cell):
    """Split a code cell into programs.

    `a`<br>`b` is one program. `a`, `b` are two programs; when the comma follows a <br> chain,
    the alternatives share the earlier lines (`class A end`<br>`A.m = 1`, `A.x = 1`).
    Text other than <br> or ', ' ends the code part (notes like (`count`가 `let`)).
    """
    progs = []
    cur = []
    pos = 0
    for m in SPAN.finditer(cell):
        between = cell[pos:m.start()]
        code = m.group(1) or m.group(2)
        if cur:
            if between == '<br>':
                cur.append(code)
            elif between.strip() == ',':
                progs.append(cur)
                cur = cur[:-1] + [code]
            else:
                break
        else:
            if between.strip():
                break
            cur = [code]
        pos = m.end()
    if cur:
        progs.append(cur)
    return ['\n'.join(p) for p in progs]


def parse_tables(path):
    text = open(path, encoding='utf-8').read().replace('\r\n', '\n')
    start = text.index('# 부록 A')
    sec = None
    rows = []
    for ln in text[start:].split('\n'):
        if ln.startswith('**컴파일 오류**'):
            sec = 'compile'
        elif ln.startswith('**경고**'):
            sec = 'warn'
        elif ln.startswith('**실행 오류**'):
            sec = 'run'
        elif sec and ln.startswith('| ') and not ln.startswith('| 코드') and not ln.startswith('|---'):
            cells = [c.strip() for c in ln.strip().strip('|').split(' | ')]
            if len(cells) >= 2:
                rows.append((sec, cells[0], cells[1]))
    return rows


def strip_pos(msg):
    return re.sub(r'^[\w/.]+\.sf:\d+: ', '', msg)


def run_snippet(code):
    lines = code.split('\n')
    imports = [l for l in lines if l.startswith('import ')]
    body = [l for l in lines if not l.startswith('import ')]
    added = []
    for _ in range(8):
        src = '\n'.join(imports + [PRELUDE[n] for n in added] + body)
        with tempfile.TemporaryDirectory() as dirn:
            for name, msrc in MODULES.items():
                with open(os.path.join(dirn, name), 'w', encoding='utf-8') as fh:
                    fh.write(msrc)
            with open(os.path.join(dirn, 'main.sf'), 'w', encoding='utf-8') as fh:
                fh.write(src + '\n')
            buf = io.StringIO()
            res = run_file(os.path.join(dirn, 'main.sf'), out=buf)
        missing = None
        for e in res.errors:
            m = re.search(r"(?:undeclared variable|no str/list/dict function named '\w+'.*use) '?(\w+)'?", e)
            m = re.search(r"undeclared variable '(\w+)'$", e)
            if m is None:
                continue
            n = m.group(1)
            declared = re.search(r'\b(let|const|func|class|for)\s+' + n + r'\b', code)
            if n == 'geom' and 'import geom' not in imports:
                imports.append('import geom')
                missing = n
                break
            if n in PRELUDE and n not in added and not declared:
                missing = n
                added.append(n)
                break
        if missing is None:
            return res
    return res


def run(verbose=False):
    total = passed = 0
    fails = []
    for fid, fname in FILES:
        prev_expected = []
        for sec, code_cell, exp_cell in parse_tables(os.path.join(EXAMPLE_DIR, fname)):
            expected = spans(exp_cell)
            if exp_cell.startswith('같은 메시지'):
                expected = prev_expected
            prev_expected = expected
            for prog in programs(code_cell):
                total += 1
                try:
                    res = run_snippet(prog)
                except Exception as e:
                    fails.append((fid, sec, prog, expected, [f'CRASH {e!r}'], []))
                    continue
                errs = [strip_pos(e) for e in res.errors]
                warns = [strip_pos(w) for w in res.warnings]
                if sec == 'compile':
                    ok = res.stage == 'compile' and any(x in errs for x in expected)
                elif sec == 'run':
                    ok = res.stage == 'runtime' and any(x in errs for x in expected)
                else:
                    if '경고 없음' in exp_cell:
                        ok = res.stage != 'compile' and not warns
                    else:
                        ok = res.stage != 'compile' and any(x in warns for x in expected)
                if ok:
                    passed += 1
                else:
                    fails.append((fid, sec, prog, expected, errs, warns))
    print(f'\n부록 A: {passed}/{total} 통과')
    for fid, sec, prog, expected, errs, warns in fails:
        print(f'  FAIL 예제{fid} [{sec}] {prog!r}')
        if verbose:
            print(f'       기대: {expected}')
            print(f'       오류: {errs}')
            if warns:
                print(f'       경고: {warns}')
    return passed, total
