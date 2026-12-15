/* The host API (sofia.h; VM개발방향 3장, 바이트코드.md 8.6): registering host functions, values, tables,
   modules and classes, running a program, the host's stack, calls and references, and what a host
   function sees (sf_Call). The signature checks and their messages are the reference's (native.py);
   each registration records the line the reference's VM.register_* records (the host API hash, 5.6). */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>

#include "sf_core.h"

/* A call from the host's own code (no protection point) runs under one, and an error comes back as
   SF_ERROR with the VM as it was; from inside a host function (anything the VM runs) an error goes on to
   the VM, which reports it at the calling line. */
static int guard(sf_State *S, sf_PFunc f, void *ud) {
    if (S->jmp != NULL) {
        f(S, ud);
        return SF_OK;
    }
    return sf_vmprotect(S, f, ud) ? SF_ERROR : SF_OK;
}

int sf_isoom(const sf_State *S) {
    return S != NULL && S->oom != NULL && S->error == S->oom;
}

const char *sf_errormsg(sf_State *S, size_t *len) {
    if (len != NULL)
        *len = S->error != NULL ? S->error->len : 0;
    return S->error != NULL ? S->error->data : "";
}

void sf_setwrite(sf_State *S, sf_Write w, void *ud) {
    S->write = w;
    S->write_ud = ud;
}

void sf_write(sf_State *S, const char *s, size_t n) {
    sf_writes(S, s, n);
}

/* ---------------------------------------------------------------- an object's C data */

typedef struct DataHead {
    size_t size;                                /* the whole block */
    void (*datafree)(sf_State *S, void *data);
} DataHead;

#define HEAD (((sizeof(DataHead) + 15) / 16) * 16)     /* the data keeps malloc's alignment */

void sf_objnew(sf_State *S, sf_Obj *o) {
    size_t n = sf_addsize(S, HEAD, o->cls->datasize);
    DataHead *h = (DataHead *)sf_realloc(S, NULL, 0, n);
    memset(h, 0, n);
    h->size = n;
    h->datafree = o->cls->datafree;
    o->native = h;
}

void sf_objfree(sf_State *S, sf_Obj *o) {
    /* from the sweep or sf_close: datafree may only give back references */
    DataHead *h = (DataHead *)o->native;
    o->native = NULL;
    if (h->datafree != NULL)
        h->datafree(S, (char *)h + HEAD);
    sf_free(S, h, h->size);
}

void *sf_objdata(sf_Value v) {
    sf_Obj *o;
    if (!sf_istag(v, SF_TOBJ))
        return NULL;
    o = sf_asobj(v);
    return o->native != NULL ? (char *)o->native + HEAD : NULL;
}

/* ---------------------------------------------------------------- registering */

static const char *want_of(char ch) {           /* native.py TYPES */
    switch (ch) {
    case 'n': case 'i': return "num";
    case 's': return "str";
    case 'b': return "bool";
    case 'l': return "list";
    case 'd': return "dict";
    case 'f': return "func";
    case 'c': return "class";
    case 'o': return "obj";
    default: return NULL;                       /* 'a': any value */
    }
}

typedef struct Reg {            /* one registration job (outside the protection point: undone on error) */
    int kind;                   /* 0 pre-declared names, 1 a table, 2 a module, 3 a class */
    const char *name;
    const sf_Reg *members;
    const sf_ClassReg *cr;
    const char *module;         /* a class: the host module it goes into (sf_moduleclass), or NULL */
    int code;                   /* bad data found before anything changed */
    uint32_t lines;             /* the host API lines before */
    sf_List *stage;             /* what goes in: (dict, key, value) triples */
    uint32_t published;         /* how many triples are in */
} Reg;

static sf_Str *cstr(sf_State *S, const char *s) {  /* a C string kept as a temporary root */
    sf_Str *str = sf_newcstr(S, s);
    sf_pushtemp(S, sf_vstr(str));
    return str;
}

static int count(const sf_Reg *m) {
    int n = 0;
    if (m != NULL)
        while (m[n].name != NULL)
            n++;
    return n;
}

static int name_ok(const char *s) {
    /* a name Sofia code can write (lexer.py): an ASCII letter or '_', then letters, digits and '_', and not a
       keyword. The list file and the hash take names as they are (no ',' ':' '=' or space in them) */
    static const char *const keywords[] = {
        "and", "break", "class", "const", "continue", "do", "else", "elseif", "end", "false", "for", "func",
        "if", "import", "in", "let", "nil", "not", "or", "return", "self", "super", "then", "true", "while", NULL};
    size_t i;
    if (s == NULL || !((s[0] >= 'a' && s[0] <= 'z') || (s[0] >= 'A' && s[0] <= 'Z') || s[0] == '_'))
        return 0;
    for (i = 1; s[i] != 0; i++)
        if (!((s[i] >= 'a' && s[i] <= 'z') || (s[i] >= 'A' && s[i] <= 'Z') || (s[i] >= '0' && s[i] <= '9') ||
              s[i] == '_'))
            return 0;
    for (i = 0; keywords[i] != NULL; i++)
        if (strcmp(s, keywords[i]) == 0)
            return 0;
    return 1;
}

static int check_member(const sf_Reg *m, int method) {
    /* the member's own data: SF_OK, SF_ESIG or SF_EBAD */
    if (!name_ok(m->name))
        return SF_EBAD;
    if (m->fn != NULL)
        return m->sig == NULL || sf_validsig(m->sig) ? SF_OK : SF_ESIG;
    if (method || m->sig == NULL || m->sig[0] == 0 || m->sig[1] != 0)
        return SF_EBAD;
    if (m->sig[0] == 'n' || m->sig[0] == 'b')
        return SF_OK;
    if (m->sig[0] == 's' && m->str != NULL && sf_utf8ok((const uint8_t *)m->str, strlen(m->str)))
        return SF_OK;
    return SF_EBAD;
}

static int check_members(const sf_Reg *m, int method) {
    int n = count(m), i, j, rc;
    for (i = 0; i < n; i++) {
        if ((rc = check_member(&m[i], method)) != SF_OK)
            return rc;
        for (j = 0; j < i; j++)
            if (strcmp(m[i].name, m[j].name) == 0)
                return SF_EBAD;                 /* one name twice */
    }
    return SF_OK;
}

static sf_Value member_value(sf_State *S, const sf_Reg *m, const char *prefix, int method) {
    /* a host function (display 'prefix.name' or 'name') or a constant; kept as a temporary root */
    sf_Value v;
    if (m->fn != NULL) {
        sf_Str *name = cstr(S, m->name), *display = name, *sig = NULL;
        sf_Native *f;
        if (prefix != NULL) {
            display = sf_fmt(S, "%s.%s", prefix, m->name);
            sf_pushtemp(S, sf_vstr(display));
        }
        if (m->sig != NULL)
            sig = cstr(S, m->sig);
        f = sf_newnative(S, name, display, sf_hostcall, sig);
        f->hostfn = m->fn;
        if (method)
            f->gc.flags |= SF_NMETHOD;
        v = sf_vfunc(f);
    } else if (m->sig[0] == 's')
        v = sf_vstr(sf_newcstr(S, m->str));
    else if (m->sig[0] == 'b')
        v = sf_vbool(m->num != 0);
    else
        v = sf_vnum(m->num);
    sf_pushtemp(S, v);
    return v;
}

static sf_Str *member_text(sf_State *S, const sf_Reg *m) {
    /* VM.api_member: 'name:func(sig)', 'name:func', 'name:num' */
    sf_Str *s;
    if (m->fn != NULL && m->sig != NULL)
        s = sf_fmt(S, "%s:func(%s)", m->name, m->sig);
    else if (m->fn != NULL)
        s = sf_fmt(S, "%s:func", m->name);
    else
        s = sf_fmt(S, "%s:%s", m->name, m->sig[0] == 'n' ? "num" : m->sig[0] == 's' ? "str" : "bool");
    sf_pushtemp(S, sf_vstr(s));
    return s;
}

static int cmpstr(const void *x, const void *y) {
    const sf_Str *a = sf_asstr(*(const sf_Value *)x), *b = sf_asstr(*(const sf_Value *)y);
    uint32_t n = a->len < b->len ? a->len : b->len;
    int c = memcmp(a->data, b->data, n);        /* UTF-8 byte order is Python's sorted() order */
    if (c != 0)
        return c;
    return a->len < b->len ? -1 : a->len > b->len ? 1 : 0;
}

static sf_Str *joined(sf_State *S, sf_List *parts, int sort) {
    /* the parts (strs) joined by ',' (sorted first when asked); kept as a temporary root */
    size_t len = 0, w = 0;
    uint32_t i;
    sf_Str *out;
    if (sort && parts->len > 1)
        qsort(parts->items, parts->len, sizeof(sf_Value), cmpstr);
    for (i = 0; i < parts->len; i++)
        len = sf_addsize(S, len, sf_asstr(parts->items[i])->len + (i > 0 ? 1 : 0));
    out = sf_newstrraw(S, len);
    for (i = 0; i < parts->len; i++) {
        const sf_Str *p = sf_asstr(parts->items[i]);
        if (i > 0)
            out->data[w++] = ',';
        memcpy(out->data + w, p->data, p->len);
        w += p->len;
    }
    sf_strfix(out);
    sf_pushtemp(S, sf_vstr(out));
    return out;
}

static void stage(sf_State *S, Reg *j, sf_Dict *d, sf_Str *key, sf_Value v) {
    sf_listpush(S, j->stage, sf_vdict(d));
    sf_listpush(S, j->stage, sf_vstr(key));
    sf_listpush(S, j->stage, v);
}

static void line(sf_State *S, sf_Str *l) {
    sf_listpush(S, S->hostapi, sf_vstr(l));
}

static void reg_names(sf_State *S, Reg *j) {
    /* sf_regs: VM.register_func ('func name sig') or register_value ('value name:kind') */
    int n = count(j->members), i;
    for (i = 0; i < n; i++) {
        const sf_Reg *m = &j->members[i];
        sf_Str *key = cstr(S, m->name);
        sf_Value v;
        if (sf_nametaken(S, key)) {
            j->code = SF_ETAKEN;
            return;
        }
        v = member_value(S, m, NULL, 0);
        stage(S, j, S->builtins, key, v);
        if (m->fn != NULL && m->sig != NULL)
            line(S, sf_fmt(S, "func %s %s", m->name, m->sig));
        else {
            sf_Str *t = member_text(S, m);
            line(S, sf_fmt(S, "value %S", t));
        }
    }
}

static void reg_table(sf_State *S, Reg *j) {
    /* VM.register_table / register_module: 'table NAME m:kind,...' sorted */
    sf_Str *key = cstr(S, j->name);
    sf_Dict *d;
    sf_List *texts;
    int n = count(j->members), i;
    if (sf_nametaken(S, key)) {
        j->code = SF_ETAKEN;
        return;
    }
    d = sf_newdict(S, 0);
    sf_pushtemp(S, sf_vdict(d));
    texts = sf_newlist(S, 0);
    sf_pushtemp(S, sf_vlist(texts));
    for (i = 0; i < n; i++) {
        const sf_Reg *m = &j->members[i];
        sf_Value v = member_value(S, m, j->name, 0);
        sf_Str *k = cstr(S, m->name);
        sf_dictset(S, d, k, v);
        sf_listpush(S, texts, sf_vstr(member_text(S, m)));
    }
    stage(S, j, j->kind == 1 ? S->bmodules : S->hostmods, key, sf_vdict(d));
    line(S, sf_fmt(S, "%s %s %S", j->kind == 1 ? "table" : "module", j->name, joined(S, texts, 1)));
}

static sf_Value *host_class(sf_State *S, const char *name) {
    /* a host class registered before: 'Circle' (pre-declared) or 'px.Image' (in a host module); NULL if none */
    const char *dot = strchr(name, '.');
    sf_Value *v;
    if (dot == NULL)
        v = sf_dictget(S->builtins, cstr(S, name));
    else {
        sf_Value *md = sf_dictget(S->hostmods, sf_newstr(S, name, (size_t)(dot - name)));
        v = md != NULL ? sf_dictget(sf_asdict(*md), cstr(S, dot + 1)) : NULL;
    }
    return v != NULL && sf_istag(*v, SF_TCLASS) ? v : NULL;
}

static int known_member(sf_Class *c, const char *name, sf_State *S) {
    sf_Str *k = cstr(S, name);
    return sf_classslot(c, k) >= 0 || sf_dictget(c->methods, k) != NULL;
}

static void reg_class(sf_State *S, Reg *j) {
    /* VM.register_class: 'class NAME parent=P fields=a,b methods=m:func,...' (fields in order, methods
       sorted). Methods leave self out of their signature and of their argument numbers. A class in a host
       module (sf_moduleclass) is named 'module.Name' in the line and goes into the module's table */
    const sf_ClassReg *cr = j->cr;
    sf_Str *key = cstr(S, cr->name);
    sf_Class *parent = NULL, *c;
    sf_List *texts, *fields;
    sf_Dict *into = S->builtins;
    int nm = count(cr->methods), nf = 0, i, k;
    if (j->module != NULL) {
        sf_Str *mk = cstr(S, j->module);
        sf_Value *md = sf_dictget(S->hostmods, mk);
        static const char *const std[] = {"json", "os", "bit", "file", NULL};
        for (k = 0; std[k] != NULL; k++)
            if (strcmp(j->module, std[k]) == 0)
                md = NULL;                      /* a standard module takes no host class */
        if (md == NULL) {
            j->code = SF_EBAD;                  /* the module is registered first (sf_module) */
            return;
        }
        into = sf_asdict(*md);
        if (sf_dictget(into, key) != NULL) {
            j->code = SF_ETAKEN;                /* a member of that name already */
            return;
        }
    } else if (sf_nametaken(S, key)) {
        j->code = SF_ETAKEN;
        return;
    }
    if (cr->parent != NULL) {
        sf_Value *p = host_class(S, cr->parent);
        if (p == NULL) {
            j->code = SF_EBAD;                  /* the parent is registered first */
            return;
        }
        parent = sf_asclass(*p);
        if (cr->datasize != 0 && cr->datasize < parent->datasize) {
            j->code = SF_EBAD;                  /* the C data starts with the parent's */
            return;
        }
    }
    if (cr->datafree != NULL && cr->datasize == 0 && (parent == NULL || parent->datasize == 0)) {
        j->code = SF_EBAD;                      /* datafree without C data would never be called */
        return;
    }
    if (cr->fields != NULL)
        while (cr->fields[nf] != NULL)
            nf++;
    for (i = 0; i < nf; i++) {                  /* no member twice, none of the parent's again */
        if (!name_ok(cr->fields[i])) {
            j->code = SF_EBAD;                  /* (and no string is made of a name not checked) */
            break;
        }
        for (k = 0; k < i; k++)
            if (strcmp(cr->fields[i], cr->fields[k]) == 0)
                j->code = SF_EBAD;
        for (k = 0; k < nm; k++)
            if (strcmp(cr->fields[i], cr->methods[k].name) == 0)
                j->code = SF_EBAD;
        if (parent != NULL && known_member(parent, cr->fields[i], S))
            j->code = SF_EBAD;
    }
    for (i = 0; i < nm; i++)                    /* a method may replace the parent's method, not its field */
        if (parent != NULL) {
            sf_Str *k2 = cstr(S, cr->methods[i].name);
            if (sf_classslot(parent, k2) >= 0)
                j->code = SF_EBAD;
        }
    if (j->code != SF_OK)
        return;
    c = sf_newclass(S, key, parent);
    sf_pushtemp(S, sf_vclass(c));
    if (cr->datasize != 0)
        c->datasize = cr->datasize;
    if (cr->datafree != NULL)
        c->datafree = cr->datafree;
    fields = sf_newlist(S, 0);
    sf_pushtemp(S, sf_vlist(fields));
    for (i = 0; i < nf; i++) {
        sf_Str *f = cstr(S, cr->fields[i]);
        sf_classaddfield(S, c, f);
        sf_listpush(S, fields, sf_vstr(f));
    }
    texts = sf_newlist(S, 0);
    sf_pushtemp(S, sf_vlist(texts));
    for (i = 0; i < nm; i++) {
        const sf_Reg *m = &cr->methods[i];
        sf_Value v = member_value(S, m, cr->name, 1);
        sf_Str *k2 = cstr(S, m->name);
        ((sf_Native *)sf_ptr(v))->owner = c;    /* self must be one of c's objects (sf_hostcall) */
        sf_dictset(S, c->methods, k2, v);
        sf_listpush(S, texts, sf_vstr(member_text(S, m)));
    }
    stage(S, j, into, key, sf_vclass(c));
    {
        sf_Str *fl = joined(S, fields, 0), *ml = joined(S, texts, 1);
        line(S, sf_fmt(S, "class %s%s%s parent=%s fields=%S methods=%S", j->module != NULL ? j->module : "",
                       j->module != NULL ? "." : "", cr->name, cr->parent != NULL ? cr->parent : "", fl, ml));
    }
}

static void reg_body(sf_State *S, void *ud) {
    Reg *j = (Reg *)ud;
    uint32_t i;
    sf_openlibs(S);                             /* the standard names first, whatever the host's order */
    j->lines = S->hostapi->len;
    j->stage = sf_newlist(S, 0);
    sf_pushtemp(S, sf_vlist(j->stage));
    if (j->kind == 0)
        reg_names(S, j);
    else if (j->kind == 3)
        reg_class(S, j);
    else
        reg_table(S, j);
    if (j->code != SF_OK) {
        S->hostapi->len = j->lines;             /* nothing published yet */
        return;
    }
    for (i = 0; i < j->stage->len; i += 3) {    /* last: into the name tables (undone on an error) */
        sf_dictset(S, sf_asdict(j->stage->items[i]), sf_asstr(j->stage->items[i + 1]), j->stage->items[i + 2]);
        j->published = i / 3 + 1;
    }
}

static int reg_run(sf_State *S, Reg *j) {
    /* all or nothing: on no memory the lines and the names already in are taken out again (no allocation:
       the staged objects are alive, nothing has collected since the error) */
    uint32_t ntemps = S->ntemps, i;
    j->code = SF_OK;
    j->lines = S->hostapi != NULL ? S->hostapi->len : 0;
    j->stage = NULL;
    j->published = 0;
    if (S->jmp != NULL || S->program != NULL)
        return SF_EBAD;                         /* not in a host function, not after a program was loaded */
    if (sf_protect(S, reg_body, j) == 0) {
        S->ntemps = ntemps;
        return j->code;
    }
    if (S->hostapi != NULL)
        S->hostapi->len = j->lines;
    for (i = 0; i < j->published; i++)
        sf_dictremove(sf_asdict(j->stage->items[i * 3]), sf_asstr(j->stage->items[i * 3 + 1]));
    return SF_EMEM;
}

static int too_late(sf_State *S) {
    /* sofia.h: registering from a host function or after a program was loaded is SF_EBAD, whatever else
       is wrong with the call (so this comes before the checks of the name and the signatures) */
    return S->jmp != NULL || S->program != NULL;
}

int sf_regs(sf_State *S, const sf_Reg *list) {
    Reg j;
    int rc;
    if (too_late(S))
        return SF_EBAD;
    if ((rc = check_members(list, 0)) != SF_OK)
        return rc;
    memset(&j, 0, sizeof j);
    j.kind = 0;
    j.members = list;
    return reg_run(S, &j);
}

int sf_func(sf_State *S, const char *name, sf_CFunction fn, const char *sig) {
    sf_Reg r[2];
    memset(r, 0, sizeof r);
    r[0].name = name;
    r[0].fn = fn;
    r[0].sig = sig;
    if (too_late(S) || name == NULL || fn == NULL)
        return SF_EBAD;
    return sf_regs(S, r);
}

static int reg_named(sf_State *S, int kind, const char *name, const sf_Reg *members) {
    Reg j;
    int rc;
    if (too_late(S) || !name_ok(name))
        return SF_EBAD;
    if ((rc = check_members(members, 0)) != SF_OK)
        return rc;
    memset(&j, 0, sizeof j);
    j.kind = kind;
    j.name = name;
    j.members = members;
    return reg_run(S, &j);
}

int sf_table(sf_State *S, const char *name, const sf_Reg *members) {
    return reg_named(S, 1, name, members);
}

int sf_module(sf_State *S, const char *name, const sf_Reg *members) {
    if (too_late(S))
        return SF_EBAD;
    if (name != NULL && strcmp(name, "lib") == 0)   /* import lib.name means a library in lib/ (명세 7.3) */
        return SF_ETAKEN;
    return reg_named(S, 2, name, members);
}

int sf_class(sf_State *S, const sf_ClassReg *cr) {
    Reg j;
    int rc;
    if (too_late(S) || cr == NULL || !name_ok(cr->name))
        return SF_EBAD;
    if ((rc = check_members(cr->methods, 1)) != SF_OK)
        return rc;
    memset(&j, 0, sizeof j);
    j.kind = 3;
    j.cr = cr;
    return reg_run(S, &j);
}

int sf_moduleclass(sf_State *S, const char *module, const sf_ClassReg *cr) {
    Reg j;
    int rc;
    if (too_late(S) || cr == NULL || !name_ok(cr->name) || !name_ok(module))
        return SF_EBAD;
    if ((rc = check_members(cr->methods, 1)) != SF_OK)
        return rc;
    memset(&j, 0, sizeof j);
    j.kind = 3;
    j.cr = cr;
    j.module = module;
    return reg_run(S, &j);
}

/* ---------------------------------------------------------------- running */

typedef struct RunJob {
    const void *data;
    size_t size;
} RunJob;

static void run_body(sf_State *S, void *ud) {
    RunJob *j = (RunJob *)ud;
    sf_Program *pr = sf_load(S, j->data, j->size);
    sf_pushobj(S, pr);
    sf_run(S, pr);                              /* S->program keeps it for the callbacks */
    sf_poptemp(S, 1);
}

int sf_runbytecode(sf_State *S, const void *data, size_t size) {
    RunJob j;
    if (S->jmp != NULL || (data == NULL && size > 0))
        return SF_EBAD;                         /* not from inside a host function */
    S->stop_req = 0;
    S->stopped = 0;
    j.data = data;
    j.size = size;
    return sf_vmprotect(S, run_body, &j) ? SF_ERROR : SF_OK;
}

int sf_runembedded(sf_Call *c, const void *data, size_t size) {
    sf_State *S = c->S;
    sf_Program *outer = S->program;
    RunJob job = {data, size};
    if (!data || !outer) sf_error(c, "invalid embedded module");
    sf_pushobj(S, outer);
    int failed = sf_protect(S, run_body, &job);
    S->program = outer;
    sf_poptemp(S, 1);
    return failed ? SF_ERROR : SF_OK;
}

void sf_request_stop(sf_State *S) {
    if (S != NULL)
        S->stop_req = 1;
}

int sf_stopped(const sf_State *S) {
    return S != NULL && S->stopped != 0;
}

/* ---------------------------------------------------------------- values */

size_t sf_memused(sf_State *S) {
    return S->bytes + S->aux_bytes;
}

size_t sf_listlen(sf_Value v) {
    return sf_istag(v, SF_TLIST) ? sf_aslist(v)->len : 0;
}

sf_Value sf_listget(sf_Value v, size_t i) {
    /* (a value inside a list the host was given stays good as long as the list does) */
    if (!sf_istag(v, SF_TLIST) || i >= sf_aslist(v)->len)
        return SF_NIL;
    return sf_aslist(v)->items[i];
}

size_t sf_dictlen(sf_Value v) {
    return sf_istag(v, SF_TDICT) ? sf_asdict(v)->count : 0;
}

int sf_nextkey(sf_Value v, size_t *i, const char **key, size_t *keylen, sf_Value *val) {
    /* (the entries of removed keys are skipped; *i is the next entry to look at) */
    sf_Dict *d;
    if (!sf_istag(v, SF_TDICT) || i == NULL)
        return 0;
    d = sf_asdict(v);
    while (*i < d->nents) {
        const sf_DEntry *e = &d->ents[(*i)++];
        if (e->key == NULL)
            continue;
        if (key != NULL)
            *key = e->key->data;
        if (keylen != NULL)
            *keylen = e->key->len;
        if (val != NULL)
            *val = e->val;
        return 1;
    }
    return 0;
}

int sf_type(sf_Value v) {
    if (sf_isnum(v))
        return SF_TYPE_NUM;
    if (sf_isbool(v))
        return SF_TYPE_BOOL;
    switch (sf_tag(v)) {
    case SF_TSTR: return SF_TYPE_STR;
    case SF_TLIST: return SF_TYPE_LIST;
    case SF_TDICT: return SF_TYPE_DICT;
    case SF_TFUNC: return SF_TYPE_FUNC;
    case SF_TCLASS: return SF_TYPE_CLASS;
    case SF_TOBJ: return SF_TYPE_OBJ;
    default: return SF_TYPE_NIL;
    }
}

sf_Value sf_number(double x) {
    return sf_vnum(x);
}

sf_Value sf_boolean(int b) {
    return sf_vbool(b);
}

sf_Value sf_nilvalue(void) {
    return SF_NIL;
}

double sf_tonumber(sf_Value v) {
    return sf_isnum(v) ? sf_tonum(v) : 0;
}

const char *sf_tostring(sf_Value v, size_t *len) {
    if (!sf_istag(v, SF_TSTR))
        return NULL;
    if (len != NULL)
        *len = sf_asstr(v)->len;
    return sf_asstr(v)->data;
}

int sf_istrue(sf_Value v) {
    return sf_truthy(v);
}

/* ---------------------------------------------------------------- the host's stack */

int sf_gettop(sf_State *S) {
    return S->stacktop > S->apibase ? (int)(S->stacktop - S->apibase) : 0;
}

typedef struct Push {
    sf_Value v;
    const char *s;
    size_t n;
    int kind;                   /* 0 a value, 1 a str, 2 a dict, 3 a list */
} Push;

static void push_body(sf_State *S, void *ud) {
    /* a nil slot first, then the object made into it: nothing new is ever only in C */
    Push *p = (Push *)ud;
    uint32_t top = S->stacktop;
    sf_growtop(S, (uint64_t)top + 1);
    if (p->kind == 0)
        S->stack[top] = p->v;
    else if (p->kind == 1) {
        sf_Str *s = sf_newstr(S, p->s, p->n);
        S->stack[top] = sf_vstr(s);
    } else if (p->kind == 2) {
        sf_Dict *d = sf_newdict(S, 0);
        S->stack[top] = sf_vdict(d);
    } else {
        sf_List *l = sf_newlist(S, 0);
        S->stack[top] = sf_vlist(l);
    }
}

static int push(sf_State *S, int kind, sf_Value v, const char *s, size_t n) {
    Push p;
    p.v = v;
    p.s = s;
    p.n = n;
    p.kind = kind;
    return guard(S, push_body, &p);
}

static void settop_body(sf_State *S, void *ud) {
    sf_growtop(S, *(uint64_t *)ud);
}

int sf_settop(sf_State *S, int n) {
    uint64_t want = (uint64_t)S->apibase + (uint64_t)(n > 0 ? n : 0);
    if (n < 0)
        return SF_EBAD;
    if (want <= S->stacktop) {
        S->stacktop = (uint32_t)want;
        return SF_OK;
    }
    return guard(S, settop_body, &want);        /* nil added (without memory: nothing changes) */
}

sf_Value sf_at(sf_State *S, int i) {
    int64_t k = i >= 0 ? (int64_t)S->apibase + i : (int64_t)S->stacktop + i;
    if (k < (int64_t)S->apibase || k >= (int64_t)S->stacktop)
        return SF_NIL;
    return S->stack[k];
}

int sf_push(sf_State *S, sf_Value v) {
    return push(S, 0, v, NULL, 0);
}

int sf_pushnum(sf_State *S, double x) {
    return push(S, 0, sf_vnum(x), NULL, 0);
}

int sf_pushbool(sf_State *S, int b) {
    return push(S, 0, sf_vbool(b), NULL, 0);
}

int sf_pushnil(sf_State *S) {
    return push(S, 0, SF_NIL, NULL, 0);
}

int sf_pushlstr(sf_State *S, const char *s, size_t n) {
    if ((s == NULL && n > 0) || !sf_utf8ok((const uint8_t *)s, n))
        return SF_EBAD;
    return push(S, 1, SF_NIL, s, n);
}

int sf_pushstr(sf_State *S, const char *s) {
    return s != NULL ? sf_pushlstr(S, s, strlen(s)) : SF_EBAD;
}

int sf_pushdict(sf_State *S) {
    return push(S, 2, SF_NIL, NULL, 0);
}

int sf_pushlist(sf_State *S) {
    return push(S, 3, SF_NIL, NULL, 0);
}

typedef struct Put {
    const char *key;
} Put;

static void setkey_body(sf_State *S, void *ud) {
    Put *p = (Put *)ud;
    sf_Str *k = sf_newcstr(S, p->key);
    sf_pushtemp(S, sf_vstr(k));
    sf_dictset(S, sf_asdict(S->stack[S->stacktop - 2]), k, S->stack[S->stacktop - 1]);
    sf_poptemp(S, 1);
    S->stacktop--;
}

int sf_setkey(sf_State *S, const char *key) {
    Put p;
    sf_Value d, v;
    if (sf_gettop(S) < 2 || key == NULL || !sf_utf8ok((const uint8_t *)key, strlen(key)))
        return SF_EBAD;
    d = S->stack[S->stacktop - 2];
    v = S->stack[S->stacktop - 1];
    if (!sf_istag(d, SF_TDICT) || sf_isnilv(v) || sf_asdict(d)->locked)
        return SF_EBAD;                         /* a dict holds no nil (명세 3.5) */
    if (sf_asdict(d)->iterating && sf_dictgetb(sf_asdict(d), key, strlen(key)) == NULL)
        return SF_EBAD;                         /* while a loop goes over it: no new key (명세 3.4) */
    p.key = key;
    return guard(S, setkey_body, &p);
}

static void append_body(sf_State *S, void *ud) {
    (void)ud;
    sf_listpush(S, sf_aslist(S->stack[S->stacktop - 2]), S->stack[S->stacktop - 1]);
    S->stacktop--;
}

int sf_append(sf_State *S) {
    sf_Value l;
    if (sf_gettop(S) < 2)
        return SF_EBAD;
    l = S->stack[S->stacktop - 2];
    if (!sf_istag(l, SF_TLIST) || sf_aslist(l)->iterating || sf_aslist(l)->locked)
        return SF_EBAD;
    return guard(S, append_body, NULL);
}

/* ---------------------------------------------------------------- calls */

int sf_pcall(sf_State *S, int nargs) {
    if (nargs < 0 || nargs >= sf_gettop(S))    /* the function and nargs arguments */
        return SF_EBAD;
    if (S->jmp == NULL) {
        S->stop_req = 0;
        S->stopped = 0;
    }
    return sf_vmpcall(S, S->stacktop - (uint32_t)nargs - 1, (uint32_t)nargs, NULL) ? SF_ERROR : SF_OK;
}

int sf_pcallmethod(sf_State *S, const char *name, int nargs) {
    if (nargs < 0 || nargs >= sf_gettop(S) || name == NULL || !sf_utf8ok((const uint8_t *)name, strlen(name)))
        return SF_EBAD;
    if (S->jmp == NULL) {
        S->stop_req = 0;
        S->stopped = 0;
    }
    return sf_vmpcall(S, S->stacktop - (uint32_t)nargs - 1, (uint32_t)nargs, name) ? SF_ERROR : SF_OK;
}

int sf_member(sf_State *S, sf_Value obj, const char *name) {
    /* what obj.name is: a lookup only (no memory, no error) */
    sf_Obj *ob;
    sf_Value *m;
    size_t len;
    (void)S;
    if (!sf_istag(obj, SF_TOBJ) || name == NULL)
        return SF_MNONE;
    ob = sf_asobj(obj);
    len = strlen(name);
    if (sf_dictgetb(ob->cls->slots, name, len) != NULL)
        return SF_MFIELD;
    m = sf_dictgetb(ob->cls->methods, name, len);
    if (m == NULL)
        return SF_MNONE;
    return sf_objtype(*m) == SF_OCLOSURE ? SF_MSOFIA : SF_MHOST;
}

int sf_pushhost(sf_State *S, const char *name) {
    /* 'add' in the pre-declared names; 'pixel.Timer' in a module for import, 'math.PI' or 'COLORS.yellow' in
       a pre-declared module or table. No memory for the lookup. A state that registered nothing has no
       names yet (the standard ones come with the first registration) */
    const char *dot;
    sf_Value *v = NULL;
    if (name == NULL || S->builtins == NULL || S->hostmods == NULL || S->bmodules == NULL)
        return SF_EBAD;
    dot = strchr(name, '.');
    if (dot == NULL)
        v = sf_dictgetb(S->builtins, name, strlen(name));
    else {
        sf_Dict *const where[] = {S->hostmods, S->bmodules};
        int k;
        for (k = 0; k < 2 && v == NULL; k++) {
            sf_Value *md = sf_dictgetb(where[k], name, (size_t)(dot - name));
            if (md != NULL && sf_istag(*md, SF_TDICT))
                v = sf_dictgetb(sf_asdict(*md), dot + 1, strlen(dot + 1));
        }
    }
    return v != NULL ? sf_push(S, *v) : SF_EBAD;
}

/* ---------------------------------------------------------------- references */

/* Reference r is S->refs[r - 1]: 0 is never one, so C data that starts zero-filled holds none. A free slot
   holds a marker no value is (a constant with a payload past the five constants: the GC skips it) with the
   next free slot + 1 (0: none). */
#define REF_FREEBIT   (UINT64_C(1) << 40)
#define REF_FREE(nx)  SF_BOX(SF_TCONST, REF_FREEBIT | (uint32_t)((nx) + 1))
#define REF_ISFREE(v) (sf_istag((v), SF_TCONST) && ((v) & REF_FREEBIT) != 0)
#define REF_NEXT(v)   ((int32_t)(uint32_t)((v) & UINT32_MAX) - 1)

static void ref_grow(sf_State *S, void *ud) {
    uint32_t cap = sf_growcap(S, S->caprefs, (uint64_t)S->nrefs + 1, 8, sizeof(sf_Value));
    sf_pushtemp(S, *(sf_Value *)ud);            /* v stays alive while the array grows */
    S->refs = (sf_Value *)sf_realloc(S, S->refs, (size_t)S->caprefs * sizeof(sf_Value), (size_t)cap * sizeof(sf_Value));
    sf_poptemp(S, 1);
    S->caprefs = cap;
}

int sf_ref(sf_State *S, sf_Value v) {
    int32_t r;
    if (S->freeref >= 0) {
        r = S->freeref;
        S->freeref = REF_NEXT(S->refs[r]);
        S->refs[r] = v;
        return (int)r + 1;
    }
    if (S->nrefs >= (uint32_t)INT32_MAX - 1)
        return 0;                               /* (no more numbers) */
    if (S->nrefs == S->caprefs && guard(S, ref_grow, &v) != SF_OK)
        return 0;
    S->refs[S->nrefs] = v;
    return (int)++S->nrefs;
}

static int ref_live(sf_State *S, int ref) {
    return ref > 0 && (uint32_t)ref <= S->nrefs && !REF_ISFREE(S->refs[ref - 1]);
}

sf_Value sf_getref(sf_State *S, int ref) {
    return ref_live(S, ref) ? S->refs[ref - 1] : SF_NIL;
}

void sf_unref(sf_State *S, int ref) {
    if (!ref_live(S, ref))                      /* 0, freed already or never made: nothing */
        return;
    S->refs[ref - 1] = REF_FREE(S->freeref);
    S->freeref = ref - 1;
}

/* ---------------------------------------------------------------- in a host function */

static uint32_t sig_check(sf_State *S, sf_Call *c) {
    /* native.py native(): the count, then each argument's type ('|' optional ones may be nil) */
    const sf_Str *sig = c->fn->sig;
    uint32_t lo = 0, nl = 0, i, k = 0;
    int opt = 0, rest = 0;
    for (i = 0; i < sig->len; i++) {
        char ch = sig->data[i];
        if (ch == '|' && !opt)
            opt = 1;
        else if (ch == '*' && i == sig->len - 1)
            rest = 1;
        else {
            nl++;
            if (!opt)
                lo++;
        }
    }
    if (c->n < lo || (!rest && c->n > nl)) {    /* stdlib.arity */
        char exp[48];
        if (rest)
            snprintf(exp, sizeof exp, "%u or more", (unsigned)lo);
        else if (lo == nl)
            snprintf(exp, sizeof exp, "%u", (unsigned)lo);
        else if (nl == lo + 1)
            snprintf(exp, sizeof exp, "%u or %u", (unsigned)lo, (unsigned)nl);
        else
            snprintf(exp, sizeof exp, "%u to %u", (unsigned)lo, (unsigned)nl);
        sf_rterror(S, "wrong number of arguments to %S (expected %s, got %u)", sf_calldisplay(c->S, c), exp, (unsigned)c->n);
    }
    for (i = 0; i < sig->len; i++) {
        char ch = sig->data[i];
        sf_Value v;
        const char *want;
        if (ch == '|' || ch == '*')
            continue;
        v = k < c->n ? S->stack[c->first + k] : SF_NIL;
        if (sf_isnilv(v) && k >= lo) {          /* left out, or nil: the same */
            k++;
            continue;
        }
        want = want_of(ch);
        if (want != NULL && strcmp(sf_typename(v), want) != 0)
            sf_rterror(S, "argument %u of %S must be %s %s (got %s)", (unsigned)(k + 1), sf_calldisplay(c->S, c),
                       strcmp(want, "obj") == 0 ? "an" : "a", want, sf_typename(v));
        if (ch == 'i') {                        /* finite and whole first, then the exact range (명세 3.1) */
            double x = sf_tonum(v);
            char num[32];
            if (!isfinite(x) || x != floor(x)) {
                sf_fmtnum(x, num, sizeof num);
                sf_rterror(S, "argument %u of %S must be an integer (got %s)", (unsigned)(k + 1), sf_calldisplay(c->S, c), num);
            }
            if (fabs(x) > 9007199254740992.0) {
                sf_fmtnum(x, num, sizeof num);
                sf_rterror(S, "argument %u of %S must be an integer between -2^53 and 2^53 (got %s)",
                           (unsigned)(k + 1), sf_calldisplay(c->S, c), num);
            }
        }
        k++;
    }
    return 0;
}

static int is_instance(sf_Value v, const sf_Class *cls) {
    const sf_Class *k;
    if (!sf_istag(v, SF_TOBJ))
        return 0;
    for (k = sf_asobj(v)->cls; k != NULL; k = k->parent)
        if (k == cls)
            return 1;
    return 0;
}

uint32_t sf_hostcall(sf_State *S, sf_Call *c) {
    /* the sf_NativeFn of every host function: check, call, and the one value (or none) to c->base */
    sf_Native *f = c->fn;
    uint32_t saved = S->apibase, ntemps = S->ntemps, top;
    int method = (f->gc.flags & SF_NMETHOD) != 0;
    sf_Value r;
    if (method && (c->nargs == 0 || !is_instance(S->stack[c->base], f->owner)))
        /* only CALLM calls what GETMETHOD and GETSUPER found (6.3), and every other way passes the object:
           a method never runs on another class's C data */
        sf_fatal(S, "a host method called without an object of its class");
    c->S = S;
    c->first = c->base + (method ? 1 : 0);
    c->n = c->nargs - (method ? 1 : 0);
    c->nret = 0;
    if (f->sig != NULL)
        sig_check(S, c);
    top = S->stacktop;                          /* the caller's registers and the arguments end here */
    c->result = top;                            /* the result slot, then the host's own stack, empty */
    sf_growtop(S, (uint64_t)top + 1);
    S->apibase = top + 1;
    f->hostfn(c);
    S->apibase = saved;
    S->ntemps = ntemps;                         /* sf_buffer's blocks go */
#if SF_STOPCHECK
    if (S->stop_req)
        sf_stopnow(S);
#endif
    if (!c->nret) {
        S->stacktop = top;
        return 0;                               /* no value (명세 10.1) */
    }
    r = S->stack[c->result];
    S->stack[c->base] = r;                      /* base <= top: with no argument it is the result's own slot */
    S->stacktop = c->base < top ? top : top + 1;        /* ... which stays inside the live part (sf_ret1) */
    return 1;
}

sf_State *sf_state(sf_Call *c) {
    return c->S;
}

int sf_nargs(sf_Call *c) {
    return (int)c->n;
}

sf_Value sf_arg(sf_Call *c, int i) {
    return i >= 0 && (uint32_t)i < c->n ? c->S->stack[c->first + (uint32_t)i] : SF_NIL;
}

static void misread(sf_Call *c, int i, const char *as) {
    /* a reader that does not match the value: the host function's mistake (VM개발방향 3.1) */
    const char *t = sf_typename(sf_arg(c, i));
    sf_rterror(c->S, "host function '%S' reads argument %d as %s, but it is %s %s", sf_calldisplay(c->S, c), i + 1, as,
               strcmp(t, "obj") == 0 ? "an" : "a", t);
}

double sf_num(sf_Call *c, int i) {
    sf_Value v = sf_arg(c, i);
    if (!sf_isnum(v))
        misread(c, i, "a num");
    return sf_tonum(v);
}

int64_t sf_int(sf_Call *c, int i) {
    sf_Value v = sf_arg(c, i);
    double x = sf_isnum(v) ? sf_tonum(v) : 0.5;
    if (!isfinite(x) || x != floor(x) || fabs(x) > 9007199254740992.0)
        misread(c, i, "an integer");
    return (int64_t)x;
}

static sf_Str *strarg(sf_Call *c, int i) {
    sf_Value v = sf_arg(c, i);
    if (!sf_istag(v, SF_TSTR))
        misread(c, i, "a str");
    return sf_asstr(v);
}

const char *sf_str(sf_Call *c, int i) {
    return strarg(c, i)->data;
}

size_t sf_strlen(sf_Call *c, int i) {
    return strarg(c, i)->len;
}

const char *sf_path(sf_Call *c, int i) {
    /* 명세 10.3: the host's resource paths follow here()'s rules; the message names the function */
    sf_Str *s = strarg(c, i);
    sf_checkpath(c->S, s, sf_calldisplay(c->S, c));
    return s->data;
}

const char *sf_cstr(sf_Call *c, int i) {
    sf_Str *s = strarg(c, i);
    if (memchr(s->data, 0, s->len) != NULL)
        sf_rterror(c->S, "argument %d of %S must not contain a NUL character", i + 1, sf_calldisplay(c->S, c));
    return s->data;
}

int sf_bool(sf_Call *c, int i) {
    sf_Value v = sf_arg(c, i);
    if (!sf_isbool(v))
        misread(c, i, "a bool");
    return v == SF_TRUE;
}

int sf_isnil(sf_Call *c, int i) {
    return sf_isnilv(sf_arg(c, i));
}

sf_Value sf_self(sf_Call *c) {
    return c->first > c->base ? c->S->stack[c->base] : SF_NIL;
}

void *sf_data(sf_Call *c) {
    return sf_objdata(sf_self(c));
}

void *sf_buffer(sf_Call *c, size_t n) {
    /* a string object nobody sees, kept as a temporary root (not on the host's stack, which the host may
       cut): sf_hostcall drops it when the call returns, sf_protect when an error leaves it; the GC frees it */
    sf_State *S = c->S;
    sf_Str *b = sf_newstrraw(S, n);
    sf_pushtemp(S, sf_vstr(b));
    return b->data;
}

static void ret_value(sf_Call *c, sf_Value v) {
    c->S->stack[c->result] = v;
    c->nret = 1;
}

void sf_ret(sf_Call *c, sf_Value v) {
    ret_value(c, v);
}

void sf_retnil(sf_Call *c) {
    ret_value(c, SF_NIL);
}

void sf_retnum(sf_Call *c, double x) {
    ret_value(c, sf_vnum(x));
}

void sf_retbool(sf_Call *c, int b) {
    ret_value(c, sf_vbool(b));
}

void sf_retlstr(sf_Call *c, const char *s, size_t n) {
    sf_Str *str;
    if (s == NULL && n > 0)
        sf_rterror(c->S, "host function '%S' returned a NULL string", sf_calldisplay(c->S, c));
    if (!sf_utf8ok((const uint8_t *)s, n))
        sf_rterror(c->S, "host function '%S' returned invalid UTF-8", sf_calldisplay(c->S, c));
    str = sf_newstr(c->S, s, n);
    ret_value(c, sf_vstr(str));
}

void sf_retstr(sf_Call *c, const char *s) {
    if (s == NULL)
        sf_rterror(c->S, "host function '%S' returned a NULL string", sf_calldisplay(c->S, c));
    sf_retlstr(c, s, strlen(s));
}

static sf_Str *host_text(sf_State *S, const char *fmt, va_list ap) {
    /* printf's text as a str, kept as a temporary root */
    va_list aq;
    int n;
    sf_Str *s;
    va_copy(aq, ap);
    n = vsnprintf(NULL, 0, fmt, aq);
    va_end(aq);
    if (n < 0)
        s = sf_newcstr(S, "(a message the host function could not format)");
    else {
        s = sf_newstrraw(S, (size_t)n);
        vsnprintf(s->data, (size_t)n + 1, fmt, ap);
        if (!sf_utf8ok((const uint8_t *)s->data, (size_t)n))
            s = sf_newcstr(S, "(a message from the host function that is not UTF-8)");
        else
            sf_strfix(s);
    }
    sf_pushtemp(S, sf_vstr(s));
    return s;
}

void sf_error(sf_Call *c, const char *fmt, ...) {
    va_list ap;
    sf_Str *m;
    va_start(ap, fmt);
    m = host_text(c->S, fmt, ap);
    va_end(ap);
    sf_rterror(c->S, "%S", m);                  /* HostError: the calling line */
    abort();                                    /* (not reached) */
}

void sf_argerror(sf_Call *c, int i, const char *fmt, ...) {
    /* HostArgError: 'argument N of f <text> (got v)', v a number's text or a type's name */
    va_list ap;
    sf_Str *m;
    sf_Value v = sf_arg(c, i);
    char got[32];
    va_start(ap, fmt);
    m = host_text(c->S, fmt, ap);
    va_end(ap);
    if (sf_isnum(v))
        sf_fmtnum(sf_tonum(v), got, sizeof got);
    else
        snprintf(got, sizeof got, "%s", sf_typename(v));
    sf_rterror(c->S, "argument %d of %S %S (got %s)", i + 1, sf_calldisplay(c->S, c), m, got);
    abort();
}

void sf_errorpass(sf_Call *c) {
    if (c->S->error == NULL)
        sf_rterror(c->S, "error");
    sf_rethrow(c->S);
    abort();
}
