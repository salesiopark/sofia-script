"""The verifier (바이트코드.md 6장): what must hold before a prototype from a .sfc file may run.

Two parts:
1. Shape: every operand in range (registers, constants, upvalues, field sites, inner prototypes, classes,
   module slots, imports, symbols, the GETCOLON name table), jumps inside the code, the loop instruction
   pairs, a final RETURN, prototype headers, upvalue descriptions in the parent's context, class
   descriptions. Unreachable instructions are checked too.
2. Paths: a data-flow pass over every path (falling through, jumping, the one-instruction skip after TEST,
   TESTSET and TESTNIL, both ways out of a loop instruction). For every register it tracks what it may hold:
   nothing yet, a value, the "declared later" marker (LOADUNINIT) or the "no self" marker (GETMETHOD). It
   also tracks the open result range of the last call, the call preparations waiting for their CALLM and
   the stack of live for … in records. A read of a register that may be unset or hold a marker it may not
   see, open results that the next instruction does not take, a CALLM without its preparation on every
   path, and loop records that do not match where paths meet are all errors.

A call writes the callee's frame above its base on the shared value stack (1.3), so registers from the
first one past the results are unset after a CALL or CALLM.
"""

from .encode import COLON_NAMES
from .compiler import MAX_REGS

# operand kinds: r register, k constant, u upvalue, m module slot, i import, s symbol, f field site,
# p inner prototype, c class description, j jump, n plain number, ? register or constant (k flag)
KINDS = {
    'MOVE': 'rr', 'LOADK': 'rk', 'LOADNIL': 'rn', 'LOADBOOL': 'rn', 'LOADUNINIT': 'r',
    'GETUPVAL': 'ru', 'SETUPVAL': 'ru', 'GETMOD': 'rm', 'SETMOD': 'rm', 'GETIMPORT': 'ri',
    'GETBUILTIN': 'rs', 'CHKINIT': 'r',
    'ADD': 'rrr', 'SUB': 'rrr', 'MUL': 'rrr', 'DIV': 'rrr', 'IDIV': 'rrr', 'MOD': 'rrr',
    'UNM': 'rr', 'NOT': 'rr', 'EQ': 'rrrn', 'LT': 'rrrn', 'LE': 'rrrn',
    'TOSTR': 'rr', 'CONCAT': 'rrn',
    'JMP': 'j', 'TEST': 'rn', 'TESTSET': 'rrn', 'TESTNIL': 'rn', 'CLOSE': 'r',
    'FORPREP': 'rj', 'FORLOOP': 'rj', 'ITERPREP1': 'rj', 'ITERPREP2': 'rj', 'ITERNEXT': 'rj', 'ITEREND': 'r',
    'NEWLIST': 'rn', 'NEWDICT': 'rn', 'SETLIST': 'rn', 'DICTADD': 'r?rn', 'LOCK': 'r', 'CHKCONST': 'r',
    'CLOSURE': 'rp', 'CLASS': 'rc',
    'GETINDEX': 'rrr', 'SETINDEX': 'rrr', 'GETFIELD': 'rrf', 'SETFIELD': 'rfr',
    'GETSLOT': 'rrn', 'SETSLOT': 'rnr',
    'CALL': 'rnn', 'GETMETHOD': 'rrf', 'GETCOLON': 'rrn', 'GETSUPER': 'rk', 'CALLM': 'rnn', 'RETURN': 'rn',
    'ADDK': 'rrkn', 'SUBK': 'rrkn', 'MULK': 'rrkn', 'DIVK': 'rrkn', 'IDIVK': 'rrkn', 'MODK': 'rrkn',
    'EQK': 'rrkn', 'LTK': 'rrkn', 'LEK': 'rrkn',
}
assert len(KINDS) == 65, len(KINDS)
KOPS = ('ADDK', 'SUBK', 'MULK', 'DIVK', 'IDIVK', 'MODK', 'EQK', 'LTK', 'LEK')     # R(B) and the number K(C)
BACK = ('FORLOOP', 'ITERNEXT')          # Bx counts back to the loop body
SKIPS = ('TEST', 'TESTSET', 'TESTNIL')
NAMED = ('CHKINIT', 'LOCK', 'CHKCONST')  # their messages need the name from the diagnostic table
PREPS = ('GETMETHOD', 'GETCOLON', 'GETSUPER')

# What a register may hold (bits). A frame's registers start as nil (UNSET: the VM clears the window on
# entry); registers above a call's results hold what the callee left there (LEFTOVER, 1.3).
# Some instructions trust what they get without looking (C must never see the wrong kind there): CONCAT
# joins strings, SETLIST/DICTADD fill the literal NEWLIST/NEWDICT made, LOCK locks one, FORLOOP and ITERNEXT
# use the hidden loop state, CALLM calls GETCOLON's internal function and the method GETMETHOD or GETSUPER
# found (a host method must get its self). Those kinds get their own bits.
# LIST and DICT mean more than the type: a literal that only this register holds. NEWLIST and NEWDICT make
# it, SETLIST and DICTADD keep it, LOCK and every ordinary read end it (the register then holds "any
# value"). So SETLIST and DICTADD never reach a list that is locked or being looped over.
UNSET, VALUE, UNINIT, NOSELF, LEFTOVER = 1, 2, 4, 8, 16
STR, LIST, DICT, FORCUR, ITERSTATE, COLONFN = 32, 64, 128, 256, 512, 1024
ITERTARGET, ITERPOS = 2048, 4096                # R(A) and R(A+1) of a for … in; ITERSTATE is R(A+2)
METHODFN = 8192                                 # what GETMETHOD or GETSUPER found
FORSTOP, FORSTEP = 16384, 32768                 # R(A+1) and R(A+2) of a numeric for; FORCUR is R(A)
VALUES = VALUE | STR | LIST | DICT              # ordinary values: anything may read them
WHAT = {UNSET: 'unset', UNINIT: "the 'declared later' marker", NOSELF: "the 'no self' marker",
        LEFTOVER: 'left over from a call', VALUE: 'any value', STR: 'a string', LIST: 'a list literal',
        DICT: 'a dict literal', FORCUR: 'the counter of a numeric for', FORSTOP: 'the limit of a numeric for',
        FORSTEP: 'the step of a numeric for',
        ITERSTATE: 'the hidden state of a for … in', COLONFN: "GETCOLON's function",
        ITERTARGET: 'the value a for … in goes over', ITERPOS: 'the position of a for … in',
        METHODFN: 'the method GETMETHOD or GETSUPER found'}
NEEDS = {STR: 'a string', LIST: 'a list literal', DICT: 'a dict literal', LIST | DICT: 'a list or dict literal',
         FORCUR: 'the counter of a numeric for', FORSTOP: 'the limit of a numeric for',
         FORSTEP: 'the step of a numeric for', ITERSTATE: 'the hidden state of a for … in',
         ITERTARGET: 'the value a for … in goes over', ITERPOS: 'the position of a for … in'}


def target(op, i, v):
    """Index of the instruction a jump at i goes to."""
    return i + 1 - v if op in BACK else i + 1 + v


class VerifyError(Exception):
    pass


def registers(ins, classes):
    """Every register an instruction names (fixed windows only; open results may go past the frame)."""
    op = ins[0]
    kinds = KINDS[op]
    regs = []
    if op == 'RETURN':                    # A names registers only when values are returned
        return list(range(ins[1], ins[1] + max(ins[2] - 1, 0))) if ins[2] else [ins[1]]
    for kind, v in zip(kinds, ins[1:]):
        if kind == 'r':
            regs.append(v)
    if op == 'DICTADD' and not ins[4]:
        regs.append(ins[2])
    a = ins[1] if len(ins) > 1 else None
    if op in ('CALL', 'CALLM'):
        b, c = ins[2], ins[3]
        regs += range(a, a + max(b, 2 if op == 'CALLM' else 1))
        regs += range(a, a + max(c - 1, 0))
    elif op in PREPS:
        regs += [a, a + 1]
    elif op in ('FORPREP', 'FORLOOP'):
        regs += range(a, a + 4)
    elif op in ('ITERPREP1', 'ITERPREP2', 'ITERNEXT'):
        regs += range(a, a + 5)
    elif op == 'CONCAT':
        regs += range(ins[2], ins[2] + ins[3])
    elif op == 'SETLIST':
        regs += range(a, a + ins[2] + 1)
    elif op == 'LOADNIL':
        regs += range(a, a + ins[2])
    elif op == 'CLASS' and classes[ins[2]].has_parent:
        regs.append(a + 1)
    return regs


# ---------------------------------------------------------------- part 1: shape

def check_header(proto, where, parent):
    if parent is None and (proto.is_method or proto.hidden or proto.nparams or proto.rest or proto.upvals):
        raise VerifyError(f'{where}: a module body takes no parameters, self or upvalues')
    if proto.nregs > MAX_REGS:
        raise VerifyError(f'{where}: {proto.nregs} registers (limit {MAX_REGS})')
    if proto.nparams + int(proto.rest) > proto.nregs:
        raise VerifyError(f'{where}: parameters do not fit in {proto.nregs} registers')
    if proto.hidden and (proto.is_method or proto.nparams != 1 or proto.rest or proto.upvals and proto.upvals[0][0] == 'class'):
        raise VerifyError(f'{where}: a field-default function takes exactly self')
    if proto.is_method and proto.nparams < 1:
        raise VerifyError(f'{where}: a method without self')
    if len(proto.upvals) > 256:
        raise VerifyError(f'{where}: {len(proto.upvals)} upvalues (B holds 0..255)')
    for k, (kind, idx, _) in enumerate(proto.upvals):
        if kind == 'class':
            if not (k == 0 and proto.is_method):
                raise VerifyError(f'{where}: defined-class upvalue outside a method')
        elif parent is None:
            raise VerifyError(f'{where}: a module body cannot have upvalues')
        elif kind == 'reg' and not 0 <= idx < parent.nregs:
            raise VerifyError(f'{where}: upvalue {k} names register {idx} outside the parent ({parent.nregs})')
        elif kind == 'up' and not 0 <= idx < len(parent.upvals):
            raise VerifyError(f'{where}: upvalue {k} names parent upvalue {idx} out of range')
    if proto.is_method and parent is not None and (not proto.upvals or proto.upvals[0][0] != 'class'):
        raise VerifyError(f'{where}: a method needs the defined-class upvalue first')


def check_shape(proto, where):
    code = proto.code
    n = len(code)

    def fail(i, msg):
        raise VerifyError(f'{where} #{i + 1} {code[i][0]}: {msg}')

    if not code or code[-1][0] != 'RETURN':
        raise VerifyError(f'{where}: does not end with RETURN')
    limits = {'k': len(proto.consts), 'u': len(proto.upvals), 'f': len(proto.fields),
              'p': len(proto.protos), 'c': len(proto.classes), 'm': len(proto.module.slot_names),
              'i': len(proto.module.imports), 's': len(proto.module.symbols)}
    made_by_class = {pi for c in proto.classes for pi in [p for _, p in c.methods] + list(c.default_protos)}
    for i, ins in enumerate(code):
        op = ins[0]
        if op not in KINDS:
            fail(i, 'unknown instruction')
        kinds = KINDS[op]
        if len(ins) - 1 != len(kinds):
            fail(i, f'{len(ins) - 1} operands, want {len(kinds)}')
        for kind, v in zip(kinds, ins[1:]):
            if kind in limits and not 0 <= v < limits[kind]:
                fail(i, f'{kind} operand {v} out of range ({limits[kind]})')
            if kind == 'j' and not 0 <= target(op, i, v) < n:
                fail(i, f'jump to {target(op, i, v) + 1} outside the code')
        if op == 'GETCOLON' and not 0 <= ins[3] < len(COLON_NAMES):
            fail(i, 'colon function number out of range')
        if op == 'DICTADD' and ins[4] and not 0 <= ins[2] < len(proto.consts):
            fail(i, 'constant key out of range')
        if op == 'DICTADD' and ins[4] and not isinstance(proto.consts[ins[2]], str):
            fail(i, 'constant key is not a string')
        if op == 'GETSUPER' and not isinstance(proto.consts[ins[2]], str):
            fail(i, 'method name is not a string constant')
        if op in KOPS and not isinstance(proto.consts[ins[3]], float):
            fail(i, 'constant operand is not a number')     # the VMs read K(C) as a number without looking
        if op in ('LOADBOOL', 'EQ', 'LT', 'LE', 'TEST', 'TESTSET', 'TESTNIL') and ins[-1] > 1:
            fail(i, 'flag operand is not 0 or 1')
        if op == 'CALLM' and ins[2] == 1:
            fail(i, 'B is 1 (it is 0, or 2 and the number of arguments: the receiver is counted)')
        for r in registers(ins, proto.classes):
            if not 0 <= r < proto.nregs:
                fail(i, f'register {r} outside the window ({proto.nregs})')
        if op in NAMED and (proto.diag[i] is None or proto.diag[i].name is None):
            fail(i, 'needs a diagnostic record with the declared name (5.5)')
        if op in SKIPS and not (i + 1 < n and code[i + 1][0] == 'JMP'):
            fail(i, 'the instruction it may skip is not a JMP')
        if op == 'CLOSURE' and (ins[2] in made_by_class or proto.protos[ins[2]].is_method or proto.protos[ins[2]].hidden):
            fail(i, 'a method or field-default function made outside CLASS')
        if op in ('ITERPREP1', 'ITERPREP2'):
            t = target(op, i, ins[2])
            if not (t < n and code[t][0] == 'ITEREND' and code[t][1] == ins[1]):
                fail(i, 'exit is not ITEREND of the same A')
            nxt = code[t - 1]
            if nxt[0] != 'ITERNEXT' or nxt[1] != ins[1] or target('ITERNEXT', t - 1, nxt[2]) != i + 1:
                fail(i, 'the ITERNEXT before the exit does not go back to this loop body')
        if op == 'FORPREP':
            t = target(op, i, ins[2])
            last = code[t - 1]
            if last[0] != 'FORLOOP' or last[1] != ins[1] or target('FORLOOP', t - 1, last[2]) != i + 1:
                fail(i, 'the FORLOOP before the exit does not go back to this loop body')
        if op in ('FORLOOP', 'ITERNEXT'):
            body = target(op, i, ins[2])
            prep = code[body - 1] if body > 0 else None
            want = ('FORPREP',) if op == 'FORLOOP' else ('ITERPREP1', 'ITERPREP2')
            if prep is None or prep[0] not in want or prep[1] != ins[1] or target(prep[0], body - 1, prep[2]) != i + 1:
                fail(i, 'does not go back to the body of its own loop')
    for c in proto.classes:
        for pi in [pi for _, pi in c.methods] + list(c.default_protos):
            if not 0 <= pi < len(proto.protos):
                raise VerifyError(f'{where}: class {c.name} names prototype {pi} out of range')
        for _, pi in c.methods:
            if not proto.protos[pi].is_method:
                raise VerifyError(f'{where}: class {c.name} method {pi} is not a method prototype')
        for pi in c.default_protos:
            if not proto.protos[pi].hidden:
                raise VerifyError(f'{where}: class {c.name} default function {pi} is not a field-default function')
        names = [name for name, _ in c.fields] + [m for m, _ in c.methods]
        if len(set(names)) != len(names):
            raise VerifyError(f'{where}: class {c.name} repeats a member')


# ---------------------------------------------------------------- part 2: paths

INTERNAL = (FORCUR | FORSTOP | FORSTEP | ITERSTATE | ITERTARGET | ITERPOS | NOSELF | COLONFN | LEFTOVER
            | METHODFN)                         # never held open
RUNS_CODE = ('CALL', 'CALLM', 'TOSTR')     # instructions that may run Sofia code (a callee, a toStr method)


class Flow:
    """The path pass. A state is (registers, open results, call preparations, live for … in records,
    registers that may have an open upvalue cell). States are kept only at the first instruction of each
    straight run (jump targets and the instructions after a branch), so the memory is (number of such
    points) x (registers), not (instructions) x (registers)."""

    def __init__(self, proto, where, classy):
        self.p = proto
        self.where = where
        self.code = proto.code
        self.nregs = proto.nregs
        self.classy = classy            # upvalue numbers holding the defined class: read-only
        self.stored = 0

    def fail(self, i, msg):
        raise VerifyError(f'{self.where} #{i + 1} {self.code[i][0]}: {msg}')

    def entry(self):
        k = self.p.nparams + int(self.p.rest)
        regs = tuple(VALUE if r < k else UNSET for r in range(self.nregs))      # the window starts as nil
        return (regs, None, frozenset(), (), frozenset())

    def leaders(self):
        n = len(self.code)
        out = {0}
        for i, (op, *args) in enumerate(self.code):
            if op == 'JMP':
                out.add(target(op, i, args[0]))
                out.add(i + 1)
            elif op in SKIPS:
                out.update((i + 1, i + 2))
            elif op in ('FORPREP', 'FORLOOP', 'ITERPREP1', 'ITERPREP2', 'ITERNEXT'):
                out.update((target(op, i, args[1]), i + 1))
            elif op == 'RETURN':
                out.add(i + 1)
        return {x for x in out if 0 <= x < n}

    def run(self):
        n = len(self.code)
        leaders = self.leaders()
        states = {0: self.entry()}
        work = [0]
        while work:
            i = work.pop()
            st = states[i]
            while True:
                succ = self.step(i, st)
                if len(succ) == 1 and succ[0][0] not in leaders:
                    i, st = succ[0]
                    if i >= n:
                        self.fail(n - 1, 'runs past the end of the code')
                    continue
                for j, s2 in succ:
                    if not 0 <= j < n:
                        self.fail(i, 'runs past the end of the code')
                    old = states.get(j)
                    new = s2 if old is None else self.merge(j, old, s2)
                    if new != old:
                        states[j] = new
                        work.append(j)
                break
        self.stored = len(states)

    def merge(self, j, a, b):
        if a[1] != b[1]:
            self.fail(j, 'paths meet here with different open results')
        if a[3] != b[3]:
            self.fail(j, 'paths meet here inside different for … in loops')
        regs = tuple(x | y for x, y in zip(a[0], b[0]))
        return (regs, a[1], a[2] & b[2], a[3], a[4] | b[4])

    def step(self, i, st):
        ins = self.code[i]
        op = ins[0]
        regs = list(st[0])
        open_, prepared, records, held = st[1], set(st[2]), list(st[3]), set(st[4])

        def rd(r, allow=VALUES):
            bad = regs[r] & ~allow
            if bad:
                what = WHAT[bad & -bad]
                if allow in NEEDS:
                    self.fail(i, f'R{r} must hold {NEEDS[allow]} here, but may hold {what}')
                self.fail(i, f'reads R{r}, which may be {what}')
            if allow & VALUE and regs[r] & (LIST | DICT):
                regs[r] = regs[r] & ~(LIST | DICT) | VALUE      # read as a value: no longer this register's alone

        def wr(r, tags=VALUE, rs=None):
            rs = regs if rs is None else rs
            if r in held and tags & INTERNAL:
                self.fail(i, f'writes {WHAT[tags & INTERNAL & -(tags & INTERNAL)]} into R{r}, which a closure holds open')
            for x in records:                   # a live loop's R(A)..R(A+2): only its ITERNEXT moves R(A+1)
                if x <= r <= x + 2 and not (op == 'ITERNEXT' and x == records[-1] and r == x + 1):
                    self.fail(i, f'writes R{r}, which holds the state of a live for … in loop')
            rs[r] = tags
            for b in (r, r - 1):
                prepared.discard(b)

        def take_open(start):
            """A consumer of open results: start .. (open start - 1) are fixed, the rest is the open range."""
            if open_ is None:
                self.fail(i, 'uses open results that no call made')
            if open_ < start:
                self.fail(i, 'the open results start below this instruction’s range')
            for r in range(start, open_):
                rd(r, NOSELF | VALUES if (op == 'CALLM' and r == ins[1] + 1) else VALUES)

        def code_ran():
            """A callee may have written any register a closure holds open (any value, or left it as it was)."""
            for r in held:
                regs[r] = VALUE | (regs[r] & (UNSET | UNINIT))
            for b in list(prepared):
                if b in held or b + 1 in held:
                    prepared.discard(b)

        def after_call(a, c):
            clash = sorted(r for r in held if r >= a)
            if clash:
                self.fail(i, f'the callee’s window would cover R{clash[0]}, which a closure holds open; CLOSE it first')
            code_ran()
            if c:
                for r in range(a, a + c - 1):
                    wr(r)
                for r in range(a + c - 1, self.nregs):
                    wr(r, LEFTOVER)
                return None
            for r in range(a, self.nregs):
                wr(r, LEFTOVER)
            return a

        def state(rs=None, recs=None):
            return (tuple(regs if rs is None else rs), out_open, frozenset(prepared),
                    tuple(records if recs is None else recs), frozenset(held))

        consumer = (op in ('CALL', 'CALLM', 'RETURN') and ins[2] == 0) or (op == 'SETLIST' and ins[2] == 0)
        if open_ is not None and not consumer:
            self.fail(i, 'the open results of the call before are not used here')
        nxt = i + 1
        out_open = None
        a = ins[1] if len(ins) > 1 else None
        if op == 'MOVE':
            rd(ins[2], VALUES | UNINIT)
            wr(a, regs[ins[2]])
        elif op == 'LOADK':
            wr(a, STR if isinstance(self.p.consts[ins[2]], str) else VALUE)
        elif op in ('LOADBOOL', 'GETUPVAL', 'GETMOD', 'GETIMPORT', 'GETBUILTIN'):
            wr(a)
        elif op == 'NEWLIST':
            wr(a, LIST)
        elif op == 'NEWDICT':
            wr(a, DICT)
        elif op == 'LOADNIL':
            for r in range(a, a + ins[2]):
                wr(r)
        elif op == 'LOADUNINIT':
            wr(a, UNINIT)
        elif op == 'SETUPVAL':
            if ins[2] in self.classy:
                self.fail(i, 'writes the defined-class upvalue, which is read-only')
            rd(a)
        elif op == 'SETMOD':
            rd(a)
        elif op == 'CHKINIT':
            rd(a, VALUES | UNINIT)
            wr(a, regs[a] & VALUES or VALUE)
        elif op in ('ADD', 'SUB', 'MUL', 'DIV', 'IDIV', 'MOD', 'EQ', 'LT', 'LE', 'GETINDEX'):
            rd(ins[2]), rd(ins[3])
            wr(a)
        elif op in ('UNM', 'NOT', 'GETFIELD', 'GETSLOT') or op in KOPS:
            rd(ins[2])
            wr(a)
        elif op == 'TOSTR':
            rd(ins[2])
            code_ran()                          # an object's toStr method runs
            wr(a, STR)
        elif op == 'CONCAT':
            for r in range(ins[2], ins[2] + ins[3]):
                rd(r, STR)
            wr(a, STR)
        elif op == 'JMP':
            return [(target(op, i, ins[1]), state())]
        elif op in ('TEST', 'TESTNIL'):
            rd(a)
            s = state()
            return [(nxt, s), (nxt + 1, s)]
        elif op == 'TESTSET':
            rd(ins[2])
            skip = state()
            wr(a, regs[ins[2]])
            return [(nxt, state()), (nxt + 1, skip)]
        elif op == 'CLOSE':
            held = {r for r in held if r < a}
        # loops: each way out gets only what the VM writes on that way (FORPREP etc. in vm.py)
        elif op == 'FORPREP':
            for r in range(a, a + 3):
                rd(r)
            wr(a, FORCUR), wr(a + 1, FORSTOP), wr(a + 2, FORSTEP)     # checked numbers on both ways, each
            #                                                           its own kind (like a for … in)
            out = state()
            wr(a + 3)                           # the visible variable: only into the body
            return [(nxt, state()), (target(op, i, ins[2]), out)]
        elif op == 'FORLOOP':
            rd(a, FORCUR), rd(a + 1, FORSTOP), rd(a + 2, FORSTEP)
            wr(a, FORCUR)                       # the counter, on both ways
            out = state()
            wr(a + 3)
            return [(target(op, i, ins[2]), state()), (nxt, out)]
        elif op in ('ITERPREP1', 'ITERPREP2'):
            rd(a)
            wr(a, ITERTARGET), wr(a + 1, ITERPOS), wr(a + 2, ITERSTATE)   # one triple, each its own kind
            records.append(a)                   # the record is pushed on both ways; ITEREND pops it
            out = state()
            wr(a + 3), wr(a + 4)
            return [(nxt, state()), (target(op, i, ins[2]), out)]
        elif op == 'ITERNEXT':
            if not records or records[-1] != a:
                self.fail(i, 'not inside its own for … in loop')
            rd(a, ITERTARGET), rd(a + 1, ITERPOS), rd(a + 2, ITERSTATE)
            out = state()                       # no next turn: nothing written
            wr(a + 1, ITERPOS), wr(a + 3), wr(a + 4)
            return [(target(op, i, ins[2]), state()), (nxt, out)]
        elif op == 'ITEREND':
            if not records or records[-1] != a:
                self.fail(i, 'ends a for … in loop that is not the innermost live one')
            records.pop()
        elif op == 'SETLIST':
            rd(a, LIST)
            if ins[2]:
                for r in range(a + 1, a + 1 + ins[2]):
                    rd(r)
            else:
                take_open(a + 1)
        elif op == 'DICTADD':
            rd(a, DICT), rd(ins[3])
            if not ins[4]:
                rd(ins[2])
        elif op == 'LOCK':
            rd(a, LIST | DICT)
            regs[a] = VALUE                     # locked: SETLIST and DICTADD may not take it any more
        elif op == 'CHKCONST':
            rd(a)
        elif op == 'CLOSURE':
            self.captures(i, regs, held, self.p.protos[ins[2]])
            wr(a)
        elif op == 'CLASS':
            desc = self.p.classes[ins[2]]
            if desc.has_parent:
                rd(a + 1)
            for _, pi in list(desc.methods) + [(None, pi) for pi in desc.default_protos]:
                self.captures(i, regs, held, self.p.protos[pi])
            wr(a)
        elif op == 'SETINDEX':
            rd(a), rd(ins[2]), rd(ins[3])
        elif op in ('SETFIELD', 'SETSLOT'):
            rd(a), rd(ins[3])
        elif op == 'CALL':
            if ins[2]:
                for r in range(a, a + ins[2]):
                    rd(r)
            else:
                take_open(a + 1)
                rd(a)
            out_open = after_call(a, ins[3])
        elif op == 'CALLM':
            if a not in prepared:
                self.fail(i, 'no GETMETHOD, GETCOLON or GETSUPER for this A on every path')
            rd(a, VALUES | COLONFN | METHODFN)
            if ins[2]:
                for r in range(a + 1, a + ins[2]):
                    rd(r, NOSELF | VALUES if r == a + 1 else VALUES)
            else:
                rd(a + 1, NOSELF | VALUES)
                take_open(a + 2)
            prepared.discard(a)
            out_open = after_call(a, ins[3])
        elif op == 'GETMETHOD':
            rd(ins[2])
            wr(a, METHODFN), wr(a + 1, VALUE | NOSELF)     # R(A) for CALLM only: a host method needs its self
            prepared.add(a)
        elif op == 'GETCOLON':
            rd(ins[2])
            recv = regs[ins[2]]
            wr(a, COLONFN), wr(a + 1, recv)
            prepared.add(a)
        elif op == 'GETSUPER':
            rd(a), rd(a + 1)
            wr(a, METHODFN)
            prepared.add(a)
        elif op == 'RETURN':
            if ins[2]:
                for r in range(a, a + ins[2] - 1):
                    rd(r)
            else:
                take_open(a)
            return []
        else:
            self.fail(i, 'no path rule')
        return [(nxt, state())]

    def captures(self, i, regs, held, child):
        """A closure takes the register itself (a cell), not its value: a hoisted local function may capture a
        let declared further down (still nil), but never a marker or a call's leftovers. The register stays
        held open until CLOSE (or RETURN)."""
        for kind, k, _ in child.upvals:
            if kind == 'reg':
                bad = regs[k] & ~(VALUES | UNINIT | UNSET)
                if bad:
                    self.fail(i, f'captures R{k}, which may be {WHAT[bad & -bad]}')
                if regs[k] & (LIST | DICT):
                    regs[k] = regs[k] & ~(LIST | DICT) | VALUE  # (the closure can reach it: see rd)
                held.add(k)


def class_upvalues(proto, parent_classy):
    """The upvalues that hold the defined class: kind 'class', or a parent's such upvalue passed down."""
    return {k for k, (kind, idx, _) in enumerate(proto.upvals)
            if kind == 'class' or (kind == 'up' and idx in parent_classy)}


STATS = {'functions': 0, 'instructions': 0, 'stored states': 0, 'register slots kept': 0, 'largest': (0, 0, 0),
         'most kept': (0, 0)}


def verify(proto, parent=None, parent_classy=frozenset()):
    where = f'{proto.module.file} {proto.display}'
    check_header(proto, where, parent)
    check_shape(proto, where)
    for child in proto.protos:             # upvalue descriptions first: the path pass reads them (captures)
        check_header(child, f'{child.module.file} {child.display}', proto)
    classy = class_upvalues(proto, parent_classy)
    flow = Flow(proto, where, classy)
    flow.run()
    STATS['functions'] += 1
    STATS['instructions'] += len(proto.code)
    STATS['stored states'] += flow.stored
    STATS['register slots kept'] += flow.stored * proto.nregs
    if flow.stored * proto.nregs > STATS['most kept'][0] * STATS['most kept'][1]:
        STATS['most kept'] = (flow.stored, proto.nregs)
    if len(proto.code) * proto.nregs > STATS['largest'][0] * STATS['largest'][1]:
        STATS['largest'] = (len(proto.code), proto.nregs, flow.stored)
    for child in proto.protos:
        verify(child, proto, classy)
