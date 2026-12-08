"""Lua 5.4 pattern matching on code points, plus %k for Hangul syllables (표준함수모듈 3.1)."""

MAXCAPTURES = 32
CAP_UNFINISHED = -1
CAP_POSITION = -2


class PatternError(Exception):
    pass


def _class_match(c, cl):
    o = ord(c)
    lower = cl.lower() if cl.isascii() else cl      # (str.lower() also turns the kelvin sign U+212A into 'k')
    if lower == 'a':
        r = c.isascii() and c.isalpha()
    elif lower == 'd':
        r = '0' <= c <= '9'
    elif lower == 'l':
        r = 'a' <= c <= 'z'
    elif lower == 'u':
        r = 'A' <= c <= 'Z'
    elif lower == 'w':
        r = c.isascii() and c.isalnum()
    elif lower == 's':
        r = c in ' \t\n\r\f\v'
    elif lower == 'p':
        r = c.isascii() and (33 <= o <= 47 or 58 <= o <= 64 or 91 <= o <= 96 or 123 <= o <= 126)
    elif lower == 'c':
        r = o < 32 or o == 127
    elif lower == 'x':
        r = c in '0123456789abcdefABCDEF'
    elif lower == 'k':
        r = 0xAC00 <= o <= 0xD7A3
    else:
        return c == cl
    if cl.isascii() and cl.isupper():
        r = not r
    return r


class MatchState:
    def __init__(self, src, pat):
        self.src = src
        self.pat = pat
        self.level = 0
        self.capture = []   # [start, len]
        self.depth = 0

    def class_end(self, p):
        pat = self.pat
        if p >= len(pat):
            raise PatternError('malformed pattern (ends with %)')
        c = pat[p]
        p += 1
        if c == '%':
            if p >= len(pat):
                raise PatternError('malformed pattern (ends with %)')
            return p + 1
        if c == '[':
            if p < len(pat) and pat[p] == '^':
                p += 1
            while True:
                if p >= len(pat):
                    raise PatternError('malformed pattern (missing ])')
                cc = pat[p]
                p += 1
                if cc == '%':
                    p += 1
                if p < len(pat) and pat[p] == ']':
                    return p + 1
                if p >= len(pat):
                    raise PatternError('malformed pattern (missing ])')
        return p

    def match_bracket(self, c, p, ec):
        pat = self.pat
        sig = True
        p += 1
        if pat[p] == '^':
            sig = False
            p += 1
        while p < ec:
            if pat[p] == '%':
                p += 1
                if _class_match(c, pat[p]):
                    return sig
                p += 1
            elif p + 2 < ec and pat[p + 1] == '-':
                if pat[p] <= c <= pat[p + 2]:
                    return sig
                p += 3
            else:
                if pat[p] == c:
                    return sig
                p += 1
        return not sig

    def single_match(self, s, p, ep):
        if s >= len(self.src):
            return False
        c = self.src[s]
        pc = self.pat[p]
        if pc == '.':
            return True
        if pc == '%':
            return _class_match(c, self.pat[p + 1])
        if pc == '[':
            return self.match_bracket(c, p, ep - 1)
        return pc == c

    def match(self, s, p):
        self.depth += 1
        if self.depth > 200:
            raise PatternError('pattern too complex')
        try:
            return self._match(s, p)
        finally:
            self.depth -= 1

    def _match(self, s, p):
        pat = self.pat
        while True:
            if p >= len(pat):
                return s
            c = pat[p]
            if c == '(':
                if p + 1 < len(pat) and pat[p + 1] == ')':
                    return self.start_capture(s, p + 2, CAP_POSITION)
                return self.start_capture(s, p + 1, CAP_UNFINISHED)
            if c == ')':
                return self.end_capture(s, p + 1)
            if c == '$' and p + 1 == len(pat):
                return s if s == len(self.src) else None
            if c == '%' and p + 1 < len(pat):
                nc = pat[p + 1]
                if nc == 'b':
                    s = self.match_balance(s, p + 2)
                    if s is None:
                        return None
                    p += 4
                    continue
                if nc == 'f':
                    p += 2
                    if p >= len(pat) or pat[p] != '[':
                        raise PatternError("missing '[' after '%f' in pattern")
                    ep = self.class_end(p)
                    prev = self.src[s - 1] if s > 0 else '\0'
                    cur = self.src[s] if s < len(self.src) else '\0'
                    if (not self.match_bracket(prev, p, ep - 1)) and self.match_bracket(cur, p, ep - 1):
                        p = ep
                        continue
                    return None
                if '0' <= nc <= '9':        # ASCII digits only (a back reference, Lua)
                    s = self.match_capture(s, int(nc))
                    if s is None:
                        return None
                    p += 2
                    continue
            ep = self.class_end(p)
            epc = pat[ep] if ep < len(pat) else ''
            if epc == '?':
                if self.single_match(s, p, ep):
                    r = self.match(s + 1, ep + 1)
                    if r is not None:
                        return r
                p = ep + 1
                continue
            if epc == '+':
                return self.max_expand(s + 1, p, ep) if self.single_match(s, p, ep) else None
            if epc == '*':
                return self.max_expand(s, p, ep)
            if epc == '-':
                return self.min_expand(s, p, ep)
            if not self.single_match(s, p, ep):
                return None
            s += 1
            p = ep

    def max_expand(self, s, p, ep):
        i = 0
        while self.single_match(s + i, p, ep):
            i += 1
        while i >= 0:
            r = self.match(s + i, ep + 1)
            if r is not None:
                return r
            i -= 1
        return None

    def min_expand(self, s, p, ep):
        while True:
            r = self.match(s, ep + 1)
            if r is not None:
                return r
            if self.single_match(s, p, ep):
                s += 1
            else:
                return None

    def start_capture(self, s, p, what):
        if self.level >= MAXCAPTURES:
            raise PatternError('too many captures')
        self.capture.append([s, what])
        self.level += 1
        r = self.match(s, p)
        if r is None:
            self.level -= 1
            self.capture.pop()
        return r

    def end_capture(self, s, p):
        l = self.capture_to_close()
        self.capture[l][1] = s - self.capture[l][0]
        r = self.match(s, p)
        if r is None:
            self.capture[l][1] = CAP_UNFINISHED
        return r

    def capture_to_close(self):
        level = self.level - 1
        while level >= 0:
            if self.capture[level][1] == CAP_UNFINISHED:
                return level
            level -= 1
        raise PatternError('invalid pattern capture')

    def match_balance(self, s, p):
        if p + 1 >= len(self.pat):
            raise PatternError("missing arguments to '%b'")
        if s >= len(self.src) or self.src[s] != self.pat[p]:
            return None
        b, e = self.pat[p], self.pat[p + 1]
        cont = 1
        i = s + 1
        while i < len(self.src):
            ch = self.src[i]
            if ch == e:
                cont -= 1
                if cont == 0:
                    return i + 1
            elif ch == b:
                cont += 1
            i += 1
        return None

    def match_capture(self, s, l):
        l -= 1
        # a position capture holds no text to meet again (Lua never matches there; here it is the error
        # it is: the slice below would take its length -2 as "all but the last two")
        if l < 0 or l >= self.level or self.capture[l][1] in (CAP_UNFINISHED, CAP_POSITION):
            raise PatternError('invalid capture index')
        start, ln = self.capture[l]
        cap = self.src[start:start + ln]
        if self.src.startswith(cap, s):
            return s + len(cap)
        return None

    def get_capture(self, i, s, e):
        if i >= self.level:
            if i == 0:
                return self.src[s:e]
            raise PatternError('invalid capture index')
        start, ln = self.capture[i]
        if ln == CAP_UNFINISHED:            # '(' never closed: an error, as in Lua (not a slice to -1)
            raise PatternError('unfinished capture')
        if ln == CAP_POSITION:
            return float(start)
        return self.src[start:start + ln]

    def captures(self, s, e, whole_if_none=True):
        n = self.level if (self.level or not whole_if_none) else 1
        return [self.get_capture(i, s, e) for i in range(n)]


def find(src, pat, init=0):
    """Return (start, end, captures) or None."""
    anchor = pat.startswith('^')
    p0 = 1 if anchor else 0
    s = init
    while True:
        ms = MatchState(src, pat)
        e = ms.match(s, p0)
        if e is not None:
            return s, e, ms.captures(s, e)
        s += 1
        if anchor or s > len(src):
            return None


def gmatch(src, pat):
    """All matches as (start, end, captures), Lua 5.4 rules for empty matches."""
    anchor = pat.startswith('^')
    p0 = 1 if anchor else 0
    out = []
    s = 0
    last = None
    while s <= len(src):
        ms = MatchState(src, pat)
        e = ms.match(s, p0)
        if e is not None and e != last:
            out.append((s, e, ms.captures(s, e)))
            s = last = e
            if anchor:
                break
        else:
            s += 1
            if anchor:
                break
    return out


def gsub(src, pat, repl_fn, max_n=None):
    """repl_fn(whole, captures) -> replacement str. Returns new string."""
    anchor = pat.startswith('^')
    p0 = 1 if anchor else 0
    out = []
    s = 0
    n = 0
    last = None
    while max_n is None or n < max_n:
        ms = MatchState(src, pat)
        e = ms.match(s, p0)
        if e is not None and e != last:
            n += 1
            out.append(repl_fn(src[s:e], ms.captures(s, e)))
            s = last = e
        elif s < len(src):
            out.append(src[s])
            s += 1
        else:
            break
        if anchor:
            break
    out.append(src[s:])
    return ''.join(out)
