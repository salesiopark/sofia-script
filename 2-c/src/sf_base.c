/* The basic functions (표준함수.md), ports of 0-AST-interpreter/sofia/stdlib.py b_*: print, type, len,
   toStr, toNum, isSame, isObj, unpack, error, assert, pcall, traceback. They come before the rest of 7.4
   because the VM cannot be tested without them. Messages are the reference's. */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>

#include "sf_core.h"

#define ARG(i) ((i) < c->nargs ? S->stack[c->base + (i)] : SF_NIL)

static void arity(sf_State *S, sf_Call *c, uint32_t lo, int64_t hi) {
    /* hi < 0: no upper limit */
    char exp[48];
    uint32_t n = c->nargs;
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

static sf_Value need(sf_State *S, sf_Call *c, uint32_t i, int tag, const char *what) {
    sf_Value v = ARG(i);
    int ok = tag == 0 ? sf_isnum(v) : sf_istag(v, tag);
    if (!ok)
        sf_rterror(S, "argument %u of %S must be a %s (got %s)", i + 1, sf_calldisplay(S, c), what, sf_typename(v));
    return v;
}

static uint32_t ret1(sf_State *S, sf_Call *c, sf_Value v) {
    sf_growtop(S, (uint64_t)c->base + 1);
    S->stack[c->base] = v;
    return 1;
}

static sf_Value cstr(sf_State *S, const char *s) {
    return sf_vstr(sf_newcstr(S, s));
}

static uint32_t b_print(sf_State *S, sf_Call *c) {
    /* every argument made a str first (into its own slot, which keeps it), then one line */
    uint32_t i;
    for (i = 0; i < c->nargs; i++) {
        sf_Str *s = sf_tostr(S, S->stack[c->base + i]);
        S->stack[c->base + i] = sf_vstr(s);
    }
    for (i = 0; i < c->nargs; i++) {
        sf_Str *s = sf_asstr(S->stack[c->base + i]);
        if (i > 0)
            sf_writes(S, " ", 1);
        sf_writes(S, s->data, s->len);
    }
    sf_writes(S, "\n", 1);
    return 0;
}

static uint32_t b_type(sf_State *S, sf_Call *c) {
    arity(S, c, 1, 1);
    return ret1(S, c, cstr(S, sf_typename(ARG(0))));
}

static uint32_t b_len(sf_State *S, sf_Call *c) {
    sf_Value v;
    arity(S, c, 1, 1);
    v = ARG(0);
    if (sf_istag(v, SF_TSTR))
        return ret1(S, c, sf_vnum(sf_asstr(v)->nchars));
    if (sf_istag(v, SF_TLIST))
        return ret1(S, c, sf_vnum(sf_aslist(v)->len));
    if (sf_istag(v, SF_TDICT))
        return ret1(S, c, sf_vnum(sf_asdict(v)->count));
    sf_rterror(S, "argument 1 of len must be a str, list or dict (got %s)", sf_typename(v));
    return 0;
}

static uint32_t b_toStr(sf_State *S, sf_Call *c) {
    sf_Str *s;
    arity(S, c, 1, 1);
    s = sf_tostr(S, ARG(0));
    return ret1(S, c, sf_vstr(s));
}

/* ---------------------------------------------------------------- toNum (stdlib.py parse_num) */

static int is_space(char ch) {
    return ch == ' ' || ch == '\t' || ch == '\n' || ch == '\r' || ch == '\f' || ch == '\v';
}

static int digits(const char *s, size_t i, size_t n, size_t *end) {     /* \d+ from i: count */
    size_t k = i;
    while (k < n && s[k] >= '0' && s[k] <= '9')
        k++;
    *end = k;
    return (int)(k - i);
}

static int dec_match(const char *s, size_t n) {
    /* [+-]?(?:\d+\.?\d*(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?)\Z */
    size_t i = 0, e;
    if (i < n && (s[i] == '+' || s[i] == '-'))
        i++;
    if (digits(s, i, n, &e) > 0) {
        i = e;
        if (i < n && s[i] == '.') {
            i++;
            digits(s, i, n, &e);
            i = e;
        }
    } else if (i < n && s[i] == '.' && digits(s, i + 1, n, &e) > 0)
        i = e;
    else
        return 0;
    if (i < n && (s[i] == 'e' || s[i] == 'E')) {
        size_t j = i + 1;
        if (j < n && (s[j] == '+' || s[j] == '-'))
            j++;
        if (digits(s, j, n, &e) == 0)
            return 0;
        i = e;
    }
    return i == n;
}

static int digit_of(char ch) {
    if (ch >= '0' && ch <= '9')
        return ch - '0';
    if (ch >= 'a' && ch <= 'z')
        return ch - 'a' + 10;
    if (ch >= 'A' && ch <= 'Z')
        return ch - 'A' + 10;
    return 99;
}

#define NLIMB 36                    /* 1152 bits: an integer past that is inf (doubles end below 2^1024) */

static int int_value(const char *s, size_t n, int base, double *out) {
    /* the digits as an exact integer, then one rounding to a double, to even on a tie (Python
       float(int): stdlib.py int_value). A sum of scaled doubles rounds twice and reaches inf early. */
    uint32_t limb[NLIMB];
    int used = 0, inf = 0, k, lz = 0, nbits, e, sticky = 0;
    uint64_t u, m;
    uint32_t t;
    size_t i;
    if (n == 0)
        return 0;
    for (i = 0; i < n; i++) {
        int d = digit_of(s[i]);
        uint64_t carry = (uint64_t)d;
        if (d >= base)
            return 0;
        if (inf)
            continue;                           /* (the rest of the digits are still checked) */
        for (k = 0; k < used; k++) {
            uint64_t x = (uint64_t)limb[k] * (uint64_t)base + carry;
            limb[k] = (uint32_t)x;
            carry = x >> 32;
        }
        if (carry != 0) {
            if (used == NLIMB)
                inf = 1;
            else
                limb[used++] = (uint32_t)carry;
        }
    }
    if (inf) {
        *out = HUGE_VAL;
        return 1;
    }
    if (used == 0) {
        *out = 0;
        return 1;
    }
    for (t = limb[used - 1]; !(t & 0x80000000u); t <<= 1)
        lz++;
    nbits = used * 32 - lz;
    /* u: the top 64 bits (the highest bit set); sticky: any bit below them */
    if (nbits <= 64) {
        u = (uint64_t)limb[0] | (used > 1 ? (uint64_t)limb[1] << 32 : 0);
        u <<= 64 - nbits;
    } else {
        int shift = nbits - 64, w = shift / 32, r = shift % 32;
        if (r == 0)
            u = (uint64_t)limb[w + 1] << 32 | limb[w];
        else {
            u = (uint64_t)limb[w + 2] << (64 - r) | (uint64_t)limb[w + 1] << (32 - r) | limb[w] >> r;
            sticky = (limb[w] & ((1u << r) - 1)) != 0;
        }
        for (k = 0; k < w; k++)
            sticky |= limb[k] != 0;
    }
    e = nbits - 64;                             /* the value is u * 2^e (and the sticky bits) */
    m = u >> 11;                                /* 53 bits; the 11 below them decide the rounding */
    if ((u & 0x7FF) > 0x400 || ((u & 0x7FF) == 0x400 && (sticky || (m & 1))))
        m++;
    *out = ldexp((double)m, e + 11);            /* inf past the largest double */
    return 1;
}

static int parse_num(const char *s, size_t n, int base, double *out) {
    size_t a = 0, b = n;
    while (a < b && is_space(s[a]))
        a++;
    while (b > a && is_space(s[b - 1]))
        b--;
    s += a;
    n = b - a;
    if (base == 0) {
        if (dec_match(s, n)) {                  /* strtod stops where the checked token stops */
            *out = strtod(s, NULL);
            return 1;
        }
        {                                       /* [+-]?0[xX][0-9a-fA-F]+\Z */
            size_t i = 0;
            int neg = 0;
            if (i < n && (s[i] == '+' || s[i] == '-'))
                neg = s[i++] == '-';
            if (n - i >= 3 && s[i] == '0' && (s[i + 1] == 'x' || s[i + 1] == 'X') && int_value(s + i + 2, n - i - 2, 16, out)) {
                if (neg && *out != 0)           /* an integer first, then a float: -0x0 is +0 */
                    *out = -*out;
                return 1;
            }
        }
        return 0;
    }
    {
        int neg = n > 0 && s[0] == '-';
        if (!int_value(s + neg, n - neg, base, out))
            return 0;
        if (neg && *out != 0)
            *out = -*out;
        return 1;
    }
}

static int64_t need_int(sf_State *S, sf_Call *c, uint32_t i, int nonneg) {
    char num[32];
    double v = sf_tonum(need(S, c, i, 0, "num"));
    if (!isfinite(v) || v != floor(v)) {
        sf_fmtnum(v, num, sizeof num);
        sf_rterror(S, "argument %u of %S must be an integer (got %s)", i + 1, sf_calldisplay(S, c), num);
    }
    if (fabs(v) > 9007199254740992.0) {
        sf_fmtnum(v, num, sizeof num);
        sf_rterror(S, "argument %u of %S must be an integer between -2^53 and 2^53 (got %s)", i + 1, sf_calldisplay(S, c), num);
    }
    if (nonneg && v < 0) {
        sf_fmtnum(v, num, sizeof num);
        sf_rterror(S, "argument %u of %S must be 0 or more (got %s)", i + 1, sf_calldisplay(S, c), num);
    }
    return (int64_t)v;                          /* |v| <= 2^53 */
}

static uint32_t b_toNum(sf_State *S, sf_Call *c) {
    sf_Str *s;
    int base = 0;
    double v;
    arity(S, c, 1, 2);
    s = sf_asstr(need(S, c, 0, SF_TSTR, "str"));
    if (c->nargs > 1 && !sf_isnilv(ARG(1))) {
        int64_t b = need_int(S, c, 1, 0);       /* -2 is "not 2 to 36" too (표준함수 3) */
        if (b < 2 || b > 36)
            sf_rterror(S, "argument 2 of toNum must be from 2 to 36 (got %I)", b);
        base = (int)b;
    }
    return ret1(S, c, parse_num(s->data, s->len, base, &v) ? sf_vnum(v) : SF_NIL);
}

/* ---------------------------------------------------------------- the rest */

static uint32_t b_isSame(sf_State *S, sf_Call *c) {
    sf_Value a, b;
    arity(S, c, 2, 2);
    a = ARG(0);
    b = ARG(1);
    if (sf_isnum(a) || sf_istag(a, SF_TSTR) || sf_isbool(a) || sf_isnilv(a))
        return ret1(S, c, sf_vbool(sf_equal(S, a, b)));
    if (sf_isfunc(a) && sf_isfunc(b) && sf_objtype(a) == SF_OBOUND && sf_objtype(b) == SF_OBOUND) {
        sf_Bound *x = (sf_Bound *)sf_ptr(a), *y = (sf_Bound *)sf_ptr(b);
        return ret1(S, c, sf_vbool(x->obj == y->obj && x->method == y->method));
    }
    return ret1(S, c, sf_vbool(a == b));
}

static uint32_t b_isObj(sf_State *S, sf_Call *c) {
    sf_Class *cls, *k;
    sf_Value o;
    arity(S, c, 2, 2);
    cls = sf_asclass(need(S, c, 1, SF_TCLASS, "class"));
    o = ARG(0);
    if (!sf_istag(o, SF_TOBJ))
        return ret1(S, c, SF_FALSE);
    for (k = sf_asobj(o)->cls; k != NULL; k = k->parent)
        if (k == cls)
            return ret1(S, c, SF_TRUE);
    return ret1(S, c, SF_FALSE);
}

static uint32_t b_unpack(sf_State *S, sf_Call *c) {
    sf_List *l;
    arity(S, c, 1, 1);
    l = sf_aslist(need(S, c, 0, SF_TLIST, "list"));
    if (l->len == 0)
        return 0;
    sf_growtop(S, (uint64_t)c->base + l->len);
    memcpy(&S->stack[c->base], l->items, (size_t)l->len * sizeof(sf_Value));
    return l->len;
}

static uint32_t b_error(sf_State *S, sf_Call *c) {
    sf_Str *msg, *file;
    int64_t level = 1;
    uint32_t line;
    arity(S, c, 1, 2);
    msg = sf_asstr(need(S, c, 0, SF_TSTR, "str"));
    if (c->nargs > 1 && !sf_isnilv(ARG(1))) {
        double lv = sf_tonum(need(S, c, 1, 0, "num"));
        if (lv != lv || lv < 0) {               /* nan is not 0 or more; inf is past every frame */
            char num[32];
            sf_fmtnum(lv, num, sizeof num);
            sf_rterror(S, "argument 2 of error must be 0 or more (got %s)", num);
        }
        level = lv > 4e9 ? (int64_t)4e9 : (int64_t)lv;
    }
    S->errfatal = 0;
    if (level >= 1 && level <= UINT32_MAX && sf_vmerror_line(S, (uint32_t)level, &file, &line))
        sf_throw(S, sf_fmt(S, "%S:%u: %S", file, line, msg));
    sf_throw(S, msg);
    return 0;
}

static uint32_t b_assert(sf_State *S, sf_Call *c) {
    sf_Value msg;
    arity(S, c, 1, 2);
    if (sf_truthy(ARG(0)))
        return ret1(S, c, ARG(0));              /* 표준함수 6: assert(v [, msg]) -> v */
    msg = c->nargs > 1 && !sf_isnilv(ARG(1)) ? ARG(1) : SF_NIL;
    if (sf_isnilv(msg))
        sf_rterror(S, "assertion failed!");
    if (!sf_istag(msg, SF_TSTR))
        sf_rterror(S, "argument 2 of assert must be a str (got %s)", sf_typename(msg));
    sf_rterror(S, "%S", sf_asstr(msg));
    return 0;
}

static uint32_t b_pcall(sf_State *S, sf_Call *c) {
    int ok;
    uint32_t n;
    arity(S, c, 1, -1);
    n = sf_pcallslot(S, c->base, c->nargs - 1, &ok);
    sf_growtop(S, (uint64_t)c->base + n + 1);
    memmove(&S->stack[c->base + 1], &S->stack[c->base], (size_t)n * sizeof(sf_Value));
    S->stack[c->base] = sf_vbool(ok);
    return n + 1;
}

static uint32_t b_traceback(sf_State *S, sf_Call *c) {
    sf_Str *msg = NULL;
    arity(S, c, 0, 1);
    if (c->nargs > 0 && !sf_isnilv(ARG(0)))
        msg = sf_asstr(need(S, c, 0, SF_TSTR, "str"));
    return ret1(S, c, sf_vstr(sf_traceback(S, msg)));
}

static int is_device(const char *s, size_t n) {
    /* herepath.py DEVICES: the part's name before its first '.', spaces after it dropped, ASCII lower case */
    static const char *const D[] = {"con", "prn", "aux", "nul", "conin$", "conout$", NULL};
    char low[8];
    size_t k, len = 0;
    while (len < n && s[len] != '.')
        len++;
    while (len > 0 && s[len - 1] == ' ')
        len--;
    if (len < 3 || len > 7)
        return 0;
    for (k = 0; k < len; k++)
        low[k] = s[k] >= 'A' && s[k] <= 'Z' ? (char)(s[k] - 'A' + 'a') : s[k];
    low[len] = 0;
    for (k = 0; D[k] != NULL; k++)
        if (strcmp(low, D[k]) == 0)
            return 1;
    if (memcmp(low, "com", 3) != 0 && memcmp(low, "lpt", 3) != 0)
        return 0;
    if (len == 4)                                   /* com0..com9, lpt0..lpt9 */
        return low[3] >= '0' && low[3] <= '9';
    return len == 5 && (uint8_t)low[3] == 0xC2      /* com¹ com² com³ (UTF-8 C2 B9, C2 B2, C2 B3) */
        && ((uint8_t)low[4] == 0xB9 || (uint8_t)low[4] == 0xB2 || (uint8_t)low[4] == 0xB3);
}

int sf_patherr(const char *p, size_t n, size_t *at) {
    /* herepath.py path_error, in its order: 1 NUL, 2 empty, 3 a backslash, 4 absolute, 5 an empty part,
       6 '.' or '..'; then the names (codes 7 and more, which a module's file name in a .sfc may have):
       7 a character Windows refuses (*at its place), 8 a control character, 9 a part ending with '.' or
       ' ', 10 a device name (*at where the part starts) */
    size_t k, start;
    int dots = 0;
    if (memchr(p, 0, n) != NULL)
        return 1;
    if (n == 0)
        return 2;
    if (memchr(p, '\\', n) != NULL)
        return 3;
    if (p[0] == '/' || (n >= 2 && p[1] == ':' && ((p[0] >= 'a' && p[0] <= 'z') || (p[0] >= 'A' && p[0] <= 'Z'))))
        return 4;
    for (start = 0, k = 0; k <= n; k++) {
        if (k == n || p[k] == '/') {
            size_t len = k - start;
            if (len == 0)
                return 5;
            if ((len == 1 && p[start] == '.') || (len == 2 && p[start] == '.' && p[start + 1] == '.'))
                dots = 1;
            start = k + 1;
        }
    }
    if (dots)
        return 6;
    for (k = 0; k < n; k++) {
        if (strchr(":*?\"<>|", p[k]) != NULL) {
            if (at != NULL)
                *at = k;
            return 7;
        }
        if ((uint8_t)p[k] < 0x20)
            return 8;
    }
    for (k = 0; k < n; k++)
        if ((p[k] == '.' || p[k] == ' ') && (k + 1 == n || p[k + 1] == '/'))
            return 9;
    for (start = 0, k = 0; k <= n; k++) {
        if (k == n || p[k] == '/') {
            if (is_device(p + start, k - start)) {
                if (at != NULL)
                    *at = start;
                return 10;
            }
            start = k + 1;
        }
    }
    return 0;
}

void sf_checkpath(sf_State *S, const sf_Str *p, const sf_Str *where) {
    /* herepath.py path_error: the messages name the function (here, file.read, ...) */
    const char *w = where != NULL ? where->data : "here";
    size_t at = 0, end;
    switch (sf_patherr(p->data, p->len, &at)) {
    case 1: sf_rterror(S, "argument 1 of %s must not contain a NUL character", w); break;
    case 2: sf_rterror(S, "invalid path '' in %s; pass a relative path, e.g. 'light.png'", w); break;
    case 3: sf_rterror(S, "invalid path '%S' in %s; use '/' instead of '\\'", p, w); break;
    case 4: sf_rterror(S, "invalid path '%S' in %s; the path must be relative", p, w); break;
    case 5: sf_rterror(S, "invalid path '%S' in %s; remove the empty part", p, w); break;
    case 6: sf_rterror(S, "invalid path '%S' in %s; '.' and '..' cannot be used", p, w); break;
    case 7: sf_rterror(S, "invalid path '%S' in %s; '%c' cannot be used in a name", p, w, p->data[at]); break;
    case 8: sf_rterror(S, "invalid path '%S' in %s; a control character cannot be used in a name", p, w); break;
    case 9: sf_rterror(S, "invalid path '%S' in %s; a name cannot end with '.' or a space", p, w); break;
    case 10:
        for (end = at; end < p->len && p->data[end] != '/'; end++) {
        }
        /* (the part is the last thing made before the message, whose formatting collects nothing; p is the
           caller's argument, on the stack) */
        sf_rterror(S, "invalid path '%S' in %s; '%S' is a device name on Windows", p, w,
                   sf_newstr(S, p->data + at, end - at));
        break;
    default: break;
    }
}

static uint32_t b_here(sf_State *S, sf_Call *c) {
    /* here(path): the path from this module's folder, written from the project folder (명세 7.3).
       The loader gives each module its own copy with its folder in `bound` (sf_load.c). */
    sf_Str *p, *pre = c->fn->bound;
    arity(S, c, 1, 1);
    p = sf_asstr(need(S, c, 0, SF_TSTR, "str"));
    sf_checkpath(S, p, NULL);
    return ret1(S, c, sf_vstr(pre != NULL ? sf_fmt(S, "%S%S", pre, p) : p));
}

typedef struct BaseFn {
    const char *name;
    sf_NativeFn fn;
} BaseFn;

static const BaseFn BASE[] = {
    {"print", b_print}, {"type", b_type}, {"len", b_len}, {"toStr", b_toStr}, {"toNum", b_toNum},
    {"isSame", b_isSame}, {"isObj", b_isObj}, {"unpack", b_unpack}, {"error", b_error},
    {"assert", b_assert}, {"pcall", b_pcall}, {"traceback", b_traceback}, {"here", b_here}, {NULL, NULL}};

sf_NativeFn sf_basefn(const char *name) {
    const BaseFn *b;
    for (b = BASE; b->name != NULL; b++)
        if (strcmp(b->name, name) == 0)
            return b->fn;
    return NULL;
}
