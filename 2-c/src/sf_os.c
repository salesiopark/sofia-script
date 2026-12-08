/* The standard module os (표준함수모듈 7): time, date, clock, monotonic. A file imports it (`import os`, 명세
   7.3), like json: the only standard module that reads the world outside (the calendar clock, the local time
   zone, the process's CPU time), so a build can leave it out (-DSF_NO_OS=1, sfconf.h). */
#include <limits.h>
#include <math.h>
#include <stdio.h>
#include <string.h>

#include "sf_core.h"

#if !SF_NO_OS
#include <time.h>

#define MARG(i) ((uint32_t)(i) < c->nargs ? S->stack[c->base + (i)] : SF_NIL)

static uint32_t mret(sf_State *S, sf_Call *c, double x) {
    return sf_ret1(S, c, sf_vnum(x));
}

static uint32_t o_time(sf_State *S, sf_Call *c) {
    sf_Dict *d;
    struct tm t;
    time_t r;
    int f[6], k;
    double x[6];
    static const char *const keys[6] = {"year", "month", "day", "hour", "min", "sec"};
    static const double defaults[6] = {-1, -1, -1, 12, 0, 0};
    sf_arity(S, c, c->nargs, 0, 1);
    if (c->nargs == 0 || sf_isnilv(MARG(0)))
        return mret(S, c, (double)time(NULL));
    d = sf_asdict(sf_needarg(S, c, MARG(0), 0, SF_TDICT, "dict"));
    for (k = 0; k < 6; k++) {                   /* every field first, in the reference's order (g(...)) */
        sf_Value *v = sf_dictgetb(d, keys[k], strlen(keys[k]));
        if (v == NULL && defaults[k] < 0)
            sf_rterror(S, "field '%s' missing in date dict", keys[k]);
        if (v != NULL && !sf_isnum(*v))
            sf_rterror(S, "field '%s' of date dict must be a num (got %s)", keys[k], sf_typename(*v));
        x[k] = v != NULL ? sf_tonum(*v) : defaults[k];
        if (!isfinite(x[k]) || x[k] != floor(x[k])) {
            char num[32];
            sf_fmtnum(x[k], num, sizeof num);
            sf_rterror(S, "field '%s' of date dict must be an integer (got %s)", keys[k], num);
        }
    }
    for (k = 0; k < 6; k++) {                   /* then what time.mktime takes (CPython gettmarg): C ints, */
        if (x[k] < -2147483648.0 || x[k] > 2147483647.0 || (k == 0 && x[k] < -2147483648.0 + 1900))
            sf_rterror(S, "argument 1 of os.time is a date out of range");      /* a year - 1900 too */
        f[k] = (int)x[k];
    }
    memset(&t, 0, sizeof t);
    t.tm_year = f[0] - 1900;
    t.tm_mon = f[1] == INT_MIN ? INT_MAX : f[1] - 1;     /* CPython's tm_mon-- (it wraps) */
    t.tm_mday = f[2];
    t.tm_hour = f[3];
    t.tm_min = f[4];
    t.tm_sec = f[5];
    t.tm_isdst = -1;
    t.tm_wday = -1;                             /* mktime sets it when it succeeds (CPython time.mktime) */
    r = mktime(&t);
    if (r == (time_t)-1 && t.tm_wday == -1)
        sf_rterror(S, "argument 1 of os.time is a date out of range");
    return mret(S, c, (double)r);
}

static size_t date_text(const char *f, size_t flen, const struct tm *tm, char *out) {
    /* the text of os.date, written to out when it is not NULL; its length (SIZE_MAX: too long). Text is
       copied as it is (0 bytes too) and each code goes to strftime alone, so no format limit applies */
    size_t n = 0, i, k;
    char piece[256], code[3] = {'%', 0, 0};
    for (i = 0; i < flen; i++) {
        if (n > SIZE_MAX / 2)
            return SIZE_MAX;
        if (f[i] != '%') {
            if (out != NULL)
                out[n] = f[i];
            n++;
            continue;
        }
        code[1] = f[++i];
        k = strftime(piece, sizeof piece, code, tm);    /* 0 also for an empty result (%p in some places) */
        if (out != NULL)
            memcpy(out + n, piece, k);
        n += k;
    }
    return n;
}

static uint32_t o_date(sf_State *S, sf_Call *c) {
    /* strftime with the codes every platform writes the same (표준함수모듈 7), local time */
    static const char codes[] = "aAbBcdHIjmMpSUwWxXyY%";
    const char *f = "%c";
    size_t flen = 2, i, n;
    double t;
    struct tm tm;
    sf_Str *out;
    sf_arity(S, c, c->nargs, 0, 2);
    if (c->nargs > 0 && !sf_isnilv(MARG(0))) {
        sf_Str *fmt = sf_asstr(sf_needarg(S, c, MARG(0), 0, SF_TSTR, "str"));
        f = fmt->data;
        flen = fmt->len;
    }
    for (i = 0; i < flen; i++)
        if (f[i] == '%') {
            if (i + 1 >= flen)
                sf_rterror(S, "'%%' is not supported in os.date; use %%Y %%m %%d %%H %%M %%S and the like, %%%% for a literal %%");
            if (f[i + 1] == 0 || strchr(codes, f[i + 1]) == NULL) {    /* the character after it, all its bytes */
                size_t k = 1;
                sf_Str *piece;
                while (i + 1 + k < flen && ((unsigned char)f[i + 1 + k] & 0xC0) == 0x80)
                    k++;
                piece = sf_newstr(S, f + i, 1 + k);
                sf_rterror(S, "'%S' is not supported in os.date; use %%Y %%m %%d %%H %%M %%S and the like, %%%% for a literal %%", piece);
            }
            i++;
        }
    t = c->nargs > 1 && !sf_isnilv(MARG(1)) ? sf_tonum(sf_needarg(S, c, MARG(1), 1, 0, "num")) : (double)time(NULL);
    if (!isfinite(t) || fabs(t) > 1e15)
        sf_rterror(S, "argument 2 of os.date is a time out of range");
    t = floor(t);
    if (sizeof(time_t) < 8 && (t < -2147483648.0 || t > 2147483647.0))     /* a 32-bit time_t */
        sf_rterror(S, "argument 2 of os.date is a time out of range");
    if (!sf_localtime((int64_t)t, &tm))         /* (its own buffer: sf_clock.c) */
        sf_rterror(S, "argument 2 of os.date is a time out of range");
    n = date_text(f, flen, &tm, NULL);
    if (n == SIZE_MAX)
        sf_throw(S, S->oom);
    out = sf_newstrraw(S, n);                   /* f stays good: an argument, and the GC never moves */
    date_text(f, flen, &tm, out->data);
    if (!sf_utf8ok((const uint8_t *)out->data, n))      /* names of days and months in the host's LC_TIME
                                                           locale, when that is not UTF-8: a str is UTF-8 */
        sf_rterror(S, "os.date: the host's time locale gave text that is not UTF-8");
    sf_strfix(out);
    return sf_ret1(S, c, sf_vstr(out));
}

static uint32_t o_clock(sf_State *S, sf_Call *c) {
    sf_arity(S, c, c->nargs, 0, 0);
    return mret(S, c, sf_cputime());           /* time.process_time (sf_clock.c) */
}

static uint32_t o_monotonic(sf_State *S, sf_Call *c) {
    sf_arity(S, c, c->nargs, 0, 0);
    return mret(S, c, sf_monotonic());         /* a clock that never goes back (sf_clock.c) */
}

sf_NativeFn sf_osfn(const char *name) {
    if (strcmp(name, "time") == 0)
        return o_time;
    if (strcmp(name, "date") == 0)
        return o_date;
    if (strcmp(name, "clock") == 0)
        return o_clock;
    if (strcmp(name, "monotonic") == 0)
        return o_monotonic;
    return NULL;
}

#else

sf_NativeFn sf_osfn(const char *name) {        /* (not registered in this build) */
    (void)name;
    return NULL;
}

#endif
