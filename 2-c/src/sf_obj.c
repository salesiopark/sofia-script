/* Strings, lists, dicts, classes, objects and func values (VM개발방향 5·7장). */
#include "sf_core.h"

/* ---------------------------------------------------------------- strings */

uint32_t sf_hashbytes(const char *s, size_t len) {
    uint32_t h = 2166136261u;                   /* FNV-1a */
    size_t i;
    for (i = 0; i < len; i++) {
        h ^= (uint8_t)s[i];
        h *= 16777619u;
    }
    return h;
}

sf_Str *sf_newstrraw(sf_State *S, size_t len) {
    sf_Str *str;
    if (len > UINT32_MAX - sizeof(sf_Str) - 1)
        sf_throw(S, S->oom);
    str = (sf_Str *)sf_newgc(S, SF_OSTR, sizeof(sf_Str) + len + 1);
    str->len = (uint32_t)len;
    str->data[len] = 0;
    str->nchars = 0;
    str->hash = 0;
    str->ascii = 1;
    str->offs = NULL;
    return str;
}

void sf_strfix(sf_Str *str) {
    /* two passes on purpose: the counting one vectorizes, the hash (FNV-1a) is serial; one merged pass was
       slower (8단계, measured) */
    uint32_t i, nchars = 0;
    uint8_t ascii = 1;
    for (i = 0; i < str->len; i++) {
        uint8_t c = (uint8_t)str->data[i];
        if (c >= 0x80)
            ascii = 0;
        if ((c & 0xC0) != 0x80)                 /* not a continuation byte: a new character */
            nchars++;
    }
    str->nchars = nchars;
    str->hash = sf_hashbytes(str->data, str->len);
    str->ascii = ascii;
}

sf_Str *sf_newstr(sf_State *S, const char *s, size_t len) {
    sf_Str *str = sf_newstrraw(S, len);
    if (len > 0)                                /* (s may be NULL for no bytes) */
        memcpy(str->data, s, len);
    sf_strfix(str);
    return str;
}

sf_Str *sf_newcstr(sf_State *S, const char *s) {
    return sf_newstr(S, s, strlen(s));
}

int sf_streq(const sf_Str *a, const sf_Str *b) {
    return a == b || (a->len == b->len && a->hash == b->hash && memcmp(a->data, b->data, a->len) == 0);
}

uint32_t sf_charoffset(sf_State *S, sf_Str *s, uint32_t i) {
    /* VM개발방향 5장: ASCII strings index bytes directly; others build the offset table once */
    if (i >= s->nchars)                         /* past the end: the end, for every string */
        return s->len;
    if (s->ascii || i == 0)
        return i;
    if (s->offs == NULL) {
        uint32_t k = 0, b;
        uint32_t *offs;
        size_t bytes = sf_addsize(S, sf_offsetblocks(s->nchars) * sizeof(uint32_t), s->nchars);
        uint8_t *delta;
        S->nogc++;
        offs = (uint32_t *)sf_realloc(S, NULL, 0, bytes);
        S->nogc--;
        delta = (uint8_t *)(offs + sf_offsetblocks(s->nchars));
        for (b = 0; b < s->len; b++)
            if (((uint8_t)s->data[b] & 0xC0) != 0x80) {
                if (k % 64 == 0)
                    offs[k / 64] = b;
                delta[k] = (uint8_t)(b - offs[k / 64]);
                k++;
            }
        s->offs = offs;
    }
    return s->offs[i / 64] + ((const uint8_t *)(s->offs + sf_offsetblocks(s->nchars)))[i];
}

/* ---------------------------------------------------------------- lists */

sf_List *sf_newlist(sf_State *S, uint32_t cap) {
    sf_List *l = (sf_List *)sf_newgc(S, SF_OLIST, sizeof(sf_List));
    l->items = NULL;
    l->len = l->cap = 0;
    l->iterating = 0;
    l->locked = 0;
    if (cap > 0) {
        sf_pushtemp(S, sf_vlist(l));
        l->items = (sf_Value *)sf_realloc(S, NULL, 0, sf_mulsize(S, cap, sizeof(sf_Value)));
        l->cap = cap;
        sf_poptemp(S, 1);
    }
    return l;
}

static void list_grow(sf_State *S, sf_List *l, uint64_t need) {     /* (64 bits: len + 1 cannot wrap) */
    uint32_t cap = sf_growcap(S, l->cap, need, 4, sizeof(sf_Value));
    sf_pushtemp(S, sf_vlist(l));
    l->items = (sf_Value *)sf_realloc(S, l->items, (size_t)l->cap * sizeof(sf_Value), (size_t)cap * sizeof(sf_Value));
    sf_poptemp(S, 1);
    l->cap = cap;
}

void sf_listpush(sf_State *S, sf_List *l, sf_Value v) {
    if (l->len == l->cap) {
        sf_pushtemp(S, v);
        list_grow(S, l, (uint64_t)l->len + 1);
        sf_poptemp(S, 1);
    }
    l->items[l->len++] = v;
}

void sf_listinsert(sf_State *S, sf_List *l, uint32_t i, sf_Value v) {
    if (l->len == l->cap) {
        sf_pushtemp(S, v);
        list_grow(S, l, (uint64_t)l->len + 1);
        sf_poptemp(S, 1);
    }
    memmove(l->items + i + 1, l->items + i, (size_t)(l->len - i) * sizeof(sf_Value));
    l->items[i] = v;
    l->len++;
}

sf_Value sf_listremove(sf_List *l, uint32_t i) {
    sf_Value v = l->items[i];
    memmove(l->items + i, l->items + i + 1, (size_t)(l->len - i - 1) * sizeof(sf_Value));
    l->len--;
    return v;
}

/* ---------------------------------------------------------------- dicts */

static void rebuild(sf_State *S, sf_Dict *d, uint64_t want);

sf_Dict *sf_newdict(sf_State *S, uint32_t cap) {
    sf_Dict *d = (sf_Dict *)sf_newgc(S, SF_ODICT, sizeof(sf_Dict));
    d->ents = NULL;
    d->nents = d->cap = d->count = 0;
    d->index = NULL;
    d->isize = 0;
    d->iterating = 0;
    d->locked = 0;
    if (cap > 0)
        rebuild(S, d, cap);
    return d;
}

static int32_t *find_slot(const sf_Dict *d, const sf_Str *key) {
    /* the index slot holding key, or the empty slot where it would go */
    uint32_t mask = d->isize - 1, i = key->hash & mask;
    for (;;) {
        int32_t *slot = &d->index[i];
        if (*slot == 0)
            return slot;
        {
            const sf_DEntry *e = &d->ents[*slot - 1];
            if (e->key != NULL && e->hash == key->hash && sf_streq(e->key, key))
                return slot;
        }
        i = (i + 1) & mask;
    }
}

static void rebuild(sf_State *S, sf_Dict *d, uint64_t want) {
    /* drop removed entries, size the arrays for `want` live keys, rebuild the index */
    uint32_t cap = sf_growcap(S, 0, want, 8, sizeof(sf_DEntry) + 2 * sizeof(int32_t)), isize, i, k = 0;
    sf_DEntry *ents;
    int32_t *index;
    if (cap > UINT32_MAX / 2)
        sf_throw(S, S->oom);
    isize = cap * 2;
    sf_pushtemp(S, sf_vdict(d));
    /* one block for both arrays: a failure between two allocations would lose the first */
    ents = (sf_DEntry *)sf_realloc(S, NULL, 0, SF_DICTBYTES(cap, isize));
    sf_poptemp(S, 1);
    index = (int32_t *)(void *)(ents + cap);
    memset(index, 0, (size_t)isize * sizeof(int32_t));
    for (i = 0; i < d->nents; i++)
        if (d->ents[i].key != NULL)
            ents[k++] = d->ents[i];
    if (d->ents != NULL)
        sf_free(S, d->ents, SF_DICTBYTES(d->cap, d->isize));
    d->ents = ents;
    d->cap = cap;
    d->nents = k;
    d->index = index;
    d->isize = isize;
    for (i = 0; i < k; i++)
        *find_slot(d, ents[i].key) = (int32_t)i + 1;
}

sf_Value *sf_dictgetb(sf_Dict *d, const char *s, size_t len) {
    /* sf_dictget with the key's bytes: no string made (sofia.h sf_member allocates nothing) */
    uint32_t mask, i, h;
    if (d->count == 0 || len > UINT32_MAX)
        return NULL;
    h = sf_hashbytes(s, len);
    mask = d->isize - 1;
    for (i = h & mask;; i = (i + 1) & mask) {
        int32_t k = d->index[i];
        const sf_DEntry *e;
        if (k == 0)
            return NULL;
        e = &d->ents[k - 1];
        if (e->key != NULL && e->hash == h && e->key->len == len && memcmp(e->key->data, s, len) == 0)
            return &d->ents[k - 1].val;
    }
}

sf_Value *sf_dictget(sf_Dict *d, const sf_Str *key) {
    int32_t *slot;
    if (d->count == 0)
        return NULL;
    slot = find_slot(d, key);
    return *slot ? &d->ents[*slot - 1].val : NULL;
}

void sf_dictset(sf_State *S, sf_Dict *d, sf_Str *key, sf_Value v) {
    int32_t *slot = NULL;
    if (d->isize != 0) {
        slot = find_slot(d, key);
        if (*slot) {
            d->ents[*slot - 1].val = v;
            return;
        }
    }
    if (d->nents == d->cap) {                   /* full: drop removed entries, grow when needed */
        sf_pushtemp(S, sf_vstr(key));
        sf_pushtemp(S, v);
        rebuild(S, d, d->count + 1 > d->cap / 2 ? (uint64_t)d->count * 2 + 1 : (uint64_t)d->count + 1);
        sf_poptemp(S, 2);
        slot = find_slot(d, key);
    }
    d->ents[d->nents].key = key;
    d->ents[d->nents].hash = key->hash;
    d->ents[d->nents].val = v;
    *slot = (int32_t)++d->nents;
    d->count++;
}

int sf_dictremove(sf_Dict *d, const sf_Str *key) {
    int32_t *slot;
    if (d->count == 0)
        return 0;
    slot = find_slot(d, key);
    if (*slot == 0)
        return 0;
    /* the index keeps pointing at the removed entry: probes go past it, lookups skip it (key NULL) */
    d->ents[*slot - 1].key = NULL;
    d->ents[*slot - 1].val = SF_NIL;
    d->count--;
    return 1;
}

sf_DEntry *sf_dictnext(sf_Dict *d, uint32_t *i) {
    while (*i < d->nents) {
        sf_DEntry *e = &d->ents[(*i)++];
        if (e->key != NULL)
            return e;
    }
    return NULL;
}

/* ---------------------------------------------------------------- classes and objects */

sf_Class *sf_newclass(sf_State *S, sf_Str *name, sf_Class *parent) {
    /* VM개발방향 7.4: the parent's fields and methods are copied into flat tables */
    sf_Class *c;
    uint32_t i;
    sf_pushtemp(S, sf_vstr(name));              /* arguments stay alive while this allocates */
    sf_pushtemp(S, parent != NULL ? sf_vclass(parent) : SF_NIL);
    c = (sf_Class *)sf_newgc(S, SF_OCLASS, sizeof(sf_Class));
    sf_poptemp(S, 2);
    c->name = name;
    c->parent = parent;
    c->fields = NULL;
    c->nfields = 0;
    c->slots = NULL;
    c->methods = NULL;
    c->defaults = NULL;
    c->ndefaults = 0;
    c->datasize = parent != NULL ? parent->datasize : 0;     /* a host class's C data, inherited */
    c->datafree = parent != NULL ? parent->datafree : NULL;
    c->ver = ++S->classver;
    sf_pushtemp(S, sf_vclass(c));
    c->slots = sf_newdict(S, 0);
    c->methods = sf_newdict(S, 0);
    if (parent != NULL) {
        sf_DEntry *e;
        uint32_t k = 0;
        for (i = 0; i < parent->nfields; i++)
            sf_classaddfield(S, c, parent->fields[i]);
        while ((e = sf_dictnext(parent->methods, &k)) != NULL)
            sf_dictset(S, c->methods, e->key, e->val);
        if (parent->ndefaults) {
            c->defaults = (sf_Value *)sf_realloc(S, NULL, 0, (size_t)parent->ndefaults * sizeof(sf_Value));
            memcpy(c->defaults, parent->defaults, (size_t)parent->ndefaults * sizeof(sf_Value));
            c->ndefaults = parent->ndefaults;
        }
    }
    sf_poptemp(S, 1);
    return c;
}

void sf_classaddfield(sf_State *S, sf_Class *c, sf_Str *name) {
    sf_pushtemp(S, sf_vclass(c));
    sf_pushtemp(S, sf_vstr(name));
    c->fields = (sf_Str **)sf_realloc(S, c->fields, (size_t)c->nfields * sizeof(sf_Str *),
                                      sf_mulsize(S, (size_t)c->nfields + 1, sizeof(sf_Str *)));
    c->fields[c->nfields] = name;
    c->nfields++;                               /* the count matches the array before anything else can fail */
    sf_dictset(S, c->slots, name, sf_vnum((double)c->nfields - 1));
    sf_poptemp(S, 2);
}

void sf_classadddefault(sf_State *S, sf_Class *c, sf_Value fn) {
    sf_pushtemp(S, sf_vclass(c));
    sf_pushtemp(S, fn);
    c->defaults = (sf_Value *)sf_realloc(S, c->defaults, (size_t)c->ndefaults * sizeof(sf_Value),
                                         sf_mulsize(S, (size_t)c->ndefaults + 1, sizeof(sf_Value)));
    c->defaults[c->ndefaults++] = fn;
    sf_poptemp(S, 2);
}

int sf_classslot(sf_Class *c, const sf_Str *name) {
    sf_Value *v = sf_dictget(c->slots, name);
    return v ? (int)sf_tonum(*v) : -1;
}

sf_Obj *sf_newinstance(sf_State *S, sf_Class *c) {
    uint32_t i, n = c->nfields;
    sf_Obj *o;
    sf_pushtemp(S, sf_vclass(c));
    o = (sf_Obj *)sf_newgc(S, SF_OOBJ, sf_addsize(S, sizeof(sf_Obj), sf_mulsize(S, n, sizeof(sf_Value))));
    sf_poptemp(S, 1);
    o->cls = c;
    o->bound = NULL;
    o->native = NULL;
    o->nfields = n;
    for (i = 0; i < n; i++)
        o->fields[i] = SF_NIL;
    if (c->datasize > 0) {                      /* a host class's C data (sf_api.c) */
        sf_pushtemp(S, sf_vobj(o));
        sf_objnew(S, o);
        sf_poptemp(S, 1);
    }
    return o;
}

/* ---------------------------------------------------------------- func values */

sf_Native *sf_newnative(sf_State *S, sf_Str *name, sf_Str *display, sf_NativeFn fn, sf_Str *sig) {
    sf_Native *f;
    sf_pushtemp(S, sf_vstr(name));
    sf_pushtemp(S, display != NULL ? sf_vstr(display) : SF_NIL);
    sf_pushtemp(S, sig != NULL ? sf_vstr(sig) : SF_NIL);
    f = (sf_Native *)sf_newgc(S, SF_ONATIVE, sizeof(sf_Native));
    sf_poptemp(S, 3);
    f->name = name;
    f->display = display != NULL ? display : name;
    f->sig = sig;
    f->fn = fn;
    f->hostfn = NULL;
    f->owner = NULL;
    f->bound = NULL;
    return f;
}

sf_Bound *sf_newbound(sf_State *S, sf_Value obj, sf_Value method) {
    sf_Bound *b;
    sf_pushtemp(S, obj);
    sf_pushtemp(S, method);
    b = (sf_Bound *)sf_newgc(S, SF_OBOUND, sizeof(sf_Bound));
    sf_poptemp(S, 2);
    b->obj = obj;
    b->method = method;
    return b;
}

sf_Closure *sf_newclosure(sf_State *S, sf_Proto *p, uint32_t nups) {
    uint32_t i;
    sf_Closure *c;
    sf_pushtemp(S, sf_boxptr(SF_TFUNC, p));    /* any pointer tag marks the object (the proto is no value) */
    c = (sf_Closure *)sf_newgc(S, SF_OCLOSURE, sizeof(sf_Closure) + (size_t)nups * sizeof(sf_Cell *));
    sf_poptemp(S, 1);
    c->proto = p;
    c->nups = nups;
    for (i = 0; i < nups; i++)
        c->ups[i] = NULL;
    return c;
}

sf_Cell *sf_newcell(sf_State *S, uint32_t slot) {
    sf_Cell *c = (sf_Cell *)sf_newgc(S, SF_OCELL, sizeof(sf_Cell));
    c->slot = slot;
    c->open = 1;
    c->closed = SF_NIL;
    c->nextopen = NULL;
    return c;
}
