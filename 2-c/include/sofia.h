/* SofiaScript C API (VM개발방향 3장, 바이트코드.md 8.6). A host includes this header only.
   It compiles as C99, C11 and C++.

   The order of work: make a state, register the host's names (functions, values, tables, modules,
   classes) before any program is compiled or loaded (the compiler checks names, 명세 10장), run a program
   (sf_runbytecode), then call its callbacks (sf_pcallmethod, sf_pcall). The compiler (Python, for now)
   learns the registrations from the host registration list file (sf_hostlist). */
#ifndef SOFIA_H
#define SOFIA_H

#include <stddef.h>
#include <stdint.h>

#include "sfconf.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct sf_State sf_State;
typedef struct sf_Call sf_Call;     /* one call of a host function */
typedef uint64_t sf_Value;          /* a Sofia value; how long one stays good: "values" below */

/* One function for every memory request (Lua's lua_Alloc): newsize 0 frees ptr; otherwise it allocates
   (ptr NULL) or resizes. Returns NULL when there is no memory. */
typedef void *(*sf_Alloc)(void *ud, void *ptr, size_t oldsize, size_t newsize);
typedef void (*sf_Write)(void *ud, const char *s, size_t n);   /* text out (print, sf_hostlist) */
typedef void (*sf_CFunction)(sf_Call *c);                     /* a host function or method */

/* ---------------------------------------------------------------- the state */

/* A new VM. alloc NULL: the C library's realloc/free. Returns NULL without memory. */
sf_State *sf_newstate(sf_Alloc alloc, void *ud);
void sf_close(sf_State *S);
void sf_setwrite(sf_State *S, sf_Write w, void *ud);    /* where print writes; NULL: stdout */
void sf_write(sf_State *S, const char *s, size_t n);   /* write there too (a console host's prompt) */

/* What the functions below that return int give back. */
#define SF_OK     0
#define SF_ERROR  1     /* a Sofia error (no memory too): the message is sf_errormsg(S) */
#define SF_ETAKEN 2     /* registering: the name is a built-in, a standard module or registered already */
#define SF_ESIG   3     /* registering: a bad signature */
#define SF_EBAD   4     /* bad use: registering other bad data (a name Sofia cannot write, a member twice, an
                           unknown parent class) or registering too late; a string that is not UTF-8; a
                           stack without what the call takes; nothing changed */
#define SF_EMEM   5     /* registering: no memory. Nothing was registered: the same call can be tried again */

/* After SF_ERROR, distinguishes the VM's preallocated allocation failure from user text. */
int sf_isoom(const sf_State *S);
/* The message of the last SF_ERROR, until the next call into the state: UTF-8 with a NUL after it. It may
   hold NUL bytes itself (a name from a damaged file): *len (when len is not NULL) is its length. */
const char *sf_errormsg(sf_State *S, size_t *len);

/* ---------------------------------------------------------------- registering (before loading a program)

   Registering is for the host's own code before the first sf_runbytecode: after it, or from inside a host
   function, it is SF_EBAD. Every name (of a function, value, table, module, class, member or field) is one
   Sofia code can write: an ASCII letter or '_', then letters, digits and '_', and not a keyword.

   A signature has one letter per argument (명세 10.1): n num, i integer num (-2^53..2^53), s str,
   b bool, l list, d dict, f func, c class, o obj, a any value (nil too). Letters after '|' may be left out
   (or nil); a final '*' takes any number more. The VM checks the count and the types before the call, with
   the messages of the standard functions; the function itself does not check. A NULL signature: the
   function gets its arguments unchecked and checks them itself. */

typedef struct sf_Reg {             /* a member of a table, a module or a class, or a pre-declared name */
    const char *name;
    sf_CFunction fn;                /* a function, or NULL: a constant */
    const char *sig;                /* the function's signature (NULL: unchecked); a constant: "n" "s" "b" */
    double num;                     /* a num constant (a bool constant: 0 or 1) */
    const char *str;                /* a str constant (UTF-8) */
} sf_Reg;

#define SF_FN(f, sig)         {#f, f, sig, 0, NULL}             /* the C name is the Sofia name */
#define SF_FUNC(name, f, sig) {name, f, sig, 0, NULL}
#define SF_NUM(name, x)       {name, NULL, "n", (x), NULL}
#define SF_STR(name, s)       {name, NULL, "s", 0, (s)}
#define SF_BOOL(name, b)      {name, NULL, "b", (b) ? 1 : 0, NULL}
#define SF_END                {NULL, NULL, NULL, 0, NULL}

/* A pre-declared function: add(1, 2). */
int sf_func(sf_State *S, const char *name, sf_CFunction fn, const char *sig);
/* Pre-declared names, functions and constants, up to SF_END. All or none. */
int sf_regs(sf_State *S, const sf_Reg *list);
/* A pre-declared table of constants and functions: COLORS.yellow (명세 10장). */
int sf_table(sf_State *S, const char *name, const sf_Reg *members);
/* A host module: import physics, then physics.fall(2) (명세 7.3). Its functions are named 'physics.fall'. */
int sf_module(sf_State *S, const char *name, const sf_Reg *members);

typedef struct sf_ClassReg {
    const char *name;
    const char *parent;             /* a host class registered before, or NULL */
    const char *const *fields;      /* field names, NULL-ended; NULL: none */
    const sf_Reg *methods;          /* functions only, up to SF_END. 'init' makes objects (Circle(8)),
                                       'toStr' writes them. A method's signature leaves self out. */
    size_t datasize;                /* bytes of C data each object gets, zero-filled (sf_data, sf_objdata);
                                       0 with a parent: the parent's. Sofia classes that inherit keep it */
    void (*datafree)(sf_State *S, void *data);   /* when an object goes away (also one whose init failed:
                                       its data may still be all zero); NULL with a parent: the parent's,
                                       else it replaces the parent's. It needs C data (SF_EBAD without).
                                       It may call sf_unref and nothing else of this API */
} sf_ClassReg;

int sf_class(sf_State *S, const sf_ClassReg *cr);
/* A host class as a member of a host module registered before (sf_module): import pixel, then pixel.Circle(8).
   Its name is a member name of the module (SF_ETAKEN when the module has it already; SF_EBAD for a module
   not registered or a standard one). A parent is 'Circle' (sf_class) or 'pixel.Image' (this function). */
int sf_moduleclass(sf_State *S, const char *module, const sf_ClassReg *cr);

/* The host registration list file (VM개발방향 3.2): one line per registration, sorted, each ending
   with '\n'. The compiler reads it (1-bytecode/run.py --host-list FILE) to compile for this host.
   SF_OK, SF_EMEM, or SF_EBAD for a NULL w. */
int sf_hostlist(sf_State *S, sf_Write w, void *ud);

/* ---------------------------------------------------------------- running */

/* Reads (and checks: 바이트코드.md 5·6장) a compiled program, then runs it: every module, then the start
   file's main (명세 7.6). The program stays loaded for its callbacks. Calling sf_runbytecode again on the
   same state loads and runs the new program alongside the existing global dict (earlier closures kept via
   sf_ref keep their own module and imports). SF_OK or SF_ERROR; SF_EBAD from inside a host function. */
int sf_runbytecode(sf_State *S, const void *data, size_t size);
/* Load a trusted embedded module from inside a host callback. Its program is
   temporary; keep exports with sf_ref. Returns SF_OK or SF_ERROR (leaving S->error intact). */
int sf_runembedded(sf_Call *c, const void *data, size_t size);

/* Ask a running VM to stop (safe from another core or an interrupt handler; requires SF_STOPCHECK=1 at
   compile time). Checked at backward jumps, loop back-edges, and host-call returns; unwinds as a fatal
   error that pcall cannot catch. sf_stopped returns 1 if the last run ended from a stop request, 0 else. */
void sf_request_stop(sf_State *S);
int sf_stopped(const sf_State *S);

/* ---------------------------------------------------------------- values

   A value stays good while it is kept somewhere the VM sees: an argument of the current host function,
   the host's stack below, or a reference (sf_ref). A value only in a C variable may be freed by the next
   call that makes something. Numbers, booleans and nil need no memory and are always good. */

enum { SF_TYPE_NIL, SF_TYPE_BOOL, SF_TYPE_NUM, SF_TYPE_STR, SF_TYPE_LIST, SF_TYPE_DICT, SF_TYPE_FUNC,
       SF_TYPE_CLASS, SF_TYPE_OBJ };

int sf_type(sf_Value v);
sf_Value sf_number(double x);
sf_Value sf_boolean(int b);
sf_Value sf_nilvalue(void);
double sf_tonumber(sf_Value v);                     /* a num's value; 0 for anything else */
const char *sf_tostring(sf_Value v, size_t *len);   /* a str's bytes (NUL after them); NULL otherwise */
int sf_istrue(sf_Value v);                          /* anything but nil and false */
void *sf_objdata(sf_Value v);                       /* an object's C data; NULL when its class has none */
size_t sf_listlen(sf_Value v);                      /* a list's length; 0 for anything else */
size_t sf_memused(sf_State *S);                     /* bytes the state holds now (its values, stacks, tables) */
sf_Value sf_listget(sf_Value v, size_t i);          /* a list's item i (from 0); nil past the end or not a list */
size_t sf_dictlen(sf_Value v);                      /* a dict's number of keys; 0 for anything else */
/* A dict's keys and values in the order they were put in. Start with *i = 0; each call gives the next key
   (its bytes, a NUL after them; keylen may be NULL) and value and returns 1, then 0 at the end (and for
   anything but a dict). The dict must not change between the calls. Needs no memory. */
int sf_nextkey(sf_Value v, size_t *i, const char **key, size_t *keylen, sf_Value *val);

/* The host's stack. In a host function it starts empty (the arguments are not on it: sf_arg) and goes
   away when the function returns; outside, it starts empty and the host takes off what it put on
   (sf_settop). Inside a host function a call that runs out of memory does not return (the error goes to
   the Sofia code that called the function); outside it gives SF_ERROR. A call that fails with SF_EBAD
   changes nothing. */
int sf_gettop(sf_State *S);
int sf_settop(sf_State *S, int n);                  /* keep the first n (nil added when n is more);
                                                       SF_EBAD for n < 0 */
sf_Value sf_at(sf_State *S, int i);                 /* 0 the first, -1 the top; nil outside */
int sf_push(sf_State *S, sf_Value v);
int sf_pushnum(sf_State *S, double x);
int sf_pushbool(sf_State *S, int b);
int sf_pushnil(sf_State *S);
int sf_pushstr(sf_State *S, const char *s);         /* UTF-8; SF_EBAD when it is not, or NULL */
int sf_pushlstr(sf_State *S, const char *s, size_t n);
int sf_pushdict(sf_State *S);                       /* an empty dict */
int sf_pushlist(sf_State *S);                       /* an empty list */
/* The dict under the top gets [key] = top, which is popped. SF_EBAD (nothing popped): not a dict, a nil
   value (a dict holds none), a const dict, or a new key while a loop goes over the dict. */
int sf_setkey(sf_State *S, const char *key);
/* The list under the top gets the top pushed, which is popped. SF_EBAD (nothing popped): not a list, a
   const list, or a loop goes over it. */
int sf_append(sf_State *S);

/* Calls: the function (or object) and nargs arguments on the top go, and one value comes: the first
   result (nil when there is none), or the error message with SF_ERROR. SF_EBAD: fewer than nargs + 1
   values on the stack. Inside a host function a damaged program file's error and the tests' step budget
   do not come back here: they go on, as Sofia's pcall lets them. */
int sf_pcall(sf_State *S, int nargs);
/* obj.name(args) as Sofia calls it (명세 5.10): a method gets self, a function in a field does not. */
int sf_pcallmethod(sf_State *S, const char *name, int nargs);

/* What obj.name is. A lookup only: it needs no memory and never fails. */
#define SF_MNONE  0     /* not an object, or no such member */
#define SF_MSOFIA 1     /* a method written in Sofia */
#define SF_MHOST  2     /* a host class's method */
#define SF_MFIELD 3     /* a field (it may hold a function) */
int sf_member(sf_State *S, sf_Value obj, const char *name);
/* A registered value onto the stack, by the name Sofia code uses: a pre-declared one ('add', 'Circle') or a
   host module's member ('pixel.Timer'), so a host function can make an object of a host class (push the
   class and the arguments, then sf_pcall). The lookup needs no memory. SF_OK; SF_EBAD (nothing pushed) for
   NULL, a name not registered, or a state that registered nothing yet (the standard names come with the
   first registration). A pre-declared module or table member works too ('math.PI', 'COLORS.yellow').
   Pushing can still fail as every push does (SF_ERROR outside a host function when there is no memory). */
int sf_pushhost(sf_State *S, const char *name);

/* References keep values alive for the host (a callback, an object the host tracks). A reference is 1 or
   more; 0 is never one, so C data that starts zero-filled holds none. sf_ref gives 0 when there is no
   memory (outside a host function; inside, as above, the error goes on). sf_getref of 0 or of a freed
   reference is nil; sf_unref of 0 or of a freed one does nothing. A freed number may come back from a
   later sf_ref. */
int sf_ref(sf_State *S, sf_Value v);
sf_Value sf_getref(sf_State *S, int ref);
void sf_unref(sf_State *S, int ref);

/* ---------------------------------------------------------------- in a host function

   Arguments count from 0 and leave out a method's self. The readers trust the signature; a reader that
   does not match the value (sf_num of a str) is an error naming the host function. */
sf_State *sf_state(sf_Call *c);
int sf_nargs(sf_Call *c);
sf_Value sf_arg(sf_Call *c, int i);                 /* nil past the end */
double sf_num(sf_Call *c, int i);
int64_t sf_int(sf_Call *c, int i);
const char *sf_str(sf_Call *c, int i);              /* UTF-8, NUL after it; it may hold NULs (sf_strlen) */
size_t sf_strlen(sf_Call *c, int i);
const char *sf_cstr(sf_Call *c, int i);             /* a str with no NUL in it (a path), else an error */
const char *sf_path(sf_Call *c, int i);             /* a resource path by here()'s rules (명세 7.3.2, 10.3),
                                                       else 'invalid path ... in NAME; ...' */
int sf_bool(sf_Call *c, int i);
int sf_isnil(sf_Call *c, int i);                    /* left out or nil */
sf_Value sf_self(sf_Call *c);                       /* a method's object */
void *sf_data(sf_Call *c);                          /* a method's object's C data */
void *sf_buffer(sf_Call *c, size_t n);              /* n bytes the VM frees when the call ends, on every way
                                                       (not on the host's stack: sf_settop keeps it) */

/* At most one value comes back (명세 10.1); none called: no value (like print), not nil. */
void sf_ret(sf_Call *c, sf_Value v);
void sf_retnil(sf_Call *c);
void sf_retnum(sf_Call *c, double x);
void sf_retbool(sf_Call *c, int b);
void sf_retstr(sf_Call *c, const char *s);
void sf_retlstr(sf_Call *c, const char *s, size_t n);   /* not UTF-8: 'host function 'f' returned invalid UTF-8';
                                                           NULL (n > 0 for sf_retlstr): an error too */

/* Errors at the calling line. They do not return (free your own memory first, or use sf_buffer). The
   text is printf's. sf_argerror(c, 2, "must be %g or more", lo): 'argument 3 of clampTo must be 5 or more
   (got 2)'. */
#if defined(__GNUC__) || defined(__clang__)
#define SF_PRINTF(a, b) __attribute__((format(printf, a, b)))
#define SF_NORETURN __attribute__((noreturn))
#else
#define SF_PRINTF(a, b)
#define SF_NORETURN
#endif
SF_NORETURN void sf_error(sf_Call *c, const char *fmt, ...) SF_PRINTF(2, 3);
SF_NORETURN void sf_argerror(sf_Call *c, int i, const char *fmt, ...) SF_PRINTF(3, 4);
SF_NORETURN void sf_errorpass(sf_Call *c); /* rethrow S->error intact (preserving OOM and original line) */

#ifdef __cplusplus
}
#endif

#endif
