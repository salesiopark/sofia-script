/* The json module (표준함수모듈 8.1; 7.4), a port of 0-AST-interpreter/sofia/sjson.py. Both decoders are
   the same one pass over the text (the reference no longer uses Python's json: its messages and its order
   of errors are CPython's and changed between versions), so the messages and the positions (code points,
   line and column) are the same. Numbers are written as Python writes them: an integer up to 2^53 plainly,
   anything else as repr() (the shortest digits that read back to the same double). Lists and dicts nest up
   to JSON_DEPTH levels both ways (표준함수모듈 8.1). The C recursion here is two frames a level, so at most
   about 400 frames. */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>

#include "sf_core.h"

#if !SF_NO_JSON

#define JSON_DEPTH SF_JSON_DEPTH /* the deepest nesting of lists and dicts (sjson.JSON_DEPTH) */

#define OVERFLOW "stack overflow; check for recursion that never stops"

static void arity1(sf_State *S, sf_Call *c) {
    if (c->nargs != 1)
        sf_rterror(S, "wrong number of arguments to %S (expected 1, got %u)", sf_calldisplay(S, c), c->nargs);
}

/* ---------------------------------------------------------------- numbers as Python writes them */

static int round_trips(const char *d, int n, int X, double x) {
    char buf[64];
    int k = 0, i;
    buf[k++] = d[0];
    buf[k++] = '.';
    for (i = 1; i < n; i++)
        buf[k++] = d[i];
    k += snprintf(buf + k, sizeof buf - (size_t)k, "e%d", X);
    return sf_strtod(NULL, buf, (size_t)k) == x;
}

static int shortest(double ax, char *out, int *X) {
    /* the fewest significant digits that read back to ax (CPython repr: dtoa mode 0) */
    char d[800], down[20], up[20];
    int nd = sf_exactdigits(ax, d, X), p, i;
    for (p = 1; p <= 17; p++) {
        int Xu = *X, carry, ok_down, ok_up, half;
        for (i = 0; i < p; i++)
            down[i] = up[i] = i < nd ? d[i] : '0';
        for (i = p - 1; i >= 0 && up[i] == '9'; i--)    /* up = down + one unit in the last place */
            up[i] = '0';
        carry = i < 0;
        if (!carry)
            up[i]++;
        else {
            memmove(up + 1, up, (size_t)p - 1);
            up[0] = '1';
            Xu++;
        }
        ok_down = round_trips(down, p, *X, ax);
        ok_up = round_trips(up, p, Xu, ax);
        if (!ok_down && !ok_up)
            continue;
        if (ok_down && ok_up) {                 /* both read back: the nearer, a tie to the even one */
            half = 0;
            if (p < nd) {
                if (d[p] > '5')
                    half = 1;
                else if (d[p] == '5') {
                    half = (down[p - 1] - '0') % 2;
                    for (i = p + 1; i < nd; i++)
                        if (d[i] != '0')
                            half = 1;
                }
            }
            ok_down = !half;
        }
        if (ok_down) {
            memcpy(out, down, (size_t)p);
            return p;
        }
        memcpy(out, up, (size_t)p);
        *X = Xu;
        return p;
    }
    memcpy(out, d, 17);
    return 17;
}

static void put(sf_State *S, sf_Buf *b, const char *s, size_t n) {
    S->nogc++;
    sf_bufadd(S, b, s, n);
    S->nogc--;
}

#define PUTS(S, b, s) put((S), (b), (s), strlen(s))

static void json_num(sf_State *S, sf_Buf *b, double x) {
    /* sjson.fmt_json_num: '%d' for an integer up to 2^53, else repr(x) */
    char out[64], d[20];
    int n, X, k = 0, i;
    if (x == floor(x) && fabs(x) <= 9007199254740992.0) {   /* '%d' % x: -0.0 is 0 */
        uint64_t u = (uint64_t)fabs(x);
        char tmp[24];
        int m = 0;
        if (x < 0)
            out[k++] = '-';
        do {
            tmp[m++] = (char)('0' + u % 10);
            u /= 10;
        } while (u != 0);
        while (m > 0)
            out[k++] = tmp[--m];
        put(S, b, out, (size_t)k);
        return;
    }
    if (signbit(x))
        out[k++] = '-';
    n = shortest(fabs(x), d, &X);
    if (X < -4 || X >= 16) {                    /* 1.5e+300, 1e-05 */
        out[k++] = d[0];
        if (n > 1) {
            out[k++] = '.';
            memcpy(out + k, d + 1, (size_t)n - 1);
            k += n - 1;
        }
        k += snprintf(out + k, sizeof out - (size_t)k, "e%c%02d", X < 0 ? '-' : '+', X < 0 ? -X : X);
    } else if (X >= 0) {                        /* 123.45, 9007199254740994.0 */
        for (i = 0; i <= X; i++)
            out[k++] = i < n ? d[i] : '0';
        out[k++] = '.';
        if (n > X + 1) {
            memcpy(out + k, d + X + 1, (size_t)(n - X - 1));
            k += n - X - 1;
        } else
            out[k++] = '0';
    } else {                                    /* 0.001234 */
        out[k++] = '0';
        out[k++] = '.';
        for (i = 0; i < -X - 1; i++)
            out[k++] = '0';
        memcpy(out + k, d, (size_t)n);
        k += n;
    }
    put(S, b, out, (size_t)k);
}

/* ---------------------------------------------------------------- encode */

typedef struct Enc {
    sf_Buf out;
    sf_List *active;            /* the lists and dicts being written (sjson `active`) */
} Enc;

static void enc_str(sf_State *S, sf_Buf *b, const sf_Str *s) {
    uint32_t i = 0;
    put(S, b, "\"", 1);
    while (i < s->len) {
        uint32_t start = i;
        while (i < s->len) {
            unsigned char ch = (unsigned char)s->data[i];
            if (ch == '"' || ch == '\\' || ch < 32 || ch == 127)
                break;
            i++;
        }
        if (i > start)
            put(S, b, s->data + start, i - start);
        if (i < s->len) {
            unsigned char ch = (unsigned char)s->data[i++];
            char e[8];
            if (ch == '"')
                put(S, b, "\\\"", 2);
            else if (ch == '\\')
                put(S, b, "\\\\", 2);
            else if (ch == '\n')
                put(S, b, "\\n", 2);
            else if (ch == '\t')
                put(S, b, "\\t", 2);
            else if (ch == '\r')
                put(S, b, "\\r", 2);
            else {
                snprintf(e, sizeof e, "\\u%04x", ch);
                put(S, b, e, 6);
            }
        }
    }
    put(S, b, "\"", 1);
}

static int is_active(Enc *e, sf_Value v) {
    uint32_t i;
    for (i = 0; i < e->active->len; i++)
        if (e->active->items[i] == v)
            return 1;
    return 0;
}

static void enc(sf_State *S, Enc *e, sf_Value v) {
    if (sf_isnilv(v))
        PUTS(S, &e->out, "null");
    else if (v == SF_TRUE)
        PUTS(S, &e->out, "true");
    else if (v == SF_FALSE)
        PUTS(S, &e->out, "false");
    else if (sf_isnum(v)) {
        double x = sf_tonum(v);
        if (x != x || isinf(x))
            sf_rterror(S, "cannot convert %s to JSON", x != x ? "nan" : x > 0 ? "inf" : "-inf");
        json_num(S, &e->out, x);
    } else if (sf_istag(v, SF_TSTR))
        enc_str(S, &e->out, sf_asstr(v));
    else if (sf_istag(v, SF_TLIST) || sf_istag(v, SF_TDICT)) {
        if (is_active(e, v))
            sf_rterror(S, "cannot convert a %s that contains itself to JSON", sf_typename(v));
        if (e->active->len >= JSON_DEPTH)        /* active: the lists and dicts open now, all different */
            sf_rterror(S, "cannot convert a %s nested deeper than 200 levels to JSON", sf_typename(v));
        sf_listpush(S, e->active, v);
        if (sf_istag(v, SF_TLIST)) {
            uint32_t i;
            put(S, &e->out, "[", 1);
            for (i = 0; i < sf_aslist(v)->len; i++) {
                if (i > 0)
                    put(S, &e->out, ",", 1);
                enc(S, e, sf_aslist(v)->items[i]);
            }
            put(S, &e->out, "]", 1);
        } else {
            sf_DEntry *en;
            uint32_t k = 0;
            int first = 1;
            put(S, &e->out, "{", 1);
            while ((en = sf_dictnext(sf_asdict(v), &k)) != NULL) {
                if (!first)
                    put(S, &e->out, ",", 1);
                first = 0;
                enc_str(S, &e->out, en->key);
                put(S, &e->out, ":", 1);
                enc(S, e, en->val);
            }
            put(S, &e->out, "}", 1);
        }
        e->active->len--;
    } else if (sf_istag(v, SF_TOBJ))
        sf_rterror(S, "cannot convert an %S obj to JSON; build a dict from its fields", sf_asobj(v)->cls->name);
    else
        sf_rterror(S, "cannot convert a %s to JSON", sf_typename(v));
}

typedef struct EncJob {
    sf_Call *c;
    Enc e;
    sf_Str *result;
} EncJob;

static void enc_body(sf_State *S, void *ud) {
    EncJob *j = (EncJob *)ud;
    j->e.active = sf_newlist(S, 0);
    sf_pushtemp(S, sf_vlist(j->e.active));
    enc(S, &j->e, S->stack[j->c->base]);
    j->result = sf_newstr(S, j->e.out.p != NULL ? j->e.out.p : "", j->e.out.n);
    sf_poptemp(S, 1);
}

static uint32_t j_encode(sf_State *S, sf_Call *c) {
    EncJob j;
    int err;
    arity1(S, c);
    memset(&j, 0, sizeof j);
    j.c = c;
    err = sf_protect(S, enc_body, &j);
    sf_buffree(S, &j.e.out);
    if (err)
        sf_rethrow(S);
    S->stack[c->base] = sf_vstr(j.result);
    return 1;
}

/* ---------------------------------------------------------------- decode */

/* Standard JSON in one pass, left to right: the first thing wrong in the text is the error, with one of the
   fixed reasons of 표준함수모듈 8.1. The same walk as sjson.py's Decoder (positions are bytes here and code
   points there: dec_error counts). */
typedef struct Dec {
    sf_State *S;
    const sf_Str *text;
    const char *s;
    int64_t n;                  /* bytes */
    sf_Buf str;                 /* a string being read */
} Dec;

static int is_ws(char ch) {
    return ch == ' ' || ch == '\t' || ch == '\n' || ch == '\r';
}

static void dec_error(Dec *d, int64_t pos, const char *reason) {
    /* invalid JSON at line L, column C: reason; pos in bytes, line and column in code points */
    int64_t i, line = 1, cp = 0, last_nl = -1;
    for (i = 0; i < pos && i < d->n; i++) {
        if (((unsigned char)d->s[i] & 0xC0) != 0x80) {
            if (d->s[i] == '\n') {
                line++;
                last_nl = cp;
            }
            cp++;
        }
    }
    if (pos > d->n)
        cp += pos - d->n;
    sf_rterror(d->S, "invalid JSON at line %I, column %I: %s", line, cp - last_nl, reason);
}

static sf_Value scan(Dec *d, int64_t idx, int64_t *next, int depth);

static int hexval(char ch) {
    if (ch >= '0' && ch <= '9')
        return ch - '0';
    if (ch >= 'a' && ch <= 'f')
        return ch - 'a' + 10;
    if (ch >= 'A' && ch <= 'F')
        return ch - 'A' + 10;
    return -1;
}

static int hex4(Dec *d, int64_t i, uint32_t *out) {     /* the four hex digits at i */
    uint32_t v = 0;
    int k;
    if (i + 4 > d->n)
        return 0;
    for (k = 0; k < 4; k++) {
        int h = hexval(d->s[i + k]);
        if (h < 0)
            return 0;
        v = (v << 4) | (uint32_t)h;
    }
    *out = v;
    return 1;
}

static void put_cp(Dec *d, uint32_t c) {        /* UTF-8 (never a surrogate: scanstring refuses a lone one) */
    char b[4];
    int n;
    if (c < 0x80) {
        b[0] = (char)c;
        n = 1;
    } else if (c < 0x800) {
        b[0] = (char)(0xC0 | (c >> 6));
        b[1] = (char)(0x80 | (c & 0x3F));
        n = 2;
    } else if (c < 0x10000) {
        b[0] = (char)(0xE0 | (c >> 12));
        b[1] = (char)(0x80 | ((c >> 6) & 0x3F));
        b[2] = (char)(0x80 | (c & 0x3F));
        n = 3;
    } else {
        b[0] = (char)(0xF0 | (c >> 18));
        b[1] = (char)(0x80 | ((c >> 12) & 0x3F));
        b[2] = (char)(0x80 | ((c >> 6) & 0x3F));
        b[3] = (char)(0x80 | (c & 0x3F));
        n = 4;
    }
    put(d->S, &d->str, b, (size_t)n);
}

static sf_Str *scanstring(Dec *d, int64_t i, int64_t *next) {
    /* from just after the opening quote (Decoder.string) */
    int64_t begin = i - 1, j, n = d->n;
    d->str.n = 0;
    for (;;) {
        char c;
        for (j = i; j < n && d->s[j] != '"' && d->s[j] != '\\'; j++)
            if ((unsigned char)d->s[j] <= 0x1f)
                dec_error(d, j, "invalid control character in a string");
        if (j >= n)
            dec_error(d, begin, "unfinished string");
        put(d->S, &d->str, d->s + i, (size_t)(j - i));
        if (d->s[j] == '"') {
            *next = j + 1;
            break;
        }
        if (j + 1 >= n)
            dec_error(d, begin, "unfinished string");
        c = d->s[j + 1];
        if (c != 'u') {
            char r;
            switch (c) {
            case '"': r = '"'; break;
            case '\\': r = '\\'; break;
            case '/': r = '/'; break;
            case 'b': r = '\b'; break;
            case 'f': r = '\f'; break;
            case 'n': r = '\n'; break;
            case 'r': r = '\r'; break;
            case 't': r = '\t'; break;
            default: r = 0;
            }
            if (r == 0)
                dec_error(d, j, "invalid escape");
            put(d->S, &d->str, &r, 1);
            i = j + 2;
        } else {
            uint32_t cp = 0, lo = 0;
            if (!hex4(d, j + 2, &cp))
                dec_error(d, j, "invalid escape");
            i = j + 6;
            if (cp >= 0xD800 && cp <= 0xDBFF) {     /* the first half of a pair, or a lone surrogate: a str
                                                       is valid text (명세 3.2) */
                if (!(i + 1 < n && d->s[i] == '\\' && d->s[i + 1] == 'u' && hex4(d, i + 2, &lo)
                      && lo >= 0xDC00 && lo <= 0xDFFF))
                    dec_error(d, j, "invalid escape");
                cp = 0x10000 + ((cp - 0xD800) << 10) + (lo - 0xDC00);
                i += 6;
            } else if (cp >= 0xDC00 && cp <= 0xDFFF)
                dec_error(d, j, "invalid escape");
            put_cp(d, cp);
        }
    }
    return sf_newstr(d->S, d->str.p != NULL ? d->str.p : "", d->str.n);
}

static int64_t skip_ws(Dec *d, int64_t idx) {
    while (idx < d->n && is_ws(d->s[idx]))
        idx++;
    return idx;
}

static sf_Value parse_object(Dec *d, int64_t idx, int64_t *next, int depth) {
    /* Decoder.object: a key met before is the error at once (null keeps no key, but its key counts) */
    sf_State *S = d->S;
    sf_Dict *out = sf_newdict(S, 0), *seen;
    sf_pushtemp(S, sf_vdict(out));
    seen = sf_newdict(S, 0);
    sf_pushtemp(S, sf_vdict(seen));
    idx = skip_ws(d, idx);
    if (!(idx < d->n && d->s[idx] == '}')) {
        for (;;) {
            sf_Str *key;
            sf_Value val;
            int64_t nx;
            if (idx >= d->n || d->s[idx] != '"')
                dec_error(d, idx, "expected a key in double quotes");
            key = scanstring(d, idx + 1, &nx);
            if (sf_dictget(seen, key) != NULL)
                sf_rterror(S, "duplicate key '%S' in JSON", key);
            sf_dictset(S, seen, key, SF_TRUE);      /* (keeps the key alive while its value is read) */
            idx = skip_ws(d, nx);
            if (idx >= d->n || d->s[idx] != ':')
                dec_error(d, idx, "expected ':'");
            idx = skip_ws(d, idx + 1);
            val = scan(d, idx, &nx, depth + 1);
            if (!sf_isnilv(val))
                sf_dictset(S, out, key, val);
            idx = skip_ws(d, nx);
            if (idx < d->n && d->s[idx] == '}')
                break;
            if (idx >= d->n || d->s[idx] != ',')
                dec_error(d, idx, "expected ','");
            idx = skip_ws(d, idx + 1);
        }
    }
    *next = idx + 1;
    sf_poptemp(S, 2);
    return sf_vdict(out);
}

static sf_Value parse_array(Dec *d, int64_t idx, int64_t *next, int depth) {
    sf_State *S = d->S;
    sf_List *l = sf_newlist(S, 0);
    sf_pushtemp(S, sf_vlist(l));
    idx = skip_ws(d, idx);
    if (!(idx < d->n && d->s[idx] == ']')) {
        for (;;) {
            int64_t nx;
            sf_Value v = scan(d, idx, &nx, depth + 1);
            sf_listpush(S, l, v);
            idx = skip_ws(d, nx);
            if (idx < d->n && d->s[idx] == ']')
                break;
            if (idx >= d->n || d->s[idx] != ',')
                dec_error(d, idx, "expected ','");
            idx = skip_ws(d, idx + 1);
        }
    }
    *next = idx + 1;
    sf_poptemp(S, 1);
    return sf_vlist(l);
}

static int is_dig(char ch) {
    return ch >= '0' && ch <= '9';
}

static sf_Value number(Dec *d, int64_t i, int64_t *next) {
    /* Decoder.number: -?(0|[1-9][0-9]*)(\.[0-9]+)?([eE][-+]?[0-9]+)? as far as it goes */
    int64_t j = i, n = d->n;
    double x;
    if (j < n && d->s[j] == '-')
        j++;
    if (j < n && d->s[j] == '0')
        j++;
    else if (j < n && d->s[j] >= '1' && d->s[j] <= '9') {
        j++;
        while (j < n && is_dig(d->s[j]))
            j++;
    } else
        dec_error(d, i, "expected a value");    /* also NaN, Infinity, a comma before ] and the end */
    if (j + 1 < n && d->s[j] == '.' && is_dig(d->s[j + 1])) {
        j += 2;
        while (j < n && is_dig(d->s[j]))
            j++;
    }
    if (j < n && (d->s[j] == 'e' || d->s[j] == 'E')) {
        int64_t k = j + 1;
        if (k < n && (d->s[k] == '+' || d->s[k] == '-'))
            k++;
        if (k < n && is_dig(d->s[k])) {
            while (k < n && is_dig(d->s[k]))
                k++;
            j = k;
        }
    }
    x = sf_strtod(d->S, d->s + i, (size_t)(j - i));   /* Python float(text), locale-independent */
    *next = j;
    return sf_vnum(x);
}

static int at(Dec *d, int64_t idx, const char *word) {
    size_t n = strlen(word);
    return idx + (int64_t)n <= d->n && memcmp(d->s + idx, word, n) == 0;
}

static sf_Value scan(Dec *d, int64_t idx, int64_t *next, int depth) {
    /* Decoder.value; depth: the lists and dicts around this value */
    if (idx >= d->n)
        dec_error(d, idx, "expected a value");
    switch (d->s[idx]) {
    case '"':
        return sf_vstr(scanstring(d, idx + 1, next));
    case '{':
    case '[':
        if (depth >= JSON_DEPTH)
            dec_error(d, idx, "nested deeper than 200 levels");
        if (d->s[idx] == '{')
            return parse_object(d, idx + 1, next, depth);
        return parse_array(d, idx + 1, next, depth);
    case 'n':
        if (at(d, idx, "null")) {
            *next = idx + 4;
            return SF_NIL;
        }
        break;
    case 't':
        if (at(d, idx, "true")) {
            *next = idx + 4;
            return SF_TRUE;
        }
        break;
    case 'f':
        if (at(d, idx, "false")) {
            *next = idx + 5;
            return SF_FALSE;
        }
        break;
    default:
        break;
    }
    return number(d, idx, next);
}

typedef struct DecJob {
    sf_Call *c;
    Dec d;
    sf_Value result;
} DecJob;

static void dec_body(sf_State *S, void *ud) {
    DecJob *j = (DecJob *)ud;
    Dec *d = &j->d;
    int64_t end;
    j->result = scan(d, skip_ws(d, 0), &end, 0);
    sf_pushtemp(S, j->result);
    end = skip_ws(d, end);
    if (end != d->n)
        dec_error(d, end, "extra text after the value");
    sf_poptemp(S, 1);
}

static uint32_t j_decode(sf_State *S, sf_Call *c) {
    DecJob j;
    int err;
    arity1(S, c);
    if (!sf_istag(S->stack[c->base], SF_TSTR))
        sf_rterror(S, "argument 1 of %S must be a str (got %s)", sf_calldisplay(S, c), sf_typename(S->stack[c->base]));
    memset(&j, 0, sizeof j);
    j.c = c;
    j.d.S = S;
    j.d.text = sf_asstr(S->stack[c->base]);
    j.d.s = j.d.text->data;
    j.d.n = j.d.text->len;
    err = sf_protect(S, dec_body, &j);
    sf_buffree(S, &j.d.str);
    if (err)
        sf_rethrow(S);
    S->stack[c->base] = j.result;
    return 1;
}

sf_NativeFn sf_jsonfn(const char *name) {
    if (strcmp(name, "encode") == 0)
        return j_encode;
    if (strcmp(name, "decode") == 0)
        return j_decode;
    return NULL;
}

#else

sf_NativeFn sf_jsonfn(const char *name) {      /* (not registered in this build, sfconf.h) */
    (void)name;
    return NULL;
}

#endif
