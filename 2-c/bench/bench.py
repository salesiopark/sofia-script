"""Measure the C VM on the programs in this folder (바이트코드.md 8단계: measure before and after each change).

    python bench/bench.py                    # build (-O2), run each program 5 times, print the median times
    python bench/bench.py --runs 9 --save base.json      # keep the times
    python bench/bench.py --compare base.json            # times and the speed-up against a saved run
    python bench/bench.py --opcount          # instructions run per program, by name (a counting build)
    python bench/bench.py --only fib,loop    # some programs only
    python bench/bench.py --expect           # write the expected outputs with the reference VM (slow)
    SF_BENCH_CFLAGS=-DSF_GOTO=0 python bench/bench.py     # another build of the same sources (here: the switch)

Each program is compiled by the Python compiler (1-bytecode) into bench/build/NAME.sfc. Every run's output must
be the expected one (bench/expected/NAME.txt, written by the reference VM): a faster VM that prints something
else fails. The times are wall-clock times of the whole tool (start, read, verify, run), the median of the runs.
"""

import glob
import io
import json
import os
import statistics
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
C = os.path.dirname(HERE)
ROOT = os.path.dirname(C)
sys.path.insert(0, os.path.join(ROOT, '1-bytecode'))
sys.path.insert(0, os.path.join(ROOT, '0-AST-interpreter'))
EXE = '.exe' if os.name == 'nt' else ''
CC = os.environ.get('CC', 'gcc')
FLAGS = ['-std=c11', '-Wall', '-Wextra', '-pedantic', '-Werror', '-O2', '-DNDEBUG', '-I' + os.path.join(C, 'include')]


def build(name, extra=()):
    out = os.path.join(C, 'build', name + EXE)
    os.makedirs(os.path.dirname(out), exist_ok=True)        # (a fresh checkout has no 2-c/build yet)
    src = sorted(glob.glob(os.path.join(C, 'src', '*.c'))) + [os.path.join(C, 'tools', 'sofia.c'),
                                                              os.path.join(C, 'tools', 'hosts.c')]
    r = subprocess.run([CC] + FLAGS + list(extra) + src + ['-o', out, '-lm'])
    if r.returncode != 0:
        sys.exit(r.returncode)
    return out


def programs(only):
    names = sorted(os.path.splitext(os.path.basename(p))[0] for p in glob.glob(os.path.join(HERE, '*.sf')))
    return [n for n in names if not only or n in only]


def compiled(name):
    """bench/build/NAME.sfc, compiled again when the source or the compiler (1-bytecode/sofiavm) is newer."""
    src = os.path.join(HERE, name + '.sf')
    out = os.path.join(HERE, 'build', name + '.sfc')
    compiler = glob.glob(os.path.join(ROOT, '1-bytecode', 'sofiavm', '*.py'))     # a new compiler: compile again
    newest = max([os.path.getmtime(src)] + [os.path.getmtime(x) for x in compiler])
    if not os.path.exists(out) or os.path.getmtime(out) < newest:
        import sfc_tests
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(src, encoding='utf-8') as f:
            data = sfc_tests.compile_bytes({'main.sf': f.read()})
        with open(out, 'wb') as f:
            f.write(data)
    return out


def expected(name):
    p = os.path.join(HERE, 'expected', name + '.txt')
    if not os.path.exists(p):
        return None
    with open(p, 'rb') as f:
        return f.read().replace(b'\r\n', b'\n')


def write_expected(name):
    from sofiavm.vm import VM
    from sofia import run_big_stack
    out = io.StringIO()
    with open(compiled(name), 'rb') as f:
        data = f.read()
    vm = VM('.', out=out)
    t = time.perf_counter()
    run_big_stack(lambda: vm.run_sfc(data))
    os.makedirs(os.path.join(HERE, 'expected'), exist_ok=True)
    with open(os.path.join(HERE, 'expected', name + '.txt'), 'wb') as f:
        f.write(out.getvalue().encode('utf-8'))
    print(f'{name}: the reference VM took {time.perf_counter() - t:.1f}s')


def run_once(exe, sfc, env=None):
    t = time.perf_counter()
    r = subprocess.run([exe, '--host', 'none', sfc], capture_output=True, env=env)
    return time.perf_counter() - t, r


def value_of(argv, flag):
    """The argument after `flag`, or None when the flag is not given."""
    if flag not in argv:
        return None
    i = argv.index(flag) + 1
    if i >= len(argv):
        sys.exit(f'bench.py: {flag} needs a value')
    return argv[i]


def main(argv):
    only = set((value_of(argv, '--only') or '').split(',')) - {''}
    names = programs(only)
    if '--expect' in argv:
        for n in names:
            write_expected(n)
        return 0
    if '--opcount' in argv:
        exe = build('sofia_count', ['-DSF_OPCOUNT=1'])
        for n in names:
            p = os.path.join(C, 'build', 'opcount.txt')
            env = dict(os.environ, SF_OPCOUNT_FILE=p)
            _, r = run_once(exe, compiled(n), env)
            if r.returncode != 0:
                print(f'{n:10} failed (exit {r.returncode}): {r.stderr.decode(errors="replace").strip()[:200]}')
                continue
            with open(p) as f:
                rows = [(int(c), op) for op, c in (line.split() for line in f)]
            total = sum(c for c, _ in rows)
            if total == 0:
                print(f'{n:10} ran no instruction')
                continue
            top = ', '.join(f'{op} {100 * c / total:.1f}%' for c, op in sorted(rows, reverse=True)[:8])
            print(f'{n:10} {total:>12,} instructions: {top}')
        return 0
    runs = int(value_of(argv, '--runs') or 5)
    exe = build('sofia_bench', os.environ.get('SF_BENCH_CFLAGS', '').split())   # e.g. -DSF_GOTO=0
    base = {}
    if '--compare' in argv:
        with open(value_of(argv, '--compare'), encoding='utf-8') as f:
            base = json.load(f)
    times, bad = {}, 0
    print(f'{"program":10} {"median":>8} {"min":>8}' + (f' {"before":>8} {"speed-up":>8}' if base else ''))
    for n in names:
        sfc = compiled(n)
        want = expected(n)
        ts = []
        for _ in range(runs):
            t, r = run_once(exe, sfc)
            out = r.stdout.replace(b'\r\n', b'\n')
            if r.returncode != 0 or (want is not None and out != want):
                print(f'{n}: WRONG OUTPUT (exit {r.returncode}) {r.stderr.decode(errors="replace")[:200]}')
                bad += 1
                break
            ts.append(t)
        if not ts:
            continue
        times[n] = statistics.median(ts)
        line = f'{n:10} {times[n]:8.3f} {min(ts):8.3f}'
        if n in base:
            line += f' {base[n]:8.3f} {base[n] / times[n]:7.2f}x'
        if want is None:
            line += '  (no expected output: --expect)'
        print(line)
    if base:
        common = [n for n in times if n in base]
        if common:
            gm = statistics.geometric_mean([base[n] / times[n] for n in common])
            print(f'geometric mean speed-up: {gm:.2f}x over {len(common)} programs')
    if '--save' in argv:
        with open(value_of(argv, '--save'), 'w', encoding='utf-8') as f:
            json.dump(times, f, indent=1)
    return 1 if bad else 0


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main(sys.argv[1:]))
