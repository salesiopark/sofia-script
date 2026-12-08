"""Run a SofiaScript program:  python run.py path/to/main.sf"""

import io
import os
import sys

# this folder first, whatever Python was started with (an embedded Python does not add the script's folder)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sofia import run_file                    # noqa: E402
from sofia.console import ConsoleHost         # noqa: E402


def main(argv):
    if len(argv) != 2:
        print('usage: python run.py main.sf', file=sys.stderr)
        return 2
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    res = run_file(argv[1], host=ConsoleHost())      # a console host registers input (명세 10.2)
    for w in res.warnings:
        print('warning: ' + w, file=sys.stderr)
    for e in res.errors:
        print(e, file=sys.stderr)
    return 0 if res.stage == 'ok' else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv))
