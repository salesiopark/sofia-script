"""Build and run test_stop.c with SF_STOPCHECK=1 (both computed-goto and switch dispatch + GC stress)."""
import glob
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT_2C = os.path.dirname(HERE)
RUN_PY = os.path.abspath(os.path.join(ROOT_2C, '..', '1-bytecode', 'run.py'))
CC = os.environ.get('CC', 'gcc')
FLAGS = ['-std=c11', '-Wall', '-Wextra', '-pedantic', '-Werror', '-O1', '-g', '-Iinclude']
SRC = sorted(glob.glob(os.path.join(ROOT_2C, 'src', '*.c')))
EXE = '.exe' if os.name == 'nt' else ''

HOSTLIST = "func stopNow \nfunc tick \n"

CASES = {
    'while.sf': 'while true do tick() end\n',
    'for.sf': 'for i = 1, 1000000 do tick() end\n',
    'iter.sf': 'let a = {1, 2, 3, 4, 5, 6}\nfor x in a do tick() end\n',
    'pcall.sf': 'let ok, err = pcall(func() while true do tick() end end)\n',
    'hostcall.sf': 'let ok, err = pcall(func() stopNow() end)\n',
    'normal_err.sf': 'error("boom")\n',
    'json_depth.sf': (
        'import json\n'
        'let ok1, _ = pcall(func() return json.decode("[[[[[[1]]]]]]") end)\n'
        'if not ok1 then error("depth 6 should pass") end\n'
        'let ok2, err2 = pcall(func() return json.decode("[[[[[[[[[[1]]]]]]]]]]") end)\n'
        'if ok2 then error("depth 10 should fail") end\n'
    ),
    'busy.sf': 'let x = 0\nwhile true do x = x + 1 end\n',
}


def main():
    os.makedirs(os.path.join(ROOT_2C, 'build'), exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='sofia-stop-') as td:
        hl = os.path.join(td, 'hostlist.txt')
        with open(hl, 'w', encoding='utf-8') as f:
            f.write(HOSTLIST)
        sfcs = []
        for name, code in CASES.items():
            sf = os.path.join(td, name)
            sfc = sf + 'c'
            with open(sf, 'w', encoding='utf-8') as f:
                f.write(code)
            r = subprocess.run([sys.executable, RUN_PY, '--host-list', hl, '--save', sfc, sf],
                               capture_output=True, text=True)
            if r.returncode != 0:
                print(f'compile failed for {name}:\n{r.stdout}\n{r.stderr}')
                return 1
            sfcs.append(sfc)

        builds = [
            ('test_stop', ['-DSF_STOPCHECK=1', '-DSF_JSON_DEPTH=8']),
            ('test_stop_switch', ['-DSF_STOPCHECK=1', '-DSF_JSON_DEPTH=8', '-DSF_GOTO=0']),
            ('test_stop_stress', ['-DSF_STOPCHECK=1', '-DSF_JSON_DEPTH=8', '-DSF_GC_STRESS=1']),
        ]
        for bname, extra in builds:
            out = os.path.join(ROOT_2C, 'build', bname + EXE)
            cmd = [CC] + FLAGS + extra + SRC + [os.path.join(HERE, 'test_stop.c'), '-o', out, '-lm']
            if os.name != 'nt':
                cmd.append('-lpthread')
            r = subprocess.run(cmd, cwd=ROOT_2C)
            if r.returncode != 0:
                print(f'build failed: {bname}')
                return r.returncode
            print(f'-- running {bname} --', flush=True)
            r = subprocess.run([out] + sfcs)
            if r.returncode != 0:
                return r.returncode
    return 0


if __name__ == '__main__':
    sys.exit(main())
