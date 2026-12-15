"""SofiaScript bytecode prototype (바이트코드.md 4단계). See ../README.md.

The front end, values and standard library are the reference interpreter's (../../0-AST-interpreter/sofia).
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
AST_DIR = os.path.normpath(os.path.join(HERE, '..', '..', '0-AST-interpreter'))
if AST_DIR not in sys.path:
    sys.path.insert(0, AST_DIR)

from sofia import Result, project_root, start_file, run_big_stack          # noqa: E402
from sofia import run_file as ast_run_file   # noqa: E402  (the reference interpreter, kept before run_tests swaps it)
from sofia.errors import CompileErrors, SofiaError, OVERFLOW               # noqa: E402

from .vm import VM                                               # noqa: E402
from . import sfc                                                # noqa: E402


def run_file(path, out=None, err=None, host=None, lib_dirs=None):
    """Same contract as sofia.run_file, executed as bytecode."""
    path = os.fspath(path)
    root, rel = start_file(path)
    res = Result()
    vm = VM(root, out=out, err=err, lib_dirs=lib_dirs)
    res.vm = vm
    if host is not None:
        host.setup(vm)

    def body():
        try:
            if path.lower().endswith('.sfc'):
                try:
                    with open(path, 'rb') as fh:
                        data = fh.read()
                except OSError as e:
                    res.stage = 'load'
                    res.errors = [f'{rel}: cannot open bytecode file: {e.strerror}']
                    return
                vm.run_sfc(data)
            else:
                vm.run_main(rel)
            if host is not None:
                host.run(vm)
        except sfc.BytecodeError as e:
            res.stage = 'load'
            res.errors = [str(e)]
        except CompileErrors as e:
            res.stage = 'compile'
            res.errors = [str(x) for x in e.errors]
        except SofiaError as e:
            res.stage = 'runtime'
            res.errors = [e.msg]
        except RecursionError:
            res.stage = 'runtime'
            res.errors = [vm.where() + OVERFLOW]
        res.warnings = [str(w) for w in vm.warnings]

    run_big_stack(body)
    return res
