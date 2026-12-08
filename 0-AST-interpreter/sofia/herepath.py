"""here(path): a path next to this file, written from the project folder (명세 7.3, 10.3).

Every file has its own `here`, a function bound to the file's folder: in lib/effect/shaders/blur.sf,
here('noise.png') is 'lib/effect/shaders/noise.png'. Passed to another file it keeps that folder.
The same path rules apply to resource paths a host opens (명세 10.3).
"""

from .values import Builtin


# Names Windows keeps for devices (with any extension: 'aux.txt' too, on Windows 10). Refused on every
# system, so a project that runs on Linux also runs on Windows (명세 7.3.2).
DEVICES = frozenset(['con', 'prn', 'aux', 'nul', 'conin$', 'conout$']
                    + [d + k for d in ('com', 'lpt') for k in '0123456789¹²³'])
BAD_CHARS = ':*?"<>|'       # not in a Windows file name; ':' would also name a drive or a stream (a.txt:x)


def ascii_lower(s):
    return ''.join(c.lower() if c.isascii() else c for c in s)


def path_error(p, where='here', names=True):
    """The message for a path here() (and file, and a host's resource loader) does not take, else None.
    `where` names the function in the message: 'here', 'file.read', ...
    names=False checks only the shape (NUL, empty, '\\', absolute, empty part, '.' and '..'): a module's
    file name in a .sfc (file_ok), whose module name is a name of the language."""
    if '\0' in p:
        return f'argument 1 of {where} must not contain a NUL character'
    if p == '':
        return f"invalid path '' in {where}; pass a relative path, e.g. 'light.png'"
    if '\\' in p:
        return f"invalid path '{p}' in {where}; use '/' instead of '\\'"
    if p.startswith('/') or (len(p) >= 2 and p[1] == ':' and p[0].isascii() and p[0].isalpha()):
        return f"invalid path '{p}' in {where}; the path must be relative"
    parts = p.split('/')
    if '' in parts:
        return f"invalid path '{p}' in {where}; remove the empty part"
    if '.' in parts or '..' in parts:
        return f"invalid path '{p}' in {where}; '.' and '..' cannot be used"
    if not names:
        return None
    for ch in p:                # the first character Windows does not take in a name
        if ch in BAD_CHARS:
            return f"invalid path '{p}' in {where}; '{ch}' cannot be used in a name"
        if ch < ' ':
            return f"invalid path '{p}' in {where}; a control character cannot be used in a name"
    for part in parts:          # Windows drops these: 'a.txt.' and 'a.txt ' would open 'a.txt'
        if part.endswith(('.', ' ')):
            return f"invalid path '{p}' in {where}; a name cannot end with '.' or a space"
    for part in parts:          # 'con', 'NUL.txt', 'com1 .log': a device on Windows, not a file
        if ascii_lower(part.split('.')[0].rstrip(' ')) in DEVICES:
            return f"invalid path '{p}' in {where}; '{part}' is a device name on Windows"
    return None


def file_ok(f):
    """A module's file name a here() can stand on: a project path ending in .sf (a damaged .sfc may
    carry anything there; 바이트코드.md 5.7)."""
    return f.endswith('.sf') and path_error(f, names=False) is None


def folder_of(f):
    return f.rsplit('/', 1)[0] + '/' if '/' in f else ''


def make_here(prefix):
    from .stdlib import arity, need

    def here(interp, args, info):
        arity(interp, info, args, 1, 1)
        p = need(interp, info, args, 0, 'str')
        msg = path_error(p)
        if msg:
            interp.raise_here(msg)
        return [prefix + p]
    return Builtin('here', here)


def unbound(interp, args, info):      # the pre-declared name's own value is never called (read_name)
    raise RuntimeError('internal: here() without a file')
