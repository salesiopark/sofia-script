/* sofia: the console runner (언어명세 10.2) and the test tool of the C implementation.

    sofia [--host H] FILE.sfc               run the program: its output on stdout (on a pipe, each line when it
                                            is written), an error on stderr (exit 1;
                                            4 more when a standard function not written yet was called). Then
                                            the host's own run (the fake host's frames) and its log lines,
                                            each written 'host: LINE'
    sofia [--host H] --hostlist OUT         write the host registration list file (sofia.h sf_hostlist)
    sofia --steps N ... FILE.sfc            stop after N instructions with 'step budget used up', which pcall
                                            does not catch (tests: damaged files may loop forever, 7.5)

    sofia [--host H] --verify FILE...       one line per file: 'ok FUNCS INSTRUCTIONS STATES' or 'error "msg"'
    sofia [--host H] --dump FILE...         what the reader made of each file (tests/sfc_diff.py compares it
                                            with the reference implementation's)

   H is a test host of tools/hosts.c: console (the default: input, as run.py registers it), none, fake,
   native, physics, regress, api. --func NAME SIG registers a function that only says it is not written (for
   reading files built for other hosts). A FILE written @LIST names a text file with one path per line.
   Strings in the dump are quoted and every byte outside printable ASCII is written \xNN. */
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#include <sys/stat.h>
#endif

#include "../src/sf_core.h"
#include "../src/sf_opcodes.h"
#include "hosts.h"

static void esc(const char *s, size_t n) {
    size_t i;
    putchar('"');
    for (i = 0; i < n; i++) {
        unsigned char c = (unsigned char)s[i];
        if (c == '\\')
            fputs("\\\\", stdout);
        else if (c == '"')
            fputs("\\\"", stdout);
        else if (c >= 0x20 && c < 0x7F)
            putchar(c);
        else
            printf("\\x%02x", c);
    }
    putchar('"');
}

static void escs(const sf_Str *s) {
    if (s == NULL)
        fputs("-", stdout);
    else
        esc(s->data, s->len);
}

static void ref(const sf_Ref *r) {
    static const char *const kinds[] = {"-", "expr", "name", "field"};
    if (r->kind == SF_REFNONE) {
        fputs("-", stdout);
        return;
    }
    printf("%s:", kinds[r->kind]);
    if (r->kind != SF_REFEXPR) {
        escs(r->name);
        putchar(':');
    }
    if (r->text != NULL)
        escs(r->text);
    else
        fputs("\"x\"", stdout);
}

static void dumpproto(const sf_Proto *p, int depth) {
    static const char *const upkinds[] = {"reg", "up", "class"};
    uint32_t i, j;
    printf("proto %d ", depth);
    escs(p->display);
    fputs(" name=", stdout);
    escs(p->name);
    printf(" line=%u nparams=%u flags=%u nregs=%u\n", p->line, (unsigned)p->nparams, (unsigned)p->flags,
           (unsigned)p->nregs);
    fputs("code", stdout);
    for (i = 0; i < p->ncode; i++)
        printf(" %08x", (unsigned)p->code[i]);
    fputs("\nlines", stdout);
    for (i = 0; i < p->ncode; i++)
        printf(" %u", (unsigned)p->lines[i]);
    putchar('\n');
    for (i = 0; i < p->nconsts; i++) {
        sf_Value k = p->consts[i];
        if (sf_istag(k, SF_TSTR)) {
            fputs("const str ", stdout);
            escs(sf_asstr(k));
            putchar('\n');
        } else
            printf("const num %08x%08x\n", (unsigned)(k >> 32), (unsigned)(k & 0xFFFFFFFFu));
    }
    for (i = 0; i < p->nfields; i++) {
        fputs("field ", stdout);
        escs(p->fields[i]);
        putchar('\n');
    }
    for (i = 0; i < p->nupvals; i++) {
        printf("upval %s %u ", upkinds[p->upvals[i].kind], (unsigned)p->upvals[i].idx);
        escs(p->upvals[i].name);
        putchar('\n');
    }
    for (i = 0; i < p->nclasses; i++) {
        const sf_ClassDesc *c = &p->classes[i];
        fputs("class ", stdout);
        escs(c->name);
        printf(" line=%u parent=%u\n", c->line, (unsigned)c->has_parent);
        for (j = 0; j < c->nfields; j++) {
            fputs("cfield ", stdout);
            escs(c->fields[j].name);
            printf(" %u\n", c->fields[j].n);
        }
        for (j = 0; j < c->nmethods; j++) {
            fputs("method ", stdout);
            escs(c->methods[j].name);
            printf(" %u\n", c->methods[j].n);
        }
        for (j = 0; j < c->ndefaults; j++)
            printf("default %u\n", c->defaults[j]);
    }
    for (i = 0; i < p->ndiag; i++) {
        const sf_Diag *d = &p->diag[i];
        if (d->line == p->lines[d->pc] && d->subject.kind == SF_REFNONE && d->func.kind == SF_REFNONE
            && d->name == NULL && d->recv == NULL && !d->cls)
            continue;                           /* the same as having no record (5.5) */
        printf("diag %u line=%u subject=", d->pc, d->line);
        ref(&d->subject);
        fputs(" func=", stdout);
        ref(&d->func);
        fputs(" name=", stdout);
        escs(d->name);
        fputs(" recv=", stdout);
        escs(d->recv);
        printf(" cls=%u\n", (unsigned)d->cls);
    }
    for (i = 0; i < p->nprotos; i++)
        dumpproto(p->protos[i], depth + 1);
}

static void showvalue(sf_Value v) {   /* a function by its display name, a number by its bits */
    if (sf_isnum(v))
        printf("num:%08x%08x", (unsigned)(v >> 32), (unsigned)(v & 0xFFFFFFFFu));
    else if (sf_isfunc(v) && sf_objtype(v) == SF_ONATIVE) {
        fputs("func:", stdout);
        escs(((sf_Native *)sf_ptr(v))->display);
    } else
        fputs(sf_typename(v), stdout);
}

static void dump(const sf_Program *pr) {
    uint32_t k, i;
    for (k = 0; k < pr->nmods; k++) {
        const sf_Module *m = pr->mods[k];
        printf("module %u name=", k);
        escs(m->name);
        fputs(" file=", stdout);
        escs(m->file);
        printf(" main=%d\nslots", (int)m->mainslot);
        for (i = 0; i < m->nslots; i++) {
            putchar(' ');
            escs(m->slotnames[i]);
        }
        fputs("\ndeps", stdout);
        for (i = 0; i < m->ndeps; i++)
            printf(" %u", m->deps[i]);
        putchar('\n');
        for (i = 0; i < m->nimports; i++) {
            const sf_Import *e = &m->imports[i];
            if (e->kind == 0) {
                printf("import mod=%u slot=%u label=", e->mod, e->slot);
                escs(e->label);
            } else {
                fputs("import host=", stdout);
                escs(e->target);
                fputs(" key=", stdout);
                escs(e->key);
                fputs(" label=", stdout);
                escs(e->label);
                fputs(" value=", stdout);
                showvalue(e->value);
            }
            putchar('\n');
        }
        for (i = 0; i < m->nsymbols; i++) {
            fputs("symbol ", stdout);
            escs(m->symbols[i]);
            putchar(' ');
            showvalue(m->symvals[i]);
            putchar('\n');
        }
        dumpproto(m->proto, 0);
    }
}

/* ---------------------------------------------------------------- files */

typedef struct Job {
    const char *data;
    size_t size;
    sf_Program *prog;
} Job;

static void job_load(sf_State *S, void *ud) {
    Job *j = (Job *)ud;
    j->prog = sf_load(S, j->data, j->size);
}

static char *readfile(const char *path, size_t *size) {
    FILE *f = fopen(path, "rb");
    char *buf = NULL;
    size_t n = 0, cap = 0, got;
    if (f == NULL)
        return NULL;
    for (;;) {
        if (n == cap) {
            char *b;
            cap = cap ? cap * 2 : 65536;
            b = (char *)realloc(buf, cap);
            if (b == NULL) {
                free(buf);
                fclose(f);
                return NULL;
            }
            buf = b;
        }
        got = fread(buf + n, 1, cap - n, f);
        n += got;
        if (got == 0)
            break;
    }
    if (ferror(f)) {                            /* (a read that failed is no end of file) */
        free(buf);
        fclose(f);
        return NULL;
    }
    fclose(f);
    *size = n;
    return buf != NULL ? buf : (char *)malloc(1);
}

static int peak;                /* --peak: also the most bytes the verifier held for the file */
static uint64_t steplimit;      /* --steps N: the tests' step budget (7.5, sfc_tests.BudgetVM) ... */
static int limited;             /* ... given (0 is a limit too: no instruction runs) */
static int mark_stubs;          /* --mark-stubs: a call of a function not written yet writes \x01NOTYET\x01 */

static void to_file(void *ud, const char *s, size_t n) {
    fwrite(s, 1, n, (FILE *)ud);
}

/* The program's output when stdout is a pipe (an editor's output panel reads it): each line goes out when
   it is written, as on a console, so a long-running program shows its lines as it goes. The C library
   would hold a pipe's output until its buffer is full or the program ends. Only when it is sent changes:
   the bytes are the same. A file keeps the full buffer. */
static void to_pipe(void *ud, const char *s, size_t n) {
    (void)ud;
    fwrite(s, 1, n, stdout);
    if (memchr(s, '\n', n) != NULL)
        fflush(stdout);
}

static int stdout_is_pipe(void) {
#ifdef _WIN32
    struct _stat st;
    return _fstat(_fileno(stdout), &st) == 0 && (st.st_mode & _S_IFMT) == _S_IFIFO;
#else
    return 0;                                   /* (elsewhere the C library's own buffering) */
#endif
}

static void log_line(void *ud, const char *s, size_t n) {
    /* the host's log: 'host: ' before each line */
    int *bol = (int *)ud;
    size_t i, from = 0;
    for (i = 0; i < n; i++)
        if (s[i] == '\n') {
            if (*bol)
                fputs("host: ", stdout);
            fwrite(s + from, 1, i + 1 - from, stdout);
            from = i + 1;
            *bol = 1;
        }
    if (from < n) {
        if (*bol)
            fputs("host: ", stdout);
        fwrite(s + from, 1, n - from, stdout);
        *bol = 0;
    }
}

static int run_program(sf_State *S, const char *path) {
    /* the public API: sf_runbytecode, then the host's run and log */
    size_t size, len = 0;
    char *data = readfile(path, &size);
    const char *msg = NULL;
    int rc, bol = 1;
    if (data == NULL) {
        fprintf(stderr, "sofia: cannot read %s\n", path);
        return 1;
    }
    S->stubmark = (uint8_t)mark_stubs;
    S->steplimit = steplimit;
    S->limited = (uint8_t)limited;
    S->steps = 0;
    rc = sf_runbytecode(S, data, size);
#if SF_OPCOUNT
    if (getenv("SF_OPCOUNT_FILE") != NULL) {    /* the measuring build: instructions run, by name */
        FILE *oc = fopen(getenv("SF_OPCOUNT_FILE"), "w");
        int k;
        if (oc != NULL) {
            for (k = 0; k < SF_NOPS; k++)
                if (S->opcount[k] != 0)
                    fprintf(oc, "%s %llu\n", sf_opinfo[k].name, (unsigned long long)S->opcount[k]);
            fclose(oc);
        }
    }
#endif
    free(data);
    if (rc == SF_OK)
        rc = host_run(S, &msg, &len);
    else
        msg = sf_errormsg(S, &len);
    if (rc == SF_OK)
        host_log(S, log_line, &bol);
    fflush(stdout);
    if (rc != SF_OK) {
        fwrite(msg, 1, len, stderr);
        fputc('\n', stderr);
        return S->stubcalled ? 5 : 1;
    }
    return S->stubcalled ? 4 : 0;               /* +4: a function of 7.4 was called (tests) */
}

static int run_one(sf_State *S, const char *path, int dumping) {
    Job job;
    char *data;
    uint32_t funcs = S->vstats.funcs;
    uint64_t ins = S->vstats.ins, states = S->vstats.states;
    int rc;
    data = readfile(path, &job.size);
    if (data == NULL) {
        printf("error cannot read %s\n", path);
        return 1;
    }
    job.data = data;
    job.prog = NULL;
    S->vstats.peak = 0;
    rc = sf_protect(S, job_load, &job);
    free(data);
    if (rc != 0) {
        fputs("error ", stdout);
        escs(S->error);
        putchar('\n');
        return 1;
    }
    if (dumping)
        dump(job.prog);                         /* no allocation while dumping */
    else
    {
        printf("ok %u %u %u", (unsigned)(S->vstats.funcs - funcs), (unsigned)(S->vstats.ins - ins),
               (unsigned)(S->vstats.states - states));
        if (peak)
            printf(" peak=%lu", (unsigned long)S->vstats.peak);
        putchar('\n');
    }
    return 0;
}

/* the default allocator, counting: every byte must come back by sf_close */
static size_t live;

static void *counting_alloc(void *ud, void *ptr, size_t oldsize, size_t newsize) {
    (void)ud;
    if (newsize == 0) {
        live -= oldsize;
        free(ptr);
        return NULL;
    }
    ptr = realloc(ptr, newsize);
    if (ptr != NULL)
        live += newsize - oldsize;
    return ptr;
}

static int usage(void) {
    fputs("usage: sofia [--host none|console|fake|native|physics|regress|api] [--func NAME SIG]... [--hostlist OUT]\n"
          "             [--steps N] [--peak] [--mark-stubs] (FILE.sfc | (--verify | --dump) FILE...)\n"
          "       (@LIST, with --verify or --dump: paths from a file; --help: this text)\n", stderr);
    return 2;
}

/* What each argument is, from one reading of the command line (so a value that looks like an option, as in
   --host --func, is that option's value and nothing else). */
enum { A_FILE = 0, A_OPT, A_FUNC };             /* A_FUNC: the NAME of --func NAME SIG */

typedef struct Setup {
    int argc;
    char **argv;
    const unsigned char *what;
    int bad;                    /* the argument number of a registration that failed */
    int code;
} Setup;

static void setup(sf_State *S, void *ud) {
    Setup *s = (Setup *)ud;
    int i;
    sf_openlibs(S);
    for (i = 1; i < s->argc; i++)
        if (s->what[i] == A_FUNC) {
            int rc = sf_regfunc(S, s->argv[i], NULL, s->argv[i + 1]);
            if (rc != 0 && s->bad == 0) {
                s->bad = i;
                s->code = rc;
            }
        }
}

static int bad_usage(unsigned char *what, const char *msg, const char *arg) {
    fprintf(stderr, "sofia: %s%s\n", msg, arg);
    free(what);
    return usage();
}

int main(int argc, char **argv) {
    sf_State *S;
    int dumping = -1, i, rc = 0, nfiles = 0;
    const char *host = "console", *hostlist = NULL;
    Setup su;
    unsigned char *what = (unsigned char *)calloc((size_t)argc + 1, 1);
    if (what == NULL)
        return 1;
    for (i = 1; i < argc; i++) {
        const char *a = argv[i];
        int need = 0;                           /* the values the option takes */
        if (a[0] != '-') {                      /* a file, or @LIST */
            nfiles++;
            continue;
        }
        what[i] = A_OPT;
        if (strcmp(a, "--help") == 0) {
            free(what);
            usage();
            return 0;
        } else if (strcmp(a, "--func") == 0)
            need = 2;
        else if (strcmp(a, "--host") == 0 || strcmp(a, "--hostlist") == 0 || strcmp(a, "--steps") == 0)
            need = 1;
        else if (strcmp(a, "--peak") == 0)
            peak = 1;
        else if (strcmp(a, "--mark-stubs") == 0)
            mark_stubs = 1;
        else if (strcmp(a, "--verify") == 0)
            dumping = 0;
        else if (strcmp(a, "--dump") == 0)
            dumping = 1;
        else
            return bad_usage(what, "unknown option ", a);
        if (i + need >= argc)
            return bad_usage(what, a, need == 2 ? " needs a name and a signature" : " needs a value");
        if (need == 2) {
            what[i + 1] = A_FUNC;
            what[i + 2] = A_OPT;
        } else if (need == 1) {
            const char *v = argv[i + 1];
            what[i + 1] = A_OPT;
            if (a[2] == 's') {                  /* --steps: digits only */
                char *end;
                errno = 0;
                steplimit = (uint64_t)strtoull(v, &end, 10);
                if (v[0] < '0' || v[0] > '9' || *end != 0 || errno == ERANGE)
                    return bad_usage(what, "--steps takes a whole number, 0 or more: ", v);
                limited = 1;
            } else if (a[6] == 0)               /* --host */
                host = v;
            else
                hostlist = v;
        }
        i += need;
    }
    if ((nfiles == 0 && hostlist == NULL) || (dumping < 0 && nfiles > 1)) {
        free(what);
        return usage();
    }
#ifdef _WIN32
    _setmode(_fileno(stdout), _O_BINARY);       /* the program's bytes as they are */
    _setmode(_fileno(stderr), _O_BINARY);
    _setmode(_fileno(stdin), _O_BINARY);        /* input() reads bytes (a 0x1A is not the end) */
#endif
    S = sf_newstate(counting_alloc, NULL);
    if (S == NULL)
        return 1;
    if (stdout_is_pipe())
        sf_setwrite(S, to_pipe, NULL);
    rc = host_setup(S, host);
    if (rc != SF_OK) {
        fprintf(stderr, "sofia: host '%s': %s\n", host, rc < 0 ? "no such test host" : "registration failed");
        host_end(S);
        sf_close(S);
        free(what);
        return 2;
    }
    su.argc = argc;
    su.argv = argv;
    su.what = what;
    su.bad = su.code = 0;
    if (sf_protect(S, setup, &su) != 0) {
        fprintf(stderr, "sofia: %s\n", S->error->data);
        host_end(S);
        sf_close(S);
        free(what);
        return 2;
    }
    if (su.bad) {
        fprintf(stderr, "sofia: cannot register '%s': %s\n", argv[su.bad],
                su.code == -1 ? "the name is already a built-in or a module" : "bad signature");
        host_end(S);
        sf_close(S);
        free(what);
        return 2;
    }
    if (hostlist != NULL) {
        FILE *f = fopen(hostlist, "wb");
        int failed = f == NULL || sf_hostlist(S, to_file, f) != SF_OK;
        if (f != NULL && fclose(f) != 0)
            failed = 1;
        if (failed) {                           /* (and no program is run after it: its code would hide this) */
            fprintf(stderr, "sofia: cannot write %s\n", hostlist);
            host_end(S);
            sf_close(S);
            free(what);
            return 2;
        }
    }
    for (i = 1; i < argc; i++) {
        if (what[i] != A_FILE)
            continue;
        if (dumping < 0) {
            if (argv[i][0] == '@') {
                fprintf(stderr, "sofia: %s: a list of files is for --verify and --dump\n", argv[i]);
                rc = 2;
                continue;
            }
            rc = run_program(S, argv[i]);
            continue;
        }
        if (argv[i][0] == '@') {
            FILE *f = fopen(argv[i] + 1, "r");
            char line[4096];
            if (f == NULL) {
                printf("error cannot read %s\n", argv[i] + 1);
                rc = 1;
                continue;
            }
            while (fgets(line, sizeof line, f) != NULL) {
                size_t n = strlen(line);
                while (n > 0 && (line[n - 1] == '\n' || line[n - 1] == '\r'))
                    line[--n] = 0;
                if (n == 0)
                    continue;
                if (dumping)
                    printf("=== %s\n", line);
                rc |= run_one(S, line, dumping);
            }
            fclose(f);
        } else {
            if (dumping)
                printf("=== %s\n", argv[i]);
            rc |= run_one(S, argv[i], dumping);
        }
    }
    host_end(S);
    sf_close(S);
    free(what);
    if (live != 0) {
        fprintf(stderr, "sofia: %lu bytes not given back\n", (unsigned long)live);
        return 3;
    }
    return rc;
}
