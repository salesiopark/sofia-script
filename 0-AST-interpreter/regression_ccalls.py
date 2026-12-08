"""Regression cases of the limit on calls made from inside a standard or host function (명세 5.5: pcall,
map, sort, gsub, toStr, field defaults, init of a class called from one; 200, the C VM's SF_MAX_CCALLS;
2026-12-01). Written by a script from programs whose results were checked equal on the three
implementations."""

CASES = [{'name': 'calls through C: field default',
  'files': {'main.sf': 'let n = 0\n'
                       'func make()\n'
                       '    n += 1\n'
                       '    return A()\n'
                       'end\n'
                       'class A\n'
                       '    let c = make()\n'
                       'end\n'
                       'print(pcall(A))\n'
                       'print(n)'},
  'out': 'false main.sf:4: stack overflow; check for recursion that never stops\n199'},
 {'name': 'calls through C: pcall',
  'files': {'main.sf': 'let n = 0\n'
                       'func f()\n'
                       '    n += 1\n'
                       '    let ok, e = pcall(f)\n'
                       '    if not ok then error(e, 0) end\n'
                       'end\n'
                       'print(pcall(f))\n'
                       'print(n)'},
  'out': 'false main.sf:4: stack overflow; check for recursion that never stops\n199'},
 {'name': 'calls through C: map callback',
  'files': {'main.sf': 'let n = 0\n'
                       'func f(x)\n'
                       '    n += 1\n'
                       '    return {1}:map(f)\n'
                       'end\n'
                       'print(pcall(f, 1))\n'
                       'print(n)'},
  'out': 'false main.sf:4: stack overflow; check for recursion that never stops\n199'},
 {'name': 'calls through C: toStr method',
  'files': {'main.sf': 'let n = 0\n'
                       'class B\n'
                       '    func toStr()\n'
                       '        n += 1\n'
                       '        return toStr(B())\n'
                       '    end\n'
                       'end\n'
                       'print(pcall(toStr, B()))\n'
                       'print(n)'},
  'out': 'false main.sf:5: stack overflow; check for recursion that never stops\n198'},
 {'name': 'calls through C: init',
  'files': {'main.sf': 'let n = 0\n'
                       'class C\n'
                       '    func init()\n'
                       '        n += 1\n'
                       '        C()\n'
                       '    end\n'
                       'end\n'
                       'print(pcall(C))\n'
                       'print(n)'},
  'out': 'false main.sf:5: stack overflow; check for recursion that never stops\n1000'},
 {'name': 'calls through C: sort comparator',
  'files': {'main.sf': 'let n = 0\n'
                       'func less(a, b)\n'
                       '    n += 1\n'
                       '    {2, 1}:sort(less)\n'
                       '    return a < b\n'
                       'end\n'
                       'print(pcall(less, 1, 2))\n'
                       'print(n)'},
  'out': 'false main.sf:4: stack overflow; check for recursion that never stops\n199'},
 {'name': 'calls through C: class called from pcall, init recursion',
  'files': {'main.sf': 'let n = 0\n'
                       'class C\n'
                       '    func init()\n'
                       '        n += 1\n'
                       '        pcall(C)\n'
                       '    end\n'
                       'end\n'
                       'print(pcall(C), n)'},
  'out': 'true 199'},
 {'name': 'calls through C: pcall(pcall, ...) chain',
  'files': {'main.sf': 'let n = 0\n'
                       'func f()\n'
                       '    n += 1\n'
                       '    return pcall(pcall, f)\n'
                       'end\n'
                       'print(pcall(f))\n'
                       'print(n)'},
  'out': 'true true true true true true true true true true true true true true true true true true true '
         'true true true true true true true true true true true true true true true true true true true '
         'true true true true true true true true true true true true true true true true true true true '
         'true true true true true true true true true true true true true true true true true true true '
         'true true true true true true true true true true true true true true true true true true true '
         'true true true true true true true true true true true true true true true true true true true '
         'true true true true true true true true true true true true true true true true true true true '
         'true true true true true true true true true true true true true true true true true true true '
         'true true true true true true true true true true true true true true true true true true true '
         'true true true true true true true true true true true true true true true true true true true '
         'true true true true true true true true true false main.sf:4: stack overflow; check for recursion '
         'that never stops\n'
         '100'},
 {'name': 'calls through C: gsub with a function',
  'files': {'main.sf': 'let n = 0\n'
                       'func g(s)\n'
                       '    n += 1\n'
                       "    return ('a'):gsub('a', g)\n"
                       'end\n'
                       "print(pcall(g, 'a'))\n"
                       'print(n)'},
  'out': 'false main.sf:4: stack overflow; check for recursion that never stops\n199'},
 {'name': 'calls through C: toStr through interpolation',
  'files': {'main.sf': 'let n = 0\n'
                       'class B\n'
                       '    func toStr()\n'
                       '        n += 1\n'
                       "        return '{B()}'\n"
                       '    end\n'
                       'end\n'
                       "print(pcall(func() return '{B()}' end))\n"
                       'print(n)'},
  'out': 'false main.sf:5: stack overflow; check for recursion that never stops\n198'},
 {'name': 'calls through C: two field declarations and a parent',
  'files': {'main.sf': 'let n = 0\n'
                       'func make()\n'
                       '    n += 1\n'
                       '    return K()\n'
                       'end\n'
                       'class P\n'
                       '    let p = 1\n'
                       'end\n'
                       'class K(P)\n'
                       '    let a = 1\n'
                       '    let b = make()\n'
                       'end\n'
                       'print(pcall(K))\n'
                       'print(n)'},
  'out': 'false main.sf:4: stack overflow; check for recursion that never stops\n199'},
 {'name': 'calls through C: deep Sofia calls then one pcall',
  'files': {'main.sf': 'func deep(k)\n'
                       '    if k == 0 then return pcall(func() return 1 end) end\n'
                       '    return deep(k - 1)\n'
                       'end\n'
                       'print(deep(990))\n'
                       'print(pcall(deep, 1200))'},
  'out': 'true 1\nfalse main.sf:3: stack overflow; check for recursion that never stops'},
 {'name': 'calls through C: recursion in main()',
  'files': {'main.sf': 'let n = 0\n'
                       'func f()\n'
                       '    n += 1\n'
                       '    return {1}:map(f)\n'
                       'end\n'
                       'func main()\n'
                       '    print(pcall(f), n)\n'
                       'end'},
  'out': 'false 199'},
 {'name': 'calls through C: 199 levels are fine',
  'files': {'main.sf': 'let n = 0\n'
                       'func f(k)\n'
                       '    n += 1\n'
                       "    if k == 0 then return 'ok' end\n"
                       '    return pcall(f, k - 1)\n'
                       'end\n'
                       'print(f(197), n)'},
  'out': 'true 198'}]
