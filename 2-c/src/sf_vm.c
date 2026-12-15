/* The VM (바이트코드.md 1장, 2.0; 7.3), a port of 1-bytecode/sofiavm/vm.py with the run-time operations of
   0-AST-interpreter/sofia/interp.py it uses (index, field, arithmetic, comparison, call errors). Messages
   are the reference's, byte for byte (tests/vm_diff.py compares them).

   - One value stack holds every frame's registers (1.3). Frames refer to it by slot numbers, so it can
     move when it grows. S->stacktop is the live part the GC marks; a slot that becomes live again is
     set to nil first (growtop), so the GC never sees a stale value.
   - Sofia-to-Sofia calls push a frame in the same loop. A C function calling Sofia (sf_callslot: pcall, toStr
     methods, field defaults) starts a new loop on the C stack (1.12, SF_MAX_CCALLS).
   - Upvalues: open cells sorted by slot, closed by CLOSE, RETURN and unwinding (1.6).
   - Iteration records: one stack for every for … in, popped by ITEREND, RETURN and unwinding (1.10).
   - Errors are thrown (longjmp) to the nearest protection point: pcall or the caller of sf_run. Whoever
     catches unwinds the VM state to what it saved (1.11). */
#include <math.h>
#include <stdio.h>

#include "sf_core.h"
#include "sf_opcodes.h"

#define DAMAGED "bytecode file is damaged: "
#define OVERFLOW "stack overflow; check for recursion that never stops"

static const char *const STR_FUNCS[] = {"slice", "upper", "lower", "trim", "rep", "split", "contains",
                                        "startsWith", "endsWith", "indexOf", "match", "matchAll", "replace",
                                        "gsub", "format", "code", NULL};
static const char *const LIST_FUNCS[] = {"push", "pop", "insert", "remove", "indexOf", "contains", "slice",
                                         "copy", "map", "filter", "join", "sort", "shuffle", "pick", NULL};
static const char *const DICT_FUNCS[] = {"has", "get", "remove", "keys", "copy", NULL};

static int in_list(const sf_Str *name, const char *const *names) {
    for (; *names != NULL; names++)
        if (strlen(*names) == name->len && memcmp(*names, name->data, name->len) == 0)
            return 1;
    return 0;
}

/* ---------------------------------------------------------------- the stack */

void sf_checkstack(sf_State *S, uint64_t need) {
    uint32_t cap, i;
    if (need <= S->stacksize)
        return;
    cap = sf_growcap(S, S->stacksize, need, 256, sizeof(sf_Value));
    S->nogc++;
    S->stack = (sf_Value *)sf_realloc(S, S->stack, (size_t)S->stacksize * sizeof(sf_Value),
                                      (size_t)cap * sizeof(sf_Value));
    S->nogc--;
    for (i = S->stacksize; i < cap; i++)
        S->stack[i] = SF_NIL;
    S->stacksize = cap;
}

void sf_growtop(sf_State *S, uint64_t end) {    /* [stacktop, end) becomes live, as nil */
    if (end <= S->stacktop)
        return;
    sf_checkstack(S, end);
    while (S->stacktop < end)
        S->stack[S->stacktop++] = SF_NIL;
}

static void settop(sf_State *S) {               /* the live part: the top frame's window and open results */
    if (S->nframes == 0)
        return;
    {
        sf_Frame *f = &S->frames[S->nframes - 1];
        uint32_t end = f->base + f->cl->proto->nregs;
        if (f->top > end)
            end = f->top;
        if (end > S->stacktop)
            sf_growtop(S, end);
        else
            S->stacktop = end;
    }
}

/* ---------------------------------------------------------------- errors (1.11) */

static uint32_t frame_line(const sf_Frame *f) {
    const sf_Proto *p = f->cl->proto;
    return f->pc > 0 ? p->lines[f->pc - 1] : p->line;
}

static void throw_at(sf_State *S, int have, uint32_t line, sf_Str *msg) {
    if (S->nframes > 0) {                       /* interp.where(): the innermost frame's file */
        sf_Frame *f = &S->frames[S->nframes - 1];
        sf_pushtemp(S, sf_vstr(msg));
        msg = sf_fmt(S, "%S:%u: %S", f->cl->proto->module->file, have ? line : frame_line(f), msg);
    }
    sf_throw(S, msg);                           /* an ordinary error */
}

void sf_rterror(sf_State *S, const char *fmt, ...) {        /* raise_here */
    va_list ap;
    sf_Str *msg;
    va_start(ap, fmt);
    msg = sf_vfmt(S, fmt, ap);
    va_end(ap);                                 /* before the jump: va_end belongs to this call (C11 7.16.1) */
    throw_at(S, 0, 0, msg);
}

void sf_rterror_at(sf_State *S, uint32_t line, const char *fmt, ...) {   /* raise_at(node) */
    va_list ap;
    sf_Str *msg;
    va_start(ap, fmt);
    msg = sf_vfmt(S, fmt, ap);
    va_end(ap);
    throw_at(S, 1, line, msg);
}

void sf_fatal(sf_State *S, const char *msg) {   /* 6.3: a run-time check only a damaged file fails */
    sf_throwfatal(S, sf_fmt(S, DAMAGED "%s", msg));
}

/* What a message needs from the running instruction's diagnostic record (2.3). A node holds only the
   instruction's frame and pc; the record (a binary search) and the line are found when a message asks for
   them (8단계: the normal paths never look). The frame number stays good while the instruction runs: an
   error from it comes before its frame returns. */
typedef struct Node {
    sf_State *S;
    uint32_t fi, pc;            /* the frame, and the pc after the instruction */
    uint8_t ready;
    uint32_t line_;
    const sf_Diag *d_;          /* NULL: the default record (line only) */
} Node;

static void node_fill(Node *n) {
    const sf_Proto *p = n->S->frames[n->fi].cl->proto;
    n->d_ = sf_finddiag(p, n->pc - 1);
    n->line_ = n->d_ != NULL ? n->d_->line : p->lines[n->pc - 1];
    n->ready = 1;
}

#define NLINE(n) ((n)->ready ? (n)->line_ : (node_fill(n), (n)->line_))
#define ND(n)    ((n)->ready ? (n)->d_ : (node_fill(n), (n)->d_))

static Node node_of(sf_State *S) {
    Node n;
    n.S = S;
    n.fi = S->nframes - 1;
    n.pc = S->frames[n.fi].pc;
    n.ready = 0;
    n.line_ = 0;
    n.d_ = NULL;
    return n;
}

static const sf_Ref *subject(Node *n) {         /* node.obj: NULL when there is none */
    return ND(n) != NULL && ND(n)->subject.kind != SF_REFNONE ? &ND(n)->subject : NULL;
}

static sf_Str *src_of(sf_State *S, const sf_Ref *r) {      /* the source text, 'x' past 40 characters */
    return r != NULL && r->text != NULL ? r->text : S->s_x;
}

static const char *article(sf_Value v) {
    if (sf_istag(v, SF_TOBJ))
        return "an obj";
    if (sf_istag(v, SF_TLIST))
        return "a list";
    return "a dict";
}

/* ---------------------------------------------------------------- frames and calls */

static uint32_t pushframe(sf_State *S, sf_Closure *cl, uint32_t base, uint32_t nvals) {
    /* the values for the registers are at base (self first for a method); the rest of the window is nil
       (the verifier counts on it, 6.2) */
    sf_Proto *p = cl->proto;
    uint32_t np = p->nparams, i, fi;
    sf_Frame *f;
    if (S->nframes == S->capframes) {
        uint32_t cap = sf_growcap(S, S->capframes, (uint64_t)S->nframes + 1, 16, sizeof(sf_Frame));
        S->nogc++;
        S->frames = (sf_Frame *)sf_realloc(S, S->frames, (size_t)S->capframes * sizeof(sf_Frame),
                                           (size_t)cap * sizeof(sf_Frame));
        S->nogc--;
        S->capframes = cap;
    }
    if (p->flags & SF_PREST) {                  /* ...rest: the values past the parameters, as a list */
        uint64_t end = (uint64_t)base + (p->nregs > nvals ? p->nregs : nvals) + 1;
        sf_growtop(S, end);
        uint32_t extra = nvals > np ? nvals - np : 0;
        sf_List *l = sf_newlist(S, extra);
        for (i = 0; i < extra; i++)
            l->items[i] = S->stack[base + np + i];
        l->len = extra;
        for (i = nvals; i < np; i++)
            S->stack[base + i] = SF_NIL;
        S->stack[base + np] = sf_vlist(l);
        for (i = np + 1; i < p->nregs; i++)
            S->stack[base + i] = SF_NIL;
    } else {
        /* the values are below the old top (the caller made them live); every register past the
           parameters that got one, and slot base itself when there is no register, becomes nil once
           (8단계: no second pass). An argument past the parameters is dropped (vm.py push_frame): left in
           its register, a prototype could read it and the GC would keep it for the whole call. */
        uint32_t top = base + (p->nregs > 0 ? p->nregs : 1);
        sf_checkstack(S, (uint64_t)top + 1);
        for (i = base + (nvals < np ? nvals : np); i < top; i++)
            S->stack[i] = SF_NIL;
    }
    fi = S->nframes++;
    f = &S->frames[fi];
    f->cl = cl;
    f->base = base;
    f->pc = 0;
    f->top = base;
    f->ret_a = 0;
    f->ret_c = 0;
    f->hidden = 0;
    f->entry = 0;
    f->counted = 1;
    f->ctor = 0;
    f->obj = 0;
    S->stacktop = base + p->nregs;
    if (S->stacktop < base + 1)
        S->stacktop = base + 1;
    return fi;
}

static void depth_check(sf_State *S) {
    if (S->depth >= SF_MAX_DEPTH)
        sf_rterror(S, OVERFLOW);
}

static void closeupvals(sf_State *S, uint32_t level) {
    while (S->openups != NULL && S->openups->slot >= level) {
        sf_Cell *c = S->openups;
        c->closed = S->stack[c->slot];
        c->open = 0;
        S->openups = c->nextopen;
        c->nextopen = NULL;
    }
}

static sf_Cell *findcell(sf_State *S, uint32_t slot) {
    sf_Cell **link = &S->openups, *c;
    while ((c = *link) != NULL && c->slot >= slot) {
        if (c->slot == slot)
            return c;
        link = &c->nextopen;
    }
    c = sf_newcell(S, slot);
    link = &S->openups;                         /* the list may have changed? no: sf_newcell runs no code */
    while (*link != NULL && (*link)->slot > slot)
        link = &(*link)->nextopen;
    c->nextopen = *link;
    *link = c;
    return c;
}

static sf_Closure *make_closure(sf_State *S, sf_Proto *child, sf_Class *cls) {
    sf_Frame *f = &S->frames[S->nframes - 1];
    sf_Closure *cl;
    uint32_t k;
    if (cls != NULL)
        sf_pushtemp(S, sf_vclass(cls));
    cl = sf_newclosure(S, child, child->nupvals);
    sf_pushobj(S, cl);
    for (k = 0; k < child->nupvals; k++) {
        const sf_UpDesc *u = &child->upvals[k];
        f = &S->frames[S->nframes - 1];
        if (u->kind == SF_UPCLASS) {
            sf_Cell *c = sf_newcell(S, 0);
            c->open = 0;
            c->closed = sf_vclass(cls);
            cl->ups[k] = c;
        } else if (u->kind == SF_UPREG)
            cl->ups[k] = findcell(S, f->base + u->idx);
        else
            cl->ups[k] = f->cl->ups[u->idx];
    }
    sf_poptemp(S, cls != NULL ? 2 : 1);
    return cl;
}

static void pushrecord(sf_State *S, sf_Value t) {
    if (S->nrecords == S->caprecords) {
        uint32_t cap = sf_growcap(S, S->caprecords, (uint64_t)S->nrecords + 1, 16, sizeof(sf_Record));
        S->nogc++;
        S->records = (sf_Record *)sf_realloc(S, S->records, (size_t)S->caprecords * sizeof(sf_Record),
                                             (size_t)cap * sizeof(sf_Record));
        S->nogc--;
        S->caprecords = cap;
    }
    S->records[S->nrecords].target = t;
    S->records[S->nrecords].frame = S->nframes - 1;
    S->nrecords++;
    if (sf_istag(t, SF_TLIST))
        sf_aslist(t)->iterating++;
    else if (sf_istag(t, SF_TDICT))
        sf_asdict(t)->iterating++;
}

static void poprecord(sf_State *S) {
    sf_Value t = S->records[--S->nrecords].target;
    if (sf_istag(t, SF_TLIST))
        sf_aslist(t)->iterating--;
    else if (sf_istag(t, SF_TDICT))
        sf_asdict(t)->iterating--;
}

/* Unwinding to a saved point (pcall, the top): open cells of the dropped frames closed, records popped,
   frames dropped, depth restored (1.11). */
typedef struct Mark {
    uint32_t nframes, depth, nrecords, ccalls, stacktop, level;
} Mark;

static Mark mark_now(sf_State *S, uint32_t level) {
    Mark m;
    m.nframes = S->nframes;
    m.depth = S->depth;
    m.nrecords = S->nrecords;
    m.ccalls = S->ccalls;
    m.stacktop = S->stacktop;
    m.level = level;
    return m;
}

static void unwind(sf_State *S, const Mark *m) {
    closeupvals(S, m->level);
    while (S->nrecords > m->nrecords)
        poprecord(S);
    S->nframes = m->nframes;
    S->depth = m->depth;
    S->ccalls = m->ccalls;
    if (m->stacktop > S->stacktop)
        sf_growtop(S, m->stacktop);             /* slots the GC did not see while they were dead: nil */
    else
        S->stacktop = m->stacktop;
}

static void place(sf_State *S, uint32_t fi, uint32_t a, int32_t c, uint32_t src, uint32_t n) {
    /* results stack[src .. src+n) into frame fi's registers from a (vm.py place) */
    sf_Frame *f = &S->frames[fi];
    uint32_t dst = f->base + a, i;
    if (c == 0) {
        sf_growtop(S, (uint64_t)dst + n);
        memmove(&S->stack[dst], &S->stack[src], (size_t)n * sizeof(sf_Value));
        f = &S->frames[fi];
        f->top = dst + n;
    } else {
        uint32_t want = (uint32_t)c - 1;
        for (i = 0; i < want; i++)
            S->stack[dst + i] = i < n ? S->stack[src + i] : SF_NIL;
        f->top = f->base;                       /* any open results were this call's arguments: used */
    }
}

static uint32_t execute(sf_State *S);

static uint32_t call_native(sf_State *S, sf_Native *fn, uint32_t base, uint32_t nargs, const Node *n) {
    sf_Call c;
    c.fn = fn;
    c.base = base;
    c.nargs = nargs;
    c.dproto = n != NULL ? S->frames[n->fi].cl->proto : NULL;
    c.dpc = n != NULL ? n->pc - 1 : 0;
    sf_growtop(S, (uint64_t)base + nargs);
    return fn->fn(S, &c);
}

static void ccall_check(sf_State *S) {
    /* before the frame of the nested loop is pushed, like depth_check: the error is at the line that
       makes the call. (After the push the top frame is the function called, not yet started: its
       first line would be reported.) */
    if (S->ccalls >= SF_MAX_CCALLS)
        sf_rterror(S, OVERFLOW);
}

static uint32_t enter(sf_State *S) {            /* a nested loop for the frame just pushed (ccall_check
                                                   was called before the push) */
    uint32_t n;
    S->ccalls++;
    S->frames[S->nframes - 1].entry = 1;
    n = execute(S);
    S->ccalls--;
    return n;
}

static uint32_t new_object(sf_State *S, sf_Class *cls, uint32_t slot);

uint32_t sf_callslot(sf_State *S, uint32_t fslot, uint32_t nargs) {
    /* VM.call_value from C: the function at fslot, the arguments after it; the results from fslot on */
    sf_Value fv = S->stack[fslot];
    sf_growtop(S, (uint64_t)fslot + 1 + nargs);
    if (sf_isfunc(fv)) {
        sf_GC *o = (sf_GC *)sf_ptr(fv);
        if (o->type == SF_OCLOSURE) {
            uint32_t n, fi;
            depth_check(S);
            ccall_check(S);
            fi = pushframe(S, (sf_Closure *)o, fslot + 1, nargs);
            S->frames[fi].ret_a = fslot;
            S->depth++;
            n = enter(S);
            return n;
        }
        if (o->type == SF_OBOUND) {             /* the object in the function's slot, as argument 0 */
            sf_Bound *b = (sf_Bound *)o;
            S->stack[fslot] = b->obj;
            if (sf_objtype(b->method) == SF_OCLOSURE) {
                uint32_t fi;
                depth_check(S);
                ccall_check(S);
                fi = pushframe(S, (sf_Closure *)sf_ptr(b->method), fslot, nargs + 1);
                S->frames[fi].ret_a = fslot;
                S->depth++;
                return enter(S);
            } else {
                sf_Native *m = (sf_Native *)sf_ptr(b->method);
                uint32_t k;
                if (S->ccalls >= SF_MAX_CCALLS)
                    sf_rterror(S, OVERFLOW);
                S->ccalls++;
                k = call_native(S, m, fslot, nargs + 1, NULL);
                S->ccalls--;
                return k;
            }
        }
        if (o->type == SF_ONATIVE) {            /* C calling C (pcall(pcall, ...)): counted too */
            sf_Native *fn = (sf_Native *)o;
            uint32_t n;
            if (S->ccalls >= SF_MAX_CCALLS)
                sf_rterror(S, OVERFLOW);
            S->ccalls++;
            n = call_native(S, fn, fslot + 1, nargs, NULL);
            S->ccalls--;
            memmove(&S->stack[fslot], &S->stack[fslot + 1], (size_t)n * sizeof(sf_Value));
            return n;
        }
    }
    if (sf_istag(fv, SF_TCLASS)) {
        sf_Class *cls = sf_asclass(fv);
        sf_Value *init;
        sf_pushtemp(S, fv);
        new_object(S, cls, fslot);              /* the object goes to fslot (the class stays a temp root) */
        sf_poptemp(S, 1);
        init = sf_dictget(cls->methods, S->s_init);
        if (init != NULL && sf_objtype(*init) == SF_ONATIVE) {     /* a host class's init (vm.py call_closure) */
            sf_Native *m = (sf_Native *)sf_ptr(*init);
            sf_Value o = S->stack[fslot];
            sf_growtop(S, (uint64_t)fslot + 2 + nargs);
            memmove(&S->stack[fslot + 2], &S->stack[fslot + 1], (size_t)nargs * sizeof(sf_Value));
            S->stack[fslot + 1] = o;            /* self, then the arguments; the object stays at fslot */
            if (S->ccalls >= SF_MAX_CCALLS)
                sf_rterror(S, OVERFLOW);
            S->ccalls++;
            call_native(S, m, fslot + 1, nargs + 1, NULL);
            S->ccalls--;
            S->stacktop = fslot + 1;
            return 1;
        }
        if (init != NULL) {
            uint32_t fi;
            sf_Value o = S->stack[fslot];
            depth_check(S);
            ccall_check(S);
            sf_growtop(S, (uint64_t)fslot + 2 + nargs);
            memmove(&S->stack[fslot + 2], &S->stack[fslot + 1], (size_t)nargs * sizeof(sf_Value));
            S->stack[fslot + 1] = o;
            fi = pushframe(S, (sf_Closure *)sf_ptr(*init), fslot + 1, nargs + 1);
            S->frames[fi].ret_a = fslot + 1;
            S->depth++;
            enter(S);
            S->stacktop = fslot + 1;
            return 1;                           /* the object, still at fslot */
        }
        if (nargs > 0)
            sf_rterror(S, "class '%S' has no init; got %u argument%s", cls->name, nargs, nargs != 1 ? "s" : "");
        return 1;
    }
    sf_rterror(S, "cannot call %s", sf_typename(fv));
    return 0;
}

static void call_hidden(sf_State *S, sf_Value fn, sf_Value self) {
    /* a field-default function: a hidden frame, not counted (1.9) */
    uint32_t slot = S->stacktop, fi;
    ccall_check(S);
    sf_growtop(S, (uint64_t)slot + 2);
    S->stack[slot] = fn;
    S->stack[slot + 1] = self;
    fi = pushframe(S, (sf_Closure *)sf_ptr(fn), slot + 1, 1);
    S->frames[fi].hidden = 1;
    S->frames[fi].counted = 0;
    S->frames[fi].ret_a = slot;
    enter(S);
}

static uint32_t new_object(sf_State *S, sf_Class *cls, uint32_t slot) {
    /* the object with nil fields, the field defaults run (parent first); stored at slot */
    sf_Obj *o = sf_newinstance(S, cls);
    uint32_t i;
    S->stack[slot] = sf_vobj(o);
    for (i = 0; i < cls->ndefaults; i++)        /* the object keeps cls alive */
        call_hidden(S, cls->defaults[i], S->stack[slot]);
    return slot;
}

static int tostr_hook(sf_State *S, sf_Obj *o, sf_Str **out) {
    /* values.to_str for an object with a toStr method: call it, it must give a str */
    sf_Value *m = sf_dictget(o->cls->methods, S->s_tostr);
    uint32_t slot = S->stacktop, n;
    sf_Value r;
    sf_growtop(S, (uint64_t)slot + 2);
    S->stack[slot] = *m;
    S->stack[slot + 1] = sf_vobj(o);
    if (sf_objtype(S->stack[slot]) == SF_ONATIVE) {   /* a host class's toStr: C calling C, counted */
        sf_Native *nf = (sf_Native *)sf_ptr(S->stack[slot]);
        if (S->ccalls >= SF_MAX_CCALLS)
            sf_rterror(S, OVERFLOW);
        S->ccalls++;
        n = call_native(S, nf, slot + 1, 1, NULL);
        S->ccalls--;
        r = n > 0 ? S->stack[slot + 1] : SF_NIL;
    } else {
        depth_check(S);
        ccall_check(S);
        {
            uint32_t fi = pushframe(S, (sf_Closure *)sf_ptr(*m), slot + 1, 1);
            S->frames[fi].ret_a = slot;
            S->depth++;
        }
        n = enter(S);
        r = n > 0 ? S->stack[slot] : SF_NIL;
    }
    if (!sf_istag(r, SF_TSTR))
        sf_rterror(S, "toStr() must return a str");
    *out = sf_asstr(r);
    S->stacktop = slot;
    return 1;
}

/* ---------------------------------------------------------------- run-time operations (interp.py) */

static void cannot_call(sf_State *S, sf_Value fv, Node *n) {
    const sf_Ref *fr = ND(n) != NULL && ND(n)->func.kind != SF_REFNONE ? &ND(n)->func : NULL;
    const char *t = sf_typename(fv);
    sf_Str *src = src_of(S, fr);
    const char *kind = fr == NULL ? NULL : fr->kind == SF_REFNAME ? "local" : fr->kind == SF_REFFIELD ? "field" : NULL;
    if (kind != NULL && sf_isnilv(fv))
        sf_rterror_at(S, NLINE(n), "cannot call %s (%s '%S'); check %S ~= nil first", t, kind, fr->name, src);
    if (kind != NULL)
        sf_rterror_at(S, NLINE(n), "cannot call %s (%s '%S')", t, kind, fr->name);
    if (fr != NULL && sf_isnilv(fv))
        sf_rterror_at(S, NLINE(n), "cannot call %s; check %S ~= nil first", t, src);
    sf_rterror_at(S, NLINE(n), "cannot call %s", t);
}

static void compare_error(sf_State *S, Node *n, sf_Value a, sf_Value b) {
    const char *ta = sf_typename(a), *tb = sf_typename(b);
    int mixed = (strcmp(ta, "num") == 0 && strcmp(tb, "str") == 0) || (strcmp(ta, "str") == 0 && strcmp(tb, "num") == 0);
    sf_rterror_at(S, NLINE(n), "cannot compare %s and %s%s", ta, tb, mixed ? "; convert with toNum() or toStr()" : "");
}

static int compare(sf_State *S, Node *n, int op, sf_Value a, sf_Value b) {
    /* op: 0 <, 1 <=, 2 >, 3 >= */
    int c;
    if (sf_isnum(a) && sf_isnum(b)) {
        double x = sf_tonum(a), y = sf_tonum(b);
        switch (op) {
        case 0: return x < y;
        case 1: return x <= y;
        case 2: return x > y;
        default: return x >= y;
        }
    }
    if (!(sf_istag(a, SF_TSTR) && sf_istag(b, SF_TSTR)))
        compare_error(S, n, a, b);
    {
        const sf_Str *x = sf_asstr(a), *y = sf_asstr(b);
        uint32_t m = x->len < y->len ? x->len : y->len;
        c = memcmp(x->data, y->data, m);        /* UTF-8 byte order is code point order */
        if (c == 0)
            c = x->len < y->len ? -1 : x->len > y->len ? 1 : 0;
    }
    switch (op) {
    case 0: return c < 0;
    case 1: return c <= 0;
    case 2: return c > 0;
    default: return c >= 0;
    }
}

static double arith(sf_State *S, Node *n, int op, sf_Value va, sf_Value vb) {
    /* op: '+' '-' '*' '/' 'f' (//) '%' */
    static const char *const verbs[] = {"add", "subtract", "multiply", "divide", "divide", "divide"};
    double a, b;
    if (!(sf_isnum(va) && sf_isnum(vb))) {
        const char *ta = sf_typename(va), *tb = sf_typename(vb);
        int mixed = (strcmp(ta, "num") == 0 && strcmp(tb, "str") == 0) || (strcmp(ta, "str") == 0 && strcmp(tb, "num") == 0);
        int k = op == '+' ? 0 : op == '-' ? 1 : op == '*' ? 2 : op == '/' ? 3 : op == 'f' ? 4 : 5;
        if (op == '+' && mixed)
            sf_rterror_at(S, NLINE(n), "cannot add %s and %s; for math convert with toNum(), for text write '{a}{b}'", ta, tb);
        if (op == '+' && strcmp(ta, "str") == 0 && strcmp(tb, "str") == 0)
            sf_rterror_at(S, NLINE(n), "cannot add str and str; join text with interpolation '{a}{b}'");
        sf_rterror_at(S, NLINE(n), "cannot %s %s and %s%s", verbs[k], ta, tb, mixed ? "; convert with toNum()" : "");
    }
    a = sf_tonum(va);
    b = sf_tonum(vb);
    switch (op) {
    case '+': return a + b;
    case '-': return a - b;
    case '*': return a * b;
    case '/':
        if (b == 0) {
            if (a != a || a == 0)
                return NAN;
            return copysign(INFINITY, a) * copysign(1.0, b);
        }
        return a / b;
    case 'f': {
        double q;
        if (b == 0)
            sf_rterror_at(S, NLINE(n), "integer division by zero");
        q = a / b;
        if (!isfinite(q))
            return q;
        q = floor(q);
        return q == 0 ? 0.0 : q;                /* float(math.floor(...)): no -0 */
    }
    default: {
        double q;
        if (b == 0)
            sf_rterror_at(S, NLINE(n), "modulo by zero");
        if (isinf(b)) {                         /* 명세 3.1 */
            if (!isfinite(a))
                return NAN;                     /* inf % inf, nan % inf (like inf % 2) */
            return ((a >= 0) == (b > 0) || a == 0) ? a : b;
        }
        if (!isfinite(a) || isnan(b))
            return NAN;
        q = a / b;
        if (fabs(q) < 4503599627370496.0) {
            double product = (q == 0 ? 0.0 : floor(q)) * b;
            double r = a - product;
            if (fabs(product) < 9007199254740992.0 && (r == 0 || (r > 0) == (b > 0)))
                return r;
        }
        /* A large rounded product, division overflow or a negative ratio rounded to zero. */
        {
            double r = fmod(a, b);
            if (r == 0)
                return 0.0;
            return (r > 0) == (b > 0) ? r : r + b;
        }
    }
    }
}

static void nil_index(sf_State *S, Node *n) {
    const sf_Ref *o = subject(n);
    if (o != NULL && o->kind == SF_REFNAME)
        sf_rterror_at(S, NLINE(n), "cannot index nil (local '%S'); check %S ~= nil first", o->name, o->name);
    sf_rterror_at(S, NLINE(n), "cannot index nil; check %S ~= nil first", src_of(S, o));
}

static int is_word_key(const sf_Str *k) {
    /* a key that could be a field name: an identifier of the lexer, ASCII letters, digits and _ */
    uint32_t i;
    unsigned char c0;
    if (k->len == 0)
        return 0;
    c0 = (unsigned char)k->data[0];
    if (!((c0 >= 'A' && c0 <= 'Z') || (c0 >= 'a' && c0 <= 'z') || c0 == '_'))
        return 0;
    for (i = 1; i < k->len; i++) {
        unsigned char c = (unsigned char)k->data[i];
        if (!((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_'))
            return 0;
    }
    return 1;
}

static void bad_index(sf_State *S, Node *n, sf_Value o, sf_Value k) {
    const sf_Ref *so = subject(n);
    if (sf_isnilv(o))
        nil_index(S, n);
    if (sf_istag(o, SF_TOBJ)) {
        sf_Str *src = src_of(S, so);
        if (sf_istag(k, SF_TSTR) && is_word_key(sf_asstr(k)))
            sf_rterror_at(S, NLINE(n), "cannot index obj with [ ]; write %S.%S", src, sf_asstr(k));
        sf_rterror_at(S, NLINE(n), "cannot index obj with [ ]; read fields with %S.name", src);
    }
    if (so != NULL && so->kind == SF_REFNAME)
        sf_rterror_at(S, NLINE(n), "cannot index %s (local '%S')", sf_typename(o), so->name);
    sf_rterror_at(S, NLINE(n), "cannot index %s", sf_typename(o));
}

static uint32_t list_index(sf_State *S, Node *n, const char *kind, uint32_t len, sf_Value k, int empty_hint) {
    char num[32];
    double x;
    if (!sf_isnum(k))
        sf_rterror_at(S, NLINE(n), "%s index must be a num (got %s)%s", kind, sf_typename(k),
                      empty_hint && sf_istag(k, SF_TSTR) ? "; an empty dict is {=}, not {}" : "");
    x = sf_tonum(k);
    if (!isfinite(x) || x != floor(x)) {
        sf_fmtnum(x, num, sizeof num);
        sf_rterror_at(S, NLINE(n), "%s index must be an integer (got %s)", kind, num);
    }
    if (x < 0 || x >= (double)len) {
        sf_fmtnum(x, num, sizeof num);
        sf_rterror_at(S, NLINE(n), "%s index %s out of range (length %u)", kind, num, len);
    }
    return (uint32_t)x;
}

static sf_Value str_char(sf_State *S, sf_Str *s, uint32_t i) {     /* character i as a str */
    uint32_t a = sf_charoffset(S, s, i), b = sf_charoffset(S, s, i + 1);
    return sf_vstr(sf_newstr(S, s->data + a, b - a));
}

static sf_Value get_index(sf_State *S, Node *n, sf_Value o, sf_Value k) {
    if (sf_istag(o, SF_TLIST)) {
        sf_List *l = sf_aslist(o);
        return l->items[list_index(S, n, "list", l->len, k, l->len == 0)];
    }
    if (sf_istag(o, SF_TSTR)) {
        sf_Str *s = sf_asstr(o);
        return str_char(S, s, list_index(S, n, "str", s->nchars, k, 0));
    }
    if (sf_istag(o, SF_TDICT)) {
        sf_Value *v;
        if (!sf_istag(k, SF_TSTR))
            sf_rterror_at(S, NLINE(n), "dict key must be a str (got %s)", sf_typename(k));
        v = sf_dictget(sf_asdict(o), sf_asstr(k));
        if (v == NULL)
            sf_rterror_at(S, NLINE(n), "key '%S' not found in dict", sf_asstr(k));
        return *v;
    }
    bad_index(S, n, o, k);
    return SF_NIL;
}

static void dict_set(sf_State *S, Node *n, sf_Dict *d, sf_Str *k, sf_Value v) {
    if (d->locked)
        sf_rterror_at(S, NLINE(n), "cannot modify a const dict; make a copy with %S:copy()", src_of(S, subject(n)));
    if (sf_isnilv(v))
        sf_rterror_at(S, NLINE(n), "cannot set a dict key to nil; remove it with %S:remove('%S')", src_of(S, subject(n)), k);
    if (d->iterating && sf_dictget(d, k) == NULL)
        sf_rterror_at(S, NLINE(n), "cannot add or remove dict keys while looping over it; loop over d:keys()");
    sf_dictset(S, d, k, v);
}

static void set_index(sf_State *S, Node *n, sf_Value o, sf_Value k, sf_Value v) {
    if (sf_istag(o, SF_TLIST)) {
        sf_List *l = sf_aslist(o);
        if (l->locked)
            sf_rterror_at(S, NLINE(n), "cannot modify a const list; make a copy with %S:copy()", src_of(S, subject(n)));
        l->items[list_index(S, n, "list", l->len, k, l->len == 0)] = v;
        return;
    }
    if (sf_istag(o, SF_TDICT)) {
        if (!sf_istag(k, SF_TSTR))
            sf_rterror_at(S, NLINE(n), "dict key must be a str (got %s)", sf_typename(k));
        dict_set(S, n, sf_asdict(o), sf_asstr(k), v);
        return;
    }
    if (sf_istag(o, SF_TSTR))
        sf_rterror_at(S, NLINE(n), "cannot modify a str; build a new one with interpolation and s:slice()");
    bad_index(S, n, o, k);
}

/* stdlib_names.did_you_mean: the closest names within 2 edits, sorted */
static int same_char(sf_State *S, sf_Str *a, uint32_t i, sf_Str *b, uint32_t j) {
    uint32_t a0 = sf_charoffset(S, a, i), a1 = sf_charoffset(S, a, i + 1);
    uint32_t b0 = sf_charoffset(S, b, j), b1 = sf_charoffset(S, b, j + 1);
    return a1 - a0 == b1 - b0 && memcmp(a->data + a0, b->data + b0, a1 - a0) == 0;
}

static uint32_t edit_distance(sf_State *S, sf_Str *a, sf_Str *b) {
    /* stdlib_names.edit_distance on characters, exact when the answer is 0, 1 or 2 and 3 otherwise:
       only cells with |i - j| <= 2 can hold such a value (a band, any length) */
    uint32_t na = a->nchars, nb = b->nchars, i, k;
    uint32_t prev[5], cur[5];
    enum { FAR = 3 };
    if ((na > nb ? na - nb : nb - na) > 2)
        return FAR;
    for (k = 0; k < 5; k++)                     /* row 0: cell j = k - 2 */
        prev[k] = k >= 2 && k - 2 <= nb ? (k - 2 < FAR ? k - 2 : FAR) : FAR;
    for (i = 1; i <= na; i++) {
        for (k = 0; k < 5; k++) {               /* cell (i, j), j = i + k - 2 */
            int64_t j = (int64_t)i + k - 2;
            uint32_t best = FAR;
            if (j < 0 || j > nb) {
                cur[k] = FAR;
                continue;
            }
            if (j == 0)
                best = i < FAR ? i : FAR;
            else {
                uint32_t sub = prev[k] + !same_char(S, a, i - 1, b, (uint32_t)j - 1);   /* (i-1, j-1) */
                uint32_t del = k + 1 < 5 ? prev[k + 1] + 1 : FAR;                     /* (i-1, j) */
                uint32_t ins = k > 0 ? cur[k - 1] + 1 : FAR;                           /* (i, j-1) */
                best = sub < del ? sub : del;
                best = best < ins ? best : ins;
            }
            cur[k] = best < FAR ? best : FAR;
        }
        memcpy(prev, cur, sizeof prev);
    }
    return prev[nb + 2 - na];
}

static int strcmp_str(const sf_Str *a, const sf_Str *b) {
    uint32_t m = a->len < b->len ? a->len : b->len;
    int c = memcmp(a->data, b->data, m);
    return c != 0 ? c : a->len < b->len ? -1 : a->len > b->len ? 1 : 0;
}

static sf_Str *did_you_mean(sf_State *S, const sf_Str *name, sf_List *cands) {
    /* '; did you mean 'a' or 'b'?' or ''. Only GC memory: an error part way leaves nothing to free. */
    uint32_t i, j, best = 3;
    sf_List *found = sf_newlist(S, cands->len);
    sf_Str *out;
    size_t len = 0;
    char *w;
    sf_pushtemp(S, sf_vlist(found));
    for (i = 0; i < cands->len; i++) {
        sf_Str *c = sf_asstr(cands->items[i]);
        uint32_t d;
        if (sf_streq(c, name))
            continue;
        d = edit_distance(S, (sf_Str *)name, c);
        if (d > 2)
            continue;
        if (d < best) {
            best = d;
            found->len = 0;
        }
        if (d == best)
            found->items[found->len++] = sf_vstr(c);
    }
    for (i = 1; i < found->len; i++)            /* sorted(set(found)) */
        for (j = i; j > 0 && strcmp_str(sf_asstr(found->items[j - 1]), sf_asstr(found->items[j])) > 0; j--) {
            sf_Value x = found->items[j];
            found->items[j] = found->items[j - 1];
            found->items[j - 1] = x;
        }
    for (i = j = 0; i < found->len; i++)
        if (j == 0 || !sf_streq(sf_asstr(found->items[i]), sf_asstr(found->items[j - 1])))
            found->items[j++] = found->items[i];
    found->len = j;
    if (found->len > 0) {                       /* '; did you mean ' + "'a'" + (" or 'b'")* + '?' */
        len = 15 + 1;
        for (i = 0; i < found->len; i++) {
            len = sf_addsize(S, len, sf_asstr(found->items[i])->len);
            len = sf_addsize(S, len, 2 + (i > 0 ? 4 : 0));
        }
    }
    out = sf_newstrraw(S, len);
    w = out->data;
    if (found->len > 0) {
        memcpy(w, "; did you mean ", 15);
        w += 15;
        for (i = 0; i < found->len; i++) {
            sf_Str *s = sf_asstr(found->items[i]);
            if (i > 0) {
                memcpy(w, " or ", 4);
                w += 4;
            }
            *w++ = '\'';
            memcpy(w, s->data, s->len);
            w += s->len;
            *w++ = '\'';
        }
        *w++ = '?';
    }
    sf_strfix(out);
    sf_poptemp(S, 1);
    return out;
}

static void field_not_found(sf_State *S, Node *n, sf_Obj *o, sf_Str *name) {
    /* members: the fields, then the methods (parent's first) */
    sf_Class *c = o->cls;
    sf_List *cands;
    sf_DEntry *e;
    sf_Str *hint;
    uint32_t i, k = 0;
    sf_pushtemp(S, sf_vobj(o));
    cands = sf_newlist(S, c->nfields + c->methods->count);
    sf_pushtemp(S, sf_vlist(cands));
    for (i = 0; i < c->nfields; i++)
        cands->items[cands->len++] = sf_vstr(c->fields[i]);
    while ((e = sf_dictnext(c->methods, &k)) != NULL)
        cands->items[cands->len++] = sf_vstr(e->key);
    hint = did_you_mean(S, name, cands);
    sf_pushtemp(S, sf_vstr(hint));
    sf_rterror_at(S, NLINE(n), "field '%S' not found in %S obj%S", name, c->name, hint);
}

static void no_field(sf_State *S, Node *n, sf_Value o, sf_Str *name) {
    const char *t = sf_typename(o);
    if (sf_isnilv(o))
        nil_index(S, n);
    if (sf_istag(o, SF_TCLASS))
        sf_rterror_at(S, NLINE(n), "class '%S' has no fields; use an obj field or a module-level name", sf_asclass(o)->name);
    if (sf_istag(o, SF_TLIST) || sf_istag(o, SF_TSTR)) {
        if (in_list(name, sf_istag(o, SF_TLIST) ? LIST_FUNCS : STR_FUNCS))
            sf_rterror_at(S, NLINE(n), "%s value has no field '%S'; use %S:%S(...)", t, name, src_of(S, subject(n)), name);
        if (sf_istag(o, SF_TLIST) && sf_aslist(o)->len == 0)
            sf_rterror_at(S, NLINE(n), "list value has no field '%S'; an empty dict is {=}, not {}", name);
    }
    sf_rterror_at(S, NLINE(n), "%s value has no field '%S'", t, name);
}

static sf_Value get_field(sf_State *S, Node *n, sf_Value o, sf_Str *name) {
    if (sf_istag(o, SF_TDICT)) {
        sf_Value *v = sf_dictget(sf_asdict(o), name);
        if (v != NULL)
            return *v;
        if (in_list(name, DICT_FUNCS))
            sf_rterror_at(S, NLINE(n), "key '%S' not found in dict; for the dict function use %S:%S(...)", name,
                          src_of(S, subject(n)), name);
        sf_rterror_at(S, NLINE(n), "key '%S' not found in dict", name);
    }
    if (sf_istag(o, SF_TOBJ)) {
        sf_Obj *ob = sf_asobj(o);
        int slot = sf_classslot(ob->cls, name);
        sf_Value *m;
        if (slot >= 0)
            return ob->fields[slot];
        m = sf_dictget(ob->cls->methods, name);
        if (m != NULL) {                        /* the same bound method each time (VM개발방향 7.4) */
            sf_Value *b;
            sf_Bound *nb;
            if (ob->bound == NULL) {
                sf_Dict *d = sf_newdict(S, 0);
                ob = sf_asobj(o);
                ob->bound = d;
            }
            b = sf_dictget(ob->bound, name);
            if (b != NULL && ((sf_Bound *)sf_ptr(*b))->method == *m)
                return *b;
            nb = sf_newbound(S, o, *m);
            sf_pushobj(S, nb);
            sf_dictset(S, sf_asobj(o)->bound, name, sf_vfunc(nb));
            sf_poptemp(S, 1);
            return sf_vfunc(nb);
        }
        field_not_found(S, n, ob, name);
    }
    no_field(S, n, o, name);
    return SF_NIL;
}

static void set_field(sf_State *S, Node *n, sf_Value o, sf_Str *name, sf_Value v) {
    if (sf_istag(o, SF_TDICT)) {
        dict_set(S, n, sf_asdict(o), name, v);
        return;
    }
    if (sf_istag(o, SF_TOBJ)) {
        sf_Obj *ob = sf_asobj(o);
        int slot = sf_classslot(ob->cls, name);
        if (slot >= 0) {
            ob->fields[slot] = v;
            return;
        }
        if (sf_dictget(ob->cls->methods, name) != NULL)
            sf_rterror_at(S, NLINE(n), "cannot assign to method '%S' of %S", name, ob->cls->name);
        field_not_found(S, n, ob, name);
    }
    if (sf_istag(o, SF_TCLASS))
        sf_rterror_at(S, NLINE(n), "class '%S' cannot be changed", sf_asclass(o)->name);
    no_field(S, n, o, name);
}

/* ---------------------------------------------------------------- field-site caches (1.13, 8단계) */

static SF_NOINLINE sf_FCache *new_site_caches(sf_State *S, sf_Proto *p, int64_t site) {
    /* the prototype's caches on first use, NULL when there is no memory for them. They come from the host's
       allocator directly: no collection, no error, and running without them gives the same results */
    uint32_t i, n = sf_ncache(p);
    int w;
    if (p->nocache || n == 0)
        return NULL;
    p->fcache = (sf_FCache *)sf_auxalloc(S, NULL, 0, (size_t)n * sizeof(sf_FCache));
    if (p->fcache == NULL) {
        p->nocache = 1;
        return NULL;
    }
    for (i = 0; i < n; i++) {
        p->fcache[i].slot = -1;
        p->fcache[i].dict = 0;
        p->fcache[i].next = 0;
        for (w = 0; w < SF_MWAYS; w++) {
            p->fcache[i].ver[w] = 0;
            p->fcache[i].idx[w] = 0;
        }
    }
    return &p->fcache[site];
}

static inline sf_FCache *site_cache(sf_State *S, sf_Proto *p, int64_t site) {
    /* the cache of field site `site`, NULL when there is none. Only this test is inline: the first use's
       allocation is apart, so every field instruction has no call (8단계) */
    if (p->fcache != NULL)
        return &p->fcache[site];
    return new_site_caches(S, p, site);
}

static void note_field(sf_FCache *fc, sf_Value o, sf_Str *name) {
    /* after a lookup by name: where the field or key is, for the next time */
    if (fc == NULL)
        return;
    if (sf_istag(o, SF_TOBJ)) {
        int s = sf_classslot(sf_asobj(o)->cls, name);
        if (s >= 0)
            fc->slot = s;
    } else if (sf_istag(o, SF_TDICT)) {
        sf_Dict *d = sf_asdict(o);
        sf_Value *v = sf_dictget(d, name);
        if (v != NULL)
            fc->dict = (uint32_t)((sf_DEntry *)(void *)((char *)v - offsetof(sf_DEntry, val)) - d->ents) + 1;
    }
}

#define OBJ_SLOT_HIT(fc, ob, name) ((fc)->slot >= 0 && (uint32_t)(fc)->slot < (ob)->cls->nfields \
                                    && sf_streq((ob)->cls->fields[(fc)->slot], (name)))
#define DICT_HIT(fc, d, name) ((fc)->dict != 0 && (fc)->dict <= (d)->nents && (d)->ents[(fc)->dict - 1].key != NULL \
                               && sf_streq((d)->ents[(fc)->dict - 1].key, (name)))

/* ---------------------------------------------------------------- the loop */

#define R(i) (S->stack[base + (i)])

/* the fields of an instruction word at their fixed places (4.1, sf_opcodes.h): the loop reads them directly,
   not through sf_decode's field list (8단계) */
#define WA(w)  ((int64_t)(((w) >> 7) & 0xFF))
#define WB(w)  ((int64_t)(((w) >> 16) & 0xFF))
#define WC(w)  ((int64_t)(((w) >> 24) & 0xFF))
#define WK(w)  ((int64_t)(((w) >> 15) & 1))
#define WBX(w) ((int64_t)(((w) >> 15) & SF_MAX_BX))
#define WSJ(w) ((int64_t)((w) >> 7) - SF_MAX_SJ)

static void marked(sf_State *S, sf_Frame *f, int64_t a) {
    /* 6장: a module slot or an upvalue holding the 'declared later' marker must be checked by the next
       instruction (CHKINIT of the same register); otherwise the file is damaged */
    sf_Ins nx;
    if (f->pc >= f->cl->proto->ncode)
        sf_fatal(S, "a name read before its declaration without CHKINIT");
    sf_decode(f->cl->proto->code[f->pc], &nx);
    if (nx.op != SF_OP_CHKINIT || nx.v[0] != a)
        sf_fatal(S, "a name read before its declaration without CHKINIT");
}

static void forprep_check(sf_State *S, Node *n, sf_Value v, const char *what) {
    if (!sf_isnum(v))
        sf_rterror_at(S, NLINE(n), "'for' %s must be a num (got %s)", what, sf_typename(v));
}

static SF_NOINLINE int for_stalled(sf_State *S, double i, double limit) {
    if (!isfinite(limit))
        return 0;
    if (i == limit)
        return 1;
    sf_rterror(S, "'for' step is too small to change the loop variable");
    return 0;
}

static void fill(sf_State *S, uint32_t base, int64_t a, uint32_t pos) {
    /* R(A+3) the position or key, R(A+4) the element, character or value (4.2) */
    sf_Value v = R(a);
    if (sf_istag(v, SF_TDICT)) {
        sf_Str *k = sf_asstr(sf_aslist(R(a + 2))->items[pos]);
        sf_Value *val = sf_dictget(sf_asdict(v), k);
        if (val == NULL)                        /* the loop's dict was changed under it */
            sf_fatal(S, "a for \xE2\x80\xA6 in loop lost its dict");
        R(a + 3) = sf_vstr(k);
        R(a + 4) = *val;
        return;
    }
    R(a + 3) = sf_vnum((double)pos);
    if (sf_istag(v, SF_TLIST))
        R(a + 4) = sf_aslist(v)->items[pos];
    else {
        sf_Value ch = str_char(S, sf_asstr(v), pos);
        R(a + 4) = ch;
    }
}

static uint32_t do_return(sf_State *S, uint32_t fi, uint32_t src, uint32_t n, int *leave) {
    /* RETURN: cells closed, this frame's records popped, the frame dropped, the results placed. The frame's
       entry stays in the array after nframes-- (nothing reuses it before the results are placed) */
    const sf_Frame *f = &S->frames[fi];
    uint32_t ret_a = f->ret_a;
    int32_t ret_c = f->ret_c;
    if (S->openups != NULL)
        closeupvals(S, f->base);
    while (S->nrecords > 0 && S->records[S->nrecords - 1].frame == fi)
        poprecord(S);
    S->nframes--;
    if (f->counted)
        S->depth--;
    if (f->entry) {                             /* back to the C caller: results from ret_a (a slot) */
        memmove(&S->stack[ret_a], &S->stack[src], (size_t)n * sizeof(sf_Value));
        S->stacktop = ret_a + n;
        *leave = 1;
        return n;
    }
    *leave = 0;
    if (f->ctor) {                              /* init called by CALL: the result is the object */
        S->stack[f->base] = f->obj;
        place(S, S->nframes - 1, ret_a, ret_c, f->base, 1);
    } else if (ret_c == 2) {                    /* one result, the common case (place() inline) */
        sf_Frame *cf = &S->frames[S->nframes - 1];
        S->stack[cf->base + ret_a] = n > 0 ? S->stack[src] : SF_NIL;
        cf->top = cf->base;
    } else
        place(S, S->nframes - 1, ret_a, ret_c, src, n);
    settop(S);
    return 0;
}

static int invoke(sf_State *S, uint32_t fi, int64_t a, int32_t c, sf_Value fv, uint32_t argslot,
                  uint32_t nargs, Node *n) {
    /* CALL and CALLM without self (vm.py invoke). 1: a frame was pushed in this loop */
    if (sf_isfunc(fv)) {
        sf_GC *o = (sf_GC *)sf_ptr(fv);
        if (o->type == SF_OCLOSURE) {
            uint32_t nf;
            depth_check(S);
            nf = pushframe(S, (sf_Closure *)o, argslot, nargs);
            S->frames[nf].ret_a = (uint32_t)a;
            S->frames[nf].ret_c = c;
            S->depth++;
            return 1;
        }
        if (o->type == SF_OBOUND) {             /* the object goes just below the arguments */
            sf_Bound *b = (sf_Bound *)o;
            S->stack[argslot - 1] = b->obj;
            if (sf_objtype(b->method) == SF_OCLOSURE) {
                uint32_t nf;
                depth_check(S);
                nf = pushframe(S, (sf_Closure *)sf_ptr(b->method), argslot - 1, nargs + 1);
                S->frames[nf].ret_a = (uint32_t)a;
                S->frames[nf].ret_c = c;
                S->depth++;
                return 1;
            } else {
                sf_Native *m = (sf_Native *)sf_ptr(b->method);
                uint32_t k = call_native(S, m, argslot - 1, nargs + 1, NULL);
                place(S, fi, (uint32_t)a, c, argslot - 1, k);
                return 0;
            }
        }
        if (o->type == SF_ONATIVE) {
            sf_Native *fn = (sf_Native *)o;
            uint32_t k = call_native(S, fn, argslot, nargs, n);
            place(S, fi, (uint32_t)a, c, argslot, k);
            return 0;
        }
    }
    if (sf_istag(fv, SF_TCLASS)) {
        sf_Class *cls = sf_asclass(fv);
        uint32_t dst = S->frames[fi].base + (uint32_t)a;
        sf_Value *init;
        sf_pushtemp(S, fv);
        new_object(S, cls, dst);                /* R(A) holds the object from here */
        sf_poptemp(S, 1);
        init = sf_dictget(cls->methods, S->s_init);
        if (init != NULL && sf_objtype(*init) == SF_ONATIVE) {     /* a host class's init: called here */
            sf_Native *m = (sf_Native *)sf_ptr(*init);
            sf_Value obj = S->stack[dst];
            S->stack[argslot - 1] = obj;        /* self just below the arguments (that is dst) */
            call_native(S, m, argslot - 1, nargs + 1, NULL);
            S->stack[dst] = obj;                /* the object, not what init gave back */
            place(S, fi, (uint32_t)a, c, dst, 1);
            return 0;
        }
        if (init != NULL) {                     /* init in this loop: its RETURN gives the object */
            uint32_t nf;
            sf_Value obj = S->stack[dst];
            depth_check(S);
            S->stack[argslot - 1] = obj;
            nf = pushframe(S, (sf_Closure *)sf_ptr(*init), argslot - 1, nargs + 1);
            S->frames[nf].ret_a = (uint32_t)a;
            S->frames[nf].ret_c = c;
            S->frames[nf].ctor = 1;
            S->frames[nf].obj = obj;
            S->depth++;
            return 1;
        }
        if (nargs > 0)
            sf_rterror(S, "class '%S' has no init; got %u argument%s", cls->name, nargs, nargs != 1 ? "s" : "");
        place(S, fi, (uint32_t)a, c, dst, 1);
        return 0;
    }
    cannot_call(S, fv, n);
    return 0;
}

static void out_of_steps(sf_State *S) {
    /* the tests' step budget (7.5): a damaged file may loop forever. Like the reference's Budget it is no
       Sofia error: pcall passes it on */
    sf_throwfatal(S, sf_newcstr(S, "step budget used up"));
}

/* Dispatch (8단계): one copy of every instruction's code, two ways to reach it. GCC and clang jump from the
   end of each instruction straight to the next one's code through a table (computed goto, a GNU extension:
   -Wpedantic is off for this function only); other compilers, and -DSF_GOTO=0, use the switch. */
#ifndef SF_GOTO
#if defined(__GNUC__) || defined(__clang__)
#define SF_GOTO 1
#else
#define SF_GOTO 0
#endif
#endif

#define FETCH()                                                                         \
    do {                                                                                \
        STEP_CHECK();                                                                   \
        w = code[f->pc++];                                                              \
        op = (int)(w & 0x7F);                                                           \
        COUNT_OP();                                                                     \
        a = WA(w);                  /* the fields at their places (4.1); Bx, sJ, k: WBX, WSJ, WK */ \
        b = WB(w);                                                                      \
        c = WC(w);                                                                      \
    } while (0)
#if SF_OPCOUNT
#define COUNT_OP() (S->opcount[op]++)   /* bench/bench.py --opcount (measuring only) */
#else
#define COUNT_OP() ((void)0)
#endif

/* The tests' step budget (7.5): every instruction counts, nested loops too (BudgetVM). With computed goto the
   check costs nothing without a budget: a budgeted run jumps through a table whose every entry is L_COUNT,
   which counts and goes on to the instruction (8단계); the switch checks before each instruction. */
#if SF_GOTO
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wpedantic"
#define STEP_CHECK() ((void)0)
#define VMCASE(name) L_##name
#define VMDEFAULT L_DEFAULT
#define VMNEXT do { FETCH(); goto *disp[op]; } while (0)
#define VMBEGIN FETCH(); goto *disp[op];
#define VMEND
#else
#define STEP_CHECK()                                                                    \
    do {                                                                                \
        if (limited && ++S->steps > S->steplimit)                                       \
            out_of_steps(S);                                                            \
    } while (0)
#define VMCASE(name) case SF_OP_##name
#define VMDEFAULT default
#define VMNEXT break
#define VMBEGIN for (;;) { FETCH(); switch (op) {
#define VMEND }}
#endif

static uint32_t execute(sf_State *S) {
    /* The running frame is kept in locals (8단계) and read again only after an instruction that can change
       the frames: CALL, CALLM and TOSTR (a frame pushed here, or code run that may grow the frame array)
       and RETURN. Every other instruction runs no Sofia code. The pc stays in the frame (f->pc): messages,
       tracebacks and nested calls read it there. */
    const int limited = S->limited;
    uint32_t fi, base;
    sf_Frame *f;
    sf_Proto *p;
    const uint32_t *code;
#define RELOAD() do { fi = S->nframes - 1; f = &S->frames[fi]; p = f->cl->proto; base = f->base; code = p->code; } while (0)
    uint32_t w;
    int op;
    int64_t a, b, c;
    sf_Value xo, yo;                            /* the two operands of an arithmetic or comparison instruction */
#if SF_GOTO
    static const void *const labels[128] = {    /* by instruction number; the rest: no such instruction */
#define SF_LABEL(name, fields, kinds) &&L_##name,
        SF_OPCODES(SF_LABEL)
#undef SF_LABEL
#define D8 &&L_DEFAULT, &&L_DEFAULT, &&L_DEFAULT, &&L_DEFAULT, &&L_DEFAULT, &&L_DEFAULT, &&L_DEFAULT, &&L_DEFAULT,
        D8 D8 D8 D8 D8 D8 D8 &&L_DEFAULT, &&L_DEFAULT, &&L_DEFAULT, &&L_DEFAULT, &&L_DEFAULT, &&L_DEFAULT,
        &&L_DEFAULT
#undef D8
    };
    static const void *const counting[128] = {  /* a step budget: every instruction through L_COUNT */
#define C8 &&L_COUNT, &&L_COUNT, &&L_COUNT, &&L_COUNT, &&L_COUNT, &&L_COUNT, &&L_COUNT, &&L_COUNT,
        C8 C8 C8 C8 C8 C8 C8 C8 C8 C8 C8 C8 C8 C8 C8 C8
#undef C8
    };
    const void *const *const disp = limited ? counting : labels;
    _Static_assert(SF_NOPS + 63 == 128, "the label table has 128 entries");
#endif
    RELOAD();
    VMBEGIN
        VMCASE(MOVE):
            R(a) = R(b);
            VMNEXT;
        VMCASE(LOADK):
            R(a) = p->consts[WBX(w)];
            VMNEXT;
        VMCASE(LOADNIL): {
            int64_t i;
            for (i = 0; i < b; i++)
                R(a + i) = SF_NIL;
            VMNEXT;
        }
        VMCASE(LOADBOOL):
            R(a) = sf_vbool(b);
            VMNEXT;
        VMCASE(LOADUNINIT):
            R(a) = SF_UNINIT;
            VMNEXT;
        VMCASE(GETUPVAL): {
            sf_Cell *cell = f->cl->ups[b];
            sf_Value v = cell->open ? S->stack[cell->slot] : cell->closed;
            R(a) = v;
            if (v == SF_UNINIT)
                marked(S, f, a);
            VMNEXT;
        }
        VMCASE(SETUPVAL): {
            sf_Cell *cell = f->cl->ups[b];
            if (cell->open)
                S->stack[cell->slot] = R(a);
            else
                cell->closed = R(a);
            VMNEXT;
        }
        VMCASE(GETMOD): {
            sf_Value v = p->module->slots[WBX(w)];
            R(a) = v;
            if (v == SF_UNINIT)
                marked(S, f, a);
            VMNEXT;
        }
        VMCASE(SETMOD):
            p->module->slots[WBX(w)] = R(a);
            VMNEXT;
        VMCASE(GETIMPORT): {
            const sf_Import *e = &p->module->imports[WBX(w)];
            if (e->kind == 1)
                R(a) = e->value;
            else {
                sf_Value v = p->module->prog->mods[e->mod]->slots[e->slot];   /* the live value (1.5) */
                R(a) = v;
                if (v == SF_UNINIT)
                    marked(S, f, a);
            }
            VMNEXT;
        }
        VMCASE(GETBUILTIN):
            R(a) = p->module->symvals[WBX(w)];
            VMNEXT;
        VMCASE(CHKINIT):
            if (R(a) == SF_UNINIT) {
                Node n = node_of(S);           /* the name and its kind come from the record (2.3) */
                if (ND(&n)->cls)
                    sf_rterror_at(S, NLINE(&n), "class '%S' used before its declaration", ND(&n)->name);
                sf_rterror_at(S, NLINE(&n), "'%S' used before its declaration", ND(&n)->name);
            }
            VMNEXT;
        VMCASE(ADDK): VMCASE(SUBK): VMCASE(MULK): VMCASE(DIVK): VMCASE(IDIVK): VMCASE(MODK):
            /* K(C) is a number (6장); k = 1: it is the left operand (the source order, for messages) */
            xo = R(b);
            yo = p->consts[c];
            if (WK(w)) {
                sf_Value t = xo;
                xo = yo;
                yo = t;
            }
            op -= SF_OP_ADDK - SF_OP_ADD;
            goto arith_xy;
        VMCASE(ADD): VMCASE(SUB): VMCASE(MUL): VMCASE(DIV): VMCASE(IDIV): VMCASE(MOD):
            xo = R(b);
            yo = R(c);
        arith_xy: {
            /* numbers in the loop (8단계); everything else, and every rule about zero, in arith() */
            static const char ops[] = {'+', '-', '*', '/', 'f', '%'};
            sf_Value x = xo, y = yo;
            if (sf_isnum(x) && sf_isnum(y)) {
                double u = sf_tonum(x), v = sf_tonum(y);
                if (op == SF_OP_ADD) {
                    R(a) = sf_vnum(u + v);
                    VMNEXT;
                }
                if (op == SF_OP_SUB) {
                    R(a) = sf_vnum(u - v);
                    VMNEXT;
                }
                if (op == SF_OP_MUL) {
                    R(a) = sf_vnum(u * v);
                    VMNEXT;
                }
                if (op == SF_OP_DIV && v != 0) {
                    R(a) = sf_vnum(u / v);
                    VMNEXT;
                }
                if (op == SF_OP_IDIV && v != 0) {
                    /* arith()'s floor(u / v) without a libm call: below 2^52 the integer part, one less for a
                       negative fraction (an integer's double is never -0, so -0 becomes 0 as there); beyond
                       2^52, inf and nan the quotient is its own floor (8단계) */
                    double q = u / v;
                    if (q >= -4503599627370496.0 && q < 4503599627370496.0) {
                        int64_t qi = (int64_t)q;
                        q = (double)(q < (double)qi ? qi - 1 : qi);
                    }
                    R(a) = sf_vnum(q);
                    VMNEXT;
                }
                if (op == SF_OP_MOD && v >= 1) {
                    if (u == 0) {               /* 0 % v and -0 % v: the zero itself, as arith() (0 - 0 * v) */
                        R(a) = x;
                        VMNEXT;
                    }
                    if (u >= 1 && u < 9007199254740992.0 && v < 9007199254740992.0 && u == (double)(int64_t)u
                        && v == (double)(int64_t)v) {
                        /* whole numbers: a - floor(a / b) * b is exact there (floor(a / b) cannot round to the
                           next whole number below 2^53), so the remainder of the integers is the same value.
                           Below 2^32 a 32-bit division: several times faster on x86-64, and 32-bit cores
                           have no 64-bit one (8단계) */
                        int64_t iu = (int64_t)u, iv = (int64_t)v;
                        if (((uint64_t)iu | (uint64_t)iv) <= UINT32_MAX)
                            R(a) = sf_vnum((double)((uint32_t)iu % (uint32_t)iv));
                        else
                            R(a) = sf_vnum((double)(iu % iv));
                        VMNEXT;
                    }
                }
            }
            {
                Node n = node_of(S);
                R(a) = sf_vnum(arith(S, &n, ops[op - SF_OP_ADD], x, y));
            }
            VMNEXT;
        }
        VMCASE(UNM): {
            sf_Value v = R(b);
            if (!sf_isnum(v)) {
                Node n = node_of(S);
                sf_rterror_at(S, NLINE(&n), "cannot negate %s%s", sf_typename(v),
                              sf_istag(v, SF_TSTR) ? "; convert with toNum()" : "");
            }
            R(a) = sf_vnum(-sf_tonum(v));
            VMNEXT;
        }
        VMCASE(NOT):
            R(a) = sf_vbool(!sf_truthy(R(b)));
            VMNEXT;
        /* A comparison whose result the next instruction TESTs (if x < 3 then): that TEST and its JMP are done
           here as well, one dispatch for three (8단계). Not with the step budget (each is a step there, as in
           the reference) or in the counting build. The result is still written to R(A). */
#if SF_OPCOUNT
#define FUSE_TEST(t) ((void)0)
#else
#define FUSE_TEST(t)                                                                        do {                                                                                        uint32_t nx = code[f->pc];      /* (a comparison is never the last instruction) */         if (!limited && (nx & 0x7F) == SF_OP_TEST && WA(nx) == a) {                                 f->pc++;                                                                                if ((t) != (WK(nx) != 0))                                                                   f->pc++;                                                                            else                                                                                        f->pc = (uint32_t)((int64_t)f->pc + 1 + WSJ(code[f->pc]));                     }                                                                                   } while (0)
#endif
        VMCASE(EQK):
            xo = R(b);
            yo = p->consts[c];
            goto eq_xy;
        VMCASE(EQ):
            xo = R(b);
            yo = R(c);
        eq_xy: {
            sf_Value x = xo, y = yo;
            int r = sf_isnum(x) && sf_isnum(y) ? sf_tonum(x) == sf_tonum(y) : sf_equal(S, x, y);
            r = WK(w) ? !r : r;
            R(a) = sf_vbool(r);
            FUSE_TEST(r);
            VMNEXT;
        }
        VMCASE(LTK): VMCASE(LEK):
            xo = R(b);
            yo = p->consts[c];
            op = op == SF_OP_LTK ? SF_OP_LT : SF_OP_LE;
            goto cmp_xy;
        VMCASE(LT): VMCASE(LE):
            xo = R(b);
            yo = R(c);
        cmp_xy: {
            int cop = (op == SF_OP_LT ? 0 : 1) + (WK(w) ? 2 : 0), r;
            sf_Value x = xo, y = yo;
            if (sf_isnum(x) && sf_isnum(y)) {
                double u = sf_tonum(x), v = sf_tonum(y);
                r = cop == 0 ? u < v : cop == 1 ? u <= v : cop == 2 ? u > v : u >= v;
            } else {
                Node n = node_of(S);
                r = compare(S, &n, cop, x, y);
            }
            R(a) = sf_vbool(r);
            FUSE_TEST(r);
            VMNEXT;
        }
        VMCASE(TOSTR): {
            sf_Str *s = sf_tostr(S, R(b));
            R(a) = sf_vstr(s);
            RELOAD();                           /* a toStr method may have run */
            VMNEXT;
        }
        VMCASE(CONCAT): {
            uint64_t len = 0;
            int64_t i;
            sf_Str *s;
            char *out;
            for (i = 0; i < c; i++)
                len += sf_asstr(R(b + i))->len;
            if (len > UINT32_MAX)
                sf_throw(S, S->oom);
            s = sf_newstrraw(S, (size_t)len);
            out = s->data;
            for (i = 0; i < c; i++) {
                sf_Str *x = sf_asstr(R(b + i));
                memcpy(out, x->data, x->len);
                out += x->len;
            }
            sf_strfix(s);
            R(a) = sf_vstr(s);
            VMNEXT;
        }
#if SF_STOPCHECK && defined(SF_LOOP_SERVICE)
/* An opt-in board service may make protected calls and grow the frame array.
   Run only on loop edges, with operands rooted, and reload the cached frame. */
#define STOP_CHECK() do {                                      \
    if (S->stop_req) sf_stopnow(S);                            \
    if (++S->service_count == 0) {                             \
        if (SF_LOOP_SERVICE(S) != 0) sf_rethrow(S);            \
        RELOAD();                                              \
        if (S->stop_req) sf_stopnow(S);                        \
    }                                                          \
} while (0)
#elif SF_STOPCHECK
#define STOP_CHECK() do { if (S->stop_req) sf_stopnow(S); } while (0)
#else
#define STOP_CHECK() ((void)0)
#endif

        VMCASE(JMP): {
            int64_t off = WSJ(w);
            if (off < 0)
                STOP_CHECK();
            f->pc = (uint32_t)((int64_t)f->pc + off);
            VMNEXT;
        }
        /* TEST, TESTSET, TESTNIL: skip the next instruction or not. The verifier puts a JMP there (6.2), so
           when it is not skipped it is taken here at once, one dispatch fewer (8단계). With the step budget
           (and in the counting build) the JMP runs as its own step, as in the reference */
#if SF_OPCOUNT
#define TAKE_JMP() ((void)0)
#else
#define TAKE_JMP()                                                                      \
    do {                                                                                \
        if (!limited) {                                                                 \
            int64_t off_ = WSJ(code[f->pc]);                                            \
            if (off_ < 0)                                                               \
                STOP_CHECK();                                                           \
            f->pc = (uint32_t)((int64_t)f->pc + 1 + off_);                              \
        }                                                                               \
    } while (0)
#endif
        VMCASE(TEST):
            if (sf_truthy(R(a)) != (WK(w) != 0))
                f->pc++;
            else
                TAKE_JMP();
            VMNEXT;
        VMCASE(TESTSET): {
            sf_Value v = R(b);
            if (sf_truthy(v) == (WK(w) != 0)) {
                R(a) = v;
                TAKE_JMP();
            } else
                f->pc++;
            VMNEXT;
        }
        VMCASE(TESTNIL):
            if (sf_isnilv(R(a)) != (WK(w) != 0))
                f->pc++;
            else
                TAKE_JMP();
            VMNEXT;
        VMCASE(CLOSE):
            closeupvals(S, base + (uint32_t)a);
            VMNEXT;
        VMCASE(FORPREP): {
            Node n = node_of(S);
            double start, stop, step;
            char num[32];
            forprep_check(S, &n, R(a), "start");
            forprep_check(S, &n, R(a + 1), "end");
            forprep_check(S, &n, R(a + 2), "step");
            start = sf_tonum(R(a));
            stop = sf_tonum(R(a + 1));
            step = sf_tonum(R(a + 2));
            if (step == 0)
                sf_rterror_at(S, NLINE(&n), "'for' step cannot be 0");
            if (!isfinite(start)) {
                sf_fmtnum(start, num, sizeof num);
                sf_rterror_at(S, NLINE(&n), "'for' start must be a finite num (got %s)", num);
            }
            if (!isfinite(step)) {
                sf_fmtnum(step, num, sizeof num);
                sf_rterror_at(S, NLINE(&n), "'for' step must be a finite num (got %s)", num);
            }
            if (stop != stop)
                sf_rterror_at(S, NLINE(&n), "'for' end cannot be nan");
            if (step > 0 ? start <= stop : start >= stop)
                R(a + 3) = R(a);
            else
                f->pc += (uint32_t)WBX(w);
            VMNEXT;
        }
        VMCASE(FORLOOP): {
            double i = sf_tonum(R(a)) + sf_tonum(R(a + 2));
            if (i == sf_tonum(R(a)) && for_stalled(S, i, sf_tonum(R(a + 1))))
                VMNEXT;
            R(a) = sf_vnum(i);
            if (sf_tonum(R(a + 2)) > 0 ? i <= sf_tonum(R(a + 1)) : i >= sf_tonum(R(a + 1))) {
                STOP_CHECK();
                R(a + 3) = R(a);
                f->pc -= (uint32_t)WBX(w);
            }
            VMNEXT;
        }
        VMCASE(ITERPREP1): VMCASE(ITERPREP2): {
            sf_Value v = R(a);
            Node n = node_of(S);
            uint32_t length = 0;
            if (sf_istag(v, SF_TLIST))
                length = sf_aslist(v)->len;
            else if (sf_istag(v, SF_TDICT)) {
                sf_Dict *d = sf_asdict(v);
                sf_List *keys;
                sf_DEntry *e;
                uint32_t k = 0;
                if (op != SF_OP_ITERPREP2)
                    sf_rterror_at(S, NLINE(&n), "a dict needs two loop names; use for k, v in d, or for k in d:keys()");
                keys = sf_newlist(S, d->count);     /* the keys now (vm.py: list(v.d.keys())) */
                while ((e = sf_dictnext(d, &k)) != NULL)
                    keys->items[keys->len++] = sf_vstr(e->key);
                R(a + 2) = sf_vlist(keys);
                length = keys->len;
            } else if (sf_istag(v, SF_TSTR))
                length = sf_asstr(v)->nchars;
            else if (sf_isfunc(v)) {
                const sf_Ref *ex = subject(&n);
                sf_rterror_at(S, NLINE(&n), "cannot loop over a func; did you mean %S()?", src_of(S, ex));
            } else
                sf_rterror_at(S, NLINE(&n), "cannot loop over %s %s", sf_istag(v, SF_TOBJ) ? "an" : "a",
                              sf_typename(v));
            pushrecord(S, v);                  /* every target, strings too (1.10) */
            R(a + 1) = sf_vnum(0);
            if (!sf_istag(v, SF_TDICT))
                R(a + 2) = sf_vnum((double)length);
            if (length == 0) {
                f = &S->frames[fi];
                f->pc += (uint32_t)WBX(w);
                VMNEXT;
            }
            fill(S, base, a, 0);
            R(a + 1) = sf_vnum(1);
            VMNEXT;
        }
        VMCASE(ITERNEXT): {
#ifdef SF_LOOP_SERVICE
            STOP_CHECK(); /* service may mutate the collection before we sample it */
#endif
            sf_Value v = R(a);
            uint32_t pos = (uint32_t)sf_tonum(R(a + 1)), len;
            if (sf_istag(v, SF_TLIST))
                len = sf_aslist(v)->len;
            else if (sf_istag(v, SF_TDICT))
                len = sf_aslist(R(a + 2))->len;
            else
                len = sf_asstr(v)->nchars;
            if (pos < len) {
#ifndef SF_LOOP_SERVICE
                STOP_CHECK();
#endif
                fill(S, base, a, pos);
                R(a + 1) = sf_vnum((double)pos + 1);
                f = &S->frames[fi];
                f->pc -= (uint32_t)WBX(w);
            }
            VMNEXT;
        }
        VMCASE(ITEREND):
            poprecord(S);
            VMNEXT;
        VMCASE(NEWLIST): {
            sf_List *l = sf_newlist(S, (uint32_t)b);
            R(a) = sf_vlist(l);
            VMNEXT;
        }
        VMCASE(NEWDICT): {
            sf_Dict *d = sf_newdict(S, (uint32_t)b);
            R(a) = sf_vdict(d);
            VMNEXT;
        }
        VMCASE(SETLIST): {
            uint32_t from = base + (uint32_t)a + 1, to = b ? from + (uint32_t)b : f->top, i;
            for (i = from; i < to; i++)
                sf_listpush(S, sf_aslist(S->stack[base + (uint32_t)a]), S->stack[i]);
            if (b == 0) {                       /* the open results are used */
                f = &S->frames[fi];
                f->top = f->base;
                settop(S);
            }
            VMNEXT;
        }
        VMCASE(DICTADD): {
            Node n = node_of(S);
            sf_Value key = WK(w) ? p->consts[b] : R(b), v = R(c);
            sf_Dict *d = sf_asdict(R(a));
            if (!sf_istag(key, SF_TSTR))           /* 명세 2.4: checked when the pair is put in */
                sf_rterror_at(S, NLINE(&n), "dict key must be a str (got %s)", sf_typename(key));
            if (sf_dictget(d, sf_asstr(key)) != NULL)
                sf_rterror_at(S, NLINE(&n), "duplicate key '%S' in dict literal", sf_asstr(key));
            if (sf_isnilv(v))
                sf_rterror_at(S, NLINE(&n), "cannot store nil at key '%S' in dict literal; leave the key out", sf_asstr(key));
            sf_dictset(S, d, sf_asstr(key), v);
            VMNEXT;
        }
        VMCASE(LOCK): {
            Node n = node_of(S);
            sf_Value v = R(a);
            if (sf_istag(v, SF_TLIST)) {
                sf_List *l = sf_aslist(v);
                uint32_t i;
                for (i = 0; i < l->len; i++) {
                    sf_Value x = l->items[i];
                    if (sf_istag(x, SF_TLIST) || sf_istag(x, SF_TDICT) || sf_istag(x, SF_TOBJ))
                        sf_rterror_at(S, NLINE(&n), "cannot store %s at index %u in const list '%S'; use let", article(x), i,
                                      ND(&n)->name);
                }
                l->locked = 1;
            } else {
                sf_Dict *d = sf_asdict(v);
                sf_DEntry *e;
                uint32_t k = 0;
                while ((e = sf_dictnext(d, &k)) != NULL)
                    if (sf_istag(e->val, SF_TLIST) || sf_istag(e->val, SF_TDICT) || sf_istag(e->val, SF_TOBJ))
                        sf_rterror_at(S, NLINE(&n), "cannot store %s at key '%S' in const dict '%S'; use let", article(e->val),
                                      e->key, ND(&n)->name);
                d->locked = 1;
            }
            VMNEXT;
        }
        VMCASE(CHKCONST): {
            sf_Value v = R(a);
            if (sf_istag(v, SF_TLIST) || sf_istag(v, SF_TDICT) || sf_istag(v, SF_TOBJ)) {
                Node n = node_of(S);
                if (sf_istag(v, SF_TOBJ))
                    sf_rterror_at(S, NLINE(&n), "cannot initialize const '%S' with an obj; use let", ND(&n)->name);
                sf_rterror_at(S, NLINE(&n), "cannot initialize const '%S' with a non-literal %s; use let", ND(&n)->name,
                              sf_typename(v));
            }
            VMNEXT;
        }
        VMCASE(CLOSURE): {
            sf_Closure *cl = make_closure(S, p->protos[WBX(w)], NULL);
            R(a) = sf_vfunc(cl);
            VMNEXT;
        }
        VMCASE(CLASS): {
            const sf_ClassDesc *desc = &p->classes[WBX(w)];
            sf_Class *parent = NULL, *cls;
            uint32_t k;
            if (desc->has_parent) {
                sf_Value pv = R(a + 1);
                if (!sf_istag(pv, SF_TCLASS))
                    sf_rterror_at(S, desc->line, "class '%S': parent is not a class (got %s)", desc->name, sf_typename(pv));
                parent = sf_asclass(pv);
            }
            cls = sf_newclass(S, desc->name, parent);
            sf_pushtemp(S, sf_vclass(cls));
            if (parent != NULL) {               /* 명세 6.3: always checked here (once per class) */
                for (k = 0; k < desc->nfields; k++)
                    if (sf_classslot(parent, desc->fields[k].name) >= 0
                        || sf_dictget(parent->methods, desc->fields[k].name) != NULL)
                        sf_rterror_at(S, desc->line, "duplicate member '%S' in class '%S'", desc->fields[k].name,
                                      desc->name);
                for (k = 0; k < desc->nmethods; k++)
                    if (sf_classslot(parent, desc->methods[k].name) >= 0)
                        sf_rterror_at(S, desc->line, "duplicate member '%S' in class '%S'", desc->methods[k].name,
                                      desc->name);
            }
            for (k = 0; k < desc->nfields; k++)
                sf_classaddfield(S, cls, desc->fields[k].name);
            for (k = 0; k < desc->nmethods; k++) {
                sf_Closure *m = make_closure(S, p->protos[desc->methods[k].n], cls);
                sf_pushobj(S, m);
                sf_dictset(S, cls->methods, desc->methods[k].name, sf_vfunc(m));
                sf_poptemp(S, 1);
            }
            for (k = 0; k < desc->ndefaults; k++) {
                sf_Closure *d = make_closure(S, p->protos[desc->defaults[k]], cls);
                sf_pushobj(S, d);
                sf_classadddefault(S, cls, sf_vfunc(d));
                sf_poptemp(S, 1);
            }
            sf_poptemp(S, 1);
            S->stack[S->frames[fi].base + (uint32_t)a] = sf_vclass(cls);
            VMNEXT;
        }
        VMCASE(GETINDEX): {
            sf_Value o = R(b), k = R(c);
            if (sf_istag(o, SF_TLIST) && sf_isnum(k)) {         /* a whole index in range (8단계) */
                sf_List *l = sf_aslist(o);
                double x = sf_tonum(k);
                if (x >= 0 && x < (double)l->len && x == (double)(uint32_t)x) {
                    R(a) = l->items[(uint32_t)x];
                    VMNEXT;
                }
            }
            {
                Node n = node_of(S);
                sf_Value v = get_index(S, &n, o, k);
                R(a) = v;
            }
            VMNEXT;
        }
        VMCASE(SETINDEX): {
            sf_Value o = R(a), k = R(b);
            if (sf_istag(o, SF_TLIST) && sf_isnum(k) && !sf_aslist(o)->locked) {   /* the lock first, as set_index */
                sf_List *l = sf_aslist(o);
                double x = sf_tonum(k);
                if (x >= 0 && x < (double)l->len && x == (double)(uint32_t)x) {
                    l->items[(uint32_t)x] = R(c);
                    VMNEXT;
                }
            }
            {
                Node n = node_of(S);
                set_index(S, &n, o, k, R(c));
            }
            VMNEXT;
        }
        VMCASE(GETFIELD): {
            sf_Value o = R(b);
            sf_Str *name = p->fields[c];
            sf_FCache *fc = site_cache(S, p, c);
            if (fc != NULL && sf_istag(o, SF_TOBJ) && OBJ_SLOT_HIT(fc, sf_asobj(o), name)) {
                R(a) = sf_asobj(o)->fields[fc->slot];
                VMNEXT;
            }
            if (fc != NULL && sf_istag(o, SF_TDICT) && DICT_HIT(fc, sf_asdict(o), name)) {
                R(a) = sf_asdict(o)->ents[fc->dict - 1].val;
                VMNEXT;
            }
            {
                Node n = node_of(S);
                sf_Value v = get_field(S, &n, o, name);
                R(a) = v;
                note_field(fc, o, name);        /* (no allocation since get_field: o is still the object) */
            }
            VMNEXT;
        }
        VMCASE(SETFIELD): {
            sf_Value o = R(a), v = R(c);
            sf_Str *name = p->fields[b];
            sf_FCache *fc = site_cache(S, p, b);
            if (fc != NULL && sf_istag(o, SF_TOBJ) && OBJ_SLOT_HIT(fc, sf_asobj(o), name)) {
                sf_asobj(o)->fields[fc->slot] = v;
                VMNEXT;
            }
            if (fc != NULL && sf_istag(o, SF_TDICT) && !sf_asdict(o)->locked && !sf_isnilv(v)
                && DICT_HIT(fc, sf_asdict(o), name)) {          /* a key it has: no new key, no lock, no nil */
                sf_asdict(o)->ents[fc->dict - 1].val = v;
                VMNEXT;
            }
            {
                Node n = node_of(S);
                set_field(S, &n, o, name, v);
                note_field(fc, o, name);
            }
            VMNEXT;
        }
        VMCASE(GETSLOT): VMCASE(SETSLOT): {
            sf_Value o = op == SF_OP_GETSLOT ? R(b) : R(a);
            int64_t s = op == SF_OP_GETSLOT ? c : b;
            if (!sf_istag(o, SF_TOBJ) || s >= sf_asobj(o)->cls->nfields)   /* 6장: checked when it runs */
                sf_fatal(S, "GETSLOT/SETSLOT on a value without that slot");
            if (op == SF_OP_GETSLOT)
                R(a) = sf_asobj(o)->fields[s];
            else
                sf_asobj(o)->fields[s] = R(c);
            VMNEXT;
        }
        VMCASE(CALL): {
            Node n = node_of(S);
            uint32_t argslot = base + (uint32_t)a + 1;
            uint32_t nargs = b ? (uint32_t)b - 1 : f->top - argslot;
            invoke(S, fi, a, (int32_t)c, R(a), argslot, nargs, &n);
            if (S->frames[S->nframes - 1].cl != NULL && S->nframes - 1 == fi)
                settop(S);
            RELOAD();
            VMNEXT;
        }
        VMCASE(GETMETHOD): {
            sf_Value o = R(b);                  /* read first: B may be A */
            sf_Str *name = p->fields[c];
            sf_FCache *fc = site_cache(S, p, c);
            if (sf_istag(o, SF_TOBJ)) {
                sf_Obj *ob = sf_asobj(o);
                sf_Class *k = ob->cls;
                int slot;
                sf_Value *m;
                if (fc != NULL) {               /* a field first (the language's rule), then a method */
                    int wy = 0;
                    if (OBJ_SLOT_HIT(fc, ob, name)) {
                        R(a) = ob->fields[fc->slot];
                        R(a + 1) = SF_NOSELF;
                        VMNEXT;
                    }
                    while (wy < SF_MWAYS && fc->ver[wy] != k->ver)
                        wy++;
                    if (wy < SF_MWAYS) {        /* this class, and the name is no field of it */
                        R(a) = k->methods->ents[fc->idx[wy]].val;
                        R(a + 1) = o;
                        VMNEXT;
                    }
                }
                slot = sf_classslot(k, name);
                if (slot >= 0) {
                    if (fc != NULL)
                        fc->slot = slot;
                    R(a) = ob->fields[slot];
                    R(a + 1) = SF_NOSELF;
                    VMNEXT;
                }
                m = sf_dictget(k->methods, name);
                if (m == NULL) {
                    Node n = node_of(S);
                    field_not_found(S, &n, ob, name);
                }
                if (fc != NULL) {
                    uint32_t wy = fc->next++ % SF_MWAYS;
                    fc->ver[wy] = k->ver;
                    fc->idx[wy] = (uint32_t)((sf_DEntry *)(void *)((char *)m - offsetof(sf_DEntry, val)) - k->methods->ents);
                }
                R(a) = *m;
                R(a + 1) = o;
                VMNEXT;
            }
            {
                Node n = node_of(S);
                sf_Value v = get_field(S, &n, o, name);
                R(a) = v;
                R(a + 1) = SF_NOSELF;
            }
            VMNEXT;
        }
        VMCASE(GETCOLON): {
            Node n;
            sf_Value o = R(b);
            int tj = sf_istag(o, SF_TSTR) ? 0 : sf_istag(o, SF_TLIST) ? 1 : sf_istag(o, SF_TDICT) ? 2 : -1;
            if (tj >= 0 && !sf_isnilv(S->colontab[tj][c])) {    /* by number, no lookup (8단계) */
                R(a + 1) = o;
                R(a) = S->colontab[tj][c];
                VMNEXT;
            }
            n = node_of(S);
            sf_Str *name = sf_asstr(S->colonnames->items[c]);   /* the fixed name table (4.2) */
            const char *t = sf_typename(o);
            int ti = sf_istag(o, SF_TSTR) ? 0 : sf_istag(o, SF_TLIST) ? 1 : sf_istag(o, SF_TDICT) ? 2 : -1;
            sf_Value *fn;
            if (sf_istag(o, SF_TOBJ)) {
                if (ND(&n) != NULL && ND(&n)->recv != NULL)
                    sf_rterror_at(S, NLINE(&n), "obj value cannot use ':'; use %S.%S(...)", ND(&n)->recv, name);
                sf_rterror_at(S, NLINE(&n), "obj value cannot use ':'; use x.%S(...)", name);
            }
            if (ti < 0)
                sf_rterror_at(S, NLINE(&n), "%s value has no functions", t);
            fn = sf_dictget(S->colon[ti], name);
            if (fn == NULL)
                sf_rterror_at(S, NLINE(&n), "%s value has no function '%S'", t, name);
            R(a + 1) = o;
            R(a) = *fn;
            VMNEXT;
        }
        VMCASE(GETSUPER): {
            sf_Value cv = R(a), me = R(a + 1);
            sf_Str *name = sf_asstr(p->consts[WBX(w)]);
            sf_Class *cls, *k, *parent;
            sf_Value *m;
            if (!sf_istag(cv, SF_TCLASS) || sf_asclass(cv)->parent == NULL)   /* 6.3 */
                sf_fatal(S, "GETSUPER without a class that has a parent");
            cls = sf_asclass(cv);
            k = sf_istag(me, SF_TOBJ) ? sf_asobj(me)->cls : NULL;
            while (k != NULL && k != cls)
                k = k->parent;
            if (k == NULL)
                sf_fatal(S, "GETSUPER without an object of that class");
            parent = cls->parent;
            m = sf_dictget(parent->methods, name);
            if (m == NULL) {
                Node n = node_of(S);
                sf_rterror_at(S, NLINE(&n), "method '%S' not found in parent class '%S'", name, parent->name);
            }
            R(a) = *m;
            VMNEXT;
        }
        VMCASE(CALLM): {
            Node n = node_of(S);
            sf_Value fv = R(a), recv = R(a + 1);
            uint32_t argslot = base + (uint32_t)a + 2;
            uint32_t nargs = b ? (b > 2 ? (uint32_t)b - 2 : 0) : f->top - argslot;
            if (recv == SF_NOSELF)
                invoke(S, fi, a, (int32_t)c, fv, argslot, nargs, &n);
            else if (sf_isfunc(fv) && sf_objtype(fv) == SF_ONATIVE && (((sf_GC *)sf_ptr(fv))->flags & 1)) {
                /* a str/list/dict function: the receiver is argument 0; its messages' names come from
                   the instruction's record when they are needed (sf_calldisplay) */
                uint32_t k = call_native(S, (sf_Native *)sf_ptr(fv), argslot - 1, nargs + 1, &n);
                place(S, fi, (uint32_t)a, (int32_t)c, argslot - 1, k);
            } else if (sf_isfunc(fv) && sf_objtype(fv) == SF_OCLOSURE) {
                uint32_t nf;
                depth_check(S);
                nf = pushframe(S, (sf_Closure *)sf_ptr(fv), argslot - 1, nargs + 1);
                S->frames[nf].ret_a = (uint32_t)a;
                S->frames[nf].ret_c = (int32_t)c;
                S->depth++;
            } else {                            /* a host class's native method */
                sf_Native *m = (sf_Native *)sf_ptr(fv);
                uint32_t k = call_native(S, m, argslot - 1, nargs + 1, NULL);
                place(S, fi, (uint32_t)a, (int32_t)c, argslot - 1, k);
            }
            if (S->nframes - 1 == fi)
                settop(S);
            RELOAD();
            VMNEXT;
        }
        VMCASE(RETURN): {
            uint32_t src = base + (uint32_t)a;
            uint32_t n = b ? (uint32_t)b - 1 : f->top - src;
            int leave;
            uint32_t k = do_return(S, fi, src, n, &leave);
            if (leave)
                return k;
            RELOAD();
            VMNEXT;
        }
#if SF_GOTO
        L_COUNT:                                /* (a step budget) the instruction just fetched counts */
            if (++S->steps > S->steplimit) {
                f->pc--;                        /* (where the switch's check stops: before the fetch) */
                out_of_steps(S);
            }
            goto *labels[op];
#endif
        VMDEFAULT:
            sf_fatal(S, "no such instruction");
    VMEND
    return 0;                                   /* (not reached) */
}
#if SF_GOTO
#pragma GCC diagnostic pop
#endif
#undef VMCASE
#undef VMDEFAULT
#undef VMNEXT
#undef VMBEGIN
#undef VMEND

/* ---------------------------------------------------------------- running a program */

static void run_body(sf_State *S, sf_Module *m) {
    /* the module body: an entry frame, not counted (vm.py run(..., body=True)) */
    sf_Closure *cl;
    uint32_t slot = S->stacktop, fi;
    ccall_check(S);
    cl = sf_newclosure(S, m->proto, 0);
    sf_growtop(S, (uint64_t)slot + 1);
    S->stack[slot] = sf_vfunc(cl);
    fi = pushframe(S, cl, slot + 1, 0);
    S->frames[fi].counted = 0;
    S->frames[fi].ret_a = slot;
    enter(S);
    S->stacktop = slot;
}

void sf_run(sf_State *S, sf_Program *pr) {
    /* every module after the ones it imports (1.8, vm.py execute_module), then the start file's func main
       (명세 7.6). The work stack is a list (module number, next import) so an error leaves nothing to free. */
    sf_List *todo;
    sf_Module *start = pr->mods[0];
    S->program = pr;
    todo = sf_newlist(S, 0);
    sf_pushtemp(S, sf_vlist(todo));
    if (!start->executed) {
        start->executed = 1;
        sf_listpush(S, todo, sf_vnum(0));
        sf_listpush(S, todo, sf_vnum(0));
    }
    while (todo->len > 0) {
        sf_Module *m = pr->mods[(uint32_t)sf_tonum(todo->items[todo->len - 2])];
        uint32_t next = (uint32_t)sf_tonum(todo->items[todo->len - 1]);
        if (next < m->ndeps) {
            uint32_t di = m->deps[next];
            todo->items[todo->len - 1] = sf_vnum((double)next + 1);
            if (!pr->mods[di]->executed) {
                pr->mods[di]->executed = 1;
                sf_listpush(S, todo, sf_vnum((double)di));
                sf_listpush(S, todo, sf_vnum(0));
            }
        } else {
            todo->len -= 2;
            run_body(S, m);
        }
    }
    sf_poptemp(S, 1);
    if (pr->mods[0]->mainslot >= 0) {
        sf_Value fn = pr->mods[0]->slots[pr->mods[0]->mainslot];
        uint32_t slot = S->stacktop;
        if (!(sf_isfunc(fn) && sf_objtype(fn) == SF_OCLOSURE))    /* 6.3: only a damaged file gets here */
            sf_fatal(S, "the 'main' slot does not hold a function");
        sf_growtop(S, (uint64_t)slot + 1);
        S->stack[slot] = fn;
        sf_callslot(S, slot, 0);
        S->stacktop = slot;
    }
}

/* ---------------------------------------------------------------- output, traceback */

static void default_write(void *ud, const char *s, size_t n) {
    (void)ud;
    fwrite(s, 1, n, stdout);
}

void sf_writes(sf_State *S, const char *s, size_t n) {
    if (S->write != NULL)
        S->write(S->write_ud, s, n);
    else
        default_write(NULL, s, n);
}

static size_t trace(sf_State *S, sf_Str *msg, char *out) {
    /* the text of traceback(), written to out when it is not NULL; its length */
    size_t n = 0;
    uint32_t i;
    char num[24];
#define PUT(s, len) do {                                                           \
        size_t len_ = (len);                                                    \
        if (n == SIZE_MAX || len_ > SIZE_MAX - 1 - n)   /* too long: no memory */  \
            n = SIZE_MAX;                                                       \
        else {                                                                  \
            if (out != NULL)                                                    \
                memcpy(out + n, (s), len_);                                     \
            n += len_;                                                          \
        }                                                                       \
    } while (0)
#define PUTS(s) PUT((s), strlen(s))
    if (msg != NULL) {
        PUT(msg->data, msg->len);
        PUTS("\n");
    }
    PUTS("stack traceback:");
    for (i = S->nframes; i-- > 0;) {
        const sf_Frame *f = &S->frames[i];
        const sf_Proto *p = f->cl->proto;
        if (f->hidden)
            continue;
        PUTS("\n\t");
        PUT(p->module->file->data, p->module->file->len);
        snprintf(num, sizeof num, ":%u: in ", (unsigned)frame_line(f));
        PUTS(num);
        if (p->name == NULL)
            PUTS("main chunk");
        else if (p->name->len > 0 && p->name->data[0] == '<') {
            PUTS("function ");
            PUT(p->name->data, p->name->len);
        } else {
            PUTS("function '");
            PUT(p->name->data, p->name->len);
            PUTS("'");
        }
    }
#undef PUT
#undef PUTS
    return n;
}

sf_Str *sf_traceback(sf_State *S, sf_Str *msg) {
    /* 표준함수 traceback: innermost first, field-default frames left out */
    size_t n = trace(S, msg, NULL);
    sf_Str *out;
    if (n == SIZE_MAX)
        sf_throw(S, S->oom);
    if (msg != NULL)
        sf_pushtemp(S, sf_vstr(msg));
    out = sf_newstrraw(S, n);
    trace(S, msg, out->data);
    sf_strfix(out);
    if (msg != NULL)
        sf_poptemp(S, 1);
    return out;
}

/* ---------------------------------------------------------------- for the library (sf_lib.c) */

uint32_t sf_pcallslot(sf_State *S, uint32_t fslot, uint32_t nargs, int *ok);
int sf_vmerror_line(sf_State *S, uint32_t level, sf_Str **file, uint32_t *line);

typedef struct PCtx {
    uint32_t fslot, nargs, n;
} PCtx;

static void pcall_body(sf_State *S, void *ud) {
    PCtx *c = (PCtx *)ud;
    c->n = sf_callslot(S, c->fslot, c->nargs);
}

uint32_t sf_pcallslot(sf_State *S, uint32_t fslot, uint32_t nargs, int *ok) {
    /* pcall (1.11): on an error the VM goes back to here and the message is the one result */
    PCtx c;
    Mark m = mark_now(S, fslot);
    c.fslot = fslot;
    c.nargs = nargs;
    c.n = 0;
    if (sf_protect(S, pcall_body, &c) == 0) {
        *ok = 1;
        return c.n;
    }
    if (S->errfatal)                            /* a damaged file: not for pcall */
        sf_rethrow(S);
    unwind(S, &m);
    *ok = 0;
    sf_growtop(S, (uint64_t)fslot + 1);
    S->stack[fslot] = sf_vstr(S->error);
    return 1;
}

int sf_vmerror_line(sf_State *S, uint32_t level, sf_Str **file, uint32_t *line) {
    /* error(msg, level): the frame `level` steps out (1 the caller of error) */
    const sf_Frame *f;
    if (level < 1 || level > S->nframes)
        return 0;
    f = &S->frames[S->nframes - level];
    *file = f->cl->proto->module->file;
    *line = frame_line(f);
    return *line != 0;
}

/* ---------------------------------------------------------------- for the host API (sf_api.c, 7.4) */

int sf_vmprotect(sf_State *S, sf_PFunc f, void *ud) {
    /* f under protection; after an error the VM is as it was here (frames, records, cells, stack top) */
    Mark m = mark_now(S, S->stacktop);
    if (sf_protect(S, f, ud) == 0)
        return 0;
    unwind(S, &m);
    S->errfatal = 0;
    return 1;
}

typedef struct HCall {
    uint32_t fslot, nargs, n;
    const char *method;
} HCall;

static void hcall_body(sf_State *S, void *ud) {
    HCall *h = (HCall *)ud;
    uint32_t fslot = h->fslot, nargs = h->nargs;
    sf_openlibs(S);                             /* a call before anything was registered: the messages' names */
    if (h->method != NULL) {                    /* obj.name(args) by the language's rule (GETMETHOD) */
        sf_Str *name = sf_newcstr(S, h->method);
        sf_Value o = S->stack[fslot];
        Node n;
        sf_pushtemp(S, sf_vstr(name));
        n.S = S;
        n.fi = n.pc = 0;
        n.ready = 1;
        n.d_ = NULL;
        n.line_ = S->nframes > 0 ? frame_line(&S->frames[S->nframes - 1]) : 0;
        if (sf_istag(o, SF_TOBJ)) {
            sf_Obj *ob = sf_asobj(o);
            int slot = sf_classslot(ob->cls, name);
            if (slot >= 0)
                S->stack[fslot] = ob->fields[slot];     /* a function in a field: no self */
            else {
                sf_Value *m = sf_dictget(ob->cls->methods, name);
                sf_Value mv;
                if (m == NULL)
                    field_not_found(S, &n, ob, name);
                mv = *m;
                sf_growtop(S, (uint64_t)fslot + 2 + nargs);
                memmove(&S->stack[fslot + 2], &S->stack[fslot + 1], (size_t)nargs * sizeof(sf_Value));
                S->stack[fslot + 1] = o;        /* a method: self first */
                S->stack[fslot] = mv;
                nargs++;
            }
        } else {
            sf_Value v = get_field(S, &n, o, name);
            S->stack[fslot] = v;
        }
        sf_poptemp(S, 1);                       /* the name: found */
    }
    h->n = sf_callslot(S, fslot, nargs);
}

int sf_vmpcall(sf_State *S, uint32_t fslot, uint32_t nargs, const char *method) {
    /* sf_pcall, sf_pcallmethod: one value is left at fslot, the first result (nil when none) or the
       message; the stack ends after it. An error comes back here, except a damaged file's or the step
       budget's inside a host function: those go on, as through pcall (the reference's BytecodeError and
       Budget are no SofiaError, so no host catches them) */
    HCall h;
    Mark m = mark_now(S, fslot);
    h.fslot = fslot;
    h.nargs = nargs;
    h.method = method;
    h.n = 0;
    if (sf_protect(S, hcall_body, &h) == 0) {
        sf_Value r = h.n > 0 ? S->stack[fslot] : SF_NIL;
        S->stack[fslot] = r;
        S->stacktop = fslot + 1;
        return 0;
    }
    if (S->errfatal && S->jmp != NULL)
        sf_rethrow(S);
    unwind(S, &m);
    S->errfatal = 0;
    S->stack[fslot] = sf_vstr(S->error);
    S->stacktop = fslot + 1;
    return 1;
}

void sf_vmreset(sf_State *S) {
    /* after an error reached the top: no frame, no record, no open cell */
    Mark m;
    memset(&m, 0, sizeof m);
    unwind(S, &m);
    S->errfatal = 0;
}

void sf_vminit(sf_State *S) {
    S->tostr_hook = tostr_hook;
}
