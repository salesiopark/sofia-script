"""AST node classes. Every node has `line`; expressions also have `pos`/`end` (source offsets)."""


class Node:
    fields = ()

    def __init__(self, line, **kw):
        self.line = line
        self.pos = kw.pop('pos', None)
        self.end = kw.pop('end', None)
        for f in type(self).fields:         # (a node may have a field named 'fields': ClassDecl)
            setattr(self, f, kw.pop(f, None))
        if kw:
            raise TypeError(f'{type(self).__name__}: unknown fields {list(kw)}')

    def __repr__(self):
        return f'{type(self).__name__}({", ".join(f"{f}={getattr(self, f)!r}" for f in type(self).fields)})'


def node(name, *fields):
    return type(name, (Node,), {'fields': fields})


# ---- statements ----
Block = node('Block', 'stats')
Local = node('Local', 'names', 'exprs', 'const', 'decls')          # let / const
Assign = node('Assign', 'targets', 'exprs')
CompoundAssign = node('CompoundAssign', 'target', 'op', 'expr')
CallStat = node('CallStat', 'call')
Do = node('Do', 'block')
While = node('While', 'cond', 'block')
If = node('If', 'conds', 'blocks', 'orelse')
NumFor = node('NumFor', 'var', 'start', 'stop', 'step', 'block', 'decl')
ForIn = node('ForIn', 'names', 'expr', 'block', 'decls')
FuncDecl = node('FuncDecl', 'name', 'func', 'decl')
ClassDecl = node('ClassDecl', 'name', 'parent', 'fields', 'methods', 'decl', 'info')
FieldDecl = node('FieldDecl', 'names', 'exprs')
Return = node('Return', 'exprs')
Break = node('Break')
Continue = node('Continue')
Import = node('Import', 'path', 'alias', 'names', 'decls', 'module', 'rel')   # rel: import .a.b (명세 7.3)

# ---- expressions ----
Nil = node('Nil')
TrueLit = node('TrueLit')
FalseLit = node('FalseLit')
Number = node('Number', 'value')
String = node('String', 'value')
Interp = node('Interp', 'parts')
Vararg = node('Vararg', 'decl')
Func = node('Func', 'params', 'defaults', 'vararg', 'body', 'name', 'param_decls', 'vararg_decl',
            'self_decl', 'class_decl', 'is_method', 'owner')
Name = node('Name', 'name', 'decl')
Index = node('Index', 'obj', 'key')
Field = node('Field', 'obj', 'name')
ModuleField = node('ModuleField', 'module', 'name', 'decl')   # geom.area / math.floor
Call = node('Call', 'func', 'args')
ColonCall = node('ColonCall', 'obj', 'name', 'args')
SuperCall = node('SuperCall', 'name', 'args', 'self_decl', 'class_decl')
Self = node('Self', 'decl')
BinOp = node('BinOp', 'op', 'left', 'right')
Chain = node('Chain', 'ops', 'operands')         # 0 <= i < n: order comparisons in a row (명세 2.5)
UnOp = node('UnOp', 'op', 'operand')
And = node('And', 'left', 'right')
Or = node('Or', 'left', 'right')
IfExpr = node('IfExpr', 'conds', 'exprs', 'orelse')
ListLit = node('ListLit', 'items')
DictLit = node('DictLit', 'keys', 'values')     # keys: list of (str or expr)
Paren = node('Paren', 'expr')

MULTI = ('Call', 'ColonCall', 'SuperCall', 'Vararg')


def is_multi(e):
    return type(e).__name__ in MULTI
