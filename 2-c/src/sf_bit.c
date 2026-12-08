/* The standard module bit (표준함수모듈 8.2; sbit.py): operations on 32-bit unsigned integers, `import bit`.
   Every value is an integer from 0 to 4294967295; anything else is an error, never wrapped quietly. */
#include <math.h>
#include <stdio.h>

#include "sf_core.h"

#define MARG(i) ((uint32_t)(i) < c->nargs ? S->stack[c->base + (i)] : SF_NIL)

static uint32_t u32(sf_State *S, sf_Call *c, uint32_t i) {
    double x = sf_tonum(sf_needarg(S, c, MARG(i), i, 0, "num"));
    if (!isfinite(x) || x != floor(x) || x < 0 || x > 4294967295.0) {
        char num[32];
        sf_fmtnum(x, num, sizeof num);
        sf_rterror(S, "argument %u of %S must be an integer from 0 to 4294967295 (got %s)", i + 1, sf_calldisplay(S, c), num);
    }
    return (uint32_t)x;
}

static uint32_t ret(sf_State *S, sf_Call *c, uint32_t v) {
    return sf_ret1(S, c, sf_vnum((double)v));
}

static uint32_t fold(sf_State *S, sf_Call *c, int op) {
    uint32_t r, i;
    sf_arity(S, c, c->nargs, 2, -1);
    r = u32(S, c, 0);
    for (i = 1; i < c->nargs; i++) {
        uint32_t v = u32(S, c, i);
        r = op == 0 ? r & v : op == 1 ? r | v : r ^ v;
    }
    return ret(S, c, r);
}

static uint32_t b_band(sf_State *S, sf_Call *c) { return fold(S, c, 0); }
static uint32_t b_bor(sf_State *S, sf_Call *c) { return fold(S, c, 1); }
static uint32_t b_bxor(sf_State *S, sf_Call *c) { return fold(S, c, 2); }

static uint32_t b_bnot(sf_State *S, sf_Call *c) {
    sf_arity(S, c, c->nargs, 1, 1);
    return ret(S, c, ~u32(S, c, 0));
}

static uint32_t b_shl(sf_State *S, sf_Call *c) {
    uint32_t a;
    int64_t n;
    sf_arity(S, c, c->nargs, 2, 2);
    a = u32(S, c, 0);
    n = sf_needint(S, c, MARG(1), 1, 1);
    return ret(S, c, n < 32 ? (uint32_t)(a << n) : 0);
}

static uint32_t b_shr(sf_State *S, sf_Call *c) {
    uint32_t a;
    int64_t n;
    sf_arity(S, c, c->nargs, 2, 2);
    a = u32(S, c, 0);
    n = sf_needint(S, c, MARG(1), 1, 1);
    return ret(S, c, n < 32 ? a >> n : 0);
}

static uint32_t b_test(sf_State *S, sf_Call *c) {
    uint32_t a;
    int64_t n;
    sf_arity(S, c, c->nargs, 2, 2);
    a = u32(S, c, 0);
    n = sf_needint(S, c, MARG(1), 1, 0);
    if (n < 0 || n > 31) {
        char num[32];
        sf_fmtnum((double)n, num, sizeof num);
        sf_rterror(S, "argument 2 of %S must be from 0 to 31 (got %s)", sf_calldisplay(S, c), num);
    }
    return sf_ret1(S, c, sf_vbool((a >> n) & 1));
}

sf_NativeFn sf_bitfn(const char *name) {
    static const struct {
        const char *name;
        sf_NativeFn fn;
    } F[] = {{"band", b_band}, {"bor", b_bor}, {"bxor", b_bxor}, {"bnot", b_bnot}, {"shl", b_shl},
             {"shr", b_shr}, {"test", b_test}, {NULL, NULL}};
    int k;
    for (k = 0; F[k].name != NULL; k++)
        if (strcmp(F[k].name, name) == 0)
            return F[k].fn;
    return NULL;
}
