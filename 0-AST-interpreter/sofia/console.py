"""Console host: what a terminal runner registers (언어명세 10.2).

    run_file('main.sf', host=ConsoleHost())

`input([prompt])` writes the prompt without a newline, reads one line and returns it without the
line ending, or a nil value (not "no value") at the end of input. It is a host function with the signature '|s' (명세 10.1),
so its arguments are checked like any other host function.
"""

import sys

from .native import HostError, NIL


class ConsoleHost:
    def __init__(self, stdin=None):
        self.stdin = stdin                 # a binary stream; default sys.stdin.buffer

    def setup(self, interp):
        def read_line(prompt):
            if prompt is not None:
                interp.out.write(prompt)
            interp.out.flush()
            stream = self.stdin if self.stdin is not None else sys.stdin.buffer
            line = stream.readline()
            if not line:
                return NIL                 # end of input: a nil value, not "no value"
            try:
                text = line.decode('utf-8')
            except UnicodeDecodeError:
                raise HostError("host function 'input' returned invalid UTF-8")
            if text.endswith('\n'):
                text = text[:-1]
            if text.endswith('\r'):
                text = text[:-1]
            return text

        interp.register_func('input', read_line, '|s')

    def run(self, interp):
        pass
