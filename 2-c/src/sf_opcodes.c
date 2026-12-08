/* The instruction table (sf_opcodes.h) and GETCOLON's fixed name table (바이트코드.md 4.2). */
#include "sf_opcodes.h"

const sf_OpInfo sf_opinfo[SF_NOPS] = {
#define SF_OPINFO(name, fields, kinds) {#name, fields, kinds},
    SF_OPCODES(SF_OPINFO)
#undef SF_OPINFO
};

/* new names go at the end; renumbering means a new .sfc format (5장) */
const char *const sf_colonnames[SF_NCOLON] = {
    "code", "contains", "copy", "endsWith", "filter", "format", "get", "gsub", "has", "indexOf",
    "insert", "join", "keys", "lower", "map", "match", "matchAll", "pick", "pop", "push",
    "remove", "rep", "replace", "shuffle", "slice", "sort", "split", "startsWith", "trim", "upper",
};
