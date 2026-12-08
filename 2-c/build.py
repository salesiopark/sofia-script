"""Build and test the C implementation with gcc (CMakeLists.txt builds the same programs for other toolchains).

    python build.py            # build, then run every test below
    python build.py --no-run   # build only
    python build.py --quick    # fewer damaged files

Programs (build/): sofia (the console runner: --verify, --dump), and each test twice, as is and with
SF_GC_STRESS=1 (every allocation collects first, freed memory is filled: a missing root shows at once).

Tests:
1. 7.1 runtime: tests/test_runtime.c
2. 7.2 .sfc reader and verifier against the reference (tests/sfc_diff.py): the corpus of programs the test
   suites run, the header and host checks, damaged files; with both builds of sofia
3. 7.3 the VM against the reference VM (tests/vm_diff.py): output and error message of every program, the
   test hosts' programs (7.4), console programs with real input, damaged files run with a step budget (7.5)
4. memory running out at every allocation while reading, registering and running (tests/test_load.c,
   samples from sfc_diff.py)
5. other builds: the dispatch as a switch (SF_GOTO=0) against the reference VM; os, json and both left out
   (SF_NO_OS, SF_NO_JSON, SF_NO_FILE: tests/build_options.py)
"""

import glob
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
CC = os.environ.get('CC', 'gcc')
FLAGS = ['-std=c11', '-Wall', '-Wextra', '-pedantic', '-Werror', '-O1', '-g', '-Iinclude']
SRC = sorted(glob.glob(os.path.join(HERE, 'src', '*.c')))
EXE = '.exe' if os.name == 'nt' else ''
STRESS = ['-DSF_GC_STRESS=1']


def build(name, extra, main, more=()):
    out = os.path.join(HERE, 'build', name + EXE)
    cmd = [CC] + FLAGS + extra + SRC + [os.path.join(HERE, m) for m in (main,) + tuple(more)] + ['-o', out, '-lm']
    r = subprocess.run(cmd, cwd=HERE)
    if r.returncode != 0:
        sys.exit(r.returncode)
    return out


def run(cmd, cwd=HERE):
    return subprocess.run(cmd, cwd=cwd).returncode


def main(argv):
    os.makedirs(os.path.join(HERE, 'build'), exist_ok=True)
    exes = {
        'test_runtime': build('test_runtime', [], 'tests/test_runtime.c'),
        'test_runtime_stress': build('test_runtime_stress', STRESS, 'tests/test_runtime.c'),
        'sofia': build('sofia', [], 'tools/sofia.c', ['tools/hosts.c']),
        'sofia_stress': build('sofia_stress', STRESS, 'tools/sofia.c', ['tools/hosts.c']),
        'test_load': build('test_load', [], 'tests/test_load.c', ['tools/hosts.c']),
        'test_load_stress': build('test_load_stress', STRESS, 'tests/test_load.c', ['tools/hosts.c']),
        'sofia_noos': build('sofia_noos', ['-DSF_NO_OS=1'], 'tools/sofia.c', ['tools/hosts.c']),
        'sofia_nojson': build('sofia_nojson', ['-DSF_NO_JSON=1'], 'tools/sofia.c', ['tools/hosts.c']),
        'sofia_lean': build('sofia_lean', ['-DSF_NO_OS=1', '-DSF_NO_JSON=1'], 'tools/sofia.c', ['tools/hosts.c']),
        'sofia_nofile': build('sofia_nofile', ['-DSF_NO_FILE=1'], 'tools/sofia.c', ['tools/hosts.c']),
        'sofia_switch': build('sofia_switch', ['-DSF_GOTO=0'], 'tools/sofia.c', ['tools/hosts.c']),
    }
    if '--no-run' in argv:
        return 0
    quick = '--quick' in argv
    py = [sys.executable, os.path.join('tests', 'sfc_diff.py')]
    rc = 0
    rc |= run([exes['test_runtime']])
    rc |= run([exes['test_runtime_stress']])
    print('\n== 7.2 .sfc 읽기와 검증기: 기준 구현(1-bytecode)과 대조 ==', flush=True)
    rc |= run(py + ['--fuzz', '300' if quick else '2000'])
    print('-- 모든 할당마다 GC 하는 빌드 --', flush=True)
    rc |= run(py + ['--fuzz', '100' if quick else '500', '--small', '--exe', exes['sofia_stress']])
    print('\n== 7.3 VM: 기준 VM(1-bytecode)과 대조 ==', flush=True)
    vm = [sys.executable, os.path.join('tests', 'vm_diff.py')]
    rc |= run(vm + ['--fuzz', '300' if quick else '2000'])
    print('-- 모든 할당마다 GC 하는 빌드 --', flush=True)
    rc |= run(vm + ['--exe', exes['sofia_stress'], '--small', '--slow-ok', '--fuzz', '100' if quick else '300'])
    print('-- 디스패치를 switch로 한 빌드 (SF_GOTO=0: GCC·clang 밖의 컴파일러) --', flush=True)
    rc |= run(vm + ['--exe', exes['sofia_switch'], '--small', '--fuzz', '100' if quick else '300'])
    print('\n== 빌드 설정 ==', flush=True)
    rc |= run([sys.executable, os.path.join('tests', 'build_options.py'), exes['sofia'], exes['sofia_noos'],
               exes['sofia_nojson'], exes['sofia_lean'], exes['sofia_nofile']])
    samples = os.path.join(HERE, 'build', 'samples')
    rc |= run(py + ['--samples', samples])
    files = sorted(glob.glob(os.path.join(samples, '*.sfc')))
    pd = os.path.join(HERE, 'build', 'pair')
    pair = ['--pair', os.path.join(pd, 'a.sfc'), os.path.join(pd, 'b.sfc'),
            '--rng', os.path.join(pd, 'rseed.sfc'), os.path.join(pd, 'rnext.sfc'), os.path.join(pd, 'rother.sfc'),
            '--hosted', 'fake', os.path.join(pd, 'hosted-fake.sfc'), '--hosted', 'api', os.path.join(pd, 'hosted-api.sfc')]
    wd = tempfile.mkdtemp(prefix='sofia-load')     # the file module's programs work in an empty folder
    rc |= run([exes['test_load']] + pair + files, cwd=wd)
    rc |= run([exes['test_load_stress'], '--step', '3'] + pair + files, cwd=wd)
    shutil.rmtree(wd, ignore_errors=True)
    return rc


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main(sys.argv[1:]))
