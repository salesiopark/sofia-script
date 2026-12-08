"""Regression cases of the standard modules bit and file (표준함수모듈 8.2, 8.3; 2026-12-01, the path
names and folders after the Codex and agy review). Written by a script from programs whose results were
checked equal on the three implementations."""

CASES = [{'name': 'module bit basics',
  'files': {'main.sf': 'import bit\n'
                       'print(bit.band(0xff00, 0x0ff0), bit.bor(1, 2, 4, 8), bit.bxor(0xff, 0x0f), '
                       'bit.bnot(0), bit.bnot(0xffffffff))\n'
                       'print(bit.shl(1, 31), bit.shl(0xffffffff, 4), bit.shl(1, 32), bit.shl(5, 0), '
                       'bit.shr(0x80000000, 31), bit.shr(7, 40))\n'
                       'print(bit.test(5, 0), bit.test(5, 1), bit.test(0x80000000, 31), bit.band(0xffffffff, '
                       '0xffffffff))'},
  'out': '3840 15 240 4294967295 0\n2147483648 4294967280 0 5 1 0\ntrue false true 4294967295'},
 {'name': 'module bit errors',
  'files': {'main.sf': 'import bit\n'
                       'print(pcall(bit.band, -1, 1))\n'
                       'print(pcall(bit.band, 1.5, 1))\n'
                       'print(pcall(bit.bor, 4294967296, 0))\n'
                       'print(pcall(bit.band, 1))\n'
                       'print(pcall(bit.shl, 1, -1))\n'
                       'print(pcall(bit.test, 1, 32))\n'
                       "print(pcall(bit.bnot, 'a'))\n"
                       'print(pcall(bit.bxor, 0 / 0, 1))'},
  'out': 'false main.sf:2: argument 1 of bit.band must be an integer from 0 to 4294967295 (got -1)\n'
         'false main.sf:3: argument 1 of bit.band must be an integer from 0 to 4294967295 (got 1.5)\n'
         'false main.sf:4: argument 1 of bit.bor must be an integer from 0 to 4294967295 (got 4294967296)\n'
         'false main.sf:5: wrong number of arguments to bit.band (expected 2 or more, got 1)\n'
         'false main.sf:6: argument 2 of bit.shl must be 0 or more (got -1)\n'
         'false main.sf:7: argument 2 of bit.test must be from 0 to 31 (got 32)\n'
         'false main.sf:8: argument 1 of bit.bnot must be a num (got str)\n'
         'false main.sf:9: argument 1 of bit.bxor must be an integer from 0 to 4294967295 (got nan)'},
 {'name': 'module bit unknown member',
  'files': {'main.sf': 'import bit\nprint(bit.and(1, 2))'},
  'stage': 'compile',
  'errors': ["main.sf:2: 'and' is a reserved word; choose another name"]},
 {'name': 'module bit not imported',
  'files': {'main.sf': 'print(bit.band(1, 2))'},
  'stage': 'compile',
  'errors': ["main.sf:1: 'bit' is a standard module; add import bit at the top of the file"]},
 {'name': 'module file text',
  'files': {'main.sf': 'import file\n'
                       "file.write('a.txt', '가나 abc\\n둘째 줄')\n"
                       "print(file.read('a.txt'))\n"
                       "file.append('a.txt', '!')\n"
                       "print(len(file.read('a.txt')), file.exists('a.txt'), file.exists('b.txt'), "
                       "file.isDir('a.txt'))\n"
                       "file.makeDir('save/slot')\n"
                       "file.write('save/slot/1.txt', 'x')\n"
                       "print(file.list('save'), file.list('save/slot'), file.isDir('save'))\n"
                       "print(file.list():contains('a.txt'), file.list():contains('save'))\n"
                       "file.remove('save/slot/1.txt')\n"
                       "file.remove('save/slot')\n"
                       "print(file.list('save'))"},
  'out': "가나 abc\n둘째 줄\n12 true false false\n{'slot'} {'1.txt'} true\ntrue true\n{}"},
 {'name': 'module file bytes',
  'files': {'main.sf': 'import file\n'
                       "file.writeBytes('b.bin', {0, 1, 255, 128, 10, 13})\n"
                       "let b = file.readBytes('b.bin')\n"
                       'print(b, len(b))\n'
                       "print(pcall(file.read, 'b.bin'))\n"
                       "print(pcall(file.writeBytes, 'c.bin', {1, 256}))\n"
                       "print(pcall(file.writeBytes, 'c.bin', {1, 'a'}))\n"
                       "print(file.exists('c.bin'))\n"
                       "file.writeBytes('e.bin', {})\n"
                       "print(file.readBytes('e.bin'), file.read('e.bin') == '')"},
  'out': '{0, 1, 255, 128, 10, 13} 6\n'
         "false main.sf:5: cannot read 'b.bin' as text: it is not UTF-8; use file.readBytes\n"
         'false main.sf:6: item 1 of argument 2 of file.writeBytes must be an integer from 0 to 255 (got '
         '256)\n'
         'false main.sf:7: item 1 of argument 2 of file.writeBytes must be an integer from 0 to 255 (got '
         'str)\n'
         'false\n'
         '{} true'},
 {'name': 'module file errors',
  'files': {'main.sf': 'import file\n'
                       "print(pcall(file.read, 'none.txt'))\n"
                       "print(pcall(file.read, '../x.txt'))\n"
                       "print(pcall(file.write, 'C:/x.txt', 'a'))\n"
                       "print(pcall(file.read, ''))\n"
                       "print(pcall(file.write, 'no/x.txt', 'a'))\n"
                       "file.makeDir('d')\n"
                       "print(pcall(file.read, 'd'))\n"
                       "print(pcall(file.write, 'd', 'a'))\n"
                       "file.write('d/x', '1')\n"
                       "print(pcall(file.remove, 'd'))\n"
                       "print(pcall(file.remove, 'nothing'))\n"
                       "print(pcall(file.list, 'nothing'))\n"
                       "print(pcall(file.list, 'd/x'))\n"
                       "print(pcall(file.makeDir, 'd/x/y'))\n"
                       "print(pcall(file.write, 'a.txt', 3))"},
  'out': "false main.sf:2: cannot read 'none.txt': no such file\n"
         "false main.sf:3: invalid path '../x.txt' in file.read; '.' and '..' cannot be used\n"
         "false main.sf:4: invalid path 'C:/x.txt' in file.write; the path must be relative\n"
         "false main.sf:5: invalid path '' in file.read; pass a relative path, e.g. 'light.png'\n"
         "false main.sf:6: cannot write 'no/x.txt': no folder 'no'; make it with file.makeDir('no')\n"
         "false main.sf:8: cannot read 'd': it is a folder\n"
         "false main.sf:9: cannot write 'd': it is a folder\n"
         "false main.sf:11: cannot remove 'd': the folder is not empty\n"
         "false main.sf:12: cannot remove 'nothing': no such file\n"
         "false main.sf:13: cannot list 'nothing': no such folder\n"
         "false main.sf:14: cannot list 'd/x': it is not a folder\n"
         "false main.sf:15: cannot make folder 'd/x/y': 'd/x' is a file\n"
         'false main.sf:16: argument 2 of file.write must be a str (got num)'},
 {'name': 'module file and here in a library',
  'files': {'main.sf': 'import lib.fx\nprint(fx.load():trim())',
            'lib/fx/main.sf': "import file\nfunc load() return file.read(here('data.txt')) end",
            'lib/fx/data.txt': 'library data'},
  'out': 'library data'},
 {'name': 'module file path names',
  'files': {'main.sf': 'import file\n'
                       'let bad = {\'a:b.txt\', \'a.txt:x\', \'sub/C:x\', \'a*.txt\', \'q?\', \'x"y\', '
                       "'<a>', 'a|b', 'tab\\there', 'a.', 'a ',\n"
                       "           'sub./x', 'sub /x', 'con', 'NUL.txt', 'sub/aux', 'Com1.log', 'lpt9', "
                       "'conin$', 'com¹', 'con .txt',\n"
                       "           'a/../b:c'}\n"
                       'for p in bad do\n'
                       '    print(pcall(file.exists, p))\n'
                       'end\n'
                       "print(file.exists('cons'), file.exists('com10'), file.exists('a.b.c'), "
                       "file.exists('.hidden'), file.exists('com'))\n"
                       "print(pcall(here, 'sub/nul'))\n"
                       "let name = 'x:y'\n"
                       'print(pcall(here, name))'},
  'out': "false main.sf:6: invalid path 'a:b.txt' in file.exists; the path must be relative\n"
         "false main.sf:6: invalid path 'a.txt:x' in file.exists; ':' cannot be used in a name\n"
         "false main.sf:6: invalid path 'sub/C:x' in file.exists; ':' cannot be used in a name\n"
         "false main.sf:6: invalid path 'a*.txt' in file.exists; '*' cannot be used in a name\n"
         "false main.sf:6: invalid path 'q?' in file.exists; '?' cannot be used in a name\n"
         'false main.sf:6: invalid path \'x"y\' in file.exists; \'"\' cannot be used in a name\n'
         "false main.sf:6: invalid path '<a>' in file.exists; '<' cannot be used in a name\n"
         "false main.sf:6: invalid path 'a|b' in file.exists; '|' cannot be used in a name\n"
         "false main.sf:6: invalid path 'tab\there' in file.exists; a control character cannot be used in a "
         'name\n'
         "false main.sf:6: invalid path 'a.' in file.exists; a name cannot end with '.' or a space\n"
         "false main.sf:6: invalid path 'a ' in file.exists; a name cannot end with '.' or a space\n"
         "false main.sf:6: invalid path 'sub./x' in file.exists; a name cannot end with '.' or a space\n"
         "false main.sf:6: invalid path 'sub /x' in file.exists; a name cannot end with '.' or a space\n"
         "false main.sf:6: invalid path 'con' in file.exists; 'con' is a device name on Windows\n"
         "false main.sf:6: invalid path 'NUL.txt' in file.exists; 'NUL.txt' is a device name on Windows\n"
         "false main.sf:6: invalid path 'sub/aux' in file.exists; 'aux' is a device name on Windows\n"
         "false main.sf:6: invalid path 'Com1.log' in file.exists; 'Com1.log' is a device name on Windows\n"
         "false main.sf:6: invalid path 'lpt9' in file.exists; 'lpt9' is a device name on Windows\n"
         "false main.sf:6: invalid path 'conin$' in file.exists; 'conin$' is a device name on Windows\n"
         "false main.sf:6: invalid path 'com¹' in file.exists; 'com¹' is a device name on Windows\n"
         "false main.sf:6: invalid path 'con .txt' in file.exists; 'con .txt' is a device name on Windows\n"
         "false main.sf:6: invalid path 'a/../b:c' in file.exists; '.' and '..' cannot be used\n"
         'false false false false false\n'
         "false main.sf:9: invalid path 'sub/nul' in here; 'nul' is a device name on Windows\n"
         "false main.sf:11: invalid path 'x:y' in here; the path must be relative"},
 {'name': 'module here path names at compile time',
  'files': {'main.sf': "print(here('save:x'))"},
  'stage': 'compile',
  'errors': ["main.sf:1: invalid path 'save:x' in here; ':' cannot be used in a name"]},
 {'name': 'module file folders',
  'files': {'main.sf': 'import file\n'
                       "file.write('a', 'x')\n"
                       "print(pcall(file.write, 'a/b', 'y'))\n"
                       "print(pcall(file.write, 'a/b/c', 'y'))\n"
                       "print(pcall(file.append, 'm/n/o', 'y'))\n"
                       "file.makeDir('save/slot')\n"
                       "file.makeDir('save/slot')\n"
                       "file.makeDir('save')\n"
                       "file.write('save/1.txt', '1')\n"
                       "for n in file.list('save') do\n"
                       "    print(n, file.isDir('save/{n}'))\n"
                       'end\n'
                       "print(pcall(file.remove, 'save'))\n"
                       "file.remove('save/slot')\n"
                       "file.remove('save/1.txt')\n"
                       "file.remove('save')\n"
                       "print(file.exists('save'), file.list():contains('a'))"},
  'out': "false main.sf:3: cannot write 'a/b': 'a' is a file\n"
         "false main.sf:4: cannot write 'a/b/c': 'a' is a file\n"
         "false main.sf:5: cannot append to 'm/n/o': no folder 'm/n'; make it with file.makeDir('m/n')\n"
         '1.txt false\n'
         'slot true\n'
         "false main.sf:13: cannot remove 'save': the folder is not empty\n"
         'false true'},
 {'name': 'module file Korean names',
  'files': {'main.sf': 'import file\n'
                       "file.makeDir('한글/폴더')\n"
                       "file.write('한글/가.txt', '나')\n"
                       "file.writeBytes('한글/폴더/😀.bin', {1, 2})\n"
                       "print(file.list('한글'), file.list('한글/폴더'))\n"
                       "print(file.read('한글/가.txt'), file.readBytes('한글/폴더/😀.bin'))\n"
                       "file.remove('한글/폴더/😀.bin')\n"
                       "file.remove('한글/폴더')\n"
                       "print(file.list('한글'))"},
  'out': "{'가.txt', '폴더'} {'😀.bin'}\n나 {1, 2}\n{'가.txt'}"},
 {'name': 'module file read a bigger file',
  'files': {'main.sf': 'import file\n'
                       'let parts = {}\n'
                       'for i = 1, 3000 do\n'
                       "    parts:push('줄 {i}')\n"
                       'end\n'
                       "file.write('big.txt', parts:join('\\n'))\n"
                       "let s = file.read('big.txt')\n"
                       "print(len(s), s:endsWith('줄 3000'))\n"
                       "let b = file.readBytes('big.txt')\n"
                       'print(len(b), b[0], b[len(b) - 1])'},
  'out': '19892 true\n25892 236 48'},
 {'name': 'module bit test range',
  'files': {'main.sf': 'import bit\n'
                       'print(pcall(bit.test, 1, -1))\n'
                       'print(pcall(bit.test, 1, 32))\n'
                       'print(pcall(bit.test, 1, -0.5))\n'
                       'print(bit.shl(1, math.pow(2, 53)), bit.band(-0, 1), bit.test(1, -0))'},
  'out': 'false main.sf:2: argument 2 of bit.test must be from 0 to 31 (got -1)\n'
         'false main.sf:3: argument 2 of bit.test must be from 0 to 31 (got 32)\n'
         'false main.sf:4: argument 2 of bit.test must be an integer (got -0.5)\n'
         '0 0 true'}]
