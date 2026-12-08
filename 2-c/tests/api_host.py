"""The 'api' test host (7.4): every kind of registration of the C host API (sofia.h), in the reference.

tools/hosts.c registers the same with sf_regs, sf_table, sf_module and sf_class; tests/vm_diff.py runs
API_PROGRAM with both and compares (output, error messages, the host API hash). It covers checked
functions (optional and rest arguments, any value, none returned, invalid UTF-8 returned), an unchecked one,
constants, a table, a module, host classes with checked methods (self left out of the numbers), a host
class under a host class, a Sofia class under a host class (super.init, super.len), toStr, bound methods.
Review 8.8: the host's stack in a host function (probe), sf_buffer's life (keepbuf), sf_pcall from a host
function (call; a damaged file's error and the step budget go on), misuse that is SF_EBAD (misuse).
"""

import math

from sofia.errors import SofiaError
from sofia.native import native, HostArgError, HostError, NIL
from sofia.values import Builtin, SDict, type_name, fmt_num


def vec_init(me, x, y):
    me.native.update(x=x, y=y)


def vec_len(me):
    n = me.native
    return math.sqrt(n['x'] * n['x'] + n['y'] * n['y'])


def vec_scale(me, k):
    if k < 0:
        raise HostArgError(0, 'must be 0 or more')
    me.native['x'] *= k
    me.native['y'] *= k
    return me


def vec_str(me):
    return f"Vec({fmt_num(me.native['x'])}, {fmt_num(me.native['y'])})"


def vec3_init(me, x, y, z):
    me.native.update(x=x, y=y, z=z)


def vec3_len(me):
    n = me.native
    return math.sqrt(n['x'] * n['x'] + n['y'] * n['y'] + n['z'] * n['z'])


def vec3_z(me):
    return me.native['z']


def pt_sum(me):
    return me.native['x'] + me.native['y']


def pt3_twice(me):
    return 2 * (me.native['x'] + me.native['y'])


def make_call(vm):
    def call(f):
        """C: sf_push, sf_pcall, sf_error on an error. Budget and BytecodeError are no SofiaError: they go on."""
        mark = (len(vm.frames), vm.depth, len(vm.records))
        try:
            r = vm.call_value(f, [])
        except SofiaError as e:
            vm.unwind(*mark)
            raise HostError(f'callback failed: {e.msg}')
        return r[0] if r and r[0] is not None else NIL
    return call


class ApiHost:
    def setup(self, interp):
        interp.register_value('LIMIT', 10.0)
        interp.register_value('NAME', 'api')
        interp.register_value('READY', True)
        interp.register_func('twice', lambda x: x * 2, 'n')
        interp.register_func('pick', lambda a, b: b if b is not None else a, 's|s')
        interp.register_func('count', lambda *rest: float(len(rest)), '*')
        interp.register_func('kind', lambda v: type_name(v), 'a')
        interp.register_func('none', lambda: None, '')
        interp.register_func('bad', lambda: '\ud800', '')
        interp.register_value('raw', Builtin('raw', lambda i, args, info: [float(len(args))], 'raw'))
        interp.register_func('probe', lambda: SDict({'top': 0.0}), '')
        interp.register_func('keepbuf', lambda s: s, 's')
        interp.register_func('call', make_call(interp), 'f')
        interp.register_func('misuse', lambda: 'ok', '')
        interp.register_func('listsum', lambda l: sum(
            (v if isinstance(v, float) else 0.0) + sum(x if isinstance(x, float) else 0.0 for x in getattr(v, 'items', ()))
            for v in l.items), 'l')       # (C: sf_listlen, sf_listget)
        interp.register_table('T', {'VERSION': 2.0, 'hello': native('hello', lambda s: 'hello ' + s, 's', 'T.hello')})
        interp.register_module('geo', {'ORIGIN': 0.0, 'dist': native(
            'dist', lambda a, b, c, d: math.sqrt((c - a) * (c - a) + (d - b) * (d - b)), 'nnnn', 'geo.dist')})
        vec = interp.register_class('Vec', {'init': (vec_init, 'nn'), 'len': (vec_len, ''),
                                            'scale': (vec_scale, 'n'), 'toStr': (vec_str, '')}, fields=('tag',))
        interp.register_class('Vec3', {'init': (vec3_init, 'nnn'), 'len': (vec3_len, ''), 'z': (vec3_z, '')},
                              fields=('label',), parent=vec)
        pt = interp.register_class('Pt', {'sum': (pt_sum, '')}, fields=('name',), parent=vec, module='geo')
        interp.register_class('Pt3', {'twice': (pt3_twice, '')}, parent=pt, module='geo')

    def run(self, interp):
        pass


API_PROGRAM = r'''
import geo
print(LIMIT, NAME, READY, twice(4), pick('a'), pick('a', 'b'), pick('a', nil))
print(count(), count(1, nil, 3), kind(nil), kind({1}), kind(Vec), none(), len({none()}), raw(1, 2))
print(pcall(twice, 'x'))
print(pcall(pick))
print(pcall(pick, 'a', 'b', 'c'))
print(pcall(bad))
print(T.VERSION, T.hello('w'), pcall(T.hello, 1))
print(geo.dist(0, 0, 3, 4), geo.ORIGIN)
let v = Vec(3, 4)
print(v.len(), v, toStr(v.scale(2)), v.len())
print(pcall(v.scale, -1))
print(pcall(func() return v.scale('x') end))
print(pcall(func() return Vec(1) end))
v.tag = 'hi'
print(v.tag)
class Named(Vec)
    let name = 'n'
    func init(x, y)
        super.init(x, y)
    end
    func len()
        return super.len() * 10
    end
end
let nv = Named(6, 8)
print(nv.len(), nv, nv.name, nv.tag)
let w = Vec3(1, 2, 2)
print(w.len(), w.z(), w, w.scale(2).len(), w.label)
let f = w.len
print(f(), isObj(w, Vec), isObj(w, Vec3), isObj(v, Vec3), type(w), type(Vec))
print(pcall(func() return Vec3(1, 2) end))
print(pcall(func() return Named() end))
func deep(a, b, c)
    let d = 4
    let e = 5
    let g = 6
    let p = probe()
    return p.top + a + g
end
print(probe().top, deep(1, 2, 3))
print(keepbuf('buffer'), keepbuf(''), keepbuf('déjà'))
print(call(func() return 5 end), call(func() end), pcall(call, func() error('x') end))
print(pcall(call, 5))
print(pcall(call, func() return call(func() return w.z() end) end))
print(misuse())
print(listsum({}), listsum({1, 2, {3, 4, 'x'}, 'y', {}, nil, 5}))
let p = geo.Pt(2, 3)
p.name = 'p'
print(p.sum(), p.len() > 3, p, p.name, isObj(p, Vec), isObj(p, geo.Pt), type(geo.Pt))
let p3 = geo.Pt3(1, 1)
print(p3.twice(), p3.sum(), isObj(p3, geo.Pt), pcall(func() return geo.Pt(1) end))
class Mine(geo.Pt3)
    func twice() return super.twice() + 100 end
end
print(Mine(1, 2).twice(), Mine(1, 2).sum())
'''
