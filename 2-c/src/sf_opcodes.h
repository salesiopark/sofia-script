/* Instruction words (바이트코드.md 4장), the same table as 1-bytecode/sofiavm/encode.py.

    bit  0..6   op   (7 bits, 128 codes; 65 used)
    iABC        A 7..14 (8)   k 15 (1)   B 16..23 (8)   C 24..31 (8)
    iABx        A 7..14 (8)   Bx 15..31 (17, unsigned)
    isJ         sJ 7..31 (25, signed: stored as sJ + SF_MAX_SJ)

   X(name, fields, kinds): fields in operand order (A, B, C, k, X = Bx, J = sJ), kinds as in verify.py
   (r register, k constant, u upvalue, m module slot, i import, s symbol, f field site, p inner prototype,
   c class description, j jump, n plain number, ? register or constant by the k flag). */
#ifndef SF_OPCODES_H
#define SF_OPCODES_H

#include <stdint.h>

#define SF_OPCODES(X)                                                       \
    X(MOVE, "AB", "rr")             X(LOADK, "AX", "rk")                    \
    X(LOADNIL, "AB", "rn")          X(LOADBOOL, "AB", "rn")                 \
    X(LOADUNINIT, "A", "r")         X(GETUPVAL, "AB", "ru")                 \
    X(SETUPVAL, "AB", "ru")         X(GETMOD, "AX", "rm")                   \
    X(SETMOD, "AX", "rm")           X(GETIMPORT, "AX", "ri")                \
    X(GETBUILTIN, "AX", "rs")       X(CHKINIT, "A", "r")                    \
    X(ADD, "ABC", "rrr")            X(SUB, "ABC", "rrr")                    \
    X(MUL, "ABC", "rrr")            X(DIV, "ABC", "rrr")                    \
    X(IDIV, "ABC", "rrr")           X(MOD, "ABC", "rrr")                    \
    X(UNM, "AB", "rr")              X(NOT, "AB", "rr")                      \
    X(EQ, "ABCk", "rrrn")           X(LT, "ABCk", "rrrn")                   \
    X(LE, "ABCk", "rrrn")           X(TOSTR, "AB", "rr")                    \
    X(CONCAT, "ABC", "rrn")         X(JMP, "J", "j")                        \
    X(TEST, "Ak", "rn")             X(TESTSET, "ABk", "rrn")                \
    X(TESTNIL, "Ak", "rn")          X(CLOSE, "A", "r")                      \
    X(FORPREP, "AX", "rj")          X(FORLOOP, "AX", "rj")                  \
    X(ITERPREP1, "AX", "rj")        X(ITERPREP2, "AX", "rj")                \
    X(ITERNEXT, "AX", "rj")         X(ITEREND, "A", "r")                    \
    X(NEWLIST, "AB", "rn")          X(NEWDICT, "AB", "rn")                  \
    X(SETLIST, "AB", "rn")          X(DICTADD, "ABCk", "r?rn")              \
    X(LOCK, "A", "r")               X(CHKCONST, "A", "r")                   \
    X(CLOSURE, "AX", "rp")          X(CLASS, "AX", "rc")                    \
    X(GETINDEX, "ABC", "rrr")       X(SETINDEX, "ABC", "rrr")               \
    X(GETFIELD, "ABC", "rrf")       X(SETFIELD, "ABC", "rfr")               \
    X(GETSLOT, "ABC", "rrn")        X(SETSLOT, "ABC", "rnr")                \
    X(CALL, "ABC", "rnn")           X(GETMETHOD, "ABC", "rrf")              \
    X(GETCOLON, "ABC", "rrn")       X(GETSUPER, "AX", "rk")                 \
    X(CALLM, "ABC", "rnn")          X(RETURN, "AB", "rn")                   \
    /* format 2 (바이트코드.md 9.3): R(B) and a number constant K(C) */      \
    X(ADDK, "ABCk", "rrkn")         X(SUBK, "ABCk", "rrkn")                 \
    X(MULK, "ABCk", "rrkn")         X(DIVK, "ABCk", "rrkn")                 \
    X(IDIVK, "ABCk", "rrkn")        X(MODK, "ABCk", "rrkn")                 \
    X(EQK, "ABCk", "rrkn")          X(LTK, "ABCk", "rrkn")                  \
    X(LEK, "ABCk", "rrkn")

enum {
#define SF_OPENUM(name, fields, kinds) SF_OP_##name,
    SF_OPCODES(SF_OPENUM)
#undef SF_OPENUM
    SF_NOPS                                 /* 65 */
};

#define SF_MAX_BX ((1 << 17) - 1)
#define SF_MAX_SJ ((1 << 24) - 1)
#define SF_NCOLON 30                        /* GETCOLON's fixed name table (4.2) */

typedef struct sf_OpInfo {
    const char *name;
    const char *fields;
    const char *kinds;
} sf_OpInfo;

extern const sf_OpInfo sf_opinfo[SF_NOPS];
extern const char *const sf_colonnames[SF_NCOLON];

/* One decoded instruction: the operands in field order, as encode.decode gives them. */
typedef struct sf_Ins {
    int op;
    int n;
    int64_t v[4];
} sf_Ins;

static inline void sf_decode(uint32_t w, sf_Ins *ins) {
    const char *f = sf_opinfo[w & 0x7F].fields;
    ins->op = (int)(w & 0x7F);
    ins->n = 0;
    ins->v[0] = ins->v[1] = ins->v[2] = ins->v[3] = 0;     /* operands the instruction does not have */
    for (; *f; f++) {
        int64_t x;
        switch (*f) {
        case 'A': x = (w >> 7) & 0xFF; break;
        case 'k': x = (w >> 15) & 1; break;
        case 'B': x = (w >> 16) & 0xFF; break;
        case 'C': x = (w >> 24) & 0xFF; break;
        case 'X': x = (w >> 15) & SF_MAX_BX; break;
        default:  x = (int64_t)(w >> 7) - SF_MAX_SJ; break;     /* J */
        }
        ins->v[ins->n++] = x;
    }
}

#endif
