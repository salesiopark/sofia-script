/* SofiaScript runtime internals: values, objects, the state (바이트코드.md 1장, VM개발방향 5·7장).
   Not part of the public API. */
#ifndef SF_CORE_H
#define SF_CORE_H

#include <setjmp.h>
#include <stdarg.h>
#include <stdint.h>
#include <string.h>

#include "sofia.h"

/* a function kept out of its callers (a rare path beside a hot one); nothing where it cannot be said */
#if defined(__GNUC__) || defined(__clang__)
#define SF_NOINLINE __attribute__((noinline))
#elif defined(_MSC_VER)
#define SF_NOINLINE __declspec(noinline)
#else
#define SF_NOINLINE
#endif

/* ---------------------------------------------------------------- values (NaN-boxing)

   A value is 64 bits. A number is any double, with every NaN made the one quiet NaN SF_QNAN. Everything
   else sets the sign bit and the quiet-NaN bits (SF_BOXED), which no normalized number does, and keeps a
   3-bit tag in bits 48..50 and a 48-bit payload: a constant (nil, false, true, the two internal markers)
   or the low 48 bits of a pointer. Every read and write of a value goes through these macros, so a
   16-byte tagged union can replace this representation later (VM개발방향 5장, measured in 7.3).
   sf_Value itself is in sofia.h (the host sees it as an opaque 64-bit number). */

#define SF_QNAN     UINT64_C(0x7FF8000000000000)
#define SF_BOXED    UINT64_C(0xFFF8000000000000)
#define SF_HIGHMASK UINT64_C(0xFFFF000000000000)
#define SF_PAYLOAD  UINT64_C(0x0000FFFFFFFFFFFF)

enum {                      /* tags 1..7 (0 is never used: 0xFFF8000000000000 is not produced) */
    SF_TCONST = 1,          /* nil, false, true, UNINIT, NOSELF */
    SF_TSTR, SF_TLIST, SF_TDICT, SF_TFUNC, SF_TCLASS, SF_TOBJ
};

#define SF_BOX(tag, payload) (SF_BOXED | ((uint64_t)(tag) << 48) | (uint64_t)(payload))
#define SF_NIL     SF_BOX(SF_TCONST, 0)
#define SF_FALSE   SF_BOX(SF_TCONST, 1)
#define SF_TRUE    SF_BOX(SF_TCONST, 2)
#define SF_UNINIT  SF_BOX(SF_TCONST, 3)     /* "declared later" (바이트코드.md 1.7) */
#define SF_NOSELF  SF_BOX(SF_TCONST, 4)     /* GETMETHOD found a field value: CALLM passes no self (2.0) */

#define sf_isnum(v)    (((v) & SF_BOXED) != SF_BOXED)
#define sf_istag(v, t) (((v) & SF_HIGHMASK) == (SF_BOXED | ((uint64_t)(t) << 48)))
#define sf_tag(v)      ((int)(((v) >> 48) & 7))
#define sf_isnilv(v)    ((v) == SF_NIL)
#define sf_isbool(v)   ((v) == SF_TRUE || (v) == SF_FALSE)
#define sf_vbool(b)     ((b) ? SF_TRUE : SF_FALSE)
#define sf_isptr(v)    (!sf_isnum(v) && sf_tag(v) >= SF_TSTR)

static inline int sf_truthy(sf_Value v) {   /* a function, not a macro: sf_truthy(call1(...)) calls once */
    return v != SF_NIL && v != SF_FALSE;
}

static inline sf_Value sf_vnum(double d) {
    uint64_t u;
    if (d != d)
        return SF_QNAN;                     /* one NaN (1.15) */
    memcpy(&u, &d, sizeof u);
    return u;
}

static inline double sf_tonum(sf_Value v) {
    double d;
    memcpy(&d, &v, sizeof d);
    return d;
}

static inline sf_Value sf_boxptr(int tag, const void *p) {
    return SF_BOX(tag, (uint64_t)(uintptr_t)p & SF_PAYLOAD);
}

static inline void *sf_ptr(sf_Value v) {
    return (void *)(uintptr_t)((v & SF_PAYLOAD) | ((uint64_t)SF_PTR_HIGH << 48));
}

/* ---------------------------------------------------------------- objects */

enum sf_ObjType {
    SF_OSTR, SF_OLIST, SF_ODICT, SF_OCLASS, SF_OOBJ,
    SF_OCLOSURE, SF_ONATIVE, SF_OBOUND, SF_OCOLON,   /* the func values (tag SF_TFUNC) */
    SF_OPROTO, SF_OCELL, SF_OMODULE, SF_OPROGRAM     /* never values */
};

typedef struct sf_GC {
    struct sf_GC *next;         /* every object, for the sweep */
    uint32_t size;              /* bytes of this allocation (the host's free needs it) */
    uint8_t type;
    uint8_t marked;
    uint16_t flags;
} sf_GC;

typedef struct sf_Str {
    sf_GC gc;
    uint32_t len;               /* bytes */
    uint32_t nchars;            /* characters (UTF-8 code points) */
    uint32_t hash;
    uint8_t ascii;              /* every byte < 0x80: character i is byte i */
    uint32_t *offs;             /* non-ASCII: block offsets followed by byte deltas within blocks */
    char data[];                /* len bytes and a 0 */
} sf_Str;

typedef struct sf_List {
    sf_GC gc;
    sf_Value *items;
    uint32_t len, cap;
    uint32_t iterating;         /* live for … in loops and map/filter/sort (명세 3.4) */
    uint8_t locked;             /* a const flat literal (명세 4.3) */
} sf_List;

typedef struct sf_DEntry {
    struct sf_Str *key;         /* NULL: removed */
    uint32_t hash;
    sf_Value val;
} sf_DEntry;

typedef struct sf_Dict {        /* insertion order kept (Python's compact dict) */
    sf_GC gc;
    sf_DEntry *ents;            /* one allocation: cap entries, then the index */
    uint32_t nents, cap;        /* entries used (removed ones included), allocated */
    uint32_t count;             /* live keys */
    int32_t *index;             /* open addressing: entry number + 1, 0 empty */
    uint32_t isize;             /* power of two */
    uint32_t iterating;
    uint8_t locked;
} sf_Dict;
#define SF_DICTBYTES(cap, isize) ((size_t)(cap) * sizeof(sf_DEntry) + (size_t)(isize) * sizeof(int32_t))

typedef struct sf_State sf_State;
struct sf_Proto;
struct sf_Cell;

typedef struct sf_Class {
    sf_GC gc;
    sf_Str *name;
    struct sf_Class *parent;
    sf_Str **fields;            /* slot order, the parent's first */
    uint32_t nfields;
    sf_Dict *slots;             /* field name -> slot number */
    sf_Dict *methods;           /* flat: the parent's copied first (VM개발방향 7.4) */
    sf_Value *defaults;         /* field-default closures, parent first (1.9) */
    uint32_t ndefaults;
    size_t datasize;            /* a host class (and the Sofia classes under it): C data per object */
    void (*datafree)(sf_State *S, void *data);
    uint64_t ver;               /* a number no other class ever gets: the field-site caches (8단계, 1.13) */
} sf_Class;

typedef struct sf_Obj {
    sf_GC gc;
    sf_Class *cls;
    sf_Dict *bound;             /* bound-method cache: e.die == e.die (VM개발방향 7.4) */
    void *native;               /* a host class's C data: a header (sf_api.c), then datasize bytes */
    uint32_t nfields;
    sf_Value fields[];
} sf_Obj;

typedef struct sf_Native sf_Native;
struct sf_Diag;

struct sf_Call {                /* one call of a native function (7.3); sofia.h names it sf_Call */
    sf_Native *fn;
    uint32_t base;              /* the arguments: S->stack[base .. base + nargs) */
    uint32_t nargs;
    const struct sf_Proto *dproto;  /* the calling instruction (NULL: none) and its pc: its diagnostic */
    uint32_t dpc;                   /* record is sf_calldiag(c), looked up only when a message needs it;
                                       so are the name and receiver messages use (sf_calldisplay) */
    /* host functions (sf_api.c, 7.4) */
    sf_State *S;
    uint32_t first, n;          /* the arguments the host sees (a method's self left out) */
    uint32_t result;            /* the slot sf_ret writes */
    uint8_t nret;               /* 1: a value was returned */
};

/* A native function reads its arguments from the stack, writes its results from S->stack[c->base] on
   (sf_growtop(S, c->base + n) first when there are more results than arguments: it makes the slots live
   for the GC, as nil) and returns how many. The stack can move whenever the function allocates or calls:
   index it through S->stack every time. */
typedef uint32_t (*sf_NativeFn)(sf_State *S, sf_Call *c);

struct sf_Native {              /* a registration descriptor (VM개발방향 3.1) */
    sf_GC gc;                   /* flags: 1 a ':' function, 2 a module value checking its receiver,
                                   4 a host class's method (self is argument 0) */
    sf_Str *name;
    sf_Str *display;            /* 'math.floor', 's:upper', 'Circle.setXY' */
    sf_Str *sig;                /* host functions: the signature; NULL: unchecked (and the standard library) */
    sf_NativeFn fn;             /* sf_hostcall for a host function */
    sf_CFunction hostfn;        /* the host's function (sofia.h) */
    struct sf_Class *owner;     /* a host class's method: its class (self must be one of its objects) */
    sf_Str *bound;              /* here(): the folder of the module it belongs to ('lib/fx/'; 명세 7.3) */
};
#define SF_NMETHOD 4

typedef struct sf_Bound {
    sf_GC gc;
    sf_Value obj;
    sf_Value method;
} sf_Bound;

typedef struct sf_Colon {       /* GETCOLON's function, waiting for its receiver (internal) */
    sf_GC gc;
    sf_Native *fn;
} sf_Colon;

typedef struct sf_Cell {        /* an upvalue (1.6) */
    sf_GC gc;
    uint32_t slot;              /* open: the value-stack slot (stack numbers, not addresses: 1.3) */
    uint8_t open;
    sf_Value closed;
    struct sf_Cell *nextopen;
} sf_Cell;

typedef struct sf_Closure {
    sf_GC gc;
    struct sf_Proto *proto;
    uint32_t nups;
    sf_Cell *ups[];
} sf_Closure;

/* ---------------------------------------------------------------- loaded programs (.sfc, 바이트코드.md 5장)

   A program is one GC object holding its string table and modules; a module holds its function tree.
   Every array is allocated with its count already set and zero-filled, so a file refused half-way is
   ordinary garbage. */

enum { SF_UPREG, SF_UPUP, SF_UPCLASS };                 /* upvalue kinds (5.4) */
enum { SF_REFNONE, SF_REFEXPR, SF_REFNAME, SF_REFFIELD };  /* diagnostic references (5.5) */

#define SF_PREST   1            /* prototype flags */
#define SF_PMETHOD 2
#define SF_PHIDDEN 4            /* a field-default function (1.9) */

typedef struct sf_UpDesc {
    sf_Str *name;
    uint16_t idx;
    uint8_t kind;
} sf_UpDesc;

typedef struct sf_Member {      /* a class field (n: has a default) or method (n: its prototype) */
    sf_Str *name;
    uint32_t n;
} sf_Member;

typedef struct sf_ClassDesc {
    sf_Str *name;
    uint32_t line;
    uint8_t has_parent;
    uint32_t nfields, nmethods, ndefaults;
    sf_Member *fields;          /* own fields */
    sf_Member *methods;
    uint32_t *defaults;         /* field-default prototypes, run in order */
} sf_ClassDesc;

typedef struct sf_Ref {         /* what a message shows of an expression (2.3) */
    sf_Str *name;               /* REFNAME, REFFIELD */
    sf_Str *text;               /* source text; NULL: 'x' */
    uint8_t kind;
} sf_Ref;

typedef struct sf_Diag {
    uint32_t pc, line;
    sf_Ref subject, func;
    sf_Str *name, *recv;
    uint8_t cls;
} sf_Diag;

/* One field site's cache (1.13, 8단계): RAM beside the prototype, never in the code, no GC pointers.
   Every hit is checked against the value itself, so a stale entry only misses. */
#ifndef SF_MWAYS
#define SF_MWAYS 4                  /* methods: classes remembered per site (inherit.sf has three) */
#endif
typedef struct sf_FCache {
    int32_t slot;                   /* an object's field: the slot found last; good when the class's field at
                                       that slot has the site's name. -1: none */
    uint32_t dict;                  /* a dict: the entry found last + 1; good when its key is the name. 0: none */
    uint64_t ver[SF_MWAYS];         /* methods: a class's ver (0: none) ... */
    uint32_t idx[SF_MWAYS];         /* ... and the entry of the method in that class's methods dict, which
                                       never changes once the class is made */
    uint32_t next;                  /* the way to replace next */
} sf_FCache;

typedef struct sf_Proto {
    sf_GC gc;
    struct sf_Module *module;
    sf_Str *name;               /* NULL: a module body */
    sf_Str *display;            /* '<main>', 'f', 'Unit.hit' */
    uint32_t line;
    uint8_t nparams, flags, nregs;
    uint32_t ncode, nconsts, nfields, nupvals, nprotos, nclasses, ndiag;
    uint32_t *code;
    uint32_t *lines;            /* one per instruction */
    sf_Value *consts;           /* numbers and strings */
    sf_Str **fields;            /* field sites */
    sf_UpDesc *upvals;
    struct sf_Proto **protos;
    sf_ClassDesc *classes;
    sf_Diag *diag;              /* sorted by pc; an instruction without one has its line only (5.5) */
    sf_FCache *fcache;          /* one per field site, made at the first use (NULL: not yet, or no memory) */
    uint8_t nocache;            /* no memory for fcache: run without it */
} sf_Proto;

/* The field sites that have a cache: an instruction names its site in an 8-bit operand (B or C), so a file's
   longer table (the loader checks only that it fits in the file) needs no more, and 256 caches cannot
   overflow a 32-bit size_t. */
#define sf_ncache(p) ((p)->nfields < 256u ? (p)->nfields : 256u)

typedef struct sf_Import {
    sf_Str *label;              /* 'geom.dist' */
    sf_Str *target, *key;       /* kind 1: module and member names */
    sf_Value value;             /* kind 1: the member, found when the file is loaded */
    uint32_t mod, slot;         /* kind 0 */
    uint8_t kind;               /* 0: a Sofia module's slot, 1: a standard or host module's member */
} sf_Import;

typedef struct sf_Module {
    sf_GC gc;
    struct sf_Program *prog;
    sf_Str *name, *file;
    uint32_t nslots, ndeps, nimports, nsymbols;
    sf_Str **slotnames;
    sf_Value *slots;            /* UNINIT until set */
    int32_t mainslot;           /* -1: no func main */
    uint32_t *deps;             /* module numbers, initialized first (1.8) */
    sf_Import *imports;
    sf_Str **symbols;           /* 'print', 'math.floor' */
    sf_Value *symvals;          /* found when the file is loaded */
    sf_Proto *proto;
    uint8_t executed;
} sf_Module;

typedef struct sf_Program {
    sf_GC gc;
    uint32_t nstrs, nmods;
    sf_Str **strs;
    sf_Module **mods;           /* 0: the start file */
} sf_Program;

#define SF_O(p) ((sf_GC *)(p))

/* ---------------------------------------------------------------- the state */

typedef struct sf_Jmp {
    jmp_buf b;
    struct sf_Jmp *prev;
} sf_Jmp;

typedef struct sf_Frame {       /* a Sofia function running (바이트코드.md 1.3) */
    sf_Closure *cl;
    uint32_t base;              /* register 0's stack slot */
    uint32_t pc;                /* the next instruction */
    uint32_t top;               /* the end of the open results (a stack slot) */
    uint32_t ret_a;             /* where the results go in the caller (a register of the caller) */
    int32_t ret_c;              /* the call's C: 0 every result, otherwise count + 1 */
    uint8_t hidden;             /* a field-default function: not in tracebacks (1.9) */
    uint8_t entry;              /* the frame a C call started: its RETURN leaves that loop (1.12) */
    uint8_t counted;            /* counts toward the depth limit */
    uint8_t ctor;               /* an init called by CALL on a class: RETURN gives the object */
    sf_Value obj;               /* that object */
} sf_Frame;

typedef struct sf_Record {      /* a live for … in loop (1.10) */
    sf_Value target;
    uint32_t frame;             /* the frame number that runs the loop */
} sf_Record;

typedef void (*sf_MarkRoots)(sf_State *S, void *ud);
typedef int (*sf_ToStrHook)(sf_State *S, sf_Obj *o, sf_Str **out);   /* obj toStr method (VM, 7.3) */

struct sf_State {
    sf_Alloc alloc;
    void *ud;
    size_t bytes, aux_bytes, next_gc;
    sf_GC *objects;
    sf_Value *temps;            /* values C code holds across allocations */
    uint32_t ntemps, captemps;
    sf_GC **gray;               /* the mark stack (no C recursion) */
    uint32_t ngray, capgray;
    int nogc;                   /* > 0: no collection now */
    uint8_t gcoverflow;         /* the mark stack could not grow: objects marked 2 wait for traversal */
    sf_MarkRoots mark_roots;    /* the VM's roots: stack, frames, modules (7.3) */
    void *mark_ud;
    sf_ToStrHook tostr_hook;
    sf_Dict *global;            /* 명세 4.6 */
    sf_Jmp *jmp;                /* the innermost protection point */
    sf_Str *error;              /* the message being thrown */
    sf_Str *oom;                /* 'not enough memory', made in advance */
#if SF_STOPCHECK
    sf_Str *stopped_msg;        /* 'program stopped by host', made in advance */
#endif
    sf_Str *s_tostr;            /* the method name 'toStr' */
    sf_Dict *builtins;          /* pre-declared names: standard functions, global, host values (명세 7.3) */
    sf_Dict *bmodules;          /* pre-declared modules: name -> member dict (str, list, dict, math, host tables) */
    sf_Dict *hostmods;          /* modules for import: json, os and host modules (name -> member dict) */
    sf_Dict *colon[3];          /* functions for ':' by receiver type: str, list, dict (GETCOLON) */
    sf_List *colonnames;        /* GETCOLON's 30 names as strings (4.2) */
    sf_Value colontab[3][30];   /* GETCOLON's function by receiver (str, list, dict) and name number (SF_NCOLON);
                                   nil: none. The values are in colon[] too (the GC sees them there) */
    sf_Str *s_x;                /* "x": a source text that is not known (2.3) */
    sf_Str *s_init;             /* the method name 'init' */
    sf_List *hostapi;           /* one line per host registration: the .sfc host API hash (5장) */
    uint8_t libsready;          /* the standard names are all in (sf_openlibs finished) */
    void *rng;                  /* math.random's generator (sf_std.c), made at its first use */
    size_t rngsize;
    /* the host API (sf_api.c, 7.4) */
    uint32_t apibase;           /* where the host's stack starts in the current context */
    sf_Value *refs;             /* sf_ref: the values the host keeps (reference r at r - 1; sf_api.c) */
    uint32_t nrefs, caprefs;
    int32_t freeref;            /* -1: none */
    /* the VM (sf_vm.c, 7.3) */
    sf_Value *stack;            /* every frame's registers, one array (1.3) */
    uint32_t stacksize;
    uint32_t stacktop;          /* the live part: [0, stacktop) is marked by the GC */
    sf_Frame *frames;
    uint32_t nframes, capframes;
    uint32_t depth;             /* counted frames (the limit SF_MAX_DEPTH, 명세 1000) */
    uint32_t ccalls;            /* VM loops inside one another (C stack, SF_MAX_CCALLS) */
    uint64_t steplimit;         /* tests (7.5): instructions before 'step budget used up' (0: none run) ... */
    uint8_t limited;            /* ... when this is 1; 0: no limit */
    uint64_t steps;             /* instructions run so far, every loop together (sfc_tests.BudgetVM) */
    sf_Cell *openups;           /* open upvalue cells, highest slot first */
    sf_Record *records;
    uint32_t nrecords, caprecords;
    sf_Program *program;        /* the program being run */
    uint8_t errfatal;           /* the error being thrown is a damaged-file one: pcall passes it on */
#ifdef SF_LOOP_SERVICE
    uint8_t service_count;
#endif
    volatile uint8_t stop_req;  /* sf_request_stop: set from another core or ISR (SF_STOPCHECK) */
    uint8_t stopped;            /* 1: the last run ended because of stop_req */
    uint8_t stubcalled;         /* a standard function not written yet was called (tests; 7.4) */
    uint8_t stubmark;           /* tests: such a call also writes a mark into the output */
    sf_Write write;             /* print's output (default: stdout) */
    void *write_ud;
    uint32_t ncollect;          /* collections so far (tests) */
    uint64_t classver;          /* the last sf_Class.ver given */
#if SF_OPCOUNT
    uint64_t opcount[128];      /* instructions run, by number (a measuring build: bench/bench.py) */
#endif
    struct {                    /* verifier counters (tests, 바이트코드.md 6장) */
        uint32_t funcs;
        uint64_t ins, states;
        size_t peak;            /* the most bytes the verifier held at once */
    } vstats;
};

/* memory (sf_state.c) */
void *sf_realloc(sf_State *S, void *p, size_t oldsize, size_t newsize);
#define sf_free(S, p, size) sf_realloc((S), (p), (size), 0)
/* non-GC auxiliary memory (gray stack, field caches, file buffers): tracked for sf_memused without
   triggering GC or affecting S->bytes >= S->next_gc pacing */
static inline void *sf_auxalloc(sf_State *S, void *p, size_t oldsize, size_t newsize) {
    void *q = S->alloc(S->ud, p, oldsize, newsize);
    if (newsize == 0)
        S->aux_bytes -= oldsize;
    else if (q != NULL)
        S->aux_bytes += newsize - oldsize;
    return q;
}
sf_GC *sf_newgc(sf_State *S, int type, size_t size);
size_t sf_mulsize(sf_State *S, size_t n, size_t size);         /* n * size, or 'not enough memory' */
size_t sf_addsize(sf_State *S, size_t a, size_t b);            /* a + b, or 'not enough memory' */
uint32_t sf_growcap(sf_State *S, uint32_t cap, uint64_t want, uint32_t first, size_t elem);
                                                /* doubled until >= want; the bytes fit in size_t */

/* errors: a message and a jump to the innermost protection point (7.3 adds the VM's unwinding) */
void sf_throw(sf_State *S, sf_Str *msg);
void sf_throwfatal(sf_State *S, sf_Str *msg);                   /* a damaged file: pcall passes it on */
#if SF_STOPCHECK
SF_NOINLINE void sf_stopnow(sf_State *S);                       /* host-requested stop (fatal, no alloc) */
#endif
void sf_rethrow(sf_State *S);                                   /* S->error again, its kind kept */
void sf_throwf(sf_State *S, const char *fmt, ...);

/* formatted messages: %s C string, %S sf_Str (all its bytes), %d int, %u unsigned, %I int64_t,
   %x uint32_t as 8 hex digits, %c a char, %% */
sf_Str *sf_fmt(sf_State *S, const char *fmt, ...);
sf_Str *sf_vfmt(sf_State *S, const char *fmt, va_list ap);

/* a protection point for C callers: 0, or 1 with the message in S->error (temporary roots restored) */
typedef void (*sf_PFunc)(sf_State *S, void *ud);
int sf_protect(sf_State *S, sf_PFunc f, void *ud);

/* temporary roots: push what C code must keep while it allocates, pop when done */
void sf_pushtemp(sf_State *S, sf_Value v);
#define sf_poptemp(S, n) ((S)->ntemps -= (n))
#define sf_pushobj(S, o) sf_pushtemp((S), sf_boxptr(SF_TFUNC, (o)))   /* any GC object (never a value) */

/* gc (sf_gc.c) */
void sf_collect(sf_State *S);
void sf_markvalue(sf_State *S, sf_Value v);
void sf_markobj(sf_State *S, sf_GC *o);
void sf_freeobj(sf_State *S, sf_GC *o);

/* strings (sf_obj.c) */
sf_Str *sf_newstr(sf_State *S, const char *s, size_t len);
sf_Str *sf_newcstr(sf_State *S, const char *s);
sf_Str *sf_newstrraw(sf_State *S, size_t len);                /* fill data[0..len), then sf_strfix */
void sf_strfix(sf_Str *s);
uint32_t sf_hashbytes(const char *s, size_t len);
int sf_streq(const sf_Str *a, const sf_Str *b);
/* 64 code points span at most 256 bytes, so the last start fits in a byte.
   The first code point of a block is always at offset zero. */
static inline size_t sf_offsetblocks(uint32_t n) { return n / 64 + (n % 64 != 0); }
static inline size_t sf_offsetbytes(uint32_t n) { return sf_offsetblocks(n) * sizeof(uint32_t) + n; }
uint32_t sf_charoffset(sf_State *S, sf_Str *s, uint32_t i);   /* byte offset of character i (i <= nchars) */
#define sf_vstr(s) sf_boxptr(SF_TSTR, (s))
#define sf_asstr(v) ((sf_Str *)sf_ptr(v))

/* lists */
sf_List *sf_newlist(sf_State *S, uint32_t cap);
void sf_listpush(sf_State *S, sf_List *l, sf_Value v);
void sf_listinsert(sf_State *S, sf_List *l, uint32_t i, sf_Value v);
sf_Value sf_listremove(sf_List *l, uint32_t i);
#define sf_vlist(l) sf_boxptr(SF_TLIST, (l))
#define sf_aslist(v) ((sf_List *)sf_ptr(v))

/* dicts */
sf_Dict *sf_newdict(sf_State *S, uint32_t cap);
sf_Value *sf_dictget(sf_Dict *d, const sf_Str *key);          /* NULL: no such key */
sf_Value *sf_dictgetb(sf_Dict *d, const char *s, size_t len);  /* the same, the key as bytes */
void sf_dictset(sf_State *S, sf_Dict *d, sf_Str *key, sf_Value v);
int sf_dictremove(sf_Dict *d, const sf_Str *key);
sf_DEntry *sf_dictnext(sf_Dict *d, uint32_t *i);             /* *i = 0 to start; NULL at the end */
#define sf_vdict(d) sf_boxptr(SF_TDICT, (d))
#define sf_asdict(v) ((sf_Dict *)sf_ptr(v))

/* classes and objects */
sf_Class *sf_newclass(sf_State *S, sf_Str *name, sf_Class *parent);
void sf_classaddfield(sf_State *S, sf_Class *c, sf_Str *name);
void sf_classadddefault(sf_State *S, sf_Class *c, sf_Value fn);   /* a field-default closure (1.9) */
int sf_classslot(sf_Class *c, const sf_Str *name);              /* -1: no such field */
sf_Obj *sf_newinstance(sf_State *S, sf_Class *c);
#define sf_vclass(c) sf_boxptr(SF_TCLASS, (c))
#define sf_asclass(v) ((sf_Class *)sf_ptr(v))
#define sf_vobj(o) sf_boxptr(SF_TOBJ, (o))
#define sf_asobj(v) ((sf_Obj *)sf_ptr(v))

/* func values */
sf_Native *sf_newnative(sf_State *S, sf_Str *name, sf_Str *display, sf_NativeFn fn, sf_Str *sig);
sf_Bound *sf_newbound(sf_State *S, sf_Value obj, sf_Value method);
sf_Closure *sf_newclosure(sf_State *S, sf_Proto *p, uint32_t nups);
sf_Cell *sf_newcell(sf_State *S, uint32_t slot);
#define sf_vfunc(p) sf_boxptr(SF_TFUNC, (p))
#define sf_objtype(v) (((sf_GC *)sf_ptr(v))->type)
#define sf_isfunc(v) sf_istag((v), SF_TFUNC)

/* operations (sf_ops.c) */
const char *sf_typename(sf_Value v);                           /* 'nil' 'bool' 'num' 'str' 'list' 'dict' 'func' 'class' 'obj' */
int sf_equal(sf_State *S, sf_Value a, sf_Value b);              /* == (명세 3.9) */
sf_Str *sf_tostr(sf_State *S, sf_Value v);                      /* toStr (표준함수 2) */
int sf_fmtnum(double x, char *buf, size_t size);                /* '%.14g', inf, -inf, nan */
int sf_exactdigits(double x, char *digits, int *X);             /* exact digits of |x| (digits: 800) */
double sf_strtod(sf_State *S, const char *s, size_t n);         /* locale-independent strtod on '.' token */

/* a growing byte buffer (not GC memory) */
typedef struct sf_Buf {
    char *p;
    size_t n, cap;
} sf_Buf;
void sf_bufadd(sf_State *S, sf_Buf *b, const char *s, size_t n);
#define sf_bufaddc(S, b, s) sf_bufadd((S), (b), (s), strlen(s))
void sf_buffree(sf_State *S, sf_Buf *b);

/* the standard names and host registration (sf_lib.c) */
void sf_openlibs(sf_State *S);                                  /* once; sf_load and sf_regfunc call it */
sf_NativeFn sf_basefn(const char *name);                        /* the basic functions (sf_base.c) */
int sf_patherr(const char *p, size_t n, size_t *at);   /* here()'s path rules (herepath.py path_error): 0 ok, else a reason */
sf_NativeFn sf_stdfn(const char *module, const char *name);     /* the standard modules (sf_std.c) */
sf_NativeFn sf_patfn(const char *name);                         /* patterns and format (sf_pat.c) */
sf_NativeFn sf_jsonfn(const char *name);                        /* json.encode, json.decode (sf_json.c) */
sf_NativeFn sf_osfn(const char *name);                          /* os.time, os.date, ... (sf_os.c) */
sf_NativeFn sf_bitfn(const char *name);                         /* bit.band, ... (sf_bit.c) */
sf_NativeFn sf_filefn(const char *name);                        /* file.read, ... (sf_file.c) */
int64_t sf_needint(sf_State *S, sf_Call *c, sf_Value v, uint32_t i, int nonneg);  /* an integer argument */
void sf_checkpath(sf_State *S, const sf_Str *p, const sf_Str *where);  /* here()'s path rules; where NULL: here */
void sf_arity(sf_State *S, sf_Call *c, uint32_t n, uint32_t lo, int64_t hi);   /* the standard functions' */
sf_Value sf_needarg(sf_State *S, sf_Call *c, sf_Value v, uint32_t i, int tag, const char *what);   /* checks */
uint32_t sf_ret1(sf_State *S, sf_Call *c, sf_Value v);           /* one result at c->base (sf_std.c) */
double sf_monotonic(void);                                       /* seconds from a fixed point (sf_clock.c, os) */
double sf_cputime(void);                                         /* the process's CPU seconds (sf_clock.c) */
int sf_localtime(int64_t t, void *tm);                           /* local time into a struct tm; 0: cannot */
int sf_regfunc(sf_State *S, const char *name, sf_NativeFn fn, const char *sig);
                                    /* 0, -1 the name is taken, -2 a bad signature (명세 10.1) */
uint32_t sf_hostapihash(sf_State *S);
uint32_t sf_crc32(uint32_t crc, const void *p, size_t n);
int sf_nametaken(sf_State *S, const sf_Str *name);              /* 명세 7.3: a built-in or a module */
int sf_validsig(const char *sig);                                /* native.py parse_sig */

/* the host API (sf_api.c) */
uint32_t sf_hostcall(sf_State *S, sf_Call *c);                  /* a host function's sf_NativeFn */
void sf_objfree(sf_State *S, sf_Obj *o);                         /* an object's C data (sf_freeobj) */
void sf_objnew(sf_State *S, sf_Obj *o);                          /* its C data, zeroed (sf_newinstance) */
int sf_utf8ok(const uint8_t *s, size_t n);                       /* Python's strict decoder (sf_load.c) */

/* the VM (sf_vm.c) */
void sf_checkstack(sf_State *S, uint64_t need);                 /* stacksize >= need */
void sf_growtop(sf_State *S, uint64_t end);                    /* [stacktop, end) live, as nil */
uint32_t sf_callslot(sf_State *S, uint32_t fslot, uint32_t nargs);   /* f at fslot, args after it; results
                                                                   from fslot on; returns how many */
void sf_run(sf_State *S, sf_Program *pr);                        /* module bodies, then main (명세 7.6) */
void sf_rterror(sf_State *S, const char *fmt, ...);             /* 'file:line: ' + msg, the current line */
void sf_rterror_at(sf_State *S, uint32_t line, const char *fmt, ...);
void sf_fatal(sf_State *S, const char *msg);                     /* 'bytecode file is damaged: ' + msg */
void sf_writes(sf_State *S, const char *s, size_t n);
void sf_vminit(sf_State *S);                                    /* sf_openlibs calls it */
void sf_vmreset(sf_State *S);                                   /* after an error reached the top */
uint32_t sf_pcallslot(sf_State *S, uint32_t fslot, uint32_t nargs, int *ok);
int sf_vmprotect(sf_State *S, sf_PFunc f, void *ud);             /* 0, or 1 with the VM back as it was */
int sf_vmpcall(sf_State *S, uint32_t fslot, uint32_t nargs, const char *method);
                                    /* the host's calls: one value left at fslot (a result or the message) */
int sf_vmerror_line(sf_State *S, uint32_t level, sf_Str **file, uint32_t *line);
sf_Str *sf_traceback(sf_State *S, sf_Str *msg);                  /* 표준함수 traceback */

/* .sfc files (sf_load.c, sf_verify.c): both throw 'bytecode file ...' messages */
sf_Program *sf_load(sf_State *S, const void *data, size_t size);  /* the result is not rooted */
void sf_verify(sf_State *S, sf_Proto *p);
const sf_Diag *sf_finddiag(const sf_Proto *p, uint32_t pc);      /* NULL: line only */
#define sf_calldiag(c) ((c)->dproto != NULL ? sf_finddiag((c)->dproto, (c)->dpc) : NULL)   /* sf_Call's record */

/* The name a native's messages use: 'print', 'math.floor', and for a str/list/dict function (flags bit 1,
   called only by CALLM) the colon call's 's:upper' from the calling instruction's record. The receiver's
   source: a colon call's from that record, 'x' when not known. Looked up only when a message needs them,
   not on every call (8단계) */
static inline sf_Str *sf_calldisplay(sf_State *S, const sf_Call *c) {
    const sf_Diag *d;
    if ((((const sf_GC *)c->fn)->flags & 1) == 0)
        return c->fn->display;
    d = sf_calldiag(c);
    return d != NULL && d->name != NULL ? d->name : S->s_x;
}

static inline sf_Str *sf_callrecv(sf_State *S, const sf_Call *c) {
    const sf_Diag *d;
    if ((((const sf_GC *)c->fn)->flags & 1) == 0)
        return S->s_x;
    d = sf_calldiag(c);
    return d != NULL && d->recv != NULL ? d->recv : S->s_x;
}

#endif
