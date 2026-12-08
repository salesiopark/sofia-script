"""json module (표준함수모듈 8.1)."""

import math

from .values import SList, SDict, SObj, SClass, type_name, is_func

JSON_DEPTH = 200                # the deepest nesting of lists and dicts (표준함수모듈 8.1)


def fmt_json_num(x):
    if x == math.floor(x) and abs(x) <= 2 ** 53:
        return '%d' % x
    return repr(x)


def encode_str(s):
    out = ['"']
    for ch in s:
        o = ord(ch)
        if ch == '"':
            out.append('\\"')
        elif ch == '\\':
            out.append('\\\\')
        elif ch == '\n':
            out.append('\\n')
        elif ch == '\t':
            out.append('\\t')
        elif ch == '\r':
            out.append('\\r')
        elif o < 32 or o == 127:
            out.append('\\u%04x' % o)
        else:
            out.append(ch)
    out.append('"')
    return ''.join(out)


def j_encode(interp, args, info):
    from .stdlib import arity
    arity(interp, info, args, 1, 1)
    active = set()

    def enc(v):
        if v is None:
            return 'null'
        if v is True:
            return 'true'
        if v is False:
            return 'false'
        if isinstance(v, float):
            if v != v or v in (math.inf, -math.inf):
                interp.raise_here(f'cannot convert {"nan" if v != v else ("inf" if v > 0 else "-inf")} to JSON')
            return fmt_json_num(v)
        if isinstance(v, str):
            return encode_str(v)
        if isinstance(v, (SList, SDict)):
            if id(v) in active:
                interp.raise_here(f'cannot convert a {type_name(v)} that contains itself to JSON')
            if len(active) >= JSON_DEPTH:           # active: the lists and dicts open now, all different
                interp.raise_here(f'cannot convert a {type_name(v)} nested deeper than {JSON_DEPTH} levels to JSON')
            active.add(id(v))
            try:
                if isinstance(v, SList):
                    return '[' + ','.join(enc(x) for x in v.items) + ']'
                return '{' + ','.join(encode_str(k) + ':' + enc(x) for k, x in v.d.items()) + '}'
            finally:
                active.discard(id(v))
        if isinstance(v, SObj):
            interp.raise_here(f'cannot convert an {v.cls.name} obj to JSON; build a dict from its fields')
        if isinstance(v, SClass) or is_func(v):
            interp.raise_here(f'cannot convert a {type_name(v)} to JSON')
        interp.raise_here(f'cannot convert a {type_name(v)} to JSON')

    return [enc(args[0])]


class DupKey(Exception):
    pass


class JsonError(Exception):
    def __init__(self, pos, reason):
        super().__init__(reason)
        self.pos = pos
        self.reason = reason


def line_col(text, pos):
    line = text.count('\n', 0, pos) + 1
    return line, pos - text.rfind('\n', 0, pos)


WS = ' \t\n\r'
DIGITS = '0123456789'
HEX = '0123456789abcdefABCDEF'
ESCAPES = {'"': '"', '\\': '\\', '/': '/', 'b': '\b', 'f': '\f', 'n': '\n', 'r': '\r', 't': '\t'}


class Decoder:
    """Standard JSON in one pass, left to right: the first thing wrong in the text is the error, with one of
    the fixed reasons of 표준함수모듈 8.1. 2-c/src/sf_json.c is the same walk.

    (Until the Neon review of 2026-12-01 this was Python's json.loads with fixes after the parse. Its
    messages and its order of errors are CPython's and differ between versions: a comma before ']' became
    'illegal trailing comma …' in 3.13, a lone surrogate was found only after everything else.)"""

    def __init__(self, text):
        self.s = text
        self.n = len(text)

    def fail(self, pos, reason):
        raise JsonError(pos, reason)

    def ws(self, i):
        s, n = self.s, self.n
        while i < n and s[i] in WS:
            i += 1
        return i

    def hex4(self, i):
        """The four hex digits at i as a number, or -1."""
        h = self.s[i:i + 4]
        if len(h) != 4 or any(c not in HEX for c in h):
            return -1
        return int(h, 16)

    def string(self, i):
        """From just after the opening quote: (the text, the index after the closing quote)."""
        s, n = self.s, self.n
        begin = i - 1
        out = []
        while True:
            j = i
            while j < n and s[j] != '"' and s[j] != '\\':
                if s[j] <= '\x1f':
                    self.fail(j, 'invalid control character in a string')
                j += 1
            if j >= n:
                self.fail(begin, 'unfinished string')
            out.append(s[i:j])
            if s[j] == '"':
                return ''.join(out), j + 1
            if j + 1 >= n:
                self.fail(begin, 'unfinished string')
            c = s[j + 1]
            if c != 'u':
                r = ESCAPES.get(c)
                if r is None:
                    self.fail(j, 'invalid escape')
                out.append(r)
                i = j + 2
                continue
            cp = self.hex4(j + 2)
            if cp < 0:
                self.fail(j, 'invalid escape')
            i = j + 6
            if 0xD800 <= cp <= 0xDBFF:              # the first half of a pair, or a lone surrogate: a str is
                lo = self.hex4(i + 2) if s.startswith('\\u', i) else -1     # valid text (명세 3.2)
                if not 0xDC00 <= lo <= 0xDFFF:
                    self.fail(j, 'invalid escape')
                cp = 0x10000 + ((cp - 0xD800) << 10) + (lo - 0xDC00)
                i += 6
            elif 0xDC00 <= cp <= 0xDFFF:
                self.fail(j, 'invalid escape')
            out.append(chr(cp))

    def number(self, i):
        """-?(0|[1-9][0-9]*)(\\.[0-9]+)?([eE][-+]?[0-9]+)? as far as it goes; what follows is the caller's."""
        s, n = self.s, self.n
        j = i
        if j < n and s[j] == '-':
            j += 1
        if j < n and s[j] == '0':
            j += 1
        elif j < n and '1' <= s[j] <= '9':
            j += 1
            while j < n and s[j] in DIGITS:
                j += 1
        else:
            self.fail(i, 'expected a value')        # also NaN, Infinity, a comma before ] and the end
        if j + 1 < n and s[j] == '.' and s[j + 1] in DIGITS:
            j += 2
            while j < n and s[j] in DIGITS:
                j += 1
        if j < n and s[j] in 'eE':
            k = j + 1
            if k < n and s[k] in '+-':
                k += 1
            if k < n and s[k] in DIGITS:
                while k < n and s[k] in DIGITS:
                    k += 1
                j = k
        return float(s[i:j]), j

    def value(self, i, depth):
        """The value at i (no space before it): (value, the index after it). depth: the lists and dicts
        around it."""
        s, n = self.s, self.n
        if i >= n:
            self.fail(i, 'expected a value')
        c = s[i]
        if c == '"':
            return self.string(i + 1)
        if c == '{' or c == '[':
            if depth >= JSON_DEPTH:
                self.fail(i, f'nested deeper than {JSON_DEPTH} levels')
            return self.object(i + 1, depth) if c == '{' else self.array(i + 1, depth)
        if s.startswith('null', i):
            return None, i + 4
        if s.startswith('true', i):
            return True, i + 4
        if s.startswith('false', i):
            return False, i + 5
        return self.number(i)

    def object(self, i, depth):
        s, n = self.s, self.n
        d = {}
        seen = set()                                # null keeps no key, but its key counts as met
        i = self.ws(i)
        if i < n and s[i] == '}':
            return SDict(d), i + 1
        while True:
            if i >= n or s[i] != '"':
                self.fail(i, 'expected a key in double quotes')
            key, i = self.string(i + 1)
            if key in seen:
                raise DupKey(key)
            seen.add(key)
            i = self.ws(i)
            if i >= n or s[i] != ':':
                self.fail(i, "expected ':'")
            v, i = self.value(self.ws(i + 1), depth + 1)
            if v is not None:
                d[key] = v
            i = self.ws(i)
            if i < n and s[i] == '}':
                return SDict(d), i + 1
            if i >= n or s[i] != ',':
                self.fail(i, "expected ','")
            i = self.ws(i + 1)

    def array(self, i, depth):
        s, n = self.s, self.n
        items = []
        i = self.ws(i)
        if i < n and s[i] == ']':
            return SList(items), i + 1
        while True:
            v, i = self.value(i, depth + 1)
            items.append(v)
            i = self.ws(i)
            if i < n and s[i] == ']':
                return SList(items), i + 1
            if i >= n or s[i] != ',':
                self.fail(i, "expected ','")
            i = self.ws(i + 1)


def j_decode(interp, args, info):
    from .stdlib import arity, need
    arity(interp, info, args, 1, 1)
    text = need(interp, info, args, 0, 'str')
    dec = Decoder(text)
    try:
        v, end = dec.value(dec.ws(0), 0)
        end = dec.ws(end)
        if end != len(text):
            dec.fail(end, 'extra text after the value')
    except JsonError as e:
        line, col = line_col(text, e.pos)
        interp.raise_here(f'invalid JSON at line {line}, column {col}: {e.reason}')
    except DupKey as e:
        interp.raise_here(f"duplicate key '{e.args[0]}' in JSON")
    return [v]
