"""The host registration list file (바이트코드.md 8.6, VM개발방향 3.2).

A C host writes what it registered, one line per registration, the lines of the host API hash (5.6):

    func add nn
    value LIMIT:num
    table COLORS red:str,yellow:str
    module physics fall:func(n),gravity:num
    class Circle parent= fields= methods=init:func,setXY:func(nn)
    class px.Image parent= fields= methods=width:func()       (a class in a host module: sf_moduleclass)

    python run.py --host-list host.txt --save prog.sfc main.sf

registers stand-ins with the same names, kinds and signatures, so the compiler checks names as it would
with the real host and the file gets the same hash: the C host loads it. A stand-in function only says it
is not here (this Python run has no host behind it).
"""

from sofia.native import native, HostError
from sofia.values import Builtin, SList, SDict


class ListHost:
    def __init__(self, text):
        self.lines = [line for line in text.replace('\r\n', '\n').split('\n') if line]

    @classmethod
    def from_file(cls, path):
        with open(path, encoding='utf-8') as f:
            return cls(f.read())

    def setup(self, vm):
        classes = []
        for line in self.lines:
            kind, _, rest = line.partition(' ')
            if kind == 'func':
                name, _, sig = rest.partition(' ')
                vm.register_func(name, missing(name), sig)
            elif kind == 'value':
                name, _, what = rest.partition(':')
                vm.register_value(name, stand_in(name, what, name))
            elif kind in ('table', 'module'):
                name, _, members = rest.partition(' ')
                table = {}
                for m in filter(None, members.split(',')):
                    mname, _, what = m.partition(':')
                    table[mname] = stand_in(mname, what, f'{name}.{mname}')
                (vm.register_table if kind == 'table' else vm.register_module)(name, table)
            elif kind == 'class':
                classes.append(class_parts(rest))
            else:
                raise ValueError(f'host list: unknown line {line!r}')
        done = {}
        while classes:                          # parents first, whatever the order of the lines
            ready = [c for c in classes if not c[1] or c[1] in done]
            if not ready:
                raise ValueError(f'host list: class {classes[0][0]} has a parent that is not in the list')
            for name, parent, fields, methods in ready:
                module, _, short = name.rpartition('.')     # 'px.Image': a class in host module px
                done[name] = vm.register_class(short, methods, fields, done[parent] if parent else None,
                                               module or None)
                classes.remove((name, parent, fields, methods))

    def run(self, vm):
        pass


def missing(name):
    def fn(*args):
        raise HostError(f"host function '{name}' is not here: this run has only the host's list")
    return fn


def raw_missing(display):
    def fn(interp, args, info):
        interp.raise_here(f"host function '{display}' is not here: this run has only the host's list")
    return fn


def stand_in(name, what, display):
    """A value of the kind VM.api_member wrote."""
    if what.startswith('func(') and what.endswith(')'):
        return native(name, missing(display), what[5:-1], display)
    if what == 'func':
        return Builtin(name, raw_missing(display), display)
    values = {'num': 0.0, 'str': '', 'bool': False, 'nil': None}
    if what in values:
        return values[what]
    if what == 'list':
        return SList([])
    if what == 'dict':
        return SDict({})
    raise ValueError(f'host list: {name} has a kind {what!r} that cannot stand in')


def class_parts(rest):
    """'NAME parent=P fields=a,b methods=m:func,n:func(nn)' -> (name, parent, fields, methods)"""
    name, parent, fields, methods = rest.split(' ')
    if not (parent.startswith('parent=') and fields.startswith('fields=') and methods.startswith('methods=')):
        raise ValueError(f'host list: class line {rest!r}')
    ms = {}
    for m in filter(None, methods[8:].split(',')):
        mname, _, what = m.partition(':')
        if what.startswith('func(') and what.endswith(')'):
            ms[mname] = (missing(f'{name}.{mname}'), what[5:-1])
        elif what == 'func':
            ms[mname] = raw_missing(f'{name}.{mname}')
        else:
            raise ValueError(f'host list: method {mname} of {name} is a {what}')
    return name, parent[7:], tuple(filter(None, fields[7:].split(','))), ms
