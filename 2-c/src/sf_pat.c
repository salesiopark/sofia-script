/* str functions with patterns and formats (표준함수모듈 3.1, 3.2; 7.4): match, matchAll, gsub, format.
   Ports of 0-AST-interpreter/sofia/lpattern.py (Lua 5.4 patterns on code points, %k for Hangul) and
   stdlib.py s_format, with their messages.

   The subject and the pattern are decoded to code points first. Those arrays are C memory owned by a
   context in the caller's frame; the work runs under sf_protect (gsub calls Sofia functions), so every way
   out frees them. */
#include <math.h>
#include <stdio.h>

#include "sf_core.h"

#define RECV (S->stack[c->base])
#define ARG(i) ((uint32_t)(i) + 1 < c->nargs ? S->stack[c->base + 1 + (i)] : SF_NIL)
#define NARGS (c->nargs - 1)

static void arity(sf_State *S, sf_Call *c, uint32_t n, uint32_t lo, int64_t hi) {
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

static sf_Value need(sf_State *S, sf_Call *c, uint32_t i, int tag, const char *what) {
    sf_Value v = ARG(i);
    if (!(tag == 0 ? sf_isnum(v) : sf_istag(v, tag)))
        sf_rterror(S, "argument %u of %S must be a %s (got %s)", i + 1, sf_calldisplay(S, c), what, sf_typename(v));
    return v;
}

static int64_t need_int(sf_State *S, sf_Call *c, uint32_t i) {     /* 0 or more */
    char num[32];
    double x = sf_tonum(need(S, c, i, 0, "num"));
    if (!isfinite(x) || x != floor(x)) {
        sf_fmtnum(x, num, sizeof num);
        sf_rterror(S, "argument %u of %S must be an integer (got %s)", i + 1, sf_calldisplay(S, c), num);
    }
    if (fabs(x) > 9007199254740992.0) {
        sf_fmtnum(x, num, sizeof num);
        sf_rterror(S, "argument %u of %S must be an integer between -2^53 and 2^53 (got %s)", i + 1, sf_calldisplay(S, c), num);
    }
    if (x < 0) {
        sf_fmtnum(x, num, sizeof num);
        sf_rterror(S, "argument %u of %S must be 0 or more (got %s)", i + 1, sf_calldisplay(S, c), num);
    }
    return (int64_t)x;
}

static void check_recv(sf_State *S, sf_Call *c) {                  /* str.match(s, ...) as a value */
    if (!(((sf_GC *)c->fn)->flags & 2))
        return;
    if (c->nargs == 0)
        sf_rterror(S, "argument 1 of %S must be a str (got nil)", sf_calldisplay(S, c));
    if (!sf_istag(RECV, SF_TSTR))
        sf_rterror(S, "argument 1 of %S must be a str (got %s)", sf_calldisplay(S, c), sf_typename(RECV));
}

/* ---------------------------------------------------------------- code points */

typedef struct Cps {
    uint32_t *p;
    uint32_t n, cap;
} Cps;

static void decode(sf_State *S, Cps *out, const sf_Str *s) {        /* valid UTF-8 (every str is) */
    uint32_t i = 0;
    out->cap = s->nchars ? s->nchars : 1;
    out->p = (uint32_t *)sf_realloc(S, NULL, 0, sf_mulsize(S, out->cap, sizeof(uint32_t)));
    out->n = 0;
    while (i < s->len) {
        const unsigned char *b = (const unsigned char *)s->data + i;
        uint32_t cp, k, j;
        if (b[0] < 0x80) {
            cp = b[0];
            k = 0;
        } else {
            k = b[0] >= 0xF0 ? 3 : b[0] >= 0xE0 ? 2 : 1;
            cp = b[0] & (0x3F >> k);
            for (j = 1; j <= k; j++)
                cp = (cp << 6) | (b[j] & 0x3F);
        }
        out->p[out->n++] = cp;
        i += k + 1;
    }
}

static void cps_free(sf_State *S, Cps *c) {
    if (c->p != NULL)
        sf_free(S, c->p, (size_t)c->cap * sizeof(uint32_t));
    c->p = NULL;
}

/* ---------------------------------------------------------------- the matcher (lpattern.py) */

#define MAXCAPTURES 32
#define CAP_UNFINISHED (-1)
#define CAP_POSITION (-2)

typedef struct MS {
    sf_State *S;
    const uint32_t *src, *pat;
    int64_t ns, np;
    int level, depth;
    int64_t cstart[MAXCAPTURES], clen[MAXCAPTURES];
} MS;

static void perr(MS *ms, const char *msg) {
    sf_rterror(ms->S, "%s", msg);
}

static int is_alpha(uint32_t c) { return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z'); }
static int is_digit(uint32_t c) { return c >= '0' && c <= '9'; }

static int class_match(uint32_t c, uint32_t cl) {
    uint32_t lower = cl >= 'A' && cl <= 'Z' ? cl + 32 : cl;
    int r;
    switch (lower) {
    case 'a': r = is_alpha(c); break;
    case 'd': r = is_digit(c); break;
    case 'l': r = c >= 'a' && c <= 'z'; break;
    case 'u': r = c >= 'A' && c <= 'Z'; break;
    case 'w': r = is_alpha(c) || is_digit(c); break;
    case 's': r = c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\f' || c == '\v'; break;
    case 'p': r = (c >= 33 && c <= 47) || (c >= 58 && c <= 64) || (c >= 91 && c <= 96) || (c >= 123 && c <= 126); break;
    case 'c': r = c < 32 || c == 127; break;
    case 'x': r = is_digit(c) || (c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F'); break;
    case 'k': r = c >= 0xAC00 && c <= 0xD7A3; break;
    default: return c == cl;
    }
    if (cl >= 'A' && cl <= 'Z')
        r = !r;
    return r;
}

static int64_t class_end(MS *ms, int64_t p) {
    uint32_t c;
    if (p >= ms->np)
        perr(ms, "malformed pattern (ends with %)");
    c = ms->pat[p++];
    if (c == '%') {
        if (p >= ms->np)
            perr(ms, "malformed pattern (ends with %)");
        return p + 1;
    }
    if (c == '[') {
        if (p < ms->np && ms->pat[p] == '^')
            p++;
        for (;;) {
            uint32_t cc;
            if (p >= ms->np)
                perr(ms, "malformed pattern (missing ])");
            cc = ms->pat[p++];
            if (cc == '%')
                p++;
            if (p < ms->np && ms->pat[p] == ']')
                return p + 1;
            if (p >= ms->np)
                perr(ms, "malformed pattern (missing ])");
        }
    }
    return p;
}

static int match_bracket(MS *ms, uint32_t c, int64_t p, int64_t ec) {
    int sig = 1;
    p++;
    if (ms->pat[p] == '^') {
        sig = 0;
        p++;
    }
    while (p < ec) {
        if (ms->pat[p] == '%') {
            p++;
            if (class_match(c, ms->pat[p]))
                return sig;
            p++;
        } else if (p + 2 < ec && ms->pat[p + 1] == '-') {
            if (ms->pat[p] <= c && c <= ms->pat[p + 2])
                return sig;
            p += 3;
        } else {
            if (ms->pat[p] == c)
                return sig;
            p++;
        }
    }
    return !sig;
}

static int single_match(MS *ms, int64_t s, int64_t p, int64_t ep) {
    uint32_t c, pc;
    if (s >= ms->ns)
        return 0;
    c = ms->src[s];
    pc = ms->pat[p];
    if (pc == '.')
        return 1;
    if (pc == '%')
        return class_match(c, ms->pat[p + 1]);
    if (pc == '[')
        return match_bracket(ms, c, p, ep - 1);
    return pc == c;
}

static int64_t do_match(MS *ms, int64_t s, int64_t p);

static int64_t match(MS *ms, int64_t s, int64_t p) {
    int64_t r;
    if (++ms->depth > 200)
        perr(ms, "pattern too complex");
    r = do_match(ms, s, p);
    ms->depth--;
    return r;
}

static int64_t max_expand(MS *ms, int64_t s, int64_t p, int64_t ep) {
    int64_t i = 0;
    while (single_match(ms, s + i, p, ep))
        i++;
    while (i >= 0) {
        int64_t r = match(ms, s + i, ep + 1);
        if (r >= 0)
            return r;
        i--;
    }
    return -1;
}

static int64_t min_expand(MS *ms, int64_t s, int64_t p, int64_t ep) {
    for (;;) {
        int64_t r = match(ms, s, ep + 1);
        if (r >= 0)
            return r;
        if (single_match(ms, s, p, ep))
            s++;
        else
            return -1;
    }
}

static int64_t start_capture(MS *ms, int64_t s, int64_t p, int64_t what) {
    int64_t r;
    if (ms->level >= MAXCAPTURES)
        perr(ms, "too many captures");
    ms->cstart[ms->level] = s;
    ms->clen[ms->level] = what;
    ms->level++;
    r = match(ms, s, p);
    if (r < 0)
        ms->level--;
    return r;
}

static int64_t end_capture(MS *ms, int64_t s, int64_t p) {
    int l = ms->level - 1;
    int64_t r;
    while (l >= 0 && ms->clen[l] != CAP_UNFINISHED)
        l--;
    if (l < 0)
        perr(ms, "invalid pattern capture");
    ms->clen[l] = s - ms->cstart[l];
    r = match(ms, s, p);
    if (r < 0)
        ms->clen[l] = CAP_UNFINISHED;
    return r;
}

static int64_t match_balance(MS *ms, int64_t s, int64_t p) {
    uint32_t b, e;
    int64_t cont = 1, i;
    if (p + 1 >= ms->np)
        perr(ms, "missing arguments to '%b'");
    if (s >= ms->ns || ms->src[s] != ms->pat[p])
        return -1;
    b = ms->pat[p];
    e = ms->pat[p + 1];
    for (i = s + 1; i < ms->ns; i++) {
        uint32_t ch = ms->src[i];
        if (ch == e) {
            if (--cont == 0)
                return i + 1;
        } else if (ch == b)
            cont++;
    }
    return -1;
}

static int64_t match_capture(MS *ms, int64_t s, int l) {
    int64_t start, len, k;
    l--;
    /* a position capture holds no text to meet again (lpattern.py match_capture) */
    if (l < 0 || l >= ms->level || ms->clen[l] == CAP_UNFINISHED || ms->clen[l] == CAP_POSITION)
        perr(ms, "invalid capture index");
    start = ms->cstart[l];
    len = ms->clen[l];
    if (s + len > ms->ns)
        return -1;
    for (k = 0; k < len; k++)
        if (ms->src[s + k] != ms->src[start + k])
            return -1;
    return s + len;
}

static int64_t do_match(MS *ms, int64_t s, int64_t p) {
    for (;;) {
        uint32_t c, epc;
        int64_t ep;
        if (p >= ms->np)
            return s;
        c = ms->pat[p];
        if (c == '(') {
            if (p + 1 < ms->np && ms->pat[p + 1] == ')')
                return start_capture(ms, s, p + 2, CAP_POSITION);
            return start_capture(ms, s, p + 1, CAP_UNFINISHED);
        }
        if (c == ')')
            return end_capture(ms, s, p + 1);
        if (c == '$' && p + 1 == ms->np)
            return s == ms->ns ? s : -1;
        if (c == '%' && p + 1 < ms->np) {
            uint32_t nc = ms->pat[p + 1];
            if (nc == 'b') {
                s = match_balance(ms, s, p + 2);
                if (s < 0)
                    return -1;
                p += 4;
                continue;
            }
            if (nc == 'f') {
                uint32_t prev, cur;
                p += 2;
                if (p >= ms->np || ms->pat[p] != '[')
                    perr(ms, "missing '[' after '%f' in pattern");
                ep = class_end(ms, p);
                prev = s > 0 ? ms->src[s - 1] : 0;
                cur = s < ms->ns ? ms->src[s] : 0;
                if (!match_bracket(ms, prev, p, ep - 1) && match_bracket(ms, cur, p, ep - 1)) {
                    p = ep;
                    continue;
                }
                return -1;
            }
            if (is_digit(nc)) {
                s = match_capture(ms, s, (int)(nc - '0'));
                if (s < 0)
                    return -1;
                p += 2;
                continue;
            }
        }
        ep = class_end(ms, p);
        epc = ep < ms->np ? ms->pat[ep] : 0;
        if (epc == '?') {
            if (single_match(ms, s, p, ep)) {
                int64_t r = match(ms, s + 1, ep + 1);
                if (r >= 0)
                    return r;
            }
            p = ep + 1;
            continue;
        }
        if (epc == '+')
            return single_match(ms, s, p, ep) ? max_expand(ms, s + 1, p, ep) : -1;
        if (epc == '*')
            return max_expand(ms, s, p, ep);
        if (epc == '-')
            return min_expand(ms, s, p, ep);
        if (!single_match(ms, s, p, ep))
            return -1;
        s++;
        p = ep;
    }
}

/* ---------------------------------------------------------------- the str functions */

typedef struct PJob {
    sf_Call *c;
    Cps src, pat;
    sf_Buf out;
    int kind;                   /* 0 match, 1 matchAll, 2 gsub */
    int64_t init, max_n;
    uint32_t nret;
} PJob;

static sf_Value sub(sf_State *S, sf_Call *c, int64_t a, int64_t b) {   /* receiver chars [a, b) */
    sf_Str *s = sf_asstr(RECV);
    uint32_t x = sf_charoffset(S, s, (uint32_t)a), y = sf_charoffset(S, s, (uint32_t)b);
    return sf_vstr(sf_newstr(S, s->data + x, y - x));
}

static sf_Value capture(sf_State *S, sf_Call *c, MS *ms, int i, int64_t s, int64_t e) {
    /* lpattern get_capture */
    if (i >= ms->level) {
        if (i == 0)
            return sub(S, c, s, e);
        perr(ms, "invalid capture index");
    }
    if (ms->clen[i] == CAP_UNFINISHED)          /* '(' never closed: an error, as in Lua */
        perr(ms, "unfinished capture");
    if (ms->clen[i] == CAP_POSITION)
        return sf_vnum((double)ms->cstart[i]);
    return sub(S, c, ms->cstart[i], ms->cstart[i] + ms->clen[i]);
}

static void check_captures(MS *ms) {
    /* lpattern captures(s, e) for a match whose captures are not kept: only its errors */
    int i;
    for (i = 0; i < ms->level; i++)
        if (ms->clen[i] == CAP_UNFINISHED)
            perr(ms, "unfinished capture");
}

static void ms_init(MS *ms, sf_State *S, PJob *j, int64_t p0) {
    (void)p0;
    ms->S = S;
    ms->src = j->src.p;
    ms->ns = j->src.n;
    ms->pat = j->pat.p;
    ms->np = j->pat.n;
    ms->level = 0;
    ms->depth = 0;
}

static void put_str(sf_State *S, sf_Buf *b, sf_Value v) {
    sf_Str *s = sf_asstr(v);
    S->nogc++;
    sf_bufadd(S, b, s->data, s->len);
    S->nogc--;
}

static void put_cps(sf_State *S, PJob *j, sf_Call *c, int64_t a, int64_t b) {   /* receiver chars [a, b) */
    sf_Str *s = sf_asstr(RECV);
    uint32_t x = sf_charoffset(S, s, (uint32_t)a), y = sf_charoffset(S, s, (uint32_t)b);
    S->nogc++;
    sf_bufadd(S, &j->out, s->data + x, y - x);
    S->nogc--;
}

static void repl_string(sf_State *S, PJob *j, sf_Call *c, MS *ms, int64_t s, int64_t e) {
    /* %0 the whole match, %1..%9 captures, %% a percent (stdlib.py s_gsub) */
    sf_Str *r = sf_asstr(ARG(1));
    uint32_t i = 0, ncaps = ms->level ? (uint32_t)ms->level : 1;
    while (i < r->len) {
        char ch = r->data[i];
        if (ch == '%') {
            char d;
            if (i + 1 >= r->len)                /* a % that ends the text escapes nothing */
                sf_rterror(S, "invalid use of '%%' in replacement string");
            d = r->data[i + 1];
            if (d == '0')
                put_cps(S, j, c, s, e);
            else if (d >= '1' && d <= '9') {
                uint32_t k = (uint32_t)(d - '1');
                sf_Value cv;
                if (k >= ncaps)
                    sf_rterror(S, "invalid capture index %%%c in replacement string", d);
                cv = capture(S, c, ms, (int)k, s, e);
                if (sf_isnum(cv)) {
                    char num[32];
                    sf_fmtnum(sf_tonum(cv), num, sizeof num);
                    S->nogc++;
                    sf_bufaddc(S, &j->out, num);
                    S->nogc--;
                } else
                    put_str(S, &j->out, cv);
            } else if (d == '%') {
                S->nogc++;
                sf_bufadd(S, &j->out, "%", 1);
                S->nogc--;
            } else
                sf_rterror(S, "invalid use of '%%' in replacement string");
            i += 2;
            continue;
        }
        {                                       /* one character (all its bytes) */
            uint32_t k = 1;
            while (i + k < r->len && ((unsigned char)r->data[i + k] & 0xC0) == 0x80)
                k++;
            S->nogc++;
            sf_bufadd(S, &j->out, r->data + i, k);
            S->nogc--;
            i += k;
        }
    }
}

static void repl_func(sf_State *S, PJob *j, sf_Call *c, MS *ms, int64_t s, int64_t e) {
    /* the function gets the captures (or the whole match) and must give a str */
    uint32_t n = ms->level ? (uint32_t)ms->level : 1, slot = S->stacktop, i, nr;
    sf_Value r;
    sf_growtop(S, (uint64_t)slot + 1 + n);
    S->stack[slot] = ARG(1);
    for (i = 0; i < n; i++) {
        sf_Value v = capture(S, c, ms, (int)i, s, e);
        S->stack[slot + 1 + i] = v;
    }
    nr = sf_callslot(S, slot, n);
    r = nr > 0 ? S->stack[slot] : SF_NIL;
    if (!sf_istag(r, SF_TSTR))
        sf_rterror(S, "gsub function must return a str (got %s)", sf_typename(r));
    put_str(S, &j->out, r);
    S->stacktop = slot;
}

static void pat_body(sf_State *S, void *ud) {
    /* the result goes to the pattern's slot (c->base + 1): the pattern is decoded by then */
    PJob *j = (PJob *)ud;
    sf_Call *c = j->c;
    MS ms;
    int anchor;
    int64_t p0, s;
    decode(S, &j->src, sf_asstr(RECV));
    decode(S, &j->pat, sf_asstr(ARG(0)));
    anchor = j->pat.n > 0 && j->pat.p[0] == '^';
    p0 = anchor ? 1 : 0;
    if (j->kind == 0) {                         /* lpattern.find: the captures of the first match */
        for (s = j->init;; s++) {
            int64_t e;
            ms_init(&ms, S, j, p0);
            e = match(&ms, s, p0);
            if (e >= 0) {
                uint32_t n = ms.level ? (uint32_t)ms.level : 1, i;
                sf_List *caps = sf_newlist(S, n);
                sf_pushtemp(S, sf_vlist(caps));
                for (i = 0; i < n; i++) {
                    sf_Value v = capture(S, c, &ms, (int)i, s, e);
                    caps->items[caps->len++] = v;
                }
                sf_poptemp(S, 1);
                S->stack[c->base + 1] = sf_vlist(caps);
                j->nret = n;
                return;
            }
            if (anchor || s + 1 > (int64_t)j->src.n) {
                j->nret = 0;
                return;
            }
        }
    }
    if (j->kind == 1) {                         /* lpattern.gmatch: every whole match */
        sf_List *l = sf_newlist(S, 0);
        int64_t last = -1;
        sf_pushtemp(S, sf_vlist(l));
        s = 0;
        while (s <= (int64_t)j->src.n) {
            int64_t e;
            ms_init(&ms, S, j, p0);
            e = match(&ms, s, p0);
            if (e >= 0 && e != last) {
                sf_Value piece;
                check_captures(&ms);
                piece = sub(S, c, s, e);
                sf_listpush(S, l, piece);
                s = last = e;
                if (anchor)
                    break;
            } else {
                s++;
                if (anchor)
                    break;
            }
        }
        sf_poptemp(S, 1);
        S->stack[c->base + 1] = sf_vlist(l);
        return;
    }
    {                                           /* lpattern.gsub */
        int64_t n = 0, last = -1;
        int is_fn = sf_isfunc(ARG(1));
        sf_Str *o;
        s = 0;
        while (j->max_n < 0 || n < j->max_n) {
            int64_t e;
            ms_init(&ms, S, j, p0);
            e = match(&ms, s, p0);
            if (e >= 0 && e != last) {
                n++;
                check_captures(&ms);
                if (is_fn)
                    repl_func(S, j, c, &ms, s, e);
                else
                    repl_string(S, j, c, &ms, s, e);
                s = last = e;
            } else if (s < (int64_t)j->src.n) {
                put_cps(S, j, c, s, s + 1);
                s++;
            } else
                break;
            if (anchor)
                break;
        }
        put_cps(S, j, c, s, j->src.n);
        o = sf_newstr(S, j->out.p != NULL ? j->out.p : "", j->out.n);
        S->stack[c->base + 1] = sf_vstr(o);
    }
}

static void run_job(sf_State *S, PJob *j) {
    /* the decoded arrays and the output buffer are freed on every way out */
    int err = sf_protect(S, pat_body, j);
    cps_free(S, &j->src);
    cps_free(S, &j->pat);
    sf_buffree(S, &j->out);
    if (err)
        sf_rethrow(S);
}

static uint32_t s_match(sf_State *S, sf_Call *c) {
    PJob j;
    uint32_t i;
    sf_List *caps;
    check_recv(S, c);
    arity(S, c, NARGS, 1, 2);
    need(S, c, 0, SF_TSTR, "str");
    memset(&j, 0, sizeof j);
    j.c = c;
    j.kind = 0;
    if (NARGS > 1 && !sf_isnilv(ARG(1))) {
        int64_t k = need_int(S, c, 1);
        j.init = k < (int64_t)sf_asstr(RECV)->nchars ? k : sf_asstr(RECV)->nchars;
    }
    run_job(S, &j);
    sf_growtop(S, (uint64_t)c->base + (j.nret ? j.nret : 1));
    if (j.nret == 0) {                          /* no match: nil */
        S->stack[c->base] = SF_NIL;
        return 1;
    }
    caps = sf_aslist(S->stack[c->base + 1]);
    sf_pushtemp(S, sf_vlist(caps));
    for (i = 0; i < j.nret; i++)                /* the captures, or the whole match */
        S->stack[c->base + i] = caps->items[i];
    sf_poptemp(S, 1);
    return j.nret;
}

static uint32_t s_matchAll(sf_State *S, sf_Call *c) {
    PJob j;
    check_recv(S, c);
    arity(S, c, NARGS, 1, 1);
    need(S, c, 0, SF_TSTR, "str");
    memset(&j, 0, sizeof j);
    j.c = c;
    j.kind = 1;
    run_job(S, &j);
    S->stack[c->base] = S->stack[c->base + 1];
    return 1;
}

static uint32_t s_gsub(sf_State *S, sf_Call *c) {
    PJob j;
    sf_Value r;
    check_recv(S, c);
    arity(S, c, NARGS, 2, 3);
    need(S, c, 0, SF_TSTR, "str");
    memset(&j, 0, sizeof j);
    j.c = c;
    j.kind = 2;
    j.max_n = -1;
    if (NARGS > 2 && !sf_isnilv(ARG(2)))
        j.max_n = need_int(S, c, 2);
    r = ARG(1);
    if (!sf_istag(r, SF_TSTR) && !sf_isfunc(r))
        sf_rterror(S, "argument 2 of %S must be a str or func (got %s)", sf_calldisplay(S, c), sf_typename(r));
    run_job(S, &j);
    S->stack[c->base] = S->stack[c->base + 1];
    return 1;
}

/* ---------------------------------------------------------------- format (stdlib.py s_format) */

typedef struct Spec {
    uint32_t start, end;        /* the spec's bytes in the format string */
    int minus, zero;
    uint64_t width;
    int64_t prec;               /* -1: none */
    char conv;
} Spec;

#define FMT_MAX 99                  /* the widest width and precision (Lua's limit) */

static int is_letter(unsigned char ch) {
    return (ch >= 'a' && ch <= 'z') || (ch >= 'A' && ch <= 'Z');
}

static uint64_t digits_at(const char *s, uint32_t n, uint32_t *i) {   /* \d+ (ASCII), saturating */
    uint64_t v = 0;
    while (*i < n && s[*i] >= '0' && s[*i] <= '9') {
        v = v < 100000000 ? v * 10 + (uint64_t)(s[*i] - '0') : 1000000000;
        (*i)++;
    }
    return v;
}

static int parse_spec(const sf_Str *f, uint32_t pos, Spec *sp) {
    /* FMT_RE %([-0]*)(\d*)(?:\.(\d+))?([a-zA-Z]) at pos; 0 when it does not match */
    uint32_t i = pos + 1, n = f->len;
    sp->start = pos;
    sp->minus = sp->zero = 0;
    sp->prec = -1;
    while (i < n && (f->data[i] == '-' || f->data[i] == '0')) {
        if (f->data[i] == '-')
            sp->minus = 1;
        else
            sp->zero = 1;
        i++;
    }
    sp->width = digits_at(f->data, n, &i);
    if (i + 1 < n && f->data[i] == '.' && f->data[i + 1] >= '0' && f->data[i + 1] <= '9') {
        i++;
        sp->prec = (int64_t)digits_at(f->data, n, &i);
    }
    if (i < n && is_letter((unsigned char)f->data[i])) {
        sp->conv = f->data[i];
        sp->end = i + 1;
        return 1;
    }
    return 0;
}

static void bad_spec(sf_State *S, const sf_Str *f, uint32_t pos, const Spec *sp, int matched) {
    static const char *const instead[][2] = {{"e", "%f"}, {"E", "%f"}, {"g", "%f"}, {"G", "%f"},
                                             {"c", "str.fromCode(n)"}, {"q", "interpolation \"'{s}'\""},
                                             {"i", "%d"}};
    uint32_t q = pos + 1, k;
    if (matched) {
        const char *use = "%d, %f, %x or %s";
        for (k = 0; k < sizeof instead / sizeof instead[0]; k++)
            if (instead[k][0][0] == sp->conv)
                use = instead[k][1];
        sf_rterror(S, "'%%%c' is not supported in format; use %s", sp->conv, use);
    }
    while (q < f->len && strchr("-+#0123456789.", f->data[q]) != NULL && f->data[q] != 0)   /* FMT_ANY_RE */
        q++;
    if (q < f->len && is_letter((unsigned char)f->data[q])) {
        sf_Str *piece = sf_newstr(S, f->data + pos, q + 1 - pos);
        sf_rterror(S, "'%S' is not supported in format; use %%d, %%f, %%x or %%s with only the - and 0 flags", piece);
    }
    {
        sf_Str *piece = sf_newstr(S, f->data + pos, q - pos);
        sf_rterror(S, "'%S' is not supported in format; write %%%% for a literal %%", piece);
    }
}

static void add(sf_State *S, sf_Buf *b, const char *s, size_t n) {
    S->nogc++;
    sf_bufadd(S, b, s, n);
    S->nogc--;
}

static void pad(sf_State *S, sf_Buf *b, char ch, uint64_t n) {
    char block[64];
    memset(block, ch, sizeof block);
    while (n > 0) {
        size_t k = n < sizeof block ? (size_t)n : sizeof block;
        add(S, b, block, k);
        n -= k;
    }
}

static void put_number(sf_State *S, sf_Buf *b, const Spec *sp, int neg, const char *body, size_t n) {
    /* Python %-format: '-' pads right with spaces; '0' puts zeros after the sign (inf, nan and a
       precision too); otherwise spaces on the left */
    uint64_t len = n + (neg ? 1 : 0);
    uint64_t fill = sp->width > len ? sp->width - len : 0;
    if (sp->minus) {
        if (neg)
            add(S, b, "-", 1);
        add(S, b, body, n);
        pad(S, b, ' ', fill);
    } else if (sp->zero) {
        if (neg)
            add(S, b, "-", 1);
        pad(S, b, '0', fill);
        add(S, b, body, n);
    } else {
        pad(S, b, ' ', fill);
        if (neg)
            add(S, b, "-", 1);
        add(S, b, body, n);
    }
}

static size_t int_digits(double ax, int conv, char *out) {
    /* |x| (an integer) in decimal or hex, exactly (out: 800) */
    static const char lo[] = "0123456789abcdef", up[] = "0123456789ABCDEF";
    const char *dg = conv == 'X' ? up : lo;
    char tmp[800];
    size_t n = 0, i;
    if (ax < 18446744073709551616.0) {          /* below 2^64 */
        uint64_t u = (uint64_t)ax;
        unsigned base = conv == 'd' ? 10 : 16;
        do {
            tmp[n++] = dg[u % base];
            u /= base;
        } while (u != 0);
        for (i = 0; i < n; i++)
            out[i] = tmp[n - 1 - i];
        return n;
    }
    if (conv == 'd') {                          /* the exact decimal digits */
        char d[800];
        int X, nd = sf_exactdigits(ax, d, &X), k;
        for (k = 0; k <= X; k++)
            out[k] = k < nd ? d[k] : '0';
        return (size_t)X + 1;
    }
    {                                           /* m * 2^e: hex of m << (e % 4), then e / 4 zeros */
        uint64_t bits, m;
        int e;
        memcpy(&bits, &ax, sizeof bits);
        e = (int)((bits >> 52) & 0x7FF) - 1075;
        m = (bits & ((UINT64_C(1) << 52) - 1)) | (UINT64_C(1) << 52);
        m <<= e % 4;
        do {
            tmp[n++] = dg[m % 16];
            m /= 16;
        } while (m != 0);
        for (i = 0; i < n; i++)
            out[i] = tmp[n - 1 - i];
        for (i = 0; i < (size_t)(e / 4); i++)
            out[n + i] = '0';
        return n + (size_t)(e / 4);
    }
}

typedef struct FJob {           /* its buffers are freed by s_format on every way out */
    sf_Call *c;
    sf_Buf out, tmp, digits;
} FJob;

static void put_fixed(sf_State *S, FJob *j, const Spec *sp, double x) {
    /* Python '%.Nf': the exact value rounded half to even, sign kept for -0.0 */
    int neg = signbit(x) != 0, prec = sp->prec < 0 ? 6 : (int)sp->prec;     /* up to FMT_MAX */
    double ax = fabs(x);
    char d[800];
    int nd = 0, X = 0, p, intlen, total, k, r;
    sf_Buf *b = &j->out, *body = &j->tmp;
    char *K;
    int up;
    if (x != x) {
        put_number(S, b, sp, 0, "nan", 3);
        return;
    }
    if (isinf(x)) {
        put_number(S, b, sp, neg, "inf", 3);
        return;
    }
    if (ax != 0)
        nd = sf_exactdigits(ax, d, &X);
    p = ax != 0 ? X + 1 : 1;                    /* digits before the point */
    intlen = p > 0 ? p : 1;
    total = intlen + prec;
    j->digits.n = 0;                            /* kept digits, one spare for a carry */
    pad(S, &j->digits, '0', (uint64_t)total + 2);
    K = j->digits.p;
#define DIGIT(j) ((j) >= 0 && (j) < nd ? d[(j)] : '0')
    for (k = 0; k < total; k++)
        K[k + 1] = DIGIT(p - intlen + k);
    r = p + prec;                               /* the first digit not kept */
    up = 0;
    if (ax != 0 && DIGIT(r) >= '5') {
        int sticky = 0;
        for (k = r + 1; k < nd; k++)
            if (d[k] != '0') {
                sticky = 1;
                break;
            }
        up = DIGIT(r) > '5' || sticky || (total > 0 && (K[total] - '0') % 2 == 1);
    }
#undef DIGIT
    K[0] = '0';
    if (up) {
        for (k = total; k >= 1 && K[k] == '9'; k--)
            K[k] = '0';
        K[k]++;                                 /* k == 0: a carry into the spare digit */
    }
    {
        int first = K[0] != '0' ? 0 : 1;        /* the spare digit only after a carry */
        body->n = 0;
        add(S, body, K + first, (size_t)(intlen + 1 - first));
        if (prec > 0) {
            add(S, body, ".", 1);
            add(S, body, j->digits.p + 1 + intlen, (size_t)prec);
        }
    }
    put_number(S, b, sp, neg, body->p, body->n);
}


static void format_body(sf_State *S, void *ud) {
    FJob *j = (FJob *)ud;
    sf_Call *c = j->c;
    sf_Str *f = sf_asstr(RECV);
    uint32_t pos = 0, argi = 0, nspec = 0;
    Spec sp;
    while (pos < f->len) {                      /* format_specs: count, and every '%' is checked first */
        if (f->data[pos] != '%') {
            pos++;
            continue;
        }
        if (pos + 1 < f->len && f->data[pos + 1] == '%') {
            pos += 2;
            continue;
        }
        if (parse_spec(f, pos, &sp) && strchr("dfxXs", sp.conv) != NULL) {
            if (sp.width > FMT_MAX || sp.prec > FMT_MAX) {
                sf_Str *piece = sf_newstr(S, f->data + pos, sp.end - pos);
                sf_rterror(S, "'%S' is not supported in format; width and precision go up to 99", piece);
            }
            if (sp.conv == 's' && sp.zero) {
                sf_Str *piece = sf_newstr(S, f->data + pos, sp.end - pos);
                sf_rterror(S, "'%S' is not supported in format; the 0 flag is for %%d, %%f and %%x", piece);
            }
            nspec++;
            pos = sp.end;
            continue;
        }
        bad_spec(S, f, pos, &sp, parse_spec(f, pos, &sp));
    }
    if (NARGS != nspec)
        sf_rterror(S, "wrong number of arguments to %S (expected %u, got %u)", sf_calldisplay(S, c), nspec, NARGS);
    pos = 0;
    while (pos < f->len) {
        uint32_t start = pos;
        sf_Value v;
        while (pos < f->len && f->data[pos] != '%')
            pos++;
        add(S, &j->out, f->data + start, pos - start);
        if (pos >= f->len)
            break;
        if (f->data[pos + 1] == '%') {
            add(S, &j->out, "%", 1);
            pos += 2;
            continue;
        }
        parse_spec(f, pos, &sp);
        pos = sp.end;
        v = ARG(argi);
        argi++;
        if (sp.conv == 's') {                   /* toStr, cut to prec characters, padded with spaces */
            sf_Str *s = sf_tostr(S, v);
            uint32_t chars = s->nchars, bytes;
            uint64_t fill;
            S->stack[c->base + argi] = sf_vstr(s);  /* (kept) */
            f = sf_asstr(RECV);
            if (sp.prec >= 0 && (uint64_t)sp.prec < chars)
                chars = (uint32_t)sp.prec;
            bytes = sf_charoffset(S, s, chars);
            fill = sp.width > chars ? sp.width - chars : 0;
            if (!sp.minus)
                pad(S, &j->out, ' ', fill);
            add(S, &j->out, s->data, bytes);
            if (sp.minus)
                pad(S, &j->out, ' ', fill);
            continue;
        }
        if (!sf_isnum(v))
            sf_rterror(S, "argument %u of %S must be a num for '%%%c' (got %s)%s", argi, sf_calldisplay(S, c), sp.conv,
                       sf_typename(v), sf_istag(v, SF_TSTR) ? "; convert with toNum()" : "");
        if (sp.conv == 'f')
            put_fixed(S, j, &sp, sf_tonum(v));
        else {
            double x = sf_tonum(v);
            char body[1600];
            size_t n, k = 0;
            if (!isfinite(x) || x != floor(x)) {
                char num[32];
                sf_fmtnum(x, num, sizeof num);
                sf_rterror(S, "argument %u of %S must be an integer for '%%%c' (got %s); convert with math.floor() or math.round()",
                           argi, sf_calldisplay(S, c), sp.conv, num);
            }
            n = int_digits(fabs(x), sp.conv, body + 800);
            if (sp.prec > (int64_t)n) {         /* at least prec digits (prec <= FMT_MAX) */
                uint64_t z = (uint64_t)sp.prec - n;
                for (k = 0; k < z; k++)
                    body[800 - z + k] = '0';
                put_number(S, &j->out, &sp, x < 0, body + 800 - z, n + z);
                continue;
            }
            put_number(S, &j->out, &sp, x < 0, body + 800, n);
        }
    }
    {
        sf_Str *o = sf_newstr(S, j->out.p != NULL ? j->out.p : "", j->out.n);
        S->stack[c->base] = sf_vstr(o);
    }
}

static uint32_t s_format(sf_State *S, sf_Call *c) {
    FJob j;
    int err;
    check_recv(S, c);
    memset(&j, 0, sizeof j);
    j.c = c;
    err = sf_protect(S, format_body, &j);
    sf_buffree(S, &j.out);
    sf_buffree(S, &j.tmp);
    sf_buffree(S, &j.digits);
    if (err)
        sf_rethrow(S);
    return 1;
}

sf_NativeFn sf_patfn(const char *name) {
    if (strcmp(name, "match") == 0)
        return s_match;
    if (strcmp(name, "matchAll") == 0)
        return s_matchAll;
    if (strcmp(name, "gsub") == 0)
        return s_gsub;
    if (strcmp(name, "format") == 0)
        return s_format;
    return NULL;
}
