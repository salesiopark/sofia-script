"""SofiaScript lexer (언어명세 1장)."""

import re

from .errors import CompileError

KEYWORDS = {
    'and', 'break', 'class', 'const', 'continue', 'do', 'else', 'elseif', 'end',
    'false', 'for', 'func', 'if', 'import', 'in', 'let', 'nil', 'not', 'or',
    'return', 'self', 'super', 'then', 'true', 'while',
}

# longest first
SYMBOLS = [
    '...', '//=', '..=',
    '//', '==', '~=', '<=', '>=', '+=', '-=', '*=', '/=', '%=', '..', '^=', '++',
    '+', '-', '*', '/', '%', '<', '>', '=', '(', ')', '{', '}', '[', ']',
    '.', ',', ':', ';', '^', '#',
]

ESCAPES = {'n': '\n', 't': '\t', 'r': '\r', 'a': '\a', 'b': '\b', 'f': '\f',
           'v': '\v', '\\': '\\', '"': '"', "'": "'"}


LONG_HINT = "the long string ended at the first ']]'; write '] ]' inside it, or use a quoted string"
OTHER_LONG = re.compile(r'\[\[.*?\]\]')
UNFINISHED = 'unfinished string; close it on the same line, or use [[ ]] for multiple lines'


def isdig(c):
    """An ASCII digit: str.isdigit() also takes '²' and the digits of other scripts (명세 1.7)."""
    return '0' <= c <= '9'


def end_line(src, tok):
    """Line of the last character of tok (a long string can span lines)."""
    # The lexer already counted the prefix. Only strings can span lines.
    if tok.kind not in ('str', 'interp'):
        return tok.line
    return tok.line + src.count('\n', tok.pos, tok.end - 1)


class Token:
    __slots__ = ('kind', 'value', 'line', 'col', 'pos', 'end', 'long')

    def __init__(self, kind, value, line, col, pos, end):
        self.kind = kind      # 'name', 'kw', 'num', 'str', 'interp', 'sym', 'eof'
        self.value = value
        self.line = line
        self.col = col
        self.pos = pos
        self.end = end
        self.long = False     # a [[...]] string (명세 1.8)

    def is_(self, kind, value=None):
        return self.kind == kind and (value is None or self.value == value)

    def __repr__(self):
        return f'Token({self.kind}, {self.value!r}, {self.line})'


class Lexer:
    def __init__(self, src, file, start=0, stop=None, line=1, col=1):
        self.src = src
        self.file = file
        self.i = start
        self.stop = len(src) if stop is None else stop
        self.line = line
        self.col = col
        self.last_long = None     # the last [[...]] token, for LONG_HINT

    def err(self, msg, line=None):
        line = line or self.line
        ll = self.last_long
        if ll is not None and line == end_line(self.src, ll):
            nl = self.src.find('\n', ll.end)
            rest = self.src[ll.end:nl if nl >= 0 else len(self.src)]
            # a ']]' that closes another long string of the line is not a stray one (명세 1.8)
            if ']]' in OTHER_LONG.sub('', rest):
                msg = LONG_HINT
        raise CompileError(self.file, line, msg)

    def peek(self, k=0):
        j = self.i + k
        return self.src[j] if j < self.stop else ''

    def adv(self, n=1):
        for _ in range(n):
            ch = self.src[self.i]
            self.i += 1
            if ch == '\n':
                self.line += 1
                self.col = 1
            else:
                self.col += 1

    def tokens(self):
        out = []
        while True:
            t = self.next()
            out.append(t)
            if t.kind == 'eof':
                return out

    def skip_space(self):
        while self.i < self.stop:
            ch = self.peek()
            if ch in ' \t\r\n\f\v':
                self.adv()
            elif ch == '-' and self.peek(1) == '-':
                self.adv(2)
                if self.peek() == '[' and self.peek(1) == '[':
                    j = self.src.find(']]', self.i + 2, self.stop)
                    if j < 0:
                        self.err('unfinished long comment')
                    self.adv(j + 2 - self.i)
                else:
                    while self.i < self.stop and self.peek() != '\n':
                        self.adv()
            else:
                break

    def next(self):
        self.skip_space()
        line, col, pos = self.line, self.col, self.i
        if self.i >= self.stop:
            return Token('eof', None, line, col, pos, pos)
        ch = self.peek()
        if ch.isalpha() and ch.isascii() or ch == '_':
            j = self.i
            while j < self.stop and (self.src[j].isascii() and (self.src[j].isalnum()) or self.src[j] == '_'):
                j += 1
            word = self.src[self.i:j]
            self.adv(j - self.i)
            kind = 'kw' if word in KEYWORDS else 'name'
            return Token(kind, word, line, col, pos, self.i)
        if isdig(ch) or (ch == '.' and isdig(self.peek(1))):
            return self.number(line, col, pos)
        if ch in '\'"':
            return self.short_string(line, col, pos)
        if ch == '[' and self.peek(1) in '[=':
            if self.peek(1) == '=':
                self.err("long brackets with '=' are not in SofiaScript; use [[ ]]")
            return self.long_string(line, col, pos)
        if ch == '`':
            self.err("'`' is not used in SofiaScript; write strings with quotes: 'hi {name}'")
        for s in SYMBOLS:
            if self.src.startswith(s, self.i) and self.i + len(s) <= self.stop:
                self.adv(len(s))
                return Token('sym', s, line, col, pos, self.i)
        self.adv()
        return Token('bad', ch, line, col, pos, self.i)   # reported by the parser

    def number(self, line, col, pos):
        s = self.src
        j = self.i
        if s.startswith(('0x', '0X'), j):
            j += 2
            k = j
            while k < self.stop and s[k] in '0123456789abcdefABCDEF':
                k += 1
            if k == j:
                self.err(f"malformed number '{s[self.i:k + 1]}'")
            try:
                val = float(int(s[j:k], 16))
            except OverflowError:                   # past the largest double, like 1e999
                val = float('inf')
            j = k
        else:
            while j < self.stop and isdig(s[j]):
                j += 1
            if j < self.stop and s[j] == '.' and not s.startswith('..', j):
                j += 1
                while j < self.stop and isdig(s[j]):
                    j += 1
            if j < self.stop and s[j] in 'eE':
                k = j + 1
                if k < self.stop and s[k] in '+-':
                    k += 1
                if k < self.stop and isdig(s[k]):
                    while k < self.stop and isdig(s[k]):
                        k += 1
                    j = k
            val = float(s[self.i:j])
        if j < self.stop and (s[j].isalnum() or s[j] == '_'):
            k = j
            while k < self.stop and (s[k].isalnum() or s[k] == '_'):
                k += 1
            self.err(f"malformed number '{s[self.i:k]}'")
        self.adv(j - self.i)
        return Token('num', val, line, col, pos, self.i)

    def escape(self, extra=''):
        # at backslash
        self.adv()
        c = self.peek()
        if c == '':                                 # the text ends after the backslash
            self.err(UNFINISHED)
        if c == '\n':
            self.adv()
            return '\n'
        if c in ESCAPES:
            self.adv()
            return ESCAPES[c]
        if c in extra:
            self.adv()
            return c
        if c == 'u' and self.peek(1) == '{':
            j = self.src.find('}', self.i, self.stop)
            hexs = self.src[self.i + 2:j] if j > 0 else ''
            if not all(h in '0123456789abcdefABCDEF' for h in hexs) or not hexs:
                self.err(f"unknown escape '\\u{{{hexs}}}'")
            cp = int(hexs, 16)
            if cp > 0x10FFFF or 0xD800 <= cp <= 0xDFFF:
                self.err(f"invalid code point in '\\u{{{hexs}}}'; use 0 to 10FFFF, except D800 to DFFF")
            ch = chr(cp)
            self.adv(j + 1 - self.i)
            return ch
        self.err(f"unknown escape '\\{c}'; write \\\\ for a backslash")

    def short_string(self, line, col, pos):
        """'...' or "...": both interpolate {expr} (1.9); \\{ \\} are literal braces."""
        q = self.peek()
        self.adv()
        parts = []
        buf = []
        unfinished = 'unfinished string; close it on the same line, or use [[ ]] for multiple lines'
        while True:
            if self.i >= self.stop:
                self.err(unfinished, line)
            c = self.peek()
            if c == q:
                self.adv()
                break
            if c == '\n':
                self.err(unfinished, line)
            if c == '\\':
                buf.append(self.escape('{}'))
                continue
            if c == '}':
                self.err("unescaped '}' in a string; write \\} for a literal brace")
            if c == '{':
                start_line = self.line
                self.adv()
                inner_start = self.i
                j = self.matching_brace(start_line)
                if not self.src[inner_start:j].strip():
                    self.err('empty interpolation; write \\{\\} for literal braces')
                sub = Lexer(self.src, self.file, inner_start, j, self.line, self.col)
                toks = sub.tokens()
                if buf:
                    parts.append(''.join(buf))
                    buf = []
                parts.append(toks)
                self.adv(j + 1 - self.i)
                continue
            buf.append(c)
            self.adv()
        if not parts:
            return Token('str', ''.join(buf), line, col, pos, self.i)
        if buf:
            parts.append(''.join(buf))
        return Token('interp', parts, line, col, pos, self.i)

    def matching_brace(self, start_line):
        """Index of the '}' closing the interpolation that starts at self.i. It closes on the string's
        own line: a short string holds no line break (명세 1.8), also not inside a [[ ]] in its {expr}."""
        j = self.skip_interp(self.i)
        if j == -2:
            self.err(UNFINISHED, start_line)
        if j == -3:
            self.err('comments are not allowed inside string interpolation', start_line)
        if j < 0:
            self.err("unescaped '{' in a string; write \\{ for a literal brace", start_line)
        return j

    def skip_interp(self, j):
        """From j, inside an interpolation: the index of its closing '}'. -1: the line or the text ends
        first; -2: a long string in it runs over the line; -3: a comment (-- or --[[ ]]) inside {expr}."""
        s = self.src
        depth = 0
        while j < self.stop and s[j] != '\n':
            cj = s[j]
            if cj in '\'"':
                j = self.skip_quoted(j)
                if j < 0:
                    return j
                continue
            if s.startswith('--', j):
                return -3
            if s.startswith('[[', j):
                k = s.find(']]', j + 2, self.stop)
                if k < 0:
                    return -1
                if '\n' in s[j:k]:
                    return -2
                j = k + 2
                continue
            if cj == '{':
                depth += 1
            elif cj == '}':
                if depth == 0:
                    return j
                depth -= 1
            j += 1
        return -1

    def skip_quoted(self, j):
        """From the quote at j: the index after the string's closing quote. A string inside an
        interpolation interpolates too (1.9), so its own {expr} may hold quotes. Negative as skip_interp."""
        s = self.src
        q = s[j]
        k = j + 1
        while k < self.stop and s[k] != '\n':
            if s[k] == '\\':
                k += 2                              # an escape (also an escaped line break)
            elif s[k] == q:
                return k + 1
            elif s[k] == '{':
                k = self.skip_interp(k + 1)
                if k < 0:
                    return k
                k += 1
            else:
                k += 1
        return -1

    def long_string(self, line, col, pos):
        self.adv(2)
        if self.peek() == '\r' and self.peek(1) == '\n':
            self.adv(2)
        elif self.peek() == '\n':
            self.adv()
        j = self.src.find(']]', self.i, self.stop)
        if j < 0:
            self.err('unfinished long string', line)
        text = self.src[self.i:j].replace('\r\n', '\n')
        self.adv(j + 2 - self.i)
        tok = Token('str', text, line, col, pos, self.i)
        tok.long = True
        self.last_long = tok
        return tok
