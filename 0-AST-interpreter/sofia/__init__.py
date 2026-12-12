"""SofiaScript reference interpreter (AST walking). See ../README.md."""

import os
import sys
import threading

from .errors import CompileErrors, SofiaError, OVERFLOW
from .interp import Interpreter


class Result:
    def __init__(self):
        self.stage = 'ok'          # ok / compile / runtime
        self.errors = []           # message strings
        self.warnings = []


def run_file(path, out=None, err=None, host=None):
    """Run a Sofia program. Returns a Result. Output goes to `out` (default stdout).

    `host`: an object with `setup(interp)` (register host names before compiling) and
    `run(interp)` (drive callbacks after the start file ran, like a game loop).
    """
    root, rel = start_file(path)
    res = Result()
    interp = Interpreter(root, out=out, err=err)
    if host is not None:
        host.setup(interp)

    def body():
        try:
            interp.run_main(rel)
            if host is not None:
                host.run(interp)
        except CompileErrors as e:
            res.stage = 'compile'
            res.errors = [str(x) for x in e.errors]
        except SofiaError as e:
            res.stage = 'runtime'
            res.errors = [e.msg]
        except RecursionError:
            res.stage = 'runtime'
            res.errors = [interp.where() + OVERFLOW]
        res.warnings = [str(w) for w in interp.warnings]

    run_big_stack(body)
    return res


def disk_name(folder, name, cache=None):
    """The entry of `folder` spelled like `name` with its case on disk, or None. On a case-blind file
    system (Windows) os.path.exists('Main.sf') is true for main.sf; Sofia goes by the exact spelling
    (명세 7.3), so a program found on Windows is found on Linux and Android too."""
    if cache is None or folder not in cache:
        try:
            entries = os.listdir(folder or '.')
        except OSError:
            return None
        if cache is None:
            if name in entries:
                return name
            low = name.lower()
            return next((e for e in entries if e.lower() == low), None)
        folded = {}
        for entry in entries:
            folded.setdefault(entry.lower(), entry)
        cache[folder] = set(entries), folded
    exact, folded = cache[folder]
    if name in exact:
        return name
    return folded.get(name.lower())


def start_file(path):
    """(project folder, start file relative to it with its case on disk, '/'-separated)."""
    root = project_root(path)
    rel = os.path.relpath(os.path.abspath(path), root).replace(os.sep, '/')
    parts, d = [], root
    for p in rel.split('/'):
        real = disk_name(d, p) if p not in ('.', '..') else None
        p = real or p
        parts.append(p)
        d = os.path.join(d, p)
    return root, '/'.join(parts)


def project_root(path):
    """Project folder (명세 7.3): the nearest folder holding main.sf (spelled exactly so), going up from
    the start file's folder; the start file's folder when there is none."""
    start = os.path.dirname(os.path.abspath(path))
    d = start
    while True:
        if disk_name(d, 'main.sf') == 'main.sf' and os.path.isfile(os.path.join(d, 'main.sf')):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            return start
        d = parent


_stack_lock = threading.Lock()
_stack_users = 0
_saved_limit = None


def run_big_stack(fn):
    global _stack_users, _saved_limit
    box = {}

    def target():
        try:
            fn()
        except BaseException as e:      # pragma: no cover - re-raised below
            box['exc'] = e

    # Both settings are shared. Only thread creation needs the larger stack size.
    # Keep the recursion limit until the last overlapping or nested run finishes.
    with _stack_lock:
        if not _stack_users:
            _saved_limit = sys.getrecursionlimit()
            sys.setrecursionlimit(max(200000, _saved_limit))
        _stack_users += 1
    try:
        t = threading.Thread(target=target)
        with _stack_lock:
            old_size = threading.stack_size()
            try:
                threading.stack_size(256 * 1024 * 1024 - 4096)
                t.start()
            finally:
                threading.stack_size(old_size)
        t.join()
    finally:
        with _stack_lock:
            _stack_users -= 1
            if not _stack_users:
                sys.setrecursionlimit(_saved_limit)
    if 'exc' in box:
        raise box['exc']
