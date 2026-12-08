"""7.3: the C VM against the reference VM (1-bytecode/sofiavm/vm.py).

    python tests/vm_diff.py           # every program the test suites run, and the programs below
    python tests/vm_diff.py -v        # show the differences
    python tests/vm_diff.py --exe build/sofia_stress.exe --small --slow-ok   # the GC stress build
    python tests/vm_diff.py --fuzz 2000   # also 2,000 + 2,000 damaged files (the ones the reference reads)

Every program the Python test suites load (the same corpus as sfc_diff.py), and the programs in EXTRA,
run from their .sfc file in both VMs with empty standard input. Output and the error message (or none)
must be the same, and the C VM must not be much slower than the reference (more than 2 seconds and 3 times
its time: a cliff like the frame top left high, 바이트코드.md 8.5; not checked with --slow-ok).

7.5 (바이트코드.md 8.7): console programs also run with real input (CONSOLE_EXTRA: the same bytes on both
sides' standard input), and with --fuzz N, damaged files (bytes changed in N corpus programs, an instruction
word changed in N example programs, as sfc_diff.py makes them) that the reference reads are run in both VMs
with the step budget of sfc_tests.BudgetVM (20,000 instructions, then 'step budget used up', which pcall does
not catch; the C tool's --steps counts the same way), and must give the same output and error. The C tool adds 4 to its exit code when a standard function not written yet was called
(7.4) and, with --mark-stubs, writes a mark into the output where it happened; such a program is counted
apart, and its output up to that mark must still be the start of the reference's.
"""

import io
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sfc_diff as D                                    # noqa: E402  (the corpus, the reference paths)
from sofia import run_big_stack                         # noqa: E402
from sofia.errors import SofiaError                     # noqa: E402
from sofia.console import ConsoleHost                   # noqa: E402
from sofiavm import sfc                                 # noqa: E402
from sofiavm.vm import VM                               # noqa: E402

NOT_YET = 'is not implemented yet (7.4)'
OOM_SKIP = {'open results then many calls (the frame top goes back: the time check below)'}   # too long for
# test_load (sfc_diff.py --samples runs every other EXTRA program with memory out at its allocations)
LONG = 'a' * 65

# Programs for paths the corpus does not reach (Codex review after 7.3), compiled without a host.
EXTRA = [
    ('pcall, then garbage at once (stale slots above a small callee)', '''
func small()
    let t = {}
    for i = 0, 300 do t = {t, i} end
    error('boom')
end
func big()
    let a = {1}
    print({2}, {3}, {4}, {5}, {6}, {7}, {8}, {9})
    let ok, msg = pcall(small)
    let junk = {}
    for i = 0, 300 do junk = {junk, i} end
    print(ok, msg, a)
end
big()'''),
    ("toStr drops the list being written", '''
let box = {}
class A
    func toStr()
        box[0] = 0
        let t = {}
        for i = 0, 300 do t = {t, i} end
        return 'A'
    end
end
box = {{A(), {1, 2}, 3}}
print(box)'''),
    ('deep list', '''
let l = {}
for i = 0, 700 do l = {l} end
print(len(toStr(l)))'''),           # (the reference stops before 1,000 levels: Python's C recursion limit)
    ('a long field name', f'''
class P
    let {LONG} = 1
end
func get(o) return o.{LONG[:-1]}b end
print(pcall(get, P()))'''),
    ('error levels inf and nan', '''
print(pcall(error, 'x', 1/0))
print(pcall(error, 'x', 0/0))
print(pcall(error, 'x', 1.5))'''),
    ('modulo of inf and nan', '''
let h = 1/0
print(h % 2, -h % 2, 5 % h, -5 % h, (0/0) % 2, 1e308 % 1e-308)'''),
    ('toNum edge cases', '''
print(toNum('١٢'), 1 / toNum('-0x0'), toNum('  12  '), toNum('0x1F'), toNum('ff', 16), 1 / toNum('-0', 2))
print(pcall(toNum, '9', 1000000001))
print(pcall(toNum, '9', 1))'''),
    ('obj index hints', '''
class P
    let x = 1
end
let o = P()
print(pcall(func() return o['abc'] end))
print(pcall(func() return o['a☃'] end))
print(pcall(func() return o['_x9'] end))'''),
    ('the text of a missing function, printed', '''
print('x is not implemented yet (7.4)')
print(toNum('١'))'''),
    ('an empty error message', '''
error('', 0)'''),
    # 7.4 part 1: the standard modules
    ('seeded random numbers (Python\'s MT19937)', '''
math.randomSeed(42)
print(math.random(), math.random(1, 6), math.random(-5, 5))
let l = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9}
l:shuffle()
print(l, l:pick())
math.randomSeed(2.5)
print(math.random(1, 1000000), math.random())
math.randomSeed(-7)
print(math.random(1, 100))
print(pcall(math.random, 1))
print(pcall(math.random, 5, 1))'''),
    ('str functions', '''
let s = '가나다라마 abc'
print(s:slice(1, 3), s:slice(4), s:slice(9, 100), s:indexOf('다'), s:indexOf('a', 7), s:indexOf('', 3))
print(s:upper(), 'ABC가':lower(), '  x y \\t':trim(), 'ab':rep(3), 'ab':rep(-1))
print('a,,b,':split(','), '':split(','))
print(s:contains('라마'), s:startsWith('가나'), s:endsWith('bc'), '가':code(), str.fromCode(44032, 65))
print(pcall(str.fromCode, 55296))
print(pcall(str.upper, 3))
print(pcall(func() return 'a':split('') end))
print('a.b.c':replace('.', '::'), 'aaaa':replace('aa', 'b'), '가나가':replace('가', ''), pcall(func() return 'x':replace('', 'y') end))
let up = str.upper
print(up('x'), pcall(up))'''),
    ('list functions', '''
let l = {3, 1, 2}
l:push(5)
l:insert(0, 9)
print(l, l:pop(), l:remove(1), l)
print(l:indexOf(2), l:indexOf(7), l:contains(3), l:slice(1), l:copy())
print(l:map(func(x) return x * 2 end), l:filter(func(x) return x > 2 end), l:join('-'))
let m = {'b', 'a', 'c'}
m:sort()
print(m)
let n = {5, 3, 8, 1}
n:sort(func(a, b) return a > b end)
print(n)
print(pcall(func() return l:insert(1/0, 1) end))
print(pcall(func() return {}:pop() end))
print(pcall(func() let k = {1, 'a'}
  k:sort() end))
for v in l do
  print(pcall(func() l:push(1) end))
end
const C = {1, 2}
func grow(x) x:push(3) end
print(pcall(grow, C))'''),
    ('dict functions', '''
let d = {a = 1, b = 2}
print(d:has('a'), d:get('z', 0), d:keys(), d:copy(), d:remove('a'), d:remove('q'), d)
for k, v in d do
  print(pcall(func() d:remove('b') end))
end'''),
    ('math edge cases', '''
print(math.pow(0, -1), math.pow(-10, 401), math.pow(2, 0.5), math.round(-0.5), math.round(2.5), math.round(-2.5))
print(math.clamp(0/0, 1, 2), math.clamp(5, 1, 2), math.min(3, 0/0, 1), math.max(0/0, 1))
print(math.log(8, 2), math.log(0), math.log(-1), math.log(5, 1), math.log(1, 1), math.exp(1000))
print(math.atan(1, 0), math.atan(0, 0), math.atan(-1), math.asin(2), math.acos(1), math.sin(30), math.cos(1/0))
print(math.floor(-2.5), math.ceil(-2.5), math.sqrt(-1), math.abs(-3), math.isNan(0/0), math.PI, math.HUGE)
print(pcall(math.floor, 'x'))'''),
    ('patterns', '''
let s = 'key = value, 가격 = 3000원; (a(b)c) [x]'
print(s:match('(%w+) = (%w+)'))
print(s:match('()가격()'))
print(s:match('%b()'), s:match('%f[%a]%a+', 10), s:match('^key'), s:match('^value'), s:match('%d+'))
print(s:match('(%k+) = (%d+)(%k)'))
print(s:matchAll('%a+'), s:matchAll('%s*'), 'aaa':matchAll('a-'), '':matchAll('x*'))
print(s:gsub('%w+', '<%0>'), s:gsub('(%w+) = (%w+)', '%2=%1', 1), 'abc':gsub('', '-'))
print('hello world':gsub('o', func(c) return c:upper() end), 'x':gsub('(x)', '%%%1'))
print(s:match('[%a_][%w_]*'), s:match('[^%s]+$'), 'a.b':match('%.'), 'aXb':match('a(.-)b'))
print(pcall(func() return s:match('(') end))
print(pcall(func() return s:match('%') end))
print(pcall(func() return s:match('[a') end))
print(pcall(func() return s:gsub('a', '%2') end))
print(pcall(func() return s:gsub('a', '%x') end))
print(pcall(func() return s:gsub('a', func(c) return 1 end) end))
print(pcall(func() return s:match('%f') end))
print(pcall(func() return s:match('(%1)') end))
print(pcall(func() return s:gsub('a', 3) end))'''),
    ('format', '''
print('[%5d][%-5d][%05d][%.3d][%08.3d][%x][%X][%08x]':format(42, 42, -42, 7, 5, 255, 255, -255))
print('[%f][%.1f][%.1f][%.0f][%.0f][%.0f][%010.3f][%.3f]':format(1/3, 0.25, 0.35, 0.5, 1.5, 2.5, -2.5, -0/1))
print('[%s][%5s][%-5s][%.2s][%05s][%s][%s]':format('가나다', 'ab', 'ab', '가나다', 'ab', {1, 'x'}, nil))
print('[%d][%x][%.2f][%f][%05f][%-6f]':format(1e20, 1e20, 1e20, 1/0, 1/0, -1/0))
print('100%% [%d]':format(3), '%.20f':format(0.1))
print(pcall(func() return '%e':format(1) end))
print(pcall(func() return '%q':format(1) end))
print(pcall(func() return '%+d':format(1) end))
print(pcall(func() return '%5':format(1) end))
print(pcall(func() return '%d %d':format(1) end))
print(pcall(func() return '%d':format(2.5) end))
print(pcall(func() return '%d':format('3') end))
print(pcall(func() return '%f':format(true) end))'''),
    ('json', r'''
import json
print(json.encode({a = 1, b = {1.5, -0/1, 1e16, 1e300, 0.1, 1/3, 9007199254740993, 1e-7, 123456789.125}, c = 'x"y\\z\n\t가\u{1}', d = true, e = {=}}))
print(json.encode({}), json.encode(nil), json.encode(false))
let back = json.decode('\{"a": [1, 2.5, "x\\u0041\\ud83d\\ude00", null, true], "b": null, "c": \{"d": -0.0, "e": 1e400\}\}')
print(back, back.a[2], len(back.a[2]))
print(pcall(json.encode, 0/0))
print(pcall(json.encode, {1/0}))
let me = {1}
me[0] = me
print(pcall(json.encode, me))
class P
    let x = 1
end
print(pcall(json.encode, P()))
print(pcall(json.encode, print))
print(pcall(json.decode, '[1, 2,]'))
print(pcall(json.decode, '\{"a": 1,\}'))
print(pcall(json.decode, '\{"a" 1\}'))
print(pcall(json.decode, '\{a: 1\}'))
print(pcall(json.decode, '[1 2]'))
print(pcall(json.decode, '[1, 2] x'))
print(pcall(json.decode, '"abc'))
print(pcall(json.decode, '"a\\qb"'))
print(pcall(json.decode, '"a\\u12"'))
print(pcall(json.decode, '"\\ud800"'))
print(pcall(json.decode, '[NaN]'))
print(pcall(json.decode, '\{"x": "\\udc00", "y": Infinity\}'))
print(pcall(json.decode, '\{"a": 1, "a": 2\}'))
print(pcall(json.decode, '\{"a": null, "a": 2\}'))
print(pcall(json.decode, '\n\n  [1,\n  가, 2]'))
print(pcall(json.decode, ''))
print(pcall(json.decode, '-'))
print(pcall(json.decode, '01'))
print(pcall(json.decode, '1.'))
print(pcall(json.decode, '1e'))
print(pcall(json.decode, '"a\tb"'))
print(pcall(json.decode, 3))'''),
    ('os.date with fixed times', '''
import os
print(os.date('%Y-%m-%d %H:%M:%S', 1000000000), os.date('%A %a %B %b %j %U %w %W %y %%', 1234567890.9))
print(os.date('%c|%x|%X|%p|%I', 1700000000), os.date('', 5), type(os.date()))
print(pcall(os.date, '%q'))
print(pcall(os.date, 'x%'))
print(pcall(os.date, '%Z'))
print(pcall(os.date, '%Y', -1))
print(pcall(os.date, '%Y', 1e20))
print(pcall(os.date, '%Y', 1/0))
print(os.time({year = 2001, month = 9, day = 9, hour = 1, min = 46, sec = 40}) - 1000000000)'''),
    # agy review after 7.4 (바이트코드.md 8.5)
    ('an unfinished capture in matchAll and gsub too', r'''
print(pcall(func() return ('abc'):matchAll('(a') end))
print(pcall(func() return ('abc'):gsub('(a', 'X') end))
print(pcall(func() return ('abc'):gsub('(a', func(x) return 'Y' end) end))
print(pcall(func() return ('abc'):match('(a') end))'''),
    ('a zero from floor, ceil, // and % is +0 (the reference goes through int)', r'''
print(math.ceil(-0.5), math.floor(-0/1), math.ceil(-0/1), 0 // -1, math.floor(-0.0), -0.0 // 5)
print(-0.0 % 5, 0 % -5, -0.0 % -5, 1e-320 % 1e300, -1e-320 % 1e300, -1e-320 // 1e300)
print(math.abs(-0/1), math.max(-0/1, 0), math.max(0, -0/1), math.min(-0/1, 0), math.clamp(-0/1, 0, 1))
print(math.round(-0.4), math.sqrt(-0/1), -0/1, 0 * -1, toNum('-0'), math.pow(-0/1, 1))
print(('%d %f %x %s'):format(-0/1, -0/1, -0/1, -0/1))'''),
    ('math.pow with 0 and an infinite exponent', r'''
print(math.pow(0, -1/0), math.pow(-0/1, -1/0), math.pow(0, -1), math.pow(0, 1/0))'''),
    ('os.date: any length, 0 bytes, the whole character in the message', r'''
import os
print(pcall(os.date, '%가', 1000000000))
print(len(os.date(('a'):rep(1024), 1000000000)), len(os.date(('%Y'):rep(3000), 1000000000)))
print(pcall(os.date, 'a\u{0}b', 1000000000))
print(pcall(os.date, '%\u{0}', 1000000000))
print(pcall(os.date, 'x%', 1000000000))
print(os.date('%Y-%m-%d %%', 0) ~= nil)'''),
    ('json: a repeated key with a lone surrogate is reported as the surrogate', r'''
import json
print(pcall(json.decode, '\{"\\ud800": null, "\\ud800": null\}'))
print(pcall(json.decode, '\{"\\ud800": 1, "\\ud800": 2\}'))
print(pcall(json.decode, '\{"a": null, "b": "\\udc00", "a": 1\}'))
print(pcall(json.decode, '\{"a": null, "b": 1, "a": 1, "b": 2\}'))'''),
    ('json: 200 levels both ways, and the error the decoder meets first', r'''
import json
let o200 = ('['):rep(200)
let c200 = (']'):rep(200)
let o205 = ('['):rep(205)
let o100 = ('['):rep(100)
let o150 = ('['):rep(150)
print(type(json.decode('{o200}{c200}')))
let o201 = ('['):rep(201)
let c201 = (']'):rep(201)
print(pcall(json.decode, '{o201}{c201}'))
print(pcall(json.decode, '{o200}x{c200}'))
print(pcall(json.decode, o205))
print(pcall(json.decode, '{o150}"abc{o100}'))
print(pcall(json.decode, '[1, {o205}'))
print(pcall(json.decode, '[1 {o205}'))
print(pcall(json.decode, '\{"a" {o205}'))
print(pcall(json.decode, '\{"a": 1, {o205}'))
print(pcall(json.decode, '\{"a": 1, "a": 2, "b": {o205}'))
print(pcall(json.decode, '[NaN, {o205}'))
print(pcall(json.decode, '["\\ud800", {o205}'))
print(pcall(json.decode, '\{"a": {o205}'))
print(pcall(json.decode, '[] {o205}'))
let l = {}
let cur = l
for i = 1, 199 do
    let nx = {}
    cur:push(nx)
    cur = nx
end
print(len(json.encode(l)))
cur:push({})
print(pcall(json.encode, l))
let dd = {=}
let cd = dd
for i = 1, 199 do
    let nx = {=}
    cd.k = nx
    cd = nx
end
print(len(json.encode(dd)))
cd.k = {1}
print(pcall(json.encode, dd))'''),
    ('math.randomSeed(nan) is an error', r'''
print(pcall(math.randomSeed, 0/0))
math.randomSeed(1/0)
print(math.random(1, 100))
math.randomSeed(-1/0)
print(math.random(1, 100))'''),
    ('sort with a comparison that collects; an empty list', r'''
let l = {}
for i = 0, 300 do
    l:push(300 - i)
end
l:sort(func(a, b)
    let t = {a, b, 'alloc'}
    return a < b
end)
print(l[0], l[300])
let e = {}
e:sort()
e:sort(func(a, b) return a < b end)
print(e)'''),
    ('format: width and precision up to 99', r'''
print(len(('%99d|%.99f'):format(1, 1)))
print(pcall(func() return ('%100d'):format(1) end))
print(pcall(func() return ('%.100f'):format(1) end))
print(pcall(func() return ('%-0100s'):format('x') end))
print(pcall(func() return ('%.1000000d'):format(1) end))
print(pcall(func() return len(('%0099.99x'):format(255)) end))
print(pcall(func() return ('a %5d b %100s'):format(1) end))'''),
    ('pattern capture numbers in ASCII digits only', r'''
print(pcall(func() return ('aa'):match('(a)%١') end))
print(pcall(func() return ('a'):gsub('a', '%١') end))
print(pcall(func() return ('a'):gsub('a', '%²') end))
print(pcall(func() return ('a١'):match('(a)%١') end))'''),
    ('open results then many calls (the frame top goes back: the time check below)', r'''
func noop(...a)
end
func run()
    let big = {}
    for i = 0, 99999 do
        big:push(i)
    end
    noop(unpack(big))
    let l = {unpack(big)}
    for i = 0, 49999 do
        noop()
    end
    print(len(l))
end
run()'''),
    ('review 8.8: os.time at the C int edges, sort with nan, long patterns', r'''
import os
print(pcall(os.time, {year = 3e9}))
print(pcall(os.time, {year = 2000, month = 1, day = 1, sec = 2.1e9}))
print(pcall(os.time, {year = 2000, month = 1, day = 1, sec = 2147483647}))
print(pcall(os.time, {year = 2000, month = 1, day = 1, sec = 2147483648}))
print(pcall(os.time, {year = 2000, month = 1, day = 1, min = -2.1e9}))
print(pcall(os.time, {year = -2147483648, month = 1, day = 1}))
print(pcall(os.time, {year = 2000, month = -2147483648, day = 1}))
print(pcall(os.time, {year = 3000, month = 12, day = 31, hour = 23, min = 59, sec = 59}))
print(pcall(os.time, {year = 3001, month = 1, day = 1}))
let xs = {0/0, 1, 3, 2}
print(pcall(func() xs:sort() end), xs)
xs:sort(func(a, b) return a ~= a or a < b end)
print(xs)
print(pcall(func() return ({'b', 0/0}):sort() end))
let s = ('a'):rep(65536)
let p = ('a'):rep(16384)
let n = 0
for i = 1, 12 do
    if s:contains('{p}b') then
        n += 1
    end
end
print(n, s:indexOf(p), len(('{s}b'):split('{p}b')), len(('ab'):rep(5000):replace('ab', 'c')))
print(('abcabcabd'):indexOf('abcabd'), ('aaab'):indexOf('aab'), ('xyz'):contains('xyzz'), ('hé llo'):indexOf('llo'))
print(len(('{s}b{s}'):split('{p}b')), ('abababab'):split('abab'), ('a-b--c'):split('--'))'''),
    ('sort: the pairs less is asked about and their order, the first pair of a mixed list (merge_sort, Codex·agy)',
     '''
let calls = {}
let l = {5, 3, 8, 1, 9, 2, 7, 3}
l:sort(func(a, b)
    calls:push('{a}<{b}')
    return a < b
end)
print(l, len(calls))
print(calls:join(' '))
let recs = {{k = 2, n = 'a'}, {k = 1, n = 'b'}, {k = 2, n = 'c'}, {k = 1, n = 'd'}}
recs:sort(func(a, b) return a.k < b.k end)
print(recs:map(func(r) return r.n end))
print(pcall(func() ({1, 2, 's', true}):sort() end))
print(pcall(func() ({'b', 1, 'a', 2}):sort() end))
print(pcall(func() ({3, 2, 1}):sort(func(a, b) error('at {a} {b}') end) end))'''),
    ('import os with names, json with as (명세 7.3)', '''
import os (time, date as d)
import json as j
print(type(time()), type(d('%Y', 0)), j.encode({1, 'a'}), j.decode('[2]'))'''),
    ('import os as o', '''
import os as o
let t = o.time({year = 2026, month = 11, day = 30, hour = 12})
print(type(t), type(o.clock()), type(o.monotonic()), o.date('%Y-%m-%d', t))'''),
    # bit and file (표준함수모듈 8.2, 8.3; agy review): in test_load too, with memory out at every allocation.
    # The file program gives the same result when run again after it stopped anywhere (test_load runs it
    # again in the same folder): it writes before it reads and takes away what it made.
    ('bit: every function and its errors', '''
import bit
print(bit.band(0xff00, 0x0ff0, 0xf0f0), bit.bor(1, 2, 4), bit.bxor(0xff, 0x0f), bit.bnot(0x0f0f0f0f))
print(bit.shl(0xffffffff, 4), bit.shr(0x80000000, 31), bit.shl(1, 40), bit.test(0x80000000, 31))
print(pcall(bit.band, -1, 1), pcall(bit.shl, 1, -1), pcall(bit.test, 1, -1), pcall(bit.bnot, 1.5))'''),
    ('file: text, bytes, folders and errors', '''
import file
file.makeDir('oom/한글')
file.write('oom/a.txt', '가나다 abc')
file.append('oom/a.txt', '!')
file.writeBytes('oom/한글/b.bin', {0, 1, 255, 128})
print(file.read('oom/a.txt'), file.readBytes('oom/한글/b.bin'))
print(file.list('oom'), file.exists('oom/a.txt'), file.isDir('oom/한글'), file.isDir('oom/a.txt'))
print(pcall(file.read, 'oom/none'), pcall(file.remove, 'oom'), pcall(file.write, 'oom/a.txt/x', 'y'))
print(pcall(file.read, 'oom/a.txt:x'), pcall(file.list, 'oom/con'), pcall(file.makeDir, 'oom/a.txt/d'))
file.remove('oom/한글/b.bin')
file.remove('oom/한글')
file.remove('oom/a.txt')
file.remove('oom')
print(file.exists('oom'))'''),
]


CONSOLE_EXTRA = [               # (name, program, standard input): console.py and tools/hosts.c read the same bytes
    ('console input: CRLF, an empty line, a 0x1A byte, the last line without a newline, then the end', r'''
let n = 0
while true do
    let line = input('> ')
    if line == nil then
        break
    end
    n += 1
    print(n, len(line), line)
end
print(input(), input('again'))
print(pcall(input, 3))''', b'first\r\nsecond line\n\xea\xb0\x80\xeb\x82\x98\n\na\x1ab\nlast'),
    ('console input: a line that is not UTF-8', r'''
print(input())
print(pcall(input))
print(input('next: '))''', b'ok\n\xff\xfe\nafter\n'),
]

BUDGET = 'step budget used up'

BUDGET_EXTRA = [                # run with the step budget on both sides: they must stop at the same instruction
    ('the budget inside pcall (pcall does not catch it)', r'''
func spin()
    let n = 0
    while true do
        n += 1
        if n % 500 == 0 then
            print(n)
        end
    end
end
print('before')
print(pcall(spin))
print('not reached')'''),
    ('the budget with loops inside C (map, sort, toStr): every instruction counts, those loops too', r'''
class P
    let v = 0
    func toStr()
        let s = 0
        for i = 1, 20 do
            s += i
        end
        return 'P{s}'
    end
end
let total = 0
for i = 0, 100000 do
    total += len({1, 2, 3}:map(func(x) return x * 2 end))
    let l = {3, 1, 2}
    l:sort(func(a, b) return a < b end)
    let t = toStr(P())
    print(i, total, l, t)
end'''),
    ('pcall inside pcall, 2^30 calls: the count goes on through every pcall (agy, 8.8)', r'''
let calls = 0
func blow(n)
    calls += 1
    if calls % 1000 == 0 then
        print(calls)
    end
    if n == 0 then
        return
    end
    pcall(blow, n - 1)
    pcall(blow, n - 1)
end
blow(30)
print('not reached')'''),
    ('the budget inside a host function\'s sf_pcall: it goes on, as through pcall (api host, 8.8)', r'''
print('before')
print(pcall(call, func()
    let n = 0
    while true do
        n += 1
    end
end))
print('not reached')''', 'api'),
]

BUDGET_EDGE = [                 # the reference finds the smallest budget that ends the program; C runs it, one less, and 0
    ('sort {2, 1} and {1, 2} with less (Codex: C called less twice)', '''
let l = {2, 1}
l:sort(func(a, b) return a < b end)
let m = {1, 2}
m:sort(func(a, b) return a < b end)
print(l, m)'''),
    ('sort of eight numbers with less', '''
let l = {5, 3, 8, 1, 9, 2, 7, 3}
l:sort(func(a, b) return a < b end)
print(l)'''),
    ('print(1): a budget of 0 runs no instruction (Codex: --steps 0 was no limit)', 'print(1)'),
]


def crafted():
    """Hand-edited programs the verifier accepts: [(name, bytes)]. No compiler output takes these paths, so
    the corpus cannot show a difference there. The reference's output is checked here."""
    import sfc_tests

    def e_unset(mod):
        # Neon review 1.2: g holds h's register, and the CLOSURE that fills it is taken out. A register past
        # the parameters starts as nil, also where the caller put arguments the function has no parameter
        # for (the C VM left 20 there).
        p, _ = sfc_tests.find_in(mod, 'f', lambda ins: True)
        second = [k for k, ins in enumerate(p.code) if ins[0] == 'CLOSURE'][1]
        sfc_tests.put(p, second, ['JMP', 0])

    cases = [('arguments past the parameters are dropped (Neon 1.2)',
              'func f()\n    func g() return h end\n    func h() return 1 end\n    return g()\nend\n'
              'print(f(10, 20, 30))', e_unset, 'nil\n')]
    out = []
    for name, src, edit, want in cases:
        vm, mod = sfc_tests.compiled(src)
        edit(mod)
        data = sfc.dump(vm, mod)
        got = ref_run(data, 'none')
        if got != (want, None):
            raise SystemExit(f'vm_diff: {name}: the reference gives {got!r}, want {want!r}')
        out.append((name, data))
    return out


def ref_run(data, host, stdin=b'', budget=False, limit=None, files=None):
    """(output, error message or None), as run.py would show them; then a test host's own run (the fake
    host's frames) and its log lines, 'host: LINE', as tools/sofia.c writes them. budget: the step budget
    of sfc_tests.BudgetVM (damaged files), `limit` steps when given."""
    import sfc_tests
    out = io.StringIO()
    vm = (sfc_tests.BudgetVM if budget else VM)('.', out=out)
    if limit is not None:
        vm.LIMIT = limit
    th = None
    if host == 'console':
        ConsoleHost(stdin=io.BytesIO(stdin)).setup(vm)
    elif host != 'none':
        th = D.test_hosts()[host]()
        th.setup(vm)
    res = {}

    def body():
        try:
            vm.run_sfc(data)
            if th is not None:
                th.run(vm)
                for line in getattr(th, 'log', ()):
                    out.write(f'host: {line}\n')
            res['err'] = None
        except sfc.BytecodeError as e:
            res['err'] = str(e)
        except SofiaError as e:
            res['err'] = e.msg
        except RecursionError:
            res['err'] = vm.where() + 'stack overflow; check for recursion that never stops'
        except sfc_tests.Budget:
            res['err'] = BUDGET
        except Exception as e:      # noqa: BLE001  (a fault of the reference: shown as a difference)
            res['err'] = f'<the reference failed: {e!r}>'
    here, wd = os.getcwd(), tempfile.mkdtemp(prefix='vmref')   # the file module works in the current folder:
    os.chdir(wd)                                                # each run starts in an empty one,
    put_files(wd, files)                                        # with the project's data files
    try:
        run_big_stack(body)
    finally:
        os.chdir(here)
        shutil.rmtree(wd, ignore_errors=True)
    return out.getvalue(), res['err']


def put_files(wd, files):
    """A test's data files (sfc_diff.DATA_FILES) into the folder a program runs in."""
    for rel, b in (files or {}).items():
        full = os.path.join(wd, *rel.split('/'))
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, 'wb') as f:
            f.write(b)


def c_run(path, host, timeout, stdin=b'', steps=None, files=None):
    """(output, error message or None, a 7.4 function was called), or None after the time limit."""
    extra = ['--steps', str(steps)] if steps is not None else []
    feed = dict(input=stdin) if stdin else dict(stdin=subprocess.DEVNULL)
    wd = tempfile.mkdtemp(prefix='vmc')                         # (as ref_run: an empty current folder)
    put_files(wd, files)
    try:
        r = subprocess.run([D.EXE, '--host', host, '--mark-stubs'] + extra + [os.path.abspath(path)],
                           capture_output=True, timeout=timeout, cwd=wd, **feed)
    except subprocess.TimeoutExpired:
        shutil.rmtree(wd, ignore_errors=True)
        return None
    shutil.rmtree(wd, ignore_errors=True)
    # bytes as they are: a byte that is not UTF-8 becomes a lone surrogate, which no output of the reference
    # holds (its strings are UTF-8), so equal text means equal bytes (Codex, 8.8)
    out = r.stdout.decode('utf-8', errors='surrogateescape')
    err = r.stderr.decode('utf-8', errors='surrogateescape')
    if r.returncode not in (0, 1, 4, 5):
        return out, f'<exit {r.returncode}> {err}', False
    if r.returncode & 1:                        # an error: its message is all of stderr but the last newline
        if err.endswith('\n'):
            err = err[:-1]
        return out, err, bool(r.returncode & 4)
    if err:
        return out, f'<exit {r.returncode} with stderr> {err}', False
    return out, None, bool(r.returncode & 4)


MARK = '\x01NOTYET\x01'


def same_before_stub(want, got):
    """The C output up to the first call of a missing function (its mark) is the start of the reference's."""
    before = got[0].split(MARK)[0]
    return want[0].startswith(before)


def hosted_compiled(src, host):
    """sfc_tests.compiled_program for a program built for a test host: (vm, start module)."""
    import shutil
    import sfc_tests
    d = tempfile.mkdtemp()
    sfc_tests.write_files(d, {'main.sf': src})
    vm = VM(d, out=io.StringIO())
    host.setup(vm)
    vm.compile_program('main.sf')
    shutil.rmtree(d, ignore_errors=True)
    return vm, vm.modules['main.sf']


def damaged_runs(n, seen, tmp):
    """7.5: damaged files the reference reads, run in both VMs with the step budget: (same, run, budget
    used up, refused, diffs, run with a test host). n of each kind without a host; a quarter as many of
    programs built for the test hosts (their classes and methods: the agy review's GETMETHOD case, 8.8)."""
    import random
    import sfc_tests
    rng = random.Random(20261130)
    base = [d for d, h in seen.items() if h == 'none' and len(d) <= 32768]
    files = [('bytes', 'none', sfc_tests.mutate(rng, base[k % len(base)])) for k in range(n)]
    comps = []
    for _, fs in sfc_tests.fuzz_programs():
        try:
            comps.append(sfc_tests.compiled_program(fs))
        except Exception:      # noqa: BLE001  (compile errors: nothing to damage)
            pass
    files += [('word', 'none', sfc_tests.word_damage(rng, *comps[k % len(comps)])) for k in range(n)]
    hosts = D.test_hosts()
    hcomps = [(name, hosted_compiled(src, hosts[name]())) for name, src in D.host_list_cases() if name in hosts]
    hbase = [(name, sfc.dump(*c)) for name, c in hcomps]
    m = max(n // 4, 1)
    files += [('bytes', hbase[k % len(hbase)][0], sfc_tests.mutate(rng, hbase[k % len(hbase)][1])) for k in range(m)]
    files += [('word', hcomps[k % len(hcomps)][0], sfc_tests.word_damage(rng, *hcomps[k % len(hcomps)][1]))
              for k in range(m)]
    same = budget = refused = hosted = 0
    diffs = []
    for k, (kind, host, data) in enumerate(files):
        try:
            vm = VM('.', out=io.StringIO())
            if host != 'none':
                hosts[host]().setup(vm)
            sfc.load(vm, data)
        except Exception:      # noqa: BLE001  (refused: sfc_diff.py compares the messages)
            refused += 1
            continue
        want = ref_run(data, host, budget=True)
        p = os.path.join(tmp, f'damaged{k}.sfc')
        with open(p, 'wb') as f:
            f.write(data)
        got = c_run(p, host, 60, steps=sfc_tests.BudgetVM.LIMIT)
        os.remove(p)
        hosted += host != 'none'
        if got is not None and got[:2] == want:
            same += 1
            budget += want[1] == BUDGET
        else:
            diffs.append((f'damaged ({kind}, host {host}) #{k}', want, got if got is not None else ('', '<timeout>')))
    return same, len(files) - refused, budget, refused, diffs, hosted


def main(argv):
    verbose = '-v' in argv
    if '--exe' in argv:
        D.EXE = os.path.abspath(argv[argv.index('--exe') + 1])
    import sfc_tests
    seen = D.collect()
    progs = [(f'corpus #{k} ({host})', data, host, b'') for k, (data, host) in enumerate(seen.items())
             if host != 'other' and not ('--small' in argv and len(data) > 65536)]
    other = sum(1 for h in seen.values() if h == 'other')
    hosted = sum(1 for h in seen.values() if h not in ('none', 'console', 'other'))
    for name, src in EXTRA:
        progs.append((name, sfc_tests.compile_bytes({'main.sf': src.strip()}), 'none', b''))
    hand = crafted()
    for name, data in hand:
        progs.append((name, data, 'none', b''))
    import api_host                                 # the C host API, every kind of registration (7.4)
    progs.append(('the host API (api host)', sfc_tests.compile_bytes({'main.sf': api_host.API_PROGRAM.strip()},
                                                                    host=api_host.ApiHost()), 'api', b''))
    for name, src, stdin in CONSOLE_EXTRA:          # input with real input (7.5)
        progs.append((name, sfc_tests.compile_bytes({'main.sf': src.strip()}, host=ConsoleHost()), 'console', stdin))
    slow_ok = '--slow-ok' in argv
    slow = 0
    tmp = tempfile.mkdtemp()
    same = later = 0
    diffs = []
    for k, (name, data, host, stdin) in enumerate(progs):
        p = os.path.join(tmp, f'p{k}.sfc')
        with open(p, 'wb') as f:
            f.write(data)
        t0 = time.perf_counter()
        files = D.DATA_FILES.get(data)
        want = ref_run(data, host, stdin, files=files)
        t_ref = time.perf_counter() - t0
        t0 = time.perf_counter()
        got = c_run(p, host, 30 if slow_ok else 300, stdin, files=files)
        t_c = time.perf_counter() - t0
        os.remove(p)
        if got is None and slow_ok:
            slow += 1
        elif got is None:
            diffs.append((name, want, ('', '<timeout>')))
        elif got[2]:                            # a 7.4 function was called
            if same_before_stub(want, got):
                later += 1
            else:
                diffs.append((name, want, got))
        elif got[:2] == want and not slow_ok and t_c > max(2.0, 3 * t_ref):    # a time cliff (agy, 8.5)
            diffs.append((name, want, (want[0], f'<slower than the reference: C {t_c:.1f}s, '
                                                f'the reference {t_ref:.1f}s>')))
        elif got[:2] == want:
            same += 1
        else:
            diffs.append((name, want, got))
    for name, src, *host in BUDGET_EXTRA:           # the step budget itself (7.5)
        host = host[0] if host else 'none'
        data = sfc_tests.compile_bytes({'main.sf': src.strip()},
                                       host=D.test_hosts()[host]() if host != 'none' else None)
        p = os.path.join(tmp, 'budget.sfc')
        with open(p, 'wb') as f:
            f.write(data)
        want = ref_run(data, host, budget=True)
        got = c_run(p, host, 60, steps=sfc_tests.BudgetVM.LIMIT)
        os.remove(p)
        if got is not None and got[:2] == want and want[1] == BUDGET:
            same += 1
        else:
            diffs.append((name, want, got if got is not None else ('', '<timeout>')))
    edge_runs = 0
    for name, src in BUDGET_EDGE:                   # the budget's edge, instruction by instruction
        data = sfc_tests.compile_bytes({'main.sf': src.strip()})
        p = os.path.join(tmp, 'edge.sfc')
        with open(p, 'wb') as f:
            f.write(data)
        end = next(n for n in range(5000) if ref_run(data, 'none', budget=True, limit=n)[1] != BUDGET)
        for n in sorted({0, max(end - 1, 0), end}):
            want = ref_run(data, 'none', budget=True, limit=n)
            got = c_run(p, 'none', 60, steps=n)
            edge_runs += 1
            if got is not None and got[:2] == want:
                same += 1
            else:
                diffs.append((f'{name}, budget {n}', want, got if got is not None else ('', '<timeout>')))
        os.remove(p)
    fuzz = None
    if '--fuzz' in argv:
        fuzz = damaged_runs(int(argv[argv.index('--fuzz') + 1]), seen, tmp)
        diffs += fuzz[4]
    os.rmdir(tmp)
    for name, want, got in diffs[:20 if verbose else 5]:
        print(f'  DIFF {name}')
        if want[0] != got[0]:
            a, b = want[0].splitlines(), got[0].splitlines()
            for n in range(max(len(a), len(b))):
                x = a[n] if n < len(a) else '<none>'
                y = b[n] if n < len(b) else '<none>'
                if x != y:
                    print(f'     output line {n + 1}:\n       ref {x[:160]}\n       C   {y[:160]}')
                    break
        if want[1] != got[1]:
            print(f'     error:\n       ref {want[1]!r}\n       C   {got[1]!r}')
    total = len(progs)
    nd = len(fuzz[4]) if fuzz else 0
    total = len(progs) + len(BUDGET_EXTRA) + edge_runs
    print(f'C VM과 기준 VM (시험들이 실행한 프로그램, 따로 쓴 '
          f'{len(EXTRA) + len(hand) + 1 + len(CONSOLE_EXTRA) + len(BUDGET_EXTRA)}개(손으로 고친 {len(hand)}개 포함), '
          f'모두 {total}개, 시험 호스트로 {hosted}개, 입력을 넣은 콘솔 프로그램 {len(CONSOLE_EXTRA)}개, '
          f'걸음 한도까지 가는 프로그램 {len(BUDGET_EXTRA)}개, 한도 경계 {len(BUDGET_EDGE)}개(한도 셋씩)'
          + (f'; 모르는 호스트 {other}개' if other else '') + f'): '
          f'같음 {same}, 7.4 함수가 필요 {later}, 다름 {len(diffs) - nd}' + (f', 느려서 건너뜀 {slow}' if slow else ''))
    if fuzz:
        print(f'깨뜨린 파일 실행 (기준 구현이 읽는 것, 걸음 한도 20,000): {fuzz[1]}개 중 같음 {fuzz[0]} '
              f'(시험 호스트의 프로그램 {fuzz[5]}개, 걸음 한도까지 간 것 {fuzz[2]}개), 다름 {nd}; '
              f'읽기·검증에서 거부된 {fuzz[3]}개는 sfc_diff.py가 대조')
    return 1 if diffs or other else 0


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main(sys.argv[1:]))
