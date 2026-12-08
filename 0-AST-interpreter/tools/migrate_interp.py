"""One-off migration (2026-11-27): backtick interpolation -> interpolation in quoted strings.

  python tools/migrate_interp.py --dry   # report only
  python tools/migrate_interp.py         # rewrite the docs

Rules
- In ```lua blocks: `…` strings become '…' (or "…" when the text has '), and quoted strings that
  contain a literal { or } become [[…]] (no escapes inside) or get \\{ \\} escapes.
- Outside blocks: double-backtick code spans whose text holds `…` strings get the same change and
  become single-backtick spans. Single-backtick spans are only reported (they may be messages).
"""

import os
import re
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
FILES = ['언어명세.md', '표준함수.md', '표준함수모듈.md', 'VM개발방향.md', '!설계철학.md', '예제/예제1.md', '예제/예제2.md']


def scan_strings(code):
    """Yield (start, end, kind) for strings in Sofia code: kind in ' \" ` [[ ; skips comments."""
    i = 0
    n = len(code)
    while i < n:
        c = code[i]
        if code.startswith('--', i):
            if code.startswith('--[[', i):
                j = code.find(']]', i + 4)
                i = n if j < 0 else j + 2
            else:
                j = code.find('\n', i)
                i = n if j < 0 else j
            continue
        if code.startswith('[[', i):
            j = code.find(']]', i + 2)
            j = n if j < 0 else j + 2
            yield i, j, '[['
            i = j
            continue
        if c in '\'"`':
            j = i + 1
            depth = 0
            while j < n and code[j] != '\n':
                if code[j] == '\\':
                    j += 2
                    continue
                if c == '`' and code[j] == '{':
                    depth += 1
                elif c == '`' and code[j] == '}' and depth:
                    depth -= 1
                elif code[j] in '\'"' and c == '`' and depth:
                    # nested string inside an interpolation: skip it
                    q = code[j]
                    j += 1
                    while j < n and code[j] != q and code[j] != '\n':
                        j += 2 if code[j] == '\\' else 1
                elif code[j] == c and depth == 0:
                    break
                j += 1
            yield i, j + 1, c
            i = j + 1
            continue
        i += 1


def convert_backtick(s):
    body = s[1:-1].replace('\\`', '`')
    if "'" not in body:
        return "'" + body + "'"
    if '"' not in body:
        return '"' + body + '"'
    return "'" + body.replace("'", "\\'") + "'"


def convert_quoted(s):
    body = s[1:-1]
    if '{' not in body and '}' not in body:
        return s
    if '\\' not in body and ']]' not in body:
        return '[[' + body + ']]'
    q = s[0]
    return q + body.replace('{', '\\{').replace('}', '\\}') + q


def convert_code(code, log):
    out = []
    last = 0
    for a, b, kind in scan_strings(code):
        s = code[a:b]
        if kind == '`':
            new = convert_backtick(s)
        elif kind in '\'"':
            new = convert_quoted(s)
        else:
            new = s
        if new != s:
            log.append((s, new))
        out.append(code[last:a])
        out.append(new)
        last = b
    out.append(code[last:])
    return ''.join(out)


def convert_text(text, log, report):
    parts = re.split(r'(```lua\n.*?```)', text, flags=re.S)
    for k, p in enumerate(parts):
        if p.startswith('```lua\n'):
            parts[k] = '```lua\n' + convert_code(p[7:-3], log) + '```'
        else:
            parts[k] = convert_spans(p, log, report)
    return ''.join(parts)


SPAN = re.compile(r'``\s(.+?)\s``|``(.+?)``|`([^`\n]+)`')


def convert_spans(text, log, report):
    def rep(m):
        inner = m.group(1) or m.group(2)
        if inner is not None:
            if '`' not in inner or inner.strip() == '`':
                return m.group(0)
            new = convert_code(inner, log)
            if '`' in new:
                report.append(('still has backtick', m.group(0)))
                return m.group(0)
            return '`' + new + '`'
        single = m.group(3)
        if re.search(r"'[^']*[{}][^']*'|\"[^\"]*[{}][^\"]*\"", single):
            report.append(('quoted brace in span', m.group(0)))
        return m.group(0)
    return SPAN.sub(rep, text)


def main():
    dry = '--dry' in sys.argv
    for rel in FILES:
        p = os.path.join(ROOT, rel)
        with open(p, encoding='utf-8', newline='') as f:
            text = f.read()
        crlf = '\r\n' in text
        t = text.replace('\r\n', '\n')
        log, report = [], []
        new = convert_text(t, log, report)
        print(f'== {rel}: {len(log)} changes, {len(report)} to review')
        if dry:
            for a, b in log[:400]:
                print(f'   {a!r} -> {b!r}')
        for kind, s in report:
            print(f'   REVIEW [{kind}] {s}')
        if not dry and new != t:
            if crlf:
                new = new.replace('\n', '\r\n')
            with open(p, 'w', encoding='utf-8', newline='') as f:
                f.write(new)


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    main()
