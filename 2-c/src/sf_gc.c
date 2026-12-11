/* Mark and sweep (VM개발방향 7.1). Marking uses an explicit gray stack, so deep structures do not use the
   C stack (a small MCU stack must not overflow). Roots: temporary roots, global, the error message, and
   whatever the VM adds through mark_roots (stack, frames, modules: 바이트코드.md 1.14). */
#include "sf_core.h"

static int fits(size_t n, size_t size) {        /* n * size fits in size_t */
    return n <= SIZE_MAX / size;
}

void sf_markobj(sf_State *S, sf_GC *o) {
    if (o == NULL || o->marked)
        return;
    o->marked = 1;
    if (o->type == SF_OSTR)                     /* nothing inside */
        return;
    if (S->ngray == S->capgray) {
        uint32_t cap = S->capgray ? S->capgray * 2 : 64;
        sf_GC **g = S->capgray > UINT32_MAX / 2 || !fits(cap, sizeof(sf_GC *)) ? NULL
                  : (sf_GC **)sf_auxalloc(S, S->gray, S->capgray * sizeof(sf_GC *), cap * sizeof(sf_GC *));
        if (g == NULL) {                        /* cannot grow the mark stack: marked, traversed later */
            o->marked = 2;
            S->gcoverflow = 1;
            return;
        }
        S->gray = g;
        S->capgray = cap;
    }
    S->gray[S->ngray++] = o;
}

void sf_markvalue(sf_State *S, sf_Value v) {
    if (sf_isptr(v))
        sf_markobj(S, (sf_GC *)sf_ptr(v));
}

static void traverse(sf_State *S, sf_GC *o) {
    uint32_t i;
    switch (o->type) {
    case SF_OLIST: {
        sf_List *l = (sf_List *)o;
        for (i = 0; i < l->len; i++)
            sf_markvalue(S, l->items[i]);
        break;
    }
    case SF_ODICT: {
        sf_Dict *d = (sf_Dict *)o;
        for (i = 0; i < d->nents; i++)
            if (d->ents[i].key != NULL) {
                sf_markobj(S, SF_O(d->ents[i].key));
                sf_markvalue(S, d->ents[i].val);
            }
        break;
    }
    case SF_OCLASS: {
        sf_Class *c = (sf_Class *)o;
        sf_markobj(S, SF_O(c->name));
        sf_markobj(S, SF_O(c->parent));
        for (i = 0; i < c->nfields; i++)
            sf_markobj(S, SF_O(c->fields[i]));
        sf_markobj(S, SF_O(c->slots));
        sf_markobj(S, SF_O(c->methods));
        for (i = 0; i < c->ndefaults; i++)
            sf_markvalue(S, c->defaults[i]);
        break;
    }
    case SF_OOBJ: {
        sf_Obj *ob = (sf_Obj *)o;
        sf_markobj(S, SF_O(ob->cls));
        sf_markobj(S, SF_O(ob->bound));
        for (i = 0; i < ob->nfields; i++)
            sf_markvalue(S, ob->fields[i]);
        break;
    }
    case SF_ONATIVE: {
        sf_Native *f = (sf_Native *)o;
        sf_markobj(S, SF_O(f->name));
        sf_markobj(S, SF_O(f->display));
        sf_markobj(S, SF_O(f->sig));
        sf_markobj(S, SF_O(f->owner));
        sf_markobj(S, SF_O(f->bound));
        break;
    }
    case SF_OBOUND: {
        sf_Bound *b = (sf_Bound *)o;
        sf_markvalue(S, b->obj);
        sf_markvalue(S, b->method);
        break;
    }
    case SF_OCOLON:
        sf_markobj(S, SF_O(((sf_Colon *)o)->fn));
        break;
    case SF_OCELL: {
        sf_Cell *c = (sf_Cell *)o;
        if (!c->open)                           /* an open cell's value is on the VM stack */
            sf_markvalue(S, c->closed);
        break;
    }
    case SF_OCLOSURE: {
        sf_Closure *c = (sf_Closure *)o;
        sf_markobj(S, SF_O(c->proto));
        for (i = 0; i < c->nups; i++)
            sf_markobj(S, SF_O(c->ups[i]));
        break;
    }
    case SF_OPROTO: {                           /* its names are in the program's string table */
        sf_Proto *p = (sf_Proto *)o;
        sf_markobj(S, SF_O(p->module));
        for (i = 0; i < p->nconsts; i++)
            sf_markvalue(S, p->consts[i]);
        for (i = 0; i < p->nprotos; i++)
            sf_markobj(S, SF_O(p->protos[i]));
        break;
    }
    case SF_OMODULE: {
        sf_Module *m = (sf_Module *)o;
        sf_markobj(S, SF_O(m->prog));
        sf_markobj(S, SF_O(m->proto));
        if (m->slots != NULL)
            for (i = 0; i < m->nslots; i++)
                sf_markvalue(S, m->slots[i]);
        if (m->symvals != NULL)
            for (i = 0; i < m->nsymbols; i++)
                sf_markvalue(S, m->symvals[i]);
        if (m->imports != NULL)
            for (i = 0; i < m->nimports; i++)
                sf_markvalue(S, m->imports[i].value);
        break;
    }
    case SF_OPROGRAM: {
        sf_Program *pr = (sf_Program *)o;
        for (i = 0; i < pr->nstrs; i++)
            sf_markobj(S, SF_O(pr->strs[i]));
        for (i = 0; i < pr->nmods; i++)
            sf_markobj(S, SF_O(pr->mods[i]));
        break;
    }
    default:
        break;
    }
}

#define FREEARR(p, n) do { if ((p) != NULL) sf_free(S, (p), (size_t)(n) * sizeof *(p)); } while (0)

void sf_freeobj(sf_State *S, sf_GC *o) {
    switch (o->type) {
    case SF_OSTR: {
        sf_Str *s = (sf_Str *)o;
        if (s->offs != NULL)
            sf_free(S, s->offs, (size_t)s->nchars * sizeof(uint32_t));
        break;
    }
    case SF_OLIST: {
        sf_List *l = (sf_List *)o;
        if (l->items != NULL)
            sf_free(S, l->items, (size_t)l->cap * sizeof(sf_Value));
        break;
    }
    case SF_ODICT: {
        sf_Dict *d = (sf_Dict *)o;
        if (d->ents != NULL)                    /* the index is in the same block */
            sf_free(S, d->ents, SF_DICTBYTES(d->cap, d->isize));
        break;
    }
    case SF_OOBJ:
        if (((sf_Obj *)o)->native != NULL)
            sf_objfree(S, (sf_Obj *)o);
        break;
    case SF_OCLASS: {
        sf_Class *c = (sf_Class *)o;
        if (c->fields != NULL)
            sf_free(S, c->fields, (size_t)c->nfields * sizeof(sf_Str *));
        if (c->defaults != NULL)
            sf_free(S, c->defaults, (size_t)c->ndefaults * sizeof(sf_Value));
        break;
    }
    case SF_OPROTO: {
        sf_Proto *p = (sf_Proto *)o;
        uint32_t i;
        FREEARR(p->code, p->ncode);
        FREEARR(p->lines, p->ncode);
        FREEARR(p->consts, p->nconsts);
        FREEARR(p->fields, p->nfields);
        FREEARR(p->upvals, p->nupvals);
        FREEARR(p->protos, p->nprotos);
        if (p->fcache != NULL)                  /* from the allocator itself (sf_vm.c site_cache) */
            sf_auxalloc(S, p->fcache, (size_t)sf_ncache(p) * sizeof(sf_FCache), 0);
        if (p->classes != NULL) {
            for (i = 0; i < p->nclasses; i++) {
                FREEARR(p->classes[i].fields, p->classes[i].nfields);
                FREEARR(p->classes[i].methods, p->classes[i].nmethods);
                FREEARR(p->classes[i].defaults, p->classes[i].ndefaults);
            }
            FREEARR(p->classes, p->nclasses);
        }
        FREEARR(p->diag, p->ndiag);
        break;
    }
    case SF_OMODULE: {
        sf_Module *m = (sf_Module *)o;
        FREEARR(m->slotnames, m->nslots);
        FREEARR(m->slots, m->nslots);
        FREEARR(m->deps, m->ndeps);
        FREEARR(m->imports, m->nimports);
        FREEARR(m->symbols, m->nsymbols);
        FREEARR(m->symvals, m->nsymbols);
        break;
    }
    case SF_OPROGRAM: {
        sf_Program *pr = (sf_Program *)o;
        FREEARR(pr->strs, pr->nstrs);
        FREEARR(pr->mods, pr->nmods);
        break;
    }
    default:
        break;
    }
    sf_free(S, o, o->size);
}

void sf_collect(sf_State *S) {
    sf_GC **link, *o;
    uint32_t i;
    if (S->nogc > 0)
        return;
    S->nogc++;                                  /* nothing allocates GC memory while collecting */
    S->ncollect++;
    for (i = 0; i < S->ntemps; i++)
        sf_markvalue(S, S->temps[i]);
    sf_markobj(S, SF_O(S->global));
    sf_markobj(S, SF_O(S->error));
    sf_markobj(S, SF_O(S->oom));
#if SF_STOPCHECK
    sf_markobj(S, SF_O(S->stopped_msg));
#endif
    sf_markobj(S, SF_O(S->s_tostr));
    sf_markobj(S, SF_O(S->builtins));
    sf_markobj(S, SF_O(S->bmodules));
    sf_markobj(S, SF_O(S->hostmods));
    sf_markobj(S, SF_O(S->hostapi));
    sf_markobj(S, SF_O(S->colon[0]));
    sf_markobj(S, SF_O(S->colon[1]));
    sf_markobj(S, SF_O(S->colon[2]));
    sf_markobj(S, SF_O(S->colonnames));
    sf_markobj(S, SF_O(S->s_x));
    sf_markobj(S, SF_O(S->s_init));
    for (i = 0; i < S->nrefs; i++)              /* the host's references (free ones hold numbers) */
        sf_markvalue(S, S->refs[i]);
    {                                           /* the VM (7.3): the live stack, frames, records, open cells */
        sf_Cell *c;
        for (i = 0; i < S->stacktop; i++)
            sf_markvalue(S, S->stack[i]);
        for (i = 0; i < S->nframes; i++) {
            sf_markobj(S, SF_O(S->frames[i].cl));
            sf_markvalue(S, S->frames[i].obj);
        }
        for (i = 0; i < S->nrecords; i++)
            sf_markvalue(S, S->records[i].target);
        for (c = S->openups; c != NULL; c = c->nextopen)
            sf_markobj(S, SF_O(c));
        sf_markobj(S, SF_O(S->program));
    }
    if (S->mark_roots != NULL)
        S->mark_roots(S, S->mark_ud);
    while (S->ngray > 0)
        traverse(S, S->gray[--S->ngray]);
    while (S->gcoverflow) {                     /* the mark stack could not grow: finish those objects now */
        S->gcoverflow = 0;
        for (o = S->objects; o != NULL; o = o->next)
            if (o->marked == 2) {
                o->marked = 1;
                traverse(S, o);
                while (S->ngray > 0)
                    traverse(S, S->gray[--S->ngray]);
            }
    }
    link = &S->objects;
    while ((o = *link) != NULL) {
        if (o->marked) {
            o->marked = 0;
            link = &o->next;
        } else {
            *link = o->next;
            sf_freeobj(S, o);
        }
    }
    S->next_gc = S->bytes > SIZE_MAX / 2 ? SIZE_MAX : S->bytes * 2 > SF_GC_FIRST ? S->bytes * 2 : SF_GC_FIRST;
    S->nogc--;
}
