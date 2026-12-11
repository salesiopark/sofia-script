/* SofiaScript build settings (VM개발방향 3장). Change them with -D on the compiler line. */
#ifndef SFCONF_H
#define SFCONF_H

/* Optional board/host header included before the defaults below, e.g. -DSF_USER_H='"rp_seed.h"' to
   declare functions referenced by SF_SEED() without implicit-declaration errors. */
#ifdef SF_USER_H
#include SF_USER_H
#endif

/* The top 16 bits every heap pointer has on this platform. Values keep only the low 48 bits of a pointer
   (NaN-boxing, VM개발방향 5장). 0 on Windows, Linux, macOS and 32-bit boards. Android 11+ ARM64 heap
   pointers carry a fixed tag in the top byte (0xB400). An allocation with other top bits is refused. */
#ifndef SF_PTR_HIGH
#define SF_PTR_HIGH 0
#endif

/* 1: collect garbage before every allocation. For tests: finds values that C code forgot to protect. */
#ifndef SF_GC_STRESS
#define SF_GC_STRESS 0
#endif

/* 1: count the instructions run, by name (bench/bench.py --opcount; tools/sofia.c writes the counts). */
#ifndef SF_OPCOUNT
#define SF_OPCOUNT 0
#endif

/* First collection after this many bytes; later ones when the heap has doubled. */
#ifndef SF_GC_FIRST
#define SF_GC_FIRST (256 * 1024)
#endif

/* Sofia call depth (명세 5.5). */
#ifndef SF_MAX_DEPTH
#define SF_MAX_DEPTH 1000
#endif

/* 1: leave a standard module that a file imports out of this build (a board without a calendar clock, a host
   that gives no time; a host with no use for JSON). A program that uses one of its names is refused when it
   is loaded: 'bytecode file needs module 'os', which this host does not provide'. An import whose names
   are never used leaves nothing in the .sfc file and runs. The name stays reserved: a host module cannot
   take it (명세 7.3). Without os the build calls no clock: see SF_SEED. */
#ifndef SF_NO_OS
#define SF_NO_OS 0
#endif
#ifndef SF_NO_JSON
#define SF_NO_JSON 0
#endif
/* 1: leave the module file out (a board without a file system, a host that must not touch files). */
#ifndef SF_NO_FILE
#define SF_NO_FILE 0
#endif

/* SF_SEED(): the seed (an unsigned integer) of math.random before the program calls math.randomSeed. Not
   set: the time, as the reference; with SF_NO_OS, 0 (the same numbers every run). A board can give its own,
   e.g. -D'SF_SEED()=board_noise()'. */

/* VM loops inside one another: a C function calling Sofia (toStr methods, map, pcall, field defaults)
   starts a loop on the C stack. Sofia-to-Sofia calls do not count here (바이트코드.md 1.3, 1.12). */
#ifndef SF_MAX_CCALLS
#define SF_MAX_CCALLS 200
#endif

/* Deepest nesting of lists and dicts in json.encode / json.decode (표준함수모듈 8.1: 200). Each level
   uses two C stack frames; small-stack MCUs can lower this as a documented host limit. */
#ifndef SF_JSON_DEPTH
#define SF_JSON_DEPTH 200
#endif

/* 1: enable sf_request_stop() checks on backward jumps, loop back-edges, and host-call returns.
   0 by default so PC builds incur zero overhead in the dispatch loop. */
#ifndef SF_STOPCHECK
#define SF_STOPCHECK 0
#endif

#endif
