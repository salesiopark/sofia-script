"""Run a SofiaScript program: the one command of a release (sofia.cmd calls this with the Python beside it).

    sofia main.sf                  compile to <project>/build/<name>.sfc and run it on the C VM
    sofia prog.sfc                 run a compiled file on the C VM
    sofia --ast main.sf            run on the reference interpreter (0-AST-interpreter)
    sofia --bytecode main.sf       run on the Python bytecode VM (1-bytecode)
    sofia --save prog.sfc main.sf  compile only
    sofia --version

A run on the C VM is what the IDE does with Ctrl+F5: the compiler (1-bytecode/run.py --save) writes the .sfc
into the project's build/ folder, then 2-c/build/sofia.exe runs it with the project folder as its current folder.
Exit code: the program's (0 when it ends well), 2 for a wrong command line.
"""

import os
import subprocess
import sys

VERSION = '1.0.1'
HERE = os.path.dirname(os.path.abspath(__file__))
AST = os.path.join(HERE, '0-AST-interpreter', 'run.py')
BYTECODE = os.path.join(HERE, '1-bytecode', 'run.py')
CVM = os.path.join(HERE, '2-c', 'build', 'sofia.exe' if os.name == 'nt' else 'sofia')
sys.path.insert(0, os.path.join(HERE, '0-AST-interpreter'))


def usage(out=sys.stderr):
    commands = __doc__.split('\n\n')[1]                 # the block of commands in the docstring above
    print('SofiaScript ' + VERSION + '\n\nusage:\n' + commands, file=out)


def py(script, *args, cwd=None, quiet=False):
    """quiet: drop what the step writes to stdout (the compiler's 'prog.sfc: N bytes'); warnings and errors
    go to stderr and are shown, as in the IDE."""
    env = dict(os.environ, PYTHONIOENCODING='utf-8', PYTHONUTF8='1')
    return subprocess.call([sys.executable, script, *args], cwd=cwd, env=env,
                           stdout=subprocess.DEVNULL if quiet else None)


def sfc_path(file, root):
    """A nested file builds into build/game.battle.sfc; a library run alone builds into
    the outer project's build/ as lib.<name>.<module>.sfc."""
    # Reserve dots for directory boundaries. A literal game.battle.sf must
    # not collide with game/battle.sf, nor with a literal game%2Ebattle.sf.
    def component(s):
        return s.replace('%', '%25').replace('.', '%2E')

    rel = os.path.relpath(file, root)
    stem = rel[:-3] if rel.endswith('.sf') else rel
    name = '.'.join(component(part) for part in stem.split(os.sep))
    out = os.path.join(root, 'build')
    lib = os.path.dirname(root)
    outer = os.path.dirname(lib)
    if os.path.basename(lib) == 'lib' and outer != lib and os.path.isfile(os.path.join(outer, 'main.sf')):
        out = os.path.join(outer, 'build')
        name = 'lib.' + component(os.path.basename(root)) + '.' + name
    os.makedirs(out, exist_ok=True)
    return os.path.join(out, name + '.sfc')


class Utf8Console:
    """sofia.exe writes the program's UTF-8 bytes as they are: a Windows console shows them only while its code
    page is UTF-8. Set it for the run and put the old one back."""

    def __enter__(self):
        self.old = None
        if os.name == 'nt':
            try:
                import ctypes
                k = ctypes.windll.kernel32
                self.old = (k.GetConsoleOutputCP(), k.GetConsoleCP())
                if self.old[0]:                       # 0: no console (a pipe); nothing to do
                    k.SetConsoleOutputCP(65001)
                    k.SetConsoleCP(65001)
            except Exception:
                self.old = None
        return self

    def __exit__(self, *exc):
        if self.old and self.old[0]:
            import ctypes
            ctypes.windll.kernel32.SetConsoleOutputCP(self.old[0])
            ctypes.windll.kernel32.SetConsoleCP(self.old[1])


def run_c(sfc, cwd):
    if not os.path.isfile(CVM):
        print(f'the C VM is not built ({CVM}): run python 2-c/build.py, or use sofia --ast main.sf', file=sys.stderr)
        return 1
    with Utf8Console():
        return subprocess.call([CVM, os.path.relpath(sfc, cwd)], cwd=cwd)


def main(argv):
    if len(argv) == 1 and argv[0] in ('--version', '-V'):
        print('SofiaScript ' + VERSION)
        return 0
    if len(argv) == 1 and argv[0] in ('--help', '-h'):
        usage(sys.stdout)
        return 0
    if not ((len(argv) == 1 and not argv[0].startswith('-'))
            or (len(argv) == 2 and argv[0] in ('--ast', '--bytecode'))
            or (len(argv) == 3 and argv[0] == '--save')):
        usage()
        return 2
    target = os.path.abspath(argv[-1])
    if not os.path.isfile(target):
        print(f'no such file: {argv[-1]}', file=sys.stderr)
        return 2
    if argv[0] == '--ast':
        return py(AST, target)
    if argv[0] == '--bytecode':
        return py(BYTECODE, target)
    if argv[0] == '--save':
        return py(BYTECODE, '--save', argv[1], target)
    if target.lower().endswith('.sfc'):
        return run_c(target, os.path.dirname(target))
    from sofia import start_file
    root, rel = start_file(target)
    try:
        sfc = sfc_path(os.path.join(root, rel), root)
    except OSError as e:
        print(f'cannot prepare build folder: {e}', file=sys.stderr)
        return 1
    code = py(BYTECODE, '--save', sfc, target, cwd=root, quiet=True)
    if code != 0:
        return code
    return run_c(sfc, root)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
