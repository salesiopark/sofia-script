/* Unit tests for SF_STOPCHECK, sf_request_stop(), sf_stopped(), and SF_JSON_DEPTH.
   Compiled with -DSF_STOPCHECK=1 (and optionally -DSF_GOTO=0, -DSF_JSON_DEPTH=8).
   Bytecode chunks are passed as paths on argv by the test runner. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef _WIN32
#include <windows.h>
#else
#include <pthread.h>
#include <unistd.h>
#endif

#include "sofia.h"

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

static unsigned char *read_file(const char *path, size_t *out_len) {
    FILE *f = fopen(path, "rb");
    long n;
    unsigned char *buf;
    if (f == NULL) {
        fprintf(stderr, "cannot open %s\n", path);
        exit(2);
    }
    fseek(f, 0, SEEK_END);
    n = ftell(f);
    fseek(f, 0, SEEK_SET);
    buf = (unsigned char *)malloc((size_t)n);
    if (buf == NULL || fread(buf, 1, (size_t)n, f) != (size_t)n) {
        fprintf(stderr, "read failed %s\n", path);
        exit(2);
    }
    fclose(f);
    *out_len = (size_t)n;
    return buf;
}

static int tick_limit;
static int tick_count;

static void fn_tick(sf_Call *c) {
    tick_count++;
    if (tick_limit > 0 && tick_count >= tick_limit)
        sf_request_stop(sf_state(c));
}

static void fn_request_stop_now(sf_Call *c) {
    sf_request_stop(sf_state(c));
}

#ifdef _WIN32
static DWORD WINAPI async_stopper(LPVOID arg) {
    sf_State *S = (sf_State *)arg;
    Sleep(20);
    sf_request_stop(S);
    return 0;
}
#else
static void *async_stopper(void *arg) {
    sf_State *S = (sf_State *)arg;
    usleep(20000);
    sf_request_stop(S);
    return NULL;
}
#endif

static void register_test_host(sf_State *S) {
    static const sf_Reg regs[] = {
        SF_FUNC("tick", fn_tick, ""),
        SF_FUNC("stopNow", fn_request_stop_now, ""),
        SF_END
    };
    CHECK(sf_regs(S, regs) == SF_OK);
}

static void run_case(sf_State *S, const char *path, int limit, int expect_rc, int expect_stopped,
                     const char *expect_err_substr) {
    size_t len = 0;
    unsigned char *buf = read_file(path, &len);
    int rc;
    tick_limit = limit;
    tick_count = 0;
    rc = sf_runbytecode(S, buf, len);
    CHECK(rc == expect_rc);
    CHECK(sf_stopped(S) == expect_stopped);
    if (expect_err_substr != NULL) {
        const char *msg = sf_errormsg(S, NULL);
        CHECK(strstr(msg, expect_err_substr) != NULL);
        if (strstr(msg, expect_err_substr) == NULL)
            printf("  actual msg: '%s'\n", msg);
    }
    free(buf);
}

int main(int argc, char **argv) {
    sf_State *S;
    if (argc < 9) {
        fprintf(stderr, "usage: test_stop while.sfc for.sfc iter.sfc pcall.sfc hostcall.sfc normal_err.sfc json.sfc busy.sfc\n");
        return 2;
    }
    S = sf_newstate(NULL, NULL);
    CHECK(S != NULL);
    register_test_host(S);

    /* 1. while loop stopped on backward JMP */
    run_case(S, argv[1], 5, SF_ERROR, 1, "program stopped by host");
    CHECK(tick_count == 5);

    /* 2. numeric for loop stopped on FORLOOP */
    run_case(S, argv[2], 3, SF_ERROR, 1, "program stopped by host");
    CHECK(tick_count == 3);

    /* 3. for-in loop stopped on ITERNEXT */
    run_case(S, argv[3], 2, SF_ERROR, 1, "program stopped by host");
    CHECK(tick_count == 2);

    /* 4. pcall cannot swallow host stop */
    run_case(S, argv[4], 4, SF_ERROR, 1, "program stopped by host");
    CHECK(tick_count == 4);

    /* 5. host function requesting stop unwinds immediately even with no loop after */
    run_case(S, argv[5], 0, SF_ERROR, 1, "program stopped by host");

    /* 6. subsequent normal runtime error resets sf_stopped(S) to 0 */
    run_case(S, argv[6], 0, SF_ERROR, 0, "boom");

    /* 7. SF_JSON_DEPTH check (built with -DSF_JSON_DEPTH=8) */
    run_case(S, argv[7], 0, SF_OK, 0, NULL);

    /* 8. Pure busy loop (no host calls) stopped asynchronously from another thread */
    {
        size_t len = 0;
        unsigned char *buf = read_file(argv[8], &len);
        int rc;
#ifdef _WIN32
        HANDLE th = CreateThread(NULL, 0, async_stopper, S, 0, NULL);
        CHECK(th != NULL);
        rc = sf_runbytecode(S, buf, len);
        WaitForSingleObject(th, INFINITE);
        CloseHandle(th);
#else
        pthread_t th;
        CHECK(pthread_create(&th, NULL, async_stopper, S) == 0);
        rc = sf_runbytecode(S, buf, len);
        pthread_join(th, NULL);
#endif
        CHECK(rc == SF_ERROR);
        CHECK(sf_stopped(S) == 1);
        CHECK_STR(sf_errormsg(S, NULL), "program stopped by host");
        free(buf);
    }

    sf_close(S);
    printf("test_stop: %d checks, %d failures\n", checks, failures);
    return failures ? 1 : 0;
}
