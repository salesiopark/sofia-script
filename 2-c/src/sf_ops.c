/* Operations on values: type names, == (명세 3.9, VM개발방향 7.3), toStr (표준함수 2), number formatting. */
#include <locale.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>

#include "sf_core.h"

const char *sf_typename(sf_Value v) {
    if (sf_isnum(v))
        return "num";
    switch (sf_tag(v)) {
    case SF_TCONST:
        return v == SF_NIL ? "nil" : sf_isbool(v) ? "bool" : "nil";   /* the markers never reach users */
    case SF_TSTR:
        return "str";
    case SF_TLIST:
        return "list";
    case SF_TDICT:
        return "dict";
    case SF_TFUNC:
        return "func";
    case SF_TCLASS:
        return "class";
    default:
        return "obj";
    }
}

/* ---------------------------------------------------------------- == */

typedef struct {
    sf_Value a, b;
} Pair;

typedef struct {
    sf_Value a, b;
    uint32_t next;
} CompareFrame;

typedef struct {                /* plain memory from the host allocator: nothing here is collected */
    CompareFrame *p;
    uint32_t n, cap;
} PairStack;

typedef struct {
    Pair *p;                    /* a == 0: empty */
    uint32_t n, size;
} PairSet;

static void stack_push(sf_State *S, PairStack *st, sf_Value a, sf_Value b) {
    if (st->n == st->cap) {
        uint32_t cap = sf_growcap(S, st->cap, (uint64_t)st->n + 1, 32, sizeof(CompareFrame));
        S->nogc++;
        st->p = (CompareFrame *)sf_realloc(S, st->p, (size_t)st->cap * sizeof(CompareFrame), (size_t)cap * sizeof(CompareFrame));
        S->nogc--;
        st->cap = cap;
    }
    st->p[st->n].a = a;
    st->p[st->n].b = b;
    st->p[st->n].next = 0;
    st->n++;
}

static uint32_t pair_hash(sf_Value a, sf_Value b) {
    uint64_t h = a * UINT64_C(0x9E3779B97F4A7C15) ^ (b + UINT64_C(0x632BE59BD9B4E019));
    return (uint32_t)(h ^ (h >> 29));
}

static int set_add(sf_State *S, PairSet *set, sf_Value a, sf_Value b) {
    /* 1 if the pair was new */
    uint32_t i, mask;
    if ((set->n + 1) * 2 > set->size) {
        uint32_t size = sf_growcap(S, set->size, set->size ? (uint64_t)set->size * 2 : 64, 64, sizeof(Pair)), k;
        Pair *p;
        S->nogc++;
        p = (Pair *)sf_realloc(S, NULL, 0, (size_t)size * sizeof(Pair));
        S->nogc--;
        memset(p, 0, (size_t)size * sizeof(Pair));
        for (k = 0; k < set->size; k++)
            if (set->p[k].a != 0) {
                uint32_t j = pair_hash(set->p[k].a, set->p[k].b) & (size - 1);
                while (p[j].a != 0)
                    j = (j + 1) & (size - 1);
                p[j] = set->p[k];
            }
        if (set->p != NULL)
            sf_free(S, set->p, set->size * sizeof(Pair));
        set->p = p;
        set->size = size;
    }
    mask = set->size - 1;
    for (i = pair_hash(a, b) & mask; set->p[i].a != 0; i = (i + 1) & mask)
        if (set->p[i].a == a && set->p[i].b == b)
            return 0;
    set->p[i].a = a;
    set->p[i].b = b;
    set->n++;
    return 1;
}

static int scalar_equal(sf_Value x, sf_Value y, int *deep) {
    /* one pair: the answer, or *deep = 1 for two lists or two dicts (their contents decide) */
    *deep = 0;
    if (sf_isnum(x) || sf_isnum(y))
        return sf_isnum(x) && sf_isnum(y) && sf_tonum(x) == sf_tonum(y);     /* nan is not nan; -0 is 0 */
    if (sf_tag(x) != sf_tag(y))
        return 0;
    switch (sf_tag(x)) {
    case SF_TSTR:
        return sf_streq(sf_asstr(x), sf_asstr(y));
    case SF_TLIST:
    case SF_TDICT:
        *deep = 1;
        return 1;
    case SF_TFUNC:
        if (x != y) {                           /* bound methods: the same method of the same object (5.10) */
            sf_GC *gx = (sf_GC *)sf_ptr(x), *gy = (sf_GC *)sf_ptr(y);
            return gx->type == SF_OBOUND && gy->type == SF_OBOUND && ((sf_Bound *)gx)->obj == ((sf_Bound *)gy)->obj
                && ((sf_Bound *)gx)->method == ((sf_Bound *)gy)->method;
        }
        return 1;
    default:                                    /* nil, bool, class, obj: the same value */
        return x == y;
    }
}

typedef struct EqCtx {
    sf_Value a, b;
    PairStack st;
    PairSet seen;
    int result;
} EqCtx;

static void equal_body(sf_State *S, void *ud) {
    /* Lists and dicts compare their contents, deep, with an explicit work stack (no C recursion). A pair
       of containers met again (a structure containing itself) counts as equal (명세 3.9). The same list is
       still compared element by element: {0/0} is not equal to itself. */
    EqCtx *ctx = (EqCtx *)ud;
    PairStack *stp = &ctx->st;
    PairSet *seenp = &ctx->seen;
    sf_Value x = ctx->a, y = ctx->b;
    for (;;) {
        int deep;
        if (!scalar_equal(x, y, &deep))
            return;
        if (deep && set_add(S, seenp, x, y)) {
            if (sf_istag(x, SF_TLIST)) {
                if (sf_aslist(x)->len != sf_aslist(y)->len)
                    return;
            } else if (sf_asdict(x)->count != sf_asdict(y)->count)
                return;
            stack_push(S, stp, x, y);
        }
        /* Only the parents still being visited need space, even for a wide list. */
        for (;;) {
            CompareFrame *frame;
            if (stp->n == 0) {
                ctx->result = 1;
                return;
            }
            frame = &stp->p[stp->n - 1];
            if (sf_istag(frame->a, SF_TLIST)) {
                sf_List *left = sf_aslist(frame->a);
                if (frame->next < left->len) {
                    x = left->items[frame->next];
                    y = sf_aslist(frame->b)->items[frame->next++];
                    break;
                }
            } else {
                sf_DEntry *entry = sf_dictnext(sf_asdict(frame->a), &frame->next);
                if (entry != NULL) {
                    sf_Value *value = sf_dictget(sf_asdict(frame->b), entry->key);
                    if (value == NULL)
                        return;
                    x = entry->val;
                    y = *value;
                    break;
                }
            }
            stp->n--;
        }
    }
}

int sf_equal(sf_State *S, sf_Value a, sf_Value b) {
    /* the buffers live here, outside the protection point, so an error inside frees them too */
    EqCtx ctx;
    int err, deep, r = scalar_equal(a, b, &deep);
    if (!deep)                                  /* anything but two lists or two dicts: no work stack (8단계) */
        return r;
    memset(&ctx, 0, sizeof ctx);
    ctx.a = a;
    ctx.b = b;
    err = sf_protect(S, equal_body, &ctx);
    if (ctx.st.p != NULL)
        sf_free(S, ctx.st.p, (size_t)ctx.st.cap * sizeof(CompareFrame));
    if (ctx.seen.p != NULL)
        sf_free(S, ctx.seen.p, (size_t)ctx.seen.size * sizeof(Pair));
    if (err)
        sf_rethrow(S);
    return ctx.result;
}

/* ---------------------------------------------------------------- toStr */

/* '%.14g' exactly as the reference interpreter (Python) writes it, on every platform: the C library's
   printf may round an exact tie away from zero (MinGW gave 1.2345678901235e+14 for 123456789012345). The
   double's exact decimal expansion comes from a small big integer, then 14 significant digits are kept with
   ties to even. */
typedef struct {
    uint32_t d[90];             /* base 10^9, least significant first: 5^1074 * 2^53 fits */
    int n;
} Big;

static void big_mul(Big *b, uint32_t k) {
    uint64_t carry = 0;
    int i;
    for (i = 0; i < b->n; i++) {
        uint64_t v = (uint64_t)b->d[i] * k + carry;
        b->d[i] = (uint32_t)(v % 1000000000u);
        carry = v / 1000000000u;
    }
    while (carry) {
        b->d[b->n++] = (uint32_t)(carry % 1000000000u);
        carry /= 1000000000u;
    }
}

int sf_exactdigits(double x, char *digits, int *X) {
    /* |x| (finite, not 0) exactly: its significant digits (no leading zero, up to 767 + 1) and X, so
       that |x| = d.ddd * 10^X. Returns the number of digits. */
    uint64_t bits, m;
    int e, nd, i;
    Big b;
    memcpy(&bits, &x, sizeof bits);
    e = (int)((bits >> 52) & 0x7FF);
    m = bits & ((UINT64_C(1) << 52) - 1);
    if (e == 0)
        e = -1074;                              /* subnormal */
    else {
        m |= UINT64_C(1) << 52;
        e -= 1075;
    }
    /* x = m * 2^e. e >= 0: the integer m * 2^e. e < 0: m * 5^-e, then the decimal point moves e places */
    b.n = 0;
    while (m) {
        b.d[b.n++] = (uint32_t)(m % 1000000000u);
        m /= 1000000000u;
    }
    if (e >= 0) {
        int k = e;
        while (k >= 29) {
            big_mul(&b, UINT32_C(1) << 29);
            k -= 29;
        }
        if (k)
            big_mul(&b, UINT32_C(1) << k);
    } else {
        int k = -e;
        while (k >= 13) {
            big_mul(&b, 1220703125u);           /* 5^13 */
            k -= 13;
        }
        while (k-- > 0)
            big_mul(&b, 5);
    }
    nd = snprintf(digits, 800, "%u", (unsigned)b.d[b.n - 1]);
    for (i = b.n - 2; i >= 0; i--)
        nd += snprintf(digits + nd, 800 - (size_t)nd, "%09u", (unsigned)b.d[i]);
    *X = nd - 1 + (e < 0 ? e : 0);              /* the value is d.ddd * 10^X */
    return nd;
}

int sf_fmtnum(double x, char *buf, size_t size) {
    char digits[800], out[40];
    uint64_t bits;
    int nd, X, keep, i, neg, o = 0;
    if (x != x)
        return snprintf(buf, size, "nan");
    if (isinf(x))                               /* (not x == 1.0 / 0.0: MSVC refuses the constant, C2124) */
        return snprintf(buf, size, x > 0 ? "inf" : "-inf");
    memcpy(&bits, &x, sizeof bits);
    neg = (int)(bits >> 63);
    if (x == 0)
        return snprintf(buf, size, neg ? "-0" : "0");
    if (x > -1e14 && x < 1e14 && x == (double)(int64_t)x) {
        /* a whole number of up to 14 digits: %.14g writes all its digits, no point, no exponent (8단계:
           no big integer for the most common numbers) */
        uint64_t u = neg ? (uint64_t)(-(int64_t)x) : (uint64_t)x;
        char t[24];
        int k = 0;
        while (u != 0) {
            t[k++] = (char)('0' + u % 10);
            u /= 10;
        }
        if (neg)
            out[o++] = '-';
        while (k > 0)
            out[o++] = t[--k];
        out[o] = 0;
        return snprintf(buf, size, "%s", out);
    }
    nd = sf_exactdigits(x, digits, &X);
    keep = nd < 14 ? nd : 14;
    if (nd > 14) {                              /* round to 14 digits, an exact tie to even */
        int up = digits[14] > '5';
        if (digits[14] == '5') {
            up = (digits[13] - '0') & 1;
            for (i = 15; i < nd; i++)
                if (digits[i] != '0') {
                    up = 1;
                    break;
                }
        }
        if (up) {
            for (i = 13; i >= 0 && digits[i] == '9'; i--)
                digits[i] = '0';
            if (i >= 0)
                digits[i]++;
            else {                              /* 99999999999999.5 -> 1e+14 */
                memmove(digits + 1, digits, 13);
                digits[0] = '1';
                X++;
            }
        }
    }
    while (keep > 1 && digits[keep - 1] == '0')
        keep--;
    if (neg)
        out[o++] = '-';
    if (X < -4 || X >= 14) {                    /* d.ddde+XX, as %g */
        out[o++] = digits[0];
        if (keep > 1) {
            out[o++] = '.';
            memcpy(out + o, digits + 1, (size_t)keep - 1);
            o += keep - 1;
        }
        o += snprintf(out + o, sizeof out - (size_t)o, "e%c%02d", X < 0 ? '-' : '+', X < 0 ? -X : X);
    } else if (X >= 0) {
        for (i = 0; i <= X; i++)
            out[o++] = i < keep ? digits[i] : '0';
        if (keep > X + 1) {
            out[o++] = '.';
            memcpy(out + o, digits + X + 1, (size_t)(keep - X - 1));
            o += keep - X - 1;
        }
    } else {
        out[o++] = '0';
        out[o++] = '.';
        for (i = 0; i < -X - 1; i++)
            out[o++] = '0';
        memcpy(out + o, digits, (size_t)keep);
        o += keep;
    }
    out[o] = 0;
    return snprintf(buf, size, "%s", out);
}

double sf_strtod(sf_State *S, const char *s, size_t n) {
    /* Parse a pre-checked ASCII decimal token s[0..n) regardless of LC_NUMERIC (decimal_point swap). */
    const char *dot = (const char *)memchr(s, '.', n);
    const char *dp = NULL;
    char buf[512], *tmp;
    size_t dplen = 0, need;
    double x;
    if (dot != NULL) {
        dp = localeconv()->decimal_point;
        if (dp == NULL || (dp[0] == '.' && dp[1] == '\0'))
            dot = NULL;
        else
            dplen = strlen(dp);
    }
    if (dot == NULL && s[n] == '\0')
        return strtod(s, NULL);
    if (dot != NULL)
        need = S != NULL ? sf_addsize(S, n - 1, dplen + 1) : n - 1 + dplen + 1;
    else
        need = S != NULL ? sf_addsize(S, n, 1) : n + 1;
    if (need <= sizeof buf)
        tmp = buf;
    else {
        if (S == NULL)
            return strtod(s, NULL);
        tmp = (char *)sf_realloc(S, NULL, 0, need);
    }
    if (dot != NULL) {
        size_t pre = (size_t)(dot - s);
        memcpy(tmp, s, pre);
        memcpy(tmp + pre, dp, dplen);
        memcpy(tmp + pre + dplen, dot + 1, n - pre - 1);
        tmp[need - 1] = '\0';
    } else {
        memcpy(tmp, s, n);
        tmp[n] = '\0';
    }
    x = strtod(tmp, NULL);
    if (tmp != buf)
        sf_free(S, tmp, need);
    return x;
}

static const char *const KEYWORDS[] = {
    "and", "break", "class", "const", "continue", "do", "else", "elseif", "end", "false", "for", "func", "if",
    "import", "in", "let", "nil", "not", "or", "return", "self", "super", "then", "true", "while", NULL
};

static int is_ident(const sf_Str *k) {
    /* a dict key written as a name ({x = 1}); others are written ['배경 1'] */
    uint32_t i;
    const char *const *kw;
    if (k->len == 0)
        return 0;
    for (i = 0; i < k->len; i++) {
        unsigned char c = (unsigned char)k->data[i];
        int letter = (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || c == '_';
        if (!(letter || (i > 0 && c >= '0' && c <= '9')))
            return 0;
    }
    for (kw = KEYWORDS; *kw != NULL; kw++)
        if (strcmp(*kw, k->data) == 0)
            return 0;
    return 1;
}

static void quote(sf_State *S, sf_Buf *b, const sf_Str *s) {
    /* the string as a single-quoted literal: 명세 1.8 escapes, \u{1B} for other control characters */
    uint32_t i = 0;
    sf_bufadd(S, b, "'", 1);
    while (i < s->len) {
        uint32_t start = i;
        while (i < s->len) {
            unsigned char c = (unsigned char)s->data[i];
            if (c < 32 || c == 127 || c == '\\' || c == '\'' || c == '{' || c == '}')
                break;
            i++;
        }
        if (i > start)
            sf_bufadd(S, b, s->data + start, i - start);
        if (i < s->len) {
            unsigned char c = (unsigned char)s->data[i++];
            const char *e;
            char hex[16];
            switch (c) {
            case '\\': e = "\\\\"; break;
            case '\'': e = "\\'"; break;
            case '\n': e = "\\n"; break;
            case '\t': e = "\\t"; break;
            case '\r': e = "\\r"; break;
            case '\a': e = "\\a"; break;
            case '\b': e = "\\b"; break;
            case '\f': e = "\\f"; break;
            case '\v': e = "\\v"; break;
            case '{': e = "\\{"; break;
            case '}': e = "\\}"; break;
            default:
                snprintf(hex, sizeof hex, "\\u{%X}", c);
                e = hex;
                break;
            }
            sf_bufaddc(S, b, e);
        }
    }
    sf_bufadd(S, b, "'", 1);
}

/* toStr of lists and dicts (values.py to_str) without C recursion: a stack of the containers being written
   and a set of them (values.py `active`: a container met again inside itself is written {...}). Each open
   container is also a temporary root: an object's toStr method may drop the last other reference to it.
   It also counts as being looped over (`iterating`, 명세 3.4, 3.5): an object's toStr method inside cannot
   change its length. sf_tostr takes the counts back when an error leaves containers open.
   The stack and the set are C memory, owned by sf_tostr's frame (freed on every way out). */

typedef struct TFrame {
    sf_Value v;
    uint32_t i;                 /* the next list index, or the dict cursor (sf_dictnext) */
    uint8_t first;
} TFrame;

typedef struct TsCtx {
    sf_Value v;
    sf_Buf b;
    TFrame *frames;
    uint32_t nframes, capframes;
    const void **set;           /* open addressing, NULL empty; size a power of two */
    uint32_t nset, capset;
    sf_Str *s;
} TsCtx;

static uint32_t set_slot(const TsCtx *c, const void *p) {
    uint32_t i = (uint32_t)(((uintptr_t)p >> 4) * 2654435761u) & (c->capset - 1);
    while (c->set[i] != NULL && c->set[i] != p)
        i = (i + 1) & (c->capset - 1);
    return i;
}

static int active_has(const TsCtx *c, const void *p) {
    return c->capset != 0 && c->set[set_slot(c, p)] == p;
}

static void active_add(sf_State *S, TsCtx *c, const void *p) {
    if ((c->nset + 1) * 2 > c->capset) {       /* grow: put every entry back */
        const void **old = c->set;
        uint32_t oldcap = c->capset, k, cap = sf_growcap(S, c->capset, (uint64_t)(c->nset + 1) * 2, 16, sizeof(void *));
        const void **set;
        S->nogc++;
        set = (const void **)sf_realloc(S, NULL, 0, (size_t)cap * sizeof(void *));
        S->nogc--;
        memset(set, 0, (size_t)cap * sizeof(void *));
        c->set = set;
        c->capset = cap;
        for (k = 0; k < oldcap; k++)
            if (old[k] != NULL)
                c->set[set_slot(c, old[k])] = old[k];
        if (old != NULL)
            sf_free(S, (void *)old, (size_t)oldcap * sizeof(void *));
    }
    c->set[set_slot(c, p)] = p;
    c->nset++;
}

static void active_remove(TsCtx *c, const void *p) {
    uint32_t i = set_slot(c, p), j;
    c->set[i] = NULL;                           /* remove, then put back the run after it */
    c->nset--;
    for (j = (i + 1) & (c->capset - 1); c->set[j] != NULL; j = (j + 1) & (c->capset - 1)) {
        const void *x = c->set[j];
        c->set[j] = NULL;
        c->set[set_slot(c, x)] = x;
    }
}

static void iter_count(sf_Value v, int by) {
    if (sf_istag(v, SF_TLIST))
        sf_aslist(v)->iterating += (uint32_t)by;
    else
        sf_asdict(v)->iterating += (uint32_t)by;
}

static void open_container(sf_State *S, TsCtx *c, sf_Value v) {
    if (c->nframes == c->capframes) {
        uint32_t cap = sf_growcap(S, c->capframes, (uint64_t)c->nframes + 1, 16, sizeof(TFrame));
        S->nogc++;
        c->frames = (TFrame *)sf_realloc(S, c->frames, (size_t)c->capframes * sizeof(TFrame),
                                         (size_t)cap * sizeof(TFrame));
        S->nogc--;
        c->capframes = cap;
    }
    sf_pushtemp(S, v);                          /* kept until its '}' */
    active_add(S, c, sf_ptr(v));
    iter_count(v, 1);
    c->frames[c->nframes].v = v;
    c->frames[c->nframes].i = 0;
    c->frames[c->nframes].first = 1;
    c->nframes++;
    sf_bufaddc(S, &c->b, "{");
}

static void close_container(sf_State *S, TsCtx *c) {
    TFrame *f = &c->frames[--c->nframes];
    iter_count(f->v, -1);
    active_remove(c, sf_ptr(f->v));
    sf_poptemp(S, 1);
    sf_bufaddc(S, &c->b, "}");
}

static void put_value(sf_State *S, TsCtx *c, sf_Value v, int inner) {
    /* one value: written now, or a container opened (its items come from the loop in tostr_body) */
    sf_Buf *b = &c->b;
    char num[40];
    if (sf_isnum(v)) {
        sf_fmtnum(sf_tonum(v), num, sizeof num);
        sf_bufaddc(S, b, num);
        return;
    }
    switch (sf_tag(v)) {
    case SF_TCONST:
        sf_bufaddc(S, b, v == SF_TRUE ? "true" : v == SF_FALSE ? "false" : "nil");
        return;
    case SF_TSTR:
        if (inner)
            quote(S, b, sf_asstr(v));
        else
            sf_bufadd(S, b, sf_asstr(v)->data, sf_asstr(v)->len);
        return;
    case SF_TLIST:
    case SF_TDICT:
        if (active_has(c, sf_ptr(v)))
            sf_bufaddc(S, b, "{...}");
        else if (sf_tag(v) == SF_TLIST && sf_aslist(v)->len == 0)
            sf_bufaddc(S, b, "{}");
        else if (sf_tag(v) == SF_TDICT && sf_asdict(v)->count == 0)
            sf_bufaddc(S, b, "{=}");
        else
            open_container(S, c, v);
        return;
    case SF_TOBJ: {
        sf_Obj *o = sf_asobj(v);
        if (sf_dictget(o->cls->methods, S->s_tostr) != NULL) {   /* the class's toStr method (명세 6.9) */
            sf_Str *out = NULL;
            if (S->tostr_hook == NULL || !S->tostr_hook(S, o, &out))
                sf_throwf(S, "toStr() needs the VM");
            sf_bufadd(S, b, out->data, out->len);
            return;
        }
        sf_bufadd(S, b, o->cls->name->data, o->cls->name->len);
        sf_bufaddc(S, b, " obj");
        return;
    }
    case SF_TCLASS:
        sf_bufaddc(S, b, "class ");
        sf_bufadd(S, b, sf_asclass(v)->name->data, sf_asclass(v)->name->len);
        return;
    default:
        sf_bufaddc(S, b, "func");
        return;
    }
}

static void tostr_body(sf_State *S, void *ud) {
    TsCtx *c = (TsCtx *)ud;
    put_value(S, c, c->v, 0);
    while (c->nframes > 0) {
        TFrame *f = &c->frames[c->nframes - 1];
        if (sf_istag(f->v, SF_TLIST)) {
            sf_List *l = sf_aslist(f->v);
            if (f->i < l->len) {                /* (the items may change, the length cannot) */
                sf_Value x = l->items[f->i];
                if (f->i > 0)
                    sf_bufaddc(S, &c->b, ", ");
                f->i++;
                put_value(S, c, x, 1);
            } else
                close_container(S, c);
        } else {
            sf_DEntry *e = sf_dictnext(sf_asdict(f->v), &f->i);
            if (e != NULL) {
                sf_Str *key = e->key;
                sf_Value x = e->val;
                if (!f->first)
                    sf_bufaddc(S, &c->b, ", ");
                f->first = 0;
                if (is_ident(key))
                    sf_bufadd(S, &c->b, key->data, key->len);
                else {
                    sf_bufaddc(S, &c->b, "[");
                    quote(S, &c->b, key);
                    sf_bufaddc(S, &c->b, "]");
                }
                sf_bufaddc(S, &c->b, " = ");
                put_value(S, c, x, 1);
            } else
                close_container(S, c);
        }
    }
    c->s = sf_newstr(S, c->b.p != NULL ? c->b.p : "", c->b.n);
}

sf_Str *sf_tostr(sf_State *S, sf_Value v) {
    /* the buffers live here, outside the protection point, so an error inside frees them too */
    TsCtx c;
    int err;
    if (sf_isnum(v)) {                          /* a number or a constant: no buffer, no protection (8단계) */
        char num[40];
        int n = sf_fmtnum(sf_tonum(v), num, sizeof num);
        return sf_newstr(S, num, (size_t)n);
    }
    if (sf_tag(v) == SF_TSTR)
        return sf_asstr(v);
    if (sf_tag(v) == SF_TCONST)
        return sf_newcstr(S, v == SF_TRUE ? "true" : v == SF_FALSE ? "false" : "nil");
    memset(&c, 0, sizeof c);
    c.v = v;
    sf_pushtemp(S, v);
    err = sf_protect(S, tostr_body, &c);
    while (c.nframes > 0)                       /* an error left them open: no longer looped over (they are
                                                   still there: nothing was made since the error) */
        iter_count(c.frames[--c.nframes].v, -1);
    sf_buffree(S, &c.b);
    if (c.frames != NULL)
        sf_free(S, c.frames, (size_t)c.capframes * sizeof(TFrame));
    if (c.set != NULL)
        sf_free(S, (void *)c.set, (size_t)c.capset * sizeof(void *));
    sf_poptemp(S, 1);
    if (err)
        sf_rethrow(S);
    return c.s;
}
