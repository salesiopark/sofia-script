"""32-bit instruction words (바이트코드.md 4장).

    bit  0..6   op   (7 bits, 128 codes; 65 used)
    iABC        A 7..14 (8)   k 15 (1)   B 16..23 (8)   C 24..31 (8)
    iABx        A 7..14 (8)   Bx 15..31 (17, unsigned)
    isJ         sJ 7..31 (25, signed: stored as sJ + MAX_SJ)

The compiler keeps each instruction as [op, operands...] in the order of the fields named in FORMATS.
`encode` packs that list into one word and `decode` gives the same list back.
"""

from sofia.stdlib_names import ALL_COLON

MAX_A = MAX_B = MAX_C = 255
MAX_BX = (1 << 17) - 1          # 131071
MAX_SJ = (1 << 24) - 1          # +-16777215

# GETCOLON's C: a FIXED number table (바이트코드.md 4.2). New names go at the end; renumbering means a new
# .sfc version (5장). Written out so that adding a library function cannot move the old numbers.
COLON_NAMES = [
    'code', 'contains', 'copy', 'endsWith', 'filter', 'format', 'get', 'gsub', 'has', 'indexOf',
    'insert', 'join', 'keys', 'lower', 'map', 'match', 'matchAll', 'pick', 'pop', 'push',
    'remove', 'rep', 'replace', 'shuffle', 'slice', 'sort', 'split', 'startsWith', 'trim', 'upper',
]
assert set(COLON_NAMES) == set(ALL_COLON) and len(COLON_NAMES) == len(set(COLON_NAMES))
COLON_ID = {n: i for i, n in enumerate(COLON_NAMES)}

# (name, format, fields) in opcode order (2.0 order)
OPCODES = [
    ('MOVE', 'ABC', 'A B'),
    ('LOADK', 'ABx', 'A Bx'),
    ('LOADNIL', 'ABC', 'A B'),
    ('LOADBOOL', 'ABC', 'A B'),
    ('LOADUNINIT', 'ABC', 'A'),
    ('GETUPVAL', 'ABC', 'A B'),
    ('SETUPVAL', 'ABC', 'A B'),
    ('GETMOD', 'ABx', 'A Bx'),
    ('SETMOD', 'ABx', 'A Bx'),
    ('GETIMPORT', 'ABx', 'A Bx'),
    ('GETBUILTIN', 'ABx', 'A Bx'),
    ('CHKINIT', 'ABC', 'A'),
    ('ADD', 'ABC', 'A B C'),
    ('SUB', 'ABC', 'A B C'),
    ('MUL', 'ABC', 'A B C'),
    ('DIV', 'ABC', 'A B C'),
    ('IDIV', 'ABC', 'A B C'),
    ('MOD', 'ABC', 'A B C'),
    ('UNM', 'ABC', 'A B'),
    ('NOT', 'ABC', 'A B'),
    ('EQ', 'ABC', 'A B C k'),
    ('LT', 'ABC', 'A B C k'),
    ('LE', 'ABC', 'A B C k'),
    ('TOSTR', 'ABC', 'A B'),
    ('CONCAT', 'ABC', 'A B C'),
    ('JMP', 'sJ', 'sJ'),
    ('TEST', 'ABC', 'A k'),
    ('TESTSET', 'ABC', 'A B k'),
    ('TESTNIL', 'ABC', 'A k'),
    ('CLOSE', 'ABC', 'A'),
    ('FORPREP', 'ABx', 'A Bx'),       # Bx forward to the exit
    ('FORLOOP', 'ABx', 'A Bx'),       # Bx back to the body
    ('ITERPREP1', 'ABx', 'A Bx'),     # one loop name; Bx forward to ITEREND
    ('ITERPREP2', 'ABx', 'A Bx'),     # two loop names
    ('ITERNEXT', 'ABx', 'A Bx'),      # Bx back to the body
    ('ITEREND', 'ABC', 'A'),
    ('NEWLIST', 'ABC', 'A B'),
    ('NEWDICT', 'ABC', 'A B'),
    ('SETLIST', 'ABC', 'A B'),
    ('DICTADD', 'ABC', 'A B C k'),
    ('LOCK', 'ABC', 'A'),
    ('CHKCONST', 'ABC', 'A'),
    ('CLOSURE', 'ABx', 'A Bx'),
    ('CLASS', 'ABx', 'A Bx'),
    ('GETINDEX', 'ABC', 'A B C'),
    ('SETINDEX', 'ABC', 'A B C'),
    ('GETFIELD', 'ABC', 'A B C'),
    ('SETFIELD', 'ABC', 'A B C'),
    ('GETSLOT', 'ABC', 'A B C'),
    ('SETSLOT', 'ABC', 'A B C'),
    ('CALL', 'ABC', 'A B C'),
    ('GETMETHOD', 'ABC', 'A B C'),
    ('GETCOLON', 'ABC', 'A B C'),
    ('GETSUPER', 'ABx', 'A Bx'),
    ('CALLM', 'ABC', 'A B C'),
    ('RETURN', 'ABC', 'A B'),
    # format 2 (바이트코드.md 9.3): a number constant K(C) as one operand. Arithmetic: k = 0 R(B) op K(C),
    # k = 1 K(C) op R(B) (the operands keep their source order: messages name the types in that order).
    # Comparisons: k as in EQ, LT, LE (negated, or > and >=); the constant is always on the right.
    ('ADDK', 'ABC', 'A B C k'),
    ('SUBK', 'ABC', 'A B C k'),
    ('MULK', 'ABC', 'A B C k'),
    ('DIVK', 'ABC', 'A B C k'),
    ('IDIVK', 'ABC', 'A B C k'),
    ('MODK', 'ABC', 'A B C k'),
    ('EQK', 'ABC', 'A B C k'),
    ('LTK', 'ABC', 'A B C k'),
    ('LEK', 'ABC', 'A B C k'),
]
assert len(OPCODES) == 65
NUMBER = {name: i for i, (name, _, _) in enumerate(OPCODES)}
FORMATS = {name: (fmt, fields.split()) for name, fmt, fields in OPCODES}


class EncodeError(Exception):
    """An operand that does not fit: a compiler bug (the compiler checks the limits first, 4.3)."""


def encode(ins):
    op = ins[0]
    fmt, fields = FORMATS[op]
    vals = dict(zip(fields, ins[1:]))
    if len(ins) - 1 != len(fields):
        raise EncodeError(f'{op}: {len(ins) - 1} operands, want {len(fields)}')

    def get(name, hi, lo=0):
        v = vals.get(name, 0)
        if not lo <= v <= hi:
            raise EncodeError(f'{op}: {name} = {v} does not fit ({lo}..{hi})')
        return v

    w = NUMBER[op]
    if fmt == 'ABC':
        w |= get('A', MAX_A) << 7 | get('k', 1) << 15 | get('B', MAX_B) << 16 | get('C', MAX_C) << 24
    elif fmt == 'ABx':
        w |= get('A', MAX_A) << 7 | get('Bx', MAX_BX) << 15
    else:
        w |= (get('sJ', MAX_SJ, -MAX_SJ) + MAX_SJ) << 7
    return w


def decode(w):
    name, fmt, _ = OPCODES[w & 0x7F]
    fields = FORMATS[name][1]
    if fmt == 'ABC':
        v = {'A': w >> 7 & 0xFF, 'k': w >> 15 & 1, 'B': w >> 16 & 0xFF, 'C': w >> 24 & 0xFF}
    elif fmt == 'ABx':
        v = {'A': w >> 7 & 0xFF, 'Bx': w >> 15 & MAX_BX}
    else:
        v = {'sJ': (w >> 7) - MAX_SJ}
    return [name] + [v[f] for f in fields]
