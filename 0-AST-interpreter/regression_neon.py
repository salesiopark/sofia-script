"""Regression cases from the Neon review of 2026-12-01 (discussion/reviews/2026-12-01-neon-rev1.md):
one short program for each finding that was fixed, with the whole result pinned. Written by a
script from the programs used to reproduce the findings; regression_tests.py runs them with
its own cases. The names carry the review's section numbers.
"""

CASES = [{'name': 'neon 1.3 list literal: a call ends a batch that is not the last',
  'files': {'main.sf': 'func f() return 7 end\n'
                       'let l = {1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, '
                       '1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, f(), 2}\n'
                       'print(len(l), l[49], l[50])'},
  'out': '51 7 2'},
 {'name': 'neon 1.3b list literal: 50 then a call then more',
  'files': {'main.sf': 'func f() return 7, 8 end\n'
                       'let l = {1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, '
                       '1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, '
                       '1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, '
                       '1, 1, 1, 1, 1, 1, 1, 1, 1, f(), 2, f()}\n'
                       'print(len(l), l[99], l[100], l[101], l[102])'},
  'out': '103 7 2 7 8'},
 {'name': 'neon 1.4 repeated _ captured by a hoisted func',
  'files': {'main.sf': 'func test()\n'
                       '    let _ = 1\n'
                       '    func f() return _ end\n'
                       '    let _ = 2\n'
                       '    return f()\n'
                       'end\n'
                       'print(test())'},
  'out': '1'},
 {'name': 'neon 1.4b module level: f() before let _',
  'files': {'main.sf': 'print(pcall(f))\nlet _ = 1\nfunc f() return _ end\nlet _ = 2\nprint(f())'},
  'out': "false main.sf:3: '_' used before its declaration\n1"},
 {'name': 'neon 1.5.1 a lone backslash at the end of the file',
  'files': {'main.sf': "let s = 'abc\\"},
  'stage': 'compile',
  'errors': ['main.sf:1: unfinished string; close it on the same line, or use [[ ]] for multiple lines']},
 {'name': 'neon 1.5.2a superscript two as a number',
  'files': {'main.sf': 'let x = ²\nprint(x)'},
  'stage': 'compile',
  'errors': ["main.sf:1: unexpected character '²'"]},
 {'name': 'neon 1.5.2b arabic-indic digits',
  'files': {'main.sf': 'let x = ١٢\nprint(x)'},
  'stage': 'compile',
  'errors': ["main.sf:1: unexpected character '١'"]},
 {'name': 'neon 1.5.3a a huge hex literal',
  'files': {'main.sf': 'print(0xffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff)'},
  'out': 'inf'},
 {'name': 'neon 1.5.3b toNum of a huge hex string',
  'files': {'main.sf': "print(pcall(toNum, '0x{'f':rep(300)}'))"},
  'out': 'true inf'},
 {'name': 'neon 1.5.3c toNum of 400 digits in base 10',
  'files': {'main.sf': "print(pcall(toNum, '9':rep(400), 10))"},
  'out': 'true inf'},
 {'name': 'neon 1.5.4 a source file that is not UTF-8',
  'files': {'main.sf': b"print('\xff')"},
  'stage': 'compile',
  'errors': ['main.sf:1: invalid UTF-8 in source file']},
 {'name': 'neon 1.5.5 a class declared inside a child class init',
  'files': {'main.sf': 'class A\n'
                       '    func init() end\n'
                       'end\n'
                       'class B(A)\n'
                       '    func init()\n'
                       '        super.init()\n'
                       '        class C\n'
                       '            let v = 1\n'
                       '        end\n'
                       '        print(C().v)\n'
                       '    end\n'
                       'end\n'
                       'let b = B()\n'
                       'print(isObj(b, A))'},
  'out': '1\ntrue'},
 {'name': 'neon 1.5.6 toStr adds a key to the dict being written',
  'files': {'main.sf': 'class Evil\n'
                       '    let d\n'
                       '    func init(d) self.d = d end\n'
                       '    func toStr()\n'
                       '        self.d.b = 2\n'
                       "        return 'evil'\n"
                       '    end\n'
                       'end\n'
                       'let d = {=}\n'
                       'd.a = Evil(d)\n'
                       'print(pcall(toStr, d))\n'
                       'print(len(d))'},
  'out': 'false main.sf:5: cannot add or remove dict keys while looping over it; loop over d:keys()\n1'},
 {'name': 'neon 1.5.6b toStr removes a key of the dict being written',
  'files': {'main.sf': 'class Evil\n'
                       '    let d\n'
                       '    func init(d) self.d = d end\n'
                       '    func toStr()\n'
                       "        self.d:remove('z')\n"
                       "        return 'evil'\n"
                       '    end\n'
                       'end\n'
                       'let d = {z = 1}\n'
                       'd.a = Evil(d)\n'
                       'print(pcall(toStr, d))\n'
                       'print(len(d))'},
  'out': 'false main.sf:5: cannot add or remove dict keys while looping over it; loop over d:keys()\n2'},
 {'name': 'neon 1.5.6c toStr pushes to the list being written',
  'files': {'main.sf': 'class Evil\n'
                       '    let l\n'
                       '    func init(l) self.l = l end\n'
                       '    func toStr()\n'
                       '        self.l:push(1)\n'
                       "        return 'evil'\n"
                       '    end\n'
                       'end\n'
                       'let l = {}\n'
                       'l:push(Evil(l))\n'
                       'print(pcall(toStr, l))\n'
                       'print(len(l))'},
  'out': 'false main.sf:5: cannot change list length while looping over it; loop over self.l:copy(), or remove '
         'backwards with a numeric for\n'
         '1'},
 {'name': 'neon 1.5.7 format with a 4301-digit width',
  'files': {'main.sf': "print(pcall(func() return '%1{'0':rep(4300)}d':format(1) end))"},
  'out': 'false main.sf:1: '
         "'%10000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000d' "
         'is not supported in format; width and precision go up to 99'},
 {'name': 'neon 1.6a C calls: toStr that calls toStr',
  'files': {'main.sf': 'class A\n'
                       '    func toStr()\n'
                       '        return toStr(self)\n'
                       '    end\n'
                       'end\n'
                       'print(pcall(toStr, A()))'},
  'out': 'false main.sf:3: stack overflow; check for recursion that never stops'},
 {'name': 'neon 1.6b C calls: map that calls map',
  'files': {'main.sf': 'func f(x)\n    return {x}:map(f)\nend\nprint(pcall(f, 1))'},
  'out': 'false main.sf:2: stack overflow; check for recursion that never stops'},
 {'name': 'neon 1.6c C calls: sort less that sorts',
  'files': {'main.sf': 'func less(a, b)\n'
                       '    let l = {2, 1}\n'
                       '    l:sort(less)\n'
                       '    return a < b\n'
                       'end\n'
                       'print(pcall(less, 1, 2))'},
  'out': 'false main.sf:3: stack overflow; check for recursion that never stops'},
 {'name': 'neon 1.6d C calls: field default that makes its own class',
  'files': {'main.sf': 'class A\n    let c = A()\nend\nprint(pcall(A))'},
  'out': 'false main.sf:2: stack overflow; check for recursion that never stops'},
 {'name': 'neon 2.1a % with inf and nan',
  'files': {'main.sf': 'let inf = math.HUGE\n'
                       'let nan = 0 / 0\n'
                       'print(nan % inf, inf % inf, -inf % inf, inf % -inf, -inf % -inf)\n'
                       'print(5 % inf, -5 % inf, 5 % -inf, -5 % -inf, 0 % inf, 0 % -inf)\n'
                       'print(inf % 5, nan % 5, 5 % nan, 5.5 % 2, -5.5 % 2, 5.5 % -2)'},
  'out': 'nan nan nan nan nan\n5 inf -inf -5 0 0\nnan nan nan 1.5 0.5 -0.5'},
 {'name': 'neon 2.1b math.round',
  'files': {'main.sf': 'print(math.round(0.49999999999999994), math.round(4503599627370497), '
                       'math.round(-0.49999999999999994))\n'
                       'print(math.round(2.5), math.round(-2.5), math.round(0.5), math.round(-0.5), '
                       'math.round(1e300), math.round(-0.4))'},
  'out': '0 4.5035996273705e+15 0\n3 -3 1 -1 1e+300 0'},
 {'name': 'neon 2.1c math.pow',
  'files': {'main.sf': 'print(math.pow(0, -1), math.pow(-0.0, -3), math.pow(-1e200, 3), math.pow(2, 0.5), '
                       'math.pow(-8, 1 / 3))\n'
                       'print(math.pow(-2, 3), math.pow(-2, 2), math.pow(0, 0), math.pow(1e200, 2), math.pow(-1e200, '
                       '2), math.pow(2, -1))'},
  'out': 'inf -inf -inf 1.4142135623731 nan\n-8 4 1 inf inf 0.5'},
 {'name': 'neon 2.2a class field: let x, y = pair()',
  'files': {'main.sf': 'func pair() return 1, 2 end\n'
                       'class P\n'
                       '    let x, y = pair()\n'
                       'end\n'
                       'let p = P()\n'
                       'print(p.x, p.y)'},
  'out': '1 2'},
 {'name': 'neon 2.2b class field: let x = 1, side()',
  'files': {'main.sf': 'func side()\n'
                       "    print('side')\n"
                       '    return 9\n'
                       'end\n'
                       'class Q\n'
                       '    let x = 1, side()\n'
                       'end\n'
                       'print(Q().x)'},
  'out': 'side\n1'},
 {'name': 'neon 2.2c assigning a let before its declaration runs',
  'files': {'main.sf': 'print(pcall(setX))\nlet x = 1\nfunc setX() x = 5 end\nprint(x)'},
  'out': "false main.sf:3: 'x' used before its declaration\n1"},
 {'name': 'neon 2.2d the same with +=',
  'files': {'main.sf': 'print(pcall(bump))\nlet x = 1\nfunc bump() x += 5 end\nprint(x)'},
  'out': "false main.sf:3: 'x' used before its declaration\n1"},
 {'name': 'neon 2.3.1 position capture as a back reference',
  'files': {'main.sf': "print('aaab':match('()a%1'))\nprint('axy':match('()a%1'))\nprint('aab':gsub('()a%1', 'X'))"},
  'stage': 'runtime',
  'errors': ['main.sf:1: invalid capture index']},
 {'name': 'neon 2.3.2 gsub replacement ending in %',
  'files': {'main.sf': "print(pcall(func() return 'a':gsub('a', '100%') end))"},
  'out': "false main.sf:1: invalid use of '%' in replacement string"},
 {'name': 'neon 2.3.3 kelvin sign',
  'files': {'main.sf': "print(toNum('\\u{212A}', 36))\n"
                       "print('a':match('%\\u{212A}'))\n"
                       "print('k':match('%\\u{212A}'))"},
  'out': 'nil\nnil\nnil'},
 {'name': 'neon 2.3.4 toNum precision',
  'files': {'main.sf': "print(toNum('9':rep(50), 10))\n"
                       "print(toNum('1{'0':rep(308)}', 10))\n"
                       "print(toNum('17976931348623157{'0':rep(292)}', 10))\n"
                       "print(toNum('z':rep(50), 36))\n"
                       "print(toNum('9007199254740993', 10), toNum('123456789012345678901234567890', 10))"},
  'out': '1e+50\n1e+308\n1.7976931348623e+308\n6.5331862350007e+77\n9.007199254741e+15 1.2345678901235e+29'},
 {'name': 'neon 2.3.5 negative arguments and format bounds',
  'files': {'main.sf': "print(pcall(toNum, '10', -2))\n"
                       'print(pcall(str.fromCode, -1))\n'
                       "print(pcall(toNum, '10', 1))\n"
                       "print(pcall(func() return '%d':format(math.pow(2, 60)) end))\n"
                       "print(pcall(func() return '%x':format(math.pow(2, 60)) end))\n"
                       "print(pcall(func() return '%05s':format('hi') end))"},
  'out': 'false main.sf:1: argument 2 of toNum must be from 2 to 36 (got -2)\n'
         'false main.sf:2: argument 1 of str.fromCode must be a code point from 0 to 0x10FFFF, except 0xD800 to '
         '0xDFFF (got -1)\n'
         'false main.sf:3: argument 2 of toNum must be from 2 to 36 (got 1)\n'
         'true 1152921504606846976\n'
         'true 1000000000000000\n'
         "false main.sf:6: '%05s' is not supported in format; the 0 flag is for %d, %f and %x"},
 {'name': 'neon 2.3.6a json \\u at the end',
  'files': {'main.sf': 'import json\n'
                       'print(pcall(json.decode, [["\\u1234]]))\n'
                       'print(pcall(json.decode, [["\\uD800\\uDC00]]))\n'
                       'print(pcall(json.decode, [["\\u12]]))'},
  'out': 'false main.sf:2: invalid JSON at line 1, column 1: unfinished string\n'
         'false main.sf:3: invalid JSON at line 1, column 1: unfinished string\n'
         'false main.sf:4: invalid JSON at line 1, column 2: invalid escape'},
 {'name': 'neon 2.3.6b json lone surrogate in a null key; order of errors',
  'files': {'main.sf': 'import json\n'
                       'print(pcall(json.decode, [[{"\\ud800": null}]]))\n'
                       'print(pcall(json.decode, \'["\\\\ud800",{\'[\':rep(200)}{\']\':rep(201)}\'))\n'
                       'print(pcall(json.decode, [[{"a": null, "a": 1, "b": 2, "b": 3}]]))'},
  'out': 'false main.sf:2: invalid JSON at line 1, column 3: invalid escape\n'
         'false main.sf:3: invalid JSON at line 1, column 3: invalid escape\n'
         "false main.sf:4: duplicate key 'a' in JSON"},
 {'name': 'neon 2.3.6c json trailing comma',
  'files': {'main.sf': 'import json\n'
                       "print(pcall(json.decode, '[1,]'))\n"
                       'print(pcall(json.decode, \'\\{"a": 1,\\}\'))'},
  'out': 'false main.sf:2: invalid JSON at line 1, column 4: expected a value\n'
         'false main.sf:3: invalid JSON at line 1, column 9: expected a key in double quotes'},
 {'name': 'neon 2.4.L1 nested quotes in an interpolation',
  'files': {'main.sf': 'print("a {\'b {\'}\'} c\'}")'},
  'stage': 'compile',
  'errors': ["main.sf:1: unescaped '}' in a string; write \\} for a literal brace"]},
 {'name': 'neon 2.4.L1b',
  'files': {'main.sf': 'let d = {=}\nd[\'}\'] = 3\nprint("a {\'b {d[\'}\']} c\'}")'},
  'stage': 'compile',
  'errors': ["main.sf:2: unescaped '}' in a string; write \\} for a literal brace"]},
 {'name': 'neon 2.4.L2 an unclosed quote inside an interpolation',
  'files': {'main.sf': "let x = 1\nlet d = {\n    a = 'hello {x'\n}\nprint(d)"},
  'stage': 'compile',
  'errors': ["main.sf:3: unescaped '{' in a string; write \\{ for a literal brace"]},
 {'name': 'neon 2.4.L3 a multi-line long string inside a short string',
  'files': {'main.sf': "print('a {[[x\ny]]} b')"},
  'stage': 'compile',
  'errors': ['main.sf:1: unfinished string; close it on the same line, or use [[ ]] for multiple lines']},
 {'name': 'neon 2.4.L4 LONG_HINT with another long string on the line',
  'files': {'main.sf': "let a = [[ok]] + '\\q' + [[ok2]]"},
  'stage': 'compile',
  'errors': ["main.sf:1: unknown escape '\\q'; write \\\\ for a backslash"]},
 {'name': 'neon 2.4.P1a two imports on one line',
  'files': {'main.sf': 'import json import os\nprint(1)'},
  'stage': 'compile',
  'errors': ['main.sf:1: two statements on one line; put each on its own line']},
 {'name': 'neon 2.4.P1b import then a statement on one line',
  'files': {'main.sf': 'import json print(1)'},
  'stage': 'compile',
  'errors': ['main.sf:1: two statements on one line; put each on its own line']},
 {'name': 'neon 2.4.P2a a statement after a multi-line long string',
  'files': {'main.sf': 'let a = [[x\ny]] let b = 1\nprint(a, b)'},
  'stage': 'compile',
  'errors': ['main.sf:2: two statements on one line; put each on its own line']},
 {'name': 'neon 2.4.P2b a statement after a string with an escaped newline',
  'files': {'main.sf': "let a = 'x\\\ny' let b = 1\nprint(a, b)"},
  'stage': 'compile',
  'errors': ['main.sf:2: two statements on one line; put each on its own line']},
 {'name': 'neon 2.4.P3 import and its path on two lines',
  'files': {'main.sf': 'import\njson\nprint(1)'},
  'stage': 'compile',
  'errors': ["main.sf:1: missing module name after 'import'; write import name"]},
 {'name': 'neon 2.4.N1 a variable named repeat',
  'files': {'main.sf': 'let repeat = 1\nrepeat += 1\nprint(repeat)'},
  'out': '2'},
 {'name': 'neon 2.4.N1b',
  'files': {'main.sf': 'let repeat, x = 0, 0\nrepeat, x = 1, 2\nprint(repeat, x)'},
  'out': '1 2'},
 {'name': 'neon 2.4.N2 a declared use',
  'files': {'main.sf': 'func use(item) return item end\nlet geom = 1\nuse geom'},
  'stage': 'compile',
  'errors': ['main.sf:3: call needs parentheses; write use(geom)']},
 {'name': 'neon 2.4.N2b a declared local',
  'files': {'main.sf': 'let local = 1\nlet x = 2\nlocal x'},
  'stage': 'compile',
  'errors': ['main.sf:3: call needs parentheses; write local(x)']},
 {'name': 'neon 2.4.N3 (x) = 2',
  'files': {'main.sf': 'let x = 1\n(x) = 2\nprint(x)'},
  'stage': 'compile',
  'errors': ['main.sf:2: syntax error: cannot assign to this expression']},
 {'name': 'neon 2.4.C1a a parameter named global',
  'files': {'main.sf': 'func f(global) return global end\nprint(f(1))'},
  'stage': 'compile',
  'errors': ["main.sf:1: cannot declare 'global'"]},
 {'name': 'neon 2.4.C1b a rest parameter named global',
  'files': {'main.sf': 'func f(...global) return global end\nprint(f(1))'},
  'stage': 'compile',
  'errors': ["main.sf:1: cannot declare 'global'"]},
 {'name': 'neon 2.4.C1c parameters _ and _',
  'files': {'main.sf': 'func f(_, _, x) return x end\nprint(f(1, 2, 3))'},
  'out': '3'},
 {'name': 'neon 2.4.C2 a default reading the rest parameter',
  'files': {'main.sf': 'let args = 9\nfunc f(a = args, ...args) return a end\nprint(f())'},
  'stage': 'compile',
  'errors': ["main.sf:2: cannot use 'args' in the default of 'a'; a default can use only parameters to its left"],
  'warnings': ["main.sf:2: 'args' shadows an outer local (line 1); rename one of them"]},
 {'name': 'neon 2.4.C3a let of a parameter name',
  'files': {'main.sf': 'func f(x)\n    let x = 2\n    return x\nend\nprint(f(1))'},
  'stage': 'compile',
  'errors': ["main.sf:2: 'x' is already declared"]},
 {'name': 'neon 2.4.C3b let of the for variable',
  'files': {'main.sf': 'for i = 1, 1 do\n    let i = 10\n    print(i)\nend'},
  'stage': 'compile',
  'errors': ["main.sf:2: 'i' is already declared"],
  'warnings': ["main.sf:1: 'i' is declared but never used; rename it to _"]},
 {'name': 'neon 2.4.C4a a later let of a built-in name',
  'files': {'main.sf': 'func f() print(1) end\nlet print = 2\nf()'},
  'out': '1',
  'warnings': ["main.sf:2: 'print' shadows a built-in name"]},
 {'name': 'neon 2.4.C4b an outer name, with a later inner let',
  'files': {'main.sf': 'let x = 1\ndo\n    func f() return x end\n    let x = 2\n    print(f(), x)\nend'},
  'out': '1 2',
  'warnings': ["main.sf:4: 'x' shadows an outer local (line 1); rename one of them"]},
 {'name': 'neon 2.4.E1 assigning to a method of a known class',
  'files': {'main.sf': 'class E\n    let hp = 1\n    func hit() end\n    func f() self.hit = 1 end\nend\nprint(1)'},
  'stage': 'compile',
  'errors': ["main.sf:4: cannot assign to method 'hit' of E"]},
 {'name': 'neon 2.4.E2 an imported class by module name as a parent',
  'files': {'main.sf': 'import geom\nclass Sub(geom.Vec)\n    func f() return self.nope end\nend\nprint(geom.Vec.x)',
            'geom.sf': 'class Vec\n    let x = 0\nend'},
  'stage': 'compile',
  'errors': ["main.sf:3: field 'nope' not found in Sub obj",
             "main.sf:5: class 'Vec' has no fields; use an obj field or a module-level name"]},
 {'name': 'neon 2.4.E3 an imported module name that is also a field',
  'files': {'main.sf': 'import json\n'
                       'class A\n'
                       '    let json = 1\n'
                       '    func f() return json.encode(1) end\n'
                       'end\n'
                       'print(A().f())'},
  'stage': 'compile',
  'errors': ["main.sf:4: 'json' is a field; write self.json"]},
 {'name': 'neon 2.4.E4 a private member of a built-in module',
  'files': {'main.sf': 'print(math._foo)'},
  'stage': 'compile',
  'errors': ["main.sf:1: '_foo' is private to module 'math'"]},
 {'name': 'neon 2.4.M1 looping over an object',
  'files': {'main.sf': 'class O end\nprint(pcall(func() for x in O() do print(x) end end))'},
  'out': 'false main.sf:2: cannot loop over an obj'},
 {'name': 'neon 2.4.M2 colon call on an object',
  'files': {'main.sf': 'class O end\n'
                       'let o = O()\n'
                       'print(pcall(func() return o:push(1) end))\n'
                       'func mk() return O() end\n'
                       'print(pcall(func() return mk():push(1) end))'},
  'out': "false main.sf:3: obj value cannot use ':'; use o.push(...)\n"
         "false main.sf:5: obj value cannot use ':'; use mk().push(...)"},
 {'name': 'neon 2.4.M3 import of a let from a nested module',
  'files': {'main.sf': 'import ui.state (count)\nprint(count)', 'ui/state.sf': 'let count = 0'},
  'stage': 'compile',
  'errors': ["main.sf:1: 'count' is a let in module 'ui.state'; read it as state.count",
             "main.sf:2: undeclared variable 'count'"]},
 {'name': 'neon 2.4.M4 a field of an empty list literal',
  'files': {'main.sf': 'print({}.a)'},
  'stage': 'compile',
  'errors': ["main.sf:1: list value has no field 'a'; an empty dict is {=}, not {}"]},
 {'name': 'neon nested 1', 'files': {'main.sf': 'print("a {\'b {\'x\'} c\'}")'}, 'out': 'a b x c'},
 {'name': 'neon nested 2 escaped brace', 'files': {'main.sf': 'print("a {\'b {\'\\}\'} c\'}")'}, 'out': 'a b } c'},
 {'name': 'neon nested 3 index',
  'files': {'main.sf': 'let d = {=}\nd[\'k\'] = 3\nprint("a {\'b {d[\'k\']} c\'}")'},
  'out': 'a b 3 c'},
 {'name': 'neon nested 4 same quotes', 'files': {'main.sf': "print('a {'b {'x'} c'} d')"}, 'out': 'a b x c d'},
 {'name': 'neon nested 5 literal in a slot',
  'files': {'main.sf': "print('{{1, 2}}', '목록 { {1, 2} }', '{ {a = 1} }')"},
  'out': '{1, 2} 목록 {1, 2} {a = 1}'},
 {'name': 'neon nested 6 long string in a slot', 'files': {'main.sf': "print('x {[[a}b]]} y')"}, 'out': 'x a}b y'},
 {'name': 'neon nested 7 escaped quote in an inner string',
  'files': {'main.sf': 'print(\'a {"q\\"{1}"} b\')'},
  'out': 'a q"1 b'},
 {'name': 'neon nested 8 three levels',
  'files': {'main.sf': "print('1 {'2 {'3 {'4'} 3'} 2'} 1')"},
  'out': '1 2 3 4 3 2 1'},
 {'name': 'neon nested 9 comment char in inner string',
  'files': {'main.sf': "print('a {'--x'} b')"},
  'out': 'a --x b'},
 {'name': 'neon bad 1 unclosed slot',
  'files': {'main.sf': "print('a {1')"},
  'stage': 'compile',
  'errors': ["main.sf:1: unescaped '{' in a string; write \\{ for a literal brace"]},
 {'name': 'neon bad 2 unclosed inner quote',
  'files': {'main.sf': "print('a {'b} c')"},
  'stage': 'compile',
  'errors': ["main.sf:1: unescaped '{' in a string; write \\{ for a literal brace"]},
 {'name': 'neon bad 3 empty slot',
  'files': {'main.sf': "print('a {} c')"},
  'stage': 'compile',
  'errors': ['main.sf:1: empty interpolation; write \\{\\} for literal braces']},
 {'name': 'neon bad 4 lone close',
  'files': {'main.sf': "print('a } c')"},
  'stage': 'compile',
  'errors': ["main.sf:1: unescaped '}' in a string; write \\} for a literal brace"]},
 {'name': 'neon bad 5 inner lone close',
  'files': {'main.sf': 'print("a {\'}\'} c")'},
  'stage': 'compile',
  'errors': ["main.sf:1: unescaped '}' in a string; write \\} for a literal brace"]},
 {'name': 'neon bad 6 unfinished after slot',
  'files': {'main.sf': "print('a {1} c)\nprint(2)"},
  'stage': 'compile',
  'errors': ['main.sf:1: unfinished string; close it on the same line, or use [[ ]] for multiple lines']},
 {'name': 'neon pow and round table',
  'files': {'main.sf': 'let out = {}\n'
                       'func show(x)\n'
                       '    if x ~= x or math.abs(x) > 9007199254740992 then return toStr(x) end\n'
                       '    if x == 0 then return toStr(1 / x) end\n'
                       "    return '%f':format(x)\n"
                       'end\n'
                       'out = {}\n'
                       'out:push(show(math.pow(0, 0)))\n'
                       'out:push(show(math.pow(0, -0.0)))\n'
                       'out:push(show(math.pow(0, 1)))\n'
                       'out:push(show(math.pow(0, -1)))\n'
                       'out:push(show(math.pow(0, 2)))\n'
                       'out:push(show(math.pow(0, -2)))\n'
                       'out:push(show(math.pow(0, 0.5)))\n'
                       'out:push(show(math.pow(0, -0.5)))\n'
                       'out:push(show(math.pow(0, 3)))\n'
                       'out:push(show(math.pow(0, -3)))\n'
                       'out:push(show(math.pow(0, 1e200)))\n'
                       'out:push(show(math.pow(0, -1e200)))\n'
                       'out:push(show(math.pow(0, 1e-200)))\n'
                       'out:push(show(math.pow(0, math.HUGE)))\n'
                       'out:push(show(math.pow(0, -math.HUGE)))\n'
                       'out:push(show(math.pow(0, (0 / 0))))\n'
                       'out:push(show(math.pow(0, 2.5)))\n'
                       'out:push(show(math.pow(0, -2.5)))\n'
                       'out:push(show(math.pow(0, 1e300)))\n'
                       'out:push(show(math.pow(0, 4503599627370497)))\n'
                       'out:push(show(math.pow(0, 9007199254740993)))\n'
                       "print(out:join(' '))\n"
                       'out = {}\n'
                       'out:push(show(math.pow(-0.0, 0)))\n'
                       'out:push(show(math.pow(-0.0, -0.0)))\n'
                       'out:push(show(math.pow(-0.0, 1)))\n'
                       'out:push(show(math.pow(-0.0, -1)))\n'
                       'out:push(show(math.pow(-0.0, 2)))\n'
                       'out:push(show(math.pow(-0.0, -2)))\n'
                       'out:push(show(math.pow(-0.0, 0.5)))\n'
                       'out:push(show(math.pow(-0.0, -0.5)))\n'
                       'out:push(show(math.pow(-0.0, 3)))\n'
                       'out:push(show(math.pow(-0.0, -3)))\n'
                       'out:push(show(math.pow(-0.0, 1e200)))\n'
                       'out:push(show(math.pow(-0.0, -1e200)))\n'
                       'out:push(show(math.pow(-0.0, 1e-200)))\n'
                       'out:push(show(math.pow(-0.0, math.HUGE)))\n'
                       'out:push(show(math.pow(-0.0, -math.HUGE)))\n'
                       'out:push(show(math.pow(-0.0, (0 / 0))))\n'
                       'out:push(show(math.pow(-0.0, 2.5)))\n'
                       'out:push(show(math.pow(-0.0, -2.5)))\n'
                       'out:push(show(math.pow(-0.0, 1e300)))\n'
                       'out:push(show(math.pow(-0.0, 4503599627370497)))\n'
                       'out:push(show(math.pow(-0.0, 9007199254740993)))\n'
                       "print(out:join(' '))\n"
                       'out = {}\n'
                       'out:push(show(math.pow(1, 0)))\n'
                       'out:push(show(math.pow(1, -0.0)))\n'
                       'out:push(show(math.pow(1, 1)))\n'
                       'out:push(show(math.pow(1, -1)))\n'
                       'out:push(show(math.pow(1, 2)))\n'
                       'out:push(show(math.pow(1, -2)))\n'
                       'out:push(show(math.pow(1, 0.5)))\n'
                       'out:push(show(math.pow(1, -0.5)))\n'
                       'out:push(show(math.pow(1, 3)))\n'
                       'out:push(show(math.pow(1, -3)))\n'
                       'out:push(show(math.pow(1, 1e200)))\n'
                       'out:push(show(math.pow(1, -1e200)))\n'
                       'out:push(show(math.pow(1, 1e-200)))\n'
                       'out:push(show(math.pow(1, math.HUGE)))\n'
                       'out:push(show(math.pow(1, -math.HUGE)))\n'
                       'out:push(show(math.pow(1, (0 / 0))))\n'
                       'out:push(show(math.pow(1, 2.5)))\n'
                       'out:push(show(math.pow(1, -2.5)))\n'
                       'out:push(show(math.pow(1, 1e300)))\n'
                       'out:push(show(math.pow(1, 4503599627370497)))\n'
                       'out:push(show(math.pow(1, 9007199254740993)))\n'
                       "print(out:join(' '))\n"
                       'out = {}\n'
                       'out:push(show(math.pow(-1, 0)))\n'
                       'out:push(show(math.pow(-1, -0.0)))\n'
                       'out:push(show(math.pow(-1, 1)))\n'
                       'out:push(show(math.pow(-1, -1)))\n'
                       'out:push(show(math.pow(-1, 2)))\n'
                       'out:push(show(math.pow(-1, -2)))\n'
                       'out:push(show(math.pow(-1, 0.5)))\n'
                       'out:push(show(math.pow(-1, -0.5)))\n'
                       'out:push(show(math.pow(-1, 3)))\n'
                       'out:push(show(math.pow(-1, -3)))\n'
                       'out:push(show(math.pow(-1, 1e200)))\n'
                       'out:push(show(math.pow(-1, -1e200)))\n'
                       'out:push(show(math.pow(-1, 1e-200)))\n'
                       'out:push(show(math.pow(-1, math.HUGE)))\n'
                       'out:push(show(math.pow(-1, -math.HUGE)))\n'
                       'out:push(show(math.pow(-1, (0 / 0))))\n'
                       'out:push(show(math.pow(-1, 2.5)))\n'
                       'out:push(show(math.pow(-1, -2.5)))\n'
                       'out:push(show(math.pow(-1, 1e300)))\n'
                       'out:push(show(math.pow(-1, 4503599627370497)))\n'
                       'out:push(show(math.pow(-1, 9007199254740993)))\n'
                       "print(out:join(' '))\n"
                       'out = {}\n'
                       'out:push(show(math.pow(2, 0)))\n'
                       'out:push(show(math.pow(2, -0.0)))\n'
                       'out:push(show(math.pow(2, 1)))\n'
                       'out:push(show(math.pow(2, -1)))\n'
                       'out:push(show(math.pow(2, 2)))\n'
                       'out:push(show(math.pow(2, -2)))\n'
                       'out:push(show(math.pow(2, 0.5)))\n'
                       'out:push(show(math.pow(2, -0.5)))\n'
                       'out:push(show(math.pow(2, 3)))\n'
                       'out:push(show(math.pow(2, -3)))\n'
                       'out:push(show(math.pow(2, 1e200)))\n'
                       'out:push(show(math.pow(2, -1e200)))\n'
                       'out:push(show(math.pow(2, 1e-200)))\n'
                       'out:push(show(math.pow(2, math.HUGE)))\n'
                       'out:push(show(math.pow(2, -math.HUGE)))\n'
                       'out:push(show(math.pow(2, (0 / 0))))\n'
                       'out:push(show(math.pow(2, 2.5)))\n'
                       'out:push(show(math.pow(2, -2.5)))\n'
                       'out:push(show(math.pow(2, 1e300)))\n'
                       'out:push(show(math.pow(2, 4503599627370497)))\n'
                       'out:push(show(math.pow(2, 9007199254740993)))\n'
                       "print(out:join(' '))\n"
                       'out = {}\n'
                       'out:push(show(math.pow(-2, 0)))\n'
                       'out:push(show(math.pow(-2, -0.0)))\n'
                       'out:push(show(math.pow(-2, 1)))\n'
                       'out:push(show(math.pow(-2, -1)))\n'
                       'out:push(show(math.pow(-2, 2)))\n'
                       'out:push(show(math.pow(-2, -2)))\n'
                       'out:push(show(math.pow(-2, 0.5)))\n'
                       'out:push(show(math.pow(-2, -0.5)))\n'
                       'out:push(show(math.pow(-2, 3)))\n'
                       'out:push(show(math.pow(-2, -3)))\n'
                       'out:push(show(math.pow(-2, 1e200)))\n'
                       'out:push(show(math.pow(-2, -1e200)))\n'
                       'out:push(show(math.pow(-2, 1e-200)))\n'
                       'out:push(show(math.pow(-2, math.HUGE)))\n'
                       'out:push(show(math.pow(-2, -math.HUGE)))\n'
                       'out:push(show(math.pow(-2, (0 / 0))))\n'
                       'out:push(show(math.pow(-2, 2.5)))\n'
                       'out:push(show(math.pow(-2, -2.5)))\n'
                       'out:push(show(math.pow(-2, 1e300)))\n'
                       'out:push(show(math.pow(-2, 4503599627370497)))\n'
                       'out:push(show(math.pow(-2, 9007199254740993)))\n'
                       "print(out:join(' '))\n"
                       'out = {}\n'
                       'out:push(show(math.pow(0.5, 0)))\n'
                       'out:push(show(math.pow(0.5, -0.0)))\n'
                       'out:push(show(math.pow(0.5, 1)))\n'
                       'out:push(show(math.pow(0.5, -1)))\n'
                       'out:push(show(math.pow(0.5, 2)))\n'
                       'out:push(show(math.pow(0.5, -2)))\n'
                       'out:push(show(math.pow(0.5, 0.5)))\n'
                       'out:push(show(math.pow(0.5, -0.5)))\n'
                       'out:push(show(math.pow(0.5, 3)))\n'
                       'out:push(show(math.pow(0.5, -3)))\n'
                       'out:push(show(math.pow(0.5, 1e200)))\n'
                       'out:push(show(math.pow(0.5, -1e200)))\n'
                       'out:push(show(math.pow(0.5, 1e-200)))\n'
                       'out:push(show(math.pow(0.5, math.HUGE)))\n'
                       'out:push(show(math.pow(0.5, -math.HUGE)))\n'
                       'out:push(show(math.pow(0.5, (0 / 0))))\n'
                       'out:push(show(math.pow(0.5, 2.5)))\n'
                       'out:push(show(math.pow(0.5, -2.5)))\n'
                       'out:push(show(math.pow(0.5, 1e300)))\n'
                       'out:push(show(math.pow(0.5, 4503599627370497)))\n'
                       'out:push(show(math.pow(0.5, 9007199254740993)))\n'
                       "print(out:join(' '))\n"
                       'out = {}\n'
                       'out:push(show(math.pow(-0.5, 0)))\n'
                       'out:push(show(math.pow(-0.5, -0.0)))\n'
                       'out:push(show(math.pow(-0.5, 1)))\n'
                       'out:push(show(math.pow(-0.5, -1)))\n'
                       'out:push(show(math.pow(-0.5, 2)))\n'
                       'out:push(show(math.pow(-0.5, -2)))\n'
                       'out:push(show(math.pow(-0.5, 0.5)))\n'
                       'out:push(show(math.pow(-0.5, -0.5)))\n'
                       'out:push(show(math.pow(-0.5, 3)))\n'
                       'out:push(show(math.pow(-0.5, -3)))\n'
                       'out:push(show(math.pow(-0.5, 1e200)))\n'
                       'out:push(show(math.pow(-0.5, -1e200)))\n'
                       'out:push(show(math.pow(-0.5, 1e-200)))\n'
                       'out:push(show(math.pow(-0.5, math.HUGE)))\n'
                       'out:push(show(math.pow(-0.5, -math.HUGE)))\n'
                       'out:push(show(math.pow(-0.5, (0 / 0))))\n'
                       'out:push(show(math.pow(-0.5, 2.5)))\n'
                       'out:push(show(math.pow(-0.5, -2.5)))\n'
                       'out:push(show(math.pow(-0.5, 1e300)))\n'
                       'out:push(show(math.pow(-0.5, 4503599627370497)))\n'
                       'out:push(show(math.pow(-0.5, 9007199254740993)))\n'
                       "print(out:join(' '))\n"
                       'out = {}\n'
                       'out:push(show(math.pow(3, 0)))\n'
                       'out:push(show(math.pow(3, -0.0)))\n'
                       'out:push(show(math.pow(3, 1)))\n'
                       'out:push(show(math.pow(3, -1)))\n'
                       'out:push(show(math.pow(3, 2)))\n'
                       'out:push(show(math.pow(3, -2)))\n'
                       'out:push(show(math.pow(3, 0.5)))\n'
                       'out:push(show(math.pow(3, -0.5)))\n'
                       'out:push(show(math.pow(3, 3)))\n'
                       'out:push(show(math.pow(3, -3)))\n'
                       'out:push(show(math.pow(3, 1e200)))\n'
                       'out:push(show(math.pow(3, -1e200)))\n'
                       'out:push(show(math.pow(3, 1e-200)))\n'
                       'out:push(show(math.pow(3, math.HUGE)))\n'
                       'out:push(show(math.pow(3, -math.HUGE)))\n'
                       'out:push(show(math.pow(3, (0 / 0))))\n'
                       'out:push(show(math.pow(3, 2.5)))\n'
                       'out:push(show(math.pow(3, -2.5)))\n'
                       'out:push(show(math.pow(3, 1e300)))\n'
                       'out:push(show(math.pow(3, 4503599627370497)))\n'
                       'out:push(show(math.pow(3, 9007199254740993)))\n'
                       "print(out:join(' '))\n"
                       'out = {}\n'
                       'out:push(show(math.pow(-3, 0)))\n'
                       'out:push(show(math.pow(-3, -0.0)))\n'
                       'out:push(show(math.pow(-3, 1)))\n'
                       'out:push(show(math.pow(-3, -1)))\n'
                       'out:push(show(math.pow(-3, 2)))\n'
                       'out:push(show(math.pow(-3, -2)))\n'
                       'out:push(show(math.pow(-3, 0.5)))\n'
                       'out:push(show(math.pow(-3, -0.5)))\n'
                       'out:push(show(math.pow(-3, 3)))\n'
                       'out:push(show(math.pow(-3, -3)))\n'
                       'out:push(show(math.pow(-3, 1e200)))\n'
                       'out:push(show(math.pow(-3, -1e200)))\n'
                       'out:push(show(math.pow(-3, 1e-200)))\n'
                       'out:push(show(math.pow(-3, math.HUGE)))\n'
                       'out:push(show(math.pow(-3, -math.HUGE)))\n'
                       'out:push(show(math.pow(-3, (0 / 0))))\n'
                       'out:push(show(math.pow(-3, 2.5)))\n'
                       'out:push(show(math.pow(-3, -2.5)))\n'
                       'out:push(show(math.pow(-3, 1e300)))\n'
                       'out:push(show(math.pow(-3, 4503599627370497)))\n'
                       'out:push(show(math.pow(-3, 9007199254740993)))\n'
                       "print(out:join(' '))\n"
                       'out = {}\n'
                       'out:push(show(math.pow(1e200, 0)))\n'
                       'out:push(show(math.pow(1e200, -0.0)))\n'
                       'out:push(show(math.pow(1e200, 1)))\n'
                       'out:push(show(math.pow(1e200, -1)))\n'
                       'out:push(show(math.pow(1e200, 2)))\n'
                       'out:push(show(math.pow(1e200, -2)))\n'
                       'out:push(show(math.pow(1e200, 0.5)))\n'
                       'out:push(show(math.pow(1e200, -0.5)))\n'
                       'out:push(show(math.pow(1e200, 3)))\n'
                       'out:push(show(math.pow(1e200, -3)))\n'
                       'out:push(show(math.pow(1e200, 1e200)))\n'
                       'out:push(show(math.pow(1e200, -1e200)))\n'
                       'out:push(show(math.pow(1e200, 1e-200)))\n'
                       'out:push(show(math.pow(1e200, math.HUGE)))\n'
                       'out:push(show(math.pow(1e200, -math.HUGE)))\n'
                       'out:push(show(math.pow(1e200, (0 / 0))))\n'
                       'out:push(show(math.pow(1e200, 2.5)))\n'
                       'out:push(show(math.pow(1e200, -2.5)))\n'
                       'out:push(show(math.pow(1e200, 1e300)))\n'
                       'out:push(show(math.pow(1e200, 4503599627370497)))\n'
                       'out:push(show(math.pow(1e200, 9007199254740993)))\n'
                       "print(out:join(' '))\n"
                       'out = {}\n'
                       'out:push(show(math.pow(-1e200, 0)))\n'
                       'out:push(show(math.pow(-1e200, -0.0)))\n'
                       'out:push(show(math.pow(-1e200, 1)))\n'
                       'out:push(show(math.pow(-1e200, -1)))\n'
                       'out:push(show(math.pow(-1e200, 2)))\n'
                       'out:push(show(math.pow(-1e200, -2)))\n'
                       'out:push(show(math.pow(-1e200, 0.5)))\n'
                       'out:push(show(math.pow(-1e200, -0.5)))\n'
                       'out:push(show(math.pow(-1e200, 3)))\n'
                       'out:push(show(math.pow(-1e200, -3)))\n'
                       'out:push(show(math.pow(-1e200, 1e200)))\n'
                       'out:push(show(math.pow(-1e200, -1e200)))\n'
                       'out:push(show(math.pow(-1e200, 1e-200)))\n'
                       'out:push(show(math.pow(-1e200, math.HUGE)))\n'
                       'out:push(show(math.pow(-1e200, -math.HUGE)))\n'
                       'out:push(show(math.pow(-1e200, (0 / 0))))\n'
                       'out:push(show(math.pow(-1e200, 2.5)))\n'
                       'out:push(show(math.pow(-1e200, -2.5)))\n'
                       'out:push(show(math.pow(-1e200, 1e300)))\n'
                       'out:push(show(math.pow(-1e200, 4503599627370497)))\n'
                       'out:push(show(math.pow(-1e200, 9007199254740993)))\n'
                       "print(out:join(' '))\n"
                       'out = {}\n'
                       'out:push(show(math.pow(1e-200, 0)))\n'
                       'out:push(show(math.pow(1e-200, -0.0)))\n'
                       'out:push(show(math.pow(1e-200, 1)))\n'
                       'out:push(show(math.pow(1e-200, -1)))\n'
                       'out:push(show(math.pow(1e-200, 2)))\n'
                       'out:push(show(math.pow(1e-200, -2)))\n'
                       'out:push(show(math.pow(1e-200, 0.5)))\n'
                       'out:push(show(math.pow(1e-200, -0.5)))\n'
                       'out:push(show(math.pow(1e-200, 3)))\n'
                       'out:push(show(math.pow(1e-200, -3)))\n'
                       'out:push(show(math.pow(1e-200, 1e200)))\n'
                       'out:push(show(math.pow(1e-200, -1e200)))\n'
                       'out:push(show(math.pow(1e-200, 1e-200)))\n'
                       'out:push(show(math.pow(1e-200, math.HUGE)))\n'
                       'out:push(show(math.pow(1e-200, -math.HUGE)))\n'
                       'out:push(show(math.pow(1e-200, (0 / 0))))\n'
                       'out:push(show(math.pow(1e-200, 2.5)))\n'
                       'out:push(show(math.pow(1e-200, -2.5)))\n'
                       'out:push(show(math.pow(1e-200, 1e300)))\n'
                       'out:push(show(math.pow(1e-200, 4503599627370497)))\n'
                       'out:push(show(math.pow(1e-200, 9007199254740993)))\n'
                       "print(out:join(' '))\n"
                       'out = {}\n'
                       'out:push(show(math.pow(math.HUGE, 0)))\n'
                       'out:push(show(math.pow(math.HUGE, -0.0)))\n'
                       'out:push(show(math.pow(math.HUGE, 1)))\n'
                       'out:push(show(math.pow(math.HUGE, -1)))\n'
                       'out:push(show(math.pow(math.HUGE, 2)))\n'
                       'out:push(show(math.pow(math.HUGE, -2)))\n'
                       'out:push(show(math.pow(math.HUGE, 0.5)))\n'
                       'out:push(show(math.pow(math.HUGE, -0.5)))\n'
                       'out:push(show(math.pow(math.HUGE, 3)))\n'
                       'out:push(show(math.pow(math.HUGE, -3)))\n'
                       'out:push(show(math.pow(math.HUGE, 1e200)))\n'
                       'out:push(show(math.pow(math.HUGE, -1e200)))\n'
                       'out:push(show(math.pow(math.HUGE, 1e-200)))\n'
                       'out:push(show(math.pow(math.HUGE, math.HUGE)))\n'
                       'out:push(show(math.pow(math.HUGE, -math.HUGE)))\n'
                       'out:push(show(math.pow(math.HUGE, (0 / 0))))\n'
                       'out:push(show(math.pow(math.HUGE, 2.5)))\n'
                       'out:push(show(math.pow(math.HUGE, -2.5)))\n'
                       'out:push(show(math.pow(math.HUGE, 1e300)))\n'
                       'out:push(show(math.pow(math.HUGE, 4503599627370497)))\n'
                       'out:push(show(math.pow(math.HUGE, 9007199254740993)))\n'
                       "print(out:join(' '))\n"
                       'out = {}\n'
                       'out:push(show(math.pow(-math.HUGE, 0)))\n'
                       'out:push(show(math.pow(-math.HUGE, -0.0)))\n'
                       'out:push(show(math.pow(-math.HUGE, 1)))\n'
                       'out:push(show(math.pow(-math.HUGE, -1)))\n'
                       'out:push(show(math.pow(-math.HUGE, 2)))\n'
                       'out:push(show(math.pow(-math.HUGE, -2)))\n'
                       'out:push(show(math.pow(-math.HUGE, 0.5)))\n'
                       'out:push(show(math.pow(-math.HUGE, -0.5)))\n'
                       'out:push(show(math.pow(-math.HUGE, 3)))\n'
                       'out:push(show(math.pow(-math.HUGE, -3)))\n'
                       'out:push(show(math.pow(-math.HUGE, 1e200)))\n'
                       'out:push(show(math.pow(-math.HUGE, -1e200)))\n'
                       'out:push(show(math.pow(-math.HUGE, 1e-200)))\n'
                       'out:push(show(math.pow(-math.HUGE, math.HUGE)))\n'
                       'out:push(show(math.pow(-math.HUGE, -math.HUGE)))\n'
                       'out:push(show(math.pow(-math.HUGE, (0 / 0))))\n'
                       'out:push(show(math.pow(-math.HUGE, 2.5)))\n'
                       'out:push(show(math.pow(-math.HUGE, -2.5)))\n'
                       'out:push(show(math.pow(-math.HUGE, 1e300)))\n'
                       'out:push(show(math.pow(-math.HUGE, 4503599627370497)))\n'
                       'out:push(show(math.pow(-math.HUGE, 9007199254740993)))\n'
                       "print(out:join(' '))\n"
                       'out = {}\n'
                       'out:push(show(math.pow((0 / 0), 0)))\n'
                       'out:push(show(math.pow((0 / 0), -0.0)))\n'
                       'out:push(show(math.pow((0 / 0), 1)))\n'
                       'out:push(show(math.pow((0 / 0), -1)))\n'
                       'out:push(show(math.pow((0 / 0), 2)))\n'
                       'out:push(show(math.pow((0 / 0), -2)))\n'
                       'out:push(show(math.pow((0 / 0), 0.5)))\n'
                       'out:push(show(math.pow((0 / 0), -0.5)))\n'
                       'out:push(show(math.pow((0 / 0), 3)))\n'
                       'out:push(show(math.pow((0 / 0), -3)))\n'
                       'out:push(show(math.pow((0 / 0), 1e200)))\n'
                       'out:push(show(math.pow((0 / 0), -1e200)))\n'
                       'out:push(show(math.pow((0 / 0), 1e-200)))\n'
                       'out:push(show(math.pow((0 / 0), math.HUGE)))\n'
                       'out:push(show(math.pow((0 / 0), -math.HUGE)))\n'
                       'out:push(show(math.pow((0 / 0), (0 / 0))))\n'
                       'out:push(show(math.pow((0 / 0), 2.5)))\n'
                       'out:push(show(math.pow((0 / 0), -2.5)))\n'
                       'out:push(show(math.pow((0 / 0), 1e300)))\n'
                       'out:push(show(math.pow((0 / 0), 4503599627370497)))\n'
                       'out:push(show(math.pow((0 / 0), 9007199254740993)))\n'
                       "print(out:join(' '))\n"
                       'out = {}\n'
                       'out:push(show(math.pow(2.5, 0)))\n'
                       'out:push(show(math.pow(2.5, -0.0)))\n'
                       'out:push(show(math.pow(2.5, 1)))\n'
                       'out:push(show(math.pow(2.5, -1)))\n'
                       'out:push(show(math.pow(2.5, 2)))\n'
                       'out:push(show(math.pow(2.5, -2)))\n'
                       'out:push(show(math.pow(2.5, 0.5)))\n'
                       'out:push(show(math.pow(2.5, -0.5)))\n'
                       'out:push(show(math.pow(2.5, 3)))\n'
                       'out:push(show(math.pow(2.5, -3)))\n'
                       'out:push(show(math.pow(2.5, 1e200)))\n'
                       'out:push(show(math.pow(2.5, -1e200)))\n'
                       'out:push(show(math.pow(2.5, 1e-200)))\n'
                       'out:push(show(math.pow(2.5, math.HUGE)))\n'
                       'out:push(show(math.pow(2.5, -math.HUGE)))\n'
                       'out:push(show(math.pow(2.5, (0 / 0))))\n'
                       'out:push(show(math.pow(2.5, 2.5)))\n'
                       'out:push(show(math.pow(2.5, -2.5)))\n'
                       'out:push(show(math.pow(2.5, 1e300)))\n'
                       'out:push(show(math.pow(2.5, 4503599627370497)))\n'
                       'out:push(show(math.pow(2.5, 9007199254740993)))\n'
                       "print(out:join(' '))\n"
                       'out = {}\n'
                       'out:push(show(math.pow(-2.5, 0)))\n'
                       'out:push(show(math.pow(-2.5, -0.0)))\n'
                       'out:push(show(math.pow(-2.5, 1)))\n'
                       'out:push(show(math.pow(-2.5, -1)))\n'
                       'out:push(show(math.pow(-2.5, 2)))\n'
                       'out:push(show(math.pow(-2.5, -2)))\n'
                       'out:push(show(math.pow(-2.5, 0.5)))\n'
                       'out:push(show(math.pow(-2.5, -0.5)))\n'
                       'out:push(show(math.pow(-2.5, 3)))\n'
                       'out:push(show(math.pow(-2.5, -3)))\n'
                       'out:push(show(math.pow(-2.5, 1e200)))\n'
                       'out:push(show(math.pow(-2.5, -1e200)))\n'
                       'out:push(show(math.pow(-2.5, 1e-200)))\n'
                       'out:push(show(math.pow(-2.5, math.HUGE)))\n'
                       'out:push(show(math.pow(-2.5, -math.HUGE)))\n'
                       'out:push(show(math.pow(-2.5, (0 / 0))))\n'
                       'out:push(show(math.pow(-2.5, 2.5)))\n'
                       'out:push(show(math.pow(-2.5, -2.5)))\n'
                       'out:push(show(math.pow(-2.5, 1e300)))\n'
                       'out:push(show(math.pow(-2.5, 4503599627370497)))\n'
                       'out:push(show(math.pow(-2.5, 9007199254740993)))\n'
                       "print(out:join(' '))\n"
                       'out = {}\n'
                       'out:push(show(math.pow(1e300, 0)))\n'
                       'out:push(show(math.pow(1e300, -0.0)))\n'
                       'out:push(show(math.pow(1e300, 1)))\n'
                       'out:push(show(math.pow(1e300, -1)))\n'
                       'out:push(show(math.pow(1e300, 2)))\n'
                       'out:push(show(math.pow(1e300, -2)))\n'
                       'out:push(show(math.pow(1e300, 0.5)))\n'
                       'out:push(show(math.pow(1e300, -0.5)))\n'
                       'out:push(show(math.pow(1e300, 3)))\n'
                       'out:push(show(math.pow(1e300, -3)))\n'
                       'out:push(show(math.pow(1e300, 1e200)))\n'
                       'out:push(show(math.pow(1e300, -1e200)))\n'
                       'out:push(show(math.pow(1e300, 1e-200)))\n'
                       'out:push(show(math.pow(1e300, math.HUGE)))\n'
                       'out:push(show(math.pow(1e300, -math.HUGE)))\n'
                       'out:push(show(math.pow(1e300, (0 / 0))))\n'
                       'out:push(show(math.pow(1e300, 2.5)))\n'
                       'out:push(show(math.pow(1e300, -2.5)))\n'
                       'out:push(show(math.pow(1e300, 1e300)))\n'
                       'out:push(show(math.pow(1e300, 4503599627370497)))\n'
                       'out:push(show(math.pow(1e300, 9007199254740993)))\n'
                       "print(out:join(' '))\n"
                       'out = {}\n'
                       'out:push(show(math.pow(4503599627370497, 0)))\n'
                       'out:push(show(math.pow(4503599627370497, -0.0)))\n'
                       'out:push(show(math.pow(4503599627370497, 1)))\n'
                       'out:push(show(math.pow(4503599627370497, -1)))\n'
                       'out:push(show(math.pow(4503599627370497, 2)))\n'
                       'out:push(show(math.pow(4503599627370497, -2)))\n'
                       'out:push(show(math.pow(4503599627370497, 0.5)))\n'
                       'out:push(show(math.pow(4503599627370497, -0.5)))\n'
                       'out:push(show(math.pow(4503599627370497, 3)))\n'
                       'out:push(show(math.pow(4503599627370497, -3)))\n'
                       'out:push(show(math.pow(4503599627370497, 1e200)))\n'
                       'out:push(show(math.pow(4503599627370497, -1e200)))\n'
                       'out:push(show(math.pow(4503599627370497, 1e-200)))\n'
                       'out:push(show(math.pow(4503599627370497, math.HUGE)))\n'
                       'out:push(show(math.pow(4503599627370497, -math.HUGE)))\n'
                       'out:push(show(math.pow(4503599627370497, (0 / 0))))\n'
                       'out:push(show(math.pow(4503599627370497, 2.5)))\n'
                       'out:push(show(math.pow(4503599627370497, -2.5)))\n'
                       'out:push(show(math.pow(4503599627370497, 1e300)))\n'
                       'out:push(show(math.pow(4503599627370497, 4503599627370497)))\n'
                       'out:push(show(math.pow(4503599627370497, 9007199254740993)))\n'
                       "print(out:join(' '))\n"
                       'out = {}\n'
                       'out:push(show(math.pow(9007199254740993, 0)))\n'
                       'out:push(show(math.pow(9007199254740993, -0.0)))\n'
                       'out:push(show(math.pow(9007199254740993, 1)))\n'
                       'out:push(show(math.pow(9007199254740993, -1)))\n'
                       'out:push(show(math.pow(9007199254740993, 2)))\n'
                       'out:push(show(math.pow(9007199254740993, -2)))\n'
                       'out:push(show(math.pow(9007199254740993, 0.5)))\n'
                       'out:push(show(math.pow(9007199254740993, -0.5)))\n'
                       'out:push(show(math.pow(9007199254740993, 3)))\n'
                       'out:push(show(math.pow(9007199254740993, -3)))\n'
                       'out:push(show(math.pow(9007199254740993, 1e200)))\n'
                       'out:push(show(math.pow(9007199254740993, -1e200)))\n'
                       'out:push(show(math.pow(9007199254740993, 1e-200)))\n'
                       'out:push(show(math.pow(9007199254740993, math.HUGE)))\n'
                       'out:push(show(math.pow(9007199254740993, -math.HUGE)))\n'
                       'out:push(show(math.pow(9007199254740993, (0 / 0))))\n'
                       'out:push(show(math.pow(9007199254740993, 2.5)))\n'
                       'out:push(show(math.pow(9007199254740993, -2.5)))\n'
                       'out:push(show(math.pow(9007199254740993, 1e300)))\n'
                       'out:push(show(math.pow(9007199254740993, 4503599627370497)))\n'
                       'out:push(show(math.pow(9007199254740993, 9007199254740993)))\n'
                       "print(out:join(' '))\n"
                       "print('round')\n"
                       'print(show(math.round(0)))\n'
                       'print(show(math.round(-0.0)))\n'
                       'print(show(math.round(1)))\n'
                       'print(show(math.round(-1)))\n'
                       'print(show(math.round(2)))\n'
                       'print(show(math.round(-2)))\n'
                       'print(show(math.round(0.5)))\n'
                       'print(show(math.round(-0.5)))\n'
                       'print(show(math.round(3)))\n'
                       'print(show(math.round(-3)))\n'
                       'print(show(math.round(1e200)))\n'
                       'print(show(math.round(-1e200)))\n'
                       'print(show(math.round(1e-200)))\n'
                       'print(show(math.round(math.HUGE)))\n'
                       'print(show(math.round(-math.HUGE)))\n'
                       'print(show(math.round((0 / 0))))\n'
                       'print(show(math.round(2.5)))\n'
                       'print(show(math.round(-2.5)))\n'
                       'print(show(math.round(1e300)))\n'
                       'print(show(math.round(4503599627370497)))\n'
                       'print(show(math.round(9007199254740993)))\n'
                       'print(show(math.round(0.49999999999999994)))\n'
                       'print(show(math.round(-0.49999999999999994)))\n'
                       'print(show(math.round(0.5)))\n'
                       'print(show(math.round(-0.5)))\n'
                       'print(show(math.round(1.5)))\n'
                       'print(show(math.round(-1.5)))\n'
                       'print(show(math.round(4503599627370495.5)))\n'
                       'print(show(math.round(2251799813685248.5)))\n'
                       'print(show(math.round(-2251799813685248.5)))\n'
                       'print(show(math.round(0.4999)))\n'
                       'print(show(math.round(1e15 + 0.5)))\n'
                       'print(show(math.round(-0.2)))'},
  'out': '1.000000 1.000000 inf inf inf inf inf inf inf inf inf inf inf inf inf nan inf inf inf inf inf\n'
         '1.000000 1.000000 -inf -inf inf inf inf inf -inf -inf inf inf inf inf inf nan inf inf inf -inf inf\n'
         '1.000000 1.000000 1.000000 1.000000 1.000000 1.000000 1.000000 1.000000 1.000000 1.000000 1.000000 '
         '1.000000 1.000000 1.000000 1.000000 1.000000 1.000000 1.000000 1.000000 1.000000 1.000000\n'
         '1.000000 1.000000 -1.000000 -1.000000 1.000000 1.000000 nan nan -1.000000 -1.000000 1.000000 1.000000 nan '
         '1.000000 1.000000 nan nan nan 1.000000 -1.000000 1.000000\n'
         '1.000000 1.000000 2.000000 0.500000 4.000000 0.250000 1.414214 0.707107 8.000000 0.125000 inf inf 1.000000 '
         'inf inf nan 5.656854 0.176777 inf inf inf\n'
         '1.000000 1.000000 -2.000000 -0.500000 4.000000 0.250000 nan nan -8.000000 -0.125000 inf inf nan inf inf '
         'nan nan nan inf -inf inf\n'
         '1.000000 1.000000 0.500000 2.000000 0.250000 4.000000 0.707107 1.414214 0.125000 8.000000 inf inf 1.000000 '
         'inf inf nan 0.176777 5.656854 inf inf inf\n'
         '1.000000 1.000000 -0.500000 -2.000000 0.250000 4.000000 nan nan -0.125000 -8.000000 inf inf nan inf inf '
         'nan nan nan inf -inf inf\n'
         '1.000000 1.000000 3.000000 0.333333 9.000000 0.111111 1.732051 0.577350 27.000000 0.037037 inf inf '
         '1.000000 inf inf nan 15.588457 0.064150 inf inf inf\n'
         '1.000000 1.000000 -3.000000 -0.333333 9.000000 0.111111 nan nan -27.000000 -0.037037 inf inf nan inf inf '
         'nan nan nan inf -inf inf\n'
         '1.000000 1.000000 1e+200 0.000000 inf inf 1e+100 0.000000 inf inf inf inf 1.000000 inf inf nan inf inf inf '
         'inf inf\n'
         '1.000000 1.000000 -1e+200 -0.000000 inf inf nan nan -inf -inf inf inf nan inf inf nan nan nan inf -inf '
         'inf\n'
         '1.000000 1.000000 0.000000 1e+200 inf inf 0.000000 1e+100 inf inf inf inf 1.000000 inf inf nan inf inf inf '
         'inf inf\n'
         '1.000000 1.000000 inf inf inf inf inf inf inf inf inf inf inf inf inf nan inf inf inf inf inf\n'
         '1.000000 1.000000 -inf -inf inf inf inf inf -inf -inf inf inf inf inf inf nan inf inf inf -inf inf\n'
         '1.000000 1.000000 nan nan nan nan nan nan nan nan nan nan nan nan nan nan nan nan nan nan nan\n'
         '1.000000 1.000000 2.500000 0.400000 6.250000 0.160000 1.581139 0.632456 15.625000 0.064000 inf inf '
         '1.000000 inf inf nan 9.882118 0.101193 inf inf inf\n'
         '1.000000 1.000000 -2.500000 -0.400000 6.250000 0.160000 nan nan -15.625000 -0.064000 inf inf nan inf inf '
         'nan nan nan inf -inf inf\n'
         '1.000000 1.000000 1e+300 0.000000 inf inf 1e+150 0.000000 inf inf inf inf 1.000000 inf inf nan inf inf inf '
         'inf inf\n'
         '1.000000 1.000000 4503599627370497.000000 0.000000 2.0282409603652e+31 0.000000 67108864.000000 0.000000 '
         '9.1343852333181e+46 0.000000 inf inf 1.000000 inf inf nan 1.3611294676838e+39 0.000000 inf inf inf\n'
         '1.000000 1.000000 9007199254740992.000000 0.000000 8.1129638414607e+31 0.000000 94906265.624252 0.000000 '
         '7.3075081866545e+47 0.000000 inf inf 1.000000 inf inf nan 7.6997110133761e+39 0.000000 inf inf inf\n'
         'round\n'
         'inf\n'
         'inf\n'
         '1.000000\n'
         '-1.000000\n'
         '2.000000\n'
         '-2.000000\n'
         '1.000000\n'
         '-1.000000\n'
         '3.000000\n'
         '-3.000000\n'
         '1e+200\n'
         '-1e+200\n'
         'inf\n'
         'inf\n'
         '-inf\n'
         'nan\n'
         '3.000000\n'
         '-3.000000\n'
         '1e+300\n'
         '4503599627370497.000000\n'
         '9007199254740992.000000\n'
         'inf\n'
         'inf\n'
         '1.000000\n'
         '-1.000000\n'
         '2.000000\n'
         '-2.000000\n'
         '4503599627370496.000000\n'
         '2251799813685249.000000\n'
         '-2251799813685249.000000\n'
         'inf\n'
         '1000000000000001.000000\n'
         'inf'},
 {'name': 'neon toNum rounds once (exact comparisons)',
  'files': {'main.sf': 'let bad = 0\n'
                       'func check(s, b, want)\n'
                       '    if toNum(s, b) ~= want then\n'
                       "        print('differs: base {b}: {s:slice(0, 30)}')\n"
                       '        bad += 1\n'
                       '    end\n'
                       'end\n'
                       "check('111110011206361450261644452446652334440424305522613034212301435255361141525363616441423012046046656654241202534031244315531201410305135054062525364325141160020432036544344303131163526146261220126660204252231265230606153066242263434233644433635410004023552404164332465316211000442343334414261242225606026416101636510126213506144546', "
                       '7, 8073287646776000 * math.pow(2, 871))\n'
                       "check('974091100352259', 10, 7792728802818072 * math.pow(2, -3))\n"
                       "check('460442254234213326440765467706667420725252561672130554167732222743325130720247364727217050632543615267101371651423603444010432766506220703231664107366772261344717754237075274517113511025742667727566773465066411743150315766367375562131323707056125303216417735175020660245322640150010657560424521236742213673706640720147237120160641', "
                       '8, 5358000444836715 * math.pow(2, 937))\n'
                       "check('2rzc2ae2ol62pb5', 36, 8132468349784776 * math.pow(2, 21))\n"
                       "check('0', 2, 0 * math.pow(2, -53))\n"
                       "check('3', 7, 6755399441055744 * math.pow(2, -51))\n"
                       "check('223856533106768934', 10, 6995516659586529 * math.pow(2, 5))\n"
                       "check('2235418137301344644277230', 10, 8327581499894502 * math.pow(2, 28))\n"
                       "check('110110011101101100011001111111100100000011011000100100110010000000101010010110011001010100000010001011101101001101001110010011000110000011111101010111001010100101111101000010010110001110001110010011', "
                       '2, 7665121829067538 * math.pow(2, 145))\n'
                       "check('2221001101210200120101022121000120212121021201212121201120100001011100221021222120222212210002001102', "
                       '3, 6199732983814697 * math.pow(2, 106))\n'
                       "check('731bazlf87yyogquy2kp8td8v028gxxf55ctf5rz', 36, 6159394623073506 * math.pow(2, 152))\n"
                       "check('760571682143814148154106906519854590339115914224701059484001792639416038718263138966858731170060934970694252895803832675412027978181197833440952105807488283940261061980228894635838504463405278309999621954454782391662499680697618548287165140977539489154068236728545650045615069886682149064631608473880', "
                       '10, 5114748042255886 * math.pow(2, 944))\n'
                       "check('f52842fff5e1f8ff4ea705cd46bc041aadf0d366c48c6a5d6960c34793cd', 16, 8625704690170943 * "
                       'math.pow(2, 187))\n'
                       "check('570060777354650', 8, 6616345543813120 * math.pow(2, -8))\n"
                       "check('451517363553024', 8, 5236406122583040 * math.pow(2, -8))\n"
                       "check('35037250033743770', 8, 8179997202071488 * math.pow(2, -3))\n"
                       "check('2231841053617058656913822418572672740844211066412772728750087158313467729360323615239052151508385833684017981189414678128196865204741456338720414988852783248211867875262734373480117656692563252510219', "
                       '10, 8403997016974845 * math.pow(2, 606))\n'
                       "check('30e3338777df8afbf23c1ed4346aebad4aa73311c887df774f3f07e2f6a272d6803d6deec23175bd0a80a61e872d7c32e294bc9ae8fb8230ebaf6d4684ffd93758b892cd297064dd1134cf8adc5e633c2e186c55a6d2eea7d599e4d3e3bfedff884ca70599c009879970f87806a967cd3997f4ef9ae7682b44e5327251efe2102ede2e537469252dac001ce101dfdc644f16f10fc2a01ebeaf3e54ac117dcc1be2a4fef5eb', "
                       '16, math.HUGE)\n'
                       "check('b7a9d875af453d32d65f3d692cffcca18b413337d3d6ca9f4cf0369261268546842540dfc9bf425cc4a1483995c390779dc66e1355a907654dc857d7784715686e433b6c79479f55a38ec7779bbbb3d66c6f84f2ab67267ba622b9c4843996bd2ff1dc60d9053605988c5ad8aea02fb8ad0359bbe559cd18b14210efe26ec78fc3461e05f344f704e3d5688ed6e11e6393fee3769e', "
                       '16, math.HUGE)\n'
                       "check('211021010101222', 3, 6352238377172992 * math.pow(2, -29))\n"
                       "check('5b7e8', 16, 6438327775395840 * math.pow(2, -34))\n"
                       "check('5152045942923531517942889590530478373456', 10, 8523345037937656 * math.pow(2, 79))\n"
                       "check('64929183621845470160', 10, 7925925735088558 * math.pow(2, 13))\n"
                       "check('41070', 10, 5644617819095040 * math.pow(2, -37))\n"
                       "check('c0a55d2ced126474f88fa9f788415211247752ecd994d409b9051a55795500914a95f87a14bacd8482d9246d0bb50562ff33', "
                       '16, 6778126891590221 * math.pow(2, 347))\n'
                       "check('68166109686341918655', 10, 8321058311321035 * math.pow(2, 13))\n"
                       "check('40141', 8, 4530262784344064 * math.pow(2, -38))\n"
                       "check('11001', 2, 7036874417766400 * math.pow(2, -48))\n"
                       "check('3lkhzix5isy5djx', 36, 5269569878113590 * math.pow(2, 22))\n"
                       "check('tugh1jf26pjcjpv5besjac62tvwq1b0w2lxo3edx8k2qyhuc08pj9rbvpaec', 36, 8551168000091208 * "
                       'math.pow(2, 257))\n'
                       "check('cdef911eb37fd2b774e', 16, 7245722098757626 * math.pow(2, 23))\n"
                       "check('1022021211210120', 3, 5034462953865216 * math.pow(2, -28))\n"
                       "check('7540214992015379891', 10, 7363491203140019 * math.pow(2, 10))\n"
                       "check('150e5e9b0b0bc0417ccf90f47764555c5dce92e2', 16, 5926774001830848 * math.pow(2, 104))\n"
                       "check('426763325257142663623276416121100306020643674251026657055010711033734502420422574371200050164257373667401220216557172573163272503714737335071122467075720026325737262664260036402174247516444626305644617231101640411143411371110471146555173776371571425446342151764255733423527352173327353311565635235437', "
                       '8, 4907787546944218 * math.pow(2, 847))\n'
                       "check('1020222101210021200', 3, 8179626685759488 * math.pow(2, -24))\n"
                       "check('12102202020221111', 3, 5233760442253312 * math.pow(2, -26))\n"
                       "check('2102200200000121211200111', 3, 5629174896951296 * math.pow(2, -13))\n"
                       "check('5253722623790424303103689898373245181199', 10, 8691554996261326 * math.pow(2, 79))\n"
                       "check('690031390517637', 10, 5520251124141096 * math.pow(2, -3))\n"
                       "check('1000011010001101001101010010110111001101', 2, 4734113302552576 * math.pow(2, -13))\n"
                       "check('gb4c8adhdjrhcjp61b1', 36, 4781013700611107 * math.pow(2, 45))\n"
                       "check('6340114050334442', 7, 7912965046576640 * math.pow(2, -8))\n"
                       "check('joz8h0d7tm60evcwezsacatqftp9v3b6nzttvko52xsg8p6t5gvv6fj3gn5h', 36, 5642471617337552 * "
                       'math.pow(2, 257))\n'
                       "check('2322946662238240845096851', 10, 8653650664680603 * math.pow(2, 28))\n"
                       "check('9694918288123920423127719563810495839688028955595782664888488457145171511168057549522786667052725390', "
                       '10, 4990515021330468 * math.pow(2, 280))\n'
                       "check('4c132df172c04dad17c21304a49363f8214f726ff0957c0886212a45c1448d66053c437d1877bb73043541a10f5c6bfeb9f9f13ce310785fe954fe2694b2a52a0b356d5c6862524801fbbe44f0f59605f37e43c2c07f245c45bc706720114e0f72e47601f8f815d88e1798cbab698cc55245671dcbad68d9af377e15b09fb907f19a6a8e8ba0fa05b574be1b9e148913c506cf97bd1f2cc62de14d37fc1d115f107bcc54b6', "
                       '16, math.HUGE)\n'
                       "check('234055378077340745715306192248032123779000535820766960179378671958406709029566327982507066016604917364347147338875147807566976061060381920769372608493453188778507782930315867371311971535972649606557776482020100815894495700143973227615568086339641116873323373595684607332794456134179753083799369885568353511129017437235222674760126', "
                       '10, math.HUGE)\n'
                       "check('343471145021736204', 8, 8008375221075076 * math.pow(2, 0))\n"
                       "check('1264308150db1e699297762b', 16, 5176709071559454 * math.pow(2, 40))\n"
                       "check('3696339398172249928', 10, 7219412887055176 * math.pow(2, 9))\n"
                       "check('39cbed233fdb4493cedc27175344b1d73dd46aef5645fccd0aebdba72d356a29321bb219c920d5b9b9a35ee11cbd003dfdc2', "
                       '16, 8134146515791266 * math.pow(2, 345))\n'
                       "check('220120120102001102012101211112001210111001112021020210021020', 3, 8773545835798823 * "
                       'math.pow(2, 42))\n'
                       "check('585427742522552961250118774524577426330902269170361826323888958264953959001385507737218782759609951237450029566965944982604349571479432804239195941019847071140807226281841489345667098154562121408630272093575200662292232386906929673444612128681548869059128956744359681829211989873650832974519737586466', "
                       '10, 7873854549802513 * math.pow(2, 943))\n'
                       "check('1112222000111001', 3, 5986430375428096 * math.pow(2, -28))\n"
                       "check('acd3e', 16, 6080831877545984 * math.pow(2, -33))\n"
                       "check('4413364326331010235003236', 7, 6726840610733533 * math.pow(2, 17))\n"
                       "check('9315305583099359309590979', 10, 8675554378982037 * math.pow(2, 30))\n"
                       "check('560013416700023645651206075472662612576156512074101021745573541500573477765031475437726611645522352566650306777550111455236113424012223304503246460115521246557564343177733517166522403446555050072757543621107473116246731504124472062327143745760240545752726264060555055007447224742430060563412130702510621675222447627750403227354061', "
                       '8, 6474320599585747 * math.pow(2, 937))\n'
                       "check('7531729696127435411680484192038033456609', 10, 6230100783626521 * math.pow(2, 80))\n"
                       "check('1754462714025212413004025764103527453655', 8, 8836549870699843 * math.pow(2, 65))\n"
                       "check('ea28e4a514c7b52bd4', 16, 8238763379693815 * math.pow(2, 19))\n"
                       "check('450576450676045230056335824082718334765734551043357830829800344869700141493337998831417481867257374464366099361313527742348043295218368152005599451180576138482247569292368883888524670953069386160319261703808818548907914373682967455919089917169512076242553917332450586209125017154750295432702350235730516163239659304177828374066031', "
                       '10, math.HUGE)\n'
                       "check('8b540c7b83d46efaeadae0738da5ca6931242895aaa9196d7613defcb96aa9dabe4f3f0539dacd61428096874c7f756035e', "
                       '16, 4902179293919886 * math.pow(2, 343))\n'
                       "check('2541561614016603', 7, 6809238241012224 * math.pow(2, -9))\n"
                       "check('2', 16, 4503599627370496 * math.pow(2, -51))\n"
                       "check('7552101701146440', 8, 8677628707447808 * math.pow(2, -5))\n"
                       "check('325062242200666', 8, 7497729005808640 * math.pow(2, -9))\n"
                       "check('u57zlmu2znsa0yo', 36, 5516977000306816 * math.pow(2, 25))\n"
                       "check('er0uygw6zqmsai5h0zmv', 36, 4864736123348362 * math.pow(2, 50))\n"
                       "check('5ubykumn068hh47ldmepxf78mlwvlq83u84ccey0j2lbkfpk68y10phvaz6djjx40gz1rveuu4kk1vqvy3elxp9l1yhgdtwtxp7g4wlj1gxx3pvk1rq5fv87jy3n8p491fu8rst0j338f8s0c1yit5d5wj6zclxt6fr7225ixef8rk0kx6s7rbahnoomzj3zqsd8x49lecplecdkekb5g0nmp6va2f7j2r0rou394ymxtk97f9hp55wz6mo4elpy8vwxtn5qc1dm4oseufl2woblyfx7kj2mcuy57rkfu50uwpzrhz83ts66ci7lcmtd0h6wfscav7', "
                       '36, math.HUGE)\n'
                       "check('1010110111111', 2, 6120981231828992 * math.pow(2, -40))\n"
                       "check('8098882455488749711853891411434776645742851081171681436651981873203345071147026231400773937746447952233311388196484025927832451914848167568699707749922163404742824986296259685366872132163940501147067', "
                       '10, 7624085044771704 * math.pow(2, 608))\n'
                       "check('mzjadlfbbwndewa1u0', 36, 5990002019558905 * math.pow(2, 40))\n"
                       "check('4ce722ca42edba6e2cc7884a42a2ee6714ae90d', 16, 5411558709574511 * math.pow(2, 102))\n"
                       "check('2', 8, 4503599627370496 * math.pow(2, -51))\n"
                       "check('9742891770063941534424496', 10, 4536887523747953 * math.pow(2, 31))\n"
                       "check('65869120487938229710418601725487313121004438843490046976380543352751468415381058979412496712359544104716471766772552133239759622937903489667399401625033954756284249963697255819673108764324305101732745', "
                       '10, 7750942478551646 * math.pow(2, 611))\n'
                       "check('1011100101101110111010000110000100011000000011000010001010001011000100111010001111101000011000111101110000100111111100010001101000010011010000000101100110111110111010010001101101101101100101001010101110110101100101000001110010000011001001111111011100011100010100001100010011111000001010101011111011111111100001100110101101110', "
                       '2, 6524351878988164 * math.pow(2, 272))\n'
                       "check('4', 16, 4503599627370496 * math.pow(2, -50))\n"
                       "check('3115843867829763211198470', 10, 5803711466174132 * math.pow(2, 29))\n"
                       "check('111101101111010', 2, 8688890638499840 * math.pow(2, -38))\n"
                       "check('f42bc', 16, 8590999743889408 * math.pow(2, -33))\n"
                       "check('124030241244152', 7, 7604049136132096 * math.pow(2, -13))\n"
                       "check('6130343206333011142215325', 8, 6949889572782374 * math.pow(2, 22))\n"
                       "check('100111000100111000', 2, 5499482284228608 * math.pow(2, -35))\n"
                       "check('151827733559729', 10, 4858487473911328 * math.pow(2, -5))\n"
                       "check('1101100110000111', 2, 7653563001995264 * math.pow(2, -37))\n"
                       "check('b05a6aebded0bf68c1f66a57f2c87d02f615dd9ff67f5a0ba547e61ad6d0294d44f0097d721c0d67a72175df264520f68bd19a3dd26db23e97e1365584ecfd83c0b96573801a5f0b3ec2540ba670bb799f3b1495d27a6c7fe06d6ef4b7f6d32aeeeb4fb3', "
                       '16, 6204876396419608 * math.pow(2, 747))\n'
                       "check('100101001000111111101101100011110010101', 2, 5227068378136576 * math.pow(2, -14))\n"
                       "check('30067232422156453017', 8, 6785801942133080 * math.pow(2, 6))\n"
                       "check('10001001111010101000110110111111010000100101100100110010101001001010100111000111111010100100100011101101001011101110111110011011101001100100101101100101110110000100011011001010011010001101110010011000', "
                       '2, 4852495791180582 * math.pow(2, 147))\n'
                       "check('412621260332223411022461501130622446143515234452110004545026061532634614526505215266411543326053622404641666203600055313506206246411150601415654023642135352152231242112656420440364443206115203316542450661254065110612402503311564215630416522526640530033542665450651221634201624334426026540324135301466', "
                       '7, 6238957333814560 * math.pow(2, 789))\n'
                       "check('1606134365662036563521060410002032655623612266235360111136363432620321200545260214164064246332024135', "
                       '7, 8035087418299991 * math.pow(2, 226))\n'
                       "check('11111000100100011000', 2, 8745721645760512 * math.pow(2, -33))\n"
                       "check('10011', 2, 5348024557502464 * math.pow(2, -48))\n"
                       "check('526563064250043241324144414201131026235050605533431614054622365500463566001013442423105204656223232152464055663545331321340545545563612643365346625445652455240204235643354356102223552634445011450155333116352411320326060563614120046231431363305552000165243326154461432216051026530160055341416323504053410114464211604050322041016240', "
                       '7, 4693240404224814 * math.pow(2, 874))\n'
                       "check('61344476262760203', 8, 6958980004807180 * math.pow(2, -2))\n"
                       "check('11706fcb73e2b53aa97397c4e07ba7fede5a08bfc38c7e64964c33f8366d', 16, 4908700061131445 * "
                       'math.pow(2, 184))\n'
                       "check('992568486945722699511357860365730119069984923110257556866593031327064651626023855542265301676440452970648782433155250447213978562462064144781783265854027985877100267622549277905227815846497726413956660838395995081902287483450038809700574359060525068867422591263517098764110098157341867215116377227403', "
                       '10, 6674897113051571 * math.pow(2, 944))\n'
                       "check('1001011111110010111000010001100001011001111000010111001100000100101101111111100111010010101110101000101100010100100100011000111010110001100100001111010100010100111101110111100011001110110110111010111001101101001000101111001001100000100101100101001110100010110100111110011000100001101011110111101101111100101101000100110010110100', "
                       '2, 5346221259177006 * math.pow(2, 275))\n'
                       "check('1512564123295189293152617351390776278387', 10, 5004654872132192 * math.pow(2, 78))\n"
                       "check('yv120mrepjygb7x4fh', 36, 4542177137699964 * math.pow(2, 41))\n"
                       "check('7579749460845192267', 10, 7402099082856633 * math.pow(2, 10))\n"
                       "check('9929714376909682683', 10, 4848493348100431 * math.pow(2, 11))\n"
                       "check('5', 8, 5629499534213120 * math.pow(2, -50))\n"
                       "check('f360c6582819467262', 16, 8563103042437929 * math.pow(2, 19))\n"
                       "check('55976848816019805', 10, 6997106102002476 * math.pow(2, 3))\n"
                       "check('af265b5d8922d74f', 16, 6162536847189083 * math.pow(2, 11))\n"
                       "check('82634699293690188', 10, 5164668705855637 * math.pow(2, 4))\n"
                       "check('4257031622652362', 8, 4888539450482240 * math.pow(2, -5))\n"
                       "check('664321517103712633321526312742335710422437205351302665506344150302454357103451571036116444322175577247750270252300462770241643265212776016267360276241130331732201516465536223046533234403633232035712177413310267725315742047704723553762422176165710314271675335014465276025717605423763244617762054163220351503041323335366034623441675', "
                       '8, 7677396791053006 * math.pow(2, 937))\n'
                       "check('53266643543024533', 7, 5838122006688704 * math.pow(2, -5))\n"
                       "check('5a6ee981d812206daa481be351995526f03199e04cf7f97fb1e7dac4956526bd128451d4b026f3aa3c1b7e525cc5d5ef50a9', "
                       '16, 6363674272203912 * math.pow(2, 346))\n'
                       "check('74551776024302066416', 8, 8543754051260634 * math.pow(2, 7))\n"
                       "check('10010010010000', 2, 5145714417991680 * math.pow(2, -39))\n"
                       "check('ju6x8r30tyjsvdpuptzo', 36, 6542751183192679 * math.pow(2, 50))\n"
                       "check('cc652282b6a17b804e85f63b738eb4b03aeada5949dde03db63becdfd704ead597bcb44e49ed645c5f0593483b5a11eace314bd3efd78955dafffa0846e1144e811b6e80a1788e087dd06a9d437e5ee03146cf9285ae5795634bd012704862dfbf379cd7', "
                       '16, 7191511768159279 * math.pow(2, 747))\n'
                       "check('3b44873d5466fb67335d76fcacc4f08521183486', 16, 8341185633071998 * math.pow(2, 105))\n"
                       "check('4a4c9f76d2dea559', 16, 5228349013407657 * math.pow(2, 10))\n"
                       "check('320020507364703466515730042324426426126', 8, 7319492859496247 * math.pow(2, 63))\n"
                       "check('48984633683294211139571646972713228716725735987638727854819207785464633742654899314962880851570183055013512339236104892770773740774793305423131677898297202794931722759722880690547593812119563241245317', "
                       '10, 5764113369050712 * math.pow(2, 611))\n'
                       "check('44496', 10, 6115483673690112 * math.pow(2, -37))\n"
                       "check('4014184094000597898517195130785653397425', 10, 6640910515552070 * math.pow(2, 79))\n"
                       "check('4', 8, 4503599627370496 * math.pow(2, -50))\n"
                       "check('6', 10, 6755399441055744 * math.pow(2, -50))\n"
                       "check('203204556513041', 7, 5743082743083008 * math.pow(2, -12))\n"
                       "check('1101200012121022', 3, 5374533095653376 * math.pow(2, -28))\n"
                       "check('281ddd8c6497e1ee0a8b1db671b3ddce506dec1d46a62232e775622b8394e8c6e713a738d5fad476dffd3de1350596e750a2ce7e453c01fd56bcca5bade99520f8e3b0e306462a369768da73daf3b803f66bc8bd368c0ba7188275a52ce18c5ab95748255650c83c9ad2e944fd3ee0e990083bbcc733000343199573d8dd2186430fd2bb098628af09081a35e0560b3276a557e2dd6761e26db8be556d66b78e08e42c99ed', "
                       '16, math.HUGE)\n'
                       "check('adcc8a435b1e08353bb7dbc33e43a8d75d9e3e110e70e7874707c2212cdca91e561eca435a53b423954c85edc745386b9555b8982db8536eedf7c7987a02660657a4924463f6f9de5d7f6063757606f83129bc192696be8799ae68980b74ffb37024e7ab', "
                       '16, 6115008147317697 * math.pow(2, 747))\n'
                       "check('89f554e2e74239326caa5b238459bd5cbb989823', 16, 4853977092778055 * math.pow(2, 107))\n"
                       "check('21201021012111122211011100022000020102022202212210111022202111110100222000001120101220122012110010000120112211002220212220002210222211222221200210002222122000221212001221121021002021001200002220211102', "
                       '3, 7679728808072112 * math.pow(2, 264))\n'
                       "check('0', 2, 0 * math.pow(2, -53))\n"
                       "check('1011122202000021', 3, 4516122946699264 * math.pow(2, -28))\n"
                       "check('1110111010000101111101010', 2, 8392291471327232 * math.pow(2, -28))\n"
                       "check('a4899', 16, 5789143468605440 * math.pow(2, -33))\n"
                       "check('9835004016260184230761935974603684223487983366543820415595252331901183664158924252923512183304632299', "
                       '10, 5062624956634866 * math.pow(2, 280))\n'
                       "check('47198', 10, 6486843725971456 * math.pow(2, -37))\n"
                       "check('u4hyc1nira0g504', 36, 5513300448929119 * math.pow(2, 25))\n"
                       "check('847257905400922419', 10, 6619202385944706 * math.pow(2, 7))\n"
                       "check('60009', 10, 8247574158901248 * math.pow(2, -37))\n"
                       "check('1111010011010000011011001001001100000110001101001010010010100101010101111011100101110111100111100001', "
                       '2, 8613632382387861 * math.pow(2, 47))\n'
                       "check('40179033499897131', 10, 5022379187487141 * math.pow(2, 3))\n"
                       "check('523015316343267743', 8, 5964211599882226 * math.pow(2, 1))\n"
                       "check('339293250574589', 10, 5428692009193424 * math.pow(2, -4))\n"
                       "check('5610520350332323561214052450552143214023315106243423210342', 7, 6708850838475793 * "
                       'math.pow(2, 110))\n'
                       "check('2121000201120212010122112202220220220000', 3, 5132156894687775 * math.pow(2, 11))\n"
                       "check('35137432503504701', 8, 8215304600833544 * math.pow(2, -3))\n"
                       "check('3', 7, 6755399441055744 * math.pow(2, -51))\n"
                       "check('cf29da9bcb98ce2c52e0b53dbd7713d5866f74f7', 16, 7288917384065818 * math.pow(2, 107))\n"
                       "check('12126067105420601161307664611201636541376665534450170013336702466113664627371444526733244355307135115763435070475225301711233043060105430220245642712142433245576541531605522020041617052563463752713274124066331542111220064366757571547742267424175135714041342505664727246323311320057507325511427152122', "
                       '8, 5724175937443860 * math.pow(2, 842))\n'
                       "check('64532', 7, 8821381789646848 * math.pow(2, -39))\n"
                       "check('3894975055117763155610248879163841362468409000538080155297604887164195340358197045568377252290426959', "
                       '10, 8019843362304038 * math.pow(2, 278))\n'
                       "check('10101000111010000011', 2, 5942886117933056 * math.pow(2, -33))\n"
                       "check('910415821082099', 10, 7283326568656792 * math.pow(2, -3))\n"
                       "check('790042413938191073', 10, 6172206358892118 * math.pow(2, 7))\n"
                       "check('2617734332057605217156636533257240302316', 8, 6262512653164882 * math.pow(2, 66))\n"
                       "check('110000010000110', 2, 6792233080586240 * math.pow(2, -38))\n"
                       "check('mbb8ymmed52y50f2', 36, 4594303166609434 * math.pow(2, 30))\n"
                       "check('f0bb572feb267e58e423756bd0bad4c6bc2519edc745f927831583d7f833379c66f4255c462e39026a12c83c9e6560b5bcbf', "
                       '16, 8469997193880784 * math.pow(2, 347))\n'
                       "check('3ab15', 16, 8260252902359040 * math.pow(2, -35))\n"
                       "check('2621568797854159190640096', 10, 4883052404698281 * math.pow(2, 29))\n"
                       "check('4047685569102287110', 10, 7905635877152905 * math.pow(2, 9))\n"
                       "check('192c160ef1c9bc38f', 16, 7085347669395900 * math.pow(2, 12))\n"
                       "check('qzlk2fowb2moulnep1j', 36, 7911879893060062 * math.pow(2, 45))\n"
                       "check('1210002010102221200020100', 3, 8239860820574208 * math.pow(2, -14))\n"
                       "check('726f8c0b98ba243af15d7a99f', 16, 8052698656419465 * math.pow(2, 46))\n"
                       "check('10100010000101111110', 2, 5703149633404928 * math.pow(2, -33))\n"
                       "check('faefbf4a7f9274b1', 16, 8829043630666319 * math.pow(2, 11))\n"
                       "check('10001101100101001111000010001001111010011000001010000111111110011001000010010010011111010100110111100100110000101100000101110110010001101110110111011010101010001010101111010010011001100100011011101001100010101100011110001010000011010001000101110001111111000110011111001010010010001110111010100011110', "
                       '2, 4981466567880785 * math.pow(2, 246))\n'
                       "check('2212200020210212', 3, 5540536668651520 * math.pow(2, -27))\n"
                       "check('26056', 8, 6217738255073280 * math.pow(2, -39))\n"
                       "check('367435866986263608089210745087956543530916586111149603821230695579769225023659918661799115062501556438836414594110468764690496861181203599705002083035184478581397751809169563709477344672164504824614953043557980562167544545426612770153004649340407538587456458092786754559301231855002204641310912538582840691260847416645445759921001', "
                       '10, math.HUGE)\n'
                       "check('2489763496512825855757340', 10, 4637545899511922 * math.pow(2, 29))\n"
                       "check('731976655728198569498811606996221642911908479943868182417475804606006427998029137690671318098143484952793074261334383345395581012749789576144839408984509761978068048665537897404358077961643520117735232190865229270280598682066645939995343445989218058152494635384997507568209940907221928227319908827359635685008216375824211322898273', "
                       '10, math.HUGE)\n'
                       "check('7', 10, 7881299347898368 * math.pow(2, -50))\n"
                       "check('13794cb70d5d572722d', 16, 5481394953084247 * math.pow(2, 20))\n"
                       "check('5634053534534652435025365', 7, 8668101904710836 * math.pow(2, 17))\n"
                       "check('66195', 10, 4548885762539520 * math.pow(2, -36))\n"
                       "check('8316458583497459254521981', 10, 7745305619665849 * math.pow(2, 30))\n"
                       "check('b855b5b0ceb45f92', 16, 6485704319817356 * math.pow(2, 11))\n"
                       "check('c163883262b27fe9b', 16, 6804263389648464 * math.pow(2, 15))\n"
                       "check('211655466356247236133014041512576025437626500500262211704311', 8, 4849781301661342 * "
                       'math.pow(2, 126))\n'
                       "check('2112220212102020210210201022121001201220', 3, 5051110329131566 * math.pow(2, 11))\n"
                       "check('6507866750365080478', 10, 6355338623403399 * math.pow(2, 10))\n"
                       "check('10111001101100010', 2, 6533435531198464 * math.pow(2, -36))\n"
                       "check('23632', 7, 6759797487566848 * math.pow(2, -40))\n"
                       "check('3126115511455525630624543105103125320620015441133131620431225422613251456634105222062530324435322234', "
                       '7, 6859245630885624 * math.pow(2, 227))\n'
                       "check('31c143125efe15cb7aa', 16, 7002383837003531 * math.pow(2, 21))\n"
                       "check('b', 16, 6192449487634432 * math.pow(2, -49))\n"
                       "check('618350758150554913', 10, 4830865298051210 * math.pow(2, 7))\n"
                       "check('c930b81cf3d07093225d02eea0189ede12765ccf879158ceef0300cf2d788bd0fa3afe7b782206609d27b1e0b907f492b41a', "
                       '16, 7078754704587278 * math.pow(2, 347))\n'
                       "check('3ft8rmo5qtxyrku0bcc85bzut7agupta6gd8rnabk8owivhuc1j9xk3uwumq', 36, 7882972462399865 * "
                       'math.pow(2, 254))\n'
                       "check('dx4avm9doderd9gpsqsvgt0z5qmgloervgc0i4ho04yi1xn226vkpujzjb8njdyt11qf4sj6na5alykvll41o0ygdh7fxjeuct56qtn5do3lta36hovmso3zdpqkp7peipv346h1jv73718pm4zptakhw5u0xb2c25espwqejuff6edviu1tfzwc53tb5n6lciu5dqdtvsm837l56r3ax5y9xqcdnsvip21qz7r4pw1z7lka9fresfg71zebjva7vtfw2c97whunmch2enrq8yuco9ui79e46txee5rpqb4g', "
                       '36, math.HUGE)\n'
                       "check('cb88ab36edeeae40c813abf446a9776132ae7253ce804aed325324843185504c4c9aa41c8d9464d274e04f956e72d7c718dc4600887718749ebee7c5984f54b28f02a2c7d51816680237b7713b618136197aca171e816d44a4274e41b2ddd66e551de40d', "
                       '16, 7161211151826390 * math.pow(2, 747))\n'
                       "check('5252997726221658060908342', 10, 4892235366834009 * math.pow(2, 30))\n"
                       "check('21012120210121001', 3, 6939763932135424 * math.pow(2, -26))\n"
                       "check('130473135075709087187683', 10, 7776804868919199 * math.pow(2, 24))\n"
                       "check('0', 3, 0 * math.pow(2, -53))\n"
                       "check('3235446627594037610', 10, 6319231694519605 * math.pow(2, 9))\n"
                       "check('6', 10, 6755399441055744 * math.pow(2, -50))\n"
                       "check('111100000011000', 2, 8450846371086336 * math.pow(2, -38))\n"
                       "check('b6216538b2fe292e16b24abdc92441a67e89bbd5d614e4d8ff1736cccbece81a26d0bd8a6845b836891f08eb1ccc6915ac2db0816c56f59cbec42c2a4cdc063c9cbd94ef7880945bde9927b120f3f536d4f7e6a7d70d35cfd1516722272070f972e4fd82', "
                       '16, 6408145548500933 * math.pow(2, 747))\n'
                       "check('486c756a447eebc7ebcd982009bc676e2b99cdac7d4b4db724099d7cf476b54de5f258e12f218476944a178d5dd9eef6778028d1ceddfc6b5596f31e9f22c16bf20318d4ff03fffe89aa854e0f7a752cac10ce2906f56d95816a2bd0bf456973092457a', "
                       '16, 5096362468253627 * math.pow(2, 742))\n'
                       "check('a30d9', 16, 5736916666286080 * math.pow(2, -33))\n"
                       "check('426245264526355', 7, 6133803807684608 * math.pow(2, -11))\n"
                       "check('56fd25c860fd23007b10b0568', 16, 6121296678633289 * math.pow(2, 46))\n"
                       "check('80961494519905092120094019070208067936083435724181579461548900347766486043324656214695500707818954681746128336031124832847628617165532628646163896125510758489353232818195992111242881931526140287376714', "
                       '10, 4763445164842226 * math.pow(2, 612))\n'
                       "check('60257237107430687', 10, 7532154638428836 * math.pow(2, 3))\n"
                       "check('f2d20afe1e08996031cbaf41c357c5429a4c429b279688d58a9f36d4d8f63e4885c4b8b452bca106a467be2028a7fbdf8d46bca79b938c7ba903278a76e2732e15c2734bea0566e9accd474ea13f4b2dc5cf19ef69a5c81ac644b0339bb14570fc0c4df525efe168c97ffb74f4d6b7a334ed08e817cd4bda93bb407535faf1e504fa04014fa58ee55a8b7babfd91ad52cb817caeb95110804870ba4d58a2926b245a950308', "
                       '16, math.HUGE)\n'
                       "check('93526571197092231035', 10, 5708408886541274 * math.pow(2, 14))\n"
                       "check('10011', 2, 5348024557502464 * math.pow(2, -48))\n"
                       "check('vayb1wgvzonvhp4xp64nzgenc', 36, 4651078238267347 * math.pow(2, 77))\n"
                       "check('341053336400350554044224142125235350335646020356463443201623021634054553032111153202206532225104330641616660006460352153500616642024520120602654314655466644332564411414313564142531362153526332601141261166112066042551633064355341521564436144121626660601120654606432414654646636110502521050340135314504', "
                       '7, 5336308425882431 * math.pow(2, 789))\n'
                       "check('901699589338866', 10, 7213596714710928 * math.pow(2, -3))\n"
                       "check('gu74k34j2csgz4d8nhkqdr6ry9jh2h0ztzithk24', 36, 7320153095516384 * math.pow(2, 153))\n"
                       "check('110001100110111', 2, 6981623958470656 * math.pow(2, -38))\n"
                       "check('643d3ce95401e557eb72e26075a5d12415830fa3', 16, 7053707373248633 * math.pow(2, 106))\n"
                       "check('110222121000102100221111212002122001100121010022101001012000020022200202100100212112022001200220211120200212102102001122002202210210022000001021200022101122111102012222110220021011011222020011112220112001221102102202022210111001012120222120012100021101011210120010201021202001001220022001020100111000002202202112120122211211200021', "
                       '3, 8892461922185270 * math.pow(2, 469))\n'
                       "check('134514304631083', 10, 8608915496389312 * math.pow(2, -6))\n"
                       "check('103278428224399', 10, 6609819406361536 * math.pow(2, -6))\n"
                       "check('295f0', 16, 5822463824887808 * math.pow(2, -35))\n"
                       "check('9278285119543082064131631', 10, 8641076385549346 * math.pow(2, 30))\n"
                       "check('101000011101100000000101111111011110101', 2, 5694373937102848 * math.pow(2, -14))\n"
                       "check('2222121202002211', 3, 5750540302548992 * math.pow(2, -27))\n"
                       "check('clgbqpbcrw262drx3', 36, 5835128461354538 * math.pow(2, 34))\n"
                       "check('5n74f2pozcvzu49qroma1x7iz9gmgjnud4yd5wlplo7msixq1wt8ikch7ezfnczm1qbydc92n3oijpyccuv7vj8q0inopddkevuh', "
                       '36, 5619610242483547 * math.pow(2, 462))\n'
                       "check('506571755186898760005952715178866492879125595978106735489440', 10, 5678865780909827 * "
                       'math.pow(2, 146))\n'
                       "check('8bed8265a6da3df5adbe9c0bc237c9fcd4056f8222e38056623796472932204066bde6aca8b471604312469a41d6e00d6f58', "
                       '16, 4923270758718280 * math.pow(2, 347))\n'
                       "check('dd4494a5f3ebaebc9ab90fcd9', 16, 7785171885391222 * math.pow(2, 47))\n"
                       "check('2001202022222111221200021111002200010021112202220012110102000000102120021002211220012101201112121121020012012002112211022212201101212011201221022002022210120220100101002021020110011121020002212021221', "
                       '3, 8223458962014665 * math.pow(2, 262))\n'
                       "check('1211121111000211', 3, 7077310461116416 * math.pow(2, -28))\n"
                       "check('210022122100012100', 3, 5132484090003456 * math.pow(2, -24))\n"
                       "check('624401063530561460', 7, 5935871087947136 * math.pow(2, -2))\n"
                       "check('110110100101110', 2, 7682837499084800 * math.pow(2, -38))\n"
                       "check('100121020200001022022012211222002212202122021012112120200022', 3, 6855381664765637 * "
                       'math.pow(2, 41))\n'
                       "check('656ee1926dd4c597b5', 16, 7137721937786161 * math.pow(2, 18))\n"
                       "check('3211612447065574547030323350240461515542', 8, 7361321198346029 * math.pow(2, 66))\n"
                       "check('4555578897310847', 10, 4555578897310847 * math.pow(2, 0))\n"
                       "check('4', 8, 4503599627370496 * math.pow(2, -50))\n"
                       "check('31c3bc66bc0a856483000d02a10867adbae766b7', 16, 7003743901844803 * math.pow(2, 105))\n"
                       "check('2510109710792142205431532', 10, 4675443676844504 * math.pow(2, 29))\n"
                       "check('1f2ba9c99239ecad48c1c2a270121888533d18567d62a6b9a38870cd73e6', 16, 8773732509301229 * "
                       'math.pow(2, 184))\n'
                       "check('62416277635661331236', 8, 7111194428935013 * math.pow(2, 7))\n"
                       "check('405102021777336072', 8, 4593829508210205 * math.pow(2, 1))\n"
                       "check('136017417254562574014601747076323540564162633315164277072404066461221723234622205277432660735564673341136517772456263734620331141750615671701122401730664342233064271155500356727076455314704517675241503607340000141475474600614570411206127312413554676246505644512374765117677476710347054036114621716100', "
                       '8, 6616796373568248 * math.pow(2, 845))\n'
                       "check('1110011101101110', 2, 8142708237402112 * math.pow(2, -37))\n"
                       "check('56610504063525015422354453341120306105152412146606353130005120005010544441216105226552330404513412353160242434121445642450244160141400520500312211534303050013365401265114650556344600441455025063464052', "
                       '7, 5335158994075821 * math.pow(2, 509))\n'
                       "check('46142011240635643163', 7, 6967654442606513 * math.pow(2, 3))\n"
                       "check('1465834356604078', 10, 5863337426416312 * math.pow(2, -2))\n"
                       "check('1101110001111101111011001110011011111001100100100011111100010110110110111010000001000000000110011010', "
                       '2, 7757868914651720 * math.pow(2, 47))\n'
                       "check('21021221102212', 3, 8324533530394624 * math.pow(2, -31))\n"
                       "check('548340435120074238006346772215507362726880153683675185587449', 10, 6147108877287696 * "
                       'math.pow(2, 146))\n'
                       "check('1110100010001111', 2, 8182428094955520 * math.pow(2, -37))\n"
                       "check('97894613975389588', 10, 6118413373461849 * math.pow(2, 4))\n"
                       "check('2140113162341204', 8, 4926458257514752 * math.pow(2, -6))\n"
                       "check('22029776449905080', 10, 5507444112476270 * math.pow(2, 2))\n"
                       "check('2e58ea894ae7b80be68913194010476c33a8dc41d875f4f3d7663c9de2e13202ac1810f71fbfcc8f84f9d905b5842c6dab99a8e5fe89dc8bc163b8419204dec3c62b6dd3afa0fbd78d99001399dd4a8ff1de7b2e307ceb2127eae9a0ae838bfe04b4b232c9ce7d244f870891e2f894655fa2a56b8d34e3a6b6929319e6452971d341651648b6053f33d5adfb1321787e9ccf14faf35', "
                       '16, math.HUGE)\n'
                       "check('a1966f5eb3f2a919d2f2c52dc46e28836e52f2d88047cb1b1f4d3dc1d0af', 16, 5685359540600405 * "
                       'math.pow(2, 187))\n'
                       "check('e47c0', 16, 8039079266484224 * math.pow(2, -33))\n"
                       "check('9007199254740992', 10, 4503599627370496 * math.pow(2, 1))\n"
                       "check('20000000000000', 16, 4503599627370496 * math.pow(2, 1))\n"
                       "check('9007199254740994', 10, 4503599627370497 * math.pow(2, 1))\n"
                       "check('9007199254740993', 10, 4503599627370496 * math.pow(2, 1))\n"
                       "check('20000000000001', 16, 4503599627370496 * math.pow(2, 1))\n"
                       "check('9007199254740995', 10, 4503599627370498 * math.pow(2, 1))\n"
                       "check('9007199254740994', 10, 4503599627370497 * math.pow(2, 1))\n"
                       "check('20000000000002', 16, 4503599627370497 * math.pow(2, 1))\n"
                       "check('9007199254740996', 10, 4503599627370498 * math.pow(2, 1))\n"
                       "check('18014398509481985', 10, 4503599627370496 * math.pow(2, 2))\n"
                       "check('40000000000001', 16, 4503599627370496 * math.pow(2, 2))\n"
                       "check('18014398509481989', 10, 4503599627370497 * math.pow(2, 2))\n"
                       "check('18014398509481986', 10, 4503599627370496 * math.pow(2, 2))\n"
                       "check('40000000000002', 16, 4503599627370496 * math.pow(2, 2))\n"
                       "check('18014398509481990', 10, 4503599627370498 * math.pow(2, 2))\n"
                       "check('18014398509481987', 10, 4503599627370497 * math.pow(2, 2))\n"
                       "check('40000000000003', 16, 4503599627370497 * math.pow(2, 2))\n"
                       "check('18014398509481991', 10, 4503599627370498 * math.pow(2, 2))\n"
                       "check('1152921504606847103', 10, 4503599627370496 * math.pow(2, 8))\n"
                       "check('100000000000007f', 16, 4503599627370496 * math.pow(2, 8))\n"
                       "check('1152921504606847359', 10, 4503599627370497 * math.pow(2, 8))\n"
                       "check('1152921504606847104', 10, 4503599627370496 * math.pow(2, 8))\n"
                       "check('1000000000000080', 16, 4503599627370496 * math.pow(2, 8))\n"
                       "check('1152921504606847360', 10, 4503599627370498 * math.pow(2, 8))\n"
                       "check('1152921504606847105', 10, 4503599627370497 * math.pow(2, 8))\n"
                       "check('1000000000000081', 16, 4503599627370497 * math.pow(2, 8))\n"
                       "check('1152921504606847361', 10, 4503599627370498 * math.pow(2, 8))\n"
                       "check('18446744073709553663', 10, 4503599627370496 * math.pow(2, 12))\n"
                       "check('100000000000007ff', 16, 4503599627370496 * math.pow(2, 12))\n"
                       "check('18446744073709557759', 10, 4503599627370497 * math.pow(2, 12))\n"
                       "check('18446744073709553664', 10, 4503599627370496 * math.pow(2, 12))\n"
                       "check('10000000000000800', 16, 4503599627370496 * math.pow(2, 12))\n"
                       "check('18446744073709557760', 10, 4503599627370498 * math.pow(2, 12))\n"
                       "check('18446744073709553665', 10, 4503599627370497 * math.pow(2, 12))\n"
                       "check('10000000000000801', 16, 4503599627370497 * math.pow(2, 12))\n"
                       "check('18446744073709557761', 10, 4503599627370498 * math.pow(2, 12))\n"
                       "check('36893488147419107327', 10, 4503599627370496 * math.pow(2, 13))\n"
                       "check('20000000000000fff', 16, 4503599627370496 * math.pow(2, 13))\n"
                       "check('36893488147419115519', 10, 4503599627370497 * math.pow(2, 13))\n"
                       "check('36893488147419107328', 10, 4503599627370496 * math.pow(2, 13))\n"
                       "check('20000000000001000', 16, 4503599627370496 * math.pow(2, 13))\n"
                       "check('36893488147419115520', 10, 4503599627370498 * math.pow(2, 13))\n"
                       "check('36893488147419107329', 10, 4503599627370497 * math.pow(2, 13))\n"
                       "check('20000000000001001', 16, 4503599627370497 * math.pow(2, 13))\n"
                       "check('36893488147419115521', 10, 4503599627370498 * math.pow(2, 13))\n"
                       "check('1208925819614629308923903', 10, 4503599627370496 * math.pow(2, 28))\n"
                       "check('100000000000007ffffff', 16, 4503599627370496 * math.pow(2, 28))\n"
                       "check('1208925819614629577359359', 10, 4503599627370497 * math.pow(2, 28))\n"
                       "check('1208925819614629308923904', 10, 4503599627370496 * math.pow(2, 28))\n"
                       "check('100000000000008000000', 16, 4503599627370496 * math.pow(2, 28))\n"
                       "check('1208925819614629577359360', 10, 4503599627370498 * math.pow(2, 28))\n"
                       "check('1208925819614629308923905', 10, 4503599627370497 * math.pow(2, 28))\n"
                       "check('100000000000008000001', 16, 4503599627370497 * math.pow(2, 28))\n"
                       "check('1208925819614629577359361', 10, 4503599627370498 * math.pow(2, 28))\n"
                       "check('1267650600228229542234191560703', 10, 4503599627370496 * math.pow(2, 48))\n"
                       "check('100000000000007fffffffffff', 16, 4503599627370496 * math.pow(2, 48))\n"
                       "check('1267650600228229823709168271359', 10, 4503599627370497 * math.pow(2, 48))\n"
                       "check('1267650600228229542234191560704', 10, 4503599627370496 * math.pow(2, 48))\n"
                       "check('10000000000000800000000000', 16, 4503599627370496 * math.pow(2, 48))\n"
                       "check('1267650600228229823709168271360', 10, 4503599627370498 * math.pow(2, 48))\n"
                       "check('1267650600228229542234191560705', 10, 4503599627370497 * math.pow(2, 48))\n"
                       "check('10000000000000800000000001', 16, 4503599627370497 * math.pow(2, 48))\n"
                       "check('1267650600228229823709168271361', 10, 4503599627370498 * math.pow(2, 48))\n"
                       "check('1329227995784916020477759649956757503', 10, 4503599627370496 * math.pow(2, 68))\n"
                       "check('100000000000007ffffffffffffffff', 16, 4503599627370496 * math.pow(2, 68))\n"
                       "check('1329227995784916315625664829309583359', 10, 4503599627370497 * math.pow(2, 68))\n"
                       "check('1329227995784916020477759649956757504', 10, 4503599627370496 * math.pow(2, 68))\n"
                       "check('1000000000000080000000000000000', 16, 4503599627370496 * math.pow(2, 68))\n"
                       "check('1329227995784916315625664829309583360', 10, 4503599627370498 * math.pow(2, 68))\n"
                       "check('1329227995784916020477759649956757505', 10, 4503599627370497 * math.pow(2, 68))\n"
                       "check('1000000000000080000000000000001', 16, 4503599627370497 * math.pow(2, 68))\n"
                       "check('1329227995784916315625664829309583361', 10, 4503599627370498 * math.pow(2, 68))\n"
                       "check('179769313486231580793728971405303415079934132710037826936173778980444968292764750946649017977587207096330286416692887910946555547851940402630657488671505820681908902000708383676273854845817711531764475730270069855571366959622842914819860834936475292719074168444365510704342711559699508093042880177904174497791', "
                       '10, 9007199254740991 * math.pow(2, 911) * math.pow(2, 60))\n'
                       "check('fffffffffffffbffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff', "
                       '16, 9007199254740991 * math.pow(2, 911) * math.pow(2, 60))\n'
                       "check('1111111111111111111111111111111111111111111111111111101111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111', "
                       '2, 9007199254740991 * math.pow(2, 911) * math.pow(2, 60))\n'
                       "check('179769313486231580793728971405303415079934132710037826936173778980444968292764750946649017977587207096330286416692887910946555547851940402630657488671505820681908902000708383676273854845817711531764475730270069855571366959622842914819860834936475292719074168444365510704342711559699508093042880177904174497792', "
                       '10, math.HUGE)\n'
                       "check('fffffffffffffc00000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000', "
                       '16, math.HUGE)\n'
                       "check('1111111111111111111111111111111111111111111111111111110000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000', "
                       '2, math.HUGE)\n'
                       "check('179769313486231580793728971405303415079934132710037826936173778980444968292764750946649017977587207096330286416692887910946555547851940402630657488671505820681908902000708383676273854845817711531764475730270069855571366959622842914819860834936475292719074168444365510704342711559699508093042880177904174497793', "
                       '10, math.HUGE)\n'
                       "check('fffffffffffffc00000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000001', "
                       '16, math.HUGE)\n'
                       "check('1111111111111111111111111111111111111111111111111111110000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000001', "
                       '2, math.HUGE)\n'
                       "check('179769313486231590772930519078902473361797697894230657273430081157732675805500963132708477322407536021120113879871393357658789768814416622492847430639474124377767893424865485276302219601246094119453082952085005768838150682342462881473913110540827237163350510684586298239947245938479716304835356329624224137215', "
                       '10, math.HUGE)\n'
                       "check('ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff', "
                       '16, math.HUGE)\n'
                       "check('1111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111111', "
                       '2, math.HUGE)\n'
                       "check('179769313486231590772930519078902473361797697894230657273430081157732675805500963132708477322407536021120113879871393357658789768814416622492847430639474124377767893424865485276302219601246094119453082952085005768838150682342462881473913110540827237163350510684586298239947245938479716304835356329624224137216', "
                       '10, math.HUGE)\n'
                       "check('10000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000', "
                       '16, math.HUGE)\n'
                       "check('10000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000', "
                       '2, math.HUGE)\n'
                       "check('89884656743115795386465259539451236680898848947115328636715040578866337902750481566354238661203768010560056939935696678829394884407208311246423715319737062188883946712432742638151109800623047059726541476042502884419075341171231440736956555270413618581675255342293149119973622969239858152417678164812112068608', "
                       '10, 4503599627370496 * math.pow(2, 911) * math.pow(2, 60))\n'
                       "check('8000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000', "
                       '16, 4503599627370496 * math.pow(2, 911) * math.pow(2, 60))\n'
                       "check('1000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000', "
                       '2, 4503599627370496 * math.pow(2, 911) * math.pow(2, 60))\n'
                       "check('100000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000', "
                       '10, 5010420900022432 * math.pow(2, 911) * math.pow(2, 60))\n'
                       "check('8e679c2f5e44ff8f570f09eaa7ea76485961db50c6d2b886e6ddcc111bca7dc5468df6bef700b5a0aa1cc7680c161008908e2b7cbdd995151387b5e683525a14b104ea78e65cfa1254af49665af3bf5ed748af3a385e92169b100000000000000000000000000000000000000000000000000000000000000000000000000000', "
                       '16, 5010420900022432 * math.pow(2, 911) * math.pow(2, 60))\n'
                       "check('1000111001100111100111000010111101011110010001001111111110001111010101110000111100001001111010101010011111101010011101100100100001011001011000011101101101010000110001101101001010111000100001101110011011011101110011000001000100011011110010100111110111000101010001101000110111110110101111101111011100000000101101011010000010101010000111001100011101101000000011000001011000010000000010001001000010001110001010110111110010111101110110011001010100010101000100111000011110110101111001101000001101010010010110100001010010110001000001001110101001111000111001100101110011111010000100100101010010101111010010010110011001011010111100111011111101011110110101110100100010101111001110100011100001011110100100100001011010011011000100000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000', "
                       '2, 5010420900022432 * math.pow(2, 911) * math.pow(2, 60))\n'
                       "check('1000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000', "
                       '10, math.HUGE)\n'
                       "check('5900c19d9aeb1fb996696632a8f289ed37dd29127c43b354504a9f8ab15e8e9b4c18ba375a6071846a51fca1078dca055a58db2df6a7fd2d2c34d1b01213784ceea3128b8ffa1c4b74ed8ddff8d8579b468d6d84633b1b4e20ea00000000000000000000000000000000000000000000000000000000000000000000000000000', "
                       '16, math.HUGE)\n'
                       "check('1011001000000001100000110011101100110101110101100011111101110011001011001101001011001100011001010101000111100101000100111101101001101111101110100101001000100100111110001000011101100110101010001010000010010101001111110001010101100010101111010001110100110110100110000011000101110100011011101011010011000000111000110000100011010100101000111111100101000010000011110001101110010100000010101011010010110001101101100101101111101101010011111111101001011010010110000110100110100011011000000010010000100110111100001001100111011101010001100010010100010111000111111111010000111000100101101110100111011011000110111011111111110001101100001010111100110110100011010001101011011011000010001100011001110110001101101001110001000001110101000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000', "
                       '2, math.HUGE)\n'
                       "print('356 cases, {bad} differ')"},
  'out': '356 cases, 0 differ'},
 {'name': 'neon json.decode texts 1',
  'files': {'main.sf': 'import json\n'
                       'func show(t)\n'
                       '    let r = {pcall(json.decode, t)}\n'
                       "    if r[0] then print('ok', r[1]) else print(r[1]) end\n"
                       'end\n'
                       "show('3')\n"
                       'show(\'"a"\')\n'
                       "show('null')\n"
                       "show('true')\n"
                       "show('false')\n"
                       "show('[]')\n"
                       "show('\\{\\}')\n"
                       "show('[1, 2, 3]')\n"
                       'show(\'\\{"a": 1, "b": [true, null, "x"]\\}\')\n'
                       'show(\' \\t\\n[ 1 , \\{ "k" : "v" \\} ]\\r\\n\')\n'
                       "show('-0')\n"
                       "show('0.5')"},
  'out': 'ok 3\n'
         'ok a\n'
         'ok nil\n'
         'ok true\n'
         'ok false\n'
         'ok {}\n'
         'ok {=}\n'
         'ok {1, 2, 3}\n'
         "ok {a = 1, b = {true, nil, 'x'}}\n"
         "ok {1, {k = 'v'}}\n"
         'ok -0\n'
         'ok 0.5'},
 {'name': 'neon json.decode texts 2',
  'files': {'main.sf': 'import json\n'
                       'func show(t)\n'
                       '    let r = {pcall(json.decode, t)}\n'
                       "    if r[0] then print('ok', r[1]) else print(r[1]) end\n"
                       'end\n'
                       "show('1e3')\n"
                       "show('1E+3')\n"
                       "show('1e-3')\n"
                       "show('-12.5e2')\n"
                       "show('123456789012345678901234567890')\n"
                       "show('1e999')\n"
                       'show(\'"\\\\u0041\\\\u00e9\\\\uac00"\')\n'
                       'show(\'"\\\\ud83d\\\\ude00"\')\n'
                       'show(\'"\\\\"\\\\\\\\\\\\/\\\\b\\\\f\\\\n\\\\r\\\\t"\')\n'
                       'show(\'\\{"a": null\\}\')\n'
                       'show(\'\\{"a": null, "b": 1\\}\')\n'
                       "show('[null, null]')"},
  'out': 'ok 1000\n'
         'ok 1000\n'
         'ok 0.001\n'
         'ok -1250\n'
         'ok 1.2345678901235e+29\n'
         'ok inf\n'
         'ok Aé가\n'
         'ok 😀\n'
         'ok "\\/\x08\x0c'
         '\n'
         '\r'
         '\t\n'
         'ok {=}\n'
         'ok {b = 1}\n'
         'ok {nil, nil}'},
 {'name': 'neon json.decode texts 3',
  'files': {'main.sf': 'import json\n'
                       'func show(t)\n'
                       '    let r = {pcall(json.decode, t)}\n'
                       "    if r[0] then print('ok', r[1]) else print(r[1]) end\n"
                       'end\n'
                       'show(\'""\')\n'
                       'show(\'\\{"": 1\\}\')\n'
                       'show(\'"가나다 😀"\')\n'
                       "show('[[[[1]]]]')\n"
                       'show(\'\\{"a": \\{"b": \\{"c": []\\}\\}\\}\')\n'
                       "show('')\n"
                       "show('   ')\n"
                       "show('nul')\n"
                       "show('tru')\n"
                       "show('fals')\n"
                       "show('nulll')\n"
                       "show('NaN')"},
  'out': 'ok \n'
         "ok {[''] = 1}\n"
         'ok 가나다 😀\n'
         'ok {{{{1}}}}\n'
         'ok {a = {b = {c = {}}}}\n'
         'main.sf:3: invalid JSON at line 1, column 1: expected a value\n'
         'main.sf:3: invalid JSON at line 1, column 4: expected a value\n'
         'main.sf:3: invalid JSON at line 1, column 1: expected a value\n'
         'main.sf:3: invalid JSON at line 1, column 1: expected a value\n'
         'main.sf:3: invalid JSON at line 1, column 1: expected a value\n'
         'main.sf:3: invalid JSON at line 1, column 5: extra text after the value\n'
         'main.sf:3: invalid JSON at line 1, column 1: expected a value'},
 {'name': 'neon json.decode texts 4',
  'files': {'main.sf': 'import json\n'
                       'func show(t)\n'
                       '    let r = {pcall(json.decode, t)}\n'
                       "    if r[0] then print('ok', r[1]) else print(r[1]) end\n"
                       'end\n'
                       "show('Infinity')\n"
                       "show('-Infinity')\n"
                       "show('[NaN]')\n"
                       'show(\'\\{"a": Infinity\\}\')\n'
                       "show('-')\n"
                       "show('-x')\n"
                       "show('+1')\n"
                       "show('.5')\n"
                       "show('01')\n"
                       "show('1.')\n"
                       "show('1.e3')\n"
                       "show('1e')"},
  'out': 'main.sf:3: invalid JSON at line 1, column 1: expected a value\n'
         'main.sf:3: invalid JSON at line 1, column 1: expected a value\n'
         'main.sf:3: invalid JSON at line 1, column 2: expected a value\n'
         'main.sf:3: invalid JSON at line 1, column 7: expected a value\n'
         'main.sf:3: invalid JSON at line 1, column 1: expected a value\n'
         'main.sf:3: invalid JSON at line 1, column 1: expected a value\n'
         'main.sf:3: invalid JSON at line 1, column 1: expected a value\n'
         'main.sf:3: invalid JSON at line 1, column 1: expected a value\n'
         'main.sf:3: invalid JSON at line 1, column 2: extra text after the value\n'
         'main.sf:3: invalid JSON at line 1, column 2: extra text after the value\n'
         'main.sf:3: invalid JSON at line 1, column 2: extra text after the value\n'
         'main.sf:3: invalid JSON at line 1, column 2: extra text after the value'},
 {'name': 'neon json.decode texts 5',
  'files': {'main.sf': 'import json\n'
                       'func show(t)\n'
                       '    let r = {pcall(json.decode, t)}\n'
                       "    if r[0] then print('ok', r[1]) else print(r[1]) end\n"
                       'end\n'
                       "show('1e+')\n"
                       "show('0x10')\n"
                       "show('\\'a\\'')\n"
                       "show('[1 2]')\n"
                       "show('[1,]')\n"
                       "show('[,1]')\n"
                       "show('[1,,2]')\n"
                       "show('[')\n"
                       "show('[1')\n"
                       "show('[1,')\n"
                       "show('\\{')\n"
                       'show(\'\\{"a"\')'},
  'out': 'main.sf:3: invalid JSON at line 1, column 2: extra text after the value\n'
         'main.sf:3: invalid JSON at line 1, column 2: extra text after the value\n'
         'main.sf:3: invalid JSON at line 1, column 1: expected a value\n'
         "main.sf:3: invalid JSON at line 1, column 4: expected ','\n"
         'main.sf:3: invalid JSON at line 1, column 4: expected a value\n'
         'main.sf:3: invalid JSON at line 1, column 2: expected a value\n'
         'main.sf:3: invalid JSON at line 1, column 4: expected a value\n'
         'main.sf:3: invalid JSON at line 1, column 2: expected a value\n'
         "main.sf:3: invalid JSON at line 1, column 3: expected ','\n"
         'main.sf:3: invalid JSON at line 1, column 4: expected a value\n'
         'main.sf:3: invalid JSON at line 1, column 2: expected a key in double quotes\n'
         "main.sf:3: invalid JSON at line 1, column 5: expected ':'"},
 {'name': 'neon json.decode texts 6',
  'files': {'main.sf': 'import json\n'
                       'func show(t)\n'
                       '    let r = {pcall(json.decode, t)}\n'
                       "    if r[0] then print('ok', r[1]) else print(r[1]) end\n"
                       'end\n'
                       'show(\'\\{"a":\')\n'
                       'show(\'\\{"a":1\')\n'
                       'show(\'\\{"a":1,\')\n'
                       'show(\'\\{"a":1,\\}\')\n'
                       "show('\\{a: 1\\}')\n"
                       'show(\'\\{"a" 1\\}\')\n'
                       'show(\'\\{"a": 1 "b": 2\\}\')\n'
                       "show('\\{1: 2\\}')\n"
                       "show('1 2')\n"
                       "show('[] []')\n"
                       "show('\\{\\} x')\n"
                       'show(\'"a" "b"\')'},
  'out': 'main.sf:3: invalid JSON at line 1, column 6: expected a value\n'
         "main.sf:3: invalid JSON at line 1, column 7: expected ','\n"
         'main.sf:3: invalid JSON at line 1, column 8: expected a key in double quotes\n'
         'main.sf:3: invalid JSON at line 1, column 8: expected a key in double quotes\n'
         'main.sf:3: invalid JSON at line 1, column 2: expected a key in double quotes\n'
         "main.sf:3: invalid JSON at line 1, column 6: expected ':'\n"
         "main.sf:3: invalid JSON at line 1, column 9: expected ','\n"
         'main.sf:3: invalid JSON at line 1, column 2: expected a key in double quotes\n'
         'main.sf:3: invalid JSON at line 1, column 3: extra text after the value\n'
         'main.sf:3: invalid JSON at line 1, column 4: extra text after the value\n'
         'main.sf:3: invalid JSON at line 1, column 4: extra text after the value\n'
         'main.sf:3: invalid JSON at line 1, column 5: extra text after the value'},
 {'name': 'neon json.decode texts 7',
  'files': {'main.sf': 'import json\n'
                       'func show(t)\n'
                       '    let r = {pcall(json.decode, t)}\n'
                       "    if r[0] then print('ok', r[1]) else print(r[1]) end\n"
                       'end\n'
                       "show('// c\\n1')\n"
                       "show('[1] // c')\n"
                       "show('\ufeff1')\n"
                       'show(\'"abc\')\n'
                       'show(\'"abc\\\\\')\n'
                       'show(\'"a\\tb"\')\n'
                       'show(\'"a\\nb"\')\n'
                       'show(\'"\\\\x41"\')\n'
                       'show(\'"\\\\u12"\')\n'
                       'show(\'"\\\\u12G4"\')\n'
                       'show(\'"\\\\u1234\')\n'
                       'show(\'"\\\\uD800\\\\uDC00\')'},
  'out': 'main.sf:3: invalid JSON at line 1, column 1: expected a value\n'
         'main.sf:3: invalid JSON at line 1, column 5: extra text after the value\n'
         'main.sf:3: invalid JSON at line 1, column 1: expected a value\n'
         'main.sf:3: invalid JSON at line 1, column 1: unfinished string\n'
         'main.sf:3: invalid JSON at line 1, column 1: unfinished string\n'
         'main.sf:3: invalid JSON at line 1, column 3: invalid control character in a string\n'
         'main.sf:3: invalid JSON at line 1, column 3: invalid control character in a string\n'
         'main.sf:3: invalid JSON at line 1, column 2: invalid escape\n'
         'main.sf:3: invalid JSON at line 1, column 2: invalid escape\n'
         'main.sf:3: invalid JSON at line 1, column 2: invalid escape\n'
         'main.sf:3: invalid JSON at line 1, column 1: unfinished string\n'
         'main.sf:3: invalid JSON at line 1, column 1: unfinished string'},
 {'name': 'neon json.decode texts 8',
  'files': {'main.sf': 'import json\n'
                       'func show(t)\n'
                       '    let r = {pcall(json.decode, t)}\n'
                       "    if r[0] then print('ok', r[1]) else print(r[1]) end\n"
                       'end\n'
                       'show(\'"\\\\ud800"\')\n'
                       'show(\'"\\\\udc00"\')\n'
                       'show(\'"\\\\ud800\\\\u0041"\')\n'
                       'show(\'"\\\\ud800\\\\ud800"\')\n'
                       'show(\'"\\\\ud800x"\')\n'
                       'show(\'"\\\\ud800\\\\uZZZZ"\')\n'
                       'show(\'"a\\\\ud800\')\n'
                       'show(\'["\\\\ud800", \\}\')\n'
                       'show(\'\\{"\\\\ud800": null\\}\')\n'
                       'show(\'\\{"\\\\ud800": 1, "\\\\ud800": 2\\}\')\n'
                       'show(\'["ok", "\\\\udfff"]\')\n'
                       'show(\'"\\\\u+123"\')'},
  'out': 'main.sf:3: invalid JSON at line 1, column 2: invalid escape\n'
         'main.sf:3: invalid JSON at line 1, column 2: invalid escape\n'
         'main.sf:3: invalid JSON at line 1, column 2: invalid escape\n'
         'main.sf:3: invalid JSON at line 1, column 2: invalid escape\n'
         'main.sf:3: invalid JSON at line 1, column 2: invalid escape\n'
         'main.sf:3: invalid JSON at line 1, column 2: invalid escape\n'
         'main.sf:3: invalid JSON at line 1, column 3: invalid escape\n'
         'main.sf:3: invalid JSON at line 1, column 3: invalid escape\n'
         'main.sf:3: invalid JSON at line 1, column 3: invalid escape\n'
         'main.sf:3: invalid JSON at line 1, column 3: invalid escape\n'
         'main.sf:3: invalid JSON at line 1, column 9: invalid escape\n'
         'main.sf:3: invalid JSON at line 1, column 2: invalid escape'},
 {'name': 'neon json.decode texts 9',
  'files': {'main.sf': 'import json\n'
                       'func show(t)\n'
                       '    let r = {pcall(json.decode, t)}\n'
                       "    if r[0] then print('ok', r[1]) else print(r[1]) end\n"
                       'end\n'
                       'show(\'"\\\\u 123"\')\n'
                       'show(\'"\\\\u1_23"\')\n'
                       'show(\'\\{"a": 1, "a": 2\\}\')\n'
                       'show(\'\\{"a": null, "a": 1, "b": 2, "b": 3\\}\')\n'
                       'show(\'\\{"a":1,"b":2,"b":3,"a":4\\}\')\n'
                       'show(\'\\{"a": null, "a": null\\}\')\n'
                       'show(\'\\{"a": 1, "a": \\}\')\n'
                       'show(\'\\{"x": \\{"k": 1, "k": 2\\}, "x": 3\\}\')\n'
                       'show(\'[\\{"a": 1, "a": 2\\}, \\}\')\n'
                       "show('[1,\\n 2,\\n x]')\n"
                       'show(\'\\{\\n  "a": 1,\\n  "b" 2\\n\\}\')\n'
                       'show(\'["가나", x]\')'},
  'out': 'main.sf:3: invalid JSON at line 1, column 2: invalid escape\n'
         'main.sf:3: invalid JSON at line 1, column 2: invalid escape\n'
         "main.sf:3: duplicate key 'a' in JSON\n"
         "main.sf:3: duplicate key 'a' in JSON\n"
         "main.sf:3: duplicate key 'b' in JSON\n"
         "main.sf:3: duplicate key 'a' in JSON\n"
         "main.sf:3: duplicate key 'a' in JSON\n"
         "main.sf:3: duplicate key 'k' in JSON\n"
         "main.sf:3: duplicate key 'a' in JSON\n"
         'main.sf:3: invalid JSON at line 3, column 2: expected a value\n'
         "main.sf:3: invalid JSON at line 3, column 7: expected ':'\n"
         'main.sf:3: invalid JSON at line 1, column 8: expected a value'},
 {'name': 'neon json.decode texts 10',
  'files': {'main.sf': 'import json\n'
                       'func show(t)\n'
                       '    let r = {pcall(json.decode, t)}\n'
                       "    if r[0] then print('ok', r[1]) else print(r[1]) end\n"
                       'end\n'
                       "show('[1,\\r\\n2,\\r\\nx]')\n"
                       "show('[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]')\n"
                       "show('[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]')\n"
                       'show(\'["\\\\ud800",[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]\')\n'
                       "show('[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[x')\n"
                       'show(\'\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":1\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\')\n'
                       'show(\'\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":\\{"a":1\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\\}\')\n'
                       "show('[x,[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[')"},
  'out': 'main.sf:3: invalid JSON at line 3, column 1: expected a value\n'
         'ok '
         '{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{{}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}\n'
         'main.sf:3: invalid JSON at line 1, column 201: nested deeper than 200 levels\n'
         'main.sf:3: invalid JSON at line 1, column 3: invalid escape\n'
         'main.sf:3: invalid JSON at line 1, column 201: nested deeper than 200 levels\n'
         'ok {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a '
         '= {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = '
         '{a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = '
         '{a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = '
         '{a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = '
         '{a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = '
         '{a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = '
         '{a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = '
         '{a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = '
         '{a = {a = {a = {a = {a = {a = {a = {a = {a = {a = {a = '
         '1}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}}\n'
         'main.sf:3: invalid JSON at line 1, column 1001: nested deeper than 200 levels\n'
         'main.sf:3: invalid JSON at line 1, column 2: expected a value'}]
