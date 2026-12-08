/* 7.2: reading and verifying .sfc files, and host registration, when memory runs out at every point.

    test_load [--step N] FILE...

   Loading. For each file: one load with plenty of memory gives the result (ok, or the reader's message,
   compared by length and every byte) and the number of allocations it makes. Then, for every k below
   that number (every N-th with --step): a new state whose allocator fails from the k-th allocation on
   loads the file. The result must be the same or 'not enough memory'. Then, on the same state with
   memory back, the file is loaded again and must give the first result exactly: an error leaves the
   state usable. Closing the state must give back every byte.

   Registration (sf_openlibs, sf_regfunc). Memory runs out at every allocation; the same registrations
   are then done again on the same state, and the names and the host API hash must be those of a state
   that never failed. Also: the hash does not depend on the order, signatures are checked
   (native.py parse_sig), a standard name cannot be taken even before sf_openlibs.

   The host API (7.4, sofia.h, the test hosts of tools/hosts.c). Every registration call of every test
   host with memory out at each of its allocations, then the same call again: the host API hash and the
   list file are those of a state that never failed. --hosted HOST FILE: a program built for a test host
   runs with memory out at every allocation after the host registered (the fake host's frames too): the
   same result or 'not enough memory', and every byte back.

   The allocator keeps every live block with its size and checks the size it is given back with. */
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>

#include "../src/sf_core.h"
#include "../tools/hosts.h"

static int failures;
static long checks;

#define CHECK(cond, ...)                                                                \
    do {                                                                                \
        checks++;                                                                       \
        if (!(cond)) {                                                                  \
            failures++;                                                                 \
            printf("FAIL line %d: ", __LINE__);                                         \
            printf(__VA_ARGS__);                                                        \
            putchar('\n');                                                              \
        }                                                                               \
    } while (0)

/* ---------------------------------------------------------------- the allocator */

typedef struct Block {
    void *p;
    size_t size;
} Block;

typedef struct {
    size_t live;
    long fail_after;            /* < 0: never */
    long calls;
    long badsizes;              /* blocks given back or grown with the wrong old size */
    Block *blocks;              /* open addressing on the pointer */
    size_t nblocks, cap;
} Counter;

static size_t slot_of(Counter *c, void *p) {
    size_t i = ((uintptr_t)p >> 4) * 2654435761u & (c->cap - 1);
    while (c->blocks[i].p != NULL && c->blocks[i].p != p)
        i = (i + 1) & (c->cap - 1);
    return i;
}

static void block_put(Counter *c, void *p, size_t size) {
    size_t i;
    if ((c->nblocks + 1) * 2 > c->cap) {        /* grow: rehash */
        Block *old = c->blocks;
        size_t oldcap = c->cap, k;
        c->cap = c->cap ? c->cap * 2 : 1024;
        c->blocks = (Block *)calloc(c->cap, sizeof(Block));
        if (c->blocks == NULL)
            abort();
        for (k = 0; k < oldcap; k++)
            if (old[k].p != NULL)
                c->blocks[slot_of(c, old[k].p)] = old[k];
        free(old);
    }
    i = slot_of(c, p);
    if (c->blocks[i].p == NULL)
        c->nblocks++;
    c->blocks[i].p = p;
    c->blocks[i].size = size;
}

static void block_take(Counter *c, void *p, size_t size) {
    size_t i, j;
    if (c->cap == 0) {
        c->badsizes++;
        return;
    }
    i = slot_of(c, p);
    if (c->blocks[i].p == NULL || c->blocks[i].size != size) {
        c->badsizes++;
        if (c->blocks[i].p == NULL)
            return;
    }
    c->blocks[i].p = NULL;                      /* remove, then put back the run after it */
    c->nblocks--;
    for (j = (i + 1) & (c->cap - 1); c->blocks[j].p != NULL; j = (j + 1) & (c->cap - 1)) {
        Block b = c->blocks[j];
        c->blocks[j].p = NULL;
        c->blocks[slot_of(c, b.p)] = b;
    }
}

static void *count_alloc(void *ud, void *ptr, size_t oldsize, size_t newsize) {
    Counter *c = (Counter *)ud;
    void *q;
    if (newsize == 0) {
        if (ptr != NULL)
            block_take(c, ptr, oldsize);
        c->live -= oldsize;
        free(ptr);
        return NULL;
    }
    c->calls++;
    if (c->fail_after == 0)
        return NULL;
    if (c->fail_after > 0)
        c->fail_after--;
    if (ptr != NULL)
        block_take(c, ptr, oldsize);            /* before realloc: afterwards ptr may not be looked at */
    q = realloc(ptr, newsize);
    if (q != NULL) {
        block_put(c, q, newsize);
        c->live += newsize - oldsize;
    } else if (ptr != NULL)
        block_put(c, ptr, oldsize);             /* realloc failed: the old block is still there */
    return q;
}

static sf_State *open_state(Counter *c) {
    memset(c, 0, sizeof *c);
    c->fail_after = -1;
    return sf_newstate(count_alloc, c);
}

static void close_state(sf_State *S, Counter *c, const char *what) {
    c->fail_after = -1;
    sf_close(S);
    CHECK(c->live == 0, "%s: %lu bytes not given back", what, (unsigned long)c->live);
    CHECK(c->badsizes == 0, "%s: %ld blocks given back with a wrong size", what, c->badsizes);
    free(c->blocks);
    c->blocks = NULL;
}

/* ---------------------------------------------------------------- results */

typedef struct Result {         /* 0 ok, or 1 and the whole message */
    int rc;
    char *msg;
    size_t len;
} Result;

static void result_set(Result *r, int rc, const sf_Str *msg) {
    r->rc = rc;
    r->len = rc ? msg->len : 0;
    r->msg = (char *)malloc(r->len + 1);
    if (r->msg == NULL)
        abort();
    if (rc)
        memcpy(r->msg, msg->data, r->len);
    r->msg[r->len] = 0;
}

static int result_eq(const Result *a, const Result *b) {
    return a->rc == b->rc && a->len == b->len && memcmp(a->msg, b->msg, a->len) == 0;
}

static int is_oom(const Result *r) {
    return r->rc == 1 && r->len == 17 && memcmp(r->msg, "not enough memory", 17) == 0;
}

/* ---------------------------------------------------------------- loading */

typedef struct Job {
    const char *data;
    size_t size;
} Job;

static void job_load(sf_State *S, void *ud) {
    Job *j = (Job *)ud;
    sf_load(S, j->data, j->size);
}

static void load(sf_State *S, Job *job, Result *out) {
    int rc = sf_protect(S, job_load, job);
    result_set(out, rc, S->error);
}

static char *readfile(const char *path, size_t *size);

/* running (7.3): the program's output is kept in a C buffer (not the state's memory) */
typedef struct Out {
    char *p;
    size_t n, cap;
} Out;

static void out_write(void *ud, const char *s, size_t n) {
    Out *o = (Out *)ud;
    if (o == NULL)
        return;
    if (o->n + n > o->cap) {
        size_t cap = o->cap ? o->cap : 256;
        while (cap < o->n + n)
            cap *= 2;
        o->p = (char *)realloc(o->p, cap);
        if (o->p == NULL)
            abort();
        o->cap = cap;
    }
    memcpy(o->p + o->n, s, n);
    o->n += n;
}

static int out_eq(const Out *a, const Out *b) {
    return a->n == b->n && (a->n == 0 || memcmp(a->p, b->p, a->n) == 0);
}

static void job_run(sf_State *S, void *ud) {
    Job *j = (Job *)ud;
    sf_Program *pr = sf_load(S, j->data, j->size);
    sf_pushobj(S, pr);
    sf_run(S, pr);
}

static void run(sf_State *S, Job *job, Result *out, Out *o) {
    int rc;
    S->write = out_write;
    S->write_ud = o;
    rc = sf_protect(S, job_run, job);
    result_set(out, rc, S->error);
    if (rc)
        sf_vmreset(S);
}

static int vm_clean(sf_State *S) {          /* after an error reached the top: nothing left over */
    return S->nframes == 0 && S->nrecords == 0 && S->openups == NULL && S->depth == 0 && S->ccalls == 0
        && S->stacktop == 0 && S->ntemps == 0 && S->nogc == 0 && S->errfatal == 0 && S->apibase == 0;
}

static long run_file(const char *path, long step) {
    /* memory out at every allocation while the program runs: the same result or 'not enough memory',
       the VM unwound, every byte back */
    Job job;
    Counter c;
    sf_State *S;
    Result want, got, again;
    Out wout = {NULL, 0, 0}, aout;
    long total, k, runs = 0;
    char *data = readfile(path, &job.size);
    if (data == NULL)
        return 0;
    job.data = data;
    S = open_state(&c);
    c.calls = 0;
    run(S, &job, &want, &wout);
    total = c.calls;
    close_state(S, &c, path);
    for (k = 0; k < total; k += step) {
        S = open_state(&c);
        c.fail_after = k;
        run(S, &job, &got, NULL);
        CHECK(is_oom(&got) || result_eq(&got, &want), "run %s, memory out after %ld: got %d '%s', want %d '%s'",
              path, k, got.rc, got.msg, want.rc, want.msg);
        CHECK(!got.rc || vm_clean(S), "run %s, memory out after %ld: the VM not unwound", path, k);
        c.fail_after = -1;                      /* the same state again, with memory back */
        aout.p = NULL;
        aout.n = aout.cap = 0;
        run(S, &job, &again, &aout);
        CHECK(result_eq(&again, &want) && out_eq(&aout, &wout), "run %s again after memory out at %ld: got %d '%s'",
              path, k, again.rc, again.msg);
        close_state(S, &c, path);
        free(got.msg);
        free(again.msg);
        free(aout.p);
        runs++;
        if (failures > 20)
            break;
    }
    free(want.msg);
    free(wout.p);
    free(data);
    return runs;
}

static char *readfile(const char *path, size_t *size) {
    FILE *f = fopen(path, "rb");
    long n;
    char *buf;
    if (f == NULL)
        return NULL;
    fseek(f, 0, SEEK_END);
    n = ftell(f);
    fseek(f, 0, SEEK_SET);
    buf = (char *)malloc((size_t)n + 1);
    if (buf != NULL && fread(buf, 1, (size_t)n, f) != (size_t)n) {
        free(buf);
        buf = NULL;
    }
    fclose(f);
    *size = (size_t)n;
    return buf;
}

static long test_file(const char *path, long step) {
    Job job;
    Counter c;
    sf_State *S;
    Result want, got, again;
    long total, k, runs = 0;
    char *data = readfile(path, &job.size);
    if (data == NULL) {
        CHECK(0, "cannot read %s", path);
        return 0;
    }
    job.data = data;
    S = open_state(&c);
    c.calls = 0;
    load(S, &job, &want);
    total = c.calls;
    close_state(S, &c, path);
    for (k = 0; k < total; k += step) {
        S = open_state(&c);
        c.fail_after = k;
        load(S, &job, &got);
        CHECK(is_oom(&got) || result_eq(&got, &want), "%s, memory out after %ld: got %d '%s', want %d '%s'",
              path, k, got.rc, got.msg, want.rc, want.msg);
        c.fail_after = -1;                      /* the same state again, with memory back */
        load(S, &job, &again);
        CHECK(result_eq(&again, &want), "%s, again after memory out at %ld: got %d '%s', want %d '%s'",
              path, k, again.rc, again.msg, want.rc, want.msg);
        close_state(S, &c, path);
        free(got.msg);
        free(again.msg);
        runs++;
        if (failures > 20)
            break;
    }
    free(want.msg);
    free(data);
    return runs;
}

/* ---------------------------------------------------------------- registration */

static const char *const FUNCS[][2] = {{"add", "nn"}, {"greet", "s|i"}, {"input", "|s"}};
#define NFUNCS 3

typedef struct Reg {
    int order;                  /* 0 as listed, 1 reversed */
    int rcs[NFUNCS];
} Reg;

static void reg_all(sf_State *S, void *ud) {
    Reg *r = (Reg *)ud;
    int i;
    sf_openlibs(S);
    for (i = 0; i < NFUNCS; i++) {
        int k = r->order ? NFUNCS - 1 - i : i;
        r->rcs[k] = sf_regfunc(S, FUNCS[k][0], NULL, FUNCS[k][1]);
    }
}

static uint32_t hash_of(sf_State *S) {
    return sf_hostapihash(S);       /* no allocation fails here: the tests call it with memory back */
}

static int names_ok(sf_State *S) {  /* every name registered once, with its own signature */
    int i;
    for (i = 0; i < NFUNCS; i++) {
        sf_Str *n = sf_newcstr(S, FUNCS[i][0]);
        sf_Value *v = sf_dictget(S->builtins, n);
        sf_Native *f;
        if (v == NULL || !sf_isfunc(*v))
            return 0;
        f = (sf_Native *)sf_ptr(*v);
        if (f->sig == NULL || strcmp(f->sig->data, FUNCS[i][1]) != 0)
            return 0;
    }
    return S->hostapi->len == NFUNCS;
}

typedef struct Sig {
    const char *sig;
    int rc;
} Sig;

static void test_registration(void) {
    static const Sig sigs[] = {{"", 0}, {"nn", 0}, {"|s", 0}, {"n*", 0}, {"n|s*", 0}, {"|*", 0},
                               {"q", -2}, {"n||s", -2}, {"*n", -2}, {"n*n", -2}, {"**", -2}, {"N", -2}};
    Counter c;
    sf_State *S;
    Reg reg;
    uint32_t want;
    long total, k;
    int i;

    /* the reference: no failure */
    S = open_state(&c);
    memset(&reg, 0, sizeof reg);
    c.calls = 0;
    CHECK(sf_protect(S, reg_all, &reg) == 0, "registration failed");
    total = c.calls;
    want = hash_of(S);
    CHECK(names_ok(S), "names after registration");
    close_state(S, &c, "registration");

    /* the order does not matter */
    S = open_state(&c);
    memset(&reg, 0, sizeof reg);
    reg.order = 1;
    CHECK(sf_protect(S, reg_all, &reg) == 0, "registration in reverse failed");
    CHECK(hash_of(S) == want, "hash depends on the order: %08x / %08x", (unsigned)hash_of(S), (unsigned)want);
    close_state(S, &c, "reverse");

    /* memory out at every allocation, then the same registrations again on the same state */
    for (k = 0; k < total; k++) {
        int err;
        S = open_state(&c);
        memset(&reg, 0, sizeof reg);
        c.fail_after = k;
        err = sf_protect(S, reg_all, &reg);
        CHECK(err == 0 || strcmp(S->error->data, "not enough memory") == 0, "registration, memory out at %ld: %s",
              k, S->error->data);
        c.fail_after = -1;
        memset(&reg, 0, sizeof reg);
        CHECK(sf_protect(S, reg_all, &reg) == 0, "registration again after memory out at %ld", k);
        for (i = 0; i < NFUNCS; i++)            /* in already, or in now; never half in */
            CHECK(reg.rcs[i] == 0 || reg.rcs[i] == -1, "registration again: %s gave %d", FUNCS[i][0], reg.rcs[i]);
        CHECK(hash_of(S) == want, "hash after memory out at %ld: %08x, want %08x", k, (unsigned)hash_of(S),
              (unsigned)want);
        CHECK(names_ok(S), "names after memory out at %ld", k);
        close_state(S, &c, "registration retry");
        if (failures > 20)
            return;
    }

    /* signatures, and the standard names are taken before sf_openlibs is called */
    S = open_state(&c);
    for (i = 0; i < (int)(sizeof sigs / sizeof sigs[0]); i++) {
        char name[16];
        int rc;
        snprintf(name, sizeof name, "f%d", i);
        rc = sf_regfunc(S, name, NULL, sigs[i].sig);
        CHECK(rc == sigs[i].rc, "signature '%s': %d, want %d", sigs[i].sig, rc, sigs[i].rc);
    }
    CHECK(sf_regfunc(S, "print", NULL, "n") == -1, "print taken");
    CHECK(sf_regfunc(S, "math", NULL, "n") == -1, "math taken");
    CHECK(sf_regfunc(S, "json", NULL, "n") == -1, "json taken");
    CHECK(sf_regfunc(S, "f1", NULL, "n") == -1, "a host name twice");
    close_state(S, &c, "signatures");

    S = open_state(&c);                         /* before sf_openlibs: still taken */
    CHECK(sf_regfunc(S, "print", NULL, "n") == -1, "print taken before sf_openlibs");
    CHECK(S->hostapi->len == 0, "nothing recorded for a refused name");
    close_state(S, &c, "before openlibs");
    printf("호스트 등록: 메모리가 모자란 곳 %ld군데에서 다시 등록해도 이름과 판이 같음, 순서 무관, 서명 %d가지\n", total,
           (int)(sizeof sigs / sizeof sigs[0]));
}

static void test_newstate(void) {
    Counter c;
    long k, total;
    sf_State *S = open_state(&c);
    total = c.calls;                            /* the allocations of sf_newstate */
    close_state(S, &c, "newstate");
    for (k = 0; k <= total; k++) {
        memset(&c, 0, sizeof c);
        c.fail_after = k;
        S = sf_newstate(count_alloc, &c);
        if (S != NULL) {
            c.fail_after = -1;
            sf_close(S);
        }
        CHECK(c.live == 0 && c.badsizes == 0, "sf_newstate with memory out after %ld: %lu bytes left", k,
              (unsigned long)c.live);
        free(c.blocks);
    }
    printf("상태 만들기에서 메모리가 모자랄 때: %ld군데, NULL이거나 상태, 남은 메모리 없음\n", total + 1);
}

static void no_fn(sf_Call *c) {
    (void)c;
}

/* two programs on one state: a closure of the first, kept in global, reads its own program's import when
   the second calls it (Codex review after 7.3) */
static void test_pair(const char *a, const char *b) {
    Counter c;
    sf_State *S;
    Job ja, jb;
    Result ra, rb;
    Out oa = {NULL, 0, 0}, ob = {NULL, 0, 0};
    char *da = readfile(a, &ja.size), *db = readfile(b, &jb.size);
    if (da == NULL || db == NULL) {
        CHECK(0, "cannot read %s or %s", a, b);
        return;
    }
    ja.data = da;
    jb.data = db;
    S = open_state(&c);
    run(S, &ja, &ra, &oa);
    CHECK(sf_func(S, "late", no_fn, "") == SF_EBAD, "registering after a program was loaded");
    run(S, &jb, &rb, &ob);
    CHECK(ra.rc == 0 && rb.rc == 0, "pair: %s / %s", ra.msg, rb.msg);
    CHECK(ob.n == 3 && memcmp(ob.p, "42\n", 3) == 0, "pair: the second program printed %.*s", (int)ob.n,
          ob.p != NULL ? ob.p : "");
    close_state(S, &c, "pair");
    free(ra.msg);
    free(rb.msg);
    free(oa.p);
    free(ob.p);
    free(da);
    free(db);
    printf("한 상태에서 두 프로그램: 앞 프로그램의 클로저가 제 프로그램의 import를 읽음\n");
}

static int same_out(const Out *a, const Out *b) {
    return a->n == b->n && (a->n == 0 || memcmp(a->p, b->p, a->n) == 0);
}

/* each state has its own random generator (agy review after 7.4: it was one for the process): a seed in a
   second state between two draws of the first does not change the first one's sequence */
static void test_rng(const char *seedf, const char *nextf, const char *otherf) {
    Counter c1, c2;
    sf_State *S1, *S2;
    Job js, jn, jo;
    Result r[5];
    Out o[5];
    int k;
    char *ds = readfile(seedf, &js.size), *dn = readfile(nextf, &jn.size), *dother = readfile(otherf, &jo.size);
    if (ds == NULL || dn == NULL || dother == NULL) {
        CHECK(0, "cannot read %s, %s or %s", seedf, nextf, otherf);
        free(ds);
        free(dn);
        free(dother);
        return;
    }
    js.data = ds;
    jn.data = dn;
    jo.data = dother;
    memset(o, 0, sizeof o);
    S1 = open_state(&c1);                       /* alone: seed 42, then the next draw */
    run(S1, &js, &r[0], &o[0]);
    run(S1, &jn, &r[1], &o[1]);
    close_state(S1, &c1, "rng alone");
    S1 = open_state(&c1);                       /* the same, with another state seeding in between */
    S2 = open_state(&c2);
    run(S1, &js, &r[2], &o[2]);
    run(S2, &jo, &r[3], &o[3]);
    run(S1, &jn, &r[4], &o[4]);
    for (k = 0; k < 5; k++)
        CHECK(r[k].rc == 0, "rng run %d: %s", k, r[k].msg);
    CHECK(same_out(&o[0], &o[2]) && same_out(&o[1], &o[4]), "rng: a second state changed the first one's numbers");
    CHECK(!same_out(&o[3], &o[2]), "rng: seeds 42 and 7 gave the same first number");
    close_state(S2, &c2, "rng second");
    close_state(S1, &c1, "rng first");
    for (k = 0; k < 5; k++) {
        free(r[k].msg);
        free(o[k].p);
    }
    free(ds);
    free(dn);
    free(dother);
    printf("두 상태의 난수: 한 상태의 씨앗이 다른 상태의 수열을 바꾸지 않음\n");
}

/* ---------------------------------------------------------------- the host API (7.4) */

static const char *const HOSTS[] = {"console", "fake", "native", "physics", "regress", "api", NULL};

static void test_host_registration(void) {
    long points = 0;
    int h;
    for (h = 0; HOSTS[h] != NULL; h++) {
        const char *name = HOSTS[h];
        int n = host_steps(name), s, j;
        long counts[8], k;
        uint32_t want;
        Out wlist = {NULL, 0, 0};
        Counter c;
        sf_State *S = open_state(&c);
        for (s = 0; s < n; s++) {
            long before = c.calls;
            CHECK(host_step(S, name, s) == SF_OK, "host %s step %d", name, s);
            counts[s] = c.calls - before;
        }
        want = sf_hostapihash(S);
        CHECK(sf_hostlist(S, out_write, &wlist) == SF_OK, "host %s list", name);
        host_end(S);
        close_state(S, &c, name);
        for (s = 0; s < n; s++)
            for (k = 0; k < counts[s]; k++) {
                Out list = {NULL, 0, 0};
                int rc;
                S = open_state(&c);
                for (j = 0; j < s; j++)
                    host_step(S, name, j);
                c.fail_after = k;
                rc = host_step(S, name, s);
                c.fail_after = -1;
                CHECK(rc == SF_OK || rc == SF_EMEM, "host %s step %d, memory out at %ld: %d", name, s, k, rc);
                if (rc == SF_EMEM)              /* nothing of it is in: the same call again */
                    rc = host_step(S, name, s);
                CHECK(rc == SF_OK, "host %s step %d again after memory out at %ld: %d", name, s, k, rc);
                for (j = s + 1; j < n; j++)
                    CHECK(host_step(S, name, j) == SF_OK, "host %s step %d after %d", name, j, s);
                CHECK(sf_hostapihash(S) == want, "host %s, memory out in step %d at %ld: hash %08x, want %08x", name,
                      s, k, (unsigned)sf_hostapihash(S), (unsigned)want);
                sf_hostlist(S, out_write, &list);
                CHECK(out_eq(&list, &wlist), "host %s, memory out in step %d at %ld: another list file", name, s, k);
                free(list.p);
                host_end(S);
                close_state(S, &c, "host registration");
                points++;
                if (failures > 20)
                    return;
            }
        free(wlist.p);
    }
    printf("호스트 API 등록(시험 호스트 %d개, 등록 호출마다): 메모리가 모자란 곳 %ld군데, 그 호출만 다시 하면 판과 목록 파일이 "
           "실패 없는 상태와 같음, 메모리를 모두 돌려줌\n", h, points);
}

/* ---------------------------------------------------------------- the host API used wrongly (8.8)

   What sofia.h says about bad use, with the public functions only: bad names and data are SF_EBAD and
   register nothing, a NULL writer, references (0 is none, a double sf_unref, a freed one is nil), the
   host's stack (a negative top, NULL strings, calls without their values, keys while a loop runs is in
   the api program), a call before anything was registered. The api program (tests/api_host.py) checks
   what needs a host function: the stack at its start, sf_buffer's life, sf_pcall in it, misuse in it. */

static void no_free(sf_State *S, void *data) {
    (void)S;
    (void)data;
}

static void test_api_rules(void) {
    static const char *const badnames[] = {"", "1a", "a b", "a,b", "a:b", "a=b", "a.b", "end", "self",
                                           "na\xC3\xAFve", "tab\t", NULL};
    static const char *const pfields[] = {"x", NULL};
    static const sf_Reg pmethods[] = {SF_FUNC("m", no_fn, ""), SF_END};
    static const sf_Reg cm_field[] = {SF_FUNC("x", no_fn, ""), SF_END};     /* a method named as P's field */
    static const sf_Reg cm_ok[] = {SF_FUNC("m", no_fn, "n"), SF_END};       /* P's method replaced: fine */
    static const sf_Reg k_empty[] = {{"k", NULL, "", 0, NULL}, SF_END};
    static const sf_Reg k_two[] = {{"k", NULL, "nn", 0, NULL}, SF_END};
    static const sf_Reg k_nostr[] = {{"k", NULL, "s", 0, NULL}, SF_END};
    static const sf_Reg k_twice[] = {SF_NUM("k", 1), SF_NUM("k", 2), SF_END};
    Counter c;
    sf_State *S = open_state(&c);
    Out list = {NULL, 0, 0};
    size_t len = 99;
    int k, r, a, b;
    for (k = 0; badnames[k] != NULL; k++) {
        const char *n = badnames[k];
        sf_Reg m[2];
        const char *fields[2];
        sf_ClassReg cr, cf;
        memset(m, 0, sizeof m);
        m[0].name = n;
        m[0].fn = no_fn;
        m[0].sig = "";
        fields[0] = n;
        fields[1] = NULL;
        memset(&cr, 0, sizeof cr);
        cr.name = n;
        cf = cr;
        cf.name = "Good";
        cf.fields = fields;
        CHECK(sf_func(S, n, no_fn, "") == SF_EBAD, "sf_func '%s'", n);
        CHECK(sf_regs(S, m) == SF_EBAD, "sf_regs '%s'", n);
        CHECK(sf_table(S, n, NULL) == SF_EBAD, "sf_table '%s'", n);
        CHECK(sf_table(S, "Good", m) == SF_EBAD, "sf_table member '%s'", n);
        CHECK(sf_module(S, n, NULL) == SF_EBAD, "sf_module '%s'", n);
        CHECK(sf_class(S, &cr) == SF_EBAD, "sf_class '%s'", n);
        CHECK(sf_class(S, &cf) == SF_EBAD, "sf_class field '%s'", n);
    }
    CHECK(sf_func(S, NULL, no_fn, "") == SF_EBAD && sf_func(S, "f", NULL, "") == SF_EBAD, "sf_func NULL");
    CHECK(sf_class(S, NULL) == SF_EBAD, "sf_class NULL");
    CHECK(sf_regs(S, k_empty) == SF_EBAD, "a constant with the signature \"\"");
    CHECK(sf_regs(S, k_two) == SF_EBAD, "a constant with the signature \"nn\"");
    CHECK(sf_regs(S, k_nostr) == SF_EBAD, "a str constant without its string");
    CHECK(sf_regs(S, k_twice) == SF_EBAD, "a name twice");
    {
        sf_ClassReg z = {"Z", NULL, NULL, NULL, 0, no_free};
        CHECK(sf_class(S, &z) == SF_EBAD, "datafree without C data");
    }
    CHECK(sf_hostlist(S, out_write, &list) == SF_OK && list.n == 0, "the bad calls registered something");
    {
        sf_ClassReg p = {"P", NULL, pfields, pmethods, 8, no_free};
        sf_ClassReg c1 = {"C1", "P", pfields, NULL, 0, NULL};           /* P's field again */
        sf_ClassReg c2 = {"C2", "P", NULL, cm_field, 0, NULL};
        sf_ClassReg c3 = {"C3", "P", NULL, cm_ok, 0, no_free};          /* data from P: datafree is fine */
        sf_ClassReg c4 = {"C4", "Nope", NULL, NULL, 0, NULL};
        CHECK(sf_class(S, &p) == SF_OK, "class P");
        CHECK(sf_class(S, &c1) == SF_EBAD, "a field of the parent again");
        CHECK(sf_class(S, &c2) == SF_EBAD, "a method named as the parent's field");
        CHECK(sf_class(S, &c3) == SF_OK, "a method replacing the parent's");
        CHECK(sf_class(S, &c4) == SF_EBAD, "an unknown parent");
        CHECK(sf_class(S, &p) == SF_ETAKEN, "a class twice");
        CHECK(sf_module(S, "os", pmethods) == SF_ETAKEN && sf_module(S, "json", pmethods) == SF_ETAKEN
              && sf_table(S, "math", pmethods) == SF_ETAKEN, "the standard modules' names are taken");
        /* 명세 7.3: import lib.name is a library, so no host module is named lib (other kinds may be);
           here is a standard name */
        CHECK(sf_module(S, "lib", pmethods) == SF_ETAKEN, "a host module named lib");
        CHECK(sf_table(S, "lib", pmethods) == SF_OK, "a host table named lib");
        CHECK(sf_table(S, "here", pmethods) == SF_ETAKEN && sf_module(S, "here", pmethods) == SF_ETAKEN,
              "the standard name here is taken");
        {   /* sf_moduleclass: a class in a host module (px.Image) */
            sf_ClassReg m1 = {"Img", NULL, NULL, pmethods, 0, NULL};
            sf_ClassReg m2 = {"Img2", "gfx.Img", NULL, NULL, 0, NULL};
            sf_ClassReg m3 = {"Img3", "Img", NULL, NULL, 0, NULL};         /* not a pre-declared class */
            sf_ClassReg m4 = {"m", NULL, NULL, NULL, 0, NULL};              /* gfx has a member m */
            sf_ClassReg m5 = {"Img4", "P", NULL, NULL, 0, NULL};
            CHECK(sf_moduleclass(S, "gfx", &m1) == SF_EBAD, "a class in a module not registered");
            CHECK(sf_moduleclass(S, "os", &m1) == SF_EBAD && sf_moduleclass(S, "file", &m1) == SF_EBAD,
                  "a class in a standard module");
            CHECK(sf_module(S, "gfx", pmethods) == SF_OK, "module gfx");
            CHECK(sf_moduleclass(S, "gfx", &m1) == SF_OK, "class gfx.Img");
            CHECK(sf_moduleclass(S, "gfx", &m1) == SF_ETAKEN, "gfx.Img twice");
            CHECK(sf_moduleclass(S, "gfx", &m4) == SF_ETAKEN, "a class named as a module's function");
            CHECK(sf_moduleclass(S, "gfx", &m2) == SF_OK, "a parent in a module");
            CHECK(sf_moduleclass(S, "gfx", &m3) == SF_EBAD, "a module's class named without its module");
            CHECK(sf_moduleclass(S, "gfx", &m5) == SF_OK, "a pre-declared parent");
            CHECK(sf_class(S, &m1) == SF_OK, "a pre-declared class of the same name as gfx.Img");
            CHECK(sf_moduleclass(S, "gfx", NULL) == SF_EBAD && sf_moduleclass(S, NULL, &m1) == SF_EBAD
                  && sf_moduleclass(S, "no way", &m1) == SF_EBAD, "sf_moduleclass NULL or a bad module name");
        }
        {   /* sf_pushhost: a registered value by its Sofia name (pixel's addTimer makes a pixel.Timer) */
            int top = sf_gettop(S);
            CHECK(sf_pushhost(S, "gfx.Img") == SF_OK && sf_type(sf_at(S, -1)) == SF_TYPE_CLASS
                  && sf_pushhost(S, "P") == SF_OK && sf_type(sf_at(S, -1)) == SF_TYPE_CLASS
                  && sf_pushhost(S, "print") == SF_OK && sf_type(sf_at(S, -1)) == SF_TYPE_FUNC
                  && sf_gettop(S) == top + 3, "sf_pushhost of a module's class, a class, a function");
            CHECK(sf_pushhost(S, "gfx.none") == SF_EBAD && sf_pushhost(S, "none") == SF_EBAD
                  && sf_pushhost(S, "none.Img") == SF_EBAD && sf_pushhost(S, "gfx.") == SF_EBAD
                  && sf_pushhost(S, ".Img") == SF_EBAD && sf_pushhost(S, NULL) == SF_EBAD
                  && sf_gettop(S) == top + 3, "sf_pushhost of a name not registered pushes nothing");
            CHECK(sf_pushhost(S, "math.PI") == SF_OK && sf_type(sf_at(S, -1)) == SF_TYPE_NUM
                  && sf_pushhost(S, "lib.m") == SF_OK && sf_type(sf_at(S, -1)) == SF_TYPE_FUNC
                  && sf_pushhost(S, "math.nope") == SF_EBAD && sf_gettop(S) == top + 5,
                  "sf_pushhost of a pre-declared module's and a table's member");
            sf_settop(S, top);
        }
        {   /* sf_dictlen, sf_nextkey: a dict's keys in the order they were put in (pixel's shift reads steps) */
            int top = sf_gettop(S);
            size_t i = 0, len = 0, n;
            const char *key = NULL;
            sf_Value d, v = sf_nilvalue();
            char seen[64] = "";
            CHECK(sf_pushdict(S) == SF_OK && sf_pushnum(S, 1) == SF_OK && sf_setkey(S, "time") == SF_OK
                  && sf_pushstr(S, "a") == SF_OK && sf_setkey(S, "x") == SF_OK && sf_pushnum(S, 3) == SF_OK
                  && sf_setkey(S, "gone") == SF_OK && sf_pushnum(S, 4) == SF_OK && sf_setkey(S, "y") == SF_OK
                  && sf_pushnum(S, 5) == SF_OK && sf_setkey(S, "time") == SF_OK, "a dict of four keys");
            d = sf_at(S, -1);
            CHECK(sf_pushstr(S, "gone") == SF_OK && sf_dictremove(sf_asdict(d), sf_asstr(sf_at(S, -1))) == 1,
                  "a key removed");
            CHECK(sf_dictlen(d) == 3 && sf_dictlen(sf_number(3)) == 0 && sf_dictlen(sf_nilvalue()) == 0,
                  "sf_dictlen");
            for (n = 0; n < 5 && sf_nextkey(d, &i, &key, &len, &v); n++) {
                strcat(seen, key);
                strcat(seen, sf_type(v) == SF_TYPE_NUM ? "#" : "$");
                strcat(seen, len == strlen(key) ? "," : "?,");
            }
            CHECK(n == 3 && strcmp(seen, "time#,x$,y#,") == 0 && sf_tonumber(v) == 4,
                  "sf_nextkey: in order, a removed key skipped, a value changed in place");
            i = 0;
            CHECK(sf_nextkey(d, &i, NULL, NULL, NULL) == 1 && sf_nextkey(sf_at(S, -1), &i, &key, NULL, &v) == 0
                  && sf_nextkey(d, NULL, &key, NULL, &v) == 0, "sf_nextkey of no dict, of no index; NULL outputs");
            i = 0;
            CHECK(sf_pushdict(S) == SF_OK && sf_nextkey(sf_at(S, -1), &i, &key, &len, &v) == 0 && i == 0,
                  "sf_nextkey of an empty dict");
            sf_settop(S, top);
        }
    }
    CHECK(sf_hostlist(S, NULL, NULL) == SF_EBAD, "sf_hostlist with a NULL writer");
    /* references */
    CHECK(sf_type(sf_getref(S, 0)) == SF_TYPE_NIL && sf_type(sf_getref(S, -3)) == SF_TYPE_NIL
          && sf_type(sf_getref(S, 7)) == SF_TYPE_NIL, "sf_getref of no reference");
    sf_unref(S, 0);
    sf_unref(S, -3);
    sf_unref(S, 7);
    CHECK(sf_pushstr(S, "one") == SF_OK, "push");
    r = sf_ref(S, sf_at(S, 0));
    sf_settop(S, 0);
    CHECK(r >= 1, "sf_ref gave %d", r);
    CHECK(sf_tostring(sf_getref(S, r), &len) != NULL && len == 3, "the reference's string");
    sf_unref(S, r);
    sf_unref(S, r);                             /* twice: nothing more */
    CHECK(sf_type(sf_getref(S, r)) == SF_TYPE_NIL, "a freed reference is not nil");
    a = sf_ref(S, sf_number(1));
    b = sf_ref(S, sf_number(2));
    CHECK(a >= 1 && b >= 1 && a != b, "after a double sf_unref: %d and %d", a, b);
    CHECK(sf_tonumber(sf_getref(S, a)) == 1 && sf_tonumber(sf_getref(S, b)) == 2, "the references' values");
    sf_unref(S, a);
    sf_unref(S, b);
    /* the host's stack outside a host function */
    CHECK(sf_gettop(S) == 0, "the stack starts empty");
    CHECK(sf_settop(S, -1) == SF_EBAD && sf_gettop(S) == 0, "sf_settop(-1)");
    CHECK(sf_settop(S, 3) == SF_OK && sf_gettop(S) == 3 && sf_type(sf_at(S, 2)) == SF_TYPE_NIL, "sf_settop(3)");
    CHECK(sf_type(sf_at(S, 3)) == SF_TYPE_NIL && sf_type(sf_at(S, -4)) == SF_TYPE_NIL, "sf_at outside");
    CHECK(sf_settop(S, 0) == SF_OK && sf_gettop(S) == 0, "sf_settop(0)");
    CHECK(sf_pushstr(S, NULL) == SF_EBAD && sf_pushlstr(S, NULL, 1) == SF_EBAD
          && sf_pushlstr(S, "\xFF", 1) == SF_EBAD && sf_gettop(S) == 0, "bad strings pushed something");
    CHECK(sf_pushlstr(S, NULL, 0) == SF_OK && sf_tostring(sf_at(S, -1), &len) != NULL && len == 0,
          "sf_pushlstr(NULL, 0): the empty string");
    CHECK(sf_pcall(S, INT_MAX) == SF_EBAD && sf_pcall(S, 1) == SF_EBAD && sf_pcall(S, -1) == SF_EBAD
          && sf_pcallmethod(S, "x", INT_MAX) == SF_EBAD && sf_pcallmethod(S, "\xFF", 0) == SF_EBAD
          && sf_pcallmethod(S, NULL, 0) == SF_EBAD && sf_gettop(S) == 1, "calls without their values");
    sf_settop(S, 0);
    CHECK(sf_pushdict(S) == SF_OK && sf_pushnil(S) == SF_OK && sf_setkey(S, "k") == SF_EBAD && sf_gettop(S) == 2,
          "sf_setkey of nil");
    sf_settop(S, 1);
    CHECK(sf_pushnum(S, 1) == SF_OK && sf_setkey(S, "\xFF") == SF_EBAD && sf_setkey(S, NULL) == SF_EBAD
          && sf_setkey(S, "k") == SF_OK && sf_gettop(S) == 1, "sf_setkey");
    CHECK(sf_pushnum(S, 1) == SF_OK && sf_append(S) == SF_EBAD && sf_gettop(S) == 2, "sf_append to a dict");
    CHECK(sf_member(S, sf_at(S, 0), "k") == SF_MNONE && sf_member(S, sf_number(1), NULL) == SF_MNONE, "sf_member");
    sf_settop(S, 0);
    free(list.p);
    close_state(S, &c, "the host API used wrongly");
    /* a call before anything was registered or loaded: an error message, no crash (agy review) */
    S = open_state(&c);
    /* sf_pushhost first of all: no names at all yet (a call below makes the standard ones) */
    CHECK(sf_pushhost(S, "print") == SF_EBAD && sf_pushhost(S, "pixel.Timer") == SF_EBAD && sf_gettop(S) == 0,
          "sf_pushhost before anything was registered");
    CHECK(sf_pushnil(S) == SF_OK && sf_pcallmethod(S, "x", 0) == SF_ERROR
          && strstr(sf_errormsg(S, NULL), "cannot index nil") != NULL, "sf_pcallmethod first: %s", sf_errormsg(S, NULL));
    sf_settop(S, 0);
    CHECK(sf_pushnil(S) == SF_OK && sf_pcall(S, 0) == SF_ERROR && strstr(sf_errormsg(S, NULL), "cannot call nil") != NULL,
          "sf_pcall of nil: %s", sf_errormsg(S, NULL));
    sf_settop(S, 0);
    close_state(S, &c, "a call first");
    printf("호스트 API를 잘못 쓸 때(이름 %d가지, 상수 서명, datafree, 부모의 멤버, 참조, 스택, 등록 전 호출): 모두 "
           "SF_EBAD이거나 오류 메시지, 아무것도 바뀌지 않음\n", k);
}

static void hosted(sf_State *S, const char *data, size_t size, Result *res, Out *o) {
    /* tools/sofia.c run_program: the program, the host's run, its log */
    const char *msg = NULL;
    size_t len = 0;
    int rc;
    sf_setwrite(S, out_write, o);
    rc = sf_runbytecode(S, data, size);
    if (rc == SF_OK)
        rc = host_run(S, &msg, &len);
    else
        msg = sf_errormsg(S, &len);
    if (rc == SF_OK)
        host_log(S, out_write, o);
    res->rc = rc != SF_OK;
    res->len = res->rc ? len : 0;
    res->msg = (char *)malloc(res->len + 1);
    if (res->msg == NULL)
        abort();
    if (res->rc)
        memcpy(res->msg, msg, len);
    res->msg[res->len] = 0;
    sf_settop(S, 0);
}

static int memmem_(const char *h, size_t n, const char *needle) {
    size_t m = strlen(needle), i;
    for (i = 0; i + m <= n; i++)
        if (memcmp(h + i, needle, m) == 0)
            return 1;
    return 0;
}

static long run_hosted(const char *name, const char *path, long step) {
    Counter c;
    sf_State *S;
    Result want, got;
    Out wout = {NULL, 0, 0};
    size_t size;
    long total, k, runs = 0;
    char *data = readfile(path, &size);
    if (data == NULL) {
        CHECK(0, "cannot read %s", path);
        return 0;
    }
    S = open_state(&c);
    CHECK(host_setup(S, name) == SF_OK, "host %s", name);
    c.calls = 0;
    hosted(S, data, size, &want, &wout);
    total = c.calls;
    CHECK(!want.rc, "%s with host %s: %s", path, name, want.msg);
    CHECK(vm_clean(S), "%s with host %s: something left over after a good run (temps %u)", path, name,
          (unsigned)S->ntemps);
    host_end(S);
    close_state(S, &c, path);
    for (k = 0; k < total; k += step) {
        Out gout = {NULL, 0, 0}, aout = {NULL, 0, 0};
        Result again;
        S = open_state(&c);
        host_setup(S, name);
        c.fail_after = k;
        hosted(S, data, size, &got, &gout);
        c.fail_after = -1;
        CHECK(is_oom(&got) || result_eq(&got, &want), "hosted %s, memory out after %ld: got %d '%s'", path, k,
              got.rc, got.msg);
        CHECK(got.rc != 0 || out_eq(&gout, &wout) || (gout.n > 0 && memmem_(gout.p, gout.n, "not enough memory")),
              "hosted %s, memory out after %ld: a good end with other output (%lu bytes, want %lu)", path, k,
              (unsigned long)gout.n, (unsigned long)wout.n);
        CHECK(vm_clean(S), "hosted %s, memory out after %ld: the VM not unwound (frames %u records %u depth %u ccalls %u top %u temps %u nogc %d fatal %d open %d)", path, k, (unsigned)S->nframes, (unsigned)S->nrecords, (unsigned)S->depth, (unsigned)S->ccalls, (unsigned)S->stacktop, (unsigned)S->ntemps, S->nogc, S->errfatal, S->openups != NULL);
        host_end(S);                            /* the same state, memory back: the program again */
        hosted(S, data, size, &again, &aout);
        CHECK(result_eq(&again, &want) && out_eq(&aout, &wout), "hosted %s, memory out after %ld, then again: "
              "%d '%s', %lu bytes of output (want %lu)", path, k, again.rc, again.msg, (unsigned long)aout.n,
              (unsigned long)wout.n);
        host_end(S);
        close_state(S, &c, path);
        free(got.msg);
        free(again.msg);
        free(gout.p);
        free(aout.p);
        runs++;
        if (failures > 20)
            break;
    }
    free(want.msg);
    free(wout.p);
    free(data);
    return runs;
}

int main(int argc, char **argv) {
    long step = 1, runs = 0, rruns = 0, hruns = 0;
    int nhosted = 0;
    int i, files = 0;
    test_registration();
    test_newstate();
    test_host_registration();
    test_api_rules();
    for (i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--step") == 0 && i + 1 < argc) {
            step = atol(argv[++i]);
            continue;
        }
        if (strcmp(argv[i], "--pair") == 0 && i + 2 < argc) {
            test_pair(argv[i + 1], argv[i + 2]);
            i += 2;
            continue;
        }
        if (strcmp(argv[i], "--rng") == 0 && i + 3 < argc) {
            test_rng(argv[i + 1], argv[i + 2], argv[i + 3]);
            i += 3;
            continue;
        }
        if (strcmp(argv[i], "--hosted") == 0 && i + 2 < argc) {
            hruns += run_hosted(argv[i + 1], argv[i + 2], step);
            nhosted++;
            i += 2;
            continue;
        }
        files++;
        runs += test_file(argv[i], step);
        rruns += run_file(argv[i], step * 4);
        if (failures > 20)
            break;
    }
    printf(".sfc 읽기에서 메모리가 모자랄 때: 파일 %d개, 실행 %ld번, %s\n", files, runs,
           failures ? "실패 있음"
                    : "모두 같은 결과이거나 'not enough memory', 같은 상태로 다시 읽으면 처음 결과, 메모리를 모두 돌려줌");
    if (nhosted)
        printf("시험 호스트로 실행 중 메모리가 모자랄 때: 프로그램 %d개, 실행 %ld번, %s\n", nhosted, hruns,
               failures ? "실패 있음" : "모두 같은 결과이거나 'not enough memory', VM 되감김, 메모리를 모두 돌려줌");
    printf("실행 중 메모리가 모자랄 때: 실행 %ld번, %s\n", rruns,
           failures ? "실패 있음"
                    : "모두 같은 결과이거나 'not enough memory', VM 되감김, 같은 상태로 다시 실행하면 처음 결과와 출력, 메모리를 모두 돌려줌");
    return failures != 0;
}
