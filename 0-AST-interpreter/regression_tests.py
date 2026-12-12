"""Regression tests with exact output and exact `file:line` positions.

    python regression_tests.py        # all cases
    python regression_tests.py -v     # show differences

The table tests (spec_tests.py, appendix_tests.py) strip positions and accept messages that differ only
in names or numbers. The cases here pin the whole result: printed output, run stage, and every error
with its position. Most come from the bytecode design review (Codex, 2026-11-28; 바이트코드.md 1장):
each is a short program where an implementation that follows the documents loosely goes wrong.
"""

import io
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from sofia import run_file  # noqa: E402
from sofia.console import ConsoleHost  # noqa: E402


class NativeHost:
    """Native functions with signatures (명세 10.1)."""

    def setup(self, interp):
        interp.register_func('asInt', lambda x: x, 'i')
        interp.register_func('nothing', lambda: None, '')

    def run(self, interp):
        pass


CASES = [
    dict(name='statement boundaries after multiline strings with a nonempty prefix',
         files={'main.sf': "let x = 1\nlet s = [[a\nb]]\nlet t = 'c\\\nd'\nprint(x, s, t)"},
         out='1 a\nb c\nd'),
    dict(name='numeric for: an unrepresentable increment at the endpoint finishes once',
         files={'main.sf': """let n = 0
for i = 1, 1, 1e-20 do
    n += 1
    if n > 1 then break end
end
for i = -9007199254740992, -9007199254740992, -1 do
    n += 1
    if n > 2 then break end
end
print(n)"""},
         out='2'),
    dict(name='numeric for: no progress before a finite end is an error, even on continue',
         files={'main.sf': """func count(a, b, step)
    let n = 0
    for i = a, b, step do
        n += 1
        if n > 1 then break end
        continue
    end
end
print(pcall(count, 1, 2, 1e-20))
print(pcall(count, -9007199254740992, -1e20, -1))
print(pcall(count, 1, math.HUGE, 1e-20))"""},
         out=("false main.sf:3: 'for' step is too small to change the loop variable\n" * 2 + "true")),
    dict(name='join protects its receiver during toStr and restores it after error',
         files={'main.sf': """let l = {}
class X
    func toStr()
        if len(l) < 4 then l:push(self) end
        return 'X'
    end
end
l:push(X())
let ok, err = pcall(func() return l:join(',') end)
print(ok, len(l), err)
l:push(5)
print(len(l))"""},
         out='false 1 main.sf:4: cannot change list length while looping over it; loop over l:copy(), '
             'or remove backwards with a numeric for\n2'),
    dict(name='format: long leading zeroes in precision and a malformed flag sequence',
         files={'main.sf': """let zeros = '0':rep(4400)
print(('%.{zeros}1s'):format('abc'), ('%.{zeros}2f'):format(1.25))
let ok = pcall(func() return ('%{zeros}!'):format(0) end)
print(ok)"""},
         out='a 1.25\nfalse'),
    dict(name='modulo: overflow, negative underflow, large integer products and decimal multiples',
         files={'main.sf': """let r = 1e308 % 0.1
print(0 <= r < 0.1, -1e-300 % 1e300 > 0, 1e-300 % -1e300 < 0)
print(-9007199254740992 % 3, 9007199254740992 % -3, 1 % 0.1)"""},
         out='true true true\n1 -1 0'),
    dict(name='invalid UTF-8: mixed CR, CRLF and LF lines',
         files={'main.sf': b'print(1)\rprint(2)\r\nprint(3)\n\xff'},
         stage='compile', errors=['main.sf:4: invalid UTF-8 in source file']),
    dict(name='UTF-8 offsets across 64-character blocks and repeated nonzero indexOf starts',
         files={'main.sf': """let s = '😀':rep(129)
let mixed = '{s}가a나{s}'
print(mixed:indexOf('나', 70), mixed:indexOf('😀', 129), mixed:indexOf('나', 132))
print(s[63], s[64], s[127], s[128], mixed:slice(128, 133))
let p = 0
for _ = 1, len(s) do p = s:indexOf('😀', p) + 1 end
print(p)"""},
         out='131 132 nil\n😀 😀 😀 😀 😀가a나😀\n129'),
    dict(name='equality resumes after nested containers, cycles, and NaN',
         files={'main.sf': """let a = {1, {x = {2}}, 3}
let b = {1, {x = {2}}, 3}
a:push(a)
b:push(b)
print(a == b)
b[2] = 4
print(a == b)
a[0] = 0/0
print(a == a)"""},
         out='true\nfalse\nfalse'),
    # 바이트코드.md 1.7: a class name is visible in the whole block, so a lambda or a method written above
    # the class can read it before the declaration runs.
    dict(name='lambda reads a class declared later',
         files={'main.sf': "let f = func() return A end\nprint(pcall(f))\nclass A end"},
         out="false main.sf:1: class 'A' used before its declaration"),
    dict(name='method reads a class declared later',
         files={'main.sf': "class Reader\n    func get() return B end\nend\n"
                           "print(pcall(func() return Reader().get() end))\nclass B end"},
         out="false main.sf:2: class 'B' used before its declaration"),
    dict(name='hoisted func reads a let before it runs',
         files={'main.sf': "print(pcall(show))\nlet debug = true\nfunc show() return debug end"},
         out="false main.sf:3: 'debug' used before its declaration"),

    # 명세 5.5: the function expression (receiver and field) before the arguments.
    dict(name='dot call reads the field before the arguments',
         files={'main.sf': "let d = {f = func(x) return 1 end}\nfunc change()\n"
                           "    d.f = func(x) return 2 end\n    return 0\nend\nprint(d.f(change()))"},
         out="1"),
    dict(name='missing method: no argument side effects',
         files={'main.sf': "class E end\nfunc side()\n    print('side')\n    return 1\nend\n"
                           "print(pcall(func() return E().nope(side()) end))"},
         out="false main.sf:6: field 'nope' not found in E obj"),
    dict(name='colon call finds the function before the arguments',
         files={'main.sf': "func side()\n    print('side')\n    return 1\nend\nfunc pick() return 5 end\n"
                           "let x = pick()\nprint(pcall(func() return x:push(side()) end))"},
         out="false main.sf:7: num value has no functions"),

    # 명세 6.3, 6.4: the direct parent is known but an ancestor is decided at run time.
    dict(name='duplicate field through a run-time ancestor',
         files={'main.sf': "class Root\n    let x\nend\nfunc pick() return Root end\nclass Mid(pick()) end\n"
                           "class Leaf(Mid)\n    let x\nend\nprint(type(Leaf()))"},
         stage='runtime', errors=["main.sf:6: duplicate member 'x' in class 'Leaf'"]),

    # 표준함수 6: assert(v [, msg]) -> v
    dict(name='assert returns one value',
         files={'main.sf': "print(assert(true, 'm'))"},
         out="true"),

    # 바이트코드.md 1.9: an error in a field default points at the field in the class's file.
    dict(name='field default error in another module',
         files={'geom.sf': "let z = 0\n\n\nclass A\n    let x = 1 // z\nend",
                'main.sf': "import geom (A)\nlet a = A()"},
         stage='runtime', errors=["geom.sf:5: integer division by zero"]),
    dict(name='error() in a field default',
         files={'main.sf': "class A\n    let x = error('bad')\nend\nprint(pcall(func() return A() end))"},
         out="false main.sf:2: bad"),

    # traceback names an anonymous function by where it was written
    dict(name='traceback of an anonymous function',
         files={'main.sf': "let g = func() print(traceback()) end\ng()"},
         out="stack traceback:\n\tmain.sf:1: in function <main.sf:1>\n\tmain.sf:2: in main chunk"),

    # 명세 3.9: every evaluation of a function expression makes a new function value
    dict(name='closures are not shared',
         files={'main.sf': "func make() return func() return 1 end end\nprint(isSame(make(), make()))"},
         out="false"),

    # 명세 5.1, 5.4: targets before values, values left to right, the last call fills only what is left
    dict(name='multiple assignment',
         files={'main.sf': "func two() return 1, 2 end\nlet a, b = 8, two()\nprint(a, b)\n"
                           "a, b = b, a\nprint(a, b)\nlet i = 0\nlet l = {0, 0}\ni, l[i] = 1, 9\nprint(i, l)"},
         out="8 1\n1 8\n1 {9, 0}"),

    # 바이트코드.md 1.10: continue keeps the loop's record, return drops it, pcall restores to its length
    dict(name='iteration count over continue, return and pcall',
         files={'main.sf': "let xs = {1, 2}\nfunc probe()\n    for v in xs do\n"
                           "        if v == 1 then continue end\n"
                           "        return pcall(func() xs:push(3) end)\n    end\nend\n"
                           "print(probe())\nxs:push(4)\nprint(xs)"},
         out="false main.sf:5: cannot change list length while looping over it; loop over xs:copy(), "
             "or remove backwards with a numeric for\n{1, 2, 4}"),

    # 명세 5.6: the end may be inf, the start and step must be finite
    dict(name='numeric for with inf and nan',
         files={'main.sf': "for i = 1, math.HUGE do break end\nprint('ok')\n"
                           "print(pcall(func() for i = 1, 2, 0/0 do end end))"},
         out="ok\nfalse main.sf:3: 'for' step must be a finite num (got nan)"),
    dict(name='for over a string counts characters',
         files={'main.sf': "for i, ch in '가a' do print(i, ch) end"},
         out="0 가\n1 a"),

    # 명세 2.4: key, then value, then the checks (one DICTADD, 바이트코드.md 2.1.28)
    dict(name='dict literal checks a key after its value',
         files={'main.sf': "func side()\n    print('side')\n    return 1\nend\nlet k = 1\n"
                           "print(pcall(func() return {[k] = side()} end))"},
         out="side\nfalse main.sf:6: dict key must be a str (got num)"),

    # 명세 6.6, 8.3: super to a missing method when the parent is decided at run time
    dict(name='super to a missing method, run-time parent',
         files={'main.sf': "class A func g() end end\nfunc pick() return A end\n"
                           "class B(pick()) func g() super.f() end end\nB().g()"},
         stage='runtime', errors=["main.sf:3: method 'f' not found in parent class 'A'"]),

    # 명세 8.1: a function taken out as a value keeps its own name in messages
    dict(name='function value keeps its name',
         files={'main.sf': "let fl = math.floor\nprint(pcall(fl, 'x'))"},
         out="false main.sf:2: argument 1 of math.floor must be a num (got str)"),

    # 명세 10.1: integer arguments of host functions, and a host function that returns nothing
    dict(name='host function integer range',
         files={'main.sf': "print(pcall(asInt, 0/0))\nprint(pcall(asInt, 1/0))\nprint(pcall(asInt, 1e30))\n"
                           "print(asInt(-7))\nprint(nothing())\nprint(len({nothing()}))"},
         host=NativeHost,
         out="false main.sf:1: argument 1 of asInt must be an integer (got nan)\n"
             "false main.sf:2: argument 1 of asInt must be an integer (got inf)\n"
             "false main.sf:3: argument 1 of asInt must be an integer between -2^53 and 2^53 (got 1e+30)\n"
             "-7\n\n0"),

    # 명세 10.2: a console host registers input; prompt without a newline, line ending removed, nil at the end
    dict(name='console input',
         files={'main.sf': "let name = input('name? ')\nlet n = toNum(input('num? '))\n"
                           "print('{name} {n * 2}')\nprint(input())\nprint(pcall(input, 3))"},
         host=lambda: ConsoleHost(stdin=io.BytesIO('소피아\n21\r\n'.encode('utf-8'))),
         out="name? num? 소피아 42\nnil\nfalse main.sf:5: argument 1 of input must be a str (got num)"),
    dict(name='console input: invalid UTF-8',
         files={'main.sf': "print(1)\nprint(input())"},
         host=lambda: ConsoleHost(stdin=io.BytesIO(b'\xff\n')),
         out='1', stage='runtime', errors=["main.sf:2: host function 'input' returned invalid UTF-8"]),
    dict(name='input in a host that did not register it',
         files={'main.sf': "print(1)\nlet s = input('name? ')"},
         stage='compile',
         errors=["main.sf:2: 'input' is not available in this host; read keys and text through host callbacks"]),

    # 명세 2.5, 5.7: order comparisons chain; each operand once, stop at the first false; == does not chain;
    # (a < b) < c is not a chain; x = 0 < x < 10 must not write x before reading it (바이트코드.md 2.1.25)
    dict(name='chained comparisons',
         files={'main.sf': "let calls = 0\nfunc f(v)\n    calls += 1\n    return v\nend\nlet i = 3\n"
                           "print(0 <= i < 5, 0 <= i < 3, 5 > i >= 3, 1 < 2 < 3 < 4)\n"
                           "print(0 < f(5) < 10, calls)\n"
                           "print(10 < f(1) < f(20), calls)\n"
                           "let x = 5\nx = 0 < x < 10\nprint(x)\n"
                           "print(1 < 2 == true, 'a' <= 'b' < 'c')\n"
                           "print(pcall(func() return 0 < 'a' < 1 end))\n"
                           "let t = 1 < 2\nprint(pcall(func() return t < 3 end))"},
         out="true false true true\ntrue 1\nfalse 2\ntrue\ntrue true\n"
             "false main.sf:14: cannot compare num and str; convert with toNum() or toStr()\n"
             "false main.sf:16: cannot compare bool and num"),
    # Codex 검토(6단계 뒤): a long chain keeps only two operands at a time (바이트코드.md 2.1.25)
    dict(name='a chain of 251 operands',
         files={'main.sf': 'print(' + ' < '.join(str(i) for i in range(251)) + ')'},
         out='true'),
    dict(name='chained comparisons: mixed directions',
         files={'main.sf': "let x = 5\nprint(0 < x > 3)\nprint(1 >= x <= 9)"},
         stage='compile',
         errors=["main.sf:2: '0 < x > 3' mixes < and >; write 0 < x and x > 3",
                 "main.sf:3: '1 >= x <= 9' mixes >= and <=; write 1 >= x and x <= 9"]),

    # 명세 2.5, 8.3: an order comparison with an operand that is always a bool is a compile error; the fix is
    # what a Python reader meant. A function's bool result is only known when it runs.
    dict(name='order comparison of a bool',
         files={'main.sf': "let x, y, a, b, c = 5, 2, 1, 2, 3\nprint(not 0 < x < 10)\nprint(x == 5 < 9)\n"
                           "print((a < b) < c)\nprint(x > 0 == y > 0)\nprint(true < 1)\nprint(1 < not y)"},
         stage='compile',
         errors=["main.sf:2: 'not 0 < x < 10' means (not 0) < x < 10; write not (0 < x < 10)",
                 "main.sf:3: 'x == 5 < 9' compares a bool with 9; write x == 5 and 5 < 9",
                 "main.sf:4: '(a < b) < c' compares a bool with c; write a < b < c",
                 "main.sf:5: 'x > 0 == y > 0' compares a bool with 0; write (x > 0) == (y > 0)",
                 "main.sf:6: 'true < 1' compares a bool with 1",
                 "main.sf:7: '1 < not y' compares 1 with a bool"]),
    # 명세 2.5, 8.5: unparenthesized a == b == c warns (Lua's (a == b) == c, not Python's a == b and b == c)
    dict(name='a == b == c warns',
         files={'main.sf': "let x, y, a, b, c = 5, 2, 1, 2, 3\nfunc t() return true end\n"
                           "print(a == b == c, a ~= b == c)\n"
                           "print((a == b) == c, not (0 < x < 10), (x > 0) == (y > 0), x == 5 and 5 < 9)\n"
                           "print(pcall(func() return t() < 1 end))"},
         out="false false\nfalse false true true\nfalse main.sf:5: cannot compare bool and num",
         warnings=["main.sf:3: 'a == b == c' means (a == b) == c; write a == b and b == c",
                   "main.sf:3: 'a ~= b == c' means (a ~= b) == c; write a ~= b and b == c"]),

    # 표준함수모듈 6: trigonometry in degrees; math.atan(y [, x]) takes y first, x defaults to 1 and may be 0;
    # asin/acos outside -1..1 give nan
    dict(name='trigonometry in degrees',
         files={'main.sf': "print(math.tan(45), math.asin(1), math.acos(0), math.atan(1), math.atan(1, 1))\n"
                           "print(math.atan(1, 0), math.atan(-1, 0), math.atan(0, 0), math.atan(0, -1), math.atan(-1, nil))\n"
                           "print(math.asin(2), math.tan(1/0), math.atan(1/0), math.atan(1, -1/0))\n"
                           "print(pcall(math.atan))"},
         out="1 90 90 45 45\n90 -90 0 180 -45\nnan nan 90 180\n"
             "false main.sf:4: wrong number of arguments to math.atan (expected 1 or 2, got 0)"),

    # hydrogen-검토1 3장: standard functions must not leak Python exceptions (표준함수모듈 3.2, 6, 7, 8.1)
    dict(name='integer arguments of standard functions: inf and range',
         files={'main.sf': "print(pcall(func() return ('a'):rep(1/0) end))\n"
                           "print(pcall(func() return math.random(1, math.HUGE) end))\n"
                           "print(pcall(func() return ('ab'):slice(0, math.HUGE) end))\n"
                           "print(pcall(func() return {1, 2}:slice(0, 0/0) end))\n"
                           "print(pcall(func() return ('a'):rep(math.pow(2, 60)) end))"},
         out="false main.sf:1: argument 1 of 'a':rep must be an integer (got inf)\n"
             "false main.sf:2: argument 2 of math.random must be an integer (got inf)\n"
             "false main.sf:3: argument 2 of 'ab':slice must be an integer (got inf)\n"
             "false main.sf:4: argument 2 of {1, 2}:slice must be an integer (got nan)\n"
             "false main.sf:5: argument 1 of 'a':rep must be an integer between -2^53 and 2^53 "
             "(got 1.1529215046068e+18)"),
    dict(name='math.log, sin, cos follow IEEE results',
         files={'main.sf': "print(math.log(8, 0), math.log(8, 1), math.log(1, 1), math.log(8, -1))\n"
                           "print(math.sin(math.HUGE), math.cos(-math.HUGE), math.log(0), math.log(100, 10))"},
         out="-0 inf nan nan\nnan nan -inf 2"),
    dict(name='format: argument count, flags and lone %',
         files={'main.sf': "print(pcall(func() return ('%s'):format() end))\n"
                           "print(pcall(func() return ('%d'):format(1, 2) end))\n"
                           "print(pcall(func() return ('%+d'):format(1) end))\n"
                           "print(pcall(func() return ('50% off'):format() end))\n"
                           "print(pcall(func() return ('%d'):format(math.HUGE) end))\n"
                           "print(('%5.1f|%-4d|%03d|%x|%s|100%%'):format(3.14159, 7, 7, 255, 'hi'))"},
         out="false main.sf:1: wrong number of arguments to '%s':format (expected 1, got 0)\n"
             "false main.sf:2: wrong number of arguments to '%d':format (expected 1, got 2)\n"
             "false main.sf:3: '%+d' is not supported in format; use %d, %f, %x or %s with only the - and 0 flags\n"
             "false main.sf:4: '%' is not supported in format; write %% for a literal %\n"
             "false main.sf:5: argument 1 of '%d':format must be an integer for '%d' (got inf); "
             "convert with math.floor() or math.round()\n"
             "  3.1|7   |007|ff|hi|100%"),
    dict(name='os.time date dict: no conversion, integer fields, defaults',
         files={'main.sf': "import os\n"
                           "print(pcall(func() return os.time({year = '2026', month = 1, day = 1}) end))\n"
                           "print(pcall(func() return os.time({year = 2026, month = 1.5, day = 1}) end))\n"
                           "print(pcall(func() return os.time({year = 2026, month = 1}) end))\n"
                           "print(pcall(func() return os.time({year = 1e9, month = 1, day = 1}) end))\n"
                           "let a = os.time({year = 2026, month = 3, day = 1})\n"
                           "let b = os.time({year = 2026, month = 3, day = 1, hour = 12, min = 0, sec = 0})\n"
                           "print(a == b)"},
         out="false main.sf:2: field 'year' of date dict must be a num (got str)\n"
             "false main.sf:3: field 'month' of date dict must be an integer (got 1.5)\n"
             "false main.sf:4: field 'day' missing in date dict\n"
             "false main.sf:5: argument 1 of os.time is a date out of range\n"
             "true"),
    dict(name='os is a standard module a file imports (import os, 명세 7.3)',
         files={'main.sf': "let os = 'esp32'\nprint(os)"},
         out="esp32",
         warnings=[]),
    dict(name='os without import os',
         files={'main.sf': "print(os.time() > 0)"},
         stage='compile',
         errors=["main.sf:1: 'os' is a standard module; add import os at the top of the file"]),
    dict(name="a name 'os' declared below the function (the error a plain name gets, agy)",
         files={'main.sf': "func f() return os.x end\nlet os = {x = 1}\nprint(f())"},
         stage='compile',
         errors=["main.sf:1: 'os' is declared below function 'f'; move it above"]),
    dict(name="a field 'json' without self.",
         files={'main.sf': "class C\n  let json = {x = 1}\n  func f() return json.x end\nend\nprint(C().f())"},
         stage='compile',
         errors=["main.sf:3: 'json' is a field; write self.json"]),
    dict(name="a method 'os' without self.",
         files={'main.sf': "class C\n  func os() return 1 end\n  func f() return os.x end\nend\nprint(C().f())"},
         stage='compile',
         errors=["main.sf:3: 'os' is a method; write self.os(...)"]),
    dict(name="a default reading the parameter 'os' to its right",
         files={'main.sf': "func f(a = os.x, os = {x = 1}) return a end\nprint(f())"},
         stage='compile',
         errors=["main.sf:1: cannot use 'os' in the default of 'a'; a default can use only parameters to its left"]),
    dict(name='code points: surrogates and range',
         files={'main.sf': "print(pcall(str.fromCode, 0xD800))\nprint(pcall(str.fromCode, 0x110000))\n"
                           "print(len(str.fromCode(0x10FFFF)), len('\\u{10FFFF}'))"},
         out="false main.sf:1: argument 1 of str.fromCode must be a code point from 0 to 0x10FFFF, "
             "except 0xD800 to 0xDFFF (got 55296)\n"
             "false main.sf:2: argument 1 of str.fromCode must be a code point from 0 to 0x10FFFF, "
             "except 0xD800 to 0xDFFF (got 1114112)\n"
             "1 1"),
    dict(name='\\u{} escape rejects surrogates',
         files={'main.sf': "print('\\u{D800}')"},
         stage='compile', errors=["main.sf:1: invalid code point in '\\u{D800}'; use 0 to 10FFFF, except D800 to DFFF"]),
    dict(name='json.decode: NaN, Infinity and lone surrogates at their position',
         files={'main.sf': "import json\nprint(pcall(json.decode, 'NaN'))\n"
                           "print(pcall(json.decode, '[1,\\n -Infinity]'))\n"
                           "print(pcall(json.decode, [[\"a\\ud800\"]]))\n"
                           "print(len(json.decode([[\"\\ud83d\\ude00\"]])), json.decode([[\"NaN\"]]))"},
         out="false main.sf:2: invalid JSON at line 1, column 1: expected a value\n"
             "false main.sf:3: invalid JSON at line 2, column 2: expected a value\n"
             "false main.sf:4: invalid JSON at line 1, column 3: invalid escape\n"
             "1 NaN"),

    # hydrogen-검토1 2장: compile-time rules (명세 2.4, 4.2, 4.4, 7.2, 8.5)
    dict(name="'_' may be declared again; '_a' may not",
         files={'main.sf': "func f() return 1, 2 end\nlet _, _ = f()\nfor _, _ in {a = 1} do print(_) end\n"
                           "for _ = 1, 1 do\n    for _ = 1, 1 do print('in') end\nend\nlet _a, _a = f()"},
         stage='compile', errors=["main.sf:7: '_a' is already declared"]),
    dict(name="'_' repeated runs; the last one is visible",
         files={'main.sf': "func f() return 1, 2 end\nlet _, _ = f()\nprint(_)\n"
                           "for _, _ in {a = 1} do print(_) end"},
         out="2\n1"),
    dict(name='field default reads a let declared below the class',
         files={'main.sf': "class C\n    let x = later\nend\nlet later = 1\nprint(C().x)"},
         stage='compile', errors=["main.sf:2: 'later' is declared below class 'C'; move it above"]),
    dict(name='dict literal with nil: compile time if literal, else run time',
         files={'main.sf': "func f() return nil end\nprint(pcall(func() return {x = f()} end))\nlet d = {y = nil}\n"
                           "let e = {z = (nil)}"},
         stage='compile', errors=["main.sf:3: cannot store nil at key 'y' in dict literal; leave the key out",
                                  "main.sf:4: cannot store nil at key 'z' in dict literal; leave the key out"]),
    dict(name='dict literal with a nil from a call',
         files={'main.sf': "func f() return nil end\nprint(pcall(func() return {x = f()} end))"},
         out="false main.sf:2: cannot store nil at key 'x' in dict literal; leave the key out"),
    dict(name='require hint names the module',
         files={'main.sf': "let b = require('ui/button.lua')\nlet x = 'a'\nlet c = require(x)\nprint(b, c)"},
         stage='compile', errors=["main.sf:1: 'require' is not in SofiaScript; write import ui.button at the top "
                                  "of the file",
                                  "main.sf:3: 'require' is not in SofiaScript; use import at the top of the file"]),
    # 바이트코드 4단계(시제품): block-level hoisting inside functions (LOADUNINIT, 바이트코드.md 1.7, 2.1.1)
    dict(name='hoisted local func reads a let before it runs',
         files={'main.sf': "func outer()\n    print(pcall(show))\n    let debug = true\n"
                           "    func show() return debug end\n    print(show())\nend\nouter()"},
         out="false main.sf:4: 'debug' used before its declaration\ntrue"),
    dict(name='hoisted local func writes a let',
         files={'main.sf': "func outer()\n    let count = 0\n    func inc() count = count + 1 end\n"
                           "    inc()\n    inc()\n    print(count)\nend\nouter()"},
         out="2"),
    dict(name='block-level class used before its declaration',
         files={'main.sf': "func make()\n    let f = func() return A end\n    print(pcall(f))\n    class A end\n"
                           "    print(type(f()))\nend\nmake()"},
         out="false main.sf:2: class 'A' used before its declaration\nclass"),
    dict(name='closures in a for-in loop with break',
         files={'main.sf': "let fs = {}\nfor i, v in {10, 20, 30} do\n    fs:push(func() return v + i end)\n"
                           "    if i == 1 then break end\nend\nprint(fs[0](), fs[1](), len(fs))"},
         out="10 21 2"),
    # 바이트코드 4단계: an assignment to the newest local reads its old value (the target register is not a temporary)
    dict(name='assignment to the newest local reads the old value',
         files={'main.sf': "func g(v) return v * 2 end\nfunc f()\n    let x = 3\n    x = 10 - x\n    let y = 5\n"
                           "    y = g(y)\n    let l = {1}\n    l = l[0] + len(l)\n    let s = 'a'\n    s = '<{s}>'\n"
                           "    print(x, y, l, s)\nend\nf()"},
         out="7 10 2 <a>"),
    # Codex 검토(바이트코드 5단계 뒤): multiple assignment keeps the old containers and keys (명세 5.1, 2.1.3)
    dict(name='multiple assignment: index uses the old key',
         files={'main.sf': "func f()\n    let i = 0\n    let a = {10, 20}\n    i, a[i] = 1, 99\n    print(a, i)\nend\nf()"},
         out="{99, 20} 1"),
    dict(name='multiple assignment: field of the old container',
         files={'main.sf': "func f()\n    let a = {x = 1}\n    let old = a\n    a, a.x = {x = 2}, 9\n"
                           "    print(old.x, a.x)\nend\nf()"},
         out="9 2"),
    dict(name='a failed checked read leaves the variable as it was',
         files={'main.sf': "func f()\n    let read\n    func fail()\n        let x = 42\n"
                           "        read = func() return x end\n        x = C\n        class C end\n    end\n"
                           "    print(pcall(fail))\n    print(read())\nend\nf()"},
         out="false main.sf:6: class 'C' used before its declaration\n42"),
    dict(name='numeric for: all three values, then the checks',
         files={'main.sf': "func bad() return nil end\nfunc stop()\n    print('end')\n    return 3\nend\n"
                           "print(pcall(func()\n    for i = bad(), stop() do end\nend))"},
         out="end\nfalse main.sf:7: 'for' start must be a num (got nil)"),
    dict(name='interpolation: toStr error at the string',
         files={'main.sf': "class A\n    func toStr() return 42 end\nend\nlet a = A()\nlet s = 'value {a}'"},
         stage='runtime', errors=["main.sf:5: toStr() must return a str"]),
    dict(name='nan and inf are not list indexes',
         files={'main.sf': "let a = {1}\nlet z = 0\nprint(pcall(func() return a[z / z] end))\n"
                           "print(pcall(func() return a[1 / z] end))\nprint(pcall(func() return ('ab')[1 / z] end))"},
         out="false main.sf:3: list index must be an integer (got nan)\n"
             "false main.sf:4: list index must be an integer (got inf)\n"
             "false main.sf:5: str index must be an integer (got inf)"),
    # 명세 5.5, 바이트코드.md 2.1.23: super finds the method before the arguments
    dict(name='super to a missing method: no argument side effects',
         files={'main.sf': "class A func g() end end\nfunc pick() return A end\n"
                           "func side()\n    print('side')\n    return 1\nend\n"
                           "class B(pick()) func g() super.f(side()) end end\nprint(pcall(func() return B().g() end))"},
         out="false main.sf:7: method 'f' not found in parent class 'A'"),

    dict(name='unused for variable: rename to _',
         files={'main.sf': "func f()\n    for i = 1, 2 do print('x') end\n    let dmg = 3\nend\nf()"},
         out="x\nx",
         warnings=["main.sf:2: 'i' is declared but never used; rename it to _",
                   "main.sf:3: 'dmg' is declared but never used; remove it or rename it to _dmg"]),
    # 명세 7.3 (2026-11-30, discussion/외부-라이브러리와-자원-경로.md): libraries in lib/, import from the base
    # folder, import .a.b from the file's folder, here() bound to each file.
    dict(name='import: lib, base folder, relative, once per file',
         files={'lib/fx/main.sf': 'import util\nimport .sh.blur\nimport lib.tw\nconst at = here\nfunc glow() return \'{util.u()} {blur.b()} {tw.t()} {here("light.png")}\' end', 'lib/fx/util.sf': "print('util body')\nfunc u() return 'U' end", 'lib/fx/sh/blur.sf': 'import .common\nimport util as up\nfunc b() return \'{common.k()}{up.u()} {here("noise.png")}\' end', 'lib/fx/sh/common.sf': "func k() return 'K' end", 'lib/tw/main.sf': "func t() return 'T' end", 'main.sf': 'import a.b\nimport lib.fx\nimport lib.fx.util as fu\nprint(b.v(), fx.glow(), fu.u())', 'a/b.sf': "import .c\nimport a.c as c2\nfunc v() return '{c.w()}{c2.w()}' end", 'a/c.sf': "print('c body')\nfunc w() return 'C' end"},
         out='c body\nutil body\nCC U KU lib/fx/sh/noise.png T lib/fx/light.png U'),
    dict(name='here: per file, as a value, errors',
         files={'lib/fx/main.sf': 'import util\nimport .sh.blur\nimport lib.tw\nconst at = here\nfunc glow() return \'{util.u()} {blur.b()} {tw.t()} {here("light.png")}\' end', 'lib/fx/util.sf': "print('util body')\nfunc u() return 'U' end", 'lib/fx/sh/blur.sf': 'import .common\nimport util as up\nfunc b() return \'{common.k()}{up.u()} {here("noise.png")}\' end', 'lib/fx/sh/common.sf': "func k() return 'K' end", 'lib/tw/main.sf': "func t() return 'T' end", 'main.sf': "import lib.fx\nlet f = fx.at\nprint(here('a.png'), f('z/q.png'), isSame(here, here), isSame(here, f))\nprint(pcall(here, '../x'))\nprint(pcall(here, 'a\\\\b'))\nprint(pcall(here, '/a'))\nprint(pcall(here, 'C:a'))\nprint(pcall(here, 'a//b'))\nprint(pcall(here, ''))\nprint(pcall(here, 'a\\u{0}b'))\nprint(pcall(here, 1))\nprint(pcall(here))\nlet p = 'x/./y'\nprint(pcall(here, p))"},
         out="util body\na.png lib/fx/z/q.png true false\nfalse main.sf:4: invalid path '../x' in here; '.' and '..' cannot be used\nfalse main.sf:5: invalid path 'a\\b' in here; use '/' instead of '\\'\nfalse main.sf:6: invalid path '/a' in here; the path must be relative\nfalse main.sf:7: invalid path 'C:a' in here; the path must be relative\nfalse main.sf:8: invalid path 'a//b' in here; remove the empty part\nfalse main.sf:9: invalid path '' in here; pass a relative path, e.g. 'light.png'\nfalse main.sf:10: argument 1 of here must not contain a NUL character\nfalse main.sf:11: argument 1 of here must be a str (got num)\nfalse main.sf:12: wrong number of arguments to here (expected 1, got 0)\nfalse main.sf:14: invalid path 'x/./y' in here; '.' and '..' cannot be used"),
    dict(name='here: a literal path is checked at compile time',
         files={'main.sf': "print(here('../a.png'))"},
         stage='compile',
         errors=["main.sf:1: invalid path '../a.png' in here; '.' and '..' cannot be used"]),
    dict(name='library run on its own: its folder is the project',
         files={'lib/fx/main.sf': 'import util\nimport .sh.blur\nimport lib.tw\nconst at = here\nfunc glow() return \'{util.u()} {blur.b()} {tw.t()} {here("light.png")}\' end', 'lib/fx/util.sf': "print('util body')\nfunc u() return 'U' end", 'lib/fx/sh/blur.sf': 'import .common\nimport util as up\nfunc b() return \'{common.k()}{up.u()} {here("noise.png")}\' end', 'lib/fx/sh/common.sf': "func k() return 'K' end", 'lib/tw/main.sf': "func t() return 'T' end", 'main.sf': ''},
         start='lib/fx/sh/blur.sf',
         out='util body'),
    dict(name='import .lib is refused',
         files={'main.sf': 'import .lib.fx', 'lib/fx/main.sf': ''},
         stage='compile',
         errors=["main.sf:1: 'lib' cannot follow '.' in an import; write import lib.fx"]),
    dict(name='import ..x is refused',
         files={'main.sf': 'import ..x'},
         stage='compile',
         errors=["main.sf:1: '..' cannot be used in import; write a path from the base folder, e.g. import a.c"]),
    dict(name='import ...x is refused',
         files={'main.sf': 'import ...x'},
         stage='compile',
         errors=["main.sf:1: '...' cannot be used in import; write a path from the base folder, e.g. import a.c"]),
    dict(name='import . needs a name on its line',
         files={'main.sf': 'import .\nprint(1)'},
         stage='compile',
         errors=["main.sf:1: missing module name after '.'; write import .name"]),
    dict(name='import a..b',
         files={'main.sf': 'import a..b'},
         stage='compile',
         errors=["main.sf:1: unexpected '..' in import path; write import a.name"]),
    dict(name='from . import c',
         files={'main.sf': 'from . import c'},
         stage='compile',
         errors=["main.sf:1: 'from' is not in SofiaScript; write import .c at the top of the file"]),
    dict(name='from .c import f, g',
         files={'main.sf': 'from .c import f, g'},
         stage='compile',
         errors=["main.sf:1: 'from' is not in SofiaScript; write import .c (f, g) at the top of the file"]),
    dict(name='from .. import c',
         files={'main.sf': 'from .. import c'},
         stage='compile',
         errors=["main.sf:1: 'from' is not in SofiaScript, and '..' cannot be used in import; write a path from the base folder, e.g. import a.b"]),
    dict(name='relative module not found',
         files={'main.sf': 'import a.b', 'a/b.sf': 'import .c'},
         stage='compile',
         errors=["a/b.sf:1: module '.c' not found (a/c.sf)"]),
    dict(name='relative import, case differs',
         files={'main.sf': 'import .C', 'c.sf': ''},
         stage='compile',
         errors=["main.sf:1: module path 'C.sf' differs in case from 'c.sf'; use import .c"]),
    dict(name='import, case differs',
         files={'main.sf': 'import A.b', 'a/b.sf': ''},
         stage='compile',
         errors=["main.sf:1: module path 'A/b.sf' differs in case from 'a/b.sf'; use import a.b"]),
    dict(name='import lib',
         files={'main.sf': 'import lib'},
         stage='compile',
         errors=["main.sf:1: 'lib' is reserved for libraries; write import lib.name"]),
    dict(name='import lib with lib.sf there',
         files={'main.sf': 'import lib', 'lib.sf': ''},
         stage='compile',
         errors=["main.sf:1: 'lib' is reserved for libraries; rename lib.sf"]),
    dict(name='a library named main',
         files={'main.sf': 'import lib.main'},
         stage='compile',
         errors=["main.sf:1: a library cannot be named 'main'; choose another name"]),
    dict(name='library not found',
         files={'main.sf': 'import lib.fx'},
         stage='compile',
         errors=["main.sf:1: library 'fx' not found (lib/fx/main.sf)"]),
    dict(name='library as a file',
         files={'main.sf': 'import lib.fx', 'lib/fx.sf': ''},
         stage='compile',
         errors=["main.sf:1: library 'fx' is a file; move it to lib/fx/main.sf"]),
    dict(name='library as a file and a folder',
         files={'main.sf': 'import lib.fx', 'lib/fx.sf': '', 'lib/fx/main.sf': ''},
         stage='compile',
         errors=["main.sf:1: library 'fx' has both lib/fx.sf and lib/fx/main.sf; remove lib/fx.sf"]),
    dict(name='library without main.sf',
         files={'main.sf': 'import lib.fx', 'lib/fx/util.sf': ''},
         stage='compile',
         errors=["main.sf:1: library 'fx' has no main.sf; add lib/fx/main.sf"]),
    dict(name='library entry spelled Main.sf',
         files={'main.sf': 'import lib.fx', 'lib/fx/Main.sf': ''},
         stage='compile',
         errors=["main.sf:1: library entry 'lib/fx/Main.sf' differs in case from 'lib/fx/main.sf'; rename it to main.sf"]),
    dict(name='library name, case differs',
         files={'main.sf': 'import lib.Fx', 'lib/fx/main.sf': ''},
         stage='compile',
         errors=["main.sf:1: module path 'lib/Fx' differs in case from 'lib/fx'; use import lib.fx"]),
    dict(name='library entry as lib.fx.main',
         files={'main.sf': 'import lib.fx.main as m', 'lib/fx/main.sf': ''},
         stage='compile',
         errors=["main.sf:1: library entry point cannot be imported as 'lib.fx.main'; write import lib.fx"]),
    dict(name="a library's own lib/",
         files={'main.sf': 'import lib.fx.lib.tw.main as t', 'lib/fx/main.sf': '', 'lib/fx/lib/tw/main.sf': ''},
         stage='compile',
         errors=["main.sf:1: lib/fx/lib/ holds the library's own dependencies; write import lib.tw"]),
    dict(name='a library naming itself',
         files={'main.sf': 'import lib.fx', 'lib/fx/main.sf': 'import lib.fx.util', 'lib/fx/util.sf': ''},
         stage='compile',
         errors=["lib/fx/main.sf:1: library 'fx' cannot import itself through lib; write import util"]),
    dict(name='a library does not see project files',
         files={'main.sf': 'import lib.fx', 'lib/fx/main.sf': 'import tween', 'tween.sf': ''},
         stage='compile',
         errors=["lib/fx/main.sf:1: module 'tween' not found (lib/fx/tween.sf)"]),
    dict(name='a library file named like a standard module',
         files={'main.sf': 'import lib.fx', 'lib/fx/main.sf': 'import json', 'lib/fx/json.sf': ''},
         stage='compile',
         errors=["lib/fx/main.sf:1: module 'json' is both a standard module and lib/fx/json.sf; rename the file"]),
    dict(name='import .json',
         files={'main.sf': 'import .json', 'json.sf': ''},
         stage='compile',
         errors=["main.sf:1: module 'json' is both a standard module and json.sf; rename the file"]),
    dict(name='import .math',
         files={'main.sf': 'import .math', 'math.sf': ''},
         stage='compile',
         errors=["main.sf:1: module 'math' is both a built-in module and math.sf; rename the file"]),
    dict(name='circular through a relative import',
         files={'main.sf': 'import a.b', 'a/b.sf': 'import .b'},
         stage='compile',
         errors=['a/b.sf:1: circular import: main -> a.b -> a.b']),
    dict(name='the start file imports itself',
         files={'main.sf': '', 'a/b.sf': 'import .b as again'},
         start='a/b.sf',
         stage='compile',
         errors=['a/b.sf:1: circular import: a.b -> a.b']),
    dict(name='circular through a library entry',
         files={'main.sf': 'import lib.fx', 'lib/fx/main.sf': 'import util', 'lib/fx/util.sf': 'import main as fx'},
         stage='compile',
         errors=['lib/fx/util.sf:1: circular import: main -> lib.fx -> lib.fx.util -> lib.fx']),
    dict(name='a start file directly in lib/',
         files={'main.sf': '', 'lib/probe.sf': ''},
         start='lib/probe.sf',
         stage='compile',
         errors=["lib/probe.sf:1: library 'probe' is a file; move it to lib/probe/main.sf"]),
    dict(name='a start file in a library without main.sf',
         files={'main.sf': '', 'lib/fx/x.sf': ''},
         start='lib/fx/x.sf',
         stage='compile',
         errors=["lib/fx/x.sf:1: library 'fx' has no main.sf; add lib/fx/main.sf"]),
    # 2026-12-01 review of the import work: each of these was wrong or untested.
    dict(name='a variable named from, then a dot, is not an import line',
         files={'main.sf': "let from = {x = 1}\nfrom.x = 2\nprint(from.x)"},
         out='2'),
    dict(name='import .json with no json.sf: not found, not a clash',
         files={'main.sf': 'import .json'},
         stage='compile',
         errors=["main.sf:1: module '.json' not found (json.sf)"]),
    # lib is the libraries' folder only right under the base folder (decided 2026-12-01): a folder named
    # lib anywhere else is a folder like the rest, by either spelling, and one module.
    dict(name='.lib in a folder that is not the base folder is an ordinary folder',
         files={'main.sf': 'import ui.panel\nimport ui.lib.helper as h2\nprint(panel.v(), h2.h())',
                'ui/panel.sf': "import .lib.helper\nfunc v() return helper.h() end",
                'ui/lib/helper.sf': "print('helper body')\nfunc h() return 'H' end"},
         out='helper body\nH H'),
    dict(name=".lib in a library's subfolder is an ordinary folder too",
         files={'main.sf': 'import lib.fx\nprint(fx.v())',
                'lib/fx/main.sf': "import .sh.a\nfunc v() return a.v() end",
                'lib/fx/sh/a.sf': "import .lib.b\nfunc v() return b.w() end",
                'lib/fx/sh/lib/b.sf': "func w() return here('t.png') end"},
         out='lib/fx/sh/lib/t.png'),
    dict(name="a library file cannot enter its own lib/ (its dependencies when run alone)",
         files={'main.sf': 'import lib.fx', 'lib/fx/main.sf': 'import .lib.tw.main as t',
                'lib/fx/lib/tw/main.sf': ''},
         stage='compile',
         errors=["lib/fx/main.sf:1: 'lib' cannot follow '.' in an import; write import lib.tw.main"]),
    dict(name='from .lib import fx never suggests import .lib',
         files={'main.sf': 'from .lib import fx as f'},
         stage='compile',
         errors=["main.sf:1: 'from' is not in SofiaScript; write import lib.fx as f at the top of the file"]),
    dict(name='from .lib.fx import names',
         files={'main.sf': 'from .lib.fx import glow, b'},
         stage='compile',
         errors=["main.sf:1: 'from' is not in SofiaScript; write import lib.fx (glow, b) at the top of the file"]),
    dict(name='import a. with the name on the next line',
         files={'main.sf': 'import a.\nprint(1)'},
         stage='compile',
         errors=["main.sf:1: missing module name after '.'; write import a.name"]),
    dict(name='import .end: a reserved word',
         files={'main.sf': 'import .end'},
         stage='compile',
         errors=["main.sf:1: 'end' is a reserved word; choose another name"]),
    dict(name="here in a library class's field default and method, made by the app",
         files={'main.sf': "import lib.fx (Glow)\nlet g = Glow()\nprint(g.img, g.pick('a.png'))\n"
                           "let l = {'a.png', 'b/c.png'}\nprint(l:map(here))",
                'lib/fx/main.sf': "class Glow\n    let img = here('light.png')\n"
                                  "    func pick(n) return here(n) end\nend"},
         out="lib/fx/light.png lib/fx/a.png\n{'a.png', 'b/c.png'}"),
    dict(name='import (*) is refused',
         files={'main.sf': 'import .geom (area, *)', 'geom.sf': 'func area() end'},
         stage='compile',
         errors=["main.sf:1: '*' is not used in import; write import .geom, or list the names: "
                 "import .geom (name1, name2)"]),
    dict(name='two spellings bind one name twice',
         files={'main.sf': 'import a.b\nimport .a.b\nprint(b.n)', 'a/b.sf': 'let n = 1'},
         stage='compile',
         errors=["main.sf:2: 'b' is already declared"]),
    dict(name='interpolation forbids line comment',
         files={'main.sf': "print('hello {1 -- } world')"},
         stage='compile',
         errors=['main.sf:1: comments are not allowed inside string interpolation']),
    dict(name='interpolation forbids block comment',
         files={'main.sf': "print('val = {1 --[[ } ]] + 2}')"},
         stage='compile',
         errors=['main.sf:1: comments are not allowed inside string interpolation']),
    dict(name='interpolation allows -- inside string literals',
         files={'main.sf': "print('a={\"--\"} b={[[--]]} c={1 - -2}')"},
         out='a=-- b=-- c=3'),
    dict(name='deep nested container ==, toStr, interpolation, contains and pcall',
         files={'main.sf': (
             "let a = {}\n"
             "let b = {}\n"
             "for i = 1, 1200 do\n"
             "    a = {a}\n"
             "    b = {b}\n"
             "end\n"
             "print(a == a, a == b, {a}:contains(b))\n"
             "let s = toStr(a)\n"
             "print(len(s), s == '{a}')\n"
             "let ok, eq = pcall(func() return a == b end)\n"
             "let ok2, s2 = pcall(func() return toStr(a) end)\n"
             "print(ok, eq, ok2, len(s2))"
         )},
         out='true true true\n2402 true\ntrue true true 2402'),
]


import regression_neon  # noqa: E402  (the Neon review of 2026-12-01: its own file, written by a script)

CASES += regression_neon.CASES
import regression_modules  # noqa: E402  (bit and file, 2026-12-01)

CASES += regression_modules.CASES
import regression_ccalls  # noqa: E402  (calls through C, one inside another: 200, 2026-12-01)

CASES += regression_ccalls.CASES


def run_case(case):
    with tempfile.TemporaryDirectory() as d:
        for name, src in case['files'].items():
            p = os.path.join(d, *name.split('/'))
            os.makedirs(os.path.dirname(p), exist_ok=True)
            if isinstance(src, bytes):              # bytes as they are: a file that is not UTF-8
                with open(p, 'wb') as f:
                    f.write(src + b'\n')
                continue
            with open(p, 'w', encoding='utf-8') as f:
                f.write(src + '\n')
        buf = io.StringIO()
        host = case['host']() if case.get('host') else None
        res = run_file(os.path.join(d, *case.get('start', 'main.sf').split('/')), out=buf, host=host)
    return buf.getvalue().rstrip('\n'), res


def main(argv):
    verbose = '-v' in argv
    passed = 0
    for case in CASES:
        out, res = run_case(case)
        want_out = case.get('out', '')
        want_stage = case.get('stage', 'ok')
        want_errors = case.get('errors', [])
        ok = out == want_out and res.stage == want_stage and res.errors == want_errors
        if 'warnings' in case:
            ok = ok and res.warnings == case['warnings']
        if ok:
            passed += 1
            continue
        print(f'FAIL {case["name"]}')
        if verbose:
            if out != want_out:
                print(f'     out:  {out!r}\n     want: {want_out!r}')
            if res.stage != want_stage or res.errors != want_errors:
                print(f'     stage/errors: {res.stage} {res.errors}\n     want:         {want_stage} {want_errors}')
            if 'warnings' in case and res.warnings != case['warnings']:
                print(f'     warnings: {res.warnings}\n     want:     {case["warnings"]}')
    print(f'회귀 시험: {passed}/{len(CASES)} 통과')
    return 0 if passed == len(CASES) else 1


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main(sys.argv[1:]))
