/* The standard modules, part 1 (표준함수모듈.md; 7.4): str (without patterns and format), list, dict, math (os
   is sf_os.c). Ports of 0-AST-interpreter/sofia/stdlib.py with its messages.

   A function for ':' gets the receiver as argument 0 (S->stack[c->base]) and its own arguments after it;
   the same C function serves the module value (str.upper(s)): flag 2 on the native says to check the
   receiver first (stdlib.py module_value_fn). Strings are counted in characters (code points), as in the
   reference. The random numbers are Python's (MT19937 and its seeding), so a seeded program gives the same
   numbers in both implementations. */
#include <limits.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>

#include "sf_core.h"

#if !SF_NO_OS
#include <time.h>
#endif

/* The seed of math.random before math.randomSeed: the time, as the reference. A build without os has no
   clock to ask: the numbers are the same each run unless the build gives SF_SEED (sfconf.h). */
#ifndef SF_SEED
#if SF_NO_OS
#define SF_SEED() 0u
#else
#define SF_SEED() ((uint64_t)time(NULL) ^ ((uint64_t)clock() << 32))
#endif
#endif

#define RECV (S->stack[c->base])
#define ARG(i) ((uint32_t)(i) + 1 < c->nargs ? S->stack[c->base + 1 + (i)] : SF_NIL)   /* after the receiver */
#define NARGS (c->nargs - 1)

static sf_Str *recv_src(sf_State *S, sf_Call *c) {
    return sf_callrecv(S, c);
}

void sf_arity(sf_State *S, sf_Call *c, uint32_t n, uint32_t lo, int64_t hi) {
    char exp[48];
    if (lo <= n && (hi < 0 || n <= (uint64_t)hi))
        return;
    if (hi < 0)
        snprintf(exp, sizeof exp, "%u or more", (unsigned)lo);
    else if (lo == hi)
        snprintf(exp, sizeof exp, "%u", (unsigned)lo);
    else if (hi == (int64_t)lo + 1)
        snprintf(exp, sizeof exp, "%u or %u", (unsigned)lo, (unsigned)hi);
    else
        snprintf(exp, sizeof exp, "%u to %u", (unsigned)lo, (unsigned)hi);
    sf_rterror(S, "wrong number of arguments to %S (expected %s, got %u)", sf_calldisplay(S, c), exp, n);
}

sf_Value sf_needarg(sf_State *S, sf_Call *c, sf_Value v, uint32_t i, int tag, const char *what) {
    int ok = tag == 0 ? sf_isnum(v) : sf_istag(v, tag);
    if (!ok)
        sf_rterror(S, "argument %u of %S must be a %s (got %s)", i + 1, sf_calldisplay(S, c), what, sf_typename(v));
    return v;
}

static int64_t need_int_v(sf_State *S, sf_Call *c, sf_Value v, uint32_t i, int nonneg) {
    char num[32];
    double x = sf_tonum(sf_needarg(S, c, v, i, 0, "num"));
    if (!isfinite(x) || x != floor(x)) {
        sf_fmtnum(x, num, sizeof num);
        sf_rterror(S, "argument %u of %S must be an integer (got %s)", i + 1, sf_calldisplay(S, c), num);
    }
    if (fabs(x) > 9007199254740992.0) {
        sf_fmtnum(x, num, sizeof num);
        sf_rterror(S, "argument %u of %S must be an integer between -2^53 and 2^53 (got %s)", i + 1, sf_calldisplay(S, c), num);
    }
    if (nonneg && x < 0) {
        sf_fmtnum(x, num, sizeof num);
        sf_rterror(S, "argument %u of %S must be 0 or more (got %s)", i + 1, sf_calldisplay(S, c), num);
    }
    return (int64_t)x;
}

int64_t sf_needint(sf_State *S, sf_Call *c, sf_Value v, uint32_t i, int nonneg) {
    return need_int_v(S, c, v, i, nonneg);      /* (for sf_bit.c) */
}

#define NEED(i, tag, what) sf_needarg(S, c, ARG(i), (i), (tag), (what))
#define NEED_INT(i, nonneg) need_int_v(S, c, ARG(i), (i), (nonneg))

uint32_t sf_ret1(sf_State *S, sf_Call *c, sf_Value v) {
    sf_growtop(S, (uint64_t)c->base + 1);
    S->stack[c->base] = v;
    return 1;
}

static void check_recv(sf_State *S, sf_Call *c, int tag, const char *tname) {
    /* a module value (str.upper(s)): argument 1 is the receiver */
    if (!(((sf_GC *)c->fn)->flags & 2))
        return;
    if (c->nargs == 0)
        sf_rterror(S, "argument 1 of %S must be a %s (got nil)", sf_calldisplay(S, c), tname);
    if (!sf_istag(RECV, tag))
        sf_rterror(S, "argument 1 of %S must be a %s (got %s)", sf_calldisplay(S, c), tname, sf_typename(RECV));
}

static sf_Value str_of(sf_State *S, const char *p, size_t n) {
    return sf_vstr(sf_newstr(S, p, n));
}

static void clamp_range(sf_State *S, sf_Call *c, uint32_t n, uint32_t *i, uint32_t *j) {
    int64_t a = NEED_INT(0, 1), b = n;
    if (NARGS > 1 && !sf_isnilv(ARG(1)))
        b = NEED_INT(1, 1);
    *i = a < (int64_t)n ? (uint32_t)a : n;
    *j = b < (int64_t)n ? (uint32_t)b : n;
}

/* ---------------------------------------------------------------- random numbers (Python's random.Random) */

#define MT_N 624
#define MT_M 397

typedef struct Rng {
    uint32_t mt[MT_N];
    int mti;
} Rng;

static void init_genrand(Rng *r, uint32_t s) {
    int i;
    r->mt[0] = s;
    for (i = 1; i < MT_N; i++)
        r->mt[i] = 1812433253u * (r->mt[i - 1] ^ (r->mt[i - 1] >> 30)) + (uint32_t)i;
    r->mti = MT_N;
}

static void init_by_array(Rng *r, const uint32_t *key, size_t len) {
    size_t i = 1, j = 0, k;
    init_genrand(r, 19650218u);
    for (k = MT_N > len ? MT_N : len; k; k--) {
        r->mt[i] = (r->mt[i] ^ ((r->mt[i - 1] ^ (r->mt[i - 1] >> 30)) * 1664525u)) + key[j] + (uint32_t)j;
        i++;
        j++;
        if (i >= MT_N) {
            r->mt[0] = r->mt[MT_N - 1];
            i = 1;
        }
        if (j >= len)
            j = 0;
    }
    for (k = MT_N - 1; k; k--) {
        r->mt[i] = (r->mt[i] ^ ((r->mt[i - 1] ^ (r->mt[i - 1] >> 30)) * 1566083941u)) - (uint32_t)i;
        i++;
        if (i >= MT_N) {
            r->mt[0] = r->mt[MT_N - 1];
            i = 1;
        }
    }
    r->mt[0] = 0x80000000u;
}

static uint32_t genrand(Rng *r) {
    static const uint32_t mag01[2] = {0u, 0x9908b0dfu};
    uint32_t y;
    if (r->mti >= MT_N) {
        int kk;
        for (kk = 0; kk < MT_N - MT_M; kk++) {
            y = (r->mt[kk] & 0x80000000u) | (r->mt[kk + 1] & 0x7fffffffu);
            r->mt[kk] = r->mt[kk + MT_M] ^ (y >> 1) ^ mag01[y & 1u];
        }
        for (; kk < MT_N - 1; kk++) {
            y = (r->mt[kk] & 0x80000000u) | (r->mt[kk + 1] & 0x7fffffffu);
            r->mt[kk] = r->mt[kk + (MT_M - MT_N)] ^ (y >> 1) ^ mag01[y & 1u];
        }
        y = (r->mt[MT_N - 1] & 0x80000000u) | (r->mt[0] & 0x7fffffffu);
        r->mt[MT_N - 1] = r->mt[MT_M - 1] ^ (y >> 1) ^ mag01[y & 1u];
        r->mti = 0;
    }
    y = r->mt[r->mti++];
    y ^= y >> 11;
    y ^= (y << 7) & 0x9d2c5680u;
    y ^= (y << 15) & 0xefc60000u;
    y ^= y >> 18;
    return y;
}

static void seed_u64(Rng *r, uint64_t n) {     /* random.seed(int): the 32-bit words of abs(n) */
    uint32_t key[2];
    size_t len = 0;
    if (n == 0)
        key[len++] = 0;
    while (n != 0) {
        key[len++] = (uint32_t)n;
        n >>= 32;
    }
    init_by_array(r, key, len);
}

static uint64_t py_hash_double(double v) {
    /* CPython _Py_HashDouble (64-bit): the int value for an integral float, else a hash mod 2^61-1 */
    const uint64_t mod = (UINT64_C(1) << 61) - 1;
    int e, sign = 1;
    uint64_t x = 0, y;
    double m;
    if (v != v)                                 /* not used: math.randomSeed refuses nan */
        return 0;
    if (isinf(v))
        return v > 0 ? 314159 : (uint64_t)-314159;
    m = frexp(v, &e);
    if (m < 0) {
        sign = -1;
        m = -m;
    }
    while (m != 0) {
        x = ((x << 28) & mod) | x >> (61 - 28);
        m *= 268435456.0;
        e -= 28;
        y = (uint64_t)m;
        m -= (double)y;
        x += y;
        if (x >= mod)
            x -= mod;
    }
    e = e >= 0 ? e % 61 : 61 - 1 - ((-1 - e) % 61);
    x = ((x << e) & mod) | x >> (61 - e);
    if (sign < 0)
        x = (uint64_t)0 - x;
    if (x == (uint64_t)-1)
        x = (uint64_t)-2;
    return x;
}

static void seed_float(Rng *r, double v) {
    /* random.seed(float): the hash taken as size_t (_randommodule.c; only an int seed uses abs) */
    seed_u64(r, py_hash_double(v));
}

static Rng *the_rng(sf_State *S, int seed) {
    /* each state has its own (the reference: one random.Random per interpreter), made at its first use;
       seeded with SF_SEED unless math.randomSeed is about to seed it */
    if (S->rng == NULL) {
        Rng *r = (Rng *)sf_realloc(S, NULL, 0, sizeof(Rng));
        if (seed)
            seed_u64(r, (uint64_t)SF_SEED());
        S->rng = r;
        S->rngsize = sizeof(Rng);
    }
    return (Rng *)S->rng;
}

static double rng_random(Rng *r) {
    uint32_t a = genrand(r) >> 5, b = genrand(r) >> 6;
    return (a * 67108864.0 + b) * (1.0 / 9007199254740992.0);
}

static uint64_t getrandbits(Rng *r, int k) {
    uint64_t out = 0;
    int shift = 0;
    if (k <= 32)
        return k == 0 ? 0 : genrand(r) >> (32 - k);
    while (k > 0) {                             /* least significant word first */
        uint32_t w = genrand(r);
        if (k < 32)
            w >>= (32 - k);
        out |= (uint64_t)w << shift;
        shift += 32;
        k -= 32;
    }
    return out;
}

static uint64_t randbelow(Rng *r, uint64_t n) {
    int k = 0;
    uint64_t x;
    for (x = n; x != 0; x >>= 1)
        k++;
    x = getrandbits(r, k);
    while (x >= n)
        x = getrandbits(r, k);
    return x;
}

/* ---------------------------------------------------------------- str */

static int is_space(unsigned char ch) {
    return ch == ' ' || ch == '\t' || ch == '\n' || ch == '\r' || ch == '\f' || ch == '\v';
}

static const unsigned char *twoway(const unsigned char *h, const unsigned char *z, const unsigned char *n, size_t l) {
    /* The Two-Way search (Crochemore and Perrin 1991; laid out as musl's memmem): time linear in the text
       whatever the pattern, like CPython's str.find for long patterns, and no memory but the tables here.
       A match of valid UTF-8 in valid UTF-8 starts at a character, so bytes give Python's answer. */
    size_t i, ip, jp, k, p, ms, p0, mem, mem0;
    size_t byteset[256 / (8 * sizeof(size_t))];
    size_t shift[256];
    memset(byteset, 0, sizeof byteset);
    for (i = 0; i < l; i++) {                   /* the bytes of the pattern, and the shift for each */
        byteset[n[i] / (8 * sizeof(size_t))] |= (size_t)1 << (n[i] % (8 * sizeof(size_t)));
        shift[n[i]] = i + 1;
    }
    ip = (size_t)-1;                            /* the maximal suffix, one order */
    jp = 0;
    k = p = 1;
    while (jp + k < l) {
        if (n[ip + k] == n[jp + k]) {
            if (k == p) {
                jp += p;
                k = 1;
            } else
                k++;
        } else if (n[ip + k] > n[jp + k]) {
            jp += k;
            k = 1;
            p = jp - ip;
        } else {
            ip = jp++;
            k = p = 1;
        }
    }
    ms = ip;
    p0 = p;
    ip = (size_t)-1;                            /* and the other order */
    jp = 0;
    k = p = 1;
    while (jp + k < l) {
        if (n[ip + k] == n[jp + k]) {
            if (k == p) {
                jp += p;
                k = 1;
            } else
                k++;
        } else if (n[ip + k] < n[jp + k]) {
            jp += k;
            k = 1;
            p = jp - ip;
        } else {
            ip = jp++;
            k = p = 1;
        }
    }
    if (ip + 1 > ms + 1)                        /* the critical factorization: the longer suffix */
        ms = ip;
    else
        p = p0;
    if (memcmp(n, n + p, ms + 1) != 0) {        /* not periodic: shift past the larger half */
        mem0 = 0;
        p = (ms > l - ms - 1 ? ms : l - ms - 1) + 1;
    } else
        mem0 = l - p;                           /* periodic: remember the part already matched */
    mem = 0;
    for (;;) {
        if ((size_t)(z - h) < l)
            return NULL;
        if (byteset[h[l - 1] / (8 * sizeof(size_t))] >> (h[l - 1] % (8 * sizeof(size_t))) & 1) {
            k = l - shift[h[l - 1]];            /* the last byte first */
            if (k) {
                if (k < mem)
                    k = mem;
                h += k;
                mem = 0;
                continue;
            }
        } else {
            h += l;
            mem = 0;
            continue;
        }
        for (k = (ms + 1 > mem ? ms + 1 : mem); k < l && n[k] == h[k]; k++)    /* the right half */
            ;
        if (k < l) {
            h += k - ms;
            mem = 0;
            continue;
        }
        for (k = ms + 1; k > mem && n[k - 1] == h[k - 1]; k--)                 /* the left half */
            ;
        if (k <= mem)
            return h;
        h += p;
        mem = mem0;
    }
}

static const char *find(const char *h, size_t hn, const char *nd, size_t nn) {
    /* the first nd in h (contains, indexOf, split, replace) */
    if (nn == 0)
        return h;
    if (nn > hn)
        return NULL;
    if (nn == 1)
        return (const char *)memchr(h, (unsigned char)nd[0], hn);
    return (const char *)twoway((const unsigned char *)h, (const unsigned char *)h + hn, (const unsigned char *)nd, nn);
}

static uint32_t s_slice(sf_State *S, sf_Call *c) {
    sf_Str *s;
    uint32_t i, j, a, b;
    check_recv(S, c, SF_TSTR, "str");
    sf_arity(S, c, NARGS, 1, 2);
    s = sf_asstr(RECV);
    clamp_range(S, c, s->nchars, &i, &j);
    if (i >= j)
        return sf_ret1(S, c, str_of(S, "", 0));
    a = sf_charoffset(S, s, i);
    b = sf_charoffset(S, s, j);
    return sf_ret1(S, c, str_of(S, s->data + a, b - a));
}

static uint32_t s_case(sf_State *S, sf_Call *c, int upper) {
    sf_Str *s, *o;
    uint32_t i;
    check_recv(S, c, SF_TSTR, "str");
    sf_arity(S, c, NARGS, 0, 0);
    s = sf_asstr(RECV);
    o = sf_newstrraw(S, s->len);
    s = sf_asstr(RECV);
    for (i = 0; i < s->len; i++) {              /* ASCII letters only (표준함수모듈 3) */
        char ch = s->data[i];
        if (upper && ch >= 'a' && ch <= 'z')
            ch = (char)(ch - 32);
        else if (!upper && ch >= 'A' && ch <= 'Z')
            ch = (char)(ch + 32);
        o->data[i] = ch;
    }
    sf_strfix(o);
    return sf_ret1(S, c, sf_vstr(o));
}

static uint32_t s_upper(sf_State *S, sf_Call *c) {
    return s_case(S, c, 1);
}

static uint32_t s_lower(sf_State *S, sf_Call *c) {
    return s_case(S, c, 0);
}

static uint32_t s_trim(sf_State *S, sf_Call *c) {
    sf_Str *s;
    uint32_t a = 0, b;
    check_recv(S, c, SF_TSTR, "str");
    sf_arity(S, c, NARGS, 0, 0);
    s = sf_asstr(RECV);
    b = s->len;
    while (a < b && is_space((unsigned char)s->data[a]))
        a++;
    while (b > a && is_space((unsigned char)s->data[b - 1]))
        b--;
    return sf_ret1(S, c, str_of(S, s->data + a, b - a));
}

static uint32_t s_rep(sf_State *S, sf_Call *c) {
    sf_Str *s, *o;
    int64_t n;
    size_t total, k;
    check_recv(S, c, SF_TSTR, "str");
    sf_arity(S, c, NARGS, 1, 1);
    n = NEED_INT(0, 0);
    s = sf_asstr(RECV);
    if (n <= 0 || s->len == 0)
        return sf_ret1(S, c, str_of(S, "", 0));
    if ((uint64_t)(size_t)n != (uint64_t)n)
        sf_throw(S, S->oom);
    total = sf_mulsize(S, (size_t)n, s->len);
    o = sf_newstrraw(S, total);
    s = sf_asstr(RECV);
    for (k = 0; k < (size_t)n; k++)
        memcpy(o->data + k * s->len, s->data, s->len);
    sf_strfix(o);
    return sf_ret1(S, c, sf_vstr(o));
}

static uint32_t s_split(sf_State *S, sf_Call *c) {
    sf_Str *s, *sep;
    sf_List *l;
    const char *p, *end, *q;
    check_recv(S, c, SF_TSTR, "str");
    sf_arity(S, c, NARGS, 1, 1);
    sep = sf_asstr(NEED(0, SF_TSTR, "str"));
    if (sep->len == 0)
        sf_rterror(S, "argument 1 of %S must be a non-empty str (got ''); for each character use for ch in %S",
                   sf_calldisplay(S, c), recv_src(S, c));
    l = sf_newlist(S, 0);
    sf_pushtemp(S, sf_vlist(l));
    s = sf_asstr(RECV);
    p = s->data;
    end = s->data + s->len;
    for (;;) {                                  /* Python str.split(sep) */
        size_t off = (size_t)(p - s->data);
        sf_Value piece;
        q = find(p, (size_t)(end - p), sep->data, sep->len);
        piece = str_of(S, s->data + off, (size_t)((q != NULL ? q : end) - p));
        s = sf_asstr(RECV);
        sep = sf_asstr(ARG(0));
        sf_listpush(S, l, piece);
        if (q == NULL)
            break;
        p = s->data + off + (size_t)(q - (s->data + off)) + sep->len;
        end = s->data + s->len;
    }
    sf_poptemp(S, 1);
    return sf_ret1(S, c, sf_vlist(l));
}

static uint32_t s_contains(sf_State *S, sf_Call *c) {
    sf_Str *s, *x;
    check_recv(S, c, SF_TSTR, "str");
    sf_arity(S, c, NARGS, 1, 1);
    x = sf_asstr(NEED(0, SF_TSTR, "str"));
    s = sf_asstr(RECV);
    return sf_ret1(S, c, sf_vbool(find(s->data, s->len, x->data, x->len) != NULL));
}

static uint32_t s_startsWith(sf_State *S, sf_Call *c) {
    sf_Str *s, *x;
    check_recv(S, c, SF_TSTR, "str");
    sf_arity(S, c, NARGS, 1, 1);
    x = sf_asstr(NEED(0, SF_TSTR, "str"));
    s = sf_asstr(RECV);
    return sf_ret1(S, c, sf_vbool(x->len <= s->len && memcmp(s->data, x->data, x->len) == 0));
}

static uint32_t s_endsWith(sf_State *S, sf_Call *c) {
    sf_Str *s, *x;
    check_recv(S, c, SF_TSTR, "str");
    sf_arity(S, c, NARGS, 1, 1);
    x = sf_asstr(NEED(0, SF_TSTR, "str"));
    s = sf_asstr(RECV);
    return sf_ret1(S, c, sf_vbool(x->len <= s->len && memcmp(s->data + s->len - x->len, x->data, x->len) == 0));
}

static uint32_t s_indexOf(sf_State *S, sf_Call *c) {
    sf_Str *s, *part;
    uint32_t init = 0, off;
    const char *q;
    check_recv(S, c, SF_TSTR, "str");
    sf_arity(S, c, NARGS, 1, 2);
    part = sf_asstr(NEED(0, SF_TSTR, "str"));
    s = sf_asstr(RECV);
    if (NARGS > 1 && !sf_isnilv(ARG(1))) {
        int64_t k = NEED_INT(1, 1);
        init = k < (int64_t)s->nchars ? (uint32_t)k : s->nchars;
    }
    if (part->len == 0)
        return sf_ret1(S, c, sf_vnum(init));
    off = sf_charoffset(S, s, init);
    q = find(s->data + off, s->len - off, part->data, part->len);
    if (q == NULL)
        return sf_ret1(S, c, SF_NIL);
    /* init is already the character index of off. Never recount the prefix on
       every call when scanning a string with successive indexOf(part, init). */
    if (s->ascii)
        return sf_ret1(S, c, sf_vnum((double)(q - s->data)));
    for (const char *p = s->data + off; p < q; p++)
        if (((unsigned char)*p & 0xC0) != 0x80)
            init++;
    return sf_ret1(S, c, sf_vnum(init));
}

static uint32_t s_replace(sf_State *S, sf_Call *c) {
    /* Python str.replace(old, new): every occurrence, left to right, not overlapping */
    sf_Str *s, *old, *nw, *o;
    size_t count = 0, len, w = 0;
    const char *p, *q, *end;
    check_recv(S, c, SF_TSTR, "str");
    sf_arity(S, c, NARGS, 2, 2);
    old = sf_asstr(NEED(0, SF_TSTR, "str"));
    nw = sf_asstr(NEED(1, SF_TSTR, "str"));
    if (old->len == 0)
        sf_rterror(S, "argument 1 of %S must be a non-empty str (got '')", sf_calldisplay(S, c));
    s = sf_asstr(RECV);
    end = s->data + s->len;
    for (p = s->data; (q = find(p, (size_t)(end - p), old->data, old->len)) != NULL; p = q + old->len)
        count++;
    len = s->len - count * old->len;
    len = sf_addsize(S, len, sf_mulsize(S, count, nw->len));
    o = sf_newstrraw(S, len);
    for (p = s->data; (q = find(p, (size_t)(end - p), old->data, old->len)) != NULL; p = q + old->len) {
        memcpy(o->data + w, p, (size_t)(q - p));
        w += (size_t)(q - p);
        memcpy(o->data + w, nw->data, nw->len);
        w += nw->len;
    }
    memcpy(o->data + w, p, (size_t)(end - p));
    sf_strfix(o);
    return sf_ret1(S, c, sf_vstr(o));
}

static uint32_t s_code(sf_State *S, sf_Call *c) {
    const unsigned char *p;
    uint32_t cp, n, i;
    sf_Str *s;
    check_recv(S, c, SF_TSTR, "str");
    sf_arity(S, c, NARGS, 0, 0);
    s = sf_asstr(RECV);
    if (s->len == 0)
        sf_rterror(S, "cannot get the code of an empty str");
    p = (const unsigned char *)s->data;
    if (p[0] < 0x80)
        return sf_ret1(S, c, sf_vnum(p[0]));
    n = p[0] >= 0xF0 ? 3 : p[0] >= 0xE0 ? 2 : 1;
    cp = p[0] & (0x3F >> n);
    for (i = 1; i <= n; i++)
        cp = (cp << 6) | (p[i] & 0x3F);
    return sf_ret1(S, c, sf_vnum(cp));
}

static uint32_t m_fromCode(sf_State *S, sf_Call *c) {
    /* str.fromCode(n, ...): no receiver */
    uint32_t i, k = 0;
    size_t len = 0;
    sf_Str *o;
    for (i = 0; i < c->nargs; i++) {
        int64_t n = need_int_v(S, c, S->stack[c->base + i], i, 0);
        if (n < 0 || n > 0x10FFFF || (n >= 0xD800 && n <= 0xDFFF))
            sf_rterror(S, "argument %u of %S must be a code point from 0 to 0x10FFFF, except 0xD800 to 0xDFFF (got %I)",
                       i + 1, sf_calldisplay(S, c), n);
        len += n < 0x80 ? 1 : n < 0x800 ? 2 : n < 0x10000 ? 3 : 4;
    }
    o = sf_newstrraw(S, len);
    for (i = 0; i < c->nargs; i++) {
        uint32_t n = (uint32_t)sf_tonum(S->stack[c->base + i]);
        unsigned char *w = (unsigned char *)o->data + k;
        if (n < 0x80) {
            w[0] = (unsigned char)n;
            k += 1;
        } else if (n < 0x800) {
            w[0] = (unsigned char)(0xC0 | (n >> 6));
            w[1] = (unsigned char)(0x80 | (n & 0x3F));
            k += 2;
        } else if (n < 0x10000) {
            w[0] = (unsigned char)(0xE0 | (n >> 12));
            w[1] = (unsigned char)(0x80 | ((n >> 6) & 0x3F));
            w[2] = (unsigned char)(0x80 | (n & 0x3F));
            k += 3;
        } else {
            w[0] = (unsigned char)(0xF0 | (n >> 18));
            w[1] = (unsigned char)(0x80 | ((n >> 12) & 0x3F));
            w[2] = (unsigned char)(0x80 | ((n >> 6) & 0x3F));
            w[3] = (unsigned char)(0x80 | (n & 0x3F));
            k += 4;
        }
    }
    sf_strfix(o);
    return sf_ret1(S, c, sf_vstr(o));
}

/* ---------------------------------------------------------------- list */

static void check_list_mut(sf_State *S, sf_Call *c, sf_List *l) {
    if (l->locked)
        sf_rterror(S, "cannot modify a const list; make a copy with %S:copy()", recv_src(S, c));
}

static void check_list_len(sf_State *S, sf_Call *c, sf_List *l) {
    check_list_mut(S, c, l);
    if (l->iterating)
        sf_rterror(S, "cannot change list length while looping over it; loop over %S:copy(), or remove backwards with a numeric for",
                   recv_src(S, c));
}

static uint32_t l_push(sf_State *S, sf_Call *c) {
    sf_List *l;
    check_recv(S, c, SF_TLIST, "list");
    sf_arity(S, c, NARGS, 1, 1);
    l = sf_aslist(RECV);
    check_list_len(S, c, l);
    sf_listpush(S, l, ARG(0));
    return 0;
}

static uint32_t l_pop(sf_State *S, sf_Call *c) {
    sf_List *l;
    check_recv(S, c, SF_TLIST, "list");
    sf_arity(S, c, NARGS, 0, 0);
    l = sf_aslist(RECV);
    check_list_mut(S, c, l);
    if (l->len == 0)
        sf_rterror(S, "cannot pop from an empty list; check len(%S) > 0 first", recv_src(S, c));
    check_list_len(S, c, l);
    return sf_ret1(S, c, l->items[--l->len]);
}

static uint32_t list_pos(sf_State *S, sf_Call *c, sf_List *l, int insert) {
    char num[32];
    double i = sf_tonum(NEED(0, 0, "num"));
    if (!isfinite(i) || i != floor(i)) {
        sf_fmtnum(i, num, sizeof num);
        sf_rterror(S, "argument 1 of %S must be an integer (got %s)", sf_calldisplay(S, c), num);
    }
    if (i < 0 || (insert ? i > l->len : i >= l->len)) {
        sf_fmtnum(i, num, sizeof num);
        sf_rterror(S, "list index %s out of range (length %u)", num, l->len);
    }
    return (uint32_t)i;
}

static uint32_t l_insert(sf_State *S, sf_Call *c) {
    sf_List *l;
    uint32_t i;
    check_recv(S, c, SF_TLIST, "list");
    sf_arity(S, c, NARGS, 2, 2);
    l = sf_aslist(RECV);
    check_list_mut(S, c, l);
    i = list_pos(S, c, l, 1);
    check_list_len(S, c, l);
    sf_listinsert(S, l, i, ARG(1));
    return 0;
}

static uint32_t l_remove(sf_State *S, sf_Call *c) {
    sf_List *l;
    uint32_t i;
    check_recv(S, c, SF_TLIST, "list");
    sf_arity(S, c, NARGS, 1, 1);
    l = sf_aslist(RECV);
    check_list_mut(S, c, l);
    i = list_pos(S, c, l, 0);
    check_list_len(S, c, l);
    return sf_ret1(S, c, sf_listremove(l, i));
}

static uint32_t l_indexOf(sf_State *S, sf_Call *c) {
    sf_List *l;
    uint32_t init = 0, k;
    check_recv(S, c, SF_TLIST, "list");
    sf_arity(S, c, NARGS, 1, 2);
    l = sf_aslist(RECV);
    if (NARGS > 1 && !sf_isnilv(ARG(1))) {
        int64_t n = NEED_INT(1, 1);
        init = n < (int64_t)l->len ? (uint32_t)n : l->len;
    }
    for (k = init; k < sf_aslist(RECV)->len; k++)
        if (sf_equal(S, sf_aslist(RECV)->items[k], ARG(0)))
            return sf_ret1(S, c, sf_vnum(k));
    return sf_ret1(S, c, SF_NIL);
}

static uint32_t l_contains(sf_State *S, sf_Call *c) {
    uint32_t k;
    check_recv(S, c, SF_TLIST, "list");
    sf_arity(S, c, NARGS, 1, 1);
    for (k = 0; k < sf_aslist(RECV)->len; k++)
        if (sf_equal(S, sf_aslist(RECV)->items[k], ARG(0)))
            return sf_ret1(S, c, SF_TRUE);
    return sf_ret1(S, c, SF_FALSE);
}

static sf_List *copy_items(sf_State *S, sf_Value lv, uint32_t i, uint32_t j) {
    sf_List *o = sf_newlist(S, j > i ? j - i : 0);
    sf_List *l = sf_aslist(lv);
    if (j > i) {
        memcpy(o->items, l->items + i, (size_t)(j - i) * sizeof(sf_Value));
        o->len = j - i;
    }
    return o;
}

static uint32_t l_slice(sf_State *S, sf_Call *c) {
    uint32_t i, j;
    check_recv(S, c, SF_TLIST, "list");
    sf_arity(S, c, NARGS, 1, 2);
    clamp_range(S, c, sf_aslist(RECV)->len, &i, &j);
    return sf_ret1(S, c, sf_vlist(copy_items(S, RECV, i, j)));
}

static uint32_t l_copy(sf_State *S, sf_Call *c) {
    check_recv(S, c, SF_TLIST, "list");
    sf_arity(S, c, NARGS, 0, 0);
    return sf_ret1(S, c, sf_vlist(copy_items(S, RECV, 0, sf_aslist(RECV)->len)));
}

static sf_Value call1(sf_State *S, sf_Value f, sf_Value a, sf_Value b, int nargs) {
    /* stdlib.py call1: f(a [, b]), its first result or nil */
    uint32_t slot = S->stacktop, n;
    sf_Value r;
    sf_growtop(S, (uint64_t)slot + 1 + nargs);
    S->stack[slot] = f;
    S->stack[slot + 1] = a;
    if (nargs > 1)
        S->stack[slot + 2] = b;
    n = sf_callslot(S, slot, (uint32_t)nargs);
    r = n > 0 ? S->stack[slot] : SF_NIL;
    S->stacktop = slot;
    return r;
}

/* map, filter, sort and join keep the list 'iterating' while user functions run (stdlib.py with_iter), and
   take it back on every way out: the work runs under sf_protect */
typedef struct IterJob {
    sf_Call *c;
    sf_List *l;
    int kind;                   /* 0 map, 1 filter, 2 sort, 3 join */
    sf_Value result;
} IterJob;

static int lt(sf_State *S, sf_Call *c, sf_Value less, sf_Value a, sf_Value b) {
    if (sf_isnilv(less)) {                       /* interp.compare('<', a, b, node) */
        uint32_t line;
        int r;
        if (sf_isnum(a) && sf_isnum(b))
            return sf_tonum(a) < sf_tonum(b);
        if (sf_istag(a, SF_TSTR) && sf_istag(b, SF_TSTR)) {
            const sf_Str *x = sf_asstr(a), *y = sf_asstr(b);
            uint32_t m = x->len < y->len ? x->len : y->len;
            r = memcmp(x->data, y->data, m);
            return r < 0 || (r == 0 && x->len < y->len);
        }
        {
            const char *ta = sf_typename(a), *tb = sf_typename(b);
            int mixed = (strcmp(ta, "num") == 0 && strcmp(tb, "str") == 0) || (strcmp(ta, "str") == 0 && strcmp(tb, "num") == 0);
            if (sf_calldiag(c) != NULL) {
                line = sf_calldiag(c)->line;
                sf_rterror_at(S, line, "cannot compare %s and %s%s", ta, tb, mixed ? "; convert with toNum() or toStr()" : "");
            }
            sf_rterror(S, "cannot compare %s and %s%s", ta, tb, mixed ? "; convert with toNum() or toStr()" : "");
        }
    }
    return sf_truthy(call1(S, less, a, b, 2));
}

static void join_body(sf_State *S, void *ud);

static void iter_body(sf_State *S, void *ud) {
    IterJob *j = (IterJob *)ud;
    sf_Call *c = j->c;
    sf_List *snap;
    uint32_t k;
    snap = copy_items(S, RECV, 0, sf_aslist(RECV)->len);    /* list(l.items) */
    sf_pushtemp(S, sf_vlist(snap));
    if (j->kind < 2) {
        sf_List *out = sf_newlist(S, j->kind == 0 ? snap->len : 0);
        sf_pushtemp(S, sf_vlist(out));
        for (k = 0; k < snap->len; k++) {
            sf_Value r = call1(S, ARG(0), snap->items[k], SF_NIL, 1);
            if (j->kind == 0)
                sf_listpush(S, out, r);
            else if (sf_truthy(r))
                sf_listpush(S, out, snap->items[k]);
        }
        j->result = sf_vlist(out);
    } else {                                    /* the reference's merge_sort (stdlib.py), step for step */
        sf_Value less = NARGS > 0 ? ARG(0) : SF_NIL;
        uint32_t n = snap->len;
        uint64_t width, i;                      /* 64 bits: i + 2 * width passes 2^32 on a list that long */
        sf_List *tmp = sf_newlist(S, n);
        sf_pushtemp(S, sf_vlist(tmp));
        if (n > 0)                              /* written before the first comparison: the GC marks it */
            memcpy(tmp->items, snap->items, (size_t)n * sizeof(sf_Value));
        tmp->len = n;
        for (width = 1; width < n; width *= 2) {
            for (i = 0; i < n; i += 2 * width) {
                uint32_t lo = (uint32_t)i, mid = (uint32_t)(i + width < n ? i + width : n),
                         hi = (uint32_t)(i + 2 * width < n ? i + 2 * width : n);
                uint32_t a = lo, b = mid, o = lo;
                while (a < mid && b < hi) {     /* the right one first only when it is less */
                    if (lt(S, c, less, snap->items[b], snap->items[a]))   /* less(right, left), once */
                        tmp->items[o++] = snap->items[b++];
                    else
                        tmp->items[o++] = snap->items[a++];
                }
                while (a < mid)
                    tmp->items[o++] = snap->items[a++];
                while (b < hi)
                    tmp->items[o++] = snap->items[b++];
            }
            memcpy(snap->items, tmp->items, (size_t)n * sizeof(sf_Value));
        }
        j->result = sf_vlist(snap);
    }
    sf_poptemp(S, 2);
}

static uint32_t with_iter(sf_State *S, sf_Call *c, int kind) {
    IterJob j;
    sf_List *l = sf_aslist(RECV);
    int err;
    j.c = c;
    j.l = l;
    j.kind = kind;
    j.result = SF_NIL;
    l->iterating++;
    err = sf_protect(S, kind == 3 ? join_body : iter_body, &j);
    sf_aslist(RECV)->iterating--;
    if (err)
        sf_rethrow(S);
    if (kind == 2) {                            /* l.items[:] = items */
        sf_List *dst = sf_aslist(RECV), *src = sf_aslist(j.result);
        sf_pushtemp(S, j.result);
        while (dst->len < src->len)
            sf_listpush(S, dst, SF_NIL);
        dst->len = src->len;
        if (src->len > 0)
            memcpy(dst->items, src->items, (size_t)src->len * sizeof(sf_Value));
        sf_poptemp(S, 1);
        return 0;
    }
    return sf_ret1(S, c, j.result);
}

static uint32_t l_map(sf_State *S, sf_Call *c) {
    check_recv(S, c, SF_TLIST, "list");
    sf_arity(S, c, NARGS, 1, 1);
    NEED(0, SF_TFUNC, "func");
    return with_iter(S, c, 0);
}

static uint32_t l_filter(sf_State *S, sf_Call *c) {
    check_recv(S, c, SF_TLIST, "list");
    sf_arity(S, c, NARGS, 1, 1);
    NEED(0, SF_TFUNC, "func");
    return with_iter(S, c, 1);
}

static uint32_t l_sort(sf_State *S, sf_Call *c) {
    check_recv(S, c, SF_TLIST, "list");
    sf_arity(S, c, NARGS, 0, 1);
    check_list_mut(S, c, sf_aslist(RECV));
    if (NARGS > 0 && !sf_isnilv(ARG(0)))
        NEED(0, SF_TFUNC, "func");
    else {                                      /* the default order has no place for nan (표준함수모듈) */
        sf_List *l = sf_aslist(RECV);
        uint32_t k;
        for (k = 0; k < l->len; k++)
            if (sf_isnum(l->items[k]) && sf_tonum(l->items[k]) != sf_tonum(l->items[k]))
                sf_rterror(S, "cannot sort a list that holds nan; find it with math.isNan");
    }
    return with_iter(S, c, 2);
}

static uint32_t l_join(sf_State *S, sf_Call *c) {
    check_recv(S, c, SF_TLIST, "list");
    sf_arity(S, c, NARGS, 0, 1);
    if (NARGS > 0 && !sf_isnilv(ARG(0)))
        NEED(0, SF_TSTR, "str");
    return with_iter(S, c, 3);
}

static void join_body(sf_State *S, void *ud) {
    /* every item made a str into a list (kept), then one string */
    IterJob *j = (IterJob *)ud;
    sf_Call *c = j->c;
    sf_List *parts = sf_newlist(S, j->l->len);
    sf_Str *sep, *o;
    size_t len = 0, w = 0;
    uint32_t k;
    sf_pushtemp(S, sf_vlist(parts));
    for (k = 0; k < sf_aslist(RECV)->len; k++) {
        sf_Str *s = sf_tostr(S, sf_aslist(RECV)->items[k]);
        sf_listpush(S, parts, sf_vstr(s));
    }
    sep = NARGS > 0 && !sf_isnilv(ARG(0)) ? sf_asstr(ARG(0)) : NULL;
    for (k = 0; k < parts->len; k++) {
        len = sf_addsize(S, len, sf_asstr(parts->items[k])->len);
        if (k > 0 && sep != NULL)
            len = sf_addsize(S, len, sep->len);
    }
    o = sf_newstrraw(S, len);
    sep = NARGS > 0 && !sf_isnilv(ARG(0)) ? sf_asstr(ARG(0)) : NULL;
    for (k = 0; k < parts->len; k++) {
        sf_Str *s = sf_asstr(parts->items[k]);
        if (k > 0 && sep != NULL) {
            memcpy(o->data + w, sep->data, sep->len);
            w += sep->len;
        }
        memcpy(o->data + w, s->data, s->len);
        w += s->len;
    }
    sf_strfix(o);
    sf_poptemp(S, 1);
    j->result = sf_vstr(o);
}

static uint32_t l_shuffle(sf_State *S, sf_Call *c) {
    sf_List *l;
    uint32_t i;
    Rng *r;
    check_recv(S, c, SF_TLIST, "list");
    sf_arity(S, c, NARGS, 0, 0);
    l = sf_aslist(RECV);
    check_list_mut(S, c, l);
    r = the_rng(S, 1);
    for (i = l->len; i-- > 1;) {                /* random.shuffle */
        uint32_t j = (uint32_t)randbelow(r, (uint64_t)i + 1);
        sf_Value t = l->items[i];
        l->items[i] = l->items[j];
        l->items[j] = t;
    }
    return 0;
}

static uint32_t l_pick(sf_State *S, sf_Call *c) {
    sf_List *l;
    check_recv(S, c, SF_TLIST, "list");
    sf_arity(S, c, NARGS, 0, 0);
    l = sf_aslist(RECV);
    if (l->len == 0)
        sf_rterror(S, "cannot pick from an empty list; check len(%S) > 0 first", recv_src(S, c));
    return sf_ret1(S, c, l->items[randbelow(the_rng(S, 1), l->len)]);
}

/* ---------------------------------------------------------------- dict */

static uint32_t d_has(sf_State *S, sf_Call *c) {
    sf_Str *k;
    check_recv(S, c, SF_TDICT, "dict");
    sf_arity(S, c, NARGS, 1, 1);
    k = sf_asstr(NEED(0, SF_TSTR, "str"));
    return sf_ret1(S, c, sf_vbool(sf_dictget(sf_asdict(RECV), k) != NULL));
}

static uint32_t d_get(sf_State *S, sf_Call *c) {
    sf_Str *k;
    sf_Value *v;
    check_recv(S, c, SF_TDICT, "dict");
    sf_arity(S, c, NARGS, 1, 2);
    k = sf_asstr(NEED(0, SF_TSTR, "str"));
    v = sf_dictget(sf_asdict(RECV), k);
    return sf_ret1(S, c, v != NULL ? *v : ARG(1));
}

static uint32_t d_remove(sf_State *S, sf_Call *c) {
    sf_Dict *d;
    sf_Str *k;
    sf_Value *v, old;
    check_recv(S, c, SF_TDICT, "dict");
    sf_arity(S, c, NARGS, 1, 1);
    d = sf_asdict(RECV);
    if (d->locked)
        sf_rterror(S, "cannot modify a const dict; make a copy with %S:copy()", recv_src(S, c));
    k = sf_asstr(NEED(0, SF_TSTR, "str"));
    v = sf_dictget(d, k);
    if (v != NULL && d->iterating)
        sf_rterror(S, "cannot add or remove dict keys while looping over it; loop over d:keys()");
    if (v == NULL)
        return sf_ret1(S, c, SF_NIL);
    old = *v;
    sf_dictremove(d, k);
    return sf_ret1(S, c, old);
}

static uint32_t d_keys(sf_State *S, sf_Call *c) {
    sf_Dict *d;
    sf_List *l;
    sf_DEntry *e;
    uint32_t k = 0;
    check_recv(S, c, SF_TDICT, "dict");
    sf_arity(S, c, NARGS, 0, 0);
    l = sf_newlist(S, sf_asdict(RECV)->count);
    d = sf_asdict(RECV);
    while ((e = sf_dictnext(d, &k)) != NULL)
        l->items[l->len++] = sf_vstr(e->key);
    return sf_ret1(S, c, sf_vlist(l));
}

static uint32_t d_copy(sf_State *S, sf_Call *c) {
    sf_Dict *o;
    sf_DEntry *e;
    uint32_t k = 0;
    check_recv(S, c, SF_TDICT, "dict");
    sf_arity(S, c, NARGS, 0, 0);
    o = sf_newdict(S, 0);
    sf_pushtemp(S, sf_vdict(o));
    while ((e = sf_dictnext(sf_asdict(RECV), &k)) != NULL)
        sf_dictset(S, o, e->key, e->val);
    sf_poptemp(S, 1);
    return sf_ret1(S, c, sf_vdict(o));
}

/* ---------------------------------------------------------------- math (degrees, 표준함수모듈 6) */

#define MARG(i) ((uint32_t)(i) < c->nargs ? S->stack[c->base + (i)] : SF_NIL)

static double num_arg(sf_State *S, sf_Call *c, uint32_t i) {
    return sf_tonum(sf_needarg(S, c, MARG(i), i, 0, "num"));
}

static double one(sf_State *S, sf_Call *c) {
    sf_arity(S, c, c->nargs, 1, 1);
    return num_arg(S, c, 0);
}

static uint32_t mret(sf_State *S, sf_Call *c, double x) {
    return sf_ret1(S, c, sf_vnum(x));
}

static uint32_t m_abs(sf_State *S, sf_Call *c) { return mret(S, c, fabs(one(S, c))); }
static double plus0(double x) { return x == 0 ? 0.0 : x; }  /* float(int(...)) in the reference: no -0 */
static uint32_t m_floor(sf_State *S, sf_Call *c) { double x = one(S, c); return mret(S, c, isfinite(x) ? plus0(floor(x)) : x); }
static uint32_t m_ceil(sf_State *S, sf_Call *c) { double x = one(S, c); return mret(S, c, isfinite(x) ? plus0(ceil(x)) : x); }
static uint32_t m_sqrt(sf_State *S, sf_Call *c) { double x = one(S, c); return mret(S, c, x >= 0 ? sqrt(x) : NAN); }
static uint32_t m_exp(sf_State *S, sf_Call *c) { return mret(S, c, exp(one(S, c))); }
static uint32_t m_isNan(sf_State *S, sf_Call *c) { double x = one(S, c); return sf_ret1(S, c, sf_vbool(x != x)); }

static uint32_t m_round(sf_State *S, sf_Call *c) {
    double x = one(S, c), a, r;
    if (!isfinite(x))
        return mret(S, c, x);
    a = fabs(x);                                /* not floor(a + 0.5): that sum rounds (stdlib.py m_round) */
    r = floor(a);
    if (a - r >= 0.5)
        r += 1;
    return mret(S, c, r != 0 ? copysign(r, x) : 0.0);
}

static double ln(double x) {
    if (x < 0 || x != x)
        return NAN;
    if (x == 0)
        return -INFINITY;
    return log(x);
}

static uint32_t m_log(sf_State *S, sf_Call *c) {
    double x, lx, lb;
    sf_arity(S, c, c->nargs, 1, 2);
    x = num_arg(S, c, 0);
    lx = ln(x);
    if (c->nargs < 2 || sf_isnilv(MARG(1)))
        return mret(S, c, lx);
    lb = ln(num_arg(S, c, 1));
    if (lb == 0)                                /* IEEE division: x/0 is +-inf, 0/0 is nan */
        return mret(S, c, lx == 0 || lx != lx ? NAN : copysign(INFINITY, lx));
    return mret(S, c, lx / lb);
}

static uint32_t minmax(sf_State *S, sf_Call *c, int pick_max) {
    double best;
    uint32_t i;
    sf_arity(S, c, c->nargs, 1, -1);
    for (i = 0; i < c->nargs; i++)
        num_arg(S, c, i);
    best = sf_tonum(MARG(0));
    for (i = 1; i < c->nargs; i++) {
        double v = sf_tonum(MARG(i));
        if (pick_max ? v > best : v < best)
            best = v;
    }
    return mret(S, c, best);
}

static uint32_t m_min(sf_State *S, sf_Call *c) { return minmax(S, c, 0); }
static uint32_t m_max(sf_State *S, sf_Call *c) { return minmax(S, c, 1); }

static uint32_t m_clamp(sf_State *S, sf_Call *c) {
    double x, lo, hi, m;
    sf_arity(S, c, c->nargs, 3, 3);
    x = num_arg(S, c, 0);
    lo = num_arg(S, c, 1);
    hi = num_arg(S, c, 2);
    m = lo > x ? lo : x;                        /* Python max(x, lo), then min(m, hi) */
    return mret(S, c, hi < m ? hi : m);
}

static uint32_t m_pow(sf_State *S, sf_Call *c) {
    double x, y, r;
    int odd;
    sf_arity(S, c, c->nargs, 2, 2);
    x = num_arg(S, c, 0);
    y = num_arg(S, c, 1);
    /* IEEE 754 (표준함수모듈 6). The two cases a C library may get wrong are written out, as in stdlib.py */
    odd = isfinite(y) && y == floor(y) && fmod(y, 2) != 0;
    if (x == 0 && y < 0 && isfinite(y))         /* division by zero: inf (-inf for -0 and an odd whole y) */
        return mret(S, c, odd ? copysign(INFINITY, x) : INFINITY);
    r = pow(x, y);
    if (isinf(r) && isfinite(x) && isfinite(y)) /* too large: inf with the result's sign */
        r = x < 0 && odd ? -INFINITY : INFINITY;
    return mret(S, c, r);
}

#define DEG (3.14159265358979323846 / 180.0)
#define RAD (180.0 / 3.14159265358979323846)

static uint32_t m_sin(sf_State *S, sf_Call *c) { double d = one(S, c); return mret(S, c, isfinite(d) ? sin(d * DEG) : NAN); }
static uint32_t m_cos(sf_State *S, sf_Call *c) { double d = one(S, c); return mret(S, c, isfinite(d) ? cos(d * DEG) : NAN); }
static uint32_t m_tan(sf_State *S, sf_Call *c) { double d = one(S, c); return mret(S, c, isfinite(d) ? tan(d * DEG) : NAN); }
static uint32_t m_asin(sf_State *S, sf_Call *c) { double x = one(S, c); return mret(S, c, x >= -1 && x <= 1 ? asin(x) * RAD : NAN); }
static uint32_t m_acos(sf_State *S, sf_Call *c) { double x = one(S, c); return mret(S, c, x >= -1 && x <= 1 ? acos(x) * RAD : NAN); }

static uint32_t m_atan(sf_State *S, sf_Call *c) {
    double y, x = 1.0;
    sf_arity(S, c, c->nargs, 1, 2);
    y = num_arg(S, c, 0);
    if (c->nargs > 1 && !sf_isnilv(MARG(1)))
        x = num_arg(S, c, 1);
    return mret(S, c, atan2(y, x) * RAD);
}

static uint32_t m_random(sf_State *S, sf_Call *c) {
    int64_t a, b;
    Rng *r;
    if (c->nargs != 0 && c->nargs != 2)         /* (before the generator is made: a wrong call makes nothing) */
        sf_rterror(S, "wrong number of arguments to math.random (expected 0 or 2, got %u); for 1 to n write math.random(1, n)",
                   c->nargs);
    r = the_rng(S, 1);
    if (c->nargs == 0)
        return mret(S, c, rng_random(r));
    a = need_int_v(S, c, MARG(0), 0, 0);
    b = need_int_v(S, c, MARG(1), 1, 0);
    if (a > b)
        sf_rterror(S, "argument 2 of math.random must be %I or more (got %I)", a, b);
    return mret(S, c, (double)(a + (int64_t)randbelow(r, (uint64_t)(b - a) + 1)));   /* randint */
}

static uint32_t m_randomSeed(sf_State *S, sf_Call *c) {
    double x = one(S, c);
    if (x != x)                                 /* Python's hash(nan) differs from run to run */
        sf_rterror(S, "argument 1 of math.randomSeed must not be nan");
    seed_float(the_rng(S, 0), x);
    return 0;
}

/* ---------------------------------------------------------------- the table */

typedef struct StdFn {
    const char *module, *name;
    sf_NativeFn fn;
} StdFn;

static const StdFn STD[] = {
    {"str", "slice", s_slice}, {"str", "upper", s_upper}, {"str", "lower", s_lower}, {"str", "trim", s_trim},
    {"str", "rep", s_rep}, {"str", "split", s_split}, {"str", "contains", s_contains},
    {"str", "startsWith", s_startsWith}, {"str", "endsWith", s_endsWith}, {"str", "indexOf", s_indexOf},
    {"str", "code", s_code}, {"str", "fromCode", m_fromCode}, {"str", "replace", s_replace},
    {"list", "push", l_push}, {"list", "pop", l_pop}, {"list", "insert", l_insert}, {"list", "remove", l_remove},
    {"list", "indexOf", l_indexOf}, {"list", "contains", l_contains}, {"list", "slice", l_slice},
    {"list", "copy", l_copy}, {"list", "map", l_map}, {"list", "filter", l_filter}, {"list", "join", l_join},
    {"list", "sort", l_sort}, {"list", "shuffle", l_shuffle}, {"list", "pick", l_pick},
    {"dict", "has", d_has}, {"dict", "get", d_get}, {"dict", "remove", d_remove}, {"dict", "keys", d_keys},
    {"dict", "copy", d_copy},
    {"math", "abs", m_abs}, {"math", "floor", m_floor}, {"math", "ceil", m_ceil}, {"math", "round", m_round},
    {"math", "sqrt", m_sqrt}, {"math", "exp", m_exp}, {"math", "log", m_log}, {"math", "min", m_min},
    {"math", "max", m_max}, {"math", "clamp", m_clamp}, {"math", "pow", m_pow}, {"math", "sin", m_sin},
    {"math", "cos", m_cos}, {"math", "tan", m_tan}, {"math", "asin", m_asin}, {"math", "acos", m_acos},
    {"math", "atan", m_atan}, {"math", "isNan", m_isNan}, {"math", "random", m_random},
    {"math", "randomSeed", m_randomSeed},
    {NULL, NULL, NULL}};

sf_NativeFn sf_stdfn(const char *module, const char *name) {
    const StdFn *f;
    for (f = STD; f->module != NULL; f++)
        if (strcmp(f->module, module) == 0 && strcmp(f->name, name) == 0)
            return f->fn;
    if (strcmp(module, "str") == 0)
        return sf_patfn(name);                  /* match, matchAll, gsub, format (sf_pat.c) */
    if (strcmp(module, "json") == 0)
        return sf_jsonfn(name);                 /* encode, decode (sf_json.c) */
    if (strcmp(module, "os") == 0)
        return sf_osfn(name);                   /* time, date, clock, monotonic (sf_os.c) */
    if (strcmp(module, "bit") == 0)
        return sf_bitfn(name);                  /* band, bor, ... (sf_bit.c) */
    if (strcmp(module, "file") == 0)
        return sf_filefn(name);                 /* read, write, ... (sf_file.c) */
    return NULL;
}
