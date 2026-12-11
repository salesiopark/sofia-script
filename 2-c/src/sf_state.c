/* The state, memory and errors (VM개발방향 3·7장). */
#include <stdio.h>
#include <stdlib.h>

#include "sf_core.h"

static void *default_alloc(void *ud, void *ptr, size_t oldsize, size_t newsize) {
    (void)ud;
    (void)oldsize;
    if (newsize == 0) {
        free(ptr);
        return NULL;
    }
    return realloc(ptr, newsize);
}

static void first_objects(sf_State *S, void *ud) {
    (void)ud;
    S->global = sf_newdict(S, 0);               /* 명세 4.6: one dict for every file */
    S->oom = sf_newcstr(S, "not enough memory");
#if SF_STOPCHECK
    S->stopped_msg = sf_newcstr(S, "program stopped by host");
#endif
    S->s_tostr = sf_newcstr(S, "toStr");
}

sf_State *sf_newstate(sf_Alloc alloc, void *ud) {
    sf_State *S;
    if (alloc == NULL)
        alloc = default_alloc;
    S = (sf_State *)alloc(ud, NULL, 0, sizeof(sf_State));
    if (S == NULL)
        return NULL;
    memset(S, 0, sizeof *S);
    S->alloc = alloc;
    S->ud = ud;
    S->aux_bytes = sizeof(sf_State);
    S->next_gc = SF_GC_FIRST;
    S->freeref = -1;
    S->nogc = 1;
    if (sf_protect(S, first_objects, NULL) != 0) {   /* no memory for them: nothing is left behind */
        S->jmp = NULL;
        sf_close(S);
        return NULL;
    }
    S->nogc = 0;
    return S;
}

void sf_close(sf_State *S) {
    sf_GC *o = S->objects;
    while (o != NULL) {
        sf_GC *next = o->next;
        sf_freeobj(S, o);
        o = next;
    }
    S->alloc(S->ud, S->temps, S->captemps * sizeof(sf_Value), 0);
    if (S->stack != NULL)
        S->alloc(S->ud, S->stack, (size_t)S->stacksize * sizeof(sf_Value), 0);
    if (S->frames != NULL)
        S->alloc(S->ud, S->frames, (size_t)S->capframes * sizeof(sf_Frame), 0);
    if (S->records != NULL)
        S->alloc(S->ud, S->records, (size_t)S->caprecords * sizeof(sf_Record), 0);
    S->alloc(S->ud, S->gray, S->capgray * sizeof(sf_GC *), 0);
    if (S->rng != NULL)
        S->alloc(S->ud, S->rng, S->rngsize, 0);
    if (S->refs != NULL)                        /* after the objects: their datafree may call sf_unref */
        S->alloc(S->ud, S->refs, (size_t)S->caprefs * sizeof(sf_Value), 0);
    S->alloc(S->ud, S, sizeof(sf_State), 0);
}

/* ---------------------------------------------------------------- memory */

void *sf_realloc(sf_State *S, void *p, size_t oldsize, size_t newsize) {
    void *q;
#if SF_GC_STRESS
    /* Freed memory and the new part of an allocation are filled with 0xFF bytes: read as a value that is
       a boxed pointer to an address no allocation has (0x0000FFFFFFFFFFFF), so marking a value that was
       never written, or one in freed memory, fails at once instead of passing as a number. */
    if (newsize == 0 && p != NULL)
        memset(p, 0xFF, oldsize);
#endif
#if SF_GC_STRESS
    if (newsize > oldsize && S->nogc == 0)
        sf_collect(S);                          /* every allocation collects first, arrays too */
#endif
    q = S->alloc(S->ud, p, oldsize, newsize);
    if (newsize == 0) {
        S->bytes -= oldsize;
        return NULL;
    }
    if (q == NULL && S->nogc == 0) {           /* no memory: collect and try once more */
        sf_collect(S);
        q = S->alloc(S->ud, p, oldsize, newsize);
    }
    if (q == NULL)
        sf_throw(S, S->oom);
#if SF_GC_STRESS
    if (newsize > oldsize)
        memset((char *)q + oldsize, 0xFF, newsize - oldsize);
#endif
    S->bytes += newsize - oldsize;
    return q;
}

/* Sizes from counts: a product that does not fit in size_t (a 32-bit target) is 'not enough memory',
   never a smaller allocation. */
size_t sf_mulsize(sf_State *S, size_t n, size_t size) {
    if (size != 0 && n > SIZE_MAX / size)
        sf_throw(S, S->oom);
    return n * size;
}

size_t sf_addsize(sf_State *S, size_t a, size_t b) {
    if (b > SIZE_MAX - a)
        sf_throw(S, S->oom);
    return a + b;
}

uint32_t sf_growcap(sf_State *S, uint32_t cap, uint64_t want, uint32_t first, size_t elem) {
    uint64_t c = cap != 0 ? cap : first;
    if (want > UINT32_MAX)                      /* (before the loop: c *= 2 would wrap past 2^63) */
        sf_throw(S, S->oom);
    while (c < want)
        c *= 2;
    if (c > UINT32_MAX || c > SIZE_MAX / elem)
        sf_throw(S, S->oom);
    return (uint32_t)c;
}

sf_GC *sf_newgc(sf_State *S, int type, size_t size) {
    sf_GC *o;
    if (S->nogc == 0 && (SF_GC_STRESS || S->bytes >= S->next_gc))
        sf_collect(S);
    if (size > UINT32_MAX)
        sf_throw(S, S->oom);
    o = (sf_GC *)sf_realloc(S, NULL, 0, size);
#if UINTPTR_MAX > UINT32_MAX
    if (((uint64_t)(uintptr_t)o >> 48) != (uint64_t)SF_PTR_HIGH) {   /* NaN-boxing keeps 48 bits (5장) */
        /* 'not enough memory': a message of its own would need memory from the same allocator (and come
           back here). In sf_newstate it makes the state fail (NULL); then check SF_PTR_HIGH (sfconf.h) */
        sf_realloc(S, o, size, 0);
        sf_throw(S, S->oom);
    }
#endif
    o->next = S->objects;
    o->size = (uint32_t)size;
    o->type = (uint8_t)type;
    o->marked = 0;
    o->flags = 0;
    S->objects = o;
    return o;
}

/* ---------------------------------------------------------------- temporary roots */

void sf_pushtemp(sf_State *S, sf_Value v) {
    if (S->ntemps == S->captemps) {
        uint32_t cap = sf_growcap(S, S->captemps, (uint64_t)S->ntemps + 1, 16, sizeof(sf_Value));
        S->nogc++;
        S->temps = (sf_Value *)sf_realloc(S, S->temps, S->captemps * sizeof(sf_Value), cap * sizeof(sf_Value));
        S->nogc--;
        S->captemps = cap;
    }
    S->temps[S->ntemps++] = v;
}

/* ---------------------------------------------------------------- errors */

static void jump(sf_State *S) {
    if (S->jmp == NULL) {                       /* no protection point: the host made a mistake */
        fprintf(stderr, "sofia: unprotected error: %s\n", S->error != NULL ? S->error->data : "(no message)");
        abort();
    }
    longjmp(S->jmp->b, 1);
}

void sf_throw(sf_State *S, sf_Str *msg) {      /* an ordinary error: pcall may catch it */
    S->error = msg;
    S->errfatal = 0;
    jump(S);
}

void sf_throwfatal(sf_State *S, sf_Str *msg) { /* a damaged file (6.3): pcall passes it on */
    S->error = msg;
    S->errfatal = 1;
    jump(S);
}

#if SF_STOPCHECK
SF_NOINLINE void sf_stopnow(sf_State *S) {
    S->stopped = 1;
    sf_throwfatal(S, S->stopped_msg);
}
#endif

void sf_rethrow(sf_State *S) {                  /* the error being thrown, as it is (message and kind) */
    jump(S);
}

void sf_throwf(sf_State *S, const char *fmt, ...) {
    va_list ap;
    sf_Str *msg;
    va_start(ap, fmt);
    msg = sf_vfmt(S, fmt, ap);
    va_end(ap);
    sf_throw(S, msg);
}

int sf_protect(sf_State *S, sf_PFunc f, void *ud) {
    sf_Jmp j;
    uint32_t ntemps = S->ntemps, apibase = S->apibase;
    int nogc = S->nogc;
    j.prev = S->jmp;
    S->jmp = &j;
    if (setjmp(j.b) == 0) {
        f(S, ud);
        S->jmp = j.prev;
        return 0;
    }
    S->jmp = j.prev;                            /* an error: what the callee pushed or blocked is undone */
    S->ntemps = ntemps;
    S->nogc = nogc;
    S->apibase = apibase;                       /* a host function's stack ends with it */
    return 1;
}

/* ---------------------------------------------------------------- formatted messages

   Our own small formatter: strings from a .sfc file may hold any bytes (even 0) and any length, and
   messages must match the reference implementation byte for byte. Two passes: measure, then write into
   the string itself, so there is one allocation and nothing to free on an error. */

static size_t put(char *out, size_t n, const char *s, size_t len) {
    if (n == SIZE_MAX || len > SIZE_MAX - 1 - n)
        return SIZE_MAX;                        /* too long for size_t: sf_vfmt says no memory */
    if (out != NULL)
        memcpy(out + n, s, len);
    return n + len;
}

static size_t putuint(char *out, size_t n, uint64_t x, int base, int width) {
    char b[24], r[24];
    int k = 0, i;
    do {
        b[k++] = "0123456789abcdef"[x % (unsigned)base];
        x /= (unsigned)base;
    } while (x != 0);
    while (k < width)
        b[k++] = '0';
    for (i = 0; i < k; i++)
        r[i] = b[k - 1 - i];
    return put(out, n, r, (size_t)k);           /* the same saturation as text */
}

static size_t putint(char *out, size_t n, int64_t x) {
    if (x < 0) {
        n = put(out, n, "-", 1);
        return putuint(out, n, (uint64_t)0 - (uint64_t)x, 10, 0);
    }
    return putuint(out, n, (uint64_t)x, 10, 0);
}

static size_t format(char *out, const char *fmt, va_list ap) {
    size_t n = 0;
    for (; *fmt; fmt++) {
        if (*fmt != '%') {
            n = put(out, n, fmt, 1);
            continue;
        }
        if (fmt[1] == 0)                        /* a '%' at the very end: kept as it is */
            return put(out, n, "%", 1);
        switch (*++fmt) {
        case 's': {
            const char *s = va_arg(ap, const char *);
            n = put(out, n, s, strlen(s));
            break;
        }
        case 'S': {
            const sf_Str *s = va_arg(ap, const sf_Str *);
            n = put(out, n, s->data, s->len);
            break;
        }
        case 'd': n = putint(out, n, va_arg(ap, int)); break;
        case 'u': n = putuint(out, n, va_arg(ap, unsigned), 10, 0); break;
        case 'I': n = putint(out, n, va_arg(ap, int64_t)); break;
        case 'x': n = putuint(out, n, va_arg(ap, uint32_t), 16, 8); break;
        case 'c': {
            char ch = (char)va_arg(ap, int);
            n = put(out, n, &ch, 1);
            break;
        }
        default:  n = put(out, n, "%", 1); break;     /* %% */
        }
    }
    return n;
}

sf_Str *sf_vfmt(sf_State *S, const char *fmt, va_list ap) {
    va_list ap2;
    size_t len;
    sf_Str *s;
    va_copy(ap2, ap);
    len = format(NULL, fmt, ap2);
    va_end(ap2);
    if (len == SIZE_MAX)
        sf_throw(S, S->oom);
    S->nogc++;                                  /* the message must not wait for a collection */
    s = sf_newstrraw(S, len);
    S->nogc--;
    format(s->data, fmt, ap);
    s->data[len] = 0;
    sf_strfix(s);
    return s;
}

sf_Str *sf_fmt(sf_State *S, const char *fmt, ...) {
    va_list ap;
    sf_Str *s;
    va_start(ap, fmt);
    s = sf_vfmt(S, fmt, ap);
    va_end(ap);
    return s;
}

/* ---------------------------------------------------------------- byte buffers */

void sf_bufadd(sf_State *S, sf_Buf *b, const char *s, size_t n) {
    if (n >= SIZE_MAX - b->n)
        sf_throw(S, S->oom);
    if (b->n + n + 1 > b->cap) {
        size_t cap = b->cap ? b->cap : 32;
        while (cap < b->n + n + 1)
            cap = cap <= SIZE_MAX / 2 ? cap * 2 : b->n + n + 1;
        S->nogc++;
        b->p = (char *)sf_realloc(S, b->p, b->cap, cap);
        S->nogc--;
        b->cap = cap;
    }
    if (n > 0)                                  /* (s may be NULL for no bytes) */
        memcpy(b->p + b->n, s, n);
    b->n += n;
    b->p[b->n] = 0;
}

void sf_buffree(sf_State *S, sf_Buf *b) {
    if (b->p != NULL)
        sf_free(S, b->p, b->cap);
    b->p = NULL;
    b->n = b->cap = 0;
}
