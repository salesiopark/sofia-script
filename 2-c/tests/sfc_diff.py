"""7.2: the C reader and verifier against the reference (1-bytecode/sofiavm/sfc.py, verify.py).

    python tests/sfc_diff.py            # corpus, header and host, damaged files (2,000 + 2,000)
    python tests/sfc_diff.py --fuzz N   # N damaged files of each kind
    python tests/sfc_diff.py -v         # show the first differences in full
    python tests/sfc_diff.py --exe build/sofia_stress.exe   # another build of the tool
    python tests/sfc_diff.py --small    # leave out corpus files over 64KB

1. 모음: every program the test suites run (examples + 부록 A, spec 부록 A, 8장, regression, limits, saved runs)
   is recorded as the .sfc bytes the VM loaded. Programs built for the console host or for no host are
   read by both; what each made of the file (`sofia --dump`) and the verifier's counts (functions,
   instructions, stored states) must be the same. Programs for the test host (FakeHost) wait for 7.4.
2. 머리와 호스트: a wrong magic, format, number format, flags, size, and a file for another host.
3. 깨뜨린 파일: seeded random damage (sfc_tests.mutate: bytes, words, cuts, insertions; word_damage: one
   instruction word). Both must refuse a file with the same message, or both accept it and read it the same.
"""

import hashlib
import io
import os
import pickle
import random
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, '..'))
BC = os.path.normpath(os.path.join(ROOT, '..', '1-bytecode'))
sys.path.insert(0, HERE)
sys.path.insert(0, BC)
import sofiavm                                          # noqa: E402  (puts 0-AST-interpreter on sys.path)
import sofia                                            # noqa: E402
from sofia import ast as A                              # noqa: E402
from sofia.values import type_name, Builtin             # noqa: E402
from sofia.console import ConsoleHost                   # noqa: E402
from sofiavm import sfc                                 # noqa: E402
from sofiavm import verify as V                         # noqa: E402
from sofiavm.vm import VM                               # noqa: E402

EXE = os.path.join(ROOT, 'build', 'sofia' + ('.exe' if os.name == 'nt' else ''))
CONSOLE = ('func input |s',)
# hosts: (console host, extra host functions). The C tool registers the functions in reverse order: the
# host API hash must not depend on the order.
HOSTS = {'none': (False, []), 'console': (True, []),
         'add': (False, [('add', 'nn')]), 'add+greet': (False, [('add', 'nn'), ('greet', 's|i')])}


def test_hosts():
    """The reference's test hosts by the C tool's --host names (tools/hosts.c ports them, 7.4)."""
    sys.path.insert(0, os.path.normpath(os.path.join(ROOT, '..', '0-AST-interpreter')))
    import spec_tests
    import regression_tests
    import api_host
    from fake_host import FakeHost
    return {'fake': FakeHost, 'native': spec_tests.NativeHost, 'physics': spec_tests.ModuleHost,
            'regress': regression_tests.NativeHost, 'api': api_host.ApiHost}


def host_list_cases():
    """(host, program) for the host registration list file test: each test host's program compiled with the
    stand-ins read from the C host's list (1-bytecode/sofiavm/hostlist.py) must be the same bytes as with
    the reference's host (8.6)."""
    sys.path.insert(0, os.path.normpath(os.path.join(ROOT, '..', '0-AST-interpreter')))
    import spec_tests
    import api_host
    native, _ = spec_tests.native_example()
    text = open(spec_tests.SPEC, encoding='utf-8').read().replace('\r\n', '\n')
    sec = text[text.index('## 10. 호스트 연결'):text.index('### 10.1')]
    fake = sec[sec.index('```lua') + 6:]
    fake = fake[:fake.index('```')].strip('\n')
    return [('console', "let a = input('?')\nprint(a)"), ('fake', fake), ('native', native),
            ('physics', 'import physics\nprint(physics.gravity, physics.step())'),
            ('regress', 'print(asInt(-7), nothing())'), ('api', api_host.API_PROGRAM.strip())]


def host_list_test(tmp):
    """The C test hosts' list files: the same lines as the reference's hosts, and programs compiled from them
    the same bytes. (same, total)"""
    import sfc_tests
    from sofiavm.hostlist import ListHost
    hosts = dict(test_hosts(), console=ConsoleHost)
    ok = total = 0
    for name, src in host_list_cases():
        total += 1
        p = os.path.join(tmp, f'list-{name}.txt')
        r = subprocess.run([EXE, '--host', name, '--hostlist', p], capture_output=True)
        if r.returncode != 0:
            print(f'  host list {name}: exit {r.returncode} {r.stderr.decode(errors="replace")}')
            continue
        text = open(p, encoding='utf-8', newline='').read()
        os.remove(p)
        vm = VM('.', out=io.StringIO())
        hosts[name]().setup(vm)
        want = ''.join(line + '\n' for line in sorted(vm.host_api))
        a = sfc_tests.compile_bytes({'main.sf': src}, host=hosts[name]())
        b = sfc_tests.compile_bytes({'main.sf': src}, host=ListHost(text))
        if text == want and a == b:
            ok += 1
        else:
            print(f'  host list {name}: lines {"same" if text == want else "differ"}, program {"same" if a == b else "differs"}')
    return ok, total


API_HOSTS = {}                  # the sorted host API lines -> a test host's name


def host_of_api(api):
    if not API_HOSTS:
        for name, make in test_hosts().items():
            vm = VM('.', out=io.StringIO())
            make().setup(vm)
            API_HOSTS[tuple(sorted(vm.host_api))] = name
    return API_HOSTS.get(api, 'other')


# ---------------------------------------------------------------- the reference side

def esc(s):
    if s is None:
        return '-'
    out = ['"']
    for b in s.encode('utf-8'):
        if b == 0x5C:
            out.append('\\\\')
        elif b == 0x22:
            out.append('\\"')
        elif 0x20 <= b < 0x7F:
            out.append(chr(b))
        else:
            out.append('\\x%02x' % b)
    out.append('"')
    return ''.join(out)


def ref(n):
    if n is None:
        return '-'
    if isinstance(n, A.Name):
        return f'name:{esc(n.name)}:{esc(n._text)}'
    if isinstance(n, A.Field):
        return f'field:{esc(n.name)}:{esc(n._text)}'
    return f'expr:{esc(n._text)}'


def dump_proto(out, p, depth):
    flags = int(p.rest) | int(p.is_method) << 1 | int(p.hidden) << 2
    out.append(f'proto {depth} {esc(p.display)} name={esc(p.name)} line={p.line} nparams={p.nparams} '
               f'flags={flags} nregs={p.nregs}')
    out.append('code' + ''.join(f' {w:08x}' for w in p.words))
    out.append('lines' + ''.join(f' {x}' for x in p.lines))
    for k in p.consts:
        if isinstance(k, str):
            out.append(f'const str {esc(k)}')
        else:
            out.append('const num %016x' % struct.unpack('<Q', struct.pack('<d', k))[0])
    for f in p.fields:
        out.append(f'field {esc(f)}')
    for kind, k, name in p.upvals:
        out.append(f'upval {kind} {k} {esc(name)}')
    for c in p.classes:
        out.append(f'class {esc(c.name)} line={c.node.line} parent={int(c.has_parent)}')
        for name, d in c.fields:
            out.append(f'cfield {esc(name)} {int(d)}')
        for name, pi in c.methods:
            out.append(f'method {esc(name)} {pi}')
        for pi in c.default_protos:
            out.append(f'default {pi}')
    for pc, d in enumerate(p.diag):
        node = d.node
        if (node.line != p.lines[pc] or node.obj is not None or d.fnode is not None or d.name is not None
                or d.recv is not None or d.cls):
            out.append(f'diag {pc} line={node.line} subject={ref(node.obj)} func={ref(d.fnode)} '
                       f'name={esc(d.name)} recv={esc(d.recv)} cls={int(bool(d.cls))}')
    for c in p.protos:
        dump_proto(out, c, depth + 1)


def showvalue(v):
    if isinstance(v, float):
        return 'num:%016x' % struct.unpack('<Q', struct.pack('<d', v))[0]
    if isinstance(v, Builtin):
        return 'func:' + esc(v.display)
    return type_name(v)


def dump(mods):
    out = []
    idx = {id(m): k for k, m in enumerate(mods)}
    for k, m in enumerate(mods):
        out.append(f'module {k} name={esc(m.name)} file={esc(m.file)} main={m.main_slot}')
        out.append('slots' + ''.join(' ' + esc(s) for s in m.slot_names))
        out.append('deps' + ''.join(f' {idx[id(d)]}' for d in m.deps))
        for e in m.imports:
            if e.module.is_builtin:
                out.append(f'import host={esc(e.module.name)} key={esc(e.key)} label={esc(e.label)} '
                           f'value={showvalue(e.module.builtin_names[e.key])}')
            else:
                out.append(f'import mod={idx[id(e.module)]} slot={e.key} label={esc(e.label)}')
        for s, v in zip(m.symbols, m.symvals):
            out.append(f'symbol {esc(s)} {showvalue(v)}')
        dump_proto(out, m.proto, 0)
    return '\n'.join(out) + '\n'


VMS = {}
LAST = []                       # the reference's verify lines of the last compare()


def ref_vm(host):
    if host not in VMS:
        vm = VM('.', out=io.StringIO())
        if host in HOSTS:
            console, funcs = HOSTS[host]
            if console:
                ConsoleHost().setup(vm)
            for name, sig in funcs:
                vm.register_func(name, lambda *a: None, sig)
        else:
            test_hosts()[host]().setup(vm)
        VMS[host] = vm
    return VMS[host]


def ref_load(data, host):
    """(verify line, dump or None) as the C tool prints them."""
    keys = ('functions', 'instructions', 'stored states')
    before = [V.STATS[k] for k in keys]
    try:
        mods = sfc.load(ref_vm(host), data)
    except sfc.BytecodeError as e:
        return 'error ' + esc(str(e)), None
    except Exception as e:      # noqa: BLE001  (a fault of the reference: shown as a difference)
        return f'reference failed: {e!r}', None
    f, i, s = (V.STATS[k] - b for k, b in zip(keys, before))
    return f'ok {f} {i} {s}', dump(mods)


# ---------------------------------------------------------------- the C side

def host_args(host):
    if host not in HOSTS:
        return ['--host', host]                     # a test host of tools/hosts.c
    console, funcs = HOSTS[host]
    args = ['--host', 'console' if console else 'none']
    for name, sig in reversed(funcs):
        args += ['--func', name, sig]
    return args


def c_run(mode, host, paths, extra=()):
    """(output of `sofia HOST-ARGS --MODE @list` split per file, exit code)."""
    fd, lst = tempfile.mkstemp(suffix='.txt')
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        f.write('\n'.join(paths) + '\n')
    try:
        r = subprocess.run([EXE] + host_args(host) + list(extra) + ['--' + mode, '@' + lst], capture_output=True)
    finally:
        os.remove(lst)
    text = r.stdout.decode('ascii').replace('\r\n', '\n')
    if r.returncode not in (0, 1) or r.stderr:
        raise SystemExit(f'sofia {mode}: exit {r.returncode} {r.stderr.decode(errors="replace")}')
    if mode == 'verify':
        lines = text.splitlines()
        if len(lines) != len(paths):
            raise SystemExit(f'sofia verify: {len(lines)} lines for {len(paths)} files')
        return lines, r.returncode
    out = []                                        # a header is a whole line naming the next file
    k = -1
    for line in text.split('\n')[:-1]:
        if k + 1 < len(paths) and line == '=== ' + paths[k + 1]:
            k += 1
            out.append([])
        elif k < 0:
            raise SystemExit(f'sofia dump: output before the first header: {line[:80]}')
        else:
            out[k].append(line + '\n')
    if len(out) != len(paths):
        raise SystemExit(f'sofia dump: {len(out)} headers for {len(paths)} files')
    return [''.join(x) for x in out], r.returncode


def compare(label, items, host, verbose, tmp):
    """items: [(key, bytes)]. Both sides read every file; returns (same, total)."""
    paths = []
    for k, (key, data) in enumerate(items):
        p = os.path.join(tmp, f'{label}-{k}.sfc')
        with open(p, 'wb') as f:
            f.write(data)
        paths.append(p)
    c_lines, rc = c_run('verify', host, paths)
    ref = [ref_load(data, host) for _, data in items]
    LAST.clear()
    LAST.extend(line for line, _ in ref)
    accepted = [k for k, (line, _) in enumerate(ref) if line.startswith('ok')]
    want_rc = 0 if len(accepted) == len(items) else 1
    if rc != want_rc:
        print(f'  DIFF {label}: exit code {rc}, want {want_rc}')
    c_dumps = {}
    if accepted:
        dumps, drc = c_run('dump', host, [paths[k] for k in accepted])
        c_dumps = dict(zip(accepted, dumps))
        if drc != 0:
            print(f'  DIFF {label}: dump exit code {drc}, want 0')
            rc = -1
    same = 0
    shown = 0
    for k, ((key, _), (line, d)) in enumerate(zip(items, ref)):
        ok = c_lines[k] == line and (d is None or c_dumps[k] == d)
        same += ok
        if not ok and shown < (10 if verbose else 3):
            shown += 1
            print(f'  DIFF {label} {key}')
            print(f'     ref: {line}')
            print(f'     C  : {c_lines[k]}')
            if d is not None and c_dumps.get(k) != d:
                a, b = d.splitlines(), c_dumps.get(k, '').splitlines()
                for n, (x, y) in enumerate(zip(a, b)):
                    if x != y:
                        print(f'     dump line {n + 1}:\n       ref {x[:200]}\n       C   {y[:200]}')
                        break
                else:
                    print(f'     dump lengths {len(a)} / {len(b)}')
    for p in paths:
        os.remove(p)
    if rc != want_rc:
        same = min(same, len(items) - 1)
    return same, len(items)


# ---------------------------------------------------------------- the corpus

DATA_FILES = {}        # .sfc bytes -> {path: bytes}: the project's other files when it ran (file module, here)


def data_files(root):
    """The files next to a program that are not source or bytecode (a test's data.txt), when few and small."""
    out, total = {}, 0
    if not root or os.path.abspath(root) == os.path.abspath('.'):
        return out
    for d, dirs, names in os.walk(root):
        dirs[:] = [x for x in dirs if x not in ('build', '__pycache__')]
        for n in names:
            if n.endswith(('.sf', '.sfc', '.py', '.pyc')):
                continue
            full = os.path.join(d, n)
            total += os.path.getsize(full)
            if len(out) >= 50 or total > 1 << 20:
                return {}
            with open(full, 'rb') as f:
                out[os.path.relpath(full, root).replace(os.sep, '/')] = f.read()
    return out


def corpus_fingerprint():
    """SHA-256 of Python major.minor, 2-c/tests/*.py, compiler/interpreter sources, examples, and spec."""
    core = os.path.normpath(os.path.join(ROOT, '..'))
    h = hashlib.sha256(f'sofia-corpus-v2\0{sys.version_info[0]}.{sys.version_info[1]}\0'.encode('ascii'))
    tests_dir = os.path.dirname(os.path.abspath(__file__))
    files = [os.path.join(core, '언어명세.md')]
    for n in sorted(os.listdir(tests_dir)):
        if n.endswith('.py'):
            p = os.path.join(tests_dir, n)
            if os.path.isfile(p):
                files.append(p)
    for sub, exts in (('0-AST-interpreter', ('.py',)), ('1-bytecode', ('.py',)), ('예제', ('.md',))):
        base = os.path.join(core, sub)
        for d, dirs, names in os.walk(base):
            dirs[:] = sorted(x for x in dirs if x not in ('__pycache__', 'build'))
            for n in sorted(names):
                if n.endswith(exts):
                    files.append(os.path.join(d, n))
    for p in sorted(set(files)):
        if os.path.isfile(p):
            rel = os.path.relpath(p, core).replace(os.sep, '/').encode('utf-8')
            h.update(rel + b'\0')
            with open(p, 'rb') as f:
                h.update(f.read())
            h.update(b'\0')
    return h.hexdigest()


def collect():
    """Every .sfc the suites run, with the host it was built for (and its data files in DATA_FILES)."""
    cache_path = os.path.join(ROOT, 'build', 'corpus_cache.pkl')
    fp = corpus_fingerprint()
    if os.path.isfile(cache_path):
        try:
            with open(cache_path, 'rb') as f:
                saved_fp, cached_seen, cached_files = pickle.load(f)
            if saved_fp == fp:
                DATA_FILES.update(cached_files)
                return dict(cached_seen)
        except Exception:      # noqa: BLE001
            pass
    seen = {}
    real = VM.run_sfc

    def recording(self, data):
        api = tuple(sorted(self.host_api))
        host = 'none' if not api else 'console' if api == CONSOLE else host_of_api(api)
        if bytes(data) not in seen:
            files = data_files(getattr(self, 'root', None))
            if files:
                DATA_FILES[bytes(data)] = files
        seen.setdefault(bytes(data), host)
        return real(self, data)

    VM.run_sfc = recording
    sofia.run_file = sofiavm.run_file
    import run_examples
    import spec_tests
    import regression_tests
    import limit_tests
    import sfc_tests
    for m in (run_examples, spec_tests, regression_tests):
        m.run_file = sofiavm.run_file           # they took run_file when imported (whichever came first)
    saved = sys.stdout
    sys.stdout = io.StringIO()
    try:
        run_examples.main(['--appendix'])
        for test in (spec_tests.test_appendix, spec_tests.test_chapter8, spec_tests.test_host):
            test(False)
        regression_tests.main([])
        limit_tests.main([])                        # the largest functions (바이트코드.md 6.5)
        for name, src, _ in sfc_tests.SAVED_RUNS:
            sfc_tests.run_sfc_alone(sfc_tests.compile_bytes({'main.sf': src}))
    finally:
        sys.stdout = saved
        VM.run_sfc = real
    try:
        os.makedirs(os.path.dirname(cache_path), exist_ok=True)
        tmp_path = f'{cache_path}.{os.getpid()}.tmp'
        with open(tmp_path, 'wb') as f:
            pickle.dump((fp, seen, {k: DATA_FILES[k] for k in seen if k in DATA_FILES}), f, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(tmp_path, cache_path)
    except OSError:
        pass
    return seen


class FuncHost:
    def __init__(self, funcs):
        self.funcs = funcs

    def setup(self, vm):
        for name, sig in self.funcs:
            vm.register_func(name, lambda *a: None, sig)


def raw_chain(n, cycle):
    """A program of n modules, each importing the next (the last one the first when cycle), each body a
    single RETURN: built byte by byte (5장)."""
    strings, index = [], {}

    def s(x):
        if x not in index:
            index[x] = len(strings)
            strings.append(x)
        return index[x]
    body = bytearray()

    def u32(*vs):
        for v in vs:
            body.extend(struct.pack('<I', v))
    u32(n)
    for k in range(n):
        u32(s(f'm{k}'), s(f'm{k}.sf'), 0)
        body.extend(struct.pack('<i', -1))
        deps = [k + 1] if k + 1 < n else ([0] if cycle else [])
        u32(len(deps), *deps)
        u32(0, 0)                                   # imports, symbols
        u32(0xFFFFFFFF, s('<main>'), 1)             # name, display, line
        body.extend(bytes([0, 0, 1, 0]))            # nparams, flags, nregs, reserved
        u32(1, 0x00010037)                          # RETURN A=0 B=1
        u32(1, 1)                                   # line table: one anchor
        body.extend(bytes(4))                       # the delta and padding
        u32(0, 0, 0, 0, 0, 0, 0)                    # escapes, consts, fields, upvals, protos, classes, diag
    table = bytearray()
    for x in strings:
        raw = x.encode('utf-8')
        table += struct.pack('<I', len(raw)) + raw
        while len(table) % 4:
            table.append(0)
    size = sfc.HEADER.size + len(table) + len(body)
    return sfc.HEADER.pack(sfc.MAGIC, sfc.VERSION, 1, 0, 0, size, len(strings)) + bytes(table) + bytes(body)


def header_cases(none_file, console_file):
    def patched(data, off, fmt, v):
        b = bytearray(data)
        struct.pack_into(fmt, b, off, v)
        return bytes(b)
    d = none_file
    import sfc_tests
    h = sfc_tests.compile_bytes({'main.sf': "print(here('a.png'))"})   # 형식 4: here() stands on the module's
    assert h.count(b'main.sf') == 1                                   # file name, which the reader checks
    return [
        ('here, module file ../a.sf', h.replace(b'main.sf', b'../a.sf'), 'none'),
        ('here, module file main.sx', h.replace(b'main.sf', b'main.sx'), 'none'),
        ('here, a good file', h, 'none'),
        ('magic', d[:1] + b'X' + d[2:], 'none'),
        ('short', d[:10], 'none'),
        ('version', patched(d, 4, '<H', 2), 'none'),
        ('number format', patched(d, 6, '<B', 2), 'none'),
        ('flags', patched(d, 7, '<B', 1), 'none'),
        ('size', patched(d, 12, '<I', len(d) + 4), 'none'),
        ('host api', patched(d, 8, '<I', 0x12345678), 'none'),
        ('no-host file, console host', d, 'console'),
        ('console file, no host', console_file, 'none'),
    ]


def write_samples(d):
    """Files for tests/test_load.c (memory running out while reading and running): the 10 largest programs
    of the corpus without a host up to 32KB, 10 damaged files each refused at a different point, and the
    programs vm_diff.py adds (the standard library's own paths: patterns, format, json, sort; agy review)."""
    import sfc_tests
    os.makedirs(d, exist_ok=True)
    seen = collect()
    base = sorted((data for data, host in seen.items() if host == 'none' and len(data) <= 32768), key=len)
    picked = base[-10:]                             # (the limit tests' huge files would take too long)
    rng = random.Random(7)
    msgs = set()
    while len(picked) < 20:
        bad = sfc_tests.mutate(rng, base[rng.randrange(len(base))])
        line = ref_load(bad, 'none')[0]
        kind = line.split(':')[1] if line.count(':') > 1 else line
        if line.startswith('error') and kind not in msgs:
            msgs.add(kind)
            picked.append(bad)
    import vm_diff                                  # (imports this module under its own name)
    for name, src in vm_diff.EXTRA:
        if name not in vm_diff.OOM_SKIP:
            picked.append(sfc_tests.compile_bytes({'main.sf': src.strip()}))
    for old in os.listdir(d):                       # a run with fewer files leaves none behind
        if old.startswith('sample') and old.endswith('.sfc'):
            os.remove(os.path.join(d, old))
    for k, data in enumerate(picked):
        with open(os.path.join(d, f'sample{k:02}.sfc'), 'wb') as f:
            f.write(data)
    pair = os.path.join(d, '..', 'pair')            # two programs for one state (test_load --pair)
    os.makedirs(pair, exist_ok=True)
    progs = {'a.sfc': {'main.sf': 'import helper\nhelper.set(42)\nglobal.cb = func() return helper.value end',
                       'helper.sf': 'let value = 1\nfunc set(v) value = v end'},
             'b.sfc': {'main.sf': 'print(global.cb())'},
             'rseed.sfc': {'main.sf': 'math.randomSeed(42)\nprint(math.random(1, 1000000))'},   # test_load --rng
             'rnext.sfc': {'main.sf': 'print(math.random(1, 1000000))'},
             'rother.sfc': {'main.sf': 'math.randomSeed(7)\nprint(math.random(1, 1000000))'}}
    for name, files in progs.items():
        with open(os.path.join(pair, name), 'wb') as f:
            f.write(sfc_tests.compile_bytes(files))
    for name, src in host_list_cases():                # test_load --hosted HOST FILE (7.4)
        if name in ('fake', 'api'):
            with open(os.path.join(pair, f'hosted-{name}.sfc'), 'wb') as f:
                f.write(sfc_tests.compile_bytes({'main.sf': src}, host=test_hosts()[name]()))
    print(f'{d}: .sfc {len(picked)}개 (그리고 ../pair의 프로그램들)')


def main(argv):
    global EXE
    verbose = '-v' in argv
    if '--exe' in argv:
        EXE = os.path.abspath(argv[argv.index('--exe') + 1])
    if '--samples' in argv:
        write_samples(argv[argv.index('--samples') + 1])
        return 0
    n = 2000
    if '--fuzz' in argv:
        n = int(argv[argv.index('--fuzz') + 1])
    if not os.path.exists(EXE):
        raise SystemExit(f'{EXE} is missing: run python build.py first')
    import sfc_tests
    tmp = tempfile.mkdtemp()
    rc = 0

    seen = collect()
    groups = {'none': [], 'console': [], 'fake': [], 'native': [], 'physics': [], 'regress': []}
    other = 0
    for data, host in seen.items():
        if '--small' in argv and len(data) > 65536:
            continue                                # (the stress build: the limit tests' huge files are slow)
        if host in groups:
            groups[host].append((f'#{len(groups[host])}', data))
        else:
            other += 1
    total_ok = total = 0
    sums = [0, 0, 0]
    for host in groups:
        if not groups[host]:
            continue
        ok, t = compare('corpus-' + host, groups[host], host, verbose, tmp)
        total_ok += ok
        total += t
        for line in LAST:
            if line.startswith('ok'):
                sums = [a + int(b) for a, b in zip(sums, line.split()[1:])]
    hosted = sum(len(groups[h]) for h in groups if h not in ('none', 'console'))
    print(f'모음 (시험들이 실행한 프로그램 {len(seen)}개: 호스트 없음 {len(groups["none"])}개, '
          f'콘솔 {len(groups["console"])}개, 시험 호스트 {hosted}개' + (f', 모르는 호스트 {other}개' if other else '')
          + f'): 같음 {total_ok}/{total}')
    rc |= int(other != 0)
    print(f'  검증한 함수 {sums[0]:,}개, 명령 {sums[1]:,}개, 저장한 상태 {sums[2]:,}개')
    paths = []
    for k, (_, data) in enumerate(groups['none']):
        p = os.path.join(tmp, f'peak-{k}.sfc')
        with open(p, 'wb') as f:
            f.write(data)
        paths.append(p)
    lines, _ = c_run('verify', 'none', paths, ['--peak'])
    peaks = [int(line.rsplit('peak=', 1)[1]) for line in lines if 'peak=' in line]
    big = max(range(len(peaks)), key=lambda k: peaks[k])
    print(f'  C 검증기가 한 번에 쥔 메모리: 가장 많을 때 {peaks[big]:,}바이트 (명령 {lines[big].split()[2]}개인 파일)')
    for p in paths:
        os.remove(p)
    rc |= int(total_ok != total)

    cases = header_cases(groups['none'][0][1], groups['console'][0][1])
    ok = 0
    for name, data, host in cases:
        o, _ = compare('header', [(name, data)], host, verbose, tmp)
        ok += o
    print(f'머리와 호스트: 같음 {ok}/{len(cases)}')
    rc |= int(ok != len(cases))

    items = []                                      # sfc_tests' hand-broken programs, one per verifier rule
    wants = []
    for name, src, edit, want in sfc_tests.rules():
        vm, mod = sfc_tests.compiled(src)
        edit(mod)
        items.append((name, sfc.dump(vm, mod)))
        wants.append(want)
    vm, start = sfc_tests.compiled_program({'main.sf': 'import helper\nprint(helper.x)', 'helper.sf': 'const x = 3'})
    helper = [m for m in sfc.program_modules(start) if m.name == 'helper'][0]
    helper.deps = [start]
    items.append(('module cycle', sfc.dump(vm, start)))
    wants.append('cycle')
    for (name, data), want in zip(items, wants):    # each is refused for its own rule, not just alike
        line = ref_load(data, 'none')[0]
        if not (line.startswith('error') and esc(want)[1:-1] in line):     # the line is escaped (esc)
            print(f'  rule {name}: the reference says {line[:120]}, want ...{want}...')
            rc = 1
    ok, t = compare('rules', items, 'none', verbose, tmp)
    print(f'검증 규칙 (sfc_tests가 규칙마다 손으로 깨뜨린 프로그램, 모듈 순환): 같음 {ok}/{t}')
    rc |= int(ok != t)

    items = [('1,100 modules in a chain', raw_chain(1100, False)),
             ('1,100 modules in a chain, the last importing the first', raw_chain(1100, True))]
    ok, t = compare('chain', items, 'none', verbose, tmp)
    if not (LAST[0].startswith('ok') and 'modules import each other in a cycle' in LAST[1]):
        ok = 0                                  # both refusing the header for another reason is no test
        print(f'  chain: the reference says {LAST[0][:80]} / {LAST[1][:80]}, want ok / a cycle')
    print(f'긴 가져오기 사슬 (재귀 없는 순환 확인): 같음 {ok}/{t}')
    rc |= int(ok != t)

    ok, t = host_list_test(tmp)
    print(f'호스트 등록 목록 파일 (C 시험 호스트가 쓴 목록 = 기준 호스트의 줄, 목록으로 컴파일한 파일 = 기준 호스트로 컴파일한 파일): '
          f'같음 {ok}/{t}')
    rc |= int(ok != t)

    ok = t = 0
    src = {'main.sf': "print(add(1, 2))\nprint(greet('a'))"}
    data = sfc_tests.compile_bytes(src, host=FuncHost(HOSTS['add+greet'][1]))
    for host in ('add+greet', 'add', 'none'):       # the right host (registered in the other order), others
        o, m = compare('funcs', [(f'host {host}', data)], host, verbose, tmp)
        ok += o
        t += m
    print(f'호스트 함수 여럿 (등록 순서와 무관한 판, 기호가 호스트 함수에 묶임): 같음 {ok}/{t}')
    rc |= int(ok != t)

    rng = random.Random(20261129)
    base = [d for _, d in groups['none'] if len(d) <= 32768]    # the limit tests' huge files only slow it down
    bytes_damaged = [(f'mutate#{k}', sfc_tests.mutate(rng, base[k % len(base)])) for k in range(n)]
    comps = []
    for key, files in sfc_tests.fuzz_programs():
        try:
            comps.append((key, sfc_tests.compiled_program(files)))
        except Exception:      # noqa: BLE001  (compile errors: nothing to damage)
            pass
    words_damaged = [(f'word#{k} {comps[k % len(comps)][0]}', sfc_tests.word_damage(rng, *comps[k % len(comps)][1]))
                     for k in range(n)]
    for label, items in (('바이트를 바꾼 파일', bytes_damaged), ('명령 낱말을 바꾼 파일', words_damaged)):
        refused = sum(1 for _, d in items if ref_load(d, 'none')[0].startswith('error'))
        ok, t = compare('damaged', items, 'none', verbose, tmp)
        print(f'{label} {t}개 (기준 구현이 거절 {refused}개, 받아들임 {t - refused}개): 같음 {ok}/{t}')
        rc |= int(ok != t)
    os.rmdir(tmp)
    return rc


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main(sys.argv[1:]))
