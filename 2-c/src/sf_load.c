/* The .sfc reader (바이트코드.md 5장), a port of 1-bytecode/sofiavm/sfc.py `load`: the same checks in the
   same order, so both refuse a damaged file with the same message (tests/sfc_diff.py compares them).

   Order: header, sizes and indices while reading, reserved bytes (always 0), the module graph, host
   symbols, then every prototype through the verifier (sf_verify.c, 6장). Everything is read into GC
   objects as it goes (program -> modules -> prototypes), each attached to its parent before the next
   allocation, so a file refused half-way leaves only garbage. */
#include "sf_core.h"
#include "sf_opcodes.h"

#define NONE       UINT32_C(0xFFFFFFFF)     /* "no string" */
#define LINE_BLOCK 128                      /* an absolute line every 128 instructions */
#define DAMAGED    "bytecode file is damaged: "

typedef struct Frame {                      /* a prototype whose inner prototypes are being read */
    sf_Proto *p;
    uint32_t next;
} Frame;

typedef struct R {                          /* lives in sf_load's frame, outside the protection point */
    sf_State *S;
    const uint8_t *d;
    size_t n, p;
    sf_Program *prog;
    uint8_t *scratch;                       /* line escapes met, module marks (freed on every way out) */
    size_t nscratch;
    uint32_t *stack;                        /* the cycle check's work stack */
    size_t nstack;
    Frame *frames;                          /* read_proto's stack */
    uint32_t nframes, capframes;
} R;

static void bad(R *r, const char *msg) {
    sf_throwf(r->S, DAMAGED "%s", msg);
}

static uint32_t rd32(const uint8_t *b) {
    return (uint32_t)b[0] | (uint32_t)b[1] << 8 | (uint32_t)b[2] << 16 | (uint32_t)b[3] << 24;
}

static void need(R *r, size_t k) {
    if (k > r->n - r->p)
        bad(r, "unexpected end of file");
}

static uint32_t u8(R *r) {
    need(r, 1);
    return r->d[r->p++];
}

static uint32_t u16(R *r) {
    uint32_t v;
    need(r, 2);
    v = (uint32_t)r->d[r->p] | (uint32_t)r->d[r->p + 1] << 8;
    r->p += 2;
    return v;
}

static uint32_t u32(R *r) {
    uint32_t v;
    need(r, 4);
    v = rd32(r->d + r->p);
    r->p += 4;
    return v;
}

static int32_t i32(R *r) {
    uint32_t x = u32(r);
    return x < UINT32_C(0x80000000) ? (int32_t)x : -(int32_t)(~x) - 1;
}

static double f64(R *r) {
    uint64_t lo, hi, u;
    double v;
    lo = u32(r);
    hi = u32(r);
    u = lo | hi << 32;
    memcpy(&v, &u, sizeof v);
    return v;
}

static void pad(R *r) {
    while (r->p % 4)
        if (u8(r) != 0)
            bad(r, "padding is not zero");
}

static void zero(R *r, int k) {                 /* reserved bytes: always 0 (every format so far) */
    while (k-- > 0)
        if (u8(r) != 0)
            bad(r, "a reserved byte is not zero");
}

static uint32_t count(R *r, uint32_t min_size) {
    /* a count of records at least min_size bytes each: no huge allocation from a bad count */
    uint32_t k = u32(r);
    if ((uint64_t)k * min_size > r->n - r->p)
        bad(r, "a count is larger than the file");
    return k;
}

static sf_Str *str(R *r, int allow_none) {
    uint32_t i = u32(r);
    if (i == NONE && allow_none)
        return NULL;
    if (i >= r->prog->nstrs)
        bad(r, "string number out of range");
    return r->prog->strs[i];
}

static void *arr(R *r, size_t n, size_t size) {  /* zero-filled; n is bounded by the file size */
    void *p;
    size_t bytes;
    if (n == 0)
        return NULL;
    bytes = sf_mulsize(r->S, n, size);          /* the record in the file can be smaller than in memory */
    p = sf_realloc(r->S, NULL, 0, bytes);
    memset(p, 0, bytes);
    return p;
}

static uint8_t *scratch(R *r, size_t n) {       /* n zero bytes */
    if (n > r->nscratch) {
        r->scratch = (uint8_t *)sf_realloc(r->S, r->scratch, r->nscratch, n);
        r->nscratch = n;
    }
    if (n > 0)
        memset(r->scratch, 0, n);
    return r->scratch;
}

static sf_GC *newobj(sf_State *S, int type, size_t size) {
    sf_GC *o = sf_newgc(S, type, size);
    memset((char *)o + sizeof(sf_GC), 0, size - sizeof(sf_GC));
    return o;
}

/* ---------------------------------------------------------------- UTF-8 (Python's strict decoder) */

int sf_utf8ok(const uint8_t *s, size_t n) {
    size_t i = 0;
    while (i < n) {
        uint8_t c = s[i];
        size_t k;
        uint8_t lo = 0x80, hi = 0xBF;
        if (c < 0x80) {
            i++;
            continue;
        }
        if (c >= 0xC2 && c <= 0xDF)
            k = 1;
        else if (c >= 0xE0 && c <= 0xEF) {
            k = 2;
            if (c == 0xE0)
                lo = 0xA0;                      /* no overlong forms */
            else if (c == 0xED)
                hi = 0x9F;                      /* no surrogates */
        } else if (c >= 0xF0 && c <= 0xF4) {
            k = 3;
            if (c == 0xF0)
                lo = 0x90;
            else if (c == 0xF4)
                hi = 0x8F;                      /* nothing past U+10FFFF */
        } else
            return 0;
        if (n - i - 1 < k)
            return 0;
        if (s[i + 1] < lo || s[i + 1] > hi)
            return 0;
        for (size_t j = 2; j <= k; j++)
            if ((s[i + j] & 0xC0) != 0x80)
                return 0;
        i += k + 1;
    }
    return 1;
}

/* ---------------------------------------------------------------- prototypes */

static void read_lines(R *r, sf_Proto *p, uint32_t n) {
    uint32_t nanchor, nesc, e, i, used = 0;
    size_t apos, dpos;
    int64_t cur = 0;
    uint8_t *seen;
    nanchor = count(r, 4);
    if (nanchor != (n + LINE_BLOCK - 1) / LINE_BLOCK)
        bad(r, "line table size");
    apos = r->p;
    r->p += (size_t)nanchor * 4;                /* count() saw that many bytes */
    need(r, n);
    dpos = r->p;
    r->p += n;
    pad(r);
    nesc = count(r, 8);
    p->lines = (uint32_t *)arr(r, n, sizeof(uint32_t));
    seen = scratch(r, n);
    for (e = 0; e < nesc; e++) {
        uint32_t pc = u32(r), line = u32(r);
        if (pc >= n || seen[pc] || r->d[dpos + pc] != 0x80 || pc % LINE_BLOCK == 0)
            bad(r, "line table escape");
        seen[pc] = 1;
        p->lines[pc] = line;                    /* read back below */
    }
    for (i = 0; i < n; i++) {
        int delta = r->d[dpos + i] >= 0x80 ? (int)r->d[dpos + i] - 256 : (int)r->d[dpos + i];
        if (i % LINE_BLOCK == 0) {
            if (delta != 0)
                bad(r, "line table");
            cur = rd32(r->d + apos + (size_t)(i / LINE_BLOCK) * 4);
        } else if (delta == -128) {
            if (!seen[i])
                bad(r, "line table escape");
            cur = p->lines[i];
            used++;
        } else
            cur += delta;
        if (cur < 0 || cur > INT64_C(0xFFFFFFFF))
            bad(r, "line out of range");
        p->lines[i] = (uint32_t)cur;
    }
    if (used != nesc)
        bad(r, "line table escape");
}

static void read_ref(R *r, sf_Ref *ref) {
    uint32_t kind = u8(r);
    sf_Str *name, *text;
    zero(r, 3);
    name = str(r, 1);
    text = str(r, 1);
    if (kind == SF_REFNONE)
        return;
    if (kind > SF_REFFIELD)
        bad(r, "unknown kind in the diagnostic table");
    if (kind != SF_REFEXPR && name == NULL)
        bad(r, "a name is missing in the diagnostic table");
    ref->kind = (uint8_t)kind;
    ref->name = kind != SF_REFEXPR ? name : NULL;
    ref->text = text;
}

static sf_Proto *read_head(R *r, sf_Module *m, uint32_t depth, sf_Proto **slot) {
    /* a prototype up to the count of its inner prototypes */
    sf_State *S = r->S;
    sf_Proto *p;
    sf_Str *name, *display;
    uint32_t line, flags, z, n, k, i;
    if (depth > 200)
        bad(r, "functions nested too deeply");
    name = str(r, 1);
    display = str(r, 0);
    line = u32(r);
    p = (sf_Proto *)newobj(S, SF_OPROTO, sizeof(sf_Proto));
    *slot = p;                                  /* reachable from here on */
    p->module = m;
    p->name = name;
    p->display = display;
    p->line = line;
    p->nparams = (uint8_t)u8(r);
    flags = u8(r);
    p->nregs = (uint8_t)u8(r);
    z = u8(r);
    if ((flags & ~7u) != 0 || z != 0)
        bad(r, "function header flags");
    p->flags = (uint8_t)flags;
    n = count(r, 4);
    if (n == 0)
        bad(r, "a function without instructions");
    p->code = (uint32_t *)arr(r, n, sizeof(uint32_t));
    p->ncode = n;
    for (i = 0; i < n; i++)
        p->code[i] = u32(r);
    for (i = 0; i < n; i++)
        if ((p->code[i] & 0x7F) >= SF_NOPS)
            sf_throwf(S, DAMAGED "%S #%u: unknown instruction number %u", display, i + 1, p->code[i] & 0x7F);
    read_lines(r, p, n);

    k = count(r, 8);
    p->consts = (sf_Value *)arr(r, k, sizeof(sf_Value));
    p->nconsts = k;
    for (i = 0; i < k; i++)
        p->consts[i] = SF_NIL;
    for (i = 0; i < k; i++) {
        uint32_t tag = u8(r);
        if (u8(r) != 0 || u16(r) != 0)
            bad(r, "constant padding");
        if (tag == 1)
            p->consts[i] = sf_vnum(f64(r));      /* one NaN (1.15) */
        else if (tag == 2)
            p->consts[i] = sf_vstr(str(r, 0));
        else
            bad(r, "unknown constant kind");
    }

    k = count(r, 4);
    p->fields = (sf_Str **)arr(r, k, sizeof(sf_Str *));
    p->nfields = k;
    for (i = 0; i < k; i++)
        p->fields[i] = str(r, 0);

    k = count(r, 8);
    p->upvals = (sf_UpDesc *)arr(r, k, sizeof(sf_UpDesc));
    p->nupvals = k;
    for (i = 0; i < k; i++) {
        uint32_t kind = u8(r), idx;
        sf_Str *uname;
        zero(r, 1);
        idx = u16(r);
        uname = str(r, 0);
        if (kind > SF_UPCLASS)
            bad(r, "unknown upvalue kind");
        p->upvals[i].kind = (uint8_t)kind;
        p->upvals[i].idx = (uint16_t)idx;
        p->upvals[i].name = uname;
    }

    k = count(r, 24);
    p->protos = (sf_Proto **)arr(r, k, sizeof(sf_Proto *));
    p->nprotos = k;                             /* the inner prototypes follow (read_proto) */
    return p;
}

static void read_tail(R *r, sf_Proto *p) {      /* after the inner prototypes: classes, diagnostic table */
    uint32_t n = p->ncode, k, i;
    int64_t last;
    k = count(r, 24);
    p->classes = (sf_ClassDesc *)arr(r, k, sizeof(sf_ClassDesc));
    p->nclasses = k;
    for (i = 0; i < k; i++) {
        sf_ClassDesc *c = &p->classes[i];
        uint32_t hp, j, cnt;
        c->name = str(r, 0);
        c->line = u32(r);
        hp = u8(r);
        zero(r, 3);
        if (hp > 1)
            bad(r, "class flags");
        c->has_parent = (uint8_t)hp;
        cnt = count(r, 8);
        c->fields = (sf_Member *)arr(r, cnt, sizeof(sf_Member));
        c->nfields = cnt;
        for (j = 0; j < cnt; j++) {
            c->fields[j].name = str(r, 0);
            c->fields[j].n = u32(r);
            if (c->fields[j].n > 1)
                bad(r, "class flags");
        }
        cnt = count(r, 8);
        c->methods = (sf_Member *)arr(r, cnt, sizeof(sf_Member));
        c->nmethods = cnt;
        for (j = 0; j < cnt; j++) {
            c->methods[j].name = str(r, 0);
            c->methods[j].n = u32(r);
        }
        cnt = count(r, 4);
        c->defaults = (uint32_t *)arr(r, cnt, sizeof(uint32_t));
        c->ndefaults = cnt;
        for (j = 0; j < cnt; j++)
            c->defaults[j] = u32(r);
    }

    k = count(r, 44);
    p->diag = (sf_Diag *)arr(r, k, sizeof(sf_Diag));
    p->ndiag = k;
    last = -1;
    for (i = 0; i < k; i++) {
        sf_Diag *d = &p->diag[i];
        uint32_t pc = u32(r), dline = u32(r), cls;
        if (pc >= n || (int64_t)pc <= last)
            bad(r, "diagnostic table order");
        last = pc;
        d->pc = pc;
        d->line = dline;
        read_ref(r, &d->subject);
        read_ref(r, &d->func);
        d->name = str(r, 1);
        d->recv = str(r, 1);
        cls = u8(r);
        zero(r, 3);
        if (cls > 1)
            bad(r, "diagnostic class flag");
        d->cls = (uint8_t)cls;
    }
}

static void push_frame(R *r, sf_Proto *p) {
    if (r->nframes == r->capframes) {
        uint32_t cap = sf_growcap(r->S, r->capframes, (uint64_t)r->nframes + 1, 16, sizeof(Frame));
        r->frames = (Frame *)sf_realloc(r->S, r->frames, (size_t)r->capframes * sizeof(Frame),
                                        (size_t)cap * sizeof(Frame));
        r->capframes = cap;
    }
    r->frames[r->nframes].p = p;
    r->frames[r->nframes++].next = 0;
}

static void read_proto(R *r, sf_Module *m, sf_Proto **slot) {
    /* a module's function tree in file order (head, the inner prototypes, tail), with a stack of the
       prototypes still open instead of C recursion: the nesting limit (200) must not depend on the C
       stack of a small device */
    r->nframes = 0;
    push_frame(r, read_head(r, m, 0, slot));    /* each prototype is attached to its parent first */
    while (r->nframes > 0) {
        Frame *f = &r->frames[r->nframes - 1];
        if (f->next < f->p->nprotos) {
            sf_Proto *parent = f->p;
            uint32_t k = f->next++;
            push_frame(r, read_head(r, m, r->nframes, &parent->protos[k]));
        } else {
            read_tail(r, f->p);
            r->nframes--;
        }
    }
}

const sf_Diag *sf_finddiag(const sf_Proto *p, uint32_t pc) {
    uint32_t lo = 0, hi = p->ndiag;
    while (lo < hi) {
        uint32_t mid = lo + (hi - lo) / 2;
        if (p->diag[mid].pc < pc)
            lo = mid + 1;
        else
            hi = mid;
    }
    return lo < p->ndiag && p->diag[lo].pc == pc ? &p->diag[lo] : NULL;
}

/* ---------------------------------------------------------------- modules */

static void read_module(R *r, uint32_t k) {
    sf_State *S = r->S;
    sf_Module *m = (sf_Module *)newobj(S, SF_OMODULE, sizeof(sf_Module));
    uint32_t n, i;
    r->prog->mods[k] = m;
    m->prog = r->prog;
    m->mainslot = -1;
    m->name = str(r, 0);
    m->file = str(r, 0);
    n = count(r, 4);
    m->slotnames = (sf_Str **)arr(r, n, sizeof(sf_Str *));
    m->nslots = n;
    for (i = 0; i < n; i++)
        m->slotnames[i] = str(r, 0);
    m->slots = (sf_Value *)arr(r, n, sizeof(sf_Value));
    for (i = 0; i < n; i++)
        m->slots[i] = SF_UNINIT;
    m->mainslot = i32(r);
    if (m->mainslot < -1 || m->mainslot >= (int64_t)n
        || (m->mainslot >= 0 && !(m->slotnames[m->mainslot]->len == 4
                                  && memcmp(m->slotnames[m->mainslot]->data, "main", 4) == 0)))
        bad(r, "main slot");
    n = count(r, 4);
    m->deps = (uint32_t *)arr(r, n, sizeof(uint32_t));
    m->ndeps = n;
    for (i = 0; i < n; i++)
        m->deps[i] = u32(r);
    n = count(r, 16);
    m->imports = (sf_Import *)arr(r, n, sizeof(sf_Import));
    m->nimports = n;
    for (i = 0; i < n; i++)
        m->imports[i].value = SF_NIL;
    for (i = 0; i < n; i++) {
        sf_Import *e = &m->imports[i];
        uint32_t kind = u8(r);
        zero(r, 3);
        if (kind == 0) {
            e->mod = u32(r);
            e->slot = u32(r);
        } else if (kind == 1) {
            e->target = str(r, 0);
            e->key = str(r, 0);
        } else
            bad(r, "import kind");
        e->kind = (uint8_t)kind;
        e->label = str(r, 0);
    }
    n = count(r, 4);
    m->symbols = (sf_Str **)arr(r, n, sizeof(sf_Str *));
    m->nsymbols = n;
    for (i = 0; i < n; i++)
        m->symbols[i] = str(r, 0);
    m->symvals = (sf_Value *)arr(r, n, sizeof(sf_Value));
    for (i = 0; i < n; i++)
        m->symvals[i] = SF_NIL;
    read_proto(r, m, &m->proto);
}

static sf_Value *lookup(sf_Dict *d, const sf_Str *key) {
    return d != NULL ? sf_dictget(d, key) : NULL;
}

static int file_ok(const sf_Str *f) {
    /* herepath.py file_ok: a project path ending in .sf (its shape only: codes 7 and more are about names) */
    int e;
    if (f->len < 3 || memcmp(f->data + f->len - 3, ".sf", 3) != 0)
        return 0;
    e = sf_patherr(f->data, f->len, NULL);
    return e == 0 || e >= 7;
}

static sf_Value here_of(sf_State *S, sf_Module *m, sf_Value std) {
    /* 형식 4: the module's own here(), bound to its folder (명세 7.3; sfc.py resolve_symbol) */
    sf_Native *f = (sf_Native *)sf_ptr(std), *h;
    sf_Str *dir;
    size_t k = m->file->len;
    if (!file_ok(m->file))
        sf_throwf(S, DAMAGED "module '%S' has a file name here() cannot use", m->name);
    while (k > 0 && m->file->data[k - 1] != '/')
        k--;
    dir = sf_newstr(S, m->file->data, k);
    sf_pushtemp(S, sf_vstr(dir));
    h = sf_newnative(S, f->name, f->display, f->fn, NULL);
    h->bound = dir;
    sf_poptemp(S, 1);
    return sf_vfunc(h);
}

static sf_Value resolve_symbol(sf_State *S, sf_Module *m, sf_Str *name) {
    /* a pre-declared name ('print', 'global', a host value) or a member of a pre-declared module ('math.floor') */
    sf_Value *v = lookup(S->builtins, name);
    const char *dot;
    if (v != NULL) {
        if (name->len == 4 && memcmp(name->data, "here", 4) == 0)
            return here_of(S, m, *v);
        return *v;
    }
    dot = (const char *)memchr(name->data, '.', name->len);
    if (dot != NULL && dot + 1 < name->data + name->len) {
        sf_Str *head, *member;
        sf_Value *mod;
        head = sf_newstr(S, name->data, (size_t)(dot - name->data));
        sf_pushtemp(S, sf_vstr(head));
        member = sf_newstr(S, dot + 1, (size_t)(name->data + name->len - dot - 1));
        sf_poptemp(S, 1);
        mod = lookup(S->bmodules, head);
        if (mod != NULL && (v = sf_dictget(sf_asdict(*mod), member)) != NULL)
            return *v;
    }
    sf_throwf(S, "bytecode file needs '%S', which this host does not provide", name);
    return SF_NIL;
}

static void link(R *r) {
    sf_State *S = r->S;
    sf_Program *pr = r->prog;
    uint32_t nmod = pr->nmods, k, i;
    sf_Dict *names = sf_newdict(S, 0), *files;
    uint8_t *mark, *state;
    uint32_t sp;
    sf_pushtemp(S, sf_vdict(names));
    files = sf_newdict(S, 0);
    sf_pushtemp(S, sf_vdict(files));
    mark = scratch(r, nmod);                    /* the modules the current one imports, cleared after it */
    for (k = 0; k < nmod; k++) {
        sf_Module *m = pr->mods[k];
        if (sf_dictget(names, m->name) != NULL)
            sf_throwf(S, DAMAGED "module '%S' twice", m->name);
        sf_dictset(S, names, m->name, SF_TRUE);
        if (sf_dictget(files, m->file) != NULL)     /* a module is its file (명세 7.3): one here() for each */
            sf_throwf(S, DAMAGED "module file '%S' twice", m->file);
        sf_dictset(S, files, m->file, SF_TRUE);
        for (i = 0; i < m->ndeps; i++)
            if (m->deps[i] >= nmod)
                bad(r, "module number out of range");
        for (i = 0; i < m->ndeps; i++)
            mark[m->deps[i]] = 1;
        for (i = 0; i < m->nimports; i++) {
            sf_Import *e = &m->imports[i];
            if (e->kind == 0) {
                if (e->mod >= nmod || e->slot >= pr->mods[e->mod]->nslots)
                    bad(r, "import out of range");
                if (!mark[e->mod])
                    sf_throwf(S, DAMAGED "module '%S' reads a module it does not import", m->name);
            } else {
                sf_Value *t = lookup(S->hostmods, e->target), *v;
                if (t == NULL)
                    sf_throwf(S, "bytecode file needs module '%S', which this host does not provide", e->target);
                v = sf_dictget(sf_asdict(*t), e->key);
                if (v == NULL)
                    sf_throwf(S, "bytecode file needs '%S.%S', which this host does not provide", e->target, e->key);
                e->value = *v;
            }
        }
        for (i = 0; i < m->ndeps; i++)
            mark[m->deps[i]] = 0;
        for (i = 0; i < m->nsymbols; i++) {
            uint32_t j;
            for (j = 0; j < i; j++)                 /* the same name again: the same value (one here() for
                                                       a file, as the reference's cache gives) */
                if (m->symbols[j]->len == m->symbols[i]->len
                    && memcmp(m->symbols[j]->data, m->symbols[i]->data, m->symbols[i]->len) == 0)
                    break;
            m->symvals[i] = j < i ? m->symvals[j] : resolve_symbol(S, m, m->symbols[i]);
        }
    }
    sf_poptemp(S, 2);

    /* 1.8: the initialization order must have no cycle (the recursive visit of sfc.py, with a stack) */
    state = scratch(r, nmod);                   /* 0 not met, 1 on the path, 2 done */
    if (nmod * 2 > r->nstack) {
        r->stack = (uint32_t *)sf_realloc(S, r->stack, r->nstack * sizeof(uint32_t),
                                          sf_mulsize(S, nmod, 2 * sizeof(uint32_t)));
        r->nstack = (size_t)nmod * 2;
    }
    for (k = 0; k < nmod; k++) {
        if (state[k] == 2)
            continue;
        state[k] = 1;
        sp = 0;
        r->stack[sp++] = k;
        r->stack[sp++] = 0;
        while (sp > 0) {
            sf_Module *m = pr->mods[r->stack[sp - 2]];
            if (r->stack[sp - 1] < m->ndeps) {
                uint32_t d = m->deps[r->stack[sp - 1]++];
                if (state[d] == 1)
                    sf_throwf(S, DAMAGED "modules import each other in a cycle ('%S')", pr->mods[d]->name);
                if (state[d] == 2)
                    continue;
                state[d] = 1;
                r->stack[sp++] = d;
                r->stack[sp++] = 0;
            } else {
                state[r->stack[sp - 2]] = 2;
                sp -= 2;
            }
        }
    }
}

static void load(R *r) {
    sf_State *S = r->S;
    const uint8_t *d = r->d;
    uint32_t version, numfmt, flags, api, size, nstr, mine, i, nmod;
    if (r->n < 20 || memcmp(d, "\x1bSfc", 4) != 0)
        sf_throwf(S, "not a SofiaScript bytecode file");
    version = (uint32_t)d[4] | (uint32_t)d[5] << 8;
    numfmt = d[6];
    flags = d[7];
    api = rd32(d + 8);
    size = rd32(d + 12);
    nstr = rd32(d + 16);
    if (version != 4)                           /* 2: constant operands (9.3); 3: import os (10장); 4: here() */
        sf_throwf(S, "bytecode format %u is not supported (this VM reads format 4)", version);
    if (numfmt != 1)
        sf_throwf(S, "bytecode file uses another number format (this VM uses 64-bit numbers)");
    if (flags != 0)
        bad(r, "header flags");
    if ((uint64_t)size != (uint64_t)r->n)
        sf_throwf(S, DAMAGED "file size is %I bytes, the header says %u", (int64_t)r->n, size);
    mine = sf_hostapihash(S);
    if (api != mine)
        sf_throwf(S, "bytecode file was built for a different host (host API %x, this host %x)", api, mine);
    r->p = 20;
    r->prog = (sf_Program *)newobj(S, SF_OPROGRAM, sizeof(sf_Program));
    sf_pushobj(S, r->prog);
    if ((uint64_t)nstr * 4 > r->n - r->p)
        bad(r, "a count is larger than the file");
    r->prog->strs = (sf_Str **)arr(r, nstr, sizeof(sf_Str *));
    r->prog->nstrs = nstr;
    for (i = 0; i < nstr; i++) {
        uint32_t len = u32(r);
        need(r, len);
        if (!sf_utf8ok(d + r->p, len))
            bad(r, "a string is not UTF-8");
        r->prog->strs[i] = sf_newstr(S, (const char *)d + r->p, len);
        r->p += len;
        pad(r);
    }
    nmod = count(r, 40);
    if (nmod == 0)
        bad(r, "no modules");
    r->prog->mods = (sf_Module **)arr(r, nmod, sizeof(sf_Module *));
    r->prog->nmods = nmod;
    for (i = 0; i < nmod; i++)
        read_module(r, i);
    if (r->p != r->n)
        bad(r, "bytes after the last module");
    link(r);
    for (i = 0; i < nmod; i++)
        sf_verify(S, r->prog->mods[i]->proto);
}

static void freescratch(R *r) {
    if (r->scratch != NULL)
        sf_free(r->S, r->scratch, r->nscratch);
    if (r->stack != NULL)
        sf_free(r->S, r->stack, r->nstack * sizeof(uint32_t));
    if (r->frames != NULL)
        sf_free(r->S, r->frames, (size_t)r->capframes * sizeof(Frame));
    r->scratch = NULL;
    r->stack = NULL;
    r->frames = NULL;
}

static void load_body(sf_State *S, void *ud) {
    sf_openlibs(S);                             /* the standard names are always there (Python: VM()) */
    load((R *)ud);
}

sf_Program *sf_load(sf_State *S, const void *data, size_t size) {
    /* r lives in this frame and the work runs under sf_protect: after an error, r still holds what to
       free (a local changed after setjmp in the same function would not be reliable, C11 7.13.2.1) */
    R r;
    uint32_t base = S->ntemps;
    int err;
    memset(&r, 0, sizeof r);
    r.S = S;
    r.d = (const uint8_t *)data;
    r.n = size;
    err = sf_protect(S, load_body, &r);
    freescratch(&r);
    if (err)
        sf_rethrow(S);
    S->ntemps = base;
    return r.prog;
}
