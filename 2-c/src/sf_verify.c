/* The verifier (바이트코드.md 6장), a port of 1-bytecode/sofiavm/verify.py: the same checks in the same
   order and the same path walk (work list order included), so both refuse a file with the same message.

   1. Shape: operands in range, jumps inside the code, loop instruction pairs, a final RETURN, prototype
      headers, upvalue descriptions in the parent's context, class descriptions.
   2. Paths: a data-flow pass. For every register it tracks what it may hold (kind bits below), plus the
      open results of the last call, the call preparations waiting for CALLM, the live for … in records and
      the registers a closure may hold open. States are kept only at block leaders (jump targets and the
      instructions after a branch), so the memory is (leaders) x (registers). */
#include "sf_core.h"
#include "sf_opcodes.h"

#define MAX_REGS 250
#define DAMAGED  "bytecode file is damaged: "

/* what a register may hold (verify.py's bits). LIST and DICT mean a literal that only this register
   holds: LOCK and every ordinary read end it (rd), so SETLIST and DICTADD never reach a list that is
   locked or being looped over. */
enum {
    UNSET = 1, VALUE = 2, UNINIT = 4, NOSELF = 8, LEFTOVER = 16,
    STR = 32, LIST = 64, DICT = 128, FORCUR = 256, ITERSTATE = 512, COLONFN = 1024,
    ITERTARGET = 2048, ITERPOS = 4096,          /* R(A) and R(A+1) of a for … in; ITERSTATE is R(A+2) */
    METHODFN = 8192,                            /* what GETMETHOD or GETSUPER found: a host method too */
    FORSTOP = 16384, FORSTEP = 32768            /* R(A+1) and R(A+2) of a numeric for; FORCUR is R(A) */
};
#define VALUES   (VALUE | STR | LIST | DICT)
#define INTERNAL (FORCUR | FORSTOP | FORSTEP | ITERSTATE | ITERTARGET | ITERPOS | NOSELF | COLONFN | LEFTOVER \
                  | METHODFN)                   /* never held open */

static const char *what(unsigned bits) {        /* the lowest bit's name */
    switch (bits & (0u - bits)) {
    case UNSET: return "unset";
    case VALUE: return "any value";
    case UNINIT: return "the 'declared later' marker";
    case NOSELF: return "the 'no self' marker";
    case LEFTOVER: return "left over from a call";
    case STR: return "a string";
    case LIST: return "a list literal";
    case DICT: return "a dict literal";
    case FORCUR: return "the counter of a numeric for";
    case FORSTOP: return "the limit of a numeric for";
    case FORSTEP: return "the step of a numeric for";
    case ITERSTATE: return "the hidden state of a for \xE2\x80\xA6 in";
    case ITERTARGET: return "the value a for \xE2\x80\xA6 in goes over";
    case ITERPOS: return "the position of a for \xE2\x80\xA6 in";
    case METHODFN: return "the method GETMETHOD or GETSUPER found";
    default: return "GETCOLON's function";
    }
}

static const char *needs(unsigned allow) {
    switch (allow) {
    case STR: return "a string";
    case LIST: return "a list literal";
    case DICT: return "a dict literal";
    case LIST | DICT: return "a list or dict literal";
    case FORCUR: return "the counter of a numeric for";
    case FORSTOP: return "the limit of a numeric for";
    case FORSTEP: return "the step of a numeric for";
    case ITERSTATE: return "the hidden state of a for \xE2\x80\xA6 in";
    case ITERTARGET: return "the value a for \xE2\x80\xA6 in goes over";
    case ITERPOS: return "the position of a for \xE2\x80\xA6 in";
    default: return NULL;
    }
}

#define BIT(s, r) (((s)[(r) >> 5] >> ((r) & 31)) & 1u)
#define SET(s, r) ((s)[(r) >> 5] |= 1u << ((r) & 31))
#define CLR(s, r) ((s)[(r) >> 5] &= ~(1u << ((r) & 31)))

typedef struct St {             /* one path state */
    int32_t open;               /* first register of the open results; -1: none */
    int32_t rec;                /* the live for … in records: a node in V.recs; -1: none */
    uint32_t prep[8];           /* call preparations waiting for their CALLM (registers) */
    uint32_t held[8];           /* registers a closure may hold open */
    uint16_t regs[256];         /* stored states keep only the first nregs */
} St;

typedef struct Rec {            /* records form a tree: a stack is its top node */
    int32_t parent;
    uint8_t a;
} Rec;

typedef struct Todo {           /* a prototype waiting for its turn (the tree walk) */
    sf_Proto *p, *parent;
    uint32_t classy[8];         /* the parent's upvalues holding the defined class */
} Todo;

typedef struct V {              /* lives in sf_verify's frame, outside the protection point */
    sf_State *S;
    sf_Proto *p;
    uint32_t n, nregs;
    uint32_t classy[8];         /* upvalues holding the defined class: read-only */
    uint8_t *leader;            /* n */
    int32_t *slot;              /* n: stored state number, -1: none */
    uint8_t *arena;             /* the stored states, stride bytes each, only for blocks reached */
    size_t stride;
    uint32_t nstored, capstored;
    int32_t *work;
    uint32_t nwork, capwork;
    Rec *recs;
    uint32_t nrecs, caprecs;
    uint8_t *made;              /* nprotos: made by CLASS */
    Todo *todo;                 /* the prototypes still to verify (no C recursion over the tree) */
    uint32_t ntodo, captodo;
    int op;                     /* the instruction step() is at (wr: ITERNEXT may move its position) */
} V;

static void vfree(V *v) {
    sf_State *S = v->S;
    if (v->leader != NULL)
        sf_free(S, v->leader, v->n);
    if (v->slot != NULL)
        sf_free(S, v->slot, (size_t)v->n * sizeof(int32_t));
    if (v->arena != NULL)
        sf_free(S, v->arena, (size_t)v->capstored * v->stride);
    if (v->work != NULL)
        sf_free(S, v->work, (size_t)v->capwork * sizeof(int32_t));
    if (v->recs != NULL)
        sf_free(S, v->recs, (size_t)v->caprecs * sizeof(Rec));
    if (v->made != NULL)
        sf_free(S, v->made, v->p->nprotos);
    v->capstored = v->capwork = v->caprecs = 0;
    v->leader = NULL;
    v->slot = NULL;
    v->arena = NULL;
    v->work = NULL;
    v->recs = NULL;
    v->made = NULL;
}

static void *grow(sf_State *S, void *p, uint32_t *cap, uint64_t want, size_t size) {
    uint32_t c = sf_growcap(S, *cap, want, 16, size);
    p = sf_realloc(S, p, (size_t)*cap * size, (size_t)c * size);
    *cap = c;
    return p;
}

static size_t vbytes(const V *v) {              /* what the verifier holds now (6.5, 8.2) */
    return (size_t)v->n * (1 + sizeof(int32_t)) + (size_t)v->capstored * v->stride
         + (size_t)v->capwork * sizeof(int32_t) + (size_t)v->caprecs * sizeof(Rec)
         + (size_t)v->captodo * sizeof(Todo);
}

/* ---------------------------------------------------------------- messages */

static void hfail(sf_State *S, const sf_Proto *p, const char *fmt, ...) {    /* '{where}: msg' */
    va_list ap;
    sf_Str *tail;
    va_start(ap, fmt);
    tail = sf_vfmt(S, fmt, ap);
    va_end(ap);
    sf_pushtemp(S, sf_vstr(tail));
    sf_throw(S, sf_fmt(S, DAMAGED "%S %S: %S", p->module->file, p->display, tail));
}

static void fail(V *v, int64_t i, const char *fmt, ...) {                    /* '{where} #{i+1} OP: msg' */
    sf_State *S = v->S;
    va_list ap;
    sf_Str *tail;
    sf_Ins ins;
    va_start(ap, fmt);
    tail = sf_vfmt(S, fmt, ap);
    va_end(ap);
    sf_pushtemp(S, sf_vstr(tail));
    sf_decode(v->p->code[i], &ins);
    sf_throw(S, sf_fmt(S, DAMAGED "%S %S #%I %s: %S", v->p->module->file, v->p->display, i + 1,
                       sf_opinfo[ins.op].name, tail));
}

static int64_t target(int op, int64_t i, int64_t x) {   /* the instruction a jump at i goes to */
    return (op == SF_OP_FORLOOP || op == SF_OP_ITERNEXT) ? i + 1 - x : i + 1 + x;
}

static int opat(const V *v, int64_t i, sf_Ins *ins) {
    sf_decode(v->p->code[i], ins);
    return ins->op;
}

/* ---------------------------------------------------------------- part 1: shape */

static void check_header(sf_State *S, sf_Proto *p, sf_Proto *parent) {
    int is_method = (p->flags & SF_PMETHOD) != 0, hidden = (p->flags & SF_PHIDDEN) != 0;
    int rest = (p->flags & SF_PREST) != 0;
    uint32_t k;
    if (parent == NULL && (is_method || hidden || p->nparams || rest || p->nupvals))
        hfail(S, p, "a module body takes no parameters, self or upvalues");
    if (p->nregs > MAX_REGS)
        hfail(S, p, "%u registers (limit %d)", (unsigned)p->nregs, MAX_REGS);
    if (p->nparams + rest > p->nregs)
        hfail(S, p, "parameters do not fit in %u registers", (unsigned)p->nregs);
    if (hidden && (is_method || p->nparams != 1 || rest || (p->nupvals && p->upvals[0].kind == SF_UPCLASS)))
        hfail(S, p, "a field-default function takes exactly self");
    if (is_method && p->nparams < 1)
        hfail(S, p, "a method without self");
    if (p->nupvals > 256)
        hfail(S, p, "%u upvalues (B holds 0..255)", p->nupvals);
    for (k = 0; k < p->nupvals; k++) {
        const sf_UpDesc *u = &p->upvals[k];
        if (u->kind == SF_UPCLASS) {
            if (!(k == 0 && is_method))
                hfail(S, p, "defined-class upvalue outside a method");
        } else if (parent == NULL)
            hfail(S, p, "a module body cannot have upvalues");
        else if (u->kind == SF_UPREG && u->idx >= parent->nregs)
            hfail(S, p, "upvalue %u names register %u outside the parent (%u)", k, (unsigned)u->idx,
                  (unsigned)parent->nregs);
        else if (u->kind == SF_UPUP && u->idx >= parent->nupvals)
            hfail(S, p, "upvalue %u names parent upvalue %u out of range", k, (unsigned)u->idx);
    }
    if (is_method && parent != NULL && (p->nupvals == 0 || p->upvals[0].kind != SF_UPCLASS))
        hfail(S, p, "a method needs the defined-class upvalue first");
}

static int isstr(sf_Value v) {
    return sf_istag(v, SF_TSTR);
}

static void chkreg(V *v, uint32_t i, int64_t r) {
    if (!(r >= 0 && r < v->nregs))
        fail(v, i, "register %I outside the window (%u)", r, v->nregs);
}

static void chkrange(V *v, uint32_t i, int64_t from, int64_t to) {     /* registers from .. to-1 */
    int64_t r;
    for (r = from; r < to; r++)
        chkreg(v, i, r);
}

static void check_registers(V *v, uint32_t i, const sf_Ins *ins) {
    /* every register an instruction names, in verify.py's order (fixed windows only) */
    int op = ins->op;
    const char *kinds = sf_opinfo[op].kinds;
    int64_t a = ins->v[0];
    int j;
    if (op == SF_OP_RETURN) {                   /* A names registers only when values are returned */
        if (ins->v[1])
            chkrange(v, i, a, a + (ins->v[1] - 1 > 0 ? ins->v[1] - 1 : 0));
        else
            chkreg(v, i, a);
        return;
    }
    for (j = 0; kinds[j]; j++)
        if (kinds[j] == 'r')
            chkreg(v, i, ins->v[j]);
    if (op == SF_OP_DICTADD && !ins->v[3])
        chkreg(v, i, ins->v[1]);
    switch (op) {
    case SF_OP_CALL:
    case SF_OP_CALLM: {
        int64_t b = ins->v[1], c = ins->v[2], minb = op == SF_OP_CALLM ? 2 : 1;
        chkrange(v, i, a, a + (b > minb ? b : minb));
        chkrange(v, i, a, a + (c - 1 > 0 ? c - 1 : 0));
        break;
    }
    case SF_OP_GETMETHOD:
    case SF_OP_GETCOLON:
    case SF_OP_GETSUPER:
        chkrange(v, i, a, a + 2);
        break;
    case SF_OP_FORPREP:
    case SF_OP_FORLOOP:
        chkrange(v, i, a, a + 4);
        break;
    case SF_OP_ITERPREP1:
    case SF_OP_ITERPREP2:
    case SF_OP_ITERNEXT:
        chkrange(v, i, a, a + 5);
        break;
    case SF_OP_CONCAT:
        chkrange(v, i, ins->v[1], ins->v[1] + ins->v[2]);
        break;
    case SF_OP_SETLIST:
        chkrange(v, i, a, a + ins->v[1] + 1);
        break;
    case SF_OP_LOADNIL:
        chkrange(v, i, a, a + ins->v[1]);
        break;
    case SF_OP_CLASS:
        if (v->p->classes[ins->v[1]].has_parent)
            chkreg(v, i, a + 1);
        break;
    default:
        break;
    }
}

static void check_shape(V *v) {
    sf_State *S = v->S;
    sf_Proto *p = v->p;
    sf_Module *m = p->module;
    uint32_t n = p->ncode, i, k, j;
    sf_Ins ins, other;
    if (n == 0 || opat(v, n - 1, &ins) != SF_OP_RETURN)     /* (sf_load refuses empty code first) */
        hfail(S, p, "does not end with RETURN");
    if (p->nprotos > 0) {
        v->made = (uint8_t *)sf_realloc(S, NULL, 0, p->nprotos);
        memset(v->made, 0, p->nprotos);
        for (k = 0; k < p->nclasses; k++) {
            const sf_ClassDesc *c = &p->classes[k];
            for (j = 0; j < c->nmethods; j++)
                if (c->methods[j].n < p->nprotos)
                    v->made[c->methods[j].n] = 1;
            for (j = 0; j < c->ndefaults; j++)
                if (c->defaults[j] < p->nprotos)
                    v->made[c->defaults[j]] = 1;
        }
    }
    for (i = 0; i < n; i++) {
        const char *kinds;
        int op = opat(v, i, &ins);
        int64_t a = ins.v[0];
        kinds = sf_opinfo[op].kinds;
        for (j = 0; kinds[j]; j++) {
            int64_t x = ins.v[j], lim;
            char kind[2] = {kinds[j], 0};
            switch (kinds[j]) {
            case 'k': lim = p->nconsts; break;
            case 'u': lim = p->nupvals; break;
            case 'f': lim = p->nfields; break;
            case 'p': lim = p->nprotos; break;
            case 'c': lim = p->nclasses; break;
            case 'm': lim = m->nslots; break;
            case 'i': lim = m->nimports; break;
            case 's': lim = m->nsymbols; break;
            default: lim = -1; break;
            }
            if (lim >= 0 && !(x >= 0 && x < lim))
                fail(v, i, "%s operand %I out of range (%I)", kind, x, lim);
            if (kinds[j] == 'j') {
                int64_t t = target(op, i, x);
                if (!(t >= 0 && t < n))
                    fail(v, i, "jump to %I outside the code", t + 1);
            }
        }
        if (op == SF_OP_GETCOLON && !(ins.v[2] < SF_NCOLON))
            fail(v, i, "colon function number out of range");
        if (op == SF_OP_DICTADD && ins.v[3] && !(ins.v[1] < p->nconsts))
            fail(v, i, "constant key out of range");
        if (op == SF_OP_DICTADD && ins.v[3] && !isstr(p->consts[ins.v[1]]))
            fail(v, i, "constant key is not a string");
        if (op == SF_OP_GETSUPER && !isstr(p->consts[ins.v[1]]))
            fail(v, i, "method name is not a string constant");
        if (op >= SF_OP_ADDK && op <= SF_OP_LEK && !sf_isnum(p->consts[ins.v[2]]))
            fail(v, i, "constant operand is not a number");    /* the VM reads K(C) as a number without looking */
        if ((op == SF_OP_LOADBOOL || op == SF_OP_EQ || op == SF_OP_LT || op == SF_OP_LE || op == SF_OP_TEST
             || op == SF_OP_TESTSET || op == SF_OP_TESTNIL) && ins.v[ins.n - 1] > 1)
            fail(v, i, "flag operand is not 0 or 1");
        if (op == SF_OP_CALLM && ins.v[1] == 1)
            fail(v, i, "B is 1 (it is 0, or 2 and the number of arguments: the receiver is counted)");
        check_registers(v, i, &ins);
        if (op == SF_OP_CHKINIT || op == SF_OP_LOCK || op == SF_OP_CHKCONST) {
            const sf_Diag *d = sf_finddiag(p, i);
            if (d == NULL || d->name == NULL)
                fail(v, i, "needs a diagnostic record with the declared name (5.5)");
        }
        if ((op == SF_OP_TEST || op == SF_OP_TESTSET || op == SF_OP_TESTNIL)
            && !(i + 1 < n && opat(v, i + 1, &other) == SF_OP_JMP))
            fail(v, i, "the instruction it may skip is not a JMP");
        if (op == SF_OP_CLOSURE
            && (v->made[ins.v[1]] || (p->protos[ins.v[1]]->flags & (SF_PMETHOD | SF_PHIDDEN))))
            fail(v, i, "a method or field-default function made outside CLASS");
        if (op == SF_OP_ITERPREP1 || op == SF_OP_ITERPREP2) {
            int64_t t = target(op, i, ins.v[1]);
            if (!(t < n && opat(v, t, &other) == SF_OP_ITEREND && other.v[0] == a))
                fail(v, i, "exit is not ITEREND of the same A");
            if (opat(v, t - 1, &other) != SF_OP_ITERNEXT || other.v[0] != a
                || target(SF_OP_ITERNEXT, t - 1, other.v[1]) != i + 1)
                fail(v, i, "the ITERNEXT before the exit does not go back to this loop body");
        }
        if (op == SF_OP_FORPREP) {
            int64_t t = target(op, i, ins.v[1]);
            if (opat(v, t - 1, &other) != SF_OP_FORLOOP || other.v[0] != a
                || target(SF_OP_FORLOOP, t - 1, other.v[1]) != i + 1)
                fail(v, i, "the FORLOOP before the exit does not go back to this loop body");
        }
        if (op == SF_OP_FORLOOP || op == SF_OP_ITERNEXT) {
            int64_t body = target(op, i, ins.v[1]);
            int ok = 0;
            if (body > 0) {
                int pop = opat(v, body - 1, &other);
                int want = op == SF_OP_FORLOOP ? pop == SF_OP_FORPREP
                                               : (pop == SF_OP_ITERPREP1 || pop == SF_OP_ITERPREP2);
                ok = want && other.v[0] == a && target(pop, body - 1, other.v[1]) == i + 1;
            }
            if (!ok)
                fail(v, i, "does not go back to the body of its own loop");
        }
    }
    for (k = 0; k < p->nclasses; k++) {
        const sf_ClassDesc *c = &p->classes[k];
        sf_Dict *names;
        for (j = 0; j < c->nmethods; j++)
            if (c->methods[j].n >= p->nprotos)
                hfail(S, p, "class %S names prototype %u out of range", c->name, c->methods[j].n);
        for (j = 0; j < c->ndefaults; j++)
            if (c->defaults[j] >= p->nprotos)
                hfail(S, p, "class %S names prototype %u out of range", c->name, c->defaults[j]);
        for (j = 0; j < c->nmethods; j++)
            if (!(p->protos[c->methods[j].n]->flags & SF_PMETHOD))
                hfail(S, p, "class %S method %u is not a method prototype", c->name, c->methods[j].n);
        for (j = 0; j < c->ndefaults; j++)
            if (!(p->protos[c->defaults[j]]->flags & SF_PHIDDEN))
                hfail(S, p, "class %S default function %u is not a field-default function", c->name,
                      c->defaults[j]);
        names = sf_newdict(S, 0);
        sf_pushtemp(S, sf_vdict(names));
        for (j = 0; j < c->nfields + c->nmethods; j++) {
            sf_Str *name = j < c->nfields ? c->fields[j].name : c->methods[j - c->nfields].name;
            if (sf_dictget(names, name) != NULL)
                hfail(S, p, "class %S repeats a member", c->name);
            sf_dictset(S, names, name, SF_TRUE);
        }
        sf_poptemp(S, 1);
    }
    if (v->made != NULL) {
        sf_free(S, v->made, p->nprotos);
        v->made = NULL;
    }
}

/* ---------------------------------------------------------------- part 2: paths */

static void rd(V *v, uint32_t i, St *st, int64_t r, unsigned allow) {
    unsigned bad = st->regs[r] & ~allow;
    if (bad) {
        const char *nd = needs(allow);
        if (nd != NULL)
            fail(v, i, "R%I must hold %s here, but may hold %s", r, nd, what(bad));
        fail(v, i, "reads R%I, which may be %s", r, what(bad));
    }
    if ((allow & VALUE) && (st->regs[r] & (LIST | DICT)))   /* read as a value: no longer this register's alone */
        st->regs[r] = (uint16_t)((st->regs[r] & ~(unsigned)(LIST | DICT)) | VALUE);
}

static void wr(V *v, uint32_t i, St *st, int64_t r, unsigned tags) {
    int32_t k;
    if (BIT(st->held, r) && (tags & INTERNAL))
        fail(v, i, "writes %s into R%I, which a closure holds open", what(tags & INTERNAL), r);
    for (k = st->rec; k >= 0; k = v->recs[k].parent) {     /* a live loop's R(A)..R(A+2) (6.2) */
        int64_t x = v->recs[k].a;
        if (x <= r && r <= x + 2 && !(v->op == SF_OP_ITERNEXT && k == st->rec && r == x + 1))
            fail(v, i, "writes R%I, which holds the state of a live for \xE2\x80\xA6 in loop", r);
    }
    st->regs[r] = (uint16_t)tags;
    CLR(st->prep, r);
    if (r > 0)
        CLR(st->prep, r - 1);
}

static void take_open(V *v, uint32_t i, St *st, int32_t open, const sf_Ins *ins, int64_t start) {
    /* a consumer of open results: start .. open-1 are fixed, the rest is the open range */
    int64_t r;
    if (open < 0)
        fail(v, i, "uses open results that no call made");
    if (open < start)
        fail(v, i, "the open results start below this instruction\xE2\x80\x99s range");
    for (r = start; r < open; r++)
        rd(v, i, st, r, (ins->op == SF_OP_CALLM && r == ins->v[0] + 1) ? (NOSELF | VALUES) : VALUES);
}

static void code_ran(St *st) {
    /* a callee may have written any register a closure holds open (any value, or left it as it was) */
    int r;
    for (r = 0; r < 256; r++)
        if (BIT(st->held, r))
            st->regs[r] = (uint16_t)(VALUE | (st->regs[r] & (UNSET | UNINIT)));
    for (r = 0; r < 256; r++)
        if (BIT(st->prep, r) && (BIT(st->held, r) || (r + 1 < 256 && BIT(st->held, r + 1))))
            CLR(st->prep, r);
}

static int32_t after_call(V *v, uint32_t i, St *st, int64_t a, int64_t c) {
    int64_t r;
    for (r = a; r < 256; r++)
        if (BIT(st->held, r))
            fail(v, i, "the callee\xE2\x80\x99s window would cover R%I, which a closure holds open; CLOSE it first", r);
    code_ran(st);
    if (c) {
        for (r = a; r < a + c - 1; r++)
            wr(v, i, st, r, VALUE);
        for (r = a + c - 1; r < v->nregs; r++)
            wr(v, i, st, r, LEFTOVER);
        return -1;
    }
    for (r = a; r < v->nregs; r++)
        wr(v, i, st, r, LEFTOVER);
    return (int32_t)a;
}

static void captures(V *v, uint32_t i, St *st, const sf_Proto *child) {
    /* a closure takes the register itself (a cell): a hoisted local function may capture a let declared
       further down (still nil), never a marker or a call's leftovers. Held open until CLOSE or RETURN. */
    uint32_t k;
    for (k = 0; k < child->nupvals; k++)
        if (child->upvals[k].kind == SF_UPREG) {
            unsigned r = child->upvals[k].idx;
            unsigned bad = st->regs[r] & ~(unsigned)(VALUES | UNINIT | UNSET);
            if (bad)
                fail(v, i, "captures R%u, which may be %s", r, what(bad));
            if (st->regs[r] & (LIST | DICT))    /* (the closure can reach it: see rd) */
                st->regs[r] = (uint16_t)((st->regs[r] & ~(unsigned)(LIST | DICT)) | VALUE);
            SET(st->held, r);
        }
}

static int32_t newrec(V *v, int32_t parent, int64_t a) {
    if (v->nrecs == v->caprecs)
        v->recs = (Rec *)grow(v->S, v->recs, &v->caprecs, (uint64_t)v->nrecs + 1, sizeof(Rec));
    v->recs[v->nrecs].parent = parent;
    v->recs[v->nrecs].a = (uint8_t)a;
    return (int32_t)v->nrecs++;
}

static int receq(const V *v, int32_t x, int32_t y) {
    while (x != y) {
        if (x < 0 || y < 0 || v->recs[x].a != v->recs[y].a)
            return 0;
        x = v->recs[x].parent;
        y = v->recs[y].parent;
    }
    return 1;
}

/* One instruction. Successor 0 is *cur (changed in place) going to *t0; successor 1 is *alt going to *t1. */
static int step(V *v, uint32_t i, St *cur, St *alt, int64_t *t0, int64_t *t1) {
    sf_Proto *p = v->p;
    sf_Ins ins;
    int op = opat(v, i, &ins);
    int64_t a = ins.v[0], b = ins.v[1], c = ins.v[2], r;
    int32_t open = cur->open;
    v->op = op;
    int consumer = ((op == SF_OP_CALL || op == SF_OP_CALLM || op == SF_OP_RETURN) && b == 0)
                || (op == SF_OP_SETLIST && b == 0);
    if (open >= 0 && !consumer)
        fail(v, i, "the open results of the call before are not used here");
    cur->open = -1;
    *t0 = i + 1;
    switch (op) {
    case SF_OP_MOVE:
        rd(v, i, cur, b, VALUES | UNINIT);
        wr(v, i, cur, a, cur->regs[b]);
        break;
    case SF_OP_LOADK:
        wr(v, i, cur, a, isstr(p->consts[b]) ? STR : VALUE);
        break;
    case SF_OP_LOADBOOL: case SF_OP_GETUPVAL: case SF_OP_GETMOD: case SF_OP_GETIMPORT: case SF_OP_GETBUILTIN:
        wr(v, i, cur, a, VALUE);
        break;
    case SF_OP_NEWLIST:
        wr(v, i, cur, a, LIST);
        break;
    case SF_OP_NEWDICT:
        wr(v, i, cur, a, DICT);
        break;
    case SF_OP_LOADNIL:
        for (r = a; r < a + b; r++)
            wr(v, i, cur, r, VALUE);
        break;
    case SF_OP_LOADUNINIT:
        wr(v, i, cur, a, UNINIT);
        break;
    case SF_OP_SETUPVAL:
        if (BIT(v->classy, b))
            fail(v, i, "writes the defined-class upvalue, which is read-only");
        rd(v, i, cur, a, VALUES);
        break;
    case SF_OP_SETMOD:
        rd(v, i, cur, a, VALUES);
        break;
    case SF_OP_CHKINIT: {
        unsigned x;
        rd(v, i, cur, a, VALUES | UNINIT);
        x = cur->regs[a] & VALUES;
        wr(v, i, cur, a, x ? x : VALUE);
        break;
    }
    case SF_OP_ADD: case SF_OP_SUB: case SF_OP_MUL: case SF_OP_DIV: case SF_OP_IDIV: case SF_OP_MOD:
    case SF_OP_EQ: case SF_OP_LT: case SF_OP_LE: case SF_OP_GETINDEX:
        rd(v, i, cur, b, VALUES);
        rd(v, i, cur, c, VALUES);
        wr(v, i, cur, a, VALUE);
        break;
    case SF_OP_UNM: case SF_OP_NOT: case SF_OP_GETFIELD: case SF_OP_GETSLOT:
    case SF_OP_ADDK: case SF_OP_SUBK: case SF_OP_MULK: case SF_OP_DIVK: case SF_OP_IDIVK: case SF_OP_MODK:
    case SF_OP_EQK: case SF_OP_LTK: case SF_OP_LEK:
        rd(v, i, cur, b, VALUES);
        wr(v, i, cur, a, VALUE);
        break;
    case SF_OP_TOSTR:
        rd(v, i, cur, b, VALUES);
        code_ran(cur);                          /* an object's toStr method runs */
        wr(v, i, cur, a, STR);
        break;
    case SF_OP_CONCAT:
        for (r = b; r < b + c; r++)
            rd(v, i, cur, r, STR);
        wr(v, i, cur, a, STR);
        break;
    case SF_OP_JMP:
        *t0 = target(op, i, a);
        return 1;
    case SF_OP_TEST: case SF_OP_TESTNIL:
        rd(v, i, cur, a, VALUES);
        *alt = *cur;
        *t1 = i + 2;
        return 2;
    case SF_OP_TESTSET:
        rd(v, i, cur, b, VALUES);
        *alt = *cur;                            /* the skip: nothing written */
        wr(v, i, cur, a, cur->regs[b]);
        *t1 = i + 2;
        return 2;
    case SF_OP_CLOSE:
        for (r = a; r < 256; r++)
            CLR(cur->held, r);
        break;
    /* loops: each way out gets only what the VM writes on that way */
    case SF_OP_FORPREP:
        for (r = a; r < a + 3; r++)
            rd(v, i, cur, r, VALUES);
        wr(v, i, cur, a, FORCUR);               /* checked numbers on both ways, each its own kind */
        wr(v, i, cur, a + 1, FORSTOP);
        wr(v, i, cur, a + 2, FORSTEP);
        *alt = *cur;
        wr(v, i, cur, a + 3, VALUE);            /* the visible variable: only into the body */
        *t1 = target(op, i, b);
        return 2;
    case SF_OP_FORLOOP:
        rd(v, i, cur, a, FORCUR);
        rd(v, i, cur, a + 1, FORSTOP);
        rd(v, i, cur, a + 2, FORSTEP);
        wr(v, i, cur, a, FORCUR);
        *alt = *cur;
        wr(v, i, cur, a + 3, VALUE);
        *t0 = target(op, i, b);
        *t1 = i + 1;
        return 2;
    case SF_OP_ITERPREP1: case SF_OP_ITERPREP2:
        rd(v, i, cur, a, VALUES);
        wr(v, i, cur, a, ITERTARGET);           /* one triple, each its own kind */
        wr(v, i, cur, a + 1, ITERPOS);
        wr(v, i, cur, a + 2, ITERSTATE);
        cur->rec = newrec(v, cur->rec, a);      /* pushed on both ways; ITEREND pops it */
        *alt = *cur;
        wr(v, i, cur, a + 3, VALUE);
        wr(v, i, cur, a + 4, VALUE);
        *t1 = target(op, i, b);
        return 2;
    case SF_OP_ITERNEXT:
        if (cur->rec < 0 || v->recs[cur->rec].a != a)
            fail(v, i, "not inside its own for \xE2\x80\xA6 in loop");
        rd(v, i, cur, a, ITERTARGET);
        rd(v, i, cur, a + 1, ITERPOS);
        rd(v, i, cur, a + 2, ITERSTATE);
        *alt = *cur;                            /* no next turn: nothing written */
        wr(v, i, cur, a + 1, ITERPOS);
        wr(v, i, cur, a + 3, VALUE);
        wr(v, i, cur, a + 4, VALUE);
        *t0 = target(op, i, b);
        *t1 = i + 1;
        return 2;
    case SF_OP_ITEREND:
        if (cur->rec < 0 || v->recs[cur->rec].a != a)
            fail(v, i, "ends a for \xE2\x80\xA6 in loop that is not the innermost live one");
        cur->rec = v->recs[cur->rec].parent;
        break;
    case SF_OP_SETLIST:
        rd(v, i, cur, a, LIST);
        if (b) {
            for (r = a + 1; r < a + 1 + b; r++)
                rd(v, i, cur, r, VALUES);
        } else
            take_open(v, i, cur, open, &ins, a + 1);
        break;
    case SF_OP_DICTADD:
        rd(v, i, cur, a, DICT);
        rd(v, i, cur, c, VALUES);
        if (!ins.v[3])
            rd(v, i, cur, b, VALUES);
        break;
    case SF_OP_LOCK:
        rd(v, i, cur, a, LIST | DICT);
        cur->regs[a] = VALUE;                   /* locked: SETLIST and DICTADD may not take it any more */
        break;
    case SF_OP_CHKCONST:
        rd(v, i, cur, a, VALUES);
        break;
    case SF_OP_CLOSURE:
        captures(v, i, cur, p->protos[b]);
        wr(v, i, cur, a, VALUE);
        break;
    case SF_OP_CLASS: {
        const sf_ClassDesc *desc = &p->classes[b];
        uint32_t k;
        if (desc->has_parent)
            rd(v, i, cur, a + 1, VALUES);
        for (k = 0; k < desc->nmethods; k++)
            captures(v, i, cur, p->protos[desc->methods[k].n]);
        for (k = 0; k < desc->ndefaults; k++)
            captures(v, i, cur, p->protos[desc->defaults[k]]);
        wr(v, i, cur, a, VALUE);
        break;
    }
    case SF_OP_SETINDEX:
        rd(v, i, cur, a, VALUES);
        rd(v, i, cur, b, VALUES);
        rd(v, i, cur, c, VALUES);
        break;
    case SF_OP_SETFIELD: case SF_OP_SETSLOT:
        rd(v, i, cur, a, VALUES);
        rd(v, i, cur, c, VALUES);
        break;
    case SF_OP_CALL:
        if (b) {
            for (r = a; r < a + b; r++)
                rd(v, i, cur, r, VALUES);
        } else {
            take_open(v, i, cur, open, &ins, a + 1);
            rd(v, i, cur, a, VALUES);
        }
        cur->open = after_call(v, i, cur, a, c);
        break;
    case SF_OP_CALLM:
        if (!BIT(cur->prep, a))
            fail(v, i, "no GETMETHOD, GETCOLON or GETSUPER for this A on every path");
        rd(v, i, cur, a, VALUES | COLONFN | METHODFN);
        if (b) {
            for (r = a + 1; r < a + b; r++)
                rd(v, i, cur, r, r == a + 1 ? (NOSELF | VALUES) : VALUES);
        } else {
            rd(v, i, cur, a + 1, NOSELF | VALUES);
            take_open(v, i, cur, open, &ins, a + 2);
        }
        CLR(cur->prep, a);
        cur->open = after_call(v, i, cur, a, c);
        break;
    case SF_OP_GETMETHOD:
        rd(v, i, cur, b, VALUES);
        wr(v, i, cur, a, METHODFN);             /* for CALLM only: a host method needs its self (6.3) */
        wr(v, i, cur, a + 1, VALUE | NOSELF);
        SET(cur->prep, a);
        break;
    case SF_OP_GETCOLON: {
        unsigned recv;
        rd(v, i, cur, b, VALUES);
        recv = cur->regs[b];
        wr(v, i, cur, a, COLONFN);
        wr(v, i, cur, a + 1, recv);
        SET(cur->prep, a);
        break;
    }
    case SF_OP_GETSUPER:
        rd(v, i, cur, a, VALUES);
        rd(v, i, cur, a + 1, VALUES);
        wr(v, i, cur, a, METHODFN);
        SET(cur->prep, a);
        break;
    case SF_OP_RETURN:
        if (b) {
            for (r = a; r < a + b - 1; r++)
                rd(v, i, cur, r, VALUES);
        } else
            take_open(v, i, cur, open, &ins, a);
        return 0;
    default:
        fail(v, i, "no path rule");
    }
    return 1;
}

static St *stored(V *v, int64_t j) {
    return (St *)(void *)(v->arena + (size_t)v->slot[j] * v->stride);
}

static void store(V *v, int64_t j, const St *st) {
    if (v->nstored == v->capstored)             /* blocks never reached take no room */
        v->arena = (uint8_t *)grow(v->S, v->arena, &v->capstored, (uint64_t)v->nstored + 1, v->stride);
    v->slot[j] = (int32_t)v->nstored++;
    memcpy(stored(v, j), st, v->stride);
}

static int merge(V *v, int64_t j, St *old, const St *st) {   /* 1: old changed */
    int changed = 0;
    uint32_t r, w;
    if (old->open != st->open)
        fail(v, j, "paths meet here with different open results");
    if (!receq(v, old->rec, st->rec))
        fail(v, j, "paths meet here inside different for \xE2\x80\xA6 in loops");
    for (r = 0; r < v->nregs; r++) {
        uint16_t x = (uint16_t)(old->regs[r] | st->regs[r]);
        if (x != old->regs[r]) {
            old->regs[r] = x;
            changed = 1;
        }
    }
    for (w = 0; w < 8; w++) {
        uint32_t pr = old->prep[w] & st->prep[w], h = old->held[w] | st->held[w];
        if (pr != old->prep[w] || h != old->held[w]) {
            old->prep[w] = pr;
            old->held[w] = h;
            changed = 1;
        }
    }
    return changed;
}

static void push(V *v, int64_t j) {
    if (v->nwork == v->capwork)
        v->work = (int32_t *)grow(v->S, v->work, &v->capwork, (uint64_t)v->nwork + 1, sizeof(int32_t));
    v->work[v->nwork++] = (int32_t)j;
}

static void mark(V *v, int64_t x, uint32_t *count) {
    if (x >= 0 && x < v->n && !v->leader[x]) {
        v->leader[x] = 1;
        (*count)++;
    }
}

static void flow(V *v) {
    sf_State *S = v->S;
    sf_Proto *p = v->p;
    uint32_t n = v->n, nleaders = 0, i, k;
    size_t bytes;
    St cur, alt;
    sf_Ins ins;
    v->leader = (uint8_t *)sf_realloc(S, NULL, 0, n);
    memset(v->leader, 0, n);
    mark(v, 0, &nleaders);
    for (i = 0; i < n; i++) {
        int op = opat(v, i, &ins);
        switch (op) {
        case SF_OP_JMP:
            mark(v, target(op, i, ins.v[0]), &nleaders);
            mark(v, (int64_t)i + 1, &nleaders);
            break;
        case SF_OP_TEST: case SF_OP_TESTSET: case SF_OP_TESTNIL:
            mark(v, (int64_t)i + 1, &nleaders);
            mark(v, (int64_t)i + 2, &nleaders);
            break;
        case SF_OP_FORPREP: case SF_OP_FORLOOP: case SF_OP_ITERPREP1: case SF_OP_ITERPREP2: case SF_OP_ITERNEXT:
            mark(v, target(op, i, ins.v[1]), &nleaders);
            mark(v, (int64_t)i + 1, &nleaders);
            break;
        case SF_OP_RETURN:
            mark(v, (int64_t)i + 1, &nleaders);
            break;
        default:
            break;
        }
    }
    (void)nleaders;
    v->slot = (int32_t *)sf_realloc(S, NULL, 0, sf_mulsize(S, n, sizeof(int32_t)));
    for (i = 0; i < n; i++)
        v->slot[i] = -1;
    v->stride = (offsetof(St, regs) + (size_t)v->nregs * sizeof(uint16_t) + 3) & ~(size_t)3;

    memset(&cur, 0, sizeof cur);                /* entry: parameters hold values, the rest is nil */
    cur.open = -1;
    cur.rec = -1;
    k = p->nparams + ((p->flags & SF_PREST) ? 1u : 0u);
    for (i = 0; i < v->nregs; i++)
        cur.regs[i] = i < k ? VALUE : UNSET;
    store(v, 0, &cur);
    push(v, 0);
    while (v->nwork > 0) {
        int64_t at = v->work[--v->nwork];
        memcpy(&cur, stored(v, at), v->stride);
        for (;;) {
            int64_t t[2];
            St *succ[2];
            int ns = step(v, (uint32_t)at, &cur, &alt, &t[0], &t[1]), s;
            if (ns == 1 && !(t[0] >= 0 && t[0] < n && v->leader[t[0]])) {
                at = t[0];
                if (at >= n)
                    fail(v, n - 1, "runs past the end of the code");
                continue;
            }
            succ[0] = &cur;
            succ[1] = &alt;
            for (s = 0; s < ns; s++) {
                int64_t j = t[s];
                if (!(j >= 0 && j < n))
                    fail(v, at, "runs past the end of the code");
                if (v->slot[j] < 0) {
                    store(v, j, succ[s]);
                    push(v, j);
                } else if (merge(v, j, stored(v, j), succ[s]))
                    push(v, j);
            }
            break;
        }
    }
    bytes = vbytes(v);
    if (bytes > S->vstats.peak)
        S->vstats.peak = bytes;
}

/* ---------------------------------------------------------------- the whole tree */

static void verify_one(sf_State *S, V *v, sf_Proto *p, sf_Proto *parent, const uint32_t *parent_classy) {
    uint32_t k;
    v->p = p;
    v->n = p->ncode;
    v->nregs = p->nregs;
    v->nstored = v->nwork = v->nrecs = 0;
    memset(v->classy, 0, sizeof v->classy);
    check_header(S, p, parent);
    check_shape(v);
    for (k = 0; k < p->nprotos; k++)            /* upvalue descriptions first: the path pass reads them */
        check_header(S, p->protos[k], p);
    for (k = 0; k < p->nupvals; k++) {          /* kind class, or a parent's such upvalue passed down */
        const sf_UpDesc *u = &p->upvals[k];
        if (u->kind == SF_UPCLASS || (u->kind == SF_UPUP && u->idx < 256 && BIT(parent_classy, u->idx)))
            SET(v->classy, k);
    }
    flow(v);
    S->vstats.funcs++;
    S->vstats.ins += v->n;
    S->vstats.states += v->nstored;
    vfree(v);
}

static void verify_body(sf_State *S, void *ud) {
    /* the tree in the order of verify.py's recursion (a prototype, then each inner one with its own
       inner ones), with a stack: children pushed last to first */
    V *v = (V *)ud;
    Todo *t;
    uint32_t k;
    t = v->todo = (Todo *)grow(S, v->todo, &v->captodo, 1, sizeof(Todo));
    memset(t, 0, sizeof *t);
    t->p = v->p;
    v->ntodo = 1;
    while (v->ntodo > 0) {
        Todo cur = v->todo[--v->ntodo];
        sf_Proto *p = cur.p;
        verify_one(S, v, p, cur.parent, cur.classy);
        if ((uint64_t)v->ntodo + p->nprotos > v->captodo)
            v->todo = (Todo *)grow(S, v->todo, &v->captodo, (uint64_t)v->ntodo + p->nprotos, sizeof(Todo));
        for (k = p->nprotos; k-- > 0;) {
            t = &v->todo[v->ntodo++];
            t->p = p->protos[k];
            t->parent = p;
            memcpy(t->classy, v->classy, sizeof t->classy);
        }
    }
}

void sf_verify(sf_State *S, sf_Proto *p) {
    /* v lives in this frame and the work runs under sf_protect: after an error, v still holds what to
       free (C11 7.13.2.1: a local changed after setjmp in the same function would not be reliable) */
    V v;
    uint32_t base = S->ntemps;
    int err;
    memset(&v, 0, sizeof v);
    v.S = S;
    v.p = p;
    err = sf_protect(S, verify_body, &v);
    vfree(&v);
    if (v.todo != NULL)
        sf_free(S, v.todo, (size_t)v.captodo * sizeof(Todo));
    if (err)
        sf_rethrow(S);
    S->ntemps = base;
}
