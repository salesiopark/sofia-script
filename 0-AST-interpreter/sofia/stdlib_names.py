"""Names of the str/list/dict functions callable with ':' (표준함수모듈 3~5)."""

STR_FUNCS = ['slice', 'upper', 'lower', 'trim', 'rep', 'split', 'contains', 'startsWith', 'endsWith',
             'indexOf', 'match', 'matchAll', 'replace', 'gsub', 'format', 'code']
STR_MODULE_ONLY = ['fromCode']          # str.fromCode: does not take the value first
LIST_FUNCS = ['push', 'pop', 'insert', 'remove', 'indexOf', 'contains', 'slice', 'copy', 'map', 'filter',
              'join', 'sort', 'shuffle', 'pick']
DICT_FUNCS = ['has', 'get', 'remove', 'keys', 'copy']

TYPE_FUNCS = {'str': STR_FUNCS, 'list': LIST_FUNCS, 'dict': DICT_FUNCS}
ALL_COLON = sorted(set(STR_FUNCS) | set(LIST_FUNCS) | set(DICT_FUNCS))

TYPE_NAMES = ['nil', 'bool', 'num', 'str', 'list', 'dict', 'func', 'class', 'obj']
OTHER_TYPE_NAMES = {'number': 'num', 'string': 'str', 'boolean': 'bool', 'table': 'dict', 'function': 'func',
                    'object': 'obj', 'array': 'list', 'int': 'num', 'float': 'num', 'null': 'nil',
                    'undefined': 'nil', 'map': 'dict', 'integer': 'num', 'userdata': 'obj'}


def module_of(name):
    for m in ('list', 'str', 'dict'):
        if name in TYPE_FUNCS[m]:
            return m
    if name in STR_MODULE_ONLY:
        return 'str'
    return None


def edit_distance(a, b):
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def case_hint(name, candidates):
    """A name that differs only in case: math.pi -> '; did you mean 'PI'?' (명세 4.8)."""
    low = name.lower()
    for c in sorted(candidates):
        if c != name and c.lower() == low:
            return f"; did you mean '{c}'?"
    return ''


def did_you_mean(name, candidates, limit=2):
    best = None
    found = []
    for c in candidates:
        if c == name:
            continue
        d = edit_distance(name, c)
        if d > limit:
            continue
        if best is None or d < best:
            best, found = d, [c]
        elif d == best:
            found.append(c)
    if not found:
        return ''
    found = sorted(set(found))
    return '; did you mean ' + ' or '.join(f"'{c}'" for c in found) + '?'
