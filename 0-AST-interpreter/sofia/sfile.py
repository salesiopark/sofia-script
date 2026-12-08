"""file module (표준함수모듈 8.3): files of the project folder, `import file`.

Paths follow here()'s rules (명세 7.3.2): '/'-separated, relative to the project folder, no '.', '..',
backslash, drive, ':' or a Windows device name. A library's own files are reached with here('x.txt').
Text is UTF-8 (a str), bytes are a list of numbers 0..255. A link (symbolic link, junction) is followed
like the file it points to: the project folder is trusted (표준함수모듈 8.3).
"""

import errno
import math
import os

from .herepath import path_error
from .values import Builtin, SList, fmt_num, type_name


def mk_file(interp):
    from .stdlib import arity, need

    def on_disk(parts):
        return os.path.join(interp.root, *parts)

    def where(info, args, i=0):
        """The checked path argument i, and where it is on the disk."""
        p = need(interp, info, args, i, 'str')
        msg = path_error(p, info.display)
        if msg:
            interp.raise_here(msg)
        return p, on_disk(p.split('/'))

    def refused(e):
        if isinstance(e, FileNotFoundError) or e.errno == errno.ENOENT:
            return 'no such file'
        if isinstance(e, PermissionError) or e.errno in (errno.EACCES, errno.EPERM):
            return 'permission denied'
        return 'the system refused it'

    def read_bytes(info, args, verb):
        p, full = where(info, args)
        if os.path.isdir(full):
            interp.raise_here(f"cannot {verb} '{p}': it is a folder")
        try:
            with open(full, 'rb') as f:
                return p, f.read()
        except OSError as e:
            interp.raise_here(f"cannot {verb} '{p}': {refused(e)}")

    def write_bytes(p, full, data, mode, verb):
        parts = p.split('/')
        for k in range(1, len(parts)):          # each folder it goes into, from the top
            d = on_disk(parts[:k])
            if os.path.isdir(d):
                continue
            if os.path.exists(d):
                interp.raise_here(f"cannot {verb} '{p}': '{'/'.join(parts[:k])}' is a file")
            folder = '/'.join(parts[:-1])
            interp.raise_here(f"cannot {verb} '{p}': no folder '{folder}'; make it with file.makeDir('{folder}')")
        if os.path.isdir(full):
            interp.raise_here(f"cannot {verb} '{p}': it is a folder")
        try:
            with open(full, mode) as f:
                f.write(data)
        except OSError as e:
            interp.raise_here(f"cannot {verb} '{p}': {refused(e)}")
        return []

    def f_read(interp, args, info):
        arity(interp, info, args, 1, 1)
        p, data = read_bytes(info, args, 'read')
        try:
            return [data.decode('utf-8')]
        except UnicodeDecodeError:
            interp.raise_here(f"cannot read '{p}' as text: it is not UTF-8; use file.readBytes")

    def f_readBytes(interp, args, info):
        arity(interp, info, args, 1, 1)
        _, data = read_bytes(info, args, 'read')
        return [SList([float(b) for b in data])]

    def f_write(interp, args, info):
        arity(interp, info, args, 2, 2)
        p, full = where(info, args)
        s = need(interp, info, args, 1, 'str')
        return write_bytes(p, full, s.encode('utf-8'), 'wb', 'write')

    def f_append(interp, args, info):
        arity(interp, info, args, 2, 2)
        p, full = where(info, args)
        s = need(interp, info, args, 1, 'str')
        return write_bytes(p, full, s.encode('utf-8'), 'ab', 'append to')

    def f_writeBytes(interp, args, info):
        arity(interp, info, args, 2, 2)
        p, full = where(info, args)
        items = need(interp, info, args, 1, 'list').items
        out = bytearray()
        for k, v in enumerate(items):           # every item checked before anything is written
            if not isinstance(v, float) or not math.isfinite(v) or v != math.floor(v) or not 0 <= v <= 255:
                got = fmt_num(v) if isinstance(v, float) else type_name(v)
                interp.raise_here(f'item {k} of argument 2 of {info.display} must be an integer from 0 to 255 '
                                  f'(got {got})')
            out.append(int(v))
        return write_bytes(p, full, bytes(out), 'wb', 'write')

    def f_exists(interp, args, info):
        arity(interp, info, args, 1, 1)
        _, full = where(info, args)
        return [os.path.exists(full)]

    def f_isDir(interp, args, info):
        arity(interp, info, args, 1, 1)
        _, full = where(info, args)
        return [os.path.isdir(full)]

    def f_remove(interp, args, info):
        arity(interp, info, args, 1, 1)
        p, full = where(info, args)
        if not os.path.exists(full):
            interp.raise_here(f"cannot remove '{p}': no such file")
        if os.path.isdir(full):
            try:
                os.rmdir(full)
            except OSError as e:
                if e.errno in (errno.ENOTEMPTY, errno.EEXIST):
                    interp.raise_here(f"cannot remove '{p}': the folder is not empty")
                interp.raise_here(f"cannot remove '{p}': {refused(e)}")
        else:
            try:
                os.remove(full)
            except OSError as e:
                interp.raise_here(f"cannot remove '{p}': {refused(e)}")
        return []

    def f_list(interp, args, info):
        arity(interp, info, args, 0, 1)
        if args and args[0] is not None:
            p, full = where(info, args)
        else:
            p, full = '', interp.root
        if not os.path.isdir(full):
            if os.path.exists(full):
                interp.raise_here(f"cannot list '{p}': it is not a folder")
            interp.raise_here(f"cannot list '{p}': no such folder")
        try:
            names = os.listdir(full)
        except OSError as e:
            interp.raise_here(f"cannot list '{p}': {refused(e)}")
        out = []
        for n in names:
            try:
                n.encode('utf-8')               # a name that is not UTF-8 (possible on Linux) is left out
            except UnicodeEncodeError:
                continue
            out.append(n)
        return [SList(sorted(out))]             # code point order (the same as UTF-8 byte order)

    def f_makeDir(interp, args, info):
        arity(interp, info, args, 1, 1)
        p, full = where(info, args)
        parts = p.split('/')
        for k in range(1, len(parts) + 1):      # each folder of the path, from the top
            sub = '/'.join(parts[:k])
            d = on_disk(parts[:k])
            if os.path.isdir(d):
                continue
            if os.path.exists(d):
                interp.raise_here(f"cannot make folder '{p}': '{sub}' is a file")
            try:
                os.mkdir(d)
            except OSError as e:
                if not os.path.isdir(d):        # (made by another program meanwhile: there, as asked)
                    interp.raise_here(f"cannot make folder '{p}': {refused(e)}")
        return []

    fns = {'read': f_read, 'write': f_write, 'append': f_append, 'readBytes': f_readBytes,
           'writeBytes': f_writeBytes, 'exists': f_exists, 'isDir': f_isDir, 'remove': f_remove,
           'list': f_list, 'makeDir': f_makeDir}
    return {name: Builtin(name, fn, f'file.{name}') for name, fn in fns.items()}
