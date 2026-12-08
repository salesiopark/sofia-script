"""Run the examples in ../예제/예제1.md, 예제2.md and 예제3.md and compare outputs.

    python run_examples.py              # all examples
    python run_examples.py 1-7 2-3      # some examples
    python run_examples.py --appendix   # also the error tables (부록 A)
    python run_examples.py -v           # show diffs for failures

An example's `출력` is the output of running main.sf. A block headed 출력 (`geom.sf`를 실행하면)
is the output of running the same files with geom.sf as the start file (명세 7.6.1 main()).
"""

import io
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from sofia import run_file  # noqa: E402

EXAMPLE_DIR = os.path.join(HERE, '..', '예제')
FILES = [('1', '예제1.md'), ('2', '예제2.md'), ('3', '예제3.md')]


def parse_examples(path):
    text = open(path, encoding='utf-8').read().replace('\r\n', '\n')
    lines = text.split('\n')
    out = []
    i = 0
    cur = None
    while i < len(lines):
        ln = lines[i]
        m = re.match(r'^## (\d+)\. (.*)$', ln)
        if m:
            cur = {'num': int(m.group(1)), 'title': m.group(2), 'code': [], 'output': None, 'runs': []}
            out.append(cur)
            i += 1
            continue
        if ln.startswith('# '):
            cur = None
        if cur is not None and ln.startswith('```'):
            lang = ln[3:].strip()
            j = i + 1
            body = []
            while j < len(lines) and not lines[j].startswith('```'):
                body.append(lines[j])
                j += 1
            k = i - 1
            while k >= 0 and lines[k].strip() == '':
                k -= 1
            prev = lines[k].strip() if k >= 0 else ''
            other = re.match(r'^출력 \(`([\w/]+\.sf)`를 실행하면\)$', prev)
            if lang == 'lua':
                cur['code'].append('\n'.join(body))
            elif prev == '출력' and cur['output'] is None:
                cur['output'] = '\n'.join(body)
            elif other:                     # 출력 (`geom.sf`를 실행하면): same files, another start file
                cur['runs'].append((other.group(1), '\n'.join(body)))
            i = j + 1
            continue
        i += 1
    return out


def split_files(blocks):
    files = {}
    for b in blocks:
        first = b.split('\n', 1)[0].strip()
        m = re.match(r'^--\s*([\w/]+\.sf)\s*$', first)
        name = m.group(1) if m else 'main.sf'
        if name in files:
            files[name] += '\n' + b
        else:
            files[name] = b
    return files


def run_sources(files, host=None, start='main.sf'):
    with tempfile.TemporaryDirectory() as d:
        for name, src in files.items():
            p = os.path.join(d, *name.split('/'))
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, 'w', encoding='utf-8') as f:
                f.write(src + '\n')
        buf = io.StringIO()
        res = run_file(os.path.join(d, *start.split('/')), out=buf, host=host)
        return buf.getvalue(), res


def main(argv):
    verbose = '-v' in argv
    appendix = '--appendix' in argv
    wanted = [a for a in argv if re.match(r'^\d+-\d+$', a)]
    total = passed = skipped = 0
    for fid, fname in FILES:
        for ex in parse_examples(os.path.join(EXAMPLE_DIR, fname)):
            key = f'{fid}-{ex["num"]}'
            if wanted and key not in wanted:
                continue
            if ex['output'] is None and ex['code'] and '호스트' in ex['title']:
                total += 1
                from fake_host import FakeHost
                host = FakeHost()
                out, res = run_sources(split_files(ex['code']), host)
                if res.stage == 'ok':
                    passed += 1
                    print(f'ok   {key} {ex["title"]}  (가짜 호스트: {", ".join(host.log)})')
                else:
                    print(f'FAIL {key} {ex["title"]} (가짜 호스트)')
                    for e in res.errors:
                        print('     error:', e)
                continue
            if ex['output'] is None or not ex['code']:
                skipped += 1
                print(f'SKIP {key} {ex["title"]} (출력 없음)')
                continue
            total += 1
            files = split_files(ex['code'])
            try:
                out, res = run_sources(files)
            except Exception as e:  # interpreter bug
                import traceback
                print(f'CRASH {key} {ex["title"]}: {e!r}')
                if verbose:
                    traceback.print_exc()
                continue
            got = out.rstrip('\n')
            exp = ex['output'].rstrip('\n')
            ok = got == exp and res.stage == 'ok'
            for start, expected in ex['runs']:
                if not ok:
                    break
                out2, res2 = run_sources(files, start=start)
                if out2.rstrip('\n') != expected.rstrip('\n') or res2.stage != 'ok':
                    ok = False
                    got, exp, res = out2.rstrip('\n'), expected.rstrip('\n'), res2
                    print(f'     ({start}를 시작 파일로 실행)')
            if ok:
                passed += 1
                print(f'ok   {key} {ex["title"]}' + (f'  (warnings: {len(res.warnings)})' if res.warnings else ''))
                if verbose and res.warnings:
                    for w in res.warnings:
                        print('       warning:', w)
            else:
                print(f'FAIL {key} {ex["title"]}')
                if verbose:
                    for e in res.errors:
                        print('     error:', e)
                    for w in res.warnings:
                        print('     warning:', w)
                    gl, el = got.split('\n'), exp.split('\n')
                    for n in range(max(len(gl), len(el))):
                        g = gl[n] if n < len(gl) else '<없음>'
                        x = el[n] if n < len(el) else '<없음>'
                        mark = '  ' if g == x else '!!'
                        print(f'     {mark} got: {g}')
                        if g != x:
                            print(f'        exp: {x}')
    print(f'\n예제: {passed}/{total} 통과, {skipped} 건너뜀')
    if appendix:
        import appendix_tests
        appendix_tests.run(verbose)
    return 0 if passed == total else 1


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main(sys.argv[1:]))
