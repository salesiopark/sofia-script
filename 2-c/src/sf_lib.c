/* The standard names (표준함수.md, 표준함수모듈.md) and host registration (VM개발방향 3.1, 8.2).

   Every name is registered, so a .sfc file links (its symbols and imports find their values) and the host
   API hash is the one the compiler used. The functions are in sf_base.c, sf_std.c, sf_pat.c, sf_json.c and sf_os.c;
   a name without one (the tool's --func, for files built for other hosts) says so when called. The tables
   are the reference interpreter's (stdlib.py install, stdlib_names.py). */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>

#include "sf_core.h"

static uint32_t notyet(sf_State *S, sf_Call *c) {
    S->stubcalled = 1;
    if (S->stubmark)                            /* tests: where in the output it happened */
        sf_writes(S, "\x01NOTYET\x01", 8);
    sf_rterror(S, "'%S' is not implemented yet (7.4)", c->fn->display);
    return 0;
}

static const char *const BASIC[] = {"print", "type", "len", "toStr", "toNum", "isSame", "isObj", "unpack",
                                    "error", "assert", "pcall", "traceback", "here", NULL};
#include "sf_opcodes.h"

static const char *const STR_COLON[] = {"slice", "upper", "lower", "trim", "rep", "split", "contains",
                                        "startsWith", "endsWith", "indexOf", "match", "matchAll", "replace",
                                        "gsub", "format", "code", NULL};
static const char *const *const COLON[3] = {STR_COLON, NULL, NULL};   /* list and dict: their module names */

static const char *const STR_F[] = {"slice", "upper", "lower", "trim", "rep", "split", "contains",
                                    "startsWith", "endsWith", "indexOf", "match", "matchAll", "replace",
                                    "gsub", "format", "code", "fromCode", NULL};
static const char *const LIST_F[] = {"push", "pop", "insert", "remove", "indexOf", "contains", "slice",
                                     "copy", "map", "filter", "join", "sort", "shuffle", "pick", NULL};
static const char *const DICT_F[] = {"has", "get", "remove", "keys", "copy", NULL};
static const char *const MATH_F[] = {"abs", "floor", "ceil", "round", "sqrt", "exp", "log", "min", "max",
                                     "clamp", "pow", "sin", "cos", "tan", "asin", "acos", "atan", "isNan",
                                     "random", "randomSeed", NULL};
#if !SF_NO_OS
static const char *const OS_F[] = {"time", "date", "clock", "monotonic", NULL};
#endif
#if !SF_NO_JSON
static const char *const JSON_F[] = {"encode", "decode", NULL};
#endif
static const char *const BIT_F[] = {"band", "bor", "bxor", "bnot", "shl", "shr", "test", NULL};
#if !SF_NO_FILE
static const char *const FILE_F[] = {"read", "write", "append", "readBytes", "writeBytes", "exists", "isDir",
                                     "remove", "list", "makeDir", NULL};
#endif

static void registry(sf_State *S) {             /* each is a root as soon as it is stored */
    if (S->builtins == NULL)
        S->builtins = sf_newdict(S, 0);
    if (S->bmodules == NULL)
        S->bmodules = sf_newdict(S, 0);
    if (S->hostmods == NULL)
        S->hostmods = sf_newdict(S, 0);
    if (S->hostapi == NULL)
        S->hostapi = sf_newlist(S, 0);
}

static void setc(sf_State *S, sf_Dict *d, const char *key, sf_Value v) {
    sf_Str *k;
    sf_pushtemp(S, v);
    k = sf_newcstr(S, key);
    sf_dictset(S, d, k, v);
    sf_poptemp(S, 1);
}

static sf_Value native(sf_State *S, const char *name, const char *display, const char *sig) {
    sf_Str *n, *d, *s = NULL;
    sf_Native *f;
    n = sf_newcstr(S, name);
    sf_pushtemp(S, sf_vstr(n));
    d = sf_newcstr(S, display);
    sf_pushtemp(S, sf_vstr(d));
    if (sig != NULL) {
        s = sf_newcstr(S, sig);
        sf_pushtemp(S, sf_vstr(s));
    }
    f = sf_newnative(S, n, d, notyet, s);
    sf_poptemp(S, sig != NULL ? 3 : 2);
    return sf_vfunc(f);
}

static sf_Dict *addmodule(sf_State *S, sf_Dict *into, const char *mname, const char *const *names) {
    sf_Dict *d = sf_newdict(S, 0);
    char display[64];
    setc(S, into, mname, sf_vdict(d));          /* rooted through `into` from here on */
    for (; *names != NULL; names++) {
        sf_Value f;
        sf_NativeFn fn = sf_stdfn(mname, *names);
        snprintf(display, sizeof display, "%s.%s", mname, *names);
        f = native(S, *names, display, NULL);
        if (fn != NULL)
            ((sf_Native *)sf_ptr(f))->fn = fn;
        if (strcmp(*names, "fromCode") != 0 && (strcmp(mname, "str") == 0 || strcmp(mname, "list") == 0
                                                 || strcmp(mname, "dict") == 0))
            ((sf_GC *)sf_ptr(f))->flags |= 2;   /* str.upper(s): the receiver is argument 1 */
        setc(S, d, *names, f);
    }
    return d;
}

void sf_openlibs(sf_State *S) {
    /* Once. A failure part way (no memory) leaves libsready 0, and the next call does it all again:
       every step overwrites what an earlier try left. No host name can be in yet (sf_regfunc calls this
       first). */
    const char *const *n;
    sf_Dict *m;
    if (S->libsready)
        return;
    registry(S);
    S->s_x = sf_newcstr(S, "x");
    S->s_init = sf_newcstr(S, "init");
    for (n = BASIC; *n != NULL; n++) {
        sf_Value f = native(S, *n, *n, NULL);
        sf_NativeFn fn = sf_basefn(*n);
        if (fn != NULL)
            ((sf_Native *)sf_ptr(f))->fn = fn;
        setc(S, S->builtins, *n, f);
    }
    {                                           /* the functions for ':' (GETCOLON), flagged 1 */
        static const char *const *const names[3] = {STR_COLON, LIST_F, DICT_F};
        int t;
        sf_List *cn = sf_newlist(S, SF_NCOLON);
        S->colonnames = cn;
        for (t = 0; t < SF_NCOLON; t++) {
            sf_Str *s = sf_newcstr(S, sf_colonnames[t]);
            sf_listpush(S, S->colonnames, sf_vstr(s));
        }
        for (t = 0; t < 3; t++) {
            static const char *const tn[3] = {"str", "list", "dict"};
            const char *const *k;
            char display[64];
            S->colon[t] = sf_newdict(S, 0);
            for (k = names[t]; *k != NULL; k++) {
                sf_Value f;
                snprintf(display, sizeof display, "%s.%s", tn[t], *k);
                f = native(S, *k, display, NULL);
                if (sf_stdfn(tn[t], *k) != NULL)
                    ((sf_Native *)sf_ptr(f))->fn = sf_stdfn(tn[t], *k);
                ((sf_GC *)sf_ptr(f))->flags |= 1;
                setc(S, S->colon[t], *k, f);
            }
        }
        for (t = 0; t < 3; t++) {               /* the same as a table by name number (8단계) */
            int k;
            for (k = 0; k < SF_NCOLON; k++) {
                sf_Value *f = sf_dictget(S->colon[t], sf_asstr(S->colonnames->items[k]));
                S->colontab[t][k] = f != NULL ? *f : SF_NIL;
            }
        }
        (void)COLON;
    }
    sf_vminit(S);
    setc(S, S->builtins, "global", sf_vdict(S->global));
    addmodule(S, S->bmodules, "str", STR_F);
    addmodule(S, S->bmodules, "list", LIST_F);
    addmodule(S, S->bmodules, "dict", DICT_F);
    m = addmodule(S, S->bmodules, "math", MATH_F);
    setc(S, m, "PI", sf_vnum(3.14159265358979323846));
    setc(S, m, "HUGE", sf_vnum(HUGE_VAL));
#if !SF_NO_OS
    addmodule(S, S->hostmods, "os", OS_F);      /* `import os` (표준함수모듈 7장) */
#endif
#if !SF_NO_JSON
    addmodule(S, S->hostmods, "json", JSON_F);  /* `import json` (표준함수모듈 8장) */
#endif
    addmodule(S, S->hostmods, "bit", BIT_F);    /* `import bit` (표준함수모듈 8.2) */
#if !SF_NO_FILE
    addmodule(S, S->hostmods, "file", FILE_F);  /* `import file` (표준함수모듈 8.3) */
#endif
    S->libsready = 1;
}

/* ---------------------------------------------------------------- host registration (7.4 adds the rest) */

int sf_nametaken(sf_State *S, const sf_Str *name) {
    /* 명세 7.3: a host cannot reuse a pre-declared name, a standard module or a host module. The standard
       modules a file imports stay reserved when a build leaves them out (sfconf.h SF_NO_OS, SF_NO_JSON,
       SF_NO_FILE) */
    static const char *const importable[] = {"json", "os", "bit", "file", NULL};
    int k;
    for (k = 0; importable[k] != NULL; k++)
        if (name->len == strlen(importable[k]) && memcmp(name->data, importable[k], name->len) == 0)
            return 1;
    return sf_dictget(S->builtins, name) != NULL || sf_dictget(S->bmodules, name) != NULL
        || sf_dictget(S->hostmods, name) != NULL;
}

int sf_validsig(const char *sig) {
    /* native.py parse_sig: type letters, one '|' before the optional ones, '*' only at the end */
    size_t k, n = strlen(sig);
    int optional = 0;
    for (k = 0; k < n; k++) {
        char ch = sig[k];
        if (ch == '|' && !optional)
            optional = 1;
        else if (ch == '*' && k == n - 1)
            continue;
        else if (strchr("nisbldfcoa", ch) == NULL)
            return 0;
    }
    return 1;
}

typedef struct Publish {
    sf_Str *name;
    sf_Value f;
} Publish;

static void publish(sf_State *S, void *ud) {
    Publish *p = (Publish *)ud;
    sf_dictset(S, S->builtins, p->name, p->f);
}

int sf_regfunc(sf_State *S, const char *name, sf_NativeFn fn, const char *sig) {
    /* All or nothing: after an error (no memory) neither the name nor its hash line is in, and the same
       registration can be tried again. */
    Publish pub;
    sf_Str *line;
    sf_openlibs(S);                             /* the standard names first, whatever the host's order */
    if (!sf_validsig(sig))
        return -2;
    pub.name = sf_newcstr(S, name);
    sf_pushtemp(S, sf_vstr(pub.name));
    if (sf_nametaken(S, pub.name)) {
        sf_poptemp(S, 1);
        return -1;
    }
    pub.f = native(S, name, name, sig);
    if (fn != NULL)
        ((sf_Native *)sf_ptr(pub.f))->fn = fn;
    sf_pushtemp(S, pub.f);
    line = sf_fmt(S, "func %s %s", name, sig);  /* the line vm.py records (VM.register_func) */
    sf_pushtemp(S, sf_vstr(line));
    sf_listpush(S, S->hostapi, sf_vstr(line));  /* an error here: nothing is in yet */
    if (sf_protect(S, publish, &pub) != 0) {    /* an error here: take the line back out */
        S->hostapi->len--;
        sf_poptemp(S, 3);
        sf_rethrow(S);
    }
    sf_poptemp(S, 3);
    return 0;
}

/* ---------------------------------------------------------------- the host API hash (5.6) */

uint32_t sf_crc32(uint32_t crc, const void *p, size_t n) {
    const uint8_t *b = (const uint8_t *)p;          /* zlib.crc32: reflected 0xEDB88320 */
    int k;
    crc = ~crc;
    while (n-- > 0) {
        crc ^= *b++;
        for (k = 0; k < 8; k++)
            crc = (crc >> 1) ^ (UINT32_C(0xEDB88320) & (0u - (crc & 1)));
    }
    return ~crc;
}

static int cmpline(const void *x, const void *y) {
    const sf_Str *a = *(const sf_Str *const *)x, *b = *(const sf_Str *const *)y;
    uint32_t n = a->len < b->len ? a->len : b->len;
    int c = memcmp(a->data, b->data, n);        /* UTF-8 byte order is code point order (Python's sorted) */
    if (c != 0)
        return c;
    return a->len < b->len ? -1 : a->len > b->len ? 1 : 0;
}

uint32_t sf_hostapihash(sf_State *S) {
    /* CRC-32 of the sorted lines joined by newlines: independent of the order the host registered them */
    uint32_t n = S->hostapi != NULL ? S->hostapi->len : 0, i, crc = 0;
    const sf_Str **v;
    if (n == 0)
        return 0;
    v = (const sf_Str **)sf_realloc(S, NULL, 0, sf_mulsize(S, n, sizeof *v));
    for (i = 0; i < n; i++)
        v[i] = sf_asstr(S->hostapi->items[i]);
    qsort(v, n, sizeof *v, cmpline);
    for (i = 0; i < n; i++) {
        if (i > 0)
            crc = sf_crc32(crc, "\n", 1);
        crc = sf_crc32(crc, v[i]->data, v[i]->len);
    }
    sf_free(S, (void *)v, n * sizeof *v);
    return crc;
}

int sf_hostlist(sf_State *S, sf_Write w, void *ud) {
    /* sofia.h: the host registration list file, the lines the hash takes (sorted), each with a newline. The
       array comes from the host's allocator directly: nothing here can throw */
    uint32_t n = S->hostapi != NULL ? S->hostapi->len : 0, i;
    const sf_Str **v;
    if (w == NULL)
        return SF_EBAD;
    if (n == 0)
        return SF_OK;
    v = (const sf_Str **)S->alloc(S->ud, NULL, 0, n * sizeof *v);
    if (v == NULL)
        return SF_EMEM;
    for (i = 0; i < n; i++)
        v[i] = sf_asstr(S->hostapi->items[i]);
    qsort(v, n, sizeof *v, cmpline);
    for (i = 0; i < n; i++) {
        w(ud, v[i]->data, v[i]->len);
        w(ud, "\n", 1);
    }
    S->alloc(S->ud, (void *)v, n * sizeof *v, 0);
    return SF_OK;
}
