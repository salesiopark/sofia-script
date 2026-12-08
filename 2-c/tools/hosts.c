/* The test hosts of tools/sofia.c, written with the public API only (sofia.h): the reference's hosts
   ported, so tests/vm_diff.py can run the programs built for them in both implementations.

     console  input([prompt]) (언어명세 10.2; sofia/console.py)
     fake     a small game host: Group, Circle, Text, Timer, COLORS, screen and 60 frames of callbacks
              (0-AST-interpreter/fake_host.py, 예제2-14 and 언어명세 10장)
     native   add, greet, clampTo, load and the module physics (언어명세 10.1; spec_tests.py NativeHost)
     physics  the module physics with gravity and step (spec_tests.py ModuleHost)
     regress  asInt and nothing (regression_tests.py NativeHost)
     api      every kind of registration of sofia.h (tests/api_host.py)

   The fake host keeps numbers where the reference keeps any value (x, y, a timer's times): the example
   programs give numbers there. */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "hosts.h"

static const char *current = "none";

/* ---------------------------------------------------------------- console */

static void input(sf_Call *c) {
    /* the prompt without a newline, one line without its ending, nil at the end of input. The line is
       read into VM buffers (sf_buffer): an error on the way (no memory, not UTF-8) leaves nothing behind */
    sf_State *S = sf_state(c);
    size_t cap = 128, n = 0;
    char *buf = (char *)sf_buffer(c, cap);
    int ch, got = 0;
    if (!sf_isnil(c, 0))
        sf_write(S, sf_str(c, 0), sf_strlen(c, 0));
    fflush(stdout);
    while ((ch = getchar()) != EOF) {
        got = 1;
        if (ch == '\n')
            break;
        if (n == cap) {
            char *b;
            if (cap > SIZE_MAX / 2)
                sf_error(c, "input line is too long");
            b = (char *)sf_buffer(c, cap * 2);
            memcpy(b, buf, n);
            buf = b;
            cap *= 2;
        }
        buf[n++] = (char)ch;
    }
    if (!got) {
        sf_retnil(c);                           /* a nil value, not "no value" */
        return;
    }
    if (n > 0 && buf[n - 1] == '\r')
        n--;
    sf_retlstr(c, buf, n);                      /* 'host function 'input' returned invalid UTF-8' */
}

/* ---------------------------------------------------------------- fake: a game host */

#define FRAMES 60
#define TAP_AT 10
#define FRAME_MS (1000.0 / 60)

typedef struct Display {
    double x, y, radius;
    int text;                   /* a reference; 0: none (the data starts zero-filled) */
} Display;

typedef struct Timer {
    double ms, count, left;
    int fn;                     /* a reference */
} Timer;

typedef struct Refs {           /* references in creation order (the reference's Python lists) */
    int *r;
    int n, cap;
} Refs;

static Refs objects, timers;

static void keep(sf_Call *c, Refs *a) {
    int r = sf_ref(sf_state(c), sf_self(c));   /* (no memory in a host function: the error goes to Sofia) */
    if (r == 0)
        sf_error(c, "too many references");
    if (a->n == a->cap) {
        int cap = a->cap ? a->cap * 2 : 16;
        int *p = (int *)realloc(a->r, (size_t)cap * sizeof(int));
        if (p == NULL) {
            sf_unref(sf_state(c), r);
            sf_error(c, "not enough memory");
        }
        a->r = p;
        a->cap = cap;
    }
    a->r[a->n++] = r;
}

static void display_free(sf_State *S, void *data) {
    sf_unref(S, ((Display *)data)->text);      /* 0 (none): nothing */
}

static void timer_free(sf_State *S, void *data) {
    sf_unref(S, ((Timer *)data)->fn);
}

static void set_text(sf_Call *c, Display *d, sf_Value v) {
    sf_State *S = sf_state(c);
    int r = sf_ref(S, v);
    if (r == 0)
        sf_error(c, "too many references");
    sf_unref(S, d->text);
    d->text = r;
}

static void display_init(sf_Call *c) {
    /* o.native.update(x=0, y=0, children=[], text=None); host.objects.append(o) */
    Display *d = (Display *)sf_data(c);
    d->x = d->y = 0;
    sf_unref(sf_state(c), d->text);
    d->text = 0;
    keep(c, &objects);
}

static void circle_init(sf_Call *c) {
    display_init(c);
    ((Display *)sf_data(c))->radius = sf_nargs(c) > 0 ? sf_num(c, 0) : 10;
}

static void text_init(sf_Call *c) {
    display_init(c);
    if (sf_nargs(c) > 0)
        set_text(c, (Display *)sf_data(c), sf_arg(c, 0));
    else {
        sf_pushstr(sf_state(c), "");
        set_text(c, (Display *)sf_data(c), sf_at(sf_state(c), -1));
    }
}

static void set_xy(sf_Call *c) {
    Display *d = (Display *)sf_data(c);
    d->x = sf_num(c, 0);
    d->y = sf_num(c, 1);
    sf_ret(c, sf_self(c));
}

static void get_x(sf_Call *c) {
    sf_retnum(c, ((Display *)sf_data(c))->x);
}

static void get_y(sf_Call *c) {
    sf_retnum(c, ((Display *)sf_data(c))->y);
}

static void set_y(sf_Call *c) {
    ((Display *)sf_data(c))->y = sf_num(c, 0);
    sf_ret(c, sf_self(c));
}

static void add_to(sf_Call *c) {
    sf_ret(c, sf_self(c));                      /* (the group's children are not looked at) */
}

static void set_string(sf_Call *c) {
    set_text(c, (Display *)sf_data(c), sf_arg(c, 0));
    sf_ret(c, sf_self(c));
}

static void timer_init(sf_Call *c) {
    Timer *t = (Timer *)sf_data(c);
    double ms = sf_num(c, 0);                   /* what can fail first: an error after sf_ref would leave */
    double count = sf_nargs(c) > 2 ? sf_num(c, 2) : 1;      /* the reference taken for good */
    int r = sf_ref(sf_state(c), sf_arg(c, 1));
    if (r == 0)
        sf_error(c, "too many references");
    t->ms = ms;
    sf_unref(sf_state(c), t->fn);
    t->fn = r;
    t->count = count;
    t->left = t->ms;
    keep(c, &timers);
}

static void timer_cancel(sf_Call *c) {
    ((Timer *)sf_data(c))->count = 0;
}

static const sf_Reg group_m[] = {
    SF_FUNC("init", display_init, NULL), SF_FUNC("setXY", set_xy, NULL), SF_FUNC("getX", get_x, NULL),
    SF_FUNC("getY", get_y, NULL), SF_FUNC("setY", set_y, NULL), SF_FUNC("addTo", add_to, NULL), SF_END};
static const sf_Reg circle_m[] = {
    SF_FUNC("init", circle_init, NULL), SF_FUNC("setXY", set_xy, NULL), SF_FUNC("getX", get_x, NULL),
    SF_FUNC("getY", get_y, NULL), SF_FUNC("setY", set_y, NULL), SF_FUNC("addTo", add_to, NULL), SF_END};
static const sf_Reg text_m[] = {
    SF_FUNC("init", text_init, NULL), SF_FUNC("setXY", set_xy, NULL), SF_FUNC("getX", get_x, NULL),
    SF_FUNC("getY", get_y, NULL), SF_FUNC("setY", set_y, NULL), SF_FUNC("addTo", add_to, NULL),
    SF_FUNC("setString", set_string, NULL), SF_END};
static const sf_Reg timer_m[] = {
    SF_FUNC("init", timer_init, NULL), SF_FUNC("cancel", timer_cancel, NULL), SF_END};
static const sf_ClassReg fake_classes[] = {
    {"Group", NULL, NULL, group_m, sizeof(Display), display_free},
    {"Circle", NULL, NULL, circle_m, sizeof(Display), display_free},
    {"Text", NULL, NULL, text_m, sizeof(Display), display_free},
    {"Timer", NULL, NULL, timer_m, sizeof(Timer), timer_free}};
static const sf_Reg colors[] = {
    SF_STR("yellow", "#ffff00"), SF_STR("skyBlue", "#87ceeb"), SF_STR("red", "#ff0000"), SF_END};
static const sf_Reg screen[] = {
    SF_NUM("centerX", 540), SF_NUM("centerY", 960), SF_NUM("endX", 1080), SF_NUM("endY", 1920), SF_END};

static int snapshot(sf_State *S, const Refs *a) {
    /* the list as it is now (Python's list(self.objects)), on the stack */
    int k;
    for (k = 0; k < a->n; k++)
        if (sf_push(S, sf_getref(S, a->r[k])) != SF_OK)
            return SF_ERROR;
    return SF_OK;
}

static void drop_first(sf_State *S, Refs *a, sf_Value o) {
    /* self.objects.remove(o) */
    int k;
    for (k = 0; k < a->n; k++)
        if (sf_getref(S, a->r[k]) == o) {
            sf_unref(S, a->r[k]);
            memmove(&a->r[k], &a->r[k + 1], (size_t)(a->n - k - 1) * sizeof(int));
            a->n--;
            return;
        }
}

static int fake_run(sf_State *S) {
    int base = sf_gettop(S), frame, k, n;
    for (frame = 0; frame < FRAMES; frame++) {
        sf_settop(S, base);
        if (sf_pushdict(S) || sf_pushnum(S, FRAME_MS / 1000) || sf_setkey(S, "dt"))
            return SF_ERROR;
        n = objects.n;                          /* update(e) on every object; true: remove it */
        if (snapshot(S, &objects))
            return SF_ERROR;
        for (k = 0; k < n; k++) {
            sf_Value o = sf_at(S, base + 1 + k);
            if (sf_member(S, o, "update") != SF_MSOFIA)
                continue;
            if (sf_push(S, o) || sf_push(S, sf_at(S, base)) || sf_pcallmethod(S, "update", 1))
                return SF_ERROR;
            if (sf_istrue(sf_at(S, -1)))
                drop_first(S, &objects, o);
            sf_settop(S, base + 1 + n);
        }
        sf_settop(S, base);
        if (frame == TAP_AT) {                  /* one tap: onTap({x = 0, y = 0}) */
            n = objects.n;
            if (snapshot(S, &objects))
                return SF_ERROR;
            for (k = 0; k < n; k++) {
                sf_Value o = sf_at(S, base + k);
                if (sf_member(S, o, "onTap") != SF_MSOFIA)
                    continue;
                if (sf_push(S, o) || sf_pushdict(S) || sf_pushnum(S, 0) || sf_setkey(S, "x") || sf_pushnum(S, 0)
                    || sf_setkey(S, "y") || sf_pcallmethod(S, "onTap", 1))
                    return SF_ERROR;
                sf_settop(S, base + n);
            }
            sf_settop(S, base);
        }
        n = timers.n;                           /* timers: count down, call fn */
        if (snapshot(S, &timers))
            return SF_ERROR;
        for (k = 0; k < n; k++) {
            Timer *t = (Timer *)sf_objdata(sf_at(S, base + k));
            if (t->count <= 0)
                continue;
            t->left -= FRAME_MS;
            if (t->left <= 0) {
                t->left += t->ms;
                if (t->count != INFINITY)
                    t->count -= 1;
                if (sf_push(S, sf_getref(S, t->fn)) || sf_pcall(S, 0))
                    return SF_ERROR;
                sf_settop(S, base + n);
            }
        }
        sf_settop(S, base);
    }
    return SF_OK;
}

static void fake_log(sf_State *S, sf_Write w, void *ud) {
    int k;
    char line[64];
    for (k = 0; k < objects.n; k++) {
        Display *d = (Display *)sf_objdata(sf_getref(S, objects.r[k]));
        size_t len;
        const char *s;
        if (d == NULL || !d->text)
            continue;
        s = sf_tostring(sf_getref(S, d->text), &len);
        if (s == NULL)
            continue;                           /* text None (or not a str: the example programs give strs) */
        w(ud, "text: ", 6);
        w(ud, s, len);
        w(ud, "\n", 1);
    }
    snprintf(line, sizeof line, "objects: %d\n", objects.n);
    w(ud, line, strlen(line));
}

/* ---------------------------------------------------------------- native, physics, regress */

static void add(sf_Call *c) {
    sf_retnum(c, sf_num(c, 0) + sf_num(c, 1));
}

static void greet(sf_Call *c) {
    /* ' '.join([f'Hello, {name}!'] * (times or 1)) */
    int64_t times = sf_isnil(c, 1) ? 1 : sf_int(c, 1), k;
    size_t len = sf_strlen(c, 0), piece = 8 + len, total, w = 0;
    char *buf;
    if (times == 0)
        times = 1;
    if (times < 0)
        times = 0;
    if (times > 100000 || (times > 0 && piece > (SIZE_MAX - 1) / (size_t)times - 1))
        sf_error(c, "greet: too many times");
    total = times > 0 ? (size_t)times * piece + (size_t)times - 1 : 0;
    buf = (char *)sf_buffer(c, total + 1);
    for (k = 0; k < times; k++) {
        if (k > 0)
            buf[w++] = ' ';
        memcpy(buf + w, "Hello, ", 7);
        memcpy(buf + w + 7, sf_str(c, 0), len);
        buf[w + 7 + len] = '!';
        w += piece;
    }
    sf_retlstr(c, buf, total);
}

static void clamp_to(sf_Call *c) {
    double x = sf_num(c, 0), lo = sf_num(c, 1), hi = sf_num(c, 2), m;
    if (lo > hi)
        sf_argerror(c, 2, "must be %g or more", lo);
    m = lo > x ? lo : x;                        /* min(max(x, lo), hi) as Python picks */
    sf_retnum(c, hi < m ? hi : m);
}

static void load(sf_Call *c) {
    sf_error(c, "cannot open '%s'", sf_str(c, 0));
}

static void fall(sf_Call *c) {
    double t = sf_num(c, 0);
    sf_retnum(c, 0.5 * 9.8 * t * t);
}

static void step(sf_Call *c) {
    (void)c;                                    /* nothing back: no value */
}

static void as_int(sf_Call *c) {
    sf_retnum(c, (double)sf_int(c, 0));
}

static void nothing(sf_Call *c) {
    (void)c;
}

static const sf_Reg native_funcs[] = {
    SF_FN(add, "nn"), SF_FN(greet, "s|i"), SF_FUNC("clampTo", clamp_to, "nnn"), SF_FN(load, "s"), SF_END};
static const sf_Reg native_physics[] = {SF_NUM("gravity", 9.8), SF_FN(fall, "n"), SF_END};
static const sf_Reg module_physics[] = {SF_NUM("gravity", 9.8), SF_FUNC("step", step, NULL), SF_END};
static const sf_Reg regress_funcs[] = {SF_FUNC("asInt", as_int, "i"), SF_FN(nothing, ""), SF_END};

/* ---------------------------------------------------------------- api: every kind of registration
   (tests/api_host.py is the reference's; numbers are written with %.14g: the program gives whole ones) */

typedef struct V2 {
    double x, y;
} V2;

typedef struct V3 {
    V2 v;                       /* the parent's data first */
    double z;
} V3;

static void twice(sf_Call *c) {
    sf_retnum(c, sf_num(c, 0) * 2);
}

static void pick(sf_Call *c) {
    sf_ret(c, sf_isnil(c, 1) ? sf_arg(c, 0) : sf_arg(c, 1));
}

static void count_args(sf_Call *c) {
    sf_retnum(c, sf_nargs(c));
}

static void kind(sf_Call *c) {
    static const char *const names[] = {"nil", "bool", "num", "str", "list", "dict", "func", "class", "obj"};
    sf_retstr(c, names[sf_type(sf_arg(c, 0))]);
}

static void none(sf_Call *c) {
    (void)c;
}

static void bad(sf_Call *c) {
    sf_retlstr(c, "\xED\xA0\x80", 3);           /* a lone surrogate's bytes: not UTF-8 */
}

static void raw(sf_Call *c) {
    sf_retnum(c, sf_nargs(c));                  /* unchecked: any arguments */
}

static void hello(sf_Call *c) {
    size_t n = sf_strlen(c, 0);
    char *b = (char *)sf_buffer(c, 6 + n);
    memcpy(b, "hello ", 6);
    memcpy(b + 6, sf_str(c, 0), n);
    sf_retlstr(c, b, 6 + n);
}

static void probe(sf_Call *c) {
    /* the host's stack starts empty whatever the caller's registers: {top = 0}, made at position 0 */
    sf_State *S = sf_state(c);
    int top = sf_gettop(S);
    sf_pushdict(S);
    sf_pushnum(S, top);
    sf_setkey(S, "top");
    sf_ret(c, sf_at(S, 0));
}

static void keepbuf(sf_Call *c) {
    /* sf_buffer is not on the host's stack: cutting the stack to 0 and allocating after it keep it */
    sf_State *S = sf_state(c);
    size_t n = sf_strlen(c, 0);
    char *b = (char *)sf_buffer(c, n);
    if (n > 0)
        memcpy(b, sf_str(c, 0), n);
    sf_pushstr(S, "x");
    sf_pushlist(S);
    sf_settop(S, 0);
    sf_pushstr(S, "y");
    sf_pushdict(S);
    sf_pushstr(S, "z");
    sf_retlstr(c, b, n);
}

static void call_fn(sf_Call *c) {
    /* f() by sf_pcall: an error comes back as 'callback failed: MSG'; a damaged file's error and the step
       budget do not come back (sofia.h), as in the reference, where they are no SofiaError */
    sf_State *S = sf_state(c);
    sf_push(S, sf_arg(c, 0));
    if (sf_pcall(S, 0) != SF_OK)
        sf_error(c, "callback failed: %s", sf_tostring(sf_at(S, -1), NULL));
    sf_ret(c, sf_at(S, -1));
}

static void listsum(sf_Call *c) {
    /* sf_listlen, sf_listget: the numbers of a list, one level of lists inside it too; other items count 0 */
    sf_Value l = sf_arg(c, 0);
    size_t k, j;
    double sum = 0;
    for (k = 0; k < sf_listlen(l); k++) {
        sf_Value v = sf_listget(l, k);
        if (sf_type(v) == SF_TYPE_NUM)
            sum += sf_tonumber(v);
        for (j = 0; j < sf_listlen(v); j++)
            sum += sf_tonumber(sf_listget(v, j));
    }
    sf_retnum(c, sum + (double)sf_listlen(sf_number(1)) + sf_tonumber(sf_listget(l, sf_listlen(l))));
}

static void misuse(sf_Call *c) {
    /* what a host function may not do is SF_EBAD and changes nothing (sofia.h); references after a double
       sf_unref stay apart */
    sf_State *S = sf_state(c);
    const char *bad = NULL;
    if (sf_gettop(S) != 0)
        bad = "the stack is not empty at the start";
    else if (sf_func(S, "late", none, "") != SF_EBAD)
        bad = "sf_func in a host function";
    else if (sf_runbytecode(S, "", 0) != SF_EBAD)
        bad = "sf_runbytecode in a host function";
    else if (sf_settop(S, -1) != SF_EBAD || sf_pcall(S, 0) != SF_EBAD || sf_pushstr(S, NULL) != SF_EBAD
             || sf_gettop(S) != 0)
        bad = "a bad call that is not SF_EBAD or changed the stack";
    else {
        int r = sf_ref(S, sf_number(7)), a, b2;
        sf_unref(S, r);
        sf_unref(S, r);
        a = sf_ref(S, sf_number(1));
        b2 = sf_ref(S, sf_number(2));
        if (r < 1 || a < 1 || b2 < 1 || a == b2 || sf_tonumber(sf_getref(S, a)) != 1)
            bad = "references after a double sf_unref";
        sf_unref(S, a);
        sf_unref(S, b2);
        if (sf_type(sf_getref(S, a)) != SF_TYPE_NIL || sf_type(sf_getref(S, 0)) != SF_TYPE_NIL)
            bad = "a freed reference is not nil";
    }
    sf_retstr(c, bad != NULL ? bad : "ok");
}

static void dist(sf_Call *c) {
    double a = sf_num(c, 0), b = sf_num(c, 1), x = sf_num(c, 2), y = sf_num(c, 3);
    sf_retnum(c, sqrt((x - a) * (x - a) + (y - b) * (y - b)));
}

static void vec_init(sf_Call *c) {
    V2 *v = (V2 *)sf_data(c);
    v->x = sf_num(c, 0);
    v->y = sf_num(c, 1);
}

static void vec_len(sf_Call *c) {
    V2 *v = (V2 *)sf_data(c);
    sf_retnum(c, sqrt(v->x * v->x + v->y * v->y));
}

static void vec_scale(sf_Call *c) {
    V2 *v = (V2 *)sf_data(c);
    double k = sf_num(c, 0);
    if (k < 0)
        sf_argerror(c, 0, "must be 0 or more");
    v->x *= k;
    v->y *= k;
    sf_ret(c, sf_self(c));
}

static void vec_str(sf_Call *c) {
    V2 *v = (V2 *)sf_data(c);
    char s[80];
    snprintf(s, sizeof s, "Vec(%.14g, %.14g)", v->x, v->y);
    sf_retstr(c, s);
}

static void vec3_init(sf_Call *c) {
    V3 *v = (V3 *)sf_data(c);
    v->v.x = sf_num(c, 0);
    v->v.y = sf_num(c, 1);
    v->z = sf_num(c, 2);
}

static void vec3_len(sf_Call *c) {
    V3 *v = (V3 *)sf_data(c);
    sf_retnum(c, sqrt(v->v.x * v->v.x + v->v.y * v->v.y + v->z * v->z));
}

static void vec3_z(sf_Call *c) {
    sf_retnum(c, ((V3 *)sf_data(c))->z);
}

static const sf_Reg api_names[] = {
    SF_NUM("LIMIT", 10), SF_STR("NAME", "api"), SF_BOOL("READY", 1), SF_FN(twice, "n"), SF_FN(pick, "s|s"),
    SF_FUNC("count", count_args, "*"), SF_FN(kind, "a"), SF_FN(none, ""), SF_FN(bad, ""), SF_FN(raw, NULL),
    SF_FN(probe, ""), SF_FN(keepbuf, "s"), SF_FUNC("call", call_fn, "f"), SF_FN(misuse, ""), SF_FN(listsum, "l"), SF_END};
static const sf_Reg api_t[] = {SF_NUM("VERSION", 2), SF_FN(hello, "s"), SF_END};
static const sf_Reg api_geo[] = {SF_NUM("ORIGIN", 0), SF_FN(dist, "nnnn"), SF_END};
static const char *const vec_fields[] = {"tag", NULL};
static const char *const vec3_fields[] = {"label", NULL};
static const sf_Reg vec_m[] = {
    SF_FUNC("init", vec_init, "nn"), SF_FUNC("len", vec_len, ""), SF_FUNC("scale", vec_scale, "n"),
    SF_FUNC("toStr", vec_str, ""), SF_END};
static const sf_Reg vec3_m[] = {
    SF_FUNC("init", vec3_init, "nnn"), SF_FUNC("len", vec3_len, ""), SF_FUNC("z", vec3_z, ""), SF_END};
static const sf_ClassReg api_classes[] = {
    {"Vec", NULL, vec_fields, vec_m, sizeof(V2), NULL},
    {"Vec3", "Vec", vec3_fields, vec3_m, sizeof(V3), NULL}};

static void pt_sum(sf_Call *c) {
    V2 *v = (V2 *)sf_data(c);
    sf_retnum(c, v->x + v->y);
}

static void pt3_twice(sf_Call *c) {
    V2 *v = (V2 *)sf_data(c);
    sf_retnum(c, 2 * (v->x + v->y));
}

/* classes in the host module geo (sf_moduleclass): one under a pre-declared class, one under a module's */
static const char *const pt_fields[] = {"name", NULL};
static const sf_Reg pt_m[] = {SF_FUNC("sum", pt_sum, ""), SF_END};
static const sf_Reg pt3_m[] = {SF_FUNC("twice", pt3_twice, ""), SF_END};
static const sf_ClassReg api_modclasses[] = {
    {"Pt", "Vec", pt_fields, pt_m, 0, NULL},
    {"Pt3", "geo.Pt", NULL, pt3_m, 0, NULL}};

/* ---------------------------------------------------------------- the interface */

int host_steps(const char *name) {
    /* how many registration calls host `name` makes (-1: no such host) */
    static const char *const names[] = {"none", "console", "fake", "native", "physics", "regress", "api"};
    static const int steps[] = {0, 1, 6, 2, 1, 1, 7};
    int k;
    for (k = 0; k < 7; k++)
        if (strcmp(name, names[k]) == 0)
            return steps[k];
    return -1;
}

int host_step(sf_State *S, const char *name, int k) {
    /* registration call k of host `name`: SF_OK or its code */
    current = name;
    if (strcmp(name, "console") == 0)
        return sf_func(S, "input", input, "|s");
    if (strcmp(name, "fake") == 0)
        return k < 4 ? sf_class(S, &fake_classes[k]) : k == 4 ? sf_table(S, "COLORS", colors)
                                                              : sf_table(S, "screen", screen);
    if (strcmp(name, "native") == 0)
        return k == 0 ? sf_regs(S, native_funcs) : sf_module(S, "physics", native_physics);
    if (strcmp(name, "physics") == 0)
        return sf_module(S, "physics", module_physics);
    if (strcmp(name, "regress") == 0)
        return sf_regs(S, regress_funcs);
    if (strcmp(name, "api") == 0)
        return k == 0 ? sf_regs(S, api_names) : k == 1 ? sf_table(S, "T", api_t)
             : k == 2 ? sf_module(S, "geo", api_geo) : k < 5 ? sf_class(S, &api_classes[k - 3])
             : sf_moduleclass(S, "geo", &api_modclasses[k - 5]);
    return SF_EBAD;
}

int host_setup(sf_State *S, const char *name) {
    int n = host_steps(name), k, rc = SF_OK;
    if (n < 0)
        return -1;
    current = name;
    for (k = 0; k < n && rc == SF_OK; k++)
        rc = host_step(S, name, k);
    return rc;
}

int host_run(sf_State *S, const char **msg, size_t *len) {
    int base = sf_gettop(S), rc;
    if (strcmp(current, "fake") != 0)
        return SF_OK;
    rc = fake_run(S);
    if (rc != SF_OK)                            /* a callback's error or no memory: the last SF_ERROR's message */
        *msg = sf_errormsg(S, len);
    sf_settop(S, base);                         /* (taking values off allocates nothing: msg stays good) */
    return rc;
}

void host_log(sf_State *S, sf_Write w, void *ud) {
    if (strcmp(current, "fake") == 0)
        fake_log(S, w, ud);
}

static void drop_all(sf_State *S, Refs *a) {
    int k;
    for (k = 0; k < a->n; k++)
        sf_unref(S, a->r[k]);
    free(a->r);
    memset(a, 0, sizeof *a);
}

void host_end(sf_State *S) {
    drop_all(S, &objects);
    drop_all(S, &timers);
}
