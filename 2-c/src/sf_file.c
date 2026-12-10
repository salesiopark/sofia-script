/* The standard module file (표준함수모듈 8.3; sfile.py): files of the project, `import file`.

   Paths follow here()'s rules (명세 7.3.2, sf_checkpath): relative, '/'-separated, no '.', '..', backslash,
   drive, ':' or Windows device name. They are opened from the process's current folder: the runners start
   a program with the project folder as the current folder (tools/sofia.c from VS Code, pixel.py),
   so that is the project folder (명세 10.3: the host chooses the root). A link is followed like the file it
   points to, as in sfile.py. Text is UTF-8 (a str); bytes are a list of numbers.

   An error or no memory jumps out of the function, so nothing of Sofia is made while a file or a folder is
   open, and no memory of our own is held across a jump:
   - a path for the system is made from the host's allocator (sp_make) just before the call and freed just
     after; the only jump is when it cannot be made, before anything is open;
   - a file is read to its end into a buffer of our own (slurp), closed, and only then the str or list is
     made, under sf_protect so the buffer is freed on every way out;
   - a folder's names are read under sf_protect, which closes the folder on every way out.
   Names are UTF-8: on Windows the wide file functions are used (the ANSI ones would garble Korean names). */
#if !defined(_WIN32) && !defined(_POSIX_C_SOURCE)
#define _POSIX_C_SOURCE 200809L     /* stat, mkdir, rmdir, opendir */
#endif

#include "sfconf.h"                 /* first: a build without the module needs none of the file headers */

#if !SF_NO_FILE
#include <errno.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32                       /* before sf_core.h: a Windows header has an enum member SF_ERROR */
#include <direct.h>
#include <windows.h>
#else
#include <dirent.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <unistd.h>
#endif
#endif

#include "sf_core.h"

#if !SF_NO_FILE

#define MARG(i) ((uint32_t)(i) < c->nargs ? S->stack[c->base + (i)] : SF_NIL)

/* ---------------------------------------------------------------- the platform (UTF-8 paths) */

/* n bytes of a path (and a tail, "/" and "*" for a folder's names), NUL-terminated for the system */
typedef struct SysPath {
#ifdef _WIN32
    wchar_t *w;
#else
    char *c;
#endif
    size_t size;                    /* bytes from the host's allocator (0: c is the caller's own string) */
} SysPath;

static void sp_free(sf_State *S, SysPath *sp);

static void sp_make(sf_State *S, SysPath *sp, const char *s, size_t n, const char *tail) {
    size_t t = tail != NULL ? strlen(tail) : 0, k;
#ifdef _WIN32
    int m = 0;
    if (n > 0) {
        if (n >= 0x10000000)
            sf_throw(S, S->oom);
        m = MultiByteToWideChar(CP_UTF8, 0, s, (int)n, NULL, 0);
        if (m <= 0)
            sf_throw(S, S->oom);
    }
    sp->size = ((size_t)m + t + 1) * sizeof(wchar_t);
    sp->w = (wchar_t *)sf_auxalloc(S, NULL, 0, sp->size);
    if (sp->w == NULL)
        sf_throw(S, S->oom);
    if (m > 0) {
        m = MultiByteToWideChar(CP_UTF8, 0, s, (int)n, sp->w, m);
        if (m <= 0) {
            sp_free(S, sp);
            sf_throw(S, S->oom);
        }
    }
    for (k = 0; k < t; k++)
        sp->w[m + k] = (wchar_t)tail[k];
    sp->w[m + t] = 0;
#else
    if (t == 0 && s[n] == 0) {      /* (the whole of a str: already NUL-terminated) */
        sp->c = (char *)s;
        sp->size = 0;
        return;
    }
    sp->size = sf_addsize(S, n, t + 1);
    sp->c = (char *)sf_auxalloc(S, NULL, 0, sp->size);
    if (sp->c == NULL)
        sf_throw(S, S->oom);
    memcpy(sp->c, s, n);
    for (k = 0; k < t; k++)
        sp->c[n + k] = tail[k];
    sp->c[n + t] = 0;
#endif
}

static void sp_free(sf_State *S, SysPath *sp) {
    if (sp->size > 0)
#ifdef _WIN32
        sf_auxalloc(S, sp->w, sp->size, 0);
#else
        sf_auxalloc(S, sp->c, sp->size, 0);
#endif
    sp->size = 0;
}

#ifdef _WIN32
static int win_errno(DWORD e) {     /* as Python's winerror_to_errno, for the reasons a message names */
    switch (e) {
    case ERROR_FILE_NOT_FOUND: case ERROR_PATH_NOT_FOUND: case ERROR_INVALID_DRIVE: return ENOENT;
    case ERROR_ACCESS_DENIED: case ERROR_SHARING_VIOLATION: case ERROR_LOCK_VIOLATION: return EACCES;
    case ERROR_DIR_NOT_EMPTY: return ENOTEMPTY;
    default: return EIO;
    }
}
#endif

/* 0 missing, 1 a file, 2 a folder: of n bytes of s. A link is followed: a broken one is missing. */
static int fs_kind(sf_State *S, const char *s, size_t n) {
    SysPath sp;
    int kind;
#ifdef _WIN32
    DWORD a;
    sp_make(S, &sp, s, n, NULL);
    a = GetFileAttributesW(sp.w);
    if (a != INVALID_FILE_ATTRIBUTES && (a & FILE_ATTRIBUTE_REPARSE_POINT)) {
        /* a symbolic link or a junction: what it points to (GetFileAttributesW tells of the link) */
        HANDLE h = CreateFileW(sp.w, 0, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, NULL,
                               OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS, NULL);
        BY_HANDLE_FILE_INFORMATION fi;
        a = INVALID_FILE_ATTRIBUTES;
        if (h != INVALID_HANDLE_VALUE) {
            if (GetFileInformationByHandle(h, &fi))
                a = fi.dwFileAttributes;
            CloseHandle(h);
        }
    }
    sp_free(S, &sp);
    kind = a == INVALID_FILE_ATTRIBUTES ? 0 : (a & FILE_ATTRIBUTE_DIRECTORY) ? 2 : 1;
#else
    struct stat st;
    sp_make(S, &sp, s, n, NULL);
    kind = stat(sp.c, &st) != 0 ? 0 : S_ISDIR(st.st_mode) ? 2 : 1;
    sp_free(S, &sp);
#endif
    return kind;
}

/* NULL with errno */
static FILE *fs_open(sf_State *S, const char *s, size_t n, const char *mode) {
    SysPath sp;
    FILE *f;
    int e;
#ifdef _WIN32
    wchar_t m[4];
    size_t k;
    for (k = 0; mode[k] && k < 3; k++)
        m[k] = (wchar_t)mode[k];
    m[k] = 0;
    sp_make(S, &sp, s, n, NULL);
    f = _wfopen(sp.w, m);
#else
    sp_make(S, &sp, s, n, NULL);
    f = fopen(sp.c, mode);
#endif
    e = errno;
    sp_free(S, &sp);
    errno = e;
    return f;
}

enum { MKDIR, RMDIR, REMOVE };

/* 0, or errno */
static int fs_do(sf_State *S, int what, const char *s, size_t n) {
    SysPath sp;
    int r, e;
    sp_make(S, &sp, s, n, NULL);
#ifdef _WIN32
    r = what == MKDIR ? _wmkdir(sp.w) : what == RMDIR ? _wrmdir(sp.w) : _wremove(sp.w);
#else
    r = what == MKDIR ? mkdir(sp.c, 0777) : what == RMDIR ? rmdir(sp.c) : remove(sp.c);
#endif
    e = errno;
    sp_free(S, &sp);
    return r == 0 ? 0 : e;
}

/* a folder's names, one by one ('.' and '..' left out) */
typedef struct Dir {
#ifdef _WIN32
    HANDLE h;
    WIN32_FIND_DATAW fd;
    int have;                       /* fd holds an entry not given out yet */
    DWORD err;                      /* why the names ended, when it was not their end */
#else
    DIR *d;
#endif
} Dir;

static void dir_init(Dir *d) {
#ifdef _WIN32
    d->h = INVALID_HANDLE_VALUE;
    d->have = 0;
    d->err = 0;
#else
    d->d = NULL;
#endif
}

/* 1 open, else 0 with errno */
static int dir_open(sf_State *S, Dir *d, const char *s, size_t n) {
    SysPath sp;
#ifdef _WIN32
    DWORD e;
    dir_init(d);
    sp_make(S, &sp, s, n, "/*");
    d->h = FindFirstFileW(sp.w, &d->fd);
    e = GetLastError();                         /* (before the free, which may change it) */
    sp_free(S, &sp);
    if (d->h != INVALID_HANDLE_VALUE) {
        d->have = 1;
        return 1;
    }
    if (e == ERROR_FILE_NOT_FOUND)              /* nothing in it */
        return 1;
    errno = win_errno(e);
    return 0;
#else
    int e;
    dir_init(d);
    sp_make(S, &sp, s, n, NULL);
    d->d = opendir(sp.c);
    e = errno;
    sp_free(S, &sp);
    errno = e;
    return d->d != NULL;
#endif
}

/* the next name as UTF-8 into name: 1, 0 at the end, -1 when the names could not be read (errno).
   A name that is not UTF-8 is left out, as in sfile.py (a lone UTF-16 half on Windows, bytes on Linux). */
static int dir_next(Dir *d, char *name, size_t cap) {
    for (;;) {
#ifdef _WIN32
        int n;
        if (!d->have) {
            if (d->err != 0) {
                errno = win_errno(d->err);
                return -1;
            }
            return 0;
        }
        n = WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, d->fd.cFileName, -1, name, (int)cap, NULL, NULL);
        if (!FindNextFileW(d->h, &d->fd)) {
            DWORD e = GetLastError();
            d->have = 0;
            d->err = e == ERROR_NO_MORE_FILES ? 0 : e;
        }
        if (n <= 0 || strcmp(name, ".") == 0 || strcmp(name, "..") == 0)
            continue;
        return 1;
#else
        struct dirent *e;
        size_t n;
        if (d->d == NULL)
            return 0;
        errno = 0;
        e = readdir(d->d);
        if (e == NULL)
            return errno != 0 ? -1 : 0;
        n = strlen(e->d_name);
        if (strcmp(e->d_name, ".") == 0 || strcmp(e->d_name, "..") == 0 || n + 1 > cap
            || !sf_utf8ok((const uint8_t *)e->d_name, n))
            continue;
        memcpy(name, e->d_name, n + 1);
        return 1;
#endif
    }
}

static void dir_close(Dir *d) {
#ifdef _WIN32
    if (d->h != INVALID_HANDLE_VALUE)
        FindClose(d->h);
#else
    if (d->d != NULL)
        closedir(d->d);
#endif
    dir_init(d);
}

/* ---------------------------------------------------------------- arguments and messages */

static const char *reason(int e) {
    if (e == ENOENT)
        return "no such file";
    if (e == EACCES || e == EPERM)
        return "permission denied";
    return "the system refused it";
}

/* argument 0, a path by here()'s rules (data is NUL-terminated: a str always is, and holds no NUL here) */
static sf_Str *path_arg(sf_State *S, sf_Call *c) {
    sf_Str *p = sf_asstr(sf_needarg(S, c, MARG(0), 0, SF_TSTR, "str"));
    sf_checkpath(S, p, sf_calldisplay(S, c));
    return p;
}

/* ---------------------------------------------------------------- reading */

#define READ_MAX ((size_t)UINT32_MAX - 64)      /* the longest str or list (32-bit lengths) */

typedef struct ReadJob {
    char *buf;                      /* the file, from the host's allocator */
    size_t len, cap;
    int text;
    sf_Value out;
} ReadJob;

/* the whole file, to its end, into j: 0, or errno. No memory, or a file too long for a str or a list:
   the file is closed, the buffer freed and the error thrown. */
static int slurp(sf_State *S, const sf_Str *p, ReadJob *j) {
    FILE *f = fs_open(S, p->data, p->len, "rb");
    if (f == NULL)
        return errno;
    for (;;) {
        size_t want, r;
        if (j->len == j->cap) {
            size_t cap = j->cap == 0 ? 4096 : j->cap > (READ_MAX + 1) / 2 ? READ_MAX + 1 : j->cap * 2;
            char *q = j->cap < READ_MAX + 1 ? (char *)sf_auxalloc(S, j->buf, j->cap, cap) : NULL;
            if (q == NULL) {
                fclose(f);
                if (j->buf != NULL)
                    sf_auxalloc(S, j->buf, j->cap, 0);
                j->buf = NULL;
                j->cap = j->len = 0;
                sf_throw(S, S->oom);
            }
            j->buf = q;
            j->cap = cap;
        }
        want = j->cap - j->len;
        r = fread(j->buf + j->len, 1, want, f);
        j->len += r;
        if (r < want)
            break;
    }
    if (ferror(f)) {
        fclose(f);
        return EIO;
    }
    fclose(f);
    if (j->len > READ_MAX) {
        sf_auxalloc(S, j->buf, j->cap, 0);
        j->buf = NULL;
        j->cap = j->len = 0;
        sf_throw(S, S->oom);
    }
    return 0;
}

static void read_body(sf_State *S, void *ud) {
    ReadJob *j = (ReadJob *)ud;
    if (j->text)
        j->out = sf_vstr(sf_newstr(S, j->buf, j->len));
    else {
        sf_List *l = sf_newlist(S, (uint32_t)j->len);
        size_t k;
        for (k = 0; k < j->len; k++)
            l->items[k] = sf_vnum((double)(unsigned char)j->buf[k]);
        l->len = (uint32_t)j->len;
        j->out = sf_vlist(l);
    }
    sf_pushtemp(S, j->out);
}

static uint32_t read_file(sf_State *S, sf_Call *c, int text) {
    sf_Str *p;
    ReadJob j;
    int e, err;
    uint32_t r;
    sf_arity(S, c, c->nargs, 1, 1);
    p = path_arg(S, c);
    if (fs_kind(S, p->data, p->len) == 2)
        sf_rterror(S, "cannot read '%S': it is a folder", p);
    memset(&j, 0, sizeof j);
    j.text = text;
    e = slurp(S, p, &j);
    if (e == 0 && text && !sf_utf8ok((const uint8_t *)j.buf, j.len))
        e = -1;
    if (e != 0) {
        if (j.buf != NULL)
            sf_auxalloc(S, j.buf, j.cap, 0);
        if (e < 0)
            sf_rterror(S, "cannot read '%S' as text: it is not UTF-8; use file.readBytes", p);
        sf_rterror(S, "cannot read '%S': %s", p, reason(e));
    }
    err = sf_protect(S, read_body, &j);
    if (j.buf != NULL)
        sf_auxalloc(S, j.buf, j.cap, 0);        /* freed on every way out */
    if (err)
        sf_rethrow(S);
    r = sf_ret1(S, c, j.out);
    sf_poptemp(S, 1);
    return r;
}

static uint32_t f_read(sf_State *S, sf_Call *c) { return read_file(S, c, 1); }
static uint32_t f_readBytes(sf_State *S, sf_Call *c) { return read_file(S, c, 0); }

/* ---------------------------------------------------------------- writing */

static void check_target(sf_State *S, sf_Str *p, const char *verb) {
    /* each folder it goes into must be there, from the top; a folder of its name is no file */
    size_t k, last = 0;
    for (k = 0; k < p->len; k++)
        if (p->data[k] == '/')
            last = k;
    for (k = 1; k < p->len; k++) {
        int kind;
        sf_Str *s;
        if (p->data[k] != '/')
            continue;
        kind = fs_kind(S, p->data, k);
        if (kind == 2)
            continue;
        if (kind == 1) {
            s = sf_newstr(S, p->data, k);
            sf_rterror(S, "cannot %s '%S': '%S' is a file", verb, p, s);
        }
        s = sf_newstr(S, p->data, last);
        sf_rterror(S, "cannot %s '%S': no folder '%S'; make it with file.makeDir('%S')", verb, p, s, s);
    }
    if (fs_kind(S, p->data, p->len) == 2)
        sf_rterror(S, "cannot %s '%S': it is a folder", verb, p);
}

static void put_bytes(sf_State *S, sf_Str *p, const char *mode, const char *verb, const char *data, size_t n) {
    FILE *f = fs_open(S, p->data, p->len, mode);
    int e;
    if (f == NULL)
        sf_rterror(S, "cannot %s '%S': %s", verb, p, reason(errno));
    e = n > 0 && fwrite(data, 1, n, f) != n ? EIO : 0;
    if (fclose(f) != 0 && e == 0)
        e = EIO;
    if (e != 0)
        sf_rterror(S, "cannot %s '%S': %s", verb, p, reason(e));
}

static uint32_t text_out(sf_State *S, sf_Call *c, const char *mode, const char *verb) {
    sf_Str *p, *s;
    sf_arity(S, c, c->nargs, 2, 2);
    p = path_arg(S, c);
    s = sf_asstr(sf_needarg(S, c, MARG(1), 1, SF_TSTR, "str"));
    check_target(S, p, verb);
    put_bytes(S, p, mode, verb, s->data, s->len);
    return 0;
}

static uint32_t f_write(sf_State *S, sf_Call *c) { return text_out(S, c, "wb", "write"); }
static uint32_t f_append(sf_State *S, sf_Call *c) { return text_out(S, c, "ab", "append to"); }

static uint32_t f_writeBytes(sf_State *S, sf_Call *c) {
    sf_Str *p;
    sf_List *l;
    uint32_t k;
    FILE *f;
    int e = 0;
    sf_arity(S, c, c->nargs, 2, 2);
    p = path_arg(S, c);
    l = sf_aslist(sf_needarg(S, c, MARG(1), 1, SF_TLIST, "list"));
    for (k = 0; k < l->len; k++) {              /* every item checked before anything is written */
        sf_Value v = l->items[k];
        double x = sf_isnum(v) ? sf_tonum(v) : -1;
        if (!sf_isnum(v) || !isfinite(x) || x != floor(x) || x < 0 || x > 255) {
            char got[32];
            if (sf_isnum(v))
                sf_fmtnum(x, got, sizeof got);
            else
                snprintf(got, sizeof got, "%s", sf_typename(v));
            sf_rterror(S, "item %u of argument 2 of %S must be an integer from 0 to 255 (got %s)", k, sf_calldisplay(S, c), got);
        }
    }
    check_target(S, p, "write");
    f = fs_open(S, p->data, p->len, "wb");
    if (f == NULL)
        sf_rterror(S, "cannot write '%S': %s", p, reason(errno));
    for (k = 0; k < l->len && e == 0;) {        /* (the list is read only: nothing is made while it is open) */
        unsigned char buf[4096];
        size_t n = 0;
        while (k < l->len && n < sizeof buf)
            buf[n++] = (unsigned char)sf_tonum(l->items[k++]);
        if (fwrite(buf, 1, n, f) != n)
            e = EIO;
    }
    if (fclose(f) != 0 && e == 0)
        e = EIO;
    if (e != 0)
        sf_rterror(S, "cannot write '%S': %s", p, reason(e));
    return 0;
}

/* ---------------------------------------------------------------- folders */

static uint32_t f_exists(sf_State *S, sf_Call *c) {
    sf_Str *p;
    sf_arity(S, c, c->nargs, 1, 1);
    p = path_arg(S, c);
    return sf_ret1(S, c, sf_vbool(fs_kind(S, p->data, p->len) != 0));
}

static uint32_t f_isDir(sf_State *S, sf_Call *c) {
    sf_Str *p;
    sf_arity(S, c, c->nargs, 1, 1);
    p = path_arg(S, c);
    return sf_ret1(S, c, sf_vbool(fs_kind(S, p->data, p->len) == 2));
}

static uint32_t f_remove(sf_State *S, sf_Call *c) {
    sf_Str *p;
    int kind, e;
    sf_arity(S, c, c->nargs, 1, 1);
    p = path_arg(S, c);
    kind = fs_kind(S, p->data, p->len);
    if (kind == 0)
        sf_rterror(S, "cannot remove '%S': no such file", p);
    if (kind == 2) {                            /* the system tells whether the folder is empty */
        e = fs_do(S, RMDIR, p->data, p->len);
        if (e == ENOTEMPTY || e == EEXIST)
            sf_rterror(S, "cannot remove '%S': the folder is not empty", p);
    } else
        e = fs_do(S, REMOVE, p->data, p->len);
    if (e != 0)
        sf_rterror(S, "cannot remove '%S': %s", p, reason(e));
    return 0;
}

typedef struct ListJob {
    Dir d;
    sf_Str *p;
    sf_List *out;
} ListJob;

static void list_body(sf_State *S, void *ud) {
    ListJob *j = (ListJob *)ud;
    char name[1100];                            /* (a name is 255 UTF-16 units or bytes at most) */
    int r;
    j->out = sf_newlist(S, 0);
    sf_pushtemp(S, sf_vlist(j->out));           /* (kept until it is returned) */
    while ((r = dir_next(&j->d, name, sizeof name)) > 0)
        sf_listpush(S, j->out, sf_vstr(sf_newstr(S, name, strlen(name))));
    if (r < 0) {
        int e = errno;
        sf_rterror(S, "cannot list '%S': %s", j->p, reason(e));
    }
}

static int by_bytes(const void *a, const void *b) {       /* byte order: the code point order of UTF-8 */
    const sf_Str *x = sf_asstr(*(const sf_Value *)a), *y = sf_asstr(*(const sf_Value *)b);
    uint32_t n = x->len < y->len ? x->len : y->len;
    int r = memcmp(x->data, y->data, n);
    return r != 0 ? r : (x->len > y->len) - (x->len < y->len);
}

static uint32_t f_list(sf_State *S, sf_Call *c) {
    sf_Str *p = NULL;
    const char *where = ".";
    size_t wn = 1;
    ListJob j;
    int kind, err;
    uint32_t r;
    sf_arity(S, c, c->nargs, 0, 1);
    if (c->nargs > 0 && !sf_isnilv(MARG(0))) {
        p = path_arg(S, c);
        where = p->data;
        wn = p->len;
    }
    kind = fs_kind(S, where, wn);
    if (p == NULL)
        p = sf_newstr(S, "", 0);
    sf_pushtemp(S, sf_vstr(p));                 /* (before anything is open) */
    if (kind != 2)
        sf_rterror(S, kind == 1 ? "cannot list '%S': it is not a folder" : "cannot list '%S': no such folder", p);
    memset(&j, 0, sizeof j);
    j.p = p;
    if (!dir_open(S, &j.d, where, wn)) {
        int e = errno;
        sf_rterror(S, "cannot list '%S': %s", p, reason(e));
    }
    err = sf_protect(S, list_body, &j);
    dir_close(&j.d);                            /* closed on every way out */
    if (err)
        sf_rethrow(S);
    if (j.out->len > 1)
        qsort(j.out->items, j.out->len, sizeof(sf_Value), by_bytes);
    r = sf_ret1(S, c, sf_vlist(j.out));
    sf_poptemp(S, 2);                           /* p and the list */
    return r;
}

static uint32_t f_makeDir(sf_State *S, sf_Call *c) {
    sf_Str *p;
    size_t k;
    sf_arity(S, c, c->nargs, 1, 1);
    p = path_arg(S, c);
    for (k = 1; k <= p->len; k++) {             /* each folder of the path, from the top */
        int kind, e;
        if (k < p->len && p->data[k] != '/')
            continue;
        kind = fs_kind(S, p->data, k);
        if (kind == 2)
            continue;
        if (kind == 1) {
            sf_Str *s = sf_newstr(S, p->data, k);
            sf_rterror(S, "cannot make folder '%S': '%S' is a file", p, s);
        }
        e = fs_do(S, MKDIR, p->data, k);
        if (e != 0 && fs_kind(S, p->data, k) != 2)  /* (made by another program meanwhile: there, as asked) */
            sf_rterror(S, "cannot make folder '%S': %s", p, reason(e));
    }
    return 0;
}

sf_NativeFn sf_filefn(const char *name) {
    static const struct {
        const char *name;
        sf_NativeFn fn;
    } F[] = {{"read", f_read}, {"write", f_write}, {"append", f_append}, {"readBytes", f_readBytes},
             {"writeBytes", f_writeBytes}, {"exists", f_exists}, {"isDir", f_isDir}, {"remove", f_remove},
             {"list", f_list}, {"makeDir", f_makeDir}, {NULL, NULL}};
    int k;
    for (k = 0; F[k].name != NULL; k++)
        if (strcmp(F[k].name, name) == 0)
            return F[k].fn;
    return NULL;
}

#else

sf_NativeFn sf_filefn(const char *name) {      /* (not registered in this build, sfconf.h) */
    (void)name;
    return NULL;
}

#endif
