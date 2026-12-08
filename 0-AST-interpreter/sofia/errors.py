"""Error types."""

# 명세 5.5: the call depth limit, and the host's own stack running out (Python's RecursionError)
OVERFLOW = 'stack overflow; check for recursion that never stops'


class CompileError(Exception):
    """A compile-time error (언어명세 8.2). Collected by the checker."""

    def __init__(self, file, line, msg):
        super().__init__(f'{file}:{line}: {msg}')
        self.file = file
        self.line = line
        self.msg = msg


class CompileErrors(Exception):
    def __init__(self, errors, warnings=()):
        super().__init__('\n'.join(str(e) for e in errors))
        self.errors = list(errors)
        self.warnings = list(warnings)


class SofiaError(Exception):
    """A runtime error. `msg` already carries the 'file:line: ' prefix when it has one."""

    def __init__(self, msg, traceback=None):
        super().__init__(msg)
        self.msg = msg
        self.traceback = traceback
