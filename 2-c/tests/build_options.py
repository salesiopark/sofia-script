"""Builds with options (sfconf.h): the standard modules a file imports left out (SF_NO_OS, SF_NO_JSON, SF_NO_FILE).

    python tests/build_options.py NORMAL_EXE NO_OS_EXE NO_JSON_EXE NO_BOTH_EXE NO_FILE_EXE

The last four are built with -DSF_NO_OS=1, -DSF_NO_JSON=1, both, and -DSF_NO_FILE=1. A program runs the same in every build
unless it uses a name of a module the build left out: then that build refuses it when it is loaded, with the
message of a missing host module (바이트코드.md 10장, 명세 7.3). An import whose names are never used leaves
nothing in the .sfc file and runs everywhere. math.random works without os (no clock: SF_SEED).
"""

import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
START = os.getcwd()                                     # (the imports below may change it)
sys.path.insert(0, HERE)
import sfc_diff as D                                    # noqa: E402,F401  (the paths of the reference)
import sfc_tests                                        # noqa: E402

PROGRAMS = [                    # (name, program, the modules it uses)
    ('neither module', "let l = {3, 1, 2}\nl:sort()\nprint(l, math.floor(2.5), ('a'):upper())", ()),
    ('import os', "import os\nprint(type(os.time()), os.date('%Y', 0) ~= nil)", ('os',)),
    ('import os (time)', "import os (time)\nprint(type(time()))", ('os',)),
    ('import os as o', "import os as o\nprint(type(o.clock()), type(o.monotonic()))", ('os',)),
    ('import json', "import json\nprint(json.encode({1, 2}))", ('json',)),
    ('import json (decode)', "import json (decode)\nprint(decode('[1, 2]'))", ('json',)),
    ('both imported, neither used', "import os\nimport json\nprint(7)", ()),
    ('import file', "import file\nprint(file.exists('nothing.txt'))", ('file',)),
    ('import file, not used', "import file\nimport bit\nprint(bit.band(6, 3))", ()),
    ('math.random with a seed', "math.randomSeed(3)\nprint(math.random(1, 100), math.random(1, 100), math.random())", ()),
    ('math.random without a seed', "let x = math.random()\nprint(x >= 0 and x < 1, ({1, 2, 3}):pick() > 0)", ()),
]
BUILDS = [('os', ('os',)), ('json', ('json',)), ('os and json', ('os', 'json')), ('file', ('file',))]


def run(exe, path):
    r = subprocess.run([exe, '--host', 'none', path], capture_output=True)
    return r.returncode, r.stdout.decode('utf-8', 'surrogateescape'), r.stderr.decode('utf-8', 'surrogateescape').strip()


def main(argv):
    normal, *lean = (os.path.join(START, a) for a in argv[:5])
    tmp = tempfile.mkdtemp()
    ok = total = 0
    for name, src, uses in PROGRAMS:
        p = os.path.join(tmp, 'p.sfc')
        with open(p, 'wb') as f:
            f.write(sfc_tests.compile_bytes({'main.sf': src}))
        n = run(normal, p)
        for exe, (without, left) in zip(lean, BUILDS):
            g = run(exe, p)
            missing = [m for m in uses if m in left]
            if missing:
                want = f"bytecode file needs module '{missing[0]}', which this host does not provide"
                good = n[0] == 0 and g[0] == 1 and g[2] == want and g[1] == ''
            else:
                good = n[0] == 0 and g == n
            total += 1
            ok += good
            if not good:
                print(f'  DIFF {name}, without {without}: normal {n!r}, this build {g!r}')
        os.remove(p)
    os.rmdir(tmp)
    print(f'os·json·file을 뺀 빌드(SF_NO_OS, SF_NO_JSON, 둘 다, SF_NO_FILE): {ok}/{total} (뺀 모듈의 이름을 쓰는 프로그램만 읽을 때 '
          f'거부, 나머지는 같은 출력)')
    return 0 if ok == total else 1


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main(sys.argv[1:]))
