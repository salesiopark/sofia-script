/* 7.1 runtime tests: values, strings, lists, dicts, classes, ==, toStr, GC, memory.
   Expected texts come from the reference interpreter (0-AST-interpreter/sofia/values.py).

   Rooting rule (the stress build collects before every allocation): a value used after a later
   allocation must be a root. K() pushes it as a temporary root; each test resets the temporaries at the
   end. Values are made one statement at a time: C does not fix the order of a call's arguments. */
#include <locale.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>

#include "../src/sf_core.h"

static int failures, checks;

#define CHECK(cond)                                                                     \
    do {                                                                                \
        checks++;                                                                       \
        if (!(cond)) {                                                                  \
            failures++;                                                                 \
            printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond);                      \
        }                                                                               \
    } while (0)

#define CHECK_STR(got, want)                                                            \
    do {                                                                                \
        const char *g_ = (got), *w_ = (want);                                           \
        checks++;                                                                       \
        if (strcmp(g_, w_) != 0) {                                                      \
            failures++;                                                                 \
            printf("FAIL %s:%d: got '%s', want '%s'\n", __FILE__, __LINE__, g_, w_);    \
        }                                                                               \
    } while (0)

/* an allocator that counts live bytes and can fail on request */
typedef struct {
    size_t live;
    long fail_after;            /* < 0: never */
} Counter;

static void *count_alloc(void *ud, void *ptr, size_t oldsize, size_t newsize) {
    Counter *c = (Counter *)ud;
    if (newsize == 0) {
        c->live -= oldsize;
        free(ptr);
        return NULL;
    }
    if (c->fail_after == 0)
        return NULL;
    if (c->fail_after > 0)
        c->fail_after--;
    ptr = realloc(ptr, newsize);
    if (ptr != NULL)
        c->live += newsize - oldsize;
    return ptr;
}

static sf_State *S;

static sf_Value K(sf_Value v) {                 /* keep: a temporary root */
    sf_pushtemp(S, v);
    return v;
}

static sf_Value str(const char *s) {
    return K(sf_vstr(sf_newcstr(S, s)));
}

static sf_Str *kstr(const char *s) {
    return sf_asstr(str(s));
}

static sf_Value list(void) {
    return K(sf_vlist(sf_newlist(S, 0)));
}

static sf_Value push(sf_Value l, sf_Value v) {  /* returns the list, for chaining */
    sf_listpush(S, sf_aslist(l), v);
    return l;
}

static sf_Value dict(void) {
    return K(sf_vdict(sf_newdict(S, 0)));
}

static void set(sf_Value d, const char *k, sf_Value v) {
    sf_dictset(S, sf_asdict(d), kstr(k), v);
}

static const char *ts(sf_Value v) {
    return sf_asstr(K(sf_vstr(sf_tostr(S, v))))->data;
}

static void test_values(void) {
    char buf[64];
    struct { double x; const char *want; } nums[] = {
        {0.0, "0"}, {-0.0, "-0"}, {1.0, "1"}, {-1.0, "-1"}, {0.1, "0.1"}, {1.0 / 3, "0.33333333333333"},
        {2.0 / 3, "0.66666666666667"}, {1e15, "1e+15"}, {1e16, "1e+16"}, {123456789012345.0, "1.2345678901234e+14"},
        {1234567890123456.0, "1.2345678901235e+15"}, {1e-5, "1e-05"}, {1e-4, "0.0001"},
        {3.14159265358979, "3.1415926535898"}, {100.0, "100"}, {1e300, "1e+300"}, {5e-324, "4.9406564584125e-324"},
        {9007199254740992.0, "9.007199254741e+15"}, {0.30000000000000004, "0.3"}, {1.5e-7, "1.5e-07"},
        {1.2345678901234567e+19, "1.2345678901235e+19"}, {-2.5, "-2.5"}, {99999999999999.5, "1e+14"},
        {0.000123456789012345, "0.00012345678901234"}, {1e21, "1e+21"}, {255.0, "255"},
        {0.14285714285714285, "0.14285714285714"},
    };
    size_t i;
    double inf = INFINITY, nan = inf - inf;
    for (i = 0; i < sizeof nums / sizeof nums[0]; i++) {
        sf_fmtnum(nums[i].x, buf, sizeof buf);
        CHECK_STR(buf, nums[i].want);
        CHECK(sf_isnum(sf_vnum(nums[i].x)));
        CHECK(sf_tonum(sf_vnum(nums[i].x)) == nums[i].x);
    }
    sf_fmtnum(inf, buf, sizeof buf);
    CHECK_STR(buf, "inf");
    sf_fmtnum(-inf, buf, sizeof buf);
    CHECK_STR(buf, "-inf");
    sf_fmtnum(nan, buf, sizeof buf);
    CHECK_STR(buf, "nan");
    /* every NaN is the one quiet NaN: a negative NaN would look like a boxed value (5장, 1.15) */
    CHECK(sf_vnum(nan) == SF_QNAN);
    CHECK(sf_vnum(-nan) == SF_QNAN);
    CHECK(sf_isnum(sf_vnum(-inf)));
    CHECK(!sf_isnum(SF_NIL) && !sf_isnum(SF_TRUE) && !sf_isnum(SF_UNINIT));
    CHECK(sf_truthy(sf_vnum(0)) && sf_truthy(SF_TRUE) && !sf_truthy(SF_NIL) && !sf_truthy(SF_FALSE));
    CHECK_STR(sf_typename(SF_NIL), "nil");
    CHECK_STR(sf_typename(SF_FALSE), "bool");
    CHECK_STR(sf_typename(sf_vnum(nan)), "num");
}

static void test_strings(void) {
    sf_Str *a = kstr("hello"), *k = kstr("가나a다");
    CHECK(a->len == 5 && a->nchars == 5 && a->ascii);
    CHECK(k->len == 10 && k->nchars == 4 && !k->ascii);
    CHECK(sf_charoffset(S, k, 0) == 0);
    CHECK(sf_charoffset(S, k, 1) == 3);
    CHECK(sf_charoffset(S, k, 2) == 6);
    CHECK(sf_charoffset(S, k, 3) == 7);
    CHECK(sf_charoffset(S, k, 4) == 10);
    CHECK(sf_streq(a, kstr("hello")));
    CHECK(!sf_streq(a, kstr("hellp")));
    CHECK(kstr("")->nchars == 0);
}

static void test_lists(void) {
    sf_Value lv = list();
    sf_List *l = sf_aslist(lv);
    uint32_t i;
    for (i = 0; i < 100; i++)
        sf_listpush(S, l, sf_vnum(i));
    CHECK(l->len == 100);
    sf_listinsert(S, l, 0, sf_vnum(-1));
    sf_listinsert(S, l, l->len, sf_vnum(100));
    CHECK(l->len == 102 && sf_tonum(l->items[0]) == -1 && sf_tonum(l->items[101]) == 100);
    CHECK(sf_tonum(sf_listremove(l, 0)) == -1);
    CHECK(sf_tonum(l->items[0]) == 0 && l->len == 101);
}

static void test_dicts(void) {
    sf_Value dv = dict();
    sf_Dict *d = sf_asdict(dv);
    char key[32];
    uint32_t i, k = 0, n = 0;
    sf_DEntry *e;
    int ordered = 1;
    for (i = 0; i < 1000; i++) {
        snprintf(key, sizeof key, "k%u", i);
        sf_dictset(S, d, sf_newcstr(S, key), sf_vnum(i));     /* sf_dictset keeps its key alive */
    }
    CHECK(d->count == 1000);
    for (i = 0; i < 1000; i += 2) {
        snprintf(key, sizeof key, "k%u", i);
        CHECK(sf_dictremove(d, sf_newcstr(S, key)));
    }
    CHECK(d->count == 500);
    CHECK(sf_dictget(d, kstr("k0")) == NULL);
    CHECK(sf_dictget(d, kstr("k999")) != NULL && sf_tonum(*sf_dictget(d, kstr("k999"))) == 999);
    sf_dictset(S, d, sf_newcstr(S, "k1"), sf_vnum(-1));      /* replacing keeps the place */
    for (i = 0; i < 2000; i++) {                            /* forces compaction and growth */
        snprintf(key, sizeof key, "n%u", i);
        sf_dictset(S, d, sf_newcstr(S, key), sf_vnum(i));
    }
    while ((e = sf_dictnext(d, &k)) != NULL) {
        if (n == 0)
            ordered &= strcmp(e->key->data, "k1") == 0 && sf_tonum(e->val) == -1;
        if (n < 500)
            snprintf(key, sizeof key, "k%u", 2 * n + 1);
        else
            snprintf(key, sizeof key, "n%u", n - 500);
        ordered &= strcmp(e->key->data, key) == 0;
        n++;
    }
    CHECK(ordered);
    CHECK(n == 2500 && d->count == 2500);
}

static void test_equal_tostr(void) {
    double nan = NAN;
    sf_Value a, b, x, y, cyc, nanl, d1, d2, dk, c, e;
    a = push(push(list(), sf_vnum(1)), sf_vnum(2));
    b = push(push(list(), sf_vnum(1)), sf_vnum(2));
    CHECK(sf_equal(S, a, b));
    x = push(push(list(), push(list(), sf_vnum(1))), push(list(), sf_vnum(2)));
    y = push(push(list(), push(list(), sf_vnum(1))), push(list(), sf_vnum(2)));
    CHECK(sf_equal(S, x, y));
    CHECK(!sf_equal(S, a, push(push(list(), sf_vnum(1)), sf_vnum(3))));
    CHECK(!sf_equal(S, a, push(list(), sf_vnum(1))));
    CHECK(!sf_equal(S, sf_vnum(1), str("1")));
    CHECK(!sf_equal(S, sf_vnum(0), SF_FALSE));
    CHECK(!sf_equal(S, SF_NIL, SF_FALSE));
    CHECK(sf_equal(S, sf_vnum(0.0), sf_vnum(-0.0)));
    CHECK(!sf_equal(S, sf_vnum(nan), sf_vnum(nan)));
    nanl = push(list(), sf_vnum(nan));
    CHECK(!sf_equal(S, nanl, nanl));                       /* 명세 3.9: l == l is false for {0/0} */
    d1 = dict();
    set(d1, "x", sf_vnum(1));
    set(d1, "y", sf_vnum(2));
    d2 = dict();
    set(d2, "y", sf_vnum(2));
    set(d2, "x", sf_vnum(1));
    CHECK(sf_equal(S, d1, d2));                            /* the order does not matter */
    CHECK(!sf_equal(S, dict(), list()));                   /* {} == {=} is false */
    cyc = push(list(), sf_vnum(1));
    push(cyc, cyc);
    CHECK(sf_equal(S, cyc, cyc));                         /* a list containing itself ends */
    CHECK_STR(ts(cyc), "{1, {...}}");
    CHECK_STR(ts(a), "{1, 2}");
    CHECK_STR(ts(list()), "{}");
    CHECK_STR(ts(dict()), "{=}");
    CHECK_STR(ts(d1), "{x = 1, y = 2}");
    dk = dict();
    set(dk, "배경 1", str("a"));
    set(dk, "end", SF_TRUE);
    set(dk, "_ok2", SF_NIL);
    CHECK_STR(ts(dk), "{['배경 1'] = 'a', ['end'] = true, _ok2 = nil}");
    c = push(push(push(list(), str("it's")), str("a\nb")), str("{x}"));
    CHECK_STR(ts(c), "{'it\\'s', 'a\\nb', '\\{x\\}'}");
    CHECK_STR(ts(push(push(list(), str("\x1b")), str("\x7f"))), "{'\\u{1B}', '\\u{7F}'}");
    CHECK_STR(ts(str("plain {x}")), "plain {x}");          /* outside a list: as it is */
    e = push(push(push(list(), sf_vnum(INFINITY)), sf_vnum(nan)), push(list(), sf_vnum(0.1)));
    CHECK_STR(ts(e), "{inf, nan, {0.1}}");
}

static void test_classes(void) {
    sf_Class *p = sf_asclass(K(sf_vclass(sf_newclass(S, kstr("Sprite"), NULL)))), *c;
    sf_Obj *o;
    sf_Value f, b1, b2;
    sf_classaddfield(S, p, kstr("x"));
    sf_classaddfield(S, p, kstr("y"));
    c = sf_asclass(K(sf_vclass(sf_newclass(S, kstr("Enemy"), p))));
    sf_classaddfield(S, c, kstr("hp"));
    CHECK(c->nfields == 3);
    CHECK(sf_classslot(c, kstr("x")) == 0 && sf_classslot(c, kstr("hp")) == 2);
    CHECK(sf_classslot(c, kstr("nope")) == -1);
    o = sf_asobj(K(sf_vobj(sf_newinstance(S, c))));
    CHECK(o->nfields == 3 && sf_isnilv(o->fields[2]));
    CHECK_STR(ts(sf_vobj(o)), "Enemy obj");
    CHECK_STR(ts(sf_vclass(c)), "class Enemy");
    CHECK_STR(sf_typename(sf_vobj(o)), "obj");
    CHECK_STR(sf_typename(sf_vclass(c)), "class");
    f = K(sf_vfunc(sf_newnative(S, kstr("print"), NULL, NULL, NULL)));
    CHECK_STR(ts(f), "func");
    CHECK_STR(sf_typename(f), "func");
    CHECK(!sf_equal(S, sf_vobj(o), K(sf_vobj(sf_newinstance(S, c)))));
    b1 = K(sf_vfunc(sf_newbound(S, sf_vobj(o), f)));
    b2 = K(sf_vfunc(sf_newbound(S, sf_vobj(o), f)));
    CHECK(sf_equal(S, b1, b2));                           /* the same method of the same object */
}

static uint32_t utf8_scan_offset(const char *data, uint32_t len, uint32_t target) {
    uint32_t b, k = 0;
    for (b = 0; b < len; b++) {
        if (((uint8_t)data[b] & 0xC0) != 0x80) {
            if (k == target)
                return b;
            k++;
        }
    }
    return len;
}

static void test_charoffsets(void) {
    static const uint32_t LENS[] = {1, 63, 64, 65, 127, 128, 129, 200};
    static const char *const MIX[] = {"a", "\xC3\xA9", "\xEA\xB0\x80", "\xF0\x9F\x98\x80"};
    Counter cnt = {0, -1};
    sf_State *saved = S;
    char buf[200 * 4 + 1];
    size_t li;
    int mode;
    S = sf_newstate(count_alloc, &cnt);
    for (li = 0; li < sizeof LENS / sizeof LENS[0]; li++) {
        uint32_t nchars = LENS[li];
        for (mode = 0; mode < 2; mode++) {
            uint32_t blen = 0, c, i;
            sf_Str *st;
            int all_ok = 1;
            for (c = 0; c < nchars; c++) {
                const char *ch = mode == 0 ? "\xF0\x9F\x98\x80" : MIX[(c + 1) & 3];
                size_t cl = strlen(ch);
                memcpy(buf + blen, ch, cl);
                blen += (uint32_t)cl;
            }
            buf[blen] = '\0';
            st = sf_asstr(K(sf_vstr(sf_newstr(S, buf, blen))));
            CHECK(st->nchars == nchars && st->len == blen && !st->ascii);
            for (i = 0; i <= nchars + 1; i++) {
                if (sf_charoffset(S, st, i) != utf8_scan_offset(st->data, st->len, i)) {
                    all_ok = 0;
                    break;
                }
            }
            CHECK(all_ok);
        }
    }
    CHECK(sf_memused(S) == cnt.live);
    S->ntemps = 0;
    sf_collect(S);
    CHECK(sf_memused(S) == cnt.live);
    sf_close(S);
    CHECK(cnt.live == 0);
    S = saved;
}

static void test_locale(void) {
    static const char *const LOCS[] = {
        "French_France.1252", "German_Germany.1252", "fr_FR.UTF-8", "de_DE.UTF-8", "fr_FR", "de_DE", NULL
    };
    const char *old = setlocale(LC_NUMERIC, NULL);
    char saved[128];
    int i;
    if (old == NULL || strlen(old) >= sizeof saved)
        return;
    strcpy(saved, old);
    if (setlocale(LC_NUMERIC, "C") != NULL) {
        CHECK(sf_strtod(S, "12", 2) == 12.0);
        CHECK(sf_strtod(S, "-7e3", 4) == -7000.0);
        CHECK(sf_strtod(S, "5,next", 1) == 5.0);
        CHECK(sf_strtod(NULL, "12", 2) == 12.0);
        CHECK(sf_strtod(NULL, "-7e3", 4) == -7000.0);
        CHECK(sf_strtod(NULL, "5,next", 1) == 5.0);
        CHECK(sf_strtod(S, "3.14", 4) == 3.14);
    }
    for (i = 0; LOCS[i] != NULL; i++) {
        if (setlocale(LC_NUMERIC, LOCS[i]) != NULL && localeconv()->decimal_point[0] == ',') {
            CHECK(sf_strtod(S, "3.14", 4) == 3.14);
            CHECK(sf_strtod(S, "0.1e0", 5) == 0.1);
            CHECK(sf_strtod(S, "2.5,next", 3) == 2.5);
            CHECK(sf_strtod(S, "-1.25e-2", 8) == -1.25e-2);
            CHECK(sf_strtod(NULL, "1.0e-1", 6) == 0.1);
            CHECK(sf_strtod(S, "12", 2) == 12.0);
            CHECK(sf_strtod(S, "-7e3", 4) == -7000.0);
            CHECK(sf_strtod(S, "5,next", 1) == 5.0);
            CHECK(sf_strtod(NULL, "12", 2) == 12.0);
            CHECK(sf_strtod(NULL, "-7e3", 4) == -7000.0);
            CHECK(sf_strtod(NULL, "5,next", 1) == 5.0);
            break;
        }
    }
    setlocale(LC_NUMERIC, saved);
}

static void test_gc(void) {
    Counter cnt = {0, -1};
    sf_State *saved = S;
    sf_Value keep;
    uint32_t i, live;
    sf_GC *o;
    S = sf_newstate(count_alloc, &cnt);
    keep = list();
    for (i = 0; i < 20000; i++) {
        uint32_t base = S->ntemps;
        sf_Value g = push(push(list(), str("garbage")), sf_vnum(i));
        if (i % 100 == 0)
            push(keep, g);
        S->ntemps = base;                       /* the rest is garbage */
    }
    sf_collect(S);
    live = 0;
    for (o = S->objects; o != NULL; o = o->next)
        live++;
    CHECK(sf_aslist(keep)->len == 200);
    CHECK(live < 1000);                         /* 200 lists, their strings, the state's own */
    CHECK(sf_tonum(sf_aslist(sf_aslist(keep)->items[199])->items[1]) == 19900);
    CHECK_STR(sf_asstr(sf_aslist(sf_aslist(keep)->items[5])->items[0])->data, "garbage");
    CHECK(S->ncollect >= 1);
    S->ntemps = 0;
    sf_collect(S);
    live = 0;
    for (o = S->objects; o != NULL; o = o->next)
        live++;
    CHECK(live == 3);                           /* global, oom, s_tostr, and nothing else */
    CHECK(sf_memused(S) == cnt.live);
    sf_close(S);
    CHECK(cnt.live == 0);                       /* every byte given back */
    S = saved;
}

static void test_oom(void) {
    Counter cnt = {0, -1};
    sf_State *saved = S;
    sf_Jmp j;
    volatile int caught = 0;
    S = sf_newstate(count_alloc, &cnt);
    j.prev = NULL;
    S->jmp = &j;
    cnt.fail_after = 50;
    if (setjmp(j.b) == 0) {
        sf_Value l = list();
        uint32_t i;
        for (i = 0; i < 100000; i++)
            push(l, str("x"));
    } else {
        caught = 1;
        CHECK_STR(S->error->data, "not enough memory");
    }
    CHECK(caught);
    cnt.fail_after = -1;
    S->ntemps = 0;
    S->jmp = NULL;
    sf_collect(S);
    sf_close(S);
    CHECK(cnt.live == 0);
    S = saved;
}

int main(void) {
    Counter cnt = {0, -1};
    sf_Jmp j;
    S = sf_newstate(count_alloc, &cnt);
    j.prev = NULL;
    S->jmp = &j;
    if (setjmp(j.b) != 0) {
        printf("FAIL unexpected error: %s\n", S->error->data);
        return 1;
    }
    test_values();
    test_strings();
    S->ntemps = 0;
    test_lists();
    S->ntemps = 0;
    test_dicts();
    S->ntemps = 0;
    test_equal_tostr();
    S->ntemps = 0;
    test_classes();
    S->ntemps = 0;
    test_locale();
    S->ntemps = 0;
    CHECK(sf_memused(S) == cnt.live);
    S->jmp = NULL;
    sf_close(S);
    CHECK(cnt.live == 0);
    test_gc();
    test_charoffsets();
    test_oom();
    printf("런타임 시험%s: %d/%d 통과\n", SF_GC_STRESS ? " (모든 할당마다 GC)" : "", checks - failures, checks);
    return failures != 0;
}
