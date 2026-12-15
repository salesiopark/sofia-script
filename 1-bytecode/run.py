"""Run a Sofia program on the bytecode prototype.

    python run.py path/to/main.sf                 # run (warnings and errors go to stderr)
    python run.py --list path/to/main.sf          # print the listing of every compiled module (3.1 format)
    python run.py --save prog.sfc path/to/main.sf # compile the program into one .sfc file (바이트코드.md 5장)
    python run.py prog.sfc                        # run a .sfc file; no source files are needed

    --host-list FILE (before the others): compile for the host whose registration list file this is (a C host
    writes it: sofia.h sf_hostlist, tools/sofia.c --hostlist), instead of the console host (바이트코드.md 8.6)
"""

import io
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sofiavm                                     # noqa: E402
from sofia import project_root, start_file, run_big_stack        # noqa: E402
from sofia.errors import CompileErrors             # noqa: E402
from sofia.console import ConsoleHost              # noqa: E402
from sofiavm.vm import VM                          # noqa: E402
from sofiavm.disasm import module_listing          # noqa: E402
from sofiavm.hostlist import ListHost              # noqa: E402

HOST = None                                        # --host-list: the host's stand-ins; else the console host
LIB_DIRS = []                                      # --lib-dir DIR: virtual host library mounts for import lib.<n>


def host():
    return HOST if HOST is not None else ConsoleHost()


def listing(path):
    rc = [0]

    def body():
        root, rel = start_file(path)
        vm = VM(root, out=io.StringIO(), lib_dirs=LIB_DIRS)
        host().setup(vm)                                 # same host as running and saving: input is known
        try:
            vm.compile_program(rel)                      # the same checks, names and limits as running (7.3, 8.7)
        except CompileErrors as e:
            for w in vm.warnings:
                print('warning:', w, file=sys.stderr)
            for err in e.errors:
                print(err, file=sys.stderr)
            rc[0] = 1
            return
        for w in vm.warnings:
            print('warning:', w, file=sys.stderr)
        for m in vm.modules.values():
            if not m.is_builtin and m.ast is not None:
                print(module_listing(m))

    run_big_stack(body)
    return rc[0]


def write_program(out_path, data, modules):
    """Reject source aliases and publish only a completely written bytecode file."""
    out_path = os.path.abspath(out_path)
    if out_path.lower().endswith('.sf'):
        raise ValueError('cannot save bytecode to a .sf source file')
    if os.path.exists(out_path):
        for module in modules:
            if module.path and os.path.samefile(out_path, module.path):
                raise ValueError(f'cannot overwrite source file {module.file}')
    tmp = tempfile.NamedTemporaryFile(dir=os.path.dirname(out_path), prefix='.sofia-', delete=False)
    try:
        with tmp:
            tmp.write(data)
        os.replace(tmp.name, out_path)
    finally:
        if os.path.exists(tmp.name):
            os.unlink(tmp.name)


def save(out_path, path):
    rc = [0]

    def body():
        root, rel = start_file(path)
        vm = VM(root, out=io.StringIO(), lib_dirs=LIB_DIRS)
        host().setup(vm)                                 # the host API the file is built for (5장)
        try:
            data = vm.compile_program(rel)
        except CompileErrors as e:
            for w in vm.warnings:
                print('warning:', w, file=sys.stderr)
            for err in e.errors:
                print(err, file=sys.stderr)
            rc[0] = 1
            return
        for w in vm.warnings:
            print('warning:', w, file=sys.stderr)
        try:
            write_program(out_path, data, vm.modules.values())
        except (OSError, ValueError) as e:
            print(f'cannot save {out_path}: {e}', file=sys.stderr)
            rc[0] = 1
            return
        print(f'{out_path}: {len(data):,} bytes')

    run_big_stack(body)
    return rc[0]


def main(argv):
    global HOST, LIB_DIRS
    LIB_DIRS = []
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    while len(argv) >= 3 and argv[1] in ('--host-list', '--lib-dir'):
        if argv[1] == '--host-list':
            try:
                HOST = ListHost.from_file(argv[2])
            except (OSError, ValueError) as e:
                print(f'cannot read host list {argv[2]}: {e}', file=sys.stderr)
                return 2
        elif argv[1] == '--lib-dir':
            LIB_DIRS.append(argv[2])
        argv = argv[:1] + argv[3:]
    if len(argv) >= 3 and argv[1] == '--list':
        return listing(argv[2])
    if len(argv) >= 4 and argv[1] == '--save':
        return save(argv[2], argv[3])
    if len(argv) < 2:
        print(__doc__)
        return 2
    res = sofiavm.run_file(argv[1], host=host(), lib_dirs=LIB_DIRS)  # a console host registers input (명세 10.2)
    for w in res.warnings:
        print('warning:', w, file=sys.stderr)
    for e in res.errors:
        print(e, file=sys.stderr)
    return 0 if res.stage == 'ok' else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv))
